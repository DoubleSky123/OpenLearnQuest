"""The student model: one pure fold over the facts (doc 4.2-4.4, TA2).

    reduce(state, event, manifest) -> (state, evidence)

No model call, no clock, no database: the same facts in the same order always give
the same state and the same evidence ids, so a profile can be thrown away and
rebuilt (`rebuild`), checked against what is stored (`check`), or computed from a
fixture (teaching_tool.py). `apply` runs it inside the request's transaction on the
student's locked profile row: if it fails, nothing of the request is kept.

What an answer counts as (doc 4.3), per target, from its own record:
  independent_correct / independent_wrong   first attempt, no help that covers this
      step before it, never shown this step before (any run). The only evidence for
      a skill's estimate. A first wrong answer stays, whatever comes later.
  corrected / retry_wrong   no help, but not the first try (or seen before)
  assisted / assisted_wrong help covering this step came first (delivered and not
      confirmed shown counts too: we cannot tell it was not seen)
  after_example / after_example_wrong   a first try on a NEW item of a family the
      student was shown how to do (help delivered on another item) less than
      RETEST_AFTER_S before: a retest right after teaching, not independent (doc 4.3:
      a missed transfer, an example, then another item)
      The same after reading the learning profile (TA6.6 F, `after_profile`): it tells what
      really happens in the questions that were missed, so for a day an answer on one of
      those skills is no independent one. What counts is when the page was read (the
      receipt's `as_of_seq` and `issued_at`), never when its confirmation arrived
  diagnostic (a prediction), guided (a repair on the diagram), unknown (unsure,
      skipped): never success or failure
Seen before also covers a line of a fill-in that was on screen filled in (the easy setting
asks two lines and shows the others): its right code was read there (tasks.shown_keys).
Help on a step covers that step and the later steps of the same item still open
(they build on it; the help fact lists them, `covers`); declined help is not help.

Skill estimate (doc 4.3, first version): Beta(1+s, 1+f) over FAMILIES. Per skill,
each family holds at most one sample: a second item of the same structure adds no
sample, unless it comes RETEST_AFTER_S later, when it replaces the old one (the old
failure stays in `counter`). One item gives at most one sample per skill (its two
find_bug phases are not two items). No sample = 'unknown', never 50%.

Misconceptions (doc 4.4): only where the step offered an option showing m
(`misconceptions_available`, execution tags). A wrong pick tagged m supports m once
per item (the same item again is not a new trigger); several tags on one pick are
'ambiguous'. A correct first answer where m was on offer is a counter, STRONG only
when independent and from a family no support came from; picked-then-corrected is
not a counter. The old diagnosis (misconception_model.update) runs alongside on the
same evidence as `legacy`, for comparison.

Corrections (doc 3.3, 5.3; TA4): an `evidence_invalidated` fact names instances whose
answers no longer count (a board with two right answers, a wrong key). A fold from
the first fact reads every correction in its input first, so answers on those
instances are `invalid` (no sample, no counter, no misconception evidence; the
exposure stays: the student did see it). A correction arriving on a profile already
folded past the instance cannot be applied incrementally: `apply` folds again from
the first fact (`Refold`). Evidence rows are never rewritten, so the rows written
before the correction keep their old class: readers (the assessment) apply the
corrections themselves.
"""
from __future__ import annotations

import copy
import hashlib
from collections.abc import Iterable, Iterator
from dataclasses import asdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import LearnerProfile, LearningEvidence, TeachingEvent
from .. import misconception_model as old_model
from .. import misconceptions as mc
from . import catalog, follow_ups, tally, tasks

VERSION = "proj3"            # proj3 (TA6.6 F): a line shown filled in counts as seen; reading the profile is
                             # teaching. proj2 (TA4): corrections; misconception counters name their operation.
                             # What the answers add up to (`whole`, `plan`) changes no evidence and has a version
                             # of its own (`adds_up`): a profile without this one is folded again from its facts
LOG_MAX = 40                 # the latest answers per skill, to be read back. Nothing is decided from them
RETEST_AFTER_S = 24 * 3600
ANSWER_KINDS = ("answer_graded", "probe_answered", "repair_performed")
INDEPENDENT = ("independent_correct", "independent_wrong")
DIRECTION = {"independent_correct": 1, "corrected": 1, "assisted": 1, "after_example": 1,
             "independent_wrong": -1, "retry_wrong": -1, "assisted_wrong": -1, "after_example_wrong": -1}


class ProjectionError(RuntimeError):
    pass


class Refold(ProjectionError):
    """A correction about an instance this state has already folded: fold again from
    the first fact (apply does)."""


def invalidated(events: list[dict]) -> set[str]:
    """Every instance a correction in these facts names."""
    out: set[str] = set()
    for e in events:
        if e["kind"] == "evidence_invalidated":
            out.update(e["payload"].get("instance_ids") or [])
    return out


def source_version(manifest: str = catalog.VERSION) -> str:
    return f"{VERSION}/{manifest}"


def empty(manifest: str = catalog.VERSION) -> dict:
    return {"version": source_version(manifest), "last_seq": 0, "kcs": {}, "misconceptions": {},
            "exposures": {}, "items": {}, "taught": {}, "unmapped": 0, "invalid": [], "told": [], "log": {},
            "whole": tally.record(), "plan": {"run": None, **tally.record()}, "firsts": {}, "adds_up": adds_up()}


KEPT = "k4"                                   # the form of what is kept. k2: weak signs against a misconception are a number
                                              # k3: `firsts`, and the rubric's word ends what is open where it comes
                                              # k4: how a skill came right since its last wrong answer (tally `came`, `ever`)


def adds_up() -> str:
    """The rule under which a stored state was made: follow_ups.rule (the rubric's numbers are in it),
    since `whole` and `plan` hold what is still open, and that depends on what closes it; and the
    form of what is kept. A state from another one is made again from the facts, and no evidence row
    changes for it."""
    return f"{follow_ups.rule()}/{KEPT}"


REREAD = ("evidence_invalidated", "profile_shown")        # facts that change how earlier answers are read


def told_entry(event: dict) -> dict | None:
    """What a confirmed reading of the profile taught: the skills it explained, as of which fact
    the page was made and when. None for a fact that vouches for nothing (from before receipts)."""
    p = event["payload"]
    if event["kind"] == "help_delivered" and p.get("skills"):       # Mira explained a question that was over
        return {"seq": event["seq"], "at": event.get("occurred_at"), "skills": sorted(p["skills"]), "receipt": p["help_id"]}
    if event["kind"] != "profile_shown" or not p.get("receipt"):
        return None
    return {"seq": p["as_of_seq"], "at": p["issued_at"], "skills": sorted(p.get("skills") or []), "receipt": p["receipt"]}


def _told_order(t: dict) -> tuple:
    return (t["seq"], t["at"], t["receipt"])


def as_event(row: TeachingEvent) -> dict:
    return {"id": row.id, "seq": row.seq, "kind": row.kind, "payload": row.payload or {},
            "instance_id": row.instance_id, "run_id": row.run_id, "user_id": row.user_id,
            "module_id": row.module_id, "scope": row.scope, "episode_id": row.episode_id,
            "consent_epoch_id": row.consent_epoch_id,
            "occurred_at": row.occurred_at.isoformat() if row.occurred_at else None}


TOLD = "|told"            # on the version of a row about an answer that came after the profile was read


def row_versions(manifest: str = catalog.VERSION) -> tuple[str, str]:
    """What the rows of this projection say as their version. An answer that was folded before it was
    known that the profile had been read has a row under each: the second is the one that holds."""
    return source_version(manifest), source_version(manifest) + TOLD


def holding(rows) -> list:
    """Of stored rows, those that hold: none of an answer that has a later row about the profile."""
    rows = list(rows)
    again = {r.event_id for r in rows if r.source_version.endswith(TOLD)}
    return [r for r in rows if r.event_id not in again or r.source_version.endswith(TOLD)]


def _eid(event: dict, kc: str, target: str, version: str) -> str:
    """A row's id. An answer found to come after the profile was read (`mark`) is another row
    than the one written before that was known: rows are never rewritten."""
    event_id, version = event["id"], version + event.get("mark", "")
    return "le_" + hashlib.sha1(f"{event_id}|{kc}|{target}|{version}".encode()).hexdigest()[:24]


def _seconds(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


# ── classification ─────────────────────────────────────────────────────────────

def _order(target: str | None) -> int | None:
    if target is None:
        return None
    if target == "line":
        return 0
    if target == "fix":
        return 1
    if target.startswith("line") and target[4:].isdigit():
        return int(target[4:])
    return None


def covering_help(assistance: list[dict], target: str) -> list[dict]:
    """The help delivered before this answer that covers this step: the steps the
    help fact lists (`covers`), or for a fact without that list, its own step and
    the later ones."""
    out = []
    for h in assistance or []:
        if h.get("declined"):
            continue
        if h.get("covers") is not None:
            if target in h["covers"]:
                out.append(h)
            continue
        ht = h.get("target")
        a, b = _order(ht), _order(target)
        if ht is None or ht == target or (a is not None and b is not None and a <= b):
            out.append(h)
    return out


def classify(event: dict) -> tuple[str, bool, str | None, list[dict]]:
    """(classification, eligible, why not, the help that covers it)."""
    p, kind = event["payload"], event["kind"]
    helps = covering_help(p.get("assistance_before") or [], p.get("target"))
    if kind == "probe_answered":
        return "diagnostic", False, "prediction", helps
    if kind == "repair_performed":
        return "guided", False, "diagram_repair", helps
    outcome = p.get("outcome")
    if outcome not in ("correct", "wrong"):
        return "unknown", False, "unsure", helps
    correct = outcome == "correct"
    if helps:
        return ("assisted" if correct else "assisted_wrong"), False, "help_before", helps
    first = p.get("attempt_index") == 1
    seen = (p.get("prior_exposures") or 0) > 0
    if first and not seen:
        return ("independent_correct" if correct else "independent_wrong"), True, None, helps
    why = "seen_before" if first else "not_first_attempt"
    return ("corrected" if correct else "retry_wrong"), False, why, helps


# ── the fold ───────────────────────────────────────────────────────────────────

def _kc_empty() -> dict:
    return {"samples": {}, "s": 0, "f": 0, "alpha": 1, "beta": 1, "status": "unknown", "families": 0,
            "counter": [], "opportunities": 0, "touched": 0, "contexts": [], "by_class": {},
            "last_seen": None, "last_independent_at": None}


def _m_empty() -> dict:
    return {"status": "unknown", "offered": 0, "offered_ops": [], "support": [], "counter": [], "weak": 0,
            "last_trigger": None, "recurrence": 0, "ambiguous": 0, "legacy": asdict(old_model.Diagnosis())}


def _refresh_kc(kc: dict) -> None:
    s = sum(1 for x in kc["samples"].values() if x["outcome"] == "+")
    f = sum(1 for x in kc["samples"].values() if x["outcome"] == "-")
    kc.update(s=s, f=f, alpha=1 + s, beta=1 + f, families=len(kc["samples"]),
              status="unknown" if not kc["samples"] else "observed")


def counters(ms: dict | None) -> int:
    """How often a right answer spoke against a misconception, strongly or not. The strong ones are
    kept one by one: each is a new question, so there are never more than questions. The others come
    with every repeat of a question, and only their number is ever asked for."""
    return len((ms or {}).get("counter") or []) + ((ms or {}).get("weak") or 0)


def _refresh_m(ms: dict) -> None:
    exposures = {s["exposure"] for s in ms["support"]}
    ms["recurrence"] = max(0, len(exposures) - 1)
    if not ms["support"]:
        ms["status"] = "unknown" if ms["offered"] == 0 else "not_seen"
        return
    last = max(s["seq"] for s in ms["support"])
    if any(c["strong"] and c["seq"] > last for c in ms["counter"]):
        ms["status"] = "countered"
    elif len(exposures) >= 2:
        ms["status"] = "active"
    else:
        ms["status"] = "suspected"


def _old(ms: dict, kind: str, **kw) -> None:
    d = old_model.update(old_model.Diagnosis(**ms["legacy"]), kind, **kw)
    ms["legacy"] = asdict(d)


def _row(event: dict, version: str, *, kc: str, target: str, family: str | None, classification: str,
         direction: int, primary: bool, eligible: bool, counted: bool = False, reason: str | None = None,
         opportunity: int = 0, support: list | None = None, misconception: str | None = None,
         detail: dict | None = None) -> dict:
    return {"id": _eid(event, kc, target, version), "event_id": event["id"], "user_id": event.get("user_id"),
            "module_id": event.get("module_id"), "scope": event.get("scope"), "run_id": event.get("run_id"),
            "instance_id": event.get("instance_id"), "seq": event["seq"], "kc_id": kc, "target_id": target,
            "family_id": family, "misconception_id": misconception, "direction": direction,
            "classification": classification, "is_primary": primary, "eligible": eligible, "counted": counted,
            "exclusion_reason": reason, "opportunity": opportunity, "support_before": support or [],
            "detail": detail or {}, "source_version": version + event.get("mark", "")}


def reduce(state: dict, event: dict, manifest: str = catalog.VERSION, *,
           inplace: bool = False) -> tuple[dict, list[dict]]:
    """One fact onto a state. The caller's state is left alone unless `inplace` (fold
    copies once, then folds in place: the same result, without a copy per fact)."""
    if state.get("version") != source_version(manifest):
        raise ProjectionError(f"state is {state.get('version')}, this projection is {source_version(manifest)}")
    if event["seq"] != state["last_seq"] + 1:
        raise ProjectionError(f"event seq {event['seq']} after {state['last_seq']}: a duplicate or a gap")
    if not inplace:
        state = copy.deepcopy(state)
    out: list[dict] = []
    kind = event["kind"]
    if kind == "item_issued":
        _issued(state, event)
    elif kind == "help_delivered":
        _taught(state, event, manifest)
        _read(state, event)
    elif kind in ANSWER_KINDS:
        out = _answered(state, event, manifest)
        _judged(state, event, out, manifest)
    elif kind == "skipped":
        out = _skipped(state, event, manifest)
    elif kind == "item_closed":
        state["items"].pop(event.get("instance_id"), None)
    elif kind == "evidence_invalidated":
        named = set(event["payload"].get("instance_ids") or [])
        if not named <= set(state.get("invalid") or []):
            raise Refold(f"seq {event['seq']} corrects evidence already folded")
    elif kind == "profile_shown":
        _read(state, event)
    state["last_seq"] = event["seq"]
    return state, out


def _issued(state: dict, event: dict) -> None:
    p = event["payload"]
    for _target, key in (p.get("target_keys") or {}).items():
        e = state["exposures"].setdefault(key, {"issued": 0, "attempts": 0, "helped": False,
                                                "first_answer_seq": None, "first": None})
        e["issued"] += 1
    for key in tasks.shown_keys(p.get("item_key"), p.get("target_keys") or {}):
        e = state["exposures"].setdefault(key, {"issued": 0, "attempts": 0, "helped": False,
                                                "first_answer_seq": None, "first": None})
        e["shown"] = e.get("shown", 0) + 1
    state["items"][event["instance_id"]] = {"item_key": p.get("item_key"), "sampled": [], "picked": {}}


def note_help(shown: dict, event: dict, item_key: str | None, manifest: str = catalog.VERSION) -> None:
    """Help delivered: every family it covers was just shown to the student. `shown`: {family: when,
    and in which question}, the last time only. `item_key`: the question it was about, for a fact that
    does not name it."""
    p, iid = event["payload"], event.get("instance_id")
    item_key = p.get("item_key") or item_key
    covers = p.get("covers")
    if covers is None:
        covers = [p["target"]] if p.get("target") else []
    for t in covers:
        sm = catalog.target_map(item_key, t, step=p.get("step") if t in ("line", "fix") else None,
                                version=manifest) if item_key else None
        if sm is not None:
            shown[sm.family] = {"seq": event["seq"], "at": event.get("occurred_at"), "instance": iid}


def helped_lately(shown: dict, family: str, event: dict) -> bool:
    """Was help on this family given in another question less than a day before this answer?"""
    x = shown.get(family)
    return bool(x) and x["instance"] != event.get("instance_id") and _seconds(x["at"], event.get("occurred_at")) < RETEST_AFTER_S


def _taught(state: dict, event: dict, manifest: str) -> None:
    note_help(state["taught"], event, (state["items"].get(event.get("instance_id")) or {}).get("item_key"), manifest)


def _read(state: dict, event: dict) -> None:
    """The profile was read. It may have been confirmed late: answers given since the page was
    made were folded without knowing it, so a skill with one is folded again."""
    t = told_entry(event)
    if t is None or t in state["told"]:
        return
    for kc in t["skills"]:
        if (state["whole"]["skills"].get(kc) or {}).get("last", 0) > t["seq"]:
            raise Refold(f"seq {event['seq']} tells of a reading before answers already folded")
    state["told"] = sorted([*state["told"], t], key=_told_order)


def told_lately(told: Iterable[dict], kc: str, seq: int, at: str | None) -> bool:
    """Was this skill explained to the learner less than a day before an answer (its number, its time)?
    `told`: the state's own list, so a reading that was confirmed late is in it."""
    return any(kc in t["skills"] and seq > t["seq"] and _seconds(t["at"], at) < RETEST_AFTER_S for t in told)


def entry_of(event: dict, family: str, cls: str, why: str | None) -> dict:
    """One answer on a skill: what was asked, how it went and the mistakes the choice showed
    (`mids`, the options' own tags)."""
    p = event["payload"]
    avail = set(p.get("misconceptions_available") or ())
    return {"seq": event["seq"], "at": event.get("occurred_at"), "cls": cls, "why": why,
            "instance": event.get("instance_id"), "run": event.get("run_id"), "item": p.get("item_key"),
            "target": p.get("target"), "op": p.get("operation"), "family": family, "purpose": p.get("purpose"),
            "mids": sorted(m for m in p.get("misconception_candidates") or () if m in avail)
            if p.get("outcome") == "wrong" else []}


def _logged(state: dict, event: dict, sm, cls: str, reason: str | None) -> None:
    """One answer more on a skill, onto what all of them add up to (tally.py), and onto the same for
    the plan it was given in: another plan's answer begins that one anew."""
    e = entry_of(event, sm.family, cls, reason)
    if state["plan"]["run"] != e["run"]:
        state["plan"] = {"run": e["run"], **tally.record()}
    for rec in (state["whole"], state["plan"]):
        tally.note(rec, sm.kc, e, state["items"])
    log = state["log"].setdefault(sm.kc, [])
    log.append(e)
    del log[:-LOG_MAX]


def _judged(state: dict, event: dict, rows: list[dict], manifest: str) -> None:
    """The rubric may end what is open about a skill: at an answer of one's own on that skill, in another
    question than the one that went wrong or needed help last, when what was right since then has brought
    it to verify the skill (assessment.settles). It reads the record as it is read here, so without what
    was withdrawn. It judges by `firsts`, the learner's first tries on their own: a question is new only
    once, so there are never more of them than the bank has questions."""
    from . import assessment                 # it reads this projection
    for r in rows:
        if not assessment.first_try(r):
            continue
        firsts = state["firsts"].setdefault(r["kc_id"], [])
        firsts.append(assessment.sample(event, r))
        t = state["whole"]["skills"][r["kc_id"]]
        if r["classification"] != tally.RIGHT or t["open"] is None or t["open"]["last"]["instance"] == event.get("instance_id"):
            continue
        if assessment.settles(r["kc_id"], event, t["open"]["last"], state, firsts, manifest):
            tally.settle(t, event["seq"])


def entries(events: list[dict], manifest: str = catalog.VERSION) -> list[tuple[str, dict]]:
    """Every answer that counts for something, as (skill, entry), the oldest first: the whole list,
    read from the facts (a plan read back later; what the kept state is checked against)."""
    by_id = {e["id"]: e for e in events}
    out = []
    for r in fold(events, manifest)[1]:
        if r["is_primary"] and r["classification"] != "invalid":
            why = None if r["eligible"] else r["exclusion_reason"]
            out.append((r["kc_id"], entry_of(by_id[r["event_id"]], r["family_id"],
                                             "skipped" if why == "skipped" else r["classification"], why)))
    return out


def _answered(state: dict, event: dict, manifest: str) -> list[dict]:
    p = event["payload"]
    version = state["version"]
    target, item_key = p.get("target"), p.get("item_key")
    sm = catalog.target_map(item_key, target, step=p.get("step"), version=manifest)
    if sm is None:
        state["unmapped"] += 1
        return []
    if event.get("instance_id") in (state.get("invalid") or ()):
        return [_invalid_row(state, event, sm)]
    cls, eligible, reason, helps = classify(event)
    help_ids = [h.get("help_id") for h in helps]
    at = event.get("occurred_at")
    if cls in ("independent_correct", "independent_wrong") and helped_lately(state["taught"], sm.family, event):
        cls = "after_example" if cls == "independent_correct" else "after_example_wrong"
        eligible, reason = False, "after_example"
    if eligible and told_lately(state["told"], sm.kc, event["seq"], at):
        cls = "after_example" if cls == "independent_correct" else "after_example_wrong"
        eligible, reason = False, "after_profile"
        event = dict(event, mark=TOLD)
    inst = state["items"].setdefault(event.get("instance_id"), {"item_key": item_key, "sampled": [], "picked": {}})
    exposure = p.get("exposure_key") or f"{item_key}:{target}"
    ex = state["exposures"].setdefault(exposure, {"issued": 0, "attempts": 0, "helped": False,
                                                  "first_answer_seq": None, "first": None})
    if eligible and ex.get("shown"):              # its right code was on screen, filled in, in an earlier question
        cls, eligible, reason = ("corrected" if cls == "independent_correct" else "retry_wrong"), False, "seen_before"
    ex["attempts"] += 1
    ex["helped"] = ex["helped"] or bool(helps)
    if ex["first_answer_seq"] is None:
        ex["first_answer_seq"], ex["first"] = event["seq"], cls

    kc = state["kcs"].setdefault(sm.kc, _kc_empty())
    kc["opportunities"] += 1
    kc["by_class"][cls] = kc["by_class"].get(cls, 0) + 1
    kc["last_seen"] = at
    eid = _eid(event, sm.kc, target, version)
    _logged(state, event, sm, cls, reason)
    counted = False
    if eligible:
        sample = kc["samples"].get(sm.family)
        if sm.kc in inst["sampled"]:
            reason = "one_sample_per_item"
        elif sample is not None and _seconds(sample["at"], at) < RETEST_AFTER_S:
            reason = "family_already_sampled"
        else:
            counted = True
            kc["samples"][sm.family] = {"outcome": "+" if cls == "independent_correct" else "-", "evidence": eid,
                                        "seq": event["seq"], "at": at, "item_key": item_key,
                                        "replaced": sample["evidence"] if sample else None}
            inst["sampled"].append(sm.kc)
            kc["last_independent_at"] = at
        if cls == "independent_wrong":
            kc["counter"].append(eid)                # a first wrong answer is never erased
        _refresh_kc(kc)
    rows = [_row(event, version, kc=sm.kc, target=target, family=sm.family, classification=cls,
                 direction=DIRECTION.get(cls, 0), primary=True, eligible=eligible, counted=counted,
                 reason=None if counted else reason, opportunity=kc["opportunities"], support=help_ids,
                 detail={"measure": sm.measure, "attempt": p.get("attempt_index"), "item_key": item_key})]
    op = p.get("operation")
    for c in sm.context:
        ck = state["kcs"].setdefault(c, _kc_empty())
        ck["touched"] += 1
        if op and op not in ck["contexts"]:
            ck["contexts"].append(op)
        rows.append(_row(event, version, kc=c, target=target, family=sm.family, classification="context",
                         direction=0, primary=False, eligible=False, reason="context_only"))
    rows += _misconceptions(state, event, sm, cls, inst, exposure, version)
    return rows


def _misconceptions(state: dict, event: dict, sm, cls: str, inst: dict, exposure: str, version: str) -> list[dict]:
    p = event["payload"]
    target, op = p.get("target"), p.get("operation")
    avail = list(p.get("misconceptions_available") or [])
    cands = [m for m in (p.get("misconception_candidates") or []) if m in avail]
    rows = []
    for m in avail:
        ms = state["misconceptions"].setdefault(m, _m_empty())
        ms["offered"] += 1
        if op and op not in ms["offered_ops"]:
            ms["offered_ops"].append(op)
        _refresh_m(ms)
    n_ops = lambda m: len(mc.ops_for(m)) if m in mc.CATALOG else 2      # noqa: E731
    targeted = p.get("target_misconception")
    if p.get("outcome") == "wrong" and cands:
        ambiguous = len(cands) > 1
        for m in cands:
            ms = state["misconceptions"][m]
            again = any(s["exposure"] == exposure for s in ms["support"])
            eid = _eid(event, catalog.link_of(m) or "KC00", f"{target}#{m}", version)
            if not again:
                ms["support"].append({"evidence": eid, "exposure": exposure, "op": op, "family": sm.family,
                                      "seq": event["seq"], "ambiguous": ambiguous})
                ms["last_trigger"] = event["id"]
                ms["ambiguous"] += int(ambiguous)
                _old(ms, "picked", question_id=exposure, operation=op, targeted=targeted == m, n_ops=n_ops(m))
            picked = inst["picked"].setdefault(target, [])
            if m not in picked:
                picked.append(m)
            rows.append(_row(event, version, kc=catalog.link_of(m) or "KC00", target=f"{target}#{m}",
                             family=sm.family, classification="misconception_pick", direction=1, primary=False,
                             eligible=not again, reason="same_item_again" if again else None,
                             misconception=m, detail={"ambiguous": ambiguous}))
            _refresh_m(ms)
    elif p.get("outcome") == "correct" and p.get("attempt_index") == 1:
        for m in avail:
            if m in inst["picked"].get(target, []):
                continue                              # picked, then corrected: not a counter
            ms = state["misconceptions"][m]
            strong = cls == "independent_correct" and all(s["family"] != sm.family for s in ms["support"])
            eid = _eid(event, catalog.link_of(m) or "KC00", f"{target}#{m}", version)
            if strong:
                ms["counter"].append({"evidence": eid, "strong": True, "family": sm.family, "op": op, "seq": event["seq"]})
            else:
                ms["weak"] += 1
            _old(ms, "avoided", question_id=exposure, operation=op, targeted=targeted == m, clean=strong,
                 n_ops=n_ops(m))
            why = None if strong else ("not_independent" if cls != "independent_correct" else "same_family_as_support")
            rows.append(_row(event, version, kc=catalog.link_of(m) or "KC00", target=f"{target}#{m}",
                             family=sm.family, classification="misconception_avoid", direction=-1, primary=False,
                             eligible=strong, reason=why, misconception=m))
            _refresh_m(ms)
    return rows


def _invalid_row(state: dict, event: dict, sm) -> dict:
    """An answer on a corrected instance: on record, counting for nothing."""
    p = event["payload"]
    ex = state["exposures"].setdefault(p.get("exposure_key") or f"{p.get('item_key')}:{p.get('target')}",
                                       {"issued": 0, "attempts": 0, "helped": False, "first_answer_seq": None,
                                        "first": None})
    ex["attempts"] += 1
    return _row(event, state["version"], kc=sm.kc, target=p.get("target"), family=sm.family, classification="invalid",
                direction=0, primary=True, eligible=False, reason="item_invalidated",
                detail={"measure": sm.measure, "attempt": p.get("attempt_index"), "item_key": p.get("item_key")})


def _skipped(state: dict, event: dict, manifest: str) -> list[dict]:
    p = event["payload"]
    target = p.get("target")
    sm = catalog.target_map(p.get("item_key"), target, step=p.get("step"), version=manifest) if target else None
    if sm is None:
        return []
    if event.get("instance_id") in (state.get("invalid") or ()):
        return [_invalid_row(state, event, sm)]
    _logged(state, event, sm, "skipped", "skipped")
    return [_row(event, state["version"], kc=sm.kc, target=target, family=sm.family, classification="unknown",
                 direction=0, primary=True, eligible=False, reason="skipped")]


def fold(events: list[dict], manifest: str = catalog.VERSION, state: dict | None = None) -> tuple[dict, list[dict]]:
    """Fold facts onto a state. From the first fact, every correction in `events` is
    known before the answers it corrects (they are `invalid`), and every reading of the
    profile before the answers that came after it."""
    state = copy.deepcopy(state) if state is not None else empty(manifest)
    rows: list[dict] = []
    for _e, state, out in steps(events, manifest, state):
        rows += out
    return state, rows


def steps(events: list[dict], manifest: str = catalog.VERSION, state: dict | None = None) -> Iterator[tuple[dict, dict, list[dict]]]:
    """The same fold, fact by fact: (the fact, the state after it, its rows). The state is one object that goes on."""
    state = state if state is not None else empty(manifest)
    if state["last_seq"] == 0:
        state["invalid"] = sorted(set(state.get("invalid") or []) | invalidated(events))
        state["told"] = sorted((t for t in map(told_entry, events) if t), key=_told_order)
    for e in events:
        state, out = reduce(state, e, manifest, inplace=True)
        yield e, state, out


# ── on the profile row ─────────────────────────────────────────────────────────

def kept(profile: LearnerProfile, manifest: str = catalog.VERSION) -> bool:
    """Does the row hold a state this code can go on from? Not one of an earlier version, nor one
    kept under another rule for what closes a follow-up: those are folded again from the facts."""
    return (profile.state_version == source_version(manifest) and profile.kc_states is not None
            and (profile.recent_exposures or {}).get("adds_up") == adds_up())


def state_of(profile: LearnerProfile, manifest: str = catalog.VERSION) -> dict:
    if not kept(profile, manifest):
        return empty(manifest)
    extra = profile.recent_exposures or {}
    return {"version": profile.state_version, "last_seq": profile.projected_seq or 0,
            "kcs": profile.kc_states, "misconceptions": profile.misconception_states or {},
            "exposures": extra.get("exposures") or {}, "items": extra.get("items") or {},
            "taught": extra.get("taught") or {}, "unmapped": extra.get("unmapped", 0),
            "invalid": extra.get("invalid") or [], "told": extra.get("told") or [], "log": extra.get("log") or {},
            "whole": extra["whole"], "plan": extra["plan"], "firsts": extra["firsts"], "adds_up": extra["adds_up"]}


def up_to_date(db: Session, profile: LearnerProfile, manifest: str = catalog.VERSION) -> dict:
    """The state with every fact in it, for a page that only reads: what the row holds, and what it
    does not hold yet folded in memory. One this code cannot go on from holds nothing (`kept`)
    until the learner's next request writes: read as it is, their whole history would be missing."""
    state = state_of(profile, manifest)
    if state["last_seq"] >= (profile.last_seq or 0) or not (events := events_after(db, profile, state["last_seq"])):
        return state
    try:
        return fold(events, manifest, copy.deepcopy(state))[0]
    except Refold:
        return fold(events_after(db, profile, 0), manifest)[0]


def _save(profile: LearnerProfile, state: dict) -> None:
    profile.kc_states = state["kcs"]
    profile.misconception_states = state["misconceptions"]
    profile.recent_exposures = {"exposures": state["exposures"], "items": state["items"],
                                "taught": state["taught"], "unmapped": state["unmapped"],
                                "invalid": state.get("invalid") or [], "told": state["told"], "log": state["log"],
                                "whole": state["whole"], "plan": state["plan"], "firsts": state["firsts"], "adds_up": state["adds_up"]}
    profile.projected_seq = state["last_seq"]
    profile.state_version = state["version"]


def events_after(db: Session, profile: LearnerProfile, seq: int) -> list[dict]:
    rows = db.execute(select(TeachingEvent)
                      .where(TeachingEvent.user_id == profile.user_id, TeachingEvent.module_id == profile.module_id,
                             TeachingEvent.scope == profile.scope, TeachingEvent.seq > seq)
                      .order_by(TeachingEvent.seq)).scalars()
    return [as_event(r) for r in rows]


def _existing_ids(db: Session, profile: LearnerProfile, version: str, with_instance: bool = False):
    """The ids of this profile's evidence rows of one version (with each row's instance:
    {id: instance id})."""
    rows = db.execute(select(LearningEvidence.id, LearningEvidence.instance_id).where(
        LearningEvidence.user_id == profile.user_id, LearningEvidence.module_id == profile.module_id,
        LearningEvidence.scope == profile.scope, LearningEvidence.source_version.in_((version, version + TOLD)))).all()
    return {r.id: r.instance_id for r in rows} if with_instance else {r.id for r in rows}


def apply(db: Session, profile: LearnerProfile, manifest: str = catalog.VERSION) -> list[dict]:
    """Fold every fact this profile has not folded yet (the caller holds the profile
    lock) and add the evidence. A profile from another projection version (or none
    yet: facts written before TA2), or a correction of evidence already folded, is
    folded again from the first fact; evidence rows this version already holds are
    not added twice (rows are never rewritten)."""
    db.flush()
    state = state_of(profile, manifest)
    events = events_after(db, profile, state["last_seq"])
    if not events:
        return []
    try:
        state, rows = fold(events, manifest, state)
    except Refold:
        events = events_after(db, profile, 0)
        state, rows = fold(events, manifest)
    if events[0]["seq"] == 1:
        have = _existing_ids(db, profile, state["version"])
        rows = [r for r in rows if r["id"] not in have]
    for r in rows:
        db.add(LearningEvidence(**r, created_at=datetime.utcnow()))
    _save(profile, state)
    return rows


def rebuild(db: Session, profile: LearnerProfile, manifest: str = catalog.VERSION) -> tuple[dict, list[dict]]:
    """The profile computed from its facts alone, from the first one."""
    return fold(events_after(db, profile, 0), manifest)


def normalized(state: dict) -> dict:
    out = {k: state[k] for k in ("version", "last_seq", "kcs", "misconceptions", "exposures", "items", "taught",
                                 "unmapped", "told", "log", "whole", "plan", "firsts", "adds_up")}
    out["invalid"] = sorted(state.get("invalid") or [])
    return out


def check(db: Session, profile: LearnerProfile, manifest: str = catalog.VERSION) -> dict:
    """Does the stored profile equal a full replay of its facts? (and its evidence rows).
    A row written before a correction is kept as it was (rows are never rewritten);
    a replay classes that answer `invalid` and has no context or misconception rows
    for it: such rows are `kept_after_correction`, by design, not `evidence_extra`. So are
    the rows of an answer written before it was known that the profile had been read."""
    rebuilt, rows = rebuild(db, profile, manifest)
    stored = state_of(profile, manifest)
    where = _existing_ids(db, profile, source_version(manifest), with_instance=True)
    rebuilt_ids = {r["id"] for r in rows}
    corrected = set(rebuilt.get("invalid") or [])
    corrected |= {r["instance_id"] for r in rows if r["exclusion_reason"] == "after_profile"}
    extra = set(where) - rebuilt_ids
    kept = {i for i in extra if where[i] in corrected}
    return {"state_equal": normalized(stored) == normalized(rebuilt),
            "projected_seq": stored["last_seq"], "events": rebuilt["last_seq"],
            "evidence_missing": sorted(rebuilt_ids - set(where)), "evidence_extra": sorted(extra - kept),
            "kept_after_correction": sorted(kept)}


def summary(state: dict) -> dict:
    """The state in a few words per skill and misconception (tool output, teacher view)."""
    kcs = {}
    for k, v in sorted(state["kcs"].items()):
        kcs[k] = {"status": v["status"], "families": v["families"], "s": v["s"], "f": v["f"],
                  "mean": round(v["alpha"] / (v["alpha"] + v["beta"]), 3) if v["samples"] else None,
                  "counter": len(v["counter"]), "touched": v["touched"], "by_class": v["by_class"]}
    ms = {m: {"status": v["status"], "supports": len(v["support"]), "counters": counters(v),
              "strong_counters": sum(c["strong"] for c in v["counter"]), "recurrence": v["recurrence"],
              "old_model": {"p": round(v["legacy"]["p"], 3), "status": v["legacy"]["status"]}}
          for m, v in sorted(state["misconceptions"].items())}
    return {"version": state["version"], "events": state["last_seq"], "kcs": kcs, "misconceptions": ms,
            "unmapped": state["unmapped"]}

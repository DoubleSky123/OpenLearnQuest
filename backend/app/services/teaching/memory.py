"""Memory (doc 05, TA3): learning episodes, and the context a planner may read.

Both come from the facts alone: no clock, no vector store, and no model unless
TUTOR_AGENT_MEMORY_SUMMARY=model (then a checked retelling, beside the record).

1. Episodes. The orchestrator opens one on the first wrong answer or help request
   on an item and stamps every later fact about the item (and about an item put on
   screen inside the episode: a prediction, a demo, a repair) with its id until the
   item closes (`events.Facts.episode`). The fold turns those facts into:
     trigger       the fact that opened it: what was picked, how it was classed
     observations  what the student did and saw, in order: answers, help delivered /
                   confirmed shown / declined, the policy's offers, pauses, the close.
                   Never rewritten (a confirmation arriving after the close is added).
     hypotheses    what the wrong answers might mean, each with the fact that suggested
                   it: a catalogued misconception (execution tags), 'outside_catalog'
                   (a misconception was on offer, the pick was another wrong option),
                   'not_diagnostic' (nothing on offer told beliefs apart), and 'slip'
                   beside any of them. Guesses, never facts.
     status        open -> resolved | unresolved | interrupted, with its item
     followups     later first answers on another item, by reference: the same family
                   (a retest), the same skill on another family (a transfer), or a pick
                   of a hypothesised misconception. `recurred` = the mistake came back
                   after the episode was resolved. The record above is not changed.
     summary       a fixed template over the record (no model)
   A closed episode takes followups until FOLLOWUP_MAX of them tell something: an answer
   on their own on a new question, or the mistake again. A question seen before, one with
   help and one just after an example are listed (the last FOLLOWUP_MAX), and use none of
   those places up. FOLLOWUP_DAYS after it closed, or once it has FOLLOWUP_MAX of any
   kind, it is final, but for the last one of each skill that nothing has shown elsewhere
   since (`_waits`): however long somebody repeats what they know, the first answer that
   says more is still linked to it. The profile keeps open episodes whole and closed ones short
   (`memory_state`); learning_episodes holds them all, updated in the request.

2. assemble / build_context: what a planner (TA5) may read about one student as of
   one seq (doc 5.2). Fixed: the current task, the goal skill, the help preference,
   the actions allowed, the latest counter-evidence, unresolved misconceptions, gaps,
   the candidates. Then the episodes and facts that matter for the goal. Only this
   student, module and scope; seq <= as_of; hidden items (assessments) never; facts
   before a consent epoch's start never, nor an episode that began before it. `mode`:
   'none' (this run only), 'chat' (this run + the old tutor's conversation summaries,
   marked untrusted: model text about student text), 'structured' (every fact and
   episode). The context carries aliases (E1.., EP1..) and no ids; the trace maps them
   back, says what was left out and why, and is what a decision is checked against
   (`verify_refs`). Nothing is cached: every call reads the facts as they are.
   When a placement-first attempt with answers is among the facts it may read, the
   context also holds its groups (`placement`, TA6.6 B: placement_first.observed), said
   to be first observations no teacher has reviewed. They have no alias, so a decision
   cannot cite them, and they change no state, gap or goal. Such a context is `ctx2`;
   every other one is `ctx1`, as it was.
   A correction (`evidence_invalidated`) recorded by then counts for every answer the
   context may read, also when another run holds it: one correction can name questions of
   several runs and is one fact in one of them. Nothing else of that other run is read.
   (Until decisions d6 mode 'none' missed a correction that another run held.)
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
from collections import Counter
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ...models.teaching import LearnerProfile, LearningEpisode, LearningEvidence, TeachingEvent, TeachingRun
from . import catalog, check_bank, placement_first, projection
from .contracts import DEFAULT_SCOPE, INTERRUPTING

log = logging.getLogger(__name__)

VERSION = "mem5"             # mem5: what an episode leaves open is what the skill's answers leave open (`_open_question`).
                             # mem4 (TA6.6 F): repeats use up no followup (`_waits`). mem3 (TA6): a correction folds the episodes again; a withdrawn item suggests no guess
CONTEXT_VERSION = "ctx1"
CONTEXT_PLACED = "ctx2"      # ctx1 and the groups of a placement-first attempt (TA6.6 B)
SUMMARY_VERSION = "sum1"
FOLLOWUP_MAX = 3
FOLLOWUP_DAYS = 14
OBSERVATIONS_MAX = 60
KEEP = frozenset({"help", "help_shown", "declined", "closed"})          # never dropped by the cap
LIMITS = {"episodes": 3, "facts": 6, "candidates": 8, "misconceptions": 4, "chat": 3, "tokens": 2000}
HIDDEN_PURPOSES = frozenset({"assessment", "pretest", "posttest", "delayed"})
MODES = ("none", "chat", "structured")
ANSWER_KINDS = projection.ANSWER_KINDS
SUCCESS = frozenset({"independent_correct", "corrected", "assisted", "after_example"})
COUNTER = frozenset({"independent_wrong"})
FAILED_FIRST = frozenset({"independent_wrong", "after_example_wrong", "retry_wrong"})   # a first answer, no help
SAY = {"independent_correct": "right on their own", "independent_wrong": "wrong on their own",
       "corrected": "right after an earlier try", "retry_wrong": "wrong again", "assisted": "right with help",
       "assisted_wrong": "wrong with help", "after_example": "right just after an example",
       "after_example_wrong": "wrong just after an example", "diagnostic": "a prediction",
       "guided": "a repair on the diagram", "unknown": "unsure or skipped",
       "invalid": "on an item later found faulty"}


class MemoryError_(RuntimeError):
    pass


def version() -> str:
    return f"{VERSION}/{projection.source_version()}"


def empty() -> dict:
    return {"version": version(), "last_seq": 0, "open": {}, "closed": {}}


def _date(at: str | None) -> str | None:
    return at[:10] if at else None


def _days(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400


def task_name(item_key: str | None) -> str | None:
    """lab:tail -> tail; op:insertAtTail:fill_blank -> insertAtTail fill_blank; ck:R1 -> removeAtHead check."""
    if not item_key:
        return None
    parts = item_key.split(":")
    if parts[0] == "lab" and len(parts) == 2:
        return parts[1]
    if parts[0] == "op" and len(parts) == 3:
        return f"{parts[1]} {parts[2]}"
    if check_bank.known(item_key):
        return f"{check_bank.items()[item_key]['operation']} check"
    return item_key


def _content(ref: str | None) -> str | None:
    return ref[4:] if ref and ref.startswith("lab:") else ref


# ── the fold ───────────────────────────────────────────────────────────────────

def _primary(rows: list[dict]) -> dict | None:
    return next((r for r in rows if r.get("is_primary")), None)


def _picks(rows: list[dict]) -> list[str]:
    return sorted({r["misconception_id"] for r in rows if r["classification"] == "misconception_pick"})


def _new(e: dict, rows: list[dict]) -> dict:
    p = e["payload"]
    prim = _primary(rows)
    kc = family = None
    if prim is not None:
        kc, family = prim["kc_id"], prim["family_id"]
    elif p.get("item_key") and p.get("target"):
        sm = catalog.target_map(p["item_key"], p["target"], step=p.get("step"))
        if sm is not None:
            kc, family = sm.kc, sm.family
    parts = (p.get("item_key") or "").split(":")
    return {"id": e["episode_id"], "run_id": e.get("run_id"), "instance_id": e.get("instance_id"),
            "item_key": p.get("item_key"), "operation": p.get("operation") or (parts[1] if len(parts) == 3 else None),
            "target": p.get("target"), "kc": kc, "family": family, "status": "open", "recurred": False,
            "opened_seq": e["seq"], "opened_at": e.get("occurred_at"), "closed_seq": None, "closed_at": None,
            "trigger": {"ref": e["id"], "kind": e["kind"], "target": p.get("target"), "choice": p.get("choice_text"),
                        "outcome": p.get("outcome"), "class": prim["classification"] if prim else None},
            "hypotheses": [], "observations": [], "members": {}, "followups": [], "summary": ""}


def _hypotheses(ep: dict, e: dict, rows: list[dict]) -> None:
    """A wrong answer on the episode's item: its tagged misconceptions, else why there
    are none, and a slip beside them. A wrong prediction or repair inside the episode
    adds only what execution tagged. An answer on an item later withdrawn (`invalid`:
    the item itself was faulty) suggests nothing about the student."""
    prim = _primary(rows)
    if prim is not None and prim["classification"] == "invalid":
        return
    p = e["payload"]
    have = {h["id"] for h in ep["hypotheses"]}
    picks = _picks(rows)
    found = [(m, "misconception") for m in picks]
    if e.get("instance_id") == ep["instance_id"]:
        if not picks:
            found.append(("outside_catalog" if p.get("misconceptions_available") else "not_diagnostic", "other"))
        found.append(("slip", "other"))
    for hid, kind in found:
        if hid not in have:
            h = {"id": hid, "kind": kind, "ref": e["id"]}
            if kind == "misconception" and len(picks) > 1:
                h["ambiguous"] = True
            ep["hypotheses"].append(h)
            have.add(hid)


def _status(p: dict) -> str:
    if p.get("reason") in INTERRUPTING:
        return "interrupted"
    if p.get("reason") == "skipped":
        return "unresolved"
    return "resolved" if p.get("how") in ("independent", "corrected", "assisted") else "unresolved"


def _append(ep: dict, o: dict) -> None:
    obs = ep["observations"]
    if o["kind"] not in KEEP and sum(1 for x in obs if x["kind"] != "omitted") >= OBSERVATIONS_MAX:
        marker = next((x for x in obs if x["kind"] == "omitted"), None)
        if marker is None:
            obs.append({"kind": "omitted", "n": 1})
        else:
            marker["n"] += 1
        return
    obs.append(o)


def _observe(ep: dict, e: dict, rows: list[dict]) -> None:
    p, kind = e["payload"], e["kind"]
    inst = e.get("instance_id")
    if inst and inst != ep["instance_id"] and p.get("item_key"):
        ep["members"][inst] = p["item_key"]
    o = {"ref": e["id"], "seq": e["seq"], "at": e.get("occurred_at")}
    if inst and inst != ep["instance_id"]:
        o["item"] = ep["members"].get(inst)                # inside the episode, on another item
    prim = _primary(rows)
    if kind in ANSWER_KINDS:
        o.update(kind={"answer_graded": "answer", "probe_answered": "prediction",
                       "repair_performed": "repair"}[kind], target=p.get("target"), choice=p.get("choice_text"),
                 outcome=p.get("outcome"), attempt=p.get("attempt_index"),
                 cls=prim["classification"] if prim else None)
        if ep["operation"] is None and p.get("operation") and inst == ep["instance_id"]:
            ep["operation"] = p["operation"]
        if ep["kc"] is None and prim is not None and inst == ep["instance_id"]:
            ep["kc"], ep["family"] = prim["kc_id"], prim["family_id"]
        if p.get("outcome") == "wrong":
            _hypotheses(ep, e, rows)
    elif kind == "help_requested":
        o.update(kind="help_requested", target=p.get("target"))
    elif kind == "help_delivered":
        o.update(kind="help", help_id=p.get("help_id"), help_kind=p.get("help_kind"),
                 content=_content(p.get("ref")), target=p.get("target"))
    elif kind == "help_shown":
        o.update(kind="help_shown", help_id=p.get("help_id"))
    elif kind == "help_declined":
        o.update(kind="declined", offered=p.get("offered"))
    elif kind == "action_executed":
        o.update(kind="decision", action=p.get("action"), rule=p.get("rule"))
    elif kind == "item_issued":
        o.update(kind="issued", item=p.get("item_key"), purpose=p.get("purpose"))
    elif kind == "item_closed":
        o.update(kind="closed", how=p.get("how"), reason=p.get("reason"))
        if inst == ep["instance_id"] and ep["status"] == "open":
            ep["status"] = _status(p)
            ep["closed_seq"], ep["closed_at"] = e["seq"], e.get("occurred_at")
    elif kind == "skipped":
        o.update(kind="skipped", target=p.get("target"))
    elif kind in ("paused", "resumed"):
        o.update(kind=kind)
    else:
        return                       # shown / prepared / navigated: nothing a planner needs
    _append(ep, o)


def _base(ep: dict) -> str:
    """What happened, from the record (a fixed template)."""
    t = ep["trigger"]
    name = task_name(ep["item_key"]) or "an item"
    if t["kind"] in ANSWER_KINDS and t.get("outcome") == "wrong":
        start = f"{name}: first wrong answer {t['choice']!r}" if t.get("choice") else f"{name}: a wrong answer"
    else:
        start = f"{name}: asked for help before a wrong answer"
    obs = ep["observations"]
    parts = []
    preds = [o for o in obs if o["kind"] == "prediction"]
    if preds:
        right = sum(o.get("outcome") == "correct" for o in preds)
        parts.append(f"predictions {right} right, {len(preds) - right} not")
    helps = [o["content"] for o in obs if o["kind"] == "help"]
    parts.append(f"help: {', '.join(helps)}" if helps else "no help")
    if any(o["kind"] == "repair" for o in obs):
        parts.append("repaired the diagram")
    if any(o["kind"] == "declined" for o in obs):
        parts.append("declined an offered hint")
    end = {"open": "still open", "unresolved": "not solved", "interrupted": "stopped before it was finished",
           "resolved": "solved with help" if helps else "solved on a later try"}[ep["status"]]
    out = f"{start}; {'; '.join(parts)}; {end}."
    hyp = [h["id"] for h in ep["hypotheses"]]
    if hyp:
        out += f" Possible explanations, not confirmed: {', '.join(hyp)}."
    return out


def _later(followups: list[dict], recurred: bool) -> str:
    if not followups:
        return ""
    said = [f"{f['kind']} {SAY.get(f['class'], f['class'])} on {task_name(f['item_key'])} ({_date(f['at'])})"
            for f in followups]
    return f" Later: {'; '.join(said)}." + (" The mistake came back after it was solved." if recurred else "")


def _short(ep: dict) -> dict:
    """A closed episode in the profile: what later answers need to refer back to it."""
    return {"id": ep["id"], "instance_id": ep["instance_id"], "family": ep["family"], "kc": ep["kc"],
            "operation": ep["operation"], "status": ep["status"], "closed_at": ep["closed_at"], "seq": ep["closed_seq"],
            "mids": [h["id"] for h in ep["hypotheses"] if h["kind"] == "misconception"],
            "helps": [o["help_id"] for o in ep["observations"] if o["kind"] == "help"],
            "followups": ep["followups"], "recurred": ep["recurred"], "base": _base(ep)}


def _tells(f: dict) -> bool:
    """Does a later answer say something about the episode: on their own on a new question, or the
    mistake again?"""
    return f["class"] in projection.INDEPENDENT or f["kind"] == "recurrence"


def _trimmed(followups: list[dict]) -> list[dict]:
    """Everything that tells something, and the last few of the rest."""
    rest = [f for f in followups if not _tells(f)][-FOLLOWUP_MAX:]
    return [f for f in followups if _tells(f) or f in rest]


def _waits(c: dict) -> bool:
    """Has nobody seen this skill right on their own in another operation since?"""
    return c["kc"] is not None and not any(f["class"] == "independent_correct" and f["operation"] != c["operation"]
                                           for f in c["followups"])


def _final(closed: dict[str, dict], now: str | None) -> list[str]:
    """The closed episodes that take no more followups. One more per skill stays than the numbers
    allow, so what is kept with the profile is bounded by the skills there are."""
    last: dict[str, tuple] = {}
    for cid, c in closed.items():
        if _waits(c):
            last[c["kc"]] = max(last.get(c["kc"], (0, "")), (c["seq"], cid))
    stay = {cid for _, cid in last.values()}
    return [cid for cid, c in closed.items()
            if sum(map(_tells, c["followups"])) >= FOLLOWUP_MAX
            or cid not in stay and (len(c["followups"]) >= FOLLOWUP_MAX or _days(c["closed_at"], now) > FOLLOWUP_DAYS)]


def _step(st: dict, e: dict, rows: list[dict]) -> list[tuple]:
    """One fact. Returns the episode updates it causes: ('full', episode),
    ('later', id, {followups, recurred, summary}) or ('append', id, observation)."""
    if e["seq"] != st["last_seq"] + 1:
        raise MemoryError_(f"fact seq {e['seq']} after {st['last_seq']}: a duplicate or a gap")
    out: list[tuple] = []
    kind, p = e["kind"], e["payload"]
    eid = e.get("episode_id")
    if eid and eid not in st["closed"]:
        ep = st["open"].get(eid)
        if ep is None:
            ep = st["open"][eid] = _new(e, rows)
        _observe(ep, e, rows)
        ep["summary"] = _base(ep)
        out.append(("full", copy.deepcopy(ep)))
        if ep["status"] != "open":
            st["closed"][eid] = _short(st["open"].pop(eid))
    elif kind == "help_shown":
        # confirmed after its item closed (the page was slow): added to the closed episode
        hid = p.get("help_id")
        cid = next((c for c in sorted(st["closed"]) if hid in st["closed"][c]["helps"]), None)
        if cid is not None:
            out.append(("append", cid, {"ref": e["id"], "seq": e["seq"], "at": e.get("occurred_at"),
                                        "kind": "help_shown", "help_id": hid}))
    prim = _primary(rows)
    if (kind in ANSWER_KINDS and prim is not None and prim["classification"] != "invalid"
            and p.get("attempt_index") == 1):
        picks = set(_picks(rows))
        for cid in sorted(st["closed"]):
            c = st["closed"][cid]
            if c["instance_id"] == e.get("instance_id"):
                continue
            same_mistake = sorted(picks & set(c["mids"]))
            same_family = c["family"] is not None and c["family"] == prim["family_id"]
            same_kc = c["kc"] is not None and c["kc"] == prim["kc_id"]
            if not (same_family or same_mistake or same_kc):
                continue
            failed = prim["classification"] in FAILED_FIRST
            if same_mistake or (same_family and failed):
                how = "recurrence" if c["status"] == "resolved" else "retest"
            else:
                how = "retest" if same_family else "transfer"
            link = {"ref": e["id"], "seq": e["seq"], "at": e.get("occurred_at"), "item_key": p.get("item_key"),
                    "operation": p.get("operation"), "target": p.get("target"), "class": prim["classification"],
                    "kind": how, "misconceptions": same_mistake}
            c["followups"] = _trimmed([*c["followups"], link])
            c["recurred"] = c["recurred"] or how == "recurrence"
            out.append(("later", cid, {"followups": copy.deepcopy(c["followups"]), "recurred": c["recurred"],
                                       "summary": c["base"] + _later(c["followups"], c["recurred"])}))
    for cid in _final(st["closed"], e.get("occurred_at")):
        del st["closed"][cid]                        # final from here on
    st["last_seq"] = e["seq"]
    return out


def group_rows(rows: list[dict]) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["event_id"], []).append(r)
    return by


def fold(events: list[dict], rows_by_event: dict[str, list[dict]], state: dict | None = None
         ) -> tuple[dict, list[tuple]]:
    st = copy.deepcopy(state) if state is not None else empty()
    if st.get("version") != version():
        raise MemoryError_(f"memory state is {st.get('version')}, this code is {version()}")
    updates: list[tuple] = []
    for e in events:
        updates += _step(st, e, rows_by_event.get(e["id"], []))
    return st, updates


def merge(store: dict[str, dict], updates: list[tuple]) -> dict[str, dict]:
    """Apply a fold's updates to {episode id: episode}."""
    for u in updates:
        if u[0] == "full":
            store[u[1]["id"]] = copy.deepcopy(u[1])
        elif u[1] not in store:
            continue
        elif u[0] == "later":
            store[u[1]].update(copy.deepcopy(u[2]))
        else:
            store[u[1]]["observations"].append(copy.deepcopy(u[2]))
    return store


def episodes_of(events: list[dict], rows: list[dict]) -> dict[str, dict]:
    """Every episode as of the last of these facts (pure)."""
    return merge({}, fold(events, group_rows(rows))[1])


# ── on the database ────────────────────────────────────────────────────────────

def state_of(profile: LearnerProfile) -> dict:
    ms = profile.memory_state
    return copy.deepcopy(ms) if ms and ms.get("version") == version() else empty()


def _evidence_rows(db: Session, event_ids: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(event_ids), 500):
        rows = projection.holding(db.execute(select(LearningEvidence).where(
            LearningEvidence.event_id.in_(event_ids[i:i + 500]),
            LearningEvidence.source_version.in_(projection.row_versions()))).scalars())
        out += [{"event_id": r.event_id, "seq": r.seq, "kc_id": r.kc_id, "target_id": r.target_id,
                 "family_id": r.family_id, "misconception_id": r.misconception_id,
                 "classification": r.classification, "is_primary": r.is_primary} for r in rows]
    return out


def _dt(at: str | None) -> datetime | None:
    return datetime.fromisoformat(at) if at else None


COLUMNS = {"run_id": "run_id", "instance_id": "instance_id", "item_key": "item_key", "operation": "operation",
           "target": "target_id", "kc": "kc_id", "family": "family_id", "status": "status", "recurred": "recurred",
           "opened_seq": "opened_seq", "closed_seq": "closed_seq", "trigger": "trigger",
           "hypotheses": "hypotheses", "observations": "observations", "followups": "followups",
           "summary": "summary"}


def _write(db: Session, profile: LearnerProfile, updates: list[tuple]) -> None:
    """The fold's updates onto the rows. Every fact about an open episode is one update,
    so a request with several facts (a wrong answer and the teacher's offer) updates one
    new episode several times: the rows made here are kept in hand, because the app's
    session does not autoflush and db.get would not find a row added a moment ago."""
    made: dict[str, LearningEpisode] = {}
    for u in updates:
        eid = u[1]["id"] if u[0] == "full" else u[1]
        row = made.get(eid) or db.get(LearningEpisode, eid)
        if u[0] == "full":
            ep = u[1]
            if row is None:
                row = LearningEpisode(id=ep["id"], user_id=profile.user_id, module_id=profile.module_id,
                                      scope=profile.scope)
                db.add(row)
            made[eid] = row
            for k, col in COLUMNS.items():
                setattr(row, col, copy.deepcopy(ep[k]))
            row.opened_at, row.closed_at = _dt(ep["opened_at"]), _dt(ep["closed_at"])
        elif row is None:
            raise MemoryError_(f"episode {u[1]} is not stored")
        elif u[0] == "later":
            row.followups, row.recurred, row.summary = copy.deepcopy(u[2]["followups"]), u[2]["recurred"], u[2]["summary"]
        else:
            row.observations = list(row.observations or []) + [copy.deepcopy(u[2])]
        row.source_version = version()
        row.updated_at = datetime.utcnow()


def apply(db: Session, profile: LearnerProfile) -> list[tuple]:
    """Fold the facts this profile's memory has not seen (after projection.apply, on
    the same locked profile, in the same transaction). Another memory or projection
    version, or a correction (`evidence_invalidated`: the answers it names now count
    for nothing, and an episode's trigger and hypotheses were read from them), or a
    profile confirmed late (answers since it was read are not on their own), starts
    again from the first fact. Folding from the first fact reads the evidence as a full
    replay classes it (rows written before a correction keep their old class, see
    projection), rewrites the episodes it finds again in place (a model retelling stays
    beside its episode and is used only while its basis still matches) and removes the
    profile's episodes it no longer finds."""
    db.flush()
    st = state_of(profile)
    events = projection.events_after(db, profile, st["last_seq"])
    if not events:
        return []
    if events[0]["seq"] != 1 and any(e["kind"] in projection.REREAD for e in events):
        st, events = empty(), projection.events_after(db, profile, 0)
    if events[0]["seq"] == 1:
        rows = projection.fold(events)[1]
    else:
        rows = _evidence_rows(db, [e["id"] for e in events])
    st, updates = fold(events, group_rows(rows), st)
    if events[0]["seq"] == 1:
        mine = [LearningEpisode.user_id == profile.user_id, LearningEpisode.module_id == profile.module_id,
                LearningEpisode.scope == profile.scope]
        keep = sorted({u[1]["id"] for u in updates if u[0] == "full"})
        if keep:
            mine.append(LearningEpisode.id.not_in(keep))
        db.execute(delete(LearningEpisode).where(*mine))
        db.flush()
    _write(db, profile, updates)
    profile.memory_state = st
    return updates


def as_dict(row: LearningEpisode) -> dict:
    out = {k: copy.deepcopy(getattr(row, col)) for k, col in COLUMNS.items()}
    out.update(id=row.id, opened_at=row.opened_at.isoformat() if row.opened_at else None,
               closed_at=row.closed_at.isoformat() if row.closed_at else None)
    return out


def _comparable(ep: dict) -> dict:
    return {k: ep[k] for k in ("id", "opened_at", "closed_at", *COLUMNS)}


def rebuild(db: Session, profile: LearnerProfile) -> tuple[dict, dict[str, dict]]:
    events = projection.events_after(db, profile, 0)
    _, rows = projection.fold(events)
    st, updates = fold(events, group_rows(rows))
    return st, merge({}, updates)


def check(db: Session, profile: LearnerProfile) -> dict:
    """Stored episodes and the memory checkpoint against a full replay of the facts."""
    st, eps = rebuild(db, profile)
    rebuilt = {k: _comparable(v) for k, v in eps.items()}
    stored = {r.id: _comparable(as_dict(r)) for r in db.execute(select(LearningEpisode).where(
        LearningEpisode.user_id == profile.user_id, LearningEpisode.module_id == profile.module_id,
        LearningEpisode.scope == profile.scope)).scalars()}
    return {"state_equal": state_of(profile) == st, "episodes": len(rebuilt),
            "missing": sorted(set(rebuilt) - set(stored)), "extra": sorted(set(stored) - set(rebuilt)),
            "different": sorted(k for k in set(rebuilt) & set(stored) if rebuilt[k] != stored[k])}


# ── the planner's context ──────────────────────────────────────────────────────

def serialize(obj) -> str:
    """The context as sent to a model: compact JSON, in the order it was built."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


def digest(obj) -> str:
    return hashlib.sha1(serialize(obj).encode()).hexdigest()[:16]


def _tokens(obj) -> int:
    return (len(serialize(obj)) + 3) // 4


def _kc_view(k: str, kcs: dict) -> dict:
    v = kcs.get(k)
    name = catalog.kcs().get(k, {}).get("name")
    if not v or not v["samples"]:
        return {"kc": k, "name": name, "status": "unknown", "touched": (v or {}).get("touched", 0)}
    return {"kc": k, "name": name, "status": v["status"], "n_independent_families": v["families"], "s": v["s"],
            "f": v["f"], "alpha": v["alpha"], "beta": v["beta"], "counter_evidence": len(v["counter"]),
            "last_independent": _date(v["last_independent_at"])}


ONE_MORE = "One more answer on their own in another kind of question"


def _open_question(ep: dict, skill: dict | None = None) -> str | None:
    """What this episode leaves unanswered (doc 5.2's example: 'No independent test on
    another operation'), from its status and followups. `skill`: what every answer on its skill adds
    up to (tally.py). The planner reads the same there as in Mira's next steps: an episode is
    settled when later answers of their own closed what was open, and not before."""
    if ep["status"] == "open":
        return "still on screen"
    if skill is not None and skill["open"] is None and any(r["seq"] > ep["opened_seq"] for r in skill["right"]):
        return None
    return _own_question(ep) or (ONE_MORE if skill is not None and skill["open"] is not None else None)


def _own_question(ep: dict) -> str | None:
    if ep["status"] == "interrupted":
        return "stopped before the item was finished"
    if ep["status"] == "unresolved":
        return "the item was not solved"
    if ep["recurred"]:
        return "the mistake came back after it was solved"
    elsewhere = {f.get("operation") for f in ep["followups"] if f["class"] == "independent_correct"}
    if not elsewhere - {ep["operation"]}:
        return "No independent test on another operation"
    return None


def basis(ep: dict) -> str:
    """What a model summary of this episode read: when this changes, the summary is stale."""
    return digest({"status": ep["status"], "obs": [o.get("ref") for o in ep["observations"]],
                   "hyp": [h["id"] for h in ep["hypotheses"]], "later": [f["ref"] for f in ep["followups"]]})


def _episode_view(ep: dict, alias: str, why: str, model_summaries: dict, skill: dict | None = None) -> dict:
    obs = ep["observations"]
    shown = {o.get("help_id") for o in obs if o["kind"] == "help_shown"}
    helps = [o for o in obs if o["kind"] == "help"]
    observed = [o["content"] for o in helps if o.get("help_id") in shown]
    observed += [task_name(o.get("item")) or "repair" for o in obs if o["kind"] == "repair"]
    ms = model_summaries.get(ep["id"])
    use_model = bool(ms and ms.get("status") == "ok" and ms.get("basis") == basis(ep))
    return {"id": alias, "why": why, "kc": ep["kc"], "family": ep["family"], "task": task_name(ep["item_key"]),
            "operation": ep["operation"], "status": ep["status"], "recurred": ep["recurred"],
            "opened": _date(ep["opened_at"]),
            "trigger": {"target": ep["trigger"]["target"], "result": ep["trigger"]["class"],
                        "choice": ep["trigger"]["choice"]},
            "hypotheses": [h["id"] for h in ep["hypotheses"]],
            "observed_help": observed,
            "unconfirmed_help": [o["content"] for o in helps if o.get("help_id") not in shown],
            "declined_help": any(o["kind"] == "declined" for o in obs),
            "followups": [{"kind": f["kind"], "task": task_name(f["item_key"]), "result": f["class"],
                           "at": _date(f["at"])} for f in ep["followups"]],
            "unresolved": _open_question(ep, skill),
            "summary": ms["text"] if use_model else ep["summary"], "summary_by": "model" if use_model else "template"}


def _fact_result(r: dict, e: dict) -> str:
    if r["classification"] == "diagnostic":
        return f"{e['payload'].get('outcome') or 'unsure'}_prediction"
    return r["classification"]


# ── how an idea is explained next (TA6.6): one loop for every idea (concepts.TOPICS) ─────────────────

HOW_VERSION = "hw2"                      # hw2: every idea; a skill is looked at only where its questions are about the idea
REACTIONS = ("still_confused", "reports_understanding", "unknown")
# An idea that Mira explains is not a skill that is assessed. This says only whose answers, given alone, may speak for an
# idea: idea -> {skill: the kinds of question that are about it, or None for all of them}. DRAFT, no teacher has read it.
# An idea that is missing here (null, list, reach, place, keep) has no such question: what they said is all there is.
MEASURED_BY: dict[str, dict[str, frozenset[str] | None]] = {
    "pointer": {"KC02": None}, "node": {"KC01": None}, "link": {"KC03": None}, "walk": {"KC05": None},
    "alias": {"KC02": frozenset({"predict.copied_place", "predict.other_name_stays"})},
    "before": {"KC06": frozenset({"walk.stop_before_index", "walk.stop_before_last", "choose.stop_before_the_removed"})},
    "save": {"KC07": frozenset({"remove.save_old_head", "remove.save_target", "free.save_next_then_free", "choose.save_before_free"})},
    "order": {"KC07": frozenset({"order.insertAtHead", "order.removeAtHead", "order.deleteEntireList", "find.head_insert_order", "predict.order_overwrite"})},
    "head": {"KC08": frozenset({"insert.move_head"}), "KC09": frozenset({"remove.advance_head"})},
    "free": {"KC09": frozenset({"remove.free_saved", "free.clear_head"})},
    "base": {"KC10": frozenset({"sort.base_case"})},
    "cycle": {"KC11": frozenset({"cycle.start", "cycle.loop", "cycle.result", "order.detectCycle"})},
    "halves": {"KC11": frozenset({"sort.split_start", "sort.find_middle"})},
    "dummy": {"KC11": frozenset({"merge.dummy_head", "merge.result"})},
    "merge": {"KC11": frozenset({"merge.loop", "order.mergeSortedLists"}), "KC12": frozenset({"merge.attach_rest"})},
}


def measures(row: dict, topic: str) -> bool:
    """Is this answer about the idea, so that it may say how the idea goes on without her?"""
    skills = MEASURED_BY.get(topic, {})
    return row["kc_id"] in skills and (skills[row["kc_id"]] is None or row["family_id"] in skills[row["kc_id"]])


def what_explaining_did(events: list[dict], topic: str, *, as_of_seq: int, withdrawn=()) -> dict:
    """What this learner's record says about explaining this idea, from facts up to `as_of_seq` and without
    questions found faulty. Three things that are never added up:
      said     what they said of each explanation (`explanation_feedback`), the latest for each way
      right, missed   their latest first try on a new question about the idea (`measures`), without help, that
               was right; and their latest miss without help. Neither says which explanation caused it.
               None for an idea that no question measures
      each of these with `later`: a day or more after the last explanation they spoke of"""
    seen = [e for e in events if e["seq"] <= as_of_seq]
    purpose = {e["instance_id"]: e["payload"].get("purpose") for e in seen if e["kind"] in ("item_issued", "candidate_prepared") and e.get("instance_id")}
    seen = [e for e in seen if (purpose.get(e.get("instance_id")) or e["payload"].get("purpose")) not in HIDDEN_PURPOSES]
    gone = projection.invalidated([e for e in events if e["seq"] <= as_of_seq]) | set(withdrawn)
    each: dict[tuple, dict] = {}
    for e in seen:
        p = e["payload"]
        if e["kind"] != "explanation_feedback" or p.get("topic") != topic or e.get("instance_id") in gone:
            continue
        key = (e.get("run_id"), e.get("instance_id"), (p.get("source") or {}).get("revision"))
        if key in each and p["reaction"] == "unknown":       # nothing said takes nothing back
            continue
        each[key] = {"ref": e["id"], "seq": e["seq"], "at": e.get("occurred_at"), "instance": e.get("instance_id"),
                     "method": p["method"], "reaction": p["reaction"], "numbers": list(p.get("numbers") or [])}
    all_ = sorted(each.values(), key=lambda x: x["seq"])
    seq, at = ({e["id"]: e[k] for e in seen} for k in ("seq", "occurred_at"))
    rows = projection.fold([dict(e, seq=i + 1, episode_id=None) for i, e in enumerate(seen)],
                           state={**projection.empty(), "invalid": sorted(gone)})[1]

    def last(classes) -> dict | None:
        r = next((r for r in reversed(rows) if r["is_primary"] and measures(r, topic) and r["classification"] in classes), None)
        if r is None:
            return None
        return {"ref": r["event_id"], "seq": seq[r["event_id"]], "instance": r["instance_id"],
                "later": bool(all_) and projection._seconds(all_[-1]["at"], at[r["event_id"]]) >= projection.RETEST_AFTER_S}
    return {"all": all_, "said": {x["method"]: x for x in all_}, "right": last({"independent_correct"}), "missed": last(FAILED_FIRST)}


def how_to_explain(events: list[dict], topic: str, *, as_of_seq: int, here: str, possible=(), used=(), lost: bool = False,
                   withdrawn=()) -> dict | None:
    """How to explain an idea to this learner now, from what explaining it did before (pure). None when no
    earlier exercise says anything about it, or no explanation has failed: then she teaches as always.
    `here`: the exercise on screen; `possible`: the ways it can be explained there; `used`: the ways
    already used on it; `lost`: they say they are lost now.
      a new question on the idea right at first try, without help, since they last were confused
                                          -> less help: what it is in a sentence, and they look themselves
      an explanation had left them confused -> the way that was clear to them, whichever it was (a new
                                             example, a picture ...); their own list where nobody knows of
                                             one, or where they missed a question on the idea since; and
                                             never a way that had failed
    That something came right later never counts for the explanation before it: one success cannot say
    what caused it. It only says that less help may be enough."""
    did = what_explaining_did(events, topic, as_of_seq=as_of_seq, withdrawn=withdrawn)
    if not any(x["instance"] != here for x in did["all"]):
        return None
    said, right, missed = did["said"], did["right"], did["missed"]
    failed = {m for m, x in said.items() if x["reaction"] == "still_confused"}
    confused_at = max([x["seq"] for x in did["all"] if x["reaction"] == "still_confused"], default=0)
    example = said.get("example")
    level, clear = "full", None
    if right and not lost and "definition" not in used and right["instance"] != here and right["seq"] > max(confused_at, (missed or {}).get("seq", 0)):
        method, because, rests, level = "definition", "right_on_their_own", [right], "light"
    elif not failed:
        return None
    else:
        clear = max((m for m, x in said.items() if x["reaction"] == "reports_understanding" and m != "definition"), key=lambda m: said[m]["seq"], default=None)
        since = clear is not None and missed is not None and missed["seq"] > said[clear]["seq"]
        others = [m for m in ("board", "contrast", "picture", "example") if m != clear]
        order = [*others, clear] if since else [clear, *others]
        method = next((m for m in order if m in possible and m not in used and m not in failed), None)
        if method is None:
            return None
        because = ("missed_since" if since else "was_clear" if method == clear else "was_clear_used" if clear else
                   "example_did_not_help" if "example" in failed else "example_unknown")
        rests = [*sorted((x for m, x in said.items() if m in failed or m in (clear, "example")), key=lambda x: x["seq"]), *([missed] if since else [])]
    return {"version": HOW_VERSION, "topic": topic, "method": method, "level": level, "because": because, "clear": clear, "evidence": [x["ref"] for x in rests],
            "instances": sorted({x["instance"] for x in rests}), "numbers": list(example["numbers"]) if example else [],
            "record": {"said": {m: x["reaction"] for m, x in sorted(said.items())},
                       **{k: None if x is None else "a_day_later" if x["later"] else "within_a_day" for k, x in (("right_on_their_own", right), ("missed_on_their_own", missed))}}}


def assemble(events: list[dict], *, as_of_seq: int, since_seq: int = 0, run: dict | None = None,
             goal: str | None = None, mode: str = "structured", budget: int | None = None,
             chat: list[dict] | tuple = (), candidates: list | tuple = (), allowed_actions: list | tuple = (),
             episodes_enabled: bool = True, model_summaries: dict | None = None, key: dict | None = None,
             withdrawn=()) -> dict:
    """The planner's context from one student's facts (module and scope already
    chosen). Pure: the same input gives the same context and trace."""
    if mode not in MODES:
        raise ValueError(f"memory mode {mode!r}")
    budget = budget or LIMITS["tokens"]
    model_summaries = model_summaries or {}
    filtered: Counter = Counter()
    purpose_of = {e["instance_id"]: e["payload"].get("purpose") for e in events
                  if e["kind"] in ("item_issued", "candidate_prepared") and e.get("instance_id")}
    first_of: dict[str, str] = {}
    for e in events:
        if e.get("episode_id"):
            first_of.setdefault(e["episode_id"], e["id"])
    visible = []
    for e in events:
        if e["seq"] > as_of_seq:
            filtered["after_as_of"] += 1
        elif e["seq"] <= since_seq:
            filtered["before_epoch"] += 1
        elif (purpose_of.get(e.get("instance_id")) or e["payload"].get("purpose")) in HIDDEN_PURPOSES:
            filtered["hidden_item"] += 1
        elif mode != "structured" and (run is None or e.get("run_id") != run.get("run_id")):
            filtered["not_this_run"] += 1
        else:
            visible.append(e)
    seen = {e["id"] for e in visible}
    folded = []
    for i, e in enumerate(visible):
        if e.get("episode_id") and first_of[e["episode_id"]] not in seen:
            e = dict(e, episode_id=None)           # its episode began outside what may be read
            filtered["episode_outside"] += 1
        folded.append(dict(e, seq=i + 1))           # the folds count 1..n
    by_id = {e["id"]: e for e in visible}
    # A correction is the server's word about a question, not evidence about the student: it
    # counts for every answer that may be read here, whichever run holds it (one correction can
    # name questions of several) and on whichever side of an epoch's start. Never one made later,
    # but for who asks what a later one would have changed (`withdrawn`).
    gone = projection.invalidated([e for e in events if e["seq"] <= as_of_seq]) | set(withdrawn)
    state, rows = projection.fold(folded, state={**projection.empty(), "invalid": sorted(gone)})
    with_episodes = mode == "structured" and episodes_enabled
    store = merge({}, fold(folded, group_rows(rows))[1]) if with_episodes else {}
    kcs, kc_cat = state["kcs"], catalog.kcs()

    current = None
    if run and run.get("item_key"):
        sm = catalog.target_map(run["item_key"], run.get("target"), step=run.get("step")) if run.get("target") else None
        current = {"task": task_name(run["item_key"]), "purpose": run.get("purpose"), "target": run.get("target"),
                   "kc": sm.kc if sm else None, "family": sm.family if sm else None, "screen": run.get("screen")}
    if goal is None and current is not None:
        goal = current["kc"]
    if goal is None:
        last_fail = next((r for r in reversed(rows) if r["is_primary"] and r["classification"] in FAILED_FIRST), None)
        goal = last_fail["kc_id"] if last_fail else None
    prereqs = list((kc_cat.get(goal) or {}).get("prerequisite_ids") or []) if goal else []
    in_scope = [goal, *prereqs] if goal else []
    excluded: list[dict] = []
    aliases: dict[str, str] = {}

    # episodes: the same skill, family or misconception; first what is still open, unresolved or
    # recurred before the rest, then the latest, then one from another operation; one per family; then
    # direct prerequisites
    skills = state["whole"]["skills"]
    unresolved_m = sorted(m for m, v in state["misconceptions"].items() if v["status"] in ("suspected", "active"))

    def prio(ep):
        if _open_question(ep, skills.get(ep["kc"])) is None:
            return 2                                                 # settled since, however it ended itself
        return 0 if (ep["status"] != "resolved" or ep["recurred"]) else 1

    def ranked(pool):
        return sorted(pool, key=lambda ep: (prio(ep), -ep["opened_seq"], ep["id"]))
    near = ranked([ep for ep in store.values()
                   if (goal is not None and ep["kc"] == goal)
                   or (current is not None and current["family"] is not None and ep["family"] == current["family"])
                   or {h["id"] for h in ep["hypotheses"]} & set(unresolved_m)])
    far = ranked([ep for ep in store.values() if ep["kc"] in prereqs and ep not in near])
    picked: list[tuple[dict, str]] = []

    def take(ep, why):
        if ep is None or len(picked) >= LIMITS["episodes"] or any(ep is q for q, _ in picked):
            return
        if ep["family"] in {q["family"] for q, _ in picked}:
            return
        picked.append((ep, why))
    take(next((ep for ep in near if prio(ep) == 0), None), "unresolved_or_recurred")
    later = next((ep for ep in near if prio(ep) > 0), None)
    take(later, None if later is None else "still_open" if prio(later) == 1 else
         "latest_resolved" if later["status"] == "resolved" else "settled_since")
    take(next((ep for ep in near if ep["operation"] not in {q["operation"] for q, _ in picked}), None),
         "other_operation")
    for ep in near:
        take(ep, "same_skill")
    for ep in far:
        take(ep, "prerequisite")
    chosen = {q["id"] for q, _ in picked}
    families = {q["family"] for q, _ in picked}
    excluded += [{"ref": ep["id"], "reason": "same_family" if ep["family"] in families else "limit"}
                 for ep in near + far if ep["id"] not in chosen]
    if not with_episodes and mode == "structured":
        filtered["episodes_off"] += 1
    episode_facts = {o.get("ref") for q, _ in picked for o in q["observations"]} | \
                    {q["trigger"]["ref"] for q, _ in picked}

    # facts: the goal and its prerequisites, and what happened inside the chosen episodes;
    # newest first, one success per family, never without the latest counter-evidence. A
    # repair on the diagram is guided work, not evidence: its episode lists it as help seen.
    prim = [r for r in rows if r["is_primary"] and r["classification"] != "guided"
            and (r["kc_id"] in in_scope or r["event_id"] in episode_facts)]
    prim.sort(key=lambda r: -r["seq"])
    counter = next((r for r in prim if r["kc_id"] == goal and r["classification"] in COUNTER), None)
    keep, success_families = [], set()
    for r in prim:
        if r["classification"] in SUCCESS:
            if (r["kc_id"], r["family_id"]) in success_families:
                excluded.append({"ref": r["event_id"], "reason": "repeated_success"})
                continue
            success_families.add((r["kc_id"], r["family_id"]))
        keep.append(r)
    if len(keep) > LIMITS["facts"]:
        head = keep[:LIMITS["facts"]]
        if counter is not None and counter not in head:
            head[-1] = counter
        excluded += [{"ref": r["event_id"], "reason": "older"} for r in keep if r not in head]
        keep = head
    keep.sort(key=lambda r: r["seq"])
    facts = []
    for i, r in enumerate(keep, 1):
        e = by_id[r["event_id"]]
        aliases[f"E{i}"] = r["event_id"]
        facts.append({"id": f"E{i}", "at": _date(e.get("occurred_at")), "task": task_name(e["payload"].get("item_key")),
                      "target": r["target_id"], "kc": r["kc_id"], "family": r["family_id"],
                      "result": _fact_result(r, e), "counter_evidence": r is counter})
    episodes = []
    for i, (ep, why) in enumerate(picked, 1):
        aliases[f"EP{i}"] = ep["id"]
        episodes.append(_episode_view(ep, f"EP{i}", why, model_summaries, skills.get(ep["kc"])))

    ms = []
    order = {"active": 0, "suspected": 1, "countered": 2}
    for m, v in sorted(state["misconceptions"].items(), key=lambda kv: (order.get(kv[1]["status"], 9), kv[0])):
        if v["status"] in order and len(ms) < LIMITS["misconceptions"]:
            ms.append({"id": m, "kc": catalog.link_of(m), "status": v["status"], "picked_on_items": len(v["support"]),
                       "strong_counters": sum(c["strong"] for c in v["counter"]), "recurrence": v["recurrence"]})
    gaps = [f"no_evidence:{k}" for k in in_scope if not (kcs.get(k) or {}).get("samples")]
    if goal and (kcs.get(goal) or {}).get("s", 0) < 2:
        gaps.append("independent_transfer")
    gaps += [f"disconfirm:{m}" for m in unresolved_m]

    placed = placement_first.observed(visible, gone)
    context_version = CONTEXT_PLACED if placed else CONTEXT_VERSION
    ctx = {"context_version": context_version, "memory": mode, "as_of_seq": as_of_seq, "goal_kc": goal,
           "current": current,
           "sources": {"facts": "all_runs" if mode == "structured" else "this_run",
                       "episodes": "included" if with_episodes else ("off" if mode == "structured" else "not_included"),
                       "chat": "included" if mode == "chat" else "not_included"},
           "state": {"goal": _kc_view(goal, kcs) if goal else None,
                     "prerequisites": [_kc_view(k, kcs) for k in prereqs]},
           "facts": facts, "episodes": episodes, "misconceptions": ms, "gaps": gaps,
           "preferences": {"auto_help": "declined" if (run or {}).get("declined") else "allowed"},
           "allowed_actions": sorted(allowed_actions), "candidates": list(candidates)[:LIMITS["candidates"]]}
    if placed:
        ctx["placement"] = placed
        key = dict(key, context_version=context_version) if key else key
    if mode == "chat":
        ctx["chat_memory"] = [dict(c, untrusted=True) for c in list(chat)[:LIMITS["chat"]]]

    # the budget: repeated successes, then old narratives, then the chat, then episodes as bare
    # references, then older facts; never the latest counter-evidence, the help preference, the
    # task, the goal, the gaps or the candidates
    truncated = False

    def over():
        return _tokens(ctx) > budget

    def drop_fact(f):
        nonlocal truncated
        ctx["facts"].remove(f)
        excluded.append({"ref": aliases[f["id"]], "reason": "budget"})
        truncated = True
    for f in [f for f in ctx["facts"] if f["result"] in SUCCESS]:
        if not over():
            break
        drop_fact(f)
    for ep in reversed(ctx["episodes"]):
        if not over():
            break
        if ep.pop("summary", None) is not None:
            ep.pop("summary_by", None)
            truncated = True
    if over() and ctx.get("chat_memory"):
        ctx["chat_memory"] = []
        truncated = True
    for i in reversed(range(len(ctx["episodes"]))):
        if not over():
            break
        ep = ctx["episodes"][i]
        ctx["episodes"][i] = {k: ep[k] for k in ("id", "kc", "status", "recurred", "hypotheses")}
        truncated = True
    for f in [f for f in ctx["facts"] if not f["counter_evidence"]]:
        if not over():
            break
        drop_fact(f)
    while over() and ctx["episodes"]:
        ep = ctx["episodes"].pop()
        excluded.append({"ref": aliases[ep["id"]], "reason": "budget"})
        truncated = True
    kept = {f["id"] for f in ctx["facts"]} | {ep["id"] for ep in ctx["episodes"]}
    aliases = {a: ref for a, ref in aliases.items() if a in kept}
    trace = {"context_version": context_version, "memory_version": version(), "as_of_seq": as_of_seq,
             "since_seq": since_seq, "mode": mode, "included_ids": list(aliases.values()), "aliases": aliases,
             "excluded_reasons": excluded, "filtered": dict(sorted(filtered.items())), "truncated": truncated,
             "tokens": _tokens(ctx), "budget": budget, "fallback": over(), "digest": digest(ctx), "key": key or {}}
    return {"context": ctx, "trace": trace}


def facts_of(db: Session, user_id: str, *, module_id: str = "singly", scope: str = DEFAULT_SCOPE) -> list[dict]:
    """One learner's facts, in order, as the folds read them."""
    return [projection.as_event(r) for r in db.execute(
        select(TeachingEvent).where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
                                    TeachingEvent.scope == scope).order_by(TeachingEvent.seq)).scalars()]


def build_context(db: Session, user_id: str, *, module_id: str = "singly", scope: str = DEFAULT_SCOPE,
                  run_id: str | None = None, goal: str | None = None, as_of_seq: int | None = None,
                  budget: int | None = None, mode: str = "structured", since_seq: int = 0,
                  candidates: list | tuple = (), policy_version: str | None = None, on_screen: bool = False,
                  withdrawn=()) -> dict:
    """The planner's context for the student the server authenticated (`user_id`
    comes from the request's identity, never from its body). Nothing is cached: a
    deletion, a withdrawal, another account or a new plan can never be answered
    from an older copy. `on_screen`: the run stands where it stood at `as_of_seq`.
    `withdrawn`: questions found faulty after that, left out as well (decisions.still_reads)."""
    from ...config import settings
    from ...models.teaching import TeachingInstance
    from ...models.tutor_conversation import TutorConversation
    from . import grading
    from .orchestrator import actions as screen_actions
    if mode not in MODES:
        raise ValueError(f"memory mode {mode!r}")
    profile = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == user_id,
                                                      LearnerProfile.module_id == module_id,
                                                      LearnerProfile.scope == scope)).scalar_one_or_none()
    last = profile.last_seq if profile else 0
    as_of = last if as_of_seq is None else max(0, min(as_of_seq, last))
    events = [projection.as_event(r) for r in db.execute(
        select(TeachingEvent).where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
                                    TeachingEvent.scope == scope, TeachingEvent.seq <= as_of)
        .order_by(TeachingEvent.seq)).scalars()]
    run_view, allowed = None, []
    if run_id is not None:
        r = db.get(TeachingRun, run_id)
        if r is None or r.user_id != user_id or r.module_id != module_id or r.scope != scope:
            raise LookupError("No such plan for this student.")
        run_view = {"run_id": r.id}
        if as_of == last or on_screen:                 # the screen exists only now
            st = r.state or {}
            inst = db.get(TeachingInstance, st["instance"]) if st.get("instance") else None
            target = grading.open_target(inst.private_grading, st.get("progress")) if inst is not None else None
            run_view.update(screen=st.get("screen"), item_key=inst.item_key if inst else None,
                            purpose=inst.purpose if inst else None, target=target,
                            step=grading.step_of(inst.private_grading, target) if inst is not None else None,
                            declined=bool(st.get("declined")))
            allowed = screen_actions(st, inst) if st else []
    chat = []
    if mode == "chat":
        convs = db.execute(select(TutorConversation).where(TutorConversation.user_id == user_id,
                                                           TutorConversation.summary.isnot(None),
                                                           TutorConversation.summary != "")
                           .order_by(TutorConversation.started_at.desc(), TutorConversation.id)
                           .limit(LIMITS["chat"])).scalars()
        chat = [{"operation": c.operation, "summary": (c.summary or "")[:300],
                 "struggles": (c.key_struggles or {}).get("concepts") if isinstance(c.key_struggles, dict) else None,
                 "resolved": c.resolved} for c in convs]
    summaries = {}
    if settings.tutor_agent_memory_summary == "model":
        summaries = {i: s for i, s in db.execute(select(LearningEpisode.id, LearningEpisode.model_summary).where(
            LearningEpisode.user_id == user_id, LearningEpisode.module_id == module_id,
            LearningEpisode.scope == scope, LearningEpisode.model_summary.isnot(None))).all()}
    key = {"user_id": user_id, "module_id": module_id, "scope": scope, "run_id": run_id, "profile_seq": as_of,
           "goal": goal, "policy_version": policy_version, "context_version": CONTEXT_VERSION, "mode": mode,
           "since_seq": since_seq}
    return assemble(events, as_of_seq=as_of, since_seq=since_seq, run=run_view, goal=goal, mode=mode, budget=budget,
                    chat=chat, candidates=candidates, allowed_actions=allowed, withdrawn=withdrawn,
                    episodes_enabled=settings.tutor_agent_episodes, model_summaries=summaries, key=key)


def changes(before: dict, after: dict) -> list[str]:
    """Why the context reads differently now than it did (doc TA3: 'why is the profile
    different today'), in plain words, from two `assemble` results. Facts and episodes
    are matched by what they refer to (the traces), never by their aliases."""
    bc, ac = before["context"], after["context"]
    bal, aal = before["trace"]["aliases"], after["trace"]["aliases"]
    out = []
    if bc["goal_kc"] != ac["goal_kc"]:
        out.append(f"goal skill: {bc['goal_kc']} -> {ac['goal_kc']}")
    bg, ag = bc["state"]["goal"] or {}, ac["state"]["goal"] or {}
    for k in ("status", "s", "f", "n_independent_families", "counter_evidence"):
        if bg.get(k) != ag.get(k):
            out.append(f"{ac['goal_kc']} {k}: {bg.get(k)} -> {ag.get(k)}")
    bf = {bal[f["id"]]: f for f in bc["facts"]}
    af = {aal[f["id"]]: f for f in ac["facts"]}
    out += [f"new fact: {f['task']} {f['target']} {f['result']} ({f['at']})" for r, f in af.items() if r not in bf]
    out += [f"no longer listed: {f['task']} {f['target']} {f['result']} ({f['at']})"
            for r, f in bf.items() if r not in af]
    be = {bal[e["id"]]: e for e in bc["episodes"]}
    for ref, e in ((aal[e["id"]], e) for e in ac["episodes"]):
        old = be.get(ref)
        if old is None:
            out.append(f"episode on {e['task']} ({e['opened']}) now listed: {e['status']}")
            continue
        for k in ("status", "recurred", "unresolved"):
            if old.get(k) != e.get(k):
                out.append(f"episode on {e['task']} ({e['opened']}): {k} {old.get(k)!r} -> {e.get(k)!r}")
        for f in (e.get("followups") or [])[len(old.get("followups") or []):]:
            out.append(f"episode on {e['task']} ({e['opened']}): later {f['kind']} on {f['task']}, {f['result']}")
    bm = {m["id"]: m["status"] for m in bc["misconceptions"]}
    am = {m["id"]: m["status"] for m in ac["misconceptions"]}
    out += [f"misconception {m}: {bm.get(m, 'not listed')} -> {s}" for m, s in am.items() if bm.get(m) != s]
    out += [f"misconception {m}: {s} -> not listed" for m, s in bm.items() if m not in am]
    out += [f"new gap: {g}" for g in ac["gaps"] if g not in bc["gaps"]]
    out += [f"gap closed: {g}" for g in bc["gaps"] if g not in ac["gaps"]]
    return out


def verify_refs(trace: dict, refs: list[str]) -> list[str]:
    """The references a planner's answer cites (aliases or ids) that its context never
    contained: TA5 refuses a decision that cites one."""
    allowed = set(trace.get("aliases") or {}) | set(trace.get("included_ids") or [])
    return [r for r in refs if r not in allowed]


# ── an optional model retelling (TUTOR_AGENT_MEMORY_SUMMARY=model) ──────────────

BANNED = re.compile(r"\b(always|lazy|careless|sloppy|not serious|unmotivated|learning style|visual learner|"
                    r"auditory|kinesthetic|smart|stupid|gifted|talented|weak student|bad at|good at|"
                    r"mastered|mastery|has learned|knows it)\b", re.I)
CITE = re.compile(r"\[(O\d+)\]")
SUMMARY_MAX = 400
_PROMPT = """Retell what happened in one tutoring episode, in at most two short sentences, for another tutor.
Only use the observations below; cite each one you use as [O<n>]. Say what was done and seen, in order.
Do not judge the student, guess their character or learning style, or say they have learned or mastered anything.
The hypotheses are guesses: if you mention one, call it a possible explanation.

Task: {task}
Status: {status}
Hypotheses (guesses): {hypotheses}
Observations:
{observations}"""


def _labelled(ep: dict) -> tuple[list[str], dict[str, str]]:
    lines, refs = [], {}
    for i, o in enumerate([o for o in ep["observations"] if o.get("ref")], 1):
        refs[f"O{i}"] = o["ref"]
        said = {k: v for k, v in o.items() if k not in ("ref", "seq", "at") and v is not None}
        lines.append(f"O{i}: {json.dumps(said, ensure_ascii=False)}")
    return lines, refs


def check_summary(text: str | None, refs: dict[str, str]) -> tuple[bool, str | None, list[str]]:
    """(usable, why not, the facts it cites). Every citation must be one of the
    episode's observations, at least one is needed, and no trait labels or claims of
    mastery (that is the assessment's call, never a retelling's)."""
    text = (text or "").strip()
    if not text:
        return False, "empty", []
    if len(text) > SUMMARY_MAX:
        return False, "too_long", []
    cited = CITE.findall(text)
    if not cited:
        return False, "no_citation", []
    forged = sorted({c for c in cited if c not in refs})
    if forged:
        return False, f"unknown_reference:{','.join(forged)}", []
    label = BANNED.search(text)
    if label:
        return False, f"label:{label.group(0).lower()}", []
    order = list(refs)
    return True, None, [refs[c] for c in sorted(set(cited), key=order.index)]


def summarize_episode(ep: dict, client=None) -> dict:
    """A model's retelling of one closed episode, checked. A failure (timeout,
    refusal, a forged citation, a label) keeps the template: the record is never
    changed by this."""
    from .. import anthropic_client
    lines, refs = _labelled(ep)
    out = {"basis": basis(ep), "model": anthropic_client.MODEL, "version": SUMMARY_VERSION}
    prompt = _PROMPT.format(task=task_name(ep["item_key"]), status=ep["status"],
                            hypotheses=", ".join(h["id"] for h in ep["hypotheses"]) or "none",
                            observations="\n".join(lines))
    try:
        client = client or anthropic_client.get_client("background")
        msg = client.messages.create(**anthropic_client.options("background"),
                                     max_tokens=200 + anthropic_client.THINKING_HEADROOM,
                                     messages=[{"role": "user", "content": prompt}])
        text = anthropic_client.text_of(msg)
    except Exception as e:                             # noqa: BLE001 - any failure keeps the template
        log.warning("episode summary failed for %s: %s", ep["id"], type(e).__name__)
        return dict(out, status="failed", reason=type(e).__name__, text=None, refs=[])
    ok, why, cited = check_summary(text, refs)
    return dict(out, status="ok" if ok else "rejected", reason=why, text=text if ok else None, refs=cited)


def summarize_in_background(user_id: str, limit: int = 3) -> None:
    """The route's background task: its own session, after the response was sent.
    Nothing while the model is switched off (TUTOR_AGENT_MODEL=off): the template stays."""
    from . import runtime
    if not runtime.model_on():
        return
    from ...database import SessionLocal
    db = SessionLocal()
    try:
        summarize_pending(db, user_id=user_id, limit=limit)
    except Exception:                                  # noqa: BLE001 - the template stays
        log.exception("episode summaries failed")
        db.rollback()
    finally:
        db.close()


def summarize_pending(db: Session, *, user_id: str | None = None, limit: int = 20, client=None) -> int:
    """Closed episodes with no current model summary get one (a background job: it
    runs after the request committed, never inside it). The model is asked with no
    transaction open (a retelling takes seconds); each answer is written in its own
    short transaction, and only while the episode still reads the same (a newer fold
    gets its retelling in a later round). Returns how many tried."""
    q = select(LearningEpisode).where(LearningEpisode.status != "open").order_by(LearningEpisode.updated_at,
                                                                                LearningEpisode.id)
    if user_id is not None:
        q = q.where(LearningEpisode.user_id == user_id)
    todo = []
    for row in db.execute(q).scalars():
        ep = as_dict(row)
        if row.model_summary and row.model_summary.get("basis") == basis(ep):
            continue
        todo.append(ep)
        if len(todo) >= limit:
            break
    db.rollback()
    for ep in todo:
        summary = summarize_episode(ep, client=client)
        row = db.get(LearningEpisode, ep["id"], populate_existing=True)
        if row is not None and basis(as_dict(row)) == summary["basis"]:
            row.model_summary = summary
            db.commit()
        else:
            db.rollback()
    return len(todo)

"""Mastery assessment (doc 06, TA4): when the server may say that a skill, an
operation or the basic scope is verified. A pure function of the facts up to a
point and the clock: no model, never the planner's word, never the client's.

Subjects
  KC01..KC12      a skill (rubric `skills`)
  op:<operation>  an operation (rubric `operations`)
  scope:<id>      the basic scope (rubric `scopes`): its skills and its operation matrix

Results (doc 6.2, in this precedence)
  verified        every requirement holds now
  needs_check     verified at an earlier point and not now (a later failure, the same
                  mistake again, a corrected item, coverage that aged out of the
                  window): the history stays, the present asks for a new check
  provisional     an independent success, requirements still missing
  learning        answers, no independent success yet
  unknown         no answer
Retention is an extra field of a skill, never a condition of `verified`: due
`retention_interval_days` after max(the start of the current verified streak, the
last teaching on the skill); the first counted independent success from then on is
`retained_at`.

What a skill needs (rules 1-5; the thresholds are in rubric.v1.json, a draft):
  evidence        the projection's classes (projection.py): only independent first tries
                  count, from a purpose the skill allows (kc_catalog
                  `allowed_assessments`); one sample per family (a retest a day later
                  replaces it); an item someone corrected counts for nothing
  coverage        >= min_distinct_families families whose sample is a success from the
                  last window_days, >= min_facets facets among them (predict / modify /
                  construct / debug), >= min_transfer in a context that is not one of the
                  skill's home contexts. Coverage that only older samples give is
                  `recheck_due`
  failure         after the latest independent failure: >= after_failure_successes
                  counted successes on other items in distinct families, >= 1 of them in
                  another context than the failure's
  misconceptions  each relevant misconception the student showed (one pick is enough):
                  >= misconception_counters strong counters after its last trigger,
                  from that many operations (families, if it belongs to one operation).
                  One never shown needs nothing
  bank            the lessons' questions, the lab's and the check bank the rubric names
                  (rubric v2: check_bank.py). A requirement the servable items cannot meet at all is
                  `insufficient_bank`: a gap for the authors, never a reason to repeat
An operation: every template step's latest independent first try is right and
recent (a step, not the skill's sample: one fill-in gives a skill one sample even
when two of its steps are that skill), an end-to-end success and each boundary case
the rubric lists. An end-to-end success is one exercise that asks for the whole
operation, right on the first try, on one's own, in every step of it at once:
  - a fill-in with every line blanked: each line has to be independent evidence by
    itself (the projection's classes), all in that one exercise
  - a question on the whole program (its ordering question, and the few others of that
    family): one answer stands for all the steps, so besides the answer itself no step
    may have been helped with, and no step's skill explained, in the day before it
An exercise that misses this stays what it is for the skills. It never becomes an
end-to-end success later, whatever is right after it; the next whole one can.
The scope: its skills and operations all verified.
`calibrate` re-judges labelled cases under other thresholds, offline.

Where judgements happen (`points`): at the end of each request (its last fact that
is not a judgement), at that fact's time; a request that wrote only judgements (a
clock check) at the time it judged. `apply` runs inside every request, after the
projection and the memory fold: it judges every subject and records each change
as an `assessment_recorded` fact (the student's own seq) plus a
`mastery_assessments` row. `replay` recomputes all of it from the facts alone, so
`check` can compare and an old rubric can be re-run without touching the facts.
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ...models.teaching import (LearnerProfile, LearningEvidence, MasteryAssessment, TeachingEvent,
                                TeachingInstance)
from .. import misconceptions as mc
from ..adaptive_lessons import TASKS as LAB_TASKS
from ..static_questions import _BLANKS, _BUGS, TEMPLATES
from . import catalog, check_bank, projection, tasks
from . import events as ev
from .contracts import DEFAULT_SCOPE

VERSION = "asm4"            # asm2 (TA6.6 F): what is still left to clear a mistake is counted for this learner
                            # (where it was shown, what they have seen); a reading of the profile is evidence
                            # asm3 (TA6.6): the check bank's questions, for a rubric that names it
                            # asm4 (TA6.6): a whole exercise counts as end to end only when each of its steps
                            # is independent evidence in that same exercise
RUBRIC_VERSION = "v2"       # v2: v1's thresholds and skills; every boundary case has questions, and the four
                            # operations v1 left out have an entry (rubric.v2.json)
RESULTS = ("unknown", "learning", "provisional", "verified", "needs_check")
INDEPENDENT = ("independent_correct", "independent_wrong")
# facts that change what a judgement reads (the rest only move the clock)
EVIDENCE_KINDS = ("answer_graded", "probe_answered", "repair_performed", "skipped", "help_delivered",
                  "evidence_invalidated", "item_closed", "profile_shown")
MAX_PLAN = 4

NEXT = {
    "need_families": ("practice", "transfer", "challenge"),
    "need_facets": ("practice", "transfer", "challenge"),
    "need_transfer": ("transfer", "challenge"),
    "need_after_failure": ("practice", "transfer", "challenge"),
    "need_cross_context": ("transfer", "challenge"),
    "need_targeted_counterevidence": ("probe", "practice", "transfer"),
    "recheck_due": ("review", "challenge"),
    "steps": ("practice", "challenge"),
    "end_to_end": ("practice", "challenge"),
    "boundary": ("practice", "challenge"),
    "skills": ("practice",),
    "operations": ("practice",),
    "insufficient_bank": ("request_review",),
}


class AssessmentError(RuntimeError):
    pass


# ── the rubric ─────────────────────────────────────────────────────────────────

@lru_cache(maxsize=4)
def rubric(version: str = RUBRIC_VERSION) -> dict:
    try:
        return json.loads((catalog.DATA / f"rubric.{version}.json").read_text(encoding="utf-8"))
    except OSError as e:
        raise AssessmentError(f"no rubric {version}") from e


def knobs(kc: str | None = None, version: str = RUBRIC_VERSION, tune: dict | None = None) -> dict:
    """The thresholds for one skill: the defaults, then the skill's own `knobs`, then
    `tune` (calibrate's trial values, offline only: a request never passes one)."""
    r = rubric(version)
    out = dict(r["defaults"])
    if kc:
        out.update((r["skills"].get(kc) or {}).get("knobs") or {})
    out.update(tune or {})
    return out


def subjects(version: str = RUBRIC_VERSION) -> list[str]:
    """Every subject, in judging order (a scope reads its skills and operations)."""
    r = rubric(version)
    return sorted(r["skills"]) + [f"op:{op}" for op in r["operations"]] + [f"scope:{s}" for s in r["scopes"]]


def kind_of(subject: str) -> str:
    return "operation" if subject.startswith("op:") else "scope" if subject.startswith("scope:") else "skill"


def needed(subject: str, version: str = RUBRIC_VERSION) -> set[str]:
    """A subject and what judging it reads."""
    if subject.startswith("scope:"):
        sc = rubric(version)["scopes"][subject[6:]]
        return {subject, *sc["kcs"], *(f"op:{op}" for op in sc["matrix"].values())}
    return {subject}


def facet_of(item_key: str | None, version: str = RUBRIC_VERSION) -> str | None:
    try:
        source, a, qtype = tasks.parse(item_key or "")
    except ValueError:
        return None
    r = rubric(version)
    if source == "ck":
        return check_bank.items()[item_key]["facet"]
    return r["lab_facets"].get(a) if source == "lab" else r["facet_by_type"].get(qtype)


def context_of(item_key: str | None) -> str | None:
    """Where a skill is used: the operation, or 'diagram' for a lab task on a bare list."""
    try:
        source, a, _ = tasks.parse(item_key or "")
    except ValueError:
        return None
    if source == "ck":
        return check_bank.items()[item_key]["operation"]
    return (LAB_TASKS[a].operation or "diagram") if source == "lab" else a


@lru_cache(maxsize=4)
def family_kcs(manifest: str = catalog.VERSION) -> dict[str, str]:
    items = catalog.load(manifest)["items"]
    out: dict[str, str] = {}
    for e in items["operations"].values():
        for s in e["steps"]:
            out[s["family"]] = out[s["family"] + ".find"] = s["kc"]
        out[e["ordering"]["family"]] = e["ordering"]["kc"]
    for e in items["lab"].values():
        out[e["family"]] = e["kc"]
    for e in check_bank.items().values():
        out.setdefault(e["family"], e["skill"])
    return out


def op_steps(op: str, manifest: str = catalog.VERSION) -> list[tuple[int, str, str]]:
    e = catalog.load(manifest)["items"]["operations"][op]
    return [(s["line"], s["family"], s["kc"]) for s in sorted(e["steps"], key=lambda s: s["line"])]


def op_families(op: str, manifest: str = catalog.VERSION) -> set[str]:
    e = catalog.load(manifest)["items"]["operations"][op]
    return ({s["family"] for s in e["steps"]} | {s["family"] + ".find" for s in e["steps"]}
            | {e["ordering"]["family"]})


def _allowed(kc: str, manifest: str = catalog.VERSION) -> set[str]:
    return set(catalog.kcs(manifest).get(kc, {}).get("allowed_assessments") or ())


def _independent_possible(task: str) -> bool:
    """Can an answer on this lab task be an independent first try? Not a prediction
    (diagnostic / probe phases) and not the diagram repair (orchestrator._answer_kind)."""
    return LAB_TASKS[task].phase in ("practice", "transfer") and task != "repair"


def rubric_check(version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> list[str]:
    """Everything that must hold before the server may judge with this rubric."""
    problems: list[str] = []
    try:
        r = rubric(version)
    except (AssessmentError, ValueError) as e:
        return [str(e)]
    kcs = catalog.kcs(manifest)
    fams = family_kcs(manifest)
    for k in ("window_days", "min_distinct_families", "min_facets", "min_transfer", "after_failure_successes",
              "after_failure_cross_context", "misconception_counters", "retention_interval_days",
              "retention_requires_reserved"):
        if k not in r["defaults"]:
            problems.append(f"rubric {version}: no default {k}")
    for kc in kcs:
        if kc not in r["skills"]:
            problems.append(f"rubric {version}: no entry for {kc}")
    for kc, e in r["skills"].items():
        if kc not in kcs:
            problems.append(f"rubric {version}: unknown skill {kc}")
        for m in e.get("relevant_mids") or []:
            if m not in mc.CATALOG:
                problems.append(f"rubric {version} {kc}: unknown misconception {m}")
            elif catalog.link_of(m, manifest) != kc:
                problems.append(f"rubric {version} {kc}: {m} belongs to {catalog.link_of(m, manifest)}")
        for c in e.get("home_contexts") or []:
            if c != "diagram" and c not in TEMPLATES:
                problems.append(f"rubric {version} {kc}: unknown home context {c}")
    for m in mc.CATALOG:
        owner = catalog.link_of(m, manifest)
        if owner in r["skills"] and m not in (r["skills"][owner].get("relevant_mids") or []):
            problems.append(f"rubric {version}: {m} is not listed under {owner}")
    for key in tasks.LAB_ANSWERABLE:
        if key not in r["lab_facets"]:
            problems.append(f"rubric {version}: lab task {key} has no facet")
    for key in r["lab_facets"]:
        if key not in tasks.LAB_ANSWERABLE:
            problems.append(f"rubric {version}: facet for unknown lab task {key}")
    for qt in tasks.QUESTION_TYPES:
        if qt not in r["facet_by_type"]:
            problems.append(f"rubric {version}: question type {qt} has no facet")
    for f in list(r["lab_facets"].values()) + list(r["facet_by_type"].values()):
        if f not in r["facets"]:
            problems.append(f"rubric {version}: unknown facet {f}")
    for key, e in (r.get("reserved") or {}).items():
        try:
            tasks.parse(key)
        except ValueError:
            problems.append(f"rubric {version}: reserved item {key} does not exist")
            continue
        if e.get("family") not in fams:
            problems.append(f"rubric {version}: reserved item {key} names an unknown family")
        source, a, qtype = tasks.parse(key)
        if not ((source == "lab" and _independent_possible(a)) or qtype == "ordering"):
            # a check without feedback ends at its first answer (orchestrator._submit)
            problems.append(f"rubric {version}: reserved item {key} must be answerable in one step")
    if r.get("check_bank") not in (None, check_bank.VERSION):
        problems.append(f"rubric {version}: check bank {r['check_bank']}, and this server has {check_bank.VERSION}")
    for op, e in r["operations"].items():
        if op not in TEMPLATES:
            problems.append(f"rubric {version}: unknown operation {op}")
        for case in e.get("boundary_cases") or []:
            if r.get("check_bank"):                  # the questions and the case name each other
                said = {k for k, x in check_bank.items().items() if x["operation"] == op and x["shows"].get("case") == case.get("id")}
                if said != {k for k in case.get("items") or [] if check_bank.is_own(k)}:
                    problems.append(f"rubric {version} {op}/{case.get('id')}: the check bank says {sorted(said)}")
            for key in case.get("items") or []:
                try:
                    tasks.parse(key)
                except ValueError:
                    problems.append(f"rubric {version} {op}/{case.get('id')}: unknown item {key}")
    for sid, sc in r["scopes"].items():
        for kc in sc["kcs"]:
            if kc not in r["skills"]:
                problems.append(f"rubric {version} scope {sid}: unknown skill {kc}")
        for op in sc["matrix"].values():
            if op not in r["operations"]:
                problems.append(f"rubric {version} scope {sid}: operation {op} has no entry")
    return problems


# ── the bank: what the authored items can show ────────────────────────────────

@lru_cache(maxsize=4)
def bank(version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> tuple[dict, ...]:
    """One entry per servable item form and target that can be answered as an
    independent first try: the skill and family it measures, its facet and context,
    its exposure key (seen once = never independent again), whether it is reserved
    for retention checks, how to build exactly it (intra / seed), and the
    misconceptions its options offer there (where a counter is possible)."""
    r = rubric(version)
    reserved = r.get("reserved") or {}
    out: list[dict] = []

    def add(item_key, target, *, exposure, step=None, build=None, mids=()):
        sm = catalog.target_map(item_key, target, step=step, version=manifest)
        if sm is None:
            return
        out.append({"item_key": item_key, "target": target, "step": step, "kc": sm.kc, "family": sm.family,
                    "facet": facet_of(item_key, version), "context": context_of(item_key), "exposure": exposure,
                    "reserved": item_key in reserved, "build": build or {}, "mids": sorted(set(mids))})

    for key in tasks.LAB_ANSWERABLE:
        if _independent_possible(key):
            add(f"lab:{key}", "pick", exposure=f"lab:{key}",
                mids=[m for ms in tasks._lab_tags(key).values() for m in ms])
    for op, tmpl in TEMPLATES.items():
        wrong = mc.authored_wrong_options(op)
        for i in range(len(tmpl["pseudocode"])):
            forms = [s for s, bs in enumerate(_BLANKS.get(op) or []) if i < len(bs) and bs[i] is not None]
            if forms:
                add(f"op:{op}:fill_blank", f"line{i}", exposure=f"{op}:fill_blank:line{i}", step=i,
                    build={"seed": forms[0]},
                    mids=[m for w in wrong if w.qtype == "fill_blank" and w.line == i for m in w.tags])
        for b, bug in enumerate(_BUGS.get(op) or []):
            variant = f"bug{b}-s{bug.get('subtlety', 2)}"
            build = {"intra": bug.get("subtlety", 2), "seed": 0}
            add(f"op:{op}:find_bug", "line", exposure=f"{op}:find_bug:{variant}:line", step=bug["line"], build=build)
            add(f"op:{op}:find_bug", "fix", exposure=f"{op}:find_bug:{variant}:fix", step=bug["line"], build=build,
                mids=[m for w in wrong if w.qtype == "find_bug" and w.role == "fix" and w.variant == b
                      for m in w.tags])
        add(f"op:{op}:ordering", "order", exposure=f"{op}:ordering",
            mids=[m for w in wrong if w.qtype == "ordering" for m in w.tags])
    for key in check_bank.items() if r.get("check_bank") else ():
        add(key, "pick", exposure=key)
    return tuple(out)


def bank_gaps(kc: str, version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION,
              tune: dict | None = None) -> list[dict]:
    """The skill's requirements no set of servable items could ever meet (reserved
    retention items are not practice and do not count)."""
    k = knobs(kc, version, tune)
    home = set(rubric(version)["skills"][kc].get("home_contexts") or [])
    es = [e for e in bank(version, manifest) if e["kc"] == kc and not e["reserved"]]
    fams = {e["family"] for e in es}
    facets = {e["facet"] for e in es if e["facet"]}
    transfer = {e["family"] for e in es if e["context"] not in home}
    gaps = []
    if len(fams) < k["min_distinct_families"]:
        gaps.append({"code": "insufficient_bank", "what": "families", "have": len(fams),
                     "need": k["min_distinct_families"]})
    if len(facets) < k["min_facets"]:
        gaps.append({"code": "insufficient_bank", "what": "facets", "have": len(facets), "need": k["min_facets"]})
    if len(transfer) < k["min_transfer"]:
        gaps.append({"code": "insufficient_bank", "what": "transfer", "have": len(transfer),
                     "need": k["min_transfer"]})
    return gaps


def seen_keys(pstate: dict) -> set[str]:
    """The exposure keys a first look is no longer possible for: asked, answered, or on
    screen filled in."""
    return {key for key, x in (pstate.get("exposures") or {}).items()
            if x.get("issued") or x.get("attempts") or x.get("shown")}


def _counter_reach(m: str, ms: dict, seen: set[str], version: str, manifest: str) -> tuple[set, set]:
    """Operations and families where a new question could still clear m for this learner: it
    offers m, is not reserved, was not seen, and is of another family than every question
    that showed the mistake (projection: only such a counter is a strong one)."""
    shown_in = {s["family"] for s in ms.get("support") or []}
    es = [e for e in bank(version, manifest) if m in e["mids"] and not e["reserved"] and e["exposure"] not in seen
          and e["family"] not in shown_in]
    return {e["context"] for e in es}, {e["family"] for e in es}


# ── the ledger: what the judge reads besides the projection's state ───────────

def ledger_empty() -> dict:
    return {"rows": [], "touched": {}, "issued": {}, "e2e": [], "helped": {}}


def first_try(r: dict) -> bool:
    """Is this evidence row one the rubric judges a skill by: a first try on one's own, on a new question?"""
    return r["is_primary"] and r["classification"] in INDEPENDENT and r["eligible"]


def sample(e: dict, r: dict, version: str = RUBRIC_VERSION) -> dict:
    """One such row with its fact, as the judge reads it."""
    p = e["payload"] or {}
    item_key = (r.get("detail") or {}).get("item_key") or p.get("item_key")
    return {"id": r["id"], "event": r["event_id"], "seq": r["seq"], "at": e["occurred_at"], "kc": r["kc_id"],
            "family": r["family_id"], "instance": r["instance_id"], "item_key": item_key, "target": r["target_id"],
            "purpose": p.get("purpose"), "context": context_of(item_key), "facet": facet_of(item_key, version),
            "outcome": "+" if r["classification"] == "independent_correct" else "-", "counted": bool(r["counted"])}


@lru_cache(maxsize=None)
def wholes(manifest: str = catalog.VERSION) -> dict[str, str]:
    """{family: operation} of the questions on a whole program: one answer that stands for every step."""
    return {x["ordering"]["family"]: op for op, x in catalog.load(manifest)["items"]["operations"].items()}


def ledger_add(led: dict, e: dict, rows: list[dict], version: str = RUBRIC_VERSION) -> None:
    """One fact and its evidence rows (projection.py) into the ledger: independent
    first tries (with whether the projection counted them as a family's sample),
    which families were answered at all, what help was last given on, and fill-ins solved whole
    on one's own: closed so, with every line of the program a right first try of that very exercise."""
    p, iid, kind = e["payload"] or {}, e.get("instance_id"), e["kind"]
    if check_bank.is_own(p.get("item_key")) and not rubric(version).get("check_bank"):
        return                                        # an older rubric does not know these questions
    if kind == "item_issued" and iid:
        led["issued"][iid] = {"item_key": p.get("item_key"), "own": []}
    if kind == "help_delivered":
        projection.note_help(led["helped"], e, (led["issued"].get(iid) or {}).get("item_key"))
    for r in rows:
        if not r["is_primary"] or r["classification"] in ("context", "invalid"):
            continue
        fam = r["family_id"]
        led["touched"][fam] = led["touched"].get(fam, 0) + 1
        if first_try(r):
            x = sample(e, r, version)
            if fam in wholes() and any(projection.helped_lately(led["helped"], step, e) for _, step, _ in op_steps(wholes()[fam])):
                x["step_helped"] = True               # right or not, it says nothing about the whole on one's own
            led["rows"].append(x)
            if x["outcome"] == "+" and iid in led["issued"]:
                led["issued"][iid]["own"] = sorted({*led["issued"][iid]["own"], x["target"]})
    if kind == "item_closed" and iid:
        info = led["issued"].pop(iid, None)
        if info and p.get("how") == "independent":
            try:
                source, op, qtype = tasks.parse(info["item_key"] or "")
            except ValueError:
                return
            if source == "op" and qtype == "fill_blank":
                lines = {f"line{i}" for i in range(len(TEMPLATES[op]["pseudocode"]))}
                if lines <= set(info["own"]):
                    led["e2e"].append({"instance": iid, "op": op, "seq": e["seq"], "at": e["occurred_at"]})


# ── judging ────────────────────────────────────────────────────────────────────

def _when(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def _by_seq(xs):
    return sorted(xs, key=lambda x: x["seq"])


def _samples(rows: list[dict]) -> dict[str, dict]:
    """Each family's current sample: its latest row the projection counted (a later
    counted row of the family replaced the earlier one)."""
    out: dict[str, dict] = {}
    for x in rows:
        if x["counted"] and (x["family"] not in out or x["seq"] > out[x["family"]]["seq"]):
            out[x["family"]] = x
    return out


def _codes(missing: list[dict]) -> list[str]:
    return sorted({m["code"] for m in missing})


def _status_after(missing: list[dict], prior: dict, success: bool, touched: bool) -> str:
    if not missing:
        return "verified"
    if prior.get("ever_verified"):
        return "needs_check"
    if success:
        return "provisional"
    return "learning" if touched else "unknown"


class _Index:
    """The ledger rows that count at one point (corrected items and purposes a skill
    does not allow taken out), by skill and by family."""

    def __init__(self, led: dict, pstate: dict, manifest: str):
        invalid = set(pstate.get("invalid") or [])
        allowed = {}
        self.rows = []
        for x in led["rows"]:
            if x["instance"] in invalid:
                continue
            ok = allowed.setdefault(x["kc"], _allowed(x["kc"], manifest))
            if ok and x.get("purpose") and x["purpose"] not in ok:
                continue
            self.rows.append(x)
        self.by_kc: dict[str, list] = {}
        self.by_family: dict[str, list] = {}
        for x in self.rows:
            self.by_kc.setdefault(x["kc"], []).append(x)
            self.by_family.setdefault(x["family"], []).append(x)
        self.e2e = [x for x in led["e2e"] if x["instance"] not in invalid]
        self.touched = led["touched"]


def judge_skill(kc: str, at: str, seq: int, pstate: dict, ix: _Index, prior: dict,
                version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION, tune: dict | None = None) -> dict:
    k = knobs(kc, version, tune)
    sk = rubric(version)["skills"][kc]
    home = set(sk.get("home_contexts") or [])
    now = _when(at)
    since = now - timedelta(days=k["window_days"])
    rows = _by_seq(ix.by_kc.get(kc, []))
    samples = _samples(rows)
    good = [x for x in samples.values() if x["outcome"] == "+"]
    recent = [x for x in good if _when(x["at"]) >= since]
    missing: list[dict] = []

    def cover(xs):
        return ({x["family"] for x in xs}, {x["facet"] for x in xs if x["facet"]},
                {x["family"] for x in xs if x["context"] not in home})

    fams, facets, transfer = cover(recent)
    gaps = {g["what"]: g for g in bank_gaps(kc, version, manifest, tune)}
    short = {"families": len(fams) < k["min_distinct_families"], "facets": len(facets) < k["min_facets"],
             "transfer": len(transfer) < k["min_transfer"]}
    if any(short.values()):
        old = cover(good)
        if (len(old[0]) >= k["min_distinct_families"] and len(old[1]) >= k["min_facets"]
                and len(old[2]) >= k["min_transfer"]):
            missing.append({"code": "recheck_due", "window_days": k["window_days"]})
        else:
            for what, have, need, code in (("families", fams, k["min_distinct_families"], "need_families"),
                                           ("facets", facets, k["min_facets"], "need_facets"),
                                           ("transfer", transfer, k["min_transfer"], "need_transfer")):
                if short[what]:
                    missing.append(gaps[what] if what in gaps else {"code": code, "have": len(have), "need": need})

    fails = [x for x in rows if x["outcome"] == "-"]
    last_fail = fails[-1] if fails else None
    after: list[dict] = []
    if last_fail:
        seen: set[str] = set()
        for x in rows:
            if (x["outcome"] == "+" and x["counted"] and x["seq"] > last_fail["seq"]
                    and x["instance"] != last_fail["instance"] and x["family"] not in seen):
                seen.add(x["family"])
                after.append(x)
        cross = [x for x in after if x["context"] != last_fail["context"]]
        if len(after) < k["after_failure_successes"]:
            missing.append({"code": "need_after_failure", "have": len(after), "need": k["after_failure_successes"],
                            "failure": last_fail["id"]})
        if len(cross) < k["after_failure_cross_context"]:
            missing.append({"code": "need_cross_context", "have": len(cross),
                            "need": k["after_failure_cross_context"], "failure": last_fail["id"]})

    used: list[str] = []
    supports: list[str] = []
    for m in sk.get("relevant_mids") or []:
        ms = (pstate.get("misconceptions") or {}).get(m)
        if not ms or not ms.get("support"):
            continue                                  # never shown: nothing to clear
        supports += [s["evidence"] for s in ms["support"]]
        last = max(s["seq"] for s in ms["support"])
        multi = len(mc.ops_for(m)) >= 2 if m in mc.CATALOG else True
        got: dict = {}
        for c in ms.get("counter") or []:
            if c.get("strong") and c["seq"] > last:
                got.setdefault(c.get("op") if multi else c.get("family"), c)
        used += [c["evidence"] for c in got.values()]
        if len(got) < k["misconception_counters"]:
            ops, families = _counter_reach(m, ms, seen_keys(pstate), version, manifest)
            reach = len(set(got) | (ops if multi else families))
            if reach < k["misconception_counters"]:
                missing.append({"code": "insufficient_bank", "what": "counter_items", "misconception": m,
                                "have": reach, "need": k["misconception_counters"]})
            else:
                missing.append({"code": "need_targeted_counterevidence", "misconception": m, "have": len(got),
                                "need": k["misconception_counters"], "by": "operations" if multi else "families",
                                "after": last, "got": sorted(x for x in got if x)})

    verified = not missing
    verified_since = (prior.get("verified_since") if prior.get("result") == "verified" else None) if verified else None
    if verified:
        verified_since = verified_since or at
    st = (pstate.get("kcs") or {}).get(kc) or {}
    result = _status_after(missing, prior, any(x["outcome"] == "+" for x in rows), bool(st.get("opportunities")))
    return {"subject": kc, "kind": "skill", "as_of_seq": seq, "at": at, "result": result,
            "missing": missing, "codes": _codes(missing),
            "accepted_ids": sorted({x["id"] for x in recent} | {x["id"] for x in after} | set(used)),
            "counter_ids": sorted({x["id"] for x in fails} | set(supports)),
            "verified_since": verified_since,
            "retention": _retention(kc, at, verified, verified_since, rows, pstate, k, version, manifest),
            "coverage": {"families": sorted(fams), "facets": sorted(facets), "transfer": sorted(transfer),
                         "failure": last_fail["id"] if last_fail else None,
                         "failure_context": last_fail["context"] if last_fail else None,
                         "after_failure": [x["id"] for x in after],
                         "after_failure_families": sorted(x["family"] for x in after)}}


def settles(kc: str, e: dict, trouble: dict, pstate: dict, firsts: list[dict], manifest: str = catalog.VERSION) -> bool:
    """Does the rubric verify the skill now, by what was right since `trouble` (the last answer that went wrong
    or needed help)? `e`: an answer of their own on this skill, in another question. `pstate`, `firsts`: the
    state and the first tries (`sample`) up to it, without what was withdrawn. The skill is judged at the time
    of the answer twice, the second time without what was right in the question of the trouble or after it.
    A verdict that stood before the trouble, or that came with time or a correction, says nothing about it.
    Nothing is recorded: the judgement on record is `apply`'s."""
    def verified(state: dict, rows: list[dict]) -> bool:
        ix = _Index({"rows": rows, "e2e": [], "touched": {}}, state, manifest)
        return judge_skill(kc, e["occurred_at"], e["seq"], state, ix, {}, manifest=manifest)["result"] == "verified"
    if not verified(pstate, firsts):
        return False
    since = min([trouble["seq"], *(x["seq"] for x in firsts if x["instance"] == trouble["instance"])])
    ms = {m: dict(x, counter=[c for c in x.get("counter") or () if c["seq"] < since]) for m, x in (pstate.get("misconceptions") or {}).items()}
    return not verified(dict(pstate, misconceptions=ms), [x for x in firsts if x["outcome"] == "-" or x["seq"] < since])


def _retention(kc, at, verified, since, rows, pstate, k, version, manifest) -> dict:
    if not verified:
        return {"status": "not_verified"}
    fk = family_kcs(manifest)
    taught = [_when(t["at"]) for f, t in (pstate.get("taught") or {}).items() if fk.get(f) == kc and t.get("at")]
    due = max([_when(since)] + taught) + timedelta(days=k["retention_interval_days"])
    reserved = set(rubric(version).get("reserved") or {})
    for x in rows:
        if (x["outcome"] == "+" and x["counted"] and _when(x["at"]) >= due
                and (not k["retention_requires_reserved"] or x["item_key"] in reserved)):
            return {"status": "retained", "due_at": due.isoformat(), "retained_at": x["at"], "evidence": x["id"]}
    return {"status": "due" if _when(at) >= due else "not_due", "due_at": due.isoformat()}


def _whole(x: dict, steps: set[str], pstate: dict) -> bool:
    """Is a right answer on the whole program one's own in every step? Not when a step was helped with, or
    a step's skill (`steps`) explained, in the day before: that step asked for alone would not count either."""
    return not x.get("step_helped") and not any(
        projection.told_lately(pstate.get("told") or (), kc, x["seq"], x["at"]) for kc in steps)


def judge_operation(op: str, at: str, seq: int, pstate: dict, ix: _Index, prior: dict,
                    version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION, tune: dict | None = None) -> dict:
    """Each step by its own latest independent first try (not the skill's sample: two
    steps of one skill in one fill-in give the skill one sample, and both steps were
    still done), recent and right; the whole operation once, in one exercise (`_whole`, and
    `ledger_add` for a fill-in); each boundary case. Under a
    rubric with `later_misses` a miss on finding a bug in a step asks for that step again, in a
    later question, and a case goes by its latest answer, as a step always did."""
    k = knobs(None, version, tune)
    spec = rubric(version)["operations"][op]
    now = _when(at)
    since = now - timedelta(days=k["window_days"])
    strict = bool(rubric(version).get("later_misses"))
    missing: list[dict] = []
    accepted: list[str] = []
    servable = {e["family"] for e in bank(version, manifest) if not e["reserved"]}
    bad, unservable = [], []
    for line, fam, _kc in op_steps(op, manifest):
        rows = _by_seq(ix.by_family.get(fam, []))
        s = rows[-1] if rows else None                # the latest: no failure after it
        lost = [x for x in ix.by_family.get(f"{fam}.find", ()) if x["outcome"] == "-"] if strict else ()
        if s and any(x["seq"] > s["seq"] or x["instance"] == s["instance"] for x in lost):
            s = None
        if s and s["outcome"] == "+" and _when(s["at"]) >= since:
            accepted.append(s["id"])
        else:
            (bad if fam in servable else unservable).append(line)
    if bad:
        missing.append({"code": "steps", "lines": bad})
    if unservable:
        missing.append({"code": "insufficient_bank", "what": "steps", "lines": unservable})
    ofam = catalog.load(manifest)["items"]["operations"][op]["ordering"]["family"]
    kcs = {kc for _, _, kc in op_steps(op, manifest)}
    orows = [x for x in _by_seq(ix.by_family.get(ofam, [])) if x["outcome"] == "-" or _whole(x, kcs, pstate)]
    s = orows[-1] if orows else None
    e2e = None
    if s and s["outcome"] == "+" and _when(s["at"]) >= since:
        e2e = s["id"]
    else:
        whole = [x for x in ix.e2e if x["op"] == op and _when(x["at"]) >= since]
        e2e = f"instance:{whole[-1]['instance']}" if whole else None
    if e2e:
        accepted.append(e2e)
    else:
        missing.append({"code": "end_to_end"})
    for case in spec.get("boundary_cases") or []:
        items = set(case.get("items") or [])
        if not items:
            missing.append({"code": "insufficient_bank", "what": "boundary", "case": case["id"]})
            continue
        said = _by_seq(x for x in ix.rows if x["item_key"] in items and _when(x["at"]) >= since)
        hits = [x for x in (said[-1:] if strict else said) if x["outcome"] == "+"]
        if hits:
            accepted.append(hits[-1]["id"])
        else:
            missing.append({"code": "boundary", "case": case["id"]})
    fams = op_families(op, manifest)
    fails = sorted({x["id"] for f in fams for x in ix.by_family.get(f, []) if x["outcome"] == "-"})
    success = any(x["outcome"] == "+" for f in fams for x in ix.by_family.get(f, []))
    verified = not missing
    vs = (prior.get("verified_since") if prior.get("result") == "verified" else None) if verified else None
    return {"subject": f"op:{op}", "kind": "operation", "as_of_seq": seq, "at": at,
            "result": _status_after(missing, prior, success, any(ix.touched.get(f) for f in fams)),
            "missing": missing, "codes": _codes(missing), "accepted_ids": sorted(accepted), "counter_ids": fails,
            "verified_since": (vs or at) if verified else None, "retention": {}, "coverage": {"end_to_end": e2e}}


def judge_scope(sid: str, at: str, seq: int, results: dict, prior: dict, version: str = RUBRIC_VERSION) -> dict:
    sc = rubric(version)["scopes"][sid]
    subs = list(sc["kcs"]) + [f"op:{op}" for op in sc["matrix"].values()]
    missing = []
    skills = [s for s in sc["kcs"] if results[s]["result"] != "verified"]
    ops = [s for s in subs if s.startswith("op:") and results[s]["result"] != "verified"]
    if skills:
        missing.append({"code": "skills", "ids": skills})
    if ops:
        missing.append({"code": "operations", "ids": ops})
    blocked = [s for s in subs if "insufficient_bank" in results[s]["codes"]]
    if blocked:
        missing.append({"code": "insufficient_bank", "what": "subjects", "ids": blocked})
    verified = not missing
    vs = (prior.get("verified_since") if prior.get("result") == "verified" else None) if verified else None
    success = any(results[s]["result"] in ("verified", "provisional", "needs_check") for s in subs)
    touched = any(results[s]["result"] != "unknown" for s in subs)
    return {"subject": f"scope:{sid}", "kind": "scope", "as_of_seq": seq, "at": at,
            "result": _status_after(missing, prior, success, touched), "missing": missing, "codes": _codes(missing),
            "accepted_ids": [], "counter_ids": [], "verified_since": (vs or at) if verified else None,
            "retention": {}, "coverage": {s: results[s]["result"] for s in subs}}


def judge_all(at: str, seq: int, pstate: dict, led: dict, prior: dict, version: str = RUBRIC_VERSION,
              manifest: str = catalog.VERSION, only: set[str] | None = None,
              tune: dict | None = None) -> dict[str, dict]:
    """Every subject (or `only` those) at one point: the facts folded so far
    (`pstate`, `led`), the judgement time `at`, and the previous judgements (`prior`,
    for needs_check and the verified streak). `tune`: calibrate's trial thresholds."""
    ix = _Index(led, pstate, manifest)
    out: dict[str, dict] = {}
    for s in subjects(version):
        if only is not None and s not in only:
            continue
        p = prior.get(s) or {}
        if s.startswith("op:"):
            out[s] = judge_operation(s[3:], at, seq, pstate, ix, p, version, manifest, tune)
        elif s.startswith("scope:"):
            out[s] = judge_scope(s[6:], at, seq, out, p, version)
        else:
            out[s] = judge_skill(s, at, seq, pstate, ix, p, version, manifest, tune)
        out[s]["next_allowed"] = next_allowed(out[s])
    return out


def next_allowed(j: dict) -> list[str]:
    """The kinds of move that could close the gaps (doc 6.3: never one fixed next item)."""
    acts = {"pause"}
    for m in j["missing"]:
        acts.update(NEXT.get(m["code"], ()))
    if j["result"] == "verified" and (j.get("retention") or {}).get("status") == "due":
        acts.add("retention_check")
    if j["result"] == "verified":
        acts.add("review")
    return sorted(acts)


def carry(j: dict, prior: dict) -> dict:
    """What the next point needs to know about a judgement that changed (an unchanged
    one leaves its entry as it was: the point and time it last changed)."""
    ret = j.get("retention") or {}
    return {"result": j["result"], "codes": j["codes"], "retention": ret.get("status"),
            "retained_at": ret.get("retained_at"), "ever_verified": bool(prior.get("ever_verified"))
            or j["result"] == "verified", "verified_since": j.get("verified_since"), "as_of_seq": j["as_of_seq"],
            "at": j["at"], "assessment_id": prior.get("assessment_id")}


def changed(j: dict, prior: dict | None) -> bool:
    if not prior:
        return j["result"] != "unknown"
    ret = j.get("retention") or {}
    return ((j["result"], list(j["codes"]), ret.get("status"), ret.get("retained_at"))
            != (prior.get("result"), list(prior.get("codes") or []), prior.get("retention"), prior.get("retained_at")))


# ── points and the replay ──────────────────────────────────────────────────────

REREAD = projection.REREAD


def points(events: list[dict]) -> list[tuple[int, str, str]]:
    """(as_of seq, time, trigger) where a judgement is made: the end of each request
    (its last fact that is not a judgement, at that fact's time; a fact without a
    request id is a request of its own), and each request that wrote only judgements
    (a clock check: its own cut and time)."""
    out: list[tuple[int, str, str]] = []
    i, n = 0, len(events)
    while i < n:
        rid = events[i].get("request_id")
        j = i
        while rid is not None and j + 1 < n and events[j + 1].get("request_id") == rid:
            j += 1
        group = events[i:j + 1]
        real = [e for e in group if e["kind"] != "assessment_recorded"]
        if real:
            out.append((real[-1]["seq"], real[-1]["occurred_at"],
                        "facts" if any(e["kind"] in EVIDENCE_KINDS for e in real) else "clock"))
        else:
            p = group[0]["payload"]
            out.append((p.get("as_of_seq", group[0]["seq"] - 1), p.get("assessed_at") or group[0]["occurred_at"],
                        "clock"))
        i = j + 1
    return out


class Replay:
    """The facts folded one by one (the projection, then the ledger), judged at each
    point: the whole judgement history from the facts alone."""

    def __init__(self, version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION, only: set[str] | None = None):
        self.version, self.manifest, self.only = version, manifest, only
        self.pstate = projection.empty(manifest)
        self.led = ledger_empty()
        self.prior: dict[str, dict] = {}
        self.changes: list[dict] = []
        self.rows: dict[str, dict] = {}
        self.events: list[dict] = []
        self.last_point = 0

    def feed(self, e: dict) -> None:
        self.events.append(e)
        try:
            self.pstate, out = projection.reduce(self.pstate, e, self.manifest, inplace=True)
        except projection.Refold:            # a correction: fold again, knowing it from the start
            self.pstate, out = projection.fold(self.events, self.manifest)
            self.led = ledger_empty()
            by_event: dict[str, list] = {}
            for r in out:
                by_event.setdefault(r["event_id"], []).append(r)
            for x in self.events:
                ledger_add(self.led, x, by_event.get(x["id"], []), self.version)
            self.rows = {r["id"]: r for r in out}
            return
        ledger_add(self.led, e, out, self.version)
        for r in out:
            self.rows[r["id"]] = r

    def judge(self, seq: int, at: str, trigger: str, record: bool = True) -> dict[str, dict]:
        js = judge_all(at, seq, self.pstate, self.led, self.prior, self.version, self.manifest, self.only)
        for s, j in js.items():
            p = self.prior.get(s)
            if changed(j, p):
                if record:
                    self.changes.append({"seq": seq, "at": at, "trigger": trigger, "subject": s, "judgement": j,
                                         "previous": (p or {}).get("result")})
                self.prior[s] = carry(j, p or {})
        self.last_point = seq
        return js

    def run(self, events: list[dict], *, judge_before: int | None = None) -> "Replay":
        """Feed every fact; judge at every point (only those before `judge_before`)."""
        pts = points(events)
        pi = 0
        for e in events:
            self.feed(e)
            while pi < len(pts) and pts[pi][0] <= e["seq"]:
                seq, at, trig = pts[pi]
                if judge_before is None or seq < judge_before:
                    self.judge(seq, at, trig)
                pi += 1
        return self


def replay(events: list[dict], version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION,
           only: set[str] | None = None) -> Replay:
    return Replay(version, manifest, only).run(events)


# ── calibration (offline: TA4 item 4) ─────────────────────────────────────────

def _split(student: str, holdout: float, salt: str) -> str:
    h = int(hashlib.sha256(f"{salt}:{student}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "evaluation" if h < holdout else "calibration"


def _case_families(subject: str, ix: _Index, manifest: str) -> set[str]:
    if subject.startswith("op:"):
        fams = op_families(subject[3:], manifest)
        return {x["family"] for x in ix.rows if x["family"] in fams}
    if subject.startswith("scope:"):
        return {x["family"] for x in ix.rows}
    return {x["family"] for x in ix.by_kc.get(subject, [])}


def calibrate(cases: list[dict], grid: dict[str, list], *, holdout: float = 0.3, salt: str = "asm-calibration",
              version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> dict:
    """Where the thresholds let a case through wrongly or stop it wrongly. A case is one
    student's facts, a subject and a truth from outside these rules (a teacher's call,
    a delayed test): {student, kc, truth, events, at?}. Every combination of the grid's
    values (rubric `defaults` names) judges every case at its last fact (or `at`): a
    false pass is `verified` where the truth says not mastered, a false block the
    opposite (with the requirements that stopped it). Calibration and evaluation are
    kept apart by student (a stable hash: never both) and by family (an evaluation
    case that shares a family with a calibration case is not `clean`): choose on
    `calibration`, report `evaluation_clean`. Nothing is written; the rubric file is
    not changed."""
    unknown = sorted(set(grid) - set(rubric(version)["defaults"]))
    if unknown:
        raise AssessmentError(f"not a rubric threshold: {', '.join(unknown)}")
    folded = []
    for c in cases:
        subject = c["kc"]
        if subject not in subjects(version):
            raise AssessmentError(f"unknown subject {subject}")
        rp = Replay(version, manifest, needed(subject, version))
        for e in c["events"]:
            rp.feed(e)
        last = c["events"][-1] if c["events"] else None
        ix = _Index(rp.led, rp.pstate, manifest)
        folded.append({"student": str(c["student"]), "subject": subject, "truth": bool(c["truth"]),
                       "split": _split(str(c["student"]), holdout, salt), "rp": rp,
                       "at": c.get("at") or (last["occurred_at"] if last else ev.now().isoformat()),
                       "seq": last["seq"] if last else 0, "families": _case_families(subject, ix, manifest)})
    calib_fams = set().union(*(f["families"] for f in folded if f["split"] == "calibration")) if folded else set()
    for f in folded:
        f["clean"] = f["split"] == "calibration" or not (f["families"] & calib_fams)
    keys = sorted(grid)
    combos = [dict(zip(keys, vals)) for vals in itertools.product(*(grid[k] for k in keys))]
    out_rows = []
    for combo in combos:
        stats = {s: {"n": 0, "false_pass": 0, "false_block": 0}
                 for s in ("calibration", "evaluation", "evaluation_clean")}
        errors, gates = [], Counter()
        for f in folded:
            j = judge_all(f["at"], f["seq"], f["rp"].pstate, f["rp"].led, {}, version, manifest,
                          needed(f["subject"], version), tune=combo)[f["subject"]]
            verified = j["result"] == "verified"
            kind = ("false_pass" if verified and not f["truth"] else
                    "false_block" if f["truth"] and not verified else None)
            splits = [f["split"]] + (["evaluation_clean"] if f["split"] == "evaluation" and f["clean"] else [])
            for s in splits:
                stats[s]["n"] += 1
                if kind:
                    stats[s][kind] += 1
            if kind == "false_block":
                gates.update(j["codes"])
            if kind:
                errors.append({"student": f["student"], "subject": f["subject"], "split": f["split"],
                               "kind": kind, "codes": j["codes"], "coverage": j.get("coverage") or {}})
        out_rows.append({"knobs": combo, "n": len(folded),
                         "false_pass": sum(1 for e in errors if e["kind"] == "false_pass"),
                         "false_block": sum(1 for e in errors if e["kind"] == "false_block"),
                         "by_split": stats, "blocked_by": dict(sorted(gates.items())), "errors": errors})
    return {"rubric_version": version, "holdout": holdout, "grid": out_rows,
            "cases": [{"student": f["student"], "subject": f["subject"], "truth": f["truth"], "split": f["split"],
                       "clean": f["clean"], "families": sorted(f["families"])} for f in folded]}


# ── the database side ──────────────────────────────────────────────────────────

def state_version(version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> str:
    return f"{VERSION}/{version}/{projection.source_version(manifest)}"


def as_event(row: TeachingEvent) -> dict:
    return dict(projection.as_event(row), request_id=row.request_id)


def _events(db: Session, user_id: str, module_id: str, scope: str, after: int = 0,
            until: int | None = None) -> list[dict]:
    q = (select(TeachingEvent).where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
                                     TeachingEvent.scope == scope, TeachingEvent.seq > after)
         .order_by(TeachingEvent.seq))
    if until is not None:
        q = q.where(TeachingEvent.seq <= until)
    return [as_event(r) for r in db.execute(q).scalars()]


def _row_dict(r: LearningEvidence) -> dict:
    return {"id": r.id, "event_id": r.event_id, "seq": r.seq, "kc_id": r.kc_id, "target_id": r.target_id,
            "family_id": r.family_id, "classification": r.classification, "is_primary": r.is_primary,
            "eligible": r.eligible, "counted": r.counted, "instance_id": r.instance_id, "detail": r.detail or {},
            "exclusion_reason": r.exclusion_reason, "misconception_id": r.misconception_id}


def _rows_for(db: Session, event_ids: list[str], sources: tuple[str, str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if not event_ids:
        return out
    for r in projection.holding(db.execute(select(LearningEvidence).where(
            LearningEvidence.event_id.in_(event_ids), LearningEvidence.source_version.in_(sources))).scalars()):
        out.setdefault(r.event_id, []).append(_row_dict(r))
    return out


def _new_id() -> str:
    from . import runtime
    return "ma_" + runtime.hex24()


def _mine(payload: dict, version: str, manifest: str) -> bool:
    """A recorded judgement made under this rubric, validator and projection."""
    return (payload.get("rubric_version") == version and payload.get("validator_version") == VERSION
            and payload.get("source_version") == projection.source_version(manifest))


def _resume_recording(ck: dict, tag: str, events: list[dict], prior: dict, default: int, version: str,
                      manifest: str) -> int:
    """A replay under a version that was already recording (a correction, a lost
    checkpoint) continues its history: the point recording began stays, and each
    subject's last record is what the next one supersedes. A new version begins now."""
    last: dict[str, str] = {}
    first = None
    for e in events:
        if e["kind"] == "assessment_recorded" and _mine(e["payload"], version, manifest):
            last[e["payload"]["subject"]] = e["payload"]["assessment_id"]
            first = e["payload"]["as_of_seq"] if first is None else first
    for s, aid in last.items():
        if s in prior:
            prior[s]["assessment_id"] = aid
    if ck.get("version") == tag:
        return ck.get("since", 0)
    return first - 1 if first is not None else default


def apply(db: Session, facts: ev.Facts, version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> list:
    """Judge every subject at the end of this request and record each change (doc
    6.2: an expiry check appends a new judgement even with no new answer). Runs under
    the profile lock, after projection.apply and memory.apply, in the request's
    transaction. Incremental from the profile's checkpoint (`assessment_state`): the
    new facts' evidence rows are read back; a correction among them, or a reading of the
    profile (it may tell of answers folded before it was confirmed), a checkpoint of
    another version or none yet replays every fact first (nothing old is recorded:
    recording under this version starts here, `since`)."""
    profile = facts.profile
    db.flush()
    point = profile.last_seq
    tag = state_version(version, manifest)
    ck = copy.deepcopy(profile.assessment_state or {})
    fresh = (ck.get("version") == tag and ck.get("point_seq", 0) <= point
             and projection.kept(profile, manifest) and profile.projected_seq == point)
    events = _events(db, profile.user_id, profile.module_id, profile.scope,
                     after=ck["point_seq"] if fresh else 0, until=point)
    rid = facts.request_id
    group = [e for e in events if rid is not None and e.get("request_id") == rid] or [as_event(x) for x in facts.events]
    real = [e for e in group if e["kind"] != "assessment_recorded"]
    at = real[-1]["occurred_at"] if real else ev.now().isoformat()
    trigger = "facts" if any(e["kind"] in EVIDENCE_KINDS for e in real) else "clock"
    if fresh and not any(e["kind"] in REREAD for e in events):
        led, prior, since = ck["ledger"], ck["subjects"], ck.get("since", 0)
        rows = _rows_for(db, [e["id"] for e in events if e["kind"] != "assessment_recorded"],
                         projection.row_versions(manifest))
        for e in events:
            ledger_add(led, e, rows.get(e["id"], []), version)
        pstate = projection.state_of(profile, manifest)
    else:                                    # replay every fact; record from here on
        if fresh:
            events = _events(db, profile.user_id, profile.module_id, profile.scope, until=point)
        first = real[0]["seq"] if real else point + 1
        rp = Replay(version, manifest).run(events, judge_before=first)
        pstate, led, prior = rp.pstate, rp.led, rp.prior
        since = _resume_recording(ck, tag, events, prior, rp.last_point, version, manifest)
    js = judge_all(at, point, pstate, led, prior, version, manifest)
    made = []
    for s, j in js.items():
        p = prior.get(s)
        if changed(j, p):
            aid, e = _record_fact(facts, j, p, trigger, version, manifest)
            made.append((aid, e, j, p))
            prior[s] = dict(carry(j, p or {}), assessment_id=aid)
    if made:
        db.flush()               # the facts before the rows that point at them (Postgres checks the key)
    recorded = [_record_row(db, facts, aid, e, j, p, trigger, version, manifest) for aid, e, j, p in made]
    profile.assessment_state = {"version": tag, "point_seq": point, "point_at": at, "since": since,
                                "subjects": prior, "ledger": led}
    flag_modified(profile, "assessment_state")
    return recorded


def _record_fact(facts: ev.Facts, j: dict, prior: dict | None, trigger: str, version: str,
                 manifest: str) -> tuple[str, TeachingEvent]:
    aid = _new_id()
    e = facts.add("assessment_recorded", {
        "assessment_id": aid, "subject": j["subject"], "kind": j["kind"], "result": j["result"],
        "previous": (prior or {}).get("result"), "rubric_version": version, "validator_version": VERSION,
        "source_version": projection.source_version(manifest), "as_of_seq": j["as_of_seq"], "assessed_at": j["at"],
        "missing": j["codes"], "retention": j.get("retention") or {}, "trigger": trigger})
    return aid, e


def _record_row(db: Session, facts: ev.Facts, aid: str, e: TeachingEvent, j: dict, prior: dict | None,
                trigger: str, version: str, manifest: str) -> MasteryAssessment:
    row = MasteryAssessment(
        id=aid, event_id=e.id, user_id=facts.run.user_id, module_id=facts.run.module_id, scope=facts.run.scope,
        kc_id=j["subject"], kind=j["kind"], as_of_seq=j["as_of_seq"], recorded_seq=e.seq,
        assessed_at=_when(j["at"]), candidate_ids=[], accepted_ids=j["accepted_ids"], counter_ids=j["counter_ids"],
        excluded=[], missing_requirements=j["missing"], result=j["result"], previous=(prior or {}).get("result"),
        detail={"retention": j.get("retention") or {}, "coverage": j.get("coverage") or {},
                "verified_since": j.get("verified_since"), "next_allowed": j.get("next_allowed") or []},
        rubric_version=version, validator_version=VERSION, source_version=projection.source_version(manifest),
        supersedes_id=(prior or {}).get("assessment_id"), trigger=trigger, created_at=ev.now())
    db.add(row)
    return row


def _checkpoint_fresh(db: Session, profile: LearnerProfile, version: str, manifest: str) -> bool:
    ck = profile.assessment_state or {}
    if ck.get("version") != state_version(version, manifest):
        return False
    if not projection.kept(profile, manifest) or profile.projected_seq != profile.last_seq:
        return False
    last_real = db.execute(select(func.max(TeachingEvent.seq)).where(
        TeachingEvent.user_id == profile.user_id, TeachingEvent.module_id == profile.module_id,
        TeachingEvent.scope == profile.scope, TeachingEvent.kind != "assessment_recorded")).scalar() or 0
    return ck.get("point_seq", 0) >= last_real


def _profile(db: Session, user_id: str, module_id: str, scope: str) -> LearnerProfile | None:
    return db.execute(select(LearnerProfile).where(LearnerProfile.user_id == user_id,
                                                   LearnerProfile.module_id == module_id,
                                                   LearnerProfile.scope == scope)).scalar_one_or_none()


def _caught_up(db: Session, profile: LearnerProfile, version: str, manifest: str) -> dict | None:
    """The checkpoint's ledger with the facts after it added, for a look in the middle of a request
    (`apply` does the same at its end). None: only a replay can tell."""
    ck, last = profile.assessment_state or {}, profile.last_seq
    if (ck.get("version") != state_version(version, manifest) or ck.get("point_seq", 0) > last
            or not projection.kept(profile, manifest) or profile.projected_seq != last):
        return None
    events = _events(db, profile.user_id, profile.module_id, profile.scope, after=ck["point_seq"], until=last)
    if any(e["kind"] in REREAD for e in events):
        return None
    led = copy.deepcopy(ck["ledger"])
    rows = _rows_for(db, [e["id"] for e in events if e["kind"] != "assessment_recorded"], projection.row_versions(manifest))
    for e in events:
        ledger_add(led, e, rows.get(e["id"], []), version)
    return led


def current(db: Session, user_id: str, *, now: datetime | None = None, module_id: str = "singly",
            scope: str = DEFAULT_SCOPE, version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> dict:
    """Every subject judged now (read-only; nothing recorded): from the checkpoint and the facts
    after it, or from a replay of every fact when it is of another version, or when one of
    those facts changes how earlier answers are read."""
    at = (now or ev.now()).isoformat()
    profile = _profile(db, user_id, module_id, scope)
    if profile is None:
        js = judge_all(at, 0, projection.empty(manifest), ledger_empty(), {}, version, manifest)
        return {"as_of_seq": 0, "at": at, "judgements": js, "pstate": projection.empty(manifest),
                "ledger": ledger_empty()}
    if _checkpoint_fresh(db, profile, version, manifest):
        ck = profile.assessment_state
        pstate, led, prior = projection.state_of(profile, manifest), ck["ledger"], ck["subjects"]
    elif (led := _caught_up(db, profile, version, manifest)) is not None:
        pstate, prior = projection.state_of(profile, manifest), profile.assessment_state["subjects"]
    else:
        rp = replay(_events(db, user_id, module_id, scope), version, manifest)
        pstate, led, prior = rp.pstate, rp.led, rp.prior
    js = judge_all(at, profile.last_seq, pstate, led, prior, version, manifest)
    return {"as_of_seq": profile.last_seq, "at": at, "judgements": js, "pstate": pstate, "ledger": led}


def assess(db: Session, user_id: str, subject: str, *, as_of_seq: int | None = None,
           proposed_ids: list[str] | None = None, rubric_version: str = RUBRIC_VERSION,
           now: datetime | None = None, module_id: str = "singly", scope: str = DEFAULT_SCOPE,
           manifest: str = catalog.VERSION) -> dict:
    """The verification entry (doc 6.3), read-only. Every proposed id must be this
    student's evidence (an evidence row `le_` or a fact `te_`) at or before the cut;
    one that is not (unknown, another student's, after the cut, a chat line) rejects
    the whole call and says nothing about why. The judgement itself always reads the
    full history up to the cut: citing only the successes cannot hide a failure."""
    if subject not in subjects(rubric_version):
        raise AssessmentError(f"unknown subject {subject}")
    profile = _profile(db, user_id, module_id, scope)
    last = profile.last_seq if profile else 0
    cut = last if as_of_seq is None else as_of_seq
    if cut > last or cut < 0:
        return {"rejected": True, "reason": "evidence_mismatch"}
    events = _events(db, user_id, module_id, scope, until=cut)
    rp = Replay(rubric_version, manifest, needed(subject, rubric_version)).run(events)
    at = (now or ev.now()).isoformat()
    j = judge_all(at, cut, rp.pstate, rp.led, rp.prior, rubric_version, manifest,
                  needed(subject, rubric_version))[subject]
    out = {"subject": subject, "kind": j["kind"], "as_of_seq": cut, "assessed_at": at,
           "rubric_version": rubric_version, "validator_version": VERSION, "result": j["result"],
           "accepted_ids": j["accepted_ids"], "counter_ids": j["counter_ids"], "excluded": [],
           "missing_requirements": j["missing"], "next_allowed": j["next_allowed"],
           "retention": j.get("retention") or {}}
    if proposed_ids is None:
        return out
    facts = {e["id"]: e for e in events}
    by_event: dict[str, list] = {}
    for r in rp.rows.values():
        by_event.setdefault(r["event_id"], []).append(r)
    accepted, excluded = [], []
    for pid in proposed_ids:
        if not isinstance(pid, str):
            return {"rejected": True, "reason": "evidence_mismatch"}
        if pid in rp.rows:
            rows = [rp.rows[pid]]
        elif pid in facts:
            rows = by_event.get(pid, [])
            mine = [r for r in rows if j["kind"] != "skill" or r["kc_id"] == subject]
            rows = mine or rows
        else:
            return {"rejected": True, "reason": "evidence_mismatch"}
        why = [_why_not(r, j, subject) for r in rows] or ["not_evidence"]
        if None in why:
            accepted.append(pid)
        else:
            excluded.append({"id": pid, "reason": why[0]})
    out.update(candidate_ids=list(proposed_ids), accepted_ids=accepted, excluded=excluded)
    return out


_CLASS_REASON = {"assisted": "assisted", "assisted_wrong": "assisted", "after_example": "after_example",
                 "after_example_wrong": "after_example", "corrected": "not_first_attempt",
                 "retry_wrong": "not_first_attempt", "diagnostic": "prediction", "guided": "diagram_repair",
                 "unknown": "unsure_or_skipped", "invalid": "item_invalidated", "context": "context_only",
                 "misconception_pick": "counter_evidence", "independent_wrong": "counter_evidence"}


def _why_not(r: dict, j: dict, subject: str) -> str | None:
    """None if this row supports the judgement; else why it does not."""
    if r["id"] in j["accepted_ids"]:
        return None
    if j["kind"] == "skill" and r["kc_id"] != subject:
        return "other_skill"
    cls = r["classification"]
    if cls == "independent_correct":
        if not r["counted"]:
            return r.get("exclusion_reason") or "not_counted"
        return "replaced_or_outside_window"
    if cls == "misconception_avoid":
        return "not_needed" if r["eligible"] else (r.get("exclusion_reason") or "not_strong")
    if cls in ("corrected", "retry_wrong") and r.get("exclusion_reason") == "seen_before":
        return "seen_before"
    return _CLASS_REASON.get(cls) or r.get("exclusion_reason") or cls


def check(db: Session, profile: LearnerProfile, version: str = RUBRIC_VERSION,
          manifest: str = catalog.VERSION) -> dict:
    """Does what is stored equal a replay of the facts? The checkpoint (every
    subject's state and the ledger), and every judgement recorded since recording
    under this version began (`since`): none missing, none extra, none different."""
    events = _events(db, profile.user_id, profile.module_id, profile.scope)
    rp = replay(events, version, manifest)
    ck = profile.assessment_state or {}
    tag = state_version(version, manifest)
    since = ck.get("since", 0)

    def norm(subs):
        return {s: {k: v for k, v in e.items() if k != "assessment_id"} for s, e in (subs or {}).items()}

    expected = [(c["seq"], c["subject"], c["judgement"]["result"], c["judgement"]["codes"]) for c in rp.changes
                if c["seq"] > since]
    got = [(e["payload"]["as_of_seq"], e["payload"]["subject"], e["payload"]["result"], e["payload"]["missing"])
           for e in events if e["kind"] == "assessment_recorded" and _mine(e["payload"], version, manifest)]
    return {"version_current": ck.get("version") == tag,
            "state_equal": ck.get("version") == tag and norm(ck.get("subjects")) == norm(rp.prior)
            and ck.get("ledger") == rp.led,
            "since": since, "records_equal": expected == got,
            "missing_records": [x for x in expected if x not in got],
            "extra_records": [x for x in got if x not in expected]}


# ── a challenge: what could close the gaps ─────────────────────────────────────

SAY_PLAN = {
    "nothing_missing": "This skill is already checked. Nothing to challenge right now.",
    "not_due": "This skill is already checked; its next check is not due yet.",
    "bank_gap": "There are no new exercises for this skill yet.",
    "no_unseen": "You have already seen every exercise that could check this. More are being added.",
}


def _candidates(kc: str, seen: set[str], mids_needed: set[str], version: str, manifest: str) -> list[dict]:
    """Unseen, unreserved item forms: those of this skill, and any that offer a
    misconception still waiting for counter-evidence."""
    forms: dict[tuple, dict] = {}
    for e in bank(version, manifest):
        if e["reserved"] or e["exposure"] in seen:
            continue
        if e["kc"] != kc and not (set(e["mids"]) & mids_needed):
            continue
        key = (e["item_key"], e["build"].get("intra"), e["target"] if ":fill_blank" in e["item_key"] else None)
        c = forms.setdefault(key, {"item_key": e["item_key"], "build": dict(e["build"]), "kc": e["kc"],
                                   "family": e["family"], "facet": e["facet"], "context": e["context"],
                                   "mids": set()})
        if e["target"] == "line":                     # find_bug: the line is the sample, the fix offers the options
            c["family"] = e["family"]
        c["mids"].update(e["mids"])
    out = []
    for c in forms.values():
        source, op, qtype = tasks.parse(c["item_key"])
        # a targeted find_bug shows m as THE bug when it can: no wrong fix offers it then
        c["counter_ok"] = not (qtype == "find_bug" and any(mc.authored_for(op, "find_bug", m, role="bug")
                                                           for m in c["mids"] & mids_needed))
        out.append(c)
    return sorted(out, key=lambda c: (c["item_key"], c["build"].get("intra") or 0, c["build"].get("seed") or 0))


def plan_for(kc: str, j: dict, pstate: dict, version: str = RUBRIC_VERSION,
             manifest: str = catalog.VERSION) -> dict:
    """Unseen items that could close one skill's gaps, best first, at most MAX_PLAN
    (doc 6.2: a repeat, a new number or an immediate retry never refreshes a first
    try; a reserved item is only for a delayed retention check). Each succeeds only if
    the student answers it right on the first try: the plan assumes nothing."""
    k = knobs(kc, version)
    home = set(rubric(version)["skills"][kc].get("home_contexts") or [])
    seen = seen_keys(pstate)
    if j["result"] == "verified":
        if (j.get("retention") or {}).get("status") != "due":
            why = "not_due" if (j.get("retention") or {}).get("status") == "not_due" else "nothing_missing"
            return {"items": [], "why": why, "say": SAY_PLAN[why]}
        es = [e for e in bank(version, manifest) if e["kc"] == kc and e["exposure"] not in seen]
        pool = [e for e in es if e["reserved"]] or ([] if k["retention_requires_reserved"] else es)
        if not pool:
            return {"items": [], "why": "no_unseen", "say": SAY_PLAN["no_unseen"]}
        e = pool[0]
        return {"items": [{"item_key": e["item_key"], "purpose": "assessment" if e["reserved"] else "challenge",
                           "target": None, "intra": e["build"].get("intra"), "seed": e["build"].get("seed"),
                           "covers": ["retention"]}], "why": "retention", "say": None}
    codes = set(j["codes"])
    if not codes - {"insufficient_bank"}:
        return {"items": [], "why": "bank_gap", "say": SAY_PLAN["bank_gap"]}
    cov = j.get("coverage") or {}
    have_f, have_facet = set(cov.get("families") or []), set(cov.get("facets") or [])
    after_f, fail_ctx = set(cov.get("after_failure_families") or []), cov.get("failure_context")
    transfer_have = len(cov.get("transfer") or [])
    mneed = {m["misconception"]: {"by": m["by"], "got": set(m.get("got") or []), "need": m["need"]}
             for m in j["missing"] if m["code"] == "need_targeted_counterevidence"}
    cands = _candidates(kc, seen, set(mneed), version, manifest)
    picked: list[dict] = []
    while cands and len(picked) < MAX_PLAN:
        def score(c):
            sc, why, target = 0, [], None
            mine = c["kc"] == kc
            if mine and {"need_families", "recheck_due"} & codes and c["family"] not in have_f:
                sc, why = sc + 3, why + ["family"]
            if mine and "need_facets" in codes and c["facet"] not in have_facet:
                sc, why = sc + 2, why + ["facet"]
            if mine and "need_transfer" in codes and transfer_have < k["min_transfer"] and c["context"] not in home:
                sc, why = sc + 2, why + ["transfer"]
            if mine and "need_after_failure" in codes and c["family"] not in after_f:
                sc, why = sc + 2, why + ["after_failure"]
            if mine and "need_cross_context" in codes and c["context"] != fail_ctx:
                sc, why = sc + 1, why + ["cross_context"]
            if c["counter_ok"]:
                for m, info in sorted(mneed.items()):
                    where = c["context"] if info["by"] == "operations" else c["family"]
                    if m in c["mids"] and len(info["got"]) < info["need"] and where not in info["got"]:
                        sc, why, target = sc + 3, why + ["counter"], m
                        break
            return sc, why, target
        scored = [(score(c), c) for c in cands]
        best = max(scored, key=lambda t: t[0][0])
        (sc, why, target), c = best
        if sc <= 0:
            break
        picked.append({"item_key": c["item_key"], "purpose": "challenge", "target": target,
                       "intra": c["build"].get("intra"), "seed": c["build"].get("seed"), "covers": why})
        # one fill-in blanks every line at once: its other lines come with it (seen after this)
        cands = [x for x in cands if x is not c
                 and not (":fill_blank" in c["item_key"] and x["item_key"] == c["item_key"])]
        if c["kc"] == kc:
            have_f.add(c["family"])
            if c["facet"]:
                have_facet.add(c["facet"])
            if c["context"] not in home:
                transfer_have += 1
            after_f.add(c["family"])
            fail_ctx = fail_ctx if c["context"] == fail_ctx else "__covered__"
        if target:
            info = mneed[target]
            info["got"].add(c["context"] if info["by"] == "operations" else c["family"])
    if not picked:
        why = "no_unseen" if codes - {"insufficient_bank"} else "bank_gap"
        return {"items": [], "why": why, "say": SAY_PLAN[why]}
    return {"items": picked, "why": "gaps", "say": None}


def challenge_plan(db: Session, user_id: str, kc: str, *, now: datetime | None = None, module_id: str = "singly",
                   scope: str = DEFAULT_SCOPE, version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION) -> dict:
    if kc not in rubric(version)["skills"]:
        raise AssessmentError(f"unknown skill {kc}")
    cur = current(db, user_id, now=now, module_id=module_id, scope=scope, version=version, manifest=manifest)
    return plan_for(kc, cur["judgements"][kc], cur["pstate"], version, manifest)


# ── the student's own view ─────────────────────────────────────────────────────

SAY_RESULT = {
    "unknown": "Not started yet.",
    "learning": "Practising. Nothing done fully on your own yet.",
    "provisional": "Done on your own in some exercises. A few more kinds will confirm it.",
    "verified": "Checked: you did this on your own, in different kinds of exercises.",
    "needs_check": "Checked before. Something since then says it is worth checking again.",
}
# An operation is not checked by kinds of exercise (judge_operation): every step on a
# first try, the whole operation once, each boundary case; a scope, everything in it.
SAY_RESULT_OPERATION = {
    "provisional": "Some of it done on your own. Every step, and the whole operation once, will confirm it.",
    "verified": "Checked: every step on your own, first try, and the whole operation once.",
}
SAY_RESULT_SCOPE = {
    "provisional": "Some of it done on your own. Every skill and operation in it will confirm it.",
    "verified": "Checked: every skill and operation in it.",
}
SAY_RETENTION = {
    "not_due": "A later check is planned for {due}.",
    "due": "Time for a later check: do one new exercise on your own.",
    "retained": "Still right on your own on {when}, a week or more after it was checked.",
}


def _say_missing(m: dict, operation_cases: dict) -> str | None:
    code = m["code"]
    more = max(0, (m.get("need") or 0) - (m.get("have") or 0))
    if code == "need_families":
        return f"Do it on your own in {more} more kind{'s' if more != 1 else ''} of exercise."
    if code == "need_facets":
        return "Show it another way too: find a bug, change a diagram, or write the code."
    if code == "need_transfer":
        return "Use it in an operation where you have not practised it yet."
    if code == "need_after_failure":
        return f"Since your last miss, get it right on your own in {more} more kind{'s' if more != 1 else ''} of exercise."
    if code == "need_cross_context":
        return "Since your last miss, get it right in a different operation too."
    if code == "need_targeted_counterevidence":
        return "Get a few new exercises right that test the mistake you made earlier."
    if code == "recheck_due":
        return f"Your checks are more than {m.get('window_days')} days old: do it once more on your own."
    if code == "insufficient_bank":
        return "There are not enough different exercises to check this yet. More are being added."
    if code == "steps":
        return "Get every step of it right on your own."
    if code == "end_to_end":
        return "Write or put together the whole operation on your own once."
    if code == "boundary":
        return f"Try it on {operation_cases.get(m.get('case'), 'a special case')}."
    if code in ("skills", "operations"):
        n = len(m.get("ids") or [])
        return f"{n} {'skill' if code == 'skills' else 'operation'}{'s' if n != 1 else ''} still to check."
    return None


def _day(iso: str | None, offset_min: int = 0) -> str | None:
    """A time's calendar day for the reader. `offset_min` is the page's
    Date.getTimezoneOffset() (UTC minus local time, in minutes): a lesson finished at
    7 pm in California is the 23rd there, not the UTC 24th. 0 = the UTC day."""
    if not iso:
        return None
    if not offset_min:
        return iso[:10]
    t = _when(iso)
    if t.tzinfo is not None:
        t = t.astimezone(timezone.utc).replace(tzinfo=None)
    return (t - timedelta(minutes=offset_min)).date().isoformat()


# The kind of exercise beside its title in "Independent work": in a lesson, Remove at
# Head as a fill-in, a bug hunt and an ordering share one title, and "checked in
# different kinds of exercises" must be checkable from the list itself.
SOURCE_KINDS = ("fill_blank", "find_bug", "ordering")


def last_verified(db: Session, user_id: str, *, module_id: str = "singly", scope: str = DEFAULT_SCOPE,
                  version: str | None = None) -> dict[str, int]:
    """{subject: the number of the last fact after which it was judged verified}, by any version of the
    rubric (or by one): what a learner was told then stays what they were told."""
    rows = db.execute(select(MasteryAssessment.kc_id, MasteryAssessment.recorded_seq)
                      .where(MasteryAssessment.user_id == user_id, MasteryAssessment.module_id == module_id,
                             MasteryAssessment.scope == scope, MasteryAssessment.result == "verified",
                             *([MasteryAssessment.rubric_version == version] if version else [])).order_by(MasteryAssessment.recorded_seq)).all()
    return {r.kc_id: r.recorded_seq for r in rows}


def progress(db: Session, user_id: str, *, now: datetime | None = None, module_id: str = "singly",
             scope: str = DEFAULT_SCOPE, version: str = RUBRIC_VERSION, manifest: str = catalog.VERSION,
             tz_offset_min: int = 0) -> dict:
    """The student's own read-only view (doc 8.1 GET /me/progress): every conclusion
    with where it came from, its coverage, the last check and what is still missing,
    in plain words. Never a misconception's name, a probability, a reserved item or
    anything not yet shown to the student. Days are the reader's (`tz_offset_min`, the
    page's Date.getTimezoneOffset(); 0 = UTC days)."""
    def day(iso: str | None) -> str | None:
        return _day(iso, tz_offset_min)

    from . import next_rules
    from .memory import task_name
    cur = current(db, user_id, now=now, module_id=module_id, scope=scope, version=version, manifest=manifest)
    js = cur["judgements"]
    led = cur["ledger"]
    rows = {x["id"]: x for x in led["rows"]}
    r = rubric(version)
    names = {k: next_rules.skill_words(k)["name"] for k in catalog.kcs(manifest)}      # as the learner's other pages call them
    inst_ids = {rows[i]["instance"] for j in js.values() for i in j["accepted_ids"] if i in rows}
    titles, kinds = {}, {}
    if inst_ids:
        for iid, pub in db.execute(select(TeachingInstance.id, TeachingInstance.public_payload)
                                   .where(TeachingInstance.id.in_(inst_ids),
                                          TeachingInstance.issued_at.isnot(None))).all():
            titles[iid] = (pub or {}).get("title")
            kinds[iid] = (pub or {}).get("kind") if (pub or {}).get("kind") in SOURCE_KINDS else None
    checked = {}
    for a in db.execute(select(MasteryAssessment.kc_id, MasteryAssessment.assessed_at)
                        .where(MasteryAssessment.user_id == user_id, MasteryAssessment.module_id == module_id,
                               MasteryAssessment.scope == scope, MasteryAssessment.rubric_version == version,
                               MasteryAssessment.result == "verified")
                        .order_by(MasteryAssessment.recorded_seq)).all():
        checked[a.kc_id] = a.assessed_at.isoformat()

    def entry(s: str, name: str | None) -> dict:
        j = js[s]
        cases = {c["id"]: c.get("say") for c in (r["operations"].get(s[3:]) or {}).get("boundary_cases") or []} \
            if s.startswith("op:") else {}
        sources, listed = [], set()
        for i in j["accepted_ids"]:
            x = rows.get(i)
            if x is None or x["instance"] not in titles or x["instance"] in listed:
                continue                                # one exercise once (a fill-in checks several steps)
            listed.add(x["instance"])
            sources.append({"exercise": titles[x["instance"]] or task_name(x["item_key"]),
                            "kind": kinds.get(x["instance"]), "on": day(x["at"]),
                            "how": "on your own, first try"})
        by_kind = SAY_RESULT_OPERATION if s.startswith("op:") else SAY_RESULT_SCOPE if s.startswith("scope:") else {}
        out = {"id": s, "name": name, "status": j["result"], "says": by_kind.get(j["result"]) or SAY_RESULT[j["result"]],
               # a day only for what was checked by today's reading of the record, now or before
               "checked_on": day(checked.get(s)) if j["result"] in ("verified", "needs_check") else None,
               "sources": sources,
               "still_needed": [t for t in dict.fromkeys(_say_missing(m, cases) for m in j["missing"]) if t]}
        ret = j.get("retention") or {}
        if ret.get("status") in SAY_RETENTION:
            out["later_check"] = {"status": ret["status"],
                                  "says": SAY_RETENTION[ret["status"]].format(due=day(ret.get("due_at")),
                                                                              when=day(ret.get("retained_at")))}
        return out

    skills = [entry(kc, names.get(kc)) for kc in sorted(r["skills"])]
    ops = [entry(f"op:{op}", (TEMPLATES.get(op) or {}).get("title") or op) for op in r["operations"]]
    scopes = [entry(f"scope:{sid}", sc.get("say")) for sid, sc in r["scopes"].items()]
    pst = cur["pstate"]
    by_class: dict[str, int] = {}
    for v in (pst.get("kcs") or {}).values():
        for c, n in (v.get("by_class") or {}).items():
            by_class[c] = by_class.get(c, 0) + n
    return {"as_of": day(cur["at"]), "rubric_version": version, "scopes": scopes, "skills": skills,
            "operations": ops,
            "practice": {"answers": sum(by_class.values()),
                         "on_your_own_first_try": by_class.get("independent_correct", 0),
                         "with_help": by_class.get("assisted", 0) + by_class.get("assisted_wrong", 0)}}


# ── a correction ───────────────────────────────────────────────────────────────

def invalidate(db: Session, instance_ids: list[str], *, reason: str, by: str) -> dict:
    """An item served with a fault (two right answers, a wrong key): its answers stop
    counting for anything (doc 3.3, 5.3). Appends one `evidence_invalidated` fact per
    student and re-judges in the same transaction (a skill verified on it becomes
    needs_check). The facts themselves are never edited.

    The items may come from several runs. The one fact is written in the run of the item
    named last and holds for all of them, so a reader of one run finds the corrections of
    its items with `events.withdrawn`, not among that run's facts."""
    from . import orchestrator               # the orchestrator imports this module
    from ...models.teaching import TeachingRun
    found = {i.id: i for i in db.execute(select(TeachingInstance)
                                         .where(TeachingInstance.id.in_(instance_ids))).scalars()}
    out = {"unknown": sorted(set(instance_ids) - set(found)), "students": 0, "recorded": 0}
    groups: dict[tuple, list[TeachingInstance]] = {}
    for i in (found[k] for k in dict.fromkeys(instance_ids) if k in found):    # in the order they were named
        run = db.get(TeachingRun, i.run_id)
        groups.setdefault((run.user_id, run.module_id, run.scope), []).append(i)
    for (_user, _module, _scope), items in sorted(groups.items()):
        run = db.get(TeachingRun, items[-1].run_id)
        facts = ev.Facts(db, run, run.revision, request_id="tool_" + uuid.uuid4().hex[:20])
        facts.add("evidence_invalidated", {"instance_ids": sorted(i.id for i in items), "reason": reason, "by": by})
        orchestrator._project(db, facts)
        out["students"] += 1
        out["recorded"] += sum(1 for e in facts.events if e.kind == "assessment_recorded")
    db.commit()
    return out

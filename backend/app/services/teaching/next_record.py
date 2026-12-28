"""A learner's record as next_step.py reads it (TA6.6 Phases E to G). Only reads.

    read(db, user_id, ...)   everything there is: what Group A's rule and `agent_memory` go by
    only_run=run_id          one plan: what the memory ablation (`agent`) may go by. Its answers,
                             its starting point and the course's own progress, and no other
                             plan's; no skill counts as verified. What was seen, explained or
                             withdrawn stays whole: that decides what may be asked at all, never
                             what is said of the learner

An answer to a question that was withdrawn (assessment.invalidate) counts for nothing here: the
projection leaves it out of the evidence, and `own_questions` out of Unit 1's practice.

`of` is the pure part, for tests: a projection's state and the rest in, a Record out.
"""
from __future__ import annotations

from datetime import datetime
from itertools import count

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import LearnerProfile, TeachingEvent, TeachingInstance, TeachingRun
from .. import curriculum
from .. import game_master as gm
from . import assessment, placement_first, placement_report, projection, runtime, tally, unit_bank
from . import events as ev
from .next_step import Record

ANSWERS = ("answer_graded", "probe_answered", "repair_performed", "skipped", "item_closed", "evidence_invalidated",
           "invalid_item")                 # after one of these, what was suggested before is worked out again


def _when(iso: str | None) -> datetime | None:
    return datetime.fromisoformat(iso) if iso else None


def told_at(pstate: dict) -> dict[str, datetime]:
    """{skill: when the learning profile last explained it}."""
    told: dict[str, datetime] = {}
    for t in pstate.get("told") or ():
        for kc in t["skills"]:
            told[kc] = max(told.get(kc, datetime.min), _when(t["at"]))
    return told


def of(pstate: dict, *, at: datetime, as_of_seq: int = 0, judged: dict | None = None, mastery: dict | None = None,
       open_units=None, found=placement_report.NONE, done: dict | None = None, barred=(), unit: str | None = None,
       only_run: str | None = None) -> Record:
    mastery, told = mastery or {}, told_at(pstate)
    if only_run is None:
        kept = pstate["whole"]
    else:                                          # `read` has seen to it when the last answer was in another plan
        kept = pstate["plan"] if pstate["plan"]["run"] == only_run else tally.record()
    log = {kc: [e for e in es if only_run is None or e["run"] == only_run] for kc, es in pstate["log"].items()}
    judged = judged or {}
    if only_run is not None:                       # a skill verified in another plan is not this plan's to speak of
        judged = {}
    return Record(
        at=at, as_of_seq=as_of_seq, skills=kept["skills"], worked=kept["worked"], log={kc: es for kc, es in log.items() if es},
        seen=frozenset(assessment.seen_keys(pstate)),
        taught={f: _when(t["at"]) for f, t in (pstate.get("taught") or {}).items() if t.get("at")},
        told=told, mastery=mastery, levels={op: gm.level_state(mastery, op)[1] for op in curriculum.ALL_UNIT_OPS},
        next_op={u.id: curriculum.next_op_in_unit(u, mastery, {op: (mastery.get(op) or {}).get("last_seen") for op in u.ops})
                 for u in curriculum.UNITS},
        open_units=tuple(open_units if open_units is not None else (u.id for u in curriculum.UNITS)),
        found=found, judged=judged, done=done or {}, barred=frozenset(barred), unit=unit)


def _of_plan(db: Session, profile: LearnerProfile, pstate: dict, run_id: str) -> dict:
    """The state with one plan's own answers in `plan`. The projection keeps those of the plan the
    last answer was in; an earlier plan's are read from the facts."""
    if pstate["plan"]["run"] == run_id or not db.execute(select(TeachingEvent.id).where(
            TeachingEvent.run_id == run_id, TeachingEvent.kind.in_((*projection.ANSWER_KINDS, "skipped"))).limit(1)).scalar():
        return pstate
    mine = tally.record()
    for kc, e in projection.entries(projection.events_after(db, profile, 0)):
        if e["run"] == run_id:
            tally.note(mine, kc, e)
    return dict(pstate, plan={"run": run_id, **mine})


def own_questions(db: Session, user_id: str, module_id: str, scope: str, only_run: str | None, withdrawn) -> dict[str, str]:
    """How each Unit 1 practice question (unit_bank.py) went the last time it was on screen. They
    are not in the evidence: no answer to one says anything about a skill. A showing that was
    withdrawn did not happen here: the one before it stands, and without one the question is not done."""
    q = (select(TeachingInstance.id, TeachingInstance.item_key, TeachingEvent.payload)
         .join(TeachingEvent, TeachingEvent.instance_id == TeachingInstance.id)
         .where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope,
                TeachingEvent.kind == "item_closed", TeachingInstance.item_key.in_(list(unit_bank.items())))
         .order_by(TeachingEvent.seq))
    if only_run is not None:
        q = q.where(TeachingEvent.run_id == only_run)
    return {key: (p or {}).get("how") for iid, key, p in db.execute(q).all() if iid not in withdrawn}


def last_answer_seq(db: Session, user_id: str, module_id: str, scope: str) -> int:
    """The last fact that could change what is suggested."""
    return db.execute(select(TeachingEvent.seq).where(
        TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope,
        TeachingEvent.kind.in_(ANSWERS)).order_by(TeachingEvent.seq.desc()).limit(1)).scalar() or 0


def last_lesson_unit(db: Session, user_id: str, module_id: str, scope: str, only_run: str | None = None) -> str | None:
    """The unit of the last lesson with a finished question: where the learner chose to be."""
    q = (select(TeachingRun.focus, TeachingRun.state).where(
        TeachingRun.user_id == user_id, TeachingRun.module_id == module_id, TeachingRun.scope == scope,
        TeachingRun.objective.like("lesson:%")).order_by(TeachingRun.updated_at.desc(), TeachingRun.started_at.desc()))
    if only_run is not None:
        q = q.where(TeachingRun.id == only_run)
    for at in count(0, 20):                       # a few at a time: it is nearly always the first
        rows = db.execute(q.offset(at).limit(20)).all()
        for focus, state in rows:
            if any(f.get("how") != "skipped" for f in (state or {}).get("finished") or ()):
                return (focus or {}).get("unit")
        if len(rows) < 20:
            return None


def read(db: Session, user_id: str, module_id: str = "singly", scope: str = "agent_practice", *, mastery=None, found=None,
         only_run: str | None = None) -> Record:
    """`mastery`, `found`: what the caller has read already (orchestrator._here)."""
    profile = db.execute(select(LearnerProfile).where(
        LearnerProfile.user_id == user_id, LearnerProfile.module_id == module_id,
        LearnerProfile.scope == scope)).scalar_one_or_none()
    pstate = projection.up_to_date(db, profile) if profile is not None else projection.empty()
    if only_run is not None and profile is not None:
        pstate = _of_plan(db, profile, pstate, only_run)
    gone = ev.withdrawn(db, user_id, module_id, scope)
    if mastery is None:
        mastery = gm.get_mastery_map(db, user_id, module_id)
        mastery.open_units = runtime.map_open()
    if found is None or only_run is not None:
        past = placement_first.history(db, user_id, module_id, scope)
        if only_run is not None:
            past = [a for a in past if only_run in a["runs"]]
        found = placement_report.found(past, gone.values())
    judged = assessment.current(db, user_id, module_id=module_id, scope=scope)["judgements"] if only_run is None else None
    return of(pstate, at=ev.now(), as_of_seq=ev.last_seq(db, user_id, module_id, scope), judged=judged, mastery=mastery,
              open_units=[u.id for i, u in enumerate(curriculum.UNITS) if curriculum.unit_unlocked(i, mastery)],
              found=found, done=own_questions(db, user_id, module_id, scope, only_run, gone),
              barred=[key for key in gone.values() if unit_bank.is_own(key)],
              unit=last_lesson_unit(db, user_id, module_id, scope, only_run), only_run=only_run)


__all__ = ["read", "of", "own_questions", "last_answer_seq", "last_lesson_unit"]

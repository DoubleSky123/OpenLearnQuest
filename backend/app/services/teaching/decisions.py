"""Teaching decisions (doc 7.1-7.4, 8.1, 8.4): one teaching_decisions row per
decision, with what the policy was given, what it proposed, whether the guards let
it run, and what ran.

Who decides (`mode_for`):
  rule     the rule (or a challenge's fixed list, or a placement-first run's route)
           decides inside the request; the row is written already executed.
  agent    TUTOR_AGENT_MODE=on and the run's policy is agent / agent_memory. The model
           is never called inside a request or a database transaction:
             inside an item  the move commits with `pending` and a row `requested`;
                             the route answers 202 and runs `resolve` after the response.
                             resolve calls the planner (no transaction held), then locks
                             the run and executes only if the run is still at the
                             revision the decision was asked at (a move in between, a
                             decline included, makes it stale: nothing runs).
             between items   asked ahead (at item close, and when the plan opens): resolve
                             builds the chosen item without touching the screen; `next`
                             issues it if it is ready, else the rule decides at once and
                             the row is `superseded` (fallback not_ready).
                             A question withdrawn meanwhile (`evidence_invalidated`): the answer is
                             kept and not used, and the rule decides from what is left.
           A planner failure (timeout, refusal, 429, the circuit open, invalid JSON) or a
           proposal the guards refuse runs the rule's proposal, computed from the same
           eligible set when the decision was asked (doc 8.4).
  shadow   TUTOR_AGENT_MODE=shadow with an agent policy: the rule decides and runs, and
           the agent is asked on the side after the response; its answer is checked and
           kept in the row only. No fact, nothing on screen: the student's view, items
           and grades are exactly the rule's.

The memory the planner gets: agent = this run only (memory mode none), agent_memory
= the structured profile and episodes. Never the old tutor's chat (mode chat). For
`agent` every field the model reads, and the order of its cards, comes from this run
and the permitted pool alone (TA6.5 section 5): the last item, the hypotheses and the
shortlist read `planner_view`, never another run; eligibility (what may be served,
what was seen) still reads the whole record, so no safety exclusion is weakened.
A question found faulty (`events.withdrawn`) says nothing to either group's planner, in
whichever run that was recorded: no state, hypothesis, last result or placement group.
A decision asked before the correction keeps the input it had.

Before a decision is asked of the model (TA6.5 section 7): the plan's budget
(MAX_DECISIONS, shadow decisions included) and the student's rate (RATE_PER_MIN
decisions a minute) are checked; over either, the rule decides at once and the record
says why (budget / rate_limited). No call is made to find that out.
`replay` re-checks a stored proposal without calling the model (offline replay).

A lesson question in Group B (TA6.5 phase C) is decided under contract v2
(lesson_teacher.build, guards.check_lesson): the model also writes Mira's words,
checked before they show, and its budget is planner.LESSON_BUDGET_S. A question the
student typed reaches the model from memory (`hold_question`, taken once by `resolve`)
and is never written to the decision row: the row keeps its class only. A process
that restarts in between loses it, and the rule's reply runs (reason stale).
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import threading
import time
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...models.teaching import LearnerProfile, TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from . import actions as A
from . import candidates as C
from . import events as ev
from . import assessment, follow_ups, guards, lesson_teacher, memory, next_rules, planner, projection, runtime, tasks, unit_bank
from .policies import POLICY_VERSION, Proposal

VERSION = "d10"                 # d10: a question about an idea carries the way to explain it, chosen from earlier lessons (`how`), and what
                                # the reply has to keep to (`must`). d9: a lesson question's planner reads the conversation on it (labels, the student's words
                                # laid over for the call only), and without its line Mira's own teaching runs, not
                                # Group A's hint; what was tidied on an answer is on its verdict (`adjusted`).
                                # d8 (TA6.6 E to G): an answer whose record was corrected meanwhile is kept and not
                                # used (`evidence_withdrawn`). d7: what comes next under contract v3 (`path`: the learning map's
                                # decision), and the versions of its rules; d6 (TA6.6 B): a question found faulty says nothing to a planner, whichever run
                                # holds the correction; its last result reads `withdrawn`.
                                # d5 (TA6.5 C): lesson questions under contract v2, Mira's words checked, the
                                # question text held in memory only; d4: budget + rate checked before asking,
                                # shadow counted, agent = this run only; d3: TUTOR_AGENT_MODEL=off (model_off)
RETRY_AFTER_MS = 600            # how often the page re-reads while a decision is pending
GRACE_S = 2.0                   # past the planner's budget, a pending decision is orphaned
MAX_DECISIONS = 60              # model decisions per run, shadow ones included (the planner's budget)
RATE_PER_MIN = 10               # model decisions per student per minute, shadow ones included
PLAN_PURPOSES = ("practice", "review", "transfer", "challenge", "diagnose", "assessment")
ACTIVE = ("requested", "calling")
SHADOW_ACTIVE = ("shadow", "shadow_calling")


# ── a typed question, in memory only ───────────────────────────────────────────

HELD_S = 120.0                 # a question not picked up by then is dropped
_held: dict[str, tuple[str, float]] = {}
_held_lock = threading.Lock()


def hold_question(decision_id: str, text: str) -> None:
    """The text of the question a decision answers, for `resolve` only: never stored."""
    now = time.monotonic()
    with _held_lock:
        for k in [k for k, (_, at) in _held.items() if now - at > HELD_S]:
            _held.pop(k, None)
        if len(_held) < 1000:
            _held[decision_id] = (text, now)


def take_question(decision_id: str) -> str | None:
    with _held_lock:
        got = _held.pop(decision_id, None)
    if got is None or time.monotonic() - got[1] > HELD_S:
        return None
    return got[0]


def open_session() -> Session:
    """resolve's own session (tests swap in theirs)."""
    from ...database import SessionLocal
    return SessionLocal()


def make_client():
    """The planner's client (tests swap in a fake one); None = anthropic_client's."""
    return None


def versions(inp: dict | None = None) -> dict:
    """What a decision was made under. `context` is the version of the context it read (a
    record with a placement reads a newer one, memory.CONTEXT_PLACED)."""
    read = ((inp or {}).get("trace") or {}).get("context_version")
    return {"policy": POLICY_VERSION, "candidates": C.VERSION, "prompt": planner.PROMPT_VERSION,
            "guards": guards.VERSION, "decisions": VERSION, "context": read or memory.CONTEXT_VERSION,
            **({"rules": next_rules.VERSION, "choice": next_step_version(), "projection": projection.VERSION,
                "assessment": assessment.VERSION, "rubric": assessment.RUBRIC_VERSION, "follow_ups": follow_ups.rule(),
                "unit_bank": unit_bank.VERSION} if runtime.path_on() else {})}


def next_step_version() -> str:
    from . import next_step as steps
    return steps.VERSION


# Plans no model ever decides: a challenge's fixed list, a placement-first run's route.
CODE_PLANS = ("fixed", "placement")


def mode_for(run: TeachingRun) -> str:
    """rule | agent | shadow (see the module docstring). With the model switched off
    (TUTOR_AGENT_MODEL=off) every plan is decided by the rule, whatever it was given."""
    if (run.state or {}).get("plan") in CODE_PLANS:
        return "rule"
    if run.assigned_policy not in ("agent", "agent_memory"):
        return "rule"
    if not runtime.model_on():
        return "rule"
    return "shadow" if runtime.mode() == "shadow" else "agent"


def switched_off(run: TeachingRun) -> bool:
    """The model would decide for this plan, but it is switched off: the rule's
    decision is a fallback (reason model_off), so the record says why."""
    return ((run.state or {}).get("plan") not in CODE_PLANS and run.assigned_policy in ("agent", "agent_memory")
            and runtime.mode() == "on" and not runtime.model_on())


def memory_mode(run: TeachingRun) -> str:
    return "structured" if run.assigned_policy == "agent_memory" else "none"


def digest(inp: dict) -> str:
    raw = json.dumps(inp, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


# ── what a between-item decision reads ────────────────────────────────────────

def snapshot(db: Session, run, state: dict) -> C.Snapshot:
    """The record the candidate filters and the rule read, from the facts: every
    target this student was shown (any run, this scope), the plan items they closed
    (oldest first), skills whose retention check is due, unresolved misconceptions. An
    item found faulty since is still one they closed, and says so (`withdrawn`)."""
    scope = (TeachingEvent.user_id == run.user_id, TeachingEvent.module_id == run.module_id,
             TeachingEvent.scope == run.scope)
    exposures: dict[str, dict] = {}
    for payload in db.execute(select(TeachingEvent.payload).where(*scope, TeachingEvent.kind == "item_issued")
                              ).scalars():
        keys = (payload or {}).get("target_keys") or {}
        for key in [*keys.values(), *tasks.shown_keys((payload or {}).get("item_key"), keys)]:
            exposures.setdefault(key, {"issued": 0})["issued"] += 1
    closed = []
    gone = ev.withdrawn(db, run.user_id, run.module_id, run.scope)
    rows = db.execute(select(TeachingEvent.payload, TeachingEvent.occurred_at, TeachingInstance.item_key,
                             TeachingInstance.purpose, TeachingEvent.run_id, TeachingEvent.instance_id)
                      .join(TeachingInstance, TeachingInstance.id == TeachingEvent.instance_id)
                      .where(*scope, TeachingEvent.kind == "item_closed")
                      .order_by(TeachingEvent.seq)).all()
    for payload, at, item_key, purpose, run_id, instance_id in rows:
        if purpose not in PLAN_PURPOSES:
            continue
        p = payload or {}
        parts = item_key.split(":")
        attempts = p.get("attempts") or {}
        perfect = (p.get("how") in ("independent", "corrected") and not p.get("helps")
                   and all(n == 1 for n in attempts.values()))
        closed.append({"item_key": item_key, "op": parts[1] if parts[0] == "op" else None,
                       "qtype": parts[2] if parts[0] == "op" else None, "purpose": purpose,
                       "how": p.get("how"), "perfect": perfect, "at": at.isoformat() if at else None,
                       "run_id": run_id, "withdrawn": instance_id in gone})
    profile = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == run.user_id,
                                                      LearnerProfile.module_id == run.module_id,
                                                      LearnerProfile.scope == run.scope)).scalar_one_or_none()
    subjects = ((profile.assessment_state or {}).get("subjects") or {}) if profile else {}
    due = tuple(sorted(s for s, j in subjects.items() if s.startswith("KC") and (j or {}).get("retention") == "due"))
    ms = (profile.misconception_states or {}) if profile else {}
    unresolved = tuple(sorted(m for m, v in ms.items() if (v or {}).get("status") in ("active", "suspected")))
    run_items = [f["item_key"] for f in state.get("finished") or []]
    return C.Snapshot(exposures=exposures, closed=closed, run_items=run_items, retention_due=due,
                      unresolved=unresolved)


def run_tags(db: Session, run) -> tuple:
    """The misconceptions execution tagged on this run's own wrong picks (oldest
    first), without the questions found faulty since, whichever run holds the correction:
    the only hypotheses an `agent` decision may start from."""
    out: dict[str, None] = {}
    gone = ev.withdrawn(db, run.user_id, run.module_id, run.scope)
    for payload, instance_id in db.execute(select(TeachingEvent.payload, TeachingEvent.instance_id)
                                           .where(TeachingEvent.run_id == run.id,
                                                  TeachingEvent.kind.in_(("answer_graded", "probe_answered")))
                                           .order_by(TeachingEvent.seq)):
        p = payload or {}
        if p.get("outcome") == "wrong" and instance_id not in gone:
            for m in p.get("misconception_candidates") or ():
                out.setdefault(m)
    return tuple(out)


def planner_view(db: Session, run, snap: C.Snapshot) -> C.Snapshot:
    """What the planner's fields and card order may read: the whole record for
    agent_memory; for agent, this run only (the plan items closed in it, the
    misconceptions tagged in it). Exposures and retention stay whole: they decide
    what may be served at all (the permitted pool), never how it is described."""
    if memory_mode(run) == "structured":
        return snap
    return C.Snapshot(exposures=snap.exposures, closed=[c for c in snap.closed if c.get("run_id") == run.id],
                      run_items=snap.run_items, retention_due=snap.retention_due, unresolved=run_tags(db, run))


def _profile_context(db: Session, run: TeachingRun, cards: list[dict], goal: str | None = None) -> dict:
    """The memory context (doc 5.2) as the planner gets it. Its screen-level lists are
    left out: the decision's own allowed actions and candidates are the only ones the
    planner may use (the student's buttons under the same name would read as choices)."""
    out = memory.build_context(db, run.user_id, module_id=run.module_id, scope=run.scope, run_id=run.id,
                               mode=memory_mode(run), goal=goal, candidates=cards, policy_version=POLICY_VERSION)
    hide = ("allowed_actions", "candidates") + (("as_of_seq",) if memory_mode(run) == "none" else ())
    ctx = {k: v for k, v in out["context"].items() if k not in hide}     # a position in the whole record is history too
    return {"context": ctx, "trace": out["trace"]}


def how_to_explain(db: Session, run: TeachingRun, topic: str, **now) -> dict | None:
    """How to explain an idea now, from this learner's earlier lessons (memory.how_to_explain). Only for a
    plan that may read them: the ablation and Group A get None and nothing is looked up."""
    if memory_mode(run) != "structured":
        return None
    db.flush()
    return memory.how_to_explain(memory.facts_of(db, run.user_id, module_id=run.module_id, scope=run.scope), topic,
                                 as_of_seq=ev.last_seq(db, run.user_id, run.module_id, run.scope), **now)


def still_explains(db: Session, run: TeachingRun, row: TeachingDecision) -> bool:
    """Does the way chosen for an explanation still rest on questions that count?"""
    how = ((row.input or {}).get("_server") or {}).get("how")
    return not how or not ev.withdrawn_after(db, run.user_id, run.module_id, run.scope, row.as_of_seq or 0) & set(how["instances"])


def still_reads(db: Session, run: TeachingRun, row: TeachingDecision) -> bool:
    """Would the model be told the same without the questions withdrawn since it was asked? Its context
    is made twice from the facts it had, on the screen it had (the run has not moved since). A question
    of this very plan is part of what it was told about the plan, too, and so is the one that was closed
    last, in whichever plan (`situation.last_item`)."""
    later = ev.withdrawn_after(db, run.user_id, run.module_id, run.scope, row.as_of_seq or 0)
    if any(f.get("instance") in later for f in (run.state or {}).get("finished") or ()):
        return False
    if row.kind == "between" and ev.last_closed(db, run, row.as_of_seq or 0, whole=memory_mode(run) == "structured") in later:
        return False

    def told(gone) -> dict:
        return memory.build_context(db, run.user_id, module_id=run.module_id, scope=run.scope, run_id=run.id, mode=memory_mode(run),
                                    as_of_seq=row.as_of_seq, on_screen=True, withdrawn=gone)["context"]
    return told(()) == told(later)


def _session_max(state: dict) -> int:
    """Items one plan may hold: a lesson of the game as many as the game's session."""
    if state.get("plan") == "game":
        from .course import MAX_ITEMS
        return MAX_ITEMS
    return C.SESSION_MAX


def input_between(db: Session, run: TeachingRun, state: dict, trigger: str, snap: C.Snapshot,
                  cards: list[dict], rule: Proposal, used: int) -> dict:
    """The decision's whole input: what the model is shown (kind ... budget) and what
    only the server reads (trace, card_keys, check flags)."""
    view = planner_view(db, run, snap)
    if view is not snap:                # the rule read the whole record: the card kept first is the
        if state.get("plan") == "game":     # rule's choice on what this run may read; a lesson's rule
            rule = Proposal("finish")       # (the game's) reads the whole course record: none kept
        else:
            from .policies import RulePolicy
            rule = RulePolicy().next(state, view, cards)
    short = C.shortlist(cards, view, keep=(rule.candidate,) if rule.candidate else ())
    shown = [C.public(c) for c in short]
    done = len(state.get("finished") or [])
    ctx = _profile_context(db, run, shown)
    last = view.closed[-1] if view.closed else None
    if last:                             # how it went is an answer's result: a withdrawn question has none
        last = {"item": last["item_key"], "how": "withdrawn" if last.get("withdrawn") else last["how"]}
    return {
        "kind": "between", "trigger": trigger,
        "situation": {"items_done_this_plan": done, "last_item": last},
        "allowed_actions": list(A.allowed_between(items_done=done, session_max=_session_max(state))),
        "candidates": shown,
        "hypotheses": C.hypotheses((), view.unresolved),
        "profile": ctx["context"],
        "budget": {"decisions_left": max(0, MAX_DECISIONS - used), "items_left": max(0, _session_max(state) - done)},
        # server-only
        "trace": ctx["trace"], "card_keys": {c["id"]: c["item_key"] for c in short},
        "check": False, "declined": False,
    }


def input_in_item(db: Session, run: TeachingRun, s: C.ItemSituation, resources: list[dict], *,
                  tags: list[str], unresolved: tuple, used: int, check: bool) -> dict:
    allowed = A.allowed_in_item(s.trigger, accepted=s.accepted, on_member=s.member is not None, outcome=s.outcome)
    if s.declined:
        allowed = tuple(a for a in allowed if a not in A.HELP)
    have = {r["action"] for r in resources}
    allowed = tuple(a for a in allowed if a not in A.NEEDS_CANDIDATE or (a == "offer" and resources) or a in have)
    shown = [{k: r[k] for k in ("id", "action", "title", "reveals_answer")} for r in resources]
    ctx = _profile_context(db, run, [])
    situation = {"item": s.parent_key, "operation": s.operation, "trigger": s.trigger, "side_item": s.member,
                 "side_answer": s.member_choice, "side_outcome": s.outcome, "wrong_on_this_step": s.wrong_on_step,
                 "accepted_teaching": s.accepted, "declined_help": s.declined, "predictions_asked": s.asked,
                 "wrong_after_help": s.after_help, "side_wrong": s.member_wrong, "used": list(s.helped),
                 "last_demo": s.last_demo}
    return {
        "kind": "in_item", "trigger": s.trigger, "situation": situation,
        "allowed_actions": list(allowed), "candidates": shown,
        "hypotheses": C.hypotheses(tags, unresolved), "profile": ctx["context"],
        "budget": {"decisions_left": max(0, MAX_DECISIONS - used)},
        # server-only
        "trace": ctx["trace"], "resources": {r["id"]: r for r in resources}, "check": check,
        "declined": s.declined, "reveal_ok": s.after_help >= 2 or s.member_wrong >= 2, "helped": list(s.helped),
    }


# ── rows ───────────────────────────────────────────────────────────────────────

def used(db: Session, run_id: str) -> int:
    """Model decisions already spent in this run, shadow ones included (the
    planner's budget): every row that was given an input was, or will be, one call."""
    return len(db.execute(select(TeachingDecision.id).where(TeachingDecision.run_id == run_id,
                                                            TeachingDecision.input.isnot(None))).all())


def recent(db: Session, user_id: str) -> int:
    """Model decisions asked for this student in the last minute, any run."""
    since = ev.now() - timedelta(seconds=60)
    return len(db.execute(select(TeachingDecision.id).where(TeachingDecision.user_id == user_id,
                                                            TeachingDecision.input.isnot(None),
                                                            TeachingDecision.created_at >= since)).all())


def limit_reason(db: Session, run: TeachingRun) -> str | None:
    """Why the model may not be asked now (checked BEFORE asking, never after a
    call): the plan's budget is spent, or the student is over the per-minute rate."""
    if used(db, run.id) >= MAX_DECISIONS:
        return "budget"
    if recent(db, run.user_id) >= RATE_PER_MIN:
        return "rate_limited"
    return None


SERVER_KEYS = ("card_keys", "resources", "check", "declined", "reveal_ok", "helped") + lesson_teacher.SERVER + ("cards", "own", "left")


def create(db: Session, run: TeachingRun, *, kind: str, trigger: str, status: str, base_revision: int,
           as_of_seq: int, rule: Proposal, inp: dict | None = None, instance_id: str | None = None,
           executor: str | None = None, cards: list | None = None) -> TeachingDecision:
    if inp is not None and inp.get("contract") == "2" and cards is None:
        cards = inp.get("resources") or []
    row = TeachingDecision(
        id=ev.new_id("td"), user_id=run.user_id, module_id=run.module_id, scope=run.scope, run_id=run.id,
        instance_id=instance_id, trigger=trigger, kind=kind, mode="shadow" if status.startswith("shadow") else "on",
        policy=run.assigned_policy, executor=executor, status=status, base_revision=base_revision,
        as_of_seq=as_of_seq, candidates=list(cards if cards is not None else (inp or {}).get("candidates") or []),
        input=_shown(inp) if inp else None, trace=(inp or {}).get("trace"), rule_proposal=rule.as_dict(),
        versions=versions(inp), created_at=ev.now())
    if inp is not None:
        row.input = dict(row.input, _server={k: inp[k] for k in SERVER_KEYS if k in inp})
    if status == "executed":
        row.executed = rule.as_dict()
        row.resolved_at = ev.now()
    db.add(row)
    db.flush()
    return row


def _shown(inp: dict) -> dict:
    if inp.get("contract") == "2":
        return lesson_teacher.shown(inp)
    if next_step(inp):
        return {"contract": "3", **{k: inp[k] for k in planner.PATH_SHOWN if k in inp}}
    return {k: inp[k] for k in ("kind", "trigger", "situation", "allowed_actions", "candidates", "hypotheses",
                                "profile", "budget") if k in inp}


def full_input(row: TeachingDecision) -> dict:
    """The input as guards.check reads it (shown + server-only + trace)."""
    inp = {k: v for k, v in (row.input or {}).items() if k != "_server"}
    inp.update((row.input or {}).get("_server") or {})
    inp["trace"] = row.trace or {}
    return inp


def discard(db: Session, decision_id: str | None, status: str = "stale") -> None:
    """A pending decision the student moved past: it will not run (only if no one
    picked it up yet; a resolve in flight finds the revision moved and stops)."""
    if not decision_id:
        return
    db.execute(update(TeachingDecision).where(TeachingDecision.id == decision_id,
                                              TeachingDecision.status == "requested")
               .values(status=status, resolved_at=ev.now()).execution_options(synchronize_session=False))


def to_resolve(db: Session, run_id: str) -> list[str]:
    """Decisions of this run that wait for the planner (the route schedules them)."""
    return list(db.execute(select(TeachingDecision.id).where(TeachingDecision.run_id == run_id,
                                                             TeachingDecision.status.in_(("requested", "shadow")))
                           .order_by(TeachingDecision.created_at)).scalars())


def lesson(inp: dict | None) -> bool:
    return (inp or {}).get("contract") == "2"


def next_step(inp: dict | None) -> bool:
    """Was this decision about what comes next (contract v3, pathway.asked)?"""
    return (inp or {}).get("contract") == "3"


def parse_output(inp: dict, out: dict):
    return guards.OUTPUTS[(inp or {}).get("contract") or "1"](**out)


def check(inp: dict, out: dict) -> guards.Verdict:
    """A stored or fresh answer against its own input, under its own contract."""
    if lesson(inp):
        return guards.check_lesson(guards.LessonOutput(**out), inp)
    if next_step(inp):
        return guards.check_path(guards.PathOutput(**out), inp)
    return guards.check(guards.PlannerOutput(**out), inp)


def proposal_of(row: TeachingDecision, out: dict) -> Proposal:
    """A checked planner answer -> the server's Proposal (ids resolved server-side)."""
    inp = full_input(row)
    if next_step(inp):                  # the card itself is the server's (pathway.of_model), and so is what it is for
        return Proposal(out["decision"], rule="agent", reason=out.get("reason") or "", reason_code=out["reason_code"],
                        candidate=out["candidate_id"], hypotheses=list(out.get("hypotheses") or []),
                        evidence=list(out.get("evidence_ids") or []),
                        basis={"target_kc": out.get("target_kc"),
                               "expected_observation": next(c["expect"] for c in inp["cards"] if c["id"] == out["candidate_id"])})
    action, cid = out["action"], out.get("candidate_id")
    if lesson(inp):
        return Proposal(action, rule="agent", reason=out.get("reason") or "", reason_code=out.get("reason_code"),
                        candidate=cid, ref=cid, hypotheses=list(out.get("hypotheses") or []),
                        evidence=list(out.get("evidence_ids") or []), strategy=out.get("strategy"),
                        diagnosis=out.get("diagnosis"), delivery=out.get("delivery"),
                        basis={"target_kc": out.get("target_kc"),
                               "expected_observation": out.get("expected_observation"),
                               **({"how": inp["how"]} if inp.get("how") else {})})
    p = Proposal(action, rule="agent", reason=out.get("reason") or "", reason_code=out.get("reason_code"),
                 candidate=cid, hypotheses=list(out.get("hypotheses") or []),
                 evidence=list(out.get("evidence_ids") or []), basis={"target_kc": out.get("target_kc")})
    if row.kind == "between" and cid:
        p.item_key = (inp.get("card_keys") or {}).get(cid)
        p.purpose = A.PURPOSE.get(action)
    elif cid:
        p.ref = ((inp.get("resources") or {}).get(cid) or {}).get("ref")
    return p


# ── resolving after the response ───────────────────────────────────────────────

def _claim(db: Session, decision_id: str) -> TeachingDecision | None:
    row = db.get(TeachingDecision, decision_id)
    if row is None:
        return None
    nxt = {"requested": "calling", "shadow": "shadow_calling"}.get(row.status)
    if nxt is None:
        return None
    res = db.execute(update(TeachingDecision).where(TeachingDecision.id == decision_id,
                                                    TeachingDecision.status == row.status)
                     .values(status=nxt).execution_options(synchronize_session=False))
    if res.rowcount != 1:
        return None
    db.commit()
    db.refresh(row)
    return row


def resolve(decision_id: str, *, client=None, budget_s: float | None = None) -> str | None:
    """Ask the planner for one waiting decision and finish it. Returns its final
    status (None when there was nothing to do). Never raises to the caller."""
    with contextlib.closing(open_session()) as db:
        try:
            row = _claim(db, decision_id)
            if row is None:
                return None
            question = take_question(decision_id) if row.trigger == "question" else None
            if not runtime.model_on():          # switched off while it waited: the rule, no call
                return finish(db, decision_id, planner.Result(error="model_off"))
            if row.trigger == "question" and question is None:     # lost (a restart): the rule's reply
                return finish(db, decision_id, planner.Result(error="stale", detail="question_gone"))
            inp = full_input(row)
            db.rollback()       # end the read: no database connection is held while the model thinks
            result = planner.propose(inp, client=client or make_client(), budget_s=budget_s, question=question)
            return finish(db, decision_id, result)
        except Exception:                                   # noqa: BLE001 - the student's screen falls back
            import logging
            logging.getLogger(__name__).exception("teaching decision %s failed", decision_id)
            db.rollback()
            return None


def finish(db: Session, decision_id: str, result: planner.Result) -> str:
    """The planner's result onto its decision, under the run lock (lock order: run,
    then profile). The orchestrator executes; this only keeps the record."""
    from . import orchestrator as orch
    run_id = db.execute(select(TeachingDecision.run_id).where(TeachingDecision.id == decision_id)).scalar_one()
    run = db.execute(select(TeachingRun).where(TeachingRun.id == run_id).with_for_update()
                     .execution_options(populate_existing=True)).scalar_one()
    row = db.execute(select(TeachingDecision).where(TeachingDecision.id == decision_id)
                     .execution_options(populate_existing=True)).scalar_one()
    row.model = result.model if result.called else None
    row.client = (result.extra or {}).get("client") if result.called else None
    row.latency_ms = result.latency_ms
    row.usage = result.usage
    row.proposal = result.output
    inp = full_input(row)
    if result.output is not None:
        verdict = check(inp, result.output)
    else:
        verdict = guards.reject(result.error or "provider_error", result.detail)
    tidied = (result.extra or {}).get("adjusted")
    row.verdict = dict(verdict.as_dict(), **({"adjusted": tidied} if tidied else {}))
    row.error = None if verdict.ok else verdict.reason
    row.resolved_at = ev.now()
    if row.status == "shadow_calling":
        row.status = "shadowed"
        db.commit()
        return row.status
    if row.status != "calling":
        db.commit()
        return row.status
    status = orch.execute_decision(db, run, row, proposal_of(row, result.output) if verdict.ok else None, verdict)
    row.status = status
    db.commit()
    return status


def deadline(now: datetime | None = None, *, lesson: bool = False) -> str:
    budget = planner.LESSON_BUDGET_S if lesson else planner.BUDGET_S
    return ((now or ev.now()) + timedelta(seconds=budget + GRACE_S)).isoformat()


def wait_ms(pending: dict | None, now: datetime | None = None) -> int | None:
    """How long the page should wait before opening the run again (the rule decides then)."""
    if not pending or not pending.get("deadline"):
        return None
    left = datetime.fromisoformat(pending["deadline"]) - (now or ev.now())
    return max(0, int(left.total_seconds() * 1000))


def orphaned(pending: dict | None, now: datetime | None = None) -> bool:
    if not pending or not pending.get("deadline"):
        return False
    return (now or ev.now()) >= datetime.fromisoformat(pending["deadline"])


def replay(db: Session, decision_id: str) -> dict:
    """Offline: the stored proposal through today's guards, no model call (doc TA5:
    replay never calls the model again)."""
    row = db.get(TeachingDecision, decision_id)
    if row is None:
        raise LookupError(decision_id)
    if row.proposal is None:
        return {"id": row.id, "stored": row.verdict, "now": row.verdict, "same": True}
    now = check(full_input(row), row.proposal).as_dict()
    stored = {k: v for k, v in (row.verdict or {}).items() if k != "adjusted"}     # the answer on the row is the tidied one
    return {"id": row.id, "stored": row.verdict, "now": now, "same": now == stored}


# ── the teacher's view (plain words, admin only) ───────────────────────────────

def _words(row: TeachingDecision, p: dict | None, cid_key: str = "candidate") -> str | None:
    """A proposal in words: the action and the exercise's title (between), or what the
    resource is (inside an item). Never a key or an internal id."""
    if p and next_step(row.input) and p.get("decision"):       # the model's own answer: the card it named
        card = next((c for c in full_input(row).get("cards") or [] if c["id"] == p.get("candidate_id")), None)
        return f"{p['decision']}: {_card_words(card)}" if card else p["decision"]
    if p and (p.get("basis") or {}).get("path"):
        return f"{p['basis']['path']['for']}: {_card_words(p['basis']['path'])}"
    if not p or not p.get("action"):
        return None
    action = p["action"]
    if row.kind == "between":
        key = p.get("item_key") or ((row.input or {}).get("_server") or {}).get("card_keys", {}).get(p.get(cid_key))
        return f"{action} {C.title_of(key) or ''}".strip()
    cid = p.get(cid_key)
    if lesson(row.input):
        said = p.get("delivery") or {}
        title = (said.get("title") or "").strip()
        if title and title[-1] not in ".?!:\u2026":        # a title reads as its own sentence
            title += "."
        words = " ".join(x for x in (title, said.get("text"), said.get("question")) if x)
        what = {"res-anim": "the animation", "res-hint": "the step's hint"}.get(cid or "")
        head = f"{action} ({p.get('strategy')})" if p.get("strategy") else action
        head += f": {what}" if what else ""
        return f"{head}: “{words}”" if words else head
    r = C.resource(cid) if cid else None
    return f"{action}: {r[2]}" if r else action


def _card_words(card: dict) -> str:
    """What a card of next_step.py is, for a teacher: the exercise, its skill and whether help is allowed."""
    if card["for"] == "review":
        return f"{card.get('skill')} is kept for later"
    if card["for"] == "move_on":
        return f"Unit {next_step_unit(card['unit'])}"
    what = f"“{card['title']}”"
    if card.get("skill") and card["for"] != "continue":
        what += f" for {card['skill']}"
    return what + {"check": ", without hints", "practice": ", with hints"}.get(card["for"], "")


def next_step_unit(unit: str) -> int:
    from .placement_report import UNIT
    return UNIT[unit][0]


# Why the model's choice was refused, or why the rule decided, in a teacher's words.
REASON_SAYS = {
    "invalid_schema": "the model's answer did not follow the format, or named something unknown",
    "stale": "the student had moved on before the model answered",
    "unavailable": "the model chose something not allowed or not on offer at that moment",
    "evidence_mismatch": "the model cited evidence it was never shown",
    "assessment_locked": "the model offered help during a check, where help is not allowed",
    "unsafe_content": "the model's choice could have given the answer away",
    "bank_gap": "no exercise could serve what the model chose",
    "provider_error": "the model did not answer",
    "timeout": "the model took too long",
    "orphaned": "the decision waited too long; the rule decided when the student came back",
    "not_ready": "the model's choice was not ready in time; the rule decided",
    "model_off": "the model was switched off (TUTOR_AGENT_MODEL=off); the rule decided",
    "budget": "this plan's model calls were used up; the rule decided without asking",
    "rate_limited": "this student asked for many decisions in one minute; the rule decided without asking",
    "too_long": "Mira's line was too long",
    "ungrounded": "Mira's line named a value or code the exercise does not have",
    "overclaim": "Mira's line claimed mastery or labelled the student",
    "vague": "Mira's line gave a stuck student nothing new",
    "repeated": "Mira's line repeated what she had just said, or asked again the way that had not helped",
    "not_asked": "the next question was wanted at once; the rule decided without asking the model",
    "changed": "what the model chose is no longer possible; the rule decided",
    "evidence_withdrawn": "a question it could have rested on was withdrawn before it was used; the rule decided from the answers that are left",
}
DETAIL_SAYS = {
    "budget": "this plan's model calls were used up", "declined": "the student had said they would fix it themselves",
    "repeated": "the same help twice on one step", "answer_early": "it would show the answer before the student tried",
    "check_on_screen": "a check was on screen", "purpose_not_allowed": "the exercise cannot be used that way",
    "no_independent_family": "no exercise of a new kind was left for an independent try",
    "target_not_measured": "that exercise does not show the skill it named",
    "circuit_open": "the model was failing for everyone, so it was not asked for a moment",
    "no_free_slot": "too many decisions were waiting at once", "late": "the answer came after the time limit",
    "blank_token": "it named what fills the blank", "blank_line": "it wrote the blank's line filled in",
    "line_number": "it pointed at a line the student had not ruled out", "line_place": "it pointed at a line by place",
    "other_lines": "it pointed at the other lines", "bug_line_text": "it quoted the bug's line",
    "bug_line_code": "it quoted code only the bug's line has", "fix": "it gave the fix",
    "order_pair": "it quoted two steps in a working order", "order_first": "it said which step comes first",
    "order_last": "it said which step comes last", "order": "it gave the order of the steps", "markup": "it held a link or markup",
    "empty_prompt": "an empty prompt to a stuck student", "empty_question": "an empty question",
    "claims_mastery": "it said that something is mastered or learned", "reason_code_mismatch": "a reason the record does not give",
    "empty": "it said nothing", "said": "the same words as a recent line", "question": "the same question again",
    "question_only": "it answered a question with a question", "no_fact": "it said nothing about this exercise",
    "off_topic": "it did not speak of what they had asked about",
    "their_own_exercise": "they had asked to see it on other numbers, and it would have run their own exercise",
    "no_other_list": "they had asked to see it on other numbers, and it showed no other list",
    "other_answer": "it said yes or no where their own list says the opposite",
    "not_the_way_chosen": "it did not explain in the way chosen from what had helped this student before",
    "what_happens": "it did not say what their own list shows would happen",
    "question_again": "the question that had not helped, in other words",
    "strategy": "the same kind of move that had just not helped", "question_gone": "the typed question was lost",
    "max_tokens": "it was cut off before its end", "schema_enforcement_failed": "it did not come in the agreed form", "refusal": "the model declined",
}
# What was tidied on a usable answer before it was checked and shown (guards.settle): something left out, or the run's own steps put in.
ADJUSTED_SAYS = {
    "question_dropped": "its closing question was left out, because the student had just said they could not answer one",
    "shortened": "it was a little too long and ends after a whole sentence", "title_dropped": "its title was too long",
    "note_dropped": "its note for the teacher held code and was left out", "ask_is_explain": "it was named a question and is an explanation",
    "own_steps_replaced": "the steps of the small list stand as the server ran them",
    "candidate_dropped": "it named a resource beside an explanation that uses none",
}


# Group B's read of the student on a lesson question (contract v2 `diagnosis`), in words.
DIAGNOSIS_SAYS = {
    "prerequisite": "an earlier skill is missing", "conceptual": "a wrong idea of what the code does",
    "procedural": "the right idea, a step done wrong", "slip": "a slip", "interface": "trouble with the page itself",
    "unclear": "not clear yet",
}


def says(reason: str | None, detail: str | None = None) -> str | None:
    if not reason:
        return None
    words = REASON_SAYS.get(reason, reason.replace("_", " "))
    extra = DETAIL_SAYS.get(detail or "")
    if (detail or "").startswith("claim:"):
        extra = f"it said something points where it never did: {detail[len('claim:'):]}"
    return f"{words} ({extra})" if extra else words


def plain(row: TeachingDecision) -> dict:
    """One decision in words a teacher reads: what triggered it, what ran, who chose
    it and why, what the model proposed and whether it was allowed."""
    from .turns import WHY
    ran = row.executed or {}
    rule = row.rule_proposal or {}
    prop = row.proposal or {}
    v = row.verdict or {}
    out = {
        "id": row.id, "revision": row.base_revision, "trigger": row.trigger, "kind": row.kind, "mode": row.mode,
        "policy": row.policy, "status": row.status, "executor": row.executor,
        "did": _words(row, ran),
        "rule": ran.get("rule") or rule.get("rule"),
        "why": None if _on_lesson_question(row, ran, rule) else _told(row, ran) or _student_why(ran, WHY),
        "rule_would": _words(row, rule),
        "model_proposed": _words(row, prop, "candidate_id") if prop else None,
        "model_reason": prop.get("reason") if prop else None,
        "model_read": DIAGNOSIS_SAYS.get(prop.get("diagnosis") or "") if prop and lesson(row.input) else None,
        "hypotheses": prop.get("hypotheses") if prop else ran.get("hypotheses"),
        "allowed": v.get("ok"), "refused_because": v.get("reason") if v and not v.get("ok") else None,
        "refused_says": says(v.get("reason"), v.get("detail")) if v and not v.get("ok") else None,
        "adjusted": [ADJUSTED_SAYS.get(x, x) for x in v.get("adjusted") or []],
        "fallback": row.fallback_reason,
        "fallback_says": says(row.fallback_reason, v.get("detail") if v.get("reason") == row.fallback_reason else None),
        "latency_ms": row.latency_ms, "model": row.model, "usage": row.usage,
        "client": row.client, "source": source_of(row),
        "at": row.created_at.isoformat() if row.created_at else None,
    }
    return out


SOURCES = ("live", "fake", "stand_in", "unrecorded", "fallback", "shadow", "rule", "learner", "waiting", "stale")
GROUPS = {"rule": "Group A (rules, no model)", "agent_memory": "Group B (the planner, with memory)",
          "agent": "the memory ablation (the planner reads this lesson's answers only; which questions were seen or explained "
                   "before and where the course stands are the same for every group)"}


def group_words(policy: str | None) -> str | None:
    return GROUPS.get(policy, policy)


def source_of(row: TeachingDecision) -> str:
    """Where the move a decision ran came from, kept apart in every view and report
    (TA6.5 section 9): `shadow` (the model only proposed, the rule acted), `waiting` (not
    resolved yet), `stale` (the student moved first, or a question it rested on was withdrawn: nothing
    ran), `live` (the Anthropic
    model's move ran), `fake` (a fake model's: the tests, the load test), `stand_in` (the
    demo's stand-in, no model), `unrecorded` (a model's move from before the client was
    kept), `fallback` (the model was asked, or would have been, and the rule ran in its
    place: a refusal, a failure, not ready, the budget, the model off), `rule` (no model
    was meant to be asked), `learner` (they chose the exercise: from the map, or the other way
    on beside a result)."""
    if row.mode == "shadow" or (row.status or "").startswith("shadow"):
        return "shadow"
    if row.status in ("requested", "calling", "prepared"):
        return "waiting"
    if row.status == "stale":
        return "stale"
    if row.executor == "agent":
        if row.client == "anthropic":
            return "live"
        if row.client:
            return "fake"
        return "unrecorded" if row.model else "stand_in"
    if row.fallback_reason or row.status == "superseded":
        return "fallback"
    return "learner" if row.executor == "learner" else "rule"


def _told(row: TeachingDecision, ran: dict) -> str | None:
    """What the student read about why this comes next, for a move of next_step.py: the versioned
    line for the reason. None where they chose it themselves, and for every other decision."""
    from . import next_step as steps
    card = (ran.get("basis") or {}).get("path")
    if not card or row.executor == "learner":
        return None
    reasons = card["reasons"]
    return steps.reason_text(card, card.get("reason") if card.get("reason") in reasons else reasons[0])


def _on_lesson_question(row: TeachingDecision, ran: dict, rule: dict) -> bool:
    """A decision inside a lesson question: the student reads Mira's line there, never
    a sentence about why (the lesson page has none; a practice plan's page does)."""
    if row.kind != "in_item":
        return False
    if lesson(row.input):
        return True
    return str(ran.get("rule") or rule.get("rule") or "").startswith(("baseline.", "lesson.", "mira."))


def _student_why(ran: dict, why_lines: dict) -> str | None:
    """What the student read about why: nothing for the game's feedback inside a
    question (they read Mira's line), a lesson question's banner (none for plain
    practice), else the reviewed sentence for the reason code."""
    from .baseline import BANNER
    if ran.get("action") == "feedback":
        return None
    course = (ran.get("basis") or {}).get("course")
    if isinstance(course, dict):
        return BANNER.get(course.get("purpose"))
    return why_lines.get(ran.get("reason_code") or "") or ran.get("reason") or None


def for_run(db: Session, run_id: str, after_revision: int = -1) -> list[dict]:
    rows = db.execute(select(TeachingDecision).where(TeachingDecision.run_id == run_id,
                                                     TeachingDecision.base_revision > after_revision)
                      .order_by(TeachingDecision.base_revision, TeachingDecision.created_at)).scalars()
    return [plain(r) for r in rows]


def copy_rule(row: TeachingDecision) -> Proposal:
    return Proposal.from_dict(copy.deepcopy(row.rule_proposal))

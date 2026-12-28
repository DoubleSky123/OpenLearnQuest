"""A Tutor Agent lesson IS the regular game (TA6.5 section 5): one course session per
lesson run, the game's own rules for what comes next (Group A), and the game's own
record of a finished question, written once, in the request that closed it.

  open_session(db, user_id, module_id)    the lesson's game_sessions row (Stress-Free)
  unit_for(mastery_map, operation)        the unit a unit card opens (None: locked / unknown)
  opening(db, ..., operation, current)    that unit and the access its lesson is opened with
  lesson_view(db, run)                    the unit and the concept bars around the board (the view)
  rule_next(db, run, state) -> Proposal   Group A: game_master.plan_next (stuck -> detour,
                                          remediate, review, practice) at the type the
                                          student plays, the ZPD difficulty of this lesson,
                                          the game's content rotation; finish after
                                          MAX_ITEMS questions
  cards(db, run) -> list[dict]            Group B: what the model may choose from. The
                                          course decides eligibility: the unit's ops in
                                          play (plus the rule's own choice), at a type up
                                          to the one the student chose to play (the game's
                                          active level: their advance / stay binds both
                                          groups), and a review of an earlier unit's
                                          mastered op
  record(m, inst, how) -> dict | None     the attempt + mastery + mistake rows, once
  choose_level(db, run, op, advance)      the student's answer to a newly open question type
                                          (the game's level-up: active level = the ceiling)
  replaces(module_id, mode)               while the Tutor Agent is open, its lessons ARE
                                          Stress-Free practice on this module (TA6.5 B5)
  legacy_refusal(sess) -> str | None      why an old route (/api/gm/session/*, the old
                                          tutor, chat emotion, /api/progress/sessions/*)
                                          must not touch this game session: a lesson's own
                                          session, always; a Stress-Free one while the
                                          lessons replace it

Access (TA6.6 Phase D). `ordered` is the course's own order: a unit opens when every one before
it is done. `open` is the open learning map (TUTOR_AGENT_MAP=open): a lesson may be opened in
any of the five units. The lesson keeps the access it was opened with (`focus.access`), so a
switch back closes no lesson: it goes on, its answers are graded and its questions count. Only a
lesson's own copy of the mastery map is opened (`mastery`). No account and no record changes, and
everything that does not ask for a lesson's access keeps its locks: Competitive mode, the old
game, the city, the classroom study. A unit done out of order there is done, and opens no other.

A question the lesson leaves unfinished (`cut_off_counts`). In the course's order it is a try that
was not passed, as in TA6.5. In an open lesson it is one only when something went wrong on it or
help was given: leaving is a choice and no failed try, but a mistake is not wiped out by leaving
either. An untouched question, or one right so far, leaves no mark in the course; the facts keep
all of it, and its `item_closed` says that the course did not record it. So the course's tables
of open and ordered lessons count different things: compare the facts.

One identity: the question id of the attempt and of its mistakes is the instance id
(`ti_...`). One judge: grading.py. A question counts for the course when it was a
plan item of a lesson (practice / review; a detour or a remediation keeps its course
purpose in the item's private record), never for a prediction, a side task, a check
or a challenge. Never writes users.xp (the Stress-Free game does not), the course's
misconception evidence, the old tutor's tables or emotion_logs' intervention loop.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...models.game_session import GameSession
from ...models.mastery import Mastery
from ...models.mistake import Mistake
from ...models.question_attempt import QuestionAttempt
from .. import curriculum
from .. import emotion_agent
from .. import game_master as gm
from ..static_questions import TEMPLATES
from . import events as ev
from .candidates import TYPE_NAME, card_id
from . import runtime
from .contracts import INTERRUPTING, MODULES, closed_reason
from .policies import Proposal

logger = logging.getLogger(__name__)

VERSION = "course1"
MAX_ITEMS = gm.MAX_QUESTIONS_PER_SESSION        # questions in one lesson, as in the game
MODE = "stress-free"
DETAIL = "tutor-agent"                          # game_sessions.game_mode_detail of a lesson
COURSE_PURPOSES = ("practice", "detour", "review", "remediate")
TYPES = ("fill_blank", "find_bug", "ordering")
ORDERED, OPEN = "ordered", "open"               # how a lesson's unit was opened (focus.access; none = ordered)
MAP_VERSION = "map1"                            # the rules of the open map, kept with every lesson it opened

# What an old route answers (409) where the lessons took over (TA6.5 B5).
LESSON_ONLY = ("Stress-Free practice on this path is a lesson with Mira now: "
               "open the unit from your learning path.")
LESSON_SESSION = "This session is a lesson with Mira and is recorded there."


# ── where the lessons replace the old game (TA6.5 B5) ──────────────────────────

def replaces(module_id: str | None, mode: str | None) -> bool:
    """While the Tutor Agent is open (shadow included), its lessons ARE Stress-Free
    practice on its module: the old game loop, the old tutor and chat emotion inference
    are closed there, so a direct request cannot teach, grade or credit around the
    lesson's policy. Competitive mode and other modules are unchanged."""
    return closed_reason() is None and module_id in MODULES and mode == MODE


def legacy_refusal(sess: GameSession | None) -> str | None:
    """Why an old route must not touch this game session (None: it may). A lesson's own
    session is the teaching route's, whatever the switches say (a rollback closes the
    lessons; it never hands their sessions to the old game)."""
    if sess is None:
        return None
    if sess.game_mode_detail == DETAIL:
        return LESSON_SESSION
    if replaces(sess.module_id, sess.mode):
        return LESSON_ONLY
    return None


def chat_refusal(db: Session, user_id: str, session_id: str | None) -> str | None:
    """The old tutor and chat emotion inference (each a model call): refused in a
    lesson's session, in a Stress-Free session the lessons replace, and, while the
    lessons are open, without a session of the student's own (it cannot be shown to be
    Competitive mode: the game always sends its session)."""
    sess = db.get(GameSession, session_id) if session_id else None
    if sess is not None and sess.user_id != user_id:
        sess = None
    if sess is not None:
        return legacy_refusal(sess)
    return LESSON_ONLY if closed_reason() is None else None


# ── the lesson's session and its unit ──────────────────────────────────────────

def open_session(db: Session, user_id: str, module_id: str) -> GameSession:
    gs = GameSession(id=str(uuid.uuid4()), user_id=user_id, module_id=module_id, mode=MODE,
                     game_mode_detail=DETAIL)
    db.add(gs)
    db.flush()
    return gs


def unit_for(mastery_map, operation: str | None):
    """The unit this operation belongs to, if the student may open it now."""
    unit = curriculum.unit_of(operation) if operation in curriculum.ALL_UNIT_OPS else None
    if unit is None or not curriculum.unit_unlocked(curriculum.UNITS.index(unit), mastery_map):
        return None
    return unit


def access_of(run) -> str:
    """How this lesson's unit was opened. Lessons from before the open map have no word for it."""
    return (run.focus or {}).get("access") or ORDERED


def opening(db: Session, user_id: str, module_id: str, operation: str | None, current=None):
    """(the unit a lesson may be opened in now, its access), or (None, None): not open to this
    student. On the open map any unit of the path opens. In the course's order a unit opens
    after the one before it, and a lesson under way that the open map had opened (`current`)
    can still be gone on with, so a rollback strands nobody in the middle."""
    unit = curriculum.unit_of(operation) if operation in curriculum.ALL_UNIT_OPS else None
    if unit is None:
        return None, None
    if runtime.map_open():
        return unit, OPEN
    if unit_for(gm.get_mastery_map(db, user_id, module_id), operation) is not None:
        return unit, ORDERED
    if (current is not None and access_of(current) == OPEN and (current.focus or {}).get("unit") == unit.id
            and current.screen != "summary"):
        return unit, OPEN
    return None, None


def focus_of(operation: str, unit, access: str) -> dict:
    """What a lesson keeps of its unit. The access is written down only when it is not the
    course's own order, so an ordered lesson's record reads as it always did."""
    return {"operation": operation, "unit": unit.id,
            **({"access": OPEN, "map": MAP_VERSION} if access == OPEN else {})}


def mastery(db: Session, run) -> dict:
    """The mastery map this lesson's questions are chosen and recorded with: the student's own
    record, with every unit open when the lesson was opened from the open map."""
    mmap = gm.get_mastery_map(db, run.user_id, run.module_id)
    if access_of(run) == OPEN:
        mmap.open_units = True
    return mmap


def cut_off_counts(run, reason: str, prog: dict | None) -> bool:
    """Does a question that ended for this reason go into the course's record? Every one does,
    except in an open lesson a question that was cut off (for any reason of INTERRUPTING:
    another unit, a check, the questions about a starting point, a reassignment) before
    anything went wrong on it and before any help."""
    if access_of(run) != OPEN or reason not in INTERRUPTING:
        return True
    return bool((prog or {}).get("wrong") or (prog or {}).get("helps"))


def lesson_view(db: Session, run) -> dict:
    """What the lesson page shows around the board, as the game does: the unit (its
    number and title on the path) and the concept bars (game_master.update_mastery keeps
    them, lessons included). Course data the student already sees in the game; nothing
    about the teaching policy."""
    unit = next((u for u in curriculum.UNITS if u.id == (run.focus or {}).get("unit")), None)
    return {"operation": (run.focus or {}).get("operation"),
            "unit": ({"number": curriculum.UNITS.index(unit) + 1, "title": unit.title} if unit else None),
            # the game's own percentages count an answer with help like one without. Beside what
            # Mira says of the same answers (TA6.6 G) they would be a second, other verdict
            **({} if runtime.path_on() else {"concept_mastery": gm.get_concept_mastery_map(db, run.user_id)})}


# ── what the course knows about this lesson so far ─────────────────────────────

def lesson_attempts(db: Session, run) -> list[QuestionAttempt]:
    if not run.course_session_id:
        return []
    return list(db.execute(select(QuestionAttempt).where(QuestionAttempt.session_id == run.course_session_id)
                           .order_by(QuestionAttempt.completed_at)).scalars())


def behaviour_emotion(db: Session, run) -> str:
    """The game's behaviour rules (emotion_agent.infer_from_behavior) over this
    lesson's recorded questions: no chat, no model. Both groups get the same one."""
    rows = lesson_attempts(db, run)
    if len(rows) < 2:
        return "engaged"
    picks = sum((a.error_count or 0) + 1 for a in rows)
    wrong = sum(a.error_count or 0 for a in rows)
    streak = 0
    for a in reversed(rows):
        if (a.error_count or 0) == 0:
            break
        streak += a.error_count or 0
    signals = {"questions_done": len(rows), "error_rate": 100.0 * wrong / max(1, picks),
               "avg_time_s": sum((a.time_spent_ms or 0) for a in rows) / 1000.0 / len(rows),
               "consecutive_errors": streak, "resets": 0, "used_tutor": False,
               "level": max(1, min(3, rows[-1].difficulty or 1))}
    return emotion_agent.infer_from_behavior(signals).get("emotion") or "engaged"


def intra(db: Session, run, emotion: str) -> int:
    """The ZPD controller over this lesson's questions (game_master._intra_from_history)."""
    return gm._intra_from_history([(a.error_count or 0) > 0 for a in lesson_attempts(db, run)], emotion)


# ── Group A: the game's own next question ──────────────────────────────────────

CODE = {"practice": "practice_next", "detour": "detour", "review": "review_due", "remediate": "counter_misconception"}


def item_of(db: Session, run, mmap, op: str, course_purpose: str, *, target: str | None = None,
            qtype: str | None = None, rule: str, emotion: str | None = None) -> Proposal:
    """One game question as a plan proposal: the type the game would serve (a review
    is always ordering), this lesson's difficulty, the game's content rotation."""
    if qtype is None:
        qtype = "ordering" if course_purpose == "review" else gm._TYPE_BY_LEVEL[gm.played_level(mmap, op)]
    emotion = emotion or behaviour_emotion(db, run)
    key = f"op:{op}:{qtype}"
    purpose = "review" if course_purpose == "review" else "practice"
    unit = curriculum.unit_of(op)
    return Proposal("review" if purpose == "review" else "practice", key, purpose, rule=rule,
                    reason=unit.title if unit else "",
                    basis={"course": {"purpose": course_purpose, "target": target}, "unit": unit.id if unit else None,
                           "level": curriculum.TYPE_RANK[qtype], "emotion": emotion},
                    target=target, intra=intra(db, run, emotion),
                    seed=(mmap.get(op) or {}).get("attempts", 0) + gm._variant_offset(run.user_id),
                    candidate=card_id(key), reason_code=CODE.get(course_purpose, "practice_next"))


def rule_next(db: Session, run, state: dict) -> Proposal:
    done = len(state.get("finished") or [])
    if done >= MAX_ITEMS:
        return Proposal("finish", rule="game.session_done", reason=f"{done} questions in this lesson.",
                        basis={"done": done}, reason_code="finish_plan")
    mmap = mastery(db, run)
    focus = (run.focus or {}).get("operation")
    plan = gm.plan_next(db, run.user_id, run.module_id, focus, mmap)
    if plan is None:                                   # the unit was locked under it: nothing to serve
        return Proposal("finish", rule="game.unit_locked", reason="This unit is not open.", reason_code="finish_plan")
    return item_of(db, run, mmap, plan.operation, plan.purpose, target=plan.target_misconception,
                   rule=f"game.{plan.purpose}")


# ── Group B: what the model may choose from ────────────────────────────────────

def cards(db: Session, run, rule: Proposal | None = None) -> list[dict]:
    """The lesson's eligible questions as cards (candidates.public's fields): the
    unit's ops in play at every type up to the one the student plays (their active
    level, never above the ceiling the game earned: a newly open type waits for their
    `advance`, as in the game), the rule's own choice, and for each mastered op of an
    earlier unit one ordering review. Seen = shown before (exposure)."""
    from .candidates import _bank_by_item, _seen
    from .decisions import snapshot
    mmap = mastery(db, run)
    unit = unit_for(mmap, (run.focus or {}).get("operation"))
    if unit is None:
        return []
    exposures = snapshot(db, run, {}).exposures
    bank = _bank_by_item()
    out: dict[str, dict] = {}

    def add(op: str, qtype: str, purposes: list[str]):
        key = f"op:{op}:{qtype}"
        b = bank.get(key) or {"skills": set(), "families": set(), "facet": None, "offers": set()}
        seen = _seen(exposures, f"{op}:{qtype}")
        c = out.setdefault(key, {"item_key": key, "id": card_id(key), "title": f"{TEMPLATES[op]['title']}: "
                                 f"{TYPE_NAME[qtype]}", "type": qtype, "operation": op,
                                 "skills": sorted(b["skills"]), "families": sorted(b["families"]),
                                 "facet": b["facet"], "offers": sorted(b["offers"]), "seen": seen,
                                 "independent_ok": not seen, "reserved": False, "purposes": []})
        for p in purposes:
            if p not in c["purposes"]:
                c["purposes"].append(p)

    for op in curriculum.active_ops(unit, mmap):
        _ceiling, active = gm.level_state(mmap, op)
        for rank in range(1, active + 1):
            add(op, gm._TYPE_BY_LEVEL[rank], ["practice"])
    for op in curriculum.review_candidates(mmap, unit):
        add(op, "ordering", ["review"])
    if rule is not None and rule.item_key and rule.item_key.startswith("op:"):
        _, op, qtype = rule.item_key.split(":")
        add(op, qtype, [rule.action] if rule.action in ("practice", "review") else ["practice"])
    order = {op: i for i, op in enumerate(curriculum.ALL_UNIT_OPS)}
    return sorted(out.values(), key=lambda c: (order.get(c["operation"], 99), TYPES.index(c["type"])))


def proposal_for_card(db: Session, run, card_key: str, action: str, rule: Proposal) -> Proposal:
    """The model chose a card: build it the way the game would (difficulty, content
    rotation); the course purpose is the rule's when the model chose the rule's item."""
    _, op, qtype = card_key.split(":")
    mmap = mastery(db, run)
    if card_key == rule.item_key:
        course = (rule.basis or {}).get("course") or {}
        p = item_of(db, run, mmap, op, course.get("purpose") or "practice", target=course.get("target"),
                    qtype=qtype, rule="agent")
    else:
        p = item_of(db, run, mmap, op, "review" if action == "review" else "practice", qtype=qtype, rule="agent")
    return p


# ── the course's record of a finished question ─────────────────────────────────

def counts_for_course(run, inst) -> bool:
    return bool(run.course_session_id and inst is not None and inst.item_key.startswith("op:")
                and inst.purpose in ("practice", "review"))


def _wrong_picks(db: Session, inst) -> list[dict]:
    from ...models.teaching import TeachingEvent
    rows = db.execute(select(TeachingEvent.payload).where(TeachingEvent.instance_id == inst.id,
                                                          TeachingEvent.kind == "answer_graded")
                      .order_by(TeachingEvent.seq)).scalars()
    return [p for p in rows if (p or {}).get("outcome") == "wrong"]


def _mistake_rows(inst, picks: list[dict]) -> list[dict]:
    """The mistake book's rows, as the game writes them (one per wrong pick)."""
    priv = inst.private_grading
    q = priv.get("question") or {}
    out = []
    for p in picks:
        target, text = p.get("target"), p.get("choice_text") or ""
        if priv.get("qtype") == "fill_blank":
            slot = (priv.get("slots") or {}).get(target) or {}
            line = slot.get("line", 0)
            out.append({"your_answer": [f"line {line + 1}: {text}"], "correct_answer": [slot.get("answer_text", "")]})
        elif priv.get("qtype") == "find_bug" and target == "line":
            line = int((p.get("detail") or {}).get("line", 0))
            out.append({"your_answer": [f"suspected line {line + 1}, which is fine: {text}"],
                        "correct_answer": [priv.get("fix_text", "")]})
        elif priv.get("qtype") == "find_bug":
            out.append({"your_answer": [f"line {priv.get('bug_line', 0) + 1}: {text}"],
                        "correct_answer": [priv.get("fix_text", "")]})
        else:
            order = (q.get("validOrders") or [q.get("correctOrder") or []])[0]
            steps = q.get("pseudocode") or []
            out.append({"your_answer": text.split("\n") if text else [],
                        "correct_answer": [steps[i] for i in order if i < len(steps)]})
    return out


def record(db: Session, run, inst, prog: dict, how: str, *, scaffold_level: int | None = None) -> dict | None:
    """The attempt, its mastery update and its mistakes, in the caller's transaction
    (never committed here). Idempotent per (lesson session, instance): a second call
    records nothing. Returns what changed for the screen (xp, levels), or None."""
    if not counts_for_course(run, inst):
        return None
    sid, qid = run.course_session_id, inst.id
    if gm._attempt_of(db, sid, qid) is not None:
        return None
    priv = inst.private_grading
    op, qtype = priv.get("operation"), priv.get("qtype")
    course = priv.get("course") or {}
    course_purpose = course.get("purpose") or ("review" if inst.purpose == "review" else "practice")
    mmap = mastery(db, run)
    picks = _wrong_picks(db, inst)
    errors = len(picks)
    passed = how in ("independent", "corrected", "assisted")
    is_review = course_purpose == "review" and curriculum.op_mastered(mmap.get(op))
    if course_purpose == "review" and not is_review:
        course_purpose = "practice"
    before = gm.level_state(mmap, op)
    played = "ordering" if is_review else gm._TYPE_BY_LEVEL[gm.played_level(mmap, op, qtype)]
    issued = inst.issued_at or inst.created_at or ev.now()
    attempt = QuestionAttempt(
        id=str(uuid.uuid4()), session_id=sid, question_id=qid, operation=op,
        difficulty=next(lv for lv, ops in gm.LEVEL_OPS.items() if op in ops),
        time_spent_ms=max(0, int((ev.now() - issued).total_seconds() * 1000)),
        error_count=errors, xp_gained=gm._calc_xp(op, errors) if passed else 0, passed=passed,
        intra_difficulty=priv.get("intra"), scaffold_level=gm.clamp_scaffold(scaffold_level, errors),
        emotion=priv.get("emotion"), variant=priv.get("variant"), question_type=played,
        purpose=course_purpose, target_misconception=course.get("target") if course_purpose == "remediate" else None,
        completed_at=ev.now())
    try:
        with db.begin_nested():
            db.add(attempt)
            db.flush()                       # a racing close of the same question stops here
    except IntegrityError:
        logger.info("lesson attempt %s/%s already recorded", sid, qid)
        return None
    if op not in curriculum.available_ops(mmap):
        logger.warning("lesson attempt on %s (locked unit) not applied to mastery for %s", op, run.user_id)
    elif not is_review:
        gm.update_mastery(db, run.user_id, run.module_id, op, passed, errors, played, mastery_map=mmap,
                          commit=False)
    title = (priv.get("question") or {}).get("title") or inst.public_payload.get("title") or op
    hint = (priv.get("question") or {}).get("hint") or ""
    for row in _mistake_rows(inst, picks):
        db.add(Mistake(id=str(uuid.uuid4()), user_id=run.user_id, question_id=qid, source="tutor_agent", title=title,
                       explanation=hint, created_at=datetime.utcnow(), **row))
    db.flush()
    amap = mastery(db, run)
    after = gm.level_state(amap, op)
    out = {"attempt_id": attempt.id, "operation": op, "passed": passed, "errors": errors,
           "xp_gained": attempt.xp_gained, "purpose": course_purpose, "question_type": played,
           "ceiling_before": before[0], "ceiling": after[0], "active": after[1],
           "mastered_before": curriculum.op_mastered(mmap.get(op)), "mastered": curriculum.op_mastered(amap.get(op)),
           "unit_done": None, "next_unit": None}
    unit = curriculum.unit_of(op)
    if unit is not None and curriculum.unit_mastered(unit, amap) and not curriculum.unit_mastered(unit, mmap):
        i = curriculum.UNITS.index(unit)
        out["unit_done"] = {"id": unit.id, "number": i + 1, "title": unit.title}
        if i + 1 < len(curriculum.UNITS) and access_of(run) == ORDERED:     # on the open map no unit opens another
            nxt = curriculum.UNITS[i + 1]
            out["next_unit"] = {"id": nxt.id, "number": i + 2, "title": nxt.title,
                                "unlocked": curriculum.unit_unlocked(i + 1, amap)}
    return out


def choose_level(db: Session, run, op: str, *, advance: bool) -> tuple[int, int]:
    """The student's answer to a newly open question type: advance = play the earned
    ceiling from now on (game_master.level_up's write), stay = keep it. Returns the
    active level (before, after). In the caller's transaction."""
    row = db.execute(select(Mastery).where(Mastery.user_id == run.user_id, Mastery.module_id == run.module_id,
                                           Mastery.operation == op)).scalar_one_or_none()
    if row is None:
        return 1, 1
    before = min(row.active_type_level or 1, row.type_unlocked or 1)
    if advance:
        row.active_type_level = row.type_unlocked
        db.flush()
    return before, min(row.active_type_level or 1, row.type_unlocked or 1)

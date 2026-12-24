"""TA6.5 phase D: the rollback drill (spec section 10, phase D: "Exercise rollback").

A class is in the middle of lessons with Mira when the teacher switches the Tutor
Agent off (TUTOR_AGENT_MODE=off, the runbook's order: the model first, then the entry):

  off    the teaching routes are closed; Stress-Free practice is the old game again
         (a new old-game session starts and records); the lesson's own course session
         still belongs to the teaching route (an old route that touches it is 409);
         the lesson itself is untouched (no fact, no revision, still active)
  on     the unit card resumes the same lesson on the same screen and revision; the
         next answer is graded as before; Stress-Free practice is the lesson again
         (the old-game session opened meanwhile is refused)

The model switch alone (TUTOR_AGENT_MODEL=off) keeps Group B's lesson open and lets
Group A's rule teach it (every such decision recorded as a fallback, model_off), and
switching it on again gives the planner back the next decision.
"""
import uuid

from sqlalchemy import func, select

from app.config import settings
from app.models import GameSession, QuestionAttempt
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingRun
from app.services.teaching import course

from test_teaching_events import _inst, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson
from test_teaching_planner import move, tutor  # noqa: F401  (tutor is a fixture: the fake model)


def _count(db, model, **where):
    q = select(func.count()).select_from(model)
    for k, v in where.items():
        q = q.where(getattr(model, k) == v)
    return db.execute(q).scalar()


def test_switching_the_entry_off_and_on_again_mid_lesson(agent, monkeypatch):
    lesson(agent)
    agent.act("start")
    agent.act("submit", answer(agent, right=False))                     # Group A: a hint, the animation
    before = agent.view
    run_id, facts_before = before["run_id"], _count(agent.db, TeachingEvent)
    lesson_session = agent.db.get(TeachingRun, run_id).course_session_id

    monkeypatch.setattr(settings, "tutor_agent_mode", "off")             # rollback
    assert agent.client.get("/api/teaching/status").json() == {"open": False, "active_run": None}
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                      "focus": {"operation": "insertAtHead"}})
    assert r.status_code == 403
    r = agent.client.post("/api/gm/session/start", json={"module_id": "singly", "mode": "stress-free",
                                                         "operation": "insertAtHead"})
    assert r.status_code == 200, r.text                                   # the old game is back
    old_game = r.json()["session_id"]
    r = agent.client.post("/api/gm/session/record", json={
        "session_id": old_game, "operation": "insertAtHead", "question_id": "q-old-1", "question_number": 1,
        "passed": True, "error_count": 0, "time_ms": 1000})
    assert r.status_code == 200, r.text
    assert _count(agent.db, QuestionAttempt, session_id=old_game) == 1
    r = agent.client.post("/api/gm/session/record", json={                # the lesson's session stays the lesson's
        "session_id": lesson_session, "operation": "insertAtHead", "question_id": "q-old-2", "question_number": 1,
        "passed": True, "error_count": 0, "time_ms": 1000})
    assert r.status_code == 409 and r.json()["detail"] == course.LESSON_SESSION
    run = agent.db.get(TeachingRun, run_id)
    assert (run.status, run.revision, run.screen) == ("active", before["revision"], "task")
    assert _count(agent.db, TeachingEvent) == facts_before                 # nothing recorded while it was off

    monkeypatch.setattr(settings, "tutor_agent_mode", "on")              # recovery
    lesson(agent)
    v = agent.view
    assert (v["run_id"], v["revision"], v["screen"]) == (run_id, before["revision"], "task")
    assert v["task"]["instance_id"] == before["task"]["instance_id"]
    assert v["teacher_turn"] == before["teacher_turn"]                    # Mira's last line, as it was
    agent.act("submit", answer(agent))
    assert agent.view["revision"] == before["revision"] + 1
    r = agent.client.post("/api/gm/session/record", json={                # Stress-Free practice is the lesson again
        "session_id": old_game, "operation": "insertAtHead", "question_id": "q-old-3", "question_number": 2,
        "passed": True, "error_count": 0, "time_ms": 1000})
    assert r.status_code == 409 and r.json()["detail"] == course.LESSON_ONLY
    assert _count(agent.db, GameSession, id=old_game) == 1


def test_switching_the_model_off_and_on_again_mid_lesson(tutor, monkeypatch):
    lesson(tutor)
    move(tutor, "start")
    move(tutor, "submit", answer(tutor, right=False))                     # Group B: the planner decides
    asked = len(tutor.fake.calls)
    assert asked >= 1

    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    status, _ = move(tutor, "submit", answer(tutor, right=False))
    assert status == 200 and len(tutor.fake.calls) == asked               # the rule teaches, at once
    off = tutor.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == tutor.view["run_id"])
                           .order_by(TeachingDecision.created_at.desc()).limit(1)).scalar_one()
    assert off.fallback_reason == "model_off"
    assert tutor.view["teacher_turn"]["text"]                              # Mira still says Group A's line

    monkeypatch.setattr(settings, "tutor_agent_model", "on")
    status, _ = move(tutor, "submit", answer(tutor, right=False))
    assert status == 202 and len(tutor.fake.calls) == asked + 1            # the planner decides again

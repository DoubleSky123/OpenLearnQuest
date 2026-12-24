"""TA6.5 B5: while the Tutor Agent is open (shadow included), its lessons ARE
Stress-Free practice on singly linked lists. A direct request to an old route cannot
teach, grade or credit around a lesson's policy:

  the old game loop    /api/gm/session/start for Stress-Free singly is 409; record /
                       next / prefetch / level-up on a Stress-Free singly session is 409
  a lesson's session   is the teaching route's: every old route that touches it is 409,
                       whatever the switches say (a rollback never hands it to the old game)
  the old tutor        /api/ai/tutor and /stream: 409 in a lesson's session, in a
                       Stress-Free session the lessons replace, and, while they are open,
                       without a session of the student's own; nothing stored, no model
  chat emotion         /api/emotion/infer-chat: the same; nothing logged, no model
  /api/progress        creating a Stress-Free singly session is 409; attempts and the
                       completion PATCH on a lesson's session are 409

Competitive mode and other modules are unchanged; the `ti_` refusal (422) still comes
first; ownership still answers before the lessons do."""
import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import GameSession, QuestionAttempt
from app.models.emotion_log import EmotionLog
from app.models.teaching import TeachingRun
from app.models.tutor_conversation import TutorConversation
from app.routes import tutor as tutor_route
from app.services import anthropic_client, emotion_agent, tutor_memory
from app.services.teaching import course

from test_teaching_events import _inst, agent  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson


class Reached(Exception):
    """The request got past the lessons' refusal (to the old route's own work)."""


def _count(db, model):
    return db.execute(select(func.count()).select_from(model)).scalar()


def _session(db, user, mode="stress-free", module="singly"):
    gs = GameSession(id=str(uuid.uuid4()), user_id=user.id, module_id=module, mode=mode, game_mode_detail=mode)
    db.add(gs)
    db.commit()
    return gs


@pytest.fixture
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a refused request must not reach a model")
    monkeypatch.setattr(anthropic_client, "get_client", refuse)
    monkeypatch.setattr(tutor_route, "get_client", refuse)
    monkeypatch.setattr(emotion_agent, "infer_from_chat", refuse)


def _mode(monkeypatch, mode):
    monkeypatch.setattr(settings, "tutor_agent_mode", mode)


def _lesson_session(agent):
    lesson(agent)
    agent.act("start")
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    return agent.db.get(GameSession, run.course_session_id)


def _gm_bodies(session_id, question_id="q-legacy-1"):
    result = {"session_id": session_id, "operation": "insertAtHead", "question_id": question_id,
              "question_number": 1, "passed": True, "error_count": 0, "time_ms": 1000}
    return {
        "/api/gm/session/record": result,
        "/api/gm/session/next": result,
        "/api/gm/session/prefetch": {"session_id": session_id},
        "/api/gm/session/level-up": {"session_id": session_id, "operation": "insertAtHead"},
    }


def _tutor_body(session_id):
    return {"session_id": session_id, "question_title": "Insert at Head", "operation": "insertAtHead",
            "user_message": "why is this wrong?"}


# ── the old game loop ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode", ["on", "shadow"])
def test_the_old_start_is_closed_where_the_lessons_are_open(agent, no_model, monkeypatch, mode):
    _mode(monkeypatch, mode)
    r = agent.client.post("/api/gm/session/start", json={"module_id": "singly", "mode": "stress-free"})
    assert r.status_code == 409 and r.json()["detail"] == course.LESSON_ONLY
    r = agent.client.post("/api/progress/sessions", json={"module_id": "singly", "mode": "stress-free"})
    assert r.status_code == 409 and r.json()["detail"] == course.LESSON_ONLY
    assert _count(agent.db, GameSession) == 0                       # nothing written
    # Competitive mode and other modules are unchanged
    r = agent.client.post("/api/progress/sessions", json={"module_id": "singly", "mode": "competitive"})
    assert r.status_code == 200, r.text
    r = agent.client.post("/api/progress/sessions", json={"module_id": "doubly", "mode": "stress-free"})
    assert r.status_code == 200, r.text
    assert not course.replaces("singly", "competitive") and not course.replaces("doubly", "stress-free")


def test_competitive_mode_still_starts_the_old_game(agent):
    r = agent.client.post("/api/gm/session/start", json={"module_id": "singly", "mode": "competitive",
                                                         "operation": "insertAtHead"})
    assert r.status_code == 200, r.text
    assert agent.db.get(GameSession, r.json()["session_id"]).mode == "competitive"


def test_with_the_entry_off_the_old_game_is_the_old_game(agent, monkeypatch):
    for mode, closed in (("off", True), ("on", False)):
        _mode(monkeypatch, mode)
        assert course.replaces("singly", "stress-free") is (not closed)
    _mode(monkeypatch, "on")
    monkeypatch.setattr(settings, "adaptive_lab_pilot", True)        # the Tutor Agent closes for a pilot
    assert not course.replaces("singly", "stress-free")
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    _mode(monkeypatch, "off")
    r = agent.client.post("/api/progress/sessions", json={"module_id": "singly", "mode": "stress-free"})
    assert r.status_code == 200, r.text
    assert course.legacy_refusal(agent.db.get(GameSession, r.json()["id"])) is None


def test_a_stress_free_session_from_before_is_closed_while_the_lessons_are_open(agent, no_model, monkeypatch):
    old = _session(agent.db, agent.alice)                            # opened by the old game before the switch
    for path, body in _gm_bodies(old.id).items():
        r = agent.client.post(path, json=body)
        assert r.status_code == 409 and r.json()["detail"] == course.LESSON_ONLY, (path, r.text)
    r = agent.client.post(f"/api/progress/sessions/{old.id}/attempts",
                          json={"question_id": "q-legacy-1", "difficulty": 1, "time_spent_ms": 1, "error_count": 0,
                                "xp_gained": 10, "passed": True})
    assert r.status_code == 409
    assert _count(agent.db, QuestionAttempt) == 0
    _mode(monkeypatch, "off")
    assert course.legacy_refusal(old) is None                        # rolled back: the old game has it again
    _mode(monkeypatch, "on")
    assert course.legacy_refusal(_session(agent.db, agent.alice, mode="competitive")) is None


# ── a lesson's own session ─────────────────────────────────────────────────────

@pytest.mark.parametrize("mode", ["on", "off"])
def test_a_lessons_session_belongs_to_the_teaching_route(agent, no_model, monkeypatch, mode):
    gs = _lesson_session(agent)
    iid = _inst(agent).id
    _mode(monkeypatch, mode)                                          # off = a rollback: still not the old game's
    for path, body in _gm_bodies(gs.id).items():
        r = agent.client.post(path, json=body)
        assert r.status_code == 409 and r.json()["detail"] == course.LESSON_SESSION, (path, r.text)
    for path in ("/api/gm/session/record", "/api/gm/session/next"):  # the ti_ refusal still answers first
        assert agent.client.post(path, json=_gm_bodies(gs.id, iid)[path]).status_code == 422
    r = agent.client.post(f"/api/progress/sessions/{gs.id}/attempts",
                          json={"question_id": "q-legacy-1", "difficulty": 1, "time_spent_ms": 1, "error_count": 0,
                                "xp_gained": 10, "passed": True})
    assert r.status_code == 409 and r.json()["detail"] == course.LESSON_SESSION
    r = agent.client.patch(f"/api/progress/sessions/{gs.id}/complete",
                           json={"game_mode_detail": "practice-comp", "lives_remaining": 3})
    assert r.status_code == 409
    agent.db.expire_all()
    gs = agent.db.get(GameSession, gs.id)
    assert (gs.game_mode_detail, gs.completed_at, gs.lives_remaining) == ("tutor-agent", None, None)
    assert _count(agent.db, QuestionAttempt) == 0


def test_another_students_lesson_answers_like_any_other_session(agent, no_model):
    gs = _lesson_session(agent)
    agent.current["user"] = agent.bob
    for path, body in _gm_bodies(gs.id).items():
        assert agent.client.post(path, json=body).status_code == 403, path       # ownership first, as before
    r = agent.client.post(f"/api/progress/sessions/{gs.id}/attempts",
                          json={"question_id": "q", "difficulty": 1, "time_spent_ms": 1, "error_count": 0,
                                "xp_gained": 0, "passed": True})
    assert r.status_code == 404


def test_only_the_tutor_agent_marks_a_session_as_a_lesson(agent):
    gs = _session(agent.db, agent.alice, mode="competitive")
    r = agent.client.patch(f"/api/progress/sessions/{gs.id}/complete", json={"game_mode_detail": course.DETAIL})
    assert r.status_code == 422
    agent.db.expire_all()
    assert agent.db.get(GameSession, gs.id).game_mode_detail == "competitive"     # unchanged
    r = agent.client.patch(f"/api/progress/sessions/{gs.id}/complete", json={"game_mode_detail": "practice-comp"})
    assert r.status_code == 200
    agent.db.expire_all()
    assert agent.db.get(GameSession, gs.id).game_mode_detail == "practice-comp"


# ── the old tutor and chat emotion ─────────────────────────────────────────────

def test_the_old_tutor_never_talks_inside_a_lesson(agent, no_model, monkeypatch):
    gs = _lesson_session(agent)
    old = _session(agent.db, agent.alice)
    theirs = _session(agent.db, agent.bob, mode="competitive")
    for sid in (gs.id, old.id, None, theirs.id, "no-such-session"):
        for path in ("/api/ai/tutor/stream", "/api/ai/tutor"):
            r = agent.client.post(path, json=_tutor_body(sid))
            assert r.status_code == 409, (path, sid, r.text)
    assert _count(agent.db, TutorConversation) == 0                  # nothing stored, no model asked
    # reading a conversation back stays open (no model, no write)
    r = agent.client.get("/api/ai/tutor/history", params={"session_id": gs.id, "question_title": "Insert at Head"})
    assert r.status_code == 200 and r.json()["messages"] == []
    # a rollback: the lesson's session stays closed; a request without a session is the old tutor's again
    _mode(monkeypatch, "off")
    assert agent.client.post("/api/ai/tutor/stream", json=_tutor_body(gs.id)).status_code == 409

    def reached(*a, **k):
        raise Reached
    monkeypatch.setattr(tutor_memory, "get_or_create_conversation", reached)
    with pytest.raises(Reached):
        agent.client.post("/api/ai/tutor/stream", json=_tutor_body(None))


def test_competitive_mode_keeps_its_tutor(agent, monkeypatch):
    _mode(monkeypatch, "on")
    mine = _session(agent.db, agent.alice, mode="competitive")

    def reached(*a, **k):
        raise Reached
    monkeypatch.setattr(tutor_memory, "get_or_create_conversation", reached)
    for path in ("/api/ai/tutor/stream", "/api/ai/tutor"):
        with pytest.raises(Reached):
            agent.client.post(path, json=_tutor_body(mine.id))


def test_chat_emotion_is_never_read_in_a_lesson(agent, no_model, monkeypatch):
    gs = _lesson_session(agent)
    old = _session(agent.db, agent.alice)
    for sid in (gs.id, old.id, None):
        r = agent.client.post("/api/emotion/infer-chat",
                              json={"session_id": sid, "messages": [{"role": "user", "content": "I give up"}]})
        assert r.status_code == 409, (sid, r.text)
    assert _count(agent.db, EmotionLog) == 0
    mine = _session(agent.db, agent.alice, mode="competitive")
    monkeypatch.setattr(emotion_agent, "infer_from_chat",
                        lambda messages: {"emotion": "frustrated", "confidence": 0.7, "action": "ease"})
    r = agent.client.post("/api/emotion/infer-chat",
                          json={"session_id": mine.id, "messages": [{"role": "user", "content": "I give up"}]})
    assert r.status_code == 200 and r.json()["emotion"] == "frustrated"
    assert _count(agent.db, EmotionLog) == 1

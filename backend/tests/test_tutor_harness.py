"""Classroom-safety harness around the tutor stream route (no real Claude calls).

The fake client below stands in for anthropic's `messages.stream` context
manager; each scripted attempt either streams tokens or raises — before or
after the first token — so retry / partial / error paths are exercised end to
end through FastAPI, the in-memory DB and tutor_turns telemetry.
"""
import json
import pathlib
import re
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.dependencies import get_current_user
from app.main import app
from app.models import GameSession, TutorConversation, TutorMessage, TutorTurn, User
from app.routes import tutor as tutor_route
from app.services import tutor_agent, tutor_telemetry


class _Boom(Exception):
    """Stands in for an Anthropic overload / timeout."""


class _FakeStream:
    def __init__(self, script: dict):
        self.script = script

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def text_stream(self):
        for tok in self.script.get("tokens", []):
            yield tok
        if self.script.get("fail_with"):
            raise self.script["fail_with"]
        if self.script.get("fail"):
            raise _Boom("overloaded_error: secret internal detail")

    def get_final_message(self):
        return SimpleNamespace(
            stop_reason=self.script.get("stop_reason", "end_turn"),
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
            content=self.script.get("content", []),
        )


class _FakeClient:
    """Each messages.stream() call consumes the next scripted attempt."""

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.calls: list[dict] = []
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        script = self.scripts.pop(0)
        if script.get("raise"):
            raise script["raise"]
        if script.get("fail_on_open"):
            raise _Boom("connection refused: secret internal detail")
        return _FakeStream(script)


@pytest.fixture()
def harness(db, monkeypatch):
    user = User(email="s@example.com", username="student", password_hash="x")
    db.add(user)
    db.commit()
    session = GameSession(user_id=user.id, module_id="singly", mode="challenge")
    db.add(session)
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    def use(*scripts):
        fake = _FakeClient(*scripts)
        monkeypatch.setattr(tutor_route, "_client", fake)
        return fake

    yield SimpleNamespace(db=db, user=user, session=session, use=use, client=TestClient(app))
    app.dependency_overrides.clear()


def _body(h, **over):
    body = {
        "session_id": h.session.id,
        "question_id": "q-123",
        "question_title": "Insert at Head",
        "operation": "insertAtHead",
        "question_type": "ordering",
        "your_answer": ["newNode = createNode(5);", "head = newNode;", "newNode.next = head;"],
        "correct_answer": ["newNode = createNode(5);", "newNode.next = head;", "head = newNode;"],
        "error_count": 1,
        "user_message": "why is this wrong?",
        "board_phase": "assembly",
    }
    body.update(over)
    return body


def _events(resp) -> list:
    out = []
    for line in resp.text.splitlines():
        if not line.startswith("data: "):
            continue
        payload = line[6:]
        out.append(payload if payload == "[DONE]" else json.loads(payload))
    return out


def _streamed_text(events) -> str:
    return "".join(e["token"] for e in events if isinstance(e, dict) and "token" in e)


def _only_turn(db) -> TutorTurn:
    turns = db.query(TutorTurn).all()
    assert len(turns) == 1
    return turns[0]


def _assistant_texts(db) -> list[str]:
    return [m.content for m in db.query(TutorMessage).filter(TutorMessage.role == "assistant").all()]


def test_happy_path_streams_and_records_telemetry(harness):
    harness.use({"tokens": ["What does ", "head point to?"]})
    resp = harness.client.post("/api/ai/tutor/stream", json=_body(harness))
    events = _events(resp)

    assert _streamed_text(events) == "What does head point to?"
    assert events[-1] == "[DONE]"
    assert _assistant_texts(harness.db) == ["What does head point to?"]

    turn = _only_turn(harness.db)
    assert turn.status == "ok"
    assert turn.question_id == "q-123" and turn.session_id == harness.session.id
    assert turn.board_phase == "assembly" and turn.error_count_claimed == 1
    assert (turn.input_tokens, turn.output_tokens) == (100, 20)
    assert turn.ttft_ms is not None and turn.total_ms is not None
    assert turn.model == tutor_agent.TUTOR_MODEL and turn.tutor_version == tutor_agent.TUTOR_VERSION
    assert turn.message_id is not None and turn.ended_at is not None


def test_client_cannot_choose_the_model(harness):
    fake = harness.use({"tokens": ["ok"]})
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, model="claude-opus-expensive"))
    assert fake.calls[0]["model"] == tutor_agent.TUTOR_MODEL
    assert fake.calls[0]["timeout"] <= tutor_route.PER_CALL_TIMEOUT_S


def test_failure_before_any_token_retries_the_whole_turn_once(harness):
    fake = harness.use({"fail_on_open": True}, {"tokens": ["Second try."]})
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))
    assert len(fake.calls) == 2
    assert _streamed_text(events) == "Second try."
    assert _only_turn(harness.db).status == "ok"


def test_a_4xx_is_not_retried(harness):
    """No credit / bad request fails the same way twice — don't spend the call."""
    import httpx
    from anthropic import BadRequestError, InternalServerError

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    no_credit = BadRequestError("credit balance is too low", response=httpx.Response(400, request=req), body=None)
    overloaded = InternalServerError("overloaded", response=httpx.Response(529, request=req), body=None)
    assert not tutor_route._worth_retrying(no_credit)
    assert tutor_route._worth_retrying(overloaded)

    fake = harness.use({"raise": no_credit}, {"tokens": ["should not be reached"]})
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))
    assert len(fake.calls) == 1
    assert [e["error"] for e in events if isinstance(e, dict) and "error" in e] == [tutor_route.GENERIC_ERROR]


def _stream_error(error_type: str):
    """What the SDK raises for an `event: error` in the middle of a stream: the HTTP
    response was a 200, so status_code is 200 and only the body says what failed."""
    import httpx
    from anthropic import APIStatusError

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": error_type, "message": "secret internal detail"}}
    return APIStatusError(str(body), response=httpx.Response(200, request=req), body=body)


def test_an_overload_in_the_middle_of_a_stream_is_retried(harness):
    """The most common failure with a class on the tutor at once."""
    assert tutor_route._worth_retrying(_stream_error("overloaded_error"))
    assert tutor_route._worth_retrying(_stream_error("api_error"))
    assert not tutor_route._worth_retrying(_stream_error("invalid_request_error"))

    fake = harness.use({"tokens": [], "fail_with": _stream_error("overloaded_error")},
                       {"tokens": ["Second try."]})
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))
    assert len(fake.calls) == 2
    assert _streamed_text(events) == "Second try."
    assert _only_turn(harness.db).status == "ok"


def test_two_failures_show_a_generic_error_never_the_exception(harness):
    harness.use({"fail_on_open": True}, {"tokens": [], "fail": True})
    resp = harness.client.post("/api/ai/tutor/stream", json=_body(harness))
    events = _events(resp)
    errors = [e["error"] for e in events if isinstance(e, dict) and "error" in e]
    assert errors == [tutor_route.GENERIC_ERROR]
    assert "secret" not in resp.text
    assert _assistant_texts(harness.db) == []
    assert _only_turn(harness.db).status == "error"


def test_failure_after_text_was_shown_closes_the_reply_as_partial(harness):
    fake = harness.use({"tokens": ["Look at step one"], "fail": True})
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))
    assert len(fake.calls) == 1, "text already reached the student, so no retry"
    expected = "Look at step one" + tutor_route.PARTIAL_TAIL
    assert _streamed_text(events) == expected
    assert _assistant_texts(harness.db) == [expected]
    assert _only_turn(harness.db).status == "partial"


def test_tool_calls_record_name_and_concept_but_never_the_reason(harness):
    tool_block = SimpleNamespace(
        type="tool_use", id="tu_1", name="lookup_resource",
        input={"concept": "pointer_assignment", "reason": "student said 'I am lost on line 2'"},
    )
    harness.use(
        {"tokens": ["Here is a video. "], "stop_reason": "tool_use", "content": [tool_block]},
        {"tokens": ["Watch the pointer order."]},
    )
    harness.client.post("/api/ai/tutor/stream", json=_body(harness))
    turn = _only_turn(harness.db)
    assert turn.tool_calls == [{"name": "lookup_resource", "concept": "pointer_assignment"}]
    assert "reason" not in json.dumps(turn.tool_calls)
    assert "youtube.com" in _assistant_texts(harness.db)[0], "a fetched video's link is always appended"


def _flood(h, n, prefix=""):
    conv = TutorConversation(user_id=h.user.id, session_id=h.session.id,
                             operation="insertAtHead", question_title=f"Insert at Head {prefix}{n}", message_count=n)
    h.db.add(conv)
    h.db.commit()
    for i in range(n):
        h.db.add(TutorMessage(conversation_id=conv.id, role="user", content=f"{prefix}msg {i}",
                              created_at=datetime.utcnow()))
    h.db.commit()


def test_rate_limit_returns_a_notice_without_calling_the_model(harness):
    _flood(harness, tutor_telemetry.RATE_LIMIT_MESSAGES)
    fake = harness.use()
    before = harness.db.query(TutorMessage).count()
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))

    assert events == [{"notice": tutor_route.RATE_NOTICE}, "[DONE]"]
    assert fake.calls == []
    assert harness.db.query(TutorMessage).count() == before, "a rejected message is not stored"
    assert _only_turn(harness.db).status == "rate_limited"


def test_proactive_push_is_never_rate_limited(harness):
    _flood(harness, tutor_telemetry.RATE_LIMIT_MESSAGES)
    harness.use({"tokens": ["What happens to the old head?"]})
    body = _body(harness, user_message="[PROACTIVE_INIT] The student is struggling.")
    events = _events(harness.client.post("/api/ai/tutor/stream", json=body))
    assert _streamed_text(events) == "What happens to the old head?"
    assert _only_turn(harness.db).proactive is True


def test_the_proactive_prefix_is_not_a_way_around_the_limit(harness):
    """[PROACTIVE_INIT] is plain text a client can type: past the few real pushes a
    minute can hold, those messages count like any other."""
    P = tutor_telemetry.PROACTIVE_PREFIX
    _flood(harness, tutor_telemetry.RATE_LIMIT_MESSAGES + tutor_telemetry.PROACTIVE_FREE, prefix=P + " ")
    fake = harness.use()
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))
    assert events == [{"notice": tutor_route.RATE_NOTICE}, "[DONE]"]
    events = _events(harness.client.post("/api/ai/tutor/stream",
                                         json=_body(harness, user_message=P + " again")))
    assert events == [{"notice": tutor_route.RATE_NOTICE}, "[DONE]"]
    assert fake.calls == []


def _mistakes(h, n, question_id="q-123"):
    from app.models import Mistake
    for _ in range(n):
        h.db.add(Mistake(user_id=h.user.id, question_id=question_id, source="agentic",
                         title="Insert at Head", your_answer=[], correct_answer=[], explanation=""))
    h.db.commit()


def test_the_final_hint_needs_mistakes_the_server_saw(harness):
    """The client's error_count is a claim; the final hint (the tutor may state the
    step) is honoured only for the board mistakes that were actually posted."""
    harness.use({"tokens": ["ok"]}, {"tokens": ["ok"]}, {"tokens": ["ok"]})
    body = _body(harness, final_hint=True, error_count=9, user_message="just tell me")
    harness.client.post("/api/ai/tutor/stream", json=body)
    _mistakes(harness, tutor_agent.FINAL_HINT_MIN_ERRORS, question_id="another-question")
    _mistakes(harness, tutor_agent.FINAL_HINT_MIN_ERRORS - 1)
    harness.client.post("/api/ai/tutor/stream", json=body)
    _mistakes(harness, 1)
    harness.client.post("/api/ai/tutor/stream", json={**body, "user_message": "and now?"})
    turns = harness.db.query(TutorTurn).order_by(TutorTurn.started_at).all()
    assert [t.final_hint for t in turns] == [False, False, True]


def test_legacy_post_hides_exception_text(harness, monkeypatch):
    def boom(**kw):
        raise _Boom("secret internal detail")
    monkeypatch.setattr(tutor_agent, "chat", boom)
    resp = harness.client.post("/api/ai/tutor", json=_body(harness))
    assert resp.status_code == 503
    assert resp.json()["detail"] == tutor_route.GENERIC_ERROR
    assert _only_turn(harness.db).status == "error"


def test_every_anthropic_client_comes_from_the_factory():
    """Only anthropic_client.py may construct Anthropic(): everything else must
    inherit its timeouts (the SDK default is 10 minutes)."""
    app_dir = pathlib.Path(__file__).resolve().parents[1] / "app"
    offenders = [
        str(p.relative_to(app_dir)) for p in app_dir.rglob("*.py")
        if p.name != "anthropic_client.py" and re.search(r"\bAnthropic\(", p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_reviewing_is_honoured_only_once_the_attempt_is_recorded(harness):
    """"reviewing" lets the tutor explain the answer outright. A client can send it
    while still solving; the server believes it only after the attempt exists."""
    from app.models import QuestionAttempt
    fake = harness.use({"tokens": ["ok"]}, {"tokens": ["ok"]})
    body = _body(harness, phase="reviewing", user_message="why is step 2 first?")
    harness.client.post("/api/ai/tutor/stream", json=body)
    # as the game master records it: server-derived question_type, the operation
    harness.db.add(QuestionAttempt(session_id=harness.session.id, question_id="q-123", difficulty=1,
                                   passed=True, error_count=1, question_type="ordering",
                                   operation="insertAtHead"))
    harness.db.commit()
    harness.client.post("/api/ai/tutor/stream", json={**body, "user_message": "and now?"})
    turns = harness.db.query(TutorTurn).order_by(TutorTurn.started_at).all()
    assert [t.phase for t in turns] == ["solving", "reviewing"]
    assert fake.calls[0]["system"] == tutor_agent.system_prompt_for("solving", False)
    assert fake.calls[1]["system"] == tutor_agent.system_prompt_for("reviewing", False)


def test_a_legacy_attempt_row_can_not_unlock_reviewing(harness):
    """POST /api/progress/sessions/{id}/attempts takes any question id from the
    client; such a row (no question_type, no operation) must not open the answer."""
    harness.use({"tokens": ["ok"]})
    r = harness.client.post(f"/api/progress/sessions/{harness.session.id}/attempts", json={
        "question_id": "q-123", "difficulty": 1, "time_spent_ms": 1, "error_count": 0, "xp_gained": 0,
        "passed": True})
    assert r.status_code == 200
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, phase="reviewing"))
    assert harness.db.query(TutorTurn).one().phase == "solving"


def test_an_answered_question_can_not_lend_its_mistakes_to_the_final_hint(harness):
    from app.models import Mistake, QuestionAttempt
    for _ in range(3):
        harness.db.add(Mistake(user_id=harness.user.id, question_id="q-123", source="agentic",
                               title="Insert at Head", your_answer=[], correct_answer=[], explanation=""))
    harness.db.commit()
    harness.use({"tokens": ["ok"]}, {"tokens": ["ok"]})
    body = _body(harness, final_hint=True, error_count=3)
    harness.client.post("/api/ai/tutor/stream", json=body)          # still solving: allowed
    harness.db.add(QuestionAttempt(session_id=harness.session.id, question_id="q-123", difficulty=1,
                                   passed=True, error_count=3, question_type="ordering",
                                   operation="insertAtHead"))
    harness.db.commit()
    harness.client.post("/api/ai/tutor/stream", json={**body, "user_message": "next one?"})
    turns = harness.db.query(TutorTurn).order_by(TutorTurn.started_at).all()
    assert [t.final_hint for t in turns] == [True, False]


def test_a_repeated_legacy_attempt_is_acknowledged_not_a_500(harness):
    body = {"question_id": "same", "difficulty": 1, "time_spent_ms": 1, "error_count": 0, "xp_gained": 0,
            "passed": True}
    for _ in range(2):
        assert harness.client.post(f"/api/progress/sessions/{harness.session.id}/attempts",
                                   json=body).status_code == 200


def test_a_reply_the_student_closed_mid_stream_is_saved_as_cancelled(harness, monkeypatch):
    """Starlette finalizes the stream after get_db closed the request's session;
    the turn is then written through a session of its own."""
    from sqlalchemy.orm import sessionmaker
    from app import database
    from app.routes import tutor as route
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=harness.db.get_bind()))
    monkeypatch.setattr(route, "StreamingResponse", lambda gen, media_type: gen)   # the raw generator
    harness.use({"tokens": ["one ", "two ", "three"]})
    req = route.TutorRequest(**_body(harness))
    gen = route.tutor_chat_stream(req, harness.user, harness.db)
    next(gen)                        # the student has seen the first token ...
    harness.db.close()               # ... get_db's cleanup runs ...
    gen.close()                      # ... and the abandoned generator is finalized
    turn = harness.db.query(TutorTurn).one()
    assert turn.status == "cancelled" and turn.ended_at is not None


def test_another_questions_mistakes_do_not_unlock_the_final_hint(harness):
    harness.use({"tokens": ["ok"]})
    from app.models import Mistake
    for _ in range(tutor_agent.FINAL_HINT_MIN_ERRORS):
        harness.db.add(Mistake(user_id=harness.user.id, question_id="q-123", source="agentic",
                               title="Reverse List", your_answer=[], correct_answer=[], explanation=""))
    harness.db.commit()
    harness.client.post("/api/ai/tutor/stream",
                        json=_body(harness, final_hint=True, error_count=9, user_message="just tell me"))
    assert _only_turn(harness.db).final_hint is False


def test_a_rate_limit_is_not_retried_by_the_route(harness):
    """The SDK already honoured retry-after once; a second turn from every student
    in a throttled class at the same moment only keeps the limit in place."""
    import httpx
    from anthropic import RateLimitError
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    limited = RateLimitError("rate limited", response=httpx.Response(429, request=req), body=None)
    assert not tutor_route._worth_retrying(limited)
    assert not tutor_route._worth_retrying(_stream_error("rate_limit_error"))
    fake = harness.use({"raise": limited}, {"tokens": ["should not be reached"]})
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness)))
    assert len(fake.calls) == 1
    assert [e["error"] for e in events if isinstance(e, dict) and "error" in e] == [tutor_route.GENERIC_ERROR]


def test_a_crafted_oversized_request_is_refused(harness):
    fake = harness.use()
    r = harness.client.post("/api/ai/tutor/stream", json=_body(harness, board_note="x" * 100_000))
    assert r.status_code == 422 and fake.calls == []


def test_a_long_conversation_keeps_working(harness):
    """TutorChat resends the whole restored conversation every turn. A cap that
    rejected it locked the heaviest tutor users out for the rest of the session;
    the server keeps the recent tail instead."""
    harness.use({"tokens": ["Still here."]})
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i}"} for i in range(90)]
    events = _events(harness.client.post("/api/ai/tutor/stream", json=_body(harness, messages=history)))
    assert _streamed_text(events) == "Still here."


def test_an_oversized_free_form_field_is_refused(harness):
    fake = harness.use()
    r = harness.client.post("/api/ai/tutor/stream",
                            json=_body(harness, error_diagnosis={"error_type": "x", "detail": "x" * 100_000}))
    assert r.status_code == 422 and fake.calls == []


def test_chat_emotion_inference_is_rate_limited(harness, monkeypatch):
    """Each infer-chat is a paid model call; a looping client gets the neutral
    label without one."""
    from app.routes import emotion as emotion_route
    from app.services import emotion_agent
    calls = []
    monkeypatch.setattr(emotion_agent, "infer_from_chat",
                        lambda messages: calls.append(1) or {"emotion": "confused", "confidence": 0.8, "action": "none"})
    for _ in range(emotion_route.CHAT_INFER_MAX + 5):
        r = harness.client.post("/api/emotion/infer-chat", json={"messages": [{"role": "user", "content": "x"}]})
        assert r.status_code == 200
    assert len(calls) == emotion_route.CHAT_INFER_MAX


def test_the_generation_self_test_is_for_admins_only(harness):
    """Up to 20 questions x 3 model attempts per request: not a student endpoint."""
    r = harness.client.post("/api/gm/test-generation", json={"operation": "insertAtHead", "n": 20})
    assert r.status_code == 403


# ── 2026-12-06 tutor review ──────────────────────────────────────────────────
def test_the_opening_message_reaches_the_model_but_is_never_stored(harness):
    opener = "Hi! Which pair of steps are you surest about?"
    fake = harness.use({"tokens": ["Let's look at one pair."]}, {"tokens": ["Good."]})
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, opener=opener))
    assert opener in fake.calls[0]["messages"][0]["content"]
    assert opener not in " ".join(_assistant_texts(harness.db))   # the transcript holds only real replies
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, opener=opener, user_message="ok"))
    assert opener not in str(fake.calls[1]["messages"][-1]["content"])


def test_a_wrong_pick_on_this_question_is_not_called_a_past_mistake(harness):
    from app.models import Mistake
    for qid, answer in (("q-123", "line 2: head.next"), ("q-old", "line 3: NULL")):
        harness.db.add(Mistake(user_id=harness.user.id, question_id=qid, source="agentic",
                               title="Insert at Head", your_answer=[answer], correct_answer=["x"], explanation=""))
    harness.db.commit()
    fake = harness.use({"tokens": ["ok"]})
    harness.client.post("/api/ai/tutor/stream", json=_body(harness))
    this_q, earlier = fake.calls[0]["messages"][0]["content"].split("EARLIER questions")
    assert "line 2: head.next" in this_q and "line 3: NULL" not in this_q
    assert "line 3: NULL" in earlier


def test_find_bug_gets_no_diagnosis_of_the_questions_own_bug(harness):
    fake = harness.use({"tokens": ["ok"]})
    harness.client.post("/api/ai/tutor/stream", json=_body(
        harness, question_type="find_bug", board_phase="hunting",
        your_answer=["newNode = createNode(5);", "newNode.next = head.next;", "head = newNode;"],
        correct_answer=["newNode = createNode(5);", "newNode.next = head;", "head = newNode;"]))
    ctx = fake.calls[0]["messages"][0]["content"]
    assert "[ERROR DIAGNOSIS" not in ctx and "[FINDING THE LINE]" in ctx
    assert "The bug is in step 2" not in ctx and "newNode.next = head;" not in ctx


def test_opening_the_chat_is_a_model_turn_that_is_stored(harness):
    """Opening the chat sends a [PROACTIVE_INIT] turn (tutorOpener.openingMessage):
    the model writes the first message from [OPENING TURN], the reply is stored so
    reopening the chat shows it, and the turn counts as proactive (free up to
    PROACTIVE_FREE a minute)."""
    from app.models import TutorMessage, TutorTurn
    opening = "[PROACTIVE_INIT] The student opened the tutor on this step, before answering it."
    fake = harness.use({"tokens": ["This step has to make a brand-new node. Which option does that?"]},
                       {"tokens": ["Smaller step."]})
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, user_message=opening))
    first = fake.calls[0]["messages"][0]["content"]
    assert "[OPENING TURN]" in first and "Student says:" not in first
    stored = {(m.role, m.content) for m in harness.db.query(TutorMessage)}
    assert ("user", opening) in stored and any(role == "assistant" for role, _ in stored)
    assert harness.db.query(TutorTurn).first().proactive is True
    # the student's own follow-up is a normal turn on top of it
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, user_message="I need more guidance"))
    later = fake.calls[1]["messages"]
    assert later[-1]["content"].endswith("I need more guidance") and "[OPENING TURN]" not in later[-1]["content"]


def test_the_tutor_is_told_what_their_answer_does_on_every_turn(harness):
    """[WHAT THEIR ANSWER DOES] (answer_run): the board sends the wrong answer as
    a program + the board, the server runs it and the tutor gets the executor's
    account in the first turn AND every refresh: the tutor never works it out
    itself (it got it wrong: "99 is freed")."""
    run = {"lines": ["newNode = createNode(5);", "head = newNode;", "newNode.next = head;"],
           "board": {"values": [59, 88], "value": 5}, "step": None}
    fake = harness.use({"tokens": ["First."]}, {"tokens": ["Second."]})
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, answer_run=run))
    harness.client.post("/api/ai/tutor/stream", json=_body(harness, answer_run=run, user_message="still lost"))
    first, refresh = (c["messages"][-1]["content"] for c in fake.calls)
    for text in (first, refresh):
        assert "[WHAT THEIR ANSWER DOES]" in text
        assert "5 → back to 5 (5 points to itself), a loop" in text
        assert "Nodes 59, 88 can no longer be reached" in text


def test_a_run_that_cannot_be_read_is_left_out_and_never_fails_the_turn(harness):
    fake = harness.use({"tokens": ["Fine."]})
    bad = {"lines": ["newNode = createNode(5);"], "board": {"values": [1, 2], "cycle_to": 7}}
    r = harness.client.post("/api/ai/tutor/stream", json=_body(harness, answer_run=bad))
    assert r.status_code == 200 and "Fine." in r.text
    assert "[WHAT THEIR ANSWER DOES]" not in fake.calls[0]["messages"][-1]["content"]


def test_an_oversized_or_malformed_run_is_dropped_never_a_failed_turn(harness):
    """Size-capped like every stored/prompted field, but an aid: what can't be
    read is left out and the student still gets their reply."""
    fake = harness.use(*({"tokens": ["ok"]} for _ in range(3)))
    for run in ({"lines": ["x = 1;"] * 21, "board": {"values": [1]}},
                {"lines": ["x = 1;"], "board": {"values": list(range(31))}},
                {"lines": ["x = 1;"], "board": {"values": ["59", "eighty"]}}):
        r = harness.client.post("/api/ai/tutor/stream", json=_body(harness, answer_run=run))
        assert r.status_code == 200 and "ok" in r.text
    assert not any("[WHAT THEIR ANSWER DOES]" in c["messages"][-1]["content"] for c in fake.calls)


def test_a_wrong_blank_is_run_only_up_to_the_next_open_blank(harness):
    """fill_blank: the run carries the reference's answer for every later blank.
    The route stops before the first one still open on the board, so the tutor
    is never told what a program the student did not write does."""
    fake = harness.use({"tokens": ["ok"]})
    shown = ["newNode = createNode(5);", "newNode.next = ___;", "___ = newNode;"]
    run = {"lines": ["newNode = createNode(5);", "newNode.next = head.next;", "head = newNode;"],
           "board": {"values": [59, 88], "value": 5}, "step": 1}
    harness.client.post("/api/ai/tutor/stream", json=_body(
        harness, question_type="fill_blank", board_phase="blank", your_answer=shown, answer_run=run))
    ctx = fake.calls[0]["messages"][-1]["content"]
    assert "[WHAT THEIR ANSWER DOES]" in ctx and "Run only up to step 2" in ctx
    assert "step 2: newNode.next = head.next;  ← their answer" in ctx
    assert "step 3: head = newNode;" not in ctx and "Result:" not in ctx

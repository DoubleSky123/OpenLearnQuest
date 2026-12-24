"""Tutor Agent TA6: the HTTP contract of /api/teaching in one place (doc 8.1).

Status codes: not logged in 401; closed (the mode off, a study, the lab pilot) 403
on every student route while /status says closed; a body or a move that is not
allowed 422; an old page or an ended plan 409. A run, an instance or a milestone
the caller cannot see answers exactly like one that does not exist, so a response
never tells whose it is. Reading (a run, the status, the progress page) writes no
fact, takes no number, asks for no decision and builds no item. Resuming shows the
same board with the options in the same order and the picks already made. A
confirmation sent twice is one fact and cannot be taken back. A view holds only the
student's fields; the status never names the policy a student was given.

The doc's revision example (8.1): an answer at revision r is saved at r + 1 and the
page waits (202). A move of the student's own while the teacher is choosing lands
at r + 2 and the late answer is dropped (this design offers no help to decline until
the teacher has chosen, so the student's own move is asking for help, or a second
answer: S10, only the newest decision is ever shown). With no other move, the
teacher's choice lands at r + 2. Both apps mount the routes.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import main as root_main
from app.config import settings
from app.dependencies import get_current_user
from app.main import app
from app.models.teaching import (LearnerProfile, TeachingDecision, TeachingEvent, TeachingInstance,
                                 TeachingRequest, TeachingRun)
from app.services.teaching import decisions
from test_teaching_admin import TEACHER_ONLY
from test_teaching_events import PRIVATE_KEYS, _keys, _script, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_planner import NoClose, last, move, tail_started, tutor  # noqa: F401  (tutor is a fixture)
from test_teaching_policy import item, pick

VIEW_KEYS = {"run_id", "revision", "status", "screen", "actions", "message", "progress", "task", "side", "result",
             "offer", "help", "pending", "summary", "why", "teacher_turn", "milestones", "replayed",
             "current_revision"}


def _routes(run="tr_nope", inst="ti_nope", event="te_nope"):
    """Every student route with a body it would accept."""
    rid = lambda: str(uuid.uuid4())                                         # noqa: E731
    return [
        ("POST", "/api/teaching/runs", {"request_id": rid()}),
        ("GET", f"/api/teaching/runs/{run}", None),
        ("POST", f"/api/teaching/runs/{run}/actions", {"request_id": rid(), "revision": 0, "action": "start"}),
        ("POST", f"/api/teaching/runs/{run}/shown", {"request_id": rid(), "shown_id": inst}),
        ("POST", f"/api/teaching/runs/{run}/questions", {"request_id": rid(), "revision": 0, "text": "why?"}),
        ("POST", f"/api/teaching/runs/{run}/milestones/{event}/seen", {"request_id": rid()}),
        ("GET", "/api/teaching/me/progress", None),
    ]


def _counts(db):
    """Everything a request could add or move."""
    return {
        "facts": db.execute(select(func.count()).select_from(TeachingEvent)).scalar(),
        "items": db.execute(select(func.count()).select_from(TeachingInstance)).scalar(),
        "decisions": db.execute(select(func.count()).select_from(TeachingDecision)).scalar(),
        "receipts": db.execute(select(func.count()).select_from(TeachingRequest)).scalar(),
        "numbers": sorted(db.execute(select(LearnerProfile.last_seq)).scalars()),
        "revisions": sorted(db.execute(select(TeachingRun.revision)).scalars()),
    }


# ── who may ask ────────────────────────────────────────────────────────────────

def test_without_a_login_every_route_is_401(agent):
    app.dependency_overrides.pop(get_current_user)
    c = TestClient(app)
    for method, path, body in _routes() + [("GET", "/api/teaching/status", None),
                                           ("GET", "/api/teaching/admin/students/x/runs", None),
                                           ("POST", "/api/teaching/admin/preview", {"script": "S01"})]:
        r = c.request(method, path, json=body)
        assert r.status_code == 401, (path, r.status_code)


@pytest.mark.parametrize("closed", ["off", "study", "pilot"])
def test_closed_is_403_on_every_student_route_and_the_status_says_so(agent, monkeypatch, closed):
    agent.open_run()                                          # a plan from before it closed
    run = agent.view["run_id"]
    if closed == "off":
        monkeypatch.setattr(settings, "tutor_agent_mode", "off")
    else:
        monkeypatch.setattr(settings, "study_enabled" if closed == "study" else "adaptive_lab_pilot", True)
    before = _counts(agent.db)
    for method, path, body in _routes(run=run):
        r = agent.client.request(method, path, json=body)
        assert r.status_code == 403, (path, r.status_code)
    assert agent.client.get("/api/teaching/status").json() == {"open": False, "active_run": None}
    assert _counts(agent.db) == before


def test_what_the_caller_cannot_see_answers_like_what_does_not_exist(agent):
    agent.open_run()
    agent.act("start")
    alice_run, alice_item = agent.view["run_id"], agent.view["task"]["instance_id"]
    agent.current["user"] = agent.bob
    agent.open_run()
    bob_run = agent.view["run_id"]
    before = _counts(agent.db)
    for theirs, made_up in zip(_routes(run=alice_run, inst=alice_item), _routes(run="tr_" + "0" * 22)):
        method, path, body = theirs
        if path.endswith("/runs") or path.endswith("/progress"):
            continue                                          # no object in the path
        a = agent.client.request(method, path, json=body)
        b = agent.client.request(made_up[0], made_up[1], json=made_up[2])
        assert a.status_code == b.status_code == 404, (path, a.status_code, b.status_code)
        assert a.json() == b.json()
    # on their own plan, another student's item is just "nothing to confirm", as a made-up one
    a = agent.post(f"/api/teaching/runs/{bob_run}/shown", {"request_id": str(uuid.uuid4()), "shown_id": alice_item},
                   expect=422)
    b = agent.post(f"/api/teaching/runs/{bob_run}/shown", {"request_id": str(uuid.uuid4()), "shown_id": "ti_made_up"},
                   expect=422)
    assert a == b
    assert _counts(agent.db) == before


def test_identity_is_only_the_login(agent):
    for body in ({"request_id": str(uuid.uuid4()), "user_id": agent.bob.id},
                 {"request_id": str(uuid.uuid4()), "assigned_policy": "agent"}):
        agent.post("/api/teaching/runs", body, expect=422)
    agent.open_run()
    agent.act("start", expect=422, user_id=agent.bob.id)
    agent.act("start", expect=422, policy="rule")


# ── 422 and 409 ────────────────────────────────────────────────────────────────

def test_a_move_that_is_not_allowed_is_422_and_an_old_page_is_409(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    agent.open_run()
    welcome = agent.view["revision"]
    agent.act("fly", expect=422)                              # not a move at all
    agent.act("next", expect=422)                             # a move, but not on this screen
    agent.act("start")
    agent.act("submit", expect=422)                           # an answer is missing
    agent.act("skip", answer(agent), expect=422)              # only a submission carries one
    agent.act("submit", answer(agent), expect=409, instance_id="ti_made_up")    # not the item on screen: an old page
    rid = str(uuid.uuid4())
    agent.act("submit", answer(agent, right=False), request_id=rid)
    agent.act("skip", expect=422, request_id=rid)             # one request id, another move
    agent.act("start", expect=409, revision=welcome)          # an old tab
    old = agent.view["run_id"]
    agent.open_run(restart=True)                              # a new plan ends the old one
    r = agent.client.post(f"/api/teaching/runs/{old}/actions",
                          json={"request_id": str(uuid.uuid4()), "revision": 0, "action": "pause"})
    assert r.status_code == 409


# ── reading ───────────────────────────────────────────────────────────────────

def test_reading_takes_no_number_and_decides_nothing(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    code, _ = move(tutor, "submit", pick(tutor, "curr"))      # the teacher is choosing (202)
    assert code == 202 and tutor.view["pending"]
    run = tutor.view["run_id"]
    before, calls = _counts(tutor.db), len(tutor.fake.calls)
    for _ in range(3):
        assert tutor.client.get(f"/api/teaching/runs/{run}").json() == tutor.view
        tutor.client.get("/api/teaching/status")
        tutor.client.get("/api/teaching/me/progress")
    assert _counts(tutor.db) == before and len(tutor.fake.calls) == calls


def test_resuming_shows_the_same_board_in_the_same_order_with_the_picks_made(agent, monkeypatch):
    _script(monkeypatch, "op:insertAtTail:fill_blank", "lab:unlink")
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False))           # a wrong pick, kept on the step
    seen = agent.view
    assert seen["task"]["earlier"]
    run = seen["run_id"]
    again = agent.client.get(f"/api/teaching/runs/{run}").json()
    assert again == seen
    resumed = agent.open_run()                                # another tab, the next day
    assert resumed["task"] == seen["task"] and resumed["run_id"] == run
    other_device = TestClient(app)
    assert other_device.get(f"/api/teaching/runs/{run}").json()["task"] == seen["task"]


# ── receipts ──────────────────────────────────────────────────────────────────

def test_a_confirmation_twice_is_one_fact_and_cannot_be_taken_back(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    agent.open_run()
    agent.act("start")
    iid, run = agent.view["task"]["instance_id"], agent.view["run_id"]
    rid = str(uuid.uuid4())
    first = agent.post(f"/api/teaching/runs/{run}/shown", {"request_id": rid, "shown_id": iid})
    again = agent.post(f"/api/teaching/runs/{run}/shown", {"request_id": rid, "shown_id": iid})
    assert {k: v for k, v in again.items() if k not in ("replayed", "current_revision")} == first
    agent.shown(iid)                                          # another request id, the same item
    shown = agent.db.execute(select(func.count()).select_from(TeachingEvent)
                             .where(TeachingEvent.kind == "item_shown", TeachingEvent.instance_id == iid)).scalar()
    assert shown == 1
    agent.post(f"/api/teaching/runs/{run}/shown",
               {"request_id": str(uuid.uuid4()), "shown_id": iid, "shown": False}, expect=422)


# ── what a view may hold ─────────────────────────────────────────────────────

def test_a_view_holds_only_the_students_fields(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank", "op:insertAtHead:find_bug")
    views = [agent.open_run()]

    def go(action, ans=None):
        views.append(agent.act(action, ans))

    go("start")
    go("submit", answer(agent, right=False))
    go("submit", answer(agent, right=False))
    if "accept" in agent.view["actions"]:
        go("accept")
    for _ in range(40):                                       # walk the rest of the plan
        v = agent.view
        if v["screen"] == "task":
            go("submit", answer(agent))
        elif "continue" in v["actions"]:
            go("continue")
        elif "next" in v["actions"]:
            go("next")
        else:
            break
    views.append(agent.client.get("/api/teaching/status").json())
    for v in views[:-1]:
        assert set(v) <= VIEW_KEYS, set(v) - VIEW_KEYS
    for v in views:
        keys = set(_keys(v))
        assert not keys & PRIVATE_KEYS, keys & PRIVATE_KEYS
        assert not keys & TEACHER_ONLY, keys & TEACHER_ONLY
        assert "assigned_policy" not in keys and "policy" not in keys and "arm" not in keys
    assert agent.view["screen"] in ("summary", "ended") or agent.view["summary"]


# ── the revision example (doc 8.1) and S10 ───────────────────────────────────────

def test_a_move_while_the_teacher_chooses_wins_and_the_late_answer_is_dropped(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    r = tutor.view["revision"]
    code, body = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 202 and body["revision"] == r + 1 and body["result"]["outcome"] == "wrong"
    d = last(tutor)
    move(tutor, "help")                                       # the student's own move while waiting
    assert tutor.view["revision"] == r + 2 and tutor.view["screen"] == "help"
    calls = len(tutor.fake.calls)
    assert decisions.resolve(d.id) is None                    # the late answer: nothing runs
    tutor.db.refresh(d)
    assert d.status == "stale" and len(tutor.fake.calls) == calls
    assert tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()["revision"] == r + 2


def test_with_no_other_move_the_teachers_choice_lands_one_revision_on(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    r = tutor.view["revision"]
    code, _ = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 202
    d = last(tutor)
    monkeypatch.setattr(decisions, "open_session", lambda: NoClose(tutor.db))
    assert decisions.resolve(d.id) == "executed"
    v = tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()
    assert v["revision"] == r + 2 and "pending" not in v and v["offer"]


def test_a_second_wrong_answer_while_waiting_shows_only_the_newest_decision(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    move(tutor, "submit", pick(tutor, "curr"))
    first = last(tutor)
    code, _ = move(tutor, "submit", pick(tutor, "head"))      # wrong again before the teacher answered
    assert code == 202
    second = last(tutor)
    assert second.id != first.id
    tutor.db.refresh(first)
    assert first.status == "stale"
    assert decisions.resolve(first.id) is None                # the old push never shows
    assert decisions.resolve(second.id) == "executed"
    v = tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()
    assert "pending" not in v and [e["choice"] for e in v["task"]["earlier"]][-1:] == ["head"]
    statuses = sorted(tutor.db.execute(select(TeachingDecision.status)
                                       .where(TeachingDecision.kind == "in_item")).scalars())
    assert statuses == ["executed", "stale"]


# ── both apps ─────────────────────────────────────────────────────────────────

def test_both_apps_mount_the_routes():
    for application in (app, root_main.app):
        paths = {getattr(r, "path", None) for r in application.routes}
        assert {"/api/teaching/status", "/api/teaching/runs", "/api/teaching/runs/{run_id}/actions",
                "/api/teaching/me/progress", "/api/teaching/admin/preview"} <= paths

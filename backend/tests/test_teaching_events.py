"""Tutor Agent TA1: who saw which item and what they did, recorded exactly once.

The /api/teaching routes end to end on SQLite: a request resent ten times is one
set of facts; two moves on one revision, one lands; an old page is 409; a body
that claims a result, a forged option or another student's instance writes
nothing; no response ever carries an answer; the record alone retells the board,
the first choice and the order of help; a prepared item is not exposure; the
course tables are never touched and the old routes refuse an agent item.
(Concurrency on real row locks: teaching_pg_check.py against Postgres.)
"""
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user
from app.main import app
from app.models import Base, GameSession, Mistake, QuestionAttempt, User
from app.models.teaching import (LearnerProfile, TeachingEvent, TeachingInstance, TeachingRequest,
                                 TeachingRun)
from app.services.adaptive_lessons import ORDER_IDS, TASKS, VALID_ORDERS
from app.services.teaching import events as ev
from app.services.teaching import grading, sandbox, legacy
from app.services.teaching import orchestrator as orch

PRIVATE_KEYS = {"answer", "answer_text", "correct", "bug_line", "bug_explanation", "fix", "fix_text", "buggy_text",
                "validOrders", "valid_orders", "correctOrder", "tags", "labels", "ids", "role", "index",
                "misconception", "misconception_candidates", "target_misconception", "explanation",
                "step_hints", "consider", "question", "variant", "private_grading", "lab_choice", "user_id"}


def _keys(obj):
    """Every key in a response, except the target names that key `attempts`
    (line / fix / order / line3 / pick name a step, not its answer)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            if k != "attempts":
                yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


@pytest.fixture()
def agent(db, monkeypatch):
    alice = User(email="alice@example.com", username="alice", password_hash="x", xp=50)
    bob = User(email="bob@example.com", username="bob", password_hash="x", xp=0)
    db.add_all([alice, bob])
    db.commit()
    db.autoflush = False                       # as the app's SessionLocal: a row added is not found by a query
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    monkeypatch.setattr(settings, "study_enabled", False)
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    current = {"user": alice}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    client = TestClient(app)
    s = SimpleNamespace(db=db, alice=alice, bob=bob, current=current, client=client, view={})

    def post(path, body, expect=200):
        r = client.post(path, json=body)
        assert r.status_code == expect, r.text
        return r.json()

    def open_run(restart=False, expect=200, request_id=None):
        out = post("/api/teaching/runs", {"request_id": request_id or str(uuid.uuid4()), "restart": restart}, expect)
        if expect == 200:
            s.view = out
        return out

    def act(action, answer=None, expect=200, revision=None, instance_id="current", request_id=None, **extra):
        v = s.view
        body = {"request_id": request_id or str(uuid.uuid4()),
                "revision": v["revision"] if revision is None else revision, "action": action}
        if instance_id == "current":
            instance_id = (v.get("task") or {}).get("instance_id")
        if instance_id:
            body["instance_id"] = instance_id
        if answer is not None:
            body["answer"] = answer
        body.update(extra)
        out = post(f"/api/teaching/runs/{v['run_id']}/actions", body, expect)
        if expect == 200:
            s.view = out
        return out

    def shown(shown_id, expect=200):
        return post(f"/api/teaching/runs/{s.view['run_id']}/shown",
                    {"request_id": str(uuid.uuid4()), "shown_id": shown_id}, expect)

    s.post, s.open_run, s.act, s.shown = post, open_run, act, shown
    yield s
    app.dependency_overrides.clear()


def _script(monkeypatch, *keys):
    monkeypatch.setattr(orch, "SCRIPT", tuple(keys))


def _n_events(db, user_id=None, judgements=False):
    """Facts the moves wrote (with `judgements`, also the assessment's recorded judgements,
    which follow from those facts: a move that changes a judgement adds one)."""
    q = select(func.count()).select_from(TeachingEvent)
    if not judgements:
        q = q.where(TeachingEvent.kind != "assessment_recorded")
    if user_id:
        q = q.where(TeachingEvent.user_id == user_id)
    return db.execute(q).scalar()


def _state(s):
    return s.db.get(TeachingRun, s.view["run_id"]).state


def _inst(s, iid=None):
    return s.db.get(TeachingInstance, iid or s.view["task"]["instance_id"])


def _inv(inst):
    return {lab_id: oid for oid, lab_id in inst.private_grading["ids"].items()}


def answer(s, right=True, lab_pick=None):
    """A right (or a real wrong) answer for whatever is open on screen, read from
    the server's private grading the way a test may and a client never can."""
    inst = _inst(s)
    priv, pub = inst.private_grading, inst.public_payload
    target = grading.open_target(priv, _state(s)["progress"])
    if priv["source"] == "lab":
        t = TASKS[priv["task"]]
        if pub["pick"] == "link":
            src, _, dst = t.answer.partition(">")
            if not right:
                src = next(c["id"] for c in pub["choices"] if c["id"] not in (src, "null"))
            return {"kind": "link", "source": src, "target": dst}
        if pub["pick"] == "order":
            by_index = {i: lab_id for lab_id, i in ORDER_IDS.items()}
            ids = [by_index[i] for i in sorted(VALID_ORDERS)[0]]
            if not right:
                ids[-1] = "decoy"
            return {"kind": "order", "blocks": [_inv(inst)[i] for i in ids]}
        lab_id = lab_pick or (t.answer if right else next(c["id"] for c in t.choices()
                                                          if c["id"] not in (t.answer, "unsure")))
        return {"kind": "choice", "option_id": _inv(inst)[lab_id] if "ids" in priv else lab_id}
    if priv["source"] == "ck":
        return sandbox.answer_for(inst, None, right=right)
    if priv["qtype"] == "fill_blank":
        slot = priv["slots"][target]
        oid = slot["answer"] if right else next(o for o in slot["labels"] if o != slot["answer"])
        return {"kind": "blank", "slot_id": target, "option_id": oid}
    if priv["qtype"] == "find_bug":
        if target == "line":
            n = len(pub["pseudocode"])
            return {"kind": "line", "line": priv["bug_line"] if right else (priv["bug_line"] + 1) % n}
        oid = priv["fix"] if right else next(o for o in priv["labels"] if o != priv["fix"])
        return {"kind": "fix", "option_id": oid}
    blocks = priv["blocks"]
    by_index = {v["index"]: b for b, v in blocks.items() if v["role"] == "step"}
    order = [by_index[i] for i in priv["valid_orders"][0]]
    if not right:
        order[-1] = next(b for b, v in blocks.items() if v["role"] == "distractor")
    return {"kind": "order", "blocks": order}


def solve(s):
    """Answer every open target of the item on screen correctly."""
    while s.view["screen"] == "task":
        s.act("submit", answer(s))


# ── open, closed, identity ─────────────────────────────────────────────────────

def test_closed_when_off_and_never_during_a_study_or_the_lab_pilot(agent, monkeypatch):
    """Shadow mode is open (TA5): the rule teaches, the agent's proposals are only logged."""
    for flag, value in (("tutor_agent_mode", "off"), ("study_enabled", True), ("adaptive_lab_pilot", True)):
        monkeypatch.setattr(settings, "tutor_agent_mode", "on")
        monkeypatch.setattr(settings, "study_enabled", False)
        monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
        monkeypatch.setattr(settings, flag, value)
        assert agent.client.get("/api/teaching/status").json() == {"open": False, "active_run": None}
        agent.open_run(expect=403)
        assert agent.client.get("/api/teaching/runs/tr_x").status_code == 403
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    assert agent.client.get("/api/teaching/status").json() == {"open": True, "active_run": None}
    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    assert agent.client.get("/api/teaching/status").json() == {"open": True, "active_run": None}
    assert _n_events(agent.db) == 0


def test_an_unknown_mode_refuses_to_start():
    from app.config import Settings
    with pytest.raises(Exception):
        Settings(tutor_agent_mode="maybe")
    with pytest.raises(Exception):
        Settings(tutor_agent_policy="gpt")


def test_another_students_run_is_404_and_their_instance_is_refused(agent):
    agent.open_run()
    agent.act("start")
    alice_view, alice_events = agent.view, _n_events(agent.db)
    agent.current["user"] = agent.bob
    assert agent.client.get(f"/api/teaching/runs/{alice_view['run_id']}").status_code == 404
    body = {"request_id": str(uuid.uuid4()), "revision": alice_view["revision"], "action": "submit",
            "instance_id": alice_view["task"]["instance_id"], "answer": {"kind": "choice", "option_id": "o1"}}
    assert agent.client.post(f"/api/teaching/runs/{alice_view['run_id']}/actions", json=body).status_code == 404
    assert agent.client.post(f"/api/teaching/runs/{alice_view['run_id']}/shown",
                             json={"request_id": str(uuid.uuid4()), "shown_id": alice_view["task"]["instance_id"]}
                             ).status_code == 404
    agent.open_run()                                   # bob's own run, then alice's instance in it
    agent.act("start")
    bob_events = _n_events(agent.db, agent.bob.id)
    agent.act("submit", {"kind": "choice", "option_id": "o1"}, instance_id=alice_view["task"]["instance_id"],
              expect=409)
    agent.shown(alice_view["task"]["instance_id"], expect=422)
    assert _n_events(agent.db, agent.bob.id) == bob_events
    assert _n_events(agent.db, agent.alice.id) == alice_events


# ── exactly once ───────────────────────────────────────────────────────────────

def test_a_request_sent_ten_times_is_one_set_of_facts(agent):
    agent.open_run()
    agent.act("start")
    before_view = agent.view
    rid = str(uuid.uuid4())
    body = {"request_id": rid, "revision": before_view["revision"], "action": "submit",
            "instance_id": before_view["task"]["instance_id"], "answer": answer(agent, right=False)}
    n0, r0 = _n_events(agent.db), agent.db.execute(select(func.count()).select_from(TeachingRequest)).scalar()
    outs = [agent.post(f"/api/teaching/runs/{before_view['run_id']}/actions", body)]
    all1 = _n_events(agent.db, judgements=True)
    outs += [agent.post(f"/api/teaching/runs/{before_view['run_id']}/actions", body) for _ in range(9)]
    first = outs[0]
    for o in outs[1:]:
        assert o.pop("replayed") is True and o.pop("current_revision") == first["revision"]
        assert o == first
    assert _n_events(agent.db) == n0 + 2                       # one answer_graded, the teacher's one offer
    assert _n_events(agent.db, judgements=True) == all1       # and no judgement twice
    assert agent.db.execute(select(func.count()).select_from(TeachingRequest)).scalar() == r0 + 1
    graded = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "answer_graded")).scalars().all()
    assert len(graded) == 1 and graded[0].payload["attempt_index"] == 1
    # the same request id with something else in it is refused, and records nothing
    body2 = dict(body, answer=answer(agent, right=True))
    agent.post(f"/api/teaching/runs/{before_view['run_id']}/actions", body2, expect=422)
    assert _n_events(agent.db) == n0 + 2


def test_two_moves_on_one_revision_only_one_lands_and_an_old_page_is_409(agent):
    agent.open_run()
    agent.act("start")
    v = agent.view
    n0 = _n_events(agent.db)
    agent.act("submit", answer(agent, right=False))
    agent.view = v                                            # the other tab still shows revision v
    agent.act("submit", answer(agent, right=True), expect=409)
    agent.act("pause", expect=409)
    assert _n_events(agent.db) == n0 + 2                       # the answer and the teacher's offer
    run = agent.db.get(TeachingRun, v["run_id"])
    assert run.revision == v["revision"] + 1


def test_a_body_that_claims_a_result_or_forges_an_option_writes_nothing(agent):
    agent.open_run()
    agent.act("start")
    n0, rev = _n_events(agent.db), agent.view["revision"]
    good = answer(agent)
    for extra in ({"passed": True}, {"correct": True}, {"user_id": agent.bob.id}, {"misconception_id": "x"},
                  {"helped": False}, {"mastery": 1}):
        agent.act("submit", good, expect=422, **extra)
    agent.act("submit", dict(good, correct=True), expect=422)            # inside the answer too
    agent.act("submit", {"kind": "choice", "option_id": "curr.next"}, expect=422)   # the lab's id, not this instance's
    agent.act("submit", {"kind": "choice", "option_id": "o99"}, expect=422)
    agent.act("submit", {"kind": "blank", "slot_id": "line3", "option_id": "o1"}, expect=422)
    agent.act("submit", None, expect=422)
    agent.act("next", expect=422)                                       # not on this screen
    agent.act("decline", expect=422)                                    # nothing was offered
    agent.act("submit", good, instance_id="ti_" + "0" * 24, expect=409)
    assert _n_events(agent.db) == n0
    assert agent.db.get(TeachingRun, agent.view["run_id"]).revision == rev


# ── a whole plan: answers, help, exposure ──────────────────────────────────────

def test_a_plan_end_to_end_never_shows_an_answer(agent):
    agent.open_run()
    assert agent.view["screen"] == "welcome" and agent.view["actions"] == ["start"]
    responses = [agent.view, agent.act("start")]
    while agent.view["screen"] != "summary":
        if agent.view["screen"] == "task":
            iid = agent.view["task"]["instance_id"]
            assert agent.shown(iid)["confirmed"] is True and agent.shown(iid)["confirmed"] is False
            if agent.view["task"]["purpose"] == "practice":
                responses.append(agent.act("submit", answer(agent, right=False)))
            solve(agent)
            responses.append(agent.view)
        responses.append(agent.act("next"))
    for r in responses:
        assert not set(_keys(r)) & PRIVATE_KEYS, set(_keys(r)) & PRIVATE_KEYS
    hows = {f["item_key"]: f["how"] for f in agent.view["summary"]}
    assert hows == {"lab:tail": "corrected", "op:insertAtTail:fill_blank": "corrected",
                    "op:insertAtHead:find_bug": "corrected", "op:insertAtTail:ordering": "corrected",
                    "lab:unlink": "independent"}
    agent.act("finish")
    assert agent.view["screen"] == "ended" and agent.view["status"] == "ended"
    assert agent.client.get("/api/teaching/status").json() == {"open": True, "active_run": None}
    seqs = [e.seq for e in agent.db.execute(select(TeachingEvent).where(TeachingEvent.user_id == agent.alice.id)
                                            .order_by(TeachingEvent.seq)).scalars()]
    assert seqs == list(range(1, len(seqs) + 1))
    assert agent.db.execute(select(LearnerProfile)).scalar_one().last_seq == len(seqs)


def test_the_record_retells_the_board_the_first_choice_and_the_order_of_help(agent, monkeypatch):
    _script(monkeypatch, "lab:tail")
    agent.open_run()
    agent.act("start")
    iid = agent.view["task"]["instance_id"]
    assert "help" in agent.view["actions"] and "decline" not in agent.view["actions"]
    agent.act("submit", answer(agent, lab_pick="curr"))
    assert agent.view["result"] == {"target": "pick", "attempt": 1, "choice": "curr", "outcome": "wrong",
                                    "complete": False}
    # the tail scenario (lab section 7): the teacher offers to trace it, once, before showing anything
    assert agent.view["offer"] == {"help": "trace"} and {"accept", "decline"} <= set(agent.view["actions"])
    assert [b["action"] for b in agent.view["teacher_turn"]["buttons"]] == ["accept", "decline"]
    agent.act("decline")                                   # "I'll try myself"
    assert "offer" not in agent.view
    agent.act("submit", answer(agent, lab_pick="head"))
    assert "offer" not in agent.view                       # declined: no automatic offer again
    assert agent.view["task"]["earlier"] == [{"target": "pick", "choice": "curr"}, {"target": "pick", "choice": "head"}]
    agent.act("help")                                      # asking for help lifts the decline
    help_ = agent.view["help"]
    assert agent.view["screen"] == "help" and help_["kind"] == "demo" and help_["demo"]["key"] == "headMoveDemo"
    agent.shown(help_["help_id"])
    agent.act("continue")
    agent.act("submit", answer(agent))
    assert agent.view["screen"] == "result" and agent.view["result"]["outcome"] == "correct"

    story = ev.story(agent.db, iid)
    assert story["board"] == TASKS["tail"].board
    assert story["first_choice"] == {"target": "pick", "choice": "curr", "outcome": "wrong"}
    assert [(a["choice"], a["outcome"], a["attempt"]) for a in story["answers"]] == [
        ("curr", "wrong", 1), ("head", "wrong", 2), ("curr.next", "correct", 3)]
    assert story["answers"][-1]["help_before"] == [help_["help_id"]]
    assert all(not a["help_before"] for a in story["answers"][:2])
    assert [(h.get("declined", False), h.get("kind"), h.get("shown")) for h in story["help"]] == [
        (True, "trace", None), (False, "demo", True)]
    assert story["order"] == ["candidate_prepared", "item_issued", "answer_graded", "action_executed",
                              "help_declined", "answer_graded", "help_requested", "help_delivered", "help_shown",
                              "navigated", "answer_graded", "item_closed"]
    closed = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "item_closed")).scalar_one()
    assert closed.payload["how"] == "assisted"
    graded = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "answer_graded")
                              .order_by(TeachingEvent.seq)).scalars().all()
    assert graded[0].payload["misconception_candidates"] == ["move-pointer-not-link"]
    assert graded[1].payload["misconception_candidates"] == []


def test_two_wrong_answers_on_a_game_step_offer_the_step_hint(agent, monkeypatch):
    """Outside the tail scenario the rule is TA1's: a hint offered after two wrong
    answers on one step; accepting it is the same hint as asking for one."""
    _script(monkeypatch, "op:insertAtTail:fill_blank")
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False))
    assert "offer" not in agent.view and agent.view["message"] == orch.SAY["wrong"]
    agent.act("submit", answer(agent, right=False))
    assert agent.view["offer"] == {"help": "hint"} and agent.view["message"] == orch.SAY["wrong_offer"]
    agent.act("accept")
    assert agent.view["screen"] == "help" and agent.view["help"]["kind"] == "hint" and agent.view["help"]["text"]
    agent.act("continue")
    assert agent.view["screen"] == "task" and "offer" not in agent.view


def test_help_the_page_never_confirmed_is_unknown_not_absent(agent, monkeypatch):
    _script(monkeypatch, "op:insertAtTail:fill_blank")
    agent.open_run()
    agent.act("start")
    agent.act("help")
    assert agent.view["help"]["kind"] == "hint" and agent.view["help"]["text"]
    agent.act("continue")
    agent.act("submit", answer(agent))
    g = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "answer_graded")).scalars().all()[-1]
    assert [h["shown"] for h in g.payload["assistance_before"]] == ["unknown"]
    solve(agent)
    assert agent.view["screen"] == "result"
    closed = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "item_closed")).scalar_one()
    assert closed.payload["how"] == "assisted"


def test_find_bug_line_and_fix_are_separate_results(agent, monkeypatch):
    _script(monkeypatch, "op:insertAtHead:find_bug")
    agent.open_run()
    agent.act("start")
    assert agent.view["task"]["phase"] == "line" and "fix_options" not in agent.view["task"]
    agent.act("submit", answer(agent, right=False))
    assert agent.view["result"]["outcome"] == "wrong" and agent.view["task"]["phase"] == "line"
    agent.act("submit", answer(agent))
    assert agent.view["result"]["target"] == "line" and agent.view["result"]["outcome"] == "correct"
    assert agent.view["task"]["phase"] == "fix" and agent.view["task"]["fix_options"]
    agent.act("submit", answer(agent, right=False))
    agent.act("submit", answer(agent))
    assert agent.view["screen"] == "result" and agent.view["task"]["phase"] == "done"
    graded = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "answer_graded")
                              .order_by(TeachingEvent.seq)).scalars().all()
    assert [(e.payload["target"], e.payload["outcome"]) for e in graded] == [
        ("line", "wrong"), ("line", "correct"), ("fix", "wrong"), ("fix", "correct")]
    assert graded[2].payload["misconception_candidates"] is not None


def test_a_transfer_is_one_try_without_help(agent, monkeypatch):
    _script(monkeypatch, "lab:unlink")
    agent.open_run()
    agent.act("start")
    assert agent.view["task"]["purpose"] == "transfer" and "help" not in agent.view["actions"]
    agent.act("help", expect=422)
    agent.act("submit", answer(agent, right=False))
    assert agent.view["screen"] == "result" and agent.view["result"]["outcome"] == "wrong"
    assert agent.view["message"].startswith("Not this time")
    agent.act("next")
    assert agent.view["screen"] == "summary" and agent.view["summary"][0]["how"] == "missed"


def test_pause_resume_and_a_prepared_item_is_not_exposure(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "lab:unlink")
    agent.open_run()
    agent.act("start")
    solve(agent)
    assert agent.view["screen"] == "result"
    prepared = agent.db.execute(select(TeachingInstance).where(TeachingInstance.status == "prepared")).scalar_one()
    assert prepared.item_key == "lab:unlink" and prepared.issued_at is None
    agent.act("pause")
    assert agent.view["screen"] == "paused" and agent.view["actions"] == ["resume"] and "task" not in agent.view
    agent.act("resume")
    assert agent.view["screen"] == "result"
    first_run = agent.view["run_id"]
    agent.open_run(restart=True)                          # start over: a new plan
    assert agent.view["run_id"] != first_run and agent.view["screen"] == "welcome"
    old = agent.db.get(TeachingRun, first_run)
    assert old.status == "ended" and old.active_slot is None
    assert agent.db.get(TeachingInstance, prepared.id).status == "discarded"
    agent.act("start")
    issued = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "item_issued")
                              .order_by(TeachingEvent.seq)).scalars().all()
    assert issued[-1].payload["prior_exposures"] == {"pick": 1}         # tail was seen in the first plan
    solve(agent)
    agent.act("next")                                                   # unlink: never issued before
    issued = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "item_issued")
                              .order_by(TeachingEvent.seq)).scalars().all()
    assert issued[-1].payload["item_key"] == "lab:unlink" and issued[-1].payload["prior_exposures"] == {"pick": 0}
    hows = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "item_closed")
                            .order_by(TeachingEvent.seq)).scalars().all()
    assert [e.payload["how"] for e in hows] == ["independent", "corrected"]   # seen before: never independent again


def test_resuming_returns_the_same_plan_and_reading_decides_nothing(agent):
    agent.open_run()
    agent.act("start")
    v = agent.view
    n0 = _n_events(agent.db)
    again = agent.open_run()
    assert again["run_id"] == v["run_id"] and again["revision"] == v["revision"]
    a = agent.client.get(f"/api/teaching/runs/{v['run_id']}").json()
    b = agent.client.get(f"/api/teaching/runs/{v['run_id']}").json()
    assert a == b and a["task"] == v["task"]                              # same board, same option order
    assert _n_events(agent.db) == n0


def test_skip_moves_on_and_counts_nothing_as_wrong(agent, monkeypatch):
    _script(monkeypatch, "op:insertAtTail:ordering", "lab:tail")
    agent.open_run()
    agent.act("start")
    agent.act("skip")
    assert agent.view["task"]["item_key"] == "lab:tail" and agent.view["message"].startswith("Skipped")
    kinds = [e.kind for e in agent.db.execute(select(TeachingEvent).order_by(TeachingEvent.seq)).scalars()]
    assert "answer_graded" not in kinds and "skipped" in kinds


# ── the course is never touched ────────────────────────────────────────────────

def _course_rows(db):
    out = {}
    for table in Base.metadata.sorted_tables:
        if table.name.startswith("teaching_") or table.name in ("learner_profiles", "learning_evidence",
                                                                 "learning_episodes", "mastery_assessments"):
            continue
        out[table.name] = sorted(map(repr, db.execute(select(table)).all()))
    return out


def test_a_plan_writes_no_course_data_and_the_old_routes_refuse_its_items(agent):
    before = _course_rows(agent.db)
    agent.open_run()
    agent.act("start")
    iid = agent.view["task"]["instance_id"]
    agent.act("submit", answer(agent, right=False))
    solve(agent)
    assert _course_rows(agent.db) == before
    gs = GameSession(user_id=agent.alice.id, module_id="singly", mode="stress-free")
    agent.db.add(gs)
    agent.db.commit()
    record = {"session_id": gs.id, "operation": "insertAtTail", "question_id": iid, "question_number": 1,
              "passed": True, "error_count": 0, "time_ms": 1000}
    agent.post("/api/gm/session/record", record, expect=422)
    agent.post("/api/gm/session/next", record, expect=422)
    agent.post("/api/progress/mistakes", {"question_id": iid, "source": "agentic", "title": "t", "your_answer": [],
                                          "correct_answer": [], "explanation": ""}, expect=422)
    agent.post(f"/api/progress/sessions/{gs.id}/attempts", {"question_id": iid, "difficulty": 1, "time_spent_ms": 1,
                                                            "error_count": 0, "xp_gained": 10, "passed": True},
               expect=422)
    assert agent.db.execute(select(func.count()).select_from(QuestionAttempt)).scalar() == 0
    assert agent.db.execute(select(func.count()).select_from(Mistake)).scalar() == 0
    assert agent.db.get(User, agent.alice.id).xp == 50


def test_the_course_reads_as_legacy_context_one_fact_per_question(db):
    from mastery_helpers import Student
    stu = Student(db)
    user = db.get(User, stu.uid)
    for errors in (1, 0):
        stu.answer("insertAtHead", errors)
    qids = [a.question_id for a in db.execute(select(QuestionAttempt)).scalars()]
    pick = ["line 2: head = newNode;"]
    for _ in range(2):                                     # one pick reported twice counts once
        db.add(Mistake(user_id=user.id, question_id=qids[0], source="agentic", title="t", your_answer=pick,
                       correct_answer=[], explanation=""))
    db.add(Mistake(user_id=user.id, question_id="abandoned-q", source="agentic", title="t",
                   your_answer=["line 1: curr = NULL;"], correct_answer=[], explanation=""))
    db.commit()
    facts = legacy.course_facts(db, user.id)
    by_q = {f["question_id"]: f for f in facts}
    assert set(by_q) == set(qids) | {"abandoned-q"}
    assert [p["answer"] for p in by_q[qids[0]]["picks"]] == [pick]
    assert by_q["abandoned-q"]["source_table"] == "mistakes" and by_q["abandoned-q"]["board_reported"] is None
    assert all(f["help_seen"] == "unknown" and f["kind"] == "legacy_context" for f in facts)

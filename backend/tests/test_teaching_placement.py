"""TA6.5 phase D: the first lesson's warm-up (placement.py; spec section 8 "First visit").

A student's first lesson opens with two to four of the starting-point lab's diagram
questions (D1-D4 and their re-checks), chosen by the lab's own routing, the same in
every group, with no model call. Each answer is a prediction: no marks on screen, "Not
sure" recorded as an answer, never a sample, never one of the lesson's 20 questions,
never the game's record. "See an example first" is help before every answer after it;
"Skip the warm-up" ends it, before it began or on any of its questions; a lesson left
in the middle of it picks it up again. It happens once.
"""
import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import QuestionAttempt, User
from app.models.teaching import LearningEvidence, TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from app.services import adaptive_controller as lab
from app.services import game_master as gm
from app.services.teaching import baseline, decisions, placement, teacher

from test_teaching_events import _inst, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson, solve
from test_teaching_planner import tutor  # noqa: F401  (a fixture: the fake model)


@pytest.fixture(autouse=True)
def _warm_up_on(monkeypatch):
    """The documented default (conftest turns it off for the other lesson tests)."""
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")


def facts(s, kind, user=None):
    user = user or s.current["user"]
    return list(s.db.execute(select(TeachingEvent).where(TeachingEvent.user_id == user.id, TeachingEvent.kind == kind)
                             .order_by(TeachingEvent.seq)).scalars())


def key(s):
    return (s.view.get("task") or {}).get("item_key")


def warm(s, picks=None):
    """Answer the warm-up's questions while one is on screen: `picks` = task -> right /
    wrong / unsure (right when not named). Returns the tasks asked, in order."""
    picks, seen = picks or {}, []
    while s.view["screen"] == "task" and s.view["task"].get("purpose") == "diagnose":
        task = s.view["task"]["key"]
        seen.append(task)
        how = picks.get(task, "right")
        s.act("submit", answer(s, right=how == "right", lab_pick="unsure" if how == "unsure" else None))
    return seen


def snap(s):
    """What the student sees at one step (ids left out: they differ between students)."""
    v = s.view
    t = v.get("teacher_turn") or {}
    return {"screen": v["screen"], "item": key(s), "actions": v["actions"], "placement": v.get("placement"),
            "result": v.get("result"), "mira": (t.get("intent"), t.get("title"), t.get("text"),
                                                [b["action"] for b in t.get("buttons") or []]),
            "progress": v["progress"]}


def journey(s, picks=None):
    lesson(s)
    steps = [snap(s)]
    s.act("start")
    steps.append(snap(s))
    while s.view["screen"] == "task" and s.view["task"].get("purpose") == "diagnose":
        how = (picks or {}).get(s.view["task"]["key"], "right")
        s.act("submit", answer(s, right=how == "right", lab_pick="unsure" if how == "unsure" else None))
        steps.append(snap(s))
    return steps


# ── what the student sees ──────────────────────────────────────────────────────

def test_a_first_lesson_opens_with_the_warm_up_then_its_first_question(agent):
    lesson(agent)
    v = agent.view
    assert v["screen"] == "welcome" and v["placement"] == {"status": "running", "asked": 0, "most": 4, "labels": {
        "help": "See an example first", "skip": "Skip the warm-up", "start": "Start the warm-up"}}
    assert v["actions"] == ["help", "skip", "start"]
    t = v["teacher_turn"]
    assert t["text"].endswith(placement.WARM_UP) and t["title"].startswith("Unit 1 · ") and t["buttons"] == []
    agent.act("start")
    v = agent.view
    assert key(agent) == "lab:D1" and v["task"]["purpose"] == "diagnose" and v["task"]["kind"] == "lab"
    assert v["actions"] == ["pause", "skip", "submit"]          # no hint: a warm-up question is a prediction
    assert v["placement"]["labels"] == {"skip": "Skip the warm-up", "submit": "Save my answer"}
    assert v["teacher_turn"]["text"] == placement.INTRO.format(n=1)
    assert "why" not in v and "banner" not in v
    assert warm(agent) == ["D1", "D2", "D3", "D4"]              # all right: the lab's longest way
    v = agent.view
    assert v["screen"] == "welcome" and v["actions"] == ["start"]
    assert v["placement"] == {"status": "finished", "asked": 4, "most": 4,
                              "labels": {"start": "Start the first question"}}
    assert v["teacher_turn"]["title"] == placement.DONE_TITLE["finished"]
    assert v["teacher_turn"]["text"] == f"{placement.DONE['finished']} {baseline.LESSON_HOW}"
    mmap = gm.get_mastery_map(agent.db, agent.alice.id, "singly")
    plan = gm.plan_next(agent.db, agent.alice.id, "singly", "insertAtHead", mmap)
    agent.act("start")                                           # Group A: the game's own first question
    want = gm._TYPE_BY_LEVEL[gm.played_level(mmap, plan.operation)]
    assert key(agent) == f"op:{plan.operation}:{want}" and agent.view["task"]["purpose"] == "practice"
    assert "placement" not in agent.view


def test_no_marks_on_screen_and_not_sure_is_an_answer_routed_as_the_lab_routes_it(agent):
    lesson(agent)
    agent.act("start")
    seen = []
    while agent.view["screen"] == "task":
        seen.append(agent.view["task"]["key"])
        how = {"D1": "unsure", "D1a": "wrong"}[seen[-1]]
        agent.act("submit", answer(agent, right=False, lab_pick="unsure" if how == "unsure" else None))
        assert "result" not in agent.view                       # never right or wrong
    assert seen == ["D1", "D1a"]                                 # D1 not right: its re-check, then enough
    probes = [e.payload for e in facts(agent, "probe_answered")]
    assert [(p["item_key"], p["outcome"], p["purpose"], p["placement"]) for p in probes] == [
        ("lab:D1", "unsure", "diagnose", placement.VERSION), ("lab:D1a", "wrong", "diagnose", placement.VERSION)]
    (ended,) = facts(agent, "placement_ended")
    assert ended.payload == {"how": "finished", "answers": {"D1": "unsure", "D1a": "wrong"}, "asked": 2,
                             "lab_route": lab.route({"D1": "unsure", "D1a": "wrong"}, True), "version": "place1",
                             "examples": []}
    assert ended.payload["lab_route"] == "read"


def test_every_branch_of_the_labs_routing_asks_two_to_four_and_ends(agent, monkeypatch):
    """The lab's routing, answered every way: the warm-up asks what next_entry asks."""
    users = []
    for d1 in ("right", "wrong", "unsure"):
        for d2 in ("right", "wrong"):
            for d3 in ("right", "unsure"):
                u = User(email=f"{d1}{d2}{d3}@example.com", username=f"{d1}{d2}{d3}", password_hash="x")
                agent.db.add(u)
                agent.db.commit()
                users.append((u, {"D1": d1, "D2": d2, "D3": d3}))
    for u, picks in users:
        agent.current["user"] = u
        agent.view = {}
        lesson(agent)
        agent.act("start")
        seen = warm(agent, picks)
        answers, want = {}, []
        while (task := lab.next_entry(answers)) is not None:
            want.append(task)
            how = picks.get(task, "right")
            answers[task] = "correct" if how == "right" else "unsure" if how == "unsure" else "wrong"
        assert seen == want and 2 <= len(seen) <= 4, (picks, seen)
        assert agent.view["screen"] == "welcome" and agent.view["placement"]["status"] == "finished"


# ── what it is not ─────────────────────────────────────────────────────────────

def test_warm_up_questions_are_never_lesson_questions_nor_samples(agent):
    lesson(agent)
    agent.act("start")
    warm(agent)
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    assert run.state["finished"] == [] and agent.view["progress"] == {"done": 0, "planned": 20}
    assert agent.db.execute(select(func.count()).select_from(QuestionAttempt)).scalar() == 0
    closed = [e.payload for e in facts(agent, "item_closed")]
    assert [c["how"] for c in closed] == ["recorded"] * 4
    rows = list(agent.db.execute(select(LearningEvidence).where(LearningEvidence.user_id == agent.alice.id)).scalars())
    assert rows and not any(r.counted for r in rows)
    assert {(r.kc_id, r.classification) for r in rows if r.is_primary} == {   # the TA's skills, never K1-K4
        ("KC02", "diagnostic"), ("KC03", "diagnostic"), ("KC05", "diagnostic"), ("KC07", "diagnostic")}
    assert {r.classification for r in rows if not r.is_primary} == {"context"}
    agent.act("start")
    solve(agent)
    assert agent.view["progress"]["done"] == 1
    assert agent.db.execute(select(func.count()).select_from(QuestionAttempt)).scalar() == 1


def test_each_warm_up_question_is_a_recorded_decision_of_code(agent):
    lesson(agent)
    agent.act("start")
    warm(agent, {"D1": "wrong"})
    rows = list(agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == agent.view["run_id"])
                                 .order_by(TeachingDecision.created_at)).scalars())
    assert [(r.executor, r.status, r.executed["rule"], r.executed["item_key"]) for r in rows] == [
        ("script", "executed", "placement.next", "lab:D1"), ("script", "executed", "placement.next", "lab:D1a")]
    assert rows[1].executed["basis"]["placement"]["answers"] == {"D1": "wrong"}
    assert "placement.next" in teacher.RULE_WORDS
    said = decisions.plain(rows[0])
    assert said["rule"] == "placement.next" and said["model_proposed"] is None


def test_switched_off_a_first_lesson_begins_at_its_first_question(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "off")
    lesson(agent)
    assert "placement" not in agent.view and agent.view["actions"] == ["start"]
    assert agent.view["teacher_turn"]["text"].endswith(baseline.LESSON_HOW)
    agent.act("start")
    assert key(agent).startswith("op:")
    assert facts(agent, "placement_ended") == [] and facts(agent, "probe_answered") == []


# ── skip, the example, coming back ─────────────────────────────────────────────

def test_skip_before_it_began_ends_it_once(agent):
    lesson(agent)
    agent.act("skip")
    v = agent.view
    assert v["screen"] == "welcome" and v["actions"] == ["start"] and v["placement"]["status"] == "skipped"
    assert v["teacher_turn"]["text"] == f"{placement.DONE['skipped']} {baseline.LESSON_HOW}"
    assert v["teacher_turn"]["title"] == placement.DONE_TITLE["skipped"]      # never "done" when it never began
    (ended,) = facts(agent, "placement_ended")
    assert (ended.payload["how"], ended.payload["answers"], ended.payload["lab_route"]) == ("skipped", {}, "basic")
    agent.act("start")
    assert key(agent).startswith("op:")
    lesson(agent, restart=True)                                  # another lesson: never again
    assert "placement" not in agent.view and agent.view["actions"] == ["start"]
    assert len(facts(agent, "placement_ended")) == 1


def test_skip_on_a_warm_up_question_stops_it_and_keeps_the_answers(agent):
    lesson(agent)
    agent.act("start")
    agent.act("submit", answer(agent))                           # D1, right
    d2 = agent.view["task"]["instance_id"]
    assert agent.view["task"]["key"] == "D2"
    agent.act("skip")
    v = agent.view
    assert v["screen"] == "welcome" and v["placement"]["status"] == "stopped" and v["placement"]["asked"] == 1
    assert v["teacher_turn"]["text"] == f"{placement.DONE['stopped']} {baseline.LESSON_HOW}"
    assert v["teacher_turn"]["title"] == placement.DONE_TITLE["stopped"]
    (ended,) = facts(agent, "placement_ended")
    assert (ended.payload["how"], ended.payload["answers"], ended.payload["lab_route"]) == (
        "stopped", {"D1": "correct"}, "basic")
    (skipped,) = facts(agent, "skipped")
    assert skipped.instance_id == d2 and skipped.payload["purpose"] == "diagnose"
    assert agent.db.get(TeachingInstance, d2).status == "closed"
    assert agent.db.get(TeachingRun, v["run_id"]).state["finished"] == []


def test_the_example_is_help_before_every_warm_up_answer(agent):
    lesson(agent)
    agent.act("help")
    v = agent.view
    assert v["screen"] == "help" and v["actions"] == ["continue", "pause"]
    assert v["help"]["kind"] == "demo" and v["help"]["back"] == "welcome"
    assert v["help"]["demo"]["title"] == "One arrow at a time" and v["help"]["demo"]["before"]
    assert v["teacher_turn"]["text"] == placement.EXAMPLE_LINE
    hid = v["help"]["help_id"]
    assert agent.shown(hid)["confirmed"] is True
    assert agent.shown(hid)["confirmed"] is False                # once
    agent.act("continue")
    assert agent.view["screen"] == "welcome" and agent.view["actions"] == ["help", "skip", "start"]
    agent.act("start")
    warm(agent, {"D1": "wrong"})
    probes = [e.payload for e in facts(agent, "probe_answered")]
    for p in probes:                                             # both answers came after the example
        assert [(h["help_id"], h["kind"], h["shown"]) for h in p["assistance_before"]] == [(hid, "demo", True)]
    (ended,) = facts(agent, "placement_ended")
    assert ended.payload["examples"] == [hid]
    (delivered,) = facts(agent, "help_delivered")
    assert delivered.instance_id is None and delivered.payload["ref"] == "lab:intro"


def test_a_move_on_the_first_screen_names_no_exercise(agent):
    lesson(agent)
    v = agent.view
    agent.post(f"/api/teaching/runs/{v['run_id']}/actions",
               {"request_id": str(uuid.uuid4()), "revision": v["revision"], "action": "skip", "instance_id": "ti_x"},
               expect=422)
    assert facts(agent, "placement_ended") == []


def test_a_lesson_left_in_the_warm_up_picks_it_up_again(agent):
    lesson(agent)
    agent.act("start")
    agent.act("submit", answer(agent))                           # D1
    d2 = agent.view["task"]["instance_id"]
    lesson(agent)                                                # the same card: the same question
    assert agent.view["task"]["instance_id"] == d2
    status = agent.client.get("/api/teaching/status").json()
    assert status["active_run"]["resume"]["text"] == "You were in the warm-up before your first question."
    lesson(agent, restart=True)                                  # a new lesson: where the warm-up was
    v = agent.view
    assert v["screen"] == "welcome" and v["placement"]["status"] == "running" and v["placement"]["asked"] == 1
    assert v["actions"] == ["help", "skip", "start"]
    agent.act("start")
    assert agent.view["task"]["key"] == "D2" and agent.view["task"]["instance_id"] != d2
    assert agent.view["teacher_turn"]["text"] == placement.INTRO.format(n=2)
    assert agent.db.get(TeachingInstance, d2).status == "closed"
    old = agent.db.execute(select(TeachingRun).where(TeachingRun.status == "ended")).scalar_one()
    assert old.state["finished"] == []


# ── the groups ─────────────────────────────────────────────────────────────────

def test_both_groups_and_shadow_get_the_same_warm_up_and_no_model_is_asked(tutor, monkeypatch):
    carol = User(email="carol@example.com", username="carol", password_hash="x")
    tutor.db.add(carol)
    tutor.db.commit()
    seen, calls = {}, {}
    for who, policy, mode in ((tutor.alice, "rule", "on"), (tutor.bob, "agent_memory", "on"),
                              (carol, "agent_memory", "shadow")):
        monkeypatch.setattr(settings, "tutor_agent_policy", policy)
        monkeypatch.setattr(settings, "tutor_agent_mode", mode)
        tutor.current["user"] = who
        tutor.view = {}
        before = len(tutor.fake.calls)
        steps = []
        lesson(tutor)
        steps.append(snap(tutor))
        tutor.act("start")
        steps.append(snap(tutor))
        while tutor.view["screen"] == "task":
            assert len(tutor.fake.calls) == before                # nothing asked during the warm-up
            how = {"D1": "right", "D2": "wrong", "D3": "unsure"}.get(tutor.view["task"]["key"], "right")
            tutor.act("submit", answer(tutor, right=how == "right", lab_pick="unsure" if how == "unsure" else None))
            steps.append(snap(tutor))
        seen[who.username] = steps
        calls[who.username] = tutor.fake.calls[before:]
    assert seen["alice"] == seen["bob"] == seen["carol"]
    assert [s["item"] for s in seen["alice"][1:-1]] == ["lab:D1", "lab:D2", "lab:D3", "lab:D2a"]
    assert calls["alice"] == [] and calls["carol"] == []
    # Group B's planner is asked for the first question once the warm-up ended, with it on record
    (first,) = calls["bob"]
    assert first["input"]["kind"] == "between" and first["input"]["trigger"] == "start"
    row = tutor.db.execute(select(TeachingDecision).where(TeachingDecision.user_id == tutor.bob.id,
                                                          TeachingDecision.executor != "script")).scalar_one()
    (ended,) = facts(tutor, "placement_ended", tutor.bob)
    assert row.as_of_seq >= ended.seq

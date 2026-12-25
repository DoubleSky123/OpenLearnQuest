"""TA6.5 phase D: the first lesson's warm-up (placement.py; spec section 8 "First visit").

A student's first lesson opens with two to four of the starting-point lab's diagram
questions (D1-D4 and their re-checks), chosen by the lab's own routing, the same in
every group, with no model call. Each answer is a prediction: no marks on screen, "Not
sure" recorded as an answer, never a sample, never one of the lesson's 20 questions,
never the game's record. "See an example first" is help before every answer after it;
"Skip the warm-up" ends it, before it began or on any of its questions; a lesson left
in the middle of it picks it up again. It happens once. Only the warm-up's own answers
(tagged with its version) are ever picked up: the same tasks answered in a practice plan
before the first lesson, or between two visits, are not.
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

from test_teaching_events import _inst, _script, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson, solve
from test_teaching_planner import BASE, default_answer, tutor  # noqa: F401  (tutor is a fixture: the fake model)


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


def submit(s, how="right"):
    s.act("submit", answer(s, right=how == "right", lab_pick="unsure" if how == "unsure" else None))


def practise(s, monkeypatch, picks):
    """Ordinary diagnostic practice: the warm-up's own tasks served by a practice plan, outside
    any warm-up (`picks` = task -> right / wrong / unsure). Leaves an open lesson, if any."""
    _script(monkeypatch, *(f"lab:{t}" for t in picks))
    s.open_run(restart=bool(s.view))
    s.act("start")
    for task, how in picks.items():
        assert (key(s), s.view["task"]["purpose"]) == (f"lab:{task}", "diagnose")
        submit(s, how)
        s.act("next")


def probes(s, tagged):
    """The answers to diagnostic tasks: the warm-up's own (tagged), or the others."""
    return [e.payload for e in facts(s, "probe_answered") if ("placement" in e.payload) is tagged]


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
                             "lab_route": lab.route({"D1": "unsure", "D1a": "wrong"}, True),
                             "version": placement.VERSION,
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


# ── only the warm-up's own answers count as its answers ────────────────────────

@pytest.mark.parametrize("practised", [
    {"D1": "right"}, {"D1": "wrong"}, {"D1": "unsure"},
    {"D1": "right", "D2": "wrong"}, {"D1": "right", "D2": "right", "D3": "right", "D4": "right"},
])
def test_diagnostic_practice_before_the_first_lesson_is_not_a_warm_up_answer(agent, monkeypatch, practised):
    """The leak (found by Codex, 2026-12-24): any earlier `diagnose` answer on D1-D4 was restored
    as the warm-up's. D1 right skipped to D2, D1 wrong opened on its re-check D1a, and D1-D4
    right ended the warm-up without asking anything, all on answers the warm-up never got."""
    practise(agent, monkeypatch, practised)
    assert len(probes(agent, tagged=False)) == len(practised) and probes(agent, tagged=True) == []
    lesson(agent)
    assert agent.view["placement"]["status"] == "running" and agent.view["placement"]["asked"] == 0
    agent.act("start")
    assert key(agent) == "lab:D1" and agent.view["teacher_turn"]["text"] == placement.INTRO.format(n=1)
    own = "wrong" if practised["D1"] == "right" else "right"      # the other way round: its own answer routes it
    asked = warm(agent, {"D1": own})
    assert asked == (["D1", "D1a"] if own == "wrong" else ["D1", "D2", "D3", "D4"])
    mine = probes(agent, tagged=True)
    assert [p["item_key"] for p in mine] == [f"lab:{t}" for t in asked]
    assert {p["placement"] for p in mine} == {placement.VERSION}
    assert mine[0]["prior_exposures"] == 1                        # asked again, and the record says it was seen
    (ended,) = facts(agent, "placement_ended")
    want = {t: "correct" for t in asked} | {"D1": "wrong" if own == "wrong" else "correct"}
    assert ended.payload["answers"] == want and ended.payload["asked"] == len(asked)
    assert ended.payload["lab_route"] == lab.route(want, True)


@pytest.mark.parametrize("own, then", [("right", "D2"), ("wrong", "D1a"), ("unsure", "D1a")])
def test_an_interrupted_warm_up_picks_up_its_own_answers_only(agent, monkeypatch, own, then):
    """Practice before it and between the two visits: the warm-up goes on from the one answer it
    got itself, whatever that was, and ends on its own answers."""
    practise(agent, monkeypatch, {"D1": "wrong" if own == "right" else "right", "D2": "wrong"})
    lesson(agent)
    agent.act("start")
    submit(agent, own)                                            # D1, then the student leaves
    assert key(agent) == f"lab:{then}"
    practise(agent, monkeypatch, {"D2": "wrong", "D3": "wrong", "D4": "wrong"})
    lesson(agent)
    v = agent.view
    assert v["placement"]["status"] == "running" and v["placement"]["asked"] == 1
    agent.act("start")
    assert key(agent) == f"lab:{then}" and agent.view["teacher_turn"]["text"] == placement.INTRO.format(n=2)
    asked = ["D1", *warm(agent)]
    assert asked == (["D1", "D2", "D3", "D4"] if own == "right" else ["D1", "D1a"])
    (ended,) = facts(agent, "placement_ended")
    first = {"right": "correct"}.get(own, own)
    assert ended.payload["answers"] == {t: "correct" for t in asked} | {"D1": first}
    lesson(agent, restart=True)                                   # it ended: never again
    assert "placement" not in agent.view


def test_a_diagnostic_the_planner_chose_in_practice_is_not_a_warm_up_answer(tutor):
    """The way it really happens: in a Group B practice plan the planner may serve D1 itself."""
    def pick(inp):
        c = next((c for c in inp.get("candidates") or [] if "diagnose" in c["purposes"]), None)
        if inp["kind"] == "between" and c and not inp["situation"]["items_done_this_plan"]:
            return dict(BASE, action="diagnose", candidate_id=c["id"], reason_code="diagnose_start")
        return default_answer(inp)
    tutor.fake.answer = pick
    tutor.open_run()
    tutor.act("start")
    assert (key(tutor), tutor.view["task"]["purpose"]) == ("lab:D1", "diagnose")
    submit(tutor, "wrong")
    lesson(tutor)
    assert tutor.view["placement"]["asked"] == 0
    tutor.act("start")
    assert key(tutor) == "lab:D1"
    (e,) = facts(tutor, "probe_answered")
    assert "warm-up" not in teacher.fact_words(e, {})             # nor does the teacher's page call it one
    submit(tutor)
    assert "in the warm-up" in teacher.fact_words(facts(tutor, "probe_answered")[-1], {})


def test_answers_belong_to_the_version_of_the_warm_up_that_asked(agent, monkeypatch):
    """A warm-up on screen when the version changes goes on, and is recorded, as the version it
    began as. A new one never takes over another version's answers."""
    lesson(agent)
    agent.act("start")
    submit(agent)                                                 # D1
    old, new = placement.VERSION, "another-version"
    monkeypatch.setattr(placement, "VERSION", new)
    submit(agent, "wrong")                                        # D2, in the lesson that was open
    assert [p["placement"] for p in probes(agent, tagged=True)] == [old, old]
    lesson(agent, restart=True)
    assert agent.view["placement"]["asked"] == 0
    agent.act("start")
    assert key(agent) == "lab:D1"
    submit(agent, "wrong")
    assert warm(agent) == ["D1a"]
    (ended,) = facts(agent, "placement_ended")
    assert (ended.payload["version"], ended.payload["answers"]) == (new, {"D1": "wrong", "D1a": "correct"})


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

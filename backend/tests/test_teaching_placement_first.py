"""TA6.6 Phase B: "Find your starting point" before any unit, through the real routes
(placement_first.py, placement_engine.py, orchestrator.py; TUTOR_AGENT_PLACEMENT=first).

The eight ways an attempt goes (docs/tutor-agent/TA6.6.md section 8): complete, short,
conflicting, unsure, skipped, assisted, resumed and interrupted. On every one of them: one
outcome with an explicit reason, the record and the run's state agree, nothing is marked on
screen, and nothing counts anywhere (no grade, no XP, no mastery, no sample, no course
session). Then the ways out into a lesson, two tabs and resends, the switch, what is never
read as an answer, and the groups: the same questions for all of them, with no model asked.

Synthetic learners (placement_walk.py), an in-memory database, a fake model that counts its
calls. What learners really do with these questions is not known from any of this.
"""
import json
import re
import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import GameSession, User
from app.models.teaching import (LearnerProfile, LearningEvidence, TeachingAssignment, TeachingDecision, TeachingEvent,
                                 TeachingInstance, TeachingRun)
from app.services.teaching import (assessment, baseline, decisions, memory, placement, placement_bank, placement_first,
                                   projection, questions, teacher, turns)
from app.services.teaching import orchestrator as orch
from app.services.teaching import placement_engine as engine

from placement_walk import (LEARNERS, agree, ask, attempts, choose, course_untouched, facts, key, one, outcome, pick, place,
                            run_of, the_record_agrees, walk)
from test_teaching_events import PRIVATE_KEYS, _keys, _script, agent  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson, solve
from test_teaching_planner import tutor  # noqa: F401  (tutor is a fixture: the fake model)


@pytest.fixture(autouse=True)
def _placement_first(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")


def exit_of(s):
    return s.view["placement"]["exit"]["reason"]


def groups(s):
    return outcome(s)["groups"]


# ── it opens before any unit ───────────────────────────────────────────────────

def test_it_opens_without_a_unit_a_course_session_or_a_question(agent):
    place(agent)
    v, run = agent.view, run_of(agent)
    assert (v["screen"], v["actions"]) == ("welcome", ["help", "skip", "start"])
    assert v["teacher_turn"]["title"] == "Find your starting point"
    t = v["teacher_turn"]["text"]
    assert "up to ten short questions" in t and "No points, no timer" in t and "Not sure" in t
    assert v["placement"] == {"version": "place3", "status": "running", "asked": 0, "most": 10, "preferred": None,
                              "labels": {"start": "Find my starting point", "help": "See an example",
                                         "skip": "Choose a unit"}}
    assert (run.objective, run.focus, run.course_session_id) == ("placement", None, None)
    assert v["progress"] == {"done": 0, "planned": 10}
    (started,) = facts(agent, "run_started")
    assert started.payload["placement"] == {"version": "place3", "bank": "pb1", "rules": "pr1", "picked_up": None,
                                            "preferred": None, "examples": [], "attempt": run.state["attempt"]["id"]}
    assert agent.db.execute(select(func.count()).select_from(TeachingInstance)).scalar() == 0
    assert agent.db.execute(select(func.count()).select_from(TeachingDecision)).scalar() == 0
    course_untouched(agent)


def test_a_question_says_which_it_is_offers_no_hint_and_never_why(agent):
    place(agent)
    agent.act("start")
    v = agent.view
    assert v["task"]["purpose"] == "diagnose" and v["task"]["kind"] == "lab"
    assert v["actions"] == ["finish", "pause", "skip", "submit"]
    assert v["placement"]["labels"] == {"submit": "Save my answer", "skip": "Skip this question", "finish": "End the questions"}
    assert v["teacher_turn"]["text"] == placement_first.question_text(1)
    assert "why" not in v and "banner" not in v and "result" not in v
    one(agent, "wrong")
    v = agent.view                                                   # the next one at once, and not a word about the last
    assert key(agent) == "D1a" and "result" not in v and v["message"] is None
    assert v["teacher_turn"]["text"] == placement_first.QUESTION.format(n=2)
    assert v["progress"] == {"done": 1, "planned": 10}


# ── the eight ways ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name, asked, reason, start_unit", [
    ("all right", ["D1", "P01", "D2", "P04", "P05", "P07", "P08", "P10", "P11"], "complete", None),
    ("cannot read arrows", ["D1", "D1a"], "missing_prerequisite", "front"),
    ("the demo's mixed answers", ["D1", "P01", "D2", "D2a", "P04", "P05", "P07", "P08", "P10", "P11"], "complete", None),
    ("stops on the wrong node", ["D1", "P01", "D2", "P04", "P03", "P05", "P07"], "complete", None),
    ("strong, weak at merging", ["D1", "P01", "D2", "P04", "P05", "P07", "P08"], "complete", None),
    ("not sure", ["D1", "D1a", "P01", "D2", "P04", "P03", "D3", "P05", "P07", "P08"], "complete", None),
    ("skips two", ["D1", "P01", "D2", "P04", "P05", "P07"], "complete", None),
    ("cannot walk", ["D1", "P01", "D2", "P04", "P03", "D3"], "missing_prerequisite", "walk"),
    ("misses many", ["D1", "D1a", "P01", "D2", "D2a", "P04", "P03", "D3"], "missing_prerequisite", "front"),
    ("skips everything", ["D1", "D1a", "P01", "D2", "P04", "P05", "P07"], "skipped", None),
])
def test_every_way_ends_once_says_why_and_leaves_nothing_behind(agent, name, asked, reason, start_unit):
    place(agent)
    assert walk(agent, LEARNERS[name], each=lambda s: the_record_agrees(s)) == asked
    v = agent.view
    assert (v["screen"], v["actions"]) == ("placed", [])             # the next move is a unit on the map
    assert "task" not in v and "result" not in v
    assert v["placement"]["status"] == "ended" and exit_of(agent) == reason
    assert (v["placement"]["exit"].get("start_with") or {}).get("unit") == start_unit
    title, text = placement_first.EXIT[reason]
    assert v["teacher_turn"]["title"] == title and v["teacher_turn"]["buttons"] == []
    assert "saved" in v["teacher_turn"]["text"] or reason == "skipped"
    (ended,) = facts(agent, "placement_ended")                       # one outcome, with the whole story
    p = ended.payload
    assert (p["placement"], p["version"], p["bank"], p["rules"]) == ("place3", "place3", "pb1", "pr1")
    assert p["exit"]["reason"] == reason and p["exit"]["why"] and p["left_open"] is None
    assert [e["item"].split(":")[1] for e in p["log"]] == asked and p["asked"] == len(asked)
    assert sorted(k for g in p["groups"].values() for k in g) == sorted(p["skills"])
    assert run_of(agent).status == "active" and run_of(agent).state["prepared"] is None    # nothing is made ready
    the_record_agrees(agent)
    course_untouched(agent)


def test_unsure_wrong_and_skipped_are_three_things_in_the_record(agent):
    place(agent)
    walk(agent, {"D1": "unsure", "P01": "wrong", "P04": "skip", "P05": "keeps_the_deleted_node"})
    answers = {e.payload["item_key"]: e.payload for e in facts(agent, "probe_answered")}
    assert answers["lab:D1"]["outcome"] == "unsure" and "error" not in answers["lab:D1"]["detail"]
    assert answers["pb:P01"]["outcome"] == "wrong"
    assert answers["pb:P01"]["detail"] == {"lab_choice": "all", "error": "moving_head_also_links",
                                           "error_review": "unreviewed"}
    assert answers["pb:P05"]["detail"]["error"] == "keeps_the_deleted_node"
    assert "pb:P04" not in answers                                   # a skip is not an answer
    (skipped,) = facts(agent, "skipped")
    assert (skipped.payload["item_key"], skipped.payload["route_step"]) == ("pb:P04", "walk")
    log = {e["item"]: e["outcome"] for e in outcome(agent)["log"]}
    assert (log["lab:D1"], log["pb:P01"], log["pb:P04"]) == ("unsure", "wrong", "skipped")
    for p in answers.values():
        assert p["misconception_candidates"] == [] and p["misconceptions_available"] == []
        assert (p["placement"], p["attempt"]) == ("place3", run_of(agent).state["attempt"]["id"])


def test_a_mixed_pair_is_worth_checking_and_never_a_verdict(agent):
    """The faculty demo: `p = q` read as changing an arrow, `p = NULL` read right."""
    place(agent)
    walk(agent, LEARNERS["the demo's mixed answers"])
    out = outcome(agent)
    assert out["groups"]["worth_checking"] == ["KC03"] and out["groups"]["needs_practice"] == []
    assert out["skills"]["KC03"]["why"] == "mixed" and out["skills"]["KC03"]["items"] == ["lab:D2", "lab:D2a"]
    v = json.dumps(agent.view)
    assert "KC03" not in v and "worth" not in v                      # the page is not told how the answers went


def test_ending_the_questions_keeps_the_answers_and_leaves_the_open_question_unanswered(agent):
    place(agent)
    walk(agent, stop_at="D2")
    left = agent.view["task"]["instance_id"]
    agent.act("finish")
    assert exit_of(agent) == "stopped_by_learner" and agent.view["screen"] == "placed"
    assert "closed now" in agent.view["teacher_turn"]["text"]        # it is over, and it says so
    out = outcome(agent)
    assert out["left_open"] == "lab:D2" and out["asked"] == 2 and out["exit"]["by"] == "learner"
    assert agent.db.get(TeachingInstance, left).status == "closed"
    closed = facts(agent, "item_closed")[-1]
    assert (closed.instance_id, closed.payload["reason"], closed.payload["how"]) == (left, "stopped", "skipped")
    assert not [e for e in facts(agent, "probe_answered", "skipped") if e.instance_id == left]
    assert run_of(agent).status == "active"                          # the run waits for a unit
    the_record_agrees(agent)
    course_untouched(agent)


def test_stopping_before_any_answer_is_a_skip_and_may_be_done_later(agent):
    place(agent)
    agent.act("start")
    agent.act("finish")
    assert exit_of(agent) == "skipped"
    first = run_of(agent).id
    place(agent)                                                     # again: a new attempt, a new run
    assert run_of(agent).id != first and agent.view["screen"] == "welcome"
    assert [a["status"] for a in attempts(agent)] == ["ended", "running"]
    assert agent.db.get(TeachingRun, first).status == "ended"
    walk(agent)
    assert exit_of(agent) == "complete"
    course_untouched(agent)


def test_choose_a_unit_on_the_first_screen_is_a_skip(agent):
    place(agent)
    agent.act("skip")
    assert (agent.view["screen"], exit_of(agent)) == ("placed", "skipped")
    assert agent.view["teacher_turn"]["title"] == "No questions for now"
    assert facts(agent, "item_issued") == []
    course_untouched(agent)


def test_the_example_is_help_on_the_questions_it_answers_and_only_there(agent):
    place(agent)
    first = {k: agent.view["teacher_turn"][k] for k in ("title", "text")}
    agent.act("help")
    v = agent.view
    assert (v["screen"], v["actions"]) == ("help", ["continue", "pause"])
    assert v["help"]["demo"]["title"] == "One arrow at a time" and v["placement"]["labels"] == {"continue": "Back to the questions"}
    assert v["teacher_turn"]["text"] == placement_first.EXAMPLE_LINE
    hid = v["help"]["help_id"]
    assert agent.shown(hid)["confirmed"] is True
    agent.act("pause")
    agent.act("resume")                                              # a break on the example: still the example
    assert agent.view["screen"] == "help" and agent.view["teacher_turn"]["text"] == placement_first.EXAMPLE_LINE
    agent.act("continue")
    assert agent.view["screen"] == "welcome" and agent.view["actions"] == ["help", "skip", "start"]
    again = {k: agent.view["teacher_turn"][k] for k in ("title", "text")}           # what this is, again
    assert again["title"] == first["title"] and placement_first.PURPOSE.format(most="ten") in first["text"]
    assert again["text"] == (f"You have seen the example. {placement_first.PURPOSE.format(most='ten')} Start when you are ready, or "
                             "choose a unit yourself.")
    assert "See the example first" in first["text"]                  # said to someone who has not
    walk(agent)
    helped = {"lab:D1", "lab:D2"}                                    # it follows an arrow and says only the label moves
    for e in facts(agent, "probe_answered"):
        p = e.payload
        assert p["assisted"] == (p["item_key"] in helped)
        assert [h["help_id"] for h in p["assistance_before"]] == ([hid] if p["item_key"] in helped else [])
    out = outcome(agent)
    assert out["examples"] == [hid] and out["groups"]["worth_checking"] == ["KC02", "KC03"]
    assert out["skills"]["KC02"]["why"] == "right_after_help"
    assert "KC07" in out["groups"]["demonstrated"]                   # P01 is not what the example showed
    the_record_agrees(agent)
    course_untouched(agent)


def test_an_example_watched_before_a_skipped_attempt_is_still_help(agent):
    place(agent)
    agent.act("help")
    hid = agent.view["help"]["help_id"]
    agent.act("continue")
    agent.act("skip")                                                # "Choose a unit", then they change their mind
    place(agent)
    assert len(attempts(agent)) == 2 and run_of(agent).state["attempt"]["examples"] == [hid]
    walk(agent)
    first = facts(agent, "probe_answered")[0].payload
    assert (first["item_key"], first["assisted"]) == ("lab:D1", True)
    assert [h["help_id"] for h in first["assistance_before"]] == [hid]
    assert {"KC02", "KC03"} <= set(groups(agent)["worth_checking"])  # and not "demonstrated"
    the_record_agrees(agent)


@pytest.mark.parametrize("same", [True, False])
def test_the_warm_ups_example_is_help_here_when_it_is_the_same_one(agent, monkeypatch, same):
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    lesson(agent)
    agent.act("help")                                                # the example on the warm-up's first screen
    agent.act("continue")
    agent.act("skip")
    if not same:                                                     # it showed something else then
        shown = facts(agent, "help_delivered")[0]
        shown.payload = dict(shown.payload, ref="lab:pair")
        agent.db.commit()
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    place(agent, restart=True)
    walk(agent)
    assert facts(agent, "probe_answered")[0].payload["assisted"] is same
    assert ("KC02" in groups(agent)["demonstrated"]) is not same
    the_record_agrees(agent)


def test_pause_refresh_and_reopening_come_back_to_the_same_question(agent):
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="P01")
    before = agent.view
    agent.act("pause")
    assert agent.view["screen"] == "paused" and agent.view["actions"] == ["resume"]
    agent.act("resume")
    assert agent.view["task"] == before["task"]
    assert agent.view["teacher_turn"]["text"] == placement_first.QUESTION.format(n=3)      # it says which one again
    again = agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()          # a refresh
    assert again == agent.view
    status = agent.client.get("/api/teaching/status").json()
    assert status["active_run"]["placement"] == {"status": "running", "preferred": None}
    assert status["active_run"]["resume"] == {"text": "You were finding your starting point. 2 questions so far.",
                                              "title": again["task"]["title"], "done": 2, "planned": 10}
    place(agent)                                                     # the entry again: the same run, nothing new
    assert agent.view["run_id"] == before["run_id"] and agent.view["task"] == before["task"]
    assert len(facts(agent, "run_started")) == 1 and len(attempts(agent)) == 1
    walk(agent)
    assert outcome(agent)["asked"] == len(facts(agent, "probe_answered"))
    the_record_agrees(agent)
    course_untouched(agent)


@pytest.mark.parametrize("how", ["restart", "reassigned", "challenge"])
def test_a_cut_off_attempt_goes_on_from_its_own_answers(agent, how):
    place(agent, op="insertAtTail")                                  # from Unit 2's card
    agent.act("help")                                                # the example first
    agent.act("continue")
    walk(agent, {"D1": "wrong"}, stop_at="D2")                       # D1, D1a, P01
    old, open_question = run_of(agent), agent.view["task"]["instance_id"]
    at = old.state["attempt"]["id"]
    if how == "restart":
        place(agent, restart=True)
    elif how == "reassigned":
        orch.reassign(agent.db, agent.alice.id, "agent", by="test", reason="synthetic account")
    else:
        assert agree(agent, "challenge", goal="KC03")["title"] == "End the questions?"      # a check asks too, and they say yes
        agent.db.expire_all()
    ended = next(e for e in facts(agent, "run_ended") if e.run_id == old.id)
    assert (ended.payload["reason"], ended.payload["attempt_status"]) == (how, "interrupted")
    assert agent.db.get(TeachingInstance, open_question).status == "closed"
    assert facts(agent, "placement_ended") == []                     # cut off is not over: no outcome
    if how != "restart":
        assert attempts(agent)[-1]["status"] == "interrupted"
        place(agent, restart=how == "challenge")
    v = agent.view
    assert v["run_id"] != old.id and v["placement"]["asked"] == 3 and v["placement"]["labels"]["start"] == "Go on"
    assert v["teacher_turn"]["text"] == placement_first.AGAIN
    started = facts(agent, "run_started")[-1].payload["placement"]
    assert (started["attempt"], started["picked_up"]) == (at, 3)
    assert walk(agent)[0] == "D2"                                    # the question it was cut off at, asked again
    d2 = next(e for e in facts(agent, "probe_answered") if e.payload["item_key"] == "lab:D2")
    assert d2.payload["prior_exposures"] == 1 and d2.payload["seen_before"] is False      # its own, not an earlier look
    assert d2.payload["assisted"] is True                            # the example was watched, in the run before
    (over,) = facts(agent, "placement_ended")
    assert [e["item"] for e in over.payload["log"]][:4] == ["lab:D1", "lab:D1a", "pb:P01", "lab:D2"]
    assert over.payload["preferred"] == {"operation": "insertAtTail", "unit": "walk"} and len(over.payload["examples"]) == 1
    assert len(attempts(agent)) == 1 and attempts(agent)[0]["runs"] == [old.id, v["run_id"]]
    the_record_agrees(agent)
    course_untouched(agent)


def test_an_attempt_is_done_once(agent):
    """A second answer to each question would not be a first answer. (The rules say after which
    exits it may be done again.)"""
    place(agent)
    walk(agent)
    first = agent.view["run_id"]
    place(agent)                                                     # still open on its end screen: that screen
    assert (agent.view["run_id"], agent.view["screen"]) == (first, "placed")
    before = len(facts(agent))
    r = place(agent, expect=409, restart=True)
    assert r.json()["detail"] == placement_first.DONE and len(facts(agent)) == before
    lesson(agent)                                                    # and from a lesson, even to replace it
    assert place(agent, expect=409, restart=True).json()["detail"] == placement_first.DONE
    assert agent.client.get("/api/teaching/status").json()["placement"] | {"ended_at": None} == {
        "open": False, "attempt": "ended", "exit": "complete", "ended_at": None}


# ── into a unit's lesson ──────────────────────────────────────────────────────

def test_the_chosen_unit_continues_the_same_run_once(agent):
    place(agent)
    walk(agent)
    run_id = agent.view["run_id"]
    lesson(agent)
    v, run = agent.view, run_of(agent)
    assert v["run_id"] == run_id and v["screen"] == "welcome" and v["actions"] == ["start"]
    assert v["teacher_turn"]["title"] == "Unit 1 · Change the front" and "placement" not in v
    assert v["teacher_turn"]["text"].endswith(baseline.LESSON_HOW) and "closed" not in v["teacher_turn"]["text"]
    assert (run.objective, run.focus) == ("lesson:front", {"operation": "insertAtHead", "unit": "front"})
    assert run.state["attempt"] == {"id": attempts(agent)[-1]["id"], "version": "place3", "bank": "pb1", "rules": "pr1",
                                    "status": "ended", "exit": "complete"}
    gs = agent.db.execute(select(GameSession)).scalar_one()          # the lesson's own course session, made only now
    assert run.course_session_id == gs.id
    (chosen,) = facts(agent, "unit_chosen")
    assert (chosen.payload["unit"], chosen.payload["exit"], chosen.payload["placement"]) == ("front", "complete", "place3")
    assert attempts(agent)[-1]["unit"] == {"operation": "insertAtHead", "unit": "front"}
    lesson(agent)                                                    # the card again (a second tab, back and forth)
    assert agent.view["run_id"] == run_id and len(facts(agent, "unit_chosen")) == 1
    assert agent.db.execute(select(func.count()).select_from(GameSession)).scalar() == 1
    agent.act("start")
    assert agent.view["task"]["item_key"].startswith("op:")          # no warm-up in between
    solve(agent)
    assert agent.view["progress"]["done"] == 1                       # the placement is not in the lesson's list
    assert len(facts(agent, "placement_ended")) == 1
    the_record_agrees(agent)


@pytest.mark.parametrize("answered, reason, left", [(0, "skipped", "lab:D1"), (3, "chose_unit", "pb:P04")])
def test_a_unit_chosen_in_the_middle_ends_the_questions_first(agent, answered, reason, left):
    place(agent)
    agent.act("start")
    for _ in range(answered):
        one(agent)
    if answered:                                                     # these questions cannot be gone on with later: ask first
        n, revision = len(facts(agent)), run_of(agent).revision
        asked = ask(agent, "insertAtHead").json()
        assert (asked["title"], asked["unfinished"]["kind"], asked["unfinished"]["done"]) == ("End the questions?", "placement", 3)
        assert "cannot go on with them later" in asked["detail"] and "Your answers stay saved" in asked["detail"]
        assert asked["choices"]["stay"] == {"do": "placement", "operation": "insertAtHead", "label": "Go on with the questions"}
        assert asked["choices"]["go"]["label"] == "Open Unit 1"
        assert (len(facts(agent)), run_of(agent).revision) == (n, revision) and key(agent) == left[3:]
    assert (choose(agent) is not None) == bool(answered)
    turn = agent.view["teacher_turn"]
    assert agent.view["screen"] == "welcome" and turn["title"].startswith("Unit 1")
    # that the questions are over is said first, and only when there were answers to keep
    assert turn["text"].startswith(placement_first.CLOSED_NOW) == bool(answered)
    assert turn["text"].endswith(baseline.LESSON_HOW)
    out = outcome(agent)
    assert (out["exit"]["reason"], out["left_open"], out["asked"]) == (reason, left, answered)
    kinds = [e.kind for e in facts(agent)]
    assert kinds.index("placement_ended") < kinds.index("unit_chosen")
    assert len(facts(agent, "placement_ended")) == 1
    the_record_agrees(agent)


def test_a_locked_or_unknown_unit_changes_nothing(agent):
    place(agent)
    walk(agent, stop_at="D2")
    before, n = agent.view, len(facts(agent))
    for op in ("sortList", "notAnOperation"):                        # locked until phase D opens the map
        lesson(agent, op, expect=409)
    assert len(facts(agent)) == n and run_of(agent).revision == before["revision"]
    one(agent)                                                       # and the questions go on
    assert key(agent) == "P04"


def test_the_unit_card_they_came_from_is_kept_as_a_wish(agent):
    place(agent, op="reverseList")                                   # not open yet: a wish, not a choice
    want = {"operation": "reverseList", "unit": "sweep"}
    assert agent.view["placement"]["preferred"] == want
    walk(agent, stop_at="P01")
    revision = agent.view["revision"]
    place(agent, op="insertAtTail")                                  # opened again from another card
    assert agent.view["placement"]["preferred"] == {"operation": "insertAtTail", "unit": "walk"}
    assert agent.view["revision"] == revision + 1 and key(agent) == "P01"
    place(agent)                                                     # from no card: the wish stays
    assert agent.view["placement"]["preferred"]["unit"] == "walk" and agent.view["revision"] == revision + 1
    place(agent, op="notAnOperation", expect=422)
    walk(agent)
    assert outcome(agent)["preferred"]["unit"] == "walk"
    the_record_agrees(agent)
    lesson(agent)                                                    # and it never chooses for them
    assert run_of(agent).focus["unit"] == "front" and facts(agent, "unit_chosen")[0].payload["preferred"]["unit"] == "walk"


# ── once, whatever is sent twice ──────────────────────────────────────────────

def _same(a, b):
    """A resend gets the stored answer, marked as one."""
    return ({k: v for k, v in b.items() if k not in ("replayed", "current_revision")} == a and b["replayed"] is True)


def test_a_resend_and_a_stale_tab_change_nothing(agent):
    rid = str(uuid.uuid4())
    place(agent, request_id=rid)
    first = agent.view
    assert _same(first, place(agent, request_id=rid).json()) and len(facts(agent, "run_started")) == 1
    walk(agent, stop_at="D2")
    old, body = agent.view, {"request_id": str(uuid.uuid4()), "revision": agent.view["revision"], "action": "submit",
                             "instance_id": agent.view["task"]["instance_id"], "answer": pick(agent, "wrong")}
    url = f"/api/teaching/runs/{old['run_id']}/actions"
    a, b = agent.client.post(url, json=body), agent.client.post(url, json=body)
    assert a.status_code == b.status_code == 200 and _same(a.json(), b.json())
    assert len([e for e in facts(agent, "probe_answered") if e.payload["item_key"] == "lab:D2"]) == 1
    stale = dict(body, request_id=str(uuid.uuid4()), answer=body["answer"])                # the other tab, one answer behind
    assert agent.client.post(url, json=stale).status_code == 409
    agent.view = a.json()
    walk(agent)
    lesson(agent)
    n = len(facts(agent))
    assert agent.client.post(url, json=dict(stale, request_id=str(uuid.uuid4()))).status_code == 409     # a lesson by now
    assert len(facts(agent)) == n


def test_the_same_choice_sent_twice_binds_once(agent):
    place(agent)
    walk(agent, stop_at="D2")
    yes = ask(agent, "insertAtHead").json()["choices"]["go"]["send"]
    body = {"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": "insertAtHead"}, **yes}
    a, b = (agent.client.post("/api/teaching/runs", json=body).json() for _ in range(2))
    c = ask(agent, "insertAtHead", expect=200).json()
    assert _same(a, b) and c["run_id"] == a["run_id"] and c["revision"] == a["revision"]
    assert [len(facts(agent, k)) for k in ("placement_ended", "unit_chosen", "run_started", "run_ended")] == [1, 1, 1, 0]


# ── what is never read as an answer ────────────────────────────────────────────

def test_ordinary_practice_on_the_same_questions_is_not_an_answer_but_they_are_not_new(agent, monkeypatch):
    """The leak of the first lesson's warm-up, here too: only this attempt's own facts are its answers."""
    _script(monkeypatch, "lab:D1", "lab:D2")
    agent.open_run()
    agent.act("start")
    for how in ("wrong", "wrong"):
        one(agent, how)
        agent.act("next")
    place(agent)
    assert agent.view["placement"]["asked"] == 0
    assert walk(agent, stop_at="D2") == ["D1", "P01"]                # D1 right now: no re-check for the old miss
    walk(agent)
    seen = {e["item"]: e["seen_before"] for e in outcome(agent)["log"]}
    assert seen["lab:D1"] and seen["lab:D2"] and not any(v for k, v in seen.items() if k.startswith("pb:"))
    assert outcome(agent)["groups"]["worth_checking"] == ["KC02", "KC03"]      # right, but not for the first time
    assert not [e for e in facts(agent, "probe_answered")[:2] if "placement" in e.payload]


def _practise(s, monkeypatch, how, *questions):
    """Diagram questions in an old practice plan, which closes what was open (they agree to it)."""
    _script(monkeypatch, *(f"lab:{q}" for q in questions))
    agree(s, "practice", restart=True)
    s.act("start")
    for q in questions:
        assert key(s) == q and "placement" not in s.view
        one(s, how)
        s.act("next")


@pytest.mark.parametrize("how", ["right", "wrong"])
def test_practice_between_two_sittings_is_not_an_answer_either(agent, monkeypatch, how):
    """Cut off, some of its questions in a practice plan, then back: it goes on from its own two answers."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="P01")
    _practise(agent, monkeypatch, how, "D2", "D4")
    mine = attempts(agent)[-1]
    assert mine["status"] == "interrupted" and [e["item"] for e in mine["log"]] == ["lab:D1", "lab:D1a"]
    place(agent)
    assert agent.view["placement"]["asked"] == 2
    assert walk(agent, stop_at="D2") == ["P01"]                      # D2 is still to be asked here
    walk(agent)
    log = {e["item"]: e for e in outcome(agent)["log"]}
    assert (log["lab:D2"]["outcome"], log["lab:D2"]["seen_before"]) == ("correct", True)
    the_record_agrees(agent)


@pytest.mark.parametrize("how", ["right", "wrong"])
def test_practice_after_it_ended_changes_nothing_it_recorded(agent, monkeypatch, how):
    place(agent)
    walk(agent, {"D1": "wrong"})

    def read():
        return attempts(agent), placement_first.observed([projection.as_event(e) for e in facts(agent)])
    before = read()
    _practise(agent, monkeypatch, how, "D3", "D4")
    assert len(facts(agent, "probe_answered")) == before[0][-1]["outcome"]["answered"] + 2 and read() == before


def test_a_fact_is_an_answer_only_with_this_version_and_this_attempt():
    began = {"kind": "run_started", "run_id": "r", "payload": {
        "placement": {"version": "place3", "attempt": "pa_1", "bank": "pb1", "rules": "pr1"}}}

    def said(**marks):
        return {"kind": "probe_answered", "run_id": "r", "payload": {
            "item_key": "lab:D1", "route_step": "arrows", "outcome": "correct", **marks}}
    others = [said(), said(placement="place3"), said(attempt="pa_1"), said(placement="place2", attempt="pa_1"),
              said(placement="place3", attempt="pa_2")]
    (a,) = placement_first.attempts([began, *others, said(placement="place3", attempt="pa_1"), *others])
    assert len(a["log"]) == 1


def test_the_first_lessons_warm_up_and_this_never_read_each_other(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    lesson(agent)
    agent.act("start")
    one(agent, "wrong")                                              # D1, in the TA6.5 warm-up
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    agree(agent, "placement")
    assert agent.view["placement"]["asked"] == 0
    walk(agent, stop_at="P01")
    assert [e["item"] for e in attempts(agent)[-1]["log"]] == ["lab:D1"]
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")     # and back: the lesson the student opens now
    orch.reassign(agent.db, agent.alice.id, "rule", by="test", reason="close the plan")
    lesson(agent)
    assert agent.view["placement"]["asked"] == 1                     # the warm-up goes on from its own one answer
    agent.act("start")
    assert key(agent) == "D1a"


def test_another_learners_attempt_is_never_read(agent):
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="P01")
    agent.current["user"] = agent.bob
    alices = agent.view
    agent.view = {}
    place(agent)
    assert agent.view["run_id"] != alices["run_id"] and agent.view["placement"]["asked"] == 0
    assert agent.client.get(f"/api/teaching/runs/{alices['run_id']}").status_code == 404
    walk(agent)
    assert not any(e["seen_before"] for e in outcome(agent)["log"])


# ── the switch, and versions this server no longer has ────────────────────────

@pytest.mark.parametrize("how", ["on", "off"])
def test_with_the_switch_elsewhere_nothing_opens_and_the_status_is_as_before(agent, monkeypatch, how):
    monkeypatch.setattr(settings, "tutor_agent_placement", how)
    assert place(agent, expect=409).json()["detail"] == placement_first.CLOSED
    assert facts(agent) == [] and agent.db.execute(select(func.count()).select_from(TeachingRun)).scalar() == 0
    assert agent.client.get("/api/teaching/status").json() == {"open": True, "active_run": None}
    lesson(agent)
    assert ("placement" in agent.view) is (how == "on")              # the TA6.5 way


def test_turned_back_an_attempt_under_way_can_be_finished_but_not_begun(agent, monkeypatch):
    place(agent)
    walk(agent, stop_at="D2")
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    place(agent)                                                     # reopening goes on
    assert key(agent) == "D2"
    walk(agent)
    assert exit_of(agent) == "complete"
    course_untouched(agent)
    lesson(agent)                                                    # it is over: no warm-up after it
    assert "placement" not in agent.view and agent.view["actions"] == ["start"]
    agent.act("start")
    assert agent.view["task"]["item_key"].startswith("op:")


def test_turned_back_a_unit_can_still_be_chosen_in_the_middle(agent, monkeypatch):
    place(agent)
    walk(agent, stop_at="D2")
    run_id = agent.view["run_id"]
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    lesson(agent)
    assert (agent.view["run_id"], outcome(agent)["exit"]["reason"]) == (run_id, "chose_unit")
    assert "placement" not in agent.view and agent.view["actions"] == ["start"]      # its lesson, no warm-up


def test_turned_back_an_unfinished_attempt_does_not_replace_the_warm_up(agent, monkeypatch):
    place(agent)
    walk(agent, stop_at="D2")
    orch.reassign(agent.db, agent.alice.id, "rule", by="test", reason="close the plan")
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    place(agent, expect=409)
    lesson(agent)
    assert agent.view["placement"]["asked"] == 0 and agent.view["placement"]["most"] == placement.MOST
    agent.act("start")
    assert key(agent) == "D1"                                        # its own first question, asked in full


def test_turned_on_a_warm_up_under_way_goes_on_and_new_lessons_open_directly(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    lesson(agent)
    agent.act("start")
    one(agent)
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    lesson(agent)
    assert key(agent) == "D2" and agent.view["placement"]["labels"]["skip"] == "Skip the warm-up"
    agent.act("skip")
    agent.act("start")
    assert agent.view["task"]["item_key"].startswith("op:")
    agent.current["user"], agent.view = agent.bob, {}
    lesson(agent)                                                    # a new learner who goes straight to a unit
    assert "placement" not in agent.view and agent.view["actions"] == ["start"]


@pytest.mark.parametrize("plan", ["lesson", "challenge"])
def test_an_unfinished_lesson_or_check_is_never_closed_silently(agent, plan):
    if plan == "lesson":
        lesson(agent)
    else:
        agent.view = agent.post("/api/teaching/runs", {"request_id": str(uuid.uuid4()), "intent": "challenge",
                                                       "goal": "KC03"})
    agent.act("start")
    n, run_id = len(facts(agent)), agent.view["run_id"]
    asked = place(agent, expect=409).json()
    assert (asked["code"], asked["unfinished"]["kind"]) == ("unfinished", "lesson" if plan == "lesson" else "check")
    assert asked["choices"]["go"]["label"] == "Find my starting point" and "If you look for your starting point now" in asked["detail"]
    assert (asked["choices"]["stay"] or {}).get("label") == ("Continue Unit 1" if plan == "lesson" else None)
    # `restart` starts the same thing over: it is no yes to closing something else
    assert place(agent, expect=409, restart=True).json() == asked
    assert len(facts(agent)) == n and agent.db.get(TeachingRun, run_id).status == "active"
    assert agree(agent, "placement") == asked                        # they said yes
    assert agent.view["screen"] == "welcome" and agent.db.get(TeachingRun, run_id).status == "ended"
    assert facts(agent, "run_ended")[-1].payload["reason"] == "restart"


def test_a_finished_lesson_and_an_old_practice_plan_make_way(agent):
    lesson(agent)
    run = run_of(agent)
    run.screen, run.state = "summary", dict(run.state, screen="summary")
    agent.db.commit()
    place(agent)
    assert run.status == "ended" and run_of(agent).id != run.id
    agent.current["user"], agent.view = agent.bob, {}
    agent.open_run()                                                 # the old mixed practice plan
    old = agent.view["run_id"]
    place(agent)
    assert facts(agent, "run_ended")[-1].payload["reason"] == "migrated"
    assert agent.db.get(TeachingRun, old).status == "ended"


def _forget_versions(agent):
    """The server is updated and the attempt's bank is gone."""
    run = run_of(agent)
    run.state = json.loads(json.dumps(run.state).replace('"pb1"', '"pb0"'))
    for e in facts(agent, "run_started"):
        e.payload = json.loads(json.dumps(e.payload).replace('"pb1"', '"pb0"'))
    agent.db.commit()
    return run


def test_answers_are_never_read_under_another_bank(agent):
    place(agent)
    walk(agent, stop_at="D2")
    run, rev = _forget_versions(agent), agent.view["revision"]
    v = agent.client.get(f"/api/teaching/runs/{run.id}").json()
    assert v["actions"] == [] and v["placement"] == {"version": "place3", "status": "unavailable", "asked": 2,
                                                     "text": placement_first.CHANGED}
    r = agent.act("submit", pick(agent), expect=409, revision=rev)
    assert r["detail"] == placement_first.CHANGED
    place(agent)                                                     # it closes, and a new one begins at question 1
    assert run.status == "ended" and agent.view["placement"]["asked"] == 0
    assert walk(agent)[0] == "D1"
    old, new = attempts(agent)
    assert (old["status"], old["bank"], len(old["log"])) == ("interrupted", "pb0", 2)
    assert new["bank"] == "pb1" and new["outcome"]["log"][0]["seen_before"] is True
    course_untouched(agent)


def test_a_unit_card_still_opens_a_lesson_when_the_bank_is_gone(agent):
    place(agent)
    walk(agent, stop_at="D2")
    run = _forget_versions(agent)
    lesson(agent)
    assert agent.view["run_id"] != run.id and run.status == "ended"
    assert agent.view["teacher_turn"]["title"].startswith("Unit 1") and run_of(agent).state["plan"] == "game"


# ── every group the same, and no model ────────────────────────────────────────

SETUPS = {"Group A": ("rule", "on", "on"), "Group B": ("agent_memory", "on", "on"),
          "ablation": ("agent", "on", "on"), "shadow": ("agent_memory", "shadow", "on"),
          "model off": ("agent_memory", "on", "off")}


def _seen(s):
    """What the student sees, without the ids that differ between students."""
    v = json.loads(json.dumps(s.view))
    v.pop("run_id"), v.pop("policy", None)
    for k in ("task", "help"):
        for i in ("instance_id", "help_id"):
            (v.get(k) or {}).pop(i, None)
    (v.get("teacher_turn") or {}).pop("instance_id", None)
    return v


@pytest.mark.parametrize("name", ["all right", "cannot read arrows", "not sure"])
def test_every_group_gets_the_same_questions_and_no_model_is_asked(tutor, monkeypatch, name):
    seen, chosen = {}, {}
    seeds = iter(())
    monkeypatch.setattr(orch.runtime, "seed", lambda: next(seeds))   # the same draw of each question for everyone
    for who, (policy, mode, model) in SETUPS.items():
        u = User(email=f"{policy}{mode}{model}@example.com", username=f"{policy}{mode}{model}", password_hash="x")
        tutor.db.add(u)
        tutor.db.commit()
        tutor.current["user"], tutor.view = u, {}
        for attr, value in (("policy", policy), ("mode", mode), ("model", model)):
            monkeypatch.setattr(settings, f"tutor_agent_{attr}", value)
        seeds, steps, before = iter(range(100)), [], len(tutor.fake.calls)
        place(tutor)
        steps.append(_seen(tutor))
        tutor.act("help")
        tutor.act("continue")
        tutor.act("start")
        steps.append({t: _ask(tutor, t)["reply"] for t in TYPED.values()})      # typed to Mira: the same replies
        walk(tutor, LEARNERS[name], each=lambda s: steps.append(_seen(s)))
        assert len(tutor.fake.calls) == before                       # not one call while a starting point is found
        rows = list(tutor.db.execute(select(TeachingDecision).where(TeachingDecision.user_id == u.id)).scalars())
        assert rows and {(r.executor, r.status, r.model, r.executed["rule"]) for r in rows} == {
            ("script", "executed", None, "placement.route")}
        told = {k: v for k, v in outcome(tutor).items() if k not in ("attempt", "examples")}
        told["log"] = [{k: v for k, v in e.items() if k != "instance"} for e in told["log"]]    # each its own showing
        seen[who] = (steps, told)
        lesson(tutor)
        chosen[who] = len(tutor.fake.calls) - before
    for who in SETUPS:
        assert seen[who] == seen["Group A"], who
    # a unit was chosen: from here it is a lesson, and only the groups with a model ask it for the first question
    assert chosen == {"Group A": 0, "Group B": 1, "ablation": 1, "shadow": 0, "model off": 0}


def test_group_b_asks_for_its_first_question_with_the_placement_on_record(tutor):
    place(tutor)
    walk(tutor, LEARNERS["the demo's mixed answers"])
    lesson(tutor)
    (call,) = tutor.fake.calls
    inp = call["input"]
    assert (inp["kind"], inp["trigger"]) == ("between", "start")
    row = tutor.db.execute(select(TeachingDecision).where(TeachingDecision.executor != "script")).scalar_one()
    assert row.versions["context"] == memory.CONTEXT_PLACED
    chosen = facts(tutor, "unit_chosen")[0]
    assert row.as_of_seq >= chosen.seq
    assert run_of(tutor).assigned_policy == "agent_memory"
    # what it may read: the groups, called what they are, with no alias it could cite
    placed = inp["profile"]["placement"]
    assert placed["worth_checking"] == ["KC03"] and "no teacher has reviewed" in placed["about"]
    assert "not evidence of mastery" in placed["about"]


# ── what it is not ────────────────────────────────────────────────────────────

def test_an_answer_here_never_becomes_evidence_a_state_or_a_judgement(agent):
    place(agent)
    walk(agent)
    rows = course_untouched(agent)
    assert {(r.kc_id, r.classification) for r in rows if r.is_primary} == {("KC02", "diagnostic"), ("KC03", "diagnostic")}
    prof = agent.db.execute(select(LearnerProfile)).scalar_one()
    state = projection.state_of(prof)
    assert state["unmapped"] == 7 and state["misconceptions"] == {}  # P01, P04, P05, P07, P08, P10, P11
    for kc in ("KC06", "KC07", "KC10", "KC11", "KC12"):             # what only a proposed skill was asked about
        assert assessment.assess(agent.db, agent.alice.id, kc)["result"] == "unknown"
    whole = projection.check(agent.db, prof)                         # folded move by move = folded again from the start
    assert whole["state_equal"] and whole["evidence_missing"] == whole["evidence_extra"] == []
    assert memory.check(agent.db, prof) == {"state_equal": True, "episodes": 0, "missing": [], "extra": [], "different": []}


def _judged(s, user):
    """The status of every skill, operation and scope, and what the judge recorded."""
    s.current["user"] = user
    prog = s.client.get("/api/teaching/me/progress").json()
    return ({x["id"]: x["status"] for g in ("skills", "operations", "scopes") for x in prog[g]},
            [(e.payload["subject"], e.payload["result"]) for e in facts(s, "assessment_recorded")])


@pytest.mark.parametrize("how, example, skills", [
    ("right", False, {"KC02", "KC03"}), ("right", True, {"KC02", "KC03"}), ("wrong", False, {"KC01", "KC02"})])
def test_the_shared_judge_says_no_more_than_after_the_warm_up(agent, monkeypatch, how, example, skills):
    """A lab question answered here leaves the "diagnostic" row it left in TA6.5, and the judge calls
    its skill "learning" (seen, not verified), as it did there. A new question adds nothing to that."""
    def look():
        for action in ("help", "continue") if example else ():
            agent.act(action)
    place(agent)
    look()
    walk(agent, {"D1": how, "D1a": how})                             # right: D1, D2 and seven new questions
    mine = _judged(agent, agent.alice)
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    agent.current["user"], agent.view = agent.bob, {}
    lesson(agent)
    look()
    agent.act("start")
    one(agent, how), one(agent, how)                                 # the same two in the warm-up: D1, D2 or D1, D1a
    assert _judged(agent, agent.bob) == mine
    assert {k for k, v in mine[0].items() if v != "unknown"} == skills | {"scope:singly.basics.v1"}
    assert set(mine[0].values()) == {"unknown", "learning"}


def test_its_answers_open_no_episode_and_leave_no_memory_line(agent):
    place(agent)
    walk(agent, LEARNERS["misses many"])
    assert not [e for e in facts(agent) if e.episode_id]
    ctx = memory.build_context(agent.db, agent.alice.id)
    assert ctx["context"]["episodes"] == [] and ctx["context"]["misconceptions"] == []


def test_a_context_without_a_placement_is_the_one_it_was(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "off")
    lesson(agent)
    agent.act("start")
    solve(agent)
    ctx = memory.build_context(agent.db, agent.alice.id)
    assert ctx["context"]["context_version"] == ctx["trace"]["context_version"] == memory.CONTEXT_VERSION == "ctx1"
    assert "placement" not in ctx["context"]


def test_what_a_planner_may_read_keeps_to_its_own_facts(agent):
    place(agent)
    walk(agent, LEARNERS["cannot read arrows"])
    lesson(agent)
    first = run_of(agent).id
    ctx = memory.build_context(agent.db, agent.alice.id)["context"]
    assert ctx["context_version"] == "ctx2" and ctx["placement"]["needs_practice"] == ["KC01", "KC02"]
    end = facts(agent, "placement_ended")[0]
    before = memory.build_context(agent.db, agent.alice.id, as_of_seq=end.seq - 1)["context"]
    assert "placement" not in before                                 # a decision made earlier never reads it
    lesson(agent, restart=True)                                      # the next lesson, a new run
    assert run_of(agent).id != first
    this_run = {"run_id": run_of(agent).id}
    evs = [projection.as_event(e) for e in facts(agent)]
    assert "placement" in memory.assemble(evs, as_of_seq=10**6, run=this_run, mode="structured")["context"]
    assert "placement" not in memory.assemble(evs, as_of_seq=10**6, run=this_run, mode="none")["context"]       # the ablation
    assert placement_first.observed(_without(evs, "lab:D1", "lab:D1a")) is None      # nothing left to say


def _without(evs, *items):
    """The same facts, with these questions found faulty and withdrawn."""
    gone = [e["instance_id"] for e in evs if e["kind"] == "probe_answered" and e["payload"]["item_key"] in items]
    return [*evs, {**evs[-1], "id": "x", "seq": evs[-1]["seq"] + 1, "kind": "evidence_invalidated", "instance_id": None,
                   "payload": {"instance_ids": gone}}]


def test_a_planner_never_sees_the_effect_of_an_answer_it_may_not_read(agent):
    """Two misses end the questions early and make both skills a need. With only one of them
    readable there is one miss: worth checking. The recorded outcome rests on both, so nothing
    may be taken from it (found by the independent audit of Phase B)."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    place(agent, restart=True)                                       # the second answer comes in another run
    walk(agent, {"D1a": "wrong"})
    lesson(agent)
    evs = [projection.as_event(e) for e in facts(agent)]
    run = {"run_id": run_of(agent).id}
    second = next(e["seq"] for e in evs if e["kind"] == "run_started" and e["run_id"] == run["run_id"])

    def read(events=evs, **kw):
        got = memory.assemble(events, as_of_seq=10**6, run=run, **kw)["context"]["placement"]
        return got["exit"], got["needs_practice"], got["worth_checking"], got["answered"]
    assert read() == ("missing_prerequisite", ["KC01", "KC02"], [], 2)
    only_the_second = (placement_first.PARTLY, [], ["KC01"], 1)
    assert read(mode="none") == only_the_second                      # the ablation reads its own run
    assert read(since_seq=second - 1) == only_the_second             # a consent epoch that began in between
    assert read(_without(evs, "lab:D1")) == only_the_second          # the first question was withdrawn
    assert outcome(agent)["groups"]["needs_practice"] == ["KC01", "KC02"]     # the record itself stays as it was


def test_the_planner_is_told_what_a_placement_is_and_whose_labels_it_rests_on(agent):
    lesson(agent)                                                    # after a lesson, not before the first one
    agent.act("start")
    solve(agent)
    agree(agent, "placement")
    walk(agent, LEARNERS["stops on the wrong node"])
    got = memory.build_context(agent.db, agent.alice.id)["context"]["placement"]
    assert got["at"] == facts(agent, "placement_ended")[0].occurred_at.date().isoformat()
    assert "not from a lesson" in got["about"] and "Do not tell the student" in got["about"]
    assert got["exit"] == "complete" and got["worth_checking"] == ["KC06"]
    # only D1 and D2 rest on the lab's own mapping here; every other skill on a proposal
    assert {"KC02", "KC03"}.isdisjoint(got["unreviewed"]) and {"KC06", "KC07", "KC11"} <= set(got["unreviewed"])
    assert set(got["unreviewed"]) | {"KC02", "KC03"} == {k for g in ("demonstrated", "needs_practice", "worth_checking")
                                                         for k in got[g]}


ALLOWED = {"labels"}                                                 # the buttons' words, not an answer key's


def test_no_view_ever_carries_what_was_right_or_what_an_answer_meant(agent):
    secrets = (PRIVATE_KEYS | {"error", "error_review", "errors", "skill", "skills", "mapping", "review", "groups", "log",
                               "rule", "missing", "route_step", "attempt", "oracle"}) - ALLOWED
    words = {o["error"] for it in placement_bank.items().values() for o in it.get("options") or [] if o.get("error")}
    n = 0

    def look(s):
        nonlocal n
        n += 1
        found = secrets & set(_keys(s.view))
        assert not found, found
        text = json.dumps(s.view)
        assert not [w for w in words if w in text] and "KC0" not in text and "pb1" not in text
    for i, name in enumerate(LEARNERS):
        u = User(email=f"v{i}@example.com", username=f"v{i}", password_hash="x")
        agent.db.add(u)
        agent.db.commit()
        agent.current["user"], agent.view = u, {}
        place(agent)
        look(agent)
        agent.act("help")
        look(agent)
        agent.act("continue")
        walk(agent, LEARNERS[name], each=look)
    assert n > 60


def test_a_body_that_claims_a_result_or_another_question_is_refused(agent):
    place(agent)
    agent.act("start")
    n = len(facts(agent))
    agent.act("submit", pick(agent), expect=422, passed=True)
    agent.act("submit", pick(agent), expect=422, groups={"demonstrated": ["KC12"]})
    agent.act("submit", pick(agent), expect=409, instance_id="ti_" + "0" * 24)
    agent.act("submit", {"kind": "choice", "option_id": "nope"}, expect=422)
    agent.act("help", expect=422)                                    # no hint on a question
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "placement",
                                                      "outcome": "complete"})
    assert r.status_code == 422 and len(facts(agent)) == n


# ── a typed question, and the teacher's page ──────────────────────────────────

def _ask(s, text):
    r = s.client.post(f"/api/teaching/runs/{s.view['run_id']}/questions",
                      json={"request_id": str(uuid.uuid4()), "revision": s.view["revision"], "text": text})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("how", ["first", "on"])
def test_help_typed_on_a_first_screen_gets_a_reply_and_not_an_error(agent, monkeypatch, how):
    """Before TA6.6 B this failed with a server error on the warm-up's first screen: help was
    looked for on a question that is not there yet."""
    monkeypatch.setattr(settings, "tutor_agent_placement", how)
    place(agent) if how == "first" else lesson(agent)
    out = _ask(agent, "I don't get it, help me please")
    assert out["reply"]["text"] == questions.REPLIES["example_first"] and out["view"]["screen"] == "welcome"
    assert facts(agent, "help_delivered") == []


def test_why_these_questions_and_help_on_one_of_them(agent):
    place(agent)
    agent.act("start")
    assert _ask(agent, "why this question?")["reply"]["text"] == questions.REPLIES["why_placement"]
    out = _ask(agent, "give me a hint, how do I solve this")
    assert out["reply"]["text"] == questions.REPLIES["placement_no_help"]
    assert out["view"]["screen"] == "task" and facts(agent, "help_delivered") == []
    asked = facts(agent, "question_asked")[-1]
    assert "text" not in asked.payload                               # its class, never the words


TYPED = {"how_to": "how do I answer this", "why_task": "why this question?", "content_help": "I am lost, help",
         "self_explanation": "I think it is 5", "other": "ok"}


def test_a_typed_question_gets_a_reply_that_fits_the_screen(agent):
    """No answer to a typed question may offer help that will not come ("I can show you one
    step"), say that there is no wrong answer, or send them to a board that nothing runs."""
    assert {c: questions.classify(t) for c, t in TYPED.items()} == {c: c for c in TYPED}
    say = questions.REPLIES

    def replies():
        return {c: _ask(agent, t)["reply"]["text"] for c, t in TYPED.items()}

    place(agent)
    assert replies() == {"how_to": say["placement_how"], "why_task": say["why_placement"],
                         "content_help": say["example_first"], "self_explanation": say["why_placement"],
                         "other": say["why_placement"]}
    agent.act("help")
    assert replies()["content_help"] == say["why_placement"]         # the example is on screen: there is no other help
    agent.act("continue")
    agent.act("start")
    assert replies() == {"how_to": questions.how_to(agent.view["task"]), "why_task": say["why_placement"],
                         **{c: say["placement_no_help"] for c in ("content_help", "self_explanation", "other")}}
    one(agent)
    agent.act("finish")
    assert set(replies().values()) == {placement_first.RESUME["placed"]}
    assert facts(agent, "help_delivered")[1:] == [] and len(facts(agent, "probe_answered")) == 1


def test_the_entry_card_claims_no_answers_when_there_are_none(agent):
    place(agent)
    agent.act("skip")
    card = agent.client.get("/api/teaching/status").json()["active_run"]["resume"]["text"]
    assert card == "Choose a unit on your learning path to start."
    assert _ask(agent, "what now")["reply"]["text"] == card


def test_the_teachers_page_says_what_happened_in_words(agent):
    place(agent)
    agent.act("help")
    agent.act("continue")
    walk(agent, {"D1": "wrong"}, stop_at="P01")
    agent.act("finish")
    lesson(agent)
    said = [teacher.fact_words(e, {}) for e in facts(agent) if e.kind in teacher.STUDENT_FACTS]
    assert said[0] == "opened the questions that find a starting point"
    assert "asked for the example before the first question" in said
    assert any("while finding a starting point (wrong)" in w for w in said) and not any("warm-up" in w for w in said)
    assert "stopped the questions that find a starting point" in said
    assert said[-1] == "chose Unit 1 (Change the front) on the map"
    row = agent.db.execute(select(TeachingDecision).order_by(TeachingDecision.created_at)).scalars().all()[1]
    d = teacher.decision_detail(agent.db, row.id)
    assert d["rule_says"] == teacher.RULE_WORDS["placement.route"] and d["goal"]["id"] == "KC01"
    p01 = next(r for r in agent.db.execute(select(TeachingDecision)).scalars() if r.executed["item_key"] == "pb:P01")
    detail = teacher.decision_detail(agent.db, p01.id)
    assert detail["goal"] is None and detail["record"]["audit"]["bank"] == "pb1"      # a proposed skill is never its goal
    assert p01.executed["basis"]["placement"] | {"attempt": None} == {
        "version": "place3", "bank": "pb1", "rules": "pr1", "attempt": None, "step": "front", "part": "first", "asked": 2}
    learner = agent.current["user"]
    other = User(email="n@example.com", username="n", password_hash="x")
    admin = User(email="t@example.com", username="teacher", password_hash="x", is_admin=True)
    agent.db.add_all([other, admin])
    agent.db.commit()
    agent.current["user"] = other
    place(agent)
    walk(agent, stop_at="D2")
    agent.current["user"] = admin
    (row,) = agent.client.get(f"/api/teaching/admin/students/{other.id}/runs").json()
    assert (row["plan"], row["done"]) == ("placement", 2)                             # its questions, not "0 done"
    (row,) = agent.client.get(f"/api/teaching/admin/students/{learner.id}/runs").json()
    assert (row["plan"], row["done"]) == ("game", 0)                                  # a lesson by now, none of its own yet


def test_a_deidentified_record_reads_the_same_and_names_nobody(agent, tmp_path):
    import teaching_tool
    place(agent, op="insertAtTail")
    agent.act("help")
    agent.act("continue")
    walk(agent, {"D1": "wrong"}, stop_at="P01")
    place(agent, restart=True)                                       # one attempt over two runs
    walk(agent, {"P04": "unsure"})
    page = agent.client.get("/api/teaching/me/placement").json()     # and the profile was on screen: a fact that names a place
    agent.post("/api/teaching/me/placement/shown", {"request_id": str(uuid.uuid4()), "receipt": page["receipt"]})
    shown_page = facts(agent, "profile_shown")[-1].payload
    assert shown_page["suggestion"] == page["suggestion"]["ref"] and re.fullmatch(r"rc_[0-9a-f]{24}", shown_page["receipt"])
    choose(agent, "insertAtHead", receipt=agent.client.get("/api/teaching/me/path").json()["receipt"])
    out = tmp_path / "student.json"
    teaching_tool.fixture(agent.db, "alice@example.com", out)
    raw = out.read_text(encoding="utf-8")
    assert '"rc_0001"' in raw and shown_page["receipt"][3:] not in raw            # the pages it names, by another name
    assert not re.search(r"\b[a-z]{2}_[0-9a-f]{24}\b", raw) and "alice" not in raw and agent.alice.id not in raw
    assert run_of(agent).course_session_id not in raw and '"gs_0001"' in raw      # the lesson's course session neither
    evs = json.loads(raw)
    (mine,), (theirs,) = attempts(agent), placement_first.attempts(evs)
    assert (theirs["id"], theirs["runs"]) == ("pa_0001", ["tr_0001", "tr_0002"])
    for k in ("version", "bank", "rules", "status", "preferred", "unit"):
        assert theirs[k] == mine[k], k
    # each question still names its own showing, by the name that showing has in the export
    shown = [e["instance_id"] for e in evs if e["kind"] == "probe_answered"]
    assert [q["instance"] for q in theirs["log"]] == shown == [q["instance"] for q in theirs["outcome"]["log"]]
    assert len(set(shown)) == len(shown) and all(re.fullmatch(r"ti_\d{4}", i) for i in shown)

    def told(a):
        out = {k: v for k, v in a["outcome"].items() if k not in ("attempt", "examples", "log")}
        return out, [[{k: v for k, v in q.items() if k != "instance"} for q in log] for log in (a["log"], a["outcome"]["log"])]
    assert told(theirs) == told(mine)
    assert placement_first.observed(evs) == placement_first.observed([projection.as_event(e) for e in facts(agent)])


def test_every_refusal_and_line_is_the_reviewed_text(agent):
    texts = {t for _, _, t in placement_first.texts()}
    for screen in ("starting_point", "starting_question", "starting_example", "starting_end"):
        assert turns.LINES[screen][1] == ""                          # the words live in one place, placement_first
    place(agent)
    assert agent.view["teacher_turn"]["text"] in texts and agent.view["teacher_turn"]["title"] in texts
    assert set(agent.view["placement"]["labels"].values()) <= texts
    walk(agent, LEARNERS["cannot read arrows"])
    assert agent.view["teacher_turn"]["text"] in texts and agent.view["teacher_turn"]["title"] in texts


def test_the_assignment_is_made_once_and_stamped_before_the_first_question(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    place(agent)
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    walk(agent)
    lesson(agent)
    row = agent.db.execute(select(TeachingAssignment)).scalar_one()
    assert row.policy == run_of(agent).assigned_policy == "agent_memory"


def test_every_question_shown_keeps_its_own_key_and_version(agent):
    place(agent)
    walk(agent)
    rows = list(agent.db.execute(select(TeachingInstance)).scalars())
    assert {r.bank_version for r in rows if r.item_key.startswith("pb:")} == {"pb1"}
    assert {r.bank_version for r in rows if r.item_key.startswith("lab:")} == {"tb1"}
    for r in rows:
        assert r.skill_map_version is None or r.item_key.startswith("lab:")
        assert r.private_grading["placement"]["rules"] == "pr1" and r.private_grading["placement"]["step"]
    for e in facts(agent, "probe_answered"):
        p = e.payload
        assert p["route_step"] and p["item_version"] and p["bank_version"] in ("pb1", "tb1")
    assert not list(agent.db.execute(select(LearningEvidence).where(LearningEvidence.target_id.like("pb:%"))).scalars())
    assert engine.VERSION == "pr1" and agent.db.execute(
        select(func.count()).select_from(TeachingEvent).where(TeachingEvent.kind == "answer_graded")).scalar() == 0

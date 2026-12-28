"""TA6.6 Phases E to H: what four independent reviews found on December 26 (research, teaching,
the learner's side, the code), each as a test that fails on the code they read."""
import copy
import json
import re
from pathlib import Path

import pytest
from sqlalchemy import update

from app.config import settings
from app.models.teaching import LearnerProfile, LearningEvidence, TeachingRun
from app.services.teaching import assign, decisions, next_record, next_step, orchestrator as orch, pathway, projection, teacher_path

from path_walk import (agree, facts, helped, miss, on_screen, onward, place, reads_the_record, right, rows, suggested, switch_on,
                       the_map, walk)
from test_teaching_events import _inst, agent  # noqa: F401  (fixture)
from test_teaching_lesson_b import ask
from test_teaching_path_follow import first_question, lesson, record, s, to_result  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)

VIEWS = json.loads((Path(__file__).parent / "fixtures" / "teaching" / "ta66_path_views.json").read_text(encoding="utf-8"))


def run_of(s) -> TeachingRun:
    s.db.expire_all()
    return s.db.get(TeachingRun, s.view["run_id"])


def profile_of(s) -> LearnerProfile:
    return s.db.query(LearnerProfile).filter_by(user_id=s.current["user"].id).one()


# ── a record from before ──────────────────────────────────────────────────────

def test_a_record_of_an_earlier_version_is_read_whole_by_a_page_that_only_reads(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    before, _ = record(s)
    p = profile_of(s)
    p.state_version, p.projected_seq = "proj1/kc-v1", 3                          # as TA6.5 left it
    s.db.commit()
    now, table = record(s)
    assert now.log == before.log and now.seen == before.seen and any(x.follow for x in table.values())
    the_map(s)
    assert profile_of(s).state_version == "proj1/kc-v1"                          # reading writes nothing


def test_facts_the_row_does_not_hold_yet_are_read_too(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    p = profile_of(s)
    held = copy.deepcopy(projection.state_of(p))
    to_result(s)
    now = projection.up_to_date(s.db, profile_of(s))
    p = profile_of(s)
    p.kc_states, p.misconception_states, p.projected_seq = held["kcs"], held["misconceptions"], held["last_seq"]
    p.recent_exposures = {k: held[k] for k in ("exposures", "items", "taught", "unmapped", "invalid", "told", "log", "whole", "plan", "firsts", "adds_up")}
    s.db.commit()
    assert projection.normalized(projection.up_to_date(s.db, profile_of(s))) == projection.normalized(now)


# ── a check is always announced, and always a check ───────────────────────────

def test_the_other_way_on_is_no_check_any_more_once_it_was_explained_in_another_tab(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    run = run_of(s)
    st = copy.deepcopy(run.state)
    check = next(c for c in pathway.lesson(s.db, run, st, orch.course.rule_next(s.db, run, st)).cards if c["for"] == "check")
    st["next"]["other"] = check                                                  # the button that starts it is on the page
    run.state = st
    s.db.commit()
    monkeypatch.setattr(pathway, "still", lambda *a, **k: False)                 # ... and what it asks was just read about
    s.view = s.client.get(f"/api/teaching/runs/{run.id}").json()
    move(s, "instead")
    assert s.view["screen"] == "task" and on_screen(s)[1] == "practice" and "help" in s.view["actions"]


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_check_is_never_opened_without_a_word_before_it(s, monkeypatch, policy):
    """Group B's learner presses Next before the planner has answered, and nothing was said yet."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    move(s, "help")
    if s.view["screen"] == "help":
        move(s, "continue")
    if policy == "agent_memory":
        s.hold()
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    said = s.view["advice"]
    move(s, "next")
    if policy == "rule":
        assert said["kind"] == "check" and on_screen(s)[1] == "challenge"
    else:
        assert said["waiting"] and on_screen(s)[1] == "practice"
        ran = rows(s, kind="between")[-1]
        assert (ran.executor, ran.fallback_reason, ran.executed["rule"]) == ("rule", "not_ready", "path.unannounced")
        step = teacher_path.read(s.db, s.current["user"].id)["steps"][-1]
        assert step["ran"]["on_page"] is False                                   # she had no line there to read


# ── nothing about a question on the page before it opens ──────────────────────

def test_no_page_names_the_skill_or_the_line_a_check_asks_about():
    views = {k: {x: v for x, v in view.items() if x != "milestones"} for k, view in VIEWS["views"].items()}     # a milestone names its skill by id, for the page's own use
    text = json.dumps({"views": views, "path": VIEWS["path"], "refused": VIEWS["refused"]})
    assert not re.findall(r"KC\d\d|cand-[a-z]+", text)
    assert re.search(r'"card": "c-[0-9a-f]{16}"', text)


def test_the_other_things_to_do_are_on_the_page_when_mira_names_them():
    said = VIEWS["views"]["advice:leave"]["advice"]
    assert "choose another unit" in said["text"] and said["leave"] == {"do": "map", "label": "Choose another unit"}


# ── two things at once ────────────────────────────────────────────────────────

@pytest.mark.parametrize("how", ["pause", "question"])
def test_advice_that_arrives_as_the_learner_moves_is_kept(s, monkeypatch, how):
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule" if how == "pause" else "agent_memory")
    s.fake.answer = reads_the_record
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    real, late = orch._bump, []

    def bump(db, run, revision, new):
        if not late:                                                             # the planner's answer commits just before this request
            late.append(copy.deepcopy(run.state))
            newer = copy.deepcopy(run.state)
            newer["next"]["advice"]["text"], newer["said_ready"] = "Decided a moment ago.", True
            db.execute(update(TeachingRun).where(TeachingRun.id == run.id).values(state=newer))
            db.commit()
            run.state = late[0]
        return real(db, run, revision, new)
    monkeypatch.setattr(orch, "_bump", bump)
    if how == "pause":
        move(s, "pause")
    else:
        ask(s, "why does head move here?")
    assert late
    st = run_of(s).state
    assert st["next"]["advice"]["text"] == "Decided a moment ago." and st["said_ready"] is True


def test_advice_does_not_outlive_its_question_when_the_switch_goes_off_and_on(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    old = s.view["advice"]["text"]
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    move(s, "next")
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    monkeypatch.setattr(settings, "tutor_agent_path", "on")
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    assert s.view["screen"] == "result" and s.view.get("advice") is None and "instead" not in s.view["actions"], old


def test_advice_that_waited_behind_a_new_question_type_was_not_said(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtHead:fill_blank")
    for _ in range(8):
        right(s)
        if "advance" in s.view["actions"]:
            break
        onward(s)
    assert "advance" in s.view["actions"] and s.view.get("advice") is None
    run = run_of(s)
    st = copy.deepcopy(run.state)
    st["said_ready"], st["next"]["said"] = True, {"said_ready": False, "said_enough": False}
    run.state = st
    s.db.commit()
    move(s, "advance")
    after = run_of(s).state
    assert not after["said_ready"] or after["next"]["card"]["for"] == "move_on"


# ── who is asked ──────────────────────────────────────────────────────────────

def test_a_learner_who_came_to_group_b_since_their_last_lesson_asks_nobody_from_the_map(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    to_result(s)
    move(s, "end") if "end" in s.view["actions"] else None
    assign.reassign(s.db, s.current["user"].id, "singly", "agent_practice", "agent_memory", by="test", reason="test")
    s.db.commit()
    page = the_map(s)
    assert page["next"]["ask"] is False and page["suggestion"]


def test_a_typed_question_about_this_exercise_gets_its_hint_in_every_group(s, monkeypatch):
    """Group A had a general reply where Group B's fallback gave the step's hint."""
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    out = ask(s, "why does head point there?")
    assert s.view["screen"] in ("task", "help") and facts(s, "help_delivered")
    assert out["reply"]["text"]
    n = len(facts(s, "help_delivered"))
    ask(s, "I am tired")                                                         # names nothing on the board
    assert len(facts(s, "help_delivered")) == n


# ── what counts as one's own ──────────────────────────────────────────────────

def test_an_explanation_after_the_question_postpones_the_check_on_its_skills(s, monkeypatch):
    """Mira's own words about a finished question may explain anything it asked about."""
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    run, inst = run_of(s), _inst(s)
    kc = rows(s, kind="between")[-1].executed["basis"]["path"]["skill"]
    before = next_record.read(s.db, s.current["user"].id)
    assert not next_step.told(before, kc)
    f = orch.ev.Facts(s.db, run, run.revision, request_id="r-explained-1")
    orch._explained_after(orch.Move(s.db, run, copy.deepcopy(run.state), inst, f, None), inst, "explanation", None)
    orch._project(s.db, f)
    s.db.commit()
    rec, table = record(s)
    assert next_step.told(rec, kc)
    assert table[kc].follow is None or next_step.checks(rec, table[kc].follow, table) == ([], "wait")
    assert not pathway.still(s.db, run, dict(rows(s, kind="between")[-1].executed["basis"]["path"], target="pick"))


# ── what the teacher reads ────────────────────────────────────────────────────

def test_an_answer_read_again_later_is_told_as_it_is_read_now(s, monkeypatch):
    """The profile was on screen before the answer, and that was confirmed only after it. The stored
    row still says "on their own": rows are never rewritten."""
    first_question(monkeypatch, "op:insertAtTail:fill_blank")
    place(s)
    walk(s, {"P04": "stops_on_the_target"})
    page = s.client.get("/api/teaching/me/placement").json()                     # tells about where to stop (KC06)
    agree(s, op="insertAtTail")
    move(s, "start")
    right(s)

    def told():
        [k] = [k for k in teacher_path.read(s.db, s.current["user"].id)["skills"] if k["id"] == "KC06"]
        return [a["on_their_own"] for a in k["answers"]], [a["why_not"] for a in k["answers"]]
    assert told()[0] == [True]
    r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": "r-shown-late", "receipt": page["receipt"]})
    assert r.status_code == 200
    alone, why = told()
    assert alone == [False] and "profile" in why[0]
    kept = s.db.query(LearningEvidence).filter_by(user_id=s.current["user"].id, kc_id="KC06", is_primary=True).all()
    assert "independent_correct" in {r.classification for r in kept}


def test_a_step_that_was_made_again_after_a_level_choice_is_no_step_the_learner_left(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtHead:fill_blank")
    for _ in range(8):
        right(s)
        if "advance" in s.view["actions"]:
            break
        onward(s)
    move(s, "advance")
    says = [x["learner"]["says"] for x in teacher_path.read(s.db, s.current["user"].id)["steps"] if x["learner"]]
    assert "chose another question type, so this step was made again" in says and teacher_path.LEFT_BEFORE not in says


def test_a_decision_keeps_what_it_was_made_from(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    row = rows(s, kind="between")[-1]
    read = row.rule_proposal["basis"]["read"]
    assert read["unit"] == "front" and read["states"] and read["next_op"] and read["at"]
    assert {"choice", "projection", "assessment", "unit_bank", "rules"} <= set(row.versions)


def test_the_planner_is_not_said_to_have_read_a_row_it_was_not_sent(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    row = next(r for r in reversed(rows(s, kind="between")) if r.input)
    assert set(decisions.full_input(row)["trace"]["skills"]) == {r["id"] for r in row.input["skills"]}

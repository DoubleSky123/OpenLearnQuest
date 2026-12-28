"""What came after a difficulty, counted (outcomes.py, TA6.6 section 8): made-up learners through
the real routes. What was not seen is never counted as wrong, and nothing is written."""
from datetime import timedelta

import pytest

from app.models.teaching import LearnerProfile, TeachingEvent
from app.services.teaching import assessment, next_record, next_step, outcomes
from app.services.teaching import events as ev

from path_walk import agree, facts, helped, miss, on_screen, place, right, walk
from test_teaching_events import _inst, agent  # noqa: F401  (fixture)
from test_teaching_path_follow import first_question, lesson, s, to_result  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)


def report(s, since=None):
    s.db.expire_all()
    return outcomes.report(s.db, s.db.query(LearnerProfile).order_by(LearnerProfile.user_id).all(), since)


@pytest.fixture()
def clock(monkeypatch):
    """Every fact a known time after the one before it."""
    at = {"now": ev.now(), "step": 20}

    def now():
        at["now"] += timedelta(seconds=at["step"])
        return at["now"]
    monkeypatch.setattr(ev, "now", now)
    return at


def test_a_mistake_is_followed_to_the_first_right_answer_in_another_question(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    before = s.db.query(TeachingEvent).count()
    g = report(s)["groups"]["rule"]
    assert g["difficulties"] >= 1 and g["success"]["reached"] == 0
    assert set(g["next_alone"]) == {"not_seen"} and "wrong" not in g["new_place"]           # nothing later: not a failure
    assert g["success"]["questions"] is None and s.db.query(TeachingEvent).count() == before
    kc = outcomes.difficulties(outcomes._Learner(s.db, s.db.query(LearnerProfile).one()))[0]["skill"]

    move(s, "next")                                                              # Mira's check on that same skill
    assert on_screen(s)[2]["skill"] == kc
    right(s)
    who = outcomes._Learner(s.db, s.db.query(LearnerProfile).one())
    d = next(x for x in outcomes.difficulties(who) if x["skill"] == kc)
    assert (d["began"], d["next_alone"], d["questions"]) == ("missed", "right", 1) and d["seconds"] > 0
    assert d["policy"] == "rule" and d["planner_seconds"] == 0


def test_what_was_left_open_is_counted_by_the_rule_mira_goes_by(s, monkeypatch):
    """Right on their own once ends a difficulty here. After a mistake Mira's next steps ask for more, so the
    need is still open then, as it is on her cards."""
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    kc = outcomes.difficulties(outcomes._Learner(s.db, s.db.query(LearnerProfile).one()))[0]["skill"]
    move(s, "next")
    right(s)

    def now():
        s.db.expire_all()
        who = outcomes._Learner(s.db, s.db.query(LearnerProfile).one())
        mine = next_record.read(s.db, s.db.query(LearnerProfile).one().user_id)
        assert {x["skill"] for x in outcomes.needs(who) if x["end"] == "open"} == {k for k, x in next_step.skills(mine).items() if x.follow}
        return next(x["end"] for x in outcomes.needs(who) if x["skill"] == kc), next(d["next_alone"] for d in outcomes.difficulties(who) if d["skill"] == kc)
    assert now() == ("open", "right")
    g = report(s)["groups"]["rule"]["needs"]
    assert g["opened"] == g["closed"] + g["settled"] + g["open"] and g["open"] >= 1
    assert any("still open" in ln for ln in outcomes.lines(report(s)))
    for _ in range(6):                                                           # until Mira's checks have closed it
        if now()[0] != "open":
            break
        if "stay" in s.view["actions"]:
            move(s, "stay")
        move(s, "next")
        right(s)
    assert now()[0] == "closed"


def test_an_answer_after_help_is_a_difficulty_and_help_is_counted_by_question(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    helped(s)
    g = report(s)["groups"]["rule"]
    assert g["began"].get("helped") and g["help"] == {"with_help": 1, "asked_for": 1, "of": 1}


def test_a_break_is_not_work(s, monkeypatch, clock):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    clock["now"] += timedelta(hours=5)                                           # they come back in the evening
    move(s, "next")
    right(s)
    done = [d for d in outcomes.difficulties(outcomes._Learner(s.db, s.db.query(LearnerProfile).one())) if d["seconds"] is not None]
    assert done and all(outcomes.IDLE_S <= d["seconds"] < 3600 for d in done)


def test_a_withdrawn_question_is_in_none_of_it(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtTail:fill_blank")
    miss(s)
    to_result(s)
    assert report(s)["groups"]["rule"]["difficulties"]
    assessment.invalidate(s.db, [_inst(s).id], reason="the board was wrong", by="teacher")
    s.db.commit()
    assert not report(s)["groups"].get("rule", {"difficulties": 0})["difficulties"]


def test_a_skill_asked_again_after_a_week_is_kept_apart_from_one_that_was_not(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtTail:fill_blank")
    right(s)
    g = report(s)["groups"]["rule"]
    assert set(g["retention"]) == {"not_seen"}
    now = ev.now()
    monkeypatch.setattr(ev, "now", lambda: now + timedelta(days=8))
    first_question(monkeypatch, "op:insertAtTail:find_bug")
    agree(s, op="insertAtHead")
    move(s, "start")
    right(s)
    assert report(s)["groups"]["rule"]["retention"].get("right")


def test_groups_and_who_chose_are_kept_apart_and_no_learner_is_named(s, monkeypatch):
    from app.config import settings
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    miss(s)
    to_result(s)
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    s.current["user"] = s.bob
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    miss(s)
    to_result(s)
    rep = report(s)
    assert set(rep["groups"]) == {"rule", "agent_memory"}
    assert rep["groups"]["agent_memory"]["made_by"].get("fake") and "fake" not in rep["groups"]["rule"]["made_by"]
    said = "\n".join(outcomes.lines(rep))
    assert "a made-up model" in said and "no comparison of the groups" in said
    assert not any(x and x in said for u in (s.alice, s.bob) for x in (u.email, u.username, u.id))
    assert facts(s)                                                              # the record itself is as it was

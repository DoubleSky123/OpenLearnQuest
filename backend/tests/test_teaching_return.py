"""TA6.5 phase D: a student coming back (spec section 8, "Returning learner").

Resuming an unfinished lesson is the same run on the same screen (the entry card says
where they were). A new lesson after an earlier one opens on the unit's welcome; only
the memory group (agent_memory, while its planner decides) also hears how the last
lesson went, two counts from its record. Group A, the no-memory group and shadow mode
get the unit's welcome alone, as does anyone with nothing to count.
"""
import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import TeachingEvent
from app.services import curriculum
from app.services.teaching import baseline, turns

from test_teaching_events import _inst, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson, solve
from test_teaching_planner import move, tutor  # noqa: F401  (tutor is a fixture: the fake model)

UNIT_1 = baseline.lesson_welcome(curriculum.UNITS[0])[1]


def go_on(s):
    """Next question (a newly open question type is chosen first, as in the game: stay)."""
    if "stay" in s.view["actions"]:
        s.act("stay")
    s.act("next")


def two_questions_then_a_new_lesson(s, wrong_first=False):
    lesson(s)
    s.act("start")
    if wrong_first:                                                     # Group B: Mira decides (202)
        move(s, "submit", answer(s, right=False))
    solve(s)
    go_on(s)
    solve(s)
    lesson(s, restart=True)
    return s.view["teacher_turn"]["text"]


@pytest.mark.parametrize("policy,mode", [("rule", "on"), ("agent", "on"), ("agent_memory", "shadow")])
def test_group_a_the_no_memory_group_and_shadow_get_the_units_welcome_alone(tutor, monkeypatch, policy, mode):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    monkeypatch.setattr(settings, "tutor_agent_mode", mode)
    assert two_questions_then_a_new_lesson(tutor) == UNIT_1


def test_the_memory_group_hears_how_the_last_lesson_went(tutor):
    assert two_questions_then_a_new_lesson(tutor) == (
        "Last lesson: 2 questions, 2 of them right on your own on the first try. " + UNIT_1)


def test_the_counts_come_from_the_record(tutor):
    text = two_questions_then_a_new_lesson(tutor, wrong_first=True)
    assert text == "Last lesson: 2 questions, 1 of them right on your own on the first try. " + UNIT_1


def test_the_memory_group_with_nothing_to_count_gets_the_units_welcome(tutor, monkeypatch):
    lesson(tutor)
    assert tutor.view["teacher_turn"]["text"] == UNIT_1                 # a first lesson
    lesson(tutor, restart=True)                                         # an earlier one with no question done
    assert tutor.view["teacher_turn"]["text"] == UNIT_1


def test_with_the_model_switched_off_the_memory_group_sees_what_group_a_sees(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    assert two_questions_then_a_new_lesson(tutor) == UNIT_1


def test_resuming_is_the_same_lesson_on_the_same_screen(agent):
    lesson(agent)
    agent.act("start")
    solve(agent)
    go_on(agent)
    before = agent.view
    lesson(agent)                                                        # the unit card again
    assert (agent.view["run_id"], agent.view["revision"], agent.view["screen"]) == (
        before["run_id"], before["revision"], before["screen"])
    assert agent.view["task"]["instance_id"] == before["task"]["instance_id"]
    status = agent.client.get("/api/teaching/status").json()["active_run"]
    assert status["resume"]["text"] == f"You were working on: {before['task']['title']}. 1 question done so far."
    assert status["lesson"]["operation"] == "insertAtHead"


def test_a_new_lesson_keeps_what_was_seen_before(agent):
    lesson(agent)
    agent.act("start")
    first = _inst(agent)
    solve(agent)
    lesson(agent, restart=True)
    agent.act("start")
    later = _inst(agent)
    issued = agent.db.execute(select(TeachingEvent).where(TeachingEvent.instance_id == later.id,
                                                          TeachingEvent.kind == "item_issued")).scalar_one()
    if later.exposure_key == first.exposure_key:                         # the same question kind again
        assert any(n > 0 for n in issued.payload["prior_exposures"].values())


def test_the_line_has_one_form_per_count():
    assert turns.welcome_back(0, 0) is None
    assert turns.welcome_back(1, 0) == "Last lesson: 1 question."
    assert turns.welcome_back(1, 1) == "Last lesson: 1 question, right on your own on the first try."
    assert turns.welcome_back(3, 0) == "Last lesson: 3 questions."
    assert turns.welcome_back(3, 1) == "Last lesson: 3 questions, 1 of them right on your own on the first try."

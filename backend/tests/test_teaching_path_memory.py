"""Does what a learner did before reach Group B's planner, and can it change what comes next (TA6.6
Phases E and F)? teaching_memory_compare.py: two learners who do the same thing now on the same
question and differ in one earlier thing, under the rule, the planner with memory and the planner
without. The planner here is a fixed stand-in that reads only what a model would be sent: this
says nothing about what a real model would choose."""
import pytest

import teaching_memory_compare as tmc


@pytest.fixture(scope="module")
def data():
    return tmc.compare()                                 # it refuses a pair whose question now differs


MISSED, RIGHT, AGAIN = tmc.PAIRS


def test_the_planner_with_memory_is_sent_the_earlier_lesson_and_the_one_without_is_not(data):
    for name, pair in data.items():
        with_, without = pair["policies"]["agent_memory"], pair["policies"]["agent"]
        assert "skills" in with_["sent_differs_in"] and "profile" in with_["sent_differs_in"], name
        assert without["sent_differs_in"] == [] and without["same_history_sent"], name       # the whole message, word for word
        assert pair["policies"]["rule"]["same_history_sent"] is None                         # there is no planner to send it to
        assert with_["first"]["sources"] == "all_runs" and without["first"]["sources"] == "this_run"


def test_a_different_history_changes_the_exercise_only_where_it_is_read(data):
    """Missed again after a mistake two days ago: a smaller exercise. The same miss for the first
    time: another one of the usual size. Without memory both get the same."""
    p = data[MISSED]["policies"]
    for policy in ("rule", "agent_memory"):
        one, two = p[policy]["first"], p[policy]["second"]
        assert (one["chose"]["skill"], two["chose"]["skill"]) == ("KC12", "KC12")
        assert (one["chose"]["level"], two["chose"]["level"]) == (1, 2) and one["told"] != two["told"], policy
    assert p["agent"]["same_choice"]
    p = data[AGAIN]["policies"]
    for policy in ("rule", "agent_memory"):
        assert (p[policy]["first"]["chose"]["for"], p[policy]["first"]["chose"]["skill"]) == ("check", "KC07"), policy
        assert not p[policy]["same_choice"]
    assert p["rule"]["second"]["chose"]["for"] == "continue"
    assert p["agent"]["same_choice"] and p["agent"]["first"]["chose"]["for"] == "continue"


def test_what_was_chosen_is_what_is_on_screen_and_the_rule_asks_nobody(data):
    for pair in data.values():
        for policy, r in pair["policies"].items():
            for side in ("first", "second"):
                assert r[side]["as_named"] is not False
                assert (r[side]["planner_asked"] == 0) is (policy == "rule")
                assert r[side]["source"] in (("rule",) if policy == "rule" else ("stand_in", "learner"))


def test_the_report_says_what_it_cannot_show(data):
    text = tmc.report(data)
    assert "nothing about what a real model would choose, or about learning" in text and "the table says so" in text
    named = [x["as_named"] for p in data.values() for r in p["policies"].values() for x in (r["first"], r["second"])]
    assert f"named one exercise in {len(named) - named.count(None)} of {len(named)} runs" in text and False not in named

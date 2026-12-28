"""Can an operation that is done also be checked, by nothing but the normal way through the lessons
(TA6.6)? Made-up learners who only press the main button, in all five units. A learner's page once
said "mastered" for an operation whose check could never be reached: these walks end only when
every operation is done AND verified by the rubric, from first tries without help."""
from collections import Counter
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import LearningEvidence, TeachingEvent, TeachingInstance
from app.services.teaching import assessment, check_bank, events as ev

from follow_walk import follow, standing
from path_walk import helped, miss, on_screen, place, right, suggested, switch_on, the_map, walk
from test_teaching_events import agent  # noqa: F401  (fixture)
from test_teaching_planner import tutor  # noqa: F401  (fixture)

HOURS = 2.2                       # between two questions: a course over some weeks, inside the rubric's 30 days


@pytest.fixture()
def s(tutor, monkeypatch):
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    clock = {"n": 0}
    began = ev.now()
    monkeypatch.setattr(ev, "now", lambda: began + timedelta(hours=HOURS * clock["n"]))
    tutor.clock = clock
    return tutor


def _always_right(seen):
    return lambda s, n, item, purpose: right(s)


def _first_try_wrong(seen):
    """Every question with hints is missed the first time it is met."""
    def answer(s, n, item, purpose):
        if purpose in ("practice", "review") and item not in seen:
            seen.add(item)
            miss(s)
        right(s)
    return answer


def _first_try_with_a_hint(seen):
    def answer(s, n, item, purpose):
        if purpose in ("practice", "review") and item not in seen:
            seen.add(item)
            helped(s)
        else:
            right(s)
    return answer


def _checks_go_wrong(seen):
    """The first twelve checks are missed."""
    def answer(s, n, item, purpose):
        if purpose not in ("practice", "review") and item not in seen and len(seen) < 12:
            seen.add(item)
            miss(s)
        else:
            right(s)
    return answer


@pytest.mark.parametrize("learner, most", [(_always_right, 70), (_first_try_wrong, 170), (_first_try_with_a_hint, 120), (_checks_go_wrong, 100)])
def test_every_operation_can_be_done_and_checked_by_the_main_button_alone(s, learner, most):
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    suggested(s)
    answer = learner(set())

    def step(s, n, item, purpose):
        s.clock["n"] = n
        assert purpose in ("practice", "review") or "help" not in s.view["actions"], "a check offers no hints"
        assert not check_bank.is_own(item) or purpose not in ("practice", "review"), item
        answer(s, n, item, purpose)
    out = follow(s, lambda s: all(done and word == "verified" for done, word in standing(s).values()), most=most, answer=step)
    left = {op: x for op, x in standing(s).items() if x != (True, "verified")}
    assert not left, (len(out), left)

    # what it rests on: first tries on their own, each question once
    user = s.current["user"]
    j = assessment.current(s.db, user.id)["judgements"]
    used = {x for op in standing(s) for x in j[f"op:{op}"]["accepted_ids"]}
    rows = {e.id: e for e in s.db.execute(select(LearningEvidence).where(LearningEvidence.user_id == user.id)).scalars()}
    whole = {x.split(":", 1)[1] for x in used if x.startswith("instance:")}
    used = {x for x in used if x.startswith("le_")}
    assert used and used <= set(rows)
    odd = [(r.classification, r.eligible, r.support_before) for x in used
           if (r := rows[x]).classification != "independent_correct" or not r.eligible or r.support_before]
    assert not odd, odd[:3]
    facts = list(s.db.execute(select(TeachingEvent).where(TeachingEvent.user_id == user.id).order_by(TeachingEvent.seq)).scalars())
    helped_ = {e.instance_id for e in facts if e.kind == "help_shown"}
    wrong = {e.instance_id for e in facts if e.kind == "answer_graded" and e.payload["outcome"] == "wrong"}
    assert not whole & (helped_ | wrong), "the whole operation counts only when it was right at once and without help"
    checks = Counter(i.item_key for i in s.db.execute(select(TeachingInstance).where(
        TeachingInstance.user_id == user.id, TeachingInstance.issued_at.isnot(None))).scalars() if check_bank.is_own(i.item_key))
    assert checks and max(checks.values()) == 1, "a question of the check bank is asked once"
    gaps = [e for e in facts if e.kind == "fallback_used" and e.payload.get("reason") == "bank_gap"]
    assert not gaps

    page = the_map(s)
    assert all(u["progress"]["state"] == "done" for u in page["units"])
    assert all(o["verified"] for u in page["units"] for o in u["operations"])


def test_a_basic_missed_at_the_start_can_be_checked_too(s):
    """Reading an arrow and moving a pointer: no operation shows them alone. Whoever missed them at the
    start practises them, meets new questions about them once an operation is done, and reads it."""
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    suggested(s)
    user = s.current["user"]
    basics = ("KC01", "KC02", "KC04")

    def word():
        s.db.expire_all()
        j = assessment.current(s.db, user.id)["judgements"]
        return {kc: j[kc]["result"] for kc in basics}
    asked = []

    def step(s, n, item, purpose):
        s.clock["n"] = n
        if item in {k for keys in check_bank.basics().values() for k in keys}:
            asked.append(item)
            assert purpose not in ("practice", "review") and "help" not in s.view["actions"]
        right(s)
    follow(s, lambda s: all(w == "verified" for w in word().values()), most=60, answer=step)
    assert set(word().values()) == {"verified"}, (word(), asked)
    assert asked and max(Counter(asked).values()) == 1


def test_practice_that_can_check_nothing_is_not_suggested_for_ever(s):
    """No new question is left for a skill, and it came right in practice since: the map goes on."""
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    suggested(s)
    seen, again = set(), Counter()

    def step(s, n, item, purpose):
        s.clock["n"] = n
        card = on_screen(s)[2] or {}
        if card.get("reason") == "no_new_question":
            again[item, card.get("target")] += 1
        if purpose in ("practice", "review"):
            if item not in seen:
                seen.add(item)
                miss(s)
            right(s)
        else:
            miss(s)                                        # every single check goes wrong
    follow(s, lambda s: False, most=60, answer=step)
    assert not again or max(again.values()) <= 3, again

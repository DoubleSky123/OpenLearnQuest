"""TA6.6 Phases E to G, the pure part: what comes next, and why (next_step.py, follow_ups.py,
next_rules.py, unit_bank.py). Hand-made facts of synthetic learners, no database and no model.

The rule is Group A's. Group B's planner picks from the same list, so what is refused here can be
picked by nobody. What any of this does for a real learner is not known from these tests."""
import dataclasses
import json
import random
from datetime import timedelta

import pytest

from app.services import curriculum
from app.services.teaching import assessment, catalog, follow_ups, next_rules, next_step as n, tasks, unit_bank
from app.services.teaching import placement_report as report

from next_records import Learner, found, placed, said

KC = {k: v["name"] for k, v in catalog.kcs().items()}


def first(rec):
    return n.on_map(rec)[0]


def closed(inst, how="corrected", extra=None):
    return {"instance": inst, "how": how, "purpose": "practice", "extra": extra}


def lesson(s, course, finished=(), *, purpose="practice", **kw):
    rec = s.record()
    here = n.Lesson(s.unit, s.run, n.of_course(course, s.unit, n.skills(rec), purpose=purpose, intra=2), finished=tuple(finished), **kw)
    return rec, n.in_lesson(rec, here)


def open_skill(s, kc):
    return follow_ups.outstanding(s.record().log).get(kc)


# ── the files ──────────────────────────────────────────────────────────────────

def test_the_rules_and_the_questions_hold_together():
    assert next_rules.check() == []
    assert unit_bank.check() == []


def test_the_rules_say_they_are_drafts_and_what_waits_for_the_teacher():
    r = next_rules.load()
    assert r["status"] == "draft" and r["reviewed_by"] is None and len(r["waits_for_the_teacher"]) >= 8


def test_no_sentence_for_a_learner_judges_the_person():
    import re
    bad = re.compile(r"master|\bfail|\bweak|\bpoor|\bscore|%|misconception|KC\d|\byou are\b", re.I)
    said_ = [(k, t) for _, k, t in next_rules.texts() if not k.startswith("next:mistake")]
    assert not [(k, t) for k, t in said_ if bad.search(t)]


# ── on the map: what the starting point leads to ───────────────────────────────

def test_a_beginner_and_a_strong_learner_begin_with_different_exercises():
    weak, able = first(placed({"D1": "wrong", "D1a": "wrong"})), first(placed())
    assert (weak["for"], weak["unit"], weak["skill"], weak["help"]) == ("practice", "front", "KC01", True)
    assert (able["for"], able["unit"], able["skill"], able["help"], able["intra"]) == ("check", "compose", "KC12", False, 3)


def test_nothing_on_record_suggests_nothing():
    assert n.on_map(Learner().record()) == []


def test_an_early_stop_suggests_unit_1_and_claims_nothing():
    rec = placed(stop_after=1)
    c = first(rec)
    assert (c["for"], c["unit"]) == ("continue", "front")
    left = n.remaining(rec, "front")
    assert left["not_seen"] == ["KC04", "KC07", "KC08", "KC09"]        # nothing looked at is said to be known


def test_a_predecessor_error_leads_to_where_to_stop_in_that_very_operation():
    """The brief's second scenario: walking is right, standing on the wrong node is not."""
    cards = n.on_map(placed({"P04": "wrong"}))
    assert {(c["unit"], c["operation"], c["skill"]) for c in cards[:2]} == {("walk", "removeAtTail", "KC06")}
    assert {c["for"] for c in cards[:2]} == {"check", "practice"}


def test_strong_foundations_and_a_slip_at_merging_lead_to_a_merge_check():
    """The third: Unit 4, the merge, and no easy repetition first."""
    cards = n.on_map(placed({"P08": "wrong"}))
    c = cards[0]
    assert (c["for"], c["unit"], c["operation"], c["skill"], c["help"]) == (
        "check", "two_pointers", "mergeSortedLists", "KC11", False)
    assert not any(c["unit"] == "front" and c["for"] == "practice" for c in cards)


def test_not_sure_is_never_told_it_went_wrong():
    rec = placed({"D1": "unsure", "P04": "unsure", "P03": "unsure", "P07": "unsure"})
    for c in n.on_map(rec):
        assert "wrong" not in n.reason_text(c)
    assert first(rec)["for"] == "practice"


def test_the_first_reason_is_the_one_the_profile_gives():
    for picks in ({"D1": "wrong", "D1a": "wrong"}, {"P04": "wrong"}, {"P08": "wrong"}, {"P04": "wrong", "P03": "wrong", "D3": "wrong"}):
        rec = placed(picks)
        assert n.reason_text(first(rec)).startswith(report.start(rec.found).cause)


def test_the_basics_of_unit_1_have_their_own_questions_and_prove_nothing():
    """KC01 to KC03 are named by Unit 1 and asked by none of its operations (the bank audit)."""
    for picks, kc in (({"D1": "wrong", "D1a": "wrong"}, "KC01"), ({"D2": "wrong", "D2a": "wrong", "D4": "wrong"}, "KC03")):
        rec = placed(picks)
        own = [c for c in n.on_map(rec) if c["format"] == "short" and c["skill"] == kc]
        assert own and own[0]["unit"] == "front" and own[0]["course"] is False
        assert catalog.target_map(own[0]["item"], "pick") is None          # no answer to it is evidence
    done = Learner()
    done.found = found({"D1": "wrong", "D1a": "wrong"})
    rec = done.record(unit="front", done={"ub:U01": "independent", "ub:U03": "independent"})
    table = n.skills(rec)
    assert table["KC01"].state == "practised" and table["KC01"].right == 0
    assert "KC01" not in {k for k, s in table.items() if s.state in ("shown", "checked")}


def test_the_unit_someone_chose_comes_first_and_nobody_is_sent_back():
    """Unit 5 opened against the suggestion: the map goes on there."""
    s = Learner("compose")
    s.found = found({"P04": "wrong"})
    s.did("op:sortList:fill_blank", "line0")
    cards = n.on_map(s.record())
    assert cards[0]["unit"] == "compose"
    assert any(c["skill"] == "KC06" for c in cards)                       # still there, for who wants it


def test_reading_the_profile_takes_no_hints_checks_away_for_a_day():
    rec = placed({"P08": "wrong"})
    told = dataclasses.replace(rec, told={"KC11": rec.at})
    assert first(rec)["for"] == "check" and first(told)["for"] == "practice"
    assert not any(c["for"] == "check" and c["skill"] == "KC11" for c in n.on_map(told))


# ── a mistake and what follows it ──────────────────────────────────────────────

def test_the_example_of_the_brief_head_moved_too_early():
    """Section 6.2: order, mistake, corrected with help; then finding the overwrite in another
    program; later the same idea where nodes are deleted."""
    s = Learner()
    i = s.did("op:insertAtHead:ordering", "order", "corrected", mids=["move-before-link"])
    f = open_skill(s, "KC07")
    assert (f.step, f.mids, f.how, f.needs) == ("order", ("move-before-link",), "corrected", "fresh")
    rec, cards = lesson(s, "op:removeAtHead:fill_blank", [closed(i)])
    c = cards[0]
    assert (c["for"], c["item"], c["skill"], c["purpose"], c["help"]) == ("check", "lab:find", "KC07", "challenge", False)
    assert "head moved before the new node was linked" in n.reason_text(c)

    j = s.did("lab:find", "pick", "right", purpose="challenge")
    f = open_skill(s, "KC07")
    assert f.needs == "transfer" and len(f.done) == 1                      # one right answer does not close a miss
    rec, cards = lesson(s, "op:removeAtHead:fill_blank", [closed(i), closed(j, "independent", {"for": "check", "skill": "KC07"})])
    assert (cards[0]["for"], cards[0]["reasons"]) == ("review", ["not_yet"])      # deletion is not known yet
    assert cards[1]["for"] == "continue"

    # later: walking and releasing a node were right on their own, so the new place can be read
    s.did("op:insertAtTail:fill_blank", "line0")
    s.did("op:removeAtHead:find_bug", "line", intra=1)
    cards = n.on_map(s.record(hours=30))
    c = next(c for c in cards if c["skill"] == "KC07" and c["for"] == "check")
    assert (c["operation"], c["target"], c["purpose"], c["reasons"][0]) == ("deleteEntireList", "line1", "transfer", "new_place")
    s.did("op:deleteEntireList:fill_blank", "line1", purpose="transfer")
    assert open_skill(s, "KC07") is None


def test_the_same_mistake_again_makes_the_next_exercise_smaller():
    s = Learner()
    s.did("op:insertAtHead:ordering", "order", "corrected", mids=["move-before-link"])
    j = s.did("op:removeAtHead:ordering", "order", "wrong", mids=["move-before-link"], purpose="transfer")
    f = open_skill(s, "KC07")
    assert f.misses == 2 and f.repeated == ("move-before-link",)
    _, cards = lesson(s, "op:removeAtHead:fill_blank", [closed(j, "missed", {"for": "check", "skill": "KC07"})])
    assert (cards[0]["for"], cards[0]["intra"], cards[0]["reasons"]) == ("practice", 1, ["same_again"])


@pytest.mark.parametrize("item,target,intra,kc,step", [
    ("op:insertAtHead:fill_blank", "line1", 2, "KC08", "fill"),            # one wrong blank
    ("op:insertAtTail:find_bug", "line", 2, "KC06", "locate"),              # a line that is fine was suspected
    ("op:insertAtTail:find_bug", "fix", 3, "KC06", "repair"),               # found, and the fix was wrong
    ("op:removeAtHead:ordering", "order", 2, "KC07", "order"),
])
def test_each_kind_of_miss_is_followed_by_a_new_question_about_that_very_skill(item, target, intra, kc, step):
    s = Learner(n.OP_UNIT[item.split(":")[1]])
    if kc == "KC08":                                      # its other questions are in Unit 2's code
        s.mastery["insertAtPosition"] = {"attempts": 1, "last_seen": None}
    i = s.did(item, target, "corrected", intra=intra)
    f = open_skill(s, kc)
    assert f.step == step and list(follow_ups.outstanding(s.record().log)) == [kc]
    _, cards = lesson(s, "op:insertAtHead:fill_blank", [closed(i)])
    c = cards[0]
    assert (c["for"], c["skill"], c["help"]) == ("check", kc, False)
    assert follow_ups.base(c["family"]) not in f.families                   # another kind of question, not other numbers


def test_a_beginner_is_not_checked_in_code_they_cannot_read_yet():
    """Linking a new node in, missed in the first operation: every other question about it walks
    the list first. So it is practised where it was missed, and the check is said to come later."""
    s = Learner()
    i = s.did("op:insertAtHead:fill_blank", "line1", "corrected")
    _, cards = lesson(s, "op:insertAtHead:fill_blank", [closed(i)])
    assert (cards[0]["for"], cards[0]["operation"], cards[0]["skill"], cards[0]["help"]) == ("practice", "insertAtHead", "KC08", True)
    assert "same kind of question with a new list" in n.reason_text(cards[0])          # never called new
    assert any(c["for"] == "review" and c["reasons"] == ["not_yet"] and c["skill"] == "KC08" for c in cards)
    assert not any(c["operation"] == "insertIntoEmpty" and c["skill"] == "KC08" for c in cards)


def test_one_exercise_that_came_right_is_enough_while_the_check_has_to_wait():
    s = Learner()
    i = s.did("op:insertAtHead:fill_blank", "line1", "corrected")
    j = s.did("op:insertAtHead:fill_blank", "line1", "right", again=True)
    assert open_skill(s, "KC08").again == 1 and open_skill(s, "KC08").done == ()      # the same question again closes nothing
    done = [closed(i), closed(j, "independent", {"for": "practice", "skill": "KC08"})]
    _, cards = lesson(s, "op:removeAtHead:fill_blank", done)
    assert (cards[0]["for"], cards[0]["reasons"]) == ("review", ["not_yet"])                      # said once, then
    k = s.did("op:removeAtHead:fill_blank", "line1", "right")
    _, cards = lesson(s, "op:insertAtHead:fill_blank", [*done, closed(k, "independent")])
    assert cards[0]["for"] == "continue" and not any(c["for"] == "practice" and c["skill"] == "KC08" for c in cards)
    s.did("op:insertAtHead:fill_blank", "line1", "corrected", again=True)                          # missed again: practice again
    assert open_skill(s, "KC08").again == 0


def test_after_a_smaller_exercise_came_right_the_check_is_next():
    s, kc = Learner("walk"), "KC06"
    for again in (False, True):
        s.did("op:insertAtTail:fill_blank", "line1", "corrected", again=again)
    t = n.skills(s.record())
    assert n._follow(s.record(), t, t[kc])[0]["for"] == "practice"
    s.did("op:insertAtTail:fill_blank", "line1", "right", again=True)
    t = n.skills(s.record())
    got = n._follow(s.record(), t, t[kc])
    assert got[0]["for"] in ("check", "review") and got[0]["skill"] == kc


def test_nobody_can_keep_a_learner_in_practice_once_a_check_is_ready():
    """Group B's planner chooses among these cards. A stand-in chose the same practice eight days in a row,
    each time right on their own, and the check that was ready never came."""
    s, kc = Learner("walk"), "KC06"
    for again in (False, True):
        s.did("op:insertAtTail:fill_blank", "line1", "corrected", again=again)

    def kinds():
        t = n.skills(s.record())
        return [c["for"] for c in n._follow(s.record(), t, t[kc])]
    assert kinds()[0] == "practice"
    s.did("op:insertAtTail:fill_blank", "line1", "right", again=True)
    assert kinds()[0] == "check" and "practice" in kinds(), "once right: they may choose"
    s.did("op:insertAtTail:fill_blank", "line1", "right", again=True)
    assert "check" in kinds() and "practice" not in kinds()
    s.did("op:insertAtTail:fill_blank", "line1", "corrected", again=True)
    assert "practice" in kinds(), "missed again: practice again"


def test_locating_and_repairing_are_said_apart():
    texts = {}
    for target in ("line", "fix"):
        s = Learner("walk")
        i = s.did("op:insertAtTail:find_bug", target, "corrected", intra=3)
        texts[target] = n.reason_text(lesson(s, "op:insertAtTail:ordering", [closed(i)])[1][0])
    assert "another line was picked" in texts["line"] and "the bug was found" in texts["fix"]


def test_another_order_that_works_is_no_mistake():
    """Every order the executor accepts is graded right, so none of them opens a follow-up."""
    from app.services.teaching import grading
    built = tasks.build("op:insertAtTail:ordering", intra=2, seed=0)
    orders = built.private["valid_orders"]
    assert len(orders) > 1
    by_text = {}
    for o in orders:
        blocks = [next(b["id"] for b in built.public["blocks"] if b["label"] == built.private["question"]["pseudocode"][i]) for i in o]
        g = grading.grade(built.private, built.public, {"solved": {}, "attempts": {}}, type("A", (), {"kind": "order", "blocks": blocks})())
        by_text[tuple(o)] = g.outcome
    assert set(by_text.values()) == {"correct"}


def test_help_alone_needs_one_new_answer_and_a_miss_needs_two_in_two_places():
    s = Learner()
    s.did("op:insertAtHead:ordering", "order", "helped")
    assert open_skill(s, "KC07").how == "helped"
    s.did("lab:find", "pick", purpose="challenge")
    assert open_skill(s, "KC07") is None
    s.did("op:removeAtHead:ordering", "order", "wrong")
    s.did("op:removeAtTail:find_bug", "line", intra=3, purpose="challenge")
    assert open_skill(s, "KC07").needs == "transfer"


def test_the_same_question_again_closes_nothing():
    s = Learner()
    s.did("op:insertAtHead:ordering", "order", "corrected")
    s.did("op:insertAtHead:ordering", "order", "right", again=True)
    assert open_skill(s, "KC07").done == ()


def test_it_stays_open_across_lessons_and_days():
    s = Learner()
    s.did("op:insertAtHead:ordering", "order", "helped")
    s.session("tr_next", hours=72)
    c = first(s.record())                                                   # the map says it before they press Start
    assert (c["for"], c["item"], c["reasons"]) == ("check", "lab:find", ["after_help"])
    _, cards = lesson(s, "op:removeAtHead:fill_blank")
    assert not any(x["for"] == "check" for x in cards)                      # a lesson never begins with a check nobody announced
    i = s.did("op:insertAtHead:fill_blank", "line1", "right")               # says nothing about the open skill
    _, cards = lesson(s, "op:removeAtHead:fill_blank", [closed(i, "independent")])
    assert (cards[0]["for"], cards[0]["item"], cards[0]["reasons"]) == ("check", "lab:find", ["after_help"])


def test_a_check_that_was_skipped_is_kept_for_later_and_not_pushed():
    s = Learner()
    i = s.did("op:insertAtHead:ordering", "order", "helped")
    j = s.issue("lab:find", ["pick"], purpose="challenge")
    s.add("skipped", {"target": "pick", "item_key": "lab:find", "purpose": "challenge", "exposure_key": "lab:find"}, j)
    _, cards = lesson(s, "op:removeAtHead:fill_blank", [closed(i, "assisted"), closed(j, "skipped", {"for": "check", "skill": "KC07"})])
    assert cards[0]["for"] in ("review", "continue") and not any(c["for"] == "check" and c["skill"] == "KC07" for c in cards)
    assert any(c["reasons"] == ["you_skipped"] for c in cards)


def test_one_check_at_a_time_and_a_few_about_one_idea():
    s = Learner()
    i = s.did("op:insertAtHead:ordering", "order", "helped")
    j = s.did("lab:find", "pick", "wrong", purpose="challenge")
    done = [closed(i, "assisted"), closed(j, "missed", {"for": "check", "skill": "KC07"})]
    _, cards = lesson(s, "op:insertAtHead:fill_blank", done)
    assert cards[0]["for"] == "practice"                                   # straight after a missed check: with hints
    k = s.did("op:removeAtHead:fill_blank", "line0", "corrected")
    _, cards = lesson(s, "op:insertAtHead:fill_blank", [*done, closed(k, "corrected", {"for": "practice", "skill": "KC07"})])
    assert cards[0]["for"] == "continue"                                   # and then the unit goes on
    assert open_skill(s, "KC07") is not None                               # nothing is forgotten


def test_what_was_just_explained_is_not_checked_today():
    s = Learner()
    i = s.did("op:insertAtHead:ordering", "order", "helped")
    s.help(i, "pick", item_key="lab:find", ref="lab:demo")                  # the example of that very kind of question
    today, later = s.record(), s.record(hours=30)
    f = open_skill(s, "KC07")
    assert "lab:find" not in {x["item"] for x in n.checks(today, f, n.skills(today))[0]}
    assert n.checks(later, f, n.skills(later))[0][0]["item"] == "lab:find"


def test_no_new_question_is_said_and_the_skill_stays_open():
    """KC10 has one question in the bank: after a miss there is nothing new to check it with."""
    s = Learner("compose")
    s.did("op:sortList:fill_blank", "line0", "corrected")
    rec = s.record()
    f = follow_ups.outstanding(rec.log)["KC10"]
    assert n.checks(rec, f, n.skills(rec)) == ([], "no_new_question")
    c = next(c for c in n.on_map(rec) if c["skill"] == "KC10" and c["for"] == "practice")
    assert c["reasons"] == ["no_new_question"] and "about our questions, not your answers" in n.reason_text(c)


# ── when a unit may be left ────────────────────────────────────────────────────

UNIT_1 = (("op:insertAtHead:fill_blank", "line0"), ("op:removeAtHead:fill_blank", "line0"))


def test_five_right_answers_on_one_kind_of_question_are_no_reason_to_leave():
    s = Learner()
    for k in range(5):
        i = s.did("op:insertAtHead:fill_blank", "line1", again=k > 0)
    rec, cards = lesson(s, "op:insertAtHead:find_bug", [closed(i, "independent")])
    assert not any(c["for"] == "move_on" for c in cards)
    assert set(n.remaining(rec, "front")["not_seen"]) == {"KC07", "KC09"}


def test_the_main_ideas_in_two_kinds_of_question_each_are():
    s = Learner()
    for item, t in UNIT_1:
        i = s.did(item, t)
    assert not any(c["for"] == "move_on" for c in lesson(s, "op:insertIntoEmpty:fill_blank", [closed(i, "independent")])[1])
    s.did("op:insertIntoEmpty:find_bug", "line")
    s.did("op:removeAtHead:find_bug", "line", intra=1)
    s.did("lab:find", "pick", purpose="challenge")
    i = s.did("op:insertIntoEmpty:ordering", "order", purpose="challenge")
    rec, cards = lesson(s, "op:insertIntoEmpty:fill_blank", [closed(i, "independent")])
    c = cards[0]
    assert (c["for"], c["unit"], c["kept"]) == ("move_on", "walk", [])
    assert cards[1]["for"] in ("check", "continue")                        # staying is one press away
    assert n.remaining(rec, "front")["no_questions"] == []                 # every main skill has enough questions to be checked


def test_it_is_said_once_and_not_after_every_question():
    s = Learner()
    for item, t in (*UNIT_1, ("op:insertIntoEmpty:find_bug", "line"), ("lab:find", "pick"), ("op:insertIntoEmpty:ordering", "order")):
        s.did(item, t)
    i = s.did("op:removeAtHead:find_bug", "line", intra=1)
    _, cards = lesson(s, "op:insertIntoEmpty:find_bug", [closed(i, "independent")], said_ready=True)
    assert cards[0]["for"] != "move_on" and any(c["for"] == "move_on" for c in cards)


def test_an_answer_with_help_is_no_reason_to_leave():
    s = Learner()
    for item, t in (*UNIT_1, ("op:insertIntoEmpty:ordering", "order")):
        s.did(item, t)
    i = s.did("op:insertAtHead:ordering", "order", "helped")
    _, cards = lesson(s, "op:insertIntoEmpty:fill_blank", [closed(i, "assisted")])
    assert cards[0]["for"] == "check" and not any(c["for"] == "move_on" for c in cards)


def test_nobody_is_kept_in_a_unit_for_what_no_question_is_left_to_check():
    """The plan, section 7: a learner may move on with a review planned when the bank has a gap. Not
    straight after the miss, and never as if the skill had been shown."""
    s = Learner("compose")
    s.open_units = [u.id for u in curriculum.UNITS]
    s.did("op:sortList:fill_blank", "line0", "corrected")                    # KC10: nothing left to check it
    for item, t, i in (("op:sortList:find_bug", "line", 1), ("op:sortList:ordering", "order", 2), ("op:mergeSortedLists:find_bug", "line", 2)):
        last = s.did(item, t, intra=i)
    rec = s.record()
    table = n.skills(rec)
    assert table["KC10"].follow and not table["KC10"].right
    assert not n.ready(rec, "compose", table)                               # missed, and not right since: no reason to leave
    j = s.did("op:sortList:fill_blank", "line0", again=True)                 # right on the same kind of question
    rec, cards = lesson(s, "op:sortList:ordering", [closed(j, "independent")])
    table = n.skills(rec)
    assert table["KC10"].follow and table["KC10"].state == "open" and n.ready(rec, "compose", table)
    c = next(c for c in cards if c["for"] == "move_on")
    assert "KC10" in c["kept"] and "come back to" in n.reason_text(c)
    assert "KC10" in n.remaining(rec, "compose")["open"]


def test_a_question_on_what_is_known_gives_way_to_a_check():
    s = Learner()
    for item, t in (("op:insertAtHead:fill_blank", "line0"), ("op:insertAtHead:find_bug", "line"), ("op:insertIntoEmpty:fill_blank", "line1")):
        i = s.did(item, t)
    rec, cards = lesson(s, "op:insertIntoEmpty:find_bug", [closed(i, "independent")])
    assert (cards[0]["for"], cards[0]["help"]) == ("check", False)
    assert cards[1]["for"] == "continue"
    _, cards = lesson(s, "op:insertIntoEmpty:find_bug", [closed(i, "independent", {"for": "check", "skill": "KC08"})])
    assert cards[0]["for"] != "check"                                       # not two in a row


# ── a card is a promise ────────────────────────────────────────────────────────

def _every_card():
    recs = [placed(p) for p in ({}, {"P04": "wrong"}, {"P08": "wrong"}, {"D1": "wrong", "D1a": "wrong"}, {"P04": "wrong", "P03": "wrong"},
                                {"P05": "wrong"}, {"P10": "wrong"}, {"D2": "wrong"}, {"P11": "wrong"}, {"P06": "wrong", "P07": "wrong"})]
    s = Learner()
    for k in range(3):
        s.did("op:insertAtHead:ordering", "order", "corrected", again=k > 0)
        recs.append(s.record())
        recs.append(s.record(hours=48))
    for rec in recs:
        yield from ((rec, c) for c in n.on_map(rec))
        for u in curriculum.UNITS:
            if (c := n.quick(rec, u.id)):
                yield rec, c


def test_every_card_can_be_built_exactly_as_it_says():
    seen = {}
    for rec, c in _every_card():
        if c["item"]:
            seen[c["id"]] = c
    assert len(seen) > 20
    for c in seen.values():
        ok = False
        for seed in range(12):
            built = tasks.build(c["item"], intra=c["intra"] or 2, seed=c["seed"] if c["seed"] is not None else seed,
                                target_misconception=c.get("misconception"), rng=random.Random(seed))
            step = built.private.get("bug_line")
            if n.serves(c, built.item_key, c["purpose"], built.targets, c["intra"], step) is None:
                ok = True
                break
        assert ok, c["id"]


def test_ids_are_short_plain_and_belong_to_one_choice():
    by_id = {}
    for _, c in _every_card():
        assert len(c["id"]) <= 49 and c["id"].startswith("cand-") and c["id"].replace("-", "").replace("_", "").isalnum()
        by_id.setdefault(c["id"], set()).add((c["for"], c["item"], c["target"], c["skill"], c["intra"]))
    assert all(len(v) == 1 for v in by_id.values()), {k: v for k, v in by_id.items() if len(v) > 1}


def test_a_check_is_new_unreserved_and_never_counts_for_the_course():
    for rec, c in _every_card():
        if c["for"] == "check":
            f = [x for x in n.forms() if x["item"] == c["item"] and x["skill"] == c["skill"] and x["target"] == c["target"]]
            assert f and not any(x["reserved"] for x in f) and not (f[0]["exposures"] & rec.seen)
            assert c["purpose"] in ("challenge", "transfer") and not c["help"] and not c.get("course")


def test_a_planner_sees_no_fact_number_and_no_build_parameter():
    for _, c in _every_card():
        shown = n.public(c)
        assert not {"evidence", "seed", "misconception", "family", "target", "course", "item"} & set(shown)
        assert "line" not in json.dumps(shown.get("title", "")).lower() or c["format"] == "ordering"


def test_every_reason_makes_a_whole_sentence():
    for rec, c in _every_card():
        for code in c["reasons"]:
            t = n.reason_text(c, code, from_unit="front")
            assert t and "{" not in t and "  " not in t and t[0].isupper() and t.endswith((".", "?")), (code, t)


def test_the_same_record_gives_the_same_list():
    for picks in ({}, {"P04": "wrong"}, {"D1": "unsure"}):
        assert said(n.on_map(placed(picks))) == said(n.on_map(placed(picks)))


def test_what_was_verified_and_is_due_gets_the_question_kept_for_it():
    s = Learner("walk")
    s.did("op:insertAtTail:fill_blank", "line3")
    rec = s.record(judged={"KC03": {"result": "verified", "retention": {"status": "due"}}})
    c = next(c for c in n.on_map(rec) if c["reasons"] == ["time_to_check"])
    assert (c["skill"], c["purpose"], c["item"]) == ("KC03", "assessment", "lab:unlink2")
    assert assessment.rubric()["skills"]                                     # the verdict itself is the rubric's


def test_the_memory_ablation_reads_this_plan_only():
    """Two learners with the same last lesson and another past: all of it counts for the rule and
    for agent_memory, and only the last lesson for the ablation. What was seen stays whole."""
    s = Learner()
    s.did("op:insertAtHead:ordering", "order", "corrected", mids=["move-before-link"])
    s.session("tr_2", hours=48)
    s.did("op:removeAtHead:fill_blank", "line1")
    whole, only = s.record(), s.record(only_run="tr_2")
    assert first(whole)["skill"] == "KC07" and first(whole)["for"] == "check"
    assert not any(c.get("mistake") for c in n.on_map(only)) and n.skills(only)["KC07"].follow is None
    assert whole.seen == only.seen


# ── many needs at once ─────────────────────────────────────────────────────────

def test_the_courses_own_question_stays_on_the_list_however_much_is_open():
    """Every open skill brings its own cards, and the list is cut. Going on with the unit is always one of them:
    it is the way on for whoever wants no check, and what comes when a check may not come unannounced."""
    s = Learner("walk")

    def did(item, target, how="right", **kw):
        s.t += timedelta(hours=25)
        return s.did("op:" + item, target, how, **kw)
    did("removeAtHead:ordering", "order")
    for item, intra in (("insertAtHead", 2), ("removeAtHead", 1), ("insertAtPosition", 1), ("insertAtPosition", 2)):
        did(item + ":find_bug", "line", intra=intra)
    for item in ("insertAtHead", "insertAtTail", "removeAtTail"):
        did(item + ":ordering", "order", "corrected")
    did("insertAtTail:find_bug", "line", "corrected", intra=1)
    last = did("insertAtTail:find_bug", "line", "corrected", intra=2)
    course = "op:removeAtTail:fill_blank"
    _, cards = lesson(s, course, [closed(last)])
    most = next_rules.limit("cards")
    assert len({k for k, f in follow_ups.outstanding(s.record().log).items() if f}) >= 5 and len(cards) == most
    mine = [c for c in cards if c["for"] == "continue" and c["item"] == course]
    assert len(mine) == 1 and mine[0]["unit"] == "walk" and any(c["for"] != "check" for c in cards)
    assert cards[0]["for"] == "check"                                                # what comes first is as before


def test_nobody_is_kept_in_a_unit_for_what_cannot_be_asked_however_many_mistakes_there_were():
    """Two mistakes on questions met before, all of the bank's questions seen, and each right alone again: the need
    stays open, no question could close it, and Mira may name the next unit and say what is kept for later."""
    s = Learner("compose")

    def did(item, target, how="right", **kw):
        s.t += timedelta(hours=26)
        return s.did("op:" + item, target, how, **kw)
    mine = [f for f in n.forms() if f["skill"] == "KC12" and not f["reserved"]]
    for f in mine:
        s.t += timedelta(hours=26)
        s.did(f["item"], f["target"], intra=f["build"].get("intra") or 2)
    did("sortList:fill_blank", "line3", "corrected", again=True)
    did("mergeSortedLists:fill_blank", "line2", "corrected", again=True)
    rec = s.record()
    t = n.skills(rec)
    assert t["KC12"].state == "need" and n.checks(rec, t["KC12"].follow, t) == ([], "no_new_question")
    assert not n._no_way_to_check(rec, t["KC12"], t)                                 # nothing right again yet
    for f in mine:
        s.t += timedelta(hours=26)
        s.did(f["item"], f["target"], intra=f["build"].get("intra") or 2, again=True)
    rec = s.record()
    t = n.skills(rec)
    assert t["KC12"].state == "need" and t["KC12"].follow.misses == 2 and n._no_way_to_check(rec, t["KC12"], t)


# ── what the reviews of the check bank found ──────────────────────────────────

ALL_DONE = {op: {"attempts": 5, "best_perfect_type": 3, "last_seen": None} for op in curriculum.ALL_UNIT_OPS}


def test_a_lesson_on_a_finished_unit_begins_with_that_unit():
    """The course would go over an earlier unit now: there is still a question to open with."""
    s = Learner("walk")
    s.did("op:insertAtTail:fill_blank", "line3")
    s.mastery = dict(ALL_DONE)
    rec = s.record()
    course = n.of_course("op:insertAtHead:ordering", "front", n.skills(rec), purpose="review", intra=2)
    cards = n.in_lesson(rec, n.Lesson("walk", s.run, course))
    assert cards and all(c["unit"] == "walk" and c["for"] in ("continue", "practice") for c in cards)


def seen_filled_in(s, item, target):
    """An exercise that was opened and left: its line was on screen, and nothing was answered."""
    built = tasks.build(item, intra=1, seed=0)
    s.add("item_issued", {"item_key": item, "purpose": "practice", "target_keys": built.target_keys}, "ti_left")
    s.add("skipped", {"target": target, "item_key": item, "purpose": "practice", "exposure_key": built.target_keys[target]}, "ti_left")
    s.close("ti_left", "skipped")


def test_practice_on_a_question_seen_before_does_not_go_on_for_ever():
    """Right without help on a line that was on screen before proves nothing. After two of those the need
    is a question to check, not the same exercise again."""
    s = Learner("walk")
    s.found = found({"P03": "wrong", "P04": "wrong"})
    seen_filled_in(s, "op:insertAtTail:fill_blank", "line1")
    states, items = [], []
    for _ in range(4):
        s.t += timedelta(hours=30)
        rec = s.record()
        states.append(n.skills(rec)["KC06"].state)
        items.append(next(c for c in n.on_map(rec) if c["skill"] == "KC06" and c["for"] != "continue"))
        s.did("op:insertAtTail:fill_blank", "line1", again=True)
    assert states == ["need", "need", "uncertain", "uncertain"]
    assert [c["for"] for c in items] == ["practice", "practice", "check", "check"]
    assert items[1]["item"] != items[0]["item"], "one they have not seen comes before the same one again"
    assert not any(c["for"] == "practice" and c["skill"] == "KC06" for c in n.on_map(rec))


def test_with_no_new_question_left_practice_is_over_and_the_map_goes_on():
    s = Learner("walk")
    s.found = found({"P03": "wrong", "P04": "wrong"})
    for _ in range(3):
        s.t += timedelta(hours=30)
        s.did("op:insertAtTail:fill_blank", "line1", again=True)
    every = frozenset(x for f in n.every() for x in f["exposures"])
    rec = dataclasses.replace(s.record(), seen=every)
    assert n.skills(rec)["KC06"].state == "practised"
    assert not any(c["skill"] == "KC06" and c["for"] in ("practice", "check") for c in n.on_map(rec))


@pytest.mark.parametrize("kc", n.SKILLS)
def test_a_later_review_is_there_after_every_lesson_was_done(kc):
    """Who did every exercise has seen all the lessons' own questions."""
    s = Learner("compose")
    s.did("op:sortList:fill_blank", "line3")
    s.mastery = dict(ALL_DONE)
    judged = {kc: {"result": "verified", "retention": {"status": "due"}}}
    for seen in ({"fill_blank"}, {"fill_blank", "find_bug", "ordering"}):
        rec = dataclasses.replace(s.record(judged=judged), seen=frozenset(
            x for f in n.every() if f["kind"] in seen for x in f["exposures"]))
        c = next(c for c in n.on_map(rec) if c["skill"] == kc and c["reasons"] == ["time_to_check"])
        assert c["for"] == "check" and not c["help"]


def test_what_was_weak_at_the_start_is_reviewed_first():
    s = Learner("walk")
    s.found = found({"D3": "wrong", "P01": "wrong"})
    weak = next(kc for kc in reversed(n.SKILLS) if n._weak_at_start(s.record(), kc))
    other = next(kc for kc in n.SKILLS if not n._weak_at_start(s.record(), kc) and n.SKILLS.index(kc) < n.SKILLS.index(weak))
    s.did("op:removeAtTail:fill_blank", "line4")
    due = {"result": "verified", "retention": {"status": "due"}}
    got = [c["skill"] for c in n.on_map(s.record(judged={weak: due, other: due})) if c["reasons"] == ["time_to_check"]]
    assert got[:2] == [weak, other]


def test_a_check_that_does_not_hold_any_more_is_asked_again():
    """It went wrong in one kind of question and was right elsewhere since, or an answer was taken out:
    nothing is open, and the profile says "Worth another look". A question that shows the missing part is on the map."""
    s = Learner("walk")
    s.did("op:insertAtTail:fill_blank", "line1")
    j = {"result": "needs_check", "codes": ["need_facets"], "missing": [{"code": "need_facets", "have": 1, "need": 2}],
         "coverage": {"families": ["insertAtTail.step1"], "facets": ["construct"], "transfer": []}, "retention": {"status": "not_verified"}}
    rec = s.record(judged={"KC06": j})
    assert n.skills(rec)["KC06"].follow is None
    c = next(c for c in n.on_map(rec) if c["skill"] == "KC06" and c["for"] == "check")
    f = next(f for f in n.every() if f["item"] == c["item"] and f["target"] == c["target"])
    assert c["reasons"] == ["check_again"] and f["facet"] != "construct"
    assert "was checked before" in n.reason_text(c) and "“" not in n.reason_text(c), "a skill, not an operation"


def test_no_check_uses_the_code_of_a_unit_that_is_still_locked():
    """On the ordered map. A step that operations share may be asked about on another one's program."""
    s = Learner("front")
    s.did("op:removeAtHead:ordering", "order")
    s.open_units = ["front"]
    s.mastery = {"removeAtHead": ALL_DONE["removeAtHead"]}
    judged = {"op:removeAtHead": {"result": "provisional", "missing": [{"code": "steps", "lines": [0, 1, 2]}]}}
    seen, asked = set(), 0
    while True:
        rec = dataclasses.replace(s.record(judged=judged), seen=frozenset(seen))
        c, why = n.finishing(rec, "removeAtHead")
        if c is None:
            break
        f = next(f for f in n.every() if (f["item"], f["target"]) == (c["item"], c["target"]) and not f["exposures"] & seen)
        assert f["unit"] == "front", f["item"]
        seen |= f["exposures"]
        asked += 1
    assert asked >= 8 and why == "wait", "the rest is there when its unit opens"


def test_a_card_of_the_check_bank_does_not_say_what_it_asks():
    s = Learner("front")
    s.did("op:removeAtHead:ordering", "order")
    s.mastery = {"removeAtHead": ALL_DONE["removeAtHead"]}
    judged = {"op:removeAtHead": {"result": "provisional", "missing": [{"code": "boundary", "case": "one_node"}]}}
    c, _ = n.finishing(s.record(judged=judged), "removeAtHead")
    assert c["item"].startswith("ck:") and c["title"] == "Remove at Head: a new question"
    assert n.instead(c) == "Check Remove at Head instead"
    assert n.instead(dict(c, item="ck:N1")) == "Try one on your own instead", "a basic stands in no operation"


def test_a_review_that_is_due_comes_in_an_open_lesson_too():
    """Back after a week, with a lesson open: the map says "Continue", and the profile "Time for it now"."""
    s = Learner("walk")
    s.found = found({"D4": "wrong", "P01": "wrong"})
    done = s.did("op:insertAtTail:fill_blank", "line3")
    s.t += timedelta(days=8)
    due = {"result": "verified", "retention": {"status": "due"}}

    def cards(*kcs, finished=(closed(done, "independent"),)):
        rec = s.record(judged={kc: due for kc in kcs})
        course = n.of_course("op:removeAtTail:fill_blank", "walk", n.skills(rec), purpose="practice", intra=2)
        return n.in_lesson(rec, n.Lesson("walk", s.run, course, finished=tuple(finished)))
    first_ = cards("KC07")[0]                              # weak at the start: whatever unit is open
    assert (first_["for"], first_["skill"], first_["reasons"]) == ("check", "KC07", ["time_to_check"])
    assert not any(c["reasons"] == ["time_to_check"] for c in cards("KC12")), "nothing of this unit, and fine at the start: the map has it"
    assert cards("KC05", "KC07")[0]["skill"] == "KC07" and cards("KC05")[0]["reasons"] == ["time_to_check"]
    check = {"for": "check", "skill": "KC07"}
    after = cards("KC07", finished=(closed(done, "independent"), closed("ti_x", "independent", extra=check)))
    assert after[0]["for"] != "check", "one check at a time"
    assert not any(c["for"] == "check" for c in cards("KC07", finished=())), "a lesson never begins with a check"

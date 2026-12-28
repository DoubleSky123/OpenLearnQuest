"""No length of a record loses what is still open (TA6.6 Phases E to G).

A list that is cut off after so many answers once decided what was open. Forty answers later an
exercise that nobody had solved without help looked like nothing at all. What the answers add up
to is kept now (tally.py, follow_ups.note). These tests put more and more answers behind a
difficulty and ask every reader the same question: Mira's cards, the planner's input, the map,
the teacher's page, the assessment and the counted outcomes. Synthetic learners only.
"""
import copy
import json
import random

import pytest

from app.config import settings
from app.models.teaching import LearnerProfile
from app.services.teaching import (assessment, catalog, decisions, follow_ups, memory, next_step as n, outcomes, pathway, projection, tally,
                                   teacher_path)

from next_records import Learner
from path_walk import agree, by_the_book, facts, helped, right, rows, the_map
from test_teaching_events import agent  # noqa: F401  (fixture)
from test_teaching_path_follow import lesson, record, s, to_result  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)

LENGTHS = [0, 1, 39, 40, 41, 100, 250]
FIRST, SAME_OP, ELSEWHERE = "op:insertAtHead:ordering", "lab:find", "op:removeAtHead:ordering"       # three questions about KC07


def skill(s, kc="KC07", **kw):
    return n.skills(s.record(**kw)).get(kc)


def again(s, times, item=FIRST, target="order", hours=0.0):
    for _ in range(times):
        s.wait(hours)
        s.did(item, target, "right", again=True)


def opened(how):
    s = Learner()
    s.did(FIRST, "order", how, mids=["move-before-link"] if how != "helped" else ())
    return s


def told(cards):
    """Cards without the number of repeats, which a sentence may name."""
    return [(c["for"], c["skill"], c["item"], c["target"], c["purpose"]) for c in cards]


# ── one difficulty and a long record ───────────────────────────────────────────

@pytest.mark.parametrize("how", ["helped", "corrected", "wrong"])
@pytest.mark.parametrize("many", LENGTHS)
def test_repeats_never_close_what_is_open_however_many_there_are(how, many):
    s = opened(how)
    before = skill(s)
    again(s, many)
    now = skill(s)
    assert now.state == before.state == "open" and now.follow.seq == before.follow.seq
    assert (now.follow.again, now.times, now.right) == (many, many, 0)               # counted, and no evidence
    assert now.follow.done == () and now.follow.how == before.follow.how
    assert set(before.follow.rests_on) <= set(now.evidence)                          # what it goes back to can still be named


@pytest.mark.parametrize("many", LENGTHS)
def test_a_fresh_answer_of_ones_own_still_closes_it_after_any_number_of_repeats(many):
    s = opened("helped")
    again(s, many)
    s.did(ELSEWHERE, "order")
    now = skill(s)
    assert now.follow is None and now.state != "open" and now.right == 1


@pytest.mark.parametrize("many", LENGTHS)
def test_after_a_miss_it_takes_another_operation_at_any_length(many):
    """Practice in the same operation, however good, is no transfer."""
    s = opened("corrected")
    again(s, many)
    s.did(SAME_OP, "pick")
    assert skill(s).follow.needs == follow_ups.TRANSFER and len(skill(s).follow.done) == 1
    again(s, many, SAME_OP, "pick")                                                 # the check itself, done again and again
    assert skill(s).state == "open" and len(skill(s).follow.done) == 1
    s.did(ELSEWHERE, "order")
    assert skill(s).follow is None


@pytest.mark.parametrize("many", [39, 40, 41, 100])
def test_help_and_a_right_answer_after_a_miss_stay_practice(many):
    s = opened("corrected")
    for _ in range(many):
        s.did(FIRST, "order", "helped", again=True)
    s.did(ELSEWHERE, "order", "helped")
    now = skill(s)
    assert now.state == "open" and now.right == 0 and now.helped == many + 1 and now.follow.done == ()


@pytest.mark.parametrize("many", [1, 39, 40, 41, 100])
def test_the_same_mistake_again_and_again_is_still_the_same_open_need(many):
    s = Learner()
    for _ in range(many):
        s.did(FIRST, "order", "corrected", mids=["move-before-link"])
    again(s, 45)
    f = skill(s).follow
    assert f.misses == many and f.mids == ("move-before-link",) and f.repeated == (("move-before-link",) if many > 1 else ())
    assert skill(s).wrong == many and f.seq == skill(opened("corrected")).follow.seq


@pytest.mark.parametrize("many", [39, 40, 41, 100])
def test_days_and_lessons_in_between_change_nothing(many):
    """A repeat every few hours, a new lesson every ten."""
    s = opened("helped")
    for i in range(many):
        if i % 10 == 0:
            s.session(f"tr_u1_{i}", hours=20)
        again(s, 1, hours=5)
    now = skill(s)
    assert now.state == "open" and now.follow.run == "tr_u1" and now.follow.again == many
    s.session("tr_u1_last", hours=400)
    assert skill(s).state == "open"                                                  # no time closes it
    s.did(ELSEWHERE, "order")
    assert skill(s).follow is None


@pytest.mark.parametrize("many", [40, 41, 100])
def test_what_was_shown_long_ago_is_not_forgotten_either(many):
    s = Learner()
    s.did(FIRST, "order")
    s.did(ELSEWHERE, "order")
    before = skill(s)
    again(s, many)
    now = skill(s)
    assert (now.state, now.right, now.where) == (before.state, 2, before.where) and before.state in ("shown", "checked")


@pytest.mark.parametrize("many", [40, 100])
def test_one_skills_repeats_push_out_nothing_of_another(many):
    s = opened("helped")
    s.did("op:insertAtTail:fill_blank", "line0", "corrected")
    open_ = {k for k, v in n.skills(s.record()).items() if v.follow}
    for _ in range(many):
        s.did("op:insertAtTail:fill_blank", "line0", "right", again=True)
        s.did(FIRST, "order", "right", again=True)
    assert len(open_) >= 2 and {k for k, v in n.skills(s.record()).items() if v.follow} == open_


@pytest.mark.parametrize("many", [0, 39, 41, 100])
def test_what_mira_suggests_does_not_depend_on_how_long_ago_it_was(many):
    s = opened("helped")
    again(s, 3)
    short = told(n.on_map(s.record()))
    again(s, many)
    assert told(n.on_map(s.record())) == short and any(c[1] == "KC07" for c in short)


# ── what the rubric asks for after a miss ─────────────────────────────────────

FAMILY_TODAY = "family_already_sampled"


def test_one_question_that_asks_a_skill_twice_is_one_answer_of_ones_own():
    """Two blanks of one fill-in are two kinds of step on KC08. The rubric takes one sample from a question."""
    s = Learner()
    s.did("op:insertAtTail:ordering", "order", "corrected")
    assert skill(s, "KC08").follow.needs == follow_ups.FRESH
    s.did("op:insertAtHead:fill_blank", "line1")                                     # its other blank was right as well
    f = skill(s, "KC08").follow
    assert f is not None and len(f.done) == 1 and f.needs == follow_ups.TRANSFER
    said = assessment.replay(s.events).prior["KC08"]["codes"]
    assert "need_after_failure" in said                                              # the rubric says the same


@pytest.mark.parametrize("seed", range(20))
def test_after_a_miss_nothing_is_closed_that_the_rubric_still_asks_for(seed):
    """Followed answer by answer over random records. One difference is meant, and it is the only one: the
    rubric does not count a kind of question twice within a day, and the follow-up, which only plans the next
    question, takes the new question as the new answer it is. Where the rubric itself ended it, it had verified
    the skill with that very answer."""
    s, was = random_record(300 + seed, 45), {}
    for k, e in enumerate(s.events, 1):
        if e["kind"] not in ("answer_graded", "evidence_invalidated"):
            continue
        state, rows_ = projection.fold(s.events[:k])
        now = {kc: follow_ups.read(kc, t["open"]) for kc, t in state["whole"]["skills"].items()}
        for kc in [kc for kc, f in was.items() if f and f.misses and now.get(kc) is None and e["kind"] == "answer_graded"]:
            if state["whole"]["skills"][kc]["ended"]["by"] == "rubric":
                assert assessment.replay(s.events[:k]).prior[kc]["result"] == "verified", (kc, k)
                continue
            own = [r for r in rows_ if r["is_primary"] and r["kc_id"] == kc and r["seq"] > was[kc].miss_seq
                   and r["classification"] == "independent_correct"]
            assert len({r["instance_id"] for r in own}) >= 2, (kc, k)
            asks = {"need_after_failure", "need_cross_context"} & set(assessment.replay(s.events[:k]).prior[kc]["codes"])
            assert not asks or any(r["exclusion_reason"] == FAMILY_TODAY for r in own), (kc, k, asks)
        was = now


# ── a skill the rubric verified ───────────────────────────────────────────────

def verified(s, kc="KC07"):
    return {"judged": {kc: {"result": "verified", "verified_since": s.t.isoformat()}}}


def judged(s):
    return assessment.replay(s.events).judge(len(s.events), s.events[-1]["occurred_at"], "facts")


def played(steps, *, gone=None, without=None):
    """Questions about one skill, one a day. `gone`: the one withdrawn at the end; `without`: as if that one had
    never been asked."""
    s, asked = Learner(), []
    for i, (item, target, how, intra) in enumerate(steps):
        s.wait(26)
        if how != "right":
            s.open_episode(f"ti_{s.user}_{s._n + 1}")                                # as the first wrong answer or hint does
        asked.append(None if i == without else s.did(item if item.startswith("lab:") else "op:" + item, target, how, intra=intra))
    if gone is not None:
        s.wait(1)
        withdraw(s, asked[gone])
    return s


def now_of(s, kc):
    return skill(s, kc, judged=judged(s))


def test_a_need_that_opens_after_a_skill_was_verified_is_a_need_for_every_reader():
    s = Learner()
    s.did(FIRST, "order")
    s.did(ELSEWHERE, "order")
    checked = verified(s)
    assert skill(s, **checked).state == "checked"
    s.did(FIRST, "order", "helped", again=True)                                      # no failure for the rubric, and help all the same
    now = skill(s, **checked)
    assert now.state == "open" and now.follow.how == "helped"
    assert any(c["skill"] == "KC07" for c in n.on_map(s.record(**checked)))
    again(s, 45)
    assert skill(s, **checked).state == "open"
    s.did("op:deleteEntireList:ordering", "order")
    assert skill(s, **checked).state == "checked"


# two misses, then what the rubric asks for after a failure: it verifies the skill before the follow-up's own rule is met
BY_THE_RUBRIC = {
    "KC07": [("removeAtTail:find_bug", "line", "corrected", 3), ("removeAtHead:find_bug", "line", "right", 3),
             ("deleteEntireList:fill_blank", "line1", "corrected", 2), ("removeAtTail:fill_blank", "line2", "right", 2),
             ("removeAtHead:ordering", "order", "right", 2)],
    "KC12": [("sortList:ordering", "order", "right", 2), ("sortList:find_bug", "line", "corrected", 2),
             ("mergeSortedLists:fill_blank", "line2", "corrected", 2), ("sortList:fill_blank", "line3", "helped", 2),
             ("mergeSortedLists:find_bug", "line", "right", 2)]}


@pytest.mark.parametrize("kc", sorted(BY_THE_RUBRIC))
def test_what_the_rubric_verified_afterwards_is_open_for_nobody(kc):
    """The rubric's own rule may settle it another way (it counts from each mistake): then no reader calls it
    open, and the record says by whose word it ended."""
    *before, last = BY_THE_RUBRIC[kc]
    was = now_of(played(before), kc)
    assert was.state == "need" and was.follow.misses == 2
    s = played([*before, last])
    now = now_of(s, kc)
    assert now.state == "checked" and now.follow is None
    held = projection.fold(s.events)[0]["whole"]["skills"][kc]
    assert held["ended"]["by"] == "rubric" and held["open"] is None
    assert not any(c["skill"] == kc and c["for"] == "check" for c in n.on_map(s.record(judged=judged(s))))
    ends = [x["end"] for x in outcomes.followed(s.events) if x["skill"] == kc]
    assert ends == ["settled"]


@pytest.mark.parametrize("kc, item, target", [("KC07", "insertAtHead:ordering", "order"), ("KC12", "sortList:fill_blank", "line4")])
def test_help_after_the_rubric_ended_it_opens_a_new_one_that_owes_nothing_to_the_old(kc, item, target):
    s = played([*BY_THE_RUBRIC[kc], (item, target, "helped", 2)])
    now = now_of(s, kc)
    assert (now.state, now.follow.misses, now.follow.how, now.follow.needs) == ("open", 0, "helped", "fresh")
    assert now.follow.mids == () and min(now.follow.rests_on) > projection.fold(s.events)[0]["whole"]["skills"][kc]["ended"]["seq"]


def test_what_the_rubric_ended_does_not_come_back_with_time():
    """The rubric asks for newer answers after its window. That is a review that is due, and no old mistake."""
    s = played(BY_THE_RUBRIC["KC07"])
    s.wait(24 * 40)
    s.did("op:insertAtTail:fill_blank", "line0")                                     # something else, so that there is a fact now
    now = now_of(s, "KC07")
    assert judged(s)["KC07"]["result"] == "needs_check" and now.follow is None and now.state == "shown"


def test_a_new_one_can_be_closed_even_where_the_bank_has_little_left():
    """With the two old misses in it, it could never be: the bank asks about this skill in too few places."""
    s = played([*BY_THE_RUBRIC["KC12"], ("sortList:fill_blank", "line4", "helped", 2), ("sortList:find_bug", "line", "right", 1)])
    assert now_of(s, "KC12").state == "open"                                         # that bug is on the line the hint was about
    s.wait(26)
    s.did("op:sortList:find_bug", "line", intra=3)
    now = now_of(s, "KC12")
    assert now.state == "checked" and now.follow is None


NEVER_SAID = [("removeAtHead:fill_blank", "line1", "right", 2), ("deleteEntireList:find_bug", "line", "right", 1),
              ("removeAtPosition:find_bug", "line", "corrected", 1), ("removeAtPosition:fill_blank", "line3", "right", 2),
              ("removeAtPosition:find_bug", "line", "helped", 3)]


def test_a_correction_that_lets_the_rubric_verify_the_skill_ends_nothing_that_came_after_the_evidence():
    """The miss is withdrawn, so the rubric verifies the skill now. The answers it goes by came before the hint:
    the hint is as open as if the faulty question had never been asked."""
    s, t = played(NEVER_SAID, gone=2), played(NEVER_SAID, without=2)
    a, b = now_of(s, "KC09"), now_of(t, "KC09")
    assert judged(s)["KC09"]["result"] == judged(t)["KC09"]["result"] == "verified"
    assert a.state == b.state == "open" and (a.follow.how, a.follow.misses, a.follow.needs) == ("helped", 0, "fresh")
    assert (b.follow.how, b.follow.misses, b.follow.needs) == ("helped", 0, "fresh")
    assert [x["end"] for x in outcomes.followed(s.events) if x["skill"] == "KC09"] == ["open"]


def test_a_verdict_that_rested_on_a_withdrawn_answer_ended_nothing():
    steps = BY_THE_RUBRIC["KC07"]
    s = played(steps, gone=4)                                                        # the answer that had brought it
    now = now_of(s, "KC07")
    assert now.state == "need" and now.follow.misses == 2 and projection.fold(s.events)[0]["whole"]["skills"]["KC07"]["ended"] is None


def test_the_other_steps_of_a_question_that_needed_help_close_nothing():
    """One blank with a hint, the next one alone. That is one question, and it was not done alone."""
    s, item = Learner(), "op:reverseList:fill_blank"
    a, b = "line2", "line3"
    assert catalog.target_map(item, a).kc == catalog.target_map(item, b).kc == "KC11" and catalog.target_map(item, a).family != catalog.target_map(item, b).family
    q = s.issue(item, [a, b])
    s.answer(q, item, a, "correct", helps=[s.help(q, a, item_key=item, covers=[a])])
    s.answer(q, item, b, "correct")
    s.close(q, how="assisted")
    assert [e["cls"] for _, e in projection.entries(s.events)] == ["assisted", "independent_correct"]
    now = skill(s, "KC11")
    assert now.state == "open" and now.follow.done == () and now.follow.again == 0 and now.follow.needs == "fresh"
    s.did("op:detectCycle:ordering", "order")                                        # another question does
    assert skill(s, "KC11").follow is None


def test_mira_and_the_planner_read_the_same_about_a_skill_the_rubric_settled():
    """An episode of the memory says what its skill's record says: nothing is open, and after a new hint one thing is."""
    def said(s):
        seq = s.events[-1]["seq"]
        eps = [e for e in memory.assemble(s.events, as_of_seq=seq, goal="KC07")["context"]["episodes"] if e["kc"] == "KC07"]
        assert eps
        return {(e["why"], e["unresolved"]) for e in eps}
    s = played(BY_THE_RUBRIC["KC07"])
    assert now_of(s, "KC07").follow is None and said(s) == {("latest_resolved", None)}
    s = played([*BY_THE_RUBRIC["KC07"], ("insertAtHead:ordering", "order", "helped", 2)])
    assert now_of(s, "KC07").follow is not None and any(open_ for _, open_ in said(s))


def step_by_step(s, item, helped_at, alone_at):
    """One question of two blanks: the first with a hint, the second alone."""
    s.wait(26)
    q = s.issue(item, [helped_at, alone_at])
    s.answer(q, item, helped_at, "correct", helps=[s.help(q, helped_at, item_key=item, covers=[helped_at])])
    s.answer(q, item, alone_at, "correct")
    s.close(q, how="assisted")


def test_a_verdict_that_comes_inside_the_question_with_the_hint_counts_from_the_next_one_on():
    """The second blank brings the rubric to verify the skill. The hint in that question is open all the same,
    until one more question is right alone; then the verdict, which rests on answers since, ends it."""
    s = played([("mergeSortedLists:find_bug", "line", "right", 3), ("mergeSortedLists:ordering", "order", "right", 2)])
    assert judged(s)["KC11"]["result"] != "verified"
    step_by_step(s, "op:reverseList:fill_blank", "line2", "line3")
    now = now_of(s, "KC11")
    assert judged(s)["KC11"]["result"] == "verified" and now.state == "open" and now.follow.how == "helped"
    s.wait(26)
    s.did("op:reverseList:find_bug", "line", intra=1)
    assert now_of(s, "KC11").follow is None
    assert [x["end"] for x in outcomes.followed(s.events) if x["skill"] == "KC11"][-1] in ("closed", "settled")


def test_that_verdict_ends_it_also_where_the_follow_ups_own_rule_would_ask_for_more():
    """The same after three mistakes: the verdict came while the line was found with a hint and the repair was right
    alone. It was not taken there; the next question that is right alone takes it."""
    steps = [("lab:loopBug", "pick", "corrected", 2), ("removeAtTail:fill_blank", "line1", "corrected", 2),
             ("insertAtPosition:find_bug", "line", "corrected", 2), ("insertAtTail:fill_blank", "line1", "helped", 2),
             ("removeAtPosition:find_bug", "line", "right", 2), ("lab:guard", "pick", "right", 2), ("removeAtTail:find_bug", "line", "helped", 2)]
    s = played(steps)
    assert judged(s)["KC06"]["result"] == "verified" and now_of(s, "KC06").state == "need"
    s = played([*steps, ("insertAtTail:find_bug", "line", "right", 2)])
    assert now_of(s, "KC06").state == "checked"
    assert [x["end"] for x in outcomes.followed(s.events) if x["skill"] == "KC06"] == ["settled"]


def test_a_mistake_after_a_verified_skill_is_ended_by_what_was_right_since_and_only_by_that():
    """Verified, then a mistake: the rubric asks for new answers, and the ones from before the mistake do not count."""
    steps = [("insertAtHead:find_bug", "line", "right", 1), ("insertAtPosition:find_bug", "line", "right", 3), ("lab:front", "pick", "right", 2)]
    assert now_of(played(steps), "KC08").state == "checked"
    steps += [("insertIntoEmpty:find_bug", "line", "corrected", 2), ("insertIntoEmpty:find_bug", "line", "right", 1)]
    assert judged(played(steps))["KC08"]["result"] == "needs_check" and now_of(played(steps), "KC08").state == "open"
    s = played([*steps, ("lab:order", "pick", "right", 2)])
    assert now_of(s, "KC08").state == "checked" and [x["end"] for x in outcomes.followed(s.events) if x["skill"] == "KC08"] == ["settled"]


def test_a_question_that_was_met_before_does_not_end_it_whatever_the_rubric_says():
    s = played([("mergeSortedLists:find_bug", "line", "right", 3), ("mergeSortedLists:ordering", "order", "right", 2)])
    step_by_step(s, "op:reverseList:fill_blank", "line2", "line3")
    for _ in range(45):
        s.wait(26)
        s.did("op:mergeSortedLists:ordering", "order", again=True)
    now = now_of(s, "KC11")
    assert now.state == "open" and now.follow.how == "helped"


def test_only_an_answer_about_the_skill_itself_ends_what_is_open_about_it():
    """A right answer about another skill can speak against the mistake, and the rubric may verify the skill
    with that. Nothing was shown about the skill itself since, so it stays open until something is."""
    for seed in range(40):
        s = random_record(900 + seed, 45)
        last = {}
        for e, state, out in projection.steps(s.events):
            for kc, t in state["whole"]["skills"].items():
                ended = (t["ended"] or {}).get("seq")
                if ended != last.get(kc) and ended == e["seq"]:
                    assert any(r["kc_id"] == kc and r["is_primary"] and r["classification"] == "independent_correct" for r in out), (seed, kc)
                last[kc] = ended


def by_hand(events, kc, k, at, since=None):
    """Does the rubric's own ledger verify the skill at this time by the first `k` facts? `since`: without what was
    right from there on."""
    gone = projection.invalidated(events)
    state, rows_ = projection.fold(events[:k], state={**projection.empty(), "invalid": sorted(gone)})
    led, of = assessment.ledger_empty(), {}
    for r in rows_:
        of.setdefault(r["event_id"], []).append(r)
    for e in events[:k]:
        assessment.ledger_add(led, e, of.get(e["id"], []))
    if since is not None:
        led["rows"] = [x for x in led["rows"] if x["outcome"] == "-" or x["seq"] < since]
        for m in state["misconceptions"].values():
            m["counter"] = [c for c in m["counter"] if c["seq"] < since]
    return assessment.judge_all(at, k, state, led, {}, only={kc})[kc]["result"] == "verified"


def test_what_is_open_is_what_the_two_rules_say_answer_by_answer():
    """The kept state against both rules by hand: the follow-up's own (`note`), and the rubric's whole ledger judged
    with and without what was right since the last trouble, on the record without what was withdrawn."""
    ended = 0
    for seed in (0, 3, 9, 11, 12, 16):
        s = random_record(500 + seed, 40)
        held, hand = projection.fold(s.events)[0]["whole"]["skills"], {}
        for kc, e in projection.entries(s.events):
            hand[kc] = follow_ups.note(kc, hand.get(kc), e)
            f = hand[kc]
            if e["cls"] != "independent_correct" or f is None or f["last"]["instance"] == e["instance"]:
                continue
            began = min(x["seq"] for x in s.events if x["instance_id"] == f["last"]["instance"])
            if by_hand(s.events, kc, e["seq"], e["at"]) and not by_hand(s.events, kc, e["seq"], e["at"], since=began):
                hand[kc], ended = None, ended + 1
        read = {kc: follow_ups.read(kc, t["open"]) for kc, t in held.items()}
        assert read == {kc: follow_ups.read(kc, f) for kc, f in hand.items()}, seed
    assert ended >= 3                                                                # and it did happen in these records


# ── a withdrawn question in a long record ──────────────────────────────────────

def withdraw(s, *instances):
    s.add("evidence_invalidated", {"instance_ids": list(instances), "reason": "test", "by": "QA"}, instances[-1])


@pytest.mark.parametrize("many", [0, 39, 40, 41, 100])
def test_only_what_rested_on_the_withdrawn_question_goes(many):
    s = Learner()
    a = s.did(FIRST, "order", "helped")
    again(s, many)
    withdraw(s, a)
    assert skill(s).follow is None                                                   # its only support

    s = Learner()
    a = s.did(FIRST, "order", "corrected", mids=["move-before-link"])
    b = s.did(FIRST, "order", "corrected", mids=["move-before-link"])
    again(s, many)
    withdraw(s, a)
    f = skill(s).follow
    assert (f.misses, f.instance, f.repeated, f.first_in) == (1, b, (), (("move-before-link", b),))      # the other one stands
    withdraw(s, b)
    assert skill(s) is None or skill(s).follow is None


@pytest.mark.parametrize("many", [0, 40, 100])
def test_an_answer_that_closed_it_opens_it_again_when_it_is_withdrawn(many):
    s = opened("helped")
    again(s, many)
    done = s.did(ELSEWHERE, "order")
    again(s, many)
    assert skill(s).follow is None
    withdraw(s, done)
    now = skill(s)
    assert now.state == "open" and now.right == 0 and now.follow.again == 2 * many


# ── what is kept, and how much of it ───────────────────────────────────────────

ITEMS = [(FIRST, "order"), (SAME_OP, "pick"), (ELSEWHERE, "order"), ("op:insertAtTail:fill_blank", "line0"), ("op:removeAtHead:fill_blank", "line0"),
         ("op:removeAtTail:find_bug", "line"), ("op:removeAtHead:fill_blank", "line1"), ("op:deleteEntireList:fill_blank", "line1")]


def random_record(seed, answers=70):
    r, s, given = random.Random(seed), Learner(), []
    for i in range(answers):
        if r.random() < .12:
            s.session(f"tr_{i}", hours=r.choice([1, 30]))
        item, target = r.choice(ITEMS)
        how = r.choices(["right", "corrected", "wrong", "helped"], [6, 2, 1, 2])[0]
        given.append(s.did(item, target, how, intra=3 if "find_bug" in item else 2, again=r.random() < .5,
                           mids=["move-before-link"] if r.random() < .3 else (), purpose=r.choice(["practice", "practice", "transfer"])))
        if r.random() < .05:
            withdraw(s, r.choice(given))
    return s


def plain(skills):
    """A tally without the ids it keeps only while a question is on screen."""
    out = copy.deepcopy(skills)
    for t in out.values():
        for c in (t["wrong"], t["row"], *([t["open"]["missed"], t["open"]["again"]] if t["open"] else [])):
            c.pop("on")
        if t["open"]:
            near = t["open"]["last"]["instance"]
            for k in ("helped", "right"):
                t["open"][k] = [w for w in t["open"][k] if w[0] == near]
    return out


@pytest.mark.parametrize("seed", range(12))
def test_what_is_kept_answer_by_answer_is_what_the_whole_list_adds_up_to(seed):
    s = random_record(seed)
    state, _ = projection.fold(s.events)
    everything = projection.entries(s.events)
    whole, listed = plain(state["whole"]["skills"]), plain(tally.of(everything))
    for t in (*whole.values(), *listed.values()):
        del t["open"], t["ended"]                    # the rubric has a word in these: ..._what_the_two_rules_say_answer_by_answer
    assert whole == listed
    mine = [(kc, e) for kc, e in everything if e["run"] == state["plan"]["run"]]
    assert plain(state["plan"]["skills"]) == plain(tally.of(mine))
    of_plan = {}
    for kc, e in mine:
        of_plan.setdefault(kc, []).append(e)
    follows = {k: v.follow for k, v in n.skills(s.record(only_run=state["plan"]["run"])).items() if v.follow}
    assert follows == follow_ups.outstanding(of_plan)


@pytest.mark.parametrize("seed", range(6))
def test_nothing_is_decided_from_the_list_that_is_cut_off(monkeypatch, seed):
    s = random_record(100 + seed)
    monkeypatch.setattr(projection, "LOG_MAX", 40)
    was = s.record()
    monkeypatch.setattr(projection, "LOG_MAX", 1)
    now = s.record()
    assert all(len(es) <= 1 for es in now.log.values()) and any(len(es) > 1 for es in was.log.values())
    assert n.skills(now) == n.skills(was) and n.on_map(now) == n.on_map(was)


def test_the_stored_record_does_not_grow_with_the_number_of_answers():
    s = opened("corrected")
    size = {}
    for i in range(1, 401):
        again(s, 1, *[(FIRST, "order"), (SAME_OP, "pick"), ("op:insertAtTail:fill_blank", "line0")][i % 3])
        if i in (120, 400):
            state, _ = projection.fold(s.events)
            size[i] = len(json.dumps({k: state[k] for k in ("whole", "plan")}))
            assert max(len(es) for es in state["log"].values()) <= projection.LOG_MAX
            assert skill(s).state == "open"
    assert size[400] <= size[120] * 1.1 and size[400] < 20_000


def test_what_speaks_against_a_misconception_does_not_grow_with_repeats():
    """Every repeat of a question offers the same wrong choices again. The strong signs are few and kept
    one by one; of the others only the number is asked for, and it is still right."""
    s, size = Learner(), {}
    s.did(FIRST, "order", "corrected", mids=["move-before-link"])
    s.did(ELSEWHERE, "order", mids=["move-before-link"])
    for i in range(1, 301):
        s.did(FIRST, "order", mids=["move-before-link"], again=True)
        if i in (20, 300):
            m = projection.fold(s.events)[0]["misconceptions"]["move-before-link"]
            size[i] = len(json.dumps(m))
            assert len(m["counter"]) == sum(c["strong"] for c in m["counter"]) == 1 and projection.counters(m) == 1 + i
    assert size[300] <= size[20] + 10


# ── through the real routes ───────────────────────────────────────────────────

def seen_everywhere(s, kc):
    """Is this skill open? Asked of every reader at once."""
    rec, table = record(s)
    s.db.expire_all()
    uid = s.current["user"].id
    page = next(k for k in teacher_path.read(s.db, uid)["skills"] if k["id"] == kc)
    who = outcomes._Learner(s.db, s.db.query(LearnerProfile).filter_by(user_id=uid).one())
    said = memory.build_context(s.db, uid, goal=kc)["context"]                        # what Group B's planner may remember
    on_the_map = {c.get("skill") for c in pathway.for_map(s.db, uid, "singly", "agent_practice").cards}
    return {"cards": table[kc].follow is not None, "teacher": page["open"] is not None, "map": kc in on_the_map,
            "difficulty": any(d["skill"] == kc and d["next_alone"] == "not_seen" for d in outcomes.difficulties(who)),
            "needs": any(n["skill"] == kc and n["end"] == "open" for n in outcomes.needs(who)),
            "episodes": any(e["kc"] == kc and e["unresolved"] for e in said["episodes"]),
            "unverified": assessment.current(s.db, uid)["judgements"][kc]["result"] != "verified"}


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_every_reader_still_sees_it_after_many_lessons_of_the_same_exercise(s, monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    monkeypatch.setattr(decisions, "RATE_PER_MIN", 10_000)                           # a year of lessons in one minute
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank", intra=3, every=True)
    helped(s)
    for _ in range(41):
        agree(s, op="removeAtHead", restart=True)
        if s.view["screen"] == "welcome":
            move(s, "start")
        right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    assert all(seen_everywhere(s, "KC07").values())
    rec, table = record(s)
    assert table["KC07"].follow.again == 41 and len(rec.log["KC07"]) == projection.LOG_MAX
    assert (rec.judged.get("KC07") or {}).get("result") != "verified"                # repeats verified nothing
    row = rows(s, kind="between")[-1]
    assert (row.executed or row.proposed)["basis"]["path"]["skill"] == "KC07"        # and the next question is about it
    if policy == "agent_memory":
        assert next(r for r in row.input["skills"] if r["skill"] == "KC07")["state"] == "open"


def test_the_memory_ablation_still_goes_by_its_own_plan_alone(s, monkeypatch):
    """`agent` sees one plan. What was open in an earlier one stays out of it, and is there again
    when that plan is asked for by name."""
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank", intra=3, every=True)
    first = s.view["run_id"]
    helped(s)
    agree(s, op="removeAtHead", restart=True)
    if s.view["screen"] == "welcome":
        move(s, "start")
    second = s.view["run_id"]
    right(s)
    assert second != first
    whole, older, own = record(s)[1], record(s, only_run=first)[1], record(s, only_run=second)[1]
    assert whole["KC07"].follow and older["KC07"].follow and (own.get("KC07") is None or own["KC07"].follow is None)
    assert older["KC07"].follow.again == 0 and whole["KC07"].follow.again == 1       # the other plan's repeat is not in it
    assert record(s, only_run="tr_nobody")[1].get("KC07", n.Skill("KC07", "unseen", None)).follow is None


def profile_of(s):
    s.db.expire_all()
    return s.db.query(LearnerProfile).filter_by(user_id=s.current["user"].id).one()


def judgements(s):
    now = assessment.current(s.db, s.current["user"].id)["judgements"]
    return {k: {a: b for a, b in v.items() if a != "at"} for k, v in now.items()}


@pytest.mark.parametrize("kept_as", ["before this was kept", "under another rule", "before it was kept how an answer came right"])
def test_a_record_kept_before_is_made_again_from_its_facts(s, monkeypatch, kept_as):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank", intra=3, every=True)
    helped(s)
    to_result(s)
    before = record(s)[1]
    judged = judgements(s)
    p = profile_of(s)
    held = dict(p.recent_exposures)
    if kept_as == "before this was kept":
        for k in ("whole", "plan", "adds_up"):
            held.pop(k)
        held["log"] = {k: v[-1:] for k, v in held["log"].items()}                    # ... and its list was cut
    elif kept_as.startswith("before it was kept how"):                               # k3
        held["adds_up"] = f"{follow_ups.rule()}/k3"
        for rec in ("whole", "plan"):
            held[rec] = {**held[rec], "skills": {kc: {k: v for k, v in t.items() if k not in ("came", "ever")}
                                                 for kc, t in held[rec]["skills"].items()}}
    else:
        held["adds_up"] = "fu1/other"
        held["whole"] = tally.record()
    p.recent_exposures = held
    s.db.commit()
    n_facts = len(facts(s))
    assert not projection.kept(profile_of(s))
    assert record(s)[1] == before and judgements(s) == judged
    the_map(s)
    assert not projection.kept(profile_of(s)) and len(facts(s)) == n_facts           # reading writes nothing
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    move(s, "next")
    right(s)
    assert projection.kept(profile_of(s))                                            # the next answer writes it back
    now = profile_of(s)
    whole, _ = projection.rebuild(s.db, now)
    assert projection.normalized(projection.state_of(now)) == projection.normalized(whole)


def test_a_change_of_the_rubrics_numbers_is_another_rule(monkeypatch):
    was = follow_ups.rule()
    real = assessment.knobs
    follow_ups._asks.cache_clear(), follow_ups.rule.cache_clear()
    try:
        monkeypatch.setattr(assessment, "knobs", lambda kc, *a: dict(real(kc, *a), after_failure_successes=3))
        assert follow_ups.rule() != was
        s = opened("corrected")
        s.did(SAME_OP, "pick")
        s.did(ELSEWHERE, "order")
        assert skill(s).follow is not None                                           # two were enough under the other one
    finally:
        monkeypatch.undo()
        follow_ups._asks.cache_clear(), follow_ups.rule.cache_clear()
    assert follow_ups.rule() == was

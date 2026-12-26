"""TA6.6 Phase B: which question comes next, when it ends and why (placement_engine.py), with
the teaching choices in a file of their own (placement_rules.v1.json, `pr1`).

The engine is pure, so every way through the route is walked here: right, missed or skipped at
each question. Then the synthetic learners of the brief, one at a time. The last part changes
the rules file and nothing else, and the behaviour changes: a teacher's decision needs no new
code.
"""
import copy

import pytest

from app.services.teaching import catalog, placement_bank as bank, placement_engine as engine

RULES, BANK = engine.load(), bank.items()
SHORT = {k.split(":")[1]: k for k in BANK}                     # D1 -> lab:D1, P01 -> pb:P01


def walk(picks=None, *, rules=RULES, items=BANK, assisted=(), seen=(), default="correct", withdrawn=(), barred=()):
    """Answer the route: `picks` = question -> correct / wrong / unsure / skipped. `withdrawn`:
    found faulty as soon as they are answered. `barred`: withdrawn before that, elsewhere.
    Returns the log and the exit."""
    log, picks = [], picks or {}
    while True:
        move = engine.next_move(rules, items, log, {SHORT[q] for q in barred})
        if isinstance(move, engine.Exit):
            return log, move
        short = move.item.split(":")[1]
        log.append({"step": move.step, "item": move.item, "outcome": picks.get(short, default),
                    "assisted": short in assisted, "seen_before": short in seen, "withdrawn": short in withdrawn})
        assert len(log) < 30, "the route does not end"


def result(picks=None, **kw):
    log, ended = walk(picks, **kw)
    return engine.outcome(kw.get("rules", RULES), kw.get("items", BANK), log, ended,
                          barred={SHORT[q] for q in kw.get("barred", ())})


def asked(out):
    return [e["item"].split(":")[1] for e in out["log"]]


def with_rules(**changes):
    rules = copy.deepcopy(RULES)
    rules.update(changes)
    return rules


@pytest.fixture(scope="module")
def every_way():
    """Every series of right / wrong / skipped answers, to its end. ("Not sure" routes like a
    wrong answer in `pr1`: test_not_sure_routes_like_a_miss_and_is_never_called_one.)"""
    out = []

    def on(log):
        move = engine.next_move(RULES, BANK, log)
        if isinstance(move, engine.Exit):
            out.append((log, move))
            return
        for outcome in ("correct", "wrong", "skipped"):
            on([*log, {"step": move.step, "item": move.item, "outcome": outcome, "assisted": False, "seen_before": False,
                       "withdrawn": False}])
    on([])
    return out


# ── every way through ─────────────────────────────────────────────────────────

def test_every_way_through_is_short_asks_nothing_twice_and_says_why_it_ended(every_way):
    part = {s["id"]: s["part"] for s in RULES["route"]}
    assert len(every_way) > 5000
    for log, ended in every_way:
        items = [e["item"] for e in log]
        assert 2 <= len(items) <= engine.most(RULES) == 10
        assert len(set(items)) == len(items)
        assert sum(part[e["step"]] == "first" for e in log) <= 6 and sum(part[e["step"]] == "more" for e in log) <= 4
        assert ended.reason in engine.EXITS and ended.why
        assert ended.reason not in (engine.STOPPED, engine.CHOSE_UNIT)      # only the learner does these
        assert (ended.reason == engine.MISSING) == bool(ended.missing)
        assert (ended.reason == engine.SKIPPED) == (not any(e["outcome"] != "skipped" for e in log))


def test_a_missing_prerequisite_always_comes_with_a_place_to_begin(every_way):
    seen = set()
    for log, ended in every_way:
        if ended.reason == engine.MISSING:
            start = engine.start_with(engine.Reading(RULES, BANK, log), ended.missing)
            assert start["say"] and start["operation"] and start["about"]
            seen.add((ended.rule, start["skill"], start["unit"]))
            if start["unit"] == "walk":                                      # Unit 2 only after Unit 1's own question
                assert next(e["outcome"] for e in log if e["step"] == "front") == "correct"
    assert seen == {("cannot_follow_arrows", "KC01", "front"), ("pointer_or_arrow", "KC03", "front"),
                    ("cannot_walk", "KC06", "walk"), ("cannot_walk", "KC06", "front"), (None, "KC07", "front")}


def test_nobody_gets_a_long_run_of_misses(every_way):
    """The route stops, or leaves a unit out, before a learner misses question after question."""
    longest = 0
    for log, _ in every_way:
        run = 0
        for e in log:
            run = run + 1 if e["outcome"] == "wrong" else 0
            longest = max(longest, run)
    assert longest == 4


def test_every_skill_is_in_one_group_and_every_step_is_accounted_for(every_way):
    for log, ended in every_way[::37]:
        out = engine.outcome(RULES, BANK, log, ended)
        grouped = [k for g in engine.GROUPS for k in out["groups"][g]]
        assert sorted(grouped) == sorted(catalog.kcs())                      # each once
        steps = [e["step"] for e in out["log"]] + [n["step"] for n in out["not_asked"]]
        assert sorted(steps) == sorted(s["id"] for s in RULES["route"])
        assert sum(c["asked"] for c in out["coverage"]) == out["asked"] == len(log)
        assert [c["area"] for c in out["coverage"]] == list(bank.AREAS)      # the units nobody asked about too


def test_the_same_answers_give_the_same_way(every_way):
    for log, ended in every_way[::101]:
        again, again_ended = walk({e["item"].split(":")[1]: e["outcome"] for e in log})
        assert again == log and again_ended == ended


# ── the learners of the brief ─────────────────────────────────────────────────

def test_all_right_ends_complete_after_a_look_at_the_last_unit():
    out = result()
    assert asked(out) == ["D1", "P01", "D2", "P04", "P05", "P07", "P08", "P10", "P11"]
    assert out["exit"]["reason"] == engine.COMPLETE and out["exit"]["by"] == "rules" and out["exit"]["start_with"] is None
    assert out["groups"] == {"demonstrated": ["KC02", "KC03", "KC06", "KC07", "KC10", "KC11", "KC12"],
                             "needs_practice": [], "worth_checking": [],
                             "not_assessed": ["KC01", "KC04", "KC05", "KC08", "KC09"]}
    assert out["proposed"] is True                                   # most of it rests on unreviewed skills
    # what was shown here is one answer each, and the record says so
    assert out["skills"]["KC06"] | {"group": None} == {
        "answered": 1, "right": 1, "alone": 1, "right_helped": 0, "right_seen_before": 0, "wrong": 0, "unsure": 0,
        "skipped": 0, "withdrawn": 0, "not_right": 0, "items": ["pb:P04"], "proposed": True, "why": "right_alone",
        "group": None}


def test_trouble_reading_arrows_ends_early_with_a_place_to_begin_and_open_unknowns():
    out = result({"D1": "wrong", "D1a": "wrong"})
    assert asked(out) == ["D1", "D1a"]
    e = out["exit"]
    assert (e["reason"], e["rule"], e["missing"]) == (engine.MISSING, "cannot_follow_arrows", ["KC01", "KC02"])
    assert (e["start_with"]["unit"], e["start_with"]["operation"]) == ("front", "insertAtHead")
    # one miss on each skill, two on following an arrow: the groups say what the exit says
    assert out["groups"]["needs_practice"] == ["KC01", "KC02"] and out["groups"]["worth_checking"] == []
    assert {out["skills"][k]["why"] for k in ("KC01", "KC02")} == {"missed_together"}
    assert {c["area"]: c["asked"] for c in out["coverage"]} == {
        "foundations": 2, "front": 0, "walk": 0, "sweep": 0, "two_pointers": 0, "compose": 0}
    assert {n["step"] for n in out["not_asked"] if n["part"] == "first"} == {"front", "links", "walk", "sweep", "two_pointers"}


def test_a_slip_is_not_a_gap():
    out = result({"D1": "wrong"})
    assert asked(out)[:3] == ["D1", "D1a", "P01"] and out["exit"]["reason"] == engine.COMPLETE
    assert out["skills"]["KC02"]["why"] == "missed_once" and "KC02" in out["groups"]["worth_checking"]
    assert "KC01" in out["groups"]["demonstrated"]


def test_two_answers_that_disagree_are_worth_checking_not_a_grade():
    """The faculty demo: moving a pointer is right once and wrong once."""
    out = result({"D2": "wrong"})
    assert asked(out)[2:4] == ["D2", "D2a"]
    assert out["skills"]["KC03"] | {"items": None} == {
        "answered": 2, "right": 1, "alone": 1, "right_helped": 0, "right_seen_before": 0, "wrong": 1, "unsure": 0,
        "skipped": 0, "withdrawn": 0, "not_right": 1, "items": None, "proposed": False, "why": "mixed",
        "group": "worth_checking"}
    assert out["exit"]["reason"] == engine.COMPLETE and "KC07" in out["groups"]["demonstrated"]
    missed_both = result({"D2": "wrong", "D2a": "wrong"})
    assert missed_both["exit"]["missing"] == ["KC03"] and missed_both["groups"]["needs_practice"] == ["KC03"]


def test_right_traversal_and_a_wrong_stop_is_about_where_to_stop():
    out = result({"P04": "wrong"})
    assert asked(out)[3:5] == ["P04", "P03"] and "D3" not in asked(out)
    assert out["skills"]["KC06"]["why"] == "mixed" and "KC06" in out["groups"]["worth_checking"]
    both = result({"P04": "wrong", "P03": "wrong"})
    assert asked(both)[3:6] == ["P04", "P03", "D3"]                  # can they follow the walk at all? yes
    assert both["groups"]["needs_practice"] == ["KC06"] and "KC05" in both["groups"]["demonstrated"]
    assert both["exit"]["reason"] == engine.COMPLETE                 # the other units are still looked at


def test_three_misses_about_walking_stop_the_questions_at_unit_two():
    out = result({"P04": "wrong", "P03": "wrong", "D3": "wrong"})
    assert (out["exit"]["rule"], out["exit"]["missing"]) == ("cannot_walk", ["KC06", "KC05"])
    assert (out["exit"]["start_with"]["unit"], out["exit"]["start_with"]["operation"]) == ("walk", "insertAtTail")
    assert asked(out)[-1] == "D3" and {"P05", "P07"}.isdisjoint(asked(out))
    assert out["groups"]["needs_practice"] == ["KC05", "KC06"]
    assert "KC11" in out["groups"]["not_assessed"]                   # not asked is unknown, never weak


@pytest.mark.parametrize("front", ["wrong", "unsure", "skipped"])
def test_unit_two_is_no_place_to_begin_when_unit_one_was_not_answered_right(front):
    """Only where to begin changes. What is said to be missing, and what the one answer about
    Unit 1 is taken to show, stay what they were."""
    out = result({"P01": front, "P04": "wrong", "P03": "wrong", "D3": "wrong", "D4": "correct"})
    start = out["exit"]["start_with"]
    assert (out["exit"]["rule"], out["exit"]["missing"]) == ("cannot_walk", ["KC06", "KC05"])
    assert (start["unit"], start["operation"], start["skill"]) == ("front", "insertAtHead", "KC06")
    assert start["about"] == RULES["start_with"]["KC06"]["about"] and start["say"].startswith("Unit 1")
    assert "KC07" not in out["groups"]["needs_practice"]
    without = with_rules(start_with={k: {f: x for f, x in s.items() if f != "unless"}
                                     for k, s in RULES["start_with"].items()})
    again = result({"P01": front, "P04": "wrong", "P03": "wrong", "D3": "wrong", "D4": "correct"}, rules=without)
    assert again["exit"]["start_with"]["unit"] == "walk"                     # the choice is the file's, not the engine's


def test_strong_foundations_and_a_weak_merge_point_at_unit_four():
    out = result({"P08": "wrong"})
    assert asked(out) == ["D1", "P01", "D2", "P04", "P05", "P07", "P08"]   # no compulsory easy repeats
    assert out["exit"]["reason"] == engine.COMPLETE
    assert out["skills"]["KC11"]["why"] == "mixed" and out["groups"]["worth_checking"] == ["KC11"]


def test_a_unit_that_needs_a_missed_skill_is_left_out():
    out = result({"P01": "wrong", "D4": "wrong"})
    assert asked(out)[:5] == ["D1", "P01", "D2", "D4", "P04"] and "P05" not in asked(out)
    assert out["groups"]["needs_practice"] == ["KC07"]
    assert {"step": "sweep", "part": "first", "why": "prerequisite", "skills": ["KC07"]} in out["not_asked"]
    assert out["exit"]["reason"] == engine.MISSING and out["exit"]["rule"] is None
    assert out["exit"]["start_with"]["skill"] == "KC07"


def test_a_second_look_is_only_taken_where_it_can_be_read():
    """D4 rests on D1 and D2. When one of those was missed, a miss there says nothing new about
    keeping a reference, so it is not asked and the first miss stays one miss."""
    for slip in ("D1", "D2"):
        out = result({slip: "wrong", "P01": "wrong"})
        assert "D4" not in asked(out) and out["skills"]["KC07"]["not_right"] == 1
        assert "KC07" in out["groups"]["worth_checking"]
    assert "D4" in asked(result({"P01": "wrong"}))


def test_a_second_miss_on_keeping_a_node_is_asked_for_only_when_it_is_the_only_one():
    assert "P02" not in asked(result({"P05": "wrong"}))              # Unit 1's answer is already there
    assert asked(result({"P01": "skipped", "P05": "wrong"}))[4:7] == ["P05", "P02", "P07"]
    assert "KC07" in result({"P01": "skipped", "P05": "wrong", "P02": "wrong"})["groups"]["needs_practice"]


def test_the_extra_questions_run_out_before_the_questions_do():
    out = result({"D1": "wrong", "D2": "wrong", "P04": "wrong", "P03": "wrong", "P07": "wrong"})
    assert out["asked"] == 10 and out["exit"]["reason"] == engine.LIMIT
    assert {"step": "merge", "part": "more", "why": "limit"} in out["not_asked"]


# ── four different things that are not a right answer ──────────────────────────

def test_not_sure_routes_like_a_miss_and_is_never_called_one():
    out = result({"D1": "unsure", "D1a": "unsure"})
    assert out["exit"]["rule"] == "cannot_follow_arrows"
    assert [e["outcome"] for e in out["log"]] == ["unsure", "unsure"]
    assert (out["skills"]["KC02"]["unsure"], out["skills"]["KC02"]["wrong"]) == (1, 0)
    assert result({"D2": "unsure"})["skills"]["KC03"]["why"] == "mixed"


def test_a_skipped_question_says_nothing_and_the_next_one_comes():
    out = result({"P04": "skipped"})
    assert "P03" not in asked(out)                                   # no second look at something not answered
    assert out["skills"]["KC06"]["skipped"] == 1 and out["skills"]["KC06"]["answered"] == 0
    assert "KC06" in out["groups"]["not_assessed"] and out["skills"]["KC06"]["why"] == "skipped"
    assert out["answered"] == out["asked"] - 1
    assert next(c for c in out["coverage"] if c["area"] == "walk") == {"area": "walk", "asked": 1, "answered": 0,
                                                                       "withdrawn": 0}


def test_every_question_skipped_is_a_skip_not_a_result():
    out = result(default="skipped")
    assert out["exit"]["reason"] == engine.SKIPPED and out["exit"]["by"] == "learner"
    assert out["answered"] == 0 and out["groups"]["not_assessed"] == list(catalog.kcs())


def test_an_answer_after_the_example_is_not_shown_on_their_own():
    out = result(assisted=("D1", "D2"))
    assert out["groups"]["worth_checking"] == ["KC02", "KC03"] and out["groups"]["needs_practice"] == []
    assert out["skills"]["KC02"]["why"] == "right_after_help" and out["exit"]["reason"] == engine.COMPLETE
    assert out["exit"]["start_with"] is None                         # that alone sends nobody to Unit 1
    assert engine.counts_as_help(RULES, "lab:D2a") and not engine.counts_as_help(RULES, "pb:P01")


def test_a_question_seen_before_is_not_new_evidence():
    out = result(seen=("D1",))
    assert out["skills"]["KC02"]["why"] == "right_seen_before" and "KC02" in out["groups"]["worth_checking"]


# ── a question that was found faulty ──────────────────────────────────────────

def test_a_withdrawn_answer_leads_where_no_answer_would(every_way):
    """Whatever they answered: the next question, every stop and every group are those of a
    question that was asked and has no answer. One thing differs: they did answer, so an attempt
    whose answers are all withdrawn does not end as one in which nothing was answered."""
    checked = 0
    for log, _ in every_way[::29]:
        for n in range(1, len(log) + 1):
            for i, e in enumerate(log[:n]):
                if e["outcome"] == "skipped":
                    continue
                gone = [dict(x, withdrawn=j == i) for j, x in enumerate(log[:n])]
                never = [dict(x, outcome="skipped") if j == i else x for j, x in enumerate(log[:n])]
                got, want = engine.next_move(RULES, BANK, gone, {e["item"]}), engine.next_move(RULES, BANK, never)
                if isinstance(want, engine.Exit) and want.reason == engine.SKIPPED:
                    assert got.reason in (engine.COMPLETE, engine.LIMIT)
                else:
                    assert got == want, (e["item"], [(x["item"], x["outcome"]) for x in log[:n]])
                a, b = engine.grouped(RULES, BANK, gone), engine.grouped(RULES, BANK, never)
                assert {k: c["group"] for k, c in a.items()} == {k: c["group"] for k, c in b.items()}
                checked += 1
    assert checked > 3000


def test_a_withdrawn_miss_does_not_end_it_and_is_no_need():
    """The two answers that end it early ("cannot read arrows"), one of them withdrawn."""
    both = {"D1": "wrong", "D1a": "wrong"}
    assert result(both)["exit"]["rule"] == "cannot_follow_arrows"
    for gone, stands, left in (("D1", "KC01", "KC02"), ("D1a", "KC02", "KC01")):
        out = result(both, withdrawn=(gone,))
        assert asked(out)[:3] == ["D1", "D1a", "P01"] and out["exit"]["reason"] == engine.COMPLETE
        assert out["groups"]["needs_practice"] == [] and out["groups"]["worth_checking"] == [stands]
        assert (out["skills"][left]["group"], out["skills"][left]["why"]) == ("not_assessed", "withdrawn")
    out = result(both, withdrawn=("D1", "D1a"))
    assert out["groups"]["worth_checking"] == out["groups"]["needs_practice"] == []


def test_a_withdrawn_question_is_counted_as_that_and_as_nothing_else():
    out = result({"D2": "wrong"}, withdrawn=("D2",))                 # no second look: there is no miss to look at again
    assert "D2a" not in asked(out)
    assert out["skills"]["KC03"] | {"items": None} == {
        "answered": 0, "right": 0, "alone": 0, "right_helped": 0, "right_seen_before": 0, "wrong": 0, "unsure": 0,
        "skipped": 0, "withdrawn": 1, "not_right": 0, "items": None, "proposed": False, "why": "withdrawn",
        "group": "not_assessed"}
    assert out["log"][2]["outcome"] == "wrong" and out["log"][2]["withdrawn"] is True      # what they did stays
    assert (out["asked"], out["answered"], out["withdrawn"]) == (len(out["log"]), len(out["log"]) - 1, 1)
    assert out["coverage"][0] == {"area": "foundations", "asked": 2, "answered": 1, "withdrawn": 1}
    # a skip of a question that was withdrawn is no answer that was taken back
    out = result({"D1": "skipped"}, withdrawn=("D1",))
    assert (out["skills"]["KC02"]["withdrawn"], out["skills"]["KC02"]["skipped"]) == (1, 0)


@pytest.mark.parametrize("default", ["correct", "wrong", "skipped"])
@pytest.mark.parametrize("barred", [("D1",), ("D1a",), ("D1", "D1a"), ("P01",), ("P01", "D4"), ("D2",), ("P04",),
                                    ("P04", "D3"), ("P03", "D3a"), ("P05",), ("P07",), ("P08",)])
def test_a_question_withdrawn_before_its_answer_is_never_asked(barred, default):
    out = result(default=default, barred=barred)
    assert not set(barred) & set(asked(out)) and len(set(asked(out))) == len(asked(out)) <= engine.most(RULES)
    steps = [e["step"] for e in out["log"]] + [n["step"] for n in out["not_asked"]]
    assert sorted(steps) == sorted(s["id"] for s in RULES["route"])


def test_the_next_question_of_a_step_stands_in_for_a_withdrawn_one():
    out = result(barred=("P01",))
    assert asked(out)[:3] == ["D1", "D4", "D2"] and out["log"][1]["step"] == "front"
    out = result(barred=("P01", "D4"))                               # none left: the step says why it was not asked
    assert {"step": "front", "part": "first", "why": "withdrawn"} in out["not_asked"]
    assert "front" not in [e["step"] for e in out["log"]]


@pytest.mark.parametrize("question", ["D1", "D2", "P05", "P07"])
@pytest.mark.parametrize("miss", [(), ("P01",), ("P04", "P03"), ("P05",), ("P07", "D2")])
def test_withdrawn_before_or_after_the_answer_the_route_asks_the_same(question, miss):
    """Seen and cut off, or answered: a faulty question says nothing either way, so the rest is
    the same. Without D1 the route still looks at arrows (D1a), and P02 comes when Unit 1's own
    question has no answer."""
    picks = {q: "wrong" for q in miss}
    after = [q for q in asked(result(picks, withdrawn=(question,))) if q != question]
    assert asked(result(picks, barred=(question,))) == after
    if question == "D1":
        assert after[0] == "D1a"


def test_a_withdrawn_question_that_was_never_needed_says_nothing():
    """D1a comes only after a D1 without a right answer. D1 is right, so D1a stays "not needed"
    although it was withdrawn elsewhere, and no condition reads it as a question without an
    answer. With D1 missed it was needed, and then it is one."""
    route = copy.deepcopy(RULES["route"])
    next(s for s in route if s["id"] == "front_again")["when"] = {"skipped": "arrows_again"}      # it asks D4
    for picks, why, looks in (({}, "not_needed", False), ({"D1": "wrong"}, "withdrawn", True)):
        assert {"step": "arrows_again", "part": "more", "why": why} in result(picks, barred=("D1a",))["not_asked"]
        assert ("D4" in asked(result(picks, barred=("D1a",), rules=with_rules(route=route)))) is looks


def test_a_miss_in_unit_three_is_looked_at_again_when_unit_one_has_no_answer_left():
    assert "P02" not in asked(result({"P05": "wrong"}))
    for gone in ({"withdrawn": ("P01",)}, {"barred": ("P01", "D4")}):
        out = asked(result({"P05": "wrong"}, **gone))
        assert out[out.index("P05") + 1] == "P02"


def test_taking_back_the_only_answer_does_not_make_it_a_skip():
    """`skipped` opens a second attempt. They did answer, so there is none."""
    log = [{"step": "arrows", "item": "lab:D1", "outcome": "wrong", "assisted": False, "seen_before": False,
            "withdrawn": True}]
    assert engine.by_learner(log).reason == engine.STOPPED and engine.by_learner(log, unit=True).reason == engine.CHOSE_UNIT
    out = engine.outcome(RULES, BANK, log, engine.by_learner(log))
    assert (out["answered"], out["withdrawn"]) == (0, 1) and engine.SKIPPED in RULES["again_after"]


# ── the learner ends it ───────────────────────────────────────────────────────

def test_the_learners_own_exits():
    some = [{"step": "arrows", "item": "lab:D1", "outcome": "correct", "assisted": False, "seen_before": False}]
    only_skipped = [dict(some[0], outcome="skipped")]
    assert engine.by_learner(some).reason == engine.STOPPED
    assert engine.by_learner(some, unit=True).reason == engine.CHOSE_UNIT
    for log in ([], only_skipped):                                   # nothing answered: skipped, whatever they pressed
        assert engine.by_learner(log).reason == engine.by_learner(log, unit=True).reason == engine.SKIPPED
    out = engine.outcome(RULES, BANK, some, engine.by_learner(some), left_open="pb:P01")
    assert (out["exit"]["by"], out["left_open"], out["asked"]) == ("learner", "pb:P01", 1)
    assert {"step": "front", "part": "first", "why": "not_reached"} in out["not_asked"]


# ── a teacher's decision is a change of the file ───────────────────────────────

def test_fewer_questions():
    out = result(rules=with_rules(size={"first": 4, "more": 0}))
    assert asked(out) == ["D1", "P01", "D2", "P04"] and out["exit"]["reason"] == engine.LIMIT


def test_not_sure_no_longer_counts_like_a_miss():
    out = result({"D1": "unsure", "D1a": "unsure"}, rules=with_rules(difficulty=["wrong"]))
    assert out["exit"]["reason"] == engine.COMPLETE and "D1a" not in asked(out)
    assert out["skills"]["KC02"]["why"] == "unsure"


def test_only_questions_whose_skill_the_server_already_counts():
    rules = with_rules(ask_unreviewed=False)
    out = result(rules=rules)
    assert asked(out) == ["D1", "D4", "D2", "D3"] and out["proposed"] is False
    assert {n["step"]: n["why"] for n in out["not_asked"]}["sweep"] == "no_question"
    # a reviewed question is asked again, one at a time, without touching the engine
    items = copy.deepcopy(BANK)
    items["pb:P05"]["review"] = "reviewed"
    assert "P05" in asked(result(rules=rules, items=items))


def test_grouping_by_what_a_learner_did_and_not_by_skill():
    rules = with_rules(groups=dict(RULES["groups"], by="action"))
    out = result({"P05": "wrong"}, rules=rules)
    assert "KC07.link_before_move" in out["groups"]["demonstrated"]
    assert "KC07.save_first" in out["groups"]["worth_checking"]
    assert "KC07" in result({"P05": "wrong"})["groups"]["worth_checking"]   # one skill: the two disagree


def test_a_stricter_word_for_needs_practice():
    groups = copy.deepcopy(RULES["groups"])
    groups["rules"][1]["when"]["not_right_at_least"] = 3
    picks = {"P04": "wrong", "P03": "wrong"}
    assert "KC06" in result(picks)["groups"]["needs_practice"]
    assert "KC06" in result(picks, rules=with_rules(groups=groups))["groups"]["worth_checking"]


def test_an_early_stop_is_only_a_guess_about_each_skill():
    groups = dict(RULES["groups"], an_early_stop_is_a_need=False)
    out = result({"D1": "wrong", "D1a": "wrong"}, rules=with_rules(groups=groups))
    assert out["groups"]["worth_checking"] == ["KC01", "KC02"] and out["exit"]["missing"] == ["KC01", "KC02"]


def test_a_unit_is_not_left_out():
    rules = with_rules(leave_out=dict(RULES["leave_out"], when_its_own_skill_needs_practice=False))
    assert "P05" in asked(result({"P01": "wrong", "D4": "wrong"}, rules=rules))


# ── a rules file that does not hold together is caught ─────────────────────────

def _step(rules, name):
    return next(s for s in rules["route"] if s["id"] == name)


@pytest.mark.parametrize("change, says", [
    (lambda r: r["route"].append(dict(r["route"][0])), "two steps share one id"),
    (lambda r: r["size"].update(first=3), "more first questions than the size allows"),
    (lambda r: _step(r, "walk").update(ask=["pb:P99"]), "is not in the bank"),
    (lambda r: _step(r, "walk").update(ask=["pb:P12"]), "not for a placement"),
    (lambda r: _step(r, "links_again").update(when={"not_right": "walk"}), "unknown step"),       # it comes later
    (lambda r: _step(r, "links_again").pop("when"), "says when it is asked"),
    (lambda r: _step(r, "links_again").update(when={"maybe": "links"}), "unknown condition"),
    (lambda r: _step(r, "links_again").update(ask=["pb:P11"]), "no follow-up of"),
    (lambda r: r["not_on_the_route"].pop("pb:P06"), "neither on the route nor explained"),
    (lambda r: r["early_stop"][0].update(missing=["KC99"]), "missing skills"),
    (lambda r: r["start_with"].pop("KC06"), "no place to begin when KC06 is missing"),
    (lambda r: r["start_with"]["KC03"].update(operation="sortList"), "start_with KC03"),
    (lambda r: r["start_with"]["KC06"]["unless"][0].update(unit="compose"), "start_with KC06: no such place"),
    (lambda r: r["start_with"]["KC06"]["unless"][0].update(when={"right": "unit 1"}), "start_with KC06: unknown step"),
    (lambda r: r["start_with"]["KC06"]["unless"][0].pop("when"), "start_with KC06: a condition is one word"),
    (lambda r: r["start_with"]["KC06"]["unless"][0].pop("why"), "another place to begin says why"),
    (lambda r: r["groups"]["rules"].pop(), "the last group rule must fit everything"),
    (lambda r: r["groups"]["rules"][1]["when"].update(luck_at_least=1), "unknown bound"),
    (lambda r: r["groups"].pop("an_early_stop_is_a_need"), "an early stop is a need"),
    (lambda r: r["difficulty"].append("skipped"), "difficulty"),
    (lambda r: r["again_after"].append("whenever"), "again_after"),
    (lambda r: r["example"]["counts_as_help_on"].append("lab:tail"), "not in the bank"),
])
def test_a_broken_rules_file_is_caught(change, says):
    rules = copy.deepcopy(RULES)
    change(rules)
    problems = engine.check_rules(rules, BANK)
    assert [p for p in problems if says in p], problems


def test_unknown_rules_are_never_read_as_others(monkeypatch):
    assert not engine.known("pr9")
    with pytest.raises(engine.RulesError):
        engine.load("pr9")
    monkeypatch.setitem(engine.FILES, "pr9", engine.FILES["pr1"])      # the file says pr1
    with pytest.raises(engine.RulesError):
        engine.load("pr9")

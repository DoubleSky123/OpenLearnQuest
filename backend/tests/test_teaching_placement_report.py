"""TA6.6 Phase C: "Your learning profile" (placement_report.py, GET /api/teaching/me/placement).

First the page alone, for every way through the questions: what it may never say. A skill with
a miss is not "demonstrated", one miss is not a need, a skill nobody asked about is not a low
result, and an answer to a question that was found faulty is nowhere. Then through the real
routes: the faculty demo's mixed answers, partial, skipped and helped attempts, a correction
after the attempt ended, a refresh and a second visit, the unit they wanted, and what a page of
one learner never holds of another.

Synthetic answers. What the words do for a real learner is not known from any of this.
"""
import copy
import hashlib
import json
import random
import re
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import GameSession
from app.models.teaching import TeachingInstance
from app.services import curriculum
from app.services.teaching import catalog, placement_bank, placement_first, placement_report as report
from app.services.teaching import events as ev
from app.services.teaching import placement_engine as engine

from placement_walk import agree, attempts, choose, course_untouched, facts, one, outcome, place, run_of, walk
from test_teaching_events import agent  # noqa: F401  (a fixture)
from test_teaching_lesson import solve
from test_teaching_placement_engine import BANK, RULES, SHORT, every_way  # noqa: F401  (a fixture)
from test_teaching_placement_engine import walk as answers
from test_teaching_withdrawn import shown, withdraw

ORDER = ["demonstrated", "needs_practice", "worth_checking", "not_assessed"]
W = report.words()
NAME = {k: s["name"] for k, s in W["skills"].items()}
# words that would turn a few short questions into a verdict on a learner
# What learners would read. While nobody has, a change is a new hash here: read the diff. After
# that it is a new file (placement_report.FILES), or two learners' profiles say other things under one name.
FROZEN = {"rp1": "4a80d79dc8a77b5c"}
VERDICTS = re.compile(r"master|verified|\bfail|\bweak|\bbad\b|\bpoor|\bscore|%|\bwrong\b|mistakes? you|misconception|KC\d", re.I)


@pytest.fixture(autouse=True)
def _placement_first(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")


# ── the page alone ─────────────────────────────────────────────────────────────

def ended(log, move, **more):
    """An ended attempt as the facts give it back (placement_first.attempts)."""
    log = [dict(e, instance=f"ti_{i}", outcome=e["outcome"]) for i, e in enumerate(log)]
    out = engine.outcome(RULES, BANK, log, move)
    return {"id": "pa_1", "version": placement_first.VERSION, "bank": "pb1", "rules": "pr1",
            "status": placement_first.ENDED, "log": log, "preferred": None, "outcome": out, **more}


def page_of(log, move, suggestion=None, **more):
    f = report.found([ended(log, move, **more)])
    assert not isinstance(f, str), f
    return report.page(f, "2026-12-25", suggestion=suggestion)


def by_name(page):
    return {i["name"]: (g["key"], i) for g in page["groups"] for i in g["items"]}


def words_of(page):
    """The whole page as text, the arrows in it as they are."""
    return json.dumps(page, ensure_ascii=False)


def everything_said(page):
    out = [page["mira"]["title"], page["mira"]["text"], page["size"]["text"], page["partial"] or "", page["preferred"] or ""]
    for g in page["groups"]:
        out += [g["title"], g["note"], g["empty"]]
        for i in g["items"]:
            out += [i["name"], i["why"], *(h["text"] for h in i["happened"])]
    return [t for t in (*out, *(c["text"] for c in page["coverage"])) if t]


def test_no_way_through_the_questions_ends_in_a_false_claim(every_way):
    """Every series of right, wrong and skipped answers. Counted here from the answers alone, not
    through the engine's own table."""
    said = {"mixed": 0, "earlier": 0}
    for log, move in every_way:
        if move.reason == engine.SKIPPED:
            continue
        f = report.found([ended(log, move)])
        group = {k: c["group"] for k, c in f.table.items()}
        for skill in {BANK[e["item"]]["skill"] for e in log}:
            got = [e["outcome"] for e in log if BANK[e["item"]]["skill"] == skill]
            right, missed = got.count("correct"), got.count("wrong")
            if missed:
                assert group[skill] != "demonstrated", (skill, got)
            if right and missed:
                assert group[skill] == "worth_checking", (skill, got)          # they disagree: uncertain, either way
            if group[skill] == "demonstrated":
                assert right and not missed
            if group[skill] == "needs_practice":
                assert missed and not right
                # a single miss alone is no need: a related one stopped the questions with it
                assert missed > 1 or f.table[skill]["why"] == "missed_together", (skill, got)
            if not right and not missed:
                assert group[skill] == "not_assessed", (skill, got)
        s = report.start(f)
        unit = report.UNIT[s.unit][1]
        assert s.operation == unit.ops[0] and s.cause
        misses = [e for e in log if e["outcome"] == "wrong"]
        assert (s.code == "all_right") == (not misses and {report.UNIT[c["area"]][0] for c in engine.coverage(BANK, log)
                                                            if c["area"] in report.UNIT and c["answered"]} == {1, 2, 3, 4, 5})
        assert bool(s.question) == bool(misses)                                # a reason names a miss only when there is one
        if s.code == "mixed":                                                  # "one of your two answers": counted again here
            got = [e["outcome"] for e in log if BANK[e["item"]]["skill"] == s.skill and e["outcome"] != "skipped"]
            n, all_of_them = (("no", "one", "two", "three", "four")[x] for x in (got.count("correct"), len(got)))
            assert s.cause.startswith(f"{n.capitalize()} of your {all_of_them} answers about "), (s.cause, got)
            assert s.cause.endswith(" was right." if n == "one" else " were right."), s.cause
            said["mixed"] += 1
        if "no right answer" in s.say:                                         # why an earlier unit comes first
            assert s.unit == "front" and "Unit 2 then practises this." in s.say
            assert not any(e["outcome"] == "correct" and BANK[e["item"]]["area"] == "front" for e in log)
            said["earlier"] += 1
    assert min(said.values()) >= 20, said


def _by_hand(log):
    """The group of every skill these questions asked about, worked out here from the brief's words
    (section 3) and not through the engine: right on their own with nothing against it; two
    different questions missed and none right; anything between; no answer that counts."""
    counted = {e["item"]: e for e in log if e["outcome"] != "skipped" and not e["withdrawn"]}
    # different questions about one idea, two skills in it: missed together they are a need
    together = [g for g in (("lab:D1", "lab:D1a"), ("pb:P04", "pb:P03", "lab:D3"))
                if all(i in counted and counted[i]["outcome"] != "correct" for i in g)]
    out = {}
    for skill in {BANK[e["item"]]["skill"] for e in log}:
        mine = [e for i, e in counted.items() if BANK[i]["skill"] == skill]
        right = [e for e in mine if e["outcome"] == "correct"]
        missed = [e for e in mine if e["outcome"] != "correct"]
        alone = [e for e in right if not e["assisted"] and not e["seen_before"]]
        out[skill] = ("not_assessed" if not mine else
                      "worth_checking" if right and missed or not missed and not alone else
                      "demonstrated" if not missed else
                      "needs_practice" if len(missed) > 1 or any(missed[0]["item"] in g for g in together) else "worth_checking")
    return out


def test_help_not_sure_seen_before_and_withdrawn_answers_make_no_false_claim_either(every_way):
    """The same ways through, with what the series above leaves out mixed in: "Not sure" for some of
    the misses, the example first, questions seen before, and questions found faulty after it
    ended. Every group on the page against the one worked out by hand."""
    dice, seen = random.Random(66), dict.fromkeys(("unsure", "assisted", "seen_before", "withdrawn", "together", "nothing"), 0)
    for log, move in every_way[::9]:
        if move.reason == engine.SKIPPED:
            continue
        helped = dice.random() < .4
        log = [{**e, "outcome": "unsure" if e["outcome"] == "wrong" and dice.random() < .4 else e["outcome"],
                "assisted": helped and e["item"] in RULES["example"]["counts_as_help_on"], "seen_before": dice.random() < .2}
               for e in log]
        at, faulty = ended(log, move), dice.choice((0, .1, .3, .7))                # up to all of them
        gone = {e["instance"] for e in at["log"] if dice.random() < faulty}
        at["log"] = placement_first.marked(at["log"], gone)
        f = report.found([at], barred={e["item"] for e in at["log"] if e["withdrawn"]})
        want = _by_hand(at["log"])
        if isinstance(f, str):
            assert f == report.NOTHING_COUNTS and set(want.values()) == {"not_assessed"}
            seen["nothing"] += 1
            continue
        page = report.page(f, "2026-12-25")
        got = by_name(page)
        assert {k: got[NAME[k]][0] for k in NAME} == {k: want.get(k, "not_assessed") for k in NAME}
        counted = [e for e in at["log"] if e["outcome"] != "skipped" and not e["withdrawn"]]
        missed = [e for e in counted if e["outcome"] != "correct"]
        assert report.explained(f) == [{"item": e["item"], "skill": BANK[e["item"]]["skill"]} for e in missed]
        text = words_of(page)
        for e in at["log"]:                                                     # told of a miss that counts, of nothing else
            assert (W["happened"][e["item"]] in text) == (e in missed)
        for skill, group in want.items():
            mine = [e for e in missed if BANK[e["item"]]["skill"] == skill]
            if mine and all(e["outcome"] == "unsure" for e in mine):            # not sure is not wrong
                assert "not right" not in got[NAME[skill]][1]["why"].lower()
            seen["together"] += group == "needs_practice" and len(mine) == 1
        s = report.start(f)
        if missed:
            q = next(e for e in missed if e["item"] == s.question)
            of_it = [e for e in missed if BANK[e["item"]]["skill"] == s.skill]
            assert (s.code == "need") == (want[s.skill] == "needs_practice")
            assert s.code != "one_wrong" or [e["outcome"] for e in of_it] == ["wrong"]
            assert s.code != "one_unsure" or [e["outcome"] for e in of_it] == ["unsure"] == [q["outcome"]]
        else:
            assert s.question is None and s.code in ("not_looked_at", "all_right")
        for k in ("assisted", "seen_before"):
            seen[k] += sum(e[k] for e in counted)
        seen["unsure"] += sum(e["outcome"] == "unsure" for e in counted)
        seen["withdrawn"] += len(gone)
    assert min(seen.values()) >= 3, seen                                        # each of them did come up


def test_every_page_is_whole_says_one_thing_and_judges_nobody(every_way):
    seen = {g: 0 for g in ORDER}
    for log, move in every_way[::11]:
        if move.reason == engine.SKIPPED:
            continue
        page = page_of(log, move)
        assert [g["key"] for g in page["groups"]] == ORDER
        names = [i["name"] for g in page["groups"] for i in g["items"]]
        assert sorted(names) == sorted(NAME.values())                           # every skill, once
        for g in page["groups"]:
            seen[g["key"]] += len(g["items"])
        assert [c["number"] for c in page["coverage"]] == [None, 1, 2, 3, 4, 5]
        assert sum(c["asked"] for c in page["coverage"]) == page["size"]["asked"] == len(log)
        assert sum(c["answered"] for c in page["coverage"]) == page["size"]["answered"]
        demonstrated = {i["name"] for i in page["groups"][0]["items"]}
        for skill, s in W["skills"].items():                                    # a strength Mira names is one of the group's
            if s["did"] in page["mira"]["text"]:
                assert NAME[skill] in demonstrated
        for text in everything_said(page):
            assert not VERDICTS.search(text), text
            assert "{" not in text and "  " not in text and not text.startswith(" "), text
        for i in (i for g in page["groups"] for i in g["items"]):
            assert i["why"].endswith(".")
        # what really happened is told for the questions that were missed, and for no other
        told = {(h["number"], h["question"]) for g in page["groups"] for i in g["items"] for h in i["happened"]}
        assert told == {(n, report.question_title(BANK, e["item"])) for n, e in enumerate(log, 1) if e["outcome"] == "wrong"}
    assert all(seen.values())


def test_the_faculty_demo_is_uncertain_about_pointers_and_arrows():
    """D2: they said p = q changes the arrow out of 5. D2a: right. In whichever order they agree
    or not: only two that agree make a claim."""
    group = {}
    for d2 in ("correct", "wrong", "unsure"):
        for d2a in ("correct", "wrong", "unsure"):
            log, move = answers({"D2": d2, "D2a": d2a})
            key, item = by_name(page_of(log, move))[NAME["KC03"]]
            group[d2, d2a] = key
            if {d2, d2a} == {"wrong", "correct"} and d2 == "wrong":
                assert item["why"] == "Two questions: one right, one not right."
                assert item["happened"] == [{"number": 3, "question": "Two pointers", "text": W["happened"]["lab:D2"]}]
    assert group["wrong", "correct"] == group["unsure", "correct"] == "worth_checking"
    assert group["wrong", "wrong"] == group["wrong", "unsure"] == group["unsure", "wrong"] == "needs_practice"
    # D2 right: the second question is never asked
    assert {v for k, v in group.items() if k[0] == "correct"} == {"demonstrated"}
    log, move = answers({"D2": "wrong"})
    s = report.start(report.found([ended(log, move)]))
    assert (s.unit, s.operation, s.code, s.skill) == ("front", "insertAtHead", "mixed", "KC03")
    assert s.cause == "One of your two answers about moving a pointer and changing an arrow was right." and "Unit 1" in s.say
    said = page_of(log, move)["mira"]["text"]                                   # and which question she means
    assert f"Question 3: {W['happened']['lab:D2']}" in said


def start_of(picks, **kw):
    log, move = answers(picks, **kw)
    return report.start(report.found([ended(log, move)]))


@pytest.mark.parametrize("walked", ["correct", "wrong"])
def test_a_clear_need_comes_before_a_slip_in_an_earlier_unit(walked):
    """One slip on the first question, then two misses about where to stop. Whether the learner can
    follow the loop too (D3) or not, it is Unit 2 they are sent to: a better answer never sends
    anyone further back. The brief's order: a gap the answers support, then what is uncertain."""
    s = start_of({"D1": "wrong", "P04": "wrong", "P03": "wrong", "D3": walked})
    assert (s.unit, s.skill, s.code) == ("walk", "KC06", "need")
    # with nothing but the slip, the slip is what there is to go by
    assert (start_of({"D1": "wrong"}).unit, start_of({"D1": "wrong"}).code) == ("front", "one_wrong")


def test_two_needs_and_two_slips_the_earlier_unit_first():
    assert start_of({"P04": "wrong", "P07": "wrong"}).unit == "walk"                       # both one miss
    s = start_of({"D2": "wrong", "D2a": "wrong", "P10": "wrong"})
    assert (s.unit, s.skill, s.code) == ("front", "KC03", "need")


def test_not_sure_is_never_called_not_right():
    """D1 and D1a: "Not sure" both times ends the questions. The page says that they were not sure."""
    for picks, says in (({"D1": "unsure", "D1a": "unsure"}, "You were not sure, and you had no right answer on a related question either."),
                        ({"D1": "wrong", "D1a": "wrong"}, "Not right, and you had no right answer on a related question either.")):
        log, move = answers(picks)
        page = page_of(log, move)
        assert [i["why"] for i in page["groups"][1]["items"]] == [says, says]
        assert ("not right" in json.dumps(page["groups"][1]["items"]).lower()) == ("wrong" in picks.values())


def test_what_stopped_the_questions_is_explained_with_the_last_one_missed():
    """Where to stop, then the easier question about it, then the walk itself: the easiest of the
    three is explained, not the hardest."""
    s = start_of({"P04": "wrong", "P03": "wrong", "D3": "wrong"})
    assert s.question == "lab:D3" and s.code == "need"
    log, move = answers({"P04": "wrong", "P03": "wrong", "D3": "wrong"})
    said = page_of(log, move)["mira"]["text"]
    assert W["happened"]["lab:D3"] in said and W["happened"]["pb:P04"] not in said


def test_mira_opens_with_a_strength_or_says_what_the_questions_were_for():
    """On the map the card holds the reason, so what she says before it can never be nothing."""
    for picks, opens in (({}, "A strong start, from only a few questions."), ({"D1": "wrong", "D1a": "wrong"}, W["mira"]["nothing_yet"]),
                         ({"D2": "wrong"}, "In the short questions, you worked out what happens with one node.")):
        log, move = answers(picks)
        f = report.found([ended(log, move)])
        assert report.opening(f, report.start(f)) == opens


def test_what_went_right_after_the_example_is_named_with_the_example():
    """Their only right answer came after the example. It is theirs, and it is not "on your own"."""
    log, move = answers({"P01": "wrong", "D2": "wrong", "D2a": "wrong"}, assisted=("D1", "D2", "D2a"))
    f = report.found([ended(log, move)])
    s = report.start(f)
    assert report.opening(f, s) == "In the short questions, after the example, you moved a pointer along an arrow."
    assert report.summary(f, s).startswith("After the example, you moved a pointer along an arrow. Moving a pointer and ")
    assert by_name(report.page(f, None))[NAME["KC02"]][0] == "worth_checking"
    log, move = answers({"D2": "wrong", "D2a": "wrong"}, assisted=("D1",))       # with a strength of their own, that one
    f = report.found([ended(log, move)])
    assert "after the example" not in report.opening(f, report.start(f)) + report.summary(f, report.start(f)).lower()


def test_an_earlier_unit_than_the_idea_is_explained():
    """Where to stop is Unit 2's idea. When Unit 1 has no right answer either they begin there, and
    the page says so. An answer that was right to a faulty question was given: it only does not count."""
    walk_missed = {"P04": "wrong", "P03": "wrong", "D3": "wrong"}
    assert start_of(walk_missed).unit == "walk" and "no right answer" not in start_of(walk_missed).say
    for front in ("wrong", "unsure", "skipped"):
        s = start_of({**walk_missed, "P01": front})
        assert (s.unit, s.skill, s.cause) == ("front", "KC06", "Choosing where to stop in a list needs practice.")
        assert s.say == "You have no right answer about Unit 1 yet, so begin there. Unit 2 then practises this."
    s = report.start(_with_faulty(walk_missed, "P01"))
    assert s.unit == "front" and s.say.startswith("You have no right answer that counts about Unit 1 yet, so begin there.")


def test_what_is_told_about_a_missed_question_shows_the_list_it_is_about():
    """The page draws no board: a number means nothing without its list. And the question kept for
    a later check (P12: head = newNode changes no arrow) is not given away by another one's."""
    for key in ("lab:D1", "lab:D1a", "lab:D2", "lab:D2a", "lab:D3", "pb:P01", "pb:P02", "pb:P03", "pb:P04", "pb:P05", "pb:P07", "pb:P10"):
        assert "→" in W["happened"][key], key
    assert "link" not in W["happened"]["pb:P01"] and "arrow out of 5" not in W["happened"]["pb:P01"]


def test_help_and_a_question_seen_before_are_said_and_never_shown_as_their_own():
    log, move = answers(assisted=("D1", "D2"))
    page = page_of(log, move)
    for skill in (BANK["lab:D1"]["skill"], "KC03"):
        key, item = by_name(page)[NAME[skill]]
        assert (key, item["why"]) == ("worth_checking", "Right, after you had seen the example.")
    log, move = answers(seen=("P04",))
    key, item = by_name(page_of(log, move))[NAME["KC06"]]
    assert key == "worth_checking" and "before" in item["why"]
    log, move = answers(seen=("P01",))                     # one answer of two was their own: it says what the other was
    key, item = by_name(page_of(log, move))[NAME["KC07"]]
    assert (key, item["why"]) == ("demonstrated", "Right on two questions, one of them on a question you had seen before.")
    counts = {"group": "demonstrated", "why": "right_alone", "answered": 4, "right": 4, "alone": 1, "right_helped": 2,
              "right_seen_before": 1}
    assert report.why_text(W, counts) == ("Right on four questions, two of them after the example, one of them on a question "
                                          "you had seen before.")
    assert report.start(report.found([ended(*answers(assisted=("D1", "D2")))])).code == "all_right"    # no miss: nothing to go back to


@pytest.mark.parametrize("how, says", [
    ({"assisted": ("D1", "D2")}, "right, two of them after the example"),
    ({"assisted": ("D1",)}, "right, one of them after the example"),
    ({"seen": ("P04",)}, "right, one of them on a question you had seen before"),
    ({"assisted": ("D1", "D2"), "seen": ("P04", "P05")},
     "right, two of them after the example, two of them on questions you had seen before"),
])
def test_every_answer_right_says_which_were_not_their_own(how, says):
    log, move = answers(**how)
    f = report.found([ended(log, move)])
    s = report.start(f)
    assert s.code == "all_right" and s.cause == f"Every answer you gave was {says}. You can begin with Unit 5, or any other."
    assert f"Every answer you gave was {says}." in report.summary(f, s) and W["mira"]["strong"] in report.summary(f, s)


def test_nothing_on_their_own_is_no_strong_start():
    """Every question had been seen before. Every answer was right, and none of it is a strength."""
    log, move = answers(seen=tuple(k.split(":")[1] for k in BANK))
    f = report.found([ended(log, move)])
    s = report.start(f)
    assert s.code == "all_right" and {c["group"] for c in f.table.values()} == {"worth_checking"}
    for text in (report.opening(f, s), report.summary(f, s)):
        assert W["mira"]["strong"] not in text and W["mira"]["nothing_yet"] in text


def test_a_skipped_question_is_said_and_is_no_result():
    log, move = answers({"D2": "skipped", "P05": "skipped"})
    page = page_of(log, move)
    key, item = by_name(page)[NAME["KC03"]]
    assert (key, item["why"]) == ("not_assessed", "You skipped the question about this.")
    assert page["size"]["skipped"] == 2 and page["size"]["answered"] == page["size"]["asked"] - 2
    assert page["size"]["text"].startswith(f"From your answers to {page['size']['answered']} of ")
    rows = {c["number"]: c["text"] for c in page["coverage"]}
    assert rows[3] == "1 skipped"


def test_a_withdrawn_answer_is_nowhere_on_the_page():
    """The same answers, once as they were and once with D2 found faulty after it ended."""
    log, move = answers({"D2": "wrong"})
    at = ended(log, move)
    before = report.page(report.found([at]), "2026-12-25")
    gone = {e["instance"] for e in at["log"] if e["item"] == "lab:D2"}
    after_at = {**at, "log": placement_first.marked(at["log"], gone)}
    f = report.found([after_at], barred={"lab:D2"})
    after = report.page(f, "2026-12-25")
    assert W["happened"]["lab:D2"] in words_of(before) and W["happened"]["lab:D2"] not in words_of(after)
    assert by_name(before)[NAME["KC03"]][0] == "worth_checking" and by_name(after)[NAME["KC03"]][0] == "demonstrated"
    assert "mistake in it" in by_name(after)[NAME["KC03"]][1]["why"]            # and it says that one was left out
    assert (after["size"]["answered"], after["size"]["left_out"]) == (before["size"]["answered"] - 1, 1)
    assert after["size"]["text"] == (f"From your answers to {len(log) - 1} of {len(log)} short questions. One question had a mistake in "
                                     "it and does not count. A first look, not a grade.")    # not one that they left out
    assert before["size"]["text"] == f"From {len(log)} short questions. A first look, not a grade."
    assert "1 left out" in after["coverage"][0]["text"]
    assert report.start(f).code == "all_right" and "that counts was right" in report.start(f).cause
    assert after_at["outcome"] == at["outcome"]                                 # what was recorded stays as it was


def _with_faulty(picks, *gone):
    """These answers, after the questions in `gone` were found faulty."""
    at = ended(*answers(picks))
    log = placement_first.marked(at["log"], {e["instance"] for e in at["log"] if e["item"].split(":")[1] in gone})
    return report.found([{**at, "log": log}], barred={e["item"] for e in log if e["withdrawn"]})


def test_left_out_and_skipped_are_told_apart_in_one_skill():
    """D2 was faulty, and D2a was skipped: one question of ours had a mistake in it, not two."""
    page = report.page(_with_faulty({"D2": "wrong", "D2a": "skipped"}, "D2"), None)
    assert by_name(page)[NAME["KC03"]] == ("not_assessed", {
        "name": NAME["KC03"], "happened": [],
        "why": "Our question about this had a mistake in it, so it does not count. You skipped one more."})
    page = report.page(_with_faulty({"D2": "skipped", "D2a": "skipped"}), None)
    assert by_name(page)[NAME["KC03"]][1]["why"].startswith("You skipped the question")


def test_a_groups_note_is_true_of_every_idea_in_it():
    """One sentence stands for all of them. An idea is "Not assessed" when nobody asked about it, when
    its question was skipped, and also when an answer was given and the question was faulty: so the
    note may not say that there was none. "Worth checking" has more than one way in, and names each."""
    note = {g["key"]: g["note"] for g in W["groups"]}
    key, item = by_name(report.page(_with_faulty({}, "P04"), None))[NAME["KC06"]]
    assert key == "not_assessed" and "does not count" in item["why"]
    assert not re.search(r"answer|asked|skip", note["not_assessed"], re.I)
    for way in ("some right and some not", "a single miss", "Not sure", "after help", "a question you had seen before"):
        assert way in note["worth_checking"], way


def test_a_group_says_what_the_learner_did_only_with_a_topic_in_it(every_way):
    """"You had no right answer on two or more related questions" over an empty group was read by a
    learner whose answers were all right, and "Right on your own here" by one with none right."""
    claims = re.compile(r"\byou\b|\byour\b|\bright\b|\bmiss", re.I)
    assert not any(claims.search(g["empty"]) for g in W["groups"])
    empty = {k: 0 for k in ORDER}
    for log, move in every_way:
        if move.reason == engine.SKIPPED:
            continue
        for g in report.groups(report.found([ended(log, move)])):
            assert (g["note"] is not None) == bool(g["items"]) and g["title"] and g["empty"]
            empty[g["key"]] += not g["items"]
    assert min(empty[k] for k in ORDER[:3]) >= 20 and empty["not_assessed"] == 0, empty     # KC04 never has a question


NOTE = {g["key"]: g["note"] for g in W["groups"]}


@pytest.mark.parametrize("does, filled", [
    ({}, ["demonstrated"]),                                                                          # all right
    ({q: "wrong" for q in SHORT}, ["needs_practice"]),                                     # all wrong
    ({q: "unsure" for q in SHORT}, ["needs_practice"]),                                    # never sure
    ({"D1": "unsure"}, ["demonstrated", "worth_checking"]),                                          # not sure once
    ({"D2": "wrong"}, ["demonstrated", "worth_checking"]),                                           # both kinds
    ({"P04": "wrong", "P03": "wrong", "D3": "wrong", "D2": "wrong"}, ["demonstrated", "needs_practice", "worth_checking"]),
])
def test_the_notes_a_learner_reads(does, filled):
    page = page_of(*answers(does))
    assert {g["key"]: g["note"] for g in page["groups"]} == {
        k: NOTE[k] if k in (*filled, "not_assessed") else None for k in ORDER}


def test_the_words_of_a_version_are_never_edited_in_place():
    have = {W["version"]: hashlib.sha256(json.dumps(W, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]}
    assert have == FROZEN


def test_no_answer_that_counts_is_not_called_no_answer():
    """They did answer the question about Unit 2. It was ours that was faulty."""
    f = _with_faulty({}, "P04")
    s = report.start(f)
    assert (s.code, s.unit) == ("not_looked_at", "walk")
    assert s.cause == "There is no answer that counts about Unit 2 yet. Try it and see how it goes."
    log, move = answers({"P04": "skipped", "P03": "skipped"})
    s = report.start(report.found([ended(log, move)]))
    assert (s.unit, s.cause) == ("walk", "There is no answer about Unit 2 yet. Try it and see how it goes.")


def test_while_something_else_checks_the_same_ideas_nothing_is_explained():
    """`explain=False`: the groups and the reasons stay as they are, without the end of a question."""
    log, move = answers({"D2": "wrong", "P04": "wrong", "P03": "unsure"})
    f = report.found([ended(log, move)])
    whole, held = report.page(f, None), report.page(f, None, explain=False)
    n = next(n for n, e in enumerate(log, 1) if e["item"] == report.start(f).question)
    assert not any(t in words_of(held) for t in W["happened"].values()) and "Question " not in held["mira"]["text"]
    assert f"Question {n}: " in whole["mira"]["text"] and held["mira"]["text"].endswith(W["mira"]["look"])
    for g in whole["groups"]:
        for i in g["items"]:
            i["happened"] = []
    assert {**whole, "mira": None} == {**held, "mira": None}


def test_the_reason_the_questions_stopped_is_dropped_when_it_no_longer_holds():
    """D1 and D1a missed: a need, and it ended there. One of them was faulty: a single miss."""
    log, move = answers({"D1": "wrong", "D1a": "wrong"})
    at = ended(log, move)
    s = report.start(report.found([at]))
    assert (s.code, s.unit) == ("need", "front") and s.cause.endswith("needs practice.")
    gone = {**at, "log": placement_first.marked(at["log"], {at["log"][0]["instance"]})}
    f = report.found([gone], barred={"lab:D1"})
    assert report.start(f).code == "one_wrong" and {c["group"] for c in f.table.values()} == {"worth_checking", "not_assessed"}
    page = report.page(f, "2026-12-25")
    assert not page["groups"][1]["items"]
    assert page["partial"].startswith("The questions stopped early, after a question that had a mistake in it.")
    assert report.page(report.found([at]), None)["partial"].startswith("The questions stopped early, because the rest build")


def test_which_attempt_a_page_is_about_and_why_there_is_none():
    log, move = answers({"D1": "wrong"})
    done = ended(log, move)
    fresh = {**done, "id": "pa_2", "status": placement_first.INTERRUPTED, "log": log[:2], "outcome": None}
    assert report.found([]) == report.NONE
    assert report.found([{**fresh, "status": placement_first.RUNNING, "log": []}]) == report.RUNNING
    assert report.found([{**done, "log": [], "outcome": {"exit": {"reason": "skipped"}}}]) == report.SKIPPED
    assert report.found([{**done, "bank": "pb9"}]) == report.CHANGED == report.found([{**fresh, "rules": "pr9"}])
    all_gone = {**done, "log": placement_first.marked(done["log"], {e["instance"] for e in done["log"]})}
    assert report.found([all_gone]) == report.NOTHING_COUNTS
    assert report.found([done, fresh]).at["id"] == "pa_1"                       # the last one that ended with an answer
    for reason in report.REASONS:
        page = report.nothing(reason)
        assert page["available"] is False and page["reason"] == reason and page["text"].endswith(".")
        assert page["primary"]["label"] == "View my learning plan"


def test_only_the_unit_they_wanted_and_can_open_is_named():
    log, move = answers({"D2": "wrong"})
    at = ended(log, move, preferred={"operation": "deleteEntireList", "unit": "sweep"})
    f = report.found([at])
    assert "Unit 3, “Save next, then go”" in report.page(f, None, suggestion={"unit": "front"})["preferred"]
    assert report.page(f, None, suggestion={"unit": "sweep"})["preferred"] is None              # the suggestion says it already
    assert report.page(f, None, suggestion={"unit": "front"}, open_units=("front",))["preferred"] is None


# ── the words file ─────────────────────────────────────────────────────────────

def test_the_words_fit_the_questions_the_rules_and_the_course():
    assert report.check() == []
    assert W["status"] == "draft" and W["reviewed_by"] is None and len(W["waits_for_the_teacher"]) >= 5
    assert set(report.FILES) == set(placement_bank.FILES)                       # a bank without words cannot be shown


def _changed(path, value):
    w = copy.deepcopy(W)
    at = w
    for k in path[:-1]:
        at = at[k]
    if value is None:
        del at[path[-1]]
    else:
        at[path[-1]] = value
    return w


@pytest.mark.parametrize("path, value, says", [
    (("happened", "lab:D2"), None, "nothing says what really happens"),
    (("happened", "lab:D2"), "p = q moved the label p.", "does not say its right answer"),
    (("happened", "pb:P12"), "It returns NULL.", "kept for later"),
    (("skills", "KC03", "did"), None, "no `did`"),
    (("places", "KC03"), None, "no words for KC03"),
    (("why", "mixed"), None, "missing or unknown"),
    (("cause", "need"), "{Nobody} needs practice.", "cannot be filled in"),
    (("suggest", "order"), ["all_right", "missing", "need", "uncertain", "not_looked_at"], "all_right last"),
    (("suggest", "order"), ["missing", "need", "not_looked_at", "all_right"], "every step once"),
    (("suggest", "all_right"), "unit9", "is no unit"),
    (("places", "KC03", "not_scored_in"), None, "score nothing for it"),
    (("places", "KC06", "not_scored_in"), ["walk"], "not_scored_in says ['walk']"),
    (("no_answer", "counts"), None, "missing or unknown"),
])
def test_a_broken_words_file_is_caught(path, value, says):
    found = report._check(_changed(path, value), BANK, "pb1", [RULES])
    assert any(says in line for line in found), found


def test_a_server_that_finds_starting_points_does_not_start_with_broken_words(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    catalog.startup_check()
    monkeypatch.setattr(report, "check", lambda bank: [f"{bank}: broken"])
    with pytest.raises(catalog.CatalogError):
        catalog.startup_check()
    monkeypatch.setattr(settings, "tutor_agent_placement", "off")
    catalog.startup_check()                                                     # nobody can read a page then
    monkeypatch.setattr(settings, "tutor_agent_map", "open")                    # the page is there again
    with pytest.raises(catalog.CatalogError):
        catalog.startup_check()


def test_the_teachers_sheet_has_every_word():
    listed = {t for _, _, t in report.texts()}
    for part in ("happened", "nothing", "cause", "parts", "no_answer"):
        assert set(W[part].values()) <= listed
    assert not any(k.endswith((".unit", ".key")) or "not_scored_in" in k for _, k, _ in report.texts())


def test_what_is_open_is_told_to_the_teacher_with_what_happens_until_then():
    told = dict(report.decisions())
    assert {d["about"] for d in W["waits_for_the_teacher"]} < set(told) and all(told.values())
    miss = "Where to begin after a miss about “{}”"
    assert told[miss.format(NAME["KC03"])] == "In Unit 1. No question of the lessons in Unit 1 scores it."
    assert told[miss.format(NAME["KC07"])] == "In the unit whose question was missed (Units 1 and 3)."
    assert len([a for a in told if a.startswith("Where to begin after a miss about “")]) == len(W["places"])


# ── through the routes ─────────────────────────────────────────────────────────

def profile(s, tz=0, expect=200):
    """The page without its receipt, which is another one each time (`receipt`)."""
    r = s.client.get(f"/api/teaching/me/placement?tz={tz}")
    assert r.status_code == expect, r.text
    page = r.json()
    assert ("receipt" in page) == bool(page.get("available"))
    return {k: v for k, v in page.items() if k != "receipt"}


def receipt(s):
    """The profile is read: its receipt."""
    return s.client.get("/api/teaching/me/placement").json()["receipt"]


def confirm(s, page, expect=200, **more):
    """The page says the profile is on screen (`page`: its receipt)."""
    r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": str(uuid.uuid4()), "receipt": page, **more})
    assert r.status_code == expect, r.text
    return r.json()


def test_before_during_and_after(agent):
    assert (profile(agent)["available"], profile(agent)["reason"]) == (False, "none")
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    assert profile(agent)["reason"] == "running"                                # nothing is said while questions are open
    walk(agent, {"D2": "wrong"})
    page = profile(agent)
    assert page["available"] and page["attempt"] == run_of(agent).state["attempt"]["id"]
    assert by_name(page)[NAME["KC03"]][0] == "worth_checking"
    assert page["suggestion"]["unit"] == "front" and page["primary"] == {"do": "map", "label": "View my learning plan"}
    course_untouched(agent)


def test_the_questions_themselves_never_say_what_the_profile_says_later(agent):
    """What really happens in a question is told once all of them are over (spec 3.2)."""
    place(agent)
    told = []

    def look(s):
        told.append(words_of(s.view))
        told.append(words_of(profile(s)))
    walk(agent, {"D2": "wrong", "P04": "wrong"}, each=lambda s: look(s) if s.view["screen"] == "task" else None)
    assert len(told) > 10 and not any(t in x for x in told for t in W["happened"].values())
    assert W["happened"]["lab:D2"] in words_of(profile(agent))


def test_while_a_check_is_open_the_profile_explains_nothing(agent):
    """A check asks about the same ideas without help. What a missed question really does would be
    help (spec 3.2), so the page holds it back until the check is over."""
    place(agent)
    walk(agent, {"D2": "wrong"})
    before = profile(agent)
    assert W["happened"]["lab:D2"] in words_of(before)
    agree(agent, "challenge", goal="KC03")
    agent.act("start")
    held = profile(agent)
    assert not any(t in words_of(held) for t in W["happened"].values())
    assert [[i["why"] for i in g["items"]] for g in held["groups"]] == [[i["why"] for i in g["items"]] for g in before["groups"]]
    assert confirm(agent, receipt(agent)) == {"recorded": True}
    assert facts(agent, "profile_shown")[-1].payload["explained"] == [] == facts(agent, "profile_shown")[-1].payload["skills"]
    choose(agent, "insertAtHead")                                               # the check is over
    assert {k: v for k, v in profile(agent).items() if k != "suggestion"} == {k: v for k, v in before.items() if k != "suggestion"}


def test_what_a_profile_told_goes_on_record_at_most_once_an_hour(agent, monkeypatch):
    """It explains missed questions, and an answer that comes after an explanation is not one without.
    So the page says when it is on screen. Nothing else about the learner changes."""
    place(agent)
    walk(agent, {"D2": "wrong", "P08": "unsure"})
    page = profile(agent)
    assert facts(agent, "profile_shown") == []                                  # reading it is not showing it
    read_at = facts(agent)[-1].seq
    assert confirm(agent, receipt(agent)) == {"recorded": True}
    (told,) = facts(agent, "profile_shown")
    said = dict(told.payload)
    which = {k: said.pop(k) for k in ("receipt", "as_of_seq", "issued_at")}
    assert which["as_of_seq"] == read_at and which["receipt"] and which["issued_at"]
    assert said == {"placement": "place3", "attempt": page["attempt"], "report": "rp1", "path": "path2",
                    "explained": ["lab:D2", "pb:P08"], "skills": ["KC03", "KC11"],
                    "suggestion": f"{page['attempt']}:front:mixed"}
    assert told.instance_id is None and told.run_id == run_of(agent).id
    for _ in range(2):                                                          # a refresh, the other tab
        assert confirm(agent, receipt(agent)) == {"recorded": False, "why": "again"}
    assert profile(agent) == page and run_of(agent).revision == agent.view["revision"]
    course_untouched(agent)
    # what it says has changed: shown again. And opened again later, the same day too: how long ago
    # it was read can matter to an answer that comes after it.
    withdraw(agent, *shown(agent, "D2"))
    assert confirm(agent, receipt(agent)) == {"recorded": True}
    last = facts(agent, "profile_shown")[-1]
    assert last.payload["explained"] == ["pb:P08"]
    first = datetime.fromisoformat(last.payload["issued_at"])
    for minutes, recorded in ((59, False), (60, True), (61, False), (119, False), (121, True)):
        monkeypatch.setattr(ev, "now", lambda at=first + timedelta(minutes=minutes): at)
        assert confirm(agent, receipt(agent))["recorded"] == recorded, minutes
    assert len(facts(agent, "profile_shown")) == 4


def test_only_a_profile_the_server_made_can_be_said_to_be_on_screen(agent, monkeypatch):
    no = {"recorded": False, "why": "unverified"}
    assert confirm(agent, "pa_nobody") == no                                    # there is none yet
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    assert confirm(agent, attempts(agent)[-1]["id"]) == no                      # nothing is shown while the questions are open
    walk(agent)
    mine, page = attempts(agent)[-1]["id"], receipt(agent)
    assert confirm(agent, mine) == no                                           # the attempt's name is no page
    agent.current["user"] = agent.bob
    assert confirm(agent, page) == no and facts(agent) == []                    # another learner's
    agent.current["user"] = agent.alice
    assert facts(agent, "profile_shown") == []
    confirm(agent, page, expect=422, explained=["lab:D2"])                      # what it told is the server's to say
    confirm(agent, page, expect=422, attempt=mine)
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    confirm(agent, page, expect=403)
    assert facts(agent, "profile_shown") == []


def test_a_refresh_a_second_visit_and_a_later_lesson_show_the_same_answers(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    first = profile(agent)
    n = len(facts(agent))
    assert profile(agent) == first and len(facts(agent)) == n                    # reading writes nothing
    choose(agent)
    agent.act("start")
    later = profile(agent)
    assert {k: v for k, v in later.items() if k != "suggestion"} == {k: v for k, v in first.items() if k != "suggestion"}
    solve(agent)                                                                # a question of Unit 1 is done
    after = profile(agent)
    assert after["suggestion"] is None and after["groups"] == first["groups"]    # practice moves the plan, not the answers


def test_the_date_is_the_learners_own_day(agent, monkeypatch):
    place(agent)
    walk(agent)
    at = attempts(agent)[-1]["ended_at"]
    for tz in (-840, 0, 840):
        end = at if isinstance(at, datetime) else datetime.fromisoformat(at)
        assert profile(agent, tz=tz)["on"] == (end - timedelta(minutes=tz)).date().isoformat()


@pytest.mark.parametrize("how, says", [("finish", "You ended the questions early."), ("unit", "You ended the questions early.")])
def test_a_partial_attempt_says_so_and_names_what_is_open(agent, how, says):
    place(agent)
    walk(agent, {"P01": "wrong"}, stop_at="P04")
    if how == "finish":
        agent.act("finish")
    else:
        choose(agent)
    page = profile(agent)
    assert page["partial"].startswith(says) and "Units 2 to 5" in page["partial"]
    assert [c["text"] for c in page["coverage"]][2:] == ["Not looked at"] * 4
    assert by_name(page)[NAME["KC06"]][1]["why"] == "None of the questions you answered was about this."
    assert page["size"]["asked"] == len(attempts(agent)[-1]["log"])


def test_a_skip_has_no_profile_and_a_neutral_word(agent):
    place(agent)
    agent.act("skip")
    page = profile(agent)
    assert (page["available"], page["reason"]) == (False, "skipped")
    assert "Any unit is a fine place to begin" in page["text"] and not VERDICTS.search(page["text"])


def test_a_correction_after_the_end_changes_the_page_and_not_the_record(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    before, recorded = profile(agent), copy.deepcopy(outcome(agent))
    withdraw(agent, *shown(agent, "D2"))
    page = profile(agent)
    assert by_name(before)[NAME["KC03"]][0] == "worth_checking" and by_name(page)[NAME["KC03"]][0] == "demonstrated"
    assert W["happened"]["lab:D2"] not in words_of(page)
    assert page["size"]["left_out"] == 1 and page["suggestion"]["reason_code"] == "all_right"
    assert outcome(agent) == recorded
    withdraw(agent, *[i for e in facts(agent, "item_issued") for i in [e.instance_id]])     # every question was faulty
    assert profile(agent)["reason"] == "nothing_counts" and "not your mistake" in profile(agent)["text"]


def test_a_page_never_holds_another_learners_answers(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    mine = profile(agent)
    agent.current["user"], agent.view = agent.bob, {}
    assert profile(agent)["reason"] == "none"
    place(agent)
    walk(agent)
    theirs = profile(agent)
    assert theirs["attempt"] != mine["attempt"] and by_name(theirs)[NAME["KC03"]][0] == "demonstrated"
    agent.current["user"] = agent.alice
    assert profile(agent) == mine


def test_the_unit_they_were_about_to_open_comes_back(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_map", "open")
    place(agent, op="deleteEntireList")
    walk(agent, {"D2": "wrong"})
    assert "Unit 3, “Save next, then go”" in profile(agent)["preferred"]


def test_old_answers_are_not_read_under_new_questions(agent, monkeypatch):
    place(agent)
    walk(agent, {"D2": "wrong"})
    monkeypatch.setattr(report, "FILES", {})
    monkeypatch.setattr(report, "words", lambda bank="pb1": W)
    assert profile(agent)["reason"] == "changed" and "still saved" in profile(agent)["text"]


def test_no_course_session_and_no_exercise_until_a_unit_is_chosen(agent):
    place(agent)
    asked = len(walk(agent, {"D2": "wrong"}))
    for _ in range(3):
        profile(agent)
    count = lambda model: agent.db.execute(select(func.count()).select_from(model)).scalar()  # noqa: E731
    assert (count(GameSession), count(TeachingInstance)) == (0, asked)
    assert run_of(agent).course_session_id is None
    choose(agent)
    assert (count(GameSession), count(TeachingInstance)) == (1, asked)           # the lesson's session, and no question yet
    assert curriculum.unit_of(run_of(agent).focus["operation"]).id == "front"


def test_the_page_is_closed_without_the_switch_and_without_the_tutor(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    assert profile(agent, expect=403)["detail"] == "The learning map is not open."
    monkeypatch.setattr(settings, "tutor_agent_map", "open")
    assert profile(agent)["reason"] == "none"
    monkeypatch.setattr(settings, "tutor_agent_mode", "off")
    profile(agent, expect=403)

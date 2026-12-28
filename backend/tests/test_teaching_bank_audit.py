"""TA6.6 Phase A: the audit of the teaching bank (teaching_bank_audit.py) and its hand-written
notes (app/data/teaching/bank_notes.v1.json).

The notes are the one part that is a reading, so they must describe the bank as it is: every
blank, bug, ordering question and diagram task, nothing left out, and a wrong note is caught.
Everything else is read from the code the server runs, so the audit must say what the server
says: the same grade for every choice, the same count of what is missing, the same class for an
answer after help and the same verdict after a mistake (both played through the server here).
What the bank allows at best is kept apart from what a learner gets with the questions drawn for
them, and a test that depends on a draw picks the draw itself. The review shows the choices as
they are generated, and a sheet that someone has filled in is never written over.
Nothing may look reviewed while no teacher has signed the files it rests on, and the audit
changes nothing.
"""
import copy
import itertools
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

import teaching_bank_audit as bank
from app.models import QuestionPool
from app.models.teaching import LearningEvidence, TeachingEvent, TeachingRun
from app.services import curriculum
from app.services import item_quality as iq
from app.services import pseudo_exec as px
from app.services import rand
from app.services.question_spec import QuestionSpec
from app.services.static_questions import TEMPLATES, generate_find_bug_question
from app.services.teaching import assessment, catalog, course, grading, placement, runtime, tasks

from test_teaching_events import _inst, _script, _state, agent, answer  # noqa: F401  (agent is a fixture)


ARRANGEMENTS = 29900           # of the ordering questions' lines, wrong ones included


def step(rid: str) -> dict:
    return next(r for r in bank.steps() if r["id"] == rid)


def solve(s) -> None:
    """The question on screen, answered right to its end."""
    while s.view["screen"] == "task":
        s.act("submit", answer(s))


# ── the notes describe the bank ───────────────────────────────────────────────

def test_the_notes_describe_every_question_of_the_bank():
    assert bank.problems() == []
    assert [u["id"] for u in bank.units()] == [u.id for u in curriculum.UNITS] and len(bank.units()) == 5
    assert {o["operation"] for o in bank.operations()} == set(curriculum.ALL_UNIT_OPS) and len(bank.operations()) == 12
    asked = {r["item_key"] for r in bank.steps()}
    assert asked == {f"op:{op}:{q}" for op in curriculum.ALL_UNIT_OPS for q in ("fill_blank", "find_bug", "ordering")} \
        | {f"lab:{k}" for k in tasks.LAB_ANSWERABLE}
    ids = [r["id"] for r in bank.steps()]
    assert len(ids) == len(set(ids))
    # every step the server can count is there, under the skill and the kind of question it counts for
    counted = {(e["exposure"], e["target"], e["kc"], e["family"]) for e in assessment.bank(bank.RUBRIC) if e["item_key"].startswith("op:")}
    assert counted == {(r["exposure"], r["target"], r["skill"], r["family"]) for r in bank.lesson_steps()}
    for r in bank.steps():
        assert r["asks"] and r["prerequisites"] == catalog.kcs()[r["skill"]]["prerequisite_ids"]


def test_a_note_that_does_not_fit_is_caught(monkeypatch):
    def with_(change) -> list[str]:
        n = copy.deepcopy(good)
        change(n)
        monkeypatch.setattr(bank, "notes", lambda: n)
        return bank.problems()
    good = bank.notes()
    assert with_(lambda n: None) == []
    assert "the notes list" in with_(lambda n: n["blanks"]["insertAtHead"][1].pop())[0]
    assert "notes for 3 lines and 2 bugs" in with_(lambda n: n["bugs"]["insertAtHead"].pop())[0]
    assert "no note" in with_(lambda n: n["orderings"].pop("sortList"))[0]
    assert "unknown behaviour" in with_(lambda n: n["lab"]["D1"].update(shows="KC02.fly"))[0]
    # a step that counts for one skill and asks for another has to say why
    assert "`why` belongs" in with_(lambda n: n["blanks"]["insertAtHead"][2][1].update(why=None))[0]
    assert "not the catalog's words" in with_(lambda n: n["actions"]["KC05"].update({next(iter(n["actions"]["KC05"])): "x"}))[0]
    assert "unknown" in with_(lambda n: n["lab"].update(nosuch=n["lab"]["D1"]))[0]
    assert "`case` belongs" in with_(lambda n: n["blanks"]["insertAtTail"][0][0].pop("case"))[0]
    # what the second reader said has to be about a question of today's bank, in the skill list's words
    assert "unknown step" in with_(lambda n: n["second_reading"]["answers"].update({"insertAtHead:fill_blank:line9#x": [None]}))[0]
    assert "unknown behaviour" in with_(lambda n: n["second_reading"]["answers"].update({"insertAtHead:ordering": ["KC07.fly"]}))[0]
    assert "is not in unit" in with_(lambda n: n["probes"][0].update(unit="compose"))[0]


def test_a_planned_question_is_missing_until_the_notes_name_one_that_does_it(monkeypatch):
    probes = {p["id"]: p for p in bank.probes()}
    assert list(probes) == [f"P{i:02d}" for i in range(1, 13)]
    assert {p["state"] for p in probes.values()} == {"missing"}
    assert {p["operation"] for p in probes.values()} >= {"insertAtHead", "removeAtHead", "insertAtTail", "removeAtTail",
                                                         "deleteEntireList", "reverseList", "detectCycle", "mergeSortedLists",
                                                         "sortList"}      # the brief's table (TA6.6 section 3.1)
    n = copy.deepcopy(bank.notes())
    n["probes"][0]["covered_by"] = ["lab:find"]
    n["probes"][2]["closest"] = ["lab:D3"]                      # a prediction about the same thing left unnamed
    monkeypatch.setattr(bank, "notes", lambda: n)
    assert bank.probes()[0]["state"] == "exists"
    assert [x for x in bank.problems() if x.startswith("P03") and "lab:guard" in x]


# ── the audit says what the server says ───────────────────────────────────────

def test_the_server_grades_every_choice_as_the_bank_says():
    p = bank.played()
    assert p["problems"] == []
    assert p["graded"]["correct"] > 300 and p["graded"]["wrong"] > 1000 and p["graded"]["unsure"] == 9      # 7 + the two probes
    for r in bank.lesson_steps():
        assert max(r["asked"].values()) > 0, r["id"]            # no question that a lesson can never ask


# The warm-up's choices, read off its diagrams: the right one, then the wrong ones. "Not sure" is neither.
WARM_UP = {"D1": ("13", ["8", "NULL"]), "D1a": ("7", ["4", "NULL"]), "D2": ("9", ["5", "2", "NULL"]), "D2a": ("7", ["4", "NULL"]),
           "D3": ("8", ["3", "6", "NULL"]), "D3a": ("No", ["Yes"]), "D4": ("1", ["4", "NULL"])}


def test_the_review_lists_the_choices_of_every_warm_up_question(tmp_path):
    """In the data and in the sheet, with "Not sure" apart from the wrong ones. (Six of the seven let the learner
    pick a node, so their choices are only in the built question, not in the task's own list of options.)"""
    assert set(WARM_UP) == set(placement.TASKS)
    data = {r["id"]: r for r in json.loads(json.dumps(bank.audit()))["steps"]}
    bank.write_sheet(tmp_path / "bank.xlsx")
    head, *body = load_workbook(tmp_path / "bank.xlsx")["Questions"].iter_rows(values_only=True)
    sheet = {r[head.index("Id (for the developer)")]: dict(zip(head, r)) for r in body}
    for key, (right, wrong) in WARM_UP.items():
        r = data[f"lab:{key}"]
        assert {c["text"]: c["outcome"] for c in r["choices"]} == {right: "correct", **dict.fromkeys(wrong, "wrong"), "Not sure": "unsure"}
        assert (r["answer"], [w["text"] for w in r["wrong"]], r["not_sure"]) == (right, wrong, True)
        assert not any(w["links"] for w in r["wrong"])           # the report: a wrong answer in the warm-up names no mistake
        assert (sheet[f"lab:{key}"]["Right answer"], sheet[f"lab:{key}"]["Wrong choices"].split("\n")) == (right, wrong)
    assert {rid for rid, r in sheet.items() if r["Also offers 'Not sure'"]} == {rid for rid, r in data.items() if r["not_sure"]} \
        == {f"lab:{k}" for k in (*WARM_UP, "Q1", "Q2")}
    assert not any("Not sure" in (r["Wrong choices"] or "") for r in sheet.values())


@pytest.mark.parametrize("key", WARM_UP)
def test_a_warm_up_question_on_the_server_shows_the_choices_of_the_review(agent, monkeypatch, key):
    """The learner's page gets exactly these choices, and "Not sure" is recorded as itself."""
    _script(monkeypatch, f"lab:{key}")
    agent.open_run()
    agent.act("start")
    shown = {c["label"]: c["id"] for c in agent.view["task"]["choices"]}
    assert list(shown) == [c["text"] for c in step(f"lab:{key}")["choices"]]
    agent.act("submit", {"kind": "choice", "option_id": shown["Not sure"]})
    said = [e.payload["outcome"] for e in agent.db.execute(select(TeachingEvent).order_by(TeachingEvent.seq)).scalars()
            if "outcome" in e.payload]
    assert said == ["unsure"]
    assert not any(r.counted for r in agent.db.execute(select(LearningEvidence)).scalars())


def test_the_review_lists_the_choices_of_every_other_diagram_task():
    for key in tasks.LAB_ANSWERABLE:
        r, b = step(f"lab:{key}"), tasks.build(f"lab:{key}")
        label = [c["label"] for c in b.public["choices"]]
        if b.public["pick"] == "link":                       # an arrow from any node to any node or NULL
            assert [c["text"] for c in r["choices"]] == [f"{a} → {z}" for a in label if a != "NULL" for z in label]
        else:
            assert sorted(c["text"] for c in r["choices"]) == sorted(label)
        assert [c["text"] for c in r["choices"] if c["outcome"] == "correct"] == [r["answer"]] or key == "order"
        assert [w["text"] for w in r["wrong"]] == [c["text"] for c in r["choices"] if c["outcome"] == "wrong"] != []
    assert [w["text"] for w in step("lab:order")["wrong"]] == ["curr = newNode;"]          # the other four belong in the program
    assert bank._wrongs(step("lab:repair")) == "any other arrow (19)"


def test_the_review_lists_every_wrong_choice_a_lesson_question_showed():
    listed = {(r["id"], w["text"]) for r in bank.lesson_steps() for w in r["wrong"] if w["offered"] != "never"}
    assert listed == set(bank.played()["offered"])


def test_what_is_missing_is_counted_as_the_server_counts_it():
    everything = assessment.bank(bank.RUBRIC)
    for kc in catalog.kcs():
        server = [{k: g[k] for k in ("what", "have", "need")} for g in assessment.bank_gaps(kc, bank.RUBRIC)]
        assert bank.lesson_gaps(kc, everything) == server, kc
    # a lesson can verify exactly the skills it has enough questions for, by the server's own judge
    short = {s["id"] for s in bank.skills() if s["lesson_gaps"]}
    assert {s["id"] for s in bank.skills() if s["best_case"] != "verified"} == short == {"KC01", "KC02", "KC04", "KC05", "KC10"}
    # a learner who is always right never gets the easy setting, and only that one asks for KC03's bugs
    right = bank.best_case(settings=(2, 3))
    assert {s for s, x in bank.best_case().items() if x["result"] == "verified" != right[s]["result"]} == {"KC03"}
    assert all(r["asked"][1] and not r["asked"][2] and not r["asked"][3] for r in bank.lesson_steps()
               if r["skill"] == "KC03" and r["facet"] == "debug")
    with_demo = bank.best_case(True)
    assert with_demo["KC05"]["result"] == "verified"            # why the server sees no gap there
    assert all(x["result"] != "verified" for s, x in {**with_demo, **bank.best_case()}.items() if s.startswith("scope:"))


@pytest.mark.parametrize("op, line, then, want", [               # want: what the next question's answers are called
    ("insertAtHead", 1, "op:insertIntoEmpty:fill_blank", ["after_example"]),      # its last line is one the help covered
    ("insertAtHead", 1, "op:insertAtHead:find_bug", ["independent_correct", "after_example"]),    # the line, then the fix
    ("removeAtHead", 0, "op:removeAtHead:ordering", ["independent_correct"]),
    ("insertAtTail", 3, "op:removeAtTail:fill_blank", ["independent_correct"]),
    ("insertAtTail", 1, "op:insertAtTail:find_bug", ["independent_correct", "after_example"]),
])
def test_an_answer_after_help_is_classed_as_the_server_classes_it(agent, monkeypatch, op, line, then, want):
    """The audit asks the server's fold about facts it writes itself. Here the same moves go
    through the server: help on one blank, the question finished, then the next question."""
    _script(monkeypatch, f"op:{op}:fill_blank", then)
    agent.open_run()
    agent.act("start")
    for _ in range(line):
        agent.act("submit", answer(agent))
    agent.act("help")
    agent.act("continue")
    solve(agent)
    agent.act("next")
    solve(agent)
    asked = {e.id: e.payload for e in agent.db.execute(select(TeachingEvent)).scalars()}
    helped = next(r for r in bank.lesson_steps() if r["exposure"] == f"{op}:fill_blank:line{line}")
    seen = [(asked[r.event_id], r) for r in agent.db.execute(select(LearningEvidence).where(
        LearningEvidence.is_primary).order_by(LearningEvidence.seq)).scalars()]
    first = next(p for p, _ in seen if p["target"] == f"line{line}")
    assert [tuple(h["covers"]) for h in first["assistance_before"]] == [bank._covers(helped)]
    after = [(p, r) for p, r in seen if p["item_key"] == then and r.kc_id == helped["skill"]]
    assert [r.classification for _, r in after] == want
    for p, r in after:
        assert r.classification == bank.class_after(
            (helped["item_key"], helped["exposure"], helped["target"], helped["line"]), bank._covers(helped),
            (then, p["exposure_key"], p["target"], p["step"])), p["exposure_key"]


def test_what_a_lesson_can_offer_after_help():
    a = bank.after_help(step("insertAtHead:fill_blank:line1#head"))
    assert a["first_visit"] == {"state": "nothing", "next": []}  # Unit 1 has no other fill-in question that would count
    assert a["all_open"]["state"] == "same behaviour"
    assert all(x.endswith(":line") for x in a["all_open"]["next"])                    # finding the bug, not choosing the same line again
    assert bank.after_help(step("insertAtHead:ordering"))["first_visit"] is None     # not open on a first visit
    for r in bank.lesson_steps():
        for f in bank.followups(r):
            assert f["exposure"] != r["exposure"] and not f["exposure"].startswith("lab:unlink2")     # never itself, never a kept check


def test_the_other_operation_done_first_leaves_nothing_new_on_a_first_visit():
    visits = {u["unit"]: (u["blanks"], u["none"], u["none_second"]) for u in bank.first_visits()}
    assert visits == {1: (9, 9, 9), 2: (13, 5, 9), 3: (14, 14, 14), 4: (16, 1, 9), 5: (10, 10, 10)}
    for r in bank.lesson_steps():
        for x in (bank.after_help(r)["first_visit"] or {"next": []})["next"]:
            assert x.split(":")[0] != r["operation"] and x.split(":")[1] == "fill_blank"      # so once that one was asked, none is left


@pytest.mark.parametrize("op, asked_later", [("removeAtHead", "line1"), ("reverseList", "line0")])
def test_a_line_that_was_shown_filled_in_counts_as_seen_on_the_server(agent, monkeypatch, op, asked_later):
    """The easy setting asks two blanks and shows the other lines. The learner has read those lines, so a right
    answer there in the next question is no first try. (Until Phase F the server counted it, a finding of the
    report.) The audit calls it the same, and does not offer such a line as a follow-up."""
    key = f"op:{op}:fill_blank"
    _script(monkeypatch, {"item": key, "intra": 1, "seed": 0}, {"item": key, "intra": 2, "seed": 1})
    agent.open_run()
    agent.act("start")
    line = int(asked_later[4:])
    assert _inst(agent).public_payload["pseudocode"][line] == TEMPLATES[op]["pseudocode"][line]        # there to read
    assert asked_later not in _inst(agent).private_grading["target_keys"]
    helped = int(grading.open_target(_inst(agent).private_grading, _state(agent)["progress"])[4:])
    agent.act("help")
    agent.act("continue")
    solve(agent)
    agent.act("next")
    solve(agent)
    asked = {e.id: e.payload for e in agent.db.execute(select(TeachingEvent)).scalars()}
    r = next(r for r in agent.db.execute(select(LearningEvidence).where(LearningEvidence.is_primary)).scalars()
             if asked[r.event_id]["target"] == asked_later)
    assert asked[r.event_id]["attempt_index"] == 1 and asked[r.event_id]["assistance_before"] == []      # right at once, alone
    assert (r.classification, r.eligible, r.counted, r.exclusion_reason) == ("corrected", False, False, "seen_before")
    assert asked[r.event_id]["prior_exposures"] == 1
    here = next(row for row in bank.lesson_steps() if row["exposure"] == f"{op}:fill_blank:line{helped}")
    assert bank.class_after((key, here["exposure"], here["target"], helped), bank._covers(here),
                            (key, f"{op}:fill_blank:{asked_later}", asked_later, line)) == r.classification
    for row in bank.lesson_steps():
        if row["item_key"] == key:
            assert not any(f["exposure"].startswith(f"{op}:fill_blank") for f in bank.followups(row))


# ── mistakes: which wrong choices show one, and what clears it ────────────────

def test_a_link_says_what_it_rests_on():
    """A line mixed into an ordering question can stand anywhere, so the line where it makes the mistake decides."""
    how = {(x["choice"], x["id"]): x["how"] for x in bank.links() if x["step"] == "removeAtHead:ordering"}
    assert how == {("free(head);", "free-wrong-node"): bank.HOW[0],
                   ("temp = head.next;", "forget-free"): bank.HOW[1],         # in place of the free: nothing is freed
                   ("temp = head.next;", "free-wrong-node"): bank.HOW[2]}     # in place of `temp = head`, not of the free
    # a choice that no ordinary question offers, and the question picked for a mistake that does
    aimed = next(w for w in step("insertAtHead:find_bug:bug1-s1:fix")["wrong"] if w["text"] == "head.next = newNode;")
    assert aimed["offered"] == bank.AIMED and not bank.met(aimed)
    b = tasks.build("op:insertAtHead:find_bug", intra=2, seed=0, target_misconception="move-before-link", rng=random.Random(0))
    assert b.private["variant"] == "bug1-s1" and "head.next = newNode;" in b.private["labels"].values()


def test_a_mistake_stays_open_exactly_where_too_few_other_places_are_left():
    by, need = {m["id"]: m for m in bank.mistakes()}, assessment.knobs(version=bank.RUBRIC)["misconception_counters"]
    for m in by.values():                       # counted from the questions, and as the server's judge said it
        assert set(m["stuck_if_shown_on"]) == {x for x, n in m["places_left"].items() if n < need}, m["id"]
        assert m["server_notices"] == bool(m["stuck_if_shown_on"]), m["id"]        # and the server says that questions are missing
    says = {k: sorted(m["id"] for m in by.values() if m["bank_can_clear"] == k) for k in {m["bank_can_clear"] for m in by.values()}}
    assert says["never"] == ["drop-remainder", "free-before-unlink", "meet-check-outside", "missing-base-case", "null-head-is-node",
                             "overwrite-before-save", "tail-not-null"]
    assert says["depends on where it was shown"] == ["link-one-too-far", "no-cut", "stop-too-early", "walk-off-end"]
    assert says["nothing shows it"] == ["guard-slow"]
    assert {kc for m in by.values() for kc in m["blocks"]} == {"KC06", "KC07", "KC08", "KC09", "KC10", "KC11", "KC12"}


def drawn(item: dict, seed: int) -> tasks.Built:
    """The question the server builds from this script entry when it draws this seed (orchestrator._prepare)."""
    with rand.seeded(seed):
        return tasks.build(item["item"], intra=item["intra"], seed=item.get("seed", seed % 1000), rng=random.Random(seed))


def still_asked_for(agent, mid: str) -> list[tuple[str, int, int]]:
    """What the server's judge still wants before the mistake is cleared, from the facts the server wrote."""
    facts = [assessment.as_event(e) for e in agent.db.execute(select(TeachingEvent).order_by(TeachingEvent.seq)).scalars()]
    now = assessment.replay(facts, bank.RUBRIC).judge(facts[-1]["seq"], facts[-1]["occurred_at"], "facts", record=False)[catalog.link_of(mid)]
    return [(g["code"], g["have"], g["need"]) for g in now["missing"] if g.get("misconception") == mid]


def one_mistake_then_all_right(agent, monkeypatch, mid: str, op: str, orderings: list[bool], line: int | None = None) -> SimpleNamespace:
    """On the server: the learner makes the mistake on a blank of `op` (the first that offers it, or the one on `line`)
    and gets everything after that right, at the
    first try and without help: the rest of the question, the operation's three bugs, and its ordering question
    once per entry of `orderings`. The entry says whether that question offers the mistake again. A question
    follows from one seed, so the test looks up a seed for each and leaves nothing to chance."""
    row = next(r for r in bank.lesson_steps() if r["operation"] == op and r["format"] == bank.FORMATS["fill_blank"]
               and line in (None, r["line"]) and any(x["id"] == mid for w in r["wrong"] if bank.met(w) for x in w["links"]))
    fill = {"item": f"op:{op}:fill_blank", "intra": 2, "seed": row["sets"][0]}
    bugs = [{"item": f"op:{op}:find_bug", "intra": level} for level in (1, 2, 3)]
    order = {"item": f"op:{op}:ordering", "intra": 2}
    draws = iter([next(s for s in range(1000) if mid in grading.available(drawn(fill, s).private, row["target"])), 0, 0, 0]
                 + [next(s for s in range(1000) if (mid in grading.available(drawn(order, s).private, "order")) == again) for again in orderings])
    monkeypatch.setattr(runtime, "seed", lambda: next(draws))
    _script(monkeypatch, fill, *bugs, *[order] * len(orderings))
    agent.open_run()
    agent.act("start")
    while grading.open_target(_inst(agent).private_grading, _state(agent)["progress"]) != row["target"]:
        agent.act("submit", answer(agent))
    priv = _inst(agent).private_grading
    options = priv["tags"]["lines"][str(row["line"])]["options"]
    agent.act("submit", {"kind": "blank", "slot_id": row["target"], "option_id": next(
        i for i, label in priv["slots"][row["target"]]["labels"].items() if mid in options.get(label, []))})
    asked = []
    while agent.view["screen"] == "task":
        asked.append(_inst(agent).private_grading)
        solve(agent)
        agent.act("next")
    assert len(asked) == 4 + len(orderings) and next(draws, None) is None
    graded = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "answer_graded").order_by(TeachingEvent.seq)).scalars()
    rows = agent.db.execute(select(LearningEvidence).order_by(LearningEvidence.seq)).scalars().all()
    assert [r.misconception_id for r in rows if r.classification == "misconception_pick" and r.misconception_id == mid] == [mid]
    kc, by = catalog.link_of(mid), {e["exposure"]: e for e in assessment.bank(bank.RUBRIC)}
    offers = {x: grading.available(p, t) for p in asked for t, x in p["target_keys"].items()}
    return SimpleNamespace(
        left=still_asked_for(agent, mid), asked={x for p in asked for x in p["target_keys"].values()},
        offered=[mid in e.payload["misconceptions_available"] for e in graded if e.payload["target"] == "order"],
        for_the_skill=[(r.classification, r.eligible) for r in rows if r.is_primary and r.family_id == by[f"{op}:ordering"]["family"]],
        against_the_mistake=[r.eligible for r in rows if r.misconception_id == mid and r.family_id == by[f"{op}:ordering"]["family"]],
        audit=bank.waits(bank._verdict([(f"q{i}", [(by[x], mid if x == row["exposure"] else None) for x in p["target_keys"].values()])
                                        for i, p in enumerate(asked)], offers, {kc})[kc], mid))


ONE_SHORT = [("insufficient_bank", 1, 2)]            # no new question is left that could be the second place


@pytest.mark.parametrize("mid, op, orderings, bank_says, left", [
    pytest.param("advance-after-free", "deleteEntireList", [True], "yes", [], id="offered-again"),
    pytest.param("advance-after-free", "deleteEntireList", [False], "yes", ONE_SHORT, id="not-offered-again"),
    pytest.param("overwrite-before-save", "reverseList", [True], "never", ONE_SHORT, id="the-bank-has-too-few-places"),
])
def test_only_a_question_that_offered_the_mistake_again_speaks_against_it(agent, monkeypatch, mid, op, orderings, bank_says, left):
    """One operation has this mistake. What the bank could clear at best does not depend on the draw. What this learner
    has cleared does: the ordering question of deleteEntireList shows `curr = head.next;` in some draws only. A right answer
    to a question without that line counts for the skill as always, and says nothing about the mistake. By then every
    question that can offer it has been asked. Where it is still open, the server says that questions are missing. (Until
    Phase F it went on asking for one more right answer, a finding of the report.)"""
    got, m = one_mistake_then_all_right(agent, monkeypatch, mid, op, orderings), next(m for m in bank.mistakes() if m["id"] == mid)
    assert got.offered == orderings                                          # the draw, as the server recorded it
    assert m["bank_can_clear"] == bank_says and set(m["offered_in"]) <= got.asked
    assert got.left == left and assessment.knobs(version=bank.RUBRIC)["misconception_counters"] == 2
    assert got.for_the_skill == [("independent_correct", True)]
    assert got.against_the_mistake == [True] * sum(orderings)
    assert got.audit == [code for code, *_ in left]                          # the audit's made-up learners are judged the same


@pytest.mark.parametrize("line, left", [(1, []), (3, ONE_SHORT)])
def test_a_mistake_made_on_a_later_line_is_not_cleared_by_the_lines_before_it(agent, monkeypatch, line, left):
    """Only sortList has `no-cut`: on three lines of its fill-in, on the fix of two bugs and in its ordering question. Made on
    the first of those lines, the rest clears it. Made on the last, only the ordering question is left: the lines before it were
    answered or read by then, and the two bugs ask about that very line."""
    got = one_mistake_then_all_right(agent, monkeypatch, "no-cut", "sortList", [True], line)
    m = next(m for m in bank.mistakes() if m["id"] == "no-cut")
    assert m["bank_can_clear"] == "depends on where it was shown" and m["stuck_if_shown_on"] == ["sortList:fill_blank:line3"]
    assert got.left == left and got.audit == [code for code, *_ in left]


def test_a_question_that_comes_back_with_the_wrong_choice_is_too_late(agent, monkeypatch):
    """The first time the line was not there, the second time it is. Only the first time a question is asked counts."""
    got = one_mistake_then_all_right(agent, monkeypatch, "advance-after-free", "deleteEntireList", [False, True])
    assert got.offered == [False, True] and got.left == ONE_SHORT
    assert got.for_the_skill == [("independent_correct", True), ("corrected", False)] and got.against_the_mistake == [False]


def test_the_plans_own_example_is_not_cleared_by_the_lessons_that_follow(agent, monkeypatch):
    """TA6.6 section 6.2: head is moved before the new node is linked, in the ordering question of insertAtHead. The bank has
    enough places for that mistake. But this question comes last in its operation, what came before does not count, and
    of the two operations that offer the mistake only insertAtPosition is left. Once that is used up too, the server says so."""
    monkeypatch.setattr(runtime, "seed", lambda: 0)
    _script(monkeypatch, *({"item": f"op:{op}:{q}", "intra": 2} for op in ("insertAtHead", "insertAtPosition") for q in tasks.QUESTION_TYPES))
    agent.open_run()
    agent.act("start")
    while agent.view["screen"] == "task":
        if _inst(agent).item_key == "op:insertAtHead:ordering":
            at = {x["index"]: b for b, x in _inst(agent).private_grading["blocks"].items() if x["role"] == "step"}
            agent.act("submit", {"kind": "order", "blocks": [at[0], at[2], at[1]]})              # head = newNode; before newNode.next = head;
        solve(agent)
        agent.act("next")
    assert still_asked_for(agent, "move-before-link") == ONE_SHORT
    m = next(m for m in bank.mistakes() if m["id"] == "move-before-link")
    assert m["bank_can_clear"] == "yes" and m["made_at"]["insertAtHead:ordering"] == {level: [0, bank.LEARNERS] for level in bank.LEVELS}


def test_enough_questions_in_the_bank_do_not_clear_a_mistake_for_every_learner():
    by, need = {m["id"]: m for m in bank.mistakes()}, assessment.knobs(version=bank.RUBRIC)["misconception_counters"]
    for m in by.values():
        for level, got in m["learners_clear"].items():
            cleared, made = (got["first_chance"][i] + got["later"][i] for i in (0, 1))
            assert 0 <= cleared <= made and got["first_chance"][1] <= bank.LEARNERS, m["id"]
            assert m["bank_can_clear"] in ("yes", "depends on where it was shown") or not cleared, m["id"]
            assert [cleared, made] == [sum(x[level][i] for x in m["made_at"].values()) for i in (0, 1)], m["id"]
            for learner in range(12):            # the judge's verdicts, counted by hand: the places after it that offered it too
                places = [e for _, es in bank.drawn_for(learner, level) for e, mids in es if m["id"] in mids]
                by_ = "context" if m["cleared_by"] == "operations" else "family"
                assert bank.if_made(m["id"], learner, level) == [
                    (e["exposure"], len({x[by_] for x in places[i:] if x["family"] != e["family"]}) >= need) for i, e in enumerate(places)], m["id"]
    lucky = by["advance-after-free"]
    assert lucky["bank_can_clear"] == "yes" and 0 < lucky["learners_clear"][2]["first_chance"][0] < lucky["learners_clear"][2]["first_chance"][1]
    assert 0 < lucky["offered_in"]["deleteEntireList:ordering"][2] < 1
    assert by["double-step"]["bank_can_clear"] == "yes" and not any(got[when][0] for got in by["double-step"]["learners_clear"].values() for when in got)


def test_a_learner_starts_with_the_same_set_of_blanks_in_every_operation(agent):
    """What `drawn_for` takes for granted about a lesson."""
    agent.open_run()
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    first = {course.item_of(agent.db, run, {}, op, "new", rule="test", emotion="engaged").seed for op in curriculum.ALL_UNIT_OPS}
    assert len(first) == 1
    later = {op: {"attempts": n} for n, op in enumerate(curriculum.ALL_UNIT_OPS)}
    assert [course.item_of(agent.db, run, later, op, "new", rule="test", emotion="engaged").seed - min(first)
            for op in curriculum.ALL_UNIT_OPS] == list(range(12))


# ── flags and review status ───────────────────────────────────────────────────

def test_a_flag_names_what_does_not_fit():
    own = step("insertAtHead:fill_blank:line1#head")
    assert own["skill"] == own["shows"][:4] == "KC08" and own["flags"] == []
    last = step("insertAtHead:fill_blank:line2#newNode")
    assert last["flags"] == ["the catalog says this does not count for KC08: Getting only the last blank of an insertion right."]
    start = step("insertAtTail:fill_blank:line0#head")
    assert start["skill"] == "KC05" and start["shows"] is None and start["flags"] == ["shows none of the catalog's behaviours"]
    lost = step("deleteEntireList:fill_blank:line1#curr")
    assert lost["skill"] == "KC07" and lost["shows"][:4] != "KC07" and lost["why"]
    for r in bank.steps():
        fits = r["shows"] is not None and r["shows"][:4] == r["skill"]
        assert bool(r["why"]) == (not fits) and (fits or r["flags"])


def test_two_readers_make_a_doubt_firm_and_one_leaves_it_open():
    """A second reader judged every lesson question without seeing our reading. A doubt that both
    raise is kept apart from one that only one of them raises."""
    lesson = {bank._reading(r["id"]) for r in bank.lesson_steps()}
    assert set(bank.notes()["second_reading"]["answers"]) == lesson and set(bank.notes()["second_reading"]["ours_at_first"]) <= lesson
    assert step("deleteEntireList:fill_blank:line1#curr")["doubted_by"] == "both readers"
    ours = step("reverseList:fill_blank:line0#NULL")
    assert ours["flags"] and ours["skill"] in {s[:4] for s in ours["second"]} and ours["doubted_by"] == "one of two readers"
    theirs = step("sortList:fill_blank:line4#mid")
    assert not theirs["flags"] and theirs["doubted_by"] == "one of two readers"
    # a second choice that fits is no doubt, and a diagram task has only our reading
    link = step("insertAtHead:fill_blank:line1#head")
    assert link["second"] == [None, "KC08.build_insertion"] and link["doubted_by"] is None
    assert step("lab:front")["second"] is None and step("lab:front")["doubted_by"] == "our reading"
    a, who = bank.agreement(), Counter(r["doubted_by"] for r in bank.lesson_steps())
    assert a["readings"] == len(lesson) and a["same_verdict_at_first"] < a["same_verdict_now"] < len(lesson)
    assert sum((Counter(c) for c in bank.doubts().values()), Counter()) == Counter({k: n for k, n in who.items() if k})


def test_no_program_that_works_is_marked_wrong_for_a_line_mixed_into_it():
    """Every arrangement with a mixed-in wrong line is marked wrong. None of them works, with one such
    line, two or three (the item check tries one at a time). The program's own lines: `played`."""
    ways = 0
    for op in curriculum.ALL_UNIT_OPS:
        own, boards = TEMPLATES[op]["pseudocode"], list(iq.boards(op))
        pool = own + [w["text"] for w in step(f"{op}:ordering")["wrong"]]
        assert len(pool) == len(own) + 3
        for p in itertools.permutations(range(len(pool)), len(own)):
            ways += 1
            if max(p) >= len(own):
                assert not px.check_program(op, [pool[i] for i in p], boards, stop_on_fail=True).correct, (op, p)
    assert ways == ARRANGEMENTS                                 # the report's number


def test_an_accepted_order_that_goes_against_its_skill_is_pointed_out():
    cut, free = 3, 4                                            # curr.next = NULL; free(temp);
    assert [o for o in iq.template_valid_orders("removeAtTail") if o.index(free) < o.index(cut)]
    assert "before cutting it off" in step("removeAtTail:ordering")["look"]


def test_nothing_looks_reviewed_until_a_teacher_signs_the_file_it_rests_on(monkeypatch):
    assert set(bank.reviewed().values()) == {"nobody", 0}
    rows = [*bank.steps(), *bank.skills(), *bank.mistakes(), *bank.probes()]
    assert {r["review"] for r in rows} == {w["review"] for r in bank.steps() if r["item_key"].startswith("op:") for w in r["wrong"]} \
        == {bank.UNREVIEWED}
    signed = {**bank.reviewed(), "item_skills": "A. Teacher"}
    monkeypatch.setattr(bank, "reviewed", lambda: signed)
    assert bank._review("item_skills", "bank_notes") == bank.UNREVIEWED       # one signature is not two
    signed["bank_notes"] = "A. Teacher"
    assert bank._review("item_skills", "bank_notes") == "reviewed by A. Teacher"


def test_the_decisions_are_questions_with_choices():
    ds = bank.decisions()
    assert len(ds) == 11
    for d in ds:
        assert d["question"].endswith("?") and [c[:2] for c in d["choices"]] == ["A.", "B.", "C."][:len(d["choices"])]
        assert d["suggestion"][0] in {c[0] for c in d["choices"]}


REPORT = Path(__file__).resolve().parents[2] / "docs" / "tutor-agent" / "TA6.6-bank-audit.md"
WORDS = "no one two three four five six seven eight nine ten eleven twelve".split()


def test_the_reports_numbers_are_the_audits():
    """The report describes the bank of the versions it names. While those are today's, so are
    its numbers; a later bank makes it history (write a new report then)."""
    text, v = REPORT.read_text(encoding="utf-8"), bank.versions()
    if f"bank {v['bank']}, skills {v['skills']}, rubric {v['rubric']}, warm-up {v['warm_up']}, lab {v['lab']}, notes {v['notes']}" not in text:
        pytest.skip("the report describes an older bank")
    ls, best = bank.lesson_steps(), {s for s, x in bank.best_case().items() if x["result"] == "verified"}
    always_right = [s for s, x in bank.best_case(settings=(2, 3)).items() if x["result"] == "verified" and s.startswith("KC")]
    visits, later = bank.first_visits(), Counter(bank.after_help(r)["all_open"]["state"] for r in ls)
    blanks = [r for r in ls if r["format"] == bank.FORMATS["fill_blank"]]
    picks = [x for x in bank.links() if bank.met(x)]
    how = Counter(x["how"] for x in picks)
    wrong = [w for r in ls for w in r["wrong"]]
    met = [w for w in wrong if bank.met(w)]
    total = [sum(u[k] for u in visits) for k in ("blanks", "none", "none_second")]
    who, read = Counter(r["doubted_by"] for r in ls), bank.agreement()
    alone, in_doubt = Counter(bank.only_credit(r) for r in ls if r["doubted_by"]), who["both readers"] + who["one of two readers"]
    clear = Counter(m["bank_can_clear"] for m in bank.mistakes())
    never, partly = clear["never"], clear["depends on where it was shown"]
    luck = {name: [f"{c:,} of {n:,}" for c, n in bank.chances(level).values()] for level, name in enumerate(("easy", "middle", "hard"), 1)}
    unlucky = [m["id"] for m in bank.mistakes() if m["bank_can_clear"] == "yes"
               and not any(got[when][0] for got in m["learners_clear"].values() for when in got)]
    stuck = [m for m in bank.mistakes() if m["stuck_if_shown_on"]]
    blocked = sorted({kc for m in stuck for kc in m["blocks"]} & best)
    lines: dict[str, set] = {}
    for r in blanks:
        lines.setdefault(r["exposure"], set()).add((r["shows"] or "none")[:4])
    says = [
        # the answer
        f"it marked {sum(bank.played()['graded'].values()):,} answers",
        f"agree on this for {who['both readers']} of {len(ls)} lesson steps. For {who['one of two readers']} more, only one of them does",
        f"at least {total[1]} of {total[0]} blanks have no second question",
        f"For {never} of the {len(bank.mistakes())} listed mistakes, one wrong choice", f"For {clear['yes']} more there are enough questions",
        f"enough questions to verify {sum(s.startswith('KC') for s in best)} of 12 skills and {sum(s.startswith('op:') for s in best)} of 12 "
        f"operations. A learner who is always right gets to {len(always_right)} skills at most",
        # 1. skills
        f"This is so on {sum(len(x) > 1 for x in lines.values())} of {len(lines)} lines",
        *(f"| {k['both readers'] or '-'} | {k['one of two readers'] or '-'} |" for k in bank.doubts().values()),
        f"{WORDS[len(bank.notes()['unclear'])].capitalize()} of its twelve descriptions can be read in two ways",
        f"That is so for {alone['yes']} of the {in_doubt} steps, and for {alone['with some sets of blanks']} more with some sets",
        # 2. after help
        *(f"| {u['unit']} | {u['blanks']} | {u['none']} | {u['none_second']} |" for u in visits),
        "| **All** | " + " | ".join(f"**{n}**" for n in total) + " |",
        f"{later['nothing']} of {len(ls)} steps still have none in their unit. For {later['same skill, another behaviour']} more",
        f"{sum(r['asked'][1] == 0 for r in blanks)} of the {len(blanks)} blanks are never asked there",
        # 6. mistakes
        f"{len(picks)} links between a mistake and a wrong choice that a learner can pick ({sum(bool(w['links']) for w in met)} choices",
        *(f"- **{how[h]}:**" for h in bank.HOW),
        f"{sum(not w['links'] for w in met)} of the {len(met)} wrong choices a learner can meet have no link",
        f"{WORDS[sum(w['offered'] == bank.AIMED for w in wrong)].capitalize()} more choices come only in a question picked for a mistake",
        f"For {WORDS[never]} mistakes lessons do not have two such places. For {WORDS[partly]} more it depends",
        f"one wrong choice can keep {', '.join(blocked[:-1])} or {blocked[-1]} from ever being verified",
        f"For {sum(m['server_notices'] for m in stuck)} of these {len(stuck)} mistakes the server now says that questions are missing",
        *(f"| {m['skill']} | {', '.join(f'`{o}`' for o in sorted(m['offered_on'], key=bank.OPS.index))} | "
          f"{'never' if m['bank_can_clear'] == 'never' else 'not if'}" for m in stuck),
        f"For the other {clear['yes']} mistakes it has enough questions", f"we used {bank.LEARNERS} made-up learners",
        *(f"| {name} | cleared in {first} cases | cleared in {later} |" for name, (first, later) in luck.items()),
        *(f"One of the {clear['yes']}, `{x}`, was never cleared at any setting" for x in unlucky),
        # how it was checked
        f"All {ARRANGEMENTS:,} arrangements",
        f"the same verdict on {read['same_verdict_at_first']} of {read['readings']} questions and named the same behaviour on "
        f"{read['same_behaviour_at_first']}", f"corrected {read['corrected_since']} of our own readings",
        f"the same verdict on {read['same_verdict_now']}",
        f"For {sum('is listed under' in (r['why'] or '') for r in ls)} of the steps in doubt, our reason is the skill that the mistake list",
        *(f"| {p['id']} | {bank.UNIT_NO[p['operation']]} `{p['operation']}` |" for p in bank.probes()),
    ]
    needs = {s["id"]: ", ".join(s["prerequisites"]) or "nothing" for s in bank.skills()}
    for s in bank.skills():
        says.append(f"| {s['id']} {s['name']} | {needs[s['id']]} | {'Unit ' + str(s['first_unit']) if s['first_unit'] else 'never'} "
                    f"| {', '.join(s['warm_up']) or 'none'} |")
    for o in bank.operations():
        says.append(f"| `{o['operation']}` | {o['unit']} | {', '.join(o['measures'])} | {', '.join(o['only_touched'])}{' ' if o['only_touched'] else ''}"
                    f"| {o['orders']['right']} of {o['orders']['all']} |")
    assert [x for x in says if x not in text] == []
    assert all(f"| `{m['id']}` |" in text for m in stuck) and len(re.findall(r"^\| `[a-z-]+-[a-z-]+` \|", text, re.M)) == len(stuck)
    assert len(re.findall(r"^\| \d+ \| [^|]*\? \| [^|]+ \|$", text, re.M)) == len(bank.decisions())


# ── the review sheet, the data, the AI pool ───────────────────────────────────

def test_the_sheet_opens_and_asks_only_in_the_yellow_columns(tmp_path):
    path = tmp_path / "review" / "bank.xlsx"
    bank.write_sheet(path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["Read me", "Decisions", "Missing", "Questions", "Skills", "Mistakes", "Wrong choices", "Operations"]
    rows = {name: list(wb[name].iter_rows(values_only=True)) for name in wb.sheetnames}
    assert len(rows["Decisions"]) == len(bank.decisions()) + 1 and len(rows["Missing"]) == len(bank.missing()) + 1
    assert len(rows["Questions"]) == sum(r["target"] != "line" for r in bank.steps()) + 1
    assert len(rows["Skills"]) == len(rows["Operations"]) == 13 and len(rows["Mistakes"]) == len(bank.mistakes()) + 1
    for name, answers in (("Decisions", 2), ("Missing", 2), ("Questions", 3), ("Skills", 4), ("Mistakes", 3)):
        head, *body = rows[name]
        assert "Note" in head[-answers:] and not any(any(r[-answers:]) for r in body), name          # nothing filled in for the teacher
        assert all(wb[name].cell(row=2, column=len(head) - i).fill.fgColor.rgb.endswith("FFF2CC") for i in range(answers))
    assert "No teacher has confirmed any of it" in "\n".join(r[0] or "" for r in rows["Read me"])
    # a teacher sees every choice a learner gets, the wrong lines of an ordering question included, and who doubts the skill
    head, *body = rows["Questions"]
    wrong, look, rid = (head.index(h) for h in ("Wrong choices", "Look at this first", "Id (for the developer)"))
    ids = [r[rid] for r in body]                                                                    # a bug's line and fix share a row
    assert ids == list(dict.fromkeys(bank._reading(r["id"]) for r in bank.steps())) and len(set(ids)) == len(ids)
    assert {"lab:fix", "insertAtHead:find_bug:bug0-s3"} <= set(ids)
    assert next(r for r in body if r[rid] == "insertAtHead:ordering")[wrong].split("\n") == \
        ["head.next = newNode;", "newNode.next = head.next;", "newNode = head;"]
    lesson = {r[rid]: r[look] or "" for r in body if not r[rid].startswith("lab:")}
    assert "before cutting it off" in lesson.pop("removeAtTail:ordering")                            # no doubt, but worth a look
    assert {x.split(":")[0].split(" doubt")[0] for x in lesson.values()} == {"", "Both readers", "Only the first reader", "Only the second reader"}
    head, *body = rows["Mistakes"]
    enough, first, later, mid = (next(i for i, h in enumerate(head) if x in h) for x in ("Once shown", "at the first chance", "made later", "Id"))
    assert Counter(r[enough].split(":")[0] for r in body) == {"yes": 12, "never": 7, "not if shown in": 4, "no question can show it": 1}
    got = next(m["learners_clear"] for m in bank.mistakes() if m["id"] == "advance-after-free")
    for col, when in ((first, "first_chance"), (later, "later")):
        assert next(r for r in body if r[mid] == "advance-after-free")[col].split("\n") == \
            [f"{name}: {x[when][0]} of {x[when][1]}" for name, x in zip(("easy", "middle", "hard"), got.values())]
    assert not any(c.data_type == "f" for ws in wb for r in ws.iter_rows() for c in r)               # code, never a formula


def test_a_sheet_that_someone_has_filled_in_is_never_written_over(tmp_path, monkeypatch, capsys):
    sheet, data = tmp_path / "bank.xlsx", tmp_path / "bank.json"
    monkeypatch.setattr(sys, "argv", ["teaching_bank_audit.py", "--out", str(tmp_path / "bank")])
    assert bank.main() == 0 and bank.main() == 0                 # still as this script wrote it: made again
    wb = load_workbook(sheet)
    head = [c.value for c in wb["Decisions"][1]]
    wb["Decisions"].cell(row=2, column=head.index("Your choice") + 1).value = "B"
    wb.save(sheet)
    kept = sheet.read_bytes(), data.read_bytes()
    capsys.readouterr()
    assert bank.main() == 1 and "Nothing was written" in capsys.readouterr().out
    assert (sheet.read_bytes(), data.read_bytes()) == kept
    data.unlink()                                                # nothing is left that says who wrote the sheet
    assert bank.main() == 1 and sheet.read_bytes() == kept[0] and not data.exists()


def test_the_audit_is_data_and_changes_nothing():
    before = random.getstate()
    out = json.loads(json.dumps(bank.audit()))
    assert random.getstate() == before
    assert out["versions"] == bank.versions() == {"bank": tasks.BANK_VERSION, "skills": catalog.VERSION, "notes": "v1",
                                                  "rubric": bank.RUBRIC, "warm_up": placement.VERSION,
                                                  "lab": out["versions"]["lab"]}
    assert "reviewed by a teacher" in out["what"] and len(out["steps"]) == len(bank.steps())
    assert all("after_help" in r for r in out["steps"] if r["served"] == "lesson") and out["readings"]["readings"] == 130


def test_the_ai_pool_is_only_counted(db, monkeypatch):
    q = generate_find_bug_question("insertAtHead", QuestionSpec("find_bug", 1, {}, "insertAtHead", "engaged", intra_difficulty=2))
    old = {**q, "pseudocode": list(q["pseudocode"])}
    old["pseudocode"][0 if q["bug_line"] else 1] = "old.line = NULL;"         # another program than today's
    for i, payload in enumerate((q, old)):
        db.add(QuestionPool(operation="insertAtHead", question_type="find_bug", intra_difficulty=2, payload=payload, content_hash=str(i)))
    db.commit()
    monkeypatch.setattr("app.database.SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    found = bank.pool()
    assert (found["rows"], found["current"], found["outdated"]) == (2, 1, 1)
    assert found["outdated_by_operation"] == {"insertAtHead": 1} and found["types"] == {"find_bug": 1}
    assert len(found["at_or_below_refill_mark"]) == found["combinations"] == 72                     # one question is not enough either
    assert [r.times_served for r in db.query(QuestionPool).all()] == [0, 0]

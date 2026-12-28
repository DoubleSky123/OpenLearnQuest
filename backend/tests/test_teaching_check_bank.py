"""The check bank and what it is for (TA6.6): every part the rubric asks of an operation has a new
question that practice can never use up, in all five units, and each question is what it says."""
import json

import pytest

import teaching_coverage as coverage
from app.services import curriculum
from app.services import pseudo_exec as px
from app.services.teaching import assessment, catalog, check_bank, next_step, tasks


def test_every_question_has_one_right_answer_when_it_is_run():
    assert check_bank.check() == [] and assessment.rubric_check() == [] and catalog.check() == []


def test_it_waits_for_a_teacher():
    data = check_bank.load()
    assert data["status"] == "draft" and data["reviewed_by"] is None
    assert {it["review"] for it in check_bank.items().values()} == {"unreviewed"}


def test_what_a_wrong_choice_is_said_to_do_on_this_list_is_what_happens():
    """`This works here` is only said where it does, and never left out where it does."""
    for key, it in check_bank.items().items():
        for o in it.get("options", ()) if it["kind"] == "line" else ():
            if o.get("right"):
                continue
            works = px.judge(it["operation"], check_bank.program(it, o), check_bank.shown_on(it)).correct
            said = any(w in o["does"] for w in ("works here", "nothing goes wrong", "happens to be right", "still right", "Here that is right"))
            assert not works or said, (key, o["id"], o["does"])


BASICS = {"KC01": 5, "KC02": 5, "KC04": 3}


def test_the_basics_have_questions_of_their_own_and_every_skill_can_be_verified():
    """Reading an arrow, moving a pointer and making a node are shown by no operation alone, so a learner
    who missed one at the start could practise it and never be checked on it."""
    assert {kc: len(keys) for kc, keys in check_bank.basics().items()} == BASICS
    assert all(assessment.bank_gaps(kc) == [] for kc in next_step.SKILLS)
    assert {kc for kc in next_step.SKILLS if assessment.bank_gaps(kc, "v1")} == {"KC01", "KC02", "KC04", "KC10"}


@pytest.mark.parametrize("kc", sorted(BASICS))
def test_one_missed_question_leaves_enough_to_be_verified_and_reviewed(kc):
    """Verified takes three kinds, two of them after a miss in another operation: that many are left."""
    fams = {e["family"] for e in assessment.bank() if e["kc"] == kc and not e["reserved"]}
    ops = {e["context"] for e in assessment.bank() if e["kc"] == kc and not e["reserved"]}
    assert len(fams) >= assessment.knobs(kc)["min_distinct_families"] + 2 and len(ops) >= 2


def test_a_question_about_a_board_says_what_really_happens():
    """Every choice was run: one holds. And the check notices when the file is wrong."""
    import copy
    items = {k: it for k, it in check_bank.items().items() if it["kind"] == "board"}
    for key, it in items.items():
        own = {oid: bool(o.get("right")) for oid, _, o in check_bank._own(it)}
        assert check_bank.board_verdicts(it) == own and sum(own.values()) == 1 and len(own) >= 4, key
        wrong = copy.deepcopy(it)
        for o in wrong["options"]:                        # the mark on another choice
            o.update(does="x") if o.pop("right", None) else None
        wrong["options"][-1].pop("does", None)
        wrong["options"][-1]["right"] = True
        assert any("marked right" in x for x in check_bank._check_board(wrong, set())), key


def test_an_answer_about_a_board_counts_for_its_skill_and_for_no_operation():
    for kc, keys in check_bank.basics().items():
        for key in keys:
            sm = catalog.target_map(key, "pick")
            assert (sm.kc, sm.context) == (kc, ())
            assert not any(sm.family in assessment.op_families(op) for op in next_step.OP_UNIT)
            built = tasks.build(key, seed=1)
            assert not {"options", "oracle", "works", "tell", "answer", "skill"} & set(built.public)
            assert all(set(c) == {"id", "label"} for c in built.public["choices"])
            if built.public["pick"] == "node":            # picked on the diagram: the ids are its nodes
                assert {c["id"] for c in built.public["choices"]} == {n["id"] for n in built.public["board"]["nodes"]} | {"null"}


def test_no_part_of_any_operation_is_out_of_reach():
    rows = coverage.parts()
    assert coverage.problems(rows) == []
    assert {r["operation"] for r in rows} == {op for u in curriculum.UNITS for op in u.ops} and len(rows) == 68
    assert {r["number"] for r in rows} == {1, 2, 3, 4, 5}


def test_what_the_walkthrough_found_is_closed():
    """Remove at Head stayed "Done": nothing asked about a list with one node, and free(temp) was
    left without a question of its own for a check."""
    rows = {(r["operation"], r["part"], r["key"]): r for r in coverage.parts()}
    one = rows["removeAtHead", "case", "one_node"]
    assert one["before"] == 0 and one["check"] == ["ck:R1", "ck:R2", "ck:R7"]
    assert "ck:R1" in rows["removeAtHead", "step", 2]["check"]                     # free(temp)
    never = {r["operation"] for r in rows.values() if r["had_rule"] and not r["before"]}
    assert never == {"removeAtHead", "removeAtTail", "insertAtPosition", "removeAtPosition", "deleteEntireList"}
    assert {r["operation"] for r in rows.values() if not r["had_rule"]} == {"reverseList", "detectCycle", "mergeSortedLists", "sortList"}


def test_a_question_that_prints_the_line_another_one_asks_for_is_reported(monkeypatch):
    """Who had the first one would have read the answer of the second: it would be no first look."""
    asks = next(k for k, it in check_bank.items().items() if it["kind"] == "line" and check_bank._answer(it))
    it = check_bank.items()[asks]
    other = next(k for k, x in check_bank.items().items() if k != asks and x["operation"] == it["operation"])
    assert asks not in check_bank.prints(other)
    monkeypatch.setattr(check_bank, "_prints", lambda version="ck1": {other: (asks,)})
    assert any(x.startswith(other) and asks in x for x in check_bank.check())


def test_a_thin_bank_is_reported():
    rows = [dict(r) for r in coverage.parts()]
    rows[0].update(check=[], total=9)
    rows[1].update(lesson=["a"], check=["b"], total=2)
    assert len(coverage.problems(rows)) == 2


def test_the_rubric_asks_for_no_less_than_before():
    """v2 adds questions and the four operations v1 left out. No threshold, step or case is gone."""
    old, new = assessment.rubric("v1"), assessment.rubric("v2")
    for part in ("defaults", "skills", "facets", "facet_by_type", "scopes", "reserved"):
        assert old[part] == new[part], part
    for op, rule in old["operations"].items():
        assert {c["id"] for c in rule.get("boundary_cases") or ()} <= {c["id"] for c in new["operations"][op].get("boundary_cases") or ()}


def test_under_the_old_rubric_they_do_not_exist():
    assert not any(check_bank.is_own(e["item_key"]) for e in assessment.bank("v1"))
    assert any(check_bank.is_own(e["item_key"]) for e in assessment.bank("v2"))


def test_they_never_come_as_practice_and_never_use_up_a_check_of_a_skill():
    assert not any(check_bank.is_own(f["item"]) for f in next_step.forms())
    assert sum(check_bank.is_own(f["item"]) for f in next_step.every()) == len(check_bank.items())


@pytest.mark.parametrize("key", sorted(check_bank.items()))
def test_the_page_gets_no_answer(key):
    page = tasks.build(key, seed=3).public
    text = json.dumps(page, ensure_ascii=False)
    it = check_bank.items()[key]
    for secret in ('"right"', '"does"', '"works"', it["family"], it["works"][:30], '"shows"'):
        assert secret not in text, (key, secret)
    if it["kind"] == "order":
        assert page["slots"] == len(it["lines"]) and len(page["choices"]) == len(it["lines"]) + len(it["extra"])

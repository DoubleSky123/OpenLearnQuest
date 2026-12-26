"""TA6.6 Phase B: the questions of a placement-first run (placement_bank.py, `pb1`).

Every choice of every new question is run by the pseudocode executor, and exactly the one
marked right may hold. The skill of a new question is a proposal: no other file maps it, a
wrong choice is never a misconception, and the page never gets the answer. The lab's seven
tasks keep their content and their skill; the bank only says how to route them.

`pb1` is not frozen by habit but by its hash: once a learner may have answered it, a change is
a new file (`FILES`), because an attempt keeps the bank it began with.
"""
import copy
import hashlib
import json
import random

import pytest

from app.config import settings
from app.services.teaching import catalog, grading, placement_bank as bank, placement_engine as engine, tasks
from app.services.teaching.candidates import title_of
from app.services.teaching.contracts import ChoiceAnswer

NEW = [k for k in bank.items() if bank.is_own(k)]
ON_THE_ROUTE = {k for s in engine.load()["route"] for k in s["ask"]}

# The content learners would meet. A change here is a change of what earlier answers mean:
# add a new version instead, unless no learner has used this one yet (then read the diff).
FROZEN = {"pb1": "54ccbeb9ec489479", "pr1": "1453db4e37b4c987"}


def _hash(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def test_the_bank_and_the_rules_hold_together():
    assert bank.check() == []
    assert engine.check() == []


def test_a_version_is_never_edited_in_place():
    assert {"pb1": _hash(bank.load("pb1")), "pr1": _hash(engine.load("pr1"))} == FROZEN


@pytest.mark.parametrize("key", NEW)
def test_running_the_code_makes_exactly_the_marked_choice_true(key):
    ran = bank.verdicts(key)
    assert [c for c, holds in ran.items() if holds] == [bank.private(key)["answer"]]
    assert len(ran) >= 3                                            # and at least two that do not


def test_the_twelve_questions_are_the_ones_phase_a_found_missing():
    """P01-P12 of the audit's notes, each with the skill, the unit and the operation named there."""
    notes = json.loads((bank.DATA / "bank_notes.v1.json").read_text(encoding="utf-8"))
    want = {p["id"]: (p["shows"], p["unit"], p["operation"]) for p in notes["probes"]}
    have = {k[len(bank.PREFIX):]: (f"{it['skill']}.{it['action']}", it["related"]["unit"], it["related"]["operation"])
            for k, it in bank.items().items() if bank.is_own(k)}
    assert have == want and len(have) == 12


# ── a proposal stays a proposal ────────────────────────────────────────────────

@pytest.mark.parametrize("key", NEW)
def test_a_new_questions_skill_is_a_proposal_no_other_file_knows(key):
    it = bank.items()[key]
    assert (it["mapping"], it["review"]) == ("proposed", "unreviewed")
    assert catalog.target_map(key, "pick") is None                  # so an answer is never a sample of a skill
    assert key not in tasks.item_keys()                             # and no lesson, check or review can serve it


def test_a_lab_task_keeps_the_skill_the_server_already_counts():
    for key, it in bank.items().items():
        if bank.is_own(key):
            continue
        sm = catalog.target_map(key, "pick")
        assert (it["skill"], it["family"], it["context"]) == (sm.kc, sm.family, list(sm.context))
        assert "task" not in it and "options" not in it             # its content stays in the lab's file


def test_the_whole_catalog_and_the_mastery_rubric_never_name_a_new_question():
    from app.services.teaching import assessment
    counted = json.dumps(catalog.load()["items"]) + json.dumps(assessment.rubric())
    assert "pb:" not in counted
    assert not [it["family"] for k, it in bank.items().items() if bank.is_own(k) and it["family"] in counted]


# ── what the page gets, and how an answer is judged ────────────────────────────

SECRETS = {"right", "error", "errors", "says", "answer", "oracle", "skill", "mapping", "review", "note", "context",
           "prerequisites", "means", "node", "family", "action", "bank", "item_version", "follow_ups"}


def _keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _keys(v)


@pytest.mark.parametrize("key", NEW)
def test_the_page_gets_the_question_and_nothing_that_answers_it(key):
    it = bank.items()[key]
    for seed in range(6):
        b = tasks.build(key, rng=random.Random(seed))
        assert not SECRETS & set(_keys(b.public)), SECRETS & set(_keys(b.public))
        shown = json.dumps(b.public)
        assert not [o["error"] for o in it["options"] if o.get("error") and o["error"] in shown]
        assert b.public["choices"][-1]["label"] == "Not sure"
        if it["task"]["pick"] == "option":                          # the file's own ids say what a choice is
            assert not {o["id"] for o in it["options"]} & {c["id"] for c in b.public["choices"]}
        assert (b.bank_version, b.private["item_version"]) == ("pb1", it["version"])


def test_the_right_choice_is_not_always_in_one_place():
    for key in NEW:
        if bank.items()[key]["task"]["pick"] != "option":
            continue
        places = set()
        for seed in range(30):
            b = tasks.build(key, rng=random.Random(seed))
            places.add(next(i for i, c in enumerate(b.public["choices"]) if b.private["ids"][c["id"]] == b.private["answer"]))
        assert len(places) == len(bank.items()[key]["options"]), key


@pytest.mark.parametrize("key", NEW)
def test_each_choice_is_judged_by_the_key_the_question_keeps(key):
    b = tasks.build(key, rng=random.Random(3))
    seen = {}
    for c in b.public["choices"]:
        g = grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=c["id"]))
        assert g.misconception_candidates == [] and g.target == "pick"
        seen.setdefault(g.outcome, []).append(g)
    assert len(seen["correct"]) == 1 and len(seen["unsure"]) == 1 and len(seen["wrong"]) >= 2
    assert "error" not in seen["unsure"][0].detail and "error" not in seen["correct"][0].detail
    for g in seen["wrong"]:                                         # the bank's own word, and marked as unreviewed
        assert g.detail["error"] in b.private["errors"].values() and g.detail["error_review"] == "unreviewed"
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id="right"))


def test_a_question_has_a_title_for_the_lists_that_name_it():
    assert title_of("pb:P05") == bank.items()["pb:P05"]["task"]["title"]
    assert title_of("pb:P99") == "pb:P99"
    with pytest.raises(ValueError):
        tasks.parse("pb:P99")


def test_every_line_a_learner_can_read_is_in_the_teachers_list_without_the_answer():
    rows = bank.texts()
    assert {k for k, _, _ in rows} == set(NEW)
    assert not [part for _, part, _ in rows if "right" in part or "answer" in part]


# ── a broken entry is caught ───────────────────────────────────────────────────

def _broken(monkeypatch, change):
    data = copy.deepcopy(bank.load())
    change(data["items"])
    monkeypatch.setattr(bank, "_read", lambda name: data)
    return bank.check()


def _swap_right(items):
    a, b = items["pb:P01"]["options"][:2]
    a.pop("right"), b.pop("error"), b.pop("says")
    a.update(error="x", says="x")
    b["right"] = True


@pytest.mark.parametrize("change, says", [
    (_swap_right, "running it, these hold"),
    (lambda i: i["pb:P05"]["options"].pop(), "every node and for NULL"),
    (lambda i: i["pb:P01"]["options"][1].pop("says"), "a wrong choice says what it does"),
    (lambda i: i["pb:P01"]["options"][2].update(error="moving_head_also_links"), "share one error"),
    (lambda i: i["pb:P01"]["task"].update(code=["head = head;"]), "not a line of the operation"),
    (lambda i: i["pb:P04"]["task"].update(active_line=3), "active line"),
    (lambda i: i["pb:P03"].update(skill="KC99"), "unknown skill"),
    (lambda i: i["pb:P03"].update(prerequisites=["KC11"]), "not all below"),
    (lambda i: i["pb:P03"].update(mapping="item_skills.v1"), "a new question's skill is a proposal"),
    (lambda i: i["pb:P03"].update(family="trace.walk_to_end"), "is also"),
    (lambda i: i["pb:P03"]["follow_ups"].append({"item": "pb:P11", "relation": "same_skill"}), "does not hold"),
    (lambda i: i["pb:P03"]["related"].update(operation="sortList"), "not an operation of that unit"),
    (lambda i: i["lab:D2"].update(skill="KC07"), "not the one the server counts"),
    (lambda i: i["pb:P09"]["oracle"]["same_as"].update(line=3), "cannot be run"),
])
def test_a_broken_entry_is_caught(monkeypatch, change, says):
    problems = _broken(monkeypatch, change)
    assert [p for p in problems if says in p], problems


def test_a_broken_bank_stops_the_server_only_where_it_would_be_asked(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    monkeypatch.setattr(bank, "check", lambda version="pb1": ["pb:P01: broken"])
    for how in ("on", "off"):
        monkeypatch.setattr(settings, "tutor_agent_placement", how)
        catalog.startup_check()                                     # TA6.5 does not depend on it
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    with pytest.raises(catalog.CatalogError, match="pb:P01: broken"):
        catalog.startup_check()


def test_an_unknown_bank_is_never_read_as_another():
    assert not bank.known("pb9") and not bank.known(None)
    with pytest.raises(bank.BankError):
        bank.items("pb9")

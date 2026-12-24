"""Tutor Agent TA1: the server judges every answer on the instance it built.

Every item the agent can serve is built and answered here: the lab's tasks
(judged by adaptive_lessons.Task.score, behind opaque option ids) and the
authored game items of all 12 operations (fill_blank, find_bug, ordering). The
public half of an instance never carries an answer; the private half's answers
are checked against the templates by running nothing but the board shown.
"""
import itertools
import json
import random

import pytest

from app.services import misconception_model
from app.services.adaptive_lessons import TASKS, VALID_ORDERS, ORDER_IDS
from app.services.item_quality import symbolic
from app.services.static_questions import TEMPLATES
from app.services.teaching import grading, tasks
from app.services.teaching.contracts import (BlankAnswer, ChoiceAnswer, FixAnswer, LineAnswer, LinkAnswer,
                                             OrderAnswer)

OPS = sorted(TEMPLATES)
# keys that hold an answer, a diagnosis or a hint: never in what the page receives
PRIVATE_KEYS = {"answer", "answer_text", "correct", "bug_line", "bug_explanation", "fix", "fix_text", "buggy_text",
                "validOrders", "valid_orders", "correctOrder", "tags", "labels", "ids", "role", "index",
                "misconception", "target_misconception", "explanation", "hint", "step_hints", "consider",
                "question", "variant"}
SEMANTIC_LAB_IDS = {"preserve", "overwrite", "skip", "decoy", "curr.next", "same", "after", "next",
                    "line1", "line2", "line3", "start", "walk", "create", "link"}


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


def _build(key, seed=1):
    return tasks.build(key, intra=2, seed=seed, rng=random.Random(seed))


@pytest.fixture(scope="module")
def built():
    return {k: _build(k) for k in tasks.item_keys()}


# ── what the page may see ──────────────────────────────────────────────────────

def test_every_item_builds_and_its_public_half_names_no_answer(built):
    assert len(built) == len(tasks.LAB_ANSWERABLE) + 3 * len(TEMPLATES)
    for key, b in built.items():
        assert not set(_keys(b.public)) & PRIVATE_KEYS, (key, set(_keys(b.public)) & PRIVATE_KEYS)
        json.dumps(b.public)                                     # plain JSON
        if b.private["source"] == "lab":
            ids = {c["id"] for c in b.public["choices"]}
            assert not ids & SEMANTIC_LAB_IDS, (key, ids)     # the lab's own ids say what they are
        if b.private.get("qtype") == "find_bug":
            view = tasks.view(b.public, {})
            assert "fix_options" not in view and view["phase"] == "line"   # fixes look like the bug line


def test_lab_choices_keep_their_labels_behind_opaque_ids(built):
    for k in tasks.LAB_ANSWERABLE:
        b, t = built[f"lab:{k}"], TASKS[k]
        lab_choices = {c["id"]: c["label"] for c in t.choices()}
        shown = {c["id"]: c["label"] for c in b.public["choices"]}
        if "ids" in b.private:
            assert sorted(b.private["ids"].values()) == sorted(lab_choices)
            assert {b.private["ids"][i]: lbl for i, lbl in shown.items()} == lab_choices
        else:
            assert shown == lab_choices                          # node picks: the board's own node ids


# The page (TeachingBoard's LabExercise) draws four ways to answer a lab-shaped item;
# any other `pick` shows a board with nothing to click.
DRAWN = {"option", "node", "link", "order"}


def test_every_lab_shaped_item_names_a_way_to_answer_the_page_draws(built):
    from app.services.teaching import items as ta_items
    lab_shaped = {k: b for k, b in built.items() if b.private["source"] == "lab"}
    lab_shaped.update({k: _build(k) for k in ta_items.keys()})
    assert any(k.startswith("ta:") for k in lab_shaped)
    for key, b in lab_shaped.items():
        if b.private.get("phase") == "demo":
            continue
        assert b.public.get("pick") in DRAWN, (key, b.public.get("pick"))
        if b.public["pick"] == "option":
            assert b.public["choices"] and all(c.get("label") for c in b.public["choices"]), key


def test_two_instances_of_one_item_get_different_ids():
    a, b = _build("lab:fix", 1), _build("lab:fix", 2)
    assert a.private["ids"] != b.private["ids"] or a.public == b.public
    assert tasks.new_instance_id() != tasks.new_instance_id()
    assert tasks.new_instance_id().startswith("ti_")


# ── lab tasks: Task.score is the judge ─────────────────────────────────────────

def _inv(b):
    return {lab_id: oid for oid, lab_id in b.private["ids"].items()}


def test_every_single_choice_lab_task_grades_like_the_lab(built):
    for k in tasks.LAB_ANSWERABLE:
        t, b = TASKS[k], built[f"lab:{k}"]
        if t.interaction != "choice":
            continue
        for c in b.public["choices"]:
            lab_id = b.private["ids"][c["id"]] if "ids" in b.private else c["id"]
            g = grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=c["id"]))
            expected = t.score(lab_id)
            assert g.outcome == ("unsure" if expected is None else "correct" if expected else "wrong"), (k, lab_id)
            assert g.target == "pick" and g.choice_text == c["label"]


def test_the_tail_blank_tags_its_wrong_picks_by_execution(built):
    b = built["lab:tail"]
    inv = _inv(b)
    curr = grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=inv["curr"]))
    head = grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=inv["head"]))
    right = grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=inv["curr.next"]))
    assert (curr.outcome, curr.misconception_candidates) == ("wrong", ["move-pointer-not-link"])
    assert (head.outcome, head.misconception_candidates) == ("wrong", [])     # no catalogued belief writes head = newNode
    assert right.outcome == "correct" and right.solved == {"choice": inv["curr.next"], "text": "curr.next"}


def test_q1_is_a_prediction_with_not_sure(built):
    b = built["lab:Q1"]
    inv = _inv(b)
    assert grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=inv["unsure"])).outcome == "unsure"
    assert grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id=inv["null"])).outcome == "correct"


def test_find_and_fix_in_the_head_insertion(built):
    find, fix = built["lab:find"], built["lab:fix"]
    for lab_id, outcome in (("line1", "wrong"), ("line2", "correct"), ("line3", "wrong")):
        g = grading.grade(find.private, find.public, {}, ChoiceAnswer(kind="choice", option_id=_inv(find)[lab_id]))
        assert g.outcome == outcome
    for lab_id, outcome in (("overwrite", "wrong"), ("preserve", "correct"), ("skip", "wrong")):
        g = grading.grade(fix.private, fix.public, {}, ChoiceAnswer(kind="choice", option_id=_inv(fix)[lab_id]))
        assert g.outcome == outcome


def test_both_tail_insertion_orders_score_and_the_decoy_does_not(built):
    b = built["lab:order"]
    inv = _inv(b)
    by_index = {i: lab_id for lab_id, i in ORDER_IDS.items()}
    assert len(VALID_ORDERS) >= 2
    for order in VALID_ORDERS:
        g = grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=[inv[by_index[i]] for i in order]))
        assert g.outcome == "correct", order
    decoy = grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=[inv[x] for x in
                                                                                     ("start", "walk", "create", "decoy")]))
    assert decoy.outcome == "wrong" and decoy.misconception_candidates == ["move-pointer-not-link"]
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=[inv["start"], inv["walk"], inv["link"]]))
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=[inv["start"]] * 4))
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=["start", "walk", "create", "link"]))


def test_links_are_judged_by_the_lab(built):
    cases = {"pair": [("a", "b", "correct"), ("b", "a", "wrong")],
             "unlink": [("b", "null", "correct"), ("c", "null", "wrong"), ("a", "c", "wrong")],
             "unlink2": [("b", "null", "correct"), ("c", "null", "wrong")],
             "repair": [("c", "d", "correct"), ("d", "c", "wrong")]}
    for k, rows in cases.items():
        b = built[f"lab:{k}"]
        for source, target, outcome in rows:
            g = grading.grade(b.private, b.public, {}, LinkAnswer(kind="link", source=source, target=target))
            assert g.outcome == outcome, (k, source, target)
        with pytest.raises(grading.GradingError):
            grading.grade(b.private, b.public, {}, LinkAnswer(kind="link", source="null", target="a"))
        with pytest.raises(grading.GradingError):
            grading.grade(b.private, b.public, {}, ChoiceAnswer(kind="choice", option_id="a"))


def test_a_lab_answer_of_the_wrong_kind_or_an_unknown_option_is_refused(built):
    b = built["lab:tail"]
    for bad in (ChoiceAnswer(kind="choice", option_id="curr.next"),           # the lab's id, not this instance's
                ChoiceAnswer(kind="choice", option_id="o9"),
                LinkAnswer(kind="link", source="a", target="b"),
                BlankAnswer(kind="blank", slot_id="line3", option_id="o1")):
        with pytest.raises(grading.GradingError):
            grading.grade(b.private, b.public, {}, bad)
    with pytest.raises(grading.GradingError):                                  # already solved
        grading.grade(b.private, b.public, {"solved": {"pick": {}}}, ChoiceAnswer(kind="choice", option_id="o1"))


# ── game items, every operation ────────────────────────────────────────────────

@pytest.mark.parametrize("op", OPS)
def test_fill_blank_slots_go_in_order_and_exactly_one_option_is_right(op, built):
    b = built[f"op:{op}:fill_blank"]
    q, steps = b.private["question"], TEMPLATES[op]["pseudocode"]
    tags = misconception_model.item_tags(q)
    progress = {"solved": {}}
    order = b.private["order"]
    assert order == sorted(order, key=lambda s: b.private["slots"][s]["line"])
    for i, sid in enumerate(order):
        slot = b.private["slots"][sid]
        line = slot["line"]
        # the answer, written into the line shown, is the template's line
        assert symbolic(b.public["pseudocode"][line].replace("___", slot["answer_text"], 1), q["operationValue"]) \
            == steps[line]
        if i + 1 < len(order):                                     # a later blank is not open yet
            with pytest.raises(grading.GradingError):
                grading.grade(b.private, b.public, progress,
                              BlankAnswer(kind="blank", slot_id=order[i + 1], option_id=slot["answer"]))
        right = [oid for oid in slot["labels"]
                 if grading.grade(b.private, b.public, progress,
                                  BlankAnswer(kind="blank", slot_id=sid, option_id=oid)).outcome == "correct"]
        assert right == [slot["answer"]]
        for oid, label in slot["labels"].items():
            if oid == slot["answer"]:
                continue
            g = grading.grade(b.private, b.public, progress, BlankAnswer(kind="blank", slot_id=sid, option_id=oid))
            expected = tags["lines"].get(str(line), {}).get("options", {}).get(symbolic(label, q["operationValue"]), [])
            assert g.misconception_candidates == expected
        g = grading.grade(b.private, b.public, progress, BlankAnswer(kind="blank", slot_id=sid, option_id=slot["answer"]))
        progress["solved"][sid] = g.solved
    assert grading.open_target(b.private, progress) is None
    view = tasks.view(b.public, progress)
    assert view["active_slot"] is None and all(s["filled"] for s in view["slots"])


@pytest.mark.parametrize("op", OPS)
def test_find_bug_needs_the_line_before_the_fix(op, built):
    b = built[f"op:{op}:find_bug"]
    q, steps = b.private["question"], TEMPLATES[op]["pseudocode"]
    bug = b.private["bug_line"]
    assert symbolic(b.private["fix_text"], q["operationValue"]) == steps[bug]          # the fix restores the template
    assert b.public["pseudocode"][bug] == b.private["buggy_text"] != b.private["fix_text"]
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, FixAnswer(kind="fix", option_id=b.private["fix"]))
    for line in range(len(b.public["pseudocode"])):
        g = grading.grade(b.private, b.public, {}, LineAnswer(kind="line", line=line))
        assert g.outcome == ("correct" if line == bug else "wrong") and g.misconception_candidates == []
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, LineAnswer(kind="line", line=len(b.public["pseudocode"])))
    progress = {"solved": {"line": {"line": bug}}}
    view = tasks.view(b.public, progress)
    assert view["phase"] == "fix" and view["found_line"] == bug and view["fix_options"]
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, progress, LineAnswer(kind="line", line=bug))
    right = [oid for oid in b.private["labels"]
             if grading.grade(b.private, b.public, progress, FixAnswer(kind="fix", option_id=oid)).outcome == "correct"]
    assert right == [b.private["fix"]]


@pytest.mark.parametrize("op", OPS)
def test_ordering_accepts_every_valid_order_and_nothing_else(op, built):
    b = built[f"op:{op}:ordering"]
    q, steps = b.private["question"], TEMPLATES[op]["pseudocode"]
    blocks = b.private["blocks"]
    by_index = {v["index"]: bid for bid, v in blocks.items() if v["role"] == "step"}
    assert [symbolic(blocks[by_index[i]]["label"], q["operationValue"]) for i in range(len(steps))] == list(steps)
    valid = {tuple(o) for o in b.private["valid_orders"]}
    assert tuple(range(len(steps))) in valid
    for perm in itertools.islice(itertools.permutations(range(len(steps))), 720):
        g = grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=[by_index[i] for i in perm]))
        assert (g.outcome == "correct") == (perm in valid), perm
    for bid, v in blocks.items():
        if v["role"] == "distractor":
            picked = [by_index[i] for i in range(len(steps))]
            picked[-1] = bid
            assert grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=picked)).outcome == "wrong"
    with pytest.raises(grading.GradingError):
        grading.grade(b.private, b.public, {}, OrderAnswer(kind="order", blocks=[by_index[0]]))

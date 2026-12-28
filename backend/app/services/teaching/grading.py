"""Server-side grading of one submission on one instance (doc 03.3, TA1).

The client says only WHICH slot / option / line / node / blocks it picked; this
module maps those opaque ids back through the instance's private grading and
judges them. A judgement is never taken from the client and never made by a
model: lab tasks are judged by adaptive_lessons.Task.score, placement questions by
the answer key their instance keeps, game items by their
own answers (fill_blank, find_bug) or by the valid orders the item harness
computed by running every permutation (ordering). Misconception candidates come
from execution tags (misconception_model.item_tags / misconceptions.classify_*),
never from the client.

An answer that does not fit the board as it stands (a blank that is not open,
a fix before the line is found, an option the instance never offered, blocks of
the wrong length) raises GradingError: nothing is recorded for it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .. import misconceptions as mc
from ..adaptive_lessons import TASKS as LAB_TASKS
from ..item_quality import symbolic

OUTCOMES = ("correct", "wrong", "unsure")
ONE_ANSWER = ("lab", "ta", "pb", "ub", "ck")       # sources whose items have one answer, `pick`


class GradingError(ValueError):
    """The answer does not fit the instance as it stands (422, nothing recorded)."""


@dataclass
class Graded:
    target: str                    # line3 | line | fix | order | pick (a lab task's one answer)
    outcome: str                   # correct | wrong | unsure
    choice_ref: str                # what the client sent (opaque id, line number, block ids)
    choice_text: str               # what that choice says, server-side
    interaction: str               # option | node | link | order | fill_blank | find_bug | ordering
    misconception_candidates: list[str] = field(default_factory=list)
    solved: dict | None = None     # stored as progress["solved"][target] when correct
    detail: dict = field(default_factory=dict)


def open_target(private: dict, progress: dict | None) -> str | None:
    """The target the next submission must answer, or None when the instance is done."""
    solved = (progress or {}).get("solved") or {}
    if private["source"] in ONE_ANSWER:
        if private.get("phase") == "demo":
            return None
        return None if "pick" in solved else "pick"
    qtype = private["qtype"]
    if qtype == "fill_blank":
        return next((s for s in private["order"] if s not in solved), None)
    if qtype == "find_bug":
        return "line" if "line" not in solved else ("fix" if "fix" not in solved else None)
    return None if "order" in solved else "order"


def covered(private: dict, progress: dict | None, target: str | None) -> list[str]:
    """The targets a help on `target` covers: that step and the later steps of the
    item still open (they build on it; doc 4.3). Finding the bug line covers its fix."""
    if target is None:
        return list(private.get("targets") or [])
    if private["source"] in ONE_ANSWER or private["qtype"] == "ordering":
        return [target]
    if private["qtype"] == "find_bug":
        return ["line", "fix"] if target == "line" else [target]
    solved = (progress or {}).get("solved") or {}
    order = list(private["order"])
    start = order.index(target) if target in order else len(order)
    return [s for s in order[start:] if s not in solved]


def available(private: dict, target: str | None) -> list[str]:
    """The misconceptions this target gave the student a chance to show: the tags of
    the options it offered (execution, misconception_model.item_tags). Finding the
    bug line offers none: a wrong line says nothing about a belief."""
    tags = private.get("tags") or {}
    out: set[str] = set()
    if private["source"] in ONE_ANSWER:
        for mids in tags.values():
            out.update(mids)
        return sorted(out)
    qtype = private["qtype"]
    if qtype == "fill_blank" and target in (private.get("slots") or {}):
        line = private["slots"][target]["line"]
        for mids in ((tags.get("lines") or {}).get(str(line)) or {}).get("options", {}).values():
            out.update(mids)
    elif qtype == "find_bug" and target == "fix":
        for mids in ((tags.get("lines") or {}).get(str(private["bug_line"])) or {}).get("options", {}).values():
            out.update(mids)
    elif qtype == "ordering":
        for mids in (tags.get("distractors") or {}).values():
            out.update(mids)
        out.update(tags.get("orders") or [])
    return sorted(out)


def step_of(private: dict, target: str | None) -> int | None:
    """The template line a target is about (the blank's line, the bug's line)."""
    if private["source"] in ONE_ANSWER:
        return None
    if private["qtype"] == "fill_blank" and target in (private.get("slots") or {}):
        return private["slots"][target]["line"]
    if private["qtype"] == "find_bug":
        return private["bug_line"]
    return None


def grade(private: dict, public: dict, progress: dict | None, answer) -> Graded:
    target = open_target(private, progress)
    if target is None:
        raise GradingError("This exercise is already finished.")
    if private["source"] == "lab":
        return _grade_lab(private, public, answer)
    if private["source"] == "ta":
        return _grade_ta(private, public, answer)
    if private["source"] in ("pb", "ub"):
        return _grade_pb(private, public, answer)
    if private["source"] == "ck":
        return _grade_ck(private, public, answer)
    qtype = private["qtype"]
    if qtype == "fill_blank":
        return _grade_blank(private, target, answer)
    if qtype == "find_bug":
        return _grade_bug(private, public, target, answer)
    return _grade_order(private, answer)


# ── lab tasks ──────────────────────────────────────────────────────────────────

def _grade_lab(private: dict, public: dict, answer) -> Graded:
    task = LAB_TASKS[private["task"]]
    pick = public.get("pick")
    ids = private.get("ids") or {}
    labels = {c["id"]: c["label"] for c in public.get("choices") or []}
    kind = getattr(answer, "kind", None)
    if pick == "order":
        if kind != "order":
            raise GradingError("Arrange the lines in order.")
        if len(set(answer.blocks)) != len(answer.blocks) or not set(answer.blocks) <= set(ids):
            raise GradingError("Use the lines on the board, each at most once.")
        lab_choice = ",".join(ids[b] for b in answer.blocks)
        ref, text = ",".join(answer.blocks), "\n".join(labels[b] for b in answer.blocks)
    elif pick == "link":
        if kind != "link":
            raise GradingError("Change one arrow: pick a node and where its next arrow should lead.")
        lab_choice = f"{answer.source}>{answer.target}"
        ref = lab_choice
        text = f"{labels.get(answer.source, answer.source)}.next -> {labels.get(answer.target, answer.target)}"
    else:
        if kind != "choice":
            raise GradingError("Choose one of the answers.")
        if ids:
            if answer.option_id not in ids:
                raise GradingError("Choose one of the answers.")
            lab_choice = ids[answer.option_id]
        else:
            lab_choice = answer.option_id
        ref, text = answer.option_id, labels.get(answer.option_id, "")
    try:
        verdict = task.score(lab_choice)
    except ValueError as e:
        raise GradingError(str(e)) from None
    outcome = "unsure" if verdict is None else ("correct" if verdict else "wrong")
    cands: list[str] = []
    if outcome == "wrong":
        cands = list((private.get("tags") or {}).get(lab_choice) or [])
        if pick == "order" and task.operation:
            cands = _assembly_tags(task.operation, text.split("\n"), _lab_value(task))
    return Graded("pick", outcome, ref, text, pick or "option", cands,
                  solved={"choice": ref, "text": text} if outcome == "correct" else None,
                  detail={"lab_choice": lab_choice})


def _grade_ta(private: dict, public: dict, answer) -> Graded:
    """A Tutor Agent item (items.ITEMS): one choice among its own options."""
    from . import items as ta_items
    if getattr(answer, "kind", None) != "choice":
        raise GradingError("Choose one of the answers.")
    ids = private.get("ids") or {}
    if answer.option_id not in ids:
        raise GradingError("Choose one of the answers.")
    own = ids[answer.option_id]
    labels = {c["id"]: c["label"] for c in public.get("choices") or []}
    right = ta_items.score(private["task"], own)
    outcome = "correct" if right else "wrong"
    cands = [] if right else list((private.get("tags") or {}).get(own) or [])
    text = labels.get(answer.option_id, "")
    return Graded("pick", outcome, answer.option_id, text, "option", cands,
                  solved={"choice": answer.option_id, "text": text} if right else None, detail={"lab_choice": own})


def _grade_pb(private: dict, public: dict, answer) -> Graded:
    """A placement question (placement_bank.py) or a Unit 1 practice question (unit_bank.py):
    one choice, judged by the answer key the instance keeps. "Not sure" is an answer of its own. What a wrong choice does is the
    bank's own word, not reviewed: a detail of the record, never a misconception."""
    if getattr(answer, "kind", None) != "choice":
        raise GradingError("Choose one of the answers.")
    labels = {c["id"]: c["label"] for c in public.get("choices") or []}
    if answer.option_id not in labels:
        raise GradingError("Choose one of the answers.")
    own = (private.get("ids") or {}).get(answer.option_id, answer.option_id)
    right = own == private["answer"]
    outcome = "unsure" if own == "unsure" else ("correct" if right else "wrong")
    detail = {"lab_choice": own}
    if outcome == "wrong":
        detail.update(error=(private.get("errors") or {}).get(own), error_review="unreviewed")
    text = labels[answer.option_id]
    return Graded("pick", outcome, answer.option_id, text, public.get("pick") or "option", [],
                  solved={"choice": answer.option_id, "text": text} if right else None, detail=detail)


def _grade_ck(private: dict, public: dict, answer) -> Graded:
    """A question of the check bank (check_bank.py): one choice, or the lines of a program in an
    order, judged by the answer key the instance keeps."""
    labels = {c["id"]: c["label"] for c in public.get("choices") or []}
    ids, kind = private["ids"], getattr(answer, "kind", None)
    if public.get("pick") == "order":
        if kind != "order":
            raise GradingError("Arrange the lines in order.")
        blocks = list(answer.blocks)
        if len(set(blocks)) != len(blocks) or not set(blocks) <= set(ids):
            raise GradingError("Use the lines on the board, each at most once.")
        if len(blocks) != public["slots"]:
            raise GradingError(f"This program has {public['slots']} lines.")
        own = [ids[b] for b in blocks]
        right, ref, text = own in private["orders"], ",".join(blocks), "\n".join(labels[b] for b in blocks)
        detail = {"lab_choice": ",".join(own)}
    else:
        if kind != "choice" or answer.option_id not in ids:
            raise GradingError("Choose one of the answers.")
        own = ids[answer.option_id]
        right, ref, text, detail = own == private["answer"], answer.option_id, labels[answer.option_id], {"lab_choice": own}
    return Graded("pick", "correct" if right else "wrong", ref, text, public.get("pick") or "option", [],
                  solved={"choice": ref, "text": text} if right else None, detail=detail)


def _lab_value(task) -> int | None:
    """The payload value of a lab task built from a template (the order task's
    lines append 69), so its lines can be read in the symbolic form."""
    for _, label in task.options:
        m = re.search(r"createNode\((\d+)\)", label)
        if m:
            return int(m.group(1))
    return None


# ── game items ─────────────────────────────────────────────────────────────────

def _sym(private: dict, code: str) -> str:
    return symbolic(str(code), private["question"].get("operationValue"))


def _grade_blank(private: dict, target: str, answer) -> Graded:
    if getattr(answer, "kind", None) != "blank":
        raise GradingError("Fill the open blank.")
    if answer.slot_id != target:
        raise GradingError("Fill the blanks in order: that blank is not open.")
    slot = private["slots"][target]
    if answer.option_id not in slot["labels"]:
        raise GradingError("Choose one of the options for this blank.")
    text = slot["labels"][answer.option_id]
    correct = answer.option_id == slot["answer"]
    cands = []
    if not correct:
        line = (private["tags"].get("lines") or {}).get(str(slot["line"])) or {}
        cands = list((line.get("options") or {}).get(_sym(private, text)) or [])
    return Graded(target, "correct" if correct else "wrong", answer.option_id, text, "fill_blank", cands,
                  solved={"option_id": answer.option_id, "text": text} if correct else None,
                  detail={"line": slot["line"]})


def _grade_bug(private: dict, public: dict, target: str, answer) -> Graded:
    kind = getattr(answer, "kind", None)
    if target == "line":
        if kind != "line":
            raise GradingError("First find the line with the bug.")
        if not 0 <= answer.line < len(public["pseudocode"]):
            raise GradingError("Choose a line of the program.")
        correct = answer.line == private["bug_line"]
        return Graded("line", "correct" if correct else "wrong", str(answer.line),
                      public["pseudocode"][answer.line], "find_bug", [],
                      solved={"line": answer.line} if correct else None, detail={"line": answer.line})
    if kind != "fix":
        raise GradingError("Now choose the fix for the line you found.")
    if answer.option_id not in private["labels"]:
        raise GradingError("Choose one of the fixes.")
    text = private["labels"][answer.option_id]
    correct = answer.option_id == private["fix"]
    cands = []
    if not correct:
        line = (private["tags"].get("lines") or {}).get(str(private["bug_line"])) or {}
        cands = list((line.get("options") or {}).get(_sym(private, text)) or [])
    return Graded("fix", "correct" if correct else "wrong", answer.option_id, text, "find_bug", cands,
                  solved={"option_id": answer.option_id, "text": text} if correct else None,
                  detail={"line": private["bug_line"]})


def _grade_order(private: dict, answer) -> Graded:
    if getattr(answer, "kind", None) != "order":
        raise GradingError("Arrange the blocks in order.")
    blocks = private["blocks"]
    picked = list(answer.blocks)
    if len(picked) != private["steps"] or len(set(picked)) != len(picked) or not set(picked) <= set(blocks):
        raise GradingError(f"Place {private['steps']} different blocks.")
    lines = [blocks[b]["label"] for b in picked]
    roles = [blocks[b]["role"] for b in picked]
    order = [blocks[b]["index"] for b in picked]
    correct = "distractor" not in roles and order in private["valid_orders"]
    cands = [] if correct else _assembly_tags(private["operation"], lines, private["question"].get("operationValue"))
    return Graded("order", "correct" if correct else "wrong", ",".join(picked), "\n".join(lines), "ordering",
                  cands, solved={"blocks": picked} if correct else None,
                  detail={"distractors_used": roles.count("distractor"),
                          "steps": order if "distractor" not in roles else None})


def _assembly_tags(operation: str, lines: list[str], value) -> list[str]:
    """What a whole wrong arrangement behaves like (execution; a teacher label wins)."""
    try:
        return sorted(mc.classify_assembly(operation, [symbolic(s, value) for s in lines]))
    except Exception:   # noqa: BLE001 — a diagnosis must never fail a grading
        return []

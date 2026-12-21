"""
What the student's answer does, run as code on their own board: for the tutor.

2026-12-20: the tutor now explains a wrong pick as soon as the chat opens, and
it worked out what the code does by itself, sometimes wrongly (removeAtPosition:
"99 gets freed"; the program frees 4, or crashes first; reverseList: "92 and 87
are cut off"; 62 points at itself). A tutor that explains a mistake wrongly
does more harm than one that says nothing, so the tutor is told what really
happens: pseudo_exec runs the answer, step by step, never a model.

Every student's tutor gets this, in both study arms: it is what is on their
board, not a diagnosis. (The treatment arm's [MISCONCEPTION EVIDENCE] still
adds the belief behind the pick and how often it came back.)

A fill-in run stops before the next blank they have not answered (the client
fills it with the reference's answer; that is never theirs). Never run the board's buggy code while they are still looking
for the line: a trace would show where it goes wrong, which is the exercise.
"""
from __future__ import annotations

import logging

from . import item_quality as iq
from . import pseudo_exec as px
from .static_questions import TEMPLATES

log = logging.getLogger(__name__)

# The student never sees this run (no board shows it): first wording, "The game
# ran their answer", had the tutor say "that's why the game stopped on step 2" /
# "you can see it on your board" in 7/24 replies after a wrong answer (2026-12-20).
HEADER = ("[WHAT THEIR ANSWER DOES] A hypothetical execution on the starting list. The student has not "
          "seen this run. Use one relevant change to guide them. Pointer labels and links are separate: "
          "a node outside the head chain may still be held by newNode or temp. Only '(freed)' marks "
          "released memory.")

_RETURNS_LIST = ("mergeSortedLists", "sortList")


def _chain(values: list, end: str = "NULL") -> str:
    return " → ".join([*map(str, values), end])


def _goal(operation: str, want) -> str:
    if operation == "detectCycle":
        return f"return {str(want).lower()}"
    return _chain(want)


def describe(operation: str, lines: list[str], board: dict, step: int | None = None,
             ordering: bool = False, *, stop_before: int | None = None) -> str | None:
    """The tutor's account of one answer. `step` = the 0-based line that is the
    student's own pick (marked), `ordering` = lines are the steps in the order
    they placed them. `stop_before` = the first later line whose blank the
    student has not answered yet: the run stops there. The lines up to it are
    theirs or the board's, so a crash they cause (insertAtTail `curr = NULL;`
    fails in the loop, step 2) is still shown; anything after it would be the
    reference's answers, never theirs. None when it can't be run (unknown
    operation, a board the executor can't read): the tutor goes without it."""
    if operation not in TEMPLATES or not lines:
        return None
    if stop_before is not None:
        if step is None or not step < stop_before <= len(lines):
            return None
        lines = lines[:stop_before]
    try:
        inst = px.Instance.from_json(board)
        r = px.run(operation, lines, inst, trace=True)
        want = px.expected(operation, inst)
    except Exception:   # noqa: BLE001 — a teaching aid, never worth failing a tutor turn
        log.warning("answer_run: could not run %s", operation, exc_info=True)
        return None

    out = [HEADER]
    if ordering:
        out.append("Steps are numbered in the order they placed them.")
    elif stop_before is not None:
        out.append(f"Run only up to step {stop_before}: step {stop_before + 1} still has a blank they have "
                   "not answered, so nothing after it ran. Do not guess a final result.")
    if r.outcome == "compile_error":
        out.append(f"It does not run at all: {r.error}.")
        return "\n".join(out)

    for snap in r.trace or []:
        i = snap["line"]
        mark = "  ← their answer" if i == step else ""
        pointers = ", ".join(f"{k} → {v}" for k, v in snap["pointers"]) or "none"
        out.append(f"step {i + 1}: {lines[i]}{mark}\n"
                   f"   after it: {pointers}; links: {'; '.join(snap['nodes']) or 'no nodes left'}")

    if r.outcome == "runtime_error":
        if r.line is not None and 0 <= r.line < len(lines):
            mark = "  ← their answer" if r.line == step else ""
            inside = f" (inside the recursive call of {operation} it makes)" if r.nested else ""
            out.append(f"step {r.line + 1}: {lines[r.line]}{mark}\n"
                       f"   it fails here{inside}: {r.error}. The steps after it never run.")
        else:
            out.append(f"It fails: {r.error}.")
        out.append(f"The goal was: {_goal(operation, want)}.")
        return "\n".join(out)

    if stop_before is not None:
        return "\n".join(out)
    out.append(_result(operation, r, want))
    if px.judge(operation, lines, inst).correct:
        # right on their board by luck (sortList's base case after the split
        # only matters on an empty list): the game still calls it wrong, so say where
        out.append(_where_it_fails(operation, lines))
    return "\n".join(out)


def _board_text(operation: str, inst: px.Instance) -> str:
    if operation == "mergeSortedLists":
        return f"l1 → {_chain(list(inst.values))}, l2 → {_chain(list(inst.l2 or ()))}"
    if inst.cycle_to is not None and inst.values:
        text = f"head → {' → '.join(map(str, inst.values))} → back to {inst.values[inst.cycle_to]}"
    else:
        text = f"head → {_chain(list(inst.values))}" + (" (an empty list)" if not inst.values else "")
    extra = [f"index = {inst.index}"] if inst.index is not None else []
    return text + (f" with {', '.join(extra)}" if extra else "")


def _where_it_fails(operation: str, lines: list[str]) -> str:
    """The smallest of the game's test lists on which the answer goes wrong."""
    for inst in sorted(iq.boards(operation), key=lambda b: len(b.values) + len(b.l2 or ())):
        v = px.judge(operation, lines, inst)
        if not v.correct:
            return (f"But it is not right in general: on {_board_text(operation, inst)} "
                    f"it goes wrong ({v.reason}). That is why the game does not accept it.")
    return "It also gives the right result on every list the game tests."


def _result(operation: str, r: px.RunResult, want) -> str:
    if operation == "detectCycle":
        verdict = "the right answer for this board" if r.returned is want else "the wrong answer for this board"
        return f"Result: it returns {str(r.returned).lower()}, {verdict} (the goal is {_goal(operation, want)})."
    name = "the list it returns" if operation in _RETURNS_LIST else "the list from head"
    if r.values is None:
        return f"Result: {name} is not a list at all. The goal is {_goal(operation, want)}."
    freed = set(r.freed_in_list)
    shown = [f"{v} (freed)" if v in freed else v for v in r.values]
    if r.cyclic:
        got = f"{_chain(shown, px.loop_end(r.values[-1], r.loops_to))}, a loop"
    else:
        got = _chain(shown)
    parts = [f"Result: {name} is {got}."]
    if r.cyclic:
        # the program itself stopped; only a walk along the list it left never ends
        parts.append("The program itself finished. The list it left has a loop, so walking it "
                     "along next would never reach NULL.")
    same = not r.cyclic and r.values == list(want)
    if same and r.dangling:
        parts.append("Those are the goal's values, but a node in it has been freed: "
                     "the list still points into memory that is gone.")
    else:
        parts.append("That is the goal." if same else f"The goal is {_goal(operation, want)}.")
        if r.dangling:
            parts.append("A freed node is still linked into the list.")
    if r.leaked:
        many = len(r.leaked) > 1
        where = "the list it returns" if operation in _RETURNS_LIST else "head"
        parts.append(f"Node{'s' if many else ''} {', '.join(map(str, r.leaked))} can no longer be reached "
                     f"from {where} but {'were' if many else 'was'} never freed (a memory leak). "
                     f"A local variable such as temp may still point at {'them' if many else 'it'} "
                     "until the function returns.")
    if r.unbalanced:
        parts.append("It sorts, but splits off one node at a time instead of halving the list.")
    if same and not (r.dangling or r.leaked or r.unbalanced):
        parts.append("On this board their answer gives the right result.")
    return " ".join(parts)

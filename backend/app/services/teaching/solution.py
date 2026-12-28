"""The whole solution of the exercise on screen, for a student in Group B who tried it several
times in normal practice and asks to see it done.

It is not a hint. A hint, and the final hint too, is about one step; this is every line, on the
student's own list, with what each one is for, what it changed when it ran, and why their last
try did not get there. No model writes any of it:

  the program      the exercise's own right one (the filled blanks, the fixed line, the working
                   order that is closest to what they built), run once more here. A program that
                   does not end on the goal is never shown (`build` gives None)
  each line        what it has to bring about (concepts.JOBS) and what the run changed (tutoring)
  their last try   what it did on the same list (tutoring.effect)

When it is opened, orchestrator._solution writes it down as help on every open step: what is solved
after it was not solved alone, and the skill and kind of question stay to be shown another day.
It is offered in practice only: a review and a check are there to see what the student can do.
"""
from __future__ import annotations

import logging

from .. import pseudo_exec as px
from . import baseline, concepts, tutoring

log = logging.getLogger(__name__)

VERSION = "so1"
PURPOSES = ("practice",)
TITLE = "The whole solution"
LINE = ("Here is the whole solution, worked through on your list. Take it one line at a time and look at what changes. Then close it "
        "and finish the exercise yourself. It counts as help, so a question like this one can come back later, for you to do on your own.")

# finished after it was open: no praise for a solo success, and nothing to be sorry about
DONE = ("Done, with the whole solution", "The code works now. You had the whole solution to look at, so a question like this one can come back "
                                         "later, for you to do on your own.")

# said once, when it can be opened
NOTE = "If you would rather see it done, the card under the code can now show the whole solution, worked through on your list."
NOTE_BOTH = ("If you would rather see it done, the card under the code can now show the answer for this step, or the whole solution, "
             "worked through on your list.")


def program(priv: dict, prog: dict | None) -> tuple[list[str], list[int], int | None]:
    """(the right lines in order, each one's place in the exercise's code, the line that was wrong)."""
    q, qtype = priv["question"], priv["qtype"]
    code = list(q.get("pseudocode") or [])
    if qtype == "fill_blank":
        for s in priv["slots"].values():
            code[s["line"]] = code[s["line"]].replace("___", s["answer_text"], 1)
        return code, list(range(len(code))), None
    if qtype == "find_bug":
        code[priv["bug_line"]] = priv["fix_text"]
        return code, list(range(len(code))), priv["bug_line"]
    last = next((p for p in reversed((prog or {}).get("picks") or []) if p.get("target") == "order"), None)
    best, _ = baseline.closest(q, priv.get("valid_orders") or [], (last.get("choice") or "").split("\n") if last else [])
    return best, [code.index(ln) for ln in best], None


def _ends_right(op: str, lines: list[str], inst: px.Instance) -> str | None:
    """Where the program ends on this list, in words, when that is the goal."""
    if not px.judge(op, lines, inst).correct:
        return None
    return tutoring._goal(op, inst)


def build(priv: dict, prog: dict | None) -> dict | None:
    """The worked solution, or None when it cannot be shown to be right."""
    try:
        op, qtype, q = priv["operation"], priv["qtype"], priv["question"]
        inst = baseline.board(q)
        lines, places, bug = program(priv, prog)
        end = _ends_right(op, lines, inst) if lines else None
        if end is None:
            return None
        asked = ({s["line"] for s in priv["slots"].values()} if qtype == "fill_blank" else {bug} if qtype == "find_bug" else set())
        steps = []
        for i, line in enumerate(lines):
            j = concepts.job(op, places[i])
            did, _, _ = tutoring._moment(op, lines, i, inst)
            steps.append({"n": i + 1, "code": line, "asked": places[i] in asked,
                          "why": f"{j[0][0].upper()}{j[0][1:]}." if j else None,
                          "does": f"{did[0].upper()}{did[1:]}." if did else "On your list the program ends before it gets here."})
        pick = next((p for p in reversed((prog or {}).get("picks") or []) if p.get("outcome") == "wrong"), None)
        tried = tutoring.effect(priv, prog or {}, pick) if pick else None
        at = places[steps.index(next((s for s in steps if s["asked"]), steps[0]))]
        idea = (concepts.job(op, at) or ("", concepts.of_operation(op)))[1][0] if qtype != "ordering" else "order"
        extra = [b for b in (priv.get("distractors") or q.get("distractors") or []) if b not in lines] if qtype == "ordering" else []
        return {"version": VERSION, "title": TITLE, "type": qtype,
                "start": _list(op, inst), "end": end, "steps": steps,
                "yours": ({"choice": pick.get("choice"), "line": pick["line"] + 1 if pick.get("line") is not None else None,
                           "text": " ".join(x for x in (tried["did"], tried["why"]) if x)} if tried and (tried["did"] or tried["why"]) else None),
                "bug": {"line": bug + 1, "was": q["pseudocode"][bug], "why": q.get("bug_explanation")} if bug is not None else None,
                "extra": extra, "other_orders": qtype == "ordering" and len(priv.get("valid_orders") or []) > 1,
                "idea": {"name": concepts.TOPICS[idea].name, "text": concepts.TOPICS[idea].words}}
    except Exception:   # noqa: BLE001 - no solution on offer is better than one that is wrong or a page that fails
        log.warning("solution: could not work out %s", priv.get("operation"), exc_info=True)
        return None


def _list(op: str, inst: px.Instance) -> str:
    def chain(values) -> str:
        return f"{' → '.join(map(str, values))} → NULL" if values else "an empty list"
    if op == "mergeSortedLists":
        return f"{chain(inst.values)} and {chain(inst.l2 or ())}"
    if inst.cycle_to is not None:
        return f"{' → '.join(map(str, inst.values))} → back to {inst.values[inst.cycle_to]}"
    return chain(inst.values)


def due(priv: dict, prog: dict, talk: dict, purpose: str | None, video: bool = False) -> bool:
    """May it be opened now? In practice, once the step on screen was tried often enough
    (tutoring.solution_due), and only when there is one that holds."""
    return purpose in PURPOSES and tutoring.solution_due(priv, prog, talk, video) and build(priv, prog) is not None


def ref(priv: dict) -> str:
    return f"solution:{priv['operation']}:{priv['qtype']}"

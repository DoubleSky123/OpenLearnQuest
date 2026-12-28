"""Where an answer loses a part of the list (TA6.6 Phase F, section 6.2): the one line after which
nodes still in memory can no longer be reached from any name, found by running the answer.

    lost(operation, lines, inst) -> Loss | None        pure; None when nothing is lost, the code
                                                       cannot be run, or a recursion hides the names
    of_pick(priv, prog, pick)                          the same for an answer on a lesson question
    explained(loss)                                    what happened, in Mira's words
    contrast(loss)                                     what a walk reached before and after that line

Used only while TUTOR_AGENT_PATH=on: Group A says `explained` on a second wrong answer and
`contrast` when an earlier question showed the same mistake; Group B's planner gets the same facts
(`facts`) beside the run. What is told is what their own answer does. A fill-in runs only as far as
the blanks they have reached, and nothing is run while the line with the bug is looked for.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .. import pseudo_exec as px
from . import baseline, next_rules

HIDDEN = frozenset({"sortList"})        # the recursion's inner calls hold names this cannot see
_MOVE = re.compile(r"^\s*(\w+)\s*=(?!=)")
_LINK = re.compile(r"^\s*(\w+)\.next\s*=(?!=)")
_FREE = re.compile(r"^\s*free\((\w+)\)")


@dataclass(frozen=True)
class Loss:
    line: int                       # 0-based, in the program that ran
    code: str
    name: str                       # the walk starts here
    before: tuple[int, ...]
    after: tuple[int, ...]
    lost: tuple[int, ...]           # in memory still, and out of reach
    how: str                        # move | link | free
    of: str | int | None            # the name that moved / the node whose arrow changed / the node deleted
    now: int | None                 # where that leads now, None = NULL
    loop: tuple[int, bool] | None = None        # (the node that points to itself after it, on the very next line?)


def start(operation: str, inst: px.Instance) -> dict:
    heap: dict = {}
    names = ({"l1": px._build_list(heap, inst.values), "l2": px._build_list(heap, inst.l2 or ())}
             if operation == "mergeSortedLists" else {"head": px._build_list(heap, inst.values, inst.cycle_to)})
    return {"line": None, "pointers": {k: v.id if v else None for k, v in names.items()},
            "nodes": [{"id": i, "value": n.value, "next": n.next.id if n.next else None, "freed": n.freed}
                      for i, n in heap.items()]}


def _walk(frame: dict, start: int | None) -> list[int]:
    """The nodes a walk from there reaches, in order. A deleted node's arrow leads nowhere."""
    nodes = {n["id"]: n for n in frame["nodes"]}
    out: list[int] = []
    at = start
    while at is not None and at in nodes and at not in out and not nodes[at]["freed"]:
        out.append(at)
        at = nodes[at]["next"]
    return out


def _reached(frame: dict) -> set[int]:
    return {nid for start in frame["pointers"].values() for nid in _walk(frame, start)}


def lost(operation: str, lines: list[str], inst: px.Instance) -> Loss | None:
    if operation in HIDDEN or not lines:
        return None
    frames: list[dict] = []
    if px.run(operation, lines, inst, frames=frames).outcome == "compile_error":
        return None
    ours = {n["id"] for n in start(operation, inst)["nodes"]}
    was = start(operation, inst)
    for k, now in enumerate(frames):
        value = {n["id"]: n["value"] for n in now["nodes"]}
        free = {n["id"] for n in now["nodes"] if n["freed"]}
        gone = (_reached(was) & ours) - _reached(now) - free
        line = now["line"]
        if gone and line is not None and 0 <= line < len(lines):
            name = next((p for p in ("head", "l1", "l2", *was["pointers"]) if gone & set(_walk(was, was["pointers"].get(p)))), None)
            how, of, to = _what(lines[line], was, now)
            if name is None or how is None:
                return None
            loop = None
            if how == "move" and to is not None:
                self_ = [(later, n["id"]) for later in frames[k + 1:] for n in later["nodes"] if n["next"] == n["id"] == to]
                loop = (value[to], self_[0][0]["line"] == line + 1) if self_ else None
            return Loss(line, lines[line].strip(), name, tuple(value[i] for i in _walk(was, was["pointers"][name])),
                        tuple(value[i] for i in _walk(now, now["pointers"].get(name))),
                        tuple(value[i] for i in _walk(was, was["pointers"][name]) if i in gone), how,
                        of if how == "move" else value[of], value.get(to), loop)
        was = now
    return None


def _what(code: str, was: dict, now: dict) -> tuple[str | None, str | int | None, int | None]:
    """What the line did: (move, the name, its node now) | (link, the node, its arrow now) | (free, the node, None)."""
    if (m := _LINK.match(code)) and (nid := now["pointers"].get(m.group(1))) is not None:
        return "link", nid, next(n["next"] for n in now["nodes"] if n["id"] == nid)
    if (m := _FREE.match(code)) and (nid := was["pointers"].get(m.group(1))) is not None:
        return "free", nid, None
    if (m := _MOVE.match(code)) and m.group(1) in now["pointers"]:
        return "move", m.group(1), now["pointers"][m.group(1)]
    return None, None, None


def of_pick(priv: dict, prog: dict, pick: dict | None) -> Loss | None:
    """For an answer that was wrong. A fill-in or a fix: only when the line they chose is the one
    that loses it, and nothing of a blank they have not answered."""
    if not pick or (priv["qtype"] == "find_bug" and pick.get("target") == "line"):
        return None
    lines = baseline.program(priv, pick["target"], pick.get("choice") or "")
    if not lines:
        return None
    own = None
    if priv["qtype"] == "fill_blank":
        own = priv["slots"][pick["target"]]["line"]
        solved = (prog or {}).get("solved") or {}
        later = [s["line"] for sid, s in priv["slots"].items() if sid != pick["target"] and sid not in solved and s["line"] > own]
        lines = lines[:min(later)] if later else lines
    elif priv["qtype"] == "find_bug":
        own = priv["bug_line"]
    try:
        got = lost(priv["operation"], lines, baseline.board(priv["question"]))
    except Exception:   # noqa: BLE001 - a teaching aid, never worth failing an answer
        return None
    return got if got is not None and (own is None or got.line == own) else None


def named(values) -> str:
    return baseline._listed(values) if values else next_rules.words()["repeat"]["nothing"]


def explained(loss: Loss) -> str:
    """What the line did, what the next one made of it, and what is needed instead."""
    w = next_rules.words()["lost"]
    first = w[f"{loss.how}{'' if loss.now is not None or loss.how == 'free' else '_null'}"].format(name=loss.of, node=loss.of, now=loss.now)
    loop = w["loop" if loss.loop[1] else "loop_later"].format(now=loss.loop[0]) if loss.loop else None
    end = (w["end_one"] if len(loss.lost) == 1 else w["end"] if loss.lost[0] == loss.before[0] else w["end_rest"]).format(node=loss.lost[0])
    return " ".join(x for x in (first, loop, end) if x)


def contrast(loss: Loss) -> str:
    return next_rules.words()["repeat"]["before_after"].format(line=baseline.code(loss.code), name=loss.name,
                                                               before=named(loss.before), after=named(loss.after), node=loss.lost[0])


def facts(loss: Loss) -> dict:
    """For Group B's planner: the same, as facts."""
    return {"after_this_line": loss.code, "walk_from": loss.name, "reached_before": list(loss.before),
            "reached_after": list(loss.after), "still_in_memory_but_out_of_reach": list(loss.lost)}

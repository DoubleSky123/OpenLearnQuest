"""What all of a learner's answers on one skill add up to (TA6.6 Phases E to G).

Pure. The projection adds every answer once (`add`) and keeps the result with the profile, so what
Mira suggests next rests on the whole record and never on a list that was cut off. Its size is
bounded by the bank and the catalog, not by how long somebody practises: a question is new only
once, so there are never more answers of one's own than questions, and everything else is a
number.

    add(skills, entry, on_screen)     one answer more, onto {skill: tally}
    of(entries)                       the same from a whole list (tests; a plan read back later)

    last      the last answer's number in the record
    right     one's own right answers on new questions, the last one of each kind (family)
    alone     in which questions they were, per operation
    helped    answers with help; `wrong`: questions with a wrong answer; `row`: questions right
              without help since the last answer that was not, one met before included
    came      how it came right since the last wrong answer, each way once (`WAYS`); empty when the last
              answer was wrong. `ever`: did any answer come right at all, in whatever way
    recent    the last few answers' numbers, for who reads back what a choice rests on
    open      what is still open (follow_ups.note)
    ended     the last time something open was over: at which answer, and by whom (`answers`: closed by
              answers of one's own; `rubric`: `settle`)

Repeating a question that was seen changes `row`, `recent` and `came`, and nothing else that anything
is decided from (`came` and `ever` are only put into words: standing.py). Practice, an answer with help, one's own and another place stay apart: each has its
own entry here, and none is ever turned into another.

The projection keeps two of them (`record`): everything, and the plan the last answer was in. The
second is all the memory ablation may go by (next_record.read, `only_run`); no rubric speaks in it.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable

from . import follow_ups

RIGHT = "independent_correct"
SPEAKS = follow_ups.WRONG | follow_ups.HELPED | {RIGHT, "corrected", "after_example"}      # no prediction, no skipped one
RECENT = 5
# how an answer came right: on one's own, with help, not on the first try, on a question seen before, or
# within a day of an explanation or of help on the same thing in another question
WAYS = ("own", "help", "retry", "again", "told")


def empty() -> dict:
    return {"last": 0, "answers": 0, "right": [], "alone": {}, "helped": 0, "wrong": follow_ups.counted(),
            "row": follow_ups.counted(), "came": [], "ever": False, "recent": [], "open": None, "ended": None}


def way(e: dict) -> str | None:
    """How this answer came right (`WAYS`), or None: it was wrong."""
    if e["cls"] == "corrected":
        return "again" if e["why"] == follow_ups.SEEN_AGAIN else "retry"
    return {RIGHT: "own", "assisted": "help", "after_example": "told"}.get(e["cls"])


def on_own(e: dict) -> bool:
    """Right without help, on a new question or on one that was met before."""
    return e["cls"] == RIGHT or (e["cls"] == "corrected" and e["why"] == follow_ups.SEEN_AGAIN)


def add(skills: dict, kc: str, e: dict, on_screen: Collection | None = None) -> None:
    t = skills.setdefault(kc, empty())
    t["last"] = e["seq"]
    was = t["open"] is not None
    t["open"] = follow_ups.note(kc, t["open"], e, on_screen)
    if was and t["open"] is None:
        t["ended"] = {"seq": e["seq"], "by": "answers"}
    if e["cls"] not in SPEAKS:
        return
    t["answers"] += 1
    t["recent"] = [*t["recent"], e["seq"]][-RECENT:]
    if e["cls"] == RIGHT:
        kind = follow_ups.base(e["family"])
        t["right"] = [r for r in t["right"] if r["kind"] != kind] + [
            {"kind": kind, "op": e["op"], "instance": e["instance"], "seq": e["seq"]}]
        if e["instance"] not in t["alone"].setdefault(e["op"] or "", []):
            t["alone"][e["op"] or ""].append(e["instance"])
    t["helped"] += e["cls"] in follow_ups.HELPED
    if e["cls"] in follow_ups.WRONG:
        follow_ups.count(t["wrong"], e["instance"], on_screen)
    how = way(e)
    t["came"] = [] if how is None else t["came"] if how in t["came"] else [*t["came"], how]
    t["ever"] = t["ever"] or how is not None
    if on_own(e):
        follow_ups.count(t["row"], e["instance"], on_screen)
    else:
        t["row"] = follow_ups.counted()


def settle(t: dict, seq: int) -> None:
    """The rubric verifies the skill by what was right since (assessment.settles): what was open is over, by its
    word. Help or a mistake after that opens something new, which owes nothing to what was before."""
    t["open"], t["ended"] = None, {"seq": seq, "by": "rubric"}


def of(entries: Iterable[tuple[str, dict]]) -> dict:
    """{skill: tally} of a list of (skill, answer), the oldest first."""
    out: dict = {}
    for kc, e in entries:
        add(out, kc, e)
    return out


# ── everything, and the plan the last answer was in ────────────────────────────

def record() -> dict:
    """What is kept of a list of answers: the tallies, and when each operation was last worked on."""
    return {"skills": {}, "worked": {}}


def note(rec: dict, kc: str, e: dict, on_screen: Collection | None = None) -> None:
    add(rec["skills"], kc, e, on_screen)
    if e["op"] and e["at"] and str(e["item"]).startswith("op:"):
        rec["worked"][e["op"]] = e["at"]


__all__ = ["RIGHT", "SPEAKS", "WAYS", "add", "empty", "note", "of", "on_own", "record", "settle", "way"]

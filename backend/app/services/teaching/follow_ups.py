"""What is still open after a mistake or an answer with help (TA6.6 Phase F).

Pure. The answers on one skill go in one after the other (`note`); what is open comes out
(`read`). What is kept in between is small and holds everything a later answer can still change:
how many questions were missed since it opened, the mistakes they showed, the answers of one's
own since. So one stays open across lessons, days and policies until answers close it, however
many answers come in between, and no answer has to be kept for it. The projection keeps it per
skill (tally.py). A question withdrawn later leaves no trace: the projection then reads the facts
again from the first one, without that question's answers.

    note(kc, state, entry) -> state        one answer more; None = nothing is open
    read(kc, state) -> FollowUp | None
    outstanding(log) -> {skill: FollowUp}  the same from whole lists of answers

An answer opens one when it was not right on one's own on a new question: wrong at first, right
only after another try, or right with help. The same question again never closes it (nor does
another number in it), and neither does an answer just after an example of its kind or after
reading the profile, nor another step of the very question that went wrong or needed help. What closes it is a new question of another kind (family) about the same
skill, right on the first try without help:

  fresh      one such answer. Enough when nothing went wrong (help was used and the answer
             was right)
  transfer   after a miss, as the rubric asks after a failure: `after_failure_successes`
             answers in different families and in different questions, one of them in another
             operation than the miss

Or the rubric's own word: when what was right since the last trouble has brought it to verify the skill,
an answer of one's own on the skill in another question ends what is open, and for good
(projection._judged). The rubric's conditions are its own, so it can come first. What goes wrong or
needs help after that opens something new, and no miss from before counts in it.

Nothing else closes it: no number of repeats, no time, and no length of the record. A question that
asks about a skill in two places is one answer, as it is one sample for the rubric. In one thing the
two differ on purpose: the rubric takes no second sample of a family within a day, and here a new
question answered on one's own is that, whenever it was: what is open only plans the next question. `rule()` names
what closing goes by (this file's version and the rubric's own numbers): a state kept under another
one is made again from the facts (projection.state_of).

It is a plan for the next question, never a judgement: whether a skill is verified, and whether
a mistake is cleared, is the rubric's alone (assessment.py).

`step` says what the miss was about, so that finding a bug and repairing it stay two things:
locate (another line was picked), repair (the fix), order, fill (a blank), pick (a diagram or
choice question).
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache

VERSION = "fu4"              # fu2: kept answer by answer (`note`), so that no length of the record can lose one
                             # fu3: one question is one answer of one's own, in however many places it asks
                             # fu4: the rubric's word ends one at the answer it came with, and for good (`tally.settle`);
                             # no step of the question that needed the help is an answer on a new question
WRONG = frozenset({"independent_wrong", "retry_wrong", "assisted_wrong", "after_example_wrong"})
HELPED = frozenset({"assisted", "assisted_wrong"})
FRESH, TRANSFER = "fresh", "transfer"
CHECKS = frozenset({"challenge", "transfer", "assessment"})       # purposes without help
SEEN_AGAIN = "seen_before"                                        # why an answer was not on a new question


@dataclass(frozen=True)
class FollowUp:
    skill: str
    seq: int                                # the answer that opened it
    last_seq: int                           # the last answer that was not one's own
    at: str | None                          # when that was
    run: str | None
    instance: str | None
    item: str
    op: str | None
    family: str
    step: str
    how: str                                # helped | corrected | missed
    misses: int                             # questions with a wrong answer since it opened
    mids: tuple[str, ...]                   # the mistakes those choices showed, the last one first
    repeated: tuple[str, ...]               # ... the ones shown in more than one question
    done: tuple[dict, ...]                  # the answers of one's own since, one per family and per question
    skipped: int                            # checks left unanswered since
    families: tuple[str, ...]               # every family it went wrong or was helped in
    miss: str | None = None                 # the question the last mistake was in (`mids[0]` when that has a name)
    miss_op: str | None = None              # ... and its operation: "another operation" is counted from here
    again: int = 0                          # questions right without help since, of a kind already met: they close nothing
    miss_seq: int | None = None             # the first wrong answer in the last question missed
    first_in: tuple = ()                    # (mistake, the first question it was shown in)

    @property
    def needs(self) -> str:
        """What would close it now."""
        return TRANSFER if self.misses and self.done else FRESH

    @property
    def rests_on(self) -> tuple[int, ...]:
        """The answers it rests on: the one that opened it, the last miss, the last with help, and
        what was right on one's own since."""
        return tuple(sorted({self.seq, self.last_seq, *([self.miss_seq] if self.miss_seq else []), *(d["seq"] for d in self.done)}))

    def shown_elsewhere(self, mids, instance: str) -> bool:
        """Did another question than this one show one of these mistakes since it opened?"""
        return any(m in mids and (m in self.repeated or first != instance) for m, first in self.first_in)


def step_of(entry: dict) -> str:
    target = entry.get("target")
    return {"line": "locate", "fix": "repair", "order": "order", "pick": "pick"}.get(target, "fill")


def base(family: str | None) -> str:
    """Finding a wrong line and filling that line in rest on one piece of code."""
    return (family or "").removesuffix(".find")


@lru_cache(maxsize=None)
def _asks(kc: str) -> tuple[int, int]:
    """After a miss: how many answers of one's own, and how many of them in another operation
    (the rubric's numbers)."""
    from . import assessment                 # it reads the projection, which keeps what this module makes
    k = assessment.knobs(kc)
    return k["after_failure_successes"], k["after_failure_cross_context"]


@lru_cache(maxsize=1)
def rule() -> str:
    """What closing goes by now: this file and the rubric's numbers for each skill."""
    from . import assessment, catalog
    said = json.dumps([assessment.RUBRIC_VERSION, {kc: _asks(kc) for kc in sorted(catalog.kcs())}], sort_keys=True)
    return f"{VERSION}/{hashlib.sha1(said.encode()).hexdigest()[:12]}"


# ── questions counted once each ────────────────────────────────────────────────

def counted() -> dict:
    """How many different questions, and the ones that may still get another answer (`on`): a
    question that is over never does, so its id need not be kept."""
    return {"n": 0, "on": []}


def count(c: dict, instance: str | None, on_screen: Collection | None = None) -> bool:
    """One answer more on a question. True: this question was not counted yet. `on_screen`: the
    questions that are not over; without it every id is kept."""
    new = instance not in c["on"]
    if new:
        c["n"] += 1
        c["on"].append(instance)
    if on_screen is not None:
        c["on"] = [i for i in c["on"] if i == instance or i in on_screen]
    return new


# ── one answer more ────────────────────────────────────────────────────────────

def _closed(kc: str, f: dict) -> bool:
    if not f["done"]:
        return False
    if not f["missed"]["n"]:
        return True
    many, elsewhere = _asks(kc)
    return len(f["done"]) >= many and sum(d["op"] != f["miss_op"] for d in f["done"]) >= elsewhere


def _place(f: dict, name: str, where: list, on_screen: Collection | None) -> None:
    """A step of a question that was answered with help, or came right. Only the place of the last
    answer that was not one's own is ever asked for, so those of questions that are over go."""
    if where not in f[name]:
        f[name].append(where)
    if on_screen is not None:
        near = {where[0], (f["last"] or {}).get("instance")}
        f[name] = [w for w in f[name] if w[0] in near or w[0] in on_screen]


def note(kc: str, f: dict | None, e: dict, on_screen: Collection | None = None) -> dict | None:
    """One answer on a skill (projection's entry) onto what is open. JSON in, JSON out; the state
    given is changed. Its size is bounded by the bank and the catalog (kinds of question, mistakes)
    and by the questions still on screen, never by the number of answers."""
    cls, where = e["cls"], [e["instance"], e["target"]]
    if cls == "skipped":
        if f is not None and e.get("purpose") in CHECKS:
            f["skipped"] += 1
        return f
    if cls in WRONG or cls == "assisted":
        if f is None:
            f = {"seq": e["seq"], "last": None, "missed": counted(), "miss": None, "miss_op": None, "helped": [], "right": [],
                 "done": [], "mids": [], "mids_in": None, "skipped": 0, "families": [], "again": counted()}
        if cls in WRONG:
            if count(f["missed"], e["instance"], on_screen):
                f["miss"] = {"instance": e["instance"], "target": e["target"], "seq": e["seq"]}
                f["done"], f["skipped"] = [], 0          # what counts comes after the last miss, as in the rubric
            f["miss_op"] = e["op"]
            for m in e["mids"]:                          # [mistake, the first question it was in, was it in another too], the last one last
                was = next((x for x in f["mids"] if x[0] == m), [m, e["instance"], False])
                f["mids"] = [x for x in f["mids"] if x[0] != m] + [[m, was[1], was[2] or was[1] != e["instance"]]]
                f["mids_in"] = e["instance"]
        if cls in HELPED:
            _place(f, "helped", where, on_screen)
        if cls == "assisted":
            _place(f, "right", where, on_screen)
        if base(e["family"]) not in f["families"]:
            f["families"].append(base(e["family"]))
        f["last"] = {k: e[k] for k in ("seq", "at", "cls", "run", "instance", "item", "op", "family", "target")}
        f["again"] = counted()
        return f
    if f is None:
        return None
    if cls == "corrected" and e["instance"] in f["missed"]["on"]:
        _place(f, "right", where, on_screen)
    elif e["instance"] == f["last"]["instance"] or e["instance"] in f["missed"]["on"]:
        pass                                             # another step of the question that went wrong or needed help: no new question
    elif cls == "corrected" and e["why"] == SEEN_AGAIN or cls == "independent_correct" and base(e["family"]) in f["families"]:
        count(f["again"], e["instance"], on_screen)
    elif (cls == "independent_correct" and e["instance"] not in {d["instance"] for d in f["done"]}
          and base(e["family"]) not in {base(d["family"]) for d in f["done"]}):
        f["done"].append({"seq": e["seq"], "family": e["family"], "op": e["op"], "item": e["item"], "instance": e["instance"]})
        if _closed(kc, f):
            return None
    return f


def read(kc: str, f: dict | None) -> FollowUp | None:
    if f is None:
        return None
    e, where = f["last"], [f["last"]["instance"], f["last"]["target"]]
    first = e if e["cls"] in WRONG or f["miss"] is None else f["miss"]
    return FollowUp(
        skill=kc, seq=f["seq"], last_seq=e["seq"], at=e["at"], run=e["run"], instance=e["instance"], item=e["item"],
        op=e["op"], family=e["family"], step=step_of(first),
        how="helped" if where in f["helped"] else "corrected" if where in f["right"] else "missed",
        misses=f["missed"]["n"], mids=tuple(m for m, _, _ in reversed(f["mids"])),
        repeated=tuple(sorted(m for m, _, more in f["mids"] if more)), done=tuple(f["done"]),
        skipped=f["skipped"], families=tuple(f["families"]), miss_op=f["miss_op"], again=f["again"]["n"],
        miss=f["mids_in"] or (f["miss"] or {}).get("instance"), miss_seq=(f["miss"] or {}).get("seq"),
        first_in=tuple((m, i) for m, i, _ in f["mids"]))


def outstanding(log: dict[str, list[dict]]) -> dict[str, FollowUp]:
    """What is open after whole lists of answers, one per skill, the oldest first."""
    out = {}
    for kc, entries in log.items():
        f = None
        for e in entries:
            f = note(kc, f, e)
        if f is not None:
            out[kc] = read(kc, f)
    return out

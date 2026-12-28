"""Your learning profile (TA6.6 Phase C): what one attempt at finding a starting point
showed, in the words its learner reads.

Pure, like the engine it reads with: the attempts read back from the facts
(placement_first.attempts) and the questions found faulty since go in, a page comes out. No
database, no clock, no model, and nothing about the learner's group: the same answers give
the same page to everyone.

- Made fresh every time it is read and stored nowhere. The groups are counted from the
  answers that still count (placement_engine.grouped), never taken from the outcome recorded
  when the attempt ended: an answer to a question that was found faulty since then is gone
  from every group, every sentence and the suggested place, and is only counted as left out.
- An attempt is read under its own bank and rules, with the words written for that bank
  (`FILES`). When this server no longer has them the page says so; old answers are never
  read under new questions.
- What it says is about these few questions. A group is not a grade, a level or a verified
  skill, a single miss is called a single miss, and a skill nobody asked about is unknown.
- `found` picks the attempt, `page` writes the profile, `start` says where these answers
  would begin and why. learning_path.py turns that place into the map's one suggestion.
- What it tells about a missed question is teaching: `explained` lists it for the record
  (orchestrator.profile_shown), and `explain=False` leaves it out while a check is open.
- A place to begin is where a unit practises a skill. That is not always where its lessons
  score it: `not_scored_in` names those units, and `check` compares it with the catalog.

The words and the order of reasons are data (app/data/teaching/placement_report.v1.json,
`rp1`), drafts until a teacher has read them. `check` compares them with the questions, the
rules and the course. It runs in the tests, and at start-up while any part of TA6.6 is on
(catalog.startup_check).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from .. import curriculum
from ..adaptive_lessons import TASKS as LAB_TASKS
from . import catalog, placement_bank
from . import placement_engine as engine
from . import placement_first as first

VERSION = "rp1"
FILES = {"pb1": "placement_report.v1.json"}    # an attempt's bank -> the words written for it
NONE, RUNNING, SKIPPED, CHANGED, NOTHING_COUNTS = "none", "running", "skipped", "changed", "nothing_counts"
REASONS = (NONE, RUNNING, SKIPPED, CHANGED, NOTHING_COUNTS)      # why there is no profile to show
ALL_RIGHT = "all_right"
STEPS = ("missing", "need", "uncertain", "not_looked_at", ALL_RIGHT)     # what a place to begin can rest on
REASON_CODES = ("need", "mixed", "one_wrong", "one_unsure", "not_looked_at", ALL_RIGHT)      # ... and what it says (Start.code)
MISSED = ("wrong", "unsure")
UNIT = {u.id: (n, u) for n, u in enumerate(curriculum.UNITS, 1)}
CODES = ("right_alone", "right_partly_alone", "right_after_help", "right_seen_before", "mixed", "one_wrong", "one_unsure",
         "all_wrong", "all_unsure", "all_missed", "missed_together", "unsure_together", "skipped", "withdrawn", "not_asked",
         "no_question")


class ReportError(RuntimeError):
    pass


# ── the words ──────────────────────────────────────────────────────────────────

@lru_cache(maxsize=8)
def _read(name: str) -> dict:
    return json.loads((placement_bank.DATA / name).read_text(encoding="utf-8"))


def words(bank: str = placement_bank.VERSION) -> dict:
    if bank not in FILES:
        raise ReportError(f"No words for the questions of {bank!r}.")
    data = _read(FILES[bank])
    if data.get("bank") != bank:
        raise ReportError(f"{FILES[bank]} is written for {data.get('bank')!r}, not {bank!r}.")
    return data


def _n(n: int) -> str:
    return first.NUMBER[n] if n < len(first.NUMBER) else str(n)


def day_words(day: str | None) -> str:
    """"2026-12-25" as "December 25"."""
    if not day:
        return ""
    d = date.fromisoformat(day)
    return f"{d:%B} {d.day}"


number_word = _n                                       # "two": the pages write small numbers out


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _questions(n: int) -> str:
    return f"{_n(n)} question{'s' if n != 1 else ''}"


def _pick(entry, n: int) -> str:
    """A sentence, or its form for one and for several."""
    return entry if isinstance(entry, str) else entry["one" if n == 1 else "many"]


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def units_named(w: dict, numbers: list[int]) -> str:
    """`Unit 3`, `Units 3 to 5`, `Units 1, 3 and 5`."""
    ns = sorted(numbers)
    if len(ns) == 1:
        return w["units"]["one"].format(a=ns[0])
    if len(ns) > 2 and ns[-1] - ns[0] == len(ns) - 1:
        return w["units"]["range"].format(a=ns[0], b=ns[-1])
    return w["units"]["list"].format(list=", ".join(map(str, ns[:-1])), b=ns[-1])


# ── which attempt ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Found:
    """One ended attempt with something to show, read under its own versions."""
    at: dict
    words: dict
    reading: engine.Reading
    table: dict                          # skill -> its counts, its group and why (engine.grouped)

    @property
    def log(self) -> list[dict]:
        return self.reading.log

    @property
    def bank(self) -> dict:
        return self.reading.bank


def about(past: list[dict]) -> dict | None:
    """The attempt a profile is about: the last one that ended with an answer in it."""
    return next((a for a in reversed(past) if a["status"] == first.ENDED and any(engine.given(e) for e in a["log"])), None)


def found(past: list[dict], barred=()) -> Found | str:
    """That attempt, read, or why there is no profile to show (`REASONS`). `past`:
    placement_first.attempts, the withdrawn answers marked. `barred`: every question
    withdrawn for this learner."""
    at = about(past)
    if at is None:
        last = past[-1] if past else None
        if last is None:
            return NONE
        if last["status"] == first.ENDED:
            return SKIPPED
        return RUNNING if first.usable(last) else CHANGED
    if not first.usable(at) or at["bank"] not in FILES:
        return CHANGED
    if not any(engine.counts(e) for e in at["log"]):
        return NOTHING_COUNTS
    rules, bank = first.files(at)
    barred = frozenset(barred)
    return Found(at, words(at["bank"]), engine.Reading(rules, bank, at["log"], barred),
                 engine.grouped(rules, bank, at["log"], barred))


# ── one skill, one question ────────────────────────────────────────────────────

def question_title(bank: dict, item_key: str) -> str:
    return bank[item_key]["task"]["title"] if placement_bank.is_own(item_key) else LAB_TASKS[item_key[4:]].title


def _missed(f: Found, skill: str | None = None) -> list[tuple[int, dict]]:
    """The questions (about this skill) that were not answered right, in the order asked, each
    with the number it had on screen."""
    return [(n, e) for n, e in enumerate(f.log, 1) if engine.counts(e) and e["outcome"] in MISSED
            and skill in (None, f.bank[e["item"]]["skill"])]


def explained(f: Found, quiet=()) -> list[dict]:
    """The questions whose end this profile tells: what reading it teaches, and about which skill.
    `quiet`: the skills it does not explain again."""
    return [{"item": e["item"], "skill": f.bank[e["item"]]["skill"]} for _, e in _missed(f) if f.bank[e["item"]]["skill"] not in quiet]


def _code(c: dict) -> str:
    """The sentence a skill gets, from the engine's reason and the counts behind it."""
    why = c["why"]
    if why in ("missed_once", "missed", "unsure"):
        if c["answered"] == 1:
            return "one_wrong" if c["wrong"] else "one_unsure"
        return "all_missed" if c["wrong"] and c["unsure"] else "all_wrong" if c["wrong"] else "all_unsure"
    if why == "missed_together" and not c["wrong"]:
        return "unsure_together"
    if why == "right_alone" and c["alone"] < c["right"]:
        return "right_partly_alone"
    return why


def _not_alone(w: dict, c: dict) -> str:
    """The right answers that were not on their own, and why: ", one of them after the example"."""
    return "".join(", " + _pick(w["not_alone"][k], n).format(n=_n(n)) for k in ("right_helped", "right_seen_before")
                   if (n := c.get(k)))


def why_text(w: dict, c: dict) -> str:
    """Why a skill is in its group. What was skipped, helped, seen before or left out is said
    beside the answers, never mixed into them."""
    code = _code(c)
    asked = len(c.get("items") or ())
    if code in ("mixed", "all_missed"):
        counts = {"right": c["alone"], **{k: c[k] for k in ("right_helped", "right_seen_before", "wrong", "unsure",
                                                            "skipped", "withdrawn")}}
        parts = [w["parts"][k].format(n=_n(n)) for k, n in counts.items() if n]
        return w["why"][code].format(Questions=_cap(_questions(asked)), parts=", ".join(parts))
    text = _pick(w["why"][code], c.get(code, asked)).format(       # `skipped` and `withdrawn` speak of their own only
        Questions=_cap(_questions(c.get("answered", 0))), right_questions=_questions(c.get("right", 0)),
        not_alone=_not_alone(w, c))
    for k in ("skipped", "withdrawn"):
        if k != code and c.get(k):
            text += " " + _pick(w["also"][k], c[k]).format(n=_n(c[k]), N=_cap(_n(c[k])))
    return text


def ordered(f: Found) -> list[str]:
    """The skills in the order their questions came, then the rest as the catalog lists them."""
    asked = [f.bank[e["item"]]["skill"] for e in f.log]
    return list(dict.fromkeys([*asked, *catalog.kcs()]))


def _unasked(f: Found, skill: str) -> dict:
    """A skill without a question in this attempt: could one have come?"""
    can = any(i["skill"] == skill and engine._may_ask(f.reading.rules, i) for i in f.bank.values())
    return {"group": "not_assessed", "why": "not_asked" if can else "no_question"}


def groups(f: Found, explain: bool = True, quiet=()) -> list[dict]:
    """The four groups, always all of them and in this order: every skill is in one. `explain`:
    with what really happens in the questions that were missed, except about the `quiet` skills. A group's `note` speaks of what
    the learner did, so it comes only with something to speak of; without, there is `empty`."""
    w = f.words
    rows: dict[str, list[dict]] = {g["key"]: [] for g in w["groups"]}
    for skill in ordered(f):
        c = f.table.get(skill) or _unasked(f, skill)
        rows[c["group"]].append({
            "name": w["skills"][skill]["name"], "why": why_text(w, c),
            "happened": [{"number": n, "question": question_title(f.bank, e["item"]), "text": w["happened"][e["item"]]}
                         for n, e in _missed(f, skill)] if explain and skill not in quiet else []})
    return [{"key": g["key"], "title": g["title"], "note": g["note"] if rows[g["key"]] else None, "empty": g["empty"],
             "items": rows[g["key"]]} for g in w["groups"]]


# ── what was looked at ─────────────────────────────────────────────────────────

def coverage(f: Found) -> list[dict]:
    """The basics and every unit: how many questions there have an answer that counts, how many
    were skipped and how many were left out. None at all is `Not looked at`, never a low result."""
    say, out = f.words["coverage"], []
    for c in engine.coverage(f.bank, f.log):
        number, unit = UNIT.get(c["area"], (None, None))
        skipped = c["asked"] - c["answered"] - c["withdrawn"]
        parts = [_pick(say["answered"], c["answered"]).format(n=c["answered"])] if c["answered"] else []
        parts += [say[k].format(n=n) for k, n in (("skipped", skipped), ("withdrawn", c["withdrawn"])) if n]
        out.append({"area": c["area"], "number": number, "title": unit.title if unit else say["foundations"],
                    "asked": c["asked"], "answered": c["answered"], "text": ", ".join(parts) or say["none"]})
    return out


def _gaps(f: Found) -> list[int]:
    """The units without an answer that counts."""
    return [UNIT[c["area"]][0] for c in engine.coverage(f.bank, f.log) if c["area"] in UNIT and not c["answered"]]


def _no_answer(f: Found, numbers: list[int], say: str = "no_answer") -> str:
    """No (right) answer about these units, or none that counts: the question answered there was faulty."""
    areas = {curriculum.UNITS[n - 1].id for n in numbers}
    gone = any(e["withdrawn"] and engine.given(e) and f.bank[e["item"]]["area"] in areas for e in f.log)
    return f.words[say]["counts" if gone else "none"]


def _size(f: Found) -> dict:
    w, n = f.words["size"], len(f.log)
    left_out = sum(bool(e["withdrawn"]) for e in f.log)
    answered = f.reading.answered
    text = [w["one"] if n == answered == 1 else w["many" if n == answered else "some"].format(n=n, answered=answered)]
    if left_out:                         # else "9 of 10" reads as if the learner had skipped one
        text.append(_pick(w["left_out"], left_out).format(N=_cap(_n(left_out))))
    return {"asked": n, "answered": answered, "skipped": n - answered - left_out, "left_out": left_out,
            "text": " ".join([*text, w["not_a_grade"]])}


def _partial(f: Found) -> str | None:
    """How it ended, when it ended before everything was asked, and which units have no
    answer. None when the route had nothing left to ask: what it did not reach is in the
    coverage. A need that brought it to an end is only given as the reason while the answers
    that still count show it."""
    ended = (f.at["outcome"] or {}).get("exit") or {}
    say = f.words["partial"]
    if ended.get("reason") in (engine.STOPPED, engine.CHOSE_UNIT):
        how = say["by_learner"]
    elif ended.get("reason") == engine.MISSING:
        how = say["corrected" if not _still_missing(f) else "by_rules" if ended.get("rule") else "left_out"]
    else:
        return None
    gaps = _gaps(f)
    return f"{how} {say['gaps'].format(units=units_named(f.words, gaps), no_answer=_no_answer(f, gaps))}" if gaps else how


# ── where to begin ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Start:
    """Where these answers would begin, and why. Whether that unit is open, and whether the
    learner has begun it since, is not known here (learning_path.py)."""
    unit: str
    operation: str
    code: str                            # REASON_CODES
    cause: str                           # the reason, in one sentence
    say: str = ""                        # what that unit does about it
    skill: str | None = None
    question: str | None = None          # the missed question it rests on

    @property
    def number(self) -> int:
        return UNIT[self.unit][0]

    @property
    def reason(self) -> str:
        return " ".join(x for x in (self.cause, self.say) if x)


def _place(f: Found, e: dict) -> str:
    """The unit a missed question sends to: its own, or its skill's when it is one of the basics."""
    item = f.bank[e["item"]]
    return item["area"] if item["area"] in UNIT else f.words["places"][item["skill"]]["unit"]


def _still_missing(f: Found) -> list[str]:
    """The skills the questions stopped for, as far as the answers that count still say so."""
    named = ((f.at["outcome"] or {}).get("exit") or {}).get("missing") or []
    return [k for k in named if (f.table.get(k) or {}).get("group") == "needs_practice"]


def _missing(f: Found) -> Start | None:
    """The place the questions stopped for, when the answers still say so, with the rules' own
    words. When the rules send the learner to an earlier unit than the one that practises the
    idea (`unless`), the page says why. The question it is explained with is the last one
    missed: the questions go back to an easier one before they stop."""
    missing = _still_missing(f)
    s = engine.start_with(f.reading, missing)
    if s is None:
        return None
    own, say = f.reading.rules["start_with"][s["skill"]]["unit"], s["say"]
    if s["unit"] != own:
        number = UNIT[s["unit"]][0]
        say = f.words["earlier"].format(number=number, later=UNIT[own][0],
                                        no_right_answer=_no_answer(f, [number], "no_right_answer"))
    rests = [e for e in f.log if engine.counts(e) and e["outcome"] in MISSED and f.bank[e["item"]]["skill"] in missing]
    return Start(s["unit"], s["operation"], "need", f.words["cause"]["need"].format(About=_cap(s["about"])), say,
                 s["skill"], rests[-1]["item"] if rests else None)


def _need(f: Found) -> Start | None:
    """The earliest unit with a clear need."""
    return _earliest(f, lambda c: c["group"] == "needs_practice")


def _uncertain(f: Found) -> Start | None:
    """The earliest unit where an answer was not right and it is too early to say more: a slip,
    or answers of both kinds."""
    return _earliest(f, lambda c: c["group"] != "needs_practice")


def cause(f: Found, skill: str) -> tuple[str, str]:
    """(code, sentence): what the answers about a skill say when one was not right."""
    w, c = f.words, f.table[skill]
    code = ("need" if c["group"] == "needs_practice" else "mixed" if c["why"] == "mixed"
            else "one_unsure" if not c["wrong"] else "one_wrong")
    about = w["skills"][skill]["about"]
    return code, w["cause"][code].format(about=about, About=_cap(about), Right=_cap(_n(c["right"])),
                                         answers=_n(c["answered"]), was="was" if c["right"] == 1 else "were")


def missed_in(f: Found, skill: str) -> str | None:
    """The operation of the last question about a skill whose answer was not right."""
    ops = [f.bank[e["item"]]["related"]["operation"] for _, e in _missed(f, skill) if engine.counts(e)]
    return ops[-1] if ops else None


def _earliest(f: Found, wanted) -> Start | None:
    """The earliest unit with a missed question about a skill that is `wanted` (its counts say
    so). In one unit the question that came first."""
    w, best, chosen = f.words, None, None
    for n, e in enumerate(f.log):
        if not engine.counts(e) or e["outcome"] not in MISSED:
            continue
        skill = f.bank[e["item"]]["skill"]
        if not wanted(f.table[skill]):
            continue
        unit = _place(f, e)
        rank = (UNIT[unit][0], n)
        if best is None or rank < best:
            best, chosen = rank, Start(unit, UNIT[unit][1].ops[0], *cause(f, skill), w["places"][skill]["says"][unit],
                                       skill, e["item"])
    return chosen


def _not_looked_at(f: Found) -> Start | None:
    gaps = _gaps(f)
    if not gaps:
        return None
    unit = curriculum.UNITS[gaps[0] - 1]
    return Start(unit.id, unit.ops[0], "not_looked_at",
                 f.words["cause"]["not_looked_at"].format(number=gaps[0], no_answer=_no_answer(f, gaps[:1])))


def _all_right(f: Found) -> Start:
    number, unit = UNIT[f.words["suggest"]["all_right"]]
    return Start(unit.id, unit.ops[0], ALL_RIGHT, f.words["cause"]["all_right"].format(number=number, **_right(f)))


def _right(f: Found) -> dict:
    """What `every answer was right` has to say with it: that it is not true of an answer taken
    out since, and how many were right after the example or on a question seen before."""
    w, sums = f.words, {k: sum(c[k] for c in f.table.values()) for k in ("right_helped", "right_seen_before")}
    return {"that": w["that"]["counts" if any(e["withdrawn"] for e in f.log) else "gave"],
            "not_alone": _not_alone(w, sums)}


_BY_STEP = {"missing": _missing, "need": _need, "uncertain": _uncertain, "not_looked_at": _not_looked_at, ALL_RIGHT: _all_right}


def start(f: Found) -> Start:
    """One place to begin, by the first reason of `suggest.order` these answers give."""
    return next(s for step in f.words["suggest"]["order"] if (s := _BY_STEP[step](f)) is not None)


# ── what Mira says ─────────────────────────────────────────────────────────────

def _did(f: Found, after_example: bool = False) -> list[str]:
    """What the learner showed here, the later questions first. `after_example`: what went
    right only after the example, which is not a thing shown on their own."""
    asked = list(dict.fromkeys(f.bank[e["item"]]["skill"] for e in f.log))
    return [f.words["skills"][k]["did"] for k in reversed(asked)
            if (f.table[k]["why"] == "right_after_help" if after_example else f.table[k]["group"] == "demonstrated")]


def strength(f: Found, most: int = 1) -> str:
    """One thing the learner did on their own here, or two (`most`). With none, what went right
    after the example, said as that; with nothing right, what the questions were for."""
    did, w = _did(f)[:most], f.words["mira"]
    if not did:
        helped = _did(f, after_example=True)
        return w["after_example"].format(did=helped[0]) if helped else w["nothing_yet"]
    return w["one"].format(did=did[0]) if len(did) == 1 else w["both"].format(did=did[1], also=did[0])


def opening(f: Found, s: Start) -> str:
    """What Mira says before the reason on the map: one strength and where it was seen (the map
    is read days later), or what these questions were for. When everything was right the
    reason is the strength already."""
    w, did = f.words["mira"], _did(f)
    if s.code == ALL_RIGHT:
        return w["strong" if did else "nothing_yet"]
    helped = _did(f, after_example=True)
    if not did and helped:
        return w["on_map_after_example"].format(did=helped[0])
    return w["on_map"].format(did=did[0]) if did else w["nothing_yet"]


def summary(f: Found, s: Start, explain: bool = True, quiet=()) -> str:
    """A strength or two, what is still open, what really happened on the question behind it
    (`explain`), and that it can be looked at again. Short, and nothing the groups below do
    not say."""
    w = f.words["mira"]
    if s.code == ALL_RIGHT:
        return f"{w['all_right'].format(**_right(f))} {w['strong' if _did(f) else 'nothing_yet']}"
    out = [strength(f, most=2), s.cause]
    if s.code != "not_looked_at":
        n = next((n for n, e in _missed(f) if e["item"] == s.question and s.skill not in quiet), None) if explain else None
        out += [w["happened"].format(n=n, happened=f.words["happened"][s.question]) if n else None, w["look"]]
    return " ".join(x for x in out if x)


# ── the page ───────────────────────────────────────────────────────────────────

def _primary(w: dict) -> dict:
    return {"do": "map", "label": w["button"]}


def nothing(reason: str) -> dict:
    """No profile to show, and why."""
    w = words()
    return {"version": VERSION, "available": False, "reason": reason, "title": w["title"], "text": w["nothing"][reason],
            "primary": _primary(w)}


def page(f: Found, on: str | None, *, suggestion: dict | None = None, open_units=tuple(UNIT),
         explain: bool = True, quiet=()) -> dict:
    """The profile. `on`: the attempt's day where the learner is. `suggestion`: the map's own,
    so that both pages always name the same place. `explain`: False while a check is open. `quiet`:
    the skills whose missed questions were explained before."""
    w = f.words
    came = f.at.get("preferred") or {}
    preferred = None
    if came.get("unit") in open_units and came["unit"] != (suggestion or {}).get("unit"):
        number, unit = UNIT[came["unit"]]
        preferred = w["preferred"].format(number=number, title=unit.title)
    return {"version": w["version"], "available": True, "attempt": f.at["id"], "on": on, "title": w["title"],
            "mira": {"title": w["saw"], "text": summary(f, start(f), explain, quiet)}, "size": _size(f), "partial": _partial(f),
            "groups": groups(f, explain, quiet), "coverage": coverage(f), "suggestion": suggestion, "preferred": preferred,
            "primary": _primary(w)}


# ── the check ──────────────────────────────────────────────────────────────────

_FILL = {k: "one" for k in ("n", "N", "a", "b", "list", "about", "About", "did", "also", "happened", "number",
                            "open_number", "title", "units", "questions", "Questions", "right_questions", "parts",
                            "answered", "cause", "that", "not_alone", "no_answer", "no_right_answer", "later", "Right",
                            "answers", "was")}
_PLAIN = ("title", "button", "saw")


def _sentences(v, where: str = ""):
    if isinstance(v, str):
        yield where, v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _sentences(x, f"{where}.{k}" if where else k)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _sentences(x, f"{where}[{i}]")


def _right_answer(bank: dict, version: str, item_key: str) -> str:
    if placement_bank.is_own(item_key):
        return next(label for _, label, o in placement_bank._own_choices(bank[item_key]) if o.get("right"))
    task = LAB_TASKS[item_key[4:]]
    return str(next(c["label"] for c in task.choices() if c["id"] == task.answer))


def _scored(unit) -> set[str]:
    """The skills that a question of this unit's lessons counts for (a step, or the whole order)."""
    ops = catalog.load()["items"]["operations"]
    return {x["kc"] for op in unit.ops for x in (*ops[op]["steps"], ops[op]["ordering"])}


def _tells(sentence: str, right: str) -> bool:
    """Does the sentence say the right answer: every number (or name with one, like l2) in it,
    or, without any, its first clause?"""
    marks = re.findall(r"\w*\d\w*", right)
    if marks:
        return all(re.search(rf"(?<!\w){re.escape(m)}(?!\w)", sentence) for m in marks)
    clause = right.split(",")[0].strip()
    return re.search(rf"(?<!\w){re.escape(clause)}(?!\w)", sentence, re.IGNORECASE) is not None


def check(bank_version: str = placement_bank.VERSION) -> list[str]:
    """Everything that must hold before a learner may read a page made from these words."""
    try:
        w, bank = words(bank_version), placement_bank.items(bank_version)
        rules = [engine.load(v) for v in engine.FILES if engine.load(v)["bank"] == bank_version]
        return _check(w, bank, bank_version, rules)
    except (OSError, ValueError, KeyError, TypeError, ReportError, engine.RulesError, placement_bank.BankError) as e:
        return [f"placement report for {bank_version} unreadable: {type(e).__name__}: {e}"]


def _check(w: dict, bank: dict, bank_version: str, rules: list[dict]) -> list[str]:
    out: list[str] = []
    kcs = catalog.kcs()
    for r in rules:
        if r["groups"]["by"] != "skill":
            out.append(f"{r['version']} groups by {r['groups']['by']}: this page has words for skills only")
    if set(w["skills"]) != set(kcs) or any(not all(s.get(k) for k in ("name", "about", "did")) for s in w["skills"].values()):
        out.append("a skill of the catalog has no name, no `about` or no `did`")
    if [g["key"] for g in w["groups"]] != list(engine.GROUPS):
        out.append(f"the groups are {[g['key'] for g in w['groups']]}")
    for name, want in (("why", CODES), ("nothing", REASONS), ("parts", ("right", "right_helped", "right_seen_before",
                                                                         "wrong", "unsure", "skipped", "withdrawn")),
                       ("cause", REASON_CODES), ("no_answer", ("none", "counts")), ("no_right_answer", ("none", "counts")),
                       ("size", ("one", "many", "some", "left_out", "not_a_grade")),
                       ("mira", ("one", "both", "after_example", "on_map", "on_map_after_example", "happened", "look",
                                 "all_right", "strong", "nothing_yet")),
                       ("not_alone", ("right_helped", "right_seen_before")),
                       ("partial", ("by_learner", "by_rules", "left_out", "corrected", "gaps"))):
        if set(w[name]) != set(want):
            out.append(f"{name}: {sorted(set(w[name]) ^ set(want))} missing or unknown")
    out += [f"no words for {name!r}" for name in (*_PLAIN, "earlier", "later", "later_any", "preferred")
            if not isinstance(w.get(name), str)]
    for key, item in bank.items():
        says = w["happened"].get(key)
        if item["use"] != "placement":
            if says:
                out.append(f"{key} is kept for later: this page may not explain it")
        elif not says:
            out.append(f"{key}: nothing says what really happens")
        elif not _tells(says, _right_answer(bank, bank_version, key)):
            out.append(f"{key}: the sentence does not say its right answer, {_right_answer(bank, bank_version, key)!r}")
    if set(w["happened"]) - set(bank):
        out.append(f"happened: {sorted(set(w['happened']) - set(bank))} is not in the bank")
    for key, item in bank.items():
        if item["use"] != "placement":
            continue
        place = w["places"].get(item["skill"]) or {}
        unit = item["area"] if item["area"] in UNIT else place.get("unit")
        if unit not in UNIT or not (place.get("says") or {}).get(unit):
            out.append(f"{key} missed: no words for {item['skill']} in {unit!r}")
    for skill, place in w["places"].items():
        silent = [u for u in place["says"] if u in UNIT and skill not in _scored(UNIT[u][1])]
        if sorted(place.get("not_scored_in", ())) != sorted(silent):
            out.append(f"places.{skill}: the lessons of {silent} score nothing for it, and not_scored_in says "
                       f"{place.get('not_scored_in', [])}")
    for r in rules:                                    # a suggestion opens its unit by the unit's first operation
        for skill, s in r["start_with"].items():
            for p in (s, *s.get("unless", ())):
                if p["operation"] != UNIT[p["unit"]][1].ops[0]:
                    out.append(f"{r['version']} starts {skill} with {p['operation']}, not its unit's first operation")
    if sorted(w["suggest"]["order"]) != sorted(STEPS) or w["suggest"]["order"][-1] != "all_right":
        out.append(f"suggest.order {w['suggest']['order']}: every step once, all_right last")
    if w["suggest"]["all_right"] not in UNIT:
        out.append(f"suggest.all_right {w['suggest']['all_right']!r} is no unit")
    for where, text in _sentences({k: v for k, v in w.items() if k not in ("note", "suggest", "waits_for_the_teacher")}):
        try:
            text.format(**_FILL)
        except (KeyError, IndexError, ValueError) as e:
            out.append(f"{where}: cannot be filled in ({type(e).__name__}: {e})")
    return out


def decisions(bank_version: str = placement_bank.VERSION) -> list[tuple[str, str]]:
    """What still waits for a teacher in these words, and what happens until then: the open
    questions, then where each missed skill sends a learner."""
    w = words(bank_version)
    out = [(d["about"], d["now"]) for d in w["waits_for_the_teacher"]]
    for skill, place in w["places"].items():
        units = [UNIT[u][0] for u in place["says"]]
        silent = [UNIT[u][0] for u in place.get("not_scored_in", ())]
        now = (f"In {units_named(w, units)}." if len(units) == 1 else
               f"In the unit whose question was missed ({units_named(w, units)}).")
        out.append((f"Where to begin after a miss about “{w['skills'][skill]['name']}”",
                    now + (f" No question of the lessons in {units_named(w, silent)} scores it." if silent else "")))
    return out


def texts(bank_version: str = placement_bank.VERSION) -> list[tuple[str, str, str]]:
    """Every sentence of the page for the teacher's sheet: (where, key, text). The blanks in
    curly brackets are filled in for each learner."""
    w = words(bank_version)
    keep = {k: v for k, v in w.items() if k not in ("version", "bank", "status", "reviewed_by", "reviewed_at", "note",
                                                    "suggest", "waits_for_the_teacher")}
    out = []
    for where, text in _sentences(keep):
        if where.endswith((".unit", ".key")) or ".not_scored_in" in where:
            continue
        out.append((f"Your learning profile: {where.split('.')[0].split('[')[0]}", f"profile:{where}", text))
    return out

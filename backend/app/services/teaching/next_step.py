"""What comes next, and why (TA6.6 Phases E, F and G).

Pure. A learner's record as the server read it (`Record`, made by next_record.py) goes in;
a short list of cards comes out, the first of them Group A's choice. Group B's planner chooses
from the same list (pathway.py), so every group picks from what the server found
eligible, and nothing a model says makes a question eligible or a claim true.

    on_map(rec)                 the one exercise to suggest on the learning map, with others
    in_lesson(rec, ...)         after a question closed (or a lesson began): what now
    quick(rec, unit)            one check without hints for a unit the learner chose anyway

A card is one action a learner can start:
  for       continue   the course's own next question
            practice   an exercise with hints on one skill
            check      one new question without hints: a first look, never the course's record
            review     nothing now: the skill is kept for later
            move_on    another unit
  reasons   what this record says for it (REASONS). A planner may only give one of these
  item, target, skill, purpose, intra, seed   exactly what will be asked (`serves` compares)
  evidence  the answers it rests on, as fact numbers

Group A's order (the brief, section 5): the earliest skill that clearly needs practice; then
what is still open or uncertain; then the next thing nobody looked at. In a lesson a mistake
or an answer with help comes before the course's next question. A learner who chose a unit is
met there first, and their choice is never read as something they can do.

What it is not: a judgement. `ready` (the unit's main skills were each right on one's own, and
nothing is open) is why Mira may suggest the next unit. It is no verified skill, no finished
unit, and no count of questions. Those are the rubric's (assessment.py) and the course's.

Done and checked. The course calls an operation done after an ordering without a mistake, help
allowed. Checked is the rubric's word: every step, the smallest lists and the whole operation were
right on one's own, each in a question that was new. `finishing` finds the new question that
shows most of what is still missing for that, so a learner who only follows the suggestions gets
there. It comes once an operation is done: beside or before the course's next question while
the unit goes on, and behind the next unit when the unit is done (`unit_done`).
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache

from .. import curriculum
from ..static_questions import TEMPLATES
from . import assessment, baseline, candidates, catalog, check_bank, follow_ups, next_rules, placement_report, tally, tasks, unit_bank

VERSION = "nx6"                              # bump when the choice changes; the rules file has its own version.
                                             # nx2: rests on the whole record (tally.py), not on the latest answers
                                             # nx3: help or a mistake after a skill was verified is open again, and
                                             # a short question that was withdrawn is not put in a second time
                                             # nx4: what the rubric ended stays ended (follow_ups fu4), and going on
                                             # with the unit is on every list in a lesson
                                             # nx5: what an operation still needs to be checked is asked for
                                             # (`finishing`), and a unit that is done leads to the next one
                                             # nx6: a question on the whole program is kept until no step of it
                                             # was explained in the last day (`step_told`)
REASONS = ("next_in_unit", "start_unit", "after_help", "after_miss", "same_again", "need", "one_more", "uncertain", "strong",
           "more_than_again", "new_kind", "new_place", "time_to_check", "no_new_question", "unit_ready", "wait", "not_yet",
           "you_skipped", "right_many_times", "not_checked", "check_again", "basic", "unit_done", "all_done")
UNIT = {u.id: (n, u) for n, u in enumerate(curriculum.UNITS, 1)}
OP_UNIT = {op: u.id for u in curriculum.UNITS for op in u.ops}
SKILLS = tuple(sorted(catalog.kcs()))        # each skill comes after the ones it needs
TYPES = ("fill_blank", "find_bug", "ordering")
SHORT = {"fill_blank": "fill", "find_bug": "bug", "ordering": "order", "lab": "lab", "short": "short"}
CHECK, TRANSFER, RETENTION = "challenge", "transfer", "assessment"                # what an instance is for (orchestrator)
STATES = ("need", "open", "uncertain", "shown", "checked", "practised", "unknown")
OBSERVE = {"check": "right_without_hints", "practice": "right_with_fewer_hints", "continue": "next_part_done",
           "review": "nothing_now", "move_on": "unit_begun"}


@dataclass(frozen=True)
class Record:
    """What one learner's facts say, read once. For the memory ablation `skills`, `worked` and `log`
    hold this run's answers only; what was seen and taught is always the whole record: it decides
    what may be asked at all."""
    at: datetime
    as_of_seq: int = 0
    skills: Mapping = field(default_factory=dict)          # skill -> what every answer on it adds up to (tally.py)
    worked: Mapping = field(default_factory=dict)          # operation -> when it was last worked on in a lesson
    log: Mapping = field(default_factory=dict)             # the latest answers per skill, to be read: nothing here goes by them
    seen: frozenset = frozenset()                          # exposure keys (assessment.seen_keys)
    taught: Mapping = field(default_factory=dict)          # family -> when its help was last given
    told: Mapping = field(default_factory=dict)            # skill -> when the profile explained it
    mastery: Mapping = field(default_factory=dict)         # the course's record
    levels: Mapping = field(default_factory=dict)          # operation -> the question type it is at (1 to 3)
    next_op: Mapping = field(default_factory=dict)         # unit -> the operation its lesson practises next
    open_units: tuple = ()
    found: object = placement_report.NONE                  # the starting-point answers (placement_report.Found)
    judged: Mapping = field(default_factory=dict)          # subject -> its judgement now
    done: Mapping = field(default_factory=dict)            # item key -> how its last closed instance went
    barred: frozenset = frozenset()                        # Unit 1's short questions that were withdrawn: never put in again
    unit: str | None = None                                # the unit of the last lesson, when the learner chose it


# ── the questions there are ────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def forms() -> tuple[dict, ...]:
    """The lessons' own questions: a skill is practised with them, and looked at with those nobody
    has shown. Those of the check bank are kept for what an operation still needs (`finishing`):
    there is one or two of them for each case, and a check of a skill must not use them up."""
    return tuple(f for f in every() if not check_bank.is_own(f["item"]))


@lru_cache(maxsize=1)
def boards() -> tuple[dict, ...]:
    """The check bank's questions about a board, for the basics no operation shows (reading an arrow,
    moving a pointer, a new node). They belong to one skill, so any check of it may take them."""
    mine = {k for keys in check_bank.basics().values() for k in keys}
    return tuple(f for f in every() if f["item"] in mine)


@lru_cache(maxsize=1)
def every() -> tuple[dict, ...]:
    """Every question that can show a skill on a first look (assessment.bank), one entry per
    skill it asks about: a bug hunt is one question (its line and its fix), a fill-in one entry
    per blank. `asks`: every skill the whole question asks about."""
    out: dict[tuple, dict] = {}
    asks: dict[str, set] = {}
    for e in assessment.bank():
        source, a, qtype = tasks.parse(e["item_key"])
        kind = "lab" if source in ("lab", "ck") else qtype
        key = (e["item_key"], e["build"].get("intra"), e["target"] if kind == "fill_blank" else None)
        f = out.setdefault(key, {
            "item": e["item_key"], "target": "line" if kind == "find_bug" else e["target"], "skill": e["kc"],
            "family": e["family"], "base": follow_ups.base(e["family"]), "kind": kind, "op": e["context"],
            "unit": OP_UNIT.get(e["context"]), "facet": e["facet"], "reserved": e["reserved"], "build": dict(e["build"]),
            "exposures": set(), "mids": set()})
        f["exposures"].add(e["exposure"])
        f["mids"].update(e["mids"])
        if kind == "fill_blank":
            asks.setdefault(e["item_key"], set()).add(e["kc"])
    for f in out.values():
        f["asks"] = frozenset(asks.get(f["item"], {f["skill"]}) if f["kind"] == "fill_blank" else {f["skill"]})
        f["exposures"], f["mids"] = frozenset(f["exposures"]), frozenset(f["mids"])
    return tuple(out.values())


@lru_cache(maxsize=None)
def kinds(kc: str) -> int:
    """In how many different kinds of question (families) the bank asks about a skill at all."""
    mine = [f for f in forms() if f["skill"] == kc and not f["reserved"] and _fits(f)]
    return min(len({f["base"] for f in mine}), len({f["item"] for f in mine}))


def _fits(f: dict, op: str | None = None) -> bool:
    """Is this a question to look at its skill with? The rules file leaves out operations whose
    right answer is not what Mira says of the skill (`not_for`), unless it was missed there."""
    return f["op"] == op or f["op"] not in next_rules.load()["not_for"].get(f["skill"], ())


def title(item: str) -> str:
    return candidates.title_of(item)


def _shown_title(item: str, op: str) -> str:
    """What a card says before its exercise is open. A question of the check bank goes by its operation
    there: its own title says what it is about."""
    return f"{TEMPLATES[op]['title']}: a new question" if check_bank.is_own(item) else title(item)


@lru_cache(maxsize=None)
def level(item: str, target: str, want: int, mid: str | None = None) -> int:
    """The difficulty nearest to `want` at which a fill-in ever asks this line (with this mistake among
    its choices): two blanks never fall on some lines, and three not on every one. Found by building
    boards, as the lesson does. A card for a board that cannot be had would never be served."""
    for intra in dict.fromkeys((want, 2, 3)):
        if any(target in tasks.at(item, seed=k * 7919, form=k, intra=intra, target_misconception=mid).targets for k in range(24)):
            return intra
    return 3


def _easy(op: str, target: str) -> bool:
    """Can the easy setting (two blanks) ask this line? It takes its blanks from the steps the
    operation is about."""
    crux = TEMPLATES[op].get("crux") or []
    return target in {f"line{i}" for i in crux} or len(crux) < 2


# ── what the record says about a skill ─────────────────────────────────────────

@dataclass(frozen=True)
class Skill:
    kc: str
    state: str                              # STATES
    basis: str | None                       # lesson | placement | None
    right: int = 0                          # new questions right on one's own, each of another kind (family)
    helped: int = 0
    wrong: int = 0
    where: frozenset = frozenset()          # the operations those right answers were in
    follow: follow_ups.FollowUp | None = None
    due: bool = False                       # verified before, and time for a later check (or it does not hold any more, and nothing is open)
    evidence: tuple = ()                    # the last few answers, and those its state rests on however old they are
    times: int = 0                          # questions right without help since the last that was not, the same one again included


def _tally(rec: Record, kc: str) -> dict:
    return rec.skills.get(kc) or tally.empty()


@lru_cache(maxsize=None)
def _rests_on(kc: str) -> frozenset:
    """The skills that need this one, directly or not (the catalog's prerequisites)."""
    out, kcs = {kc}, catalog.kcs()
    while more := {k for k, v in kcs.items() if k not in out and out & set(v["prerequisite_ids"])}:
        out |= more
    return frozenset(out - {kc})


def _settled(rec: Record, kc: str) -> bool:
    """Is a need the starting point found in one of Unit 1's basics over? One of its short questions
    was right at the first try without a hint, or all of them were done, or later skills that rest on
    it were right on one's own in lessons. A question put right after a miss ends nothing by itself.
    "All" are those there still are: one that was withdrawn cannot be done, and none left settles nothing."""
    keys = next_rules.load()["foundations"].get(kc) or ()
    if not keys:
        return False
    own = [rec.done.get(k) for k in keys]
    left = [rec.done.get(k) for k in keys if k not in rec.barred or rec.done.get(k)]
    later = sum(bool(_tally(rec, k)["right"]) for k in _rests_on(kc))
    return ("independent" in own or bool(left) and all(h not in (None, "skipped") for h in left)
            or later >= next_rules.limit("later_skills_settle"))


def _expired(j: Mapping) -> bool:
    """Was it verified, and are the answers for it only too old now? Then it is time to look again,
    like a later check that is due. A miss since is no matter of time: that is a follow-up."""
    return j.get("result") == "needs_check" and list(j.get("codes") or ()) == ["recheck_due"]


def skills(rec: Record) -> dict[str, Skill]:
    """Every skill in one state. Lesson answers speak before the starting point's: those were
    predictions on a diagram, and they came first. Practice that cannot score a skill (Unit 1's
    short questions) ends a need without showing anything (`_settled`): `practised`. What is open
    speaks before a verified skill: it began after the rubric's word, which had ended what was open
    before (tally.settle). Right without help several times in a row on what was seen before proves
    nothing either, but it is no need any more: a new question is due, and with none left it is `practised`."""
    table = {} if isinstance(rec.found, str) else rec.found.table
    easier = next_rules.limit("misses_before_easier")
    out = {}
    for kc in SKILLS:
        t, j = _tally(rec, kc), rec.judged.get(kc) or {}
        f, right = follow_ups.read(kc, t["open"]), t["right"]
        kw = dict(right=min(len(right), len({r["instance"] for r in right})), helped=t["helped"], wrong=t["wrong"]["n"],
                  where=frozenset(r["op"] for r in right if r["op"]), follow=f, times=t["row"]["n"],
                  due=(j.get("retention") or {}).get("status") == "due" or _expired(j) or f is None and j.get("result") == "needs_check",
                  evidence=tuple(sorted({*t["recent"], *(f.rests_on if f else (r["seq"] for r in right))})))
        c = table.get(kc) or {}
        missed = c.get("wrong", 0) + c.get("unsure", 0)
        if f is not None:
            state, basis = "need" if f.misses >= easier else "open", "lesson"
        elif j.get("result") == "verified":
            state, basis = "checked", "lesson"
        elif right:
            state, basis = "shown", "lesson"
        elif c.get("group") == "needs_practice" or (c.get("group") == "worth_checking" and missed):
            enough = t["row"]["n"] >= next_rules.limit("right_alone_before_a_check")
            state = ("practised" if _settled(rec, kc) or enough and not _new(rec, kc) else
                     "need" if c["group"] == "needs_practice" and not enough else "uncertain")
            basis = "placement"
        elif c.get("group") == "demonstrated":
            state, basis = "shown", "placement"
        else:
            state, basis = "unknown", "lesson" if t["answers"] else "placement" if c else None
        out[kc] = Skill(kc, state, basis, **kw)
    return out


def strong(table: Mapping[str, Skill]) -> bool:
    """Enough shown on one's own, and nothing that clearly needs practice."""
    return (sum(s.state in ("shown", "checked") for s in table.values()) >= next_rules.limit("strong_skills")
            and not any(s.state == "need" for s in table.values()))


def _often(s: Skill) -> bool:
    """Right on one's own in as many kinds of question as it takes to leave a unit."""
    return s.state == "checked" or s.right >= min(next_rules.limit("right_alone_to_leave"), kinds(s.kc))


def _no_way_to_check(rec: Record, s: Skill, table: Mapping[str, Skill]) -> bool:
    """Is a skill open only because the bank has no new question left for it (TA6.6 section 7)? It was
    right again since on a question like it. That proves nothing, so it stays open for a later review;
    the learner is not kept in the unit for what we cannot ask, however many mistakes there were."""
    return bool(s.follow and s.follow.again) and checks(rec, s.follow, table)[1] == "no_new_question"


def ready(rec: Record, unit: str, table: Mapping[str, Skill]) -> bool:
    """May Mira suggest leaving this unit? Every main skill was right on one's own in lesson
    questions of different kinds, in whichever unit, more than one of all these questions was this
    unit's own, and nothing of the unit is open that a new question could still check. Five right
    answers on one kind of question show one thing once. A skill the bank asks about in fewer kinds
    than that needs those, and one it has no new question left for is kept for later."""
    u, ops = next_rules.load()["units"][unit], UNIT[unit][1].ops
    here = {i for t in rec.skills.values() for op in ops for i in t["alone"].get(op, ())}
    if len(here) < next_rules.limit("right_alone_to_leave"):
        return False
    if not all(_no_way_to_check(rec, table[kc], table) or (table[kc].state != "need" and _often(table[kc])) for kc in u["core"]):
        return False
    return not any(s.follow and checks(rec, s.follow, table)[0] for s in (table[kc] for kc in [*u["core"], *u["also"]]))


# ── which question ─────────────────────────────────────────────────────────────

def _recent(rec: Record, base: str) -> bool:
    """Was this very piece of code explained less than a day ago?"""
    hours = timedelta(hours=next_rules.limit("taught_hours"))
    return any(follow_ups.base(f) == base and rec.at - at < hours for f, at in rec.taught.items())


def told(rec: Record, kc: str) -> bool:
    """Did the learner read what the profile says about this skill in the last day? An answer
    now would not be one without help."""
    at = rec.told.get(kc)
    return at is not None and rec.at - at < timedelta(hours=next_rules.limit("taught_hours"))


def _new(rec: Record, kc: str, op: str | None = None) -> list[dict]:
    """The questions about a skill nobody has shown this learner, in a unit they may open. What is
    reserved for a later check stays reserved. `op`: where the skill was missed."""
    return [f for f in (*forms(), *boards()) if f["skill"] == kc and not f["reserved"] and not (f["exposures"] & rec.seen)
            and f["unit"] in rec.open_units and _fits(f, op)]


def unseen(rec: Record, kc: str, op: str | None = None) -> list[dict]:
    """... of those, the ones that would be a first look today: nothing about them was just explained."""
    return [] if told(rec, kc) else [f for f in _new(rec, kc, op) if not _recent(rec, f["base"])]


def _last_ones(rec: Record, kc: str) -> list[dict]:
    """The check bank's questions about an operation, for a skill whose other questions were all on
    screen. They come last: an operation may still need them (`finishing`)."""
    return [] if told(rec, kc) else [f for f in every() if f["skill"] == kc and check_bank.is_own(f["item"]) and not f["reserved"]
                                     and not (f["exposures"] & rec.seen) and f["unit"] in rec.open_units and not _recent(rec, f["base"])]


def _started(rec: Record, op: str | None) -> bool:
    return (rec.mastery.get(op) or {}).get("attempts", 0) > 0


def _can_read(rec: Record, f: dict, table: Mapping[str, Skill]) -> bool:
    """Are the other skills this question uses in place? Without them a wrong answer says nothing
    about this one, so the idea is looked at in a familiar place first. A diagram question shows its
    whole situation, so there a skill that is only being practised again (`open`) will do."""
    if _started(rec, f["op"]):
        return True
    if f["kind"] == "lab":
        sm = catalog.target_map(f["item"], f["target"])
        return all(table[kc].state in ("shown", "checked", "open") for kc in sm.context)
    also = {kc for _, _, kc in assessment.op_steps(f["op"])} - {f["skill"]}
    return all(table[kc].state in ("shown", "checked") for kc in also)


def _order(f: dict) -> tuple:
    return (curriculum.ALL_UNIT_OPS.index(f["op"]) if f["op"] in curriculum.ALL_UNIT_OPS else 99,
            ("lab", *TYPES).index(f["kind"]), f["build"].get("intra") or 2, f["item"], f["target"])


def _named(f: dict, keys: list[str]) -> int:
    """Where a question stands in a list of the rules file (its length when it is not there)."""
    for n, key in enumerate(keys):
        item, target = next_rules.split_key(key)
        if f["item"] == item and target in (None, f["target"]):
            return n
    return len(keys)


def checks(rec: Record, f: follow_ups.FollowUp, table: Mapping[str, Skill]) -> tuple[list[dict], str | None]:
    """The new questions that would check an open skill now, best first: what the rules file names
    for this mistake, then one that offers the same mistake again, then a place the learner
    knows, then the same kind of step (finding a bug, or not), then one that asks about nothing
    else. With none, why:
      no_new_question   every question that could check it has been on screen
      wait              there is one, and what it asks was explained less than a day ago
      not_yet           there is one, in an operation whose other ideas are not in place"""
    rules = next_rules.load()["follow_up"]
    had = {*f.families, *(follow_ups.base(d["family"]) for d in f.done)}
    was = f.miss_op or f.op
    pool = [x for x in _new(rec, f.skill, was) if x["base"] not in had]
    first = (rules["first"].get(f.skill) or {}).get(was) or []
    if f.needs == follow_ups.TRANSFER:
        first = rules["transfer"].get(f.skill) or []
        if all(d["op"] == was for d in f.done):            # still to be shown in another operation
            pool = [x for x in pool if x["op"] != was]
    if not pool:
        return [], "no_new_question"
    today = [x for x in pool if x in unseen(rec, f.skill, was)]
    if not today:
        return [], "wait"
    able = [x for x in today if _can_read(rec, x, table)]
    if not able:
        return [], "not_yet"
    hunts = f.step == "locate"
    return sorted(able, key=lambda x: (_named(x, first), not (x["mids"] & set(f.mids)), not _started(rec, x["op"]),
                                       hunts and x["kind"] != "find_bug", x["kind"] == "fill_blank", *_order(x))), None


def _hardest(rec: Record, kc: str, table: Mapping[str, Skill], *, op: str | None = None, unit: str | None = None) -> list[dict]:
    """The new questions about a skill, for a check that no mistake asks for: in the operation it
    was missed in (`op`), one that asks about nothing else, a place where it was not right
    before, the hardest first."""
    return sorted((f for f in unseen(rec, kc) if f["kind"] != "lab" and unit in (None, f["unit"])),
                  key=lambda f: (f["op"] != op, f["kind"] == "fill_blank", f["op"] in table[kc].where,
                                 -(f["build"].get("intra") or 2), -TYPES.index(f["kind"]), *_order(f)))


def _practice(rec: Record, kc: str, *, op: str | None, easy: bool, mid: str | None = None, fresh: bool = False) -> dict | None:
    """An exercise with hints about a skill, as a form with the difficulty to build it at: in the
    operation it was missed in, else in the course's order; a question type the learner has
    reached there, the lower one first, and one whose answer they have not seen when there is.
    `fresh`: such a one before anything else, for who was right on a seen one already.
    `easy`: two blanks, where that still asks this very line; `mid` puts the line in where the
    same mistake is one of its choices."""
    skill = next_rules.load()["foundations"].get(kc) or []
    if not any(f["skill"] == kc and f["op"] == op for f in forms()):       # Unit 1's own short questions
        for key in skill:
            if key not in rec.barred and rec.done.get(key) in (None, "skipped", "missed"):
                q = unit_bank.items()[key]
                return {"item": key, "target": "pick", "skill": kc, "unit": q["unit"], "family": q["family"], "asks": {kc}}
    ranked = []
    for f in forms():
        if (f["skill"] != kc or f["kind"] == "lab" or f["unit"] not in rec.open_units or not _fits(f, op)
                or TYPES.index(f["kind"]) + 1 > rec.levels.get(f["op"], 1)):
            continue
        intra, aimed = f["build"].get("intra") or 2, None
        if easy and f["kind"] == "fill_blank":
            aimed = mid if mid and mid in f["mids"] and level(f["item"], f["target"], 1, mid) == 1 else None
            intra = 1 if aimed or _easy(f["op"], f["target"]) else intra
        if f["kind"] == "fill_blank":
            intra = level(f["item"], f["target"], intra, aimed)
        seen = bool(f["exposures"] & rec.seen)
        ranked.append(((fresh and seen, f["op"] != op, seen, *_order(f)), dict(f, intra=intra, aimed=aimed)))
    return min(ranked, key=lambda x: x[0])[1] if ranked else None


# ── the cards ──────────────────────────────────────────────────────────────────

def item_op(item: str) -> str | None:
    source, a, _ = tasks.parse(item)
    return a if source == "op" else unit_bank.items()[item]["operation"] if source == "ub" else assessment.context_of(item)


def card(kind: str, unit: str, reasons, *, item: str | None = None, target: str | None = None, skill: str | None = None,
         purpose: str | None = None, intra: int | None = None, seed: int | None = None, op: str | None = None,
         about: Skill | None = None, asks=(), **extra) -> dict:
    """One action a learner can start (the module's docstring). Its id says what it is, so the
    same choice has the same id every time the record says the same."""
    source = tasks.parse(item) if item else None
    form = None if source is None else {"lab": "lab", "ck": "lab", "ub": "short"}.get(source[0], source[2])
    op = op or (item_op(item) if item else None)
    parts = (kind, op or unit, SHORT.get(form), target if form == "fill_blank" and kind != "continue" else None,
             item.split(":")[1] if form in ("lab", "short") else None, skill if kind != "continue" else None, intra)
    return {"id": ("cand-" + "-".join(str(x) for x in parts if x not in (None, "")))[:49], "for": kind, "unit": unit,
            "number": UNIT[unit][0], "operation": op, "item": item, "target": target,
            "title": _shown_title(item, op) if item else UNIT[unit][1].title, "format": form, "skill": skill,
            "asks": sorted(asks) or ([skill] if skill else []), "purpose": purpose,
            "help": purpose in ("practice", "review"), "intra": intra, "seed": seed, "reasons": list(dict.fromkeys(reasons)),
            "evidence": list(about.evidence) if about else [], "basis": about.basis if about else None,
            "expect": OBSERVE[kind], **extra}


def handle(card: dict | str | None) -> str | None:
    """What a learner's page calls a card. Its own id names the skill and the line it asks about,
    which a question without hints must not give away before it opens."""
    cid = card["id"] if isinstance(card, dict) else card
    return f"c-{hashlib.sha256(cid.encode()).hexdigest()[:16]}" if cid else None


def _check(f: dict, reasons, about: Skill, *, purpose: str = CHECK, mids=(), harder: bool = False, **extra) -> dict:
    mid = next((m for m in mids if m in f["mids"] and f["kind"] == "fill_blank"), None)
    intra = None if f["kind"] == "lab" else f["build"].get("intra") or (3 if harder else 2)
    if f["kind"] == "fill_blank":
        intra = level(f["item"], f["target"], intra, mid)
    return card("check", f["unit"], reasons, item=f["item"], target=f["target"], skill=f["skill"], intra=intra,
                seed=f["build"].get("seed"), purpose=purpose, about=about, asks=f["asks"], family=f["family"],
                misconception=mid, **extra)


def _practise(rec: Record, s: Skill, reasons, *, op: str | None = None, easy: bool = False, **extra) -> dict | None:
    f = _practice(rec, s.kc, op=op, easy=easy, mid=extra.get("mistake"), fresh=s.follow is None and s.times > 0)
    if f is None:
        return None
    if f.get("aimed"):
        extra["misconception"] = f["aimed"]
    if s.follow and s.follow.item == f["item"]:       # the same kind of question with other values: said as that
        extra["same"] = True
    own = unit_bank.is_own(f["item"])                 # Unit 1's short questions are in no course record
    return card("practice", f["unit"], reasons, item=f["item"], target=f["target"], skill=s.kc, purpose="practice",
                intra=f.get("intra"), about=s, asks=f["asks"], family=f["family"], course=not own, **extra)


def _follow(rec: Record, table: Mapping[str, Skill], s: Skill, just: str | None = None) -> list[dict]:
    """The cards for one open skill, the rule's first. A second miss makes the next exercise
    smaller, once: when that came right, the check is next. With no new question to check it there
    is practice, said to be that, and the skill stays open; when a check only has to wait, one
    exercise that came right without help is enough of it (`again`), and when one is there, two. `just`: the question that has just closed, so that Mira does not speak of
    an older mistake as if it had happened there."""
    f = s.follow
    why = "after_miss" if f.misses else "after_help"
    when = "before" if just is None or f.miss != just else "now" if f.how == "missed" else "fixed"
    again = {"mistake": f.mids[0] if f.mids else None, "step": f.step, "again": list(f.repeated), "when": when}
    purpose = TRANSFER if f.needs == follow_ups.TRANSFER else CHECK
    found, none = checks(rec, f, table)
    found = [x for i, x in enumerate(found) if x["item"] not in {y["item"] for y in found[:i]}][:2]
    out = [_check(x, ["new_place" if purpose == TRANSFER else why], s, purpose=purpose, mids=f.mids, **again) for x in found]
    if f.misses >= next_rules.limit("misses_before_easier") and not f.done and not f.again:
        easier = _practise(rec, s, ["same_again" if f.repeated and f.mids else "need"], op=f.miss_op or f.op, easy=True,
                           cause=next_rules.words()["cause"]["again"], **again)
        return [c for c in (easier, *out[:1]) if c]
    # a check of one's own went right already, or practice came right on its own often enough: what is left is
    # a check, not more practice. Nobody who chooses among these cards can keep a learner in practice
    ready_for_it = f.done or f.again >= (1 if none else next_rules.limit("right_alone_before_a_check"))
    practice = (_practise(rec, s, [none if none == "no_new_question" else why], op=f.miss_op or f.op, **again)
                if none == "no_new_question" or not ready_for_it else None)
    if none in ("wait", "not_yet"):
        out.append(card("review", OP_UNIT.get(f.op) or next_rules.load()["home"][s.kc], [none], skill=s.kc, about=s, **again))
    return [c for c in (*out, practice) if c]


def _onward(c: dict) -> bool:
    """Does a card take the learner on? Something kept for later, or practice that can check
    nothing any more, waits behind the rest."""
    return c["for"] != "review" and "no_new_question" not in c["reasons"]


def next_unit(rec: Record, table: Mapping[str, Skill], after: str | None = None, *, undone: bool = True) -> str | None:
    """The next thing nobody looked at: the learner's own unit while it is not done, else the
    first one after it, else the first of all, that the course has not finished and whose main
    skills were not each right often enough. What the starting point showed is a reason to begin
    with a check there, not to pass a unit over. With none of those left, a unit that still has an
    operation to do (`undone`): a learner who went on when the main ideas were in place comes back to it.
    Out of order: a unit that rests on ideas nobody has seen from them yet waits behind the first one they left out."""
    ids = [u.id for u in curriculum.UNITS if u.id in rec.open_units]

    def left(u: str) -> bool:
        return not (curriculum.unit_mastered(UNIT[u][1], rec.mastery)
                    or all(table[kc].state in ("shown", "checked") and _often(table[kc])
                           for kc in next_rules.load()["units"][u]["core"]))
    if after in ids:
        ids = ids[ids.index(after) + 1:] + ids[:ids.index(after)]
    elif rec.unit in ids:
        ids = ids[ids.index(rec.unit):] + ids[:ids.index(rec.unit)]
    on = next((u for u in ids if left(u)), None)
    if on is not None and on != rec.unit and not fair_start(on, table):      # the unit they chose stays theirs
        on = next(u.id for u in curriculum.UNITS if u.id in ids and left(u.id))
    return (on
            or (next((u for u in ids if not curriculum.unit_mastered(UNIT[u][1], rec.mastery)), None) if undone else None))


def begin(rec: Record, table: Mapping[str, Skill], unit: str, reason: str = "start_unit", kind: str = "continue", **extra) -> dict:
    """A unit's own next question, as its lesson would open."""
    op = rec.next_op.get(unit) or UNIT[unit][1].ops[0]
    item = f"op:{op}:{TYPES[rec.levels.get(op, 1) - 1]}"
    here = [f for f in forms() if f["item"] == item and f["build"].get("intra", 2) == 2]
    core = next_rules.load()["units"][unit]["core"]
    f = min(here, key=lambda f: (f["skill"] not in core, table[f["skill"]].state in ("shown", "checked"), _order(f)))
    return card(kind, unit, [reason], item=item, target=f["target"], skill=f["skill"], purpose="practice", intra=2, op=op,
                about=table[f["skill"]], asks={x["skill"] for x in here}, course=True, **extra)


def _why_first(table: Mapping[str, Skill], s: Skill) -> list[str]:
    """Why a check may come before any lesson. "Your earlier answers were right" is said of a skill
    that was shown, never of one that was missed or not looked at."""
    return ["strong"] if strong(table) and s.state in ("shown", "checked") else ["uncertain"]


def quick(rec: Record, unit: str, table: Mapping[str, Skill] | None = None) -> dict | None:
    """One new question without hints about a unit's main ideas, a hard one: for a learner who
    wants to begin where their answers do not speak for them yet, or do already."""
    table = table if table is not None else skills(rec)
    core = next_rules.load()["units"][unit]["core"]
    order = {"uncertain": 0, "unknown": 1, "practised": 1, "shown": 2, "open": 3, "need": 4, "checked": 5}
    best = []
    for kc in core:
        got = _hardest(rec, kc, table, unit=unit)
        if got:
            best.append(((table[kc].state in ("need", "checked"), got[0]["kind"] == "fill_blank", order[table[kc].state],
                          core.index(kc)), got[0]))
    if not best:
        return None
    f = min(best, key=lambda x: x[0])[1]
    s = table[f["skill"]]
    return _check(f, _why_first(table, s), s, harder=True)


def fair_start(unit: str, table: Mapping[str, Skill]) -> bool:
    """Do the answers so far speak for beginning in this unit?"""
    return all(table[kc].state in ("shown", "checked") for kc in next_rules.load()["units"][unit]["needs"])


# ── what an operation still needs to be checked ────────────────────────────────

@lru_cache(maxsize=None)
def shows(op: str) -> tuple[tuple[dict, frozenset], ...]:
    """Every question that can show a part of an operation the way the rubric asks for it
    (assessment.judge_operation), with those parts: a step of it, a boundary case, or the whole."""
    lines = {fam: line for line, fam, _ in assessment.op_steps(op)}
    whole = catalog.load()["items"]["operations"][op]["ordering"]["family"]
    cases = {c["id"]: set(c.get("items") or ()) for c in assessment.rubric()["operations"][op].get("boundary_cases") or ()}
    out = []
    for f in every():
        parts = {("boundary", c) for c, items in cases.items() if f["item"] in items}
        if f["base"] in lines and f["kind"] != "ordering":
            parts.add(("steps", lines[f["base"]]))
        if f["family"] == whole:
            parts.add(WHOLE)
        if parts and not f["reserved"]:
            out.append((f, frozenset(parts)))
    return tuple(out)


def unchecked(rec: Record, op: str) -> set:
    """What the rubric still asks of an operation: {(code, line or case)}. Empty when it is checked, or
    when nobody judged it (the memory ablation reads no judgement)."""
    j = rec.judged.get(f"op:{op}") or {}
    out = set()
    for m in j.get("missing") or ():
        if m["code"] == "steps":
            out |= {("steps", i) for i in m["lines"]}
        elif m["code"] in ("boundary", "end_to_end"):
            out.add((m["code"], m.get("case")))
    return out


WHOLE = ("end_to_end", None)


def step_told(rec: Record, op: str) -> bool:
    """Was a step of this operation helped with, or its skill explained, less than a day ago? The whole
    program answered now would not show the whole on one's own (assessment.judge_operation)."""
    return any(told(rec, kc) or _recent(rec, fam) for _, fam, kc in assessment.op_steps(op))


def wasted(rec: Record, op: str, f: Mapping) -> bool:
    """Would this question be used up for nothing now? It asks for the whole operation, which is still to be
    shown, and a day has not passed since a step of it was explained."""
    return assessment.wholes().get(f["family"]) == op and WHOLE in unchecked(rec, op) and step_told(rec, op)


def finishing(rec: Record, op: str, table: Mapping[str, Skill] | None = None) -> tuple[dict | None, str | None]:
    """One new question without hints that shows most of what a done operation still needs to be
    checked, as a card. None, with why: `checked` (nothing is missing, or nobody judged it),
    `not_done`, `wait` (what it would ask was explained less than a day ago, or belongs to a unit
    that is not open yet) or `no_new_question`."""
    table = table if table is not None else skills(rec)
    if not curriculum.op_mastered(rec.mastery.get(op)) or OP_UNIT[op] not in rec.open_units:
        return None, "not_done"
    left = unchecked(rec, op)
    if not left:
        return None, "checked"
    new = [(f, parts & left) for f, parts in shows(op) if parts & left and not (f["exposures"] & rec.seen)]
    if not new:
        return None, "no_new_question"
    able = [(f, parts) for f, parts in new if f["unit"] in rec.open_units and not told(rec, f["skill"]) and not _recent(rec, f["base"])
            and not wasted(rec, op, f)]
    if not able:
        return None, "wait"
    f, _ = min(able, key=lambda x: (-len(x[1]), WHOLE in x[1], x[0]["kind"] == "fill_blank",
                                    not check_bank.is_own(x[0]["item"]), *_order(x[0])))
    before = (rec.judged.get(f"op:{op}") or {}).get("result") == "needs_check"
    f = dict(f, unit=OP_UNIT[op])                     # a step that operations share may be asked about on another one's program
    return _check(f, ["check_again" if before else "not_checked"], table[f["skill"]], op=op, exact=True), None


def _missing(rec: Record, kc: str, table: Mapping[str, Skill]) -> dict | None:
    """The new question that shows most of what the rubric still asks of a skill, or none."""
    j = rec.judged.get(kc) or {}
    left, have = {m["code"] for m in j.get("missing") or ()}, j.get("coverage") or {}
    home = assessment.rubric()["skills"][kc].get("home_contexts") or ()

    def helps(f: dict) -> int:
        return (("need_families" in left and f["family"] not in (have.get("families") or ()))
                + ("need_facets" in left and f["facet"] not in (have.get("facets") or ()))
                + ("need_transfer" in left and f["op"] not in home)
                + bool(left - {"need_families", "need_facets", "need_transfer"}))
    for pool in (unseen(rec, kc), _last_ones(rec, kc)):
        new = [f for f in pool if helps(f) and _can_read(rec, f, table)]
        if new:
            return min(new, key=lambda f: (-helps(f), not check_bank.is_own(f["item"]), *_order(f)))
    return None


def basic_check(rec: Record, kc: str, table: Mapping[str, Skill]) -> dict | None:
    """One new question without hints about a basic that no operation shows on its own, for who missed
    it at the start or worked on it since: the one that shows most of what the rubric still asks. What
    needs practice, and what a mistake left open, comes by its own way first."""
    s, missed = table[kc], _weak_at_start(rec, kc)
    practised = any(rec.done.get(k) not in (None, "skipped") for k in next_rules.load()["foundations"].get(kc) or ())
    left = (rec.judged.get(kc) or {}).get("missing")
    if s.follow or s.state in ("need", "open", "uncertain", "checked") or not left or not (missed or practised or _tally(rec, kc)["answers"]):
        return None
    f = _missing(rec, kc, table)
    return _check(f, ["basic"], s) if f else None


def unit_checks(rec: Record, unit: str, table: Mapping[str, Skill]) -> list[dict]:
    """Those cards for a unit's operations, the one with the least left first, then the basics it is
    the home of. Nothing of a unit is checked this way before one of its operations is done: a lesson
    begins with the operations, not with a row of checks."""
    ops = UNIT[unit][1].ops
    got = [(op, finishing(rec, op, table)[0]) for op in ops]
    cards = [c for _, c in sorted((x for x in got if x[1]), key=lambda x: len(unchecked(rec, x[0])))]
    if any(curriculum.op_mastered(rec.mastery.get(op)) for op in ops):
        home = next_rules.load()["home"]
        cards += [c for kc in check_bank.basics() if home[kc] == unit and (c := basic_check(rec, kc, table))]
    return cards


# ── on the map ─────────────────────────────────────────────────────────────────

# Open skills are met in this order: what went wrong before what only had help on the way (one hint
# marks every later line of its question), more misses first, then the course's own order.

def _only_again(s: Skill, got: list[dict]) -> bool:
    """It came right with help, nothing went wrong, and no new question can check it now: more
    practice on it can wait for a skill that has one."""
    return bool(s.follow) and not s.follow.misses and not any(c["for"] == "check" for c in got)


def _look(rec: Record, table: Mapping[str, Skill], s: Skill, able: bool, start=None) -> list[dict]:
    """A skill the starting point's answers leave open, by what they missed: practice for a need,
    one question without hints first for someone who showed most of the rest, or who has practised it.
    Who practised it is not sent to practise again while that question has to wait."""
    op = placement_report.missed_in(rec.found, s.kc)
    code, cause = ((start.code, start.cause) if start is not None and start.skill == s.kc      # as the profile says it
                   else placement_report.cause(rec.found, s.kc))
    need = s.state == "need"
    practice = _practise(rec, s, ["need" if need else "uncertain"], op=op, easy=need and not able, cause=cause, said=code)
    got = [] if need else _hardest(rec, s.kc, table, op=op)
    check = _check(got[0], ["uncertain"], s, cause=cause, said=code) if got else None
    if s.times >= next_rules.limit("right_alone_before_a_check"):
        practice = None
    return [c for c in ((check, practice) if able else (practice, check)) if c]


def _weak_at_start(rec: Record, kc: str) -> bool:
    """Did the starting point's answers miss this skill? Its later review comes first: the profile
    shows this very skill, then and now."""
    first = ({} if isinstance(rec.found, str) else rec.found.table).get(kc) or {}
    return bool(first.get("group") == "needs_practice" or first.get("wrong", 0) + first.get("unsure", 0))


def _due(rec: Record, table: Mapping[str, Skill], s: Skill) -> dict | None:
    """A skill that was verified, and it is time to see whether it is still there: the question
    reserved for it, else any new one, the check bank's last of all. Who did every lesson has seen
    all of the lessons' own. When it does not hold any more for another reason than time (a part that
    went wrong and was put right elsewhere, an answer taken out), one that shows what is missing."""
    j = rec.judged.get(s.kc) or {}
    if j.get("result") == "needs_check" and not _expired(j):
        f = _missing(rec, s.kc, table)
        return _check(f, ["check_again"], s) if f else None
    kept = [f for f in forms() if f["skill"] == s.kc and f["reserved"] and not (f["exposures"] & rec.seen)]
    if kept and not told(rec, s.kc):
        return _check(kept[0], ["time_to_check"], s, purpose=RETENTION)
    got = _hardest(rec, s.kc, table) or unseen(rec, s.kc) or _last_ones(rec, s.kc)
    return _check(got[0], ["time_to_check"], s) if got else None


def on_map(rec: Record) -> list[dict]:
    """What the learning map may suggest, Group A's choice first. Empty: nothing is on record
    yet (the map offers the starting-point questions), or nothing is left."""
    table = skills(rec)
    lesson = bool(rec.unit) or any(s.basis == "lesson" for s in table.values())
    if not lesson and isinstance(rec.found, str):
        return []
    able, cards = strong(table), []
    start = placement_report.start(rec.found) if not lesson else None      # the place the profile names
    named = start.skill if start else None
    rank = {kc: (kc != named, SKILLS.index(kc)) for kc in SKILLS}
    for state in ("need", "open", "uncertain"):
        got = [(s, _follow(rec, table, s) if s.follow else _look(rec, table, s, able, start)) for s in table.values()
               if s.state == state and not _no_way_to_check(rec, s, table)]      # practised to the end: it stays open, and the map goes on
        for s, cs in sorted(got, key=lambda x: (_only_again(*x), -x[0].follow.misses if x[0].follow else 0, rank[x[0].kc])):
            cards += cs
    cards += [c for s in sorted(table.values(), key=lambda s: not _weak_at_start(rec, s.kc)) if s.due and (c := _due(rec, table, s))]
    unit = start.unit if start and named is None and start.unit in rec.open_units else next_unit(rec, table)
    if unit is not None:
        on = unit == rec.unit
        go, check = begin(rec, table, unit, "next_in_unit" if on else "start_unit"), quick(rec, unit, table) if able else None
        done = rec.unit is not None and curriculum.unit_mastered(UNIT[rec.unit][1], rec.mastery)
        cards += [c for c in ((go, check) if on or done else (check, go)) if c]      # from a unit that is done, the next one as it is
    near = rec.unit or unit                           # what is done and not checked waits behind the next unit
    cards += [c for u in sorted(rec.open_units, key=lambda u: u != near) for c in unit_checks(rec, u, table)]
    if unit is not None and unit == rec.unit:         # they chose this unit: they are met there first
        cards.sort(key=lambda c: c["unit"] != unit)
    cards.sort(key=lambda c: not _onward(c))
    return _distinct(cards)


def _distinct(cards: list[dict], keep: str | None = None) -> list[dict]:
    """Each card once, and a limited number of them. `keep`: the one that is on the list however many
    come before it."""
    out: dict[str, dict] = {}
    for c in cards:
        out.setdefault(c["id"], c)
    most = next_rules.limit("cards")
    short = list(out.values())[:most]
    if keep in out and all(c["id"] != keep for c in short):
        short[-1] = out[keep]
    return short


# ── in a lesson ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Lesson:
    """Where a lesson stands when something is to come next. `finished`: its closed questions,
    {purpose, how, instance, extra}; `extra`: {for, skill} when it was one Mira put in between
    the course's own."""
    unit: str
    run: str
    course: dict                             # the course's own next question, as a card (`of_course`)
    others: tuple = ()                       # its other questions in play, as cards
    finished: tuple = ()
    said_ready: bool = False                 # Mira has already said the next unit is worth a look
    said_enough: bool = False                # ... and that this kind of question came right many times


def of_course(item: str, unit: str, table: Mapping[str, Skill], *, purpose: str, intra: int | None, reasons=("next_in_unit",)) -> dict:
    """One of the course's own questions as a card."""
    here = {f["skill"] for f in forms() if f["item"] == item and f["build"].get("intra", intra) == intra}
    return card("continue", unit, reasons, item=item, purpose=purpose, intra=intra, asks=here, course=True)


def _extra_ok(here: Lesson, s: Skill) -> str:
    """May Mira put a question about this skill in now? yes | easier (straight after a missed
    check: an exercise with hints) | no. A lesson is not a string of checks: one at a time,
    and not more than a few about one idea."""
    row = 0
    for f in reversed(here.finished):
        if not f.get("extra"):
            break
        row += 1
    many = sum(1 for f in here.finished if (f.get("extra") or {}).get("skill") == s.kc)
    if many >= next_rules.limit("checks_per_skill_in_a_lesson"):
        return "no"
    if row < next_rules.limit("checks_in_a_row"):
        return "yes"
    last = here.finished[-1]
    return "easier" if last["extra"] == {"for": "check", "skill": s.kc} and last["how"] == "missed" else "no"


def _basics(rec: Record, table: Mapping[str, Skill], here: Lesson) -> list[dict]:
    """Unit 1's own short questions, while the starting point's need for one of its basics is not over
    (`_settled`): the earliest first, a few in a lesson, and none after one was skipped. They come
    before the course's code, which cannot be read without them."""
    r = next_rules.load()
    had = [f for f in here.finished if (f.get("extra") or {}).get("skill") in r["foundations"] and f["extra"]["for"] == "practice"]
    if not here.finished or len(had) >= next_rules.limit("short_questions_in_a_lesson") or any(f["how"] == "skipped" for f in had):
        return []
    for kc in sorted(r["foundations"]):
        s = table[kc]
        if s.state == "need" and s.follow is None and r["home"][kc] == here.unit:
            begun = any(rec.done.get(k) not in (None, "skipped") for k in r["foundations"][kc])
            c = _practise(rec, s, ["one_more" if begun else "need"], cause=placement_report.cause(rec.found, kc)[1])
            return [c] if c and c["format"] == "short" else []
    return []


def in_lesson(rec: Record, here: Lesson) -> list[dict]:
    """What a lesson may do next, Group A's choice first: a basic of Unit 1 that the starting point
    found missing is practised; a skill that is open is looked at again with a new question; a unit
    whose main ideas were each right on one's own may be left; a later check that is due is asked;
    a question on what was right before gives way to a check; else the course goes on. A lesson never begins with a check: one is
    always announced beside the question before it, or on the map. Nor with a question from another
    unit: whoever opens a unit gets that unit first, and hears what is open from another after it."""
    table = skills(rec)
    unit = next_rules.load()["units"][here.unit]
    last = here.finished[-1] if here.finished else {}
    skipped = {f["extra"]["skill"] for f in here.finished if f.get("extra") and f["how"] == "skipped"}
    mine = [s for s in table.values() if s.follow and (s.follow.run == here.run or s.kc in unit["core"] or s.kc in unit["also"])]
    open_ = {s.kc: _follow(rec, table, s, last.get("instance")) for s in mine}
    mine.sort(key=lambda s: (s.follow.instance != last.get("instance"), _only_again(s, open_[s.kc]), -s.follow.misses, SKILLS.index(s.kc)))
    now, later = [], []
    for s in mine:
        if s.follow.skipped or s.kc in skipped:
            later.append(card("review", here.unit, ["you_skipped"], skill=s.kc, about=s))
            continue
        may = _extra_ok(here, s)
        got = [c for c in open_[s.kc]
               if may == "yes" or c["for"] == "review" or (may == "easier" and c["for"] == "practice")]
        now += [c for c in got if _onward(c)]
        later += [c for c in got if not _onward(c)]
    complete = curriculum.unit_mastered(UNIT[here.unit][1], rec.mastery)
    on, leave = next_unit(rec, table, after=here.unit, undone=complete), []
    if here.finished and on is not None and (complete or ready(rec, here.unit, table)):
        leave = [dict(begin(rec, table, on, "unit_done" if complete else "unit_ready", "move_on"), id=f"cand-move_on-{on}",
                      kept=sorted(kc for kc in unit["core"] if table[kc].follow))]
    more = _instead_of_more(rec, table, here) if not (last or {}).get("extra") else []
    due = _in_time(rec, table, here, skipped)
    left = [c for c in unit_checks(rec, here.unit, table) if _extra_ok(here, table[c["skill"]]) == "yes" and c["skill"] not in skipped]
    course = _said_enough(rec, table, here)
    if complete and leave:
        # The unit is done: the next one is the way on, however often a learner stays for more. The
        # course's own questions only repeat what was done, so nobody is sent there; staying is a button.
        first = [*_basics(rec, table, here), *now, *leave, *due, *left]
        cards = [*first, *(c for c in more if c["for"] == "check"), *later, *_try_one(rec, table, here, last)]
        return _distinct(cards, keep=leave[0]["id"])
    if complete and here.finished:                    # every unit is: the lesson ends here, and the map says what is left
        return _distinct([*now, *due, *left, dict(here.course, reasons=["all_done"]), *later], keep=course["id"])
    first = [*_basics(rec, table, here), *now, *([] if here.said_ready else leave), *due, *left, *more, course]
    # what is kept for later is said once, right after the question that left it open
    just = [c for c in later if c["for"] == "review" and (table[c["skill"]].follow.instance == last.get("instance")
                                                          or (last.get("extra") or {}).get("skill") == c["skill"])]
    if just and first[0]["for"] == "continue":
        first.insert(0, just[0])
    cards = [*first, *later, *leave, *_try_one(rec, table, here, last), *here.others]
    if not here.finished:                             # no page has said anything yet: they get the unit they opened
        if course["unit"] != here.unit:               # of a unit that is done, the course would go over another one
            course = begin(rec, table, here.unit, "next_in_unit")
            cards.append(course)
        cards = [c for c in cards if c["for"] in ("continue", "practice") and c["unit"] == here.unit]
        cards.sort(key=lambda c: c["id"] != course["id"] or first[0]["for"] == "practice" and first[0]["unit"] == here.unit)
    return _distinct(cards, keep=course["id"])       # going on with the unit is always a way on, and the only one no page has to announce


def _in_time(rec: Record, table: Mapping[str, Skill], here: Lesson, skipped: set) -> list[dict]:
    """The later check that is due, for who comes back to an open lesson after a week: the map would send
    them on with the lesson, and the profile says that it is time. One at a time, of what this unit
    is about and of what was weak at the start; the rest is on the map."""
    unit = next_rules.load()["units"][here.unit]
    for s in sorted(table.values(), key=lambda s: not _weak_at_start(rec, s.kc)):
        if (s.due and s.kc not in skipped and (s.kc in (*unit["core"], *unit["also"]) or _weak_at_start(rec, s.kc))
                and _extra_ok(here, s) == "yes" and (c := _due(rec, table, s))):
            return [c]
    return []


def _said_enough(rec: Record, table: Mapping[str, Skill], here: Lesson) -> dict:
    """The course's next question. When it only asks again what was right many times in a row, the
    learner hears that once in a lesson, with the other ways on; going on stays their choice. Not
    when a check would have come here and only waits for its turn."""
    asks, most = here.course["asks"], next_rules.limit("same_again_before_a_word")
    if (not here.said_enough and asks and all(table[kc].times >= most for kc in asks)
            and not _instead_of_more(rec, table, here, in_turn=False)):
        return dict(here.course, reasons=["right_many_times", *here.course["reasons"]])
    return here.course


def _instead_of_more(rec: Record, table: Mapping[str, Skill], here: Lesson, *, in_turn: bool = True) -> list[dict]:
    """The course's next question asks only about what was right without help more than once in a
    row, the same question again included: one new question without hints says more than more of
    the same. Right answers to one kind of question never add up to anything else."""
    asks = here.course["asks"]
    enough = next_rules.limit("right_alone_before_a_check")
    if not asks or any(table[kc].state not in ("shown", "checked", "uncertain") or max(table[kc].right, table[kc].times) < enough for kc in asks):
        return []
    core = next_rules.load()["units"][here.unit]["core"]
    for kc in sorted({*core, *asks}, key=lambda k: (table[k].right, SKILLS.index(k))):
        s = table[kc]
        if s.state != "shown" and not (s.state == "unknown" and kc in core) and not (s.state == "uncertain" and s.times >= enough):
            continue
        if in_turn and _extra_ok(here, s) != "yes":
            continue
        for f in _hardest(rec, kc, table):
            if _can_read(rec, f, table) and (f["unit"] == here.unit or f["op"] not in s.where):
                new = bool(s.where) and f["op"] not in s.where
                why = "more_than_again" if not new else "new_kind" if _started(rec, f["op"]) else "new_place"
                return [_check(f, [why], s, purpose=TRANSFER if new else CHECK)]
    return []


def _try_one(rec: Record, table: Mapping[str, Skill], here: Lesson, last: Mapping) -> list[dict]:
    """A check that stays beside the course's own question, for a learner who has shown something:
    it is offered, never first."""
    if not here.finished or last.get("extra"):
        return []
    c = quick(rec, here.unit, table)
    if c is None or not (strong(table) or table[c["skill"]].state in ("shown", "uncertain")):
        return []
    f = next(x for x in forms() if x["item"] == c["item"] and x["target"] == c["target"] and x["skill"] == c["skill"])
    return [c] if _can_read(rec, f, table) and _extra_ok(here, table[c["skill"]]) == "yes" else []


def instead(card: dict) -> str:
    """The button beside a choice. A check says which operation it is about; one of the basics stands in none."""
    w, item = next_rules.words()["instead"], card["item"]
    if card["for"] != "check":
        return w[card["for"]]
    basic = check_bank.is_own(item) and check_bank.items()[item]["shows"].get("skill")
    return w["check:basic"] if basic or not card["operation"] else w["check"].format(operation=TEMPLATES[card["operation"]]["title"])


def alternative(cards: list[dict], chosen: dict) -> dict | None:
    """The other way on that stays beside a choice: a check for who is given practice, practice
    or the course's own question for who is given a check. Beside a question about one skill it is
    about that same skill, as the words over both buttons are. Nothing stands beside a skill that is
    kept for later: there is no check on it now."""
    want = {"check": ("continue", "practice"), "practice": ("check", "continue"), "continue": ("check",),
            "review": (), "move_on": ("check",)}[chosen["for"]]
    skill = chosen["skill"] if chosen["for"] in ("check", "practice") else None
    for kind in want:
        for c in cards:
            if (c["for"] == kind and c["id"] != chosen["id"] and c["item"] != chosen["item"] and _onward(c)
                    and (skill is None or kind == "continue" or c["skill"] == skill)):
                return c
    return None


# ── the words ──────────────────────────────────────────────────────────────────

def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def names(kcs) -> str:
    out = [next_rules.skill_words(kc)["name"] for kc in kcs]
    out = [n if i == 0 else n[:1].lower() + n[1:] for i, n in enumerate(out)]
    return out[0] if len(out) == 1 else f"{', '.join(out[:-1])} and {out[-1]}" if out else ""


def remaining(rec: Record, unit: str, table: Mapping[str, Skill] | None = None) -> dict:
    """What is not known about a unit's main skills: still open, not looked at, and those the
    questions there are could never check (assessment.bank_gaps). Never a word about what is."""
    table = table if table is not None else skills(rec)
    core = next_rules.load()["units"][unit]["core"]
    return {"open": [kc for kc in core if table[kc].state in ("need", "open", "uncertain")],
            "not_seen": [kc for kc in core if table[kc].state in ("unknown", "practised")],
            "no_questions": [kc for kc in core if table[kc].state != "checked" and assessment.bank_gaps(kc)]}


def remaining_text(left: dict) -> list[str]:
    w = next_rules.words()["remaining"]
    return [w[k].format(names=names(left[part])) for k, part in (("open_check", "open"), ("not_seen", "not_seen"),
                                                                ("no_questions", "no_questions")) if left[part]]


def reason_text(c: dict, code: str | None = None, from_unit: str | None = None) -> str:
    """Why, in a sentence the learner reads. Made from the card alone: a planner names one of its
    reasons and never writes a word of it."""
    w = next_rules.words()
    code = code or c["reasons"][0]
    about = next_rules.skill_words(c["skill"])["about"] if c.get("skill") else ""
    activity = w["activity"].get(c["for"], w["activity"]["continue"]).format(title=c["title"])
    fill = {"about": about, "About": _cap(about), "activity": activity, "activity_cap": _cap(activity), "number": c["number"]}
    if c.get("operation"):
        fill["operation"] = baseline.op_title(c["operation"])
    m = c.get("mistake")
    mistake = w["mistake"][m] if m else w["missed"].get(c.get("step") or "", "")
    if mistake:                                       # when it happened, then what
        mistake = f"{w['when'][c.get('when') or 'before']} {mistake}"
    kept = c.get("kept") or []
    later = w["later"]["some"].format(names=names(kept)[:1].lower() + names(kept)[1:]) if kept else w["later"]["none"]
    cause = (c.get("cause") or w["cause"]["unclear"]).format(**fill)
    way = ("same" if c.get("same") else "whole" if code == "same_again" and c["intra"] != 1
           else "skill" if code == "check_again" and not c.get("exact") else None)
    say = w["reason"].get(f"{code}:{c['for']}:{way}") or w["reason"].get(f"{code}:{c['for']}") or w["reason"][code]
    text = say.format(**fill, mistake=mistake, later=later, cause=cause,
                                    from_number=UNIT[from_unit][0] if from_unit else "")
    return " ".join(text.split())


def note(c: dict) -> str | None:
    w = next_rules.words()["note"]
    if c["for"] == "check":
        return w["check"]
    return w["foundation"] if c["format"] == "short" else w["practice"]


def says(s: Skill | None) -> str | None:
    """What a reason rests on, counted: for the teacher, never for the learner."""
    if s is None:
        return None
    return (f"{s.kc}: {s.state}" + (f" ({s.basis})" if s.basis else "") + f"; on their own {s.right}, with help {s.helped}, "
            f"missed {s.wrong}")


def serves(c: dict, item_key: str, purpose: str, targets, intra: int | None, step: int | None = None) -> str | None:
    """Is this the exercise the card promised? None when it is; else what differs: the item, the
    purpose (what help it allows, what it counts for), the difficulty, or the skill it asks."""
    if item_key != c["item"]:
        return "item"
    if purpose != c["purpose"]:
        return "purpose"
    if c["intra"] is not None and intra != c["intra"]:
        return "difficulty"
    if c.get("exact") and c["target"] not in targets:       # one step of an operation, not any that asks for the same skill
        return "step"
    if c["skill"] is None or c["format"] == "short":
        return None
    kcs = {sm.kc for t in targets if (sm := catalog.target_map(item_key, t, step=step)) is not None}
    return None if c["skill"] in kcs else "skill"


PUBLIC = ("id", "for", "unit", "operation", "title", "format", "skill", "asks", "help", "intra", "reasons", "expect")


def public(c: dict) -> dict:
    """A card as a planner sees it: no fact numbers, nothing about how it is built."""
    return {k: c[k] for k in PUBLIC if c.get(k) not in (None, [], ())}

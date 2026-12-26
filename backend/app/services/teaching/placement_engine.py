"""What comes next while a learner finds a starting point, and how it ends (TA6.6 Phase B).

Pure: an attempt's log, a bank (placement_bank) and a rules file go in, and the next
question, an exit or the outcome comes out. No database, no clock, no model, no chance:
the same log under the same versions gives the same answer, for every group.

The teaching choices are data (app/data/teaching/placement_rules.v1.json, `pr1`): which
question comes when, how many, when to stop early, what counts as help and how answers
are grouped. This module only knows how to read them, so a teacher's decision changes a
file and never this code. `check` says what is wrong with a rules file.

A log entry is one question of the attempt, in the order asked:
  {step, item, instance, outcome, assisted, seen_before, withdrawn}
  instance      which showing of the question it was (this module never looks at it)
  outcome       the first answer: correct | wrong | unsure | skipped, four different things,
                never merged and never changed afterwards
  assisted      the example was watched first and the rules count it as help on this one
  seen_before   the learner had this question before, outside this attempt
  withdrawn     the question was found faulty (assessment.invalidate). It was asked all the
                same: it keeps its place, uses up its part of the limits and is not asked
                again. Its answer says nothing: no condition, early stop, group or count reads
                it. Where the rules look, it is a question without an answer (`skipped`).
A question left open when the attempt ended is not in the log (`left_open` of the outcome).
`barred` names every question of which a showing was withdrawn for this learner: here, or
where the log does not show it (cut off before an answer, an earlier attempt, a practice
plan). None of them is asked (again). A step not asked yet takes the next question it has.
With none left it has no answer, which the rules read as they read a question withdrawn after
its answer (`skipped`).

Exits (`EXITS`), each said once:
  complete              the route has nothing left to ask
  limit_reached         something was still worth asking, but the extra questions are used up
  missing_prerequisite  stopped early, or a unit was left out: a skill the rest builds on
                        needs practice first (`missing`, `start_with`)
  stopped_by_learner    "End the questions" after at least one answer
  chose_unit            a unit was chosen from the map after at least one answer
  skipped               the learner answered nothing, however it ended. An answer that was
                        withdrawn was given: taking it back opens no second attempt
An attempt that is cut off (a restart, a reassignment) has no exit: it is not finished, and
the run's own end says so.

What an outcome is not: a grade, a score, a sample of a skill or a verified skill. Groups
describe the answers of this one attempt, with the number of questions behind each.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

from .. import curriculum
from . import catalog, placement_bank

FILES = {"pr1": "placement_rules.v1.json"}     # every version an open attempt may still have
VERSION = "pr1"                                # what a new attempt gets

COMPLETE, LIMIT, MISSING = "complete", "limit_reached", "missing_prerequisite"
STOPPED, CHOSE_UNIT, SKIPPED = "stopped_by_learner", "chose_unit", "skipped"
EXITS = (COMPLETE, LIMIT, MISSING, STOPPED, CHOSE_UNIT, SKIPPED)
BY_LEARNER = (STOPPED, CHOSE_UNIT, SKIPPED)
OUTCOMES = ("correct", "wrong", "unsure", "skipped")
GROUPS = ("demonstrated", "needs_practice", "worth_checking", "not_assessed")
PARTS = ("first", "more")
BOUNDS = {f"{count}_{side}" for count in ("answered", "right", "alone", "not_right")
          for side in ("at_least", "at_most")}


class RulesError(RuntimeError):
    pass


@dataclass(frozen=True)
class Ask:
    """The next question, and the step of the route it answers."""
    step: str
    item: str
    part: str
    why: str


@dataclass(frozen=True)
class Exit:
    reason: str
    rule: str | None = None                    # the early stop that fired
    missing: tuple[str, ...] = ()              # the skills to practise first
    why: str = ""


@dataclass
class Reading:
    """One attempt's log, read under one set of rules."""
    rules: dict
    bank: dict
    log: list[dict]
    barred: frozenset = frozenset()
    steps: dict = field(init=False)
    by_step: dict = field(init=False)
    asked: set = field(init=False)
    skills: dict = field(init=False)

    def __post_init__(self):
        self.steps = {s["id"]: s for s in self.rules["route"]}
        self.by_step = {e["step"]: e for e in self.log}
        self.asked = {e["item"] for e in self.log}
        self.skills = tally(self.rules, self.bank, self.log, by="skill")

    @property
    def answered(self) -> int:
        return sum(counts(e) for e in self.log)

    def group(self, skill: str) -> str:
        return (self.skills.get(skill) or {}).get("group", "not_assessed")


# ── one question of the log ────────────────────────────────────────────────────

def given(e: dict) -> bool:
    """Did the learner answer it? An answer that was withdrawn was given."""
    return e["outcome"] != "skipped"


def counts(e: dict) -> bool:
    """Is there an answer that still says something?"""
    return given(e) and not e.get("withdrawn")


def says(e: dict) -> str:
    """What the rules may read of it: the first answer, or `skipped` when none counts."""
    return e["outcome"] if counts(e) else "skipped"


# ── the files ──────────────────────────────────────────────────────────────────

def known(version: str | None) -> bool:
    return version in FILES


@lru_cache(maxsize=8)
def _read(name: str) -> dict:
    return json.loads((placement_bank.DATA / name).read_text(encoding="utf-8"))


def load(version: str = VERSION) -> dict:
    if not known(version):
        raise RulesError(f"Unknown placement rules {version!r}.")
    data = _read(FILES[version])
    if data.get("version") != version:
        raise RulesError(f"{FILES[version]} says it is {data.get('version')!r}, not {version!r}.")
    return data


def most(rules: dict) -> int:
    return rules["size"]["first"] + rules["size"]["more"]


# ── grouping ───────────────────────────────────────────────────────────────────

def _key(item: dict, by: str) -> str:
    return item["skill"] if by == "skill" else f"{item['skill']}.{item['action']}"


def _alone(e: dict) -> bool:
    return e["outcome"] == "correct" and not e.get("assisted") and not e.get("seen_before")


def _group_of(rules: dict, counts: dict) -> str:
    for rule in rules["groups"]["rules"]:
        if all(counts[bound.rsplit("_at_", 1)[0]] >= n if bound.endswith("_at_least")
               else counts[bound.rsplit("_at_", 1)[0]] <= n for bound, n in rule["when"].items()):
            return rule["group"]
    raise RulesError("no group fits: the last rule must fit everything")


def _reason(c: dict) -> str:
    """Why a skill is where it is, in one code (the report's words are made from it)."""
    if not c["answered"]:
        return "withdrawn" if c["withdrawn"] else "skipped" if c["skipped"] else "not_asked"
    if c["right"] and c["not_right"]:
        return "mixed"
    if c["not_right"]:
        return "missed_once" if c["not_right"] == 1 else "missed"
    if c["alone"]:
        return "right_alone"
    if c["right"]:
        return "right_after_help" if c["right_helped"] else "right_seen_before"
    return "unsure"


def tally(rules: dict, bank: dict, log: list[dict], by: str | None = None) -> dict[str, dict]:
    """Per skill (or per skill and behaviour, `groups.by`): the counts, the questions, whose
    mapping they rest on, and the group. Unsure, wrong, skipped, helped and withdrawn stay
    apart; a withdrawn question is counted as that and as nothing else."""
    by = by or rules["groups"]["by"]
    out: dict[str, dict] = {}
    for e in log:
        item = bank[e["item"]]
        c = out.setdefault(_key(item, by), {"answered": 0, "right": 0, "alone": 0, "right_helped": 0,
                                            "right_seen_before": 0, "wrong": 0, "unsure": 0, "skipped": 0,
                                            "withdrawn": 0, "not_right": 0, "items": [], "proposed": False})
        c["items"].append(e["item"])
        c["proposed"] = c["proposed"] or item["mapping"] == "proposed"
        if not counts(e):
            c["withdrawn" if e.get("withdrawn") else "skipped"] += 1
            continue
        c["answered"] += 1
        c["not_right"] += e["outcome"] in rules["difficulty"]
        if e["outcome"] == "correct":
            c["right"] += 1
            c["alone"] += _alone(e)
            c["right_helped"] += bool(e.get("assisted"))
            c["right_seen_before"] += bool(e.get("seen_before")) and not e.get("assisted")
        else:
            c[e["outcome"]] += 1
    for c in out.values():
        c["group"], c["why"] = _group_of(rules, c), _reason(c)
    return out


def grouped(rules: dict, bank: dict, log: list[dict], barred=()) -> dict[str, dict]:
    """The groups for these answers: what each skill's own answers say, and the skills of an
    early stop, which its two or three misses together show to be a need
    (`groups.an_early_stop_is_a_need`). Made from these answers and nothing else: with one
    of those misses left out there is no such stop, and the others stay single misses."""
    table = tally(rules, bank, log)
    r = Reading(rules, bank, log, frozenset(barred))
    stop = early_stop(r) if rules["groups"]["an_early_stop_is_a_need"] else None
    for name, c in table.items() if stop else ():
        if name.split(".")[0] in stop["missing"] and c["not_right"] and c["group"] != "needs_practice":
            c.update(group="needs_practice", why="missed_together")
    return table


# ── conditions ─────────────────────────────────────────────────────────────────

def _steps(value) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


def _heard(r: Reading, step_id: str) -> str | None:
    """What one step of the route says so far: None while its question may still come, or was
    never needed. Withdrawn before it could be answered, it has no answer (`skipped`)."""
    if step_id in r.by_step:
        return says(r.by_step[step_id])
    gone = r.barred and step_id in r.steps and _stand(r, r.steps[step_id])[0] == "withdrawn"
    return "skipped" if gone else None


def holds(r: Reading, cond: dict | None) -> bool:
    """One condition of the rules file. A list of steps means all of them. `skipped` is a step
    without an answer that counts: the question was skipped, or withdrawn."""
    if not cond:
        return True
    (op, value), = cond.items()
    if op == "any":
        return any(holds(r, c) for c in value)
    if op == "all":
        return all(holds(r, c) for c in value)
    if op == "not":
        return not holds(r, value)
    if op == "skill":
        return r.group(value["id"]) in value["in"]
    if op == "asked":
        return all(s in r.by_step for s in _steps(value))
    got = [_heard(r, s) for s in _steps(value)]
    if op == "right":
        return all(o == "correct" for o in got)
    if op == "not_right":
        return all(o in r.rules["difficulty"] for o in got)
    if op == "skipped":
        return all(o == "skipped" for o in got)
    raise RulesError(f"unknown condition {op!r}")


# ── the route ──────────────────────────────────────────────────────────────────

def _may_ask(rules: dict, item: dict) -> bool:
    return item["use"] == "placement" and (rules["ask_unreviewed"] or item["mapping"] != "proposed"
                                           or item["review"] == "reviewed")


def _blocked_by(r: Reading, item: dict) -> list[str]:
    """The skills that need practice before this question would say anything new."""
    out = []
    if r.rules["leave_out"]["when_a_needed_skill_needs_practice"]:
        out += [k for k in item["prerequisites"] if r.group(k) == "needs_practice"]
    if r.rules["leave_out"]["when_its_own_skill_needs_practice"] and r.group(item["skill"]) == "needs_practice":
        out.append(item["skill"])
    return out


def _stand(r: Reading, step: dict) -> tuple[str, str | None, list[str]]:
    """Where one step of the route stands: (asked | ask | no_question | withdrawn |
    not_needed | prerequisite | limit, the question, the skills in the way)."""
    if step["id"] in r.by_step:
        return "asked", r.by_step[step["id"]]["item"], []
    left = [k for k in step["ask"] if k not in r.asked and k in r.bank and _may_ask(r.rules, r.bank[k])]
    key = next((k for k in left if k not in r.barred), None)
    if not holds(r, step.get("when")):
        return "not_needed", key, []
    if key is None:
        return "withdrawn" if left else "no_question", None, []
    blocked = _blocked_by(r, r.bank[key])
    if blocked:
        return "prerequisite", key, blocked
    parts = {s["id"]: s["part"] for s in r.rules["route"]}
    used = sum(parts.get(e["step"]) == step["part"] for e in r.log)
    if used >= r.rules["size"][step["part"]]:
        return "limit", key, []
    return "ask", key, []


def early_stop(r: Reading) -> dict | None:
    """The first rule for stopping early that these answers meet."""
    return next((s for s in r.rules["early_stop"] if holds(r, s["when"])), None)


def next_move(rules: dict, bank: dict, log: list[dict], barred=()) -> Ask | Exit:
    """The next question for this log, or why there is none. An early stop comes first,
    then the first step of the route that is open."""
    r = Reading(rules, bank, log, frozenset(barred))
    stop = early_stop(r)
    if stop:
        return Exit(MISSING, stop["id"], tuple(stop["missing"]), stop["why"])
    left: list[tuple[str, dict, list[str]]] = []
    for step in rules["route"]:
        stand, key, blocked = _stand(r, step)
        if stand == "ask":
            return Ask(step["id"], key, step["part"], step["why"])
        left.append((stand, step, blocked))
    if not any(given(e) for e in log):
        return Exit(SKIPPED, why="No question was answered.")
    missing = [k for stand, step, blocked in left if stand == "prerequisite" and step["part"] == "first" for k in blocked]
    if missing:
        return Exit(MISSING, None, tuple(dict.fromkeys(missing)),
                    "A unit was left out: a skill it needs was missed on two different questions.")
    if any(stand == "limit" for stand, _, _ in left):
        return Exit(LIMIT, why="Something was still worth asking, but the extra questions are used up.")
    return Exit(COMPLETE, why="The route has nothing left to ask.")


def by_learner(log: list[dict], *, unit: bool = False) -> Exit:
    """The learner ended it. With nothing answered it was skipped, whatever they pressed."""
    if not any(given(e) for e in log):
        return Exit(SKIPPED, why="Nothing was answered.")
    if unit:
        return Exit(CHOSE_UNIT, why="The learner chose a unit from the map.")
    return Exit(STOPPED, why="The learner stopped here.")


def counts_as_help(rules: dict, item_key: str) -> bool:
    """Does the example, watched before this question, count as help on it?"""
    return item_key in rules["example"]["counts_as_help_on"]


def start_with(r: Reading, missing) -> dict | None:
    """The concrete place to begin when a skill is missing: the first missing skill's, or
    another unit when the rules say so for these answers (`unless`). The skill it is for,
    and what is said to be missing, stay the same."""
    for k in missing:
        place = r.rules["start_with"].get(k)
        if place is not None:
            other = next((o for o in place.get("unless", ()) if holds(r, o["when"])), place)
            return {"unit": other["unit"], "operation": other["operation"], "about": place["about"], "say": other["say"],
                    "skill": k}
    return None


# ── the outcome ────────────────────────────────────────────────────────────────

def coverage(bank: dict, log: list[dict]) -> list[dict]:
    """How much of the foundations and of each unit was asked, how many of those answers
    count, and how many questions were withdrawn. A unit nobody asked about is in it with
    zeros: unknown, not weak."""
    out = []
    for area in placement_bank.AREAS:
        here = [e for e in log if bank[e["item"]]["area"] == area]
        out.append({"area": area, "asked": len(here), "answered": sum(counts(e) for e in here),
                    "withdrawn": sum(bool(e.get("withdrawn")) for e in here)})
    return out


def outcome(rules: dict, bank: dict, log: list[dict], ended: Exit, *, left_open: str | None = None,
            barred=()) -> dict:
    """What one attempt showed, once it has ended: the exit, the questions in order (`log`),
    the groups, what each unit was asked, and every step that was not asked and why.
    `asked` = `answered` (the answers that count) + the skipped + `withdrawn`."""
    r = Reading(rules, bank, log, frozenset(barred))
    by = rules["groups"]["by"]
    table = grouped(rules, bank, log, barred)
    can_ask = {_key(i, by) for k, i in bank.items() if _may_ask(rules, i)}
    names = list(catalog.kcs()) if by == "skill" else sorted({_key(i, by) for i in bank.values()})
    for name in names:
        if name not in table:
            table[name] = {"group": "not_assessed", "why": "not_asked" if name in can_ask else "no_question"}
    not_asked = []
    for step in rules["route"]:
        stand, _key_, blocked = _stand(r, step)
        if stand != "asked":
            not_asked.append({"step": step["id"], "part": step["part"], "why": "not_reached" if stand == "ask" else stand,
                              **({"skills": blocked} if blocked else {})})
    return {
        "exit": {"reason": ended.reason, "rule": ended.rule, "missing": list(ended.missing), "why": ended.why,
                 "by": "learner" if ended.reason in BY_LEARNER else "rules",
                 "start_with": start_with(r, ended.missing)},
        "asked": len(log), "answered": r.answered, "withdrawn": sum(bool(e.get("withdrawn")) for e in log),
        "left_open": left_open,
        "log": [{"n": n, **e, "skill": bank[e["item"]]["skill"], "action": bank[e["item"]]["action"],
                     "area": bank[e["item"]]["area"], "mapping": bank[e["item"]]["mapping"],
                     "review": bank[e["item"]]["review"]} for n, e in enumerate(log, 1)],
        "groups": {g: [k for k in names if table[k]["group"] == g] for g in GROUPS},
        "by": by, "skills": {k: table[k] for k in names},
        "coverage": coverage(bank, log), "not_asked": not_asked,
        "proposed": any(bank[e["item"]]["mapping"] == "proposed" for e in log),
    }


# ── the check ──────────────────────────────────────────────────────────────────

def _check_condition(where: str, cond, steps: set[str], problems: list[str]) -> None:
    if not isinstance(cond, dict) or len(cond) != 1:
        problems.append(f"{where}: a condition is one word and its value, not {cond!r}")
        return
    (op, value), = cond.items()
    if op in ("any", "all"):
        if not value:
            problems.append(f"{where}: {op} of nothing")
        for c in value:
            _check_condition(where, c, steps, problems)
    elif op == "not":
        _check_condition(where, value, steps, problems)
    elif op == "skill":
        if value.get("id") not in catalog.kcs() or not set(value.get("in") or []) <= set(GROUPS):
            problems.append(f"{where}: unknown skill or group in {value}")
    elif op in ("right", "not_right", "skipped", "asked"):
        unknown = [s for s in _steps(value) if s not in steps]
        if unknown or not _steps(value):
            problems.append(f"{where}: unknown step {unknown or value}")
    else:
        problems.append(f"{where}: unknown condition {op!r}")


def check(version: str = VERSION) -> list[str]:
    """Everything that must hold before a rules file may route a learner."""
    try:
        rules = load(version)
        bank = placement_bank.items(rules["bank"])
        return check_rules(rules, bank)
    except (OSError, ValueError, KeyError, TypeError, RulesError, placement_bank.BankError) as e:
        return [f"placement rules {version} unreadable: {type(e).__name__}: {e}"]


def _may_be_missing(rules: dict, bank: dict) -> set[str]:
    """The skills an attempt can end on: those an early stop names, and those that enough
    questions come before to leave a first question out."""
    need = min((g["when"].get("not_right_at_least", 1) for g in rules["groups"]["rules"]
                if g["group"] == "needs_practice"), default=1)
    out = {k for stop in rules["early_stop"] for k in stop["missing"]}
    before: dict[str, set] = {}
    for s in rules["route"]:
        asks = [k for k in s["ask"] if k in bank]
        if s["part"] == "first":
            out |= {x for k in asks for x in (*bank[k]["prerequisites"], bank[k]["skill"])
                    if len(before.get(x, ())) >= need}
        for k in asks:
            before.setdefault(bank[k]["skill"], set()).add(k)
    return out


def check_rules(rules: dict, bank: dict) -> list[str]:
    problems: list[str] = []
    route = rules["route"]
    ids = [s["id"] for s in route]
    steps = set(ids)
    if len(steps) != len(ids):
        problems.append("two steps share one id")
    size = rules["size"]
    if not all(isinstance(size[k], int) for k in PARTS) or size["first"] < 1 or size["more"] < 0:
        problems.append(f"size {size}")
    if sum(s["part"] == "first" for s in route) > size["first"]:
        problems.append("more first questions than the size allows")
    for i, s in enumerate(route):
        where = f"step {s['id']}"
        if s["part"] not in PARTS:
            problems.append(f"{where}: unknown part {s['part']!r}")
        for k in s["ask"]:
            if k not in bank:
                problems.append(f"{where}: {k} is not in the bank")
            elif bank[k]["use"] != "placement":
                problems.append(f"{where}: {k} is {bank[k]['use']}, not for a placement")
        if not s["ask"] or not s.get("why"):
            problems.append(f"{where}: no question, or no reason")
        if s.get("when"):
            _check_condition(where, s["when"], set(ids[:i]), problems)      # only what came before it
        elif s["part"] == "more":
            problems.append(f"{where}: an extra question says when it is asked")
        base = s.get("rechecks")
        if base is not None:
            asks = [k for x in route if x["id"] == base for k in x["ask"] if k in bank]
            follows = {f["item"] for k in asks for f in bank[k]["follow_ups"]}
            # only its own question: a lab task that stands in for it asks what it asks
            if s["ask"][0] not in follows:
                problems.append(f"{where}: {s['ask'][0]} is no follow-up of {base}'s questions")
    on_route = {k for s in route for k in s["ask"]}
    apart = set(rules["not_on_the_route"])
    if on_route & apart:
        problems.append(f"on the route and left out: {sorted(on_route & apart)}")
    if set(bank) - on_route - apart:
        problems.append(f"neither on the route nor explained: {sorted(set(bank) - on_route - apart)}")
    if apart - set(bank):
        problems.append(f"left out, but not in the bank: {sorted(apart - set(bank))}")
    kcs = catalog.kcs()
    units = {u.id: u.ops for u in curriculum.UNITS}
    for stop in rules["early_stop"]:
        where = f"early stop {stop['id']}"
        _check_condition(where, stop["when"], steps, problems)
        if not stop["missing"] or not set(stop["missing"]) <= set(kcs) or not stop.get("why"):
            problems.append(f"{where}: missing skills {stop['missing']}")
    for k in sorted(_may_be_missing(rules, bank) - set(rules["start_with"])):
        problems.append(f"no place to begin when {k} is missing")
    for k, s in rules["start_with"].items():
        if k not in kcs or not s.get("about"):
            problems.append(f"start_with {k}: {s}")
        for place in (s, *s.get("unless", ())):
            if place.get("operation") not in units.get(place.get("unit"), ()) or not place.get("say"):
                problems.append(f"start_with {k}: no such place to begin, or no words for it: {place}")
        for place in s.get("unless", ()):
            _check_condition(f"start_with {k}", place.get("when"), steps, problems)
            if not place.get("why"):
                problems.append(f"start_with {k}: another place to begin says why")
    groups = rules["groups"]
    if groups["by"] not in ("skill", "action"):
        problems.append(f"groups by {groups['by']!r}")
    if [g["group"] for g in groups["rules"] if g["group"] not in GROUPS]:
        problems.append("unknown group")
    if set(GROUPS) - {g["group"] for g in groups["rules"]}:
        problems.append("a group no answers can reach")
    if not groups["rules"] or groups["rules"][-1]["when"]:
        problems.append("the last group rule must fit everything")
    for g in groups["rules"]:
        if not set(g["when"]) <= BOUNDS:
            problems.append(f"group {g['group']}: unknown bound {sorted(set(g['when']) - BOUNDS)}")
    if not isinstance(groups.get("an_early_stop_is_a_need"), bool):
        problems.append("an early stop is a need, or it is not")
    if not set(rules["difficulty"]) <= {"wrong", "unsure"} or "wrong" not in rules["difficulty"]:
        problems.append(f"difficulty {rules['difficulty']}")
    if not set(rules["again_after"]) <= set(EXITS):
        problems.append(f"again_after {rules['again_after']}")
    if not set(rules["example"]["counts_as_help_on"]) <= set(bank):
        problems.append("the example counts as help on a question that is not in the bank")
    return problems

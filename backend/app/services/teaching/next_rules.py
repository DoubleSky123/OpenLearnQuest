"""The rules and words of what Mira suggests next (TA6.6 Phases E to G), one versioned file:
app/data/teaching/next_rules.v1.json (`nx1`), a draft until a teacher has read it.

Data only: which skills a unit has to show (`units.core`) and rests on (`units.needs`), where
a skill is first practised (`home`), which question follows a mistake (`follow_up`), the
limits and every sentence a learner reads. next_step.py decides with it; the words about a
skill itself (its name, "about ...") are the profile's (placement_report), so the two pages
name it alike.

`check` proves the file against the catalog, the course, the bank and the misconception list.
It runs in the tests, and at start-up while TUTOR_AGENT_PATH=on.
"""
from __future__ import annotations

import json
import string
from functools import lru_cache

from .. import curriculum
from .. import misconceptions as mc
from ..static_questions import _BUGS
from . import placement_bank, placement_report, tasks, unit_bank

VERSION = "nx1"
FILES = {"nx1": "next_rules.v1.json"}
DECISIONS = ("continue", "practice", "check", "review", "move_on")
LIMITS = ("strong_skills", "misses_before_easier", "checks_in_a_row", "checks_per_skill_in_a_lesson",
          "right_alone_before_a_check", "right_alone_to_leave", "taught_hours", "cards", "same_again_before_a_word",
          "short_questions_in_a_lesson", "later_skills_settle", "type_offered_again_after")
WAYS = ("same", "whole", "skill")            # a third part of a reason's key: the same kind of question again; not shortened; of a skill, not an operation
WHEN = ("fixed", "now", "before")            # when the mistake a reason speaks of happened
# what a sentence may leave open, filled in by next_step.py
BLANKS = {"about", "About", "activity", "activity_cap", "mistake", "number", "from_number", "later", "names", "title", "cause",
          "reason", "suggested", "n", "done", "total", "line", "bug", "why", "told", "before", "after", "name", "node", "now", "part", "begin",
          "operation"}


class RulesError(RuntimeError):
    pass


@lru_cache(maxsize=4)
def load(version: str = VERSION) -> dict:
    if version not in FILES:
        raise RulesError(f"Unknown rules {version!r}.")
    data = json.loads((placement_bank.DATA / FILES[version]).read_text(encoding="utf-8"))
    if data.get("version") != version:
        raise RulesError(f"{FILES[version]} says it is {data.get('version')!r}, not {version!r}.")
    return data


def limit(name: str) -> int:
    return load()["limits"][name]


def words() -> dict:
    return load()["words"]


def skill_words(kc: str) -> dict:
    """{name, about, did}: the profile's own words for a skill."""
    return placement_report.words(load()["placement_words"])["skills"][kc]


def texts() -> list[tuple[str, str, str]]:
    """Every sentence for the teacher's sheet: (where, key, text)."""
    out: list[tuple[str, str, str]] = []

    def walk(where, node):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(f"{where}:{k}", v)
        elif isinstance(node, str):
            out.append(("What Mira suggests next", where, node))
    walk("next", words())
    for key, it in unit_bank.items().items():
        t = it["task"]
        out += [("Unit 1 practice", f"{key}:{part}", t[part]) for part in ("title", "prompt", "caption")]
        out.append(("Unit 1 practice", f"{key}:hint", it["hint"]))
        out += [("Unit 1 practice", f"{key}:tell:{o['node']}", o["tell"]) for o in it["options"] if o.get("tell")]
    return out


def _blanks(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def check(version: str = VERSION) -> list[str]:
    """Everything that must hold before anything is suggested with this file."""
    from . import catalog
    from .next_step import REASONS
    try:
        r = load(version)
    except (OSError, ValueError, KeyError, RulesError) as e:
        return [f"next rules {version} unreadable: {e}"]
    problems: list[str] = []
    kcs, units = set(catalog.kcs()), {u.id for u in curriculum.UNITS}
    if r["bank"] != tasks.BANK_VERSION:
        problems.append(f"written for the bank {r['bank']}, not {tasks.BANK_VERSION}")
    if r["unit_bank"] != unit_bank.VERSION:
        problems.append(f"written for {r['unit_bank']}, not {unit_bank.VERSION}")
    if set(r["units"]) != units:
        problems.append(f"units {sorted(r['units'])}")
    for uid, u in r["units"].items():
        for part in ("needs", "core", "also"):
            for kc in u[part]:
                if kc not in kcs:
                    problems.append(f"{uid}.{part}: unknown skill {kc}")
        if set(u["core"]) & set(u["also"]):
            problems.append(f"{uid}: a skill is both core and also")
    if set(r["home"]) != kcs or not set(r["home"].values()) <= units:
        problems.append("home: one unit for every skill")
    for kc, keys in r["foundations"].items():
        for key in keys:
            if not unit_bank.known(key) or unit_bank.items()[key]["skill"] != kc:
                problems.append(f"foundations {kc}: {key} is no question about it")
    from .next_step import forms
    asks = {(f["item"], t, f["skill"]) for f in forms() for t in (f["target"], None)}      # a bug hunt: one skill per difficulty
    have = {(item, target) for item, target, _ in asks}
    for part, table in (("first", {kc: [k for ks in ops.values() for k in ks] for kc, ops in r["follow_up"]["first"].items()}),
                        ("transfer", r["follow_up"]["transfer"])):
        for kc, keys in table.items():
            for key in keys:
                item, target = split_key(key)
                if (item, target) not in have:
                    problems.append(f"follow_up.{part} {kc}: no question {key}")
                elif (item, target, kc) not in asks:
                    problems.append(f"follow_up.{part} {kc}: {key} does not ask about it")
    for name in LIMITS:
        if not isinstance(r["limits"].get(name), int) or r["limits"][name] < 1:
            problems.append(f"limits.{name}")
    w = r["words"]
    if set(w["decision"]) != set(DECISIONS):
        problems.append("words.decision: one entry for every decision")
    said = {k for k in w["reason"] if ":" not in k}        # `code:for` = the same reason, for one kind of card
    if said != set(REASONS):
        problems.append(f"words.reason: {sorted(said ^ set(REASONS))}")
    for k in set(w["reason"]) - said:
        code, kind, *way = k.split(":")
        if code not in REASONS or kind not in DECISIONS or way and way not in [[x] for x in WAYS]:
            problems.append(f"words.reason:{k}")
    if set(w["when"]) != set(WHEN):
        problems.append("words.when: one entry for each time")
    ops = {op for u in curriculum.UNITS for op in u.ops}
    for kc, left_out in r["not_for"].items():
        if kc not in kcs or not set(left_out) <= ops:
            problems.append(f"not_for {kc}")
    bugs = {f"{op}:bug{n}-s{v['subtlety']}" for op, vs in _BUGS.items() for n, v in enumerate(vs)}
    if set(w["checked"]["bug"]) != bugs:                  # each way a line can be wrong, said for a beginner
        problems.append(f"words.checked.bug: {sorted(set(w['checked']['bug']) ^ bugs)}")
    diagrams = {f["item"] for f in forms() if f["kind"] == "lab" and not f["reserved"]}
    if set(w["tell"]) != diagrams:                        # a reserved question never says how it went
        problems.append(f"words.tell: {sorted(set(w['tell']) ^ diagrams)}")
    if set(w["mistake"]) != set(mc.CATALOG):
        problems.append(f"words.mistake: {sorted(set(w['mistake']) ^ set(mc.CATALOG))}")
    for _, key, text in texts():
        if key.startswith("next:"):
            extra = _blanks(text) - BLANKS
            if extra:
                problems.append(f"{key}: unknown blanks {sorted(extra)}")
    return problems


def split_key(key: str) -> tuple[str, str | None]:
    """`op:removeAtTail:find_bug` or `op:deleteEntireList:fill_blank:line1` -> (item, target)."""
    parts = key.split(":")
    if parts[0] == "op" and len(parts) == 4:
        return ":".join(parts[:3]), parts[3]
    return key, None

"""The v1 skill catalog and what each answered step measures (doc 4.1, TA2).

Three versioned files in app/data/teaching/ (drafts until a teacher reviews them):
  kc_catalog.v1.json            KC01-KC12: definition, prerequisites, what does not count
  item_skills.v1.json           per operation: each template line's primary skill and
                                family, the ordering question's, the context skills;
                                per lab task: its skill, family and context
  misconception_links.v1.json   each catalogued misconception -> the skill it belongs to

How a step expands (the one place this rule lives):
  fill_blank blank on line i   -> step i (its skill, its family)
  find_bug fix on line i       -> step i
  find_bug finding line i      -> step i's skill, family '<step family>.find'
  ordering                     -> the operation's ordering entry
  lab task                     -> the task's entry
  check bank question          -> its own entry (check_bank.py): the step it shows, or a family of its own
Context skills are the operation's context minus the primary skill: touched, never
evidence. check() is run at startup whenever the tutor agent is not off.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

VERSION = "v1"
DATA = Path(__file__).resolve().parents[2] / "data" / "teaching"


class CatalogError(RuntimeError):
    pass


@dataclass(frozen=True)
class StepMap:
    kc: str
    family: str
    context: tuple[str, ...]
    measure: str            # step | find | order | lab | check


@lru_cache(maxsize=4)
def load(version: str = VERSION) -> dict:
    def read(name):
        return json.loads((DATA / f"{name}.{version}.json").read_text(encoding="utf-8"))
    kcs = read("kc_catalog")
    items = read("item_skills")
    links = read("misconception_links")
    return {"version": version, "kcs": {k["id"]: k for k in kcs["kcs"]}, "items": items,
            "links": links["links"], "reviewed": {"kc_catalog": kcs.get("reviewed_by"),
                                                  "item_skills": items.get("reviewed_by"),
                                                  "misconception_links": links.get("reviewed_by")}}


def kcs(version: str = VERSION) -> dict[str, dict]:
    return load(version)["kcs"]


def link_of(misconception_id: str, version: str = VERSION) -> str | None:
    return load(version)["links"].get(misconception_id)


def target_map(item_key: str, target: str | None, *, step: int | None = None,
               version: str = VERSION) -> StepMap | None:
    """What answering `target` of `item_key` measures. `step` is the template line the
    target is about (the blank's line, the bug's line), from the answer's own record."""
    from .tasks import parse
    try:
        source, a, qtype = parse(item_key)
    except ValueError:
        return None
    data = load(version)["items"]
    if source == "ck":
        from . import check_bank
        e = check_bank.items()[item_key]
        also = () if e["shows"].get("skill") else data["operations"][e["operation"]]["context"]      # a board shows its whole situation
        return StepMap(e["skill"], e["family"], tuple(k for k in also if k != e["skill"]), "check")
    if source == "lab":
        e = data["lab"].get(a)
        return StepMap(e["kc"], e["family"], tuple(e.get("context") or ()), "lab") if e else None
    op = data["operations"].get(a)
    if op is None:
        return None
    if qtype == "ordering":
        e = op["ordering"]
        return StepMap(e["kc"], e["family"], tuple(k for k in op["context"] if k != e["kc"]), "order")
    if step is None and qtype == "fill_blank" and target and target.startswith("line"):
        step = int(target[4:])
    s = next((x for x in op["steps"] if x["line"] == step), None)
    if s is None:
        return None
    measure = "find" if (qtype == "find_bug" and target == "line") else "step"
    family = s["family"] + (".find" if measure == "find" else "")
    return StepMap(s["kc"], family, tuple(k for k in op["context"] if k != s["kc"]), measure)


def check(version: str = VERSION) -> list[str]:
    """Everything that must hold before the agent may use this catalog."""
    from .. import misconceptions as mc
    from ..static_questions import TEMPLATES
    from .tasks import LAB_ANSWERABLE
    problems: list[str] = []
    try:
        data = load(version)
    except (OSError, ValueError, KeyError) as e:
        return [f"catalog {version} unreadable: {e}"]
    kc = data["kcs"]
    for k, e in kc.items():
        for p in e.get("prerequisite_ids") or []:
            if p not in kc:
                problems.append(f"{k}: unknown prerequisite {p}")
    seen, stack = set(), set()

    def visit(k):
        if k in stack:
            problems.append(f"prerequisite cycle through {k}")
            return
        if k in seen:
            return
        stack.add(k)
        for p in kc.get(k, {}).get("prerequisite_ids") or []:
            if p in kc:
                visit(p)
        stack.discard(k)
        seen.add(k)
    for k in kc:
        visit(k)

    families: dict[str, str] = {}

    def use(where, k, fam, ctx=()):
        if k not in kc:
            problems.append(f"{where}: unknown skill {k}")
        for c in ctx:
            if c not in kc:
                problems.append(f"{where}: unknown context skill {c}")
        if len(set(ctx)) != len(ctx):
            problems.append(f"{where}: a context skill is listed twice")
        if fam in families and families[fam] != k:
            problems.append(f"{where}: family {fam} is under {families[fam]} and {k}")
        families.setdefault(fam, k)

    items = data["items"]
    for op, steps in TEMPLATES.items():
        e = items["operations"].get(op)
        if e is None:
            problems.append(f"{op}: no skill map")
            continue
        lines = sorted(s["line"] for s in e["steps"])
        if lines != list(range(len(steps["pseudocode"]))):
            problems.append(f"{op}: steps cover lines {lines}, the template has {len(steps['pseudocode'])}")
        for s in e["steps"]:
            use(f"{op} line {s['line']}", s["kc"], s["family"], e.get("context") or ())
            use(f"{op} line {s['line']} (find)", s["kc"], s["family"] + ".find")
        use(f"{op} ordering", e["ordering"]["kc"], e["ordering"]["family"])
    for op in items["operations"]:
        if op not in TEMPLATES:
            problems.append(f"skill map for unknown operation {op}")
    for key in LAB_ANSWERABLE:
        e = items["lab"].get(key)
        if e is None:
            problems.append(f"lab task {key}: no skill map")
            continue
        use(f"lab {key}", e["kc"], e["family"], e.get("context") or ())
    for key in items["lab"]:
        if key not in LAB_ANSWERABLE:
            problems.append(f"skill map for a lab task that is not answerable: {key}")
    links = data["links"]
    for mid in mc.CATALOG:
        if mid not in links:
            problems.append(f"misconception {mid}: no skill link")
    for mid, k in links.items():
        if mid not in mc.CATALOG:
            problems.append(f"skill link for unknown misconception {mid}")
        if k not in kc:
            problems.append(f"misconception {mid}: unknown skill {k}")
    return problems


def startup_check() -> None:
    """Refuse to start an agent on a catalog, or a mastery rubric, that does not hold
    together. While any part of the TA6.6 path is on (finding a starting point before a unit, or
    its map and the profile), the placement's questions, its rules and the words of the profile
    must hold too: every choice of every question is run. While Mira's next steps are on, so must
    their rules, their words and Unit 1's short questions."""
    from ...config import settings
    from . import check_bank, next_rules, placement_bank, placement_engine, placement_report, runtime, unit_bank
    from .assessment import rubric_check
    if settings.tutor_agent_mode == "off":
        return
    problems = check() or rubric_check() or check_bank.check()
    if not problems and runtime.ta66():
        problems = [p for v in placement_bank.FILES for p in placement_bank.check(v)]
        problems += [p for v in placement_engine.FILES for p in placement_engine.check(v)]
        problems += [p for v in placement_bank.FILES for p in placement_report.check(v)]
    if not problems and runtime.path_on():
        problems = unit_bank.check() + next_rules.check()
    if problems:
        raise CatalogError("Tutor agent catalog: " + "; ".join(problems[:10]))

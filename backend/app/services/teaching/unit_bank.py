"""Short practice questions for the first ideas of Unit 1 (TA6.6 Phase E):
app/data/teaching/unit1_bank.v1.json (`ub1`), item keys `ub:U01` ... `ub:U06`.

The bank audit (Phase A) found that no lesson question scores KC01 (reading an arrow), and
none in Unit 1 asks about KC02 (moving a pointer) or KC03 (a pointer or an arrow). A learner
whose answers show a gap there had nothing to practise it on.

They are practice, never a check: their skill is a proposal (`mapping: proposed`,
`review: unreviewed`), catalog.target_map returns None for them, so an answer is no sample of
a skill, records or clears no mistake and never counts for the course. They have a hint, may be
tried again, and say what a wrong choice missed (`tell`). Until a teacher has reviewed them the
three skills stay `insufficient_bank`: nothing here changes what the rubric can verify.

The file has the placement bank's shape, and that module's executor proves it: `check` runs the
code and exactly one choice may hold. An instance keeps its own answer key and lines.
"""
from __future__ import annotations

import json
from functools import lru_cache

from .. import curriculum
from . import placement_bank as pb

VERSION = "ub1"
FILES = {"ub1": "unit1_bank.v1.json"}
PREFIX = "ub:"
FIELDS = ("version", "skill", "action", "family", "unit", "operation", "mapping", "review", "task", "options", "oracle",
          "hint")


@lru_cache(maxsize=4)
def load(version: str = VERSION) -> dict:
    data = json.loads((pb.DATA / FILES[version]).read_text(encoding="utf-8"))
    if data.get("version") != version:
        raise pb.BankError(f"{FILES[version]} says it is {data.get('version')!r}, not {version!r}.")
    return data


def items(version: str = VERSION) -> dict[str, dict]:
    return load(version)["items"]


def is_own(item_key: str | None) -> bool:
    return isinstance(item_key, str) and item_key.startswith(PREFIX)


def known(item_key: str | None) -> bool:
    return is_own(item_key) and item_key in items()


def title(item_key: str) -> str:
    return items()[item_key]["task"]["title"]


def public(item_key: str, version: str = VERSION) -> dict:
    """What the page may show, in the lab tasks' shape: no answer, no hint, no skill."""
    it = items(version)[item_key]
    t = it["task"]
    return {"key": item_key[len(PREFIX):], "phase": "practice", "title": t["title"], "prompt": t["prompt"],
            "board": pb.board(t["board"]), "code": list(t["code"]), "active_line": t["active_line"],
            "caption": t["caption"], "interaction": "choice", "pick": t["pick"],
            "choices": [{"id": oid, "label": label} for oid, label, _ in pb._own_choices(it)]}


def private(item_key: str, version: str = VERSION) -> dict:
    """The answer key an instance keeps, its hint and what each wrong choice missed."""
    it = items(version)[item_key]
    own = pb._own_choices(it)
    return {"answer": next(oid for oid, _, o in own if o.get("right")),
            "errors": {oid: o["error"] for oid, _, o in own if o.get("error")},
            "tell": {oid: o["tell"] for oid, _, o in own if o.get("tell")},
            "hint": it["hint"], "bank": version, "item_version": it["version"]}


def verdicts(item: dict) -> dict[str, bool]:
    """Each choice, run: does it hold?"""
    real = pb.facts(item)
    return {oid: claim == real for (oid, _, _), claim in zip(pb._own_choices(item), pb._claims(item))}


def check(version: str = VERSION) -> list[str]:
    """Everything that must hold before one of these questions is asked."""
    from . import catalog
    try:
        bank = items(version)
    except (OSError, ValueError, KeyError, pb.BankError) as e:
        return [f"unit bank {version} unreadable: {e}"]
    data = catalog.load()["items"]
    taken = {s["family"] for op in data["operations"].values() for s in op["steps"]}
    taken |= {op["ordering"]["family"] for op in data["operations"].values()} | {e["family"] for e in data["lab"].values()}
    taken |= {i["family"] for v in pb.FILES for i in pb.items(v).values()}
    units = {u.id: u.ops for u in curriculum.UNITS}
    problems: list[str] = []
    families: dict[str, str] = {}
    for key, it in bank.items():
        def bad(text, key=key):
            problems.append(f"{key}: {text}")
        missing = [f for f in FIELDS if f not in it]
        if missing:
            bad(f"no {', '.join(missing)}")
            continue
        if not is_own(key):
            bad("a question of this bank is named ub:...")
        if it["skill"] not in catalog.kcs():
            bad(f"unknown skill {it['skill']}")
        if it["operation"] not in units.get(it["unit"], ()):
            bad(f"{it['operation']} is not an operation of {it['unit']}")
        if it["family"] in taken or it["family"] in families:
            bad(f"family {it['family']} belongs to another question")
        families[it["family"]] = key
        if it["mapping"] != "proposed" or it["review"] not in ("unreviewed", "reviewed"):
            bad("its skill is a proposal")
        if catalog.target_map(key, "pick") is not None:
            bad("another file counts it for a skill")
        try:
            holds = verdicts(it)
            own = pb._own_choices(it)
            if [oid for oid, ok in holds.items() if ok] != [oid for oid, _, o in own if o.get("right")]:
                bad(f"the code says {holds}")
            if any(not o.get("right") and not (o.get("error") and o.get("tell")) for _, _, o in own):
                bad("a wrong choice says what it misses")
            if not pb._shown_code_is_the_operations({**it, "related": {"operation": it["operation"]}}):
                bad("a line on screen is not a line of the operation")
            answer = next(label for _, label, o in own if o.get("right"))
            if answer in it["hint"].replace(",", " ").replace(".", " ").split():
                bad("the hint names the answer")
        except Exception as e:                                  # noqa: BLE001 - a broken question is a finding
            bad(f"cannot be run: {type(e).__name__} {e}")
    return problems

"""The questions of a placement-first run (TA6.6 Phase B), one versioned file per bank:
app/data/teaching/placement_bank.v1.json (`pb1`).

Two kinds of entries, one shape:
  lab:D1 ... lab:D4   the starting-point lab's own tasks. Their content, answers and
                      graders stay in adaptive_lessons.py. Here: what routing needs to
                      know, with the skill the server already counts for them
  pb:P01 ... pb:P12   the new questions Phase A found missing. Their content is here. Their
                      skill is a proposal (`mapping: proposed`, `review: unreviewed`):
                      catalog.target_map returns None for them, so an answer never becomes
                      a sample of a skill, and what a wrong choice does (`error`) is this
                      file's own word, never a misconception id

Private at all times: which choice is right, the `error` of a choice, the oracle, the
skill. A page gets `public` with opaque ids for the options (tasks.py makes them).

`check` proves the file against the code: every board is built and every choice of a new
question is run by the pseudocode executor (pseudo_exec), and exactly one may hold. It
runs in the tests, and at start-up while TUTOR_AGENT_PLACEMENT=first.

A bank is never edited once learners have used it: add a file with a new version, and
keep the old one for as long as an attempt that began with it can be open (`FILES`). An
instance carries its own answer key, so an answer is judged by the bank that asked it.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from string import ascii_lowercase

from .. import curriculum
from .. import pseudo_exec as px
from ..adaptive_lessons import TASKS as LAB_TASKS
from ..static_questions import TEMPLATES

DATA = Path(__file__).resolve().parents[2] / "data" / "teaching"
FILES = {"pb1": "placement_bank.v1.json"}      # every version an open attempt may still have
VERSION = "pb1"                                # what a new attempt gets
PREFIX = "pb:"
FOUNDATIONS = "foundations"
UNSURE = "unsure"
AREAS = (FOUNDATIONS, *(u.id for u in curriculum.UNITS))
RELATIONS = ("same_skill", "other_step", "skill_below", "same_operation")
FIELDS = ("version", "use", "area", "related", "family", "skill", "action", "context", "prerequisites", "format",
          "mapping", "review", "assistance", "follow_ups")


class BankError(RuntimeError):
    pass


def known(version: str | None) -> bool:
    return version in FILES


@lru_cache(maxsize=8)
def _read(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def load(version: str = VERSION) -> dict:
    if not known(version):
        raise BankError(f"Unknown placement bank {version!r}.")
    data = _read(FILES[version])
    if data.get("version") != version:
        raise BankError(f"{FILES[version]} says it is {data.get('version')!r}, not {version!r}.")
    return data


def items(version: str = VERSION) -> dict[str, dict]:
    return load(version)["items"]


def is_own(item_key: str | None) -> bool:
    """One of this bank's new questions (not a lab task it only routes)."""
    return isinstance(item_key, str) and item_key.startswith(PREFIX)


# ── the board and the choices ──────────────────────────────────────────────────

def _id(nid: int) -> str:
    return ascii_lowercase[nid - 1]


def _execute(lines, heap: dict, env: dict) -> None:
    if lines:
        program = px.parse(list(lines))
        px._static_check(program, set(env), px.NODE_FUNCS)
        px._Machine(heap, program, px.NODE_FUNCS).call(env)


def _start(spec: dict) -> tuple[dict, dict]:
    """The heap and the pointers a question starts from: its lists, then its set-up lines."""
    heap: dict[int, px._Node] = {}
    env: dict = {}
    for name, values in spec["lists"]:
        env[name] = px._build_list(heap, tuple(values), spec.get("cycle_to") if name == "head" else None)
    _execute(spec.get("run"), heap, env)
    return heap, env


def board(spec: dict) -> dict:
    """The diagram as the page draws it (adaptive_boards.board's shape, for several lists)."""
    heap, env = _start(spec)
    if any(n.freed for n in heap.values()):
        raise BankError("A question starts before anything is deleted.")
    return {"nodes": [{"id": _id(i), "value": n.value, "next": _id(n.next.id) if n.next else None}
                      for i, n in heap.items()],
            "pointers": {name: _id(ref.id) if ref else None for name, ref in env.items()}}


def _own_choices(item: dict) -> list[tuple[str, str, dict]]:
    """(this file's id, label, the option) in the file's order. A choice made on the
    diagram is a node, by its id on the board, or NULL."""
    if item["task"]["pick"] != "node":
        return [(o["id"], o["label"], o) for o in item["options"]]
    by_value = {o["node"]: o for o in item["options"]}
    b = board(item["task"]["board"])
    out = [(n["id"], str(n["value"]), by_value.get(n["value"]) or {}) for n in b["nodes"]]
    return out + [("null", "NULL", by_value.get(None) or {})]


def public(item_key: str, version: str = VERSION) -> dict:
    """What the page may show, in the lab tasks' shape: no answer, no error, no skill.
    Options keep this file's ids until tasks.build makes them opaque."""
    it = items(version)[item_key]
    t = it["task"]
    return {"key": item_key[len(PREFIX):], "phase": "diagnostic", "title": t["title"], "prompt": t["prompt"],
            "board": board(t["board"]), "code": list(t["code"]), "active_line": t["active_line"],
            "caption": t["caption"], "interaction": "choice", "pick": t["pick"],
            "choices": [{"id": oid, "label": label} for oid, label, _ in _own_choices(it)]
            + [{"id": UNSURE, "label": "Not sure"}]}


def private(item_key: str, version: str = VERSION) -> dict:
    """The answer key an instance keeps: judging never goes back to the file."""
    it = items(version)[item_key]
    own = _own_choices(it)
    return {"answer": next(oid for oid, _, o in own if o.get("right")),
            "errors": {oid: o["error"] for oid, _, o in own if o.get("error")},
            "bank": version, "item_version": it["version"]}


# ── the check: every choice is run ─────────────────────────────────────────────

def _walk(heap: dict, ref) -> tuple[list[int], bool]:
    """The values a walk visits, and whether it is a sound list (no loop, nothing deleted)."""
    values, cyclic, dangling, _seen, _back = px._walk_list(heap, ref)
    return values, not cyclic and not dangling


def _read_state(heap: dict, env: dict, what: dict):
    if "pointer" in what:
        ref = env[what["pointer"]]
    else:
        ref = next(n for n in heap.values() if n.value == what["arrow"]).next
    return None if ref is None else heap[ref.id].value


def _holds_after(item: dict, node: int | None) -> bool:
    """`works`: the pointer the question asks about is put on `node`, the lines run, and
    the result is the operation's own (or `want`), with no node lost or left dangling."""
    o, spec = item["oracle"], item["task"]["board"]
    heap, env = _start(spec)
    env[o["set"]] = None if node is None else px.Ref(next(i for i, n in heap.items() if n.value == node))
    try:
        _execute(o["run"], heap, env)
    except px.RuntimeFault:
        return False
    if o.get("want"):
        walks = {name: _walk(heap, env[name]) for name in o["want"]}
        return (all(sound and values == o["want"][name] for name, (values, sound) in walks.items())
                and sorted(v for values, _ in walks.values() for v in values) == sorted(n.value for n in heap.values()))
    values, sound = _walk(heap, env["head"])
    start = tuple(dict(spec["lists"])["head"])
    lost = [n.value for n in heap.values() if n.original and not n.freed and n.value not in values]
    return sound and not lost and values == px.expected(o["operation"], px.Instance(start, value=o.get("value")))


def _claims(item: dict) -> list:
    """What each choice says about the board, in the oracle's own terms."""
    if item["task"]["pick"] == "node":
        return [[o.get("node")] for _, _, o in _own_choices(item)]
    return [o.get("means") for _, _, o in _own_choices(item)]


def facts(item: dict):
    """What the code really does (every oracle but `works`, which judges each choice)."""
    o, spec = item["oracle"], item["task"]["board"]
    if o["kind"] == "first_line":
        r = px.run(o["operation"], TEMPLATES[o["operation"]]["pseudocode"], px.Instance(tuple(dict(spec["lists"])["head"])))
        if r.outcome != "ok":
            return ["error", None]
        return ["returned", r.values] if r.reached == {0} else ["goes_on", None]
    heap, env = _start(spec)
    before = dict(env)
    _execute(o["run"], heap, env)
    if o["kind"] == "reach":
        return _walk(heap, env[o["from"]])[0]
    if o["kind"] == "lost":
        reached = _walk(heap, env[o["from"]])[0]
        return [n.value for n in heap.values() if n.value not in reached]
    if o["kind"] == "state":
        return [_read_state(heap, env, w) for w in o["read"]]
    if o["kind"] == "moved":
        return [p for p in o["pointers"] if env[p] != before[p]]
    raise BankError(f"unknown oracle {o['kind']!r}")


def verdicts(item_key: str, version: str = VERSION) -> dict[str, bool]:
    """Each choice of a new question, run: does it hold? (`Not sure` claims nothing.)"""
    it = items(version)[item_key]
    own = _own_choices(it)
    if it["oracle"]["kind"] == "works":
        return {oid: _holds_after(it, o.get("node")) for oid, _, o in own}
    real = facts(it)
    return {oid: claim == real for (oid, _, _), claim in zip(own, _claims(it))}


def _same_as_the_operation(item: dict) -> bool:
    """The question's short code does what the operation's own line does here."""
    same = item["oracle"].get("same_as")
    if not same:
        return True
    steps, spec = TEMPLATES[same["operation"]]["pseudocode"], item["task"]["board"]
    if "line" in same:
        heap, env = _start(spec)
        _execute([steps[same["line"]]], heap, env)
        return _walk(heap, env[item["oracle"]["from"]])[0] == facts(item)
    heap, env = _start({"lists": spec["lists"]})
    _execute([steps[i] for i in same["lines"]], heap, env)
    return all(_walk(heap, env[name])[0] == values for name, values in item["oracle"]["want"].items())


def _shown_code_is_the_operations(item: dict) -> bool:
    """A line on screen is a line of the operation (or part of one), never one made up."""
    op = item["related"]["operation"]
    text = " ".join(TEMPLATES[op]["pseudocode"])
    return all(line in text for line in item["task"]["code"])


def _needed_for(skill: str, kcs: dict) -> set[str]:
    out, todo = set(), list(kcs[skill].get("prerequisite_ids") or [])
    while todo:
        k = todo.pop()
        if k not in out:
            out.add(k)
            todo += kcs[k].get("prerequisite_ids") or []
    return out


def check(version: str = VERSION) -> list[str]:
    """Everything that must hold before one of these questions is asked."""
    from . import catalog
    try:
        bank = items(version)
    except (OSError, ValueError, KeyError, BankError) as e:
        return [f"placement bank {version} unreadable: {e}"]
    kcs = catalog.kcs()
    units = {u.id: u.ops for u in curriculum.UNITS}
    problems: list[str] = []
    families: dict[str, str] = {}
    data = catalog.load()["items"]
    taken = {s["family"] for op in data["operations"].values() for s in op["steps"]}
    taken |= {op["ordering"]["family"] for op in data["operations"].values()} | {e["family"] for e in data["lab"].values()}

    def bad(key, text):
        problems.append(f"{key}: {text}")
    for key, it in bank.items():
        missing = [f for f in FIELDS if f not in it]
        if missing:
            bad(key, f"no {', '.join(missing)}")
            continue
        if it["use"] not in ("placement", "reserved"):
            bad(key, f"unknown use {it['use']!r}")
        if it["area"] not in AREAS:
            bad(key, f"unknown area {it['area']!r}")
        rel = it["related"]
        if rel.get("unit") not in units or rel.get("operation") not in units[rel["unit"]]:
            bad(key, f"related {rel} is not an operation of that unit")
        if it["skill"] not in kcs:
            bad(key, f"unknown skill {it['skill']}")
            continue
        ctx = it["context"]
        if any(k not in kcs for k in ctx) or it["skill"] in ctx or len(set(ctx)) != len(ctx):
            bad(key, f"context skills {ctx}")
        if not set(it["prerequisites"]) <= _needed_for(it["skill"], kcs):
            bad(key, f"{it['prerequisites']} are not all below {it['skill']} in the skill list")
        if it["family"] in families:
            bad(key, f"family {it['family']} is also {families[it['family']]}")
        families[it["family"]] = key
        for f in it["follow_ups"]:
            to, how = bank.get(f.get("item")), f.get("relation")
            holds = to is not None and f["item"] != key and {
                "same_skill": to["skill"] == it["skill"] and to["action"] == it["action"],
                "other_step": to["skill"] == it["skill"] and to["action"] != it["action"],
                "skill_below": to["skill"] in _needed_for(it["skill"], kcs),
                "same_operation": to["related"] == it["related"] and to["skill"] != it["skill"],
            }.get(how, False)
            if not holds:
                bad(key, f"follow-up {f} does not hold")
        mapped = catalog.target_map(key, "pick")
        if not is_own(key):
            if not key.startswith("lab:") or key[4:] not in LAB_TASKS:
                bad(key, "not a lab task")
            elif mapped is None or (mapped.kc, mapped.family, list(mapped.context)) != (it["skill"], it["family"], ctx):
                bad(key, "the skill here is not the one the server counts for it")
            elif it["mapping"] != "item_skills.v1" or "task" in it or "options" in it:
                bad(key, "a lab task keeps its content and its skill where they are")
            continue
        if mapped is not None or it["mapping"] != "proposed" or it["review"] not in ("unreviewed", "reviewed"):
            bad(key, "a new question's skill is a proposal, and no other file maps it")
        if it["family"] in taken:
            bad(key, f"family {it['family']} belongs to a counted question")
        problems += [f"{key}: {p}" for p in _check_question(key, it, version)]
    return problems


def _check_question(key: str, it: dict, version: str) -> list[str]:
    out: list[str] = []
    try:
        t, opts = it["task"], it["options"]
        b = board(t["board"])
        values = [n["value"] for n in b["nodes"]]
        if len(set(values)) != len(values):
            out.append("two nodes with one value cannot be told apart in its choices")
        if t["pick"] not in ("node", "option"):
            out.append(f"unknown pick {t['pick']!r}")
        if t["pick"] == "node" and sorted(map(str, (o.get("node") for o in opts))) != sorted(map(str, [*values, None])):
            out.append("a choice on the diagram needs an entry for every node and for NULL")
        if t["active_line"] is not None and not 0 <= t["active_line"] < len(t["code"]):
            out.append("the active line is not one of its lines")
        own = _own_choices(it)
        labels = [label for _, label, _ in own]
        if len(set(labels)) != len(labels) or len({oid for oid, _, _ in own}) != len(own):
            out.append("two choices look the same")
        right = [oid for oid, _, o in own if o.get("right")]
        if len(right) != 1:
            out.append(f"{len(right)} right choices")
        if any(bool(o.get("right")) == bool(o.get("error")) or (o.get("error") and not o.get("says"))
               for _, _, o in own):
            out.append("a wrong choice says what it does, and the right one has no error")
        if len({o["error"] for _, _, o in own if o.get("error")}) != len(own) - len(right):
            out.append("two wrong choices share one error")
        ran = verdicts(key, version)
        if [oid for oid, ok in ran.items() if ok] != right:
            out.append(f"running it, these hold: {[oid for oid, ok in ran.items() if ok]}, marked right: {right}")
        if not _same_as_the_operation(it):
            out.append("its short code does not do what the operation's own line does")
        if not _shown_code_is_the_operations(it):
            out.append("a line on screen is not a line of the operation")
    except (KeyError, TypeError, ValueError, StopIteration, px.CompileError, px.RuntimeFault, BankError) as e:
        out.append(f"cannot be run ({type(e).__name__}: {e})")
    return out


def texts(version: str = VERSION) -> list[tuple[str, str, str]]:
    """Every line of the new questions a learner can read, for the teacher's sheet:
    (item key, which part, the text). Which choice is right is not in it."""
    out = []
    for key, it in items(version).items():
        if not is_own(key):
            continue
        t = it["task"]
        out += [(key, part, t[part]) for part in ("title", "prompt", "caption") if t.get(part)]
        if t["pick"] == "option":
            out += [(key, f"choice:{o['id']}", o["label"]) for o in it["options"]]
    return out


def meta(item_key: str, version: str = VERSION) -> dict:
    """An entry without its content, for a record or a teacher (never for a page)."""
    it = items(version)[item_key]
    return copy.deepcopy({k: it[k] for k in FIELDS})

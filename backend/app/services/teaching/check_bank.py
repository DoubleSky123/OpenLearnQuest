"""New questions for what the lessons' own questions could not check (TA6.6):
app/data/teaching/check_bank.v1.json (`ck1`), item keys `ck:R1` ... `ck:S4`.

Without them an operation could stay "Done" for ever and never be "Checked": the rubric asks for
the smallest lists and first positions, and no question asked about them; many steps had only the
lessons' own questions, so a learner who took a hint on each had none left to be checked on; and a
learner whose first fill-in and first ordering both went wrong had no way left to show the whole
operation. So every step, every case and every whole operation has at least one question here (or
in the entry lab) that practice can never use up: teaching_coverage.py counts them.

What one question shows (`shows`):
  line    a step of the operation (its family is the step's own, as in item_skills.v1.json)
  case    a boundary case of the operation (rubric `boundary_cases` names the question)
  whole   the whole operation, written another way (the family of its ordering question)
  skill   nothing of an operation: one of the basics no step of an operation shows on its own (reading
          an arrow, moving a pointer, a new node). A question about a board, with a family of its own

They are asked only as a check, one try and no hints, and an answer COUNTS: `target_map` gives its
skill and family, and the rubric that names this bank (`check_bank` in rubric.v2.json) reads it.
Under an older rubric they do not exist. File, rubric and mapping are drafts until a teacher has
read them. They never count for the course's own record, and they record or clear no mistake.

About an operation no question asks for a guess: each asks which choice makes the program right, as
the lessons do. `check` runs every choice (pseudo_exec.judge) on the list shown and on a spread of
others, the smallest ones included: one choice holds on all of them, every other fails. For an
ordering it computes every right order, and that the extra line can stand in for no other. A
question about a board has one board: its lines are run there, as for the first questions
(placement_bank.facts), and each choice says what is true after them, or is itself the line to run.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from .. import curriculum
from .. import pseudo_exec as px
from ..static_questions import TEMPLATES
from . import placement_bank as pb

VERSION = "ck1"
FILES = {"ck1": "check_bank.v1.json"}
PREFIX = "ck:"
BLANK = "___"
KINDS = ("line", "order", "board")
FIELDS = ("version", "kind", "operation", "unit", "skill", "family", "facet", "shows", "review", "title", "prompt",
          "caption", "board", "works")
SAME_FOR_ALL = {"returnfalse"}      # how every search for a loop says that there is none
# Lists the lessons never put on screen, and the rubric's cases are about.
_SMALL = {
    "insertAtHead": [px.Instance((), value=5)],
    "removeAtHead": [px.Instance((3,))],
    "insertAtPosition": [px.Instance(v, value=7, index=1) for v in ((3,), (3, 5), (3, 5, 9))],
    "removeAtPosition": [px.Instance((4, 6), index=1)],
    "deleteEntireList": [px.Instance((4,))],
    "reverseList": [px.Instance((4,))],
    "detectCycle": [px.Instance((4,)), px.Instance((4,), cycle_to=0), px.Instance((4, 6)), px.Instance((4, 6), cycle_to=0),
                    px.Instance((4, 6), cycle_to=1)],
    "mergeSortedLists": [px.Instance((), l2=(1, 3)), px.Instance((1, 3), l2=()), px.Instance((), l2=())],
    "sortList": [px.Instance((5, 2)), px.Instance((2, 5))],
}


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
    return items()[item_key]["title"]


@lru_cache(maxsize=2)
def basics(version: str = VERSION) -> dict[str, tuple[str, ...]]:
    """skill -> its questions about a board, for the skills no operation shows."""
    out: dict[str, tuple] = {}
    for key, it in items(version).items():
        if it["shows"].get("skill"):
            out[it["skill"]] = (*out.get(it["skill"], ()), key)
    return out


def _statements(code: str) -> set[str]:
    """The single statements and conditions in some code, however it is spaced."""
    return {x for x in re.split(r"[;{}]", re.sub(r"\s+", "", code.replace("{value}", "value"))) if x}


def _on_page(item: dict) -> set[str]:
    """What has been read once a question is over: its program with the right choice in it."""
    right = [o["code"] for o in item.get("options", ()) if o.get("right") and "code" in o]
    lines = [*item.get("code", ()), *item.get("lines", ())]
    if right and any("line" in o for o in item["options"]):
        lines += right
    elif right:
        lines = [x.replace(BLANK, right[0], 1) for x in lines] if any(BLANK in x for x in lines) else [*lines, *right]
    return set().union(*map(_statements, lines)) if lines else set()


def _answer(item: dict) -> set[str]:
    """The line a question asks for, as it reads when it is filled in. Empty for an ordering and for a
    choice in words: there is no line to have read."""
    right = next((o for o in item.get("options", ()) if o.get("right")), {})
    if "code" not in right:
        return set()
    at = next((x for x in item["code"] if BLANK in x), None)
    if at is None or ";" in right["code"]:
        return _statements(right["code"])
    return {x.replace(BLANK, re.sub(r"\s+", "", right["code"]), 1) for x in _statements(at) if BLANK in x}


@lru_cache(maxsize=2)
def _prints(version: str = VERSION) -> dict[str, tuple[str, ...]]:
    bank = items(version)
    page, asked = {k: _on_page(it) for k, it in bank.items()}, {k: _answer(it) for k, it in bank.items()}
    return {k: tuple(o for o, it in bank.items() if o != k and it["operation"] == bank[k]["operation"] and asked[o] and asked[o] <= page[k])
            for k in bank}


def prints(item_key: str, version: str = VERSION) -> tuple[str, ...]:
    """The questions about the same operation whose right line stands in this one, word for word. Who has
    had this one has read their answer, so theirs would be no first look: `check` allows it only for a
    line no program can do without (SAME_FOR_ALL). It is why each question has names of its own."""
    return _prints(version).get(item_key, ())


# ── one question ───────────────────────────────────────────────────────────────

def _said(item: dict, code: str) -> str:
    """A line as the page shows it: the number itself, not the name of its place."""
    value = item["board"].get("value")
    return code if value is None else code.replace("{value}", str(value))


def _board_question(item: dict) -> dict:
    """A question about a board in the first questions' shape, for their executor."""
    return {"task": {"board": item["board"], "pick": item["pick"], "code": item["code"]}, "options": item["options"], "oracle": item["oracle"]}


def _own(item: dict) -> list[tuple[str, str, dict]]:
    """(this file's id, label, the option) of a question about a board. A node is picked on the diagram."""
    if item["pick"] == "node":
        return pb._own_choices(_board_question(item))
    return [(o["id"], o.get("label") or o["code"], o) for o in item["options"]]


def _label(item: dict, option: dict) -> str:
    if "code" not in option:
        return option["label"]
    code = _said(item, option["code"])
    return f"Line {option['line'] + 1}: {code}" if "line" in option else code


def public(item_key: str, version: str = VERSION) -> dict:
    """What the page may show, in the lab tasks' shape: no answer, and nothing about what it checks.
    The choices keep this file's ids until tasks.build makes them opaque."""
    it = items(version)[item_key]
    out = {"key": item_key[len(PREFIX):], "phase": "practice", "title": it["title"], "prompt": it["prompt"],
           "board": pb.board({k: it["board"][k] for k in ("lists", "run") if k in it["board"]}), "caption": it["caption"],
           "code": [], "active_line": None}
    if it["kind"] == "board":
        return {**out, "interaction": "choice", "pick": it["pick"], "code": list(it["code"]), "active_line": it["active_line"],
                "choices": [{"id": oid, "label": label} for oid, label, _ in _own(it)]}
    if it["kind"] == "order":
        lines = [(f"l{i}", x) for i, x in enumerate(it["lines"])] + [(f"x{i}", x) for i, x in enumerate(it["extra"])]
        return {**out, "interaction": "order", "pick": "order", "slots": len(it["lines"]),
                "choices": [{"id": i, "label": _said(it, x)} for i, x in lines]}
    code = [_said(it, x) for x in it["code"]]
    return {**out, "interaction": "choice", "pick": "option", "code": code,
            "active_line": next((i for i, x in enumerate(code) if BLANK in x), None),
            "choices": [{"id": o["id"], "label": _label(it, o)} for o in it["options"]]}


def private(item_key: str, version: str = VERSION) -> dict:
    """The answer key an instance keeps, and what is said after a miss."""
    it = items(version)[item_key]
    if it["kind"] == "order":
        key = {"orders": [[f"l{i}" for i in order] for order in it["orders"]], "tell": {}}
    elif it["kind"] == "board":
        own = _own(it)
        key = {"answer": next(oid for oid, _, o in own if o.get("right")), "tell": {oid: o["does"] for oid, _, o in own if o.get("does")}}
    else:
        key = {"answer": next(o["id"] for o in it["options"] if o.get("right")),
               "tell": {o["id"]: o["does"] for o in it["options"] if not o.get("right")}}
    return {**key, "works": it["works"], "bank": version, "item_version": it["version"]}


def told(private: dict, pick: dict) -> str:
    """What a missed one says: what the choice did, then what works and why."""
    own = (private.get("ids") or {}).get(pick.get("choice_ref"))
    return " ".join(x for x in ((private.get("tell") or {}).get(own), private.get("works")) if x)


# ── the check: every choice is run ─────────────────────────────────────────────

def shown_on(item: dict) -> px.Instance:
    b = item["board"]
    lists = dict(b["lists"])
    first = lists["l1"] if "l1" in lists else lists["head"]
    return px.Instance(tuple(first), value=b.get("value"), index=b.get("index"), l2=tuple(lists["l2"]) if "l2" in lists else None)


def boards(item: dict) -> list[px.Instance]:
    """The list on screen, the smallest ones, and the spread the lessons' own questions are proved on."""
    op = item["operation"]
    return [shown_on(item), *_SMALL.get(op, ()), *px.instances(op, TEMPLATES[op])]


def program(item: dict, option: dict) -> list[str]:
    code = list(item["code"])
    if "line" in option:
        code[option["line"]] = option["code"]
        return code
    return [x.replace(BLANK, option["code"], 1) for x in code]


def verdicts(item: dict) -> dict[str, tuple[bool, bool]]:
    """Each choice, run: (right on the list shown, right on every list)."""
    op, all_ = item["operation"], boards(item)
    return {o["id"]: (px.judge(op, program(item, o), all_[0]).correct, px.check_program(op, program(item, o), all_, stop_on_fail=True).correct)
            for o in item["options"]}


def _runs_to(item: dict, code: str) -> bool:
    """Does this one line do what the question asks, and leave the list as it is?"""
    heap, env = pb._start(item["board"])
    before = pb._walk(heap, env["head"])
    try:
        pb._execute([code], heap, env)
    except (px.CompileError, px.RuntimeFault):
        return False
    for name, what in item["oracle"]["want"].items():
        got = env.get(name)
        if (got.id != what["node"] if isinstance(got, px.Ref) else True) if "node" in what else got != what["value"]:
            return False
    return pb._walk(heap, env["head"]) == before


def board_verdicts(item: dict) -> dict[str, bool]:
    """Each choice of a question about a board, run there."""
    if item["oracle"]["kind"] == "code":
        return {oid: _runs_to(item, o["code"]) for oid, _, o in _own(item)}
    q = _board_question(item)
    real = pb.facts(q)
    return {oid: claim == real for (oid, _, _), claim in zip(_own(item), pb._claims(q))}


def _check_board(it: dict, taken: set) -> list[str]:
    out, own = [], _own(it)
    if it["family"] in taken:
        out.append(f"family {it['family']} belongs to another question")
    if it["facet"] != ("construct" if it["oracle"]["kind"] == "code" else "predict"):
        out.append("a line to choose is `construct`, what a line does is `predict`")
    if len({label for _, label, _ in own}) != len(own) or len({oid for oid, _, _ in own}) != len(own):
        out.append("two choices look the same")
    right = [oid for oid, _, o in own if o.get("right")]
    if len(right) != 1:
        out.append(f"{len(right)} right choices")
    if any(bool(o.get("right")) == bool(o.get("does")) for _, _, o in own):
        out.append("a wrong choice says what it does, and only a wrong one")
    if (holds := [oid for oid, ok in board_verdicts(it).items() if ok]) != right:
        out.append(f"running it, these hold: {holds}, marked right: {right}")
    return out


def _families() -> dict[str, dict]:
    """operation -> {step line: (skill, family)}, and the ordering question's under None."""
    from . import catalog
    return {op: {**{s["line"]: (s["kc"], s["family"]) for s in e["steps"]}, None: (e["ordering"]["kc"], e["ordering"]["family"])}
            for op, e in catalog.load()["items"]["operations"].items()}


def _check_line(it: dict) -> list[str]:
    out = []
    blanks = sum(x.count(BLANK) for x in it["code"])
    changes = ["line" in o for o in it["options"]]
    if blanks != (0 if all(changes) else 1) or (any(changes) and not all(changes)):
        out.append("one blank, or every choice changes a line")
    ids, labels = [o["id"] for o in it["options"]], [_label(it, o) for o in it["options"]]
    if len(set(ids)) != len(ids) or len(set(labels)) != len(labels):
        out.append("two choices look the same")
    right = [o["id"] for o in it["options"] if o.get("right")]
    if len(right) != 1:
        out.append(f"{len(right)} right choices")
    if any(bool(o.get("right")) == bool(o.get("does")) for o in it["options"]):
        out.append("a wrong choice says what it does, and only a wrong one")
    ran = verdicts(it)
    if [i for i, (_, everywhere) in ran.items() if everywhere] != right:
        out.append(f"running it, these hold everywhere: {[i for i, (_, x) in ran.items() if x]}, marked right: {right}")
    if any(here and i not in right for i, (here, _) in ran.items()) and not any(w in it["prompt"] for w in ("longer", "every")):
        out.append("a wrong choice works on the list shown, and the question does not say that it has to work for others")
    return out


def _check_order(it: dict) -> list[str]:
    out = []
    lines = [*it["lines"], *it["extra"]]
    if len(set(lines)) != len(lines):
        out.append("two lines look the same")
    op, all_ = it["operation"], boards(it)
    if px.valid_orders(op, it["lines"], all_) != it["orders"]:
        out.append(f"the right orders are {px.valid_orders(op, it['lines'], all_)}")
    for x in it["extra"]:
        if (used := px.usable_in_place_of(op, it["lines"], x, all_)) is not None:
            out.append(f"the extra line works in this program: {used[1]}")
    if it["lines"] == TEMPLATES[op]["pseudocode"]:
        out.append("this is the lesson's own program")
    return out


def check(version: str = VERSION) -> list[str]:
    """Everything that must hold before one of these questions is asked."""
    from . import assessment, catalog, unit_bank
    try:
        bank = items(version)
    except (OSError, ValueError, KeyError, pb.BankError) as e:
        return [f"check bank {version} unreadable: {e}"]
    units = {op: u.id for u in curriculum.UNITS for op in u.ops}
    maps, facets = _families(), set(assessment.rubric()["facets"])
    known_ = {f: kc for steps in maps.values() for kc, f in steps.values()} | {
        e["family"]: e["kc"] for e in catalog.load()["items"]["lab"].values()}
    other = {x["family"] for v in pb.FILES for x in pb.items(v).values()} | {x["family"] for x in unit_bank.items().values()}
    seen_: set[str] = set()
    problems: list[str] = []
    for key, it in bank.items():
        def bad(text, key=key):
            problems.append(f"{key}: {text}")
        missing = [f for f in FIELDS if f not in it]
        if missing:
            bad(f"no {', '.join(missing)}")
            continue
        op, shows = it["operation"], it["shows"]
        if not is_own(key):
            bad("a question of this bank is named ck:...")
        if it["kind"] not in KINDS or units.get(op) != it["unit"] or it["facet"] not in facets or it["review"] not in ("unreviewed", "reviewed"):
            bad("kind, unit, facet or review")
            continue
        if it["skill"] not in catalog.kcs():
            bad(f"unknown skill {it['skill']}")
        if (not shows or not set(shows) <= {"line", "case", "whole", "skill"} or bool(shows.get("whole")) != (it["kind"] == "order")
                or (shows == {"skill": True}) != (it["kind"] == "board")):
            bad(f"it shows {shows}")
        if "line" in shows or shows.get("whole"):
            if maps[op].get(shows.get("line")) != (it["skill"], it["family"]):
                bad(f"that step belongs to {maps[op].get(shows.get('line'))}")
        elif it["family"] in known_:
            bad(f"family {it['family']} belongs to a step it does not say it shows")
        try:
            for text in (_check_line(it) if it["kind"] == "line" else _check_order(it) if it["kind"] == "order"
                         else _check_board(it, other | seen_)):
                bad(text)
            if it["kind"] == "board":
                seen_.add(it["family"])
        except Exception as e:                                  # noqa: BLE001 - a broken question is a finding
            bad(f"cannot be run: {type(e).__name__} {e}")
    for key in bank if not problems else ():
        problems += [f"{key}: it prints the line {o} asks for" for o in prints(key, version) if not _answer(bank[o]) <= SAME_FOR_ALL]
    return problems


def texts(version: str = VERSION) -> list[tuple[str, str, str]]:
    """Every line a learner can read, for the teacher's sheet: (where, key, text)."""
    out = []
    for key, it in items(version).items():
        where = "A check on one's own"
        out += [(where, f"{key}:{part}", it[part]) for part in ("title", "prompt", "caption")]
        if it["kind"] == "board":
            out += [(where, f"{key}:choice:{oid}", label) for oid, label, _ in _own(it)]
            out += [(where, f"{key}:tell:{oid}", o["does"]) for oid, _, o in _own(it) if o.get("does")]
        else:
            out += [(where, f"{key}:choice:{o['id']}", _label(it, o)) for o in it.get("options", ())]
            out += [(where, f"{key}:tell:{o['id']}", o["does"]) for o in it.get("options", ()) if o.get("does")]
        out.append((where, f"{key}:tell:works", it["works"]))
    return out

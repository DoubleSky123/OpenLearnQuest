"""The items the Tutor Agent can serve, as instances (doc 02, 03.2, 07.4).

Six sources, one shape:
  lab:<task>               a hand-reviewed lab task (adaptive_lessons.TASKS): diagram
                           predictions, links, the tail blank, find / fix, order, demos
  op:<operation>:<type>    an authored game question (fill_blank / find_bug / ordering)
                           from the static generators: no model call, item-harness checked
  ta:<key>                 the Tutor Agent's own reviewed items (items.ITEMS: the explain-back
                           after the tail scenario); never a plan item, never a sample
  pb:<question>            a question of a placement-first run (placement_bank.py, its own
                           versions): never a lesson or plan item, no skill counted
  ub:<question>            a short practice question for the first ideas of Unit 1
                           (unit_bank.py, TA6.6 E): practice only, no skill counted
  ck:<question>            a question the lessons' own bank had missing (check_bank.py): asked
                           only as a check, and its answer counts under rubric v2

Every instance is split in two:
  public   what the page may show. Option and block ids are opaque per instance
           (the lab's own ids name the answer: "preserve", "decoy"); find_bug's fix
           options are only revealed once the line is found (they look like the
           buggy line, so showing them early points at it).
  private  answers, the original payload, per-option misconception tags (execution,
           misconception_model.item_tags). Never serialised to a student.
"""
from __future__ import annotations

import copy
import random
import re
from dataclasses import dataclass, field

from .. import adaptive_controller as lab
from .. import misconception_model, misconceptions as mc
from .. import rand
from ..adaptive_lessons import TASKS as LAB_TASKS
from ..static_questions import TEMPLATES
from . import items as ta_items
from . import check_bank, placement_bank, unit_bank
from .contracts import INSTANCE_PREFIX

BANK_VERSION = "tb1"           # bump when an item's content or split changes
QUESTION_TYPES = ("fill_blank", "find_bug", "ordering")
LEVEL = {"fill_blank": 1, "find_bug": 2, "ordering": 3}
BOARD_KEYS = ("initialNodes", "operationValue", "operationPosition", "goalPattern", "isMerge",
              "l1Values", "l2Values", "cycleTo")
# The lab tasks the agent may serve (the rest are demos, shown as help).
LAB_ANSWERABLE = tuple(k for k, t in LAB_TASKS.items() if t.phase != "demo")
LAB_DEMOS = tuple(k for k, t in LAB_TASKS.items() if t.phase == "demo")


@dataclass
class Built:
    item_key: str
    exposure_key: str
    public: dict
    private: dict
    board: dict | None
    targets: list[str] = field(default_factory=list)
    # target -> its exposure key: the same blank / bug / order seen again is not new
    # evidence, whatever the board's values (doc 3.1)
    target_keys: dict[str, str] = field(default_factory=dict)
    bank_version: str = BANK_VERSION


def new_instance_id() -> str:
    from . import runtime
    return INSTANCE_PREFIX + runtime.hex24()


def item_keys() -> list[str]:
    """Every servable item key (the candidate universe before any filter). A placement
    question is not in it: only a placement-first run asks one. Nor is a `ck:` question: only a
    check asks one (assessment.bank has it)."""
    keys = [f"lab:{k}" for k in LAB_ANSWERABLE]
    keys += [f"op:{op}:{t}" for op in TEMPLATES for t in QUESTION_TYPES]
    return keys


def parse(item_key: str) -> tuple[str, str, str | None]:
    """('lab', task, None), ('op', operation, type), ('ta', key, None), ('pb', question,
    None), ('ub', question, None) or ('ck', question, None); ValueError for anything else."""
    parts = item_key.split(":")
    if len(parts) == 2 and parts[0] == "lab" and parts[1] in LAB_TASKS:
        return "lab", parts[1], None
    if len(parts) == 2 and parts[0] == "ta" and parts[1] in ta_items.ITEMS:
        return "ta", parts[1], None
    if placement_bank.is_own(item_key) and any(item_key in placement_bank.items(v) for v in placement_bank.FILES):
        return "pb", parts[1], None
    if unit_bank.known(item_key):
        return "ub", parts[1], None
    if check_bank.known(item_key):
        return "ck", parts[1], None
    if len(parts) == 3 and parts[0] == "op" and parts[1] in TEMPLATES and parts[2] in QUESTION_TYPES:
        return "op", parts[1], parts[2]
    raise ValueError(f"Unknown item {item_key!r}.")


def build(item_key: str, *, intra: int | None = None, seed: int = 0, target_misconception: str | None = None,
          rng: random.Random | None = None, bank: str | None = None) -> Built:
    """`bank`: the placement bank's version the attempt began with (a `pb:` question only)."""
    source, a, b = parse(item_key)
    rng = rng or random.Random()
    if source == "pb":
        return _build_pb(item_key, bank or placement_bank.VERSION, rng)
    if source == "ub":
        return _build_ub(item_key)
    if source == "ck":
        return _build_ck(item_key, rng)
    if source == "lab":
        return _build_lab(a, rng)
    if source == "ta":
        return _build_ta(a, rng)
    return _build_game(a, b, intra=intra, seed=seed, target=target_misconception, rng=rng)


def at(item_key: str, *, seed: int, form: int, intra: int | None = None, target_misconception: str | None = None,
       bank: str | None = None) -> Built:
    """The item on the board of one seed: the same seed and form give the same board, options and
    ids every time. `form`: which blank set or variant."""
    with rand.seeded(seed):
        return build(item_key, intra=intra, seed=form, target_misconception=target_misconception, rng=random.Random(seed), bank=bank)


# ── lab tasks ──────────────────────────────────────────────────────────────────

_LAB_TAGS: dict[str, dict[str, list[str]]] = {}


def _lab_tags(key: str) -> dict[str, list[str]]:
    """Execution tags for a lab task whose blank is a template line (the tail
    blank is insertAtTail's last line): option label -> misconception ids."""
    if key in _LAB_TAGS:
        return _LAB_TAGS[key]
    t = LAB_TASKS[key]
    out: dict[str, list[str]] = {}
    steps = TEMPLATES.get(t.operation, {}).get("pseudocode")
    if steps and t.interaction == "order":
        # a line that is not one of the template's steps (the decoy), wherever it lands
        from ..item_quality import symbolic
        value = next((int(m.group(1)) for _, label in t.options
                      for m in [re.search(r"createNode\((\d+)\)", label)] if m), None)
        template = {symbolic(s, value) for s in steps}
        for oid, label in t.options:
            sym = symbolic(label, value)
            if sym not in template:
                out[oid] = sorted(mc.tag_distractor(t.operation, list(steps), sym))
        _LAB_TAGS[key] = out
        return out
    if steps and t.options and t.answer and t.active_line is not None and "___" in (t.code[t.active_line] if t.code else ""):
        line = t.active_line
        if line < len(steps) and t.code[line].replace("___", t.answer, 1) == steps[line]:
            for oid, _label in t.options:
                if oid != t.answer:
                    out[oid] = sorted(mc.tag_blank(t.operation, list(steps), line, t.answer, oid))
    _LAB_TAGS[key] = out
    return out


def _build_lab(key: str, rng: random.Random) -> Built:
    t = LAB_TASKS[key]
    public = copy.deepcopy(lab._public_task(key))
    public.update(kind="lab", item_key=f"lab:{key}")
    private = {"source": "lab", "task": key, "phase": t.phase, "interaction": t.interaction,
               "operation": t.operation or None, "tags": _lab_tags(key)}
    if t.phase == "demo":
        return Built(f"lab:{key}", f"lab:{key}", public, private, t.board, [], {})
    # Explicit options (and the order task's lines) get opaque ids: the lab's own
    # ids say what they are. Node picks keep the board's node ids.
    if t.options or t.interaction == "order":
        ids = [f"o{i}" for i in range(1, len(public["choices"]) + 1)]
        rng.shuffle(ids)
        to_lab = {}
        for choice, oid in zip(public["choices"], ids):
            to_lab[oid] = choice["id"]
            choice["id"] = oid
        if t.interaction == "order":
            rng.shuffle(public["choices"])
        private["ids"] = to_lab
    return Built(f"lab:{key}", f"lab:{key}", public, private, t.board, ["pick"], {"pick": f"lab:{key}"})


def _build_ta(key: str, rng: random.Random) -> Built:
    """A Tutor Agent item: shaped like a lab choice task (the page draws it the same
    way), options opaque per instance."""
    public = ta_items.public(key)
    public.update(kind="lab", item_key=f"ta:{key}")
    ids = [f"o{i}" for i in range(1, len(public["choices"]) + 1)]
    rng.shuffle(ids)
    to_own = {}
    for choice, oid in zip(public["choices"], ids):
        to_own[oid] = choice["id"]
        choice["id"] = oid
    rng.shuffle(public["choices"])
    private = {"source": "ta", "task": key, "phase": "explain", "interaction": "choice", "operation": "insertAtTail",
               "ids": to_own, "tags": copy.deepcopy(ta_items.ITEMS[key]["tags"])}
    return Built(f"ta:{key}", f"ta:{key}", public, private, public["board"], ["pick"], {"pick": f"ta:{key}"})


def _build_pb(item_key: str, bank: str, rng: random.Random) -> Built:
    """A placement question, shaped like a lab choice task (the page draws it the same way).
    Options get opaque ids and a new order each time, "Not sure" last; a node pick keeps the
    board's node ids. The instance keeps its own answer key (placement_bank.private)."""
    public = placement_bank.public(item_key, bank)
    public.update(kind="lab", item_key=item_key)
    entry = placement_bank.items(bank)[item_key]
    private = {"source": "pb", "task": public["key"], "phase": public["phase"], "interaction": "choice",
               "operation": entry["related"]["operation"], "tags": {}, **placement_bank.private(item_key, bank)}
    if public["pick"] == "option":
        own, unsure = public["choices"][:-1], public["choices"][-1]
        rng.shuffle(own)
        ids = [f"o{i}" for i in range(1, len(own) + 2)]
        rng.shuffle(ids)
        public["choices"] = [*own, unsure]
        private["ids"] = {}
        for choice, oid in zip(public["choices"], ids):
            private["ids"][oid] = choice["id"]
            choice["id"] = oid
    return Built(item_key, item_key, public, private, public["board"], ["pick"], {"pick": item_key}, bank)


def _build_ub(item_key: str) -> Built:
    """A Unit 1 practice question, shaped like a lab choice task: a pick on the diagram, so
    the choices keep the board's node ids. No misconception tags: what a wrong choice missed
    is this bank's own word (unit_bank.private)."""
    public = unit_bank.public(item_key)
    public.update(kind="lab", item_key=item_key)
    entry = unit_bank.items()[item_key]
    private = {"source": "ub", "task": public["key"], "phase": "practice", "interaction": "choice",
               "operation": entry["operation"], "tags": {}, **unit_bank.private(item_key)}
    return Built(item_key, item_key, public, private, public["board"], ["pick"], {"pick": item_key}, unit_bank.VERSION)


def _build_ck(item_key: str, rng: random.Random) -> Built:
    """A question of the check bank, shaped like a lab choice or ordering task. The choices get
    opaque ids and a new order each time. No misconception tags: what a wrong choice did is that
    bank's own word (check_bank.told)."""
    public = check_bank.public(item_key)
    public.update(kind="lab", item_key=item_key)
    entry = check_bank.items()[item_key]
    private = {"source": "ck", "task": public["key"], "phase": "practice", "interaction": public["interaction"],
               "operation": entry["operation"], "tags": {}, **check_bank.private(item_key), "ids": {}}
    if public["pick"] == "node":                      # picked on the diagram: its nodes keep their ids
        private["ids"] = {c["id"]: c["id"] for c in public["choices"]}
        return Built(item_key, item_key, public, private, public["board"], ["pick"], {"pick": item_key}, check_bank.VERSION)
    rng.shuffle(public["choices"])
    ids = [f"o{i}" for i in range(1, len(public["choices"]) + 1)]
    rng.shuffle(ids)
    for choice, oid in zip(public["choices"], ids):
        private["ids"][oid] = choice["id"]
        choice["id"] = oid
    return Built(item_key, item_key, public, private, public["board"], ["pick"], {"pick": item_key}, check_bank.VERSION)


def shown_keys(item_key: str | None, target_keys: dict) -> list[str]:
    """The exposure keys of a fill-in's lines that were on screen filled in and not asked (the
    easy setting asks two of them, `target_keys`): their right code was read, so a blank there
    later is not a first look. Worked out from the item itself, so it holds for every fact
    ever written. Nothing for any other kind of exercise."""
    parts = (item_key or "").split(":")
    if len(parts) != 3 or parts[0] != "op" or parts[2] != "fill_blank" or parts[1] not in TEMPLATES:
        return []
    return [f"{parts[1]}:fill_blank:line{i}" for i in range(len(TEMPLATES[parts[1]]["pseudocode"]))
            if f"line{i}" not in target_keys]


# ── game questions ─────────────────────────────────────────────────────────────

def _generate(operation: str, qtype: str, intra, seed, target) -> dict:
    from ..claude_service import generate_question
    return generate_question(operation, "engaged", LEVEL[qtype], intra, seed, target, static_only=True)


def _board(q: dict) -> dict:
    return {k: copy.deepcopy(q[k]) for k in BOARD_KEYS if k in q}


def _opaque(labels: list[str], prefix: str, rng: random.Random) -> list[tuple[str, str]]:
    ids = [f"{prefix}{i}" for i in range(1, len(labels) + 1)]
    rng.shuffle(ids)
    return list(zip(ids, labels))


def _build_game(operation: str, qtype: str, *, intra, seed, target, rng: random.Random) -> Built:
    q = _generate(operation, qtype, intra, seed, target)
    if q.get("question_type") != qtype:
        raise ValueError(f"{operation} {qtype}: the generator returned {q.get('question_type')!r}")
    tags = misconception_model.item_tags(q)
    base = {"kind": qtype, "item_key": f"op:{operation}:{qtype}", "operation": operation,
            "title": q.get("title"), "board": _board(q)}
    private = {"source": "game", "qtype": qtype, "operation": operation, "variant": q.get("variant"),
               "question": q, "tags": tags, "target_misconception": q.get("target_misconception")}

    if qtype == "fill_blank":
        slots, grading = [], {}
        for b in sorted(q["blanks"], key=lambda b: b["line"]):
            sid = f"line{b['line']}"
            opts = _opaque(list(b["options"]), "o", rng)
            opts.sort(key=lambda p: b["options"].index(p[1]))        # the generator's shuffle
            slots.append({"slot_id": sid, "line": b["line"],
                          "options": [{"id": i, "label": lab_} for i, lab_ in opts]})
            grading[sid] = {"line": b["line"], "answer": next(i for i, lab_ in opts if lab_ == b["answer"]),
                            "labels": dict(opts), "answer_text": b["answer"]}
        public = {**base, "pseudocode": list(q["pseudocode"]), "slots": slots}
        private.update(slots=grading, order=[s["slot_id"] for s in slots])
        return Built(public["item_key"], f"{operation}:fill_blank", public, private, public["board"],
                     [s["slot_id"] for s in slots],
                     {s["slot_id"]: f"{operation}:fill_blank:{s['slot_id']}" for s in slots})

    if qtype == "find_bug":
        opts = _opaque(list(q["options"]), "f", rng)
        opts.sort(key=lambda p: q["options"].index(p[1]))
        public = {**base, "pseudocode": list(q["pseudocode"]),
                  "fix_options": [{"id": i, "label": lab_} for i, lab_ in opts]}
        private.update(bug_line=q["bug_line"], fix=next(i for i, lab_ in opts if lab_ == q["fix"]),
                       labels=dict(opts), fix_text=q["fix"], buggy_text=q["pseudocode"][q["bug_line"]])
        base_key = f"{operation}:find_bug:{q.get('variant') or 'bug'}"
        return Built(public["item_key"], base_key, public, private, public["board"], ["line", "fix"],
                     {"line": f"{base_key}:line", "fix": f"{base_key}:fix"})

    # ordering: the template's steps plus the distractors, one shuffled pool
    lines = [("step", i, code) for i, code in enumerate(q["pseudocode"])]
    lines += [("distractor", j, code) for j, code in enumerate(q.get("distractors") or [])]
    ids = [f"b{i}" for i in range(1, len(lines) + 1)]
    rng.shuffle(ids)
    blocks = {bid: {"role": role, "index": idx, "label": code} for bid, (role, idx, code) in zip(ids, lines)}
    shown = list(blocks)
    rng.shuffle(shown)
    public = {**base, "blocks": [{"id": b, "label": blocks[b]["label"]} for b in shown],
              "slots": len(q["pseudocode"])}
    private.update(blocks=blocks, valid_orders=[list(o) for o in q.get("validOrders") or [q["correctOrder"]]],
                   steps=len(q["pseudocode"]))
    return Built(public["item_key"], f"{operation}:ordering", public, private, public["board"], ["order"],
                 {"order": f"{operation}:ordering"})


# ── what the page sees now ─────────────────────────────────────────────────────

def view(public: dict, progress: dict | None) -> dict:
    """The instance as the page may show it at this point of the student's work:
    fix options only after the line is found; solved blanks / the found line filled in."""
    v = copy.deepcopy(public)
    progress = progress or {}
    solved = progress.get("solved") or {}
    if v.get("kind") == "find_bug":
        if "line" not in solved:
            v.pop("fix_options", None)
            v["phase"] = "line"
        else:
            v["phase"] = "fix" if "fix" not in solved else "done"
            v["found_line"] = solved["line"].get("line")
            if "fix" in solved:
                v["fixed_text"] = solved["fix"].get("text")
    elif v.get("kind") == "fill_blank":
        for s in v["slots"]:
            if s["slot_id"] in solved:
                s["filled"] = solved[s["slot_id"]].get("text")
        open_ = [s["slot_id"] for s in v["slots"] if s["slot_id"] not in solved]
        v["active_slot"] = open_[0] if open_ else None
    v["attempts"] = dict(progress.get("attempts") or {})
    return v

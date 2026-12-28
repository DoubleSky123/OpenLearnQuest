"""TA6.6 Phase A: what the teaching bank asks, what each answer counts for today, and what is
missing (docs/tutor-agent/TA6.6.md sections 3, 6 and 8; the findings are in
docs/tutor-agent/TA6.6-bank-audit.md). Free and read-only: no model call, no student data,
and nothing here changes a question, a skill or a score.

    cd backend
    ../venv/Scripts/python.exe teaching_bank_audit.py                     # the summary
    ../venv/Scripts/python.exe teaching_bank_audit.py --op insertAtTail   # one operation, step by step
    ../venv/Scripts/python.exe teaching_bank_audit.py --out ../docs/tutor-agent/evaluation/ta6.6-bank-review
                                    # the review sheet for a teacher (.xlsx) and the same data (.json).
                                    # A sheet that someone has changed is never written over
    ../venv/Scripts/python.exe teaching_bank_audit.py --pool              # also count the AI question pool
                                    # (reads the local database, writes nothing)

Where the facts come from
  the code the server runs   the skill map (catalog), the questions as a lesson builds them (tasks), who
                             grades what (grading), the mistake a choice is linked to (misconceptions, by
                             running the program), whether an answer after help still counts
                             (projection.fold) and what can be verified, also after a mistake (the judge
                             in assessment). The last two get a made-up learner's record
  bank_notes.v1.json         the one part that is a reading: what each step asks in plain words, and which
                             behaviour of the skill catalog it can show. Drafted by the developer with an
                             AI assistant, `reviewed_by` null. It also holds what a second AI reader said,
                             who saw the questions but neither the counted skill nor this reading.

What the bank has is not what a learner gets
  A right answer speaks against a mistake only if the question offered it (wrong choices are drawn anew
  each time), came after the mistake and was new: never asked before, and a line of a fill-in never shown
  filled in either. So whether a mistake can be cleared gets two answers, both by the server's judge.
  `bank_can_clear`: every question follows the mistake (of its own question only the steps after it) and
  offers all it ever could; where this says never, questions are missing. `learners_clear`: made-up
  learners, each with the questions drawn for them, in the order of the course. No real learner is in it.

What came after it is not in it: the check bank (check_bank.py, `ck:` questions) and rubric v2 close gaps
this audit found. teaching_coverage.py says what can be checked with them, and what still cannot.

No teacher has reviewed the skill map, the links to mistakes or the rubric, so every row says so.
A flag is a question for the teacher, not a verdict: it is firmer where both readers raise it.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import random
import sys
import textwrap
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from app.services import curriculum
from app.services import item_quality as iq
from app.services import misconceptions as mc
from app.services.adaptive_lessons import TASKS as LAB_TASKS, bank_fingerprint
from app.services.static_questions import _BLANKS, _BUGS, TEMPLATES
from app.services.teaching import assessment, catalog, contracts, grading, placement, projection, tasks

NOTES_FILE = catalog.DATA / "bank_notes.v1.json"
RUBRIC = "v1"                 # the rubric this audit was written against, and the lessons' own questions only
OPS = curriculum.ALL_UNIT_OPS
UNIT_NO = {op: n for n, u in enumerate(curriculum.UNITS, 1) for op in u.ops}
MAIN_OPS = {g[0] for u in curriculum.UNITS for g in u.groups}     # open from the start; the others open later
LEVELS = (1, 2, 3)                 # a lesson's difficulty: easiest, middle, hardest (question_spec.INTRA_KNOBS)
SETTINGS = ("easy", "middle", "hard")
BUILDS = 40                        # how often each form of a question is built at each difficulty
LEARNERS = 36                      # made-up learners: three for each of the 12 places where a learner's questions can start (game_master)
FORMATS = {"fill_blank": "fill in the blank", "line": "find the bug line", "fix": "choose the fix",
           "ordering": "put the lines in order"}
ARROW = "change an arrow on the diagram"
HOW = ("the catalog's own example", "same line, same result", "another line, same result")
AIMED = "only in a question picked for a mistake"      # needs MISCONCEPTION_MODE on (or ab); it is off by default
GAPS = {"families": "different questions", "facets": "ways of asking (write code, find a bug, predict, change a diagram)",
        "transfer": "in an operation other than the one it is learned on"}
UNREVIEWED = "not reviewed"
CASES = {"start": "it only sets where a pointer starts", "last blank": "it is only the last blank of an insertion",
         "one block": "its loop is one block, so the steps that matter are never put in order",
         "test or result": "it asks what a test compares or what a result means"}      # why a step shows no behaviour


# ── the notes, and whether they still fit the code ────────────────────────────

@lru_cache(maxsize=1)
def notes() -> dict:
    return json.loads(NOTES_FILE.read_text(encoding="utf-8"))


def forms(op: str, line: int) -> dict[str, list[int]]:
    """The different blanks of one line of the program -> the blank sets that use each."""
    out: dict[str, list[int]] = {}
    for s, blanks in enumerate(_BLANKS[op]):
        if blanks[line] is not None:
            out.setdefault(blanks[line]["a"], []).append(s)
    return out


def _map(item_key: str, target: str, step: int | None = None) -> catalog.StepMap:
    return catalog.target_map(item_key, target, step=step)


def reviewed() -> dict:
    """What a teacher has confirmed so far, read from the files themselves."""
    who = {**catalog.load()["reviewed"], "rubric": assessment.rubric(RUBRIC).get("reviewed_by"), "bank_notes": notes()["reviewed_by"]}
    return {**{k: v or "nobody" for k, v in who.items()}, "labels on wrong choices": len(mc._LABELS)}


def _review(*files: str) -> str:
    """A row counts as reviewed once every file it rests on names its reviewer."""
    who = {reviewed()[f] for f in files}
    return UNREVIEWED if "nobody" in who else "reviewed by " + ", ".join(sorted(who))


def _reading(rid: str) -> str:
    """A step's id in the readings: a bug is read once, for its line and its fix together."""
    return rid.rsplit(":", 1)[0] if ":find_bug:" in rid else rid


def problems() -> list[str]:
    """Where the notes and the code no longer describe the same bank (nothing may be left out)."""
    n, out = notes(), []
    behaviours = {f"{kc}.{a}" for kc, xs in n["actions"].items() for a in xs}
    for kc, e in catalog.kcs().items():
        if "; ".join(n["actions"].get(kc, {}).values()).rstrip(".") != e["observable"].rstrip("."):
            out.append(f"{kc}: the notes' behaviours are not the catalog's words")

    def fits(where: str, e: dict | None, kc: str | None = None) -> None:
        if not e or not e.get("asks"):
            out.append(f"{where}: no note")
            return
        s = e.get("shows")
        if s is not None and s not in behaviours:
            out.append(f"{where}: unknown behaviour {s}")
        if kc and bool(e.get("why")) != (s is None or s.split(".")[0] != kc):
            out.append(f"{where}: `why` belongs exactly where the behaviour is not one of {kc}'s")
        if kc and (e.get("case") in CASES) != (s is None):
            out.append(f"{where}: `case` belongs exactly where no behaviour is named")

    for op in OPS:
        lines, bugs = n["blanks"].get(op) or [], n["bugs"].get(op) or []
        if len(lines) != len(TEMPLATES[op]["pseudocode"]) or len(bugs) != len(_BUGS[op]):
            out.append(f"{op}: notes for {len(lines)} lines and {len(bugs)} bugs")
            continue
        for i, fs in enumerate(lines):
            if [f["blank"] for f in fs] != list(forms(op, i)):
                out.append(f"{op} line {i}: the notes list {[f['blank'] for f in fs]}, the bank {list(forms(op, i))}")
            for f in fs:
                fits(f"{op} line {i} [{f['blank']}]", f, _map(f"op:{op}:fill_blank", f"line{i}").kc)
        for b, (note, bug) in enumerate(zip(bugs, _BUGS[op])):
            fits(f"{op} bug {b}", note, _map(f"op:{op}:find_bug", "fix", bug["line"]).kc)
        fits(f"{op} ordering", n["orderings"].get(op), _map(f"op:{op}:ordering", "order").kc)
    for key in tasks.LAB_ANSWERABLE:
        fits(f"lab {key}", n["lab"].get(key), _map(f"lab:{key}", "pick").kc)
    for where, have, known in (("blanks", n["blanks"], OPS), ("bugs", n["bugs"], OPS),
                               ("orderings", n["orderings"], OPS), ("lab", n["lab"], tasks.LAB_ANSWERABLE)):
        out += [f"{where}: notes for unknown {k}" for k in have if k not in known]
    if out:
        return out                             # steps() needs every note in place
    second, ids = n["second_reading"], {_reading(r["id"]) for r in steps()}
    out += [f"second reading: unknown step {x}" for x in {**second["answers"], **second["ours_at_first"]} if x not in ids]
    out += [f"second reading of {x}: unknown behaviour" for x, says in second["answers"].items()
            if not says or not set(says) <= {None, *behaviours}]
    out += [f"unclear: unknown skill {kc}" for kc in n["unclear"] if kc not in catalog.kcs()]
    for p in n["probes"]:
        fits(p["id"], {**p, "asks": p["task"]})
        if curriculum.unit_of(p["operation"]).id != p["unit"]:
            out.append(f"{p['id']}: {p['operation']} is not in unit {p['unit']}")
        named = p["closest"] + (p.get("covered_by") or [])
        for key in named:
            tasks.parse(key)
        out += [f"{p['id']}: {r['item_key']} asks for the same behaviour in a prediction, and the note does not name it"
                for r in steps() if r["operation"] == p["operation"] and r["facet"] in ("predict", "modify")
                and r["shows"] == p["shows"] and r["item_key"] not in named]
    return out


# ── the questions as a lesson builds them ─────────────────────────────────────

@lru_cache(maxsize=1)
def played() -> dict:
    """Every form of every game question, built the way a lesson builds it at each difficulty.
    A lesson asks some lines rarely, offers only the first one or two wrong choices that fail on
    the drawn board, and lets a right answer count only against the mistakes it offered: so this
    is what a learner can meet, not what the files list. The server grades every choice on the
    way (the right one must come back right, the others wrong).
      asked    (step, level) -> [how often it was asked, of how many builds of that form]
      offered  (step, wrong choice) -> level -> how often it was offered; empty = AIMED; no entry = never found
      chance   (step, mistake) -> level -> how often a right answer would have counted against the mistake
      drawn    (operation, type, level, build) -> the mistakes that each step of this one question offered
      shown    diagram task -> every choice it shows, with the server's mark (correct, wrong or unsure)"""
    asked: dict[tuple, list[int]] = {}
    offered: dict[tuple, Counter] = {}
    chance: dict[tuple, Counter] = {}
    drawn: dict[tuple, dict[str, list[str]]] = {}
    seen, done, bad = Counter(), Counter(), []

    def mark(table: dict, key: tuple, level: int) -> None:
        table.setdefault(key, Counter())[level] += 1

    def judge(b, progress, answer, want: str, where: str) -> str:
        got = grading.grade(b.private, b.public, progress, answer).outcome
        done[want] += 1
        if got != want:
            bad.append(f"{where}: {got}, expected {want}")
        return got

    def code(b, label: str) -> str:            # the option as the bank writes it ({value} for this board's value)
        return iq.symbolic(label, b.private["question"].get("operationValue"))

    def choices(op, b) -> set[tuple[str, str]]:            # (step, choice) of a built fill-in or find-the-bug question
        if b.private["qtype"] == "find_bug":
            return {(f"{op}:find_bug:{b.private['variant']}:fix", code(b, x)) for x in b.private["labels"].values()}
        blanks_ = _BLANKS[op][int(b.private["variant"].removeprefix("blanks"))]
        return {(f"{op}:fill_blank:line{g['line']}#{blanks_[g['line']]['a']}", code(b, x))
                for g in b.private["slots"].values() for x in g["labels"].values()}

    def blanks(op, b, level, base: str) -> None:
        by_line, solved = {g["line"]: (s, g) for s, g in b.private["slots"].items()}, {}
        for i, blank in enumerate(_BLANKS[op][int(b.private["variant"].removeprefix("blanks"))]):
            if blank is None:
                continue
            rid = f"{base}:line{i}#{blank['a']}"
            n = asked.setdefault((rid, level), [0, 0])
            n[1] += 1
            if i not in by_line:
                continue
            n[0] += 1
            slot, g = by_line[i]
            for oid, label in g["labels"].items():
                text, right = code(b, label), oid == g["answer"]
                if not right:
                    mark(offered, (rid, text), level)
                seen[(rid, text)] += 1
                if seen[(rid, text)] <= 2:
                    judge(b, {"solved": dict(solved)}, contracts.BlankAnswer(kind="blank", slot_id=slot, option_id=oid),
                          "correct" if right else "wrong", f"{rid} {text}")
            for m in grading.available(b.private, slot):
                mark(chance, (rid, m), level)
            solved[slot] = {"option_id": g["answer"], "text": g["answer_text"]}

    def bug(op, b, level, base: str) -> None:
        i, base = b.private["bug_line"], f"{base}:{b.private['variant']}"
        for t in ("line", "fix"):
            asked.setdefault((f"{base}:{t}", level), [0, BUILDS])[0] += 1
        for oid, label in b.private["labels"].items():
            text, right = code(b, label), oid == b.private["fix"]
            if not right:
                mark(offered, (f"{base}:fix", text), level)
            seen[(base, text)] += 1
            if seen[(base, text)] <= 2:
                judge(b, {"solved": {"line": {"line": i}}}, contracts.FixAnswer(kind="fix", option_id=oid),
                      "correct" if right else "wrong", f"{base} fix {text}")
        for m in grading.available(b.private, "fix"):
            mark(chance, (f"{base}:fix", m), level)
        seen[base] += 1
        if seen[base] == 1:
            for k in range(len(TEMPLATES[op]["pseudocode"])):
                judge(b, {}, contracts.LineAnswer(kind="line", line=k), "correct" if k == i else "wrong", f"{base} line {k}")

    def order(op, b, level, base: str) -> None:
        asked[(base, level)] = [BUILDS, BUILDS]
        for x in b.private["blocks"].values():
            if x["role"] == "distractor":
                mark(offered, (base, code(b, x["label"])), level)
        for m in grading.available(b.private, "order"):
            mark(chance, (base, m), level)
        seen[base] += 1
        if seen[base] == 1:
            at = {x["index"]: bid for bid, x in b.private["blocks"].items() if x["role"] == "step"}
            right = set(iq.template_valid_orders(op))
            for p in itertools.permutations(range(len(at))):
                judge(b, {}, contracts.OrderAnswer(kind="order", blocks=[at[i] for i in p]),
                      "correct" if p in right else "wrong", f"{base} {p}")

    def diagram(key: str) -> list[dict]:
        t, b = LAB_TASKS[key], tasks.build(f"lab:{key}", rng=random.Random(0))
        label, own = {c["id"]: c["label"] for c in b.public["choices"]}, b.private.get("ids") or {}
        if t.interaction == "order":           # marked as a whole, so a line is a wrong choice if no accepted order uses it
            steps_, right, used = TEMPLATES[t.operation]["pseudocode"], set(iq.template_valid_orders(t.operation)), set()
            line = {i: iq.symbolic(text, grading._lab_value(t)) for i, text in label.items()}
            for p in itertools.permutations(label, len(steps_)):
                at = tuple(steps_.index(line[i]) if line[i] in steps_ else None for i in p)
                if judge(b, {}, contracts.OrderAnswer(kind="order", blocks=list(p)),
                         "correct" if at in right else "wrong", f"lab {key} {at}") == "correct":
                    used.update(p)
            return [{"id": own[i], "text": text, "outcome": "correct" if i in used else "wrong"} for i, text in label.items()]
        if t.interaction == "link":            # the choice is an arrow: from a node, to a node or NULL
            picks = [(f"{a}>{z}", f"{label[a]} → {label[z]}", contracts.LinkAnswer(kind="link", source=a, target=z))
                     for a, z in itertools.product([i for i in label if i != "null"], label)]
        else:
            picks = [(own.get(i, i), text, contracts.ChoiceAnswer(kind="choice", option_id=i)) for i, text in label.items()]
        return [{"id": i, "text": text, "outcome": judge(b, {}, answer, {"unsure": "unsure", t.answer: "correct"}.get(i, "wrong"), f"lab {key} {i}")}
                for i, text, answer in picks]

    before = random.getstate()                 # the generator draws its boards from the shared source
    try:
        for op in OPS:
            for qtype, record in (("fill_blank", blanks), ("find_bug", bug), ("ordering", order)):
                for level in LEVELS:
                    for k in range(BUILDS * (len(_BLANKS[op]) if qtype == "fill_blank" else 1)):
                        random.seed(f"{op}:{qtype}:{level}:{k}")
                        b = tasks.build(f"op:{op}:{qtype}", intra=level, seed=k, rng=random.Random(k))
                        record(op, b, level, f"{op}:{qtype}")
                        drawn[(op, qtype, level, k)] = {b.target_keys[t]: grading.available(b.private, t) for t in b.targets}
            for qtype in ("fill_blank", "find_bug"):         # never offered so far: is it when a question is picked for a mistake?
                own = [w for w in mc.authored_wrong_options(op) if w.qtype == qtype]
                left = {(f"{op}:fill_blank:line{w.line}#{_BLANKS[op][w.variant][w.line]['a']}" if w.role == "blank" else
                         f"{op}:find_bug:bug{w.variant}-s{_BUGS[op][w.variant]['subtlety']}:fix", w.option)
                        for w in own if w.role != "bug"} - set(offered)
                for mid, level, k in itertools.product(sorted({m for w in own for m in w.tags}) if left else (), LEVELS, range(12)):
                    random.seed(f"{op}:{qtype}:{mid}:{level}:{k}")
                    b = tasks.build(f"op:{op}:{qtype}", intra=level, seed=k, target_misconception=mid, rng=random.Random(k))
                    offered.update({x: Counter() for x in left & choices(op, b)})
    finally:
        random.setstate(before)
    shown = {key: diagram(key) for key in tasks.LAB_ANSWERABLE}
    bad += [f"{r.where}: {i}" for op in OPS for r in iq.lint_authored(op) for i in r.issues]
    return {"asked": asked, "offered": offered, "chance": chance, "drawn": drawn, "shown": shown, "graded": dict(done), "problems": bad}


def _share(n: int, of: int) -> float:
    """Rounded, but only never is 0 and only always is 1."""
    return 0.0 if not n else 1.0 if n == of else min(max(round(n / of, 2), 0.01), 0.99)


# ── the mistake a wrong choice is linked to ───────────────────────────────────

def _link(op: str, mid: str, placed: dict[int, list[str]]) -> dict:
    """One link from a choice to a listed mistake, and what it rests on: the choice IS the
    catalog's example of it, or the program only ends the same way. `placed`: each line the choice
    can stand on -> the program that gives (a line mixed into an ordering question can stand anywhere)."""
    def norm(p):
        return [mc.norm_code(s) for s in p]
    examples = [norm(mc.mutant_program(op, mid, k)) for k in range(len(mc.CATALOG[mid].mutants.get(op, ())))]
    lines = {i for m in mc.CATALOG[mid].mutants.get(op, ()) for i in m.lines}
    same_line = any(i in lines and (len(placed) == 1 or mid in mc.classify_program(op, p)) for i, p in placed.items())
    return {"id": mid, "skill": catalog.link_of(mid),
            "how": HOW[0] if any(norm(p) in examples for p in placed.values()) else HOW[1] if same_line else HOW[2]}


def _offered(rid: str, text: str) -> dict[int, float] | str:
    """How often a question that asks this step offers this wrong choice, at each setting."""
    times = played()["offered"].get((rid, text))
    if not times:
        return "never" if times is None else AIMED
    return {lv: _share(times[lv], played()["asked"].get((rid, lv), [0])[0]) for lv in LEVELS}


def _wrong(op: str, rid: str, w: mc.WrongOption) -> dict:
    code = list(TEMPLATES[op]["pseudocode"])
    if w.role == "distractor":
        placed = {i: code[:i] + [w.option] + code[i + 1:] for i in range(len(code))}
    else:
        line = code[w.line].replace(_BLANKS[op][w.variant][w.line]["a"], w.option, 1) if w.role == "blank" else w.option
        placed = {w.line: code[:w.line] + [line] + code[w.line + 1:]}
    label = mc.label_for(op, None, w.option) if w.role == "distractor" else mc.label_for(op, w.line, placed[w.line][w.line])
    return {"text": w.option, "offered": "always" if w.role == "bug" else _offered(rid, w.option),
            "review": UNREVIEWED if label is None else "labelled by a teacher",
            "links": [_link(op, m, placed) for m in sorted(w.tags)]}


def met(w: dict) -> bool:
    """An ordinary question can offer this wrong choice."""
    return w["offered"] not in ("never", AIMED)


@lru_cache(maxsize=None)
def orders(op: str) -> dict:
    """Every order of the operation's own lines, run: how many are right, and what the wrong
    ones are linked to."""
    code = TEMPLATES[op]["pseudocode"]
    right = set(iq.template_valid_orders(op))
    wrong = [p for p in itertools.permutations(range(len(code))) if p not in right]
    linked = Counter("+".join(sorted(mc.classify_assembly(op, [code[i] for i in p]))) or "nothing" for p in wrong)
    return {"all": len(right) + len(wrong), "right": len(right), "wrong": len(wrong), "linked": dict(linked)}


# ── the matrix: one row per scored step (spec 3.1) ────────────────────────────

def served(item_key: str) -> str:
    """Where a learner can meet the question today."""
    if item_key.startswith("op:"):
        return "lesson"
    if item_key in placement.ITEMS:
        return "warm-up"
    kept = item_key in (assessment.rubric(RUBRIC).get("reserved") or {})
    return "teacher's demo only" + (" (kept for a later check)" if kept else "")


def _flags(sm: catalog.StepMap, shows: str | None) -> list[str]:
    """Why the counted skill may be the wrong one, if the step asks for `shows`."""
    out = ["shows none of the catalog's behaviours"] if shows is None else \
        [f"asks for {shows[:4]}, counts for {sm.kc}"] if shows[:4] != sm.kc else []
    return out + [f"the catalog says this does not count for {sm.kc}: {e['says']}" for e in notes()["non_examples"]
                  if sm.kc == e["skill"] and sm.family in e["families"]]


def _doubted_by(flags: list[str], kc: str, second: list | None) -> str | None:
    """Who doubts the counted skill. The second reader could name two behaviours for a step, and
    doubts it only when neither belongs to the skill."""
    if second is None:
        return "our reading" if flags else None
    return {2: "both readers", 1: "one of two readers", 0: None}[bool(flags) + (kc not in {(s or "")[:4] for s in second})]


def _row(rid: str, item_key: str, target: str, exposure: str, sm: catalog.StepMap, note: dict, **more) -> dict:
    source, a, _ = tasks.parse(item_key)
    op = a if source == "op" else LAB_TASKS[a].operation or None
    shows, second = note.get("shows"), notes()["second_reading"]["answers"].get(_reading(rid))
    flags = _flags(sm, shows)
    asked = {lv: played()["asked"].get((rid, lv)) for lv in LEVELS} if source == "op" else {}
    return {"id": rid, "version": tasks.BANK_VERSION if source == "op" else f"lab {bank_fingerprint()}",
            "item_key": item_key, "target": target, "exposure": exposure, "operation": op, "unit": UNIT_NO.get(op),
            "skill": sm.kc, "family": sm.family, "touched": list(sm.context),
            "prerequisites": list(catalog.kcs()[sm.kc]["prerequisite_ids"]), "facet": assessment.facet_of(item_key, RUBRIC),
            "served": served(item_key), "asked": {lv: _share(*n) if n else 0.0 for lv, n in asked.items()}, "not_sure": False,
            "asks": note["asks"], "shows": shows, "why": note.get("why"), "case": note.get("case"), "look": note.get("look"), "flags": flags,
            "second": second, "doubted_by": _doubted_by(flags, sm.kc, second),
            "review": _review("item_skills", "bank_notes"), **more}


def _board(b: dict) -> str:
    """A diagram in words: its chains of nodes, then where each pointer is."""
    nodes, arrows, chains = {n["id"]: n for n in b["nodes"]}, {n["next"] for n in b["nodes"]}, []
    for start in [i for i in nodes if i not in arrows] or list(nodes)[:1]:
        chain, at = [], start
        while at in nodes and at not in chain:
            chain.append(at)
            at = nodes[at]["next"]
        end = "NULL" if at is None else "(back to an earlier node)" if at in chain else "(this arrow is hidden)"
        chains.append(" → ".join([str(nodes[i]["value"]) for i in chain] + [end]))
    return "; ".join(chains + [f"{p} at {nodes[i]['value'] if i else 'NULL'}" for p, i in b["pointers"].items()])


@lru_cache(maxsize=1)
def steps() -> tuple[dict, ...]:
    """Every scored step: each different blank of each line, the line and the fix of each bug, each
    ordering question and each diagram task that takes an answer. A diagram task lists its `choices`
    as it shows them, each with the server's mark: "Not sure" is `unsure`, never one of the wrong ones."""
    n, out = notes(), []
    lesson = dict(evidence="counts", help="hints on request; an answer after one is recorded as helped")
    for op in OPS:
        code, wrong = TEMPLATES[op]["pseudocode"], mc.authored_wrong_options(op)
        key = f"op:{op}:fill_blank"
        for i, line in enumerate(code):
            for note, (blank, sets) in zip(n["blanks"][op][i], forms(op, i).items()):
                rid = f"{op}:fill_blank:line{i}#{blank}"
                opts = {w.option: w for w in wrong if w.qtype == "fill_blank" and w.line == i and w.variant in sets}
                out.append(_row(rid, key, f"line{i}", f"{op}:fill_blank:line{i}", _map(key, f"line{i}"), note, **lesson,
                                format=FORMATS["fill_blank"], line=i, sets=sets, code=line.replace(blank, "___", 1),
                                answer=blank, oracle="one right choice; every wrong one was run and fails",
                                wrong=[_wrong(op, rid, w) for w in opts.values()]))
        key = f"op:{op}:find_bug"
        for b, (note, bug) in enumerate(zip(n["bugs"][op], _BUGS[op])):
            i, base = bug["line"], f"{op}:find_bug:bug{b}-s{bug['subtlety']}"
            mine = [w for w in wrong if w.qtype == "find_bug" and w.variant == b]
            shown = next(_wrong(op, base, w)["links"] for w in mine if w.role == "bug")
            for target in ("line", "fix"):
                rid = f"{base}:{target}"
                out.append(_row(rid, key, target, rid, _map(key, target, i), note, **lesson, format=FORMATS[target], line=i,
                                code=bug["buggy"], bug=shown, answer=f"line {i + 1}" if target == "line" else bug["fix"],
                                oracle="the line that was changed; every other line is wrong" if target == "line"
                                else "one right fix; every wrong one was run and fails",
                                wrong=[_wrong(op, rid, w) for w in mine if w.role == "fix"] if target == "fix" else []))
        key, rid, o = f"op:{op}:ordering", f"{op}:ordering", orders(op)
        out.append(_row(rid, key, "order", rid, _map(key, "order"), n["orderings"][op], **lesson, format=FORMATS["ordering"],
                        line=None, code=" / ".join(code), answer="any order that works", orders=o,
                        oracle=f"all {o['all']} orders were run; the {o['right']} that work are accepted",
                        wrong=[_wrong(op, rid, w) for w in wrong if w.qtype == "ordering"]))
    for k in tasks.LAB_ANSWERABLE:
        t, key, tags, shown = LAB_TASKS[k], f"lab:{k}", tasks._lab_tags(k), played()["shown"][k]
        labels = {c["id"]: c["label"] for c in t.choices()}
        if t.phase in ("diagnostic", "probe"):
            how = dict(evidence="recorded, never counts (a prediction)", help="no hints; an example seen first is recorded as help")
        elif not assessment._independent_possible(k):
            how = dict(evidence="recorded, never counts (a guided repair)", help="part of a worked example")
        else:
            how = {**lesson, "help": "one try, no help" if t.phase == "transfer" else lesson["help"]}
        out.append(_row(key, key, "pick", key, _map(key, "pick"), n["lab"][k], **how, line=t.active_line,
                        format={"link": ARROW, "order": FORMATS["ordering"]}.get(
                            t.interaction, "choose an answer" if t.options else "choose a node on the diagram"),
                        code=" / ".join(t.code), prompt=t.prompt, board=_board(t.board),
                        answer=" → ".join(labels[x] for x in t.answer.split(">")) if t.answer else "any order that works",
                        oracle="every order is run" if t.interaction == "order" else "a fixed answer",
                        choices=[{"text": c["text"], "outcome": c["outcome"]} for c in shown], not_sure=any(c["outcome"] == "unsure" for c in shown),
                        wrong=[{"text": c["text"], "offered": "always", "links": [{"id": m, "skill": catalog.link_of(m)} for m in tags.get(c["id"]) or []]}
                               for c in shown if c["outcome"] == "wrong"]))
    return tuple(out)


def lesson_steps() -> list[dict]:
    return [r for r in steps() if r["served"] == "lesson"]


def doubts() -> dict[str, Counter]:
    """The lesson steps whose counted skill is in doubt, by what is wrong with it and who says so."""
    out: dict[str, Counter] = {}
    for r in lesson_steps():
        if r["doubted_by"]:
            what = "only the second reader says so" if not r["flags"] else CASES[r["case"]] if r["case"] else \
                "it asks for another skill" if r["shows"][:4] != r["skill"] else CASES["last blank"]
            out.setdefault(what, Counter())[r["doubted_by"]] += 1
    return out


def only_credit(row: dict) -> str:
    """One question gives a skill at most one credit. Is a right answer on this step the only thing in its
    question that earns it, leaving out steps whose skill is in doubt too?"""
    if row["format"] == FORMATS["fill_blank"]:             # the other blanks, in each set that has this one
        beside = [[q for q in lesson_steps() if q["item_key"] == row["item_key"] and s in q.get("sets", ())] for s in row["sets"]]
    else:                                                  # the line and the fix of one bug; an ordering question is one step
        beside = [[q for q in lesson_steps() if _reading(q["id"]) == _reading(row["id"])]]
    earned = [any(q["id"] != row["id"] and q["skill"] == row["skill"] and not q["doubted_by"] for q in qs) for qs in beside]
    return "no" if all(earned) else "with some sets of blanks" if any(earned) else "yes"


def agreement() -> dict:
    """The two readings compared, reading by reading: before ours was corrected, and now."""
    n, rows = notes()["second_reading"], {_reading(r["id"]): r for r in lesson_steps()}
    first = {i: n["ours_at_first"].get(i, r["shows"]) for i, r in rows.items()}

    def same(ours: dict) -> int:               # the same verdict on the counted skill
        return sum(_doubted_by(_flags(_map(r["item_key"], r["target"], r["line"]), ours[i]), r["skill"], r["second"])
                   != "one of two readers" for i, r in rows.items())
    return {"readings": len(rows), "same_behaviour_at_first": sum(first[i] == r["second"][0] for i, r in rows.items()),
            "same_verdict_at_first": same(first), "corrected_since": len(n["ours_at_first"]),
            "same_verdict_now": same({i: r["shows"] for i, r in rows.items()})}


# ── after help on a step: which question can show the learner does it alone ───

def _covers(row: dict) -> tuple[str, ...]:
    """What help on this step covers while the rest of the question is open (grading.covered)."""
    if row["format"] == FORMATS["fill_blank"]:
        return tuple(f"line{i}" for i in range(row["line"], len(TEMPLATES[row["operation"]]["pseudocode"])))
    return ("line", "fix") if row["target"] == "line" else (row["target"],)


def _keys(item_key: str, exposure: str) -> dict[str, str]:
    """What a learner has seen once this question was on the screen. Of a fill-in question that is the whole
    program: a line it did not ask was there to read, filled in (the server says so too: tasks.shown_keys)."""
    source, op, qtype = tasks.parse(item_key)
    if source == "op" and qtype == "fill_blank":
        return {f"line{i}": f"{op}:fill_blank:line{i}" for i in range(len(TEMPLATES[op]["pseudocode"]))}
    if source == "op" and qtype == "find_bug":
        base = exposure.rsplit(":", 1)[0]
        return {"line": f"{base}:line", "fix": f"{base}:fix"}
    return {"order" if qtype == "ordering" else "pick": exposure}


@lru_cache(maxsize=None)
def class_after(a: tuple, covers: tuple[str, ...], b: tuple) -> str:
    """Help on step a and a corrected answer there, then a right first answer on step b minutes
    later: what the server's own fold calls that second answer. a, b = (item_key, exposure,
    target, line)."""
    (a_key, a_exp, a_target, a_step), (b_key, b_exp, b_target, b_step) = a, b
    used, new = _keys(a_key, a_exp), _keys(b_key, b_exp)
    help_ = {"help_id": "h1", "target": a_target, "covers": list(covers)}
    facts = [("item_issued", "a", {"item_key": a_key, "target_keys": used}),
             ("help_delivered", "a", {**help_, "item_key": a_key, "step": a_step}),
             ("answer_graded", "a", {"item_key": a_key, "target": a_target, "outcome": "correct", "attempt_index": 2,
                                     "exposure_key": a_exp, "step": a_step, "assistance_before": [help_]}),
             ("item_closed", "a", {}),
             ("item_issued", "b", {"item_key": b_key, "target_keys": new}),
             ("answer_graded", "b", {"item_key": b_key, "target": b_target, "outcome": "correct", "attempt_index": 1,
                                     "exposure_key": b_exp, "step": b_step, "assistance_before": [],
                                     "prior_exposures": int(b_exp in used.values())})]
    events = [{"id": f"e{i}", "seq": i, "kind": k, "payload": p, "instance_id": inst,
               "occurred_at": f"2026-01-01T09:{i:02d}:00"} for i, (k, inst, p) in enumerate(facts, 1)]
    _, rows = projection.fold(events)
    return next(r["classification"] for r in rows if r["event_id"] == "e6" and r["is_primary"])


@lru_cache(maxsize=1)
def _behaviours() -> dict[str, set]:
    """Exposure key -> the behaviours it can show (the blanks of one line share one key)."""
    out: dict[str, set] = {}
    for r in steps():
        out.setdefault(r["exposure"], set()).add(r["shows"])
    return out


@lru_cache(maxsize=None)
def _followups(rid: str) -> tuple[dict, ...]:
    row = next(r for r in steps() if r["id"] == rid)
    home = set(assessment.rubric(RUBRIC)["skills"][row["skill"]].get("home_contexts") or [])
    used, out = _keys(row["item_key"], row["exposure"]).values(), []
    for e in assessment.bank(RUBRIC):
        if e["kc"] != row["skill"] or e["reserved"] or e["exposure"] in used:
            continue
        if class_after((row["item_key"], row["exposure"], row["target"], row["line"]), _covers(row),
                       (e["item_key"], e["exposure"], e["target"], e["step"])) != "independent_correct":
            continue
        source, op, qtype = tasks.parse(e["item_key"])
        unit = UNIT_NO.get(op) if source == "op" else None
        shows = _behaviours()[e["exposure"]]
        fits = row["shows"] is not None and row["shows"][:4] == row["skill"] and row["shows"] in shows
        out.append({"exposure": e["exposure"], "family": e["family"], "type": qtype or "lab",
                    "same_behaviour": "no" if not fits else "yes" if len(shows) == 1 else "some blanks",
                    "kind": "other format" if e["context"] == row["operation"] else
                    "transfer" if e["context"] not in home else "other operation",
                    "where": "teacher's demo" if source == "lab" else "this unit" if unit == row["unit"] else
                    "review" if unit < (row["unit"] or 0) and qtype == "ordering" else
                    "earlier unit" if unit < (row["unit"] or 0) else "later unit",
                    "first_visit": qtype == "fill_blank" and op in MAIN_OPS})
    return tuple(out)


def followups(row: dict) -> tuple[dict, ...]:
    """Every other question for the same skill whose right answer the server would count as the
    learner's own, minutes after help on this step (spec 6.1). A question whose family the help
    already showed is left out: for a day the server records it as an answer after an example. So is
    a line of the same program: this question asked it or showed it filled in, so the server records
    it as seen before."""
    return _followups(row["id"])


def after_help(row: dict) -> dict:
    """The best a lesson can offer next: on a first visit to the unit (fill-in questions on its
    main operations), with every format of every operation open, and outside the unit."""
    def best(fs: list[dict]) -> dict:
        for state, ok in (("same behaviour", "yes"), ("same behaviour, with some blanks", "some blanks"),
                          ("same skill, another behaviour", "no")):
            hit = [f["exposure"] for f in fs if f["same_behaviour"] == ok]
            if hit:
                return {"state": state, "next": hit}
        return {"state": "nothing", "next": []}
    fs = followups(row)
    here = [f for f in fs if f["where"] == "this unit"]
    first = row["format"] == FORMATS["fill_blank"] and row["operation"] in MAIN_OPS
    return {"first_visit": best([f for f in here if f["first_visit"]]) if first else None, "all_open": best(here),
            "outside": {w: n for w, n in Counter(f["where"] for f in fs).items() if w != "this unit"}}


def first_visits() -> list[dict]:
    """Per unit: the blanks a new learner can be helped on, and how many of them have no next
    question. `none_second`: how many at most, once the unit's other main operation was done. A blank's
    next questions are all on that other operation, and by then they have been seen."""
    out = []
    for n in range(1, len(curriculum.UNITS) + 1):
        rows = [(r, a) for r in lesson_steps() if r["unit"] == n and (a := after_help(r)["first_visit"])]
        have = Counter(r["operation"] for r, a in rows if a["state"] != "nothing")
        none = len(rows) - sum(have.values())
        out.append({"unit": n, "blanks": len(rows), "none": none, "none_second": none + max(have.values(), default=0)})
    return out


# ── what the server's own judge says about a made-up learner ──────────────────

def _questions(with_demo: bool = False, settings: tuple[int, ...] = LEVELS) -> dict[str, list[dict]]:
    """Every question a lesson can ask at these settings -> its steps that can count (`with_demo`: and
    every task of the teacher's demo that can)."""
    asked, out = {r["exposure"] for r in lesson_steps() if any(r["asked"][lv] for lv in settings)}, {}
    for e in assessment.bank(RUBRIC):
        if e["reserved"] or (e["exposure"] not in asked if e["item_key"].startswith("op:") else not with_demo):
            continue
        whole = {"fill_blank": e["item_key"], "find_bug": e["exposure"].rsplit(":", 1)[0]}
        out.setdefault(whole.get(tasks.parse(e["item_key"])[2], e["exposure"]), []).append(e)
    return out


@lru_cache(maxsize=1)
def _offers() -> dict[str, list[str]]:
    """Exposure key -> every mistake a question ever offered there, in any build. No single question offers all of them."""
    rows = {r["id"]: r["exposure"] for r in lesson_steps()}
    out: dict[str, set] = {x: set() for x in rows.values()}
    for rid, mid in played()["chance"]:
        out[rows[rid]].add(mid)
    return {k: sorted(v) for k, v in out.items()}


def _verdict(asked: list[tuple[str, list[tuple[dict, str | None]]]], offers: dict[str, list[str]], only: set[str] | None = None) -> dict:
    """The server's judge on a made-up learner's first answers, all without help, three questions a day.
    asked: question -> its steps in order, each with the mistake the learner makes there (None: a right answer).
    A question is given whole: a line of a fill-in that is not among its steps was shown filled in, so it is seen.
    offers: step -> the mistakes that its wrong choices gave a chance to make."""
    judge, at, seq = assessment.Replay(RUBRIC, only=only), datetime(2026, 1, 1, 9), 0
    for name, es in asked:
        facts = [("item_issued", {"item_key": es[0][0]["item_key"], "target_keys": {e["target"]: e["exposure"] for e, _ in es}})]
        facts += [("answer_graded", {"item_key": e["item_key"], "target": e["target"], "operation": e["context"],
                                     "outcome": "wrong" if made else "correct", "attempt_index": 1, "prior_exposures": 0,
                                     "exposure_key": e["exposure"], "step": e["step"], "assistance_before": [],
                                     "misconceptions_available": offers.get(e["exposure"], e["mids"]),
                                     "misconception_candidates": [made] if made else [], "purpose": "practice"}) for e, made in es]
        for kind, payload in [*facts, ("item_closed", {"reason": "solved"})]:
            seq += 1
            judge.feed({"id": f"e{seq}", "seq": seq, "kind": kind, "payload": payload, "instance_id": name, "occurred_at": at.isoformat()})
        at += timedelta(hours=8)
    return judge.judge(seq, at.isoformat(), "facts")


def judged(questions: dict[str, list[dict]], wrong: tuple[dict, str] | None = None) -> dict:
    """The most the bank allows: every one of these questions is asked, offers every mistake it ever could,
    and is answered right. `wrong`: (step, mistake), a wrong choice made on that step. Its question then comes
    first of all. The steps before it in that question were answered before the mistake, and nobody can see them for
    the first time again. The verdict per skill, operation and scope at the end."""
    missed = wrong[0]["exposure"] if wrong else None
    asked = [(name, [(e, wrong[1] if e["exposure"] == missed else None) for e in es]) for name, es in questions.items()]
    return _verdict(sorted(asked, key=lambda q: all(made is None for _, made in q[1])), _offers())


@lru_cache(maxsize=None)
def drawn_for(learner: int, level: int) -> tuple[tuple[str, list[tuple[dict, list[str]]]], ...]:
    """What one made-up learner is asked on a first pass through the course at one setting: a fill-in, a
    find-the-bug and an ordering question for every operation, each as it was drawn. -> question, its steps and the
    mistakes they offered. A lesson counts up from the learner's own start (course.item_of), so a learner gets the
    same set of blanks in every operation."""
    by = {e["exposure"]: e for e in assessment.bank(RUBRIC)}
    return tuple((f"{op}:{qtype}", [(by[x], mids) for x, mids in played()["drawn"][(op, qtype, level, learner + k)].items()])
                 for op in OPS for k, qtype in enumerate(tasks.QUESTION_TYPES))


def waits(verdict: dict, mid: str) -> list[str]:
    """What the judge still asks for before the mistake is cleared (empty: it is cleared)."""
    return [g["code"] for g in verdict["missing"] if g.get("misconception") == mid]


def if_made(mid: str, learner: int, level: int) -> list[tuple[str, bool]]:
    """Each time this learner is offered the mistake, in the order of the course: made right there, and every step after
    it right at the first try, is it cleared at the end? -> (exposure key, the judge's verdict). The questions before the
    one with the mistake and those that never offered it cannot clear it, so they are left out."""
    kc, asked = catalog.link_of(mid), [q for q in drawn_for(learner, level) if any(mid in mids for _, mids in q[1])]
    offers = {x["exposure"]: [mid] if mid in mids else [] for _, es in asked for x, mids in es}
    return [(e["exposure"], not waits(_verdict([(name, [(x, mid if x is e else None) for x, _ in es]) for name, es in asked[i:]],
                                               offers, {kc})[kc], mid))
            for i, (_, steps_) in enumerate(asked) for e, mids in steps_ if mid in mids]


@lru_cache(maxsize=None)
def best_case(with_demo: bool = False, settings: tuple[int, ...] = LEVELS) -> dict[str, dict]:
    """The most a learner can show: every question right. A learner who is always right never gets
    the easy setting, so for them it is `settings=LEVELS[1:]`."""
    return {s: {"result": j["result"], "missing": j["missing"]} for s, j in judged(_questions(with_demo, settings)).items()}


# ── skills, units, operations, mistakes ───────────────────────────────────────

def lesson_gaps(kc: str, entries: list[dict] | None = None) -> list[dict]:
    """assessment.bank_gaps over what a lesson can serve (the server's own count also includes
    the lab tasks, which a learner's lesson never opens)."""
    k = assessment.knobs(kc, RUBRIC)
    home = set(assessment.rubric(RUBRIC)["skills"][kc].get("home_contexts") or [])
    if entries is None:
        entries = [e for e in assessment.bank(RUBRIC) if e["item_key"].startswith("op:")]
    es = [e for e in entries if e["kc"] == kc and not e["reserved"]]
    have = {"families": ({e["family"] for e in es}, "min_distinct_families"),
            "facets": ({e["facet"] for e in es if e["facet"]}, "min_facets"),
            "transfer": ({e["family"] for e in es if e["context"] not in home}, "min_transfer")}
    return [{"what": w, "have": len(xs), "need": k[knob]} for w, (xs, knob) in have.items() if len(xs) < k[knob]]


@lru_cache(maxsize=1)
def skills() -> tuple[dict, ...]:
    ls, out = lesson_steps(), []
    for kc, e in sorted(catalog.kcs().items()):
        mine = [r for r in ls if r["skill"] == kc]
        behaviours = []
        for a, says in notes()["actions"][kc].items():
            aid = f"{kc}.{a}"
            # finding the bug line of a KC12 question is finding the step that breaks the list
            asks = [r for r in ls if r["shows"] == aid or (aid == "KC12.find_break" and r["skill"] == kc and r["target"] == "line")]
            behaviours.append({"id": aid, "says": says, "lesson_steps": len(asks),
                               "counted_for_it": sum(r["skill"] == kc for r in asks),
                               "outside_lessons": sorted(r["id"] for r in steps() if r["shows"] == aid and r["served"] != "lesson")})
        out.append({"id": kc, "name": e["name"], "observable": e["observable"], "does_not_count": e["non_example"],
                    "prerequisites": e["prerequisite_ids"], "first_unit": min((r["unit"] for r in mine), default=None),
                    "warm_up": [t for t in placement.TASKS if _map(f"lab:{t}", "pick").kc == kc],
                    "lesson_steps": len(mine), "chances": len({r["exposure"] for r in mine}), "behaviours": behaviours,
                    "server_gaps": [{k: g[k] for k in ("what", "have", "need")} for g in assessment.bank_gaps(kc, RUBRIC)],
                    "lesson_gaps": lesson_gaps(kc), "mistakes": [m for m, k in catalog.load()["links"].items() if k == kc],
                    "best_case": best_case()[kc]["result"], "best_case_always_right": best_case(settings=LEVELS[1:])[kc]["result"],
                    "review": _review("kc_catalog", "rubric")})
    return tuple(out)


def prerequisites() -> list[dict]:
    """Per unit and skill it measures: when a lesson can first show each prerequisite."""
    by, out = {s["id"]: s for s in skills()}, []
    for n in range(1, len(curriculum.UNITS) + 1):
        for kc in sorted({r["skill"] for r in lesson_steps() if r["unit"] == n}):
            for p in by[kc]["prerequisites"]:
                f = by[p]["first_unit"]
                out.append({"unit": n, "skill": kc, "needs": p, "first_unit": f, "warm_up": by[p]["warm_up"],
                            "state": "never in a lesson" if f is None else "only in a later unit" if f > n else "in time"})
    return out


def operations() -> list[dict]:
    listed, out = catalog.load()["items"]["operations"], []
    for op in OPS:
        mine = [r for r in lesson_steps() if r["operation"] == op]
        measured, spec = {r["skill"] for r in mine}, assessment.rubric(RUBRIC)["operations"].get(op)
        cases = (spec or {}).get("boundary_cases") or []
        out.append({"operation": op, "unit": UNIT_NO[op], "lines": len(TEMPLATES[op]["pseudocode"]),
                    "measures": sorted(measured), "only_touched": sorted(set(listed[op]["context"]) - measured),
                    "not_listed": sorted(measured - set(listed[op]["context"])),
                    "predictions": sorted(r["id"] for r in steps() if r["operation"] == op and r["facet"] in ("predict", "modify")),
                    "orders": orders(op), "rubric": spec is not None,
                    "best_case": best_case().get(f"op:{op}", {"result": "no rule"})["result"],
                    "boundary_missing": [c["say"] for c in cases if not c.get("items")],
                    "boundary_demo_only": [c["say"] for c in cases if c.get("items")
                                           and not any(i.startswith("op:") for i in c["items"])]})
    return out


def chances(level: int = 2) -> dict[str, list[int]]:
    """All the mistakes that the bank has enough questions for, taken together: how often made-up learners clear one at this
    setting (the middle one is where a lesson starts). -> [cleared, made], at the first chance and later."""
    got = [m["learners_clear"][level] for m in mistakes() if m["bank_can_clear"] == "yes"]
    return {when: [sum(x[when][i] for x in got) for i in (0, 1)] for when in ("first_chance", "later")}


@lru_cache(maxsize=1)
def _how_often() -> dict[tuple[str, str], dict[int, float]]:
    """(exposure key, mistake) -> how often a question that asks this step offers the mistake, at each setting."""
    asked, offers = Counter(), {}
    for (_, _, lv, _), question in played()["drawn"].items():
        for x, mids in question.items():
            asked[(x, lv)] += 1
            for m in mids:
                offers.setdefault((x, m), Counter())[lv] += 1
    return {(x, m): {lv: _share(n[lv], asked[(x, lv)]) for lv in LEVELS} for (x, m), n in offers.items()}


def _earlier(row: dict, than: dict) -> bool:
    """A line of the same fill-in question that comes before this one: answered or shown by then, so it is never new again."""
    return row["item_key"] == than["item_key"] and row["format"] == FORMATS["fill_blank"] and row["line"] < than["line"]


def _tally(tries: list[tuple[str, bool]]) -> list[int]:
    return [sum(cleared for _, cleared in tries), len(tries)]


@lru_cache(maxsize=1)
def mistakes() -> tuple[dict, ...]:
    """Each listed mistake: its skill, the operations it is described on, where an ordinary lesson
    question can let a learner make it (or count a right answer against it), and whether it can be cleared
    again. The server's own judge answers that twice, and the two are not the same:
      bank_can_clear   the wrong choice, once on each step that can show it, then everything after it in that
                       question and every other lesson question right, each offering all it ever could. A "never"
                       is a gap in the bank, and so are `places_left` (step -> how many other places can still
                       clear it), `stuck_if_shown_on`, `stuck_with`, `blocks` and `server_notices`
      learners_clear   level -> [how often it was cleared, how often it was made] by made-up learners with the
                       questions drawn for them (if_made): made at the first chance they get, or at a later one. A
                       "yes" above is no promise. `made_at` has the same by the place where it was made, and
                       `offered_in` says how often a question that asks the step really offers the mistake"""
    rows, out = {r["id"]: r for r in lesson_steps()}, []
    for mid, m in mc.CATALOG.items():
        at = [rows[rid] for (rid, x) in played()["chance"] if x == mid]
        picks = [(r["operation"], w, x["how"]) for r in rows.values() for w in r["wrong"] for x in w["links"] if x["id"] == mid]
        ops = {r["operation"] for r in at}
        aimed = {op for op, w, _ in picks if w["offered"] == AIMED} - ops
        shows: dict[str, dict] = {}
        for r in rows.values():
            if any(met(w) and x["id"] == mid for w in r["wrong"] for x in w["links"]) \
                    or (r["target"] == "order" and any(mid in x.split("+") for x in r["orders"]["linked"])):
                shows[r["exposure"]] = r
        by = "operation" if len(mc.ops_for(mid)) >= 2 else "family"
        left = {x: len({r[by] for r in at if r["family"] != s["family"] and not _earlier(r, s)}) for x, s in shows.items()}     # where a right answer still speaks against it
        open_ = {x: [(s, code) for s, j in judged(_questions(), (r, mid)).items() for code in waits(j, mid)] for x, r in shows.items()}
        tries = {lv: [if_made(mid, k, lv) for k in range(LEARNERS)] for lv in LEVELS}
        offered_in = {x: how for (x, m_), how in _how_often().items() if m_ == mid}
        stuck = [x for x in shows if open_[x]]
        out.append({"id": mid, "skill": catalog.link_of(mid), "belief": m.belief, "described_on": sorted(m.mutants),
                    "offered_on": sorted(ops), "only_when_aimed_at": sorted(aimed),
                    "nowhere_on": sorted(set(m.mutants) - ops - aimed),
                    "links": dict(Counter(how for _, w, how in picks if met(w))),
                    "steps_by_skill": dict(sorted(Counter({r["exposure"]: r["skill"] for r in at}.values()).items())),
                    "cleared_by": {"operation": "operations", "family": "kinds of question"}[by], "places_left": left,
                    "bank_can_clear": "nothing shows it" if not shows else "yes" if not stuck else
                    "never" if len(stuck) == len(shows) else "depends on where it was shown",
                    "learners_clear": {lv: {"first_chance": _tally([t[0] for t in ts if t]), "later": _tally([x for t in ts for x in t[1:]])}
                                       for lv, ts in tries.items()},
                    "made_at": {x: {lv: _tally([y for t in ts for y in t if y[0] == x]) for lv, ts in tries.items()} for x in offered_in},
                    "offered_in": offered_in,
                    "stuck_if_shown_on": sorted(stuck),
                    "stuck_with": min((left[x] for x in stuck), default=None),
                    "blocks": sorted({s for xs in open_.values() for s, _ in xs if s.startswith("KC")}),
                    # does the server say that questions are missing, or keep asking for an answer no question can give?
                    "server_notices": bool(stuck) and all(code == "insufficient_bank" for xs in open_.values() for _, code in xs),
                    "teacher_labels": sum(mid in v for v in mc._LABELS.values()), "review": _review("misconception_links")})
    return tuple(out)


def links() -> list[dict]:
    """Every (step, wrong choice, mistake) of the lesson questions, once per blank or fix."""
    return [{"step": r["id"], "operation": r["operation"], "format": r["format"], "counts_for": r["skill"],
             "choice": w["text"], "offered": w["offered"], "review": w["review"], **x}
            for r in lesson_steps() for w in r["wrong"] for x in w["links"]]


def probes() -> list[dict]:
    """The brief's example tasks, one by one: is there a question that already does it?"""
    return [{**p, "skill": p["shows"][:4], "state": "exists" if p.get("covered_by") else "missing", "review": _review("bank_notes")}
            for p in notes()["probes"]]


def units() -> list[dict]:
    out = []
    for n, u in enumerate(curriculum.UNITS, 1):
        mine = [r for r in lesson_steps() if r["unit"] == n]
        measured = Counter({r["exposure"]: r["skill"] for r in mine}.values())
        out.append({"unit": n, "id": u.id, "title": u.title, "operations": list(u.ops), "measures": dict(sorted(measured.items())),
                    "only_touched": sorted({k for r in mine for k in r["touched"]} - set(measured)),
                    "warm_up": sorted(t for t in placement.TASKS if _map(f"lab:{t}", "pick").kc in measured),
                    "probes": {p["id"]: p["state"] for p in probes() if p["unit"] == u.id}})
    return out


def missing() -> list[dict]:
    """Everything a lesson cannot ask, or cannot show, today."""
    out: list[dict] = []

    def add(kind: str, what: str, today: str, *, unit=None, operation=None, skill=None) -> None:
        out.append({"kind": kind, "unit": unit, "operation": operation, "skill": skill, "what": what, "today": today})

    for p in probes():
        if p["state"] == "missing":
            add("a prediction or diagram question the TA6.6 brief asks for", p["task"], p["gap"],
                unit=UNIT_NO[p["operation"]], operation=p["operation"], skill=p["skill"])
    for u in first_visits():
        none = sorted({r["skill"] for r in lesson_steps() if r["unit"] == u["unit"] and (after_help(r)["first_visit"] or {}).get("state") == "nothing"})
        if none:
            add("a second question for the same skill on a first visit to the unit",
                f"After help on a fill-in question: one more for {', '.join(none)}.",
                f"For {u['none']} of the {u['blanks']} blanks there is none that would show it" + (
                    f", and for up to {u['none_second']} once the unit's other operation was done." if u["none_second"] > u["none"] else "."),
                unit=u["unit"])
    for s in skills():
        if s["lesson_gaps"]:
            add("enough questions to verify a skill",
                "At least " + "; ".join(f"{g['need']} {GAPS[g['what']]} (lessons have {g['have']})" for g in s["lesson_gaps"]) + ".",
                "Not enough, so lessons can never verify the skill." + (
                    "" if s["server_gaps"] else " The server believes there are enough: it also counts tasks only the teacher's demo opens."),
                unit=s["first_unit"], skill=s["id"])
        for b in s["behaviours"]:
            if not b["counted_for_it"]:
                add("a question that shows one of the skill's behaviours", b["says"][0].upper() + b["says"][1:] + ".",
                    f"{b['lesson_steps']} lesson steps ask for it and count for another skill." if b["lesson_steps"] else
                    "No lesson question asks for it." + (f" Outside lessons: {', '.join(_say(x) for x in b['outside_lessons'])}."
                                                         if b["outside_lessons"] else ""),
                    unit=s["first_unit"], skill=s["id"])
    for o in operations():
        for say in o["boundary_missing"]:
            add("a boundary case", say[0].upper() + say[1:] + ".", "No question uses it, so the operation can never be verified.",
                unit=o["unit"], operation=o["operation"])
        for say in o["boundary_demo_only"]:
            add("a boundary case", say[0].upper() + say[1:] + ".", "Only the teacher's demo has it, so lessons can never verify the operation.",
                unit=o["unit"], operation=o["operation"])
        if not o["rubric"]:
            add("a rule for when the operation is verified", "Which steps and boundary cases it needs.", "There is no rule, so it is never judged.",
                unit=o["unit"], operation=o["operation"])
    for m in mistakes():
        kind, ops = "a wrong choice that shows a mistake", m["described_on"]
        if m["bank_can_clear"] == "nothing shows it":
            today = "No wrong choice is linked to it, so it is never noticed."
        elif m["bank_can_clear"] != "yes":
            kind = "a question that can clear a mistake"
            where = "Once a learner has shown it" if m["bank_can_clear"] == "never" else \
                f"If it is shown here: {', '.join(dict.fromkeys(_say(x) for x in m['stuck_if_shown_on']))}"
            today = f"{where}, the rule asks for a right answer in two {m['cleared_by']}, at other steps than that one. Lessons have " \
                    f"{('none', 'one')[m['stuck_with']]} left, so the mistake stays open and {', '.join(m['blocks'])} cannot be verified."
        elif m["only_when_aimed_at"]:
            ops, today = m["only_when_aimed_at"], "There it is offered only in a question picked for this mistake, after the learner has shown it somewhere else."
        else:
            continue
        units_ = {UNIT_NO[o] for o in ops}
        add(kind, f"{m['belief']} ({m['id']})", today, unit=min(units_) if len(units_) == 1 else None, operation=", ".join(ops), skill=m["skill"])
    return out


def decisions() -> list[dict]:
    """What a teacher has to settle before Phase B builds on this map: what happens today, the
    choices, and the developer's suggestion (a suggestion, not a review)."""
    lines: dict[str, set] = {}
    for r in lesson_steps():
        if r["format"] == FORMATS["fill_blank"]:
            lines.setdefault(r["exposure"], set()).add((r["shows"] or "none")[:4])
    picks = [x for x in links() if met(x)]
    own = sum(x["how"] == HOW[0] for x in picks)
    clear, luck = Counter(m["bank_can_clear"] for m in mistakes()), chances()
    blocked = sorted({kc for m in mistakes() for kc in m["blocks"] if best_case()[kc]["result"] == "verified"})
    start = {r["operation"] for r in lesson_steps() if r["family"] == "walk.start_at_head"}
    block = [o for o in OPS if notes()["orderings"][o].get("case") == "one block"]
    head = orders("insertAtHead")
    first = first_visits()
    return [
        {"question": "Should an answer count for the skill of the blank, or for the skill of the whole line?",
         "today": f"A line counts for one skill, whichever part is blank. On {sum(len(x) > 1 for x in lines.values())} of {len(lines)} lines "
                  "the blanks ask for different skills. Example: the loop of deleteEntireList counts for KC07 (save the next node first), "
                  "but its four blanks ask what to save, what to free, how to go on after the free, and when to stop.",
         "choices": ["A. By blank. The skill list then has to be clear first: see the sheet 'Skills', column 'Can be read in two ways'.",
                     "B. By line, as now.", "C. Remove the blanks that do not fit the line's skill."], "suggestion": "A"},
        {"question": "Does choosing where a pointer starts (curr = head) show a skill?",
         "today": f"It counts for KC05 (Traversal) on {len(start)} operations, and for KC11 where slow, fast or the merged list start. "
                  "For KC05: the skill list says 'a walk starts at head', and starting after head is listed as a KC05 mistake. Against it: "
                  "what shows the skill is following each move and saying where the walk ends, and no lesson question that counts for KC05 asks for that.",
         "choices": ["A. No: record it, give no credit, and write questions that trace a walk.", "B. Yes, keep it."], "suggestion": "A"},
        {"question": "What shows Linking an insertion, KC08: each link of it, or only a whole insertion?",
         "today": "The skill list says 'builds or repairs a whole insertion', and that getting only the last blank right does not count. "
                  "Today single blanks count too, for example newNode.next = ___, and also the last line (head = newNode) of insertAtHead "
                  "and insertIntoEmpty.",
         "choices": ["A. Each link of the new node counts, but the last line alone does not.",
                     "B. Only questions about a whole insertion count (order the lines, find the bug).",
                     "C. Leave it, and take that sentence out of the skill list."], "suggestion": "A"},
        {"question": "Changing the arrow of the node before (curr.next = ...): which skill is that?",
         "today": "It counts for KC03 (a variable versus a link) in insertAtTail, removeAtTail and insertAtPosition, for KC09 (deleting) "
                  "in removeAtPosition, and for KC12 (structure) where sortList cuts the list (slow.next = NULL).",
         "choices": ["A. KC03 everywhere.", "B. By what the operation does: KC03 when inserting, KC09 when removing, KC12 when splitting.",
                     "C. Leave it."], "suggestion": "A"},
        {"question": "What does an ordering question show when its loop is one block?",
         "today": f"In {', '.join(block)} the steps the skill is about happen inside the loop, and the loop is a single block. "
                  "So their order is never asked, and the wrong lines mixed in do not ask about them either. The question still counts "
                  "for KC07 or KC11.",
         "choices": ["A. Record it, no credit.", "B. Split the loop into its lines.", "C. Leave it."], "suggestion": "A now, B when new questions are written"},
        {"question": "When a learner puts the lines in a wrong order, which skill did they miss?",
         "today": f"The whole question counts against one skill, whatever went wrong. In insertAtHead that is KC07 (link before moving head), "
                  f"but only {head['linked'].get('move-before-link', 0)} of the {head['wrong']} possible wrong orders is that mistake.",
         "choices": ["A. Count it against the skill only when the order shows a mistake of that skill, otherwise record \"cause unknown\".", "B. Leave it."],
         "suggestion": "A"},
        {"question": "Which links between a wrong choice and a mistake may Mira use?",
         "today": f"There are {len(picks)} links between a mistake and a wrong choice a learner can pick. In {own} the choice is the mistake "
                  f"list's own example. The other {len(picks) - own} rest only on the program ending the same way when it runs. A right answer "
                  "also counts against every mistake linked to the choices it was shown with. No teacher has confirmed a link.",
         "choices": ["A. Only links a teacher confirmed.", "B. The list's own examples now, the others once confirmed.", "C. All, as now."], "suggestion": "B"},
        {"question": "After help, when does the next right answer show that the learner can do it alone?",
         "today": "Minutes after help on a blank, finding the bug in the same operation counts as the learner's own work. A line that the question "
                  "before showed already filled in does not (at the easy setting at most two lines are asked). A question on the very step that was helped "
                  f"does not count for a day. On a first visit only fill-in questions are open, and for at least {sum(u['none'] for u in first)} of "
                  f"{sum(u['blanks'] for u in first)} blanks the unit has none that would show it.",
         "choices": ["A. Another way of asking is enough.", "B. It must be another operation.", "C. It must be on another day."],
         "suggestion": "A while practising, but never a line that was just shown. The rule for \"verified\" already asks for another operation"},
        {"question": "Unit 1 needs skills that lessons do not ask about there. How should that be fixed?",
         "today": "KC07, KC08 and KC09 build on KC03 (a variable versus a link), which first counts in Unit 2. No lesson answer counts for "
                  "KC01 or KC02. The optional warm-up asks about them, but a prediction never counts. Some blanks in Unit 1 do ask for one of "
                  "these skills and count for another, for example ___ = newNode, where the choice is between head and an arrow (KC03).",
         "choices": ["A. Add short KC01, KC02 and KC03 questions to Unit 1.",
                     "B. Count the blanks there that already ask for KC02 or KC03, and add questions only for what is still missing.",
                     "C. Rely on the warm-up, as now."],
         "suggestion": "B if credit goes by blank (decision 1), otherwise A"},
        {"question": "What should count for Boundary cases, KC10?",
         "today": "In lessons only the first line of sortList does. insertIntoEmpty, which the rules call this skill's home, counts for KC04 and KC08.",
         "choices": ["A. Count the empty-list questions of insertIntoEmpty for KC10 and write the missing cases.", "B. Drop KC10 as a skill of its own."],
         "suggestion": "A"},
        {"question": "A wrong choice pointed to a mistake. What should clear it again?",
         "today": "The skill cannot be verified until the learner is right, without help, at two other places that offer the same wrong idea: "
                  "in two operations, or in two kinds of question if only one operation has it. "
                  f"For {clear['never']} of the {len(mistakes())} mistakes the lessons do not have two such places. For {clear['depends on where it was shown']} "
                  f"more it depends on where the mistake was shown. So one wrong choice can keep {', '.join(blocked[:-1])} or {blocked[-1]} from ever "
                  f"being verified. For the other {clear['yes']} there are enough questions, but it is partly luck: a right answer counts only if the "
                  "question offered the wrong idea again, came after the mistake and was new to the learner. Made-up learners who got everything "
                  f"right after the mistake cleared it in {luck['first_chance'][0]:,} of {luck['first_chance'][1]:,} cases when they made it the first "
                  f"time it was offered, and in {luck['later'][0]:,} of {luck['later'][1]:,} when they made it later (middle setting).",
         "choices": ["A. Keep the rule. Write the missing questions, and let Mira pick a question that offers the wrong choice again. Where there is none, "
                     "she says that questions are missing.",
                     "B. One right answer at another place is enough.", "C. Let a mistake block a skill only if a teacher confirmed its link (decision 7)."],
         "suggestion": "A"},
    ]


def versions() -> dict:
    return {"bank": tasks.BANK_VERSION, "skills": catalog.VERSION, "rubric": RUBRIC,
            "warm_up": placement.VERSION, "lab": bank_fingerprint(), "notes": notes()["version"]}


def audit() -> dict:
    """Everything above as data (the .json next to the review sheet)."""
    return {"what": "TA6.6 Phase A: the teaching bank as it is today. Nothing in it has been reviewed by a teacher.",
            "how_to_read": {
                "bank_can_clear": "the most the bank allows: every lesson question comes after the mistake, offers every wrong choice it ever could and is answered right",
                "learners_clear, made_at": f"setting (1 easy, 2 middle, 3 hard) -> [how often cleared, how often made] by {LEARNERS} made-up learners, each with the "
                                           "questions drawn for them on one pass through the course, all right after the mistake. A computer's try-out, not real learners",
                "offered, asked, offered_in": "setting -> how often, 0 never to 1 always, over the questions built for this audit",
                "choices": "what a diagram task shows, with the server's mark. 'unsure' is the answer 'Not sure': recorded as that, never as wrong"},
            "versions": versions(), "reviewed": reviewed(), "readings": {**agreement(), "in_doubt": doubts()},
            "decisions": decisions(), "missing": missing(), "first_visits": first_visits(),
            "units": units(), "operations": operations(), "skills": list(skills()), "prerequisites": prerequisites(),
            "mistakes": list(mistakes()), "probes": probes(),
            "steps": [{**r, "after_help": after_help(r)} if r["served"] == "lesson" else r for r in steps()]}


# ── the AI question pool (local database, read-only) ──────────────────────────

def pool() -> dict:
    """What the pool holds, and whether it could fill anything found missing here."""
    from app.database import SessionLocal
    from app.models import QuestionPool
    from app.services import misconception_model as mm
    from app.services import question_pool as qp
    db = SessionLocal()
    try:
        rows = db.query(QuestionPool).all()
        current = [r for r in rows if qp.is_current(r)]
        combos = Counter((r.operation, r.question_type, r.intra_difficulty) for r in current)
        own, new, shown = {op: {b["line"] for b in _BUGS[op]} for op in OPS}, Counter(), set()
        for r in current:
            shown |= mm.available(mm.item_tags(r.payload or {}))
            line = (r.payload or {}).get("bug_line")
            if r.question_type == "find_bug" and line not in own[r.operation]:
                sm = _map(f"op:{r.operation}:find_bug", "line", line)
                new[(r.operation, line, sm.kc, sm.family)] += 1
        known = {e["family"] for e in assessment.bank(RUBRIC)}
        return {"rows": len(rows), "current": len(current), "outdated": len(rows) - len(current),
                "outdated_by_operation": dict(Counter(r.operation for r in rows if not qp.is_current(r))),
                "types": dict(Counter(r.question_type for r in current)),
                "at_or_below_refill_mark": sorted(f"{o} {t} {i}" for o in OPS for t in qp.POOLED_TYPES for i in LEVELS
                                                  if combos[(o, t, i)] <= qp.LOW_WATER),
                "combinations": len(OPS) * len(qp.POOLED_TYPES) * len(LEVELS),
                "bugs_on_lines_the_lessons_have_none_for": [
                    {"operation": op, "line": line, "questions": k, "skill": kc, "new_kind_of_question": fam not in known}
                    for (op, line, kc, fam), k in sorted(new.items(), key=lambda x: (OPS.index(x[0][0]), x[0][1]))],
                "mistakes_the_lessons_lack": sorted(shown - {m for _, m in played()["chance"]})}
    finally:
        db.rollback()
        db.close()


# ── the review sheet for a teacher ────────────────────────────────────────────

README = """The linked-list questions, for a teacher's review (TA6.6 Phase A)

What this is: every question a lesson can ask, what it really asks for, and which skill an answer counts for today. It was written by the developer with an AI assistant. No teacher has confirmed any of it.
Why it matters: Mira recommends the next question, and says what a learner can do, from this list. If a question counts for the wrong skill, both go wrong.

Please fill in only the yellow columns. Leave a row empty if you have no opinion.

With 25 minutes: the sheet 'Decisions'. {n} questions; most of the red rows elsewhere follow from them.
With an hour: also the red cells of 'Skills' ({unclear} descriptions that can be read in two ways), 'Missing' (what to write first), and the red rows of 'Questions' (filter the column 'Look at this first').
The rest is there to look things up.

Decisions: what happens today, the choices, and the developer's suggestion.
Missing: questions and rules the lessons do not have yet.
Questions: one row per question step. ___ marks the blank. A find-the-bug question asks twice (which line, which fix) and has one row. An ordering question mixes in wrong lines that have to be left out: one at the easy setting, two at the middle, three at the hard one. Some diagram questions also offer 'Not sure'. That is recorded as its own answer, never as a wrong one, so it has its own column.
Skills: the twelve skills, what each needs first, and which descriptions can be read in two ways.
Mistakes: the wrong ideas a wrong choice can point to, and the skill each belongs to. Three columns ask whether a mistake can be cleared again. 'Enough questions' is about the whole bank: could it be cleared if every question came after the mistake and showed all its wrong choices? The two 'Made-up learners' columns are about what one learner really gets.
Wrong choices: which wrong choice points to which mistake, and how often a question offers it. To look at only; there is a separate sheet for confirming these.
Operations: the twelve operations at a glance. To look at only.

Words used here:
Counts for: the one skill an answer is evidence for or against. One question gives a skill at most one credit.
First and second reader: what each lesson question asks for was read twice. The first reading is the developer's, made with an AI assistant. The second is another AI's, which did not see the first or the skill an answer counts for. Neither is a teacher.
Verified: the server's own rule says a skill was shown often enough, in different ways, without help.
Clearing a mistake: after a wrong choice that points to it, the learner has to be right, without help, at two other places that offer the same wrong idea. A question shows only some of its wrong choices, drawn anew each time. A right answer counts only if the question offered the wrong idea, and only the first time the question is asked. A blank does not count either if an earlier question showed that line filled in.
Made-up learners: {learners} learners who exist only in the computer. Each is asked one question of each kind for every operation, all at one setting. Whenever the mistake is offered, we try: if it is made here and everything after it is right, is it cleared in the end? '7 of 31' means: made 31 times, cleared 7 times.
First visit: a learner new to the unit. Only fill-in questions on the unit's main operations are open.
Later: every kind of question on every operation of the unit is open.
Setting: a lesson starts on the middle setting. It moves to the hard one after mostly right answers and to the easy one after repeated mistakes. The easy one asks at most two blanks and shows one wrong choice.
Warm-up: the optional diagram questions before the first lesson. They are recorded but never count.
Teacher's demo: questions that exist but that no learner's lesson opens today."""


def _often(shares: dict[int, float] | str) -> str:
    """At the easy, the middle and the hard setting."""
    return shares if isinstance(shares, str) else " / ".join({0: "never", 1: "always"}.get(v, "sometimes") for v in shares.values())


def _tries(m: dict, when: str) -> str:
    return "\n".join(f"{SETTINGS[lv - 1]}: {x[when][0]} of {x[when][1]}" for lv, x in m["learners_clear"].items() if x[when][1])


def _wrongs(r: dict) -> str:
    """The wrong choices a learner can meet, as a teacher reads them."""
    if r["format"] == ARROW:
        return f"any other arrow ({len(r['wrong'])})"
    return "\n".join(w["text"].replace("{value}", "v") for w in r["wrong"] if met(w))


RESTS_ON = {HOW[0]: "it is the mistake list's own example", HOW[1]: "the same line is wrong and the program ends the same way",
            HOW[2]: "another line is wrong, but the program ends the same way"}


def _say(exposure: str) -> str:
    """A question in a teacher's words."""
    op, *rest = exposure.split(":")
    if op == "lab":
        return f"warm-up question {rest[0]}" if exposure in placement.ITEMS else f"the diagram task '{rest[0]}'"
    kind = {"fill_blank": f"fill in line {int(rest[1][4:]) + 1}" if rest[0] == "fill_blank" else "", "ordering": "order the lines",
            "find_bug": "choose the fix" if rest[-1] == "fix" else "find the bug"}[rest[0]]
    return f"{kind} ({TEMPLATES[op]['title']})"


def _next(a: dict | None) -> str:
    if a is None:
        return ""
    says = list(dict.fromkeys(_say(x) for x in a["next"]))
    return a["state"][0].upper() + a["state"][1:] + (f": {', '.join(says[:3])}{' ...' if len(says) > 3 else ''}" if says else "")


def _look(r: dict, name: dict[str, str]) -> str:
    """Why a teacher should look at this question first, and which of the two readers says so."""
    def asks(xs: list) -> str:
        return "it asks for " + " or ".join(dict.fromkeys(name[x[:4]] if x else "none of the listed behaviours" for x in xs)) + "."
    if not r["doubted_by"]:
        return r["look"] or ""
    listed = " ".join(f"the skill list says this does not count: {e['says']}" for e in notes()["non_examples"]
                      if r["skill"] == e["skill"] and r["family"] in e["families"])
    first = listed or f"{asks([r['shows']])} {r['why']}"
    if r["second"] is None:
        return first[0].upper() + first[1:]
    second = asks(r["second"])
    if not r["flags"]:
        return f"Only the second reader: {second}"
    if r["doubted_by"] == "one of two readers":
        return f"Only the first reader: {first} The second: {second}"
    return f"Both readers: {first}" if not listed and second == asks([r["shows"]]) else \
        f"Both readers doubt it. The first: {first} The second: {second}"


def write_sheet(path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.page import PageMargins
    from openpyxl.worksheet.properties import PageSetupProperties
    fill = {k: PatternFill("solid", fgColor=c) for k, c in (("teacher", "FFF2CC"), ("flag", "F8CBAD"), ("head", "D9E1F2"))}
    name = {kc: f"{kc} {e['name']}" for kc, e in catalog.kcs().items()}
    title = {op: TEMPLATES[op]["title"] for op in OPS}
    belief = {m["id"]: m["belief"] for m in mistakes()}
    wb = Workbook()
    me = wb.active
    me.title = "Read me"
    for i, line in enumerate(README.format(n=len(decisions()), unclear=len(notes()["unclear"]), learners=LEARNERS).split("\n")):
        me.append([line])
        me.cell(row=i + 1, column=1).font = Font(name="Arial", size=14 if i == 0 else 11, bold=i == 0 or line.startswith("Please"))
        me.cell(row=i + 1, column=1).alignment = Alignment(wrap_text=True, vertical="top")
        me.row_dimensions[i + 1].height = 22 if i == 0 else 15 * max(1, len(textwrap.wrap(line, 98)))
    me.column_dimensions["A"].width = 110

    def _code(r: dict) -> str:
        return r["code"].replace(" / ", "\n").replace("{value}", "v")

    def table(sheet: str, cols: list[tuple[str, int]], rows: list[list], answers: tuple = (), choices: str = "", flag: str | None = None):
        ws = wb.create_sheet(sheet)
        heads = [h for h, _ in cols] + list(answers)
        ws.append(heads)
        for row in rows:
            ws.append(row + [None] * len(answers))
        widths = [w for _, w in cols] + [16, 34, 34, 34][:len(answers)]
        for k, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(k)].width = w
        ws.row_dimensions[1].height = 4 + 13 * max(len(textwrap.wrap(h, max(6, int(w * 0.85)))) for h, w in zip(heads, widths))
        for r in ws.iter_rows():
            for c in r:
                c.font = Font(name="Arial", size=10, bold=c.row == 1)
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if isinstance(c.value, int) else None)
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.data_type = "s"                          # a line of code, not a formula
                if c.column > len(cols):
                    c.fill = fill["teacher"]
                elif c.row == 1:
                    c.fill = fill["head"]
                elif flag and heads[c.column - 1] == flag and c.value:
                    c.fill = fill["flag"]
        if choices and rows:
            dv = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=True)
            ws.add_data_validation(dv)
            col = get_column_letter(len(cols) + 1)
            dv.add(f"{col}2:{col}{len(rows) + 1}")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.print_title_rows = "1:1"
        ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.4, bottom=0.4)

    table("Decisions", [("#", 5), ("Question", 42), ("What happens today", 70), ("Choices", 60), ("Developer's suggestion", 24)],
          [[i, d["question"], d["today"], "\n".join(d["choices"]), d["suggestion"]] for i, d in enumerate(decisions(), 1)],
          ("Your choice", "Note"), "A,B,C,Other (see note)")
    table("Missing", [("#", 5), ("What is missing", 36), ("Unit", 6), ("Operation", 24), ("Skill", 30), ("In detail", 56), ("What there is today", 60)],
          [[i, m["kind"][0].upper() + m["kind"][1:], m["unit"], ", ".join(title.get(o, o) for o in (m["operation"] or "").split(", ")),
            name.get(m["skill"], ""), m["what"], m["today"]] for i, m in enumerate(missing(), 1)],
          ("Write it?", "Note"), "First,Later,No")
    rows = []
    for r in steps():
        if r["target"] == "line":
            continue                                            # one row per bug: the fix's row names both steps
        after = after_help(r) if r["served"] == "lesson" else {"first_visit": None, "all_open": None}
        kind = "find and fix the bug" if r["format"] == FORMATS["fix"] else r["format"]
        rows.append([len(rows) + 1, r["unit"], title.get(r["operation"], ""), kind,
                     "\n".join(x for x in (r.get("prompt"), r.get("board"), _code(r)) if x), r["asks"], r["answer"].replace("{value}", "v"),
                     _wrongs(r), "yes" if r["not_sure"] else "", name[r["skill"]], _look(r, name), _often(r["asked"]),
                     _next(after["first_visit"]), _next(after["all_open"]), r["served"], _reading(r["id"])])
    table("Questions", [("#", 5), ("Unit", 6), ("Operation", 22), ("Kind of question", 18), ("Code", 46), ("What it asks for", 38),
                        ("Right answer", 26), ("Wrong choices", 34), ("Also offers 'Not sure'", 11), ("Counts for", 26), ("Look at this first", 50), ("Asked at the easy / middle / hard setting", 24),
                        ("After help on a first visit: the next question for the skill", 34), ("After help later", 34),
                        ("Where a learner meets it", 18), ("Id (for the developer)", 34)],
          rows, ("Right skill?", "Better skill", "Note"), "Yes,No,Partly", "Look at this first")
    table("Skills", [("Skill", 28), ("What shows it", 44), ("Can be read in two ways", 48), ("What does not count", 36), ("Needs first", 28),
                     ("First counts in unit", 10),
                     ("Warm-up questions", 12), ("Lesson steps that count", 10), ("At best, after every lesson question", 20),
                     ("Never asked for in a lesson question that counts for it", 44)],
          [[name[s["id"]], s["observable"], notes()["unclear"].get(s["id"], ""), s["does_not_count"], "\n".join(name[p] for p in s["prerequisites"]) or "nothing", s["first_unit"] or "never",
            ", ".join(s["warm_up"]), s["lesson_steps"], "cannot be verified" if s["best_case"] != "verified" else "verified" if
            s["best_case_always_right"] == "verified" else "verified, but only with questions of the easy setting",
            "\n".join(b["says"] for b in s["behaviours"] if not b["counted_for_it"])] for s in skills()],
          ("Needs first: right?", "Should be", "Which reading is meant?", "Note"), "Yes,No,Partly", "Can be read in two ways")
    table("Mistakes", [("The wrong idea", 50), ("Belongs to", 28), ("Described on", 28), ("A lesson question can offer it on", 28),
                       ("Once shown: are there enough questions to clear it?", 28),
                       ("Made-up learners: cleared when made at the first chance", 18), ("Made-up learners: cleared when made later", 18),
                       ("Wrong choices that are its own example", 14), ("Wrong choices linked by the result only", 14),
                       ("Questions that offer it, by the skill they count for", 24), ("Id (for the developer)", 22)],
          [[m["belief"], name[m["skill"]], ", ".join(title[o] for o in m["described_on"]), ", ".join(title[o] for o in m["offered_on"]) or "nowhere",
            {"yes": "yes", "never": "never", "nothing shows it": "no question can show it"}.get(
                m["bank_can_clear"], "not if shown in: " + ", ".join(dict.fromkeys(_say(x) for x in m["stuck_if_shown_on"]))),
            _tries(m, "first_chance"), _tries(m, "later"), m["links"].get(HOW[0], 0), sum(v for k, v in m["links"].items() if k != HOW[0]),
            ", ".join(f"{k}: {v}" for k, v in m["steps_by_skill"].items()), m["id"]] for m in mistakes()],
          ("Right skill?", "Better skill", "Note"), "Yes,No,Partly")
    by = {r["id"]: r for r in steps()}
    table("Wrong choices", [("Unit", 6), ("Operation", 22), ("Kind of question", 18), ("Code", 46), ("Wrong choice", 40), ("Points to the wrong idea", 50),
                            ("Which belongs to", 28), ("The question counts for", 28), ("The link rests on", 24), ("Offered at the easy / middle / hard setting", 24), ("Checked by a teacher", 14)],
          [[by[x["step"]]["unit"], title[x["operation"]], x["format"], _code(by[x["step"]]), x["choice"], belief[x["id"]],
            name[x["skill"]], name[x["counts_for"]], RESTS_ON[x["how"]],
            _often(x["offered"]), x["review"]] for x in links()])
    table("Operations", [("Unit", 6), ("Operation", 24), ("Skills its questions count for", 40), ("Skills it only touches (no credit)", 28),
                         ("Orders that work", 14), ("What the wrong orders point to", 40), ("Boundary cases without a lesson question", 34),
                         ("At best, after every lesson question", 20)],
          [[o["unit"], title[o["operation"]], "\n".join(name[k] for k in o["measures"]), "\n".join(name[k] for k in o["only_touched"]),
            f"{o['orders']['right']} of {o['orders']['all']}",
            "\n".join(f"{v}: {'no listed mistake' if k == 'nothing' else ' + '.join(belief[m] for m in k.split('+'))}"
                      for k, v in sorted(o["orders"]["linked"].items(), key=lambda x: (x[0] == "nothing", -x[1]))),
            "\n".join(o["boundary_missing"] + o["boundary_demo_only"]),
            {"verified": "verified", "no rule": "never judged (no rule)"}.get(o["best_case"], "cannot be verified")] for o in operations()])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


# ── printing ──────────────────────────────────────────────────────────────────

def _names(xs) -> str:
    return ", ".join(xs) or "-"


def print_operation(op: str) -> None:
    o = next(x for x in operations() if x["operation"] == op)
    print(f"{op} (Unit {o['unit']}): measures {_names(o['measures'])}; only touched {_names(o['only_touched'])}")
    for r in lesson_steps():
        if r["operation"] != op:
            continue
        print(f"\n  {r['id']}\n    {r['format']}: {r['code']}\n    asks: {r['asks']}\n    counts for {r['skill']} ({r['family']}), "
              f"needs {_names(r['prerequisites'])}; asked " + " / ".join(f"{100 * v:.0f}%" for v in r["asked"].values()))
        for w in r["wrong"]:
            print(f"      wrong: {w['text']}  [{_often(w['offered'])}]" + "".join(f"  -> {x['id']} ({x['skill']}, {x['how']})" for x in w["links"]))
        if r["doubted_by"]:
            print(f"    IN DOUBT ({r['doubted_by']})")
        for f in r["flags"]:
            print(f"         {f}")
        if r["why"]:
            print(f"         {r['why']}")
        if r["second"] is not None:
            print("         second reader: " + " or ".join(x or "none of the behaviours" for x in r["second"]))
        if r["look"]:
            print(f"    LOOK {r['look']}")
        a = after_help(r)
        for when, x in (("first visit", a["first_visit"]), ("all formats open", a["all_open"])):
            if x:
                print(f"    after help, {when}: {x['state']}" + (f" ({_names(x['next'][:4])}{' ...' if len(x['next']) > 4 else ''})" if x["next"] else ""))


def print_summary(with_pool: bool) -> None:
    ls, g = lesson_steps(), played()
    print(", ".join(f"{k} {x}" for k, x in versions().items()))
    print(f"{len(steps())} scored steps: {len(ls)} in lessons ({len({r['exposure'] for r in ls})} that can each count once), "
          f"{sum(r['served'] == 'warm-up' for r in steps())} in the warm-up, "
          f"{sum(r['served'] not in ('lesson', 'warm-up') for r in steps())} a learner cannot reach")
    print(f"graded by the server: {g['graded']}; problems: {len(g['problems'])}", *g["problems"], sep="\n   ")
    print("reviewed by a teacher:", ", ".join(f"{k}: {x}" for k, x in reviewed().items()))
    print("\nUNITS")
    for u in units():
        print(f"  {u['unit']} {u['title']}: measures {u['measures']}; only touched {_names(u['only_touched'])}; probes {u['probes']}")
    who = Counter(r["doubted_by"] for r in ls if r["doubted_by"])
    print(f"\nCREDIT: is the counted skill the one the step asks for? In doubt on {sum(who.values())} of {len(ls)} lesson steps: {dict(who)}")
    for text, k in sorted(doubts().items(), key=lambda x: -sum(x[1].values())):
        print(f"  {sum(k.values()):3}  {text}: {dict(k)}")
    print(f"  the only credit for the skill in its question: {dict(Counter(only_credit(r) for r in ls if r['doubted_by']))}")
    print(f"  the two readings: {agreement()}")
    print("\nSKILLS")
    for s in skills():
        gaps = "; ".join(f"{x['what']} {x['have']} of {x['need']}" for x in s["lesson_gaps"]) or "enough questions"
        print(f"  {s['id']} {s['name']}: {s['lesson_steps']} lesson steps, first in Unit {s['first_unit'] or '-'}, warm-up "
              f"{_names(s['warm_up'])}; lessons alone: {gaps}")
        for b in s["behaviours"]:
            if not b["counted_for_it"]:
                print(f"       no lesson step counts for: {b['says']}" + (f" ({b['lesson_steps']} steps ask it and count elsewhere)" if b["lesson_steps"] else ""))
    print("\nPREREQUISITES not shown in time")
    for p in prerequisites():
        if p["state"] != "in time":
            print(f"  Unit {p['unit']} {p['skill']} needs {p['needs']}: {p['state']}; warm-up {_names(p['warm_up'])}")
    print("\nOPERATIONS")
    for o in operations():
        print(f"  {o['operation']}: only touched {_names(o['only_touched'])}; measured, not listed {_names(o['not_listed'])}; "
              f"orders right {o['orders']['right']} of {o['orders']['all']}, wrong ones linked to {o['orders']['linked']}; "
              + ("" if o["rubric"] else "no rubric entry; ") + f"boundary cases without a question: {_names(o['boundary_missing'])}"
              + (f"; only in the demo: {_names(o['boundary_demo_only'])}" if o["boundary_demo_only"] else ""))
    print("\nMISTAKES")
    for m in mistakes():
        print(f"  {m['id']} ({m['skill']}): described on {len(m['described_on'])} operations, offered on {len(m['offered_on'])}"
              + (f", only when aimed at on {_names(m['only_when_aimed_at'])}" if m["only_when_aimed_at"] else "")
              + (f", nowhere on {_names(m['nowhere_on'])}" if m["nowhere_on"] else "")
              + f"; steps of {m['steps_by_skill']}; links {m['links']}; once shown, can the bank clear it: {m['bank_can_clear']}"
              + (f" ({_names(m['stuck_if_shown_on'])}; then {_names(m['blocks'])} stays open"
                 + ("" if m["server_notices"] else ", and the server keeps asking") + ")" if m["stuck_if_shown_on"] else "")
              + "; made-up learners cleared it " + ", ".join(f"{SETTINGS[lv - 1]} {x['first_chance'][0]} of {x['first_chance'][1]} (made later "
                                                             f"{x['later'][0]} of {x['later'][1]})" for lv, x in m["learners_clear"].items()))
    print(f"  all the bank can clear, together: {({SETTINGS[lv - 1]: chances(lv) for lv in LEVELS})}")
    ways, aimed = Counter(x["how"] for x in links() if met(x)), sum(x["offered"] == AIMED for x in links())
    print(f"  links a learner can pick: {sum(ways.values())}: {dict(ways)}; {aimed} more {AIMED}")
    for title, best in (("lessons alone", best_case()), ("lessons alone, always right (never the easy setting)", best_case(settings=LEVELS[1:])),
                        ("with the demo's tasks", best_case(True))):
        print(f"\nVERIFIED at best, {title}: " + _names(s for s, x in best.items() if x["result"] == "verified"))
    print("\nAFTER HELP: the best next question for the same skill")
    for when in ("first_visit", "all_open"):
        xs = [after_help(r)[when] for r in ls]
        print(f"  {when}: {dict(Counter(x['state'] for x in xs if x).most_common())}")
    print("  first visit, by unit:", *(f"{u['unit']}: none for {u['none']} of {u['blanks']}, up to {u['none_second']} on the operation done second;"
                                      for u in first_visits()))
    if with_pool:
        print("\nAI QUESTION POOL", json.dumps(pool(), ensure_ascii=False, indent=1))


def untouched(sheet: Path, data: Path) -> bool:
    """Is this sheet byte for byte the one this script wrote (the data next to it says so)? If not, someone has saved it since,
    maybe a teacher with their answers, and it is not ours to write over."""
    try:
        return hashlib.sha256(sheet.read_bytes()).hexdigest() == json.loads(data.read_text(encoding="utf-8"))["sheet_sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--op", choices=OPS, help="one operation, step by step")
    ap.add_argument("--out", type=Path, help="write the review sheet (.xlsx) and the data (.json) under this name")
    ap.add_argument("--pool", action="store_true", help="also count the AI question pool (local database, read-only)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    wrong = problems()
    if wrong:
        print("The notes no longer describe the bank:", *wrong, sep="\n  ")
        return 1
    if args.op:
        print_operation(args.op)
    elif args.out:
        sheet, data = args.out.with_name(args.out.name + ".xlsx"), args.out.with_name(args.out.name + ".json")
        if sheet.exists() and not untouched(sheet, data):
            print(f"Nothing was written. {sheet} is not as this script left it, so it may hold a teacher's answers. "
                  "Give another name with --out, or move that sheet and its .json away first.")
            return 1
        write_sheet(sheet)
        out = {**audit(), "sheet_sha256": hashlib.sha256(sheet.read_bytes()).hexdigest()}
        data.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{sheet}\n{data}")
    else:
        print_summary(args.pool)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

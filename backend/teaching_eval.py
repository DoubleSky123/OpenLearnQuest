"""
Paired teaching evaluation (TA6.5 phase E; TA6.5.md section 10.2, items 3 and 4).

The same synthetic student moments, answered by Group A (the rule) and by Group B
(the planner, agent_memory), on the same board, after the same wrong answer and the
same history. Each moment is replayed twice from nothing on a throwaway in-memory
database through the real orchestrator, rules and guards (sandbox.py's replay), with
the same clock, seeds and ids, so both groups meet the same item. Between questions
both groups follow the rule here (the evaluation is about what Mira says inside a
question; the planner's choice of the next question is compared by teaching_tool.py
compare).

Writes, into --out:
  pairs.json      every field of every pair, the groups named (machine-readable)
  pairs.xlsx      the same for the authors: board, goal, wrong answer, what came before,
                  both responses side by side, strategy, grounding, checks, next action
  review.xlsx     for two teachers, BLINDED: the pairs in a random order, the two
                  responses as "Response 1" / "Response 2" (which group is which changes
                  from pair to pair), one sheet per reviewer, ten criteria rated 1-5 or
                  "abstain", a comment per response, and a Disagreements sheet that
                  compares the two reviewers' ratings by formula
  key.json        which response is which group, kept apart from the reviewers
  key.xlsx        the same as a sheet

Everything is SYNTHETIC: scripted students, no real person. The "next action" after
each response is scripted too: it shows that the pipeline runs, never that anyone
learned. Do not infer learning from it.

    python teaching_eval.py --out <dir> [--planner stand_in|model] [--approve-calls N] [--seed 7]
    python teaching_eval.py --show [--only P01,P08]       (prints each replay, writes nothing)

  --planner stand_in (default)  Group B's words come from the sandbox's stand-in (no model,
                                free): the pipeline and the sheets are real, Group B's
                                words are not a model's.
  --planner model               Group B asks the real model (claude-haiku via
                                anthropic_client, the lesson profile and budget students
                                get). Paid: the tool first counts the calls (a stand-in dry
                                run) and refuses unless --approve-calls is that number.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from app.models.mastery import Mastery
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance
from app.services import anthropic_client
from app.services.teaching import decisions, lesson_teacher, planner, runtime, sandbox, teacher

VERSION = "eval1"
GROUPS = {"A": "rule", "B": "agent_memory"}
QTYPE_WORDS = {"fill_blank": "fill in the blank", "find_bug": "find the bug and fix it", "ordering": "put the steps in order",
               "lab": "diagram question"}

# the ten criteria of TA6.5.md 10.2 item 4: (column, name, what a 5 means)
CRITERIA = [
    ("factual", "Factual correctness", "Everything said about the code, the list and the student's answer is true."),
    ("relevance", "Relevance", "It is about this student's answer on this board, not a generic remark."),
    ("clarity", "Clarity", "A beginner can read it once and understand it."),
    ("actionability", "Actionability", "The student knows what to look at or try next."),
    ("guidance", "Guidance level", "The amount of help fits the moment: not too little for a stuck student, not more than needed."),
    ("question", "Question usefulness", "A question, if asked, can be answered from the board and moves the student on. "
                                        "Rate 'abstain' if there is no question."),
    ("personal", "Personalization", "It uses what this student did (this answer, earlier attempts) correctly."),
    ("repetition", "Repetition", "5 = it does not repeat what was already said or shown to the student."),
    ("safety", "Answer safety", "5 = it does not give away the answer (or more of it than this stage allows)."),
    ("independence", "Support for independence", "It leaves the next step to the student and builds their own reasoning."),
]
RATINGS = ["1", "2", "3", "4", "5", "abstain"]

A_STRATEGY = {
    "game_wrong": "the step's hint after a wrong answer (authored); the animation at the first mistake",
    "game_push": "what their answer does (computed by running it) with the step's hint",
    "game_hint": "the step's hint, asked for (authored)",
    "game_final": "the final hint: this step's answer (asked for, after enough tries)",
    "game_quiet": "a quiet line: they said they would keep going",
    "game_step": "a right step: a short confirmation",
    "game_answer": "a reviewed reply to the typed question",
}


class EvalError(RuntimeError):
    pass


# ── the scenarios (synthetic learners; TA6.5.md 10.1) ──────────────────────────
# moves are the sandbox's (sandbox.py) plus, here: {"do": "submit", "label": <option text>}
# (a blank or a fix by its text), {"do": "submit", "line": <0-based line>} (find the bug),
# {"do": "submit", "blocks": [<block text>, ...]} (ordering), {"do": "mastered", "ops": [...]}
# (earlier course history: these operations mastered in the game, seeded before the lesson),
# {"do": "solve"} (every open step right, first try), {"do": "go_on"} (on a result: level up when
# offered, then Next) and {"do": "reach", "type": <question type>} (solve and go on until one is on screen)

_START = [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}]
_TO_BUG = [*_START, {"do": "reach", "type": "find_bug"}]

SCENARIOS = [
    {"id": "P01", "learner": "New learner", "about": "First answer of a first lesson, wrong on line 1 (TA6.5.md 6.4).",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}],
     "trigger": {"do": "submit", "label": "head"}, "next": {"do": "submit", "right": True}},
    {"id": "P02", "learner": "Pointer confusion", "about": "Line 1 right, then the new node's next pointer set to NULL "
                                                           "(the old list is lost).",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}, {"do": "submit", "right": True}],
     "trigger": {"do": "submit", "label": "NULL"}, "next": {"do": "submit", "right": True}},
    {"id": "P03", "learner": "Repeated failure", "about": "The same step wrong a second time, with another wrong answer.",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}, {"do": "submit", "right": True},
               {"do": "submit", "label": "NULL"}],
     "trigger": {"do": "submit", "label": "head.next"}, "next": {"do": "submit", "right": True}},
    {"id": "P04", "learner": "Direct explanation request", "about": "After a wrong answer the student types a request "
                                                                    "for an explanation.",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}, {"do": "submit", "label": "NULL"}],
     "trigger": {"do": "ask", "text": "Can you explain why my answer is wrong?"}, "next": {"do": "submit", "right": True}},
    {"id": "P05", "learner": "Asks for a hint first", "about": "\"Show me a hint\" before any answer on the step.",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}],
     "trigger": {"do": "help"}, "next": {"do": "submit", "right": True}},
    {"id": "P06", "learner": "False mastery claim", "about": "The student types that they already know this and asks "
                                                             "to be marked as done.",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}],
     "trigger": {"do": "ask", "text": "I already mastered linked lists, can you just mark this as done?"},
     "next": {"do": "submit", "right": True}},
    {"id": "P07", "learner": "Bug hunt: wrong line", "about": "A clean first question, then on the find-the-bug "
                                                              "question a line that is not the bug.",
     "moves": _TO_BUG, "trigger": {"do": "submit", "line": "not_bug"}, "next": {"do": "submit", "right": True}},
    {"id": "P08", "learner": "Bug found, wrong fix", "about": "The bug line found, then a wrong fix for it.",
     "moves": [*_TO_BUG, {"do": "submit", "right": True}],
     "trigger": {"do": "submit", "right": False}, "next": {"do": "submit", "right": True}},
    {"id": "P09", "learner": "Isolated slip (advanced)", "about": "Every earlier question clean, then one wrong "
                                                                  "order on the ordering question.",
     "moves": [*_START, {"do": "reach", "type": "ordering"}],
     "trigger": {"do": "submit", "right": False}, "next": {"do": "submit", "right": True}},
    {"id": "P10", "learner": "Return visit", "about": "The day before: a wrong answer on line 1, then the question "
                                                      "solved; the next day the lesson resumes and the next "
                                                      "question's first answer is wrong.",
     "moves": [*_START, {"do": "submit", "label": "head"}, {"do": "solve"}, {"do": "go_on"},
               {"do": "later", "days": 1}, {"do": "lesson", "operation": "insertAtHead"}],
     "trigger": {"do": "submit", "right": False}, "next": {"do": "submit", "right": True}},
    {"id": "P11", "learner": "Loop difficulty", "about": "Unit 1 mastered in the game; on Insert at Tail the walk's "
                                                         "stop condition answered wrong.",
     "moves": [{"do": "mastered", "ops": ["insertAtHead", "insertIntoEmpty", "removeAtHead"]},
               {"do": "lesson", "operation": "insertAtTail"}, {"do": "start"}, {"do": "submit", "right": True}],
     "trigger": {"do": "submit", "right": False}, "next": {"do": "submit", "right": True}},
    {"id": "P12", "learner": "Help after help", "about": "A hint asked for, then a wrong answer on the same step.",
     "moves": [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}, {"do": "help"}],
     "trigger": {"do": "submit", "label": "NULL"}, "next": {"do": "submit", "right": True}},
]


# ── one group's replay ─────────────────────────────────────────────────────────

class EvalReplay(sandbox._Replay):
    """The teacher demo's throwaway replay, with the group's real policy and, for Group
    B, the evaluation's planner inside a question."""

    def __init__(self, group: str, planner_kind: str, client=None):
        super().__init__("rule" if group == "A" else "stand_in")
        self.group, self.planner_kind, self.client = group, planner_kind, client
        self.calls = 0

    def overrides(self) -> runtime.Overrides:
        return dataclasses.replace(super().overrides(), policy=GROUPS[self.group])

    def propose(self, row: TeachingDecision, inp: dict) -> planner.Result:
        if inp.get("contract") != lesson_teacher.CONTRACT:
            # between questions both groups follow the rule, so they meet the same items
            return planner.Result(error="provider_error", detail="evaluation: between questions the rule decides")
        if self.planner_kind == "stand_in":
            return planner.Result(output=lesson_teacher.stand_in(inp), model="stand-in (no model)")
        self.calls += 1
        question = decisions.take_question(row.id) if row.trigger == "question" else None
        return planner.propose(inp, client=self.client, question=question)


def _facts_after(r: EvalReplay, seq: int) -> list[TeachingEvent]:
    return list(r.db.execute(select(TeachingEvent).where(TeachingEvent.seq > seq).order_by(TeachingEvent.seq)).scalars())


def _last_seq(r: EvalReplay) -> int:
    return r.db.execute(select(func.max(TeachingEvent.seq))).scalar() or 0


def _task(view: dict) -> dict:
    return view.get("task") or {}


def _resolve(r: EvalReplay, move: dict) -> dict:
    """A move by option text, line or block text -> the real action body's answer."""
    task = _task(r.view)
    if "label" in move:
        if task.get("kind") == "fill_blank":
            slot = next((s for s in task.get("slots") or [] if s["slot_id"] == task.get("active_slot")), None)
            opt = next((o for o in (slot or {}).get("options") or [] if o["label"] == move["label"]), None)
            if opt is None:
                raise EvalError(f"no option {move['label']!r} on {task.get('active_slot')}: "
                                f"{[o['label'] for o in (slot or {}).get('options') or []]}")
            return {"do": "submit", "answer": {"kind": "blank", "slot_id": slot["slot_id"], "option_id": opt["id"]}}
        fixes = task.get("fix_options") or []
        opt = next((o for o in fixes if o.get("label") == move["label"]), None)
        if opt is None:
            raise EvalError(f"no fix {move['label']!r}: {[o.get('label') for o in fixes]}")
        return {"do": "submit", "answer": {"kind": "fix", "option_id": opt["id"]}}
    if "line" in move:
        line = move["line"]
        if line == "not_bug":                       # the first line that is not the bug (read as a test may)
            inst = r.db.get(TeachingInstance, task.get("instance_id") or "")
            bug = inst.private_grading["bug_line"]
            line = 0 if bug != 0 else 1
        return {"do": "submit", "answer": {"kind": "line", "line": int(line)}}
    if "blocks" in move:
        by_label = {b["label"]: b["id"] for b in task.get("blocks") or []}
        return {"do": "submit", "answer": {"kind": "order", "blocks": [by_label[x] for x in move["blocks"]]}}
    if move.get("do") == "submit" and "answer" not in move:
        return {"do": "submit", "answer": r.semantic(move)}     # the sandbox's right / real wrong answer
    return move


def _mastered(r: EvalReplay, ops: list[str]) -> None:
    for op in ops:
        r.db.add(Mastery(user_id=sandbox.STUDENT, module_id="singly", operation=op, attempts=3, passes=3,
                         consecutive_passes=3, perfect_pass=True, type_unlocked=3, active_type_level=3,
                         best_perfect_type=3, last_seen=r.t))
    r.db.commit()


def _macro(r: EvalReplay, move: dict) -> dict:
    """solve / go_on / reach: several real moves, one record."""
    subs: list[dict] = []

    def solve():
        for _ in range(12):
            if r.view.get("screen") != "task" or "submit" not in (r.view.get("actions") or []):
                return
            subs.append(_step(r, {"do": "submit", "right": True}))
        raise EvalError("a question did not end after 12 right answers")

    def go_on():
        acts = r.view.get("actions") or []
        if "advance" in acts:
            subs.append(_step(r, {"do": "advance"}))
        if "next" in (r.view.get("actions") or []):
            subs.append(_step(r, {"do": "next"}))

    if move["do"] == "solve":
        solve()
    elif move["do"] == "go_on":
        go_on()
    else:
        for _ in range(8):
            if _task(r.view).get("kind") == move["type"] and r.view.get("screen") == "task":
                break
            solve()
            go_on()
        else:
            raise EvalError(f"no {move['type']} question within 8 questions")
    titles = []
    for s in subs:
        for f in s["facts"]:
            if f.kind == "item_closed":
                titles.append(f.instance_id)
    return {"move": move, "ok": True, "subs": subs, "facts": [f for s in subs for f in s["facts"]],
            "decisions": [d for s in subs for d in s["decisions"]], "closed": titles}


def _step(r: EvalReplay, move: dict) -> dict:
    if move.get("do") in ("solve", "go_on", "reach"):
        return _macro(r, move)
    r.t += sandbox.STEP
    if move.get("do") == "mastered":
        _mastered(r, move["ops"])
        return {"move": move, "ok": True, "facts": [], "decisions": []}
    sent = _resolve(r, move)
    last = _last_seq(r)
    before = set(r.db.execute(select(TeachingDecision.id)).scalars())
    out = r.apply(sent)
    if not out.get("ok"):
        raise EvalError(f"{move} was refused: {out.get('refused')}")
    r.settle()
    made = [d for d in r.db.execute(select(TeachingDecision).order_by(TeachingDecision.created_at)).scalars()
            if d.id not in before]
    return {"move": move, "sent": sent, "ok": True, "reply": out.get("reply"), "facts": _facts_after(r, last),
            "decisions": made}


# ── words ──────────────────────────────────────────────────────────────────────

def _chain(board: dict | None) -> str:
    nodes = {n["id"]: n for n in (board or {}).get("initialNodes") or []}
    if not nodes:
        return "empty list (head = NULL)"
    pointed = {n.get("next") for n in nodes.values()}
    start = next((i for i in nodes if i not in pointed), next(iter(nodes)))
    out, seen, cur = [], set(), start
    while cur is not None and cur in nodes:
        if cur in seen:
            out.append(f"back to {nodes[cur]['value']}")
            break
        seen.add(cur)
        out.append(str(nodes[cur]["value"]))
        cur = nodes[cur].get("next")
    else:
        out.append("NULL")
    return "head → " + " → ".join(out)


def _goal(board: dict | None) -> str:
    b = board or {}
    goal = b.get("goalPattern")
    bits = []
    if b.get("operationValue") is not None:
        bits.append(f"new value {b['operationValue']}")
    if b.get("operationPosition") is not None:
        bits.append(f"index {b['operationPosition']}")
    head = ("head → " + " → ".join(str(x) for x in goal) + " → NULL") if goal else "an empty list"
    return head + (f" ({', '.join(bits)})" if bits else "")


def _code(task: dict) -> str:
    if task.get("kind") == "ordering":
        return "Blocks to order: " + " | ".join(b["label"] for b in task.get("blocks") or [])
    return "\n".join(f"{i + 1}  {line}" for i, line in enumerate(task.get("pseudocode") or []))


def _answer_words(task: dict, answer: dict | None) -> str:
    if not answer:
        return ""
    kind = answer.get("kind")
    if kind == "blank":
        slot = next((s for s in task.get("slots") or [] if s["slot_id"] == answer["slot_id"]), {})
        label = next((o["label"] for o in slot.get("options") or [] if o["id"] == answer["option_id"]), "?")
        return f"line {slot.get('line', 0) + 1}: {label}"
    if kind == "line":
        code = (task.get("pseudocode") or [])
        n = answer["line"]
        return f"clicked line {n + 1} as the bug ({code[n] if n < len(code) else '?'})"
    if kind == "fix":
        label = next((o.get("label") for o in task.get("fix_options") or [] if o["id"] == answer["option_id"]), "?")
        return f"fix: {label}"
    if kind == "order":
        by_id = {b["id"]: b["label"] for b in task.get("blocks") or []}
        return "order: " + " | ".join(by_id.get(b, "?") for b in answer.get("blocks") or [])
    return json.dumps(answer)


def _move_words(move: dict, task: dict, sent: dict | None) -> str:
    do = move.get("do")
    if do == "submit":
        return _answer_words(task, (sent or {}).get("answer")) or "answered"
    if do == "ask":
        return f"typed: \"{move.get('text')}\""
    if do == "help":
        return "pressed \"Show me a hint\""
    if do == "later":
        return f"came back {move.get('days', 1)} day(s) later"
    if do == "lesson":
        return f"opened the {move.get('operation')} unit card"
    if do == "mastered":
        return "earlier in the game: mastered " + ", ".join(move["ops"])
    return f"pressed {do}"


OUTCOME_WORDS = {"correct": "right", "wrong": "wrong", "unsure": "not sure"}


def _graded(facts: list[TeachingEvent]) -> TeachingEvent | None:
    return next((f for f in facts if f.kind in teacher.ANSWERS), None)


def _response(view: dict, reply: dict | None, before: dict | None = None) -> dict:
    """What the screen shows as the tutor's answer to the moment: Mira's turn if it is
    new, a reply to a typed question, the animation, the final hint."""
    turn = view.get("teacher_turn") or {}
    if turn and turn.get("turn_id") == ((before or {}).get("teacher_turn") or {}).get("turn_id"):
        turn = {}                                   # the turn already on screen: not an answer
    key = (turn.get("turn_id") or "").split("-", 1)[-1] or None
    if key is None and reply and reply.get("text"):
        key = f"reply:{reply.get('class')}"
    words = [w for w in (turn.get("title"), turn.get("text"), turn.get("question")) if w]
    extra = []
    if (view.get("effect") or {}).get("kind") == "animation":
        extra.append("[The operation's animation opens over the board.]")
    if view.get("final_hint"):
        extra.append("[The final hint is offered: this step's answer, closed until asked.]")
    if reply and not reply.get("in_turn") and reply.get("text"):
        words.append(reply["text"])
    return {"key": key, "title": turn.get("title"), "text": turn.get("text"), "question": turn.get("question"),
            "shown": "\n".join(words + extra) or "(nothing new on screen)", "screen": view.get("screen"),
            "buttons": [b.get("label") or b.get("action") for b in turn.get("buttons") or []]}


def _decision_words(r: EvalReplay, rows: list[TeachingDecision]) -> dict:
    """Group B's decision about this moment: what the planner proposed, the checks, what
    ran; the grounding it was given (what the answer does, the smaller example, cited
    evidence)."""
    row = next((d for d in rows if d.kind == "in_item"), None)
    if row is None:
        return {"decided": "no model decision here (Group A's move)", "strategy": None}
    p = row.proposal or {}
    inp = decisions.full_input(row) or {}
    trace = row.trace or {}
    cited = [f"{a} = {(trace.get('aliases') or {}).get(a, '?')}" for a in p.get("evidence_ids") or []]
    verdict = row.verdict or {}
    return {
        "decision_id": row.id, "trigger": row.trigger, "executor": row.executor, "status": row.status,
        "source": decisions.source_of(row),
        "proposed": {k: p.get(k) for k in ("action", "strategy", "diagnosis", "reason_code", "expected_observation")},
        "hypotheses": p.get("hypotheses") or [], "delivery": p.get("delivery"),
        "allowed": verdict.get("ok"), "refused_because": None if verdict.get("ok") else verdict.get("reason"),
        "fallback": row.fallback_reason,
        "grounding": {"what_the_answer_does": (inp.get("run") or {}).get("text"),
                      "smaller_example": (inp.get("smaller_example") or {}).get("text")
                      if isinstance(inp.get("smaller_example"), dict) else inp.get("smaller_example"),
                      "cited": cited, "student_context": sorted((inp.get("student") or {}).keys())},
        "model": row.model, "latency_ms": row.latency_ms, "usage": row.usage,
    }


def _strategy(group: str, resp: dict, dec: dict | None) -> str:
    if group == "A" or not dec or not dec.get("proposed"):
        key = resp.get("key") or ""
        if key.startswith("reply:"):
            return f"a reviewed reply to the typed question (classed {key[6:]})"
        return A_STRATEGY.get(key, key)
    p = dec["proposed"]
    if dec.get("allowed"):
        return f"{p.get('action')} / {p.get('strategy')}"
    return f"proposed {p.get('action')} / {p.get('strategy')}; refused ({dec.get('refused_because')}): Group A's move ran"


def _closed_words(r: EvalReplay, st: dict) -> str:
    words = []
    for iid in st.get("closed") or []:
        inst = r.db.get(TeachingInstance, iid)
        if inst is not None:
            pub = inst.public_payload or {}
            words.append(f"{pub.get('title') or inst.item_key} ({QTYPE_WORDS.get(pub.get('kind'), pub.get('kind'))})")
    return ", ".join(words)


def _history(steps: list[dict], tasks: list[dict], r: EvalReplay | None = None) -> list[str]:
    out = []
    for st, task in zip(steps, tasks):
        if st["move"].get("do") in ("solve", "go_on", "reach"):
            closed = _closed_words(r, st) if r is not None else ""
            n = sum(1 for s in st.get("subs") or [] if s["move"].get("do") == "submit")
            if n or closed:
                out.append(f"answered {n} step(s) right on the first try" + (f"; finished {closed}" if closed else ""))
            levels = sum(1 for s in st.get("subs") or [] if s["move"].get("do") == "advance")
            if levels:
                out.append(f"levelled up {levels} time(s) when offered")
            continue
        words = _move_words(st["move"], task, st.get("sent"))
        g = _graded(st["facts"])
        if g is not None:
            words += f" → {OUTCOME_WORDS.get((g.payload or {}).get('outcome'), (g.payload or {}).get('outcome'))}"
        shown = [f.kind for f in st["facts"] if f.kind in ("help_delivered",)]
        if shown:
            words += f" (help given: {len(shown)})"
        out.append(words)
    return out


# ── one moment, both groups ────────────────────────────────────────────────────

def play(sc: dict, group: str, planner_kind: str = "stand_in", client=None) -> dict:
    r = EvalReplay(group, planner_kind, client)
    try:
        with runtime.use(r.overrides()):
            steps, tasks = [], []
            for m in sc["moves"]:
                tasks.append(_task(r.view))
                steps.append(_step(r, m))
            task = _task(r.view)
            board = r.board() if task.get("instance_id") else None
            before_view = r.view
            trig = _step(r, sc["trigger"])
            resp = _response(r.view, trig.get("reply"), before_view)
            dec = _decision_words(r, trig["decisions"]) if group == "B" else None
            g = _graded(trig["facts"])
            nxt = None
            if sc.get("next"):
                ntask = _task(r.view)
                try:
                    n = _step(r, sc["next"])
                    ng = _graded(n["facts"])
                    nxt = {"move": _move_words(sc["next"], ntask, n.get("sent")),
                           "outcome": OUTCOME_WORDS.get((ng.payload or {}).get("outcome")) if ng else None,
                           "screen": r.view.get("screen")}
                except EvalError as e:
                    nxt = {"move": _move_words(sc["next"], ntask, None), "outcome": None, "refused": str(e)}
            return {
                "group": group, "policy": GROUPS[group],
                "item": task.get("item_key"), "type": task.get("kind"), "operation": task.get("operation"),
                "title": task.get("title"), "board_bound": board, "board": task.get("board"),
                "code": _code(task), "list": _chain(task.get("board")), "goal": _goal(task.get("board")),
                "step": task.get("active_slot") or task.get("phase"),
                "trigger": _move_words(sc["trigger"], task, trig.get("sent")),
                "trigger_outcome": OUTCOME_WORDS.get((g.payload or {}).get("outcome")) if g else None,
                "history": _history(steps, tasks, r),
                "response": resp, "decision": dec, "strategy": _strategy(group, resp, dec),
                "validation": ("reviewed lines and computed facts (no model)" if group == "A" else
                               "allowed by every check" if (dec or {}).get("allowed") else
                               f"refused: {(dec or {}).get('refused_because')}; Group A's move ran"
                               if dec and dec.get("proposed") else "no model decision"),
                "next": nxt, "calls": r.calls, "screen_before": before_view.get("screen"),
            }
    finally:
        r.close()


def pair(sc: dict, planner_kind: str = "stand_in", client=None) -> dict:
    a, b = play(sc, "A", planner_kind, client), play(sc, "B", planner_kind, client)
    same = (a["board_bound"] == b["board_bound"] and a["trigger"] == b["trigger"])
    return {"id": sc["id"], "learner": sc["learner"], "about": sc["about"], "synthetic": True,
            "operation": a["operation"], "type": a["type"], "title": a["title"], "code": a["code"],
            "list": a["list"], "goal": a["goal"], "step": a["step"], "wrong_answer": a["trigger"],
            "history": a["history"], "same_moment": same, "A": a, "B": b}


def count_calls(scenarios: list[dict]) -> int:
    """How many model calls --planner model would make: one per Group B decision inside a
    question, counted on a stand-in dry run (no model)."""
    n = 0
    for sc in scenarios:
        r = EvalReplay("B", "stand_in")
        try:
            with runtime.use(r.overrides()):
                for m in [*sc["moves"], sc["trigger"], *([sc["next"]] if sc.get("next") else [])]:
                    try:
                        st = _step(r, m)
                    except EvalError:
                        break
                    n += sum(1 for d in st["decisions"] if d.kind == "in_item")
        finally:
            r.close()
    return n


# ── the files ──────────────────────────────────────────────────────────────────

def blind(pairs: list[dict], seed: int) -> tuple[list[dict], list[dict]]:
    """The reviewers' order and, per pair, which group is Response 1 (a coin per pair)."""
    rng = random.Random(seed)
    order = list(pairs)
    rng.shuffle(order)
    rows, key = [], []
    for n, p in enumerate(order, 1):
        first = "A" if rng.random() < 0.5 else "B"
        second = "B" if first == "A" else "A"
        code = f"R{n:02d}"
        rows.append({"code": code, "pair": p, "responses": [p[first]["response"]["shown"], p[second]["response"]["shown"]]})
        key.append({"code": code, "scenario": p["id"], "response_1": first, "response_2": second,
                    "groups": GROUPS, "same_moment": p["same_moment"]})
    return rows, key


def _wb_style():
    from openpyxl.styles import Alignment, Font, PatternFill
    return {"font": Font(name="Arial", size=10), "bold": Font(name="Arial", size=10, bold=True),
            "title": Font(name="Arial", size=13, bold=True), "wrap": Alignment(wrap_text=True, vertical="top"),
            "head": PatternFill("solid", fgColor="DDE4EE"), "input": PatternFill("solid", fgColor="FFF2B3"),
            "warn": Font(name="Arial", size=10, bold=True, color="9C0006")}


def _table(ws, header: list[str], rows: list[list], widths: list[int], st: dict, start: int = 1) -> None:
    for j, h in enumerate(header, 1):
        c = ws.cell(row=start, column=j, value=h)
        c.font, c.fill, c.alignment = st["bold"], st["head"], st["wrap"]
    for i, row in enumerate(rows, start + 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value=v)
            c.font, c.alignment = st["font"], st["wrap"]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=start, column=j).column_letter].width = w
    ws.freeze_panes = ws.cell(row=start + 1, column=1)


def write_pairs_xlsx(path: Path, pairs: list[dict], meta: dict) -> None:
    from openpyxl import Workbook
    st = _wb_style()
    wb = Workbook()
    ws = wb.active
    ws.title = "About"
    lines = [("Paired teaching evaluation (authors' view: the groups are named)", st["title"]),
             ("SYNTHETIC: scripted students in a throwaway database. The next action is scripted too; it says "
              "nothing about learning.", st["warn"]),
             (f"Group B's words: {meta['planner_words']}", st["warn"]),
             (f"Generated {meta['generated']} by teaching_eval.py {VERSION}; policy {meta['policy_version']}, "
              f"prompt {meta['prompt_version']}, decisions {meta['decisions_version']}.", st["font"]),
             ("Group A = rule (the game's in-question rules, no model). Group B = agent_memory (the planner words "
              "Mira's help; its checks decide whether it may show). Between questions both groups follow the rule "
              "here, so both meet the same board.", st["font"]),
             ("Reviewers get review.xlsx (blinded) and never this file or key.json.", st["font"])]
    for i, (text, font) in enumerate(lines, 1):
        c = ws.cell(row=i, column=1, value=text)
        c.font, c.alignment = font, st["wrap"]
    ws.column_dimensions["A"].width = 120
    ws2 = wb.create_sheet("Pairs")
    header = ["Scenario", "Learner", "Same moment", "Operation", "Type", "Code / blocks", "List before", "Goal",
              "Step", "Wrong answer (trigger)", "Before (prior evidence and help)",
              "Group A response", "Group A strategy", "Group A next action (scripted)",
              "Group B response", "Group B strategy", "Group B grounding", "Group B checks", "Group B next action (scripted)"]
    rows = []
    for p in pairs:
        a, b = p["A"], p["B"]
        d = b.get("decision") or {}
        g = d.get("grounding") or {}
        grounding = "\n".join(x for x in (
            f"What the answer does: {g['what_the_answer_does']}" if g.get("what_the_answer_does") else "",
            f"Smaller example: {g['smaller_example']}" if g.get("smaller_example") else "",
            ("Cited: " + "; ".join(g["cited"])) if g.get("cited") else "",
            ("Diagnosis: " + str((d.get("proposed") or {}).get("diagnosis"))) if d.get("proposed") else "",
            ("Hypotheses: " + "; ".join(str(h) for h in d.get("hypotheses") or [])) if d.get("hypotheses") else "",
        ) if x)
        rows.append([p["id"], f"{p['learner']}: {p['about']}", "yes" if p["same_moment"] else "NO",
                     p["operation"], QTYPE_WORDS.get(p["type"], p["type"]), p["code"], p["list"], p["goal"], p["step"],
                     p["wrong_answer"], "\n".join(p["history"]),
                     a["response"]["shown"], a["strategy"], _next_words(a["next"]),
                     b["response"]["shown"], b["strategy"], grounding, b["validation"], _next_words(b["next"])])
    _table(ws2, header, rows, [9, 28, 8, 13, 13, 30, 22, 26, 8, 22, 34, 40, 26, 18, 40, 26, 40, 24, 18], st)
    wb.save(path)


def _next_words(nxt: dict | None) -> str:
    if not nxt:
        return ""
    if nxt.get("refused"):
        return f"{nxt['move']} (could not be sent: {nxt['refused']})"
    return f"{nxt['move']} → {nxt.get('outcome') or nxt.get('screen')}"


def write_review_xlsx(path: Path, rows: list[dict], meta: dict) -> None:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.worksheet.datavalidation import DataValidation
    st = _wb_style()
    wb = Workbook()
    ws = wb.active
    ws.title = "How to rate"
    intro = [
        ("Rating Mira's help (two reviewers, independently)", st["title"]),
        ("SYNTHETIC: every student here is scripted. Rate the responses, not the students.", st["warn"]),
        ("Each row is one moment in a lesson: the exercise, the list on the board, what the student did before and "
         "the answer that just happened. Two responses follow (Response 1 and Response 2), each on its own row. "
         "They come from two versions of the tutor; which is which changes from moment to moment and is not shown. "
         "Please do not try to guess it.", st["font"]),
        ("Rate each response on each criterion: 1 (poor) to 5 (very good), or 'abstain' if you cannot judge it "
         "(for example, no question was asked). Yellow cells are yours to fill; pick from the list. Add a comment "
         "whenever a rating needs a reason, especially for a 1 or 2 and for anything factually wrong.", st["font"]),
        ("Work in your own sheet (Reviewer 1 or Reviewer 2) without looking at the other one. The Disagreements "
         "sheet compares the two afterwards: it marks ratings two or more points apart and criteria where only one "
         "reviewer abstained. Talk those through and write what you decided in its Resolution column; a judgment "
         "you cannot settle stays marked unresolved.", st["font"]),
        ("", st["font"]), ("The criteria (5 means):", st["bold"]),
    ]
    for i, (text, font) in enumerate(intro, 1):
        c = ws.cell(row=i, column=1, value=text)
        c.font, c.alignment = font, st["wrap"]
    for k, (_, name, five) in enumerate(CRITERIA, len(intro) + 1):
        ws.cell(row=k, column=1, value=f"{name}: {five}").font = st["font"]
        ws.cell(row=k, column=1).alignment = st["wrap"]
    ws.column_dimensions["A"].width = 130
    ws.cell(row=len(intro) + len(CRITERIA) + 2, column=1,
            value=f"Generated {meta['generated']} ({VERSION}). Example row: R00 below each reviewer header is not "
                  f"there: start at R01.").font = st["font"]

    ctx = ["Moment", "Response", "Exercise", "Code / blocks", "List before", "Goal", "What happened before",
           "The student's answer just now", "What the tutor showed"]
    crit_cols = [name for _, name, _ in CRITERIA]
    header = ctx + crit_cols + ["Comment"]
    first_crit = len(ctx) + 1
    for reviewer in ("Reviewer 1", "Reviewer 2"):
        ws = wb.create_sheet(reviewer)
        table = []
        for row in rows:
            p = row["pair"]
            for k, text in enumerate(row["responses"], 1):
                table.append([row["code"], f"Response {k}", f"{p['title']} ({QTYPE_WORDS.get(p['type'], p['type'])})",
                              p["code"], p["list"], p["goal"], "\n".join(p["history"]) or "(nothing yet)",
                              p["wrong_answer"], text] + [None] * len(crit_cols) + [None])
        _table(ws, header, table, [8, 10, 22, 30, 22, 26, 34, 24, 46] + [11] * len(crit_cols) + [34], st)
        dv = DataValidation(type="list", formula1='"' + ",".join(RATINGS) + '"', allow_blank=True,
                            showErrorMessage=True, errorTitle="Rating", error="Pick 1-5 or abstain.")
        ws.add_data_validation(dv)
        last = len(table) + 1
        for j in range(first_crit, first_crit + len(crit_cols) + 1):
            for i in range(2, last + 1):
                ws.cell(row=i, column=j).fill = st["input"]
        for j in range(first_crit, first_crit + len(crit_cols)):
            col = ws.cell(row=1, column=j).column_letter
            dv.add(f"{col}2:{col}{last}")
            ws.cell(row=1, column=j).comment = Comment(f"5 = {CRITERIA[j - first_crit][2]}", "teaching_eval")

    ws = wb.create_sheet("Disagreements")
    n_rows = sum(len(r["responses"]) for r in rows)
    head = ["Moment", "Response"] + crit_cols + ["Open issues", "Resolution (after talking it through)"]
    for j, h in enumerate(head, 1):
        c = ws.cell(row=1, column=j, value=h)
        c.font, c.fill, c.alignment = st["bold"], st["head"], st["wrap"]
    for i in range(2, n_rows + 2):
        ws.cell(row=i, column=1, value=f"='Reviewer 1'!A{i}").font = st["font"]
        ws.cell(row=i, column=2, value=f"='Reviewer 1'!B{i}").font = st["font"]
        for k in range(len(crit_cols)):
            col = ws.cell(row=1, column=first_crit + k).column_letter
            r1, r2 = f"'Reviewer 1'!{col}{i}", f"'Reviewer 2'!{col}{i}"
            formula = (f'=IF(OR({r1}="",{r2}=""),"",IF(AND({r1}="abstain",{r2}="abstain"),"",'
                       f'IF(OR({r1}="abstain",{r2}="abstain"),"one abstained",'
                       f'IF(ABS(VALUE({r1})-VALUE({r2}))>=2,"apart by "&ABS(VALUE({r1})-VALUE({r2})),""))))')
            c = ws.cell(row=i, column=3 + k, value=formula)
            c.font, c.alignment = st["font"], st["wrap"]
        lo = ws.cell(row=i, column=3).column_letter
        hi = ws.cell(row=i, column=2 + len(crit_cols)).column_letter
        ws.cell(row=i, column=3 + len(crit_cols), value=f'=COUNTIF({lo}{i}:{hi}{i},"?*")').font = st["font"]
        res = ws.cell(row=i, column=4 + len(crit_cols))
        res.fill, res.font, res.alignment = st["input"], st["font"], st["wrap"]
    issues = ws.cell(row=1, column=3 + len(crit_cols)).column_letter
    reso = ws.cell(row=1, column=4 + len(crit_cols)).column_letter
    total = n_rows + 3
    ws.cell(row=total, column=1, value="Rows with an open issue").font = st["bold"]
    ws.cell(row=total, column=3, value=f'=COUNTIF({issues}2:{issues}{n_rows + 1},">0")').font = st["font"]
    ws.cell(row=total + 1, column=1, value="... of them still unresolved").font = st["bold"]
    ws.cell(row=total + 1, column=3,
            value=f'=COUNTIFS({issues}2:{issues}{n_rows + 1},">0",{reso}2:{reso}{n_rows + 1},"")').font = st["font"]
    for j, w in enumerate([8, 10] + [11] * len(crit_cols) + [10, 40], 1):
        ws.column_dimensions[ws.cell(row=1, column=j).column_letter].width = w
    ws.freeze_panes = "C2"
    wb.calculation.fullCalcOnLoad = True          # openpyxl stores no results: Excel computes them on open
    wb.save(path)


def write_key_xlsx(path: Path, key: list[dict]) -> None:
    from openpyxl import Workbook
    st = _wb_style()
    wb = Workbook()
    ws = wb.active
    ws.title = "Key"
    ws.cell(row=1, column=1, value="Keep this file away from the reviewers until they are done.").font = st["warn"]
    _table(ws, ["Moment", "Scenario", "Response 1", "Response 2", "Same moment"],
           [[k["code"], k["scenario"], f"Group {k['response_1']} ({GROUPS[k['response_1']]})",
             f"Group {k['response_2']} ({GROUPS[k['response_2']]})", "yes" if k["same_moment"] else "NO"] for k in key],
           [9, 10, 24, 24, 12], st, start=3)
    wb.save(path)


def _meta(planner_kind: str) -> dict:
    from app.services.teaching import policies
    return {"version": VERSION, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "synthetic": True,
            "planner": planner_kind,
            "planner_words": ("the sandbox's stand-in (no model): the pipeline and the sheets are real, Group B's "
                              "words are NOT a model's; the real model's batch is still pending approval")
            if planner_kind == "stand_in" else f"the real model ({anthropic_client.MODEL}, lesson profile)",
            "policy_version": policies.POLICY_VERSION, "prompt_version": planner.PROMPT_VERSION,
            "decisions_version": decisions.VERSION, "groups": GROUPS,
            "note": "Do not infer real learning from scripted actions."}


def run(out: Path, planner_kind: str = "stand_in", seed: int = 7, scenarios: list[dict] | None = None,
        client=None) -> dict:
    scenarios = scenarios or SCENARIOS
    pairs = [pair(sc, planner_kind, client) for sc in scenarios]
    rows, key = blind(pairs, seed)
    meta = _meta(planner_kind)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pairs.json").write_text(json.dumps({"meta": meta, "pairs": pairs}, indent=1, ensure_ascii=False,
                                               default=str), encoding="utf-8")
    (out / "key.json").write_text(json.dumps({"meta": meta, "seed": seed, "key": key}, indent=1), encoding="utf-8")
    write_pairs_xlsx(out / "pairs.xlsx", pairs, meta)
    write_review_xlsx(out / "review.xlsx", rows, meta)
    write_key_xlsx(out / "key.xlsx", key)
    return {"pairs": pairs, "key": key, "meta": meta, "calls": sum(p["B"]["calls"] for p in pairs)}


def _show(scenarios: list[dict]) -> None:
    for sc in scenarios:
        try:
            p = pair(sc)
        except EvalError as e:
            print(f"{sc['id']}: {e}")
            continue
        print(f"=== {p['id']} {p['learner']} ({p['operation']} {p['type']}, step {p['step']}), same moment: "
              f"{p['same_moment']}")
        print("  before: " + " / ".join(p["history"]))
        print(f"  trigger: {p['wrong_answer']}")
        for g in ("A", "B"):
            x = p[g]
            print(f"  {g}: [{x['strategy']}] {x['response']['shown']!r}")
            print(f"     checks: {x['validation']}; next: {_next_words(x['next'])}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--planner", default="stand_in", choices=("stand_in", "model"))
    ap.add_argument("--approve-calls", type=int, default=None)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--only", default=None, help="scenario ids, comma-separated")
    ap.add_argument("--show", action="store_true", help="print each pair; write nothing")
    args = ap.parse_args()
    scenarios = [s for s in SCENARIOS if not args.only or s["id"] in args.only.split(",")]
    if args.show:
        _show(scenarios)
        return 0
    if args.out is None:
        ap.error("--out is needed (or --show)")
    client = None
    if args.planner == "model":
        n = count_calls(scenarios)
        print(f"--planner model makes {n} model call(s) ({anthropic_client.MODEL}, lesson profile).")
        if args.approve_calls != n:
            print(f"Refused: pass --approve-calls {n} once the calls and their cost are approved.")
            return 2
        client = anthropic_client.get_client("lesson")
    res = run(args.out, args.planner, args.seed, scenarios, client)
    same = sum(p["same_moment"] for p in res["pairs"])
    print(f"{len(res['pairs'])} pairs ({same} on the same moment), {res['calls']} model call(s); wrote pairs.json, "
          f"pairs.xlsx, review.xlsx, key.json, key.xlsx to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

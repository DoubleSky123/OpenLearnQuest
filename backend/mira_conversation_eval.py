"""Whole conversations between scripted students and Mira, in a workbook that a person reads and judges.

It goes on from the December evaluations (opener_matrix.py): the student's words and Mira's whole
reply side by side, the exercise beside them, where every reply comes from, and room for a judgement.
New is that a conversation is played from beginning to end through the real controller
(orchestrator.act and ask, Group B), in a throwaway database in memory.

  python mira_conversation_eval.py --out DIR                     the server's own words (no model, free)
  python mira_conversation_eval.py --source recorded --out DIR   the first pilot's raw model replies,
                                                                 given to today's checks again (free)
  python mira_conversation_eval.py --source template --out DIR   the empty sheet for the paid run (free)
  python mira_conversation_eval.py --source model --out DIR      says how many paid calls it needs, and stops
  ... --approve-calls N                                          makes them, never more than N

  ... --plain                                                   without the provider's enforced form of the reply

  --set talks (default) | matrix (December's table: 12 operations x 3 formats) | pilot | all
  --only S2,N3                                                   some conversations of the set

Every reply says where it is from: the model, the pilot's recording, or the server's own words and
why. Judgements are never filled in here, and replies that no model wrote never go into the
template. The first call of a paid run is a test: when the provider refuses the request itself (a
4xx), the run stops there (the enforced form was never sent to the real provider before; --plain
goes without it). It also stops when the provider keeps failing. Replies are saved after every
conversation, so nothing paid for is lost."""
from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import logging
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import mira_conversations as talks
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from app.services import anthropic_client, curriculum
from app.services.teaching import baseline, decisions, guards, lesson_teacher, planner, policies, runtime, sandbox, tasks, tutoring
from app.services.teaching import orchestrator as orch
from sqlalchemy import select
from teaching_eval import EvalReplay

VERSION = "mc1"
PILOT = Path(__file__).resolve().parent / "tests" / "fixtures" / "teaching" / "mira_pilot_replies.json"
SOURCES = ("rules", "recorded", "model", "template")
TYPE_LABEL = {"fill_blank": "Fill in the blank", "find_bug": "Find the bug", "ordering": "Ordering"}
FROM = {"model": "The model", "recorded": "The pilot’s recorded model reply", "rules": "The server’s own words", "screen": "The page (no reply)",
        "none": "Not run yet"}
HELP_WORDS = {"explanation": "explanation", "example": "smaller example", "video": "video", "solution": "the whole solution", "hint": "hint",
              "animation": "animation", "final_hint": "the answer for this step", "trace": "trace"}
QUESTIONS = ("Did Mira understand what the student said?", "Is the concept explained correctly?", "Does it add something new?",
             "Does it give a next step that helps?", "Did the way of explaining change after it had not helped?", "No unnecessary questions?",
             "No direct answer without permission?", "Would a real student feel supported?")


class Stop(RuntimeError):
    """The first paid call was refused, or the provider keeps failing: nothing more is sent."""


# ── the exercises ──────────────────────────────────────────────────────────────

def _numbers(text: str) -> str:
    return re.sub(r"\d+", "#", text)


def build(spec: dict) -> tuple[dict, dict]:
    """(private, public) of an exercise: the bank's own, or the bank's with the pilot's code, options
    and numbers put back."""
    if "code" not in spec:
        b = tasks.at(spec["key"], intra=2, seed=spec["seed"], form=spec["seed"])
        return dict(b.private, target_keys=b.target_keys, targets=b.targets), dict(b.public)
    want = [_numbers(x) for x in spec["code"]]
    options = {ln: sorted(map(_numbers, o)) for ln, o in spec["options"].items()}
    for intra, seed in itertools.product((1, 2, 0), range(600)):
        b = tasks.at(spec["key"], intra=intra, seed=seed, form=seed)
        slots = b.private["slots"]
        if [_numbers(x) for x in b.private["question"]["pseudocode"]] == want and \
                {s["line"]: sorted(map(_numbers, s["labels"].values())) for s in slots.values()} == options:
            break
    else:
        raise ValueError(f"no {spec['key']} with this code and these options")
    old = b.private["question"]["operationValue"]

    def back(x):
        if isinstance(x, str):
            return re.sub(rf"\b{old}\b", str(spec["value"]), x)
        return {k: back(v) for k, v in x.items()} if isinstance(x, dict) else [back(v) for v in x] if isinstance(x, list) else x
    private, public = back(dict(b.private)), back(dict(b.public))
    nodes = [{"id": i + 1, "value": v, "next": i + 2 if i + 1 < len(spec["list"]) else None} for i, v in enumerate(spec["list"])]
    goal = [spec["value"], *spec["list"]] if "Head" in spec["key"] else [*spec["list"], spec["value"]]
    for holder in (private["question"], public["board"]):
        holder.update(initialNodes=nodes, operationValue=spec["value"], goalPattern=goal)
    return dict(private, target_keys=b.target_keys, targets=b.targets), public


# ── one conversation ───────────────────────────────────────────────────────────

class _Recorded:
    """A client that says what the pilot's model said, but for the ids of the facts it cited: they
    name facts of the pilot's own run, so they are left out (a reply may cite none)."""

    def __init__(self, raw: str):
        self.raw, self.messages = re.sub(r'"evidence_ids":\s*\[[^\]]*\]', '"evidence_ids":[]', raw), self

    def create(self, **_):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.raw)], stop_reason="end_turn", usage=None)


class Player(EvalReplay):
    """One student in Group B, in a database of their own. Between exercises the rule decides, so that
    every conversation meets the exercises it was written for."""

    def __init__(self, source: str, client=None, recorded: dict | None = None, meter: list | None = None):
        super().__init__("B", "stand_in")
        self.source, self.client, self.recorded, self.meter = source, client, recorded or {}, meter if meter is not None else []
        self.now: dict = {}                    # the step being played

    def overrides(self) -> runtime.Overrides:
        return dataclasses.replace(super().overrides(), policy="agent_memory", map="open", model="off" if self.source == "rules" else "on")

    def propose(self, row: TeachingDecision, inp: dict) -> planner.Result:
        if inp.get("contract") != lesson_teacher.CONTRACT:
            return planner.Result(error="provider_error", detail="evaluation: between questions the rule decides")
        question = decisions.take_question(row.id) if row.trigger == "question" else None
        if self.source == "count":
            self.meter.append({"chars": len(planner.system_for(inp)) + len(planner.user_message(inp, question))})
            return planner.Result(error="provider_error", detail="evaluation: only counted")
        if self.source == "recorded":
            was = self.recorded.get(self.now.get("pilot") or "")
            if was is None:
                return planner.Result(error="provider_error", detail="evaluation: the pilot has no reply here")
            if not was["raw"]:
                return planner.Result(error="timeout", detail="as in the pilot")
            return planner.propose(inp, client=_Recorded(was["raw"]), question=question)
        got = planner.propose(inp, client=self.client, question=question)
        if not got.called:                       # the planner gave up on the provider after several failures
            raise Stop(f"the provider kept failing ({got.detail or got.error})")
        self.meter.append({"error": got.error, "detail": got.detail, "ms": got.latency_ms, "usage": got.usage})
        if len(self.meter) == 1 and re.match(r"status_4\d\d", got.detail or ""):
            raise Stop(f"the first call was refused by the provider ({got.detail})")
        return got

    # ── moves ──
    def put(self, spec: dict) -> None:
        """This exercise on screen, in place of the lesson's own."""
        private, public = build(spec)
        inst = self.db.get(TeachingInstance, self.view["task"]["instance_id"])
        private = dict(private, course=inst.private_grading.get("course"), intra=2, emotion=inst.private_grading.get("emotion"))
        inst.item_key, inst.exposure_key = spec["key"], f"{spec['key']}#{spec.get('seed', 'pilot')}"
        inst.private_grading, inst.public_payload, inst.board_json = private, public, public.get("board")
        run = self.db.get(TeachingRun, self.view["run_id"])
        run.state = dict(run.state, game=baseline.fresh(private.get("emotion")))
        self.db.commit()
        self.view = orch.view(self.db, run)
        self.view["teacher_turn"] = dict(self.view.get("teacher_turn") or {}, **dict(zip(("title", "text"), baseline.intro_line(
            private["question"], private["qtype"], first=False))))                    # her first line is about this exercise too

    def _do(self, move: dict) -> None:
        self.t += sandbox.STEP
        out = self.apply(move)
        if not out.get("ok"):
            raise ValueError(f"{move} was refused: {out.get('refused')}")
        self.settle()

    def _answer(self, right: bool, label=None, again: bool = False) -> dict:
        """An answer body for the step on screen: right, a named option, the last one again, or
        the next wrong one there is."""
        inst = self.db.get(TeachingInstance, self.view["task"]["instance_id"])
        p, prog = inst.private_grading, (self.db.get(TeachingRun, self.view["run_id"]).state or {}).get("progress") or {}
        if right:
            return sandbox.answer_for(inst, prog, right=True)
        from app.services.teaching import grading
        t = grading.open_target(p, prog)
        tried = [x for x in prog.get("picks") or [] if x.get("target") == t and x.get("outcome") == "wrong"]
        if p["qtype"] == "fill_blank" or t == "fix":
            labels = p["slots"][t]["labels"] if t != "fix" else p["labels"]
            good = p["slots"][t]["answer"] if t != "fix" else p["fix"]
            bad = [o for o in labels if o != good]
            pick = (next(o for o in bad if labels[o] == label) if isinstance(label, str) else
                    next(o for o in bad if labels[o] == tried[-1]["choice"]) if again else bad[len(tried) % len(bad)])
            return {"kind": "fix", "option_id": pick} if t == "fix" else {"kind": "blank", "slot_id": t, "option_id": pick}
        if t == "line":
            lines = [i for i in range(len(p["question"]["pseudocode"])) if i != p["bug_line"]]
            return {"kind": "line", "line": tried[-1]["line"] if again else lines[len(tried) % len(lines)]}
        by_index = {v["index"]: b for b, v in p["blocks"].items() if v["role"] == "step"}
        order = [by_index[i] for i in p["valid_orders"][0]]
        good = {tuple(by_index[i] for i in o) for o in p["valid_orders"]}
        n = max(0, len(tried) - 1) if again else len(tried)
        swaps = [[*order[:i], order[i + 1], order[i], *order[i + 2:]] for i in range(len(order) - 1)]
        swaps = [s for s in swaps if tuple(s) not in good] or [list(reversed(order))]
        return {"kind": "order", "blocks": swaps[n % len(swaps)]}

    def play(self, step: dict) -> str:
        """Does it, and says what the student did."""
        if "ask" in step:
            self._do({"do": "ask", "text": step["ask"]})
            return step["ask"]
        if step.get("help"):
            self._do({"do": "help"})
            return "[presses the hint button]"
        if step.get("solution"):
            self._do({"do": "solution"})
            return "[opens the whole solution]"
        if step.get("leave"):
            self._do({"do": "pause"})
            self._do({"do": "open"})
            if "resume" in (self.view.get("actions") or []):
                self._do({"do": "resume"})
            return "[leaves the lesson and comes back]"
        if step.get("solve") or step.get("then"):
            for _ in range(12):
                if self.view.get("screen") != "task":
                    break
                self._do({"do": "submit", "answer": self._answer(True)})
            if step.get("then"):
                self._do({"do": "advance"} if "advance" in self.view["actions"] else {"do": "next"})
                if "next" in (self.view.get("actions") or []):
                    self._do({"do": "next"})
                self.put(step["then"])
                return "[finishes this exercise, goes on, and gets the next one]"
            return "[gives the right answers for what is left]"
        body = self._answer(bool(step.get("right")), step.get("wrong"), bool(step.get("again")))
        words = _picked(self.view["task"], body)
        self._do({"do": "submit", "answer": body})
        return f"[{'right' if step.get('right') else 'wrong'} answer: {words}]"


def _picked(task: dict, body: dict) -> str:
    if body["kind"] == "blank":
        slot = next(s for s in task["slots"] if s["slot_id"] == body["slot_id"])
        return f"`{next(o['label'] for o in slot['options'] if o['id'] == body['option_id'])}` in line {slot['line'] + 1}"
    if body["kind"] == "line":
        return f"clicks line {body['line'] + 1} as the bug"
    if body["kind"] == "fix":
        return f"`{next((o['label'] for o in task.get('fix_options') or [] if o['id'] == body['option_id']), body['option_id'])}` as the repair"
    label = {b["id"]: b["label"] for b in task["blocks"]}
    return "the order " + " / ".join(label[x] for x in body["blocks"])


def _list(board: dict | None) -> str:
    values = [n["value"] for n in (board or {}).get("initialNodes") or []]
    return f"head → {' → '.join(map(str, values))} → NULL" if values else "an empty list"


def exercise_words(spec: dict) -> dict:
    """What the student saw, and what was right, for the reader."""
    private, public = build(spec)
    q, op = private["question"], private["operation"]
    code = [f"{i}. {x}" for i, x in enumerate(public.get("pseudocode") or [], 1)] or [f"- {b['label']}" for b in public.get("blocks") or []]
    for s in (public.get("slots") or [] if private["qtype"] == "fill_blank" else []):
        code.append(f"Line {s['line'] + 1} can be: " + " | ".join(o["label"] for o in s["options"]))
    if private["qtype"] == "fill_blank":
        right = "\n".join(f"Line {s['line'] + 1}: {s['answer_text']}" for s in private["slots"].values())
    elif private["qtype"] == "find_bug":
        right = f"The bug is line {private['bug_line'] + 1}: {private['buggy_text']}\nRepaired: {private['fix_text']}"
    else:
        right = "\n".join(q["pseudocode"][i] for i in private["valid_orders"][0]) + ("\n(another order works too)" if len(private["valid_orders"]) > 1 else "")
    unit = next((f"{n} {u.title}" for n, u in enumerate(curriculum.UNITS, 1) if op in u.ops), "")
    return {"unit": unit, "operation": op, "type": TYPE_LABEL[private["qtype"]], "title": public.get("title") or op,
            "task": _task_words(public),
            "list": _list(public.get("board")), "code": "\n".join(code), "answer": right}


def _task_words(public: dict) -> str:
    b, title = public.get("board") or {}, public.get("title") or ""
    v, i = b.get("operationValue"), b.get("operationPosition")
    return title + (f": the value {v}" if v is not None else "") + (f", position {i}" if i is not None else "")


def _solution_words(s: dict) -> str:
    rows = [f"{x['n']}. {x['code']}\n   {x['why']} {x['does']}" for x in s["steps"]]
    parts = [f"{s['title']} ({s['start']})", *rows, f"In the end: {s['end']}"]
    if s.get("yours"):
        parts.append(f"Your answer: {s['yours']['text']}")
    if s.get("bug"):
        parts.append(f"The bug was line {s['bug']['line']}: {s['bug']['was']}" + (f"\n{s['bug']['why']}" if s["bug"].get("why") else ""))
    if s.get("idea"):
        parts.append(f"The idea behind it, {s['idea']['name']}: {s['idea']['text']}")
    return "\n".join(parts)


def _turn(p: Player, step: dict, did: str, spec: dict, before: int, known: set) -> dict:
    v = p.view
    t = v.get("teacher_turn") or {}
    facts = list(p.db.execute(select(TeachingEvent).where(TeachingEvent.seq > before).order_by(TeachingEvent.seq)).scalars())
    rows = [d for d in p.db.execute(select(TeachingDecision).order_by(TeachingDecision.created_at)).scalars() if d.id not in known and d.kind == "in_item"]
    d = rows[-1] if rows else None
    source, why = "screen", None
    if d is not None and d.executor == "agent":
        source = "recorded" if p.source == "recorded" else "model"
    elif t.get("text"):
        source = "rules"
        if d is not None and p.source != "rules":
            verdict = d.verdict or {}
            why = {"timeout": "no answer in time", "provider_error": "no recorded reply for this moment" if p.source == "recorded" else "the call failed",
                   "invalid_schema": "the reply could not be read", "model_off": None}.get(d.fallback_reason or "", d.fallback_reason) or None
            if verdict.get("reason") and d.fallback_reason not in ("timeout", "provider_error"):
                why = f"the model’s reply was held back: {verdict['reason']}" + (f" ({verdict.get('detail')})" if verdict.get("detail") else "")
    helped = [HELP_WORDS.get(e.payload.get("help_kind"), e.payload.get("help_kind")) for e in facts if e.kind == "help_delivered"]
    sol = v.get("solution") or {}
    text = "\n".join(x for x in (t.get("text"), t.get("question")) if x)
    if step.get("solution") and sol.get("opened"):
        text = f"{text}\n\n[the card]\n{_solution_words(sol)}"
    video = t.get("video")
    slot = (v.get("task") or {}).get("active_slot")
    return {"moment": step.get("at"), "did": did, "typed": "ask" in step, "title": t.get("title"), "reply": text or None,
            "video": {k: video[k] for k in ("title", "url", "focus")} if video else None, "can_open_solution": bool(sol.get("available") and not sol.get("opened")),
            "source": source, "why": why, "tidied": ((d.verdict or {}).get("adjusted") if d is not None else None), "assistance": helped,
            "pilot": step.get("pilot"), "exercise": spec, "on": slot, "decision": d.id if d is not None else None,
            "proposed": d.proposal if d is not None and p.source in ("model", "recorded") and hasattr(d, "proposal") else None,
            "ends_with_question": bool(t.get("question")) or (t.get("text") or "").rstrip().endswith("?")}


def converse(talk: dict, source: str, client=None, recorded: dict | None = None, meter: list | None = None) -> dict:
    """The whole conversation: one dict a turn."""
    tutoring.forget()
    p, turns, spec = Player(source, client, recorded, meter), [], talk["exercise"]
    try:
        with runtime.use(p.overrides()):
            p._do({"do": "lesson", "operation": spec["key"].split(":")[1]})
            p._do({"do": "start"})
            p.put(spec)
            for step in talk["steps"]:
                p.now = step
                before = p.db.execute(select(TeachingEvent.seq).order_by(TeachingEvent.seq.desc())).scalars().first() or 0
                known = set(p.db.execute(select(TeachingDecision.id)).scalars())
                did = p.play(step)
                spec = step.get("then") or spec
                turns.append(_turn(p, step, did, spec, before, known))
    finally:
        p.close()
        tutoring.forget()
    return {**{k: talk[k] for k in ("id", "origin", "title")}, "exercise": talk["exercise"], "turns": turns}


def unrun(talk: dict) -> dict:
    """The same conversation with every reply left empty (the template). Played with the server's own
    words to know what the student does, and those words are thrown away."""
    c = converse(talk, "rules")
    for t in c["turns"]:
        t.update(title=None, reply=None, video=None, can_open_solution=None, source="none", why=None, tidied=None, assistance=None, ends_with_question=None)
    return c


# ── how many calls ─────────────────────────────────────────────────────────────

def count(chosen: list[dict]) -> dict:
    """The calls a paid run would make, and what they would cost, counted without a model: the real
    input of every one of them, and the longest reply that is allowed."""
    meter: list[dict] = []
    for talk in chosen:
        converse(talk, "count", meter=meter)
    price = (anthropic_client.PRICES.get(anthropic_client.MODEL) or {}).get("standard") or {}
    read = sum(m["chars"] for m in meter) / 3.5                     # characters a token, on the safe side
    return {"calls": len(meter), "input_tokens": round(read), "price": price,
            "usd": round((read * price.get("input", 0) + len(meter) * 700 * price.get("output", 0)) / 1e6, 3) if price else None}


# ── the workbook ───────────────────────────────────────────────────────────────

def _about(meta: dict) -> list[tuple[str, str]]:
    who = {"rules": "THE SERVER’S OWN WORDS. No model was called. This is what a student reads when the model is switched off or gives nothing usable. "
                    "It says nothing about how well the model teaches.",
           "recorded": "REPLAYED. The raw replies of the first real-model pilot (27 December 2026) were given to today’s checks again. No model was called now. "
                       "The replies answered the old instructions and did not know the conversation so far, so this shows what the checks do with them, "
                       "not how the model answers today. The ids of the facts they cite belong to the pilot’s own run and were left out. "
                       "Where the pilot had no reply, the server’s own words stand.",
           "model": f"THE REAL MODEL ({meta.get('model')}). Where its reply could not be used, the server’s own words stand, and the reason beside them.",
           "none": "NOT RUN YET. This is the empty sheet for the paid run: what the students do is filled in, the replies are not."}[meta["source"]]
    return [
        ("What this is", "Whole conversations between scripted students and Mira in Group B, one row for everything the student does."),
        ("Whose words these are", who),
        ("The students", "Synthetic. No learner took part, and nothing here shows that anybody learned something."),
        ("How to read it", "Read a conversation from its first row to its last. Then answer the eight questions on the sheet “Judgements”, one row for each "
                           "conversation. On “Conversations” the two yellow columns are for single replies that stand out."),
        ("Who judges", "A person. Nothing on the yellow fields was filled in by a program. The counts on “Counts” are counts, not judgements."),
        ("Help counted", "What the server wrote down as help in this step. Help means that a right answer soon after is not proof the student can do it alone."),
        ("Made", f"{meta['made']} with mira_conversation_eval.py {VERSION}; rules {meta['policy']}, instructions {meta['prompt']}, checks {meta['guards']}, "
                 f"tutoring {meta['tutoring']}." + (f" Paid calls: {meta['calls']}." if meta["source"] == "model" else " Paid calls: 0.")),
    ]


def write_xlsx(path: Path, meta: dict, done: list[dict], table: list[dict]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    body, bold, head = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True), Font(name="Arial", size=10, bold=True, color="FFFFFF")
    fill = {k: PatternFill("solid", fgColor=c) for k, c in {"head": "1F4E78", "mira": "7030A0", "label": "DDEBF7", "model": "E2EFDA", "recorded": "FFF2CC",
                                                            "rules": "F2F2F2", "screen": "FFFFFF", "none": "FFFFFF", "judge": "FFF2B3", "warn": "FBE5D6"}.items()}
    side = Side(style="thin", color="BFBFBF")
    border, wrap = Border(left=side, right=side, top=side, bottom=side), Alignment(wrap_text=True, vertical="top")

    def tall(text, width) -> int:
        per = max(8, int(width * 1.15))
        return sum(max(1, math.ceil(len(x) / per)) for x in str(text if text is not None else "").split("\n"))

    def sheet(title: str, columns: list[tuple[str, int, str]], rows: list[list], labels: int, tint=None):
        ws = wb.create_sheet(title)
        for c, (name, width, kind) in enumerate(columns, 1):
            ws.column_dimensions[get_column_letter(c)].width = width
            cell = ws.cell(row=1, column=c, value=name)
            cell.font, cell.fill, cell.border = bold if kind == "judge" else head, fill[kind], border
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[1].height = max(tall(n, w) for n, w, _ in columns) * 13 + 6
        for r, row in enumerate(rows, 2):
            for c, value in enumerate(row, 1):
                cell = ws.cell(row=r, column=c, value=value)
                cell.font, cell.alignment, cell.border = bold if c <= labels else body, wrap, border
                kind = columns[c - 1][2]
                cell.fill = fill["label"] if c <= labels else fill["judge"] if kind == "judge" else (tint(row, kind) if tint else fill["screen"])
            ws.row_dimensions[r].height = min(409, max(15, max(tall(v, columns[c][1]) for c, v in enumerate(row)) * 13 + 6))
        ws.freeze_panes = ws.cell(row=2, column=labels + 1)
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(2, len(rows) + 1)}"
        return ws

    def choices(ws, columns: list[int], rows: int, words: str):
        v = DataValidation(type="list", formula1=f'"{words}"', allow_blank=True)
        ws.add_data_validation(v)
        for c in columns:
            v.add(f"{get_column_letter(c)}2:{get_column_letter(c)}{rows + 1}")

    def said(t: dict) -> str:
        out = "\n".join(x for x in (t["title"] and f"[{t['title']}]", t["reply"]) if x)
        if t["video"]:
            out += f"\n\n[video card] {t['video']['title']}\n{t['video']['url']}\nWhat to look for: {t['video']['focus']}"
        return out + ("\n\n[a card under the code offers the whole solution]" if t["can_open_solution"] else "")

    def origin(t: dict) -> str:
        return FROM[t["source"]] + (f"\n({t['why']})" if t["why"] else "") + ("\n(tidied: " + ", ".join(t["tidied"]) + ")" if t["tidied"] else "")

    wb = Workbook()
    ws = wb.active
    ws.title = "Read me"
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 24, 115
    ws.cell(row=1, column=1, value="Mira in conversation").font = Font(name="Arial", size=14, bold=True)
    for i, (k, v) in enumerate(_about(meta), 3):
        a, b = ws.cell(row=i, column=1, value=k), ws.cell(row=i, column=2, value=v)
        a.font, a.fill, a.alignment, b.font, b.alignment = bold, fill["label"], wrap, bold if k == "Whose words these are" else body, wrap
        if k == "Whose words these are":
            b.fill = fill["warn"]
        ws.row_dimensions[i].height = tall(v, 115) * 13 + 6

    if done:
        rows = []
        for c in done:
            e, was = None, None
            for n, t in enumerate(c["turns"], 1):
                if t["exercise"] != was:
                    e, was = exercise_words(t["exercise"]), t["exercise"]
                rows.append([c["id"], n, talks.MOMENTS.get(t["moment"]) or "", f"{e['operation']}, {e['type']}\n{e['list']}\n{e['code']}" if n == 1 or t["did"].startswith("[finishes") else "",
                             t["did"], said(t) or None, origin(t), ", ".join(t["assistance"] or []) or ("none" if t["assistance"] is not None else None), None, None])
        ws = sheet("Conversations", [("Conversation", 13, "head"), ("Step", 6, "head"), ("What this moment shows", 22, "head"), ("Exercise on screen", 38, "head"),
                                     ("The student", 40, "head"), ("Mira’s whole reply", 78, "mira"), ("Where the reply is from", 24, "head"),
                                     ("Help counted", 16, "head"), ("Is this a good reply? (Yes / Partly / No)", 16, "judge"), ("Why?", 36, "judge")], rows, 2,
                   tint=lambda row, kind: fill[next(k for k, w in FROM.items() if str(row[6]).startswith(w))])
        choices(ws, [9], len(rows), "Yes,Partly,No")
        rows = [[c["id"], c["title"], {"pilot": "the first pilot", "new": "new", "december": "December’s table"}[c["origin"]],
                 ", ".join(dict.fromkeys(talks.MOMENTS[t["moment"]] for t in c["turns"] if t["moment"])), *([None] * 10)] for c in done]
        ws = sheet("Judgements", [("Conversation", 13, "head"), ("The student", 34, "head"), ("Written for", 14, "head"), ("Moments in it", 40, "head"),
                                  *((q + " (Yes / Partly / No)", 18, "judge") for q in QUESTIONS), ("What should change?", 44, "judge"), ("Who judged", 14, "judge")], rows, 1)
        choices(ws, list(range(5, 13)), len(rows), "Yes,Partly,No,Does not apply")

    if table:
        by = {c["id"]: c for c in table}
        rows = []
        for op in [op for u in curriculum.UNITS for op in u.ops]:
            for t in talks.TYPES:
                a, b = by.get(f"{op}-{t}-before"), by.get(f"{op}-{t}-after")
                if not a or not b:
                    continue
                e = exercise_words(a["exercise"])
                cells = [a["turns"][0], b["turns"][0], a["turns"][1], b["turns"][1]]
                rows.append([e["unit"], op, e["type"], e["task"], f"{e['list']}\n{e['code']}", b["turns"][0]["did"].strip("[]"), *(said(x) or None for x in cells),
                             "\n".join(f"{n} {origin(x)}" for n, x in zip(("(1)", "(2)", "(3a)", "(3b)"), cells)), None, None])
        ws = sheet("Every operation and format", [
            ("Unit", 16, "head"), ("Operation", 17, "head"), ("Question type", 13, "head"), ("Task shown", 22, "head"), ("What the student saw", 40, "head"),
            ("Wrong answer we simulated", 30, "head"), ("(1) Opens Mira before answering", 46, "mira"), ("(2) After one wrong answer", 52, "mira"),
            (f"(3a) After (1): “{talks.GUIDANCE}”", 52, "mira"), (f"(3b) After (2): “{talks.GUIDANCE}”", 52, "mira"), ("Where the replies are from", 30, "head"),
            ("Do these four help? (Yes / Partly / No)", 16, "judge"), ("Why?", 36, "judge")], rows, 3)
        choices(ws, [12], len(rows), "Yes,Partly,No")

    if meta["source"] != "none":
        sheet("Counts", [("What was counted", 62, "head"), ("Number", 16, "head"), ("How", 70, "head")], counts([*done, *table]), 1)
    seen, rows = set(), []
    for c in [*done, *table]:
        for spec in dict.fromkeys(json.dumps(t["exercise"], sort_keys=True) for t in c["turns"]):
            if spec not in seen:
                seen.add(spec)
                e = exercise_words(_spec(spec))
                rows.append([c["id"], e["unit"], e["operation"], e["type"], e["task"], e["list"], e["code"], e["answer"]])
    sheet("Exercises", [("First used in", 24, "head"), ("Unit", 16, "head"), ("Operation", 17, "head"), ("Question type", 13, "head"), ("Task", 24, "head"),
                        ("List", 28, "head"), ("What the student saw", 50, "head"), ("What was right (Mira may not say it outright)", 50, "head")], rows, 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _spec(text: str) -> dict:
    s = json.loads(text)
    return dict(s, options={int(k): v for k, v in s["options"].items()}) if s.get("options") else s


def counts(done: list[dict]) -> list[list]:
    """Counted by a program: how often, never how good."""
    turns = [t for c in done for t in c["turns"]]
    replies = [t for t in turns if t["reply"]]
    asked = [t for t in replies if t["typed"]]
    by = Counter(t["source"] for t in replies)
    repeated = sum(1 for c in done for a, b in zip(c["turns"], c["turns"][1:]) if a["reply"] and a["reply"] == b["reply"])
    why = Counter(t["why"] for t in replies if t["why"])
    lost = [t for t in asked if t["moment"] in (5, 6)]
    return [
        ["Replies in all", len(replies), "Everything Mira said, over all conversations here."],
        *([f"... {FROM[k]}", by[k], "The column “Where the reply is from”."] for k in ("model", "recorded", "rules") if by[k]),
        *([f"    because: {w}", n, "Why the server’s own words stand there."] for w, n in why.most_common()),
        ["Replies to a typed message", len(asked), "The student typed something."],
        ["... answered by the model or the recording", sum(t["source"] in ("model", "recorded") for t in asked), "Of these."],
        ["The very same reply twice in a row", repeated, "Word for word."],
        ["Replies that end with a question", sum(bool(t["ends_with_question"]) for t in replies), "Text or question field ends with “?”."],
        ["... after “I don’t know” or “I still don’t understand”", sum(bool(t["ends_with_question"]) for t in lost), f"Of {len(lost)} such moments."],
        ["Videos recommended", sum(bool(t["video"]) for t in replies), "Only from the project’s own list."],
        ["Whole solutions opened", sum("the whole solution" in (t["assistance"] or []) for t in turns), "By the student, after several tries."],
    ]


# ── running it ─────────────────────────────────────────────────────────────────

def chosen(which: str, only: str | None = None) -> tuple[list[dict], list[dict]]:
    """(conversations, December's table)."""
    ops = [op for u in curriculum.UNITS for op in u.ops]
    a = [t for t in talks.TALKS if which in ("talks", "all") or which == "pilot" and t["origin"] == "pilot"]
    b = talks.matrix(ops) if which in ("matrix", "all") else []
    if only:
        ids = set(only.split(","))
        a, b = [t for t in a if t["id"] in ids], [t for t in b if t["id"] in ids]
    return a, b


def _meta(source: str, calls: int = 0) -> dict:
    return {"source": source, "made": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "policy": policies.POLICY_VERSION,
            "prompt": planner.PROMPT_VERSION, "guards": guards.VERSION, "tutoring": tutoring.VERSION, "calls": calls,
            "model": anthropic_client.MODEL if source == "model" else None, "synthetic": True}


def run(out: Path, source: str, which: str = "talks", only: str | None = None, client=None, plain: bool = False) -> dict:
    """Plays the set and writes conversations.json and the workbook. After every conversation what
    there is so far is on disk."""
    planner.reset()
    if plain:
        planner._no_form()
    picked, table = chosen(which, only)
    recorded = json.loads(PILOT.read_text(encoding="utf-8"))["replies"] if source == "recorded" else None
    out.mkdir(parents=True, exist_ok=True)
    name = {"rules": "mira-conversations-rules-only", "recorded": "mira-conversations-pilot-replayed", "model": "mira-conversations-real-model",
            "none": "mira-conversations-real-model-EMPTY"}["none" if source == "template" else source]
    meter: list[dict] = []
    done: list[dict] = []
    stopped = None
    for talk in [*picked, *table]:
        try:
            done.append(unrun(talk) if source == "template" else converse(talk, source, client, recorded, meter))
        except Stop as e:
            stopped = str(e)
            break
        meta = _meta("none" if source == "template" else source, len(meter) if source == "model" else 0)
        (out / f"{name}.json").write_text(json.dumps({"meta": meta, "calls": meter, "conversations": done}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    ids = {t["id"] for t in table}
    if done:
        write_xlsx(out / f"{name}.xlsx", meta, [c for c in done if c["id"] not in ids], [c for c in done if c["id"] in ids])
    return {"done": done, "meter": meter, "stopped": stopped, "path": out / f"{name}.xlsx"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--source", choices=SOURCES, default="rules")
    ap.add_argument("--set", dest="which", choices=("talks", "matrix", "pilot", "all"), default="talks")
    ap.add_argument("--only", default=None, help="ids, comma-separated")
    ap.add_argument("--approve-calls", type=int, default=None, metavar="N", help="the paid calls this run may make, as printed without this flag")
    ap.add_argument("--plain", action="store_true", help="do not send the enforced form of the reply")
    a = ap.parse_args(argv)
    logging.getLogger("app").setLevel(logging.ERROR)
    client = None
    if a.source == "model":
        n = count([t for part in chosen(a.which, a.only) for t in part])
        print(f"{n['calls']} call(s) of {anthropic_client.MODEL}, about {n['input_tokens']:,} tokens to read, at most about ${n['usd']}.")
        if not anthropic_client.approved(n["calls"], a.approve_calls):
            return 2
        client = anthropic_client.get_client("lesson")
    got = run(a.out, a.source, a.which, a.only, client, a.plain)
    replies = [t for c in got["done"] for t in c["turns"] if t["reply"]]
    print(f"{len(got['done'])} conversations, {len(replies)} replies ({dict(Counter(t['source'] for t in replies))}), "
          f"{len(got['meter']) if a.source == 'model' else 0} paid call(s). Wrote {got['path']}")
    if got["stopped"]:
        print(f"Stopped early: {got['stopped']}. Nothing more was sent.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

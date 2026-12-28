"""The teacher's demo sandbox (design doc TA6 item 2, section 8.3): a whole Tutor
Agent session replayed through the REAL orchestrator, policies, guards and
decisions, on a throwaway in-memory database. Nothing real is read or written: no
account, no fact, no model call, no planner slot or circuit breaker (the stand-in
planner below answers in-process).

    preview(moves | script, planner) -> {"steps": [...], "summary": ...}

Every preview starts from nothing and replays its moves in order with a fixed clock
(START, +30 s a move) and fixed board seeds, so the same moves always give the same
screens: undo = send one move fewer. Each step returns exactly what the student's
page would get (`view`) and the decisions made on that move in the teacher's words
(teacher.decision_detail, read at the END of the replay, so `then` says what the
student did next).

A move is one of:
  {"do": "open"} / {"do": "restart"}         POST /runs (resume or start; a new plan)
  {"do": "lesson", "operation": "insertAtHead"}
                                              POST /runs with intent "lesson": the game's lesson
                                              for that operation's unit (TA6.5: Group A on the
                                              game's own questions; the course records them in the
                                              throwaway database only)
  {"do": "challenge", "goal": "KC03"}         POST /runs with intent "challenge" (check one skill now)
  {"do": <action>, "answer": {...}}           the body the page sends: opaque ids from the
                                              view that step showed (the sandbox fills
                                              request_id, revision and instance_id)
  {"do": <action>, "pick": <own id>}          a lab / ta choice by its own id ("curr")
  {"do": "submit", "right": true|false}       a right (or a real wrong) answer for the step
                                              on screen; "order": "alt" = another valid order
  {"do": "ask", "text": "..."}                a question to the teacher
  {"do": "later", "days": N}                  the clock moves on (a later visit)

Planners: `rule` (the rule decides: TUTOR_AGENT_POLICY=rule), `stand_in` (agent
policy; a stand-in planner, no model: the first suitable card or help, checked by
the real guards like any proposal), `down` (agent policy; the planner never answers:
every decision falls back to the rule, visibly).

The TA6.6 path (`path=True`, or a script of PATH_SCRIPTS): the same, with the open learning
map, the questions that find a starting point, and what Mira suggests next. Group B is then
`agent_memory` (`stand_in`, `down`), and `stand_in_run` is the memory ablation `agent`: the same
stand-in, shown this one lesson only. The stand-in for what comes next (`next_choice`) is a fixed
rule that reads nothing but what a model would be sent, so a different choice shows that the
history reached the planner. It is no model, and says nothing about what one would choose. More
moves:
  {"do": "placement"}                         open "Find your starting point"
  {"do": "map"} / {"do": "profile"}           look at the learning map / the learning profile (and
                                              confirm it was read)
  {"do": "suggestion"}                        follow Mira's suggestion on the map ("choice": "other": her second one)
  {"do": "unit", "unit": "traversal"}         the button on a unit's card ("choice": "quick_check" /
                                              "start": the choices there)
  {"do": "move_on"}                           from a result, to the unit Mira says is next

SCRIPTS: the Tutor Agent versions of the lab demo's five students (doc 10.2
S01-S05) and S06 (declines help, then asks). A script's moves are listed so the
teacher can start from one and change a move (a counterfactual on a copied,
simulated state: the copy is the replay itself).

Comparing planners (TA6.5 section 9): the same moves can be replayed under another
planner. An answer clicked on the page names options by the opaque ids of THAT board,
so the replay binds it to the board it was given on (`on` = the exercise, its board
seed and the step; `was` = the server's verdict) and returns the bound moves. Under
another planner a bound answer is sent only if the screen shows the same board at the
same step: otherwise the replay stops there (`branch`: the first move that does not
fit, why, and a move that does: the same verdict as a semantic answer on the board
now on screen). The page keeps the original moves apart from the accepted prefix, so
going back to the first planner replays all of them again. A semantic move ("right",
"pick": a scripted student's behaviour) is sent on any board; it is bound too (where it
was last given and the verdict), so when another planner's screen refuses it (a pick
that board does not have) the branch says where it was given and offers the same verdict.
"""
from __future__ import annotations

import itertools
import uuid
from datetime import datetime, timedelta

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from ...models import Base, User
from ...models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from ..adaptive_lessons import ORDER_IDS, TASKS, VALID_ORDERS
from . import assessment, decisions, grading, lesson_teacher, planner, runtime, teacher, teacher_path
from . import items as ta_items
from . import orchestrator as orch
from .contracts import (STUDENT_ACTIONS, ActionRequest, AskRequest, CreateRun, LessonFocus, PathAsk, ProfileShown,
                        SeenRequest, ShownRequest)

LIMIT = 100
PLANNERS = ("rule", "stand_in", "down")
PATH_PLANNERS = ("rule", "stand_in", "stand_in_run", "down")
START = datetime(2026, 1, 5, 9, 0, 0)
STEP = timedelta(seconds=30)
STUDENT = "sandbox-student"


class SandboxError(ValueError):
    """A move the sandbox cannot run (named in plain words for the teacher)."""


# ── the scripted students (doc 10.2) ──────────────────────────────────────────

def _s(*moves):
    return [dict(m) for m in moves]


START_MOVES = ({"do": "open"}, {"do": "start"})
RIGHT, WRONG = {"do": "submit", "right": True}, {"do": "submit", "right": False}
NEXT = {"do": "next"}

SCRIPTS = {
    "S01": {
        "name": "First encounter",
        "says": ("Reads 'move curr' as changing the list, thinks creating a node already links it, needs the "
                 "demonstration and the diagram; then misses the new problem (unlinking) on the first try."),
        "moves": _s(*START_MOVES,
                    {"do": "submit", "pick": "curr"}, {"do": "accept"}, {"do": "submit", "pick": "d"},
                    {"do": "continue"}, RIGHT, {"do": "submit", "pick": "curr.next"}, NEXT,
                    WRONG, RIGHT, RIGHT, RIGHT, RIGHT, NEXT,
                    RIGHT, RIGHT, NEXT,
                    RIGHT, NEXT,
                    WRONG, NEXT),
    },
    "S02": {
        "name": "Pointer confusion",
        "says": ("Predicts creating the node right, but thinks their own line links the new node: the demo of "
                 "their line, the diagram, then the blank; the new problem right on their own."),
        "moves": _s(*START_MOVES,
                    {"do": "submit", "pick": "curr"}, {"do": "accept"}, {"do": "submit", "pick": "null"},
                    {"do": "submit", "pick": "d"}, {"do": "continue"}, RIGHT,
                    {"do": "submit", "pick": "curr.next"}, NEXT,
                    RIGHT, RIGHT, RIGHT, RIGHT, NEXT,
                    RIGHT, RIGHT, NEXT,
                    RIGHT, NEXT,
                    RIGHT, NEXT),
    },
    "S03": {
        "name": "Loop tracing",
        "says": ("Can trace one step but not the whole loop: both predictions right, then fixes the blank "
                 "without being shown the answer."),
        "moves": _s(*START_MOVES,
                    {"do": "submit", "pick": "curr"}, {"do": "accept"}, {"do": "submit", "pick": "null"},
                    {"do": "submit", "pick": "null"}, {"do": "submit", "pick": "curr.next"}, NEXT,
                    RIGHT, RIGHT, RIGHT, RIGHT, NEXT),
    },
    "S04": {
        "name": "Head insertion",
        "says": "Finds the wrong line and chooses the right fix: two results of one exercise, shown apart.",
        "moves": _s(*START_MOVES,
                    {"do": "submit", "pick": "curr.next"}, NEXT,
                    RIGHT, RIGHT, RIGHT, RIGHT, NEXT,
                    RIGHT, RIGHT, NEXT),
    },
    "S05": {
        "name": "Independent",
        "says": ("Right first time everywhere, with another valid order on the ordering exercise, and the new "
                 "problem on their own; one exercise never checks everything."),
        "moves": _s(*START_MOVES,
                    {"do": "submit", "pick": "curr.next"}, NEXT,
                    RIGHT, RIGHT, RIGHT, RIGHT, NEXT,
                    RIGHT, RIGHT, NEXT,
                    {"do": "submit", "right": True, "order": "alt"}, NEXT,
                    RIGHT, NEXT),
    },
    "S06": {
        "name": "Declines help",
        "says": ("Says 'I'll fix it myself' to the offer, is wrong again with no help pushed, then asks for "
                 "one step and fixes it."),
        "moves": _s(*START_MOVES,
                    {"do": "submit", "pick": "curr"}, {"do": "decline"}, {"do": "submit", "pick": "head"},
                    {"do": "help"}, {"do": "continue"}, {"do": "submit", "pick": "curr.next"}, NEXT),
    },
}


# ── on the TA6.6 path: a starting point, the map, and what Mira suggests ──

PLACE = ({"do": "map"}, {"do": "placement"}, {"do": "start"})
MAP, FOLLOW, HINT = {"do": "map"}, {"do": "suggestion"}, {"do": "help"}


def _answers_to(n: int, *wrong: int) -> tuple:
    """n answers in the placement, right but for these (counted from 1)."""
    return tuple(WRONG if i in wrong else RIGHT for i in range(1, n + 1))


PATH_SCRIPTS = {
    "N01": {
        "name": "New, cannot read an arrow yet",
        "says": ("Misses the first two questions, so the placement stops after two. Mira suggests one short practice in "
                 "Unit 1; everything else on the profile stays “not looked at”, and every unit can still be opened. A few "
                 "short questions about arrows come first, then the unit's code."),
        "moves": _s(*PLACE, *_answers_to(2, 1, 2), {"do": "profile"}, MAP, FOLLOW, WRONG, RIGHT, NEXT, RIGHT, NEXT, RIGHT, NEXT),
    },
    "N02": {
        "name": "Walks a list, does not know where to stop",
        "says": ("Follows arrows without trouble, but misses questions about walking a list and about where to stop. "
                 "Mira suggests one exercise about that, in Unit 2. The student chooses Unit 5 all the same."),
        "moves": _s(*PLACE, *_answers_to(6, 4, 5, 6), MAP, {"do": "unit", "unit": "compose", "choice": "start"}, MAP),
    },
    "N03": {
        "name": "Strong, unsure about merging",
        "says": ("Right everywhere but in the merging question: Mira suggests a check without hints in Unit 4, not a lesson "
                 "from the beginning."),
        "moves": _s(*PLACE, *_answers_to(7, 7), MAP, FOLLOW, RIGHT, RIGHT, NEXT),
    },
    "N04": {
        "name": "Comes back after an answer with a hint",
        "says": ("Solves one question with a hint and takes a break. Three days later the lesson goes on with one new "
                 "question without hints about the same idea, not the solved one again."),
        "moves": _s(*PLACE, *_answers_to(9), {"do": "unit", "unit": "walk"}, {"do": "start"}, HINT, RIGHT, RIGHT, RIGHT, RIGHT,
                    {"do": "stay"}, {"do": "pause"}, {"do": "later", "days": 3}, MAP, {"do": "resume"}, NEXT, RIGHT),
    },
}


def scripts(path: bool = False) -> list[dict]:
    return [{"id": k, "name": v["name"], "says": v["says"], "moves": v["moves"], **({"path": True} if path else {})}
            for k, v in (PATH_SCRIPTS if path else SCRIPTS).items()]


# ── the stand-in planner ──────────────────────────────────────────────────────

_BASE = {"schema_version": "1", "target_kc": None, "hypotheses": [], "evidence_ids": [], "expected_observation": ""}


def stand_in(inp: dict) -> dict:
    """What a careful planner might say, with no model: the first card that practises,
    the first help on offer, else back / retry / pause. Checked by the real guards."""
    cands, allowed = inp.get("candidates") or [], inp.get("allowed_actions") or []
    if inp.get("kind") == "between":
        c = next((c for c in cands if "practice" in (c.get("purposes") or [])), None)
        if c is None:
            return dict(_BASE, action="finish", candidate_id=None, reason_code="finish_plan", reason="Plan done.")
        return dict(_BASE, action="practice", candidate_id=c["id"], reason_code="practice_next",
                    reason="The next exercise on offer.")
    if "offer" in allowed and cands:
        return dict(_BASE, action="offer", candidate_id=cands[0]["id"], reason_code="offer_help",
                    reason="Offer the first help on the list.")
    for a in ("back", "retry"):
        if a in allowed:
            return dict(_BASE, action=a, candidate_id=None,
                        reason_code="return_to_task" if a == "back" else "retry_own", reason="Let them try.")
    return dict(_BASE, action="pause", candidate_id=None, reason_code="pause_break", reason="A break.")


def next_choice(inp: dict) -> dict:
    """What comes next (contract v3), chosen by a fixed rule from what a model would be sent and
    nothing else: a skill missed more than once gets practice, one that came right with help gets
    a check, and with nothing open the unit goes on, or the next one is named when most of what
    was looked at was right alone. Two learners with the same question on screen and a different
    history get different choices; one whose history is not in the message cannot."""
    cards, rows = inp["candidates"], inp["skills"]

    def card(kind: str, skill: str | None = None) -> dict | None:
        return next((c for c in cards if c["for"] == kind and (skill is None or c.get("skill") == skill)), None)

    def say(c: dict, why: str, seen: list) -> dict:
        return {"schema_version": "3", "decision": c["for"], "candidate_id": c["id"], "target_kc": c.get("skill"),
                "hypotheses": [], "evidence_ids": seen, "reason_code": c["reasons"][0], "reason": why,
                "expected_observation": c["expect"]}
    open_ = sorted((r for r in rows if r["state"] in ("need", "open")), key=lambda r: (-r["missed"], r["skill"]))
    for wanted in (True, False):                   # first what each needs, then what there is
        for r in open_:
            again = r["missed"] >= 2 or bool(r.get("repeated"))
            if c := card("practice" if again == wanted else "check", r["skill"]):
                seen = f"missed in {r['missed']} question(s), right with help {r['helped']} time(s)" if r["missed"] or r["helped"] else (
                    "missed in the short questions, no lesson answer yet")
                return say(c, f"{r['name']}: {seen}.", [r["id"]])
    settled = [r for r in rows if r["state"] in ("shown", "checked")]
    if len(settled) >= 4 and (c := card("move_on") or card("check")):
        return say(c, f"{len(settled)} skills were right on their own.", [r["id"] for r in settled][:6])
    return say(card("continue") or cards[0], "Nothing here is open.", [])


def _propose(kind: str, inp: dict) -> planner.Result:
    if kind == "down":
        return planner.Result(error="provider_error", detail="sandbox: the planner is down")
    if inp.get("contract") == lesson_teacher.CONTRACT:            # a lesson question in Group B
        return planner.Result(output=lesson_teacher.stand_in(inp), model="stand-in (no model)")
    if decisions.next_step(inp):
        return planner.Result(output=next_choice(inp), model="stand-in (no model)")
    return planner.Result(output=stand_in(inp), model="stand-in (no model)")


# ── one replay ────────────────────────────────────────────────────────────────

class _Replay:
    def __init__(self, kind: str, path: bool = False):
        self.kind = kind
        self.path = path                    # the TA6.6 path: placement first, the open map, what comes next
        self.page: dict | None = None       # the map or the profile, when the last move was to look at it
        self.engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        Base.metadata.create_all(self.engine)
        self.db = Session(bind=self.engine, autoflush=False, expire_on_commit=True)
        self.db.add(User(id=STUDENT, email="student@sandbox.invalid", username="sandbox-student", password_hash="x"))
        self.db.commit()
        self.t = START
        self._seeds = itertools.count(1001)
        self._ids = itertools.count(1)
        self.view: dict = {}
        self.confirmed: set[str] = set()
        self.made: dict[int, list[str]] = {}

    def overrides(self) -> runtime.Overrides:
        return runtime.Overrides(clock=lambda: self.t, seeds=lambda: next(self._seeds),
                                 ids=lambda: f"5a{next(self._ids):022x}",
                                 policy="rule" if self.kind == "rule" else
                                 "agent_memory" if self.path and self.kind != "stand_in_run" else "agent", mode="on",
                                 model="on",        # its planner is a stand-in: the real switch is not its concern
                                 # a replay starts past the first lesson's warm-up and on the course's own
                                 # order, whatever the server's switches; or on the TA6.6 path, all of it
                                 placement="first" if self.path else "off", map="open" if self.path else "ordered",
                                 path="on" if self.path else "off")

    def close(self) -> None:
        self.db.close()
        self.engine.dispose()

    def propose(self, row: TeachingDecision, inp: dict) -> planner.Result:
        """The planner's answer for one waiting decision. The demo never calls a model;
        teaching_eval.py (the paired evaluation) puts its own planner here."""
        return _propose(self.kind, inp)

    # what the page does after every answer: wait for the teacher, confirm what is on screen
    def settle(self) -> bool:
        waited = False
        run_id = self.view.get("run_id")
        for _ in range(4):
            if not run_id:
                break
            ids = decisions.to_resolve(self.db, run_id)
            if not ids:
                break
            for did in ids:
                row = decisions._claim(self.db, did)
                if row is None:
                    continue
                waited = waited or row.kind == "in_item"
                decisions.finish(self.db, did, self.propose(row, decisions.full_input(row)))
        if run_id and (waited or self.view.get("pending") or (self.view.get("advice") or {}).get("waiting")
                       or ((self.view.get("outcomes") or {}).get("suggested") or {}).get("waiting")):
            self.view = orch.view(self.db, orch.owned_run(self.db, STUDENT, run_id))
        for m in self.view.get("milestones") or []:     # the page showed the card (the next view drops it)
            if m.get("event_id") and m["event_id"] not in self.confirmed:
                self.confirmed.add(m["event_id"])
                try:
                    orch.seen_milestone(self.db, STUDENT, self.view["run_id"], m["event_id"],
                                        SeenRequest(request_id=_rid()))
                except (orch.Conflict, orch.Invalid, orch.NotFound):
                    pass
        for shown in _shown_ids(self.view):
            if shown in self.confirmed:
                continue
            self.confirmed.add(shown)
            try:
                orch.shown(self.db, STUDENT, self.view["run_id"],
                           ShownRequest(request_id=_rid(), shown_id=shown))
            except (orch.Conflict, orch.Invalid, orch.NotFound):
                pass
        return waited

    # ── on the TA6.6 path ──
    def _look(self) -> dict:
        """The learning map, as the page reads it: when nobody was asked for the answers there are
        now, it asks once (Group B) and reads again."""
        page = orch.path(self.db, STUDENT)
        if (page.get("next") or {}).get("ask"):
            orch.ask_path(self.db, STUDENT, PathAsk(request_id=_rid()))
            self._asked()
            page = orch.path(self.db, STUDENT)
        return page

    def _asked(self) -> None:
        for did in self.db.execute(select(TeachingDecision.id).where(TeachingDecision.kind == "path",
                                                                     TeachingDecision.status == "requested")).scalars().all():
            row = decisions._claim(self.db, did)
            if row is not None:
                decisions.finish(self.db, did, self.propose(row, decisions.full_input(row)))

    def _press(self, step: dict, page: dict, answer: dict | None = None) -> dict:
        """A move of the map onto the server, with that page's receipt; a question before work is
        closed is answered with its yes, as the student who pressed it would."""
        body = CreateRun(request_id=_rid(), intent="lesson", focus=LessonFocus(operation=step["operation"]),
                         receipt=page.get("receipt"), choice=step.get("choice"), card=step.get("card"), **(answer or {}))
        try:
            self.view = orch.open_run(self.db, STUDENT, body)
        except orch.Unfinished as e:
            if answer is None:
                return self._press(step, page, e.body["choices"]["go"]["send"])
            return {"ok": False, "refused": str(e)}
        except (orch.Conflict, orch.Invalid) as e:
            return {"ok": False, "refused": str(e)}
        return {"ok": True}

    def _on_path(self, do: str, move: dict) -> dict:
        if do == "placement":
            try:
                self.view = orch.open_run(self.db, STUDENT, CreateRun(request_id=_rid(), intent="placement"))
            except (orch.Conflict, orch.Invalid) as e:
                return {"ok": False, "refused": str(e)}
            return {"ok": True}
        if do == "profile":
            self.page = orch.placement_profile(self.db, STUDENT)
            if self.page.get("available"):
                orch.profile_shown(self.db, STUDENT, ProfileShown(request_id=_rid(), receipt=self.page["receipt"]))
            return {"ok": True}
        if do == "move_on":
            go = (self.view.get("advice") or {}).get("go") or {}
            if go.get("do") != "unit":
                return {"ok": False, "refused": "Mira does not suggest another unit here."}
            return self._press({"operation": go["operation"], "choice": "move_on"}, orch.path(self.db, STUDENT))
        page = self._look()
        if do == "map":
            self.page = page
            return {"ok": True}
        if do == "suggestion":
            named = [m for m in page["mira"]["moves"] if m.get("choice") == "suggestion"]
            step = next(iter(named[1:] if move.get("choice") == "other" else named), None)
            if step is None:
                return {"ok": False, "refused": "Mira suggests no exercise on the map now." if not named
                        else "Mira has no second suggestion on the map now."}
            return self._press(step, page)
        card = next((u for u in page["units"] if u["id"] == move.get("unit")), None)
        if card is None:
            raise SandboxError(f"No unit {move.get('unit')!r}.")
        want = move.get("choice")
        step = next((m for m in ((card.get("choices") or {}).get("moves") or []) if m.get("choice") == want), None) if want else None
        if want == "quick_check" and step is None:
            return {"ok": False, "refused": "No quick check is offered on this unit's card."}
        return self._press(step or card["open"], page)

    def apply(self, move: dict) -> dict:
        do = move.get("do")
        self.page = None
        if do in ("placement", "map", "profile", "suggestion", "unit", "move_on"):
            if not self.path:
                raise SandboxError("This move belongs to the TA6.6 path.")
            return self._on_path(do, move)
        if do == "later":
            self.t += timedelta(days=max(0, min(30, int(move.get("days") or 1))))
            return {"ok": True}
        if do in ("open", "restart", "challenge", "lesson"):
            if do == "challenge":
                body = CreateRun(request_id=_rid(), intent="challenge", goal=move.get("goal"))
            elif do == "lesson":
                try:
                    focus = LessonFocus(operation=str(move.get("operation") or "insertAtHead"))
                except ValueError:
                    raise SandboxError("A lesson needs an operation's name, e.g. insertAtHead.") from None
                body = CreateRun(request_id=_rid(), intent="lesson", focus=focus)
            else:
                body = CreateRun(request_id=_rid(), restart=do == "restart")
            try:
                self.view = orch.open_run(self.db, STUDENT, body)
            except (orch.Conflict, orch.Invalid) as e:
                return {"ok": False, "refused": str(e)}
            return {"ok": True}
        if not self.view.get("run_id"):
            raise SandboxError("Open the plan first.")
        if do == "ask":
            out = orch.ask(self.db, STUDENT, self.view["run_id"],
                           AskRequest(request_id=_rid(), revision=self.view["revision"],
                                      instance_id=(self.view.get("task") or {}).get("instance_id"),
                                      text=str(move.get("text") or "")[:300] or "?"))
            self.view = out.get("view") or self.view
            return {"ok": True, "reply": out.get("reply")}
        if do not in STUDENT_ACTIONS:
            raise SandboxError(f"Not a move the page can send: {do!r}.")
        body = {"request_id": _rid(), "revision": self.view["revision"], "action": do}
        task = self.view.get("task") or {}
        if task.get("instance_id"):
            body["instance_id"] = task["instance_id"]
        ans = move.get("answer")
        if ans is None and ("pick" in move or "right" in move):
            ans = self.semantic(move)
        if ans is not None:
            body["answer"] = ans
        try:
            out = orch.act(self.db, STUDENT, self.view["run_id"], ActionRequest(**body))
        except (orch.Conflict, orch.Invalid) as e:
            return {"ok": False, "refused": str(e)}
        self.view = out
        return {"ok": True}

    def board(self) -> dict | None:
        """The exercise on screen as an answer is bound to it: the item, its board seed
        (the same seed = the same board and option ids) and the step to answer."""
        task = self.view.get("task") or {}
        inst = self.db.get(TeachingInstance, task.get("instance_id") or "")
        if inst is None:
            return None
        state = (self.db.get(TeachingRun, self.view["run_id"]).state or {})
        progress = state.get("progress") if state.get("instance") == inst.id else None
        try:
            step = grading.open_target(inst.private_grading, progress)
        except (KeyError, TypeError):
            step = None
        return {"item": inst.item_key, "seed": inst.board_seed, "step": step,
                "title": (inst.public_payload or {}).get("title")}

    def semantic(self, move: dict) -> dict:
        """A pick by own id, or a right / real wrong answer, for the step on screen
        (read from the server's private grading, as a test may and a page never can)."""
        task = self.view.get("task") or {}
        inst = self.db.get(TeachingInstance, task.get("instance_id") or "")
        if inst is None:
            raise SandboxError("There is no exercise on screen to answer.")
        run = self.db.get(TeachingRun, self.view["run_id"])
        return answer_for(inst, (run.state or {}).get("progress"), right=bool(move.get("right", True)),
                          pick=move.get("pick"), alt=move.get("order") == "alt")


def answer_for(inst: TeachingInstance, progress: dict | None, *, right: bool = True, pick: str | None = None,
               alt: bool = False) -> dict:
    priv, pub = inst.private_grading, inst.public_payload
    target = grading.open_target(priv, progress)
    inv = {own: oid for oid, own in (priv.get("ids") or {}).items()}
    if priv["source"] in ("pb", "ub"):                      # the placement's and Unit 1's short questions
        own = pick or (priv["answer"] if right else next(iter(priv["errors"])))
        if own not in {**{c["id"]: 1 for c in pub["choices"]}, **inv}:
            raise SandboxError(f"No choice {own!r} on this exercise.")
        return {"kind": "choice", "option_id": inv.get(own, own)}
    if priv["source"] == "ck":                              # a question of the check bank
        if pub["pick"] == "order":
            own = list(priv["orders"][-1 if alt else 0])
            if not right:
                own = [next(i for i in inv if i not in own), *own[1:]]
            return {"kind": "order", "blocks": [inv[i] for i in own]}
        own = pick or (priv["answer"] if right else next(iter(priv["tell"])))
        if own not in inv:
            raise SandboxError(f"No choice {own!r} on this exercise.")
        return {"kind": "choice", "option_id": inv[own]}
    if priv["source"] in ("lab", "ta"):
        if pick is not None:
            if pick not in inv:
                raise SandboxError(f"No choice {pick!r} on this exercise.")
            return {"kind": "choice", "option_id": inv[pick]}
        if priv["source"] == "ta":
            own = ta_items.ITEMS[priv["task"]]["answer"]
            if not right:
                own = next(c for c in inv if c != own)
            return {"kind": "choice", "option_id": inv[own]}
        t = TASKS[priv["task"]]
        if pub.get("pick") == "link":
            src, _, dst = t.answer.partition(">")
            if not right:
                src = next(c["id"] for c in pub["choices"] if c["id"] not in (src, "null"))
            return {"kind": "link", "source": src, "target": dst}
        if pub.get("pick") == "order":
            by_index = {i: lab_id for lab_id, i in ORDER_IDS.items()}
            orders = sorted(VALID_ORDERS)
            ids = [by_index[i] for i in (orders[-1] if alt else orders[0])]
            if not right:
                ids[-1] = "decoy"
            return {"kind": "order", "blocks": [inv[i] for i in ids]}
        own = t.answer if right else next(c["id"] for c in t.choices() if c["id"] not in (t.answer, "unsure"))
        return {"kind": "choice", "option_id": inv.get(own, own)}
    if pick is not None:
        raise SandboxError("Pick by name works on the diagram exercises; use right / wrong here.")
    if target is None:
        raise SandboxError("Every step of this exercise is answered already.")
    if priv["qtype"] == "fill_blank":
        slot = priv["slots"][target]
        oid = slot["answer"] if right else next(o for o in slot["labels"] if o != slot["answer"])
        return {"kind": "blank", "slot_id": target, "option_id": oid}
    if priv["qtype"] == "find_bug":
        if target == "line":
            n = len(pub["pseudocode"])
            return {"kind": "line", "line": priv["bug_line"] if right else (priv["bug_line"] + 1) % n}
        oid = priv["fix"] if right else next(o for o in priv["labels"] if o != priv["fix"])
        return {"kind": "fix", "option_id": oid}
    blocks = priv["blocks"]
    by_index = {v["index"]: b for b, v in blocks.items() if v["role"] == "step"}
    orders = priv["valid_orders"]
    order = [by_index[i] for i in (orders[-1] if alt else orders[0])]
    if not right:
        order[-1] = next(b for b, v in blocks.items() if v["role"] == "distractor")
    return {"kind": "order", "blocks": order}


def _rid() -> str:
    return uuid.uuid4().hex[:24]


def _shown_ids(view: dict) -> list[str]:
    """What the page confirms it showed: the item or the help screen, and the help
    that came inline (Mira's line and its video, the animation over the board, an opened final hint
    or whole solution)."""
    out = []
    if view.get("screen") == "help":
        out.append((view.get("help") or {}).get("help_id"))
    if view.get("screen") == "task":
        out.append((view.get("task") or {}).get("instance_id"))
    turn = view.get("teacher_turn") or {}
    out += [turn.get("help_id"), (turn.get("video") or {}).get("help_id"), (view.get("effect") or {}).get("help_id"),
            (view.get("final_hint") or {}).get("help_id"), (view.get("solution") or {}).get("help_id")]
    return [x for x in out if x]


MOVE_KEYS = ("do", "answer", "pick", "right", "order", "text", "days", "goal", "operation", "unit", "choice", "on", "was")
ON_KEYS = ("item", "seed", "step", "title")


def _clean(move) -> dict:
    if not isinstance(move, dict) or not isinstance(move.get("do"), str):
        raise SandboxError("Each move needs a 'do'.")
    extra = set(move) - set(MOVE_KEYS)
    if extra:
        raise SandboxError(f"Unknown fields in a move: {sorted(extra)}.")
    on = move.get("on")
    if on is not None and (not isinstance(on, dict) or set(on) - set(ON_KEYS)
                           or not all(v is None or isinstance(v, (str, int)) for v in on.values())):
        raise SandboxError("A move's board ('on') is the exercise, its seed and the step.")
    if move.get("was") not in (None, "correct", "wrong", "unsure"):
        raise SandboxError("A move's verdict ('was') is correct, wrong or unsure.")
    return {k: move[k] for k in MOVE_KEYS if move.get(k) is not None}


def _answers(move: dict) -> bool:
    """A move that answers the exercise on screen: the page's own click, or a script's
    pick / right (turned into an answer for the step on screen)."""
    return move.get("answer") is not None or "pick" in move or "right" in move


def _same_board(a: dict | None, b: dict | None) -> bool:
    if a is None or b is None:
        return a is b
    return all(a.get(k) == b.get(k) for k in ("item", "seed", "step"))


def _board_words(on: dict | None) -> str:
    if not on:
        return "no exercise"
    step = teacher._step(on.get("step")).lstrip(", ")
    return f"{on.get('title') or on.get('item')}" + (f" ({step})" if step else "")


def _branch(index: int, move: dict, here: dict | None) -> dict:
    """The first move that does not fit this replay: why, and a move that does."""
    was = move.get("was")
    compatible = ({"do": "submit", "right": was == "correct"} if here is not None and was in ("correct", "wrong")
                  else None)
    why = (f"This answer was given on {_board_words(move.get('on'))}. With this planner the screen shows "
           f"{_board_words(here)} instead, so it is not sent: an answer clicked on one board is never applied "
           f"to another.")
    return {"index": index, "move": move, "why": why, "compatible": compatible}


def _refused(index: int, move: dict, here: dict | None, reason: str | None) -> dict:
    """A move this screen refuses: the server's reason; for an answer given in an earlier
    replay (a script's pick that this board does not have), where it was given and a move
    with the same verdict that fits the board on screen."""
    on, was = move.get("on"), move.get("was")
    if on is None or not _answers(move):
        return {"index": index, "move": move, "why": reason, "compatible": None}
    why = (f"This answer was given on {_board_words(on)}. With this planner the screen shows "
           f"{_board_words(here)} instead, which refuses it ({(reason or 'not possible here').rstrip('.')}).")
    compatible = ({"do": "submit", "right": was == "correct"} if here is not None and was in ("correct", "wrong")
                  else None)
    return {"index": index, "move": move, "why": why, "compatible": compatible}


def _page_moves(page: dict) -> list[dict]:
    """What the student could press on the map, as moves of this sandbox: [{label, move}]."""
    unit_of = {op: u["id"] for u in page["units"] for op in [u["open"]["operation"]]}
    out = []
    for m in page["mira"]["moves"]:
        if m.get("choice") == "suggestion":
            move = {"do": "suggestion", **({"choice": "other"} if any(x["move"]["do"] == "suggestion" for x in out) else {})}
        elif m["do"] == "placement":                       # the page has two buttons to it (find it, an example first)
            move = {"do": "placement"} if all(x["move"] != {"do": "placement"} for x in out) else None
        else:
            move = {"do": "unit", "unit": unit_of[m["operation"]]} if m.get("operation") in unit_of else None
        if move:
            out.append({"label": m["label"], "move": move})
    for u in page["units"]:
        choices = [m for m in (u.get("choices") or {}).get("moves") or [] if m["choice"] != "suggestion"]
        for m in choices or [u["open"]]:
            move = {"do": "unit", "unit": u["id"], **({"choice": m["choice"]} if m.get("choice") else {})}
            if all(x["move"] != move for x in out):
                out.append({"label": f"Unit {u['number']}: {m['label']}", "move": move})
    return out


def _page_words(page: dict) -> dict:
    """The map or the profile in a few lines, for the teacher's replay. `moves`: what can be played
    from there."""
    if "units" in page:
        s = page.get("suggestion")
        return {"kind": "map", "title": page["mira"]["title"], "text": page["mira"]["text"],
                "buttons": [m["label"] for m in page["mira"]["moves"]], "moves": _page_moves(page),
                "suggested": {k: s.get(k) for k in ("number", "title", "activity", "kind", "reason", "note")} if s else None,
                "units": [{"number": u["number"], "title": u["title"], "progress": u["progress"]["text"], "suggested": u["suggested"],
                           "choices": [m["label"] for m in (u.get("choices") or {}).get("moves") or []]} for u in page["units"]]}
    if not page.get("available"):
        return {"kind": "profile", "title": page["title"], "text": page["text"], "buttons": [], "moves": [{"label": "The learning map", "move": {"do": "map"}}],
                "groups": []}
    return {"kind": "profile", "title": page["title"], "text": page["mira"]["text"], "buttons": [page["primary"]["label"]],
            "moves": [{"label": "The learning map", "move": {"do": "map"}}],
            "groups": [{"title": g["title"], "items": [i["name"] for i in g["items"]]} for g in page["groups"]]}


def preview(moves: list | None = None, *, script: str | None = None, planner_kind: str = "rule",
            path: bool = False, inspect=None) -> dict:
    """Replay `moves` (or a script's) from nothing; the steps as the page and the
    teacher would see them. Raises SandboxError for a malformed request.
    `inspect(db)` (tests only) reads the throwaway database before it is dropped."""
    path = path or script in PATH_SCRIPTS
    kinds = PATH_PLANNERS if path else PLANNERS
    if planner_kind not in kinds:
        raise SandboxError(f"Planner must be one of {', '.join(kinds)}.")
    if script is not None:
        known = PATH_SCRIPTS if path else SCRIPTS
        if script not in known:
            raise SandboxError(f"No script {script!r}.")
        moves = known[script]["moves"] if moves is None else moves
    moves = [_clean(m) for m in (moves or [])]
    if len(moves) > LIMIT:
        raise SandboxError(f"At most {LIMIT} moves.")
    replay = _Replay(planner_kind, path)
    steps: list[dict] = []
    branch = None
    try:
        with runtime.use(replay.overrides()):
            for i, move in enumerate(moves):
                replay.t += STEP
                here = replay.board() if _answers(move) and replay.view.get("run_id") else None
                if move.get("answer") is not None and move.get("on") and not _same_board(move["on"], here):
                    branch = _branch(i, move, here)          # never a stale answer on a new board
                    steps.append({"index": i, "move": move, "ok": False, "refused": branch["why"], "stale": True,
                                  "reply": None, "waited": False, "view": replay.view, "decisions": [],
                                  "said": None})
                    break
                before = set(replay.db.execute(select(TeachingDecision.id)).scalars())
                last_fact = replay.db.execute(select(func.max(TeachingEvent.seq))).scalar() or 0
                try:
                    out = replay.apply(move)
                except SandboxError as e:
                    out = {"ok": False, "refused": str(e)}
                if out.get("ok") and _answers(move) and here is not None:      # bound where it was given
                    graded = replay.db.execute(select(TeachingEvent).where(
                        TeachingEvent.seq > last_fact, TeachingEvent.kind.in_(teacher.ANSWERS))
                        .order_by(TeachingEvent.seq)).scalars().first()
                    move = dict(move, on=here, was=(graded.payload or {}).get("outcome") if graded else None)
                    if move.get("was") is None:
                        move.pop("was")
                waited = replay.settle() if out.get("ok") else False
                made = [d for d, in replay.db.execute(select(TeachingDecision.id)
                                                      .order_by(TeachingDecision.created_at)).all()
                        if d not in before]
                said = [e for e in replay.db.execute(select(TeachingEvent).where(
                    TeachingEvent.seq > last_fact, TeachingEvent.kind.in_(teacher.ANSWERS))
                    .order_by(TeachingEvent.seq)).scalars()]
                titles = teacher._titles(replay.db, [e.instance_id for e in said])
                steps.append({"index": i, "move": move, "ok": out["ok"], "refused": out.get("refused"),
                              "reply": out.get("reply"), "waited": waited, "view": replay.view, "decisions": made,
                              "said": "; ".join(teacher.fact_words(e, titles) for e in said) or None,
                              **({"page": _page_words(replay.page)} if replay.page else {})})
                if not out["ok"]:
                    branch = _refused(i, move, here, out.get("refused"))
                    break
            for step in steps:
                step["decisions"] = [teacher.decision_detail(replay.db, d) for d in step["decisions"]]
            summary = (teacher.student_summary(replay.db, STUDENT) if replay.view.get("run_id") else None)
            progress = assessment.progress(replay.db, STUDENT) if replay.view.get("run_id") else None
            way = teacher_path.read(replay.db, STUDENT) if path else None
            inspected = inspect(replay.db) if inspect is not None else None
    finally:
        replay.close()
    out = {"planner": planner_kind, "script": script, **({"path": True, "way": way} if path else {}), "steps": steps, "summary": summary, "progress": progress,
           "moves": [s["move"] for s in steps if s["ok"]], "branch": branch}
    if inspect is not None:
        out["inspected"] = inspected
    return out

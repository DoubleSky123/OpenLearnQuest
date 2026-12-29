"""A Tutor Agent run: what is on screen, what a move does, what comes next.

One request = one transaction (doc 03.4, transaction A):
  1. the run must be the caller's; a request id seen before returns its stored
     response (a resend is never graded twice); the same id with other content
     is refused;
  2. the page's revision must be the run's (an old tab gets 409) and the answer
     must fit the instance on screen (else 422, nothing recorded);
  3. the help this instance has had is read from the facts BEFORE the answer is
     graded, so a fact can never claim help that came later;
  4. compare-and-set the revision, append the facts, move the screen, store the
     response as the request's receipt, commit. Nothing else writes the run, except
     a decision resolved after the response (decisions.resolve): it locks the run and
     runs only if the run is still where the decision was asked.

Who decides what comes next (TA5, doc 7): a policy proposes, the server checks and
executes. policies.RulePolicy is the baseline (a first plan = the reviewed opening
path, then the old Game Master's selection on this student's own record; inside the
tail scenario the lab's section 7 branches); a challenge is a fixed list
(ScriptPolicy). With TUTOR_AGENT_POLICY agent / agent_memory and TUTOR_AGENT_MODE=on
the model's planner proposes from the same candidates (decisions.py), never inside
this transaction: inside an item the move returns `pending` (HTTP 202) and the page
re-reads; between items the next item is asked for ahead and built when ready.
In shadow mode the rule runs and the agent's proposal is only logged.

Inside an item the teacher can offer a resource (accept / decline), put a side item
on screen inside the episode (a prediction on a new list: purpose probe; a smaller
task, the change on the diagram, naming the arrow: purpose guided), deliver a demo,
a hint or a video as help on the student's own item, or send them back to it (their
earlier picks shown). A side item is never a plan item and never a sample: a
prediction is `probe_answered` (diagnostic), a guided side task `repair_performed`
(guided). After the tail scenario is solved the student may explain why it works
(ta:tailWhy, purpose explain).

A challenge (TA4, doc 6.5) is a run whose list is assessment.challenge_plan's:
unseen items that could close one skill's gaps, one try each, no help. A delayed
retention check uses an item the rubric reserves (purpose `assessment`: no
feedback, no episode, never in the planner's context). After every request the
judgements are brought up to date (assessment.apply) in the same transaction.

A lesson (TA6.5) is a run of the regular game (plan "game", course.py): its
questions are the game's, and a practice or review question that closes writes the
game's record once (attempt, mastery, mistakes; never the XP total, the course's
misconception evidence or the old tutor's tables). Inside a lesson question Group A's
teaching is the game's own, moved to the server (baseline.py): every wrong answer the
step's hint, the first one the animation, the second what the answer does on this list,
the final hint at scaffold 4; the student chooses a newly unlocked question type
(advance / stay). Group B's fallback is the same rule. Any other run writes no course
data, and the old routes refuse a `ti_` id.

Group B on a lesson question (TA6.5 phase C, contract v2: `_decide_lesson`): a wrong
answer, "Show me a hint" or a typed question is a decision the model's planner answers
after the response, while the page waits (lesson_teacher.build: the question, the
student's answers, what each does when run, the help so far; never the answer). It
chooses how to teach (what their answer does, a question, a smaller example, the
animation, the step's hint, an offer, or a quiet try) and writes Mira's words, which
the server checks (guards.check_lesson, delivery.py) before they show. A move it may
not make, or words that fail a check, run Group A's move for the same moment (the
same line, never said twice in a row). The final hint stays the rule's in both groups.
After "I'll fix it myself" on a step, a wrong answer on it gets a quiet line and no call.

A student's first lesson opens with a warm-up (TA6.5 phase D, placement.py): two to
four of the starting-point lab's diagram questions, chosen by the lab's routing, the
same in every group, no model. Its questions are predictions (no marks, "Not sure" is
an answer), never lesson questions; "See an example first" and "Skip the warm-up" are
on its first screen, skip on each question too. Then the lesson's first screen comes
back and its first question is next.

A placement-first run (TA6.6 phase B, placement_first.py; TUTOR_AGENT_PLACEMENT=first)
finds a starting point before any unit: plan "placement", a few short questions chosen by
a versioned route (placement_engine.py), the same in every group, no model. It has no
focus, no course session and nothing to count: its end screen is `placed`, with why it
ended. A unit chosen on the map (intent "lesson") then turns this same run into that
unit's lesson, once, whether the questions are over or not.

The learning map (TA6.6 phase D, learning_path.py; TUTOR_AGENT_MAP=open) opens a lesson in
any of the five units: course.opening decides it, the lesson keeps that access, and nothing
else in the course is unlocked. `path` and `placement_profile` (phase C, placement_report.py)
only read. While any part of TA6.6 is on, opening something over unfinished work asks first
(`Unfinished`, 409) and closes only the run the student agreed to leave. What the map
suggested and what the student chose are kept with the lesson (`map` in run_started /
unit_chosen).
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import random
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...models.teaching import (LearnerProfile, LearningEvidence, MasteryAssessment, TeachingDecision,
                                TeachingEvent, TeachingInstance, TeachingRequest, TeachingRun)
from .. import adaptive_controller as lab
from .. import rand
from ..adaptive_lessons import TASKS as LAB_TASKS
from . import (assessment, assign, baseline, catalog, chain, course, decisions, follow_ups, grading, guards, learning_path, lesson_teacher,
               memory, next_record, next_rules, next_step, pathway, placement, placement_first, placement_report, projection, questions,
               receipts, runtime, solution, standing, tasks, tutoring)
from . import delivery, turns
from . import candidates as C
from . import events as ev
from . import items as ta_items
from . import placement_engine as engine
from .contracts import (DEFAULT_SCOPE, INTERRUPTING, LEFT, ActionRequest, AskRequest, CreateRun, PathAsk, ProfileShown,
                        SeenRequest, ShownRequest)
from .policies import (POLICIES, SCRIPT as _SCRIPT, Proposal, RulePolicy, entry_of, opening_left,  # noqa: F401
                       purpose_of)

log = logging.getLogger(__name__)

STATE_VERSION = 2               # 2 (TA5): plan, parent, teach, pending, turn, why, explain_ok
INTRA = 2                       # game items: the middle of the difficulty knob
SCRIPT = _SCRIPT                # the opening path (tests replace it)

# what each purpose allows: one try (a check, a prediction, a challenge) and help (practice only)
SINGLE_ATTEMPT = {"transfer", "diagnose", "probe", "challenge", "assessment", "explain"}
HELP_PURPOSES = {"practice", "review"}
# a prediction is recorded, never marked right or wrong; a retention check is not shown either
NO_FEEDBACK = {"diagnose", "probe", "assessment"}
# side items, put on screen inside a teaching step: never plan items, never samples
MEMBER_PURPOSES = {"probe", "guided", "explain"}
NO_EPISODE = NO_FEEDBACK | MEMBER_PURPOSES
PURPOSE_ACTION = {"transfer": "transfer", "probe": "probe", "diagnose": "diagnose", "challenge": "challenge",
                  "assessment": "assess"}

ALLOWED = {
    "welcome": {"start"},
    # reveal = open the final hint (a lesson question at scaffold 4); animate = the game's
    # animation button (a lesson question); solution = the whole exercise worked out (Group B)
    "task": {"submit", "help", "accept", "decline", "skip", "pause", "reveal", "animate", "solution"},
    # advance / stay = the student's choice when a question type was unlocked (a lesson)
    # instead = the other way on beside what Mira suggests next (TA6.6 E)
    "result": {"next", "explain", "pause", "advance", "stay", "instead"},
    "help": {"continue", "decline", "pause"},
    "paused": {"resume"},
    "summary": {"finish"},
    "placed": set(),                 # a starting point was looked for: the next move is a unit on the map
    "ended": set(),
}
NEEDS_INSTANCE = {"submit", "help", "accept", "decline", "skip", "reveal", "animate", "solution"}
PARENT_KEYS = ("screen", "instance", "progress", "result", "offer", "declined", "last_target", "message", "help",
               "why")

SAY = {
    "welcome": "A short practice plan on linked lists. Every answer is checked on the server, so take your time.",
    "right_more": "Right. On to the next part.",
    "right_done": "Done.",
    "wrong": "Not this one. Try again, or ask for a hint.",
    "wrong_offer": "Still not it. Would a hint help? You can also keep going on your own.",
    "declined": "OK. Keep going on your own; ask whenever you want a hint.",
    "recorded": "Your answer is saved.",
    "check_right": "Right, on your own.",
    "check_wrong": "Not this time. This one was a check without hints, so we move on.",
    "skipped": "Skipped. This kind of exercise can come back later.",
    "paused": "Paused. Your place is saved.",
    "summary": "That is the end of this plan.",
    "ended": "This plan is finished.",
    "lesson_summary": "That is the end of this lesson.",       # a unit's lesson is not a "plan" to the student
    "lesson_ended": "This lesson is finished.",
    "starting_closed": "These questions are closed. Your answers are saved.",
}

HOW = {
    "independent": "on your own, first try.",
    "corrected": "on your own, after another try.",
    "assisted": "with help.",
    "missed": "not yet on your own.",
    "skipped": "not finished.",
    "recorded": "your prediction is saved.",
    "saved": "your answer is saved.",
}

# The lab's own demos, for the tail blank: what the student's last wrong pick does.
LAB_PICK_DEMO = {("tail", "curr"): "moveDemo", ("tail", "head"): "headMoveDemo"}
OFFER_KIND = {"ask": "trace", "repair": "trace", "demonstrate": "demo", "explain": "hint", "video": "video"}
# What a milestone says, by what the rubric checked (assessment.judge_*): a skill needs
# several kinds of exercise; an operation needs every step on a first try and the whole
# operation once (one full fill-in can do both); a scope, every skill and operation in it.
MILESTONE_SAY = {
    # a skill's name is a noun phrase ("A variable versus a link"): it stands on its own
    "verified": "Checked: {name}. You got it right on your own, in different kinds of exercises.",
    "verified_operation": "Checked: every step of {name} on your own, first try, and the whole operation once.",
    "verified_scope": "Checked: every skill and operation in {name}.",
    "retained": "{name}: still right on your own, a week or more after it was checked.",
    "needs_check": "{name}: something since the check says it is worth checking again.",
}


class Conflict(Exception):
    """409: the page is out of date, or the run has ended."""


class Raced(Conflict):
    """Opening a plan: another request changed the active plan between our read and our
    write (two tabs, a double click, React's development double mount resending the same
    request). `open_run` reads again once; a second race is a plain 409."""


class Asked(Conflict):
    """409 with something to choose: `body` is for the page. Nothing was changed."""

    def __init__(self, body: dict):
        super().__init__(body["detail"])
        self.body = body


class Unfinished(Asked):
    """Opening this would close work under way (learning_path.leaving): the page asks, and
    sends the answer."""


class Changed(Asked):
    """The exercise a unit was to open with is not to be had any more (pathway.Gone): what
    there is now comes with it."""


class Invalid(Exception):
    """422: a move or answer that does not fit what is on screen. Nothing recorded."""


class NotFound(Exception):
    """404: no such run for this student (never says whose it is)."""


def policy_for(run: TeachingRun):
    """Who decides when the rule decides: a challenge's fixed list, else the rule."""
    return POLICIES["script"] if (run.state or {}).get("plan") == "fixed" else POLICIES["rule"]


# ── state ──────────────────────────────────────────────────────────────────────

def initial_state(script=None, plan: str = "opening") -> dict:
    if script is None:
        script = list(SCRIPT) if plan == "opening" else []
    return {"v": STATE_VERSION, "screen": "welcome", "plan": plan, "script": list(script), "step": 0,
            "instance": None, "prepared": None, "progress": _fresh_progress(), "result": None,
            "offer": None, "help": None, "declined": False, "paused_from": None, "finished": [],
            "message": "welcome", "last_target": None, "episode": None, "parent": None, "parent_key": None,
            "teach": None, "pending": None, "turn": {"key": "welcome", "rev": 0}, "why": None, "explain_ok": False,
            "game": None, "effect": None, "unlock": None, "unlock_asked": {}}


def _fresh_progress() -> dict:
    return {"solved": {}, "attempts": {}, "wrong": {}, "helps": [], "last_lab_choice": None, "picks": []}


def _teach(st: dict) -> dict:
    """The teaching state of the open episode (lab section 7: asked, helped, ...)."""
    if not st.get("teach"):
        st["teach"] = {"accepted": False, "asked": 0, "q1": None, "helped": [], "after_help": 0,
                       "member_wrong": 0, "last_demo": None, "choice": None, "tags": []}
    return st["teach"]


def _member(st: dict, inst: TeachingInstance | None) -> bool:
    return bool(st.get("parent")) and inst is not None and inst.purpose in MEMBER_PURPOSES


def _lesson_item(st: dict, inst: TeachingInstance | None) -> bool:
    """One of a lesson's own questions (the game's), not a side item inside a teaching step."""
    return (st.get("plan") == "game" and inst is not None and inst.item_key.startswith("op:")
            and not _member(st, inst))


def _placing(run: TeachingRun | None) -> bool:
    """A placement-first run: finding a starting point, no unit chosen yet."""
    return run is not None and (run.state or {}).get("plan") == placement_first.PLAN


def _placement_question(st: dict, inst: TeachingInstance | None) -> bool:
    """One of the questions of a placement-first run."""
    return st.get("plan") == placement_first.PLAN and inst is not None and inst.purpose == "diagnose"


def _game_item(st: dict, inst: TeachingInstance | None) -> bool:
    """A lesson's practice or review question: the game's own teaching applies (Group A)."""
    return _lesson_item(st, inst) and inst.purpose in HELP_PURPOSES


def actions(state: dict, inst: TeachingInstance | None) -> list[str]:
    screen = state["screen"]
    acts = set(ALLOWED.get(screen, set()))
    if state.get("plan") == placement_first.PLAN:    # finding a starting point
        if not placement_first.usable(state.get("attempt")):
            return []                                # its questions are gone from this server: only a new one opens
        if screen == "welcome":
            acts |= {"help", "skip"}                 # see an example first, or choose a unit instead
        elif screen == "task":
            acts.add("finish")                       # "End the questions": the answers so far are kept
    if screen == "welcome" and placement.running(state):
        acts |= {"help", "skip"}                     # the warm-up: see an example first, or skip it
    if state.get("unlock") or not (state.get("next") or {}).get("other") or not runtime.path_on():
        acts.discard("instead")                      # nothing else on offer, or a choice to make first
    if screen == "task":
        if not state.get("offer"):
            acts.discard("accept")
        if _member(state, inst):
            acts -= {"help", "skip", "accept"}          # decline = "I'll fix it myself" / "never mind"
        else:
            if not state.get("offer"):
                acts.discard("decline")
            if inst is None or inst.purpose not in HELP_PURPOSES:
                acts.discard("help")
        if not _game_item(state, inst):
            acts -= {"reveal", "animate"}
        elif not (state.get("game") or {}).get("final_ready"):
            acts.discard("reveal")
        if not _game_item(state, inst) or not (state.get("game") or {}).get("solution_ready"):
            acts.discard("solution")
    elif screen == "result":
        if not state.get("explain_ok"):
            acts.discard("explain")
        if state.get("unlock"):
            acts.discard("next")                         # the student chooses first, as in the game
        else:
            acts -= {"advance", "stay"}
    elif screen == "help":
        if not (state.get("help") or {}).get("teach"):
            acts.discard("decline")
    return sorted(acts)


def _planned(state: dict) -> int:
    if state.get("plan") in (None, "opening", "fixed"):
        return len(state.get("script") or [])
    if state.get("plan") == "game":
        return course.MAX_ITEMS                       # a lesson ends after the game's session length
    if state.get("plan") == placement_first.PLAN:     # at most: it usually ends sooner
        at = state.get("attempt")
        return engine.most(placement_first.files(at)[0]) if placement_first.usable(at) else len(at["log"])
    return C.SESSION_LEN


def done_count(state: dict) -> int:
    """Items behind the student in this run: the plan's list, or a placement's questions."""
    if state.get("plan") == placement_first.PLAN:
        return len(state["attempt"]["log"])
    return len(state.get("finished") or [])


def _text(state: dict, key: str | None) -> str | None:
    if not key:
        return None
    if key in SAY:
        return SAY[key]
    line = turns.LINES.get(key)
    if not line or not line[1]:
        return None
    back = "line 4" if state.get("parent_key") == "lab:tail" else "your exercise"
    return line[1].format(back_line=back)


def _say(m: "Move", key: str | None, **kw) -> None:
    """What the screen's message and the teacher's turn say now (the same reviewed line)."""
    m.state["message"] = key
    if key is None:
        m.state["turn"] = None
    else:
        turns.set_turn(m.state, key, m.facts.revision, **kw)


# ── the public view (an allow-list: nothing private is ever copied in) ────────

def view(db: Session, run: TeachingRun, state: dict | None = None) -> dict:
    state = state if state is not None else run.state
    screen = state["screen"]
    inst = db.get(TeachingInstance, state["instance"]) if state.get("instance") else None
    out = {
        "run_id": run.id, "revision": run.revision, "status": run.status, "screen": screen,
        "actions": actions(state, inst),
        "message": _text(state, state.get("message")),
        "progress": {"done": done_count(state), "planned": _planned(state)},
    }
    if inst is not None and screen in ("task", "result", "help"):
        task = tasks.view(inst.public_payload, state.get("progress"))
        task.update(instance_id=inst.id, purpose=inst.purpose)
        # the wrong picks on the step on screen: a wrong blank on line 2 is no earlier try at
        # line 3, nor a wrong line an earlier try at its fix
        step = grading.open_target(inst.private_grading, state.get("progress"))
        earlier = [p for p in (state.get("progress") or {}).get("picks") or []
                   if p.get("outcome") == "wrong" and step is not None and p.get("target") == step]
        if earlier and inst.purpose not in NO_FEEDBACK:
            task["earlier"] = [{"target": p["target"], "choice": p["choice"]} for p in earlier]
        if (screen == "result" and task.get("kind") == "find_bug" and task.get("phase") == "done"
                and _lesson_item(state, inst)):
            # the game's "Why was this a bug?" once it is fixed: the answer is on the board by now
            task["explanation"] = (inst.private_grading.get("question") or {}).get("bug_explanation")
        out["task"] = task
    if state.get("parent") and screen in ("task", "help"):
        out["side"] = {"of": state["parent"].get("title")}
    if state.get("result") and screen in ("task", "result"):
        out["result"] = copy.deepcopy(state["result"])
    if state.get("offer") and screen == "task":
        out["offer"] = {"help": state["offer"].get("help")}
    if state.get("help") and screen == "help":
        out["help"] = {k: copy.deepcopy(v) for k, v in state["help"].items() if k != "teach"}
    game = state.get("game") or {}
    if screen == "task" and game.get("final_ready") and _game_item(state, inst):
        final = {"available": True}           # the answer itself only once the student opened it, for this step
        shown_for = game.get("final") or {}
        if shown_for.get("target") == grading.open_target(inst.private_grading, state.get("progress")):
            final.update({k: shown_for.get(k) for k in ("step", "label", "answer", "why", "help_id")})
        out["final_hint"] = final
    worked = _solution_view(state, inst, out["actions"])
    if worked is not None:
        out["solution"] = worked
    if screen in ("task", "result") and _game_item(state, inst) and _mira(run):      # empty before anything was said
        out["thread"] = tutoring.thread(tutoring.talk_of(game), game.get("said") or [], (state.get("turn") or {}).get("rev"))
    effect = state.get("effect")
    if effect and effect.get("rev") == run.revision and screen in ("task", "help"):
        out["effect"] = {k: effect.get(k) for k in ("kind", "help_id", "operation")}
    mine = pathway.activity((inst.private_grading or {}).get("path")) if inst is not None and screen in ("task", "result") else None
    if mine and not state.get("parent"):          # a question Mira put in: what it is, and its rules
        out["activity"] = mine
    nxt = state.get("next")
    if nxt and screen == "result" and not state.get("unlock") and run.status == "active" and runtime.path_on():
        out["advice"] = _advice(db, run, state, nxt)
        if not out["advice"].get("instead"):            # no other way on, or none that still holds
            out["actions"] = [a for a in out["actions"] if a != "instead"]
    if state.get("unlock") and screen == "result":
        u = state["unlock"]
        out["unlock"] = {"operation": u["operation"], "from": baseline.TYPE_NAME.get(u["active"]),
                         "to": baseline.TYPE_NAME.get(u["ceiling"]), "fresh": u["fresh"]}
    if state.get("pending") and run.status == "active":
        out["pending"] = {"retry_after_ms": decisions.RETRY_AFTER_MS}
        if state["pending"].get("lesson"):          # Mira writes her own line: the page waits longer
            out["pending"]["wait_ms"] = decisions.wait_ms(state["pending"])
            out["pending"]["about"] = state["pending"].get("trigger")   # wrong_answer / help / question
    if screen in ("summary", "ended"):
        out["summary"] = [{k: f.get(k) for k in ("title", "item_key", "purpose", "how", "how_text", "attempts", "helps",
                                                    "retried")}
                          for f in state.get("finished") or []]
    if screen == "summary" and state.get("plan") == "game" and runtime.path_on():
        out["outcomes"] = dict(pathway.outcomes(db, run, state), suggested=_suggested(db, run))
    if _lesson_item(state, inst) and screen in ("task", "result"):
        # a lesson's question says why it comes now as the game does: its banner (none for practice)
        kind = (inst.private_grading.get("course") or {}).get("purpose")
        if kind in baseline.BANNER:
            out["banner"] = {"kind": kind, "text": baseline.BANNER[kind]}
    else:
        why = turns.why(state.get("why")) if screen in ("task", "result") and inst is not None else None
        if why and not state.get("parent"):
            out["why"] = why
    turn = turns.compose(_turn_now(db, run, state, inst), out)
    if turn is not None:
        out["teacher_turn"] = turn
    ms = milestones(db, run)
    if ms:
        out["milestones"] = ms
    if state.get("plan") == "game" and run.focus:
        out["lesson"] = course.lesson_view(db, run)
    pl = state.get("placement")
    if pl and (pl.get("status") == "running" or screen == "welcome"):
        out["placement"] = {"status": pl["status"], "asked": len(pl.get("answers") or {}), "most": placement.MOST,
                            "labels": placement.labels(pl["status"], out["actions"])}
    if state.get("plan") == placement_first.PLAN:
        out["placement"] = placement_first.view(state, out["actions"])
    return out


def _solution_view(state: dict, inst: TeachingInstance | None, acts: list[str]) -> dict | None:
    """The whole solution's card: that it can be opened, and once it was opened, what is in it, on
    every page until the exercise is left (a refresh and a return included)."""
    if not _game_item(state, inst) or state["screen"] not in ("task", "result"):
        return None
    opened = (state.get("game") or {}).get("solution")
    if opened:
        return {"available": True, "opened": True, **{k: copy.deepcopy(opened.get(k)) for k in SOLUTION_SHOWN}}
    return {"available": True, "opened": False} if "solution" in acts else None


SOLUTION_SHOWN = ("title", "type", "start", "end", "steps", "yours", "bug", "extra", "other_orders", "idea", "help_id")


def _subject_name(subject: str) -> str:
    if subject.startswith("op:"):
        return baseline.op_title(subject[3:])
    if subject.startswith("scope:"):
        sc = (assessment.rubric().get("scopes") or {}).get(subject[6:]) or {}
        return sc.get("say") or "the basics"
    return next_rules.skill_words(subject)["name"] if subject in catalog.kcs() else subject      # as the profile and the map call it


def _exercises(db: Session, accepted_ids: list[str]) -> int:
    """How many exercises a judgement's accepted evidence came from: its evidence rows
    (one per step or skill, several from one fill-in) and whole-operation passes
    (`instance:<id>`), counted by the instance they were answered on."""
    inst = {i.split(":", 1)[1] for i in accepted_ids if i.startswith("instance:")}
    rows = [i for i in accepted_ids if not i.startswith("instance:")]
    if rows:
        inst |= set(db.execute(select(LearningEvidence.instance_id).where(LearningEvidence.id.in_(rows))).scalars())
    inst.discard(None)
    return len(inst)


def milestones(db: Session, run: TeachingRun) -> list[dict]:
    """Judgements worth telling the student once (UI doc 5: a skill checked, still
    there a week later, worth checking again), until the page says it showed them.
    Only a subject's current conclusion (TA6.5 section 8): a judgement a later one
    replaced is never shown, seen or not ("checked", then "worth checking again"
    before the page showed the first: only the second), and that is decided before
    the last three are kept. One recorded by an older version of the judge is told only
    if the record, read as it is read now, still says so."""
    evs = list(db.execute(select(TeachingEvent).where(
        TeachingEvent.user_id == run.user_id, TeachingEvent.module_id == run.module_id,
        TeachingEvent.scope == run.scope, TeachingEvent.kind.in_(("assessment_recorded", "milestone_seen")))
        .order_by(TeachingEvent.seq)).scalars())
    seen = {e.payload.get("event_id") for e in evs if e.kind == "milestone_seen"}
    current = {(e.payload or {}).get("subject"): e.id for e in evs if e.kind == "assessment_recorded"}
    last_ret: dict[str, str | None] = {}
    now = None
    out = []
    for e in evs:
        if e.kind != "assessment_recorded":
            continue
        p = e.payload or {}
        subj = p.get("subject") or ""
        ret = (p.get("retention") or {}).get("status")
        typ = None
        if p.get("result") == "verified" and p.get("previous") != "verified":
            typ = "verified"
        elif p.get("result") == "needs_check" and p.get("previous") == "verified":
            typ = "needs_check"
        elif ret == "retained" and last_ret.get(subj) != "retained":
            typ = "retained"
        last_ret[subj] = ret
        if typ is None or e.id in seen or current.get(subj) != e.id:
            continue
        if p.get("validator_version", assessment.VERSION) != assessment.VERSION:
            now = now or assessment.current(db, run.user_id, module_id=run.module_id, scope=run.scope)["judgements"]
            if (now.get(subj) or {}).get("result") != p.get("result"):
                continue
        name = _subject_name(subj)
        ids = db.execute(select(MasteryAssessment.accepted_ids).where(MasteryAssessment.event_id == e.id)).scalar()
        n = _exercises(db, ids or [])
        say = MILESTONE_SAY.get(f"{typ}_{p.get('kind')}") or MILESTONE_SAY[typ]
        out.append({"event_id": e.id, "type": typ, "scope": subj, "kind": p.get("kind"), "name": name,
                    "status": p.get("result"), "issued_at": e.occurred_at.isoformat() if e.occurred_at else None,
                    "says": say.format(name=name),
                    "evidence_summary": (f"From {n} exercise{'s' if n != 1 else ''} done on your own, first try."
                                         if n else None),
                    "allowed_action": "challenge" if typ == "needs_check" and subj.startswith("KC") else None})
    return out[-3:]


# ── requests: receipts and digests ─────────────────────────────────────────────

def digest_of(path: str, body: dict) -> str:
    # these came with TA6.6 (phases D and E): a request without them keeps the digest it had before
    data = {k: v for k, v in body.items()
            if k != "request_id" and not (k in ("leaving", "receipt", "choice", "card") and v is None)}
    raw = json.dumps({"path": path, "body": data}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def _receipt(db: Session, user_id: str, request_id: str) -> TeachingRequest | None:
    return db.execute(select(TeachingRequest).where(TeachingRequest.user_id == user_id,
                                                    TeachingRequest.request_id == request_id)).scalar_one_or_none()


def _replay(db: Session, rec: TeachingRequest, digest: str, run_id: str | None = None) -> dict:
    if rec.digest != digest or (run_id is not None and rec.run_id != run_id):
        raise Invalid("This request id was already used for a different request.")
    out = copy.deepcopy(rec.response)
    run = db.get(TeachingRun, rec.run_id) if rec.run_id else None
    out["replayed"] = True
    out["current_revision"] = run.revision if run is not None else None
    return out


def _store(db: Session, run: TeachingRun, user_id: str, request_id: str, digest: str, response: dict) -> None:
    db.add(TeachingRequest(user_id=user_id, scope=run.scope, run_id=run.id, request_id=request_id, digest=digest,
                           accepted_revision=run.revision, response=response, created_at=ev.now()))


# ── reading ────────────────────────────────────────────────────────────────────

def active_run(db: Session, user_id: str, module_id: str = "singly", scope: str = DEFAULT_SCOPE) -> TeachingRun | None:
    return db.execute(select(TeachingRun).where(TeachingRun.user_id == user_id, TeachingRun.module_id == module_id,
                                                TeachingRun.scope == scope, TeachingRun.active_slot == "1")
                      ).scalar_one_or_none()


def owned_run(db: Session, user_id: str, run_id: str) -> TeachingRun:
    run = db.get(TeachingRun, run_id) if isinstance(run_id, str) and len(run_id) <= 40 else None
    if run is None or run.user_id != user_id:
        raise NotFound()
    return run


# ── opening a run ──────────────────────────────────────────────────────────────

def _plan_for(db: Session, user_id: str, module_id: str, scope: str, assigned: str) -> str:
    """A new practice run's plan: the agent's own (mode on, an agent policy), else the
    reviewed opening path until every item of it was closed once, then the rule's
    adaptive plan."""
    if assigned in ("agent", "agent_memory") and runtime.mode() == "on":
        return "agent"
    snap = decisions.snapshot(db, SimpleNamespace(user_id=user_id, module_id=module_id, scope=scope), {})
    done = {c["item_key"] for c in snap.closed if c.get("how") != "skipped"}
    return "opening" if any(entry_of(e)[0] not in done for e in SCRIPT) else "adaptive"


def _end_reason(body: CreateRun, current: TeachingRun, switching: bool) -> str:
    """Why opening a plan ends the active one: an old practice plan moved into the
    game (migrated), another unit or skill (restart / challenge), start over. A yes to closing
    it (`leaving`) comes with `restart`: a check opened that way is still a check."""
    if not switching or (body.restart and not (body.leaving and body.intent == "challenge")):
        return "restart"
    if body.intent == "lesson":
        return "migrated" if not (current.objective or "").startswith("lesson:") else "restart"
    if body.intent == "placement":                    # an old practice plan, or questions this server no longer has
        return "restart" if (current.objective or "").startswith(("lesson:", "challenge:")) else "migrated"
    return "challenge"


def open_run(db: Session, user_id: str, body: CreateRun) -> dict:
    """Resume the active run, or (restart, a challenge of another skill, or none
    active) start a new one. Exposure is never reset: an item seen in an earlier run
    is not new. Resuming judges again with the clock (a check can lapse with time),
    and finishes a decision that was left waiting past its deadline with the rule.

    Two opens at once: the one that loses the race to end the old plan (or to recover
    a decision left waiting) starts over from a fresh read, where it answers like a
    resend of the winner (the same request id: its stored response) or resumes the
    plan the winner opened. Found in the lesson walk: a unit card opened after a
    finished lesson showed "This plan just changed" (the development double mount).

    So does one that was refused from a mixed read: the plan as it stood before the winner, the
    learning map as it is after it. That read as "This suggestion has changed" in the second of two
    tabs. Told by the plan having moved meanwhile; a refusal from one state is the answer."""
    before = _stands_at(db, user_id, body.module_id)
    try:
        return _open_run(db, user_id, body)
    except Conflict as e:
        if not isinstance(e, Raced) and _stands_at(db, user_id, body.module_id) == before:
            raise
        db.rollback()
        return _open_run(db, user_id, body)


def _stands_at(db: Session, user_id: str, module_id: str) -> tuple:
    """The learner's active run and its revision, read now."""
    row = db.execute(select(TeachingRun.id, TeachingRun.revision).where(
        TeachingRun.user_id == user_id, TeachingRun.module_id == module_id, TeachingRun.scope == DEFAULT_SCOPE,
        TeachingRun.status == "active")).first()
    return tuple(row) if row else ()


def _open_run(db: Session, user_id: str, body: CreateRun) -> dict:
    digest = digest_of("runs", body.model_dump(mode="json"))
    rec = _receipt(db, user_id, body.request_id)
    if rec is not None:
        return _replay(db, rec, digest)
    scope = DEFAULT_SCOPE
    current = active_run(db, user_id, body.module_id, scope)
    if body.leaving is not None and (current is None or learning_path.named(current) != body.leaving):
        body = body.model_copy(update={"restart": False})       # the work they agreed to leave is over already
    objective, script, unit, wish, again = "singly_basics", None, None, None, False
    access = first = None
    went_on = False
    # a lesson whose unit is done, with no question open: there is nothing in it to go back to
    ended = current is not None and learning_path.over(current, course.mastery(db, current))
    # a placement-first run whose questions or rules this server no longer has: it can only close
    gone = _placing(current) and not placement_first.usable(current.state.get("attempt"))
    if body.intent == "challenge":
        if body.goal not in assessment.rubric()["skills"]:
            raise Invalid("Say which skill to check.")
        objective = f"challenge:{body.goal}"
    elif body.intent == "lesson":                   # a unit card of the regular game (TA6.5)
        op = body.focus.operation if body.focus else None
        unit, access = course.opening(db, user_id, body.module_id, op, None if body.restart else current)
        if unit is None:
            if runtime.map_open():                   # every unit is open: this is none of them
                raise Invalid(learning_path.UNKNOWN_UNIT)
            raise Conflict("This unit is not open yet.")
        objective = f"lesson:{unit.id}"
        went_on = body.choice == "move_on" and _suggested_leaving(current, unit)     # Mira's own word, from its result
        if not went_on:
            _ask_before_leaving(db, body, current, objective, "unit", unit)
        first = _first_question(db, user_id, body, scope, None if ended else current, unit)
        if _placing(current) and not gone:           # the unit was chosen: the same run goes on as its lesson
            return _begin_unit(db, user_id, body, digest, current, unit, access, first)
    elif body.intent == "placement":                # a starting point before any unit (TA6.6 B)
        objective = placement_first.PLAN
        wish = _wished(body)
        again = _may_place(db, user_id, body, scope, current)
    # a lesson whose last question closed (its summary is up) is over: a unit card opens a new one.
    # Finding a starting point leaves any plan on its summary, and an attempt that may be done again
    over = again or went_on or (ended and (current.objective != objective or bool(body.choice))) or (
        current is not None and current.screen == "summary"
                                and (body.intent == "placement" or (current.state or {}).get("plan") == "game"))
    unseen = first is not None and current is not None and current.screen == "welcome"      # nothing was asked in it yet
    switching = (body.intent in ("challenge", "lesson", "placement")
                 and (current is None or current.objective != objective or over or gone or unseen))
    if current is not None and not body.restart and not switching:
        if decisions.orphaned((current.state or {}).get("pending")):
            _recover(db, current, body.request_id, digest)
        if wish is not None and wish != current.state["attempt"].get("preferred"):
            _wish(db, current, wish, body.request_id, digest)
        _project(db, ev.Facts(db, current, current.revision, request_id=body.request_id, digest=digest))
        response = view(db, current)
        _store(db, current, user_id, body.request_id, digest, response)
        return _commit(db, user_id, body.request_id, digest, response)
    assigned = assign.resolve(db, user_id, body.module_id, scope)     # before anything the groups do differently
    plan, past, chosen = "fixed", [], None
    if body.intent == "lesson":
        plan = "game"
        past = placement_first.history(db, user_id, body.module_id, scope)
        chosen = _chosen(db, user_id, body, scope, current, unit, access, past)     # the map as it stands, before anything closes
    elif body.intent == "placement":
        plan = placement_first.PLAN
    elif body.intent == "challenge":
        found = assessment.challenge_plan(db, user_id, body.goal, module_id=body.module_id, scope=scope)
        if not found["items"]:
            raise Conflict(found["say"])
        _ask_before_leaving(db, body, current, objective, "check")
        script = [{"item": x["item_key"], "purpose": x["purpose"], "target": x.get("target"),
                   "intra": x.get("intra"), "seed": x.get("seed")} for x in found["items"]]
    else:                                           # an old practice plan: no page of the learner's opens one now
        _ask_before_leaving(db, body, current, objective, "practice")
        plan = _plan_for(db, user_id, body.module_id, scope, assigned.policy)
    restart_of = None
    if current is not None:
        new_rev = current.revision + 1
        if not _bump(db, current, current.revision, new_rev):
            raise Raced("This plan just changed. Reload and try again.")
        state = copy.deepcopy(current.state)
        facts = ev.Facts(db, current, new_rev, request_id=body.request_id, digest=digest)
        _end(db, facts, current, state, reason="finished" if over else _end_reason(body, current, switching))
        db.flush()                     # the old run leaves the active slot before the new one takes it
        restart_of = current.id
    state0 = initial_state(script, plan)
    if unit is not None:                            # a lesson opens on its unit, as the path shows it
        warm = placement.due(db, user_id, body.module_id, scope)
        if warm is not None:                        # the first lesson: the warm-up comes first (placement.py)
            state0.update(message=None, placement=warm)
            turns.set_turn(state0, "placement_welcome", 0, text=f"{unit.big_idea} {placement.WARM_UP}",
                           title=baseline.lesson_welcome(unit)[0])
        else:
            _lesson_welcome(db, user_id, body.module_id, scope, assigned.policy, state0, unit, 0)
    elif body.intent == "placement":                # the last attempt, when it was cut off, else a new one
        at = placement_first.opening(placement_first.history(db, user_id, body.module_id, scope), wish,
                                     placement_first.watched(db, user_id, body.module_id, scope))
        state0.update(message=None, attempt=at)
        _placement_welcome(state0, 0)
    run = TeachingRun(id=ev.new_id("tr"), user_id=user_id, module_id=body.module_id, scope=scope,
                      objective=objective, assigned_policy=assigned.policy,
                      policy_version=decisions.POLICY_VERSION, revision=0,
                      screen="welcome", state=state0, status="active", active_slot="1",
                      started_at=ev.now(), updated_at=ev.now())
    if unit is not None:
        run.focus = course.focus_of(body.focus.operation, unit, access)
        run.course_session_id = course.open_session(db, user_id, body.module_id).id
    db.add(run)
    try:
        db.flush()
    except IntegrityError:             # another tab opened one first: open_run starts over and finds it
        raise Raced("This plan just changed. Reload and try again.") from None
    facts = ev.Facts(db, run, 0, request_id=body.request_id, digest=digest)
    if first is not None:
        run.state = {**run.state, "activity": first}
    facts.add("run_started", {"policy": policy_for(run).name, "assigned_policy": run.assigned_policy,
                              "assignment": {"id": assigned.id, "source": assigned.source,
                                             "since": assigned.assigned_at.isoformat()},
                              "objective": objective, "script": run.state["script"], "plan": plan,
                              "focus": run.focus, "course_session_id": run.course_session_id,
                              "mode": decisions.mode_for(run), "policy_version": decisions.POLICY_VERSION,
                              "bank_version": tasks.BANK_VERSION, "state_version": STATE_VERSION,
                              "restart_of": restart_of, **_attempt_started(run.state),
                              **({"map": chosen} if chosen else {})})
    _end_cut_off(facts, past)
    warming = placement.running(run.state)
    if (first is not None or decisions.mode_for(run) == "agent") and not warming:
        m = Move(db, run, copy.deepcopy(run.state), None, facts, None)
        if first is not None:                       # opened for one exercise: it is on screen at once
            _open_with(m, unit)
            _save(m)
        else:                                       # the first item, asked ahead
            _request_between(m, "start")
            run.state = m.state
    _project(db, facts)
    response = view(db, run)
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


# ── a placement-first run opens, and becomes a lesson (placement_first.py) ─────

def _ask_before_leaving(db: Session, body: CreateRun, current: TeachingRun | None, objective: str, to: str, unit=None) -> None:
    """Opening `objective` would close `current`. When work is under way in it the student is
    asked first: a 409 that changes nothing. Their yes names this run and what it is now
    (`leaving`); a bare `restart` starts the same thing over and is no yes to anything else.
    While any part of TA6.6 is on: TA6.5's own page closes the work, as it always did."""
    if not runtime.ta66() or current is None or current.objective == objective or (body.restart and body.leaving):
        return
    way = learning_path.under_way(current, course.mastery(db, current))
    if way is not None:
        raise Unfinished(learning_path.leaving(way, learning_path.named(current), to, unit, open_map=runtime.map_open()))


def _chosen(db: Session, user_id: str, body: CreateRun, scope: str, current: TeachingRun | None, unit, access: str,
            past: list[dict] | None = None) -> dict | None:
    """What this lesson's record keeps of the map it is opened from (None: TA6.5's page)."""
    if not runtime.ta66():
        return None
    past = placement_first.history(db, user_id, body.module_id, scope) if past is None else past
    page = receipts.read(body.receipt, receipts.MAP, user_id=user_id, module_id=body.module_id, scope=scope)
    if page is not None and not _still_on_record(db, user_id, body.module_id, scope, page, page.says["suggestion"], past):
        page = None
    out = learning_path.chosen(_here(db, user_id, body.module_id, scope, current, past=past), unit, access, page,
                               sent=body.receipt is not None)
    return {**out, "choice": body.choice, "card": body.card} if runtime.path_on() else out


def _still_on_record(db: Session, user_id: str, module_id: str, scope: str, page: receipts.Receipt, about: dict | None,
                     past: list[dict]) -> bool:
    """Is a page's receipt about the record this learner has now? Not after a test account was
    cleared: the facts it was made from, or the attempt it is `about`, are gone. A suggestion made
    from lessons alone names no attempt."""
    return (page.as_of_seq <= ev.last_seq(db, user_id, module_id, scope)
            and (not (about or {}).get("attempt") or any(a["id"] == about["attempt"] for a in past)))


def _end_cut_off(facts: ev.Facts, past: list[dict]) -> None:
    """A lesson opens in a run of its own while the questions about a starting point were cut
    off (another plan, a reassignment). Choosing a unit ends them, as it does while they are on
    screen: they are never gone on with after a lesson, or answers from before and after the
    teaching would read as one attempt. Its outcome is written in the lesson's run and names
    the attempt. One without an answer has nothing to end and can still be begun."""
    last = past[-1] if past else None
    if (last is None or last["status"] != placement_first.INTERRUPTED or not placement_first.usable(last)
            or not any(engine.given(e) for e in last["log"])):
        return
    rules, bank = placement_first.files(last)
    run = facts.run
    barred = frozenset(ev.withdrawn(facts.db, run.user_id, run.module_id, run.scope).values())
    out = engine.outcome(rules, bank, last["log"], engine.by_learner(last["log"], unit=True), barred=barred)
    facts.add("placement_ended", {**placement_first.tags(last), **placement_first.versions(last), **out,
                                  "examples": list(last["examples"]), "preferred": last["preferred"]})


def _wished(body: CreateRun) -> dict | None:
    """The unit card the student came from: a wish kept with the attempt, open or not."""
    if body.focus is None:
        return None
    wish = placement_first.preferred_of(body.focus.operation)
    if wish is None:
        raise Invalid(learning_path.UNKNOWN_UNIT)
    return wish


def _may_place(db: Session, user_id: str, body: CreateRun, scope: str, current: TeachingRun | None) -> bool:
    """May "Find your starting point" open now? Checked before anything is ended: a refusal
    (409) writes nothing. One under way goes on, whatever the switch says by now. True: the
    active run's own attempt is over and may be done again (nothing was answered in it)."""
    mine = current.state["attempt"] if _placing(current) else None
    going_on = mine is not None and placement_first.usable(mine) and not body.restart
    if going_on and mine["status"] == placement_first.RUNNING:
        return False
    past = placement_first.history(db, user_id, body.module_id, scope)
    begin = runtime.placement_first() and placement_first.may_begin(past)
    if going_on:                                      # its end screen: stay there, unless it may be done again
        return begin
    if not begin:
        raise Conflict(placement_first.DONE if runtime.placement_first() else placement_first.CLOSED)
    _ask_before_leaving(db, body, current, placement_first.PLAN, "placement")
    return False


def _attempt_started(state: dict) -> dict:
    """What a placement-first run says of its attempt when it opens: the versions it keeps,
    how many answers it goes on from (None: a new attempt), and the examples watched before."""
    if state.get("plan") != placement_first.PLAN:
        return {}
    at = state["attempt"]
    return {"placement": {**placement_first.versions(at), "attempt": at["id"], "picked_up": at["picked_up"],
                          "preferred": at["preferred"], "examples": list(at["examples"])}}


def _wish(db: Session, run: TeachingRun, wish: dict, request_id: str, digest: str) -> None:
    """Opened again from another unit card: the wish is the latest card's."""
    new_rev = run.revision + 1
    if not _bump(db, run, run.revision, new_rev):
        raise Raced("This plan just changed. Reload and try again.")
    state = copy.deepcopy(run.state)
    state["attempt"]["preferred"] = wish
    facts = ev.Facts(db, run, new_rev, request_id=request_id, digest=digest)
    facts.add("navigated", {"action": "wish", "preferred": wish, **placement_first.tags(state["attempt"])})
    run.state = state
    db.flush()


def _suggested_leaving(run: TeachingRun | None, unit) -> bool:
    """Is this lesson on a result whose advice is to go to that unit? Then going there closes
    nothing that was still open."""
    card = ((run.state or {}).get("next") or {}).get("card") if run is not None else None
    return bool(card) and run.screen == "result" and card["for"] == "move_on" and card["unit"] == unit.id


def _first_question(db: Session, user_id: str, body: CreateRun, scope: str, current: TeachingRun | None, unit) -> dict | None:
    """The exercise a lesson opens with (pathway.chosen), when the map's page named one: {card,
    choice, by, decision}. None: the unit's own first screen. A lesson of this unit that is
    already under way goes on as it is."""
    if not runtime.path_on() or body.choice not in ("suggestion", "quick_check"):
        return None
    if current is not None and learning_path.open_lesson(current) == unit.id and current.screen != "welcome" \
            and not (body.restart and body.leaving):
        return None
    seq = ev.last_seq(db, user_id, body.module_id, scope)       # read before the map is: a question withdrawn later is noticed
    now = pathway.for_map(db, user_id, body.module_id, scope)
    got = pathway.chosen(db, user_id, body.module_id, scope, choice=body.choice, card_id=body.card, unit=unit.id, now=now)
    if isinstance(got, pathway.Gone):
        here = _here(db, user_id, body.module_id, scope, current)
        raise Changed(learning_path.changed(here, got.text, unit))
    if got is None:
        return None
    mine = now.card is not None and got["id"] == now.card["id"]
    return {"card": got, "choice": body.choice, "by": now.by if mine else "rule", "decision": now.decision if mine else None, "seq": seq}


def _open_with(m: "Move", unit, closing: str | None = None) -> None:
    """The first exercise, on screen with the lesson: one press started it. Mira says what just
    closed and, in a unit the learner has not worked in, its idea, then the exercise."""
    kept = m.state["turn"]
    new = not any((x or {}).get("attempts") for op in unit.ops for x in [course.mastery(m.db, m.run).get(op)])
    _advance(m, "start")
    t = m.state.get("turn") or {}
    asks = (m.inst.private_grading.get("path") or {}) if m.inst is not None else {}
    lead = [closing, unit.big_idea if new and asks.get("for") == "continue" else None]
    if any(lead) and t.get("text"):
        t["text"] = " ".join(x for x in (*lead, t["text"]) if x)
        if lead[1]:
            t["title"] = kept.get("title") or t.get("title")


def _begin_unit(db: Session, user_id: str, body: CreateRun, digest: str, run: TeachingRun, unit, access: str,
                first: dict | None = None) -> dict:
    """A unit chosen on the map while a starting point is being found, or once it was: the
    same run goes on as that unit's lesson, once (a second choice finds a lesson). An
    attempt still running ends first; its answers stay in this run's facts, where both
    agent policies may read them. From here it is a lesson like any other: its own course
    session, the unit's welcome, in Group B the first question asked for ahead."""
    chosen = _chosen(db, user_id, body, run.scope, run, unit, access)     # the map as it stands, before the questions end
    new_rev = run.revision + 1
    if not _bump(db, run, run.revision, new_rev):
        raise Raced("This plan just changed. Reload and try again.")
    state = copy.deepcopy(run.state)
    inst = db.get(TeachingInstance, state["instance"]) if state.get("instance") else None
    facts = ev.Facts(db, run, new_rev, request_id=body.request_id, digest=digest)
    m = Move(db, run, state, inst, facts, None)
    closing = None
    if state["attempt"]["status"] == placement_first.RUNNING:
        _placement_over(m, engine.by_learner(state["attempt"]["log"], unit=True))
        if state["attempt"]["exit"]["reason"] == engine.CHOSE_UNIT:    # said before the unit's welcome
            closing = placement_first.CLOSED_NOW
    at = state["attempt"]
    run.objective = f"lesson:{unit.id}"
    run.focus = course.focus_of(body.focus.operation, unit, access)
    run.course_session_id = course.open_session(db, user_id, run.module_id).id
    facts.add("unit_chosen", {"operation": body.focus.operation, "unit": unit.id, "preferred": at.get("preferred"),
                              "exit": (at.get("exit") or {}).get("reason"), "course_session_id": run.course_session_id,
                              "policy_version": decisions.POLICY_VERSION,
                              **placement_first.tags(at), **({"map": chosen} if chosen else {})})
    m.inst, m.state = None, initial_state([], "game")
    m.state["attempt"] = placement_first.reference(at)
    _sync_state(m)                                    # who decides from here is read from the run's plan
    _lesson_welcome(db, user_id, run.module_id, run.scope, run.assigned_policy, m.state, unit, new_rev, first=closing)
    if first is not None:
        m.state["activity"] = first
        _sync_state(m)
        _open_with(m, unit, closing)
    elif decisions.mode_for(run) == "agent":
        _request_between(m, "start")
    _save(m)
    _project(db, facts)
    response = view(db, run, m.state)
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


def _lesson_welcome(db: Session, user_id: str, module_id: str, scope: str, policy: str, state: dict, unit,
                    revision: int, first: str | None = None) -> None:
    """The unit's own first screen, after `first` (what just closed) and what the memory
    group hears about its last lesson."""
    title, text = baseline.lesson_welcome(unit)
    state["message"] = None
    back = _welcome_back(db, user_id, module_id, scope, policy, state)
    turns.set_turn(state, "lesson_welcome", revision, text=" ".join(x for x in (first, back, text) if x), title=title)


def _welcome_back(db: Session, user_id: str, module_id: str, scope: str, policy: str, state0: dict) -> str | None:
    """A new lesson after an earlier one (spec section 8, "Returning learner"): only the
    memory group (agent_memory, while its planner decides) hears how the last lesson
    went, counted from its record; Group A and the no-memory group (`agent`) get the
    unit's welcome alone, as anyone does with nothing to count."""
    if policy != "agent_memory" or decisions.mode_for(SimpleNamespace(state=state0, assigned_policy=policy)) != "agent":
        return None
    last = db.execute(select(TeachingRun).where(TeachingRun.user_id == user_id, TeachingRun.module_id == module_id,
                                                TeachingRun.scope == scope, TeachingRun.status == "ended",
                                                TeachingRun.objective.like("lesson:%"))
                      .order_by(TeachingRun.ended_at.desc(), TeachingRun.started_at.desc()).limit(1)).scalar()
    if last is None:
        return None
    gone = ev.withdrawn(db, user_id, module_id, scope)            # a withdrawn question says nothing of how it went
    done = [f for f in (last.state or {}).get("finished") or [] if f.get("how") != "skipped" and f.get("instance") not in gone]
    # right on the first try with no help, on this question (seen before or not: the recap's "on your own")
    own = sum(1 for f in done if f.get("how") in ("independent", "corrected") and not f.get("retried"))
    return turns.welcome_back(len(done), own)


def reassign(db: Session, user_id: str, policy: str, *, by: str, reason: str,
             module_id: str = "singly", scope: str = DEFAULT_SCOPE) -> dict:
    """The server-side tool's way to move a student to another teaching policy
    (`teaching_tool.py assign`): the assignment changes and the active plan, if
    any, ends (reason `reassigned`) in one transaction, so the next plan starts
    under the new policy and no plan changes policy halfway."""
    row, before = assign.reassign(db, user_id, module_id, scope, policy, by=by, reason=reason)
    ended = None
    current = active_run(db, user_id, module_id, scope)
    if current is not None:
        new_rev = current.revision + 1
        if not _bump(db, current, current.revision, new_rev):
            db.rollback()
            raise Conflict("This plan just changed. Try again.")
        state = copy.deepcopy(current.state)
        facts = ev.Facts(db, current, new_rev, request_id=f"tool_{runtime.hex24()}")
        _end(db, facts, current, state, reason="reassigned")
        _project(db, facts)
        ended = current.id
    db.commit()
    return {"policy": row.policy, "previous": before, "ended_run": ended}


def _recover(db: Session, run: TeachingRun, request_id: str, digest: str) -> None:
    """A decision left waiting past its deadline (the server restarted, the planner
    call died): the rule's proposal from the same eligible set runs now."""
    new_rev = run.revision + 1
    if not _bump(db, run, run.revision, new_rev):
        raise Raced("This plan just changed. Reload and try again.")
    state = copy.deepcopy(run.state)
    row = db.get(TeachingDecision, state["pending"]["decision"])
    facts = ev.Facts(db, run, new_rev, request_id=request_id, digest=digest)
    facts.episode = state.get("episode")
    inst = db.get(TeachingInstance, state["instance"]) if state.get("instance") else None
    m = Move(db, run, state, inst, facts, None)
    state["pending"] = None
    if row is not None and row.status in decisions.ACTIVE:
        p = _rule_for(m, row)
        facts.add("fallback_used", {"reason": "orphaned", "decision_id": row.id}, decision_id=row.id,
                  instance_id=state.get("instance"))
        _execute_in_item(m, p, row.id, "rule", row.trigger, always_record=True)
        row.status, row.executor, row.fallback_reason = "executed", "rule", "orphaned"
        row.executed, row.resolved_at = p.as_dict(), ev.now()
    _save(m)


def _commit(db: Session, user_id: str, request_id: str, digest: str, response: dict) -> dict:
    try:
        db.commit()
    except IntegrityError:             # a racing resend of this request landed first
        db.rollback()
        rec = _receipt(db, user_id, request_id)
        if rec is not None:
            return _replay(db, rec, digest)
        raise Conflict("This page is out of date. Reload and try again.") from None
    return response


def _bump(db: Session, run: TeachingRun, expected: int, new_rev: int) -> bool:
    res = db.execute(update(TeachingRun)
                     .where(TeachingRun.id == run.id, TeachingRun.revision == expected)
                     .values(revision=new_rev, updated_at=ev.now())
                     .execution_options(synchronize_session=False))
    if res.rowcount != 1:
        return False
    run.revision = new_rev
    return True


# ── a move ─────────────────────────────────────────────────────────────────────

@dataclass
class Move:
    db: Session
    run: TeachingRun
    state: dict
    inst: TeachingInstance | None
    facts: ev.Facts
    body: ActionRequest | None
    graded: grading.Graded | None = None
    help_before: list = field(default_factory=list)
    rendered: list = field(default_factory=list)    # decisions whose move this request put on the page
    ended: str | None = None                        # placement_done / lesson_done: the map's decision is due (TA6.6 E)


def act(db: Session, user_id: str, run_id: str, body: ActionRequest) -> dict:
    run = owned_run(db, user_id, run_id)
    digest = digest_of(f"runs/{run.id}/actions", body.model_dump(mode="json"))
    rec = _receipt(db, user_id, body.request_id)
    if rec is not None:
        return _replay(db, rec, digest, run.id)
    if run.status != "active":
        raise Conflict("This plan has ended.")
    if body.revision != run.revision:
        raise Conflict("This page is out of date. Reload to see where you are.")
    state = copy.deepcopy(run.state)
    if _placing(run) and not placement_first.usable(state.get("attempt")):
        raise Conflict(placement_first.CHANGED)
    inst = db.get(TeachingInstance, state["instance"]) if state.get("instance") else None
    if body.action not in actions(state, inst):
        raise Invalid(f"'{body.action}' is not available on this screen.")
    if body.action in NEEDS_INSTANCE and state["screen"] != "welcome":
        if not body.instance_id:
            raise Invalid("Say which exercise this is for.")
        if inst is None or body.instance_id != inst.id:
            raise Conflict("This page is out of date. Reload to see where you are.")
    elif body.instance_id is not None and state["screen"] == "welcome":
        raise Invalid("Nothing is on screen to name yet.")
    graded, help_before = None, []
    if body.action == "submit":
        if body.answer is None:
            raise Invalid("Send an answer.")
        try:
            graded = grading.grade(inst.private_grading, inst.public_payload, state["progress"], body.answer)
        except grading.GradingError as e:
            raise Invalid(str(e)) from None
        evs = ev.of_instance(db, inst.id)
        if _placement_item(state, inst):           # a warm-up answer: the example watched before it is help
            evs = placement.example_facts(db, run.user_id, run.module_id, run.scope,
                                          (state.get("placement") or {}).get("examples")) + evs
        elif _placement_question(state, inst):     # ... on the questions the rules say it helps with
            evs = _example_before(db, run, state, inst) + evs
        help_before = ev.assistance(evs)           # before this answer, from the facts
    elif body.answer is not None:
        raise Invalid("Only a submission carries an answer.")

    new_rev = run.revision + 1
    if not _bump(db, run, body.revision, new_rev):
        db.rollback()
        rec = _receipt(db, user_id, body.request_id)
        if rec is not None:
            return _replay(db, rec, digest, run_id)
        raise Conflict("This page is out of date. Reload to see where you are.")
    _built_since(db, run, state)
    facts = ev.Facts(db, run, new_rev, request_id=body.request_id, digest=digest)
    facts.episode = state.get("episode")
    if state.get("pending"):                       # the student moved first: that decision will not run
        decisions.discard(db, state["pending"].get("decision"))
        state["pending"] = None
    m = Move(db, run, state, inst, facts, body, graded, help_before)
    HANDLERS[body.action](m)
    _save(m)
    if m.ended and runtime.path_on():
        _folded(db, facts)                          # what the map suggests is read from these facts too
        _decide_map(m, m.ended)
    _project(db, facts)
    response = view(db, run, m.state)
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


def _built_since(db: Session, run: TeachingRun, state: dict) -> None:
    """The run row is ours now. What comes next may have been decided and built since the state
    was read (that changes no revision): the item and Mira's words for it are taken from the row."""
    fresh = db.execute(select(TeachingRun.state).where(TeachingRun.id == run.id)).scalar()
    if fresh is None:
        return
    for k in ("prepared", "next", "said_ready", "said_enough"):
        if k in fresh:
            state[k] = copy.deepcopy(fresh[k])


def _save(m: Move) -> None:
    m.run.state = m.state
    m.run.screen = m.state["screen"]
    m.run.current_instance_id = m.state.get("instance")
    m.run.pending_decision_id = (m.state.get("pending") or {}).get("decision")
    m.run.updated_at = ev.now()
    _keep_rendered(m)


def _keep_rendered(m: Move) -> None:
    """What the page is given for each decision whose move ran in this request, kept on
    its row for the teacher (TA6.5 section 9: proposed, rendered and seen are told apart;
    `seen` is the page's help_shown / item_shown fact). Mira's words and the help they
    carry, the screen; never the student's words (a typed question is not in the turn).
    A reviewed line is kept by its key: the replay reference."""
    if not m.rendered:
        return
    st = m.state
    t = st.get("turn") or {}
    snap = {"revision": m.facts.revision, "screen": st.get("screen"), "instance": st.get("instance")}
    turn = {k: t[k] for k in ("key", "ref", "title", "text", "question", "help_id") if t.get(k)}
    if t.get("video"):
        turn["video"] = {k: t["video"].get(k) for k in ("id", "title", "help_id")}
    if turn:
        snap["turn"] = turn
    if t.get("buttons"):
        snap["buttons"] = [b[0] for b in t["buttons"]]
    for k, keys in (("offer", ("help", "resource")), ("help", ("kind", "help_id")), ("effect", ("kind", "help_id"))):
        v = st.get(k)
        if isinstance(v, dict):
            snap[k] = {x: v[x] for x in keys if v.get(x) is not None}
    for k in ("message", "why"):
        if st.get(k):
            snap[k] = st[k]
    for did in dict.fromkeys(m.rendered):
        row = m.db.get(TeachingDecision, did)
        if row is not None and row.rendered is None:
            row.rendered = copy.deepcopy(snap)
    m.rendered.clear()


def _folded(db: Session, facts: ev.Facts) -> None:
    """The student model and the episodes as of the facts written so far, in the middle of a
    request. No judgement is recorded here: a request is judged once, at its end (`_project`), and
    a replay of the facts can only find that one point."""
    projection.apply(db, facts.profile)
    memory.apply(db, facts.profile)
    db.flush()


def _project(db: Session, facts: ev.Facts) -> None:
    """The student model, the episodes, then the judgements, in this request's
    transaction (doc 3.4 A): if any fails, nothing of the request is kept. A recorded
    judgement is a fact too: the folds pass over it so they stay at the last seq."""
    projection.apply(db, facts.profile)
    memory.apply(db, facts.profile)
    if assessment.apply(db, facts):
        projection.apply(db, facts.profile)
        memory.apply(db, facts.profile)


def _view_ms(m: Move) -> dict:
    return {"view_ms": m.body.view_ms} if m.body is not None and m.body.view_ms is not None else {}


def _start(m: Move) -> None:
    m.facts.add("navigated", {"action": "start", "from": "welcome", **_attempt_tags(m.state), **_view_ms(m)})
    _advance(m, "start")


# ── between items: what comes next ─────────────────────────────────────────────

def _rule_between(m: Move, trigger: str) -> tuple[Proposal, TeachingDecision, decisions.C.Snapshot, list]:
    """The rule (or a challenge's list) decides now, and the decision is recorded."""
    st = m.state
    snap = decisions.snapshot(m.db, m.run, st)
    if st.get("plan") == "game":
        cards = []
        p = course.rule_next(m.db, m.run, st)
    else:
        cards = C.between(snap) if st.get("plan") not in ("opening", "fixed") else []
        p = policy_for(m.run).next(st, snap, cards)
    row = decisions.create(m.db, m.run, kind="between", trigger=trigger, status="executed", executor="rule",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=p, cards=[])
    _if_switched_off(m, row)
    return p, row, snap, cards


def _if_switched_off(m: Move, row: TeachingDecision, instance_id: str | None = None) -> None:
    """A plan the model would decide while the model is switched off: the rule's
    decision is recorded as a fallback, so the record says why the model was not asked."""
    if decisions.switched_off(m.run):
        row.fallback_reason = "model_off"
        m.facts.add("fallback_used", {"decision_id": row.id, "reason": "model_off"}, instance_id=instance_id,
                    decision_id=row.id)


def _shadow_between(m: Move, trigger: str, rule: Proposal, snap, cards: list) -> None:
    """Shadow mode: the agent is asked on the side after the response; nothing runs.
    Over the budget or the student's rate it is not asked at all."""
    if decisions.mode_for(m.run) != "shadow" or decisions.limit_reason(m.db, m.run):
        return
    if m.state.get("plan") == "game":
        cards = course.cards(m.db, m.run, rule)
    elif not cards:
        cards = C.between(snap)
    _sync_state(m)
    inp = decisions.input_between(m.db, m.run, m.state, trigger, snap, cards, rule,
                                  decisions.used(m.db, m.run.id))
    row = decisions.create(m.db, m.run, kind="between", trigger=trigger, status="shadow",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=rule, inp=inp)
    m.rendered.append(row.id)                     # what the rule's move put on the page


def _sync_state(m: Move) -> None:
    """The run row's state = this move's, so the planner's context reads the screen as it is."""
    m.run.state = copy.deepcopy(m.state)


def _fallback(m: Move, row: TeachingDecision, reason: str, instance_id: str | None = None) -> None:
    """The rule decided an agent run's decision without asking the model, and why."""
    row.fallback_reason = reason
    m.facts.add("fallback_used", {"decision_id": row.id, "reason": reason}, instance_id=instance_id,
                decision_id=row.id)


def _request_between(m: Move, trigger: str) -> None:
    """An agent run: ask for the next item ahead (resolved after the response).
    Over the plan's budget or the student's rate the rule prepares it now."""
    if _pathed(m):
        _path_between(m, trigger, now=False)
        return
    limited = decisions.limit_reason(m.db, m.run)
    if limited:
        p, row, _snap, _cards = _rule_between(m, trigger)
        _fallback(m, row, limited)
        _between(m, p, row.id, "rule", trigger, now=False)
        return
    st = m.state
    snap = decisions.snapshot(m.db, m.run, st)
    if st.get("plan") == "game":
        rule = course.rule_next(m.db, m.run, st)
        cards = course.cards(m.db, m.run, rule)
    else:
        cards = C.between(snap)
        rule = RulePolicy().next(st, snap, cards)
    _sync_state(m)
    inp = decisions.input_between(m.db, m.run, st, trigger, snap, cards, rule, decisions.used(m.db, m.run.id))
    row = decisions.create(m.db, m.run, kind="between", trigger=trigger, status="requested",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=rule, inp=inp)
    m.facts.add("decision_requested", {"decision_id": row.id, "kind": "between", "trigger": trigger,
                                       "policy": m.run.assigned_policy}, decision_id=row.id)
    st["prepared"] = {"decision": row.id}


def _advance(m: Move, trigger: str) -> None:
    """Put the next item on screen: the one prepared ahead, or a decision now."""
    if placement.running(m.state):                 # the first lesson's warm-up comes first
        _placement_next(m, trigger)
        return
    if m.state.get("plan") == placement_first.PLAN:    # finding a starting point: its route decides
        _placement_go_on(m, trigger)
        return
    st = m.state
    prepared = st.get("prepared") or {}
    why = _outdated(m, prepared)
    if why is not None:                            # it may not go on as it was chosen: decided again, now
        _dropped(m, prepared, why)
        _decide_again(m, trigger, why, now=True)
        return
    st["prepared"] = None
    if prepared.get("instance"):
        inst = m.db.get(TeachingInstance, prepared["instance"])
        if inst is not None and inst.status == "prepared":
            _issue(m, inst)
            st["why"] = prepared.get("why")
            _intro(m)
            if prepared.get("decision"):
                m.rendered.append(prepared["decision"])
            return
    if prepared.get("finish"):
        _to_summary(m)
        if prepared.get("decision"):
            m.rendered.append(prepared["decision"])
        return
    if prepared.get("pause"):
        if prepared.get("decision"):
            m.rendered.append(prepared["decision"])
        m.facts.add("paused", {"from": "between", "by": "plan"})
        st.update(paused_from="between", screen="paused", instance=None, result=None, offer=None, help=None)
        _say(m, "paused")
        return
    if prepared.get("decision"):                   # asked ahead, not ready: the rule decides now
        row = m.db.get(TeachingDecision, prepared["decision"])
        if row is not None and row.status in decisions.ACTIVE:
            p = decisions.copy_rule(row)
            why = "not_ready" if runtime.model_on() else "model_off"
            row.status, row.executor, row.fallback_reason = "superseded", "rule", why
            row.executed, row.resolved_at = p.as_dict(), ev.now()
            m.facts.add("fallback_used", {"reason": why, "decision_id": row.id}, decision_id=row.id)
            if decisions.next_step(row.input):
                card, p = _announced(m, row, p)
                row.executed = _path_run(m, card, p, row, "rule", trigger, now=True).as_dict()
                return
            _between(m, p, row.id, "rule", trigger, now=True)
            return
    if _pathed(m):
        _path_between(m, trigger, now=True)
        return
    p, row, snap, cards = _rule_between(m, trigger)
    _between(m, p, row.id, "rule", trigger, now=True)
    _shadow_between(m, trigger, p, snap, cards)


# ── what was chosen ahead, looked at again before it goes on ──────────────────

def _outdated(m: Move, prepared: dict) -> str | None:
    """Why what was chosen ahead may not go on (pathway.WITHDRAWN | NOT_NEW). None: it may. Asked
    while this move holds the run and the learner's record, so no question can be withdrawn between
    the look and the use. A question that was itself withdrawn is never given, whoever chose it. A
    list of exercises in a fixed order, and the course's own next question, rest on no answer's
    evidence: they stand."""
    st = m.state
    if prepared.get("instance") in ev.withdrawn(m.db, m.run.user_id, m.run.module_id, m.run.scope):
        return pathway.WITHDRAWN
    row = m.db.get(TeachingDecision, prepared["decision"]) if prepared.get("decision") else None
    if row is None or st.get("plan") in ("opening", "fixed"):
        return None
    if row.status in decisions.ACTIVE and decisions.next_step(row.input):      # what would run in the planner's place
        card, p = _announced(m, row, decisions.copy_rule(row))
        return None if _still_holds(m, row, card, p.reason_code, Proposal.from_dict(decisions.full_input(row)["own"])) else pathway.WITHDRAWN
    inst = m.db.get(TeachingInstance, prepared["instance"]) if prepared.get("instance") else None
    card = (inst.private_grading or {}).get("path") if inst is not None else None
    if card:
        nxt = st.get("next") or {}
        return pathway.outdated(m.db, m.run, st, card, reason=card.get("reason"), as_of_seq=row.as_of_seq,
                                own=Proposal.from_dict(nxt["own"]) if nxt.get("own") else None, said=nxt.get("said"))
    if st.get("plan") == "game" and row.executor != "agent" and not decisions.next_step(row.input):
        return None
    if not pathway.corrected(m.db, m.run, row.as_of_seq) or row.executor == "agent" and decisions.still_reads(m.db, m.run, row):
        return None
    return pathway.WITHDRAWN


def _still_holds(m: Move, row: TeachingDecision, card: dict, reason: str | None, own: Proposal) -> bool:
    """After a question was withdrawn: is this card, worked out before that, still one of the lesson's?"""
    return bool(card) and pathway.outdated(m.db, m.run, m.state, card, reason=reason, as_of_seq=row.as_of_seq, own=own) is None


def _dropped(m: Move, prepared: dict, why: str) -> None:
    """What was chosen ahead goes no further. Its decision and its question stay on record as they
    were (the question was never on screen: no exposure), and the reason is a fact of its own."""
    nxt = m.state.get("next") or {}
    m.facts.add("suggestion_dropped", {"why": why, "decision_id": prepared.get("decision"), "card": (nxt.get("card") or {}).get("id"),
                                       "after_seq": ev.last_correction(m.db, m.run.user_id, m.run.module_id, m.run.scope)
                                       if why == pathway.WITHDRAWN else None},
                instance_id=prepared.get("instance"), decision_id=prepared.get("decision"))
    m.state.update(nxt.get("said") or {})           # what Mira said with it does not count as said
    row = m.db.get(TeachingDecision, prepared["decision"]) if prepared.get("decision") else None
    if row is not None and row.status in decisions.ACTIVE:       # its planner may be at work: what she answers is kept on the row
        row.status, row.fallback_reason, row.resolved_at = "stale", why, ev.now()
    _discard_prepared(m)
    m.state["next"] = None


def _decide_again(m: Move, trigger: str, why: str, *, now: bool) -> None:
    """Another decision in the place of one that was dropped, from the record as it reads now. The
    rule makes it: a planner that was asked once for this step is not asked twice."""
    because = why if why == pathway.WITHDRAWN else "changed"
    if _pathed(m):
        _path_between(m, trigger, now=now, because=because)
        return
    p, row, _snap, _cards = _rule_between(m, trigger)
    if decisions.mode_for(m.run) == "agent":
        _fallback(m, row, because)
    _between(m, p, row.id, "rule", trigger, now=now)


# ── what comes next, with the reasons for it (TA6.6 E to G: next_step.py, pathway.py) ─

def _pathed(m: Move) -> bool:
    """A lesson whose next step Mira suggests, with her reason and another way on."""
    return m.state.get("plan") == "game" and runtime.path_on()


def _card_of(p: Proposal) -> dict:
    return (p.basis or {}).get("path") or {}


def _announced(m: Move, row: TeachingDecision, p: Proposal) -> tuple[dict, Proposal]:
    """The rule's card for a learner who went on before Group B's planner answered. The page had
    said nothing yet, and a question without hints never comes unannounced: then the first card
    after it does, and the check stays open for the next time."""
    card = _card_of(p)
    if card.get("for") != "check":
        return card, p
    inp = decisions.full_input(row)
    card = next(c for c in inp["cards"] if c["for"] != "check")
    return card, pathway.proposal(m.db, m.run, card, Proposal.from_dict(inp["own"]), rule="path.unannounced")


def _path_between(m: Move, trigger: str, *, now: bool, because: str | None = None) -> None:
    """What the lesson does next. The facts of this move are folded first: what is suggested
    rests on this very answer too. The course's session length still ends a lesson. Group A
    runs the first card; Group B is asked ahead, and never while the learner waits for a
    question (`now`), nor in the place of a choice that was dropped (`because`)."""
    st, run = m.state, m.run
    chosen, st["next"] = st.pop("activity", None), None
    _folded(m.db, m.facts)
    own = course.rule_next(m.db, run, st)
    base = dict(kind="between", base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq)
    if own.action == "finish":
        row = decisions.create(m.db, run, trigger=trigger, status="executed", executor="rule", rule=own, cards=[], **base)
        _if_switched_off(m, row)
        _between(m, own, row.id, "rule", trigger, now=now)
        return
    if chosen is not None and pathway.corrected(m.db, run, chosen["seq"]):
        # a question was withdrawn while this lesson opened: the unit begins the ordinary way
        m.facts.add("suggestion_dropped", {"why": pathway.WITHDRAWN, "decision_id": chosen["decision"], "card": chosen["card"]["id"],
                                           "after_seq": ev.last_correction(m.db, run.user_id, run.module_id, run.scope)},
                    decision_id=chosen["decision"])
        chosen = None
    if chosen is not None:                          # the exercise the lesson was opened for
        card = chosen["card"]
        p = pathway.proposal(m.db, run, card, own, rule=f"path.{chosen['choice']}", by=chosen["by"], decision=chosen["decision"])
        row = decisions.create(m.db, run, trigger="chosen", status="executed", executor="learner", rule=p,
                               cards=[next_step.public(card)], **base)
        row.executed = _path_run(m, card, p, row, "learner", "chosen", now=True, own=own).as_dict()
        return
    mode = decisions.mode_for(run)
    scope = pathway.scope_of(run.assigned_policy, run.id)
    limited = decisions.limit_reason(m.db, run) if mode != "rule" else None
    by_rule = because or limited
    step = pathway.lesson(m.db, run, st, own, only_run=scope if mode == "agent" else None)
    card = next(c for c in step.cards if c["for"] != "check") if now else step.cards[0]      # a check is announced first
    rule = pathway.proposal(m.db, run, card, own, rule=f"path.{card['for']}")
    rule.basis = dict(rule.basis, read=pathway.basis(step.rec))

    def ask(step: pathway.Step) -> dict:
        _sync_state(m)
        return pathway.asked(m.db, run, st, step.rec, step.cards, kind="between", trigger=trigger, own=own, left=step.left)
    if mode == "agent" and not by_rule and not now:
        row = decisions.create(m.db, run, trigger=trigger, status="requested", rule=rule, inp=ask(step), **base)
        m.facts.add("decision_requested", {"decision_id": row.id, "kind": "between", "trigger": trigger, "contract": "3",
                                           "policy": run.assigned_policy}, decision_id=row.id)
        st["prepared"], st["next"] = {"decision": row.id}, {"decision": row.id, "waiting": True}
        return
    row = decisions.create(m.db, run, trigger=trigger, status="executed", executor="rule", rule=rule,
                           cards=[next_step.public(c) for c in step.cards], **base)
    if mode == "agent":
        _fallback(m, row, by_rule or "not_asked")
    else:
        _if_switched_off(m, row)
    row.executed = _path_run(m, card, rule, row, "rule", trigger, now=now, own=own, cards=step.cards, left=step.left).as_dict()
    if mode == "shadow" and not limited:            # Group B's planner is asked on the side; nothing of it runs
        if scope is not None:
            step = pathway.lesson(m.db, run, st, own, only_run=scope)
        shadow = decisions.create(m.db, run, trigger=trigger, status="shadow", rule=rule, inp=ask(step), **base)
        m.rendered.append(shadow.id)


def _path_run(m: Move, card: dict, p: Proposal, row: TeachingDecision, executor: str, trigger: str, *, now: bool,
              own: Proposal | None = None, cards: list | None = None, left=()) -> Proposal:
    """A card onto the run: its question, on a board that asks exactly what the card says, and
    Mira's advice for the result that is on screen meanwhile. A card no board can serve is not
    served as something else: the course's own question comes, and the record says so. Returns
    what ran."""
    st = m.state
    inp = decisions.full_input(row) if row.input else {}
    own = own or Proposal.from_dict(inp.get("own"))
    cards = cards if cards is not None else inp.get("cards") or [card]
    full = next((c for c in cards if c["id"] == card["id"]), card)
    spot = pathway.board(full, p)
    if spot is None:
        m.facts.add("fallback_used", {"reason": "bank_gap", "decision_id": row.id, "card": card["id"]}, decision_id=row.id)
        row.fallback_reason = "bank_gap"
        full, p, executor = None, copy.deepcopy(own), "rule"
        row.executor = "rule"
    else:
        p.basis = dict(p.basis or {}, board=spot, **({"now": True} if now and executor != "learner" else {}))
    if full is not None and trigger not in ("chosen", "instead"):
        other = next_step.alternative(cards, full)
        st["next"] = {"decision": row.id, "card": pathway.about(full), "other": other, "own": own.as_dict(),
                      "said": {k: bool(st.get(k)) for k in ("said_ready", "said_enough")},
                      "advice": pathway.advice(m.run.focus["unit"], cards, full, p.reason_code, inp.get("left") or left)}
        if full["for"] == "move_on" and not now:       # with the question on screen at once, nobody reads the advice
            st["said_ready"] = True
        if p.reason_code == "right_many_times" and not now:
            st["said_enough"] = True
    _between(m, p, row.id, executor, trigger, now=now)
    return p


def _instead(m: Move) -> None:
    """The learner takes the other way on: a check instead of practice, or the other way
    round. It is on screen at once, and what was suggested stays on record beside it."""
    st = m.state
    nxt = st["next"]
    card, own = nxt["other"], Proposal.from_dict(nxt["own"])
    m.facts.add("navigated", {"action": "instead", "from": "result", "offered": nxt["card"]["id"], "chosen": card["id"],
                              "decision_id": nxt["decision"], **_view_ms(m)}, instance_id=st.get("instance"))
    row = m.db.get(TeachingDecision, nxt["decision"])
    why = pathway.outdated(m.db, m.run, st, card, reason=card["reasons"][0], as_of_seq=row.as_of_seq if row is not None else None, own=own,
                           said=nxt.get("said"))
    if why is not None:                            # it is none any more: what was suggested first, when that still holds
        m.facts.add("suggestion_dropped", {"why": why, "decision_id": None, "card": card["id"], "beside": nxt["decision"],
                                           "after_seq": ev.last_correction(m.db, m.run.user_id, m.run.module_id, m.run.scope)
                                           if why == pathway.WITHDRAWN else None})
        _advance(m, "item_done")
        return
    _discard_prepared(m)
    p = pathway.proposal(m.db, m.run, card, own, rule="path.instead", decision=nxt["decision"])
    row = decisions.create(m.db, m.run, kind="between", trigger="instead", status="executed", executor="learner", rule=p,
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, cards=[next_step.public(card)])
    st["next"] = None
    row.executed = _path_run(m, card, p, row, "learner", "instead", now=True, own=own).as_dict()


def _advice(db: Session, run: TeachingRun, state: dict, nxt: dict) -> dict:
    """What Mira says next beside a finished question; while Group B's planner chooses, that. When
    a question it rested on was withdrawn since, its reason is said no more. The page only reads:
    the way on drops what was chosen and works it out again."""
    if not nxt.get("waiting"):
        row, said = db.get(TeachingDecision, nxt["decision"]), copy.deepcopy(nxt["advice"])
        if row is not None and pathway.corrected(db, run, row.as_of_seq):
            own = Proposal.from_dict(nxt["own"])

            def holds(card: dict, reason: str | None) -> bool:
                return pathway.outdated(db, run, state, card, reason=reason, as_of_seq=row.as_of_seq, own=own, said=nxt.get("said")) is None
            reason = ((((row.executed or {}).get("basis") or {}).get("path")) or {}).get("reason")
            if ((state.get("prepared") or {}).get("instance") in ev.withdrawn(db, run.user_id, run.module_id, run.scope)
                    or not holds(nxt["card"], reason)):
                return pathway.again()
            if nxt.get("other") and not holds(nxt["other"], nxt["other"]["reasons"][0]):
                said["instead"] = None                        # the way beside it rested on the withdrawn question
        return said
    row = db.get(TeachingDecision, nxt["decision"])
    if row is None or not pathway.in_time(row):
        return {"waiting": False, "kind": None}               # it took too long: Next runs the rule's choice
    w = next_rules.words()["waiting"]
    return {"waiting": True, "kind": None, "title": w["title"], "text": w["text"], "retry_after_ms": decisions.RETRY_AFTER_MS}


def _suggested(db: Session, run: TeachingRun) -> dict:
    """What Mira suggests at the end of a lesson: the map's own suggestion, with its button."""
    here = _here(db, run.user_id, run.module_id, run.scope, run)
    title = next_rules.words()["outcome"]["tutor"]["title"]
    return {"title": title, **learning_path.brief(here)}


def _decide_map(m: Move, trigger: str) -> bool:
    """What the learning map suggests from here on, decided once when a starting point or a
    lesson ended. Group A's choice is the first card, now; Group B is asked after the response;
    in shadow mode the rule's runs and the model's is logged. False: there is nothing to suggest."""
    run = m.run
    mode = pathway.mode_of(run.assigned_policy)
    scope = pathway.scope_of(run.assigned_policy, run.id)

    def read(only_run):
        rec = next_record.read(m.db, run.user_id, run.module_id, run.scope, only_run=only_run)
        return rec, pathway.startable(rec)
    rec, cards = read(scope if mode == "agent" else None)
    if not cards:
        return False
    limited = decisions.limit_reason(m.db, run) if mode != "rule" else None
    base = dict(kind="path", trigger=trigger, base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq)
    rule = pathway.on_map(cards[0], rule=f"map.{cards[0]['for']}")
    rule.basis = dict(rule.basis, read=pathway.basis(rec))
    if mode == "agent" and not limited:
        inp = pathway.asked(m.db, run, m.state, rec, cards, kind="path", trigger=trigger)
        row = decisions.create(m.db, run, status="requested", rule=rule, inp=inp, **base)
        m.facts.add("decision_requested", {"decision_id": row.id, "kind": "path", "trigger": trigger, "contract": "3",
                                           "policy": run.assigned_policy}, decision_id=row.id)
        return True
    row = decisions.create(m.db, run, status="executed", executor="rule", rule=rule,
                           cards=[next_step.public(c) for c in cards], **base)
    if limited and mode == "agent":
        _fallback(m, row, limited)
    elif run.assigned_policy != "rule" and runtime.mode() == "on" and not runtime.model_on():
        _fallback(m, row, "model_off")
    _path_decided(m.facts, row, rule, "rule")
    if mode == "shadow" and not limited:
        if scope is not None:
            rec, cards = read(scope)
        if cards:
            decisions.create(m.db, run, status="shadow", rule=rule, **base,
                             inp=pathway.asked(m.db, run, m.state, rec, cards, kind="path", trigger=trigger))
    return True


def _path_decided(facts: ev.Facts, row: TeachingDecision, p: Proposal, executor: str) -> None:
    card = _card_of(p)
    facts.add("path_decided", {"trigger": row.trigger, "policy": row.policy, "executor": executor, "rule": p.rule,
                               "card": card, "reason_code": p.reason_code, "as_of_seq": row.as_of_seq}, decision_id=row.id)


def ask_path(db: Session, user_id: str, body: PathAsk) -> dict:
    """A learner is back on the map (POST /me/path/ask) and no decision stands for the answers
    there are now: Group B's planner is asked, once. Kept with the last plan they were in.
    `waiting`: an answer may come; False: the map as it is stands."""
    module_id, scope = "singly", DEFAULT_SCOPE
    run = pathway.last_run(db, user_id, module_id, scope)
    if not runtime.path_on() or run is None:
        return {"waiting": False}
    current = active_run(db, user_id, module_id, scope)
    busy = current is not None and learning_path.busy(current, course.mastery(db, current))
    if not pathway.for_map(db, user_id, module_id, scope, busy=busy).ask:
        return {"waiting": pathway.for_map(db, user_id, module_id, scope, busy=busy).waiting}
    facts = ev.Facts(db, run, run.revision, request_id=body.request_id)       # the profile's lock: one tab at a time
    now = pathway.for_map(db, user_id, module_id, scope, busy=busy)
    if not now.ask:
        db.rollback()
        return {"waiting": now.waiting}
    row = assign.current(db, user_id, module_id, scope)
    if row is not None and row.policy != run.assigned_policy:                 # moved to another group since: not this run's
        db.rollback()
        return {"waiting": False}
    m = Move(db, run, copy.deepcopy(run.state), None, facts, None)
    _folded(db, facts)                              # a record of an earlier version is read whole first
    waiting = _decide_map(m, "return")
    _project(db, facts)
    db.commit()
    return {"waiting": waiting and pathway.for_map(db, user_id, module_id, scope, busy=busy).waiting, "run_id": run.id}


# ── the first lesson's warm-up (placement.py) ─────────────────────────────────

def _placement_item(st: dict, inst: TeachingInstance | None) -> bool:
    """A warm-up question: one of the lab's entry tasks in a lesson, never a lesson question."""
    return (st.get("plan") == "game" and inst is not None and inst.purpose == "diagnose"
            and inst.item_key in placement.ITEMS)


def _placement_next(m: Move, trigger: str) -> None:
    """The warm-up's next question (the lab's routing on the answers so far), or its end.
    Code decides it in every group: a decision row says which rule, no model is asked."""
    pl = m.state["placement"]
    task = placement.next_task(pl["answers"])
    if task is None:
        _placement_end(m, stopped=False)
        return
    p = placement.proposal(task, pl)
    row = decisions.create(m.db, m.run, kind="between", trigger=trigger, status="executed", executor="script",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=p, cards=[])
    _between(m, p, row.id, "script", trigger, now=True)
    m.state["why"] = None                          # the warm-up says what it is in Mira's line
    turns.set_turn(m.state, "placement_intro", m.facts.revision,
                   text=placement.INTRO.format(n=len(pl["answers"]) + 1))


def _placement_end(m: Move, *, stopped: bool) -> None:
    """The warm-up is over (the lab's routing has enough, or the student skipped it):
    recorded once, then the lesson's first screen again, its first question next."""
    st = m.state
    pl = st["placement"]
    how = placement.how_it_ended(pl["answers"], stopped)
    pl["status"] = how
    m.facts.add("placement_ended", dict(placement.summary(pl, how), examples=list(pl.get("examples") or [])))
    st.update(screen="welcome", instance=None, result=None, offer=None, help=None, why=None, message=None)
    m.inst = None
    turns.set_turn(st, "placement_done", m.facts.revision, text=f"{placement.DONE[how]} {baseline.LESSON_HOW}",
                   title=placement.DONE_TITLE[how])
    if decisions.mode_for(m.run) == "agent":       # the first question is asked for ahead, as at the start
        _request_between(m, "start")


def _placement_example(m: Move) -> None:
    """"See an example first": the lab's start-screen example, as help before the
    warm-up (every warm-up answer after it lists it as help before it)."""
    st = m.state
    hid, version = ev.new_id("th"), st["placement"]["version"]
    m.facts.add("help_requested", {"target": None, "item_key": None, "placement": version, **_view_ms(m)})
    m.facts.add("help_delivered", {"help_id": hid, "help_kind": "demo", "ref": f"lab:{placement.EXAMPLE}",
                                   "target": None, "item_key": None, "by": "teacher", "covers": None,
                                   "placement": version})
    st["placement"].setdefault("examples", []).append(hid)
    st.update(screen="help", help={"help_id": hid, "kind": "demo", "teach": False, "back": "welcome",
                                   "demo": placement.example_view()})
    turns.set_turn(st, "placement_example", m.facts.revision, text=placement.EXAMPLE_LINE)


# ── finding a starting point, before a unit (placement_first.py, placement_engine.py) ─

def _attempt_tags(st: dict) -> dict:
    """What marks a fact as a placement-first attempt's own ({} in any other run)."""
    return placement_first.tags(st["attempt"]) if st.get("plan") == placement_first.PLAN else {}


def _placement_now(m: Move) -> tuple[dict, dict, set[str]]:
    """The attempt's rules, its questions, and those this student may not be asked (again),
    after the log is brought up to date: a question found faulty by now is marked, in
    whichever run that was recorded. Every step of the route and every outcome starts here.
    This move holds the student's profile lock, so a correction is on record before it, and
    counts, or comes after it."""
    at = m.state["attempt"]
    gone = ev.withdrawn(m.db, m.run.user_id, m.run.module_id, m.run.scope)
    at["log"] = placement_first.marked(at["log"], gone)
    return (*placement_first.files(at), set(gone.values()))


def _placement_go_on(m: Move, trigger: str) -> None:
    """The route's next question for the answers so far, or its end. Code decides it from
    the attempt's own rules, the same in every group: a decision row says which step asked
    and why, no model is asked."""
    st = m.state
    at = st["attempt"]
    rules, bank, barred = _placement_now(m)
    move = engine.next_move(rules, bank, at["log"], barred)
    if isinstance(move, engine.Exit):
        _placement_over(m, move)
        return
    p = placement_first.proposal(move, at, barred)
    row = decisions.create(m.db, m.run, kind="between", trigger=trigger, status="executed", executor="script",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=p, cards=[])
    _between(m, p, row.id, "script", trigger, now=True)
    st["why"] = None                               # Mira's line says what it is
    _placement_line(m)


def _placement_welcome(st: dict, revision: int) -> None:
    title, text = placement_first.welcome(st["attempt"])
    turns.set_turn(st, "starting_point", revision, text=text, title=title)


def _placement_line(m: Move) -> None:
    turns.set_turn(m.state, "starting_question", m.facts.revision,
                   text=placement_first.question_text(len(m.state["attempt"]["log"]) + 1))


def _example_line(m: Move) -> None:
    turns.set_turn(m.state, "starting_example", m.facts.revision, text=placement_first.EXAMPLE_LINE)


def _example_before(db: Session, run: TeachingRun, st: dict, inst: TeachingInstance) -> list[TeachingEvent]:
    """The example's facts, when it was watched before this question and the attempt's
    rules count it as help on it."""
    at = st["attempt"]
    if not at["examples"] or not engine.counts_as_help(placement_first.files(at)[0], inst.item_key):
        return []
    return placement.example_facts(db, run.user_id, run.module_id, run.scope, at["examples"])


def _seen_elsewhere(db: Session, run: TeachingRun, inst: TeachingInstance, attempt: str) -> bool:
    """Was this question on this student's screen before, outside this attempt? A question
    that was open when the attempt was cut off, and is asked again, was not."""
    rows = db.execute(select(TeachingInstance.private_grading)
                      .join(TeachingRun, TeachingRun.id == TeachingInstance.run_id)
                      .where(TeachingInstance.user_id == inst.user_id, TeachingInstance.id != inst.id,
                             TeachingInstance.exposure_key == inst.exposure_key,
                             TeachingInstance.issued_at.isnot(None), TeachingRun.scope == run.scope)).scalars()
    return any(((p or {}).get("placement") or {}).get("attempt") != attempt for p in rows)


def _placement_tags(m: Move) -> dict:
    """What marks an answer as a placement's own: the warm-up's version, or for a starting
    point the attempt, the step of its route, and how the answer was given."""
    st, inst = m.state, m.inst
    if _placement_item(st, inst):
        return {"placement": st["placement"]["version"]}
    if not _placement_question(st, inst):
        return {}
    mine = inst.private_grading["placement"]
    return {**_attempt_tags(st), "route_step": mine["step"], "item_version": mine["item_version"],
            "assisted": bool(_example_before(m.db, m.run, st, inst)),
            "seen_before": _seen_elsewhere(m.db, m.run, inst, st["attempt"]["id"])}


def _placement_logged(m: Move, own: dict, outcome: str, trigger: str) -> None:
    """One question of the attempt is behind the student (answered, or skipped): into its
    log, then what comes next."""
    m.state["attempt"]["log"].append(placement_first.entry(
        own["route_step"], m.inst.item_key, outcome, instance=m.inst.id, assisted=own["assisted"],
        seen_before=own["seen_before"]))
    _placement_go_on(m, trigger)


def _placement_over(m: Move, ended: engine.Exit) -> None:
    """The attempt ends, once: a question still on screen is left unanswered, and the whole
    outcome is recorded. What is on screen next is why it ended, never how the answers
    went; nothing is prepared or asked for until a unit is chosen."""
    st = m.state
    at = st["attempt"]
    left = None
    if m.inst is not None and m.inst.status in ("issued", "shown"):
        left = m.inst.item_key
        _close(m, "chose_unit" if ended.reason == engine.CHOSE_UNIT else "stopped")
    rules, bank, barred = _placement_now(m)
    out = engine.outcome(rules, bank, at["log"], ended, left_open=left, barred=barred)
    at.update(status=placement_first.ENDED, exit=placement_first.public_exit(out))
    m.facts.add("placement_ended", {**placement_first.tags(at), **placement_first.versions(at), **out,
                                    "examples": list(at["examples"]), "preferred": at.get("preferred")})
    st.update(screen="placed", instance=None, result=None, offer=None, help=None, why=None, message=None, prepared=None,
              turn=None)
    m.inst = None
    if ended.reason != engine.CHOSE_UNIT:           # a unit was chosen already: there is nothing left to suggest
        m.ended = "placement_done"
    line = placement_first.end_line(at["exit"])
    if line is not None:
        turns.set_turn(st, "starting_end", m.facts.revision, title=line[0], text=line[1])


def _starting_example(m: Move) -> None:
    """"See an example" before the first question: help, on the questions the rules name."""
    st = m.state
    at = st["attempt"]
    rules = placement_first.files(at)[0]
    hid = ev.new_id("th")
    m.facts.add("help_requested", {"target": None, "item_key": None, **_attempt_tags(st), **_view_ms(m)})
    m.facts.add("help_delivered", {"help_id": hid, "help_kind": "demo", "ref": rules["example"]["ref"], "target": None,
                                   "item_key": None, "by": "teacher", "covers": None, **_attempt_tags(st)})
    at["examples"].append(hid)
    st.update(screen="help", help={"help_id": hid, "kind": "demo", "teach": False, "back": "welcome",
                                   "demo": placement_first.example_view(rules)})
    _example_line(m)


def _prepare_next(m: Move) -> None:
    """Decide the next item while the student reads this result, and build it.
    A prepared item is not exposure: only issuing puts it on screen."""
    if _pathed(m):
        _path_between(m, "item_done", now=False)
        return
    if decisions.mode_for(m.run) == "agent":
        _request_between(m, "item_done")
        return
    p, row, snap, cards = _rule_between(m, "item_done")
    _between(m, p, row.id, "rule", "item_done", now=False)
    _shadow_between(m, "item_done", p, snap, cards)


def _between(m: Move, p: Proposal, decision_id: str, executor: str, trigger: str, *, now: bool) -> None:
    """A between-item decision onto the run: put its item on screen (now) or build it
    ahead (prepared), or finish / pause the plan."""
    st = m.state
    if now:
        m.rendered.append(decision_id)
    if p.action == "finish":
        _executed(m, p, trigger, decision_id=decision_id, executor=executor)
        if now:
            _to_summary(m)
        else:
            st["prepared"] = {"finish": True, "decision": decision_id}
        return
    if p.action == "pause":
        _executed(m, p, trigger, decision_id=decision_id, executor=executor)
        st["prepared"] = {"pause": True, "decision": decision_id}
        if now:
            _advance(m, trigger)
        return
    if now:
        _executed(m, p, trigger, decision_id=decision_id, executor=executor)
        inst = _prepare(m, p, decision_id=decision_id)
        _issue(m, inst)
        st["why"] = p.reason_code
        _intro(m, unread=trigger != "instead" and executor != "learner")
        return
    inst = _prepare(m, p, decision_id=decision_id)
    _executed(m, p, trigger, instance_id=inst.id, decision_id=decision_id, executor=executor)
    st["prepared"] = {"instance": inst.id, "decision": decision_id, "why": p.reason_code}


def _intro(m: Move, unread: bool = False) -> None:
    """Mira's line with a new question. `unread`: the reason for it was on no page yet."""
    code = m.state.get("why")
    _say(m, None)
    mine = m.inst.private_grading.get("path") or {}
    if pathway.activity(mine):                      # one she put in: why (unless just read) and what to do
        priv = m.inst.private_grading
        todo = baseline.intro_line(priv["question"], priv["qtype"], first=False)[1] if priv["source"] == "game" else None
        why = next_step.reason_text(mine, mine["reason"]) if unread and mine.get("by") is None else None
        said = pathway.intro(mine)
        turns.set_turn(m.state, "path_intro", m.facts.revision, title=said["title"],
                       text=" ".join(x for x in (why, todo or said["text"]) if x))
        if why and mine.get("evidence"):
            m.state["turn"]["earlier"] = {"seq": m.facts.profile.last_seq, "answers": mine["evidence"], "title": said["title"],
                                          "text": todo or said["text"]}
        return
    if _game_item(m.state, m.inst):
        q = m.inst.private_grading["question"]
        title, text = baseline.intro_line(q, m.inst.private_grading["qtype"],
                                          first=not (m.state.get("finished") or []))
        turns.set_turn(m.state, "game_intro", m.facts.revision, text=text, title=title)
        return
    if code in turns.WHY:
        turns.set_turn(m.state, "intro", m.facts.revision, text=turns.WHY[code])


def _executed(m: Move, p: Proposal, trigger: str, instance_id: str | None = None, *,
              decision_id: str | None = None, executor: str = "rule") -> None:
    payload = {"action": p.action, "policy": executor if executor == "agent" else policy_for(m.run).name,
               "assigned_policy": m.run.assigned_policy, "trigger": trigger,
               "rule": p.rule, "reason": p.reason, "reason_code": p.reason_code,
               "basis": p.basis, "item_key": p.item_key, "purpose": p.purpose,
               "target_misconception": p.target, "candidate": p.candidate, "ref": p.ref,
               "hypotheses": p.hypotheses, "evidence": p.evidence, "executor": executor}
    if p.strategy is not None:                  # a Group B move on a lesson question: how it was meant
        payload.update(strategy=p.strategy, diagnosis=p.diagnosis)
    m.facts.add("action_executed", payload, instance_id=instance_id, decision_id=decision_id)


def _prepare(m: Move, p: Proposal, *, member: bool = False, decision_id: str | None = None) -> TeachingInstance:
    spot = (p.basis or {}).get("board") or {}        # what comes next was found a board already (pathway.board)
    seed = spot["seed"] if spot else runtime.seed()
    form = spot["form"] if spot else p.seed if p.seed is not None else seed % 1000
    with rand.seeded(seed):                         # one seed = one board (board_seed rebuilds it)
        built = tasks.build(p.item_key, intra=p.intra or INTRA, seed=form, target_misconception=p.target,
                            rng=random.Random(seed), bank=((p.basis or {}).get("placement") or {}).get("bank"))
    private = dict(built.private, target_keys=built.target_keys, targets=built.targets)
    if m.state.get("plan") == placement_first.PLAN:  # which attempt asks, and which step of its route
        own = p.basis["placement"]
        private["placement"] = {**{k: own[k] for k in ("attempt", "step", "bank", "rules")},
                                "item_version": built.private.get("item_version") or built.bank_version}
    if (p.basis or {}).get("path"):                  # why it is asked now (pathway.py)
        private["path"] = dict(p.basis["path"], decision_id=decision_id)
    if (p.basis or {}).get("course"):               # a lesson's question: what the course records
        private.update(course=p.basis["course"], intra=p.intra or INTRA, emotion=p.basis.get("emotion"))
    inst = TeachingInstance(
        id=tasks.new_instance_id(), run_id=m.run.id, user_id=m.run.user_id, item_key=built.item_key,
        family_id=None, exposure_key=built.exposure_key, bank_version=built.bank_version, board_seed=str(seed),
        board_json=built.board, public_payload=built.public, private_grading=private, purpose=p.purpose,
        skill_map_version=None, status="prepared", created_at=ev.now())
    m.db.add(inst)
    m.db.flush()
    if member and m.state.get("episode"):
        m.state["episode"].setdefault("members", []).append(inst.id)
        m.facts.episode = m.state["episode"]
    m.facts.add("candidate_prepared", {"item_key": built.item_key, "purpose": p.purpose,
                                       "exposure_key": built.exposure_key, "bank_version": built.bank_version,
                                       "targets": built.targets, "target_misconception": p.target},
                instance_id=inst.id, decision_id=decision_id)
    if not member:
        m.state["step"] = m.state.get("step", 0) + 1
    return inst


def _issue(m: Move, inst: TeachingInstance, *, member: bool = False) -> None:
    if not member:
        tutoring.forget(m.state.get("instance"))        # the question before it is left: so are the student's words about it
    inst.status = "issued"
    inst.issued_at = ev.now()
    priors = {t: _prior_exposures(m.db, m.run, inst, key)
              for t, key in (inst.private_grading.get("target_keys") or {}).items()}
    m.facts.add("item_issued", {"item_key": inst.item_key, "purpose": inst.purpose,
                                "exposure_key": inst.exposure_key, "bank_version": inst.bank_version,
                                "target_keys": inst.private_grading.get("target_keys") or {},
                                "prior_exposures": priors}, instance_id=inst.id)
    m.inst = inst
    m.state.update(screen="task", instance=inst.id, progress=_fresh_progress(), result=None, offer=None,
                   help=None, declined=False, message=None, last_target=None)
    m.state.pop("declined_on", None)
    m.state.pop("next", None)                      # what was said beside the question before it, also when the switch went off since
    if not member:
        m.state.update(parent=None, parent_key=None, teach=None, explain_ok=False, pending=None, effect=None,
                       unlock=None)
        m.state["game"] = (baseline.fresh(inst.private_grading.get("emotion"))
                           if _game_item(m.state, inst) else None)


def _prior_exposures(db: Session, run: TeachingRun, inst: TeachingInstance, target_key: str) -> int:
    """Earlier items this student was shown with the same target (any run, same scope), a line
    of a fill-in that was filled in there included."""
    rows = db.execute(select(TeachingInstance.private_grading)
                      .join(TeachingRun, TeachingRun.id == TeachingInstance.run_id)
                      .where(TeachingInstance.user_id == inst.user_id,
                             TeachingInstance.exposure_key == inst.exposure_key,
                             TeachingInstance.id != inst.id,
                             TeachingInstance.issued_at.isnot(None),
                             TeachingRun.scope == run.scope)).scalars()
    def had(priv: dict) -> bool:                       # asked there, or on screen filled in
        keys = priv.get("target_keys") or {}
        return target_key in keys.values() or target_key in tasks.shown_keys(inst.item_key, keys)
    return sum(1 for priv in rows if had(priv or {}))


def _answer_kind(inst: TeachingInstance) -> str:
    if inst.purpose in ("diagnose", "probe", "explain"):
        return "probe_answered"
    if inst.purpose == "guided" or inst.private_grading.get("task") == "repair":
        return "repair_performed"
    return "answer_graded"


# ── an answer ──────────────────────────────────────────────────────────────────

def _submit(m: Move) -> None:
    g, inst, st = m.graded, m.inst, m.state
    prog = st["progress"]
    prog["attempts"][g.target] = prog["attempts"].get(g.target, 0) + 1
    attempt = prog["attempts"][g.target]
    private = inst.private_grading
    target_key = (private.get("target_keys") or {}).get(g.target)
    if g.outcome == "wrong" and inst.purpose not in NO_EPISODE:
        _open_episode(m, inst)
    own = _placement_tags(m)
    m.facts.add(_answer_kind(inst), {
        "item_key": inst.item_key, "bank_version": inst.bank_version, "purpose": inst.purpose,
        "interaction": g.interaction, "target": g.target, "exposure_key": target_key,
        "operation": private.get("operation"), "choice_ref": g.choice_ref, "choice_text": g.choice_text,
        "outcome": g.outcome, "attempt_index": attempt, "assistance_before": m.help_before,
        "prior_exposures": _prior_exposures(m.db, m.run, inst, target_key) if target_key else 0,
        "misconception_candidates": g.misconception_candidates,
        "misconceptions_available": grading.available(private, g.target),
        "step": grading.step_of(private, g.target), "detail": g.detail, **_view_ms(m), **own,
    }, instance_id=inst.id)
    if g.outcome == "correct":
        prog["solved"][g.target] = g.solved
    elif g.outcome == "wrong":
        prog["wrong"][g.target] = prog["wrong"].get(g.target, 0) + 1
        if private.get("source") == "lab":
            prog["last_lab_choice"] = g.detail.get("lab_choice")
    pick = {"target": g.target, "choice": g.choice_text, "outcome": g.outcome}
    if g.target == "line" and "line" in g.detail:
        pick["line"] = g.detail["line"]                 # find_bug: which line they clicked (texts can repeat)
    prog.setdefault("picks", []).append(pick)
    st["last_target"] = g.target
    if _member(st, inst):
        _member_answered(m, g)
        return
    if _listens(m):
        tutoring.answered(_talk(m), m.facts.revision, g.target, g.choice_text, g.outcome)
        _solution_due(m)
    single = inst.purpose in SINGLE_ATTEMPT
    result = {"target": g.target, "attempt": attempt, "choice": g.choice_text}
    if inst.purpose not in NO_FEEDBACK:
        result["outcome"] = g.outcome
    if g.target == "line" and "line" in g.detail:
        result["line"] = g.detail["line"]               # the line they clicked, right or wrong (texts can repeat)
    # One try per step: a check ends at a step answered wrong, a right one goes on to
    # the next step (a challenge's fill-in asks every blank of its set; find_bug, the
    # line then the fix). An item without feedback ends at its first answer: going on
    # would say it was right (rubric_check keeps reserved items to one step).
    complete = ((single and (g.outcome != "correct" or inst.purpose in NO_FEEDBACK))
                or grading.open_target(private, prog) is None)
    result["complete"] = complete
    st["result"] = result
    st["offer"] = None
    if complete and _placement_item(st, inst):     # a warm-up answer: no marks, the next one at once
        _close(m, "answered")
        st["placement"]["answers"][private["task"]] = g.outcome
        _placement_next(m, "placement_answer")
        return
    if complete and _placement_question(st, inst):    # a starting point's question: no marks, the next one at once
        _close(m, "answered")
        _placement_logged(m, own, g.outcome, "placement_answer")
        return
    if complete:
        if inst.purpose in NO_FEEDBACK:
            key = "recorded"
        elif single:
            key = "check_right" if g.outcome == "correct" else "check_wrong"
        else:
            key = "right_done"
        game = _game_item(st, inst)
        how = _close(m, "answered" if single else "solved")
        checked = single and inst.purpose not in NO_FEEDBACK and pathway.activity(private.get("path"))
        st["screen"] = "result"
        st["explain_ok"] = (inst.item_key == C.EPISODE_ITEM and inst.purpose in HELP_PURPOSES
                            and how in ("independent", "corrected", "assisted"))
        if game:
            _game_done(m)
        elif checked:
            _check_done(m, g)
        else:
            _say(m, "explain_offer" if st["explain_ok"] else key)
        st["message"] = key
        _prepare_next(m)
        return
    st["screen"] = "task"
    if g.outcome == "correct":
        if _game_item(st, inst):
            _game_step(m, g)
        else:
            _say(m, "right_more")
        return
    teach = _teach(st)
    if teach["helped"]:
        teach["after_help"] += 1
    if private.get("source") == "ub":              # a short practice question says what the choice missed
        _short_wrong(m, g)
        return
    if private.get("source") == "lab":
        teach["choice"] = g.detail.get("lab_choice")
    teach["tags"] = list(g.misconception_candidates or [])
    _decide_in_item(m, "wrong_answer")


def _check_done(m: Move, g: grading.Graded) -> None:
    """How a check ended. A missed one says what the answer did, which gives its question away:
    help on record, so the question is never a check again (projection: `taught`)."""
    st, inst = m.state, m.inst
    w = next_rules.words()["checked"]
    if g.outcome == "correct":
        skill = (inst.private_grading.get("path") or {})["skill"]
        turns.set_turn(st, "path_check", m.facts.revision, title=w["right"]["title"],
                       text=" ".join(filter(None, (w["right"]["text"].format(about=next_rules.skill_words(skill)["about"]), _operation_word(m)))))
        return
    said = pathway.told(inst.private_grading, st["progress"]["picks"][-1])
    hid = _deliver_inline(m, inst, "explanation", "check:told") if said else None
    turns.set_turn(st, "path_missed", m.facts.revision, title=w["wrong"]["title"], help_id=hid,
                   text=w["wrong"]["text"].format(told=said).strip())


def _operation_word(m: Move) -> str | None:
    """After a right answer in a check: which operation that is done is checked since, or that the one
    the check was about still is not (standing.py). The learner took the check to find that out."""
    card = m.inst.private_grading["path"]
    before = (m.facts.profile.assessment_state or {}).get("subjects") or {}
    before = {op: (before.get(f"op:{op}") or {}).get("result") for op in course.curriculum.ALL_UNIT_OPS}
    _folded(m.db, m.facts)
    now = assessment.current(m.db, m.run.user_id, module_id=m.run.module_id, scope=m.run.scope)["judgements"]
    done = [op for op, row in course.mastery(m.db, m.run).items() if course.curriculum.op_mastered(row)]
    checked = {op for op in done if now[f"op:{op}"]["result"] == "verified"}
    about = card.get("operation") if card.get("exact") else None
    return standing.after_a_check([baseline.op_title(op) for op in course.curriculum.ALL_UNIT_OPS if op in checked and before[op] != "verified"],
                                  baseline.op_title(about) if about in done and about not in checked else None)


def _short_wrong(m: Move, g: grading.Graded) -> None:
    """A wrong choice on one of Unit 1's short questions: the reviewed-to-be line for that very
    choice, the same in every group, no model. It is help: what comes after is not on their own."""
    st, inst = m.state, m.inst
    said = (inst.private_grading.get("tell") or {}).get(g.choice_ref) or ""
    w = next_rules.words()["short_wrong"]
    p = Proposal("feedback", rule="unit_bank.tell", reason_code="retry_own", reason="What this choice missed.")
    row = decisions.create(m.db, m.run, kind="in_item", trigger="wrong_answer", status="executed", executor="rule",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=p, instance_id=inst.id, cards=[])
    hid = _deliver_inline(m, inst, "explanation", f"{inst.item_key}:{g.choice_ref}", decision_id=row.id) if said else None
    _executed(m, p, "wrong_answer", instance_id=inst.id, decision_id=row.id)
    m.rendered.append(row.id)
    st["message"] = "wrong"
    turns.set_turn(st, "short_wrong", m.facts.revision, title=w["title"], text=w["text"].format(told=said).strip(), help_id=hid)


def _member_answered(m: Move, g: grading.Graded) -> None:
    """An answer on a side item inside a teaching step."""
    inst, st = m.inst, m.state
    teach = _teach(st)
    if inst.purpose == "explain":
        _close_member(m, "answered")
        if g.outcome == "correct":
            _restore_parent(m)
            _say(m, "explain_right")
            return
        content = {"kind": "compare", "ref": f"{inst.item_key}:compare",
                   "compare": ta_items.compare(inst.private_grading["task"])}
        _deliver(m, inst, content, teach_step=False, extra={"back": "result"})
        _say(m, "explain_wrong")
        return
    if inst.purpose == "probe":
        choice = g.detail.get("lab_choice")
        if inst.item_key == "lab:Q1":
            teach["q1"] = choice
        _close_member(m, "answered")
        _restore_parent(m)
        _decide_in_item(m, "probe_answered", member=inst.item_key, member_choice=choice)
        return
    if g.outcome == "correct":
        teach["member_wrong"] = 0
        _close_member(m, "solved")
        _restore_parent(m)
        _decide_in_item(m, "guided_answered", member=inst.item_key, outcome="correct")
        return
    teach["member_wrong"] += 1
    _decide_in_item(m, "guided_answered", member=inst.item_key, outcome="wrong")


def _open_episode(m: Move, inst: TeachingInstance) -> None:
    """A difficulty begins (doc 5.2): the first wrong answer or help request on an
    item. Every later fact about the item carries the episode id until it closes.
    An item put on screen inside the episode (`members`) opens no second one."""
    ep = m.state.get("episode") or {}
    if inst.id == ep.get("instance") or inst.id in (ep.get("members") or []):
        return
    m.state["episode"] = {"id": ev.new_id("ep"), "instance": inst.id, "members": []}
    m.state["teach"] = None
    m.facts.episode = m.state["episode"]


def _close(m: Move, reason: str) -> str:
    inst, st = m.inst, m.state
    how = _how(m.db, m.run, inst, st["progress"], reason)
    ours = course.counts_for_course(m.run, inst)
    counted = ours and course.cut_off_counts(m.run, reason, st["progress"])
    inst.status = "closed"
    inst.closed_at = ev.now()
    m.facts.add("item_closed", {"reason": reason, "how": how,
                                "attempts": dict(st["progress"]["attempts"]),
                                "helps": list(st["progress"]["helps"]),
                                **({"in_course": False} if ours and not counted else {})}, instance_id=inst.id)
    if (st.get("episode") or {}).get("instance") == inst.id:
        st["episode"] = None                      # the item closed, and its episode with it
        m.facts.episode = None
    st["teach"] = None
    if _placement_item(st, inst) or _placement_question(st, inst):
        return how                                 # a warm-up or placement question: not in a lesson's list, no record
    credit = (course.record(m.db, m.run, inst, st["progress"], how,
                            scaffold_level=(st.get("game") or {}).get("max_level")) if counted else None)
    entry = {"instance": inst.id, "item_key": inst.item_key, "purpose": inst.purpose,
             "title": inst.public_payload.get("title"), "how": how, "how_text": HOW.get(how),
             "attempts": sum(st["progress"]["attempts"].values()), "helps": len(st["progress"]["helps"]),
             # "corrected" also covers right on the first try on an item seen before: the recap
             # must not tell that student they needed another try
             "retried": bool(st["progress"]["wrong"])}
    mine = inst.private_grading.get("path") or {}
    if pathway.activity(mine):                      # one Mira put in: next_step counts them
        entry["extra"] = {"for": mine["for"], "skill": mine.get("skill")}
    if credit is not None:
        entry["course"] = {k: credit.get(k) for k in ("operation", "passed", "errors", "xp_gained", "purpose",
                                                      "question_type", "ceiling_before", "ceiling", "active",
                                                      "mastered_before", "mastered", "unit_done", "next_unit")}
    st["course"] = entry.get("course")              # this question's, never an earlier one's
    st["finished"].append(entry)
    return how


def _close_member(m: Move, reason: str) -> None:
    """A side item leaves the screen (answered, done, left for a demo, declined). It
    is recorded like any item but never joins the plan's list."""
    inst, st = m.inst, m.state
    if inst is None or inst.status == "closed":
        return
    prog = st["progress"]
    targets = inst.private_grading.get("targets") or []
    if inst.purpose in ("probe", "explain"):
        how = "recorded" if prog["attempts"] else "skipped"       # left before answering: nothing recorded
    elif all(t in prog["solved"] for t in targets):
        how = "guided"
    else:
        how = "skipped" if reason in ("declined", "skipped") else "missed"
    inst.status = "closed"
    inst.closed_at = ev.now()
    m.facts.add("item_closed", {"reason": reason, "how": how, "attempts": dict(prog["attempts"]),
                                "helps": list(prog["helps"]), "side": True}, instance_id=inst.id)


def _how(db: Session, run: TeachingRun, inst: TeachingInstance, prog: dict, reason: str) -> str:
    """How this item went, from what happened on it (the summary's words; TA2's
    evidence rules decide what it counts for)."""
    if reason == "skipped" or reason in LEFT or reason in INTERRUPTING:
        return "skipped"
    if inst.purpose == "assessment":
        return "saved"
    if inst.purpose in NO_FEEDBACK:
        return "recorded"
    targets = inst.private_grading.get("targets") or []
    if any(t not in prog["solved"] for t in targets):
        return "missed"
    if prog["helps"]:
        return "assisted"
    seen = any(_prior_exposures(db, run, inst, k) for k in (inst.private_grading.get("target_keys") or {}).values())
    if not prog["wrong"] and not seen:
        return "independent"
    return "corrected"


# ── inside an item: the teacher's decisions ────────────────────────────────────

def _parent_inst(m: Move) -> TeachingInstance | None:
    st = m.state
    if st.get("parent"):
        return m.db.get(TeachingInstance, st["parent"]["instance"])
    return m.inst


def _situation(m: Move, trigger: str, **extra) -> C.ItemSituation:
    st = m.state
    parent = _parent_inst(m)
    pst = st["parent"] if st.get("parent") else st
    prog = pst.get("progress") or {}
    teach = _teach(st)
    return C.ItemSituation(
        parent_key=parent.item_key, operation=parent.private_grading.get("operation"), trigger=trigger,
        member=extra.get("member"), member_choice=extra.get("member_choice"), outcome=extra.get("outcome"),
        choice=teach.get("choice"), wrong_on_step=(prog.get("wrong") or {}).get(pst.get("last_target"), 0),
        help_purpose=parent.purpose in HELP_PURPOSES, declined=bool(pst.get("declined")),
        accepted=bool(teach.get("accepted")), asked=teach.get("asked", 0), q1=teach.get("q1"),
        helped=tuple(teach.get("helped") or ()), after_help=teach.get("after_help", 0),
        member_wrong=teach.get("member_wrong", 0), last_demo=extra.get("last_demo"))


def _pick_tags(m: Move) -> list[str]:
    """The misconceptions execution tagged on the last wrong pick of the student's own item,
    as a decision may start from them: none once that item was found faulty."""
    tags = list((m.state.get("teach") or {}).get("tags") or [])
    on = _parent_inst(m)
    if tags and on is not None and on.id in ev.withdrawn(m.db, m.run.user_id, m.run.module_id, m.run.scope):
        return []
    return tags


def _unresolved(m: Move) -> tuple:
    ms = m.facts.profile.misconception_states or {}
    return tuple(sorted(k for k, v in ms.items() if (v or {}).get("status") in ("active", "suspected")))


def _decide_in_item(m: Move, trigger: str, **extra) -> None:
    """What the teacher does about this step: the rule now, or (an agent run) the
    planner after the response while the page waits (`pending`)."""
    st = m.state
    game_item = trigger == "wrong_answer" and _game_item(st, m.inst)
    mode = decisions.mode_for(m.run)
    if game_item and _mira(m.run):
        _decide_lesson(m, trigger)              # Group B on a lesson question (contract v2), with a model or without
        return
    s = _situation(m, trigger, **extra)
    resources = C.in_item(s)
    if game_item:
        # Group A inside a lesson question (what a student sees in shadow mode, too): the game's own rule
        rule = _with_chain(m, baseline.decide(st.get("game") or baseline.fresh(m.inst.private_grading.get("emotion")),
                                              sum(st["progress"]["wrong"].values())))
    else:
        rule = RulePolicy().in_item(s, resources)
    limited = decisions.limit_reason(m.db, m.run) if mode in ("agent", "shadow") else None
    inp = None
    if mode in ("agent", "shadow") and not limited:
        _sync_state(m)
        if game_item:                           # shadow: what Group B's planner would be asked
            inp = _lesson_input(m, trigger)
        else:
            check = (_parent_inst(m).purpose in SINGLE_ATTEMPT)
            unresolved = (_unresolved(m) if decisions.memory_mode(m.run) == "structured"
                          else decisions.run_tags(m.db, m.run))
            inp = decisions.input_in_item(m.db, m.run, s, resources, tags=_pick_tags(m),
                                          unresolved=unresolved, used=decisions.used(m.db, m.run.id), check=check)
    current = st.get("instance")
    if mode == "agent" and not limited:
        row = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="requested",
                               base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=rule,
                               inp=inp, instance_id=current)
        m.facts.add("decision_requested", {"decision_id": row.id, "kind": "in_item", "trigger": trigger,
                                           "policy": m.run.assigned_policy}, instance_id=current, decision_id=row.id)
        st["pending"] = {"decision": row.id, "trigger": trigger, "deadline": decisions.deadline()}
        if trigger == "wrong_answer":
            st["message"] = "wrong"
        turns.set_turn(st, "thinking", m.facts.revision)
        return
    row = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="executed", executor="rule",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=rule,
                           instance_id=current, cards=[{"id": r["id"], "action": r["action"]} for r in resources])
    if limited and mode == "agent":
        _fallback(m, row, limited, current)
    else:
        _if_switched_off(m, row, current)
    _execute_in_item(m, rule, row.id, "rule", trigger)
    if mode == "shadow" and not limited:
        shadow = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="shadow",
                                  base_revision=row.base_revision, as_of_seq=row.as_of_seq, rule=rule, inp=inp,
                                  instance_id=current)
        m.rendered.append(shadow.id)


def _execute_in_item(m: Move, p: Proposal, decision_id: str, executor: str, trigger: str, *,
                     always_record: bool = False) -> None:
    """An in-item decision onto the screen. The rule's plain "let them retry" is no
    fact (TA1 wrote none); everything else is an action_executed fact."""
    st = m.state
    on = _parent_inst(m)
    if decision_id:
        m.rendered.append(decision_id)
    if executor == "agent" or always_record or p.action != "retry":
        _executed(m, p, trigger, instance_id=on.id if on is not None else None, decision_id=decision_id,
                  executor=executor)
    a = p.action
    if a == "feedback":
        _game_feedback(m, p, decision_id)
        return
    if _game_item(st, m.inst):                  # Group B on a lesson question, or the rule in its place
        _lesson_execute(m, p, decision_id, executor, trigger)
        return
    if a == "offer":
        r = C.resource(p.candidate, on.private_grading.get("operation") if on is not None else None)
        st["offer"] = {"help": OFFER_KIND.get(r[0], "hint"), "resource": p.candidate, "ref": r[1], "action": r[0],
                       "target": st.get("last_target"), "decision": decision_id}
        _say(m, turns.OFFER_LINE.get(p.candidate, "wrong_offer"))
        if p.candidate == "res-hint":
            st["message"] = "wrong_offer"
        return
    if a in ("ask", "repair"):
        _put_member(m, p.ref, decision_id)
        return
    if a in ("demonstrate", "explain", "video"):
        _teach_help(m, a, p.ref, decision_id)
        return
    if a == "back":
        key = {"probe.q2_null": "slip"}.get(p.rule, "back")
        if p.rule == "aside.done" and (p.basis or {}).get("side") in ("lab:repair", "lab:oneNode"):
            key = "repaired"
        _back(m, key)
        return
    if a == "pause":
        m.facts.add("paused", {"from": st["screen"], "by": "teacher"}, instance_id=st.get("instance"))
        st.update(paused_from=st["screen"], screen="paused")
        _say(m, "paused")
        return
    # retry: stay on what is on screen
    if _member(st, m.inst):
        link = (m.inst.public_payload.get("pick") == "link")
        _say(m, "not_yet_link" if link else "not_yet")
    else:
        _say(m, "wrong")


def _save_parent(m: Move) -> None:
    st = m.state
    if st.get("parent"):
        return
    saved = {k: copy.deepcopy(st.get(k)) for k in PARENT_KEYS}
    if saved["screen"] == "help":
        saved["screen"], saved["help"] = "task", None
    saved["title"] = m.inst.public_payload.get("title") if m.inst is not None else None
    st["parent"] = saved
    st["parent_key"] = m.inst.item_key if m.inst is not None else None


def _restore_parent(m: Move) -> None:
    st = m.state
    par = st.get("parent")
    if not par:
        return
    for k in PARENT_KEYS:
        st[k] = copy.deepcopy(par.get(k))
    st["parent"] = None
    m.inst = m.db.get(TeachingInstance, st["instance"]) if st.get("instance") else None


def _put_member(m: Move, ref: str, decision_id: str | None) -> None:
    """A side item on screen inside the episode; the student's own item waits, their
    progress kept."""
    st = m.state
    if st.get("parent") and _member(st, m.inst):
        _close_member(m, "left")
    _save_parent(m)
    task = ref.split(":", 1)[1]
    source = ref.split(":", 1)[0]
    if source == "ta":
        purpose = "explain"
    else:
        purpose = "probe" if LAB_TASKS[task].phase == "probe" else "guided"
    inst = _prepare(m, Proposal("ask", ref, purpose, rule="side"), member=True, decision_id=decision_id)
    _issue(m, inst, member=True)
    teach = _teach(st)
    if purpose == "probe":
        teach["asked"] = teach.get("asked", 0) + 1
    elif purpose == "guided":
        teach["helped"].append(ref)
        teach["member_wrong"] = 0
    st["why"] = None
    _say(m, turns.RESOURCE_LINE.get(ref, "explain_ask" if purpose == "explain" else "back"))


def _back(m: Move, key: str = "back") -> None:
    if _member(m.state, m.inst):
        _close_member(m, "left")
    _restore_parent(m)
    m.state.update(result=None, offer=None, help=None, screen="task" if m.state.get("instance") else m.state["screen"])
    _say(m, key)


def _teach_help(m: Move, action: str, ref: str | None, decision_id: str | None) -> None:
    """A demo, a hint or a video, delivered by the teacher as help on the student's
    own item (the open step and the later steps it covers)."""
    st = m.state
    if _member(st, m.inst):
        _close_member(m, "left")
    _restore_parent(m)
    inst = m.inst
    target = grading.open_target(inst.private_grading, st["progress"])
    if action == "demonstrate":
        task = ref.split(":", 1)[1]
        content = {"kind": "demo", "ref": ref, "demo": lab._public_task(task)}
        _teach(st)["last_demo"] = ref
        key = turns.RESOURCE_LINE.get(ref, "demo_yours")
    elif action == "video":
        concept = (ref or "").split(":", 1)[-1]
        from ..tutor_agent import CONCEPT_RESOURCE_LIBRARY
        vids = CONCEPT_RESOURCE_LIBRARY.get(concept) or []
        v = vids[0] if isinstance(vids, list) and vids else (vids if isinstance(vids, dict) else {})
        content = {"kind": "video", "ref": ref, "video": {"title": v.get("title"), "url": v.get("url")}}
        key = "video"
    else:
        content = _help_content(inst, st, target, demo_ok=False)
        key = "hint"
    _deliver(m, inst, content, teach_step=action == "demonstrate", decision_id=decision_id)
    _teach(st)["helped"].append(content["ref"])
    _say(m, key)


def _deliver(m: Move, inst: TeachingInstance, content: dict, *, teach_step: bool, decision_id: str | None = None,
             extra: dict | None = None) -> None:
    st = m.state
    target = grading.open_target(inst.private_grading, st["progress"]) or st.get("last_target")
    help_id = ev.new_id("th")
    m.facts.add("help_delivered", {"help_id": help_id, "help_kind": content["kind"], "ref": content["ref"],
                                   "target": target, "item_key": inst.item_key, "by": "teacher",
                                   "step": grading.step_of(inst.private_grading, target),
                                   "covers": grading.covered(inst.private_grading, st["progress"], target)},
                instance_id=inst.id, decision_id=decision_id)
    st["progress"]["helps"].append(help_id)
    public = {"help_id": help_id, "kind": content["kind"], "teach": teach_step}
    public.update({k: content[k] for k in ("text", "demo", "video", "compare") if k in content})
    public.update(extra or {})
    st.update(screen="help", help=public, offer=None)


# ── a lesson question: the game's own teaching (Group A, baseline.py) ──────────

def _deliver_inline(m: Move, inst: TeachingInstance, kind: str, ref: str, *, decision_id: str | None = None,
                    covers: list | None = None, by: str = "teacher", extra: dict | None = None) -> str:
    """Help that comes with Mira's line or opens over the board (the step's hint, the
    consequence of an answer, the animation, the final hint): recorded like any help,
    while the board stays on screen. The page confirms it was shown (help_id)."""
    st = m.state
    prog = st["progress"]
    target = grading.open_target(inst.private_grading, prog) or st.get("last_target")
    hid = ev.new_id("th")
    m.facts.add("help_delivered", {"help_id": hid, "help_kind": kind, "ref": ref, "target": target,
                                   "item_key": inst.item_key, "by": by, "inline": True,
                                   "step": grading.step_of(inst.private_grading, target),
                                   "covers": covers if covers is not None
                                   else grading.covered(inst.private_grading, prog, target), **(extra or {})},
                instance_id=inst.id, decision_id=decision_id)
    prog["helps"].append(hid)
    return hid


def _kcs(inst: TeachingInstance) -> list[str]:
    """The skills an exercise asks about, step by step."""
    priv = inst.private_grading
    return sorted({sm.kc for t in priv.get("targets") or ()
                   if (sm := catalog.target_map(inst.item_key, t, step=grading.step_of(priv, t))) is not None})


def _explained_after(m: Move, inst: TeachingInstance, kind: str, decision_id: str | None, ref: str | None = None) -> str:
    """Mira's own words about a question that is over. They help with nothing in it, and they can
    explain any skill it asked about: on record as that, so an answer to a check on one of them
    within the day is not one on their own (projection: `told`), and no check on it is served."""
    hid = ev.new_id("th")
    m.facts.add("help_delivered", {"help_id": hid, "help_kind": kind, "ref": ref or f"mira:{kind}", "target": None, "item_key": inst.item_key,
                                   "by": "student", "inline": True, "step": None, "covers": [], "skills": _kcs(inst)},
                instance_id=inst.id, decision_id=decision_id)
    return hid


def _open_targets(inst: TeachingInstance, prog: dict) -> list[str]:
    solved = prog.get("solved") or {}
    return [t for t in inst.private_grading.get("targets") or [] if t not in solved]


LOOK = "Let’s look at your answer"


def _game_feedback(m: Move, p: Proposal, decision_id: str | None) -> None:
    """Group A's answer to a wrong answer (baseline.decide): the step's hint as Mira's
    line, the animation on the first one, what the answer does on this list on the
    second, the final hint made available at scaffold 4."""
    st, inst = m.state, m.inst
    priv, prog = inst.private_grading, st["progress"]
    game = st.get("game") or baseline.fresh(priv.get("emotion"))
    st["game"] = game
    b = p.basis or {}
    pick = next(x for x in reversed(prog["picks"]) if x.get("outcome") == "wrong")
    target = grading.open_target(priv, prog)
    content = _help_content(inst, st, target)
    said = baseline.feedback(priv, pick, prog["wrong"].get(pick["target"], 0), content, priv.get("valid_orders"),
                             push=bool(b.get("push")))
    mine = b.get("chain")
    if mine:                                     # the part of the list their answer loses (TA6.6 F)
        game["contrasted"] = game.get("contrasted") or mine["say"] == "contrast"
        said = {"title": next_rules.words()["repeat"]["title"] if mine["say"] == "contrast" else LOOK,
                "text": mine["text"], "help": "consequence", "push": bool(b.get("push"))}
    title, text = said["title"], said["text"]
    hid = (_deliver_inline(m, inst, said["help"], content["ref"], decision_id=decision_id)
           if said["help"] else None)
    if b.get("animation"):
        aid = _deliver_inline(m, inst, "animation", f"animation:{priv['operation']}", decision_id=decision_id,
                              covers=_open_targets(inst, prog))
        st["effect"] = {"kind": "animation", "help_id": aid, "operation": priv["operation"],
                        "rev": m.facts.revision}
        game["animated"] = True
    if b.get("push"):
        game["pushed"] = True                    # once per question, said or not (as the game's push)
    if b.get("final_hint"):
        game["final_ready"] = True
        text = f"{text} {baseline.FINAL_HINT_NOTE}"
    game["max_level"] = max(game.get("max_level") or 0, b.get("level") or 0)
    st["message"] = "wrong"
    turns.set_turn(st, "game_push" if said["push"] else "game_wrong", m.facts.revision, text=text,
                   title=title, help_id=hid)
    if mine and mine["say"] == "contrast":
        _speaks_of_earlier(m)
    _note_said(m, p, "rule", target)


def _game_hint(m: Move, content: dict, *, lead: str | None = None, title: str | None = None,
               decision_id: str | None = None, by: str = "student") -> None:
    """Help the student asked for on a lesson question (the button or a typed question):
    the step's hint as Mira's line, recorded like any help; the board stays. Group B's
    planner may say a line of its own before it (`lead`) and title it; `by` = who asked
    (the teacher, after a wrong answer)."""
    st, inst = m.state, m.inst
    priv = inst.private_grading
    hid = _deliver_inline(m, inst, content["kind"], content["ref"], decision_id=decision_id, by=by)
    st["declined"] = False                       # asking for help lifts "I'll fix it myself"
    teach = _teach(st)
    teach["accepted"] = True
    teach["helped"].append(content["ref"])
    last = _last_wrong(st, "order")
    hint_title, text = baseline.hint_line(priv, content, priv.get("valid_orders"),
                                          last["choice"].split("\n") if last else None)
    if lead:
        text = f"{lead} {text}".strip()
    st.update(offer=None, message=None)
    turns.set_turn(st, "game_hint", m.facts.revision, text=text, title=title or hint_title, help_id=hid)


def _game_step(m: Move, g: grading.Graded) -> None:
    st = m.state
    pick = st["progress"]["picks"][-1]
    title, text = baseline.step_line(m.inst.private_grading, pick,
                                     corrected=st["progress"]["wrong"].get(g.target, 0) > 0)
    st["message"] = "right_more"
    if st.get("game"):
        st["game"]["final"] = None               # a final hint shown was for the step just solved
    turns.set_turn(st, "game_step", m.facts.revision, text=text, title=title)


def _unlock_due(st: dict, credit: dict | None) -> dict | None:
    """A question type the student has unlocked but is not playing: offered when it was
    just unlocked, or once per lesson for an older gap (they chose to stay before)."""
    if not credit or credit.get("purpose") == "review" or not credit.get("operation"):
        return None
    ceiling, active = credit.get("ceiling") or 0, credit.get("active") or 0
    if ceiling <= active:
        return None
    fresh = ceiling > (credit.get("ceiling_before") or 0)
    if not fresh and (st.get("unlock_asked") or {}).get(credit["operation"]) == ceiling:
        since = len(st["finished"]) - (st.get("unlock_asked_at") or {}).get(credit["operation"], 0)
        if not runtime.path_on() or since < next_rules.limit("type_offered_again_after"):
            return None                                # with Mira's next steps: again after a few more questions
    return {"operation": credit["operation"], "active": active, "ceiling": ceiling, "fresh": fresh}


def _game_done(m: Move) -> None:
    """The question is done: the game's completion line, then the course's news (an
    operation mastered, a unit finished) and a newly open question type (the student
    chooses: advance / stay)."""
    st, inst = m.state, m.inst
    prog = st["progress"]
    title, text = baseline.done_line(inst.private_grading["qtype"], sum(prog["wrong"].values()),
                                     bool(prog["helps"]))
    if (st.get("game") or {}).get("solution"):
        title, text = solution.DONE
    parts, buttons = [text], None
    credit = st.get("course")
    news = None
    if credit and baseline.mastery_news(credit):       # done is the course's word; checked is the rubric's, judged now
        _folded(m.db, m.facts)
        judged = assessment.current(m.db, m.run.user_id, module_id=m.run.module_id, scope=m.run.scope)["judgements"]
        news = baseline.mastery_news(credit, judged.get(f"op:{credit.get('operation')}"), beside=runtime.path_on())
    if news:
        title = news[0]
        parts.append(news[1])
    unlock = _unlock_due(st, credit)
    if unlock:
        title, line, buttons = baseline.unlock_line(unlock["operation"], unlock["active"], unlock["ceiling"],
                                                    unlock["fresh"])
        parts.append(line)
        st["unlock"] = unlock
        st.setdefault("unlock_asked", {})[unlock["operation"]] = unlock["ceiling"]
        st.setdefault("unlock_asked_at", {})[unlock["operation"]] = len(st["finished"])
    turns.set_turn(st, "game_done", m.facts.revision, text=" ".join(parts), title=title, buttons=buttons)


# ── a lesson question in Group B (TA6.5 phase C, contract v2) ─────────────────

LESSON_HELP = {"explain": "explanation", "ask": "question", "smaller_example": "example"}
OFFER_BUTTONS = {"res-hint": (("accept", "Show me a hint"), ("decline", "I'll keep going")),
                 "res-anim": (("accept", "Show me"), ("decline", "I'll keep going"))}


def _game_state(m: Move) -> dict:
    st = m.state
    if not st.get("game"):
        st["game"] = baseline.fresh(m.inst.private_grading.get("emotion"))
    return st["game"]


def _declined_here(st: dict, target: str | None) -> bool:
    """ "I'll fix it myself" on this step of this question (a lesson question's decline
    is about the step the offer was for)."""
    return bool(st.get("declined")) and target is not None and st.get("declined_on") == target


def _turn_buttons(st: dict) -> list | None:
    t = st.get("turn") or {}
    if t.get("buttons") is not None:
        return [list(b) for b in t["buttons"]]
    line = turns.LINES.get(t.get("key") or "")
    return [list(b) for b in line[2]] if line and line[2] else None


def _hint_said(game: dict, text: str | None) -> bool:
    """Has this hint been read out on this question already? The student has it: said again, it teaches nothing."""
    norm = " ".join((text or "").split())
    return bool(norm) and any(norm in " ".join(f"{s.get('text') or ''} {s.get('question') or ''}".split()) for s in game.get("said") or [])


def _note_said(m: Move, p: Proposal, executor: str, step: str | None) -> None:
    """Mira's line on a lesson question, kept for the rest of this conversation: what she
    said and how it was meant (the repetition checks, a strategy that did not help, the page's
    earlier lines). Group A keeps nothing."""
    if not _listens(m):
        return
    t = m.state.get("turn") or {}
    game = _game_state(m)
    said = list(game.get("said") or [])
    said.append({"rev": m.facts.revision, "step": step, "action": p.action, "strategy": p.strategy,
                 "by": "model" if executor == "agent" else "rule", "text": t.get("text") or "",
                 "question": t.get("question"), "title": t.get("title"),
                 **({"video": {k: t["video"][k] for k in ("id", "title", "url")}} if t.get("video") else {})})
    game["said"] = said[-lesson_teacher.SAID_KEEP:]


def _final_ok(game: dict, errors: int, trigger: str) -> bool:
    """The final hint is open on this question, or opens with this wrong answer
    (scaffold 4 after three wrong answers): the rule's, in both groups."""
    if game.get("final_ready"):
        return True
    return (trigger == "wrong_answer"
            and baseline.final_hint_ok(baseline.scaffold(game.get("emotion"), errors), errors))


# ── Mira as a teacher (Group B on a lesson question: tutoring.py) ──────────────

@dataclass(frozen=True)
class Now:
    """One moment of teaching: what the student said, where the exercise stands, and what goes with the reply."""
    r: tutoring.Reading | None
    s: tutoring.Scene
    video: dict | None
    solution: bool
    how: dict | None                              # the way to explain it that this learner's earlier lessons speak for
    line: tutoring.Line                           # what she says without a model
    example: dict | None                          # the one small list of this moment: hers, the model's and the checks'


def _mira(run: TeachingRun) -> bool:
    """Does Group B's Mira speak in this plan? With the model, or in her own reviewed-to-be words when
    it is switched off, fails or gives nothing usable. In shadow mode Group A's lines are on the page."""
    return decisions.mode_for(run) == "agent" or decisions.switched_off(run)


def _listens(m: Move) -> bool:
    """Is the conversation on this question kept (tutoring's labels, never the student's words)? In
    Group B, in shadow mode too: the planner is asked with it. Group A keeps nothing."""
    return _game_item(m.state, m.inst) and (_mira(m.run) or decisions.mode_for(m.run) == "shadow")


def _talk(m: Move) -> dict:
    game = _game_state(m)
    game["talk"] = tutoring.talk_of(game)
    return game["talk"]


def _read(st: dict, inst: TeachingInstance, text: str | None) -> tutoring.Reading:
    """What a typed message on this exercise does. The text is looked at here and not kept."""
    priv, prog = inst.private_grading, st["progress"]
    g = lesson_teacher.guard_material(priv, prog, final_ok=False, said=[], runs=[], example=None)
    return tutoring.read(text, lesson_teacher.asked_about(text, g), lesson_teacher.options_shown(priv, prog),
                         tutoring.shown_last(tutoring.talk_of(st.get("game"))))


def _solution_due(m: Move, video: bool = False) -> bool:
    """Whether the whole solution can be opened (or is), worked out again after every try and message."""
    st, inst = m.state, m.inst
    game = _game_state(m)
    if not _mira(m.run):
        return False
    if game.get("solution"):
        game["solution_ready"] = False                # open already: nothing left to open
        return True
    game["solution_ready"] = solution.due(inst.private_grading, st["progress"], tutoring.talk_of(game), inst.purpose, video)
    return game["solution_ready"]


def _now(m: Move, trigger: str, r: tutoring.Reading | None = None) -> Now:
    st, inst = m.state, m.inst
    priv, prog = inst.private_grading, st["progress"]
    target = grading.open_target(priv, prog)
    content = _help_content(inst, st, target) if target is not None else {}
    hint = content.get("text") if priv["qtype"] == "ordering" or (content.get("ref") or "").startswith("step_hint") else None
    s = tutoring.scene(priv, prog, None if _hint_said(_game_state(m), hint) else hint)
    talk = _talk(m)
    video = tutoring.choose_video(r, s, talk, st.get("videos") or (), wrong_here=prog["wrong"].get(target, 0)) if _mira(m.run) else None
    whole = _solution_due(m, video is not None)
    if video and whole and not _game_state(m).get("solution_said") and not (r is not None and r.has("video")):
        video = None                                    # one new thing at a time: the solution is about to be spoken of
    how = _way_to_explain(m, trigger, r, s, talk)
    if how:                                             # new numbers, not those of the example they had
        s = replace(s, avoid=(*s.avoid, *how["numbers"]))
    line = tutoring.teach(trigger, r, s, talk, pick=lesson_teacher.last_wrong(prog, s.target), priv=priv, prog=prog, video=video, solution=whole,
                          offered=bool(_game_state(m).get("solution_said")), how=how)
    return Now(r, s, video, whole, how, line, tutoring.one_example(line, r, s, talk, how))


def _way_to_explain(m: Move, trigger: str, r: tutoring.Reading | None, s: tutoring.Scene, talk: dict) -> dict | None:
    """The way to explain the idea they ask about, chosen once for the model's line and for the one that
    takes its place. Only on practice (a check gets no help), and only from what this plan may read."""
    topic = tutoring.asks_what_it_is(r, talk) if trigger == "question" and s.phase != "done" else None
    if topic is None or topic not in tutoring.in_play(r, talk, s) or not _game_item(m.state, m.inst):
        return None
    priv, prog = m.inst.private_grading, m.state["progress"]
    return decisions.how_to_explain(m.db, m.run, topic, here=m.inst.id, possible=tutoring.possible(topic, priv, prog, s, talk),
                                    used=tutoring.tried(talk, topic), lost=r.has("confused", "still_confused", "unsure"))


def _heard(m: Move, target: str | None, r: tutoring.Reading) -> dict:
    """A typed message onto the conversation's labels, and what it says of the last explanation as a fact
    of its own (`explanation_feedback`): the next lesson can read that, and never their words."""
    talk = _talk(m)
    for f in tutoring.feedback(talk, target, r) if _mira(m.run) else ():
        m.facts.add("explanation_feedback", dict(f, item_key=m.inst.item_key, version=tutoring.VERSION), instance_id=m.inst.id,
                    decision_id=f["source"]["decision"])
    return tutoring.heard(talk, m.facts.revision, target, r)


STRATEGY_OF = {"effect": "consequence", "why_wrong": "consequence", "idea": "consequence", "line": "worked_step", "definition": "direct_explanation",
               "claim": "contrastive_explanation", "understood": "brief_feedback", "step": "worked_step", "back": "worked_step", "lost": "direct_explanation",
               "demand": "direct_explanation", "solution": "brief_feedback"}


def _mira_rule(m: Move, trigger: str, now: Now) -> Proposal:
    """What Mira teaches without a model: tutoring.teach on this moment (`now.line`), read by the same checks as a
    model's line. She goes on from what was said, and never answers with a list of what she can do."""
    st, inst = m.state, m.inst
    priv, prog = inst.private_grading, st["progress"]
    line = now.line
    text, title, question, basis = line.text, line.title, line.question, {"how": now.how} if now.how else {}
    lost, before = _lost_here(m) if trigger == "wrong_answer" else (None, False)
    game = _game_state(m)
    if lost is not None and before and not game.get("contrasted"):       # the same slip as in an earlier question: what it did, once
        need = f" {tutoring._need(now.s)}" if tutoring._need(now.s) else ""
        text, title, question = f"{chain.contrast(lost)}{need}", next_rules.words()["repeat"]["title"], None
        basis["chain"] = {"say": "contrast", **chain.facts(lost)}
        line = replace(line, what=((now.s.ideas[0], "board"),), example=None)       # said in place of her line: what that explained was not
    g = lesson_teacher.guard_material(priv, prog, final_ok=False, said=[], runs=[], example=None, asked_line=now.r.line if now.r else None,
                                      theirs=(now.r.proposes,) if now.r and now.r.proposes and now.r.reasoned else ())
    found = delivery.leaks(" ".join(x for x in (title, text, question) if x), g)
    if found:                                          # never seen in the checks over the whole bank; then only what is surely fine
        log.warning("tutoring: a fallback line was held back (%s, %s, %s)", line.kind, now.s.phase, found)
        title, text, question = "Where things stand", " ".join(x for x in (tutoring._now(now.s), tutoring._need(now.s)) if x) or tutoring._hunt_way(now.s), None
        line = tutoring.Line(title, text, kind="held")
    example = any(w == "example" for _, w in line.what) and trigger != "wrong_answer" and line.kind not in ("video", "definition")
    basis["mira"] = {"version": tutoring.VERSION, "kind": line.kind, "what": [list(x) for x in line.what], "job": line.job, "example": (line.example or {}).get("key"),
                     **({"numbers": list(line.example["values"])} if line.example else {}), "video": now.video if line.video or (now.video and now.r is not None and now.r.has("video")) else None}
    return Proposal("smaller_example" if example else "explain", rule=f"mira.{line.kind}", basis=basis,
                    reason_code="answer_question" if trigger == "question" else "offer_help" if trigger == "help" else "diagnose_hypothesis",
                    reason="Mira’s own teaching, no model: it goes by this exercise, its run and what was said before.",
                    strategy="smaller_example" if example else STRATEGY_OF.get(line.kind, "answer_question"),
                    delivery={"title": title, "text": text, "question": question})


def _told(m: Move, p: Proposal, executor: str, target: str | None, teaches: dict, ref: str | None) -> None:
    """What the line now on screen explained, onto the conversation's labels."""
    talk, rev = _talk(m), m.facts.revision
    t = m.state.get("turn") or {}
    video = (t.get("video") or {}).get("id")
    if executor == "rule":
        b = (p.basis or {}).get("mira") or {}
        tutoring.told(talk, rev, target, by="rule", what=b.get("what") or [], video=video, job=bool(b.get("job")), example=b.get("example"),
                      ref=ref, numbers=b.get("numbers") or ())
    else:
        text = f"{t.get('text') or ''} {t.get('question') or ''}"
        ideas, shows = teaches.get("ideas") or [], teaches.get("shows") or {}
        what = ([] if p.action in ("retry", "offer") else [[i, "animation"] for i in ideas[:1]] if p.action == "demonstrate" else
                [[i, "hint"] for i in ideas[:1]] if p.action == "hint" else tutoring.taught_by(text, p.strategy, ideas, shows))
        tiny = shows.get("example")
        tiny = tiny if tiny and delivery.explains(text, tiny["idea"], "example", shows) else None        # its steps were there, not only its numbers
        how = (p.basis or {}).get("how")
        if how:                                            # held against the words that were delivered (delivery.keeps)
            what = [[how["topic"], tutoring.WAY_OF[how["method"]]]]
        tutoring.told(talk, rev, target, by="model", what=what, video=video, job=bool(what) and p.action != "demonstrate",
                      example=tiny["key"] if tiny else None, ref=ref, numbers=tiny["values"] if tiny else ())
    _solution_due(m)


def _with_video(m: Move, video: dict | None, decision_id: str | None, by: str) -> None:
    """The video goes under the line on screen: chosen here, from the library a person made, and on
    record as recommended. That it was opened or watched is the page's to say (`shown`)."""
    st, inst = m.state, m.inst
    t = st.get("turn") or {}
    if not video or not t.get("text"):
        return
    ref = f"video:{video['id']}"
    if grading.open_target(inst.private_grading, st["progress"]) is not None:
        hid = _deliver_inline(m, inst, "video", ref, decision_id=decision_id, by=by)
    else:
        hid = _explained_after(m, inst, "video", decision_id, ref)
    if not re.search(r"\bvideo\b|\bwatch\b", t["text"], re.I):         # the model did not speak of it
        t["text"] = f"{t['text']} The video below may help too. {tutoring._watch(video)}"
    t["video"] = {**{k: video[k] for k in ("id", "title", "url", "focus")}, "help_id": hid}
    st["videos"] = [*(x for x in st.get("videos") or [] if x != video["id"]), video["id"]][-40:]


def _solution(m: Move) -> None:
    """The whole solution, opened by the student after several tries (solution.py): the exercise's own
    program, run on their list, line by line. Help on every step of it, on record with the skills and
    the kind of question: what comes right after it is not theirs alone, and the mistake that led
    here stays to be tried again another day (a follow-up is never closed by help)."""
    st, inst = m.state, m.inst
    priv, prog = inst.private_grading, st["progress"]
    content = solution.build(priv, prog)
    if content is None:
        raise Invalid("There is no worked solution for this exercise.")
    target = grading.open_target(priv, prog)
    _open_episode(m, inst)
    m.facts.add("help_requested", {"target": target, "kind": "solution", "item_key": inst.item_key, "step": grading.step_of(priv, target),
                                   "attempts": dict(prog["attempts"]), **_view_ms(m)}, instance_id=inst.id)
    hid = _deliver_inline(m, inst, "solution", solution.ref(priv), covers=list(priv.get("targets") or []), by="student",
                          extra={"operation": priv["operation"], "qtype": priv["qtype"], "kcs": _kcs(inst), "solution": solution.VERSION})
    talk = _talk(m)
    tutoring.pressed(talk, m.facts.revision, target, tutoring.OPENED["solution"])
    game = _game_state(m)
    game["solution"] = dict(content, help_id=hid, target=target)
    st.update(message=None, offer=None, declined=False)
    st.pop("declined_on", None)
    turns.set_turn(st, "game_solution", m.facts.revision, text=solution.LINE, title=solution.TITLE, help_id=hid)
    _note_said(m, Proposal("solution", rule="lesson.solution"), "rule", target)
    _solution_due(m)


def _about_this_step(st: dict, inst: TeachingInstance | None, text: str | None) -> bool:
    """Does a typed question on an open lesson question speak of a name or a value on its board, and
    has the step a hint? Then the hint answers it better than a line about how the page works
    (TA6.6 F, Group A; Group B answers in its own words: `_mira_rule`)."""
    if not runtime.path_on() or st["screen"] != "task" or not _game_item(st, inst):
        return False
    target = grading.open_target(inst.private_grading, st["progress"])
    if not _help_content(inst, st, target):
        return False
    g = lesson_teacher.guard_material(inst.private_grading, st["progress"], final_ok=False, said=[], runs=[], example=None)
    return bool(lesson_teacher.asked_about(text, g))


def _lesson_rule(m: Move, trigger: str, cls: str | None = None, text: str | None = None, now: Now | None = None) -> Proposal:
    """What runs without a model's line. In Group B Mira's own teaching (`_mira_rule`). In shadow mode
    Group A's move, which is on the page then: a question about a name or a value of this exercise
    gets the step's hint, not a line about how the page works (TA6.6 F)."""
    if _mira(m.run):
        return _mira_rule(m, trigger, now or _now(m, trigger))
    if trigger == "wrong_answer":
        return _with_chain(m, baseline.decide(_game_state(m), sum(m.state["progress"]["wrong"].values())))
    if trigger == "help":
        return Proposal("hint", rule="baseline.hint", reason_code="offer_help",
                        reason="Help asked for: the step's hint, as the game gives it.")
    if cls != "content_help" and _about_this_step(m.state, m.inst, text):
        return Proposal("hint", rule="baseline.question_hint", reason_code="answer_question", basis={"class": cls},
                        reason="A typed question about this exercise that got no usable answer: the step's hint.")
    return Proposal("reply", rule="baseline.reply", reason_code="answer_question", basis={"class": cls},
                    reason="A typed question: the reviewed reply (help asked for in words: the step's hint).")


def _lost_here(m: Move) -> tuple[chain.Loss | None, bool]:
    """What part of the list the last wrong answer loses, and whether an earlier question showed
    the same mistake and it is still open (TA6.6 F). Only what this policy may read counts."""
    st, inst = m.state, m.inst
    if not _pathed(m):
        return None, False
    prog = st["progress"]
    pick = next((x for x in reversed(prog["picks"]) if x.get("outcome") == "wrong"), None)
    lost = chain.of_pick(inst.private_grading, prog, pick)
    if lost is None:
        return None, False
    scope = pathway.scope_of(m.run.assigned_policy, m.run.id)
    return lost, pathway.seen_before(m.db, m.run, inst, _pick_tags(m), only_run=scope)


def _speaks_of_earlier(m: Move) -> None:
    """The line now on screen may name an earlier question with the same mistake. Kept beside it: what
    to say instead once that question was withdrawn (`_turn_now`), which is what their answer did."""
    lost, before = _lost_here(m)
    if lost is not None and before:
        m.state["turn"]["earlier"] = {"seq": m.facts.profile.last_seq, "mids": _pick_tags(m), "title": LOOK, "text": chain.explained(lost)}


def _turn_now(db: Session, run: TeachingRun, state: dict, inst: TeachingInstance | None) -> dict:
    """The state with the line as it may still be said. A line about an earlier question, or about why
    this one was put in, loses that part on every page made after what it speaks of was withdrawn. The
    record keeps what was said then."""
    turn = state.get("turn") or {}
    earlier = turn.get("earlier")
    if not earlier or inst is None or not pathway.corrected(db, run, earlier["seq"]):
        return state
    if "mids" in earlier:
        holds = pathway.seen_before(db, run, inst, earlier["mids"], only_run=pathway.scope_of(run.assigned_policy, run.id))
    else:
        gone = ev.withdrawn_after(db, run.user_id, run.module_id, run.scope, earlier["seq"])
        holds = not gone & ev.instances_of(db, run.user_id, run.module_id, run.scope, earlier["answers"])
    return state if holds else {**state, "turn": {**turn, "title": earlier["title"], "text": earlier["text"], "question": None}}


def _with_chain(m: Move, rule: Proposal) -> Proposal:
    """Group A's answer to a wrong answer that loses a part of the list: on the second one what
    the line did (chain.explained) in the place of the run's result; when an earlier question
    showed the same mistake, what could be reached before and after it (chain.contrast), once."""
    lost, before = _lost_here(m)
    game = m.state.get("game") or {}
    if lost is None or not (before and not game.get("contrasted") or rule.basis.get("push")):
        return rule
    say = "contrast" if before and not game.get("contrasted") else "explained"
    rule.basis = dict(rule.basis, chain={"say": say, "text": getattr(chain, say)(lost), **chain.facts(lost)})
    rule.reason += (" The same mistake as in an earlier question: the list before and after the line that loses a part of it."
                    if say == "contrast" else " What the line that loses a part of the list did.")
    return rule


def _of_this_question(m: Move, ctx: dict) -> dict:
    """The memory context with what happened on the exercise on screen marked as that. The answer she
    is asked about is on record already: read as history, it looked like an earlier mistake come back."""
    alias = ctx["trace"].get("aliases") or {}
    here = {e.id for e in ev.of_instance(m.db, m.inst.id)}
    open_now = (m.state.get("episode") or {}).get("id") if (m.state.get("episode") or {}).get("instance") == m.inst.id else None

    def mark(rows, own):
        return [dict(x, this_question=True) if own(alias.get(x.get("id"))) else x for x in rows or []]
    out = dict(ctx["context"])
    for k, own in (("facts", lambda ref: ref in here), ("episodes", lambda ref: ref is not None and ref == open_now)):
        if out.get(k):
            out[k] = mark(out[k], own)
    return out


def _lesson_input(m: Move, trigger: str, cls: str | None = None, text: str | None = None, now: Now | None = None) -> dict:
    """What Group B's planner is asked about this moment (lesson_teacher.build). `text`: a typed
    question, looked at for the names in it (lesson_teacher.asked_about) and not kept."""
    now = now or _now(m, trigger, _read(m.state, m.inst, text) if trigger == "question" else None)
    st, inst = m.state, m.inst
    priv, prog = inst.private_grading, st["progress"]
    game = _game_state(m)
    target = grading.open_target(priv, prog)
    _sync_state(m)
    m.db.flush()                                  # this move's facts: the help so far, the context
    ctx = decisions._profile_context(m.db, m.run, [])
    unresolved = _unresolved(m) if decisions.memory_mode(m.run) == "structured" else decisions.run_tags(m.db, m.run)
    lost, before = _lost_here(m) if target is not None and prog["wrong"].get(target) else (None, False)
    return lesson_teacher.build(
        priv=priv, prog=prog, game=game, trigger=trigger,
        hint=_help_content(inst, st, target) if target is not None else None,
        final_ok=_final_ok(game, sum(prog["wrong"].values()), trigger), declined=_declined_here(st, target),
        profile=_of_this_question(m, ctx), trace=ctx["trace"],
        hypotheses=C.hypotheses(_pick_tags(m), unresolved),
        used=decisions.used(m.db, m.run.id), decisions_max=decisions.MAX_DECISIONS,
        helps=ev.assistance(ev.of_instance(m.db, inst.id)), question_class=cls, asked=text,
        lost=chain.facts(lost) if lost is not None else None, seen_before=before,
        reading=now.r, scene=now.s, video=now.video, solution=now.solution, instance=inst.id, how=now.how, example=now.example)


def _decide_lesson(m: Move, trigger: str, *, cls: str | None = None, text: str | None = None,
                   r: tutoring.Reading | None = None) -> None:
    """Group B on a lesson question: a wrong answer, a request for help, a typed
    question. The planner is asked after the response (the page waits, `pending`);
    with the model switched off, over the plan's budget or the student's rate, Mira's own
    teaching runs now. After "I'll fix it myself" on this step a wrong answer gets a quiet
    line and no call. `r`: what a typed message does (tutoring.read)."""
    st, inst = m.state, m.inst
    current = st.get("instance")
    target = grading.open_target(inst.private_grading, st["progress"])
    if trigger == "wrong_answer" and _declined_here(st, target):
        p = Proposal("retry", rule="lesson.declined", reason_code="respect_decline",
                     reason="They said they would fix it themselves: a quiet line, no call.")
        row = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="executed", executor="rule",
                               base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=p,
                               instance_id=current, cards=[])
        _execute_in_item(m, p, row.id, "rule", trigger, always_record=True)
        return
    now = _now(m, trigger, r)
    rule = _lesson_rule(m, trigger, cls, text, now)
    limited = "model_off" if decisions.switched_off(m.run) else decisions.limit_reason(m.db, m.run)
    if limited:
        row = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="executed", executor="rule",
                               base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=rule,
                               instance_id=current, cards=[])
        _fallback(m, row, limited, current)
        _execute_in_item(m, rule, row.id, "rule", trigger, always_record=True)
        return
    inp = _lesson_input(m, trigger, cls, text, now)
    row = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="requested",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq, rule=rule,
                           inp=inp, instance_id=current)
    if trigger == "question":
        decisions.hold_question(row.id, text or "")
    m.facts.add("decision_requested", {"decision_id": row.id, "kind": "in_item", "trigger": trigger,
                                       "policy": m.run.assigned_policy, "contract": lesson_teacher.CONTRACT},
                instance_id=current, decision_id=row.id)
    st["pending"] = {"decision": row.id, "trigger": trigger, "deadline": decisions.deadline(lesson=True),
                     "lesson": True}
    if trigger == "wrong_answer":
        st["message"] = "wrong"
    # a finished question keeps its buttons (Next, the new question type) while Mira thinks
    turns.set_turn(st, "thinking", m.facts.revision, buttons=_turn_buttons(st) if target is None else None)


def _shadow_input(m: Move, trigger: str, cls: str | None = None, text: str | None = None) -> dict | None:
    if decisions.mode_for(m.run) != "shadow" or decisions.limit_reason(m.db, m.run):
        return None
    return _lesson_input(m, trigger, cls, text)


def _shadow_lesson(m: Move, trigger: str, inp: dict | None, *, cls: str | None = None,
                   text: str | None = None) -> TeachingDecision | None:
    """Shadow mode on a lesson question: Group A's move ran; what Group B's planner
    would do is asked after the response and only kept in its decision row."""
    if inp is None:
        return None
    row = decisions.create(m.db, m.run, kind="in_item", trigger=trigger, status="shadow",
                           base_revision=m.facts.revision, as_of_seq=m.facts.profile.last_seq,
                           rule=_lesson_rule(m, trigger, cls, text), inp=inp, instance_id=m.state.get("instance"))
    m.rendered.append(row.id)                     # Group A's move, on the page
    if trigger == "question":
        decisions.hold_question(row.id, text or "")
    return row


def _lesson_animation(m: Move, decision_id: str | None, *, by: str, title: str | None = None,
                      text: str | None = None) -> None:
    """The operation's animation over the board (help: it shows every step), with
    Mira's line."""
    st, inst = m.state, m.inst
    op = inst.private_grading["operation"]
    hid = _deliver_inline(m, inst, "animation", f"animation:{op}", decision_id=decision_id,
                          covers=_open_targets(inst, st["progress"]), by=by)
    st["effect"] = {"kind": "animation", "help_id": hid, "operation": op, "rev": m.facts.revision}
    _game_state(m)["animated"] = True
    dflt = lesson_teacher.DEFAULT["demonstrate"]
    st["message"] = None
    turns.set_turn(st, "game_teach", m.facts.revision, title=title or dflt[0], text=text or dflt[1])


def _reply_text(state: dict, inst: TeachingInstance | None, cls: str | None) -> str:
    """Group A's reviewed reply to a typed question it does not answer with help."""
    if cls == "content_help":
        purpose = inst.purpose if inst is not None else None
        return questions.REPLIES["probe" if purpose in ("probe", "diagnose", "explain") else
                                 "check" if purpose in SINGLE_ATTEMPT else "no_help_here"]
    if cls == "self_explanation":
        return questions.REPLIES["self_explanation"]
    return questions.REPLIES["other"]


def _lesson_execute(m: Move, p: Proposal, decision_id: str | None, executor: str, trigger: str) -> None:
    """A lesson question's move onto the screen, Group B's or the rule's in its place:
    Mira's line and the help it carries (recorded like any help; the board stays), the
    animation, an offer, or a quiet line. A finished question gets words only. After a
    wrong answer the final hint opens as the rule says, whoever chose the line."""
    st, inst = m.state, m.inst
    priv, prog = inst.private_grading, st["progress"]
    target = grading.open_target(priv, prog)
    said = p.delivery or {}
    title = (said.get("title") or "").strip() or None
    words = (said.get("text") or "").strip()
    question = (said.get("question") or "").strip() or None
    if question and not words:                    # a question alone is the whole line
        words, question = question, None
    by = "teacher" if trigger == "wrong_answer" else "student"
    a = p.action
    row = m.db.get(TeachingDecision, decision_id) if decision_id and executor == "agent" else None
    teaches = ((row.input or {}).get("_server") or {}).get("teaches") or {} if row is not None else {}
    if a == "hint" and _mira(m.run) and _hint_said(_game_state(m), _help_content(inst, st, target).get("text")):
        # the hint she wants was read out already: what a teacher says next, after her own words
        q = _mira_rule(m, "help", _now(m, "help"))
        words = " ".join(x for x in (words, q.delivery["text"]) if x)[:delivery.MAX_TEXT]
        title, question, a = title or q.delivery["title"], q.delivery["question"], "explain"
        p.basis = dict(p.basis or {}, hint_said=True, mira=q.basis["mira"])
        executor = "rule"
    if a != "offer":
        st["offer"] = None
    if a == "reply":                              # the rule's answer to a typed question
        if (p.basis or {}).get("class") == "content_help" and target is not None:
            _game_hint(m, _help_content(inst, st, target), decision_id=decision_id)
        else:
            turns.set_turn(st, "game_answer", m.facts.revision, title=lesson_teacher.TITLE["answer"],
                           text=_reply_text(st, inst, (p.basis or {}).get("class")),
                           buttons=_turn_buttons(st) if target is None else None)
    elif a == "hint":                             # the step's hint, after the planner's own line
        _game_hint(m, _help_content(inst, st, target), lead=words or None, title=title, decision_id=decision_id,
                   by=by)
    elif a == "demonstrate":
        _lesson_animation(m, decision_id, by=by, title=title, text=words or None)
    elif a == "offer":
        rid = p.candidate
        action = lesson_teacher.RESOURCES[rid][0]
        st["offer"] = {"help": OFFER_KIND.get(action, "hint"), "resource": rid, "ref": rid, "action": action,
                       "target": st.get("last_target"), "decision": decision_id}
        _game_state(m)["offered"] = True
        dflt = lesson_teacher.DEFAULT[f"offer-{rid}"]
        turns.set_turn(st, "game_offer", m.facts.revision, title=title or dflt[0], text=words or dflt[1],
                       buttons=OFFER_BUTTONS[rid])
    elif a == "retry":                            # a quiet line: the game's plain words, no help
        pick = lesson_teacher.last_wrong(prog, target)
        t, line, _ = baseline.wrong_line(priv, pick, prog["wrong"].get(pick["target"], 0), None,
                                         priv.get("valid_orders"))
        line = re.split(r"(?<=[.!?])\s+(?=[A-Z])", line, maxsplit=1)[0]      # they asked to be left to it: that it is wrong, and the door open
        turns.set_turn(st, "game_quiet", m.facts.revision, title=t, text=f"{line} Take your time. If you want to look at it together, just ask.")
    else:                                         # explain / ask / a smaller example: Mira's own line
        hid = None
        if target is not None:
            kind = LESSON_HELP[a]
            hid = _deliver_inline(m, inst, kind, f"mira:{kind}", decision_id=decision_id, by=by)
        elif _pathed(m):
            hid = _explained_after(m, inst, LESSON_HELP[a], decision_id)
        key = "game_ask" if a == "ask" else "game_answer" if trigger == "question" else "game_teach"
        turns.set_turn(st, key, m.facts.revision,
                       title=title or lesson_teacher.TITLE["answer" if trigger == "question" else a],
                       text=words, question=question, help_id=hid,
                       buttons=_turn_buttons(st) if target is None else None)
        if row is not None and ((row.input or {}).get("this_question") or {}).get("same_mistake_in_an_earlier_question"):
            _speaks_of_earlier(m)
        elif ((p.basis or {}).get("chain") or {}).get("say") == "contrast":
            _game_state(m)["contrasted"] = True
            _speaks_of_earlier(m)
    if a not in ("offer", "retry"):
        _with_video(m, teaches.get("video") if executor == "agent" else ((p.basis or {}).get("mira") or {}).get("video"), decision_id, by)
    if trigger == "wrong_answer":
        game = _game_state(m)
        errors = sum(prog["wrong"].values())
        level = baseline.scaffold(game.get("emotion"), errors)
        t = st.get("turn") or {}
        opens = baseline.final_hint_ok(level, errors) and not game.get("final_ready")
        whole = bool(game.get("solution_ready"))
        if opens:
            game["final_ready"] = True
        if t.get("text") and (opens or whole and not game.get("solution_said")) and "whole solution" not in t["text"]:
            note = (baseline.FINAL_HINT_NOTE if not whole else solution.NOTE_BOTH if game.get("final_ready") else solution.NOTE)
            t["text"] = f"{t['text']} {note}"
        elif t.get("text") and opens and whole:
            t["text"] = t["text"].replace(tutoring.OFFER, solution.NOTE_BOTH)      # both open now: both are named
        if whole:
            game["solution_said"] = True             # said once, when it opens
        game["max_level"] = max(game.get("max_level") or 0, level)
        st["message"] = "wrong"
    if trigger == "question" and st.get("turn"):
        st["turn"]["asked"] = True                # the page shows the question above her answer
    _note_said(m, p, executor, target)
    if _mira(m.run):
        _told(m, p, executor, target, teaches, decision_id)


def _step_back(m: Move, line: tutoring.Line, r: tutoring.Reading, target: str | None) -> None:
    """The student wants to go on without her, or has got it. One line that says so: it teaches nothing, so
    it is not on record as help, and nothing is asked of the model. Left to it, their next wrong answer
    gets the quiet line of "I'll fix it myself"; whatever they ask after that brings her back. Help
    they had before stays on record."""
    st = m.state
    if st.get("offer"):
        m.facts.add("help_declined", {"offered": st["offer"].get("help"), "target": st["offer"].get("target"), **_view_ms(m)}, instance_id=m.inst.id)
        st["offer"] = None
    if r.has("alone"):
        st.update(declined=True, declined_on=target)
    talk = _heard(m, target, r)
    turns.set_turn(st, "game_wait", m.facts.revision, title=line.title, text=line.text)
    st["turn"]["asked"] = True
    p = Proposal("retry", rule=f"mira.{line.kind}", reason_code="respect_decline", strategy="wait")
    _note_said(m, p, "rule", target)
    tutoring.told(talk, m.facts.revision, target, by="rule", what=[])
    _solution_due(m)


def _ask_lesson(db: Session, run: TeachingRun, user_id: str, body: AskRequest, digest: str, state: dict,
                inst: TeachingInstance, cls: str, asked: dict, r: tutoring.Reading) -> dict:
    """Group B: a typed question on a lesson question is a decision. The planner reads
    the question (held in memory, never stored) and Mira answers after the response;
    the page waits as for any decision. Help asked for in words is help asked for, as
    the button. What the message does (`r`) goes on the conversation's labels; its words stay in
    this process's memory while the exercise is on screen (tutoring.remember)."""
    new_rev = run.revision + 1
    if not _bump(db, run, body.revision, new_rev):
        db.rollback()
        raise Conflict("This page is out of date. Reload to see where you are.")
    _built_since(db, run, state)
    facts = ev.Facts(db, run, new_rev, request_id=body.request_id, digest=digest)
    facts.episode = state.get("episode")
    if state.get("pending"):
        decisions.discard(db, state["pending"].get("decision"))
        state["pending"] = None
    m = Move(db, run, state, inst, facts, None)
    target = grading.open_target(inst.private_grading, state["progress"])
    step_back = tutoring.quiet(r, tutoring.scene(inst.private_grading, state["progress"])) if state["screen"] == "task" else None
    facts.add("question_asked", dict(asked, answered="reply" if step_back else "teacher"), instance_id=inst.id)
    if step_back:                                    # "let me try it myself", "ok, got it": no help, no call
        _step_back(m, step_back, r, target)
        tutoring.remember(inst.id, new_rev, body.text)
        _save(m)
        _project(db, facts)
        response = {"reply": {"class": cls, "text": None, "pending": False, "in_turn": True}, "view": view(db, run)}
        _store(db, run, user_id, body.request_id, digest, response)
        return _commit(db, user_id, body.request_id, digest, response)
    if target is not None:                           # asking anything lifts "I'll do it myself"
        state["declined"] = False
        state.pop("declined_on", None)
    if cls == "content_help" and target is not None and state["screen"] == "task":
        _open_episode(m, inst)
        facts.add("help_requested", {"target": target, "offered": bool(state.get("offer")), "via": "question",
                                     "item_key": inst.item_key, "step": grading.step_of(inst.private_grading, target),
                                     "attempts": dict(state["progress"]["attempts"])}, instance_id=inst.id)
        state["offer"] = None
    tutoring.remember(inst.id, new_rev, body.text)
    _heard(m, target, r)
    _decide_lesson(m, "question", cls=cls if cls in lesson_teacher.SUBSTANTIVE else "other", text=body.text, r=r)
    _save(m)
    _project(db, facts)
    response = {"reply": {"class": cls, "text": None, "pending": bool(state.get("pending")), "in_turn": True},
                "view": view(db, run)}
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


def _reveal(m: Move) -> None:
    """The final hint, opened by the student (scaffold 4 after three wrong answers): the
    answer for the step on screen only; the steps after it stay theirs."""
    st, inst = m.state, m.inst
    prog = st["progress"]
    target = grading.open_target(inst.private_grading, prog)
    last = _last_wrong(st, "order")
    content = baseline.final_hint(inst.private_grading, target, last["choice"].split("\n") if last else None)
    if content is None:
        raise Invalid("There is no final hint for this step.")
    _open_episode(m, inst)
    m.facts.add("help_requested", {"target": target, "kind": "final_hint", "item_key": inst.item_key,
                                   "step": grading.step_of(inst.private_grading, target),
                                   "attempts": dict(prog["attempts"]), **_view_ms(m)}, instance_id=inst.id)
    hid = _deliver_inline(m, inst, "final_hint", f"final_hint:{target}", covers=[target], by="student")
    st["game"]["final"] = dict(content, target=target, help_id=hid)
    if _listens(m):
        tutoring.pressed(_talk(m), m.facts.revision, target, tutoring.OPENED["final_hint"])
    st["message"] = None
    turns.set_turn(st, "game_final", m.facts.revision, text=baseline.final_line(content),
                   title="The answer for this step", help_id=hid)
    _note_said(m, Proposal("final_hint", rule="lesson.final_hint"), "rule", target)


def _animate(m: Move) -> None:
    """The game's animation button: the whole operation, step by step, over the board.
    Help the student asked for (it shows every step). It does not count as the game's
    own opening: that still comes once, on the first wrong answer (AgenticSession's
    animAutoOpenedRef is set by the automatic opening only)."""
    st, inst = m.state, m.inst
    prog = st["progress"]
    target = grading.open_target(inst.private_grading, prog)
    _open_episode(m, inst)
    m.facts.add("help_requested", {"target": target, "kind": "animation", "item_key": inst.item_key,
                                   "step": grading.step_of(inst.private_grading, target),
                                   "attempts": dict(prog["attempts"]), **_view_ms(m)}, instance_id=inst.id)
    hid = _deliver_inline(m, inst, "animation", f"animation:{inst.private_grading['operation']}",
                          covers=_open_targets(inst, prog), by="student")
    st["effect"] = {"kind": "animation", "help_id": hid, "operation": inst.private_grading["operation"],
                    "rev": m.facts.revision}
    if _listens(m):
        tutoring.pressed(_talk(m), m.facts.revision, target, tutoring.OPENED["animation"])


def _discard_prepared(m: Move) -> None:
    """The next item chosen ahead no longer fits (the student changed their level)."""
    st = m.state
    prepared = st.get("prepared") or {}
    if prepared.get("instance"):
        p = m.db.get(TeachingInstance, prepared["instance"])
        if p is not None and p.status == "prepared":
            p.status = "discarded"
            p.closed_at = ev.now()
    decisions.discard(m.db, prepared.get("decision"), "superseded")
    st["prepared"] = None


def _level_choice(m: Move, choice: str) -> None:
    """The student's answer to a newly open question type (the game's unlock popup):
    `advance` plays it from the next question of that operation on (the game's
    level-up); `stay` keeps the type they practise. The next item is chosen again if
    the level changed."""
    st = m.state
    u = st["unlock"]
    before, after = course.choose_level(m.db, m.run, u["operation"], advance=choice == "advance")
    m.facts.add("level_chosen", {"operation": u["operation"], "choice": choice, "from": before, "to": after,
                                 "fresh": u["fresh"], **_view_ms(m)}, instance_id=st.get("instance"))
    st["unlock"] = None
    if after != before:
        st.update((st.get("next") or {}).get("said") or {})      # advice that waited behind this choice was never on the page
        _discard_prepared(m)
        _prepare_next(m)
    st["message"] = None
    turns.set_turn(st, "game_chosen", m.facts.revision, text=baseline.chosen_line(u["operation"], choice, before, after))


def _advance_level(m: Move) -> None:
    _level_choice(m, "advance")


def _stay_level(m: Move) -> None:
    _level_choice(m, "stay")


# ── student moves ──────────────────────────────────────────────────────────────

def _help(m: Move, *, shadow: bool = True) -> None:
    """ "Show me one step" (TA1): the lab's demo of the last wrong pick, a task hint,
    or the item's step hint. It lifts "I'll fix it myself". On a lesson question in
    Group B the planner decides how to help (contract v2); in shadow mode Group A's hint
    runs and the planner's choice is only logged (`shadow`=False: the caller logs it)."""
    if m.state["screen"] == "welcome":             # "See an example first", before the first question
        if m.state.get("plan") == placement_first.PLAN:
            _starting_example(m)
        else:
            _placement_example(m)
        return
    inst, st = m.inst, m.state
    target = grading.open_target(inst.private_grading, st["progress"])
    _open_episode(m, inst)
    m.facts.add("help_requested", {"target": target, "offered": bool(st.get("offer")), "item_key": inst.item_key,
                                   "step": grading.step_of(inst.private_grading, target),
                                   "attempts": dict(st["progress"]["attempts"]), **_view_ms(m)},
                instance_id=inst.id)
    content = _help_content(inst, st, target)
    if _game_item(st, inst):                      # a lesson question: Mira says it, the board stays
        if _listens(m) and shadow:                 # a typed question was noted as one already
            tutoring.pressed(_talk(m), m.facts.revision, target)
        if _mira(m.run):                          # Group B: the planner decides how to help
            st.update(declined=False, offer=None)
            st.pop("declined_on", None)
            _decide_lesson(m, "help")
            return
        inp = _shadow_input(m, "help") if shadow else None
        _game_hint(m, content)
        _note_said(m, _lesson_rule(m, "help"), "rule", target)
        _shadow_lesson(m, "help", inp)
        return
    help_id = ev.new_id("th")
    m.facts.add("help_delivered", {"help_id": help_id, "help_kind": content["kind"], "ref": content["ref"],
                                   "target": target, "item_key": inst.item_key,
                                   "step": grading.step_of(inst.private_grading, target),
                                   "covers": grading.covered(inst.private_grading, st["progress"], target)},
                instance_id=inst.id)
    st["progress"]["helps"].append(help_id)
    st["declined"] = False            # asking for help lifts "I'll fix it myself"
    teach = _teach(st)
    teach["accepted"] = True
    teach["helped"].append(content["ref"])
    public = {"help_id": help_id, "kind": content["kind"], "teach": False}
    public.update({k: content[k] for k in ("text", "demo") if k in content})
    st.update(screen="help", help=public, offer=None, message=None)
    turns.set_turn(st, "help_manual", m.facts.revision)


FALLBACK_HINT = {"lab": "Follow the arrows from head, one at a time.",
                 "item": "Run the code on the board one line at a time."}
FOREIGN_HINT = "\"{line}\" isn't part of this operation — it solves a different problem."


def _last_wrong(st: dict, target: str) -> dict | None:
    return next((p for p in reversed((st.get("progress") or {}).get("picks") or [])
                 if p.get("target") == target and p.get("outcome") == "wrong"), None)


def ordering_hint(q: dict, valid_orders: list[list[int]], attempt: list[str]) -> dict | None:
    """The main game's ordering hint (frontend services/stepHints.selectOrderingHint),
    anchored on the first wrong slot against the valid order closest to the attempt: a
    block from another operation is named as foreign; a mostly wrong order (half or
    more) gets the operation-level hint; otherwise the misplaced step's own step hint."""
    code = q.get("pseudocode") or []
    if not code or not attempt:
        return None
    best, wrong = baseline.closest(q, valid_orders, attempt)
    if not wrong:
        return None
    operation = {"kind": "hint", "ref": "item_hint", "text": q["hint"]} if q.get("hint") else None
    if len(wrong) >= -(-len(best) // 2):
        return operation
    placed = attempt[wrong[0]] if wrong[0] < len(attempt) else None
    if placed is None or placed not in code:
        shown = (placed or "")[:40] + ("…" if len(placed or "") > 40 else "")
        return {"kind": "hint", "ref": "foreign", "text": FOREIGN_HINT.format(line=shown)}
    i = code.index(placed)
    hints = q.get("step_hints") or []
    return {"kind": "hint", "ref": f"step_hint:{i}", "text": hints[i]} if i < len(hints) and hints[i] else operation


def _help_content(inst: TeachingInstance, st: dict, target: str | None, *, demo_ok: bool = True) -> dict:
    """Authored help only, chosen as the main game chooses it: the lab's demo of what
    the student's last wrong pick does, a lab task's hint, or a step hint. Step hints
    are questions that never name what fills the step. Fill-in: the open blank's step.
    Find the bug: while the line is still being looked for, never a hint about the bug
    (finding it is the exercise): the hint of the line they wrongly suspected, as the
    game gives it, else a neutral one; then the fix's step. Ordering: the game's own
    choice for their last order (`ordering_hint`); before any order, the operation's."""
    priv = inst.private_grading
    if priv.get("source") in ("lab", "ta"):
        task = priv["task"]
        demo = LAB_PICK_DEMO.get((task, st["progress"].get("last_lab_choice"))) if demo_ok else None
        if demo:
            return {"kind": "demo", "ref": f"lab:{demo}", "demo": lab._public_task(demo)}
        hint = LAB_TASKS[task].hint if priv["source"] == "lab" else None
        return {"kind": "hint", "ref": f"lab:{task}:hint", "text": hint or FALLBACK_HINT["lab"]}
    if priv.get("source") == "ub":                # one of Unit 1's short questions: its own hint
        return {"kind": "hint", "ref": f"{inst.item_key}:hint", "text": priv["hint"]}
    if priv.get("source") == "ck":                # only ever a check, which gives none
        return {"kind": "hint", "ref": f"{inst.item_key}:hint", "text": FALLBACK_HINT["lab"]}
    q = priv["question"]
    hints = q.get("step_hints") or []
    neutral = {"kind": "hint", "ref": "item_hint", "text": q.get("hint") or FALLBACK_HINT["item"]}
    line = None
    if priv["qtype"] == "fill_blank" and target in priv["slots"]:
        line = priv["slots"][target]["line"]
    elif priv["qtype"] == "find_bug" and target == "fix":
        line = priv["bug_line"]
    elif priv["qtype"] == "find_bug":
        suspected = _last_wrong(st, "line")
        line = suspected.get("line") if suspected else None
        if line is None and suspected and suspected.get("choice") in (q.get("pseudocode") or []):
            line = q["pseudocode"].index(suspected["choice"])
        neutral = {"kind": "hint", "ref": "hunt_hint", "text": FALLBACK_HINT["item"]}
    elif priv["qtype"] == "ordering":
        last = _last_wrong(st, "order")
        out = ordering_hint(q, priv.get("valid_orders") or [], last["choice"].split("\n")) if last else None
        if out is not None:
            return out
    if line is not None and line < len(hints) and hints[line]:
        return {"kind": "hint", "ref": f"step_hint:{line}", "text": hints[line]}
    return neutral


def _accept(m: Move) -> None:
    """The student takes what the teacher offered."""
    inst, st = m.inst, m.state
    offer = st["offer"]
    target = grading.open_target(inst.private_grading, st["progress"])
    _open_episode(m, inst)
    m.facts.add("help_requested", {"target": target, "offered": True, "accepted": offer.get("resource"),
                                   "item_key": inst.item_key, "step": grading.step_of(inst.private_grading, target),
                                   "attempts": dict(st["progress"]["attempts"]), **_view_ms(m)},
                instance_id=inst.id)
    st["offer"] = None
    st["declined"] = False
    _teach(st)["accepted"] = True
    action, ref = offer.get("action"), offer.get("ref")
    if _game_item(st, inst):                      # Group B's offer on a lesson question: the board stays
        st.pop("declined_on", None)
        p = Proposal(action, rule="lesson.accepted")
        talk = _talk(m)
        tutoring.pressed(talk, m.facts.revision, target, tutoring.OPENED["offer"])
        if action == "demonstrate":
            _lesson_animation(m, offer.get("decision"), by="student")
        elif _hint_said(_game_state(m), _help_content(inst, st, target).get("text")):
            _lesson_execute(m, _mira_rule(m, "help", _now(m, "help")), offer.get("decision"), "rule", "help")
            return
        else:
            _game_hint(m, _help_content(inst, st, target), decision_id=offer.get("decision"))
        _note_said(m, p, "rule", target)
        ideas = tutoring.in_play(None, talk, tutoring.scene(inst.private_grading, st["progress"]))[:1]
        tutoring.told(talk, m.facts.revision, target, by="rule", what=[[i, "animation" if action == "demonstrate" else "hint"] for i in ideas])
        return
    if action in ("ask", "repair"):
        _put_member(m, ref, offer.get("decision"))
    else:
        _teach_help(m, action, ref, offer.get("decision"))


def _decline(m: Move) -> None:
    """ "I'll fix it myself": an offer declined, a side step left, a demo closed. No
    automatic help until they ask for a step."""
    st = m.state
    if st.get("offer"):
        m.facts.add("help_declined", {"offered": st["offer"].get("help"), "target": st["offer"].get("target"),
                                      **_view_ms(m)}, instance_id=m.inst.id)
        if _game_item(st, m.inst):                # a lesson question: for this step only
            st["declined_on"] = st["offer"].get("target")
        st.update(declined=True, offer=None)
        _say(m, "declined")
        return
    if st["screen"] == "help":                    # a teaching demo, closed early
        hp = st.get("help") or {}
        m.facts.add("help_declined", {"offered": hp.get("kind"), "help_id": hp.get("help_id"),
                                      "target": st.get("last_target"), "after_delivery": True, **_view_ms(m)},
                    instance_id=st.get("instance"))
        st.update(screen="task", help=None, declined=True)
        _say(m, "declined")
        return
    inst = m.inst
    if inst.purpose == "explain":                 # never mind: back to the result
        m.facts.add("navigated", {"action": "decline", "from": "explain", **_view_ms(m)}, instance_id=inst.id)
        _close_member(m, "skipped")
        _restore_parent(m)
        _say(m, None)
        return
    m.facts.add("help_declined", {"offered": "side", "item_key": inst.item_key, "target": st.get("last_target"),
                                  **_view_ms(m)}, instance_id=inst.id)
    _close_member(m, "declined")
    _restore_parent(m)
    st.update(declined=True, offer=None, result=None)
    _say(m, "declined")


def _continue(m: Move) -> None:
    st = m.state
    hp = st.get("help") or {}
    m.facts.add("navigated", {"action": "continue", "from": "help", "help_id": hp.get("help_id"),
                              **_attempt_tags(st), **_view_ms(m)}, instance_id=st.get("instance"))
    if hp.get("kind") == "compare":               # the explain-back's comparison: back to the result
        _restore_parent(m)
        _say(m, None)
        return
    if hp.get("back") == "welcome":               # back from the example; on the warm-up Mira's line stays
        st.update(screen="welcome", help=None)
        if st.get("plan") == placement_first.PLAN:
            _placement_welcome(st, m.facts.revision)
        return
    st.update(screen="task", help=None)
    _say(m, None)
    if hp.get("teach") and hp.get("kind") == "demo":
        _decide_in_item(m, "demo_done", last_demo=(st.get("teach") or {}).get("last_demo"))


def _explain(m: Move) -> None:
    """After the tail scenario: say why it works (ta:tailWhy)."""
    st = m.state
    m.facts.add("navigated", {"action": "explain", "from": "result", **_view_ms(m)}, instance_id=st.get("instance"))
    st["explain_ok"] = False
    _put_member(m, "ta:tailWhy", None)


def _next(m: Move) -> None:
    m.facts.add("navigated", {"action": "next", "from": "result", **_view_ms(m)}, instance_id=m.state.get("instance"))
    _advance(m, "item_done")


def _skip(m: Move) -> None:
    st = m.state
    if st.get("plan") == placement_first.PLAN and st["screen"] == "welcome":    # "Choose a unit" before it began
        m.facts.add("navigated", {"action": "skip", "from": "welcome", **_attempt_tags(st), **_view_ms(m)})
        _placement_over(m, engine.by_learner(st["attempt"]["log"]))
        return
    if st["screen"] == "welcome":                  # "Skip the warm-up" before it began
        m.facts.add("navigated", {"action": "skip", "from": "welcome", "placement": st["placement"]["version"],
                                  **_view_ms(m)})
        _placement_end(m, stopped=True)
        return
    target = grading.open_target(m.inst.private_grading, st["progress"])
    own = _placement_tags(m) if _placement_question(st, m.inst) else {}
    m.facts.add("skipped", {"target": target, "item_key": m.inst.item_key, "purpose": m.inst.purpose,
                            "step": grading.step_of(m.inst.private_grading, target),
                            "exposure_key": (m.inst.private_grading.get("target_keys") or {}).get(target),
                            "attempts": dict(st["progress"]["attempts"]), **_view_ms(m), **own}, instance_id=m.inst.id)
    _close(m, "skipped")
    if own:                                        # this question only: the next one comes
        _placement_logged(m, own, "skipped", "skipped")
        return
    if _placement_item(st, m.inst):               # "Skip the warm-up" on one of its questions: it ends here
        _placement_end(m, stopped=True)
        return
    st["message"] = "skipped"
    _advance(m, "skipped")
    if st["screen"] == "task" and pathway.activity(m.inst.private_grading.get("path")):
        st["message"] = "skipped"                  # a check says its rules first; the note says it was skipped
    elif st["screen"] == "task":
        _say(m, "skipped")


def _pause(m: Move) -> None:
    st = m.state
    m.facts.add("paused", {"from": st["screen"], **_view_ms(m)}, instance_id=st.get("instance"))
    st.update(paused_from=st["screen"], screen="paused")
    _say(m, "paused")


def _resume(m: Move) -> None:
    st = m.state
    back = st.get("paused_from") or "task"
    line = _where_we_were(m) if back == "task" else None
    m.facts.add("resumed", {"to": back, **({"mira": line.kind} if line else {}), **_view_ms(m)}, instance_id=st.get("instance"))
    st.update(paused_from=None)
    if back == "between":
        _advance(m, "item_done")
        return
    st["screen"] = back
    _say(m, None)
    if line:
        turns.set_turn(st, "game_back", m.facts.revision, text=line.text, title=line.title)
    if _placement_question(st, m.inst):            # which question it is, as before the break
        _placement_line(m)
    elif st.get("plan") == placement_first.PLAN and back == "help":
        _example_line(m)


def _where_we_were(m: Move) -> tutoring.Line | None:
    """Back on a question they had talked about with Mira: she says where it stands, from what was said
    before the break. No new help, so nothing goes on record as help."""
    if not _game_item(m.state, m.inst) or not _mira(m.run) or not (m.state.get("game") or {}).get("talk"):
        return None
    priv, prog, talk = m.inst.private_grading, m.state["progress"], _talk(m)
    s = tutoring.scene(priv, prog, None)
    line = tutoring.returning(s, talk, lesson_teacher.last_wrong(prog, s.target), priv, prog)
    g = lesson_teacher.guard_material(priv, prog, final_ok=False, said=[], runs=[], example=None)
    return line if line and not delivery.leaks(f"{line.title} {line.text}", g) else None


def _finish(m: Move) -> None:
    if m.state.get("plan") == placement_first.PLAN:    # "End the questions": the run stays, for a unit
        m.facts.add("navigated", {"action": "finish", "from": m.state["screen"], **_attempt_tags(m.state), **_view_ms(m)},
                    instance_id=m.state.get("instance"))
        _placement_over(m, engine.by_learner(m.state["attempt"]["log"]))
        return
    _end(m.db, m.facts, m.run, m.state, reason="finished")


def _to_summary(m: Move) -> None:
    m.state.update(screen="summary", instance=None, result=None, offer=None, help=None, next=None)
    m.ended = "lesson_done" if m.state.get("plan") == "game" else None
    _say(m, "lesson_summary" if m.state.get("plan") == "game" else "summary")


def _end(db: Session, facts: ev.Facts, run: TeachingRun, state: dict, *, reason: str) -> None:
    """End a run: an item still on screen is closed (it stays exposure), one only
    prepared is discarded (it never was); a decision still waiting will not run."""
    m = Move(db, run, state, None, facts, None)
    if state.get("instance"):
        inst = db.get(TeachingInstance, state["instance"])
        facts.episode = state.get("episode")
        m.inst = inst
        if state.get("parent") and inst is not None and inst.purpose in MEMBER_PURPOSES:
            _close_member(m, "ended")
            _restore_parent(m)
            inst = m.inst
        if inst is not None and inst.status in ("issued", "shown"):
            _close(m, "ended" if reason == "finished" else reason)
    state["episode"] = None
    prepared = state.get("prepared") or {}
    if prepared.get("instance"):
        p = db.get(TeachingInstance, prepared["instance"])
        if p is not None and p.status == "prepared":
            p.status = "discarded"
            p.closed_at = ev.now()
    decisions.discard(db, prepared.get("decision"), "superseded")
    decisions.discard(db, (state.get("pending") or {}).get("decision"))
    placing = state.get("plan") == placement_first.PLAN
    if placing and state["attempt"]["status"] == placement_first.RUNNING:
        state["attempt"]["status"] = placement_first.INTERRUPTED      # cut off, not over: the next one goes on
    facts.add("run_ended", {"reason": reason, "finished": len(state.get("finished") or []),
                            **({**_attempt_tags(state), "attempt_status": state["attempt"]["status"]} if placing else {})})
    said = "lesson_ended" if state.get("plan") == "game" else "starting_closed" if placing else "ended"
    state.update(screen="ended", instance=None, prepared=None, offer=None, help=None, message=said, pending=None,
                 parent=None, turn={"key": said, "rev": facts.revision})
    run.state = state
    run.screen = "ended"
    run.status = "ended"
    run.active_slot = None
    run.current_instance_id = None
    run.pending_decision_id = None
    run.ended_at = ev.now()


HANDLERS = {"start": _start, "submit": _submit, "help": _help, "accept": _accept, "decline": _decline,
            "continue": _continue, "explain": _explain, "next": _next, "skip": _skip, "pause": _pause,
            "resume": _resume, "finish": _finish, "reveal": _reveal, "animate": _animate,
            "advance": _advance_level, "stay": _stay_level, "instead": _instead, "solution": _solution}


# ── a decision resolved after the response (decisions.finish holds the run lock) ─

def execute_decision(db: Session, run: TeachingRun, row: TeachingDecision, proposal: Proposal | None,
                     verdict) -> str:
    """The planner's checked proposal, or the rule's in its place, onto the run, if
    the run is still where the decision was asked. Returns the row's final status."""
    if row.kind == "path":
        return _execute_path(db, run, row, proposal, verdict)
    if run.status != "active":
        return "stale"
    state = copy.deepcopy(run.state)
    if row.kind == "in_item":
        if run.revision != row.base_revision or (state.get("pending") or {}).get("decision") != row.id:
            return "stale"
        new_rev = run.revision + 1
        if not _bump(db, run, run.revision, new_rev):
            return "stale"
        facts = ev.Facts(db, run, new_rev)
        facts.episode = state.get("episode")
        inst = db.get(TeachingInstance, state["instance"]) if state.get("instance") else None
        m = Move(db, run, state, inst, facts, None)
        if proposal is not None and pathway.corrected(db, run, row.as_of_seq) and not (
                _earlier_holds(m, row) and decisions.still_explains(db, run, row) and decisions.still_reads(db, run, row)):
            # what she answered from does not read the same any more: the rule's own help, which goes by this question
            proposal, verdict = None, guards.Verdict(False, pathway.WITHDRAWN)
        p, executor = _choose(m, row, proposal, verdict)
        state["pending"] = None
        _execute_in_item(m, p, row.id, executor, row.trigger, always_record=True)
    else:
        prepared = state.get("prepared") or {}
        if prepared.get("decision") != row.id or prepared.get("instance") or prepared.get("finish"):
            return "stale"
        facts = ev.Facts(db, run, run.revision)                   # nothing on screen changes
        m = Move(db, run, state, None, facts, None)
        if state.get("plan") not in ("opening", "fixed") and pathway.corrected(db, run, row.as_of_seq) \
                and not _answer_holds(m, row, proposal if verdict.ok else None):
            # a question was withdrawn while the planner thought, and what would run now rests on it.
            # The answer stays on the row, and another decision takes its place
            _dropped(m, prepared, pathway.WITHDRAWN)
            _decide_again(m, row.trigger, pathway.WITHDRAWN, now=False)
            _save(m)
            _project(db, facts)
            row.fallback_reason = pathway.WITHDRAWN
            return "stale"
        p, executor = _choose(m, row, proposal, verdict)
        state["prepared"] = None
        if decisions.next_step(row.input):
            p = _path_run(m, _card_of(p), p, row, executor, row.trigger, now=False)
            executor = "rule" if row.fallback_reason == "bank_gap" else executor
        else:
            _between(m, p, row.id, executor, row.trigger, now=False)
    _save(m)
    _project(db, facts)
    row.executor = executor
    row.executed = p.as_dict()
    return "executed"


def _execute_path(db: Session, run: TeachingRun, row: TeachingDecision, proposal: Proposal | None, verdict) -> str:
    """What the learning map suggests from now on. It is kept with the plan it was asked in,
    which may be over; nothing on screen moves. An answer since then makes it stale."""
    facts = ev.Facts(db, run, run.revision)
    if next_record.last_answer_seq(db, run.user_id, run.module_id, run.scope) > row.as_of_seq:
        if pathway.corrected(db, run, row.as_of_seq):
            row.fallback_reason = pathway.WITHDRAWN
        return "stale"
    m = Move(db, run, copy.deepcopy(run.state), None, facts, None)
    p, executor = _choose(m, row, proposal, verdict)
    _path_decided(facts, row, p, executor)
    _project(db, facts)
    row.executor = executor
    row.executed = p.as_dict()
    return "executed"


def _answer_holds(m: Move, row: TeachingDecision, proposal: Proposal | None) -> bool:
    """A question was withdrawn while the planner thought: does what would run now still hold? The
    planner's card, or without a usable answer the rule's, as for a choice that was ready
    (`_outdated`). A plan without cards: the planner's choice, when it would be told the same."""
    if not decisions.next_step(row.input):
        return proposal is not None and decisions.still_reads(m.db, m.run, row)
    inp = decisions.full_input(row)
    p = pathway.of_model(m.db, m.run, inp, proposal)[1] if proposal is not None else decisions.copy_rule(row)
    return _still_holds(m, row, _card_of(p), p.reason_code, Proposal.from_dict(inp["own"]))


def _earlier_holds(m: Move, row: TeachingDecision) -> bool:
    """What the planner was told of an earlier question with the same mistake: is it still so?"""
    told = ((row.input or {}).get("this_question") or {}).get("same_mistake_in_an_earlier_question")
    return not told or _lost_here(m)[1]


def _choose(m: Move, row: TeachingDecision, proposal: Proposal | None, verdict) -> tuple[Proposal, str]:
    if proposal is not None and verdict.ok and decisions.next_step(row.input):
        return pathway.of_model(m.db, m.run, decisions.full_input(row), proposal)[1], "agent"
    if proposal is not None and verdict.ok:
        if (m.state.get("plan") == "game" and row.kind == "between" and proposal.item_key
                and proposal.item_key.startswith("op:")):
            built = course.proposal_for_card(m.db, m.run, proposal.item_key, proposal.action,
                                             decisions.copy_rule(row))
            for k in ("rule", "reason", "reason_code", "candidate", "hypotheses", "evidence"):
                setattr(built, k, getattr(proposal, k))
            built.basis = dict(built.basis, **(proposal.basis or {}))
            return built, "agent"
        return proposal, "agent"
    inst = m.state.get("instance") if row.kind == "in_item" else None
    if row.proposal is not None:
        m.facts.add("action_rejected", {"decision_id": row.id, "reason": verdict.reason, "detail": verdict.detail,
                                        "action": (row.proposal or {}).get("action")},
                    instance_id=inst, decision_id=row.id)
    m.facts.add("fallback_used", {"decision_id": row.id, "reason": verdict.reason}, instance_id=inst,
                decision_id=row.id)
    row.fallback_reason = verdict.reason
    return _rule_for(m, row), "rule"


def _rule_for(m: Move, row: TeachingDecision) -> Proposal:
    """The rule's proposal for a decision, as it was worked out when it was asked. When a question was
    withdrawn since, what the rule says of an answer is worked out again: it may speak of an earlier
    question with the same mistake (`_with_chain`)."""
    if row.kind == "in_item" and row.trigger == "wrong_answer" and decisions.lesson(row.input) and pathway.corrected(m.db, m.run, row.as_of_seq):
        return _lesson_rule(m, "wrong_answer")
    if row.kind == "in_item" and row.trigger == "question" and not decisions.still_explains(m.db, m.run, row):       # chosen again, from what is left
        how = row.input["_server"]["how"]
        return _mira_rule(m, "question", _now(m, "question", tutoring.Reading(("definition",), (how["topic"],))))
    return decisions.copy_rule(row)


# ── the page confirms what it showed ───────────────────────────────────────────

def shown(db: Session, user_id: str, run_id: str, body: ShownRequest) -> dict:
    """An item or a help the server sent is now on the student's screen. Changes
    nothing on screen, so the revision stays; a second confirmation of the same
    thing records nothing. "I did not look at the help" is not a thing to send."""
    run = owned_run(db, user_id, run_id)
    digest = digest_of(f"runs/{run.id}/shown", body.model_dump(mode="json"))
    rec = _receipt(db, user_id, body.request_id)
    if rec is not None:
        return _replay(db, rec, digest, run.id)
    sid = body.shown_id
    confirmed = False
    if sid.startswith(tasks.INSTANCE_PREFIX):
        inst = db.get(TeachingInstance, sid)
        if inst is None or inst.run_id != run.id or inst.issued_at is None:
            raise Invalid("Nothing to confirm.")
        facts = ev.Facts(db, run, run.revision, request_id=body.request_id, digest=digest)
        # read again under the profile lock: a confirmation that landed meanwhile counts once
        inst = db.execute(select(TeachingInstance).where(TeachingInstance.id == sid)
                          .execution_options(populate_existing=True)).scalar_one()
        if inst.shown_at is None:
            inst.shown_at = ev.now()
            if inst.status == "issued":
                inst.status = "shown"
            facts.add("item_shown", {"item_key": inst.item_key}, instance_id=inst.id)
            confirmed = True
    else:
        delivered = next((e for e in ev.of_run(db, run.id)
                          if e.kind == "help_delivered" and e.payload.get("help_id") == sid), None)
        if delivered is None:
            raise Invalid("Nothing to confirm.")
        facts = ev.Facts(db, run, run.revision, request_id=body.request_id, digest=digest)
        around = ev.of_instance(db, delivered.instance_id) if delivered.instance_id else ev.of_run(db, run.id)
        already = any(e.kind == "help_shown" and e.payload.get("help_id") == sid for e in around)
        if not already:
            facts.add("help_shown", {"help_id": sid, "help_kind": delivered.payload.get("help_kind")},
                      instance_id=delivered.instance_id)
            confirmed = True
        if body.what != "shown":                   # a video: opened, or watched as they say. Each once
            if delivered.payload.get("help_kind") != "video":
                raise Invalid("Nothing to confirm.")
            if not any(e.kind == "help_opened" and (e.payload.get("help_id"), e.payload.get("how")) == (sid, body.what) for e in around):
                facts.add("help_opened", {"help_id": sid, "help_kind": "video", "how": body.what}, instance_id=delivered.instance_id)
                confirmed = True
    _project(db, facts)
    response = dict(view(db, run), confirmed=confirmed)
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


def seen_milestone(db: Session, user_id: str, run_id: str, event_id: str, body: SeenRequest) -> dict:
    """The page showed a milestone card: it is not shown again. Changes nothing on
    screen (no new revision); a second confirmation records nothing."""
    run = owned_run(db, user_id, run_id)
    digest = digest_of(f"runs/{run.id}/milestones/{event_id}/seen", body.model_dump(mode="json"))
    rec = _receipt(db, user_id, body.request_id)
    if rec is not None:
        return _replay(db, rec, digest, run.id)
    e = db.get(TeachingEvent, event_id) if isinstance(event_id, str) and len(event_id) <= 40 else None
    if (e is None or e.user_id != user_id or e.kind != "assessment_recorded" or e.module_id != run.module_id
            or e.scope != run.scope):
        raise Invalid("Nothing to confirm.")
    facts = ev.Facts(db, run, run.revision, request_id=body.request_id, digest=digest)
    already = db.execute(select(TeachingEvent.payload).where(
        TeachingEvent.user_id == user_id, TeachingEvent.kind == "milestone_seen",
        TeachingEvent.module_id == run.module_id, TeachingEvent.scope == run.scope)).scalars().all()
    confirmed = event_id not in {(x or {}).get("event_id") for x in already}
    if confirmed:
        facts.add("milestone_seen", {"event_id": event_id, "subject": (e.payload or {}).get("subject")})
    _project(db, facts)
    response = dict(view(db, run), confirmed=confirmed)
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


def ask(db: Session, user_id: str, run_id: str, body: AskRequest) -> dict:
    """A question typed to the teacher (questions.py). Content help on a practice item
    is the same help as "Show me one step", in this request (a move: the revision
    changes); anything else is a reply only. The text is never stored."""
    run = owned_run(db, user_id, run_id)
    digest = digest_of(f"runs/{run.id}/questions", body.model_dump(mode="json"))
    rec = _receipt(db, user_id, body.request_id)
    if rec is not None:
        return _replay(db, rec, digest, run.id)
    if run.status != "active":
        raise Conflict("This plan has ended.")
    if body.revision != run.revision:
        raise Conflict("This page is out of date. Reload to see where you are.")
    cls = questions.classify(body.text)
    state = copy.deepcopy(run.state)
    inst = db.get(TeachingInstance, state["instance"]) if state.get("instance") else None
    if body.instance_id is not None and (inst is None or body.instance_id != inst.id):
        raise Conflict("This page is out of date. Reload to see where you are.")
    asked = {"class": cls, "length": len(body.text or ""), "screen": state["screen"]}
    lesson_question = (_game_item(state, inst) and cls in lesson_teacher.SUBSTANTIVE
                       and state["screen"] in ("task", "result"))
    mode = decisions.mode_for(run) if lesson_question else "rule"
    if _game_item(state, inst) and state["screen"] in ("task", "result") and _mira(run):
        r = _read(state, inst, body.text)          # how the page works and why this task: the reviewed replies below
        if not r.has("page", "why_task"):
            return _ask_lesson(db, run, user_id, body, digest, state, inst, cls, asked, r)
    # a first screen's "See an example" is a button of its own: a typed question there gets a reply
    helping = (inst is not None and "help" in actions(state, inst)
               and (cls == "content_help" or cls in lesson_teacher.SUBSTANTIVE and _about_this_step(state, inst, body.text)))
    if helping:
        new_rev = run.revision + 1
        if not _bump(db, run, body.revision, new_rev):
            db.rollback()
            raise Conflict("This page is out of date. Reload to see where you are.")
        _built_since(db, run, state)
        facts = ev.Facts(db, run, new_rev, request_id=body.request_id, digest=digest)
        facts.episode = state.get("episode")
        if state.get("pending"):
            decisions.discard(db, state["pending"].get("decision"))
            state["pending"] = None
        m = Move(db, run, state, inst, facts, None)
        facts.add("question_asked", dict(asked, answered="help"), instance_id=inst.id)
        if _listens(m):
            tutoring.heard(_talk(m), new_rev, grading.open_target(inst.private_grading, state["progress"]), _read(state, inst, body.text))
        inp = _shadow_input(m, "question", cls, body.text) if mode == "shadow" else None
        _help(m, shadow=False)
        _shadow_lesson(m, "question", inp, cls=cls, text=body.text)
        _save(m)
        text = questions.REPLIES["hint_given" if _game_item(state, inst) else "help_given"]
    else:
        facts = ev.Facts(db, run, run.revision, request_id=body.request_id, digest=digest)
        facts.add("question_asked", dict(asked, answered="reply"), instance_id=state.get("instance"))
        current = view(db, run, state)
        if state.get("plan") == placement_first.PLAN:
            text = _placement_reply(state, cls, current)
        elif cls == "how_to":
            text = questions.how_to(current.get("task"))
        elif cls == "why_task" and _lesson_item(state, inst):
            kind = (inst.private_grading.get("course") or {}).get("purpose")
            text = baseline.BANNER.get(kind) or questions.REPLIES["why_lesson"]
        elif cls == "content_help" and inst is None and "help" in current["actions"]:
            text = questions.REPLIES["example_first"]
        elif cls == "why_task":
            text = (turns.WHY.get(state.get("why") or "") or questions.REPLIES["why_fallback"])
        elif cls == "content_help":
            purpose = inst.purpose if inst is not None else None
            text = questions.REPLIES["probe" if purpose in ("probe", "diagnose", "explain") else
                                     "check" if purpose in SINGLE_ATTEMPT else "no_help_here"]
        elif cls == "self_explanation":
            text = questions.REPLIES["self_explanation"]
        else:
            text = questions.REPLIES["other"]
        if mode == "shadow":                      # what Group B's planner would have said: logged only
            m = Move(db, run, state, inst, facts, None)
            row = _shadow_lesson(m, "question", _shadow_input(m, "question", cls, body.text), cls=cls, text=body.text)
            if row is not None:                   # nothing on screen changed: the reviewed reply was shown
                row.rendered = {"revision": run.revision, "reply": {"class": cls, "text": text}}
    _project(db, facts)
    response = {"reply": {"class": cls, "text": text}, "view": view(db, run)}
    _store(db, run, user_id, body.request_id, digest, response)
    return _commit(db, user_id, body.request_id, digest, response)


def _placement_reply(state: dict, cls: str, current: dict) -> str:
    """A question typed while a starting point is being found: how the screen works, why the
    questions are asked, or that no help is given on them. Never what an answer would show."""
    if state["screen"] == "placed":
        return placement_first.resume_hint(state)
    if cls == "how_to":
        return questions.how_to(current["task"]) if current.get("task") else questions.REPLIES["placement_how"]
    if cls == "content_help" and "help" in current["actions"]:
        return questions.REPLIES["example_first"]
    return questions.REPLIES["placement_no_help" if current.get("task") and cls != "why_task" else "why_placement"]


# ── the learning map and the profile (TA6.6 C and D): reading them writes nothing ──

def _practised_since(db: Session, user_id: str, module_id: str, scope: str, seq: int | None,
                     gone: dict[str, str]) -> frozenset[str]:
    """The units in which the student finished a practice question after this fact. One that
    was skipped or cut off is not finished, one found faulty since (`gone`: events.withdrawn)
    says nothing, and a review of an earlier unit is not practice in it."""
    if seq is None:
        return frozenset()
    rows = db.execute(select(TeachingInstance.id, TeachingInstance.item_key, TeachingEvent.payload)
                      .join(TeachingEvent, TeachingEvent.instance_id == TeachingInstance.id)
                      .where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
                             TeachingEvent.scope == scope, TeachingEvent.kind == "item_closed", TeachingEvent.seq > seq,
                             TeachingInstance.purpose == "practice")).all()
    return frozenset(course.curriculum.unit_of(key.split(":")[1]).id for iid, key, p in rows
                     if key.startswith("op:") and (p or {}).get("how") != "skipped" and iid not in gone)


def _here(db: Session, user_id: str, module_id: str, scope: str, current: TeachingRun | None, *,
          tz_offset_min: int = 0, judged: bool = False, past: list[dict] | None = None, told=()) -> learning_path.Here:
    """Where the student stands on the path, read once: the course's record, the placement's
    answers that still count, the work under way and, when `judged`, what is verified now.
    `past`: their attempts, when the caller has read them already. `told`: the skills this page
    explains itself (the profile), so that nothing it suggests asks them back at once."""
    past = placement_first.history(db, user_id, module_id, scope) if past is None else past
    gone = ev.withdrawn(db, user_id, module_id, scope)
    about = placement_report.about(past)
    last = past[-1] if past else None
    mmap = course.gm.get_mastery_map(db, user_id, module_id)
    access = course.OPEN if runtime.map_open() else course.ORDERED
    mmap.open_units = access == course.OPEN
    asked = (len(last["log"]) if last is not None and last["status"] != placement_first.ENDED
             and placement_first.usable(last) and any(engine.given(e) for e in last["log"]) else 0)
    offer = None
    if asked and (_placing(current) or runtime.placement_first()):
        offer = learning_path.GO_ON
    elif runtime.placement_first() and placement_first.may_begin(past):
        offer = learning_path.AGAIN if last is not None and last["status"] == placement_first.ENDED else learning_path.NEW
    if judged:
        now = assessment.current(db, user_id, module_id=module_id, scope=scope)
        seq = now["as_of_seq"]
        verified = frozenset(s[len("op:"):] for s, j in now["judgements"].items()
                             if s.startswith("op:") and j["result"] == "verified")
    else:
        seq, verified = 0, frozenset()
    found = placement_report.found(past, gone.values())
    practised = _practised_since(db, user_id, module_id, scope, about["ended_seq"], gone) if about else frozenset()
    next_now = None
    if runtime.path_on():                             # what Mira suggests now (TA6.6 E); looked at, never asked for
        next_now = pathway.for_map(db, user_id, module_id, scope, mastery=mmap, found=found, told=told,
                                   busy=learning_path.busy(current, mmap))
    return learning_path.Here(
        access=access, mastery=mmap, titles={op: x["title"] for op, x in course.gm.OP_META.items()},
        found=found,
        profile={"attempt": about["id"], "on": assessment._day(about["ended_at"], tz_offset_min)} if about else None,
        offer=offer, asked=asked, way=learning_path.under_way(current, mmap),
        lesson=None if learning_path.over(current, mmap) else learning_path.open_lesson(current),
        verified=verified, as_of_seq=seq,
        practised=practised, next=next_now)


def path(db: Session, user_id: str, *, tz_offset_min: int = 0, asked: bool = False) -> dict:
    """The learning map (GET /me/path): the same for every group. Its receipt says what it
    suggested, for the unit that is opened from it (_chosen). `asked`: this page has asked Group B's
    planner, or tried to. Until then a map nobody was asked for suggests nothing; after it, it shows
    the rule's choice when no answer came of it."""
    seq = ev.last_seq(db, user_id, "singly", DEFAULT_SCOPE)      # before the rest: never later than what the page says
    here = _here(db, user_id, "singly", DEFAULT_SCOPE, active_run(db, user_id), tz_offset_min=tz_offset_min, judged=True)
    if here.next is not None and here.next.ask:
        here = replace(here, next=replace(here.next, ask=False) if asked else pathway.before_asking(here.next))
    page = learning_path.page(here)
    return {**page, "receipt": _seal(receipts.MAP, learning_path.issued(page), user_id, seq)}


def _seal(kind: str, says: dict, user_id: str, seq: int) -> str:
    return receipts.seal(kind, says, user_id=user_id, module_id="singly", scope=DEFAULT_SCOPE, as_of_seq=seq,
                         at=ev.now().isoformat())


def _check_on_screen(db: Session, run) -> bool:
    """Is one of Mira's checks open in a lesson, not answered yet?"""
    iid = learning_path.on_screen(run)
    inst = db.get(TeachingInstance, iid) if iid else None
    return inst is not None and inst.purpose in follow_ups.CHECKS


def placement_profile(db: Session, user_id: str, *, tz_offset_min: int = 0) -> dict:
    """"Your learning profile" (GET /me/placement), made fresh from the answers that count now. After
    a first lesson it says what has changed (standing.since) before what the first questions showed.
    The place it suggests is the map's own, so the two pages never disagree. While a check is
    open it does not say what really happens in the questions that were missed. Nor does it say it
    a second time once the lessons have begun: every reading puts a check of that idea off by a day,
    so who looks at their profile each day would never have one. Its receipt holds
    what this very page explains and suggests, for when it says it is on screen (profile_shown)."""
    seq = ev.last_seq(db, user_id, "singly", DEFAULT_SCOPE)      # before the rest: never later than what the page says
    current = active_run(db, user_id)
    here = _here(db, user_id, "singly", DEFAULT_SCOPE, current, tz_offset_min=tz_offset_min)
    if isinstance(here.found, str):
        return placement_report.nothing(here.found)
    explain = not learning_path.checking(current) and not _check_on_screen(db, current)
    now = assessment.current(db, user_id)
    gone = ev.withdrawn(db, user_id, "singly", DEFAULT_SCOPE)
    since = standing.since(here.found, now, day=lambda at: placement_report.day_words(assessment._day(at, tz_offset_min)),
                           short=standing.short_practice(next_record.own_questions(db, user_id, "singly", DEFAULT_SCOPE, None, gone))
                           if runtime.path_on() else (), checked_at=assessment.last_verified(db, user_id),
                           corrected={f["skill"] for f in next_step.every() if f["item"] in set(gone.values())})
    before = ev.now() - PROFILE_AGAIN                 # a page that is loaded again reads the same
    quiet = frozenset(kc for kc, at in next_record.told_at(now["pstate"]).items() if at < before) if since is not None else frozenset()
    told = placement_report.explained(here.found, quiet) if explain else []
    if told and runtime.path_on():                    # after reading how it works, a check of it would not be one
        here = _here(db, user_id, "singly", DEFAULT_SCOPE, current, tz_offset_min=tz_offset_min, told=sorted({e["skill"] for e in told}))
    if here.next is not None:                         # nobody has chosen yet: the map asks, this page suggests nothing
        here = replace(here, next=pathway.before_asking(here.next))
    s = learning_path.suggestion(here)
    page = placement_report.page(here.found, here.profile["on"], suggestion=s, open_units=here.open_units, explain=explain, quiet=quiet)
    if since is not None:                             # what has changed leads; where they started stays below, as it was
        page["since"] = {k: v for k, v in since.items() if k != "codes"}
        page["baseline"] = {**since["baseline"], "text": page["mira"]["text"]}
        page["mira"] = {"title": since["title"], "text": since["text"]}
    says = {**placement_first.tags(here.found.at), "report": page["version"], "path": learning_path.VERSION,
            "explained": [e["item"] for e in told], "skills": sorted({e["skill"] for e in told}),
            "suggestion": s["ref"] if s else learning_path.NOTHING,
            **({"now": since["codes"]} if since is not None else {})}
    return {**page, "receipt": _seal(receipts.PROFILE, says, user_id, seq)}


PROFILE_AGAIN = timedelta(hours=1)      # the same profile, opened again: on record again after this long


def profile_shown(db: Session, user_id: str, body: ProfileShown) -> dict:
    """The page confirms that the profile is on screen (POST /me/placement/shown). What it
    explains is teaching, so it goes on record: which missed questions it told the end of, and
    the place it suggested. All of it is read from the receipt of that very page (receipts.py),
    never worked out again: since then a check may have opened or closed, a question may have
    been withdrawn, a lesson done. `why` nothing was recorded:
      unverified  no page this server made for this learner: nothing is known, so nothing is said
      gone        the attempt is not on record any more (a test account that was cleared)
      again       this page is on record already, or the last one read before it said the same
                  less than an hour earlier (a refresh, the other tab). When a page that said
                  something else was read in between, it is on record again
    However late it comes, `as_of_seq` and `issued_at` say when the page was read: the fact's own
    number is only when it was confirmed. An answer after `as_of_seq` may have come after the
    explanation; one up to it did not. No answer, no help on a question and nothing a planner reads; what the record is for is
    the evidence that comes later (an answer given after reading how it works is not one
    without). The page says it once each time it is opened and does not ask again when that
    fails: no record is no proof that the profile was not read."""
    page = receipts.read(body.receipt, receipts.PROFILE, user_id=user_id, module_id="singly", scope=DEFAULT_SCOPE)
    if page is None:
        return {"recorded": False, "why": "unverified"}
    past = placement_first.history(db, user_id, "singly", DEFAULT_SCOPE)
    at = next((a for a in past if a["id"] == page.says["attempt"]), None)
    if at is None:
        return {"recorded": False, "why": "gone"}
    run = db.get(TeachingRun, at["runs"][-1])
    facts = ev.Facts(db, run, run.revision, request_id=body.request_id)       # takes the profile lock: one tab at a time
    before = db.execute(select(TeachingEvent.payload).where(
        TeachingEvent.user_id == user_id, TeachingEvent.module_id == run.module_id, TeachingEvent.scope == run.scope,
        TeachingEvent.kind == "profile_shown").order_by(TeachingEvent.seq)).scalars().all()
    if _shown_before(page, before):
        db.rollback()
        return {"recorded": False, "why": "again"}
    facts.add("profile_shown", {**page.says, "receipt": page.id, "as_of_seq": page.as_of_seq, "issued_at": page.at})
    _project(db, facts)
    db.commit()
    return {"recorded": True}


def _shown_before(page: receipts.Receipt, before: list[dict]) -> bool:
    """Is this page on record, or one that says the same as of the same hour? Compared with the
    last one read no later than it, in the order the pages were read and not in the order they
    were confirmed: a page read before an answer is not covered by one read after it."""
    before = [p for p in before if p.get("receipt")]              # one from before the receipts vouches for nothing
    if any(p["receipt"] == page.id for p in before):
        return True
    last = max((p for p in before if p["as_of_seq"] <= page.as_of_seq), default=None,
               key=lambda p: (p["as_of_seq"], p["issued_at"]))
    return (last is not None and all(last.get(k) == v for k, v in page.says.items())
            and abs(datetime.fromisoformat(page.at) - datetime.fromisoformat(last["issued_at"])) < PROFILE_AGAIN)


def status(db: Session, user_id: str) -> dict:
    run = active_run(db, user_id)
    # the entry's "Find your starting point": only where it can be opened (nothing changes elsewhere)
    entry = ({"placement": placement_first.status(placement_first.history(db, user_id, "singly", DEFAULT_SCOPE))}
             if runtime.placement_first() else {})
    if runtime.ta66():                                # which learning map the page draws (none: TA6.5's)
        entry["map"] = course.OPEN if runtime.map_open() else course.ORDERED
    if run is None:
        return {"active_run": None, **entry}
    st = run.state or {}
    iid = (st.get("parent") or {}).get("instance") or st.get("instance")
    inst = db.get(TeachingInstance, iid) if iid else None
    title = (inst.public_payload or {}).get("title") if inst is not None else None
    out = {"run_id": run.id, "screen": run.screen, "revision": run.revision,
           "resume": {"text": turns.resume_hint(st, title), "title": title,
                      "done": done_count(st), "planned": _planned(st)}}
    if st.get("plan") == "game" and run.focus and run.screen != "summary":   # a lesson under way: its card says Continue
        out["lesson"] = {"unit": run.focus.get("unit"), "operation": run.focus.get("operation")}
    if _placing(run):
        out["placement"] = {"status": st["attempt"]["status"], "preferred": st["attempt"].get("preferred")}
    return {"active_run": out, **entry}

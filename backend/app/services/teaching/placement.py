"""The first lesson's warm-up (TA6.5 phase D; spec section 8 "First visit";
architecture section 12): before a student's first lesson question, Mira offers two
to four quick diagram questions, the starting-point lab's entry tasks D1-D4 and their
re-checks, chosen by the lab's own routing (adaptive_controller.next_entry).

- The same for both groups: code decides every step and no model is asked. The
  questions after it are chosen as before (Group A: the game's rule; Group B: the
  planner, whose context holds the warm-up's answers like any other facts).
- Each answer is a prediction (`probe_answered`, purpose `diagnose`): never marked
  right or wrong on screen, never a sample (projection: diagnostic), counted for the
  Tutor Agent's own skills (item_skills: D1 -> KC02 ...), never the lab's K1-K4.
  "Not sure" is an answer (outcome `unsure`) and is recorded as one.
- "See an example first" (on the warm-up's first screen) shows the lab's own example,
  "One arrow at a time", as the lab's start screen does. It is help, recorded as such:
  every warm-up answer after it lists it in `assistance_before`.
- "Skip the warm-up" on the first screen or on any of its questions ends it; the
  answers so far are kept. It is not offered again.
- Once per student (module, scope): a `placement_ended` fact closes it (how: finished /
  stopped / skipped, the answers, the lab's suggestion for them). A lesson left in the
  middle of the warm-up picks it up again, in the next lesson too: the answers so far
  come from the facts.
- Only its own answers are its answers: each carries the version of the warm-up that
  asked (`placement`), and only those of this version are picked up. The same tasks are
  also served as ordinary diagnostics (a practice plan); an answer there, right or
  wrong, neither replaces a warm-up question nor routes it.
- No warm-up item is a lesson question: none is in the lesson's list of 20 or writes
  the game's record.
- TUTOR_AGENT_PLACEMENT=off: no warm-up (the tests of the questions after it, the
  golden students and the lesson view fixtures start past it).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import TeachingEvent
from .. import adaptive_controller as lab
from . import runtime
from .policies import Proposal

VERSION = "place2"                      # place1 could pick up an ordinary diagnostic answer as its own (its
                                        # records may hold some). Same questions, routing and words.
TASKS = lab.ENTRY_TASKS                 # D1, D1a, D2, D2a, D3, D3a, D4
MOST = lab.MAX_ENTRY                    # at most four questions
EXAMPLE = "intro"                       # the lab's start-screen example: one arrow at a time
ITEMS = {f"lab:{t}" for t in TASKS}

# What Mira says (reviewed drafts, in the teacher's sheet: teaching_tool.py lines).
WARM_UP = ("Before your first question, a short warm-up: two to four quick questions about a diagram show "
           "me where to start. They are not marked, and “Not sure” is a fine answer.")
INTRO = "Warm-up question {n}. No marks: your best guess, or “Not sure”."
EXAMPLE_LINE = "Here is how these diagrams work: one arrow at a time. Start the warm-up when you are ready."
DONE_TITLE = {"finished": "Warm-up done", "stopped": "Warm-up stopped", "skipped": "Warm-up skipped"}
DONE = {
    "finished": "Thanks, that is all I needed.",
    "stopped": "OK, we stop the warm-up here.",
    "skipped": "OK, we skip the warm-up.",
}
# The page's buttons for the warm-up's moves (the view sends them: one place for the words)
LABELS = {"start": "Start the warm-up", "help": "See an example first", "skip": "Skip the warm-up",
          "submit": "Save my answer", "continue": "Back"}
AFTER = {"start": "Start the first question"}


def enabled() -> bool:
    return runtime.placement_on()


def _facts(db: Session, user_id: str, module_id: str, scope: str, kinds: tuple[str, ...]) -> list[TeachingEvent]:
    return list(db.execute(select(TeachingEvent).where(TeachingEvent.user_id == user_id,
                                                       TeachingEvent.module_id == module_id,
                                                       TeachingEvent.scope == scope,
                                                       TeachingEvent.kind.in_(kinds))
                           .order_by(TeachingEvent.seq)).scalars())


def due(db: Session, user_id: str, module_id: str, scope: str) -> dict | None:
    """The warm-up's state for a new lesson, or None when it is not due (switched
    off, or ended once already). Answers this version of it got earlier, in a lesson
    left in the middle of it, count: it does not ask the same question twice. Any other
    answer on the same task does not: the warm-up asks it, and that answer says the
    question was seen before (`prior_exposures`). An example watched in any version's
    warm-up stays help that came before the answers."""
    if not enabled():
        return None
    evs = _facts(db, user_id, module_id, scope, ("placement_ended", "probe_answered", "help_delivered"))
    if any(e.kind == "placement_ended" for e in evs):
        return None
    answers: dict[str, str] = {}
    examples: list[str] = []
    for e in evs:
        p = e.payload or {}
        if e.kind == "probe_answered" and p.get("placement") == VERSION and p.get("item_key") in ITEMS:
            answers.setdefault(p["item_key"][4:], p.get("outcome"))
        elif e.kind == "help_delivered" and p.get("placement") and e.instance_id is None:
            examples.append(p.get("help_id"))
    return {"status": "running", "version": VERSION, "answers": answers, "examples": examples}


def running(state: dict) -> dict | None:
    pl = state.get("placement")
    return pl if pl and pl.get("status") == "running" else None


def next_task(answers: dict) -> str | None:
    """The lab's own routing: D1, then its re-check or D2 and D3, then D4 (2 or 4)."""
    if len(answers) >= MOST:
        return None
    return lab.next_entry(answers)


def proposal(task: str, pl: dict) -> Proposal:
    return Proposal("diagnose", item_key=f"lab:{task}", purpose="diagnose", rule="placement.next",
                    reason="The warm-up's next question, chosen by the starting-point lab's routing from the "
                           "answers so far.",
                    basis={"placement": {"version": pl["version"], "answers": dict(pl["answers"])}},
                    reason_code="diagnose_start")


def labels(status: str, actions: list[str]) -> dict:
    """The buttons' words for the moves the screen accepts now."""
    table = LABELS if status == "running" else AFTER
    return {a: table[a] for a in actions if a in table}


def how_it_ended(answers: dict, stopped: bool) -> str:
    if not stopped:
        return "finished"
    return "stopped" if answers else "skipped"


def summary(pl: dict, how: str) -> dict:
    """What the warm-up found, for the record: the answers and the lab's suggestion
    for them (its own vocabulary, e.g. `move`, `pair_code`; `basic` when it was ended
    early). The suggestion chooses nothing in the lesson."""
    answers = pl["answers"]
    return {"how": how, "answers": dict(answers), "lab_route": lab.route(answers, how == "finished"),
            "asked": len(answers), "version": pl["version"]}


def example_view() -> dict:
    return lab._public_task(EXAMPLE)


def example_facts(db: Session, user_id: str, module_id: str, scope: str, help_ids: list | None) -> list[TeachingEvent]:
    """The example's own facts (delivered, confirmed shown), for the help a warm-up
    answer had before it."""
    if not help_ids:
        return []
    return [e for e in _facts(db, user_id, module_id, scope, ("help_delivered", "help_shown"))
            if e.instance_id is None and (e.payload or {}).get("help_id") in help_ids]

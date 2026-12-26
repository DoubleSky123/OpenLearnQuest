"""What a client may send and what the server records (doc section 03.3).

A client sends a move (an action) and, for an answer, only WHICH slot / option /
node / block it picked. Everything that judges, counts or diagnoses is the
server's: a body carrying `correct`, `passed`, `mastery`, `helped`, `user_id`,
`misconception_id` or any other unknown field is refused (extra="forbid").
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from ...config import settings

MODES = ("off", "shadow", "on")
POLICIES = ("rule", "agent", "agent_memory")
DEFAULT_SCOPE = "agent_practice"
SCOPES = ("agent_practice", "synthetic")          # study:<protocol> arrives with TA7
MODULES = ("singly",)

# Facts (teaching_events.kind). Process events describe the teaching, never the
# student's ability (doc 3.3).
EVENT_KINDS = (
    "run_started", "run_ended",
    "candidate_prepared", "item_issued", "item_shown", "item_closed",
    "answer_graded", "probe_answered", "repair_performed",
    "help_requested", "help_delivered", "help_shown", "help_declined",
    "skipped", "paused", "resumed", "restarted", "navigated",
    "decision_requested", "action_executed", "action_rejected", "fallback_used",
    "assessment_recorded", "evidence_invalidated", "invalid_item",
    "question_asked", "milestone_seen",          # TA5: a typed question (class and length only), a card shown
    "level_chosen",                              # TA6.5: the student's choice when a question type opened
    "placement_ended",                           # TA6.5 D: the first lesson's warm-up ended (placement.py);
                                                 # TA6.6 B: an attempt at finding a starting point (placement_first.py)
    "unit_chosen",                               # TA6.6 B: a placement-first run goes on as this unit's lesson
    "profile_shown",                             # TA6.6 C: the learning profile was on screen, and what it explained
)

# Why a plan ended when nothing the student did ended it: an item still on screen
# counts as skipped and its episode as interrupted. TA6.5 adds a tool's reassignment
# and the move of an old practice plan into the game.
INTERRUPTING = ("ended", "restart", "challenge", "reassigned", "migrated")
# A placement question the student left without answering it (TA6.6 B): "End the questions", or a
# unit chosen on the map. Nothing was recorded for it.
LEFT = ("stopped", "chose_unit")

# What a student can do. Which of these a screen accepts is the orchestrator's.
# accept = take what the teacher offered; explain = say why the solved scenario works.
# A lesson question (TA6.5): reveal = open the final hint, animate = the animation button,
# advance / stay = the answer to a newly open question type.
STUDENT_ACTIONS = ("start", "submit", "help", "accept", "decline", "continue", "retry", "next",
                   "skip", "pause", "resume", "finish", "explain", "reveal", "animate", "advance", "stay")


# Instance ids the old game routes refuse: an agent item is recorded here, never
# also in the course (attempts, mastery, mistakes, misconception evidence).
INSTANCE_PREFIX = "ti_"


def is_agent_instance(question_id) -> bool:
    return isinstance(question_id, str) and question_id.startswith(INSTANCE_PREFIX)


def closed_reason() -> str | None:
    """Why /api/teaching is closed, or None when it is open to students. Open in shadow
    mode too: there the rule teaches and the agent's proposals are only logged."""
    if settings.tutor_agent_mode == "off":
        return "The tutor agent is not open."
    if settings.study_enabled:
        return "The tutor agent is closed while the classroom study runs."
    if settings.adaptive_lab_pilot:
        return "The tutor agent is closed while the lab pilot runs."
    return None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── answers ────────────────────────────────────────────────────────────────────

class ChoiceAnswer(_Strict):
    """A lab task: an option, a node, or 'unsure' (diagnostic / probe only)."""
    kind: Literal["choice"]
    option_id: str = Field(min_length=1, max_length=64)


class LinkAnswer(_Strict):
    """A lab diagram task: change one arrow, source node -> target node (or null)."""
    kind: Literal["link"]
    source: str = Field(min_length=1, max_length=16)
    target: str = Field(min_length=1, max_length=16)


class OrderAnswer(_Strict):
    """A full arrangement of block ids (lab order task or an ordering question)."""
    kind: Literal["order"]
    blocks: list[Annotated[str, Field(min_length=1, max_length=16)]] = Field(min_length=1, max_length=12)


class BlankAnswer(_Strict):
    """A fill-in-the-blank slot and the option picked for it."""
    kind: Literal["blank"]
    slot_id: str = Field(min_length=1, max_length=16)
    option_id: str = Field(min_length=1, max_length=16)


class LineAnswer(_Strict):
    """find_bug, phase one: the line the student thinks is wrong."""
    kind: Literal["line"]
    line: int = Field(ge=0, le=40)


class FixAnswer(_Strict):
    """find_bug, phase two: the replacement picked for the found line."""
    kind: Literal["fix"]
    option_id: str = Field(min_length=1, max_length=16)


Answer = Annotated[Union[ChoiceAnswer, LinkAnswer, OrderAnswer, BlankAnswer, LineAnswer, FixAnswer],
                   Field(discriminator="kind")]


# ── requests ───────────────────────────────────────────────────────────────────

class LessonFocus(_Strict):
    """The unit card the student opened, named by an operation of the unit (the
    game's pinned operation). A preference: the server checks the unit is open to them
    (course.opening: in the course's order, or any unit on the open map)."""
    operation: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z]+$")


class CreateRun(_Strict):
    request_id: str = Field(min_length=8, max_length=40)
    module_id: Literal["singly"] = "singly"
    restart: bool = False        # an explicit "start over": a new run, the same exposure
    # "challenge": check one skill now (doc 6.5), `goal` = its id; the server plans unseen
    # items for what is still missing, one try each, no help
    # "lesson" (TA6.5): the regular game's lesson for the unit of `focus`: its questions
    # count for the course (attempts, mastery, mistakes), once, when each one closes. While
    # a placement is the active run, the same run goes on as that lesson (TA6.6 B)
    # "placement" (TA6.6 B): find a starting point before any unit (TUTOR_AGENT_PLACEMENT=
    # first). `focus` = the unit card the student came from, a wish the server keeps
    # While a part of the TA6.6 path is on, opening something else (a lesson, a placement, a
    # check, a practice plan) over unfinished work answers 409 (code `unfinished`) and changes
    # nothing. Yes is `restart` with the `leaving` that the 409 gave, sent back as it is: it
    # closes that work and no other. `restart` alone starts the same thing over, without a
    # question; it is no yes to closing something else
    intent: Literal["practice", "challenge", "lesson", "placement"] = "practice"
    goal: str | None = Field(None, pattern=r"^KC\d{2}$")
    focus: LessonFocus | None = None
    leaving: str | None = Field(None, min_length=4, max_length=40)
    # A unit opened from the learning map: the `receipt` of the map on screen, as the server gave
    # it (receipts.py, learning_path.chosen). It says what was suggested there. For the record
    # only: it decides nothing, and one the server did not make is kept as not known
    receipt: str | None = Field(None, min_length=4, max_length=4000)


class ActionRequest(_Strict):
    request_id: str = Field(min_length=8, max_length=40)
    revision: int = Field(ge=0)
    action: Literal[STUDENT_ACTIONS]  # type: ignore[valid-type]
    instance_id: str | None = Field(None, max_length=40)
    answer: Answer | None = None
    view_ms: int | None = Field(None, ge=0, le=86_400_000)   # how long the page was up (client clock)


class ShownRequest(_Strict):
    """The page confirms it showed what the server sent (an item or a help)."""
    request_id: str = Field(min_length=8, max_length=40)
    shown_id: str = Field(min_length=1, max_length=40)      # an instance id or a help id


class ProfileShown(_Strict):
    """The page confirms that the learning profile is on screen (TA6.6 C). `receipt`: the one
    that came with that very page. What it explained is the server's to say, never the page's."""
    request_id: str = Field(min_length=8, max_length=40)
    receipt: str = Field(min_length=4, max_length=4000)


class SeenRequest(_Strict):
    """The page showed a milestone card (the event id is in the path)."""
    request_id: str = Field(min_length=8, max_length=40)


class PreviewOn(_Strict):
    """The board an answer of the demo was clicked on (sandbox.py binds it): the item,
    its board seed and the step it answered. A replay under another planner never
    sends the answer to a different board."""
    item: str = Field(min_length=1, max_length=80)
    seed: Annotated[str, Field(max_length=40)] | int | None = None
    step: str | None = Field(None, max_length=40)
    title: str | None = Field(None, max_length=120)


class PreviewMove(_Strict):
    """One move of the teacher's demo sandbox (sandbox.py): a real action body's
    answer, or a scripted pick / right-or-wrong, or a question, or a later visit."""
    do: str = Field(min_length=1, max_length=20)
    answer: Answer | None = None
    pick: str | None = Field(None, max_length=40)
    right: bool | None = None
    order: Literal["alt"] | None = None
    text: str | None = Field(None, max_length=300)
    days: int | None = Field(None, ge=0, le=30)
    goal: str | None = Field(None, pattern=r"^KC\d{2}$")
    operation: str | None = Field(None, min_length=3, max_length=32, pattern=r"^[A-Za-z]+$")   # a lesson's
    on: PreviewOn | None = None                      # the board a clicked answer belongs to
    was: Literal["correct", "wrong", "unsure"] | None = None   # how it was judged there


class PreviewRequest(_Strict):
    """The demo sandbox: a script and/or moves (at most 100), and who decides."""
    script: str | None = Field(None, pattern=r"^S\d{2}$")
    moves: list[PreviewMove] | None = Field(None, max_length=100)
    planner: Literal["rule", "stand_in", "down"] = "rule"


class AskRequest(_Strict):
    """A question typed to the teacher. The text is classified and never stored."""
    request_id: str = Field(min_length=8, max_length=40)
    revision: int = Field(ge=0)
    instance_id: str | None = Field(None, max_length=40)
    text: str = Field(min_length=1, max_length=300)

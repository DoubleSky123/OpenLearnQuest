"""What a decision may do (doc 7.1), in one place: every policy, the planner's
schema, the guards and the orchestrator read these names.

Between items, what comes next. Every action but pause / finish names a candidate
item (candidates.between):
  practice / review        an item to work on, with help (review: an op already practised)
  transfer / challenge     one try per step, no help: an item none of whose targets the
                           student has seen (an independent family)
  diagnose                 a short diagram task, recorded, never marked
  assess                   a reserved item for a due retention check
  pause / finish           stop here; the plan is saved / the plan ends

Inside an item, what the teacher does about this step. Every action but back /
retry / pause names a teaching resource (candidates.in_item): an approved question
(a prediction on a new list, a smaller side task), a reviewed demo, a hint, a
video from the library. Never free text, code or a link the server did not author.
  offer                    invite the student to one resource; they accept or decline
  ask                      put an approved question on screen (a probe or a side task)
  demonstrate              a reviewed demo (the server's own before / after boards)
  explain                  a hint that points at the step (never its answer)
  video                    a video from the server's library
  repair                   the change on the diagram (a guided side task)
  back                     back to the student's own item, their picks kept
  retry                    leave them on it: the feedback only
  pause                    pause the plan
"""
from __future__ import annotations

BETWEEN = ("practice", "review", "transfer", "challenge", "diagnose", "assess", "pause", "finish")
IN_ITEM = ("offer", "ask", "demonstrate", "explain", "video", "repair", "back", "retry", "pause")
ACTIONS = tuple(dict.fromkeys(BETWEEN + IN_ITEM))

NEEDS_CANDIDATE = frozenset({"practice", "review", "transfer", "challenge", "diagnose", "assess",
                             "offer", "ask", "demonstrate", "explain", "video", "repair"})
# content help: never on a check, never pushed after "I'll fix it myself"
HELP = frozenset({"offer", "ask", "demonstrate", "explain", "video", "repair"})
# an item put on screen as the next item of the plan, and the purpose it gets
PURPOSE = {"practice": "practice", "review": "review", "transfer": "transfer", "challenge": "challenge",
           "diagnose": "diagnose", "assess": "assessment"}

# What starts a decision (doc 7.1). A decline, a manual "show me one step" and an
# accepted offer decide nothing new: the student's choice (or the offer) is the decision.
TRIGGERS_BETWEEN = ("start", "item_done")
TRIGGERS_IN_ITEM = ("wrong_answer", "probe_answered", "guided_answered", "demo_done")
TRIGGERS = TRIGGERS_BETWEEN + TRIGGERS_IN_ITEM

# Why, in codes the student's page can turn into an approved sentence (turns.WHY).
# The planner's own free-text `reason` is kept for the teacher and never shown.
REASON_CODES = (
    "start_scenario", "diagnose_start", "practice_next", "practice_gap", "verify_after_assistance",
    "transfer_check", "counter_misconception", "review_due", "retention_due", "detour",
    "diagnose_hypothesis", "demonstrate_step", "simplify", "retry_own", "offer_help",
    "respect_decline", "return_to_task", "pause_break", "finish_plan", "bank_gap",
)
HYPOTHESIS_EXTRA = ("slip", "other", "insufficient_evidence")

# Between items the reason code is what the student reads under "Why this task?" (turns.WHY),
# so it has to fit the action: a practice item is never "a check that it is still there".
REASONS_FOR = {
    "practice": ("start_scenario", "practice_next", "practice_gap", "verify_after_assistance",
                 "counter_misconception", "detour"),
    "review": ("review_due", "verify_after_assistance", "counter_misconception"),
    "transfer": ("transfer_check", "verify_after_assistance", "counter_misconception"),
    "challenge": ("transfer_check", "verify_after_assistance", "counter_misconception"),
    "diagnose": ("diagnose_start", "diagnose_hypothesis"),
    "assess": ("retention_due",),
    "pause": ("pause_break",),
    "finish": ("finish_plan", "bank_gap"),
}


def reason_fits(action: str, code: str | None) -> bool:
    """A between action's reason code is one the student may read for it."""
    return code in REASONS_FOR.get(action, ())


def allowed_in_item(trigger: str, *, accepted: bool, on_member: bool, outcome: str | None) -> tuple[str, ...]:
    """The actions a decision inside an item may take at this trigger (doc 7.1's
    table, made concrete). Before the student accepted any teaching on this item
    the teacher can only offer; after, it teaches directly until it goes back."""
    if trigger == "wrong_answer":
        if not accepted:
            return ("offer", "retry", "pause")
        return ("ask", "demonstrate", "explain", "video", "retry", "pause")
    if trigger == "probe_answered":
        return ("ask", "demonstrate", "back", "pause")
    if trigger == "guided_answered":
        if outcome == "correct":
            return ("back", "ask", "pause")
        return ("retry", "demonstrate", "back", "pause")
    if trigger == "demo_done":
        return ("repair", "ask", "back", "pause")
    raise ValueError(f"not an in-item trigger: {trigger!r}")


def allowed_between(*, items_done: int, session_max: int) -> tuple[str, ...]:
    if items_done >= session_max:
        return ("finish", "pause")
    return BETWEEN


# ── TA6.5 phase C: Group B on a lesson's own question (contract v2) ────────────
# The model writes Mira's words (`delivery`); the server checks them (delivery.py)
# before they reach the student, and Group A's line for the same moment runs when
# they fail. Buttons, ids, help and the final hint stay the server's.
#   explain          Mira says something useful about this step (what their answer does,
#                    a contrast, a direct explanation, a brief verdict and where to look)
#   ask              one focused or diagnostic question, with what the student needs first
#   smaller_example  the idea on a smaller list the server gives (its values only)
#   demonstrate      the operation's animation over the board, with Mira's line
#   hint             the step's authored hint (a question that never names the answer)
#   offer            invite the student to the hint or the animation; they accept or decline
#   retry            say nothing new: the board's verdict and a reviewed line, no help
LESSON_ACTIONS = ("explain", "ask", "smaller_example", "demonstrate", "hint", "offer", "retry")
# What starts a lesson decision: a wrong answer, "Show me a hint", a typed question.
LESSON_TRIGGERS = ("wrong_answer", "help", "question")
STRATEGIES = ("consequence", "contrastive_explanation", "direct_explanation", "brief_feedback", "worked_step",
              "answer_question", "focused_question", "diagnostic_question", "smaller_example", "demonstration",
              "wait")
DIAGNOSES = ("prerequisite", "conceptual", "procedural", "slip", "interface", "unclear")
# Which strategies an action can carry (a question is never filed as an explanation:
# "a failed question changes the next intervention" is checked on the strategy).
LESSON_STRATEGIES = {
    "explain": ("consequence", "contrastive_explanation", "direct_explanation", "brief_feedback", "worked_step",
                "answer_question"),
    "ask": ("focused_question", "diagnostic_question"),
    "smaller_example": ("smaller_example", "worked_step"),
    "demonstrate": ("demonstration",),
    "hint": ("focused_question", "brief_feedback"),
    "offer": ("brief_feedback", "demonstration", "focused_question"),
    "retry": ("wait", "brief_feedback"),
}
QUESTION_STRATEGIES = frozenset({"focused_question", "diagnostic_question"})
# The resource an action delivers (lesson_teacher.resources): none for Mira's own words.
LESSON_RESOURCE = {"demonstrate": "res-anim", "hint": "res-hint"}
LESSON_REASON_CODES = ("diagnose_hypothesis", "demonstrate_step", "simplify", "retry_own", "offer_help",
                       "counter_misconception", "verify_after_assistance", "practice_gap", "return_to_task",
                       "respect_decline", "answer_question")


def allowed_lesson(trigger: str, *, declined: bool, has_hint: bool, offered_before: bool) -> tuple[str, ...]:
    """What Group B may do on a lesson question now. After "I'll fix it myself" on this
    step only a quiet turn (no call is made for it: orchestrator._decide_lesson). A
    student who asked (the button, a question) gets an answer, never a quiet turn or an
    offer."""
    if trigger not in LESSON_TRIGGERS:
        raise ValueError(f"not a lesson trigger: {trigger!r}")
    if declined and trigger == "wrong_answer":
        return ("retry",)
    acts = ["explain", "ask", "smaller_example", "demonstrate"]
    if has_hint:
        acts.append("hint")
    if trigger == "wrong_answer":
        if not offered_before:
            acts.append("offer")
        acts.append("retry")
    return tuple(acts)

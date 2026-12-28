"""What the teacher (Mira) says, composed by the server from reviewed lines (UI doc
4-6). Outside a lesson question a turn is never model text: the model's planner names
an action and a reason code; the line, the buttons and the anchor come from here.

A turn = {turn_id, revision, instance_id, intent, text, anchor, buttons}:
  intent    what kind of moment it is (the page picks Mira's pose from it)
  anchor    a public object on the board the line is about: the active blank, the
            lab task's active line, a node; never the bug line while the student is
            looking for it
  buttons   the student's choices, each one an action the screen accepts now
            (buttons not in the view's actions are dropped)

Lines for the tail scenario are the lab's own reviewed SAY lines (adaptive_controller.SAY).
`why` turns a decision's reason code into the sentence under "Why this task?".

A lesson's game questions (TA6.5, Group A: baseline.py) say lines built from the
question and the student's own answer (`game_*` keys: the text, a title and, for a
help delivered with the line, its id are stored with the turn; buttons may name the
student's choice, e.g. the unlock's advance / stay).

Group B on a lesson question (TA6.5 phase C: `game_teach`, `game_ask`, `game_answer`,
`game_offer`, `game_quiet`) says what the model's planner wrote, after the server
checked it (guards.check_lesson, delivery.py), or Group A's line in its place. A
`question` the line ends on is kept apart (the page shows it under the text). Model
words are never `str.format`ted.
"""
from __future__ import annotations

from .. import adaptive_controller as lab
from . import placement_first

L = lab.SAY

# key -> (intent, text, buttons). {back_line} = "line 4" on the tail, else "your exercise".
LINES: dict[str, tuple[str, str, tuple[tuple[str, str], ...]]] = {
    "welcome": ("greet", "A short practice plan on linked lists. Every answer is checked on the server, so take "
                         "your time.", (("start", "Start"),)),
    "intro": ("intro", "", ()),
    "lesson_welcome": ("greet", "", (("start", "Start"),)),
    "right_more": ("praise", "Right. On to the next part.", ()),
    "right_done": ("praise", "Done.", (("next", "Next"),)),
    "wrong": ("feedback", "Not this one. Try again, or ask for a hint.", ()),
    "wrong_offer": ("offer", "Still not it. Would a hint help? You can also keep going on your own.",
                    (("accept", "Show me a hint"), ("decline", "I'll keep going"))),
    "offer_trace": ("offer", L["ask"], (("accept", "Trace it with me"), ("decline", "I'll try myself"))),
    "offer_demo": ("offer", "Not yet. Want to see what your line does on this list?",
                   (("accept", "Show me"), ("decline", "I'll try myself"))),
    "offer_head": ("offer", "Not yet. Want to see what moving head does to this list?",
                   (("accept", "Show me"), ("decline", "I'll try myself"))),
    "offer_video": ("offer", "Still not it. A short video about this idea might help.",
                    (("accept", "Watch it"), ("decline", "I'll keep going"))),
    # the board's note says the same line (orchestrator.SAY); it names the page's "Get help"
    "declined": ("listen", "OK. Keep going on your own; ask whenever you want a hint.", ()),
    "ask_q1": ("ask", "A new list, just for this question. Predict it; there is no right or wrong here.",
               (("decline", "I'll fix it myself"),)),
    "ask_q2": ("ask", L["ask2"], (("decline", "I'll fix it myself"),)),
    "ask_onenode": ("ask", "A smaller list first.", (("decline", "I'll fix it myself"),)),
    "ask_edgename": ("ask", "Name the arrow in code first.", (("decline", "I'll fix it myself"),)),
    "repair": ("ask", L["repair"], (("decline", "I'll fix it myself"),)),
    "demo_create": ("demonstrate", L["demo_create"], (("continue", "Next"), ("decline", "I'll fix it myself"))),
    "demo_yours": ("demonstrate", L["demo_yours"], (("continue", "Next"), ("decline", "I'll fix it myself"))),
    "demo_head": ("demonstrate", "On the original list, watch what moving head does.",
                  (("continue", "Next"), ("decline", "I'll fix it myself"))),
    "demo_linked": ("demonstrate", L["demo_linked"], (("continue", "Back to my exercise"),)),
    "hint": ("explain", "A question to think about.", (("continue", "Back to my exercise"),)),
    "video": ("explain", "A short video about this idea.", (("continue", "Back to my exercise"),)),
    "help_manual": ("explain", "Here is one step. Then go back and try it on your own.",
                    (("continue", "Back to my exercise"),)),
    "back": ("listen", "Back to {back_line}. Your earlier picks are shown.", ()),
    "slip": ("praise", L["slip"], ()),
    "repaired": ("praise", L["repaired"], ()),
    "not_yet_link": ("feedback", L["not_yet_link"], ()),
    "not_yet": ("feedback", L["not_yet"], ()),
    "thinking": ("think", "One moment.", ()),
    "recorded": ("listen", "Your answer is saved.", (("next", "Next"),)),
    "check_right": ("praise", "Right, on your own.", (("next", "Next"),)),
    "check_wrong": ("feedback", "Not this time. This one was a check without hints, so we move on.",
                    (("next", "Next"),)),
    "skipped": ("listen", "Skipped. This kind of exercise can come back later.", ()),
    "paused": ("listen", "Paused. Your place is saved.", (("resume", "Resume"),)),
    "summary": ("praise", "That is the end of this plan.", (("finish", "Finish"),)),
    "ended": ("listen", "This plan is finished.", ()),
    "lesson_summary": ("praise", "That is the end of this lesson.", (("finish", "Finish"),)),
    "lesson_ended": ("listen", "This lesson is finished.", ()),
    "explain_offer": ("ask", "Done. Before you go on: can you say why line 4 works?",
                      (("explain", "Explain it"), ("next", "Next"))),
    "explain_ask": ("ask", "Pick the reason that matches what the program does to the arrows.", ()),
    "explain_right": ("praise", "Exactly: the arrow out of 65 is what changed.", (("next", "Next"),)),
    "explain_wrong": ("demonstrate", "Not quite. Both programs ran on the same list: compare the arrow out of 65.",
                      (("continue", "Back"),)),
    # a lesson's game question (baseline.py builds the words)
    "game_intro": ("intro", "", ()),
    "game_wrong": ("feedback", "", ()),
    "game_push": ("explain", "", ()),
    "game_step": ("praise", "", ()),
    "game_done": ("praise", "", (("next", "Next"),)),
    "game_chosen": ("listen", "", (("next", "Next"),)),
    "game_final": ("explain", "", ()),
    "game_solution": ("explain", "", ()),                      # the whole solution is open (solution.py)
    "game_hint": ("explain", "", ()),
    # Group B on a lesson question (the planner's checked words, or Group A's in their place)
    "game_teach": ("explain", "", ()),
    "game_ask": ("ask", "", ()),
    "game_answer": ("explain", "", ()),
    "game_offer": ("offer", "", (("accept", "Show me"), ("decline", "I'll keep going"))),
    "game_back": ("listen", "", ()),                         # opened again after a break: where it stands (Group B)
    "game_wait": ("listen", "", ()),                         # they go on alone, or have got it: she steps back (Group B)
    "game_quiet": ("feedback", "", ()),
    # a question Mira put in, and how a check ended (TA6.6 E and F: next_rules' words)
    "path_intro": ("intro", "", ()),
    "path_check": ("praise", "", (("next", "Next"),)),
    "path_missed": ("explain", "", (("next", "Next"),)),
    "short_wrong": ("explain", "", ()),
    # the first lesson's warm-up (placement.py says the words; the page's card holds the moves)
    "placement_welcome": ("greet", "", ()),
    "placement_intro": ("intro", "", ()),
    "placement_example": ("demonstrate", "", ()),
    "placement_done": ("greet", "", ()),
    # finding a starting point before a unit (placement_first.py says the words)
    "starting_point": ("greet", "", ()),
    "starting_question": ("intro", "", ()),
    "starting_example": ("demonstrate", "", ()),
    "starting_end": ("greet", "", ()),
    "starting_closed": ("listen", "These questions are closed. Your answers are saved.", ()),
}

# A resource the teacher offers -> the line that offers it.
OFFER_LINE = {"res-q1": "offer_trace", "res-q2": "offer_trace", "res-onenode": "offer_trace",
              "res-edgename": "offer_trace", "res-repair": "offer_trace", "res-demo-move": "offer_demo",
              "res-demo-create": "offer_demo", "res-demo-head": "offer_head", "res-demo-linked": "offer_demo",
              "res-hint": "wrong_offer"}
# A resource put on screen -> its line.
RESOURCE_LINE = {"lab:Q1": "ask_q1", "lab:Q2": "ask_q2", "lab:oneNode": "ask_onenode", "lab:edgeName": "ask_edgename",
                 "lab:repair": "repair", "lab:createDemo": "demo_create", "lab:moveDemo": "demo_yours",
                 "lab:headMoveDemo": "demo_head", "lab:linked": "demo_linked"}

WHY = {
    "start_scenario": "We start with one small change to a list: adding a node at the end. Much of what follows "
                      "builds on it.",
    "diagnose_start": "A short diagram question, so the plan starts where you are.",
    "practice_next": "The next idea in your plan.",
    "practice_gap": "This one practises a step you have not yet done on your own.",
    "verify_after_assistance": "You solved a similar one with help. This one checks the same idea on your own.",
    "transfer_check": "The same idea in a new place: one try, no hints.",
    "counter_misconception": "This one is built so that a common slip shows on the board if it happens.",
    "review_due": "A quick review of something you practised earlier.",
    "retention_due": "Some days later: one check that it is still there.",
    "detour": "A short change of exercise. Then back to the one before.",
    "diagnose_hypothesis": "A question that shows what your line does.",
    "demonstrate_step": "Watch the step that differs.",
    "simplify": "A smaller version of the same step.",
    "retry_own": "Try it again on your own.",
    "offer_help": "Help is there if you want it.",
    "respect_decline": "You chose to work it out yourself.",
    "return_to_task": "Back to your exercise.",
    "pause_break": "A good place for a break.",
    "finish_plan": "That is the plan for this sitting.",
    "bank_gap": "There is no exercise left that checks this yet.",
}


def why(code: str | None) -> dict | None:
    if not code or code not in WHY:
        return None
    return {"code": code, "text": WHY[code]}


def set_turn(state: dict, key: str, revision: int, *, ref: str | None = None, text: str | None = None,
             title: str | None = None, buttons: list | None = None, help_id: str | None = None,
             question: str | None = None, video: dict | None = None) -> None:
    """Record what the teacher says now (the view composes it). `text` for a line
    whose words are built (the intro's reviewed `why` sentence, a game question's
    lines); `buttons` = [action, label] pairs that replace the line's own;
    `help_id` = the help this line delivers (the page confirms it was shown);
    `question` = the one question Group B's line ends on; `video` = the one the server put with it
    ({id, title, url, focus, help_id}: tutoring.library, never a link a model wrote)."""
    state["turn"] = {"key": key, "rev": revision, "ref": ref, "text": text}
    if title:
        state["turn"]["title"] = title
    if buttons is not None:
        state["turn"]["buttons"] = [list(b) for b in buttons]
    if help_id:
        state["turn"]["help_id"] = help_id
    if question:
        state["turn"]["question"] = question
    if video:
        state["turn"]["video"] = video


def _anchor(view_task: dict | None) -> dict | None:
    """A public object on the board, never the bug line while it is being looked for."""
    if not view_task:
        return None
    kind = view_task.get("kind")
    if kind == "fill_blank" and view_task.get("active_slot"):
        return {"kind": "slot", "id": view_task["active_slot"]}
    if kind == "find_bug":
        if view_task.get("phase") == "fix" and view_task.get("found_line") is not None:
            return {"kind": "line", "line": view_task["found_line"]}
        return None
    if kind == "lab" and view_task.get("active_line") is not None:
        return {"kind": "line", "line": view_task["active_line"]}
    return None


def compose(state: dict, view: dict) -> dict | None:
    """The turn as the page gets it, or None when the teacher has nothing to say."""
    t = state.get("turn")
    if not t or t.get("key") not in LINES:
        return None
    intent, text, buttons = LINES[t["key"]]
    built = not text
    if built:                                      # a built line (the intro, a game question's, Group B's)
        text = t.get("text") or ""
        if not text:
            return None
    if t.get("buttons") is not None:
        buttons = tuple(tuple(b) for b in t["buttons"])
    task = view.get("task")
    back_line = "line 4" if (state.get("parent_key") or (task or {}).get("item_key")) == "lab:tail" else "your exercise"
    if not built:                                  # built words are never formatted (a model's may hold braces)
        text = text.format(back_line=back_line)
    acts = set(view.get("actions") or ())
    out = {"turn_id": f"tt{t.get('rev', 0)}-{t['key']}", "revision": t.get("rev", 0),
           "instance_id": (task or {}).get("instance_id"), "intent": intent, "text": text,
           "anchor": _anchor(task), "buttons": [{"action": a, "label": lbl} for a, lbl in buttons if a in acts]}
    if t.get("title"):
        out["title"] = t["title"]
    if t.get("help_id"):
        out["help_id"] = t["help_id"]
    if t.get("question"):
        out["question"] = t["question"]
    if t.get("video"):
        out["video"] = {k: t["video"].get(k) for k in ("id", "title", "url", "focus", "help_id")}
    if t.get("asked"):                             # Group B's answer to a typed question (lesson)
        out["answers_question"] = True
    return out


def _done(n: int, noun: str = "exercise") -> str:
    """How many exercises are behind them, said only when there are some."""
    return "" if n <= 0 else (f"1 {noun} done so far." if n == 1 else f"{n} {noun}s done so far.")


def welcome_back(n: int, own: int) -> str | None:
    """The memory group's line about its last lesson (TA6.5 phase D, spec section 8
    "Returning learner"): two counts from that lesson's record, checkable by anyone
    who reads it. None when there is nothing to count."""
    if n <= 0:
        return None
    if n == 1:
        return ("Last lesson: 1 question, right on your own on the first try." if own >= 1
                else "Last lesson: 1 question.")
    if own <= 0:
        return f"Last lesson: {n} questions."
    return f"Last lesson: {n} questions, {own} of them right on your own on the first try."


def resume_hint(state: dict, title: str | None) -> str | None:
    """One line for the entry card: where the student left off (UI doc 6.2). A lesson
    (TA6.5) says lesson and questions, as the lesson's own screens do."""
    screen = state.get("screen")
    if state.get("plan") == placement_first.PLAN and screen != "ended":
        return placement_first.resume_hint(state)
    lesson = state.get("plan") == "game"
    plan, noun = ("lesson", "question") if lesson else ("plan", "exercise")
    done = len(state.get("finished") or [])
    if screen in ("summary", "ended"):
        return f"Your last {plan} is finished. You can start a new one."
    if screen == "welcome":
        return f"Your {plan} is ready to start."
    if (state.get("placement") or {}).get("status") == "running":
        return "You were in the warm-up before your first question."
    if title:
        return f"You were working on: {title}. {_done(done, noun)}".strip()
    return _done(done, noun) or f"Your {plan} is under way."

"""
The starting-point lab: P1, P2 and P3 of docs/tutor-agent/background/ai-tutor-controller-zh.md (local).

P1. A student who opens it answers two to four small tasks on a diagram (D1-D4,
plus one re-check D1a / D2a / D3a), gets ONE suggested first exercise with the
reasons in their own actions, and tries it (or a harder / easier one, or an
example first).

P2. From there a short plan leads to the shared scenario, appending 69 to
16 -> 41 -> 65 (the last blank, `___ = newNode;`), then to a transfer: cutting
the tail link of another list, with no hints. A wrong pick in the scenario starts
a teaching episode (`_teach_wrong` / `_teach_probe`, the design's sections 6-7):

  picked `curr`  Q1 "new example: after creating 32, where does 26.next lead?"
                 32   -> it thinks creating links: show the creation step
                 NULL -> Q2 "now run your line: from 26, one step leads where?"
                         32   -> it thinks moving curr links: show that step
                         NULL -> it traced both right: straight back to the blank
                 not sure (either question) -> a smaller list first
  picked `head`  show what moving head does
  after a demo   the student changes the arrow on the diagram, then goes back
                 to their own blank (their earlier picks shown) and writes it
  wrong again after help: name the arrow in code; then the finished program

At most two questions per episode, counted across retries. A prediction is not
a mistake on the exercise. "I'll fix it myself" ends the automatic help for the
episode until the student asks for one step. Help is recorded: an exercise
finished after help is "with help", never "on your own" (`finished_tasks`).
`teach="shadow"` (ADAPTIVE_LAB_TEACH) keeps the plain result instead and only
records what the episode would have done (`decision.basis.would`).

P3. Every move returns, besides the next state, the evidence to log: what the
move was for (`purpose_of`: entry / practice / probe / aside / transfer, apart
from support and navigation), the decision (`act` in the design's vocabulary,
the `rule` that fired, from RULES, and the `basis`: the inputs it used) and
what the page was sent (`shown_of`). `adaptive_research` freezes the bank and
these rules and replays logs.

Everything is code: routing and teaching decisions are pure functions of the
state (and the teach mode), every answer is judged by the lesson bank on the
server (its keys never reach the client: `public_view`), no model call, no
course data (mastery, attempts, XP, misconceptions, the study). State is a JSON
dict owned by the server (adaptive_practice.state). Bump POLICY_VERSION whenever
routing, teaching or what is shown changes, then refreeze (`lab_tool.py freeze`):
it is stamped on every event, and a pilot refuses to run unfrozen code.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

from .adaptive_lessons import TASKS, Task

POLICY_VERSION = "p3-demo-2026-12-21.1"
TEACH_MODES = ("on", "shadow")

MAX_ENTRY = 4
ENTRY_TASKS = ("D1", "D1a", "D2", "D2a", "D3", "D3a", "D4")
SCREENS = ("start", "diagnostic", "recommend", "demo", "trial", "result", "probe", "aside", "done")
SCENARIO = "tail"                    # the shared scenario: appending 69
TRANSFER, RECHECK = "unlink", "unlink2"
MAX_ASKED = 2

# A demo for each skill: "See an example" shows the one for the exercise in play.
EXAMPLE = {"K1": "intro", "K2": "linkDemo", "K3": "walkDemo", "K4": "headDemo"}

# The one-question trials, and what "harder" / "easier" switch to from each.
HARDER = {"move": "walk", "guard": "walk", "pair": "tail", "walk": "loopBug",
          "tail": "order", "loopBug": "order", "find": "order", "order": None}
EASIER = {"move": None, "guard": "move", "pair": "move", "walk": "guard",
          "tail": "pair", "loopBug": "walk", "find": "pair", "order": "tail"}
TRIALS = tuple(HARDER)

# How a finished exercise went. Only "independent" is evidence the student can
# do it alone (section 5: help is recorded, a retry is not a second success).
INDEPENDENT, CORRECTED, AFTER_EXAMPLE, ASSISTED, SKIPPED, MISSED = (
    "independent", "corrected", "after_example", "assisted", "skipped", "missed")


@dataclass(frozen=True)
class Route:
    title: str
    trial: str
    next_step: str            # what the suggestion does, in plain words
    example_first: bool = False
    plan: tuple[str, ...] = ()   # practice after the trial, on the way to the scenario


# The design's routing table (section 4) -> the first exercise -> the way to the
# shared scenario (section 6.1: three routes into the same tail insertion).
ROUTES = {
    "read": Route("Start with nodes and arrows", "move",
                  "We'll watch one step on a diagram, then you move a pointer yourself.",
                  example_first=True, plan=("pair",)),
    "move": Route("Practice moving a pointer", "move",
                  "Next, move a pointer one node along a longer list.", plan=("pair",)),
    "two_node": Route("Change one arrow", "pair",
                      "We'll start by changing one arrow between two nodes."),
    "pair_code": Route("Match the picture with the code", "tail",
                       "Next, pick the line of code that makes the list in the picture."),
    "guard": Route("Check a loop condition once", "guard",
                   "We'll check a loop condition once before tracing a whole loop.", plan=("walk",)),
    "trace": Route("Trace a whole loop", "walk",
                   "Next, trace a loop from start to finish.", plan=("loopBug",)),
    "head_bug": Route("Find the bug in a head insertion", "find",
                      "Next, find which line of a head insertion loses a node.", plan=("fix",)),
    "challenge": Route("Try an independent challenge", "order",
                       "You can try putting a whole tail insertion in order."),
    "basic": Route("Start with a basic exercise", "move",
                   "You stopped before the tasks finished, so this starts with a basic exercise. "
                   "You can pick a harder one.", plan=("pair",)),
}

# What the student did, in their own actions. Never a label, a score or a
# percentage (section 3). {pick} is the label of what they chose.
REASONS = {
    "D1": ("You moved p one node forward along its arrow.",
           "For p = p.next, you picked {pick} as where p ends up.",
           "You weren't sure yet where p = p.next takes p."),
    "D1a": ("You followed the arrow out of 4 to 7.",
            "Following the arrow out of 4, you picked {pick}.",
            "You weren't sure yet where the arrow out of 4 leads."),
    "D2": ("After p = q, you kept 5's arrow pointing at 9.",
           "After p = q, you said 5's arrow points to {pick}.",
           "You weren't sure yet whether p = q changes 5's arrow."),
    "D2a": ("After p = NULL, you kept 4's arrow pointing at 7.",
            "After p = NULL, you said 4's arrow points to {pick}.",
            "You weren't sure yet whether p = NULL changes 4's arrow."),
    "D3": ("You stopped the loop with p on 8, the last node.",
           "For the loop, you picked {pick} as where p stops.",
           "You weren't sure yet where the loop stops."),
    "D3a": ("You saw that p.next != NULL is false when p is on 7.",
            "You said p.next != NULL is still true when p is on 7.",
            "You weren't sure yet whether p.next != NULL holds when p is on 7."),
    "D4": ("You saw that 1's arrow ends up pointing at 1 itself.",
           "After head = n and then n.next = head, you said 1's arrow points to {pick}.",
           "You weren't sure yet where 1's arrow points after those two lines."),
}

ACTION_LABELS = {
    "begin": "Help me pick a starting point",
    "watch": "Watch a basic demo first",
    "skip": "I'll choose my own practice",
    "stop": "End here and get a suggestion",
    "start": "Start",
    "example": "See an example first",
    "harder": "Try a harder one",
    "easier": "Try an easier one",
    "redo": "Redo the starting tasks",
    "continue": "Continue",
    "retry": "Try again",
    "next": "Next exercise",
    "choose": "Choose another exercise",
    "help": "Show me one step",
    "decline": "I'll fix it myself",
    "restart": "Start over",
}

# What the controller says in the teaching episode. Facts about the board only,
# never the token that fills the blank.
SAY = {
    "ask": "Not yet. Before you change it, one question about what the code does.",
    "ask2": "Keep the same starting list. Predict the effect of one more line.",
    "slip": "You traced both steps right. Try line 4 again.",
    "repaired": "You made the walk from head reach 69. Now write that change as line 4.",
    "back": "Back to line 4. Your earlier picks are shown.",
    "declined": "Go ahead. You can ask for one step any time.",
    "repair": "Change one arrow on the diagram so a walk from head visits every node and ends at 69.",
    "not_yet_link": "Not yet: follow the arrows from head and see where the walk ends. Try another arrow.",
    "not_yet": "Not yet. Look at the diagram again and try another answer.",
    "recheck": "Now a new list, on your own.",
    "demo_create": "On the original list, watch what line 3 does on its own.",
    "demo_yours": "Back on the original list, watch what your line changes.",
    "demo_wrong": "Not quite. Here is what your line does.",
    "demo_linked": "Here is the finished program.",
    "demo_transfer": "Not this time. Watch it on a different list, then try a new one.",
}


# ── routing (pure) ───────────────────────────────────────────────────────────

def _ok(answers: dict, key: str) -> bool:
    return answers.get(key) == "correct"


def next_entry(answers: dict) -> str | None:
    """The next entry task, or None when routing has enough (2 or 4 tasks).

    D1 wrong / unsure -> D1a, then stop. D1 right -> D2 and D3 whatever D2 gave.
    Then D2 wrong -> D2a (D3's answer is kept for later); only D3 wrong -> D3a;
    both right -> D4."""
    if "D1" not in answers:
        return "D1"
    if not _ok(answers, "D1"):
        return None if "D1a" in answers else "D1a"
    for key in ("D2", "D3"):
        if key not in answers:
            return key
    if not _ok(answers, "D2"):
        return None if "D2a" in answers else "D2a"
    if not _ok(answers, "D3"):
        return None if "D3a" in answers else "D3a"
    return None if "D4" in answers else "D4"


def route(answers: dict, finished: bool) -> str:
    """The suggestion for a finished entry run; "basic" when it was stopped early."""
    if not finished:
        return "basic"
    if not _ok(answers, "D1"):
        return "move" if _ok(answers, "D1a") else "read"
    if not _ok(answers, "D2"):
        return "pair_code" if _ok(answers, "D2a") else "two_node"
    if not _ok(answers, "D3"):
        return "trace" if _ok(answers, "D3a") else "guard"
    return "challenge" if _ok(answers, "D4") else "head_bug"


def next_task(state: dict) -> str | None:
    """The next exercise after the current one (section 6.1, first version):
    the route's practice, then the shared scenario, then the transfer. A
    student who put a whole tail insertion in order on their own skips the
    scenario. None = the plan is complete."""
    done = state["finished"]
    for task in ROUTES[state["route"]].plan:
        if task not in done:
            return task
    if SCENARIO not in done and done.get("order") not in (INDEPENDENT, CORRECTED):
        return SCENARIO
    if TRANSFER not in done:
        return TRANSFER
    return None


def why(state: dict) -> list[str]:
    """The suggestion's reasons: only what this student did, in order."""
    answers, picks = state["answers"], state["picks"]
    done = [k for k in state["order"] if k in answers]
    if done and all(answers[k] == "unsure" for k in done):
        lines = ["You weren't sure about these yet. That's fine: we'll start small, with a diagram."]
    else:
        lines = []
        for key in done:
            right, wrong, unsure = REASONS[key]
            outcome = answers[key]
            if outcome == "correct":
                lines.append(right)
            elif outcome == "unsure":
                lines.append(unsure)
            else:
                lines.append(wrong.format(pick=_label(TASKS[key], picks.get(key))))
    lines.append(ROUTES[state["route"]].next_step)
    return lines


def _label(task: Task, choice: str | None) -> str:
    for c in task.choices():
        if c["id"] == choice:
            return c["label"]
    return str(choice)


# ── decisions: the vocabulary of the design's section 6, and every rule ──────

# What the controller did, in the design's words (section 6), plus the moves
# that are the student's own choices.
ACTS = ("ASK", "RECOMMEND", "START", "DEMO", "TRY", "SIMPLIFY", "RETRY", "RESULT",
        "NEXT", "TRANSFER", "DONE", "RESPECT", "RETURN")

# Every rule a decision can name, in plain words (the export's README lists them).
RULES = {
    "entry.next": "the routing table needs another entry task",
    "entry.route": "the entry tasks routing needed are answered: suggest the first exercise",
    "entry.stopped": "the student stopped the entry tasks: suggest the basic exercise",
    "route.start": "the student started the suggested exercise",
    "route.example_first": "the suggestion starts with an example (reading a diagram was not sure yet)",
    "answer.correct": "the exercise is solved",
    "answer.wrong": "a wrong answer where the lab does not teach: the plain result",
    "teach.ask_q1": "The student picked curr. A new list tests whether they expect creation alone to change a link.",
    "teach.head": "picked head: show what moving head does",
    "teach.questions_used": "picked curr again, both questions used: show what their line does",
    "teach.declined": "wrong after 'I'll fix it myself': the plain result, no automatic help",
    "teach.after_help.name_arrow": "wrong again after help: name the arrow in code",
    "teach.after_help.program": "wrong a second time after help: show the finished program",
    "teach.after_help.done": "wrong a third time after help: the plain result",
    "teach.shadow": "teaching is in shadow mode: the plain result; `would` is what it would have done",
    "probe.q1_new": "They predicted a link from 26 to 32 after creation alone. Show that step on the original list.",
    "probe.q1_null": "They correctly predicted that 26.next stays NULL after creation. Now isolate the effect of moving curr.",
    "probe.q2_new": "They predicted a link from 26 to 32 only after moving curr. Replay their assignment on the original list.",
    "probe.q2_null": "Both predictions were correct. Let the student retry without a hint.",
    "probe.unsure": "not sure: the same change on a one-node list first",
    "aside.done": "the step on the side is done: back to their blank",
    "aside.again": "not yet on the side step: the same board again",
    "aside.stuck": "wrong twice on the side step: show the finished program, then back",
    "transfer.missed": "the transfer missed on the first try: an example on another list, then a new list",
    "transfer.missed.shadow": "the transfer missed, teaching in shadow mode: the plain result",
    "demo.then_trial": "after the example: the exercise",
    "demo.then_diagram": "after the demo: the change on the diagram",
    "demo.then_blank": "after the finished program: back to their blank",
    "demo.then_new_list": "after the transfer's example: a new list, no hints",
    "demo.back_to_start": "after the opening demo: back to the start card",
    "student.begin": "the student asked for a starting point",
    "student.watch": "the student asked for the opening demo",
    "student.skip": "the student will choose their own practice",
    "student.redo": "the student redoes the entry tasks",
    "student.harder": "the student picked the harder exercise",
    "student.easier": "the student picked the easier exercise",
    "student.example": "the student asked for an example",
    "student.help": "the student asked for one step: the step their last pick gets wrong",
    "student.decline": "the student will fix it themselves: no automatic help until they ask",
    "student.retry": "the student tries the exercise again",
    "student.next": "the student moves on: the next exercise in the plan, the transfer, or the end",
    "student.choose": "the student leaves the exercise to choose another",
    "student.restart": "the student starts the lab over",
}


def _d(act: str, rule: str, **basis) -> dict:
    assert act in ACTS and rule in RULES, (act, rule)
    return {"act": act, "rule": rule, "basis": basis}


# ── the teaching episode on the scenario (pure) ──────────────────────────────

def _teach_wrong(ep: dict, pick: str) -> tuple[str, str | None, str, str]:
    """A wrong pick in the scenario's blank: what happens next (section 6's
    table, top down). Returns (screen, task, act, rule); updates `ep` in place."""
    if ep["declined"]:
        return "result", None, "RESULT", "teach.declined"
    if ep["helped"]:
        ep["after_help"] += 1
        if ep["after_help"] == 1:
            ep["helped"].append("edgeName")
            ep["say"] = None
            return "aside", "edgeName", "SIMPLIFY", "teach.after_help.name_arrow"
        if ep["after_help"] == 2:
            ep["helped"].append("linked")
            ep["say"] = "demo_linked"
            return "demo", "linked", "DEMO", "teach.after_help.program"
        return "result", None, "RESULT", "teach.after_help.done"
    if pick == "head":
        ep["hypothesis"] = "head"
        ep["helped"].append("headMoveDemo")
        ep["say"] = "demo_wrong"
        return "demo", "headMoveDemo", "DEMO", "teach.head"
    if ep["asked"] == 0:
        ep["asked"] = 1
        ep["say"] = "ask"
        return "probe", "Q1", "ASK", "teach.ask_q1"
    # both questions used, and `curr` again: show what their line does
    ep["helped"].append("moveDemo")
    ep["say"] = "demo_wrong"
    return "demo", "moveDemo", "DEMO", "teach.questions_used"


def _teach_probe(ep: dict, key: str, choice: str) -> tuple[str, str | None, str, str]:
    """Q1 / Q2 answered (section 7): a demo of the step that differs, a second
    question, straight back to the blank, or a smaller list."""
    ep["q1" if key == "Q1" else "q2"] = choice
    if choice == "unsure":
        ep["helped"].append("oneNode")
        ep["say"] = "repair"
        return "aside", "oneNode", "SIMPLIFY", "probe.unsure"
    if key == "Q1" and choice == "d":
        ep["hypothesis"] = "create"
        ep["helped"].append("createDemo")
        ep["say"] = "demo_create"
        return "demo", "createDemo", "DEMO", "probe.q1_new"
    if key == "Q1":
        ep["asked"] = 2
        ep["say"] = "ask2"
        return "probe", "Q2", "ASK", "probe.q1_null"
    if choice == "d":
        ep["hypothesis"] = "move"
        ep["helped"].append("moveDemo")
        ep["say"] = "demo_yours"
        return "demo", "moveDemo", "DEMO", "probe.q2_new"
    ep["hypothesis"] = "slip"
    ep["say"] = "slip"
    return "trial", SCENARIO, "RETRY", "probe.q2_null"     # no help given


# ── state ────────────────────────────────────────────────────────────────────

def start_state(trials: int = 0, skipped: bool = False) -> dict:
    return {
        "v": 3,
        "screen": "start",
        "answers": {},        # entry task -> correct | wrong | unsure
        "picks": {},          # entry task -> the choice id they confirmed
        "order": [],          # entry tasks in the order they were answered
        "task": None,         # the task on screen
        "finished": False,    # every entry task routing needed was answered
        "route": None,
        "trial": None,        # the exercise in play: _new_trial()
        "trials": trials,     # exercises started so far, never reset: numbers each one (trial "n")
        "after_demo": None,   # where Continue goes: start | trial | repair | return | recheck
        "skipped": skipped,
        "finished_tasks": {},  # exercise -> independent | corrected | after_example | assisted | missed | skipped
        "exposure": {},  # bounded by the fixed task bank; survives re-selection, redo and restart
    }


def _fresh(state: dict) -> dict:
    """Clear the plan, not prior attempts or assistance on the same items."""
    fresh = start_state(state.get("trials", 0), state.get("skipped", False))
    return {**fresh, "exposure": state.get("exposure", {})}


def normalize(state: dict | None) -> dict:
    """A stored state this code can't read (an older shape) starts over."""
    if not isinstance(state, dict) or state.get("v") != 3 or state.get("screen") not in SCREENS:
        return start_state()
    task = state.get("task")
    if task is not None and task not in TASKS:
        return start_state()
    if state["screen"] in ("diagnostic", "demo", "trial", "probe", "aside") and task is None:
        return start_state()
    if state["screen"] in ("recommend", "trial", "result", "probe", "aside", "done") \
            and state.get("route") not in ROUTES:
        return start_state()
    if state["screen"] in ("trial", "result", "probe", "aside") and not state.get("trial"):
        return start_state()
    if "exposure" not in state:
        # v3 checkpoints from before per-task tracking retain some evidence.
        history = {k: {"attempts": 1, "help": v in (ASSISTED, AFTER_EXAMPLE)}
                   for k, v in state.get("finished_tasks", {}).items()}
        ep = state.get("trial")
        if ep:
            history[ep["task"]] = {"attempts": ep["tries"], "help": bool(ep["helped"] or ep["saw_example"])}
        return {**state, "exposure": history}
    return state


def _view_state(state: dict) -> dict:
    """`finished` is a key the entry part already uses; the exercises' record
    lives in finished_tasks. next_task reads it as `finished`."""
    return {**state, "finished": state["finished_tasks"]}


def _upcoming(state: dict) -> str | None:
    """What "next" leads to from here: the exercise on screen counts as left
    first (as `_next` does), so the label never names the exercise itself."""
    if state.get("trial"):
        state = _leave(state, state["trial"], state["screen"])
    return next_task(_view_state(state))


def _teaching(trial: dict | None) -> bool:
    """The scenario's episode, with teaching on (shadow: a plain exercise on screen)."""
    return bool(trial) and trial.get("task") == SCENARIO and trial.get("teach", "on") == "on"


def _actions(state: dict) -> list[str]:
    screen = state["screen"]
    trial = state.get("trial") or {}
    teaching = _teaching(trial)
    if screen == "start":
        return ["begin", "watch", "skip"]
    if screen == "diagnostic":
        return ["stop"]
    if screen == "recommend":
        first = ROUTES[state["route"]].trial
        acts = ["start", "example"]
        acts += [a for a, table in (("harder", HARDER), ("easier", EASIER)) if table[first]]
        return acts + ["redo"]
    if screen == "demo":
        return ["continue"] + (["decline"] if teaching and state["after_demo"] in ("repair", "return") else [])
    if screen in ("probe", "aside"):
        return ["decline"]
    if screen == "trial":
        return (["help"] if teaching else []) + ["choose"]
    if screen == "result":
        if trial["correct"]:
            return ["next", "choose"]
        if teaching:
            return ["retry", "help", "next", "choose"]
        return ["retry"] + ([] if trial["task"] in (TRANSFER, RECHECK) else ["example"]) + ["next", "choose"]
    if screen == "done":
        return ["restart"]
    return []


def _public_task(key: str) -> dict:
    t = TASKS[key]
    view = {
        "key": key, "phase": t.phase, "title": t.title, "prompt": t.prompt,
        "board": t.board, "code": list(t.code), "active_line": t.active_line,
        "caption": t.caption, "interaction": t.interaction,
    }
    if t.phase == "demo":
        view["before"] = t.before
        return view
    view["pick"] = (t.interaction if t.interaction in ("link", "order")
                    else "option" if t.options else "node")
    view["choices"] = t.choices()
    return view


HOW_TEXT = {
    INDEPENDENT: "on your own, first try.",
    CORRECTED: "on your own, after another try.",
    ASSISTED: "with help.",
    AFTER_EXAMPLE: "after an example, on a second new list.",
    MISSED: "not yet on your own.",
    SKIPPED: "not finished yet.",
}


def summary(state: dict) -> list[dict]:
    """The completion page: every exercise said apart (section 8), never
    merged into one grade, and the transfer (a new problem, no hints) kept
    apart from practice. Only what was actually tried; a side exercise left
    unfinished is not listed, the scenario and the transfer always are."""
    done = state["finished_tasks"]
    out = []
    # Follow the exercises actually attempted, including "fix" which is a
    # follow-up, never an entry choice. Fold the recheck into the transfer.
    for key in done:
        if key == RECHECK or key not in TASKS:
            continue
        how = done.get(key)
        if how is None or (how == SKIPPED and key != SCENARIO):
            continue
        if key == TRANSFER and how == MISSED and done.get(RECHECK) in (INDEPENDENT, CORRECTED):
            how = AFTER_EXAMPLE
        out.append({"task": key, "title": TASKS[key].title, "how": how, "says": HOW_TEXT[how],
                    "kind": "transfer" if key == TRANSFER else "practice",
                    "text": f"{TASKS[key].title}: {HOW_TEXT[how]}"})
    return out


def _result_hint(trial: dict) -> str | None:
    if trial["correct"] or trial["declined"] or trial["task"] in (TRANSFER, RECHECK):
        return None
    return TASKS[trial["task"]].hint


def public_view(state: dict) -> dict:
    """What the client may see. Never an answer key, never the routing table."""
    state = normalize(state)
    screen = state["screen"]
    view = {"screen": screen, "policy": POLICY_VERSION, "skipped": state["skipped"],
            "actions": [{"id": a, "label": _action_label(state, a)} for a in _actions(state)]}
    trial = state.get("trial")
    if screen == "diagnostic":
        key = state["task"]
        view["task"] = _public_task(key)
        view["progress"] = {"index": len(state["answers"]) + 1, "max": 2 if key == "D1a" else MAX_ENTRY}
    elif screen in ("demo", "trial", "probe", "aside"):
        view["task"] = _public_task(state["task"])
    if screen in ("demo", "trial", "probe", "aside") and trial:
        view["message"] = SAY.get(trial.get("say"))
        if screen == "trial" and trial["task"] == SCENARIO and trial["picks"]:
            view["earlier"] = [_label(TASKS[SCENARIO], p) for p in trial["picks"]]
    if screen in ("recommend", "trial", "result", "probe", "aside"):
        r = ROUTES[state["route"]]
        view["recommendation"] = {"key": state["route"], "title": r.title, "why": why(state),
                                  "trial": {"key": r.trial, "title": TASKS[r.trial].title}}
    if screen == "result":
        t = TASKS[trial["task"]]
        view["result"] = {
            "task": trial["task"], "title": t.title, "correct": trial["correct"], "tries": trial["tries"],
            "message": ("That's right." if trial["correct"]
                        else "Not this time. Your earlier progress is unchanged."),
            "hint": _result_hint(trial),
        }
        nxt = _upcoming(state)
        view["next"] = {"key": nxt, "title": TASKS[nxt].title} if nxt else None
    if screen == "done":
        view["summary"] = summary(state)
    return view


def shown_of(state: dict) -> dict:
    """What the page was sent, compactly, by key (the texts are frozen with the
    policy): the screen, the task, the controller's line, the buttons, the
    earlier picks, whether a hint was on the result. Logged with every move."""
    view = public_view(state)
    out = {"screen": view["screen"], "actions": [a["id"] for a in view["actions"]]}
    if "task" in view:
        out["task"] = view["task"]["key"]
    if view.get("message"):
        out["say"] = state["trial"]["say"]
    if view.get("earlier"):
        out["earlier"] = view["earlier"]
    if view["screen"] == "recommend":
        out["route"] = view["recommendation"]["key"]
    if "result" in view:
        out.update(task=view["result"]["task"], correct=view["result"]["correct"], hint=bool(view["result"]["hint"]))
        out["next"] = view["next"]["key"] if view["next"] else None
    if view["screen"] == "done":
        out["summary"] = {s["task"]: s["how"] for s in view["summary"]}
    return out


def _action_label(state: dict, action: str) -> str:
    label = ACTION_LABELS[action]
    if action in ("harder", "easier"):
        other = (HARDER if action == "harder" else EASIER)[ROUTES[state["route"]].trial]
        return f"{label}: {TASKS[other].title}"
    if action == "start":
        return f"Start: {TASKS[ROUTES[state['route']].trial].title}"
    if action == "next":
        nxt = _upcoming(state)
        return f"{label}: {TASKS[nxt].title}" if nxt else "Finish"
    return label


def allowed(state: dict) -> set[str]:
    """Every action this state accepts ("answer" needs a task with choices)."""
    state = normalize(state)
    acts = set(_actions(state)) | {"restart"}
    if state["screen"] in ("diagnostic", "trial", "probe", "aside"):
        acts.add("answer")
    return acts


def purpose_of(state: dict, action: str) -> str:
    """What a move was for, so practice and tests are never counted together:
    entry (placement), practice (an exercise, the scenario included), probe (a
    prediction: never a mistake on the exercise), aside (a step on the side of
    the episode), transfer (no hints, no help: the test of independence),
    support (asking for or refusing help, an example), navigate (the rest)."""
    state = normalize(state)
    screen = state["screen"]
    if action == "answer":
        if screen in ("diagnostic", "probe", "aside"):
            return {"diagnostic": "entry"}.get(screen, screen)
        return "transfer" if TASKS[state["task"]].phase == "transfer" else "practice"
    if action in ("help", "decline", "example", "watch"):
        return "support"
    return "navigate"


# ── moves ────────────────────────────────────────────────────────────────────

def advance(state: dict, action: str, choice: str | None = None, *, teach: str = "on") -> tuple[dict, dict]:
    """One move. Returns (next state, the event to log). ValueError when the
    move is not available here or the choice is not one of the task's.
    `teach` (ADAPTIVE_LAB_TEACH) applies to the exercises this move starts."""
    if teach not in TEACH_MODES:
        raise ValueError(f"Unknown teach mode {teach!r}.")
    state = normalize(state)
    if action not in allowed(state):
        raise ValueError("That action is unavailable at this step.")
    if (choice is not None) != (action == "answer"):
        raise ValueError("Only an answer carries a choice.")
    new, outcome, decision, detail = _move(state, action, choice, teach)
    # Count only submitted answers on the exercise itself. An example can
    # be seen before the first attempt; keep that evidence even on "choose".
    ep = new.get("trial")
    if ep:
        key = ep["task"]
        history = state["exposure"]
        prior = history.get(key, {})
        submitted = state["screen"] == "trial" and action == "answer"
        if submitted and outcome == "wrong" and new["screen"] == "result" and _result_hint(ep):
            ep["saw_hint"] = True
        evidence = {"attempts": prior.get("attempts", 0) + int(submitted),
                    "help": bool(prior.get("help") or ep["helped"] or ep["saw_example"] or ep.get("saw_hint"))}
        new = {**new, "exposure": {**history, key: evidence}}
    trial = state.get("trial") or {}
    task = state["task"] or (trial.get("task") if state["screen"] == "result" else None)
    event = {"screen": state["screen"], "action": action, "task": task,
             "skill": TASKS[task].skill if task in TASKS else None,
             "choice": choice, "outcome": outcome, "detail": detail or None,
             "purpose": purpose_of(state, action), "decision": {**decision, "teach": teach},
             "shown": shown_of(new)}
    return new, event


def _move(state: dict, action: str, choice: str | None, teach: str) -> tuple[dict, str | None, dict, dict]:
    """(next state, the server-judged outcome, the decision, detail)."""
    screen = state["screen"]
    if action == "restart":
        return _fresh(state), None, _d("RESPECT", "student.restart"), {}

    if screen == "start":
        if action == "begin":
            return ({**_fresh(state), "screen": "diagnostic", "task": next_entry({})}, None,
                    _d("ASK", "student.begin", task=next_entry({})), {})
        if action == "watch":
            return _demo(state, "intro", "start"), None, _d("DEMO", "student.watch", task="intro"), {}
        return {**state, "skipped": True}, None, _d("RESPECT", "student.skip"), {}

    if screen == "diagnostic":
        if action == "stop":
            new = _recommend(state, finished=False)
            return new, None, _d("RECOMMEND", "entry.stopped", answers=state["answers"], route=new["route"]), {}
        key = state["task"]
        outcome = _judge(TASKS[key], choice)
        answers = {**state["answers"], key: outcome}
        nxt = {**state, "answers": answers, "picks": {**state["picks"], key: choice},
               "order": [*state["order"], key]}
        detail = {"index": len(answers)}
        following = next_entry(answers)
        if following:
            return {**nxt, "task": following}, outcome, _d("ASK", "entry.next", answers=answers, task=following), detail
        new = _recommend(nxt, finished=True)
        return new, outcome, _d("RECOMMEND", "entry.route", answers=answers, route=new["route"]), detail

    if screen == "recommend":
        r = ROUTES[state["route"]]
        if action == "redo":
            return ({**_fresh(state), "screen": "diagnostic", "task": next_entry({})}, None,
                    _d("ASK", "student.redo", task=next_entry({})), {})
        if action in ("harder", "easier"):
            task = (HARDER if action == "harder" else EASIER)[r.trial]
            new, ep = _new_trial(state, task, action, teach=teach)
            return _to_trial(new, ep), None, _d("START", f"student.{action}", task=task, trial=ep["n"]), {}
        if action == "example" or r.example_first:
            new, ep = _new_trial(state, r.trial, "recommended", saw_example=True, teach=teach)
            demo = EXAMPLE[TASKS[r.trial].skill]
            rule = "student.example" if action == "example" else "route.example_first"
            return _demo({**new, "trial": ep}, demo, "trial"), None, _d("DEMO", rule, task=demo, trial=ep["n"]), {}
        new, ep = _new_trial(state, r.trial, "recommended", teach=teach)
        return _to_trial(new, ep), None, _d("START", "route.start", task=r.trial, trial=ep["n"]), {}

    if screen == "demo":
        if action == "decline":
            ep = copy.deepcopy(state["trial"])
            basis = _basis(ep)
            return _decline(state, ep), None, _d("RESPECT", "student.decline", **basis), _episode_detail(ep)
        return _after_demo(state)

    if screen in ("probe", "aside"):
        ep = copy.deepcopy(state["trial"])
        if action == "decline":
            basis = _basis(ep)
            return _decline(state, ep), None, _d("RESPECT", "student.decline", **basis), _episode_detail(ep)
        return _answer_aside(state, ep, choice)

    if screen == "trial":
        ep = copy.deepcopy(state["trial"])
        if action == "choose":
            return _leave(state, ep, "recommend"), None, _d("RESPECT", "student.choose"), {}
        if action == "help":
            return _help(state, ep)
        return _answer_exercise(state, ep, choice)

    # result
    ep = copy.deepcopy(state["trial"])
    if action == "retry":
        ep.update(correct=None, say=None)
        return _to_trial(state, ep), None, _d("RETRY", "student.retry", trial=ep["n"]), {}
    if action == "help":
        return _help(state, ep)
    if action == "example":
        demo = EXAMPLE[TASKS[ep["task"]].skill]
        ep.update(correct=None, saw_example=True)
        return (_demo({**state, "trial": ep}, demo, "trial"), None,
                _d("DEMO", "student.example", task=demo, trial=ep["n"]), {})
    if action == "next":
        new = _next(state, ep, teach)
        if new["screen"] == "done":
            return new, None, _d("DONE", "student.next"), {}
        nxt = new["trial"]
        act = "TRANSFER" if nxt["task"] == TRANSFER else "NEXT"
        return new, None, _d(act, "student.next", task=nxt["task"], trial=nxt["n"]), {}
    return _leave(state, ep, "recommend"), None, _d("RESPECT", "student.choose"), {}   # choose


def _judge(task: Task, choice: str | None) -> str:
    verdict = task.score(choice)     # ValueError for anything not on offer
    return "unsure" if verdict is None else "correct" if verdict else "wrong"


def _recommend(state: dict, finished: bool) -> dict:
    return {**state, "screen": "recommend", "task": None, "finished": finished,
            "route": route(state["answers"], finished), "trial": None}


def _new_trial(state: dict, task: str, chosen: str, saw_example: bool = False,
               teach: str = "on") -> tuple[dict, dict]:
    n = state.get("trials", 0) + 1
    previous = state["exposure"].get(task, {})
    ep = {"n": n, "task": task, "chosen": chosen, "teach": teach, "tries": 0,
          "prior_help": previous.get("help", False), "prior_attempts": previous.get("attempts", 0),
          "saw_example": saw_example, "correct": None,
          # the scenario's teaching episode
          "errors": 0, "picks": [], "asked": 0, "q1": None, "q2": None, "hypothesis": None,
          "declined": False, "helped": [], "after_help": 0, "aside_errors": 0, "say": None}
    return {**state, "trials": n}, ep


def _to_trial(state: dict, ep: dict) -> dict:
    return {**state, "screen": "trial", "task": ep["task"], "trial": ep, "after_demo": None}


def _demo(state: dict, key: str, after: str) -> dict:
    return {**state, "screen": "demo", "task": key, "after_demo": after}


def _record(state: dict, task: str, how: str) -> dict:
    """How an exercise went. The first record stands (a retry is not a second
    success), except a left one: coming back and solving it is a corrected
    success, never a first try."""
    done = dict(state["finished_tasks"])
    if done.get(task) == SKIPPED:
        done[task] = CORRECTED if how == INDEPENDENT else how
    else:
        done.setdefault(task, how)
    return {**state, "finished_tasks": done}


def _leave(state: dict, ep: dict, screen: str) -> dict:
    """Leaving an exercise that was tried and not solved records it as left."""
    if ep.get("correct") is not True and ep["tries"] > 0:
        state = _record(state, ep["task"], SKIPPED)
    return {**state, "screen": screen, "task": None}


def _next(state: dict, ep: dict, teach: str) -> dict:
    state = _leave(state, ep, "result")
    nxt = next_task(_view_state(state))
    if nxt is None:
        return {**state, "screen": "done", "task": None, "trial": None}
    new, ep2 = _new_trial(state, nxt, "plan", teach=teach)
    return _to_trial(new, ep2)


def _helped(ep: dict) -> bool:
    return bool(ep["helped"] or ep["saw_example"] or ep.get("saw_hint") or ep.get("prior_help"))


def _how(ep: dict) -> str:
    if ep["task"] == RECHECK:
        return INDEPENDENT if ep["tries"] == 1 else CORRECTED
    if _helped(ep):
        return ASSISTED
    return INDEPENDENT if ep["tries"] == 1 and not ep.get("prior_attempts") else CORRECTED


def _episode_detail(ep: dict) -> dict:
    return {"trial": ep["n"], **{k: copy.deepcopy(ep[k]) for k in
                                 ("errors", "asked", "q1", "q2", "hypothesis", "declined", "helped")}}


def _basis(ep: dict, **extra) -> dict:
    """The inputs a teaching decision reads, as they were when it was made."""
    return {"trial": ep["n"], "errors": ep["errors"], "asked": ep["asked"], "declined": ep["declined"],
            "helped": len(ep["helped"]), "after_help": ep["after_help"], **extra}


def _answer_exercise(state: dict, ep: dict, choice: str) -> tuple[dict, str, dict, dict]:
    task = ep["task"]
    outcome = _judge(TASKS[task], choice)
    ep["tries"] += 1
    ep["say"] = None
    detail = dict(trial=ep["n"], route=state["route"], chosen=ep["chosen"], attempt=ep["tries"],
                  first_try=ep["tries"] == 1 and not ep.get("prior_attempts") and not ep.get("prior_help"),
                  saw_example=ep["saw_example"], helped_before=_helped(ep))
    if outcome == "correct":
        ep["correct"] = True
        how = _how(ep)
        detail.update(how=how)
        if task == SCENARIO:
            detail.update(_episode_detail(ep))
        new = _record({**state, "trial": ep}, task, how)
        return ({**new, "screen": "result", "task": None}, outcome,
                _d("RESULT", "answer.correct", trial=ep["n"], attempt=ep["tries"], how=how), detail)
    ep["correct"] = False

    def result(s: dict) -> dict:
        return {**s, "screen": "result", "task": None, "trial": ep}

    if task == SCENARIO:
        ep["errors"] += 1
        ep["picks"].append(choice)
        basis = _basis(ep, pick=choice)
        if ep.get("teach", "on") == "shadow":
            _, aside, act, rule = _teach_wrong(copy.deepcopy(ep), choice)     # what it WOULD do
            detail.update(_episode_detail(ep))
            return (result(state), outcome,
                    _d("RESULT", "teach.shadow", **basis, would={"act": act, "rule": rule, "task": aside}), detail)
        screen, aside, act, rule = _teach_wrong(ep, choice)
        detail.update(_episode_detail(ep))
        decision = _d(act, rule, **basis, task=aside)
        if screen == "demo":
            after = "return" if aside == "linked" else "repair"
            return _demo({**state, "trial": ep}, aside, after), outcome, decision, detail
        if screen in ("probe", "aside"):
            return {**state, "screen": screen, "task": aside, "trial": ep}, outcome, decision, detail
        return result(state), outcome, decision, detail
    if task == TRANSFER and ep["tries"] == 1:
        # help, then a NEW list with the help taken away (section 6.1)
        new = _record({**state, "trial": ep}, task, MISSED)
        if ep.get("teach", "on") == "shadow":
            return (result(new), outcome,
                    _d("RESULT", "transfer.missed.shadow", trial=ep["n"],
                       would={"act": "DEMO", "rule": "transfer.missed", "task": "cutDemo"}), detail)
        ep["say"] = "demo_transfer"
        return (_demo(new, "cutDemo", "recheck"), outcome,
                _d("DEMO", "transfer.missed", trial=ep["n"], task="cutDemo"), detail)
    return result(state), outcome, _d("RESULT", "answer.wrong", trial=ep["n"], attempt=ep["tries"]), detail


def _answer_aside(state: dict, ep: dict, choice: str) -> tuple[dict, str, dict, dict]:
    """A question or a hands-on step inside the scenario's episode."""
    key = state["task"]
    outcome = _judge(TASKS[key], choice)
    if state["screen"] == "probe":
        basis = _basis(ep, question=key, answer=choice)
        screen, nxt, act, rule = _teach_probe(ep, key, choice)
        detail = {"phase": "probe", **_episode_detail(ep)}
        decision = _d(act, rule, **basis, task=nxt)
        if screen == "demo":
            return _demo({**state, "trial": ep}, nxt, "repair"), outcome, decision, detail
        if screen == "trial":
            return _to_trial(state, ep), outcome, decision, detail
        return {**state, "screen": screen, "task": nxt, "trial": ep}, outcome, decision, detail
    basis = _basis(ep, step=key, misses=ep["aside_errors"])
    detail = {"phase": "aside", **_episode_detail(ep)}
    if outcome == "correct":
        ep["aside_errors"] = 0
        ep["say"] = "repaired" if key in ("repair", "oneNode") else "back"
        return _to_trial(state, ep), outcome, _d("RETRY", "aside.done", **basis, task=SCENARIO), detail
    ep["aside_errors"] += 1
    if ep["aside_errors"] >= 2:                     # still stuck: the finished program, then back
        ep["aside_errors"] = 0
        ep["helped"].append("linked")
        ep["say"] = "demo_linked"
        return (_demo({**state, "trial": ep}, "linked", "return"), outcome,
                _d("DEMO", "aside.stuck", **basis, task="linked"), detail)
    ep["say"] = "not_yet_link" if TASKS[key].interaction == "link" else "not_yet"
    return {**state, "trial": ep}, outcome, _d("TRY", "aside.again", **basis, task=key), detail


def _after_demo(state: dict) -> tuple[dict, None, dict, dict]:
    after = state["after_demo"]
    ep = copy.deepcopy(state["trial"]) if state.get("trial") else None
    if after == "trial" and ep:
        return _to_trial(state, ep), None, _d("START", "demo.then_trial", task=ep["task"], trial=ep["n"]), {}
    if after == "repair" and ep:
        ep["say"] = "repair"
        ep["helped"].append("repair")
        return ({**state, "screen": "aside", "task": "repair", "trial": ep, "after_demo": None}, None,
                _d("TRY", "demo.then_diagram", trial=ep["n"], task="repair"), {})
    if after == "return" and ep:
        ep["say"] = "back"
        return _to_trial(state, ep), None, _d("RETRY", "demo.then_blank", trial=ep["n"], task=SCENARIO), {}
    if after == "recheck":
        new, recheck = _new_trial(state, RECHECK, "plan", saw_example=True,
                                  teach=ep["teach"] if ep else "on")
        recheck["say"] = "recheck"
        return (_to_trial(new, recheck), None,
                _d("TRANSFER", "demo.then_new_list", task=RECHECK, trial=recheck["n"]), {})
    return ({**state, "screen": "start", "task": None, "after_demo": None}, None,
            _d("RETURN", "demo.back_to_start"), {})


def _decline(state: dict, ep: dict) -> dict:
    """"I'll fix it myself": back to their blank, no automatic help until they ask."""
    ep["declined"] = True
    ep["say"] = "declined"
    return _to_trial(state, ep)


def _help(state: dict, ep: dict) -> tuple[dict, None, dict, dict]:
    """The student asked for one step: the step their last pick gets wrong
    (nothing picked yet: what creating does), then they change the arrow."""
    last = ep["picks"][-1] if ep["picks"] else None
    basis = _basis(ep, pick=last)
    demo = {"curr": "moveDemo", "head": "headMoveDemo"}.get(last, "createDemo")
    ep.update(declined=False, correct=None, say="demo_create" if last is None else "demo_yours")
    ep["helped"].append(demo)
    return (_demo({**state, "trial": ep}, demo, "repair"), None,
            _d("DEMO", "student.help", **basis, task=demo), _episode_detail(ep))

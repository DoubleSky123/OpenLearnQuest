"""Group A, the rule baseline (TA6.5 section 8; architecture doc section 8): the
regular game's teaching inside a question, moved from the browser (AgenticSession,
hooks/useScaffold.js, services/miraGame.js) to the server, with no model. The browser's
copy, miraGame.js, was removed in phase D: the names below (stepTurn, wrongTurn, ...)
say which of its functions each one replaced.

On a lesson's practice or review question (a run of plan "game"), after each wrong
answer:
  every wrong answer      the board's verdict and this step's authored hint, as
                          Mira's line (fill-in: the blank's step hint; finding the
                          bug: the hint of the line they wrongly suspected; the fix:
                          the bug line's step hint; ordering: the game's ordering
                          hint). The hint is help: it is recorded as delivered.
  the first wrong answer  the operation's animation opens (a help too)
  the second (scaffold >= 2, once per question)
                          what their answer does on this list, worked out by running
                          it (pseudo_exec.judge: their pick with every other line as
                          it should be, their fix, their order; never while they are
                          still looking for the bug line, where it would point at the
                          bug), then the step's hint question. The old game asked the
                          model for this message; here it is fixed.
  scaffold 4 and >= 3 wrong
                          the final hint can be opened (the student asks: `reveal`),
                          the answer for the step on screen only
  scaffold = the emotion's starting level (engaged 0, confused 1, frustrated 2,
  bored 0) + the wrong answers on this question, at most 4: the game passes no mastery
  to the scaffold, so its full ladder applies.
A step done right, a question done, an operation mastered, a unit finished, a new
question type unlocked (the student chooses: `advance` / `stay`): the game's lines.
Mira does not repeat the step note: the board prints it under the list.

What changed from the old game on purpose (doc section 8, decisions 1 and 8): the
second-mistake message is fixed instead of written by the model, and the find-the-bug
line "Ask the same kind of question about the other lines." is gone (it adds nothing:
screenshot 04). Bump RULE_BASELINE_VERSION whenever a rule or a line here changes,
then rewrite tests/fixtures/teaching/rule_baseline.json
(`python tests/test_teaching_baseline_a.py --write`) and read the diff.

Group B uses the same function as its fallback: when the model's proposal fails or
is refused, this is what the student gets in that situation (doc 9.4).
"""
from __future__ import annotations

import logging

from .. import curriculum
from .. import item_quality as iq
from .. import pseudo_exec as px
from ..static_questions import TEMPLATES
from .policies import Proposal

log = logging.getLogger(__name__)

RULE_BASELINE_VERSION = "a4-2026-12-27"

EMOTION_BASELINE = {"engaged": 0, "confused": 1, "frustrated": 2, "bored": 0}
CAP = 4                          # useScaffold's cap without a mastery value (the game passes none)
PUSH_LEVEL = 2                   # the second-mistake message needs scaffold >= 2
FINAL_HINT_LEVEL = 4
FINAL_HINT_MIN_ERRORS = 3        # useScaffold.FINAL_HINT_MIN_ERRORS (tutor_agent checks the same)

TYPE_NAME = {1: "Fill in the Blank", 2: "Find the Bug", 3: "Code Ordering"}
RANK = {"fill_blank": 1, "find_bug": 2, "ordering": 3}
TITLE = {"fill_blank": "Fill in the blanks", "find_bug": "Find the bug", "ordering": "Put the steps in order"}
HOW = {
    "fill_blank": "Pick what belongs in each blank, from the top.",
    "find_bug": "One line keeps the code from working. Click the line you think is wrong.",
    "ordering": "Click the blocks into an order that works.",
}
ON_YOUR_OWN = {
    "fill_blank": "Every blank right on the first try. The code now builds the goal list.",
    "find_bug": "You found the broken line and chose its fix on the first try.",
    "ordering": "Every step in a working order on the first try.",
}
FINAL_HINT_NOTE = "If you need it, the card under the code can now show the answer for the step you are on."
ANIMATION_MORE = " The Animation button replays the whole operation step by step."
TRY_EACH = " Try each option on the current state: which one lets this line do its job?"
HUNT_PUSH = ("Run the code on this list one line at a time and keep track of where each pointer points. "
             "The bug is the first line after which the list can no longer reach the goal.")

_RETURNS_LIST = ("mergeSortedLists", "sortList")

# AgenticSession's banner: why this question now (the course's purpose, game_master.plan_next).
# A plain practice question has none. The page draws the icon.
BANNER = {
    "review": "Quick review — something you have done before. It doesn't affect your progress.",
    "detour": "Same idea, different operation — a fresh angle before you go back.",
    "remediate": "A second look at something that tripped you up before — this time on a different list.",
}


# ── the scaffold and the rule ──────────────────────────────────────────────────

def scaffold(emotion: str | None, errors: int) -> int:
    """useScaffold.scaffoldState's level for this question."""
    return max(0, min(EMOTION_BASELINE.get(emotion or "engaged", 0) + errors, CAP))


def final_hint_ok(level: int, errors: int) -> bool:
    return level >= FINAL_HINT_LEVEL and errors >= FINAL_HINT_MIN_ERRORS


def fresh(emotion: str | None) -> dict:
    """The per-question state of the baseline (state["game"] while a lesson question is up)."""
    return {"animated": False, "pushed": False, "final_ready": False, "final": None,
            "max_level": scaffold(emotion, 0), "emotion": emotion or "engaged"}


def decide(game: dict, errors: int) -> Proposal:
    """What Group A does about a wrong answer, from the question's count of wrong
    answers (this one included) and what was already done on it."""
    emotion = game.get("emotion") or "engaged"
    level = scaffold(emotion, errors)
    animation = errors >= 1 and not game.get("animated")
    push = level >= PUSH_LEVEL and errors >= 2 and not game.get("pushed")
    final = final_hint_ok(level, errors) and not game.get("final_ready")
    rule = ("baseline.push" if push else "baseline.final_hint" if final else
            "baseline.first_mistake" if animation else "baseline.wrong")
    reason = {"baseline.push": "A second wrong answer: what the answer does on this list, then the step's question.",
              "baseline.final_hint": "Scaffold 4 after three wrong answers: the final hint can be opened.",
              "baseline.first_mistake": "The first wrong answer: the animation opens with the step's hint.",
              "baseline.wrong": "A wrong answer: the step's hint."}[rule]
    return Proposal("feedback", rule=rule, reason=reason, reason_code="retry_own",
                    basis={"errors": errors, "level": level, "emotion": emotion, "animation": animation,
                           "push": push, "final_hint": final, "version": RULE_BASELINE_VERSION})


# ── what their answer does, run as code ────────────────────────────────────────

def board(q: dict) -> px.Instance:
    extra = {"cycleTo": q["cycleTo"]} if q.get("cycleTo") is not None else None
    return iq.board_of(q["operation"], q.get("initialNodes") or [], q.get("operationValue"),
                       q.get("operationPosition"), extra)


def program(priv: dict, target: str, choice: str) -> list[str] | None:
    """The student's answer as a whole program: a fill-in pick with every other blank
    as it should be (only their pick differs from a working program), their fix in
    the bug line, their order. None while the bug line is being looked for: running
    the board's code then would show where it goes wrong, which is the exercise."""
    q = priv["question"]
    qtype = priv["qtype"]
    if qtype == "fill_blank":
        lines = list(q["pseudocode"])
        for sid, slot in priv["slots"].items():
            text = choice if sid == target else slot["answer_text"]
            lines[slot["line"]] = lines[slot["line"]].replace("___", text, 1)
        return lines
    if qtype == "find_bug":
        if target != "fix":
            return None
        lines = list(q["pseudocode"])
        lines[priv["bug_line"]] = choice
        return lines
    return choice.split("\n") if choice else None


def _chain(values) -> str:
    return " → ".join([*map(str, values), "NULL"])


def _listed(values) -> str:
    """29 / 29 and 80 / 29, 80 and 96."""
    words = [str(v) for v in values]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _what(operation: str, lines: list[str], inst: px.Instance, step_word: str) -> tuple[bool, str]:
    """(right on this board, what the program does on it, as a verb phrase)."""
    r = px.run(operation, lines, inst)
    if r.outcome == "compile_error":
        return False, f"cannot run: {r.error}"
    if r.outcome == "runtime_error":
        where = f" at {step_word} {r.line + 1}" if r.line is not None and 0 <= r.line < len(lines) else ""
        inside = " (inside the recursive call it makes)" if r.nested else ""
        err = r.error or "an error"
        if err.startswith("never stops"):
            return False, f"never stops{where}{inside}: it loops forever"
        if err.startswith("recursion never bottoms out"):
            return False, f"never stops{where}{inside}: the recursion never bottoms out"
        return False, f"crashes{where}{inside}: {err}"
    v = px.judge(operation, lines, inst)
    if v.correct:
        return True, "works"
    reason = v.reason
    if operation == "detectCycle":
        has = inst.cycle_to is not None
        return False, (f"answers {str(not has).lower()}, but this list "
                       f"{'has a cycle' if has else 'has no cycle'}")
    if reason == "the result is not a list":
        return False, "does not return a list"
    if reason == "the list now loops back on itself":
        return False, "makes the list loop back on itself"
    if reason == "a freed node is still in the list":
        return False, "leaves a freed node in the list"
    if reason.startswith("the list ends up"):
        values = px.run(operation, lines, inst).values or []
        if operation in _RETURNS_LIST:
            return False, f"returns {_chain(values)}" if values else "returns an empty list"
        return False, f"leaves the list as {_chain(values)}" if values else "leaves the list empty"
    if reason.startswith("node ") and "memory leak" in reason:
        # the judge names the first lost node only; `curr = NULL;` loses every one of them
        lost = px.run(operation, lines, inst).leaked or [reason.split()[1]]
        if len(lost) == 1:
            return False, f"loses node {lost[0]} without freeing it (a memory leak)"
        return False, f"loses nodes {_listed(lost)} without freeing them (a memory leak)"
    if reason.startswith("sorts, but"):
        return False, "sorts, but splits off one node at a time instead of halving the list"
    return False, reason


def _board_words(operation: str, inst: px.Instance) -> str:
    if operation == "mergeSortedLists":
        return f"the lists {_chain(inst.values)} and {_chain(inst.l2 or ())}"
    if not inst.values:
        return "an empty list"
    return f"the list {_chain(inst.values)}"


def consequence(priv: dict, target: str, choice: str) -> dict | None:
    """What the answer does, as a sentence's predicate: {"what", "elsewhere"}. On the
    student's board, or, for an answer that happens to work there, on the smallest of
    the game's test lists where it fails ("elsewhere" = that list, in words). None:
    it cannot be run, or must not be (the bug line is still being looked for)."""
    lines = program(priv, target, choice)
    if not lines:
        return None
    op = priv["operation"]
    step_word = "step" if priv["qtype"] == "ordering" else "line"
    try:
        ok, what = _what(op, lines, board(priv["question"]), step_word)
        if not ok:
            return {"what": what, "elsewhere": None}
        for inst in sorted(iq.boards(op), key=lambda b: len(b.values) + len(b.l2 or ())):
            bad, said = _what(op, lines, inst, step_word)
            if not bad:
                return {"what": said, "elsewhere": _board_words(op, inst)}
    except Exception:   # noqa: BLE001 — a teaching aid, never worth failing an answer
        log.warning("baseline: could not run %s", op, exc_info=True)
    return None


# ── what Mira says ─────────────────────────────────────────────────────────────

def code(s) -> str:
    return f"`{s}`"


def closest(q: dict, valid_orders: list[list[int]], attempt: list[str]) -> tuple[list[str], list[int]]:
    """The valid order closest to the attempt (most lines in place) and the positions
    where the attempt leaves it (frontend stepHints.selectOrderingHint)."""
    lines = q.get("pseudocode") or []
    best, score = [], -1
    for order in valid_orders or [q.get("correctOrder") or []]:
        cand = [lines[i] for i in order]
        n = sum(1 for i, line in enumerate(cand) if i < len(attempt) and attempt[i] == line)
        if n > score:
            best, score = cand, n
    wrong = [i for i, line in enumerate(best) if i >= len(attempt) or attempt[i] != line]
    return best, wrong


def ordering_text(q: dict, valid_orders: list[list[int]], attempt: list[str], content: dict | None) -> str:
    """miraGame.orderingWrongTurn without its tries note: the game's ordering hint
    (content = orchestrator.ordering_hint's), anchored on the step it names."""
    if content is None:
        return ("That order doesn’t work yet. Run it by hand on the current state, one step at a time, "
                "and find the first step that goes wrong.")
    ref = content.get("ref") or ""
    lines = q.get("pseudocode") or []
    if ref.startswith("step_hint:"):
        i = int(ref.split(":", 1)[1])
        if 0 <= i < len(lines):
            return f"Look at {code(lines[i])}. {content['text']}"
    if ref == "foreign":
        best, wrong = closest(q, valid_orders, attempt)
        slot = None
        if wrong and wrong[0] < len(best) and best[wrong[0]] in lines:
            hints = q.get("step_hints") or []
            j = lines.index(best[wrong[0]])
            slot = hints[j] if j < len(hints) else None
        return content["text"] + (f" {slot}" if slot else "")
    return content.get("text") or ""


def wrong_line(priv: dict, pick: dict, tries: int, content: dict | None,
               valid_orders=None) -> tuple[str, str, bool]:
    """(title, text, whether the line carries the authored help) for a wrong answer
    (miraGame.wrongTurn / orderingWrongTurn). `pick` = the progress pick ({target,
    choice, line?}); `tries` = wrong answers on this step so far, this one included;
    `content` = the help chosen for it (orchestrator._help_content). A line without
    an authored hint (the game's generic "run the code" wording) is no help."""
    q = priv["question"]
    qtype = priv["qtype"]
    ref = (content or {}).get("ref") or ""
    hint = (content or {}).get("text") if ref.startswith("step_hint:") else None
    if qtype == "ordering":
        text = ordering_text(q, valid_orders or [], (pick.get("choice") or "").split("\n"), content)
        title = ("One block doesn’t belong" if ref == "foreign" else
                 "Check one step" if ref.startswith("step_hint:") else "Not yet")
        return title, text + (ANIMATION_MORE if tries >= 3 else ""), bool(content and content.get("text"))
    if qtype == "find_bug" and pick.get("target") == "line":
        n = int(pick.get("line", 0)) + 1
        if hint:
            return f"Line {n} isn’t the bug", f"Line {n} does its job. {hint}", True
        return (f"Line {n} isn’t the bug", f"Line {n} does its job. Run the code on the current state one line at "
                "a time, and look for the first line that leads away from the goal.", False)
    if qtype == "find_bug":
        n = priv["bug_line"] + 1
        return ("Not that fix", f"That version of line {n} still doesn’t work on this list."
                + (f" {hint}" if hint else " Think about what this line has to keep hold of."), bool(hint))
    slot = priv["slots"][pick["target"]]
    n = slot["line"] + 1
    again = tries > 1
    text = f"{code(pick.get('choice'))} doesn’t fit line {n}{' either' if again else ''}."
    text += f" {hint}" if hint else " Think about what this line has to do on the current state."
    if tries == 2:
        text += TRY_EACH
    if tries >= 3:
        text += ANIMATION_MORE
    return ("Still not it" if again else "Not that one"), text, bool(hint)


def push_line(priv: dict, pick: dict, content: dict | None, valid_orders=None) -> tuple[str, str] | None:
    """(title, text) of the second-mistake message: what their answer does on this
    list, then the step's hint question. None while the bug line is looked for (see
    `feedback`) or when the answer cannot be run."""
    text = ran_line(priv, pick)
    if text is None:
        return None
    if priv["qtype"] == "ordering":
        follow = ordering_text(priv["question"], valid_orders or [], (pick.get("choice") or "").split("\n"), content)
        return "Let’s look at your answer", f"{text} {follow}".strip()
    hint = (content or {}).get("text") if (content or {}).get("ref", "").startswith("step_hint:") else None
    return "Let’s look at your answer", text + (f" {hint}" if hint else "")


def ran_line(priv: dict, pick: dict) -> str | None:
    """What an answer does when it runs, in a sentence, or None (see `push_line`)."""
    qtype = priv["qtype"]
    target = pick.get("target")
    if qtype == "find_bug" and target == "line":
        return None
    ran = consequence(priv, target, pick.get("choice") or "")
    if ran is None:
        return None
    if qtype == "fill_blank":
        n = priv["slots"][target]["line"] + 1
        subject = f"with {code(pick.get('choice'))} in line {n}, the program"
    elif qtype == "find_bug":
        n = priv["bug_line"] + 1
        subject = f"with line {n} as {code(pick.get('choice'))}, the program"
    else:
        subject = "the program in your order"
    if ran["elsewhere"]:
        return (f"{subject[0].upper()}{subject[1:]} works on this list, but not on every list: on "
                f"{ran['elsewhere']} it {ran['what']}.")
    return f"On this list, {subject} {ran['what']}."


def feedback(priv: dict, pick: dict, tries: int, content: dict | None, valid_orders=None, *,
             push: bool = False) -> dict:
    """Mira's line for a wrong answer: {"title", "text", "help", "push"}. `help` = what
    the line delivers ("consequence": what the answer does, with the step's hint;
    "hint": the step's authored hint; None: only the game's generic wording). `push` =
    the second-mistake message is due (decide's basis): what their answer does on this
    list, run as code, then the step's hint question. While the bug line is still
    looked for, nothing is run (it would point at the bug): the wrong line's verdict
    and hint, then a way to look. An answer that cannot be run gets the usual line."""
    hunting = priv["qtype"] == "find_bug" and pick.get("target") == "line"
    if push and not hunting:
        said = push_line(priv, pick, content, valid_orders)
        if said is not None:
            return {"title": said[0], "text": said[1], "help": "consequence", "push": True}
    title, text, used = wrong_line(priv, pick, tries, content, valid_orders)
    if push and hunting:
        return {"title": title, "text": f"{text} {HUNT_PUSH}", "help": "hint" if used else None, "push": True}
    return {"title": title, "text": text, "help": "hint" if used else None, "push": False}


HINT_TITLE = "A hint for this step"
LESSON_HOW = "Questions come one at a time, and each answer is checked as you go."


def lesson_welcome(unit) -> tuple[str, str]:
    """(title, text) of a lesson's first screen: which unit, its idea as the path says
    it, how the questions work. No promise about how many questions or how hard."""
    n = curriculum.UNITS.index(unit) + 1
    return f"Unit {n} · {unit.title}", f"{unit.big_idea} {LESSON_HOW}"


def hint_line(priv: dict, content: dict, valid_orders=None, last_order: list[str] | None = None) -> tuple[str, str]:
    """Mira's line when the student asks for help on a lesson question (the button
    or a typed question): the step's hint as the game shows it (an ordering's, for
    their last order, anchored on the step it names)."""
    if priv["qtype"] == "ordering" and last_order:
        return HINT_TITLE, ordering_text(priv["question"], valid_orders or [], last_order, content)
    return HINT_TITLE, content.get("text") or ""


def step_line(priv: dict, pick: dict, corrected: bool) -> tuple[str, str]:
    """A step done right that does not finish the question (miraGame.stepTurn without
    the step note: the board prints it under the list)."""
    if pick.get("target") == "line":
        n = int(pick.get("line", 0)) + 1
        return ("There it is" if corrected else "You found it",
                f"Line {n} is the bug. Now choose the version of line {n} that works.")
    n = priv["slots"][pick["target"]]["line"] + 1
    if corrected:
        return "That fixed it", f"{code(pick.get('choice'))} works on line {n}."
    return "Right", f"Line {n} is done."


def done_line(qtype: str, errors: int, helped: bool) -> tuple[str, str]:
    """miraGame.completeTurn: never claims more than happened."""
    if errors == 0 and not helped:
        return "Solved on your own", ON_YOUR_OWN.get(qtype, ON_YOUR_OWN["ordering"])
    if errors == 0:
        return ("Solved", "Done, with no wrong answers and some help along the way. The next one is a chance to "
                          "try it without help.")
    return ("Solved", f"Done — the code works now. It took {errors} wrong {'try' if errors == 1 else 'tries'} to "
                      "get here; the next one is a chance to do it straight through.")


def op_title(op: str) -> str:
    return (TEMPLATES.get(op) or {}).get("title") or op


def mastery_news(credit: dict, judged: dict | None = None, *, beside: bool = False) -> tuple[str, str] | None:
    """From the course record of this question: an operation newly done (an ordering without a
    mistake) and a unit newly done. Not "mastered", which this page said until a4: help is fine
    for it. `judged`: the rubric's word on the operation now, so that it says whether it is checked
    too (standing.py). `beside`: what comes next stands beside it (pathway.py) and says that the unit
    is done, so this line is about the operation alone."""
    from . import standing
    op = credit.get("operation")
    op_news = bool(credit.get("mastered")) and not credit.get("mastered_before")
    unit = credit.get("unit_done")
    if beside and op_news:
        unit = None
    if not op_news and not unit:
        return None
    parts = []
    if op_news:
        parts.append(standing.operation_done(op_title(op), judged, unit=unit["title"] if unit else None))
        home = curriculum.unit_of(op)
        if home is not None and not unit and not credit.get("unit_done"):
            parts.append(f"The idea behind it: {home.big_idea}")
    elif unit:
        parts.append(standing.OPERATION["unit"].format(unit=unit["title"]))
    if unit:
        nxt = credit.get("next_unit")
        if nxt and nxt.get("unlocked"):
            parts.append(f"Unit {nxt['number']}, “{nxt['title']}”, is open on your path.")
    title = f"Unit {unit['number']} is done" if unit else f"{op_title(op)}: done"
    return title, " ".join(parts)


def unlock_line(op: str, active: int, ceiling: int, fresh_unlock: bool) -> tuple[str, str, list]:
    """miraGame.unlockTurn: a question type the student is not practising yet. They
    choose: `advance` (play it from now on) or `stay`."""
    nxt = TYPE_NAME.get(ceiling, "a new question type")
    cur = TYPE_NAME.get(active, "this question type")
    if fresh_unlock:
        title = "New question type unlocked"
        text = f"{op_title(op)}: you’ve unlocked {nxt}. Try it now, or keep practising {cur} first."
    else:
        title = "Another question type is open"
        text = f"{op_title(op)}: {nxt} is open to you whenever you want it. Try it now, or keep practising {cur}."
    return title, text, [["advance", f"Try {nxt} now"], ["stay", "Keep practising"]]


def chosen_line(op: str, choice: str, before: int, after: int) -> str:
    if choice == "advance":
        return f"{TYPE_NAME.get(after, 'The new type')} it is, from your next {op_title(op)} question."
    return f"More {TYPE_NAME.get(before, 'of this type')} first, then."


# ── a new question ─────────────────────────────────────────────────────────────

def instruction(q: dict) -> str | None:
    """miraGame.questionInstruction: which value / index, said plainly."""
    v, p = q.get("operationValue"), q.get("operationPosition")
    v = v if isinstance(v, int) else None
    op = q.get("operation")
    if op == "insertAtHead":
        return f"Insert {v} at the head" if v is not None else None
    if op == "insertAtTail":
        return f"Insert {v} at the tail" if v is not None else None
    if op == "insertIntoEmpty":
        return f"Insert {v} into the empty list" if v is not None else None
    if op == "insertAtPosition":
        return f"Insert {v if v is not None else '?'} at index {p if p is not None else '?'}"
    if op == "removeAtPosition":
        return f"Remove the node at index {p if p is not None else '?'}"
    return {"removeAtHead": "Remove the head node", "removeAtTail": "Remove the last node",
            "deleteEntireList": "Delete every node in the list"}.get(op)


def intro_line(q: dict, qtype: str, *, first: bool) -> tuple[str, str]:
    line = instruction(q)
    if line:
        goal = f"{line}."
    elif q.get("operation") == "detectCycle":
        goal = "Decide whether this list loops back on itself."
    else:
        goal = f"{q.get('title') or op_title(q.get('operation'))}: make the list match the goal state."
    how = HOW.get(qtype, HOW["ordering"])
    if qtype == "ordering" and q.get("distractors"):
        how += " Not every block belongs."
    return ("Hi, I’m Mira" if first else TITLE.get(qtype, TITLE["ordering"])), f"{goal} {how}"


# ── the final hint ─────────────────────────────────────────────────────────────

def final_hint(priv: dict, target: str, last_order: list[str] | None) -> dict | None:
    """finalHint.finalHintFor: the answer for the step on screen, and why. Ordering:
    the step at the first place their last order leaves the closest working order."""
    q = priv["question"]
    lines = q.get("pseudocode") or []
    hints = q.get("step_hints") or []
    qtype = priv["qtype"]
    if qtype == "fill_blank":
        slot = priv["slots"].get(target)
        if slot is None:
            return None
        i = slot["line"]
        return {"step": i + 1, "label": f"Step {i + 1} is", "answer": lines[i].replace("___", slot["answer_text"], 1),
                "why": hints[i] if i < len(hints) else None}
    if qtype == "find_bug":
        i = priv["bug_line"]
        if target == "fix":
            return {"step": i + 1, "label": f"Line {i + 1} should read", "answer": priv["fix_text"],
                    "why": q.get("bug_explanation")}
        return {"step": i + 1, "label": f"The bug is on line {i + 1}", "answer": lines[i],
                "why": hints[i] if i < len(hints) else None}
    best, wrong = closest(q, priv.get("valid_orders") or [], last_order or [])
    k = wrong[0] if wrong else 0
    if k >= len(best):
        return None
    j = lines.index(best[k]) if best[k] in lines else -1
    return {"step": k + 1, "label": f"Step {k + 1} is", "answer": best[k],
            "why": hints[j] if 0 <= j < len(hints) else None}


def final_line(content: dict) -> str:
    """Mira's line when the student opens the final hint (FinalHintCard's wording)."""
    return f"{content['label']}: {code(content['answer'])}" + (f" Why: {content['why']}" if content.get("why") else "")


def all_lines() -> list[tuple[str, str, str, str | None]]:
    """Every sentence this module can say, for the teacher's sheet (teaching_tool lines):
    (where, key, text, risk). A line with a value in it is shown as its template
    ({...} = what the question or the student's answer puts there) or for one example.
    risk: "answer" = said while the student is still working on the step."""
    out = [
        ("Wrong fill-in pick", "baseline:wrong_fill",
         "`{their pick}` doesn’t fit line {n}. {the step's hint}", "answer"),
        ("Wrong fill-in pick, again on the same blank", "baseline:wrong_fill_again",
         "`{their pick}` doesn’t fit line {n} either. {the step's hint}" + TRY_EACH, "answer"),
        ("Wrong fill-in pick, a third time or more", "baseline:wrong_fill_more",
         "`{their pick}` doesn’t fit line {n} either. {the step's hint}" + ANIMATION_MORE, "answer"),
        ("Find the bug: a line that is not the bug", "baseline:wrong_line",
         "Line {n} does its job. {that line's hint}", "answer"),
        ("Find the bug: a wrong fix", "baseline:wrong_fix",
         "That version of line {n} still doesn’t work on this list. {the bug line's hint}", "answer"),
        ("Ordering: a wrong order", "baseline:wrong_order",
         "Look at `{the misplaced line}`. {its hint}", "answer"),
        ("Ordering: no hint fits", "baseline:wrong_order_plain", ordering_text({}, [], [], None), "answer"),
        ("Second wrong answer (fill-in)", "baseline:push_fill",
         "On this list, with `{their pick}` in line {n}, the program {what it does: e.g. leaves the list as "
         "40 → NULL}. {the step's hint}", "answer"),
        ("Second wrong answer (a wrong fix)", "baseline:push_fix",
         "On this list, with line {n} as `{their fix}`, the program {what it does}. {the bug line's hint}", "answer"),
        ("Second wrong answer (ordering)", "baseline:push_order",
         "On this list, the program in your order {what it does}. Look at `{the misplaced line}`. {its hint}",
         "answer"),
        ("Second wrong answer, a pick that works on this list only", "baseline:push_lucky",
         "With `{their pick}` in line {n}, the program works on this list, but not on every list: on the list "
         "{a smaller list} it {what it does there}. {the step's hint}", "answer"),
        ("Second wrong answer while looking for the bug line", "baseline:hunt_push",
         "Line {n} does its job. {that line's hint} " + HUNT_PUSH, "answer"),
        ("The final hint becomes available (added to the line)", "baseline:final_note", FINAL_HINT_NOTE, "answer"),
        ("The final hint, opened by the student (this step only)", "baseline:final_open",
         "Step {n} is: `{the step's answer}` Why: {the step's hint}", "answer"),
        ("The student asks for help (the button or a typed question)", "baseline:hint",
         "{the step's hint} (an ordering: Look at `{the misplaced line}`. {its hint})", "answer"),
        ("A step done right", "baseline:step", "Line {n} is done.", None),
        ("A step done right after a wrong pick", "baseline:step_fixed", "`{their pick}` works on line {n}.", None),
        ("Find the bug: the line found", "baseline:step_found",
         "Line {n} is the bug. Now choose the version of line {n} that works.", None),
        ("A lesson's first screen", "baseline:lesson_welcome", "Unit {n} · {its title}: {its idea} " + LESSON_HOW,
         None),
        ("Fill-in, solved, first try", "baseline:done_fill", ON_YOUR_OWN["fill_blank"], "claim"),
        ("Find the bug, solved, first try", "baseline:done_bug", ON_YOUR_OWN["find_bug"], "claim"),
        ("Ordering, solved, first try", "baseline:done_order", ON_YOUR_OWN["ordering"], "claim"),
        ("Solved with help, no wrong answer", "baseline:done_helped", done_line("fill_blank", 0, True)[1], "claim"),
        ("Solved after wrong answers (n = 2)", "baseline:done_errors", done_line("fill_blank", 2, False)[1], "claim"),
    ]
    for kind, text in HOW.items():
        out.append((f"A new question: how a {TITLE[kind].lower()} board works", f"baseline:how_{kind}", text, None))
    for kind, text in BANNER.items():
        out.append((f"A {kind} question: the banner over the board", f"baseline:banner_{kind}", text, None))
    # the lines with a value in them, said for one example (insertAtHead, Fill in the Blank -> Find the Bug)
    for fresh_unlock in (True, False):
        _title, text, buttons = unlock_line("insertAtHead", 1, 2, fresh_unlock)
        out.append(("A new question type (example)", f"baseline:unlock_{'new' if fresh_unlock else 'open'}", text,
                    None))
        out += [("A button under Mira (example)", f"baseline:button_{b[0]}", b[1], None) for b in buttons]
    out.append(("After the student chooses the new type (example)", "baseline:chosen_advance",
                chosen_line("insertAtHead", "advance", 1, 2), None))
    out.append(("After the student chooses to keep practising (example)", "baseline:chosen_stay",
                chosen_line("insertAtHead", "stay", 1, 2), None))
    unit = curriculum.UNITS[0]
    out.append(("An operation done (example)", "baseline:operation_done",
                mastery_news({"operation": "insertAtHead", "mastered": True, "mastered_before": False})[1], "claim"))
    out.append(("A unit finished (example)", "baseline:unit_done",
                mastery_news({"operation": "removeAtHead", "mastered": True, "mastered_before": False,
                              "unit_done": {"number": 1, "title": unit.title},
                              "next_unit": {"number": 2, "title": curriculum.UNITS[1].title,
                                            "unlocked": True}})[1], "claim"))
    return out

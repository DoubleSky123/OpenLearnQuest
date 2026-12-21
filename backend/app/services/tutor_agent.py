"""
Socratic tutoring agent with ReAct (Reason + Act) loop.

Three modes (system_prompt_for):
- solving     exercise open: teach the idea, never hand over this exercise's answer
- final hint  still open, but the student has been stuck long enough that the game
              offers the answer for their current step (scaffold level 4); the
              tutor may state that step's answer too
- reviewing   exercise finished, answer on screen: explain it outright

Video (lookup_resource) is the model's call, but the timing nudge and the link
itself are enforced in code: the per-turn nudge only appears once the tutor has
replied twice, and a fetched video's link is appended if the reply leaves it out.
"""

import re

from .anthropic_client import get_client
from . import anthropic_client
from .tutor_telemetry import PROACTIVE_PREFIX

_client = get_client("interactive")

# Model is server config, never client input. TUTOR_VERSION / ARM are stamped on
# every tutor_turns row, so bump the version whenever tutor behaviour changes.
TUTOR_MODEL = anthropic_client.MODEL   # Claude Haiku 5.5 since 2026-10-27
TUTOR_VERSION = "2026-12-20.2"   # P0: no answer key while solving (open blank != error, bug line hidden while hunting); answer run stops at the next open blank; recursive faults named on their top-level step
ARM = "A0"

# Design note: keep these prompts SHORT and principled — "a simple Socratic
# guide, plus a video when guiding stalls". An earlier version grew a rule for
# every failure seen in testing and became brittle: mandating a "Right —/Not
# quite —" opener made the tutor grade students' QUESTIONS, and over-stressing
# "don't answer with a video" stopped it sending videos at all. State the role,
# the one thing to withhold, and the tool; let the model be a good teacher.
_TUTOR_ROLE = """You are a friendly Socratic tutor helping a student learn linked lists. Most of them are seeing this material for the first time.

Talk like a person, not a script. Guide with questions when guiding helps, explain plainly when explaining helps, and let the conversation go where the student takes it. If they get curious about something next to the topic, follow them there — a tangent they care about teaches more than a question they don't. Nothing here is a template; you are having a conversation.

Write for a beginner: short sentences, everyday words, one idea at a time. Assume they do not know terms like dangling pointer or dereference yet, and say what such a word means if you use it. Start from where they are in this exercise (the context says which step, line or pick), not from what a linked list is. When you ask a question, ask one and let them answer it before the next. If they are stuck or ask for more help, make the next step smaller and more concrete, such as one line run on the small list on their board, rather than saying more at once. Keep replies chat-sized, and skip bullet lists and headings. When they ask you to explain something, actually explain it, at whatever length that takes.

When the student makes a claim or a guess, give them your honest read on it BEFORE you explain anything. A student who has just been told "walk through it with me" still does not know whether they were right, and that is the single thing they most wanted to know. Say it in your own words, however you like — but say it up front, not buried at the end.

Be generous about it. Judge the idea, not the wording: if they have the insight, they are right, so say "right" and mean it. Never hedge a correct answer with "but", and never go looking for a technicality that lets you keep quizzing — that teaches a student who understood that they didn't.

If they asked you a question rather than guessing at an answer, just answer it. There is nothing to grade.

Know when you are done. Once the student has worked out what they needed, confirm it and let them go act on it. Do not ask a question they have already answered, and do not recap their own answer back at them — both read as "you are still wrong" to the person who just got it right. Not every reply needs to end in a question; a conversation ending because it succeeded is the goal, not a missed opportunity to teach.

You have a lookup_resource tool with curated beginner videos, usable once per conversation. Reach for it when they ask for a video, or when they are still lost after you have explained and asked a couple of times — seeing it animated often works where a third paragraph will not. Send it alongside an explanation, never as a substitute for one, and not while the student is making progress.

Always respond in English."""

_SOLVING_PROMPT = f"""{_TUTOR_ROLE}

The student is partway through an exercise they have not solved yet, and the goal is for them to get there themselves. So the one thing you hold back is THIS exercise's answer: don't state the correct step order, don't name the token that belongs in the blank, don't say which line is the bug or what to change it to. That holds in plain English as much as in code — walking them through "first do this, then that" hands over the answer just as much as writing the lines out. Describe what their version does; don't recite what the right version is.

Everything else is fair game. How linked lists work, why pointer order matters, what breaks and why, what happens on an empty list — explain any of it as fully as they need. Confirming something the student worked out for themselves is fine too, even when they have essentially reached the answer. The line is between teaching the idea and dictating the edit.

Use the current board state. Unfilled slots and partial orders are work in progress. Keep a variable pointing at a node, a path to it from head, and whether it has been freed separate. A program can finish and leave a cycle in its result."""

_REVIEWING_PROMPT = f"""{_TUTOR_ROLE}

The student has already finished this exercise. The answer and the explanation are on screen right next to this chat, so there is nothing left to hold back. They usually arrive here from the "Consider" follow-up question on the analysis card.

Answer whatever they ask, directly and in full. Walk through the steps, name the pointers, use the reference solution, trace a small concrete list if that makes it clearer. If they raise an edge case, say what actually happens and what the code would need in order to handle it. You do not need to end with a question — a clear answer is a good reply on its own."""

_FINAL_HINT_PROMPT = f"""{_TUTOR_ROLE}

The student has been stuck on this exercise through several tries, so the game now offers them a final hint: the answer for the step they are on, in a card next to this chat. That step's answer is no longer something to hold back. If they ask for it or are still lost, say it plainly, explain in a sentence or two why it is right, and let them put it in. The steps after that one are still theirs to work out."""

# Kept as the module-level default so existing importers keep working.
TUTOR_SYSTEM_PROMPT = _SOLVING_PROMPT

# phase sent by the client: "solving" = exercise still open, "reviewing" = the
# analysis card is up, so the answer is already on the student's screen and there
# is nothing left to protect. Anything unknown falls back to the strict prompt.
_PHASE_PROMPTS = {"solving": _SOLVING_PROMPT, "reviewing": _REVIEWING_PROMPT}

# Final hint = scaffold level 4 (useScaffold.js): only after this many mistakes
# on the question — the animation (1st) and the tutor (2nd) came first.
FINAL_HINT_MIN_ERRORS = 3


def final_hint_allowed(phase: str | None, final_hint: bool, error_count: int) -> bool:
    """The client says the final hint is on; honour it only while the exercise is
    open and only once the student really has made that many mistakes."""
    return bool(final_hint) and phase != "reviewing" and (error_count or 0) >= FINAL_HINT_MIN_ERRORS


def system_prompt_for(phase: str | None, final_hint: bool = False) -> str:
    if phase != "reviewing" and final_hint:
        return _FINAL_HINT_PROMPT
    return _PHASE_PROMPTS.get(phase or "solving", _SOLVING_PROMPT)


# ── Concept resource library ──────────────────────────────────────────────────
# Organized by concept (not by operation) so the tool can match the student's
# specific difficulty rather than just the operation they're practicing.

# Beginner-level fundamentals only — professor feedback: LeetCode problem
# walkthroughs are too hard for students still learning the basic operations.
CONCEPT_RESOURCE_LIBRARY: dict[str, list[dict]] = {
    "pointer_assignment": [
        {
            "title": "Insert a Node in a Linked List — Animations (Study Algorithms)",
            "url": "https://www.youtube.com/watch?v=5ao9KfGga3c",
            "focus": "Watch the order the pointers are re-wired when inserting — which pointer must be saved before it gets overwritten?",
        },
        {
            "title": "Linked Lists Explained Visually",
            "url": "https://www.youtube.com/watch?v=PsTvZ_htHT8",
            "focus": "How each node points to the next — and what gets lost when you overwrite a pointer too early",
        },
    ],
    "traversal": [
        {
            "title": "Learn Linked Lists in 13 minutes",
            "url": "https://www.youtube.com/watch?v=N6dOwBde7-M",
            "focus": "The traversal part — how the loop walks node by node and exactly when it stops",
        },
        {
            "title": "Insert a Node in a Linked List — Animations (Study Algorithms)",
            "url": "https://www.youtube.com/watch?v=5ao9KfGga3c",
            "focus": "Finding the right position before inserting — why you stop one node BEFORE the target",
        },
    ],
    "memory_management": [
        {
            "title": "Learn Linked Lists in 13 minutes",
            "url": "https://www.youtube.com/watch?v=N6dOwBde7-M",
            "focus": "The deletion part — reconnect the neighbours before dropping a node so nothing dangles",
        },
        {
            "title": "Linked Lists Explained Visually",
            "url": "https://www.youtube.com/watch?v=PsTvZ_htHT8",
            "focus": "What a node in memory really is — and what 'losing' a node means",
        },
    ],
    "node_creation": [
        {
            "title": "Learn Linked Lists in 13 minutes",
            "url": "https://www.youtube.com/watch?v=N6dOwBde7-M",
            "focus": "Creating a node — which fields it needs (value + next) before you link it in",
        },
        {
            "title": "Insert a Node in a Linked List — Animations (Study Algorithms)",
            "url": "https://www.youtube.com/watch?v=5ao9KfGga3c",
            "focus": "Create the node FIRST, then wire it in — watch the animation of both steps",
        },
    ],
    "list_structure": [
        {
            "title": "Linked Lists Explained Visually",
            "url": "https://www.youtube.com/watch?v=PsTvZ_htHT8",
            "focus": "The overall shape of a singly linked list — head, the chain of next pointers, and null at the end",
        },
        {
            "title": "Learn Linked Lists in 13 minutes",
            "url": "https://www.youtube.com/watch?v=N6dOwBde7-M",
            "focus": "Bigger operations (reverse, merge) reuse the same pointer moves you've already practised",
        },
    ],
}

# ── Tool schema ───────────────────────────────────────────────────────────────

_TOOLS = [
    {
        "name": "lookup_resource",
        "description": (
            "Look up curated learning resources for the student based on their specific "
            "concept difficulty. Call this when the student is stuck and needs a concrete "
            "reference beyond Socratic questions. Returns 1-2 relevant video resources with "
            "URLs and specific focus tips."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "concept": {
                    "type": "string",
                    "enum": [
                        "pointer_assignment",
                        "traversal",
                        "memory_management",
                        "node_creation",
                        "list_structure",
                    ],
                    "description": "The concept the student is struggling with",
                },
                "reason": {
                    "type": "string",
                    "description": "One sentence: why this resource is needed right now",
                },
            },
            "required": ["concept", "reason"],
        },
    }
]


def _execute_tool(name: str, input_data: dict) -> str:
    """Execute a tool call and return the result as a string."""
    if name == "lookup_resource":
        concept = input_data.get("concept", "pointer_assignment")
        resources = CONCEPT_RESOURCE_LIBRARY.get(
            concept, CONCEPT_RESOURCE_LIBRARY["pointer_assignment"]
        )
        lines = [f"Resources for concept '{concept}' (share the URL in your reply):"]
        for r in resources[:2]:
            lines.append(f"- {r['title']}: {r['url']}")
            lines.append(f"  Focus tip: {r['focus']}")
        return "\n".join(lines)
    return f"Unknown tool: {name}"


_VIDEO_URL = re.compile(r"https?://(?:www\.)?youtube\.com/watch\?v=[\w-]+")
_RESOURCE_LINE = re.compile(r"^- (.+?): (https?://\S+)$", re.M)


def missing_video_link(reply: str, tool_outputs: list[str]) -> str:
    """The chat only shows a video that the reply TEXT links to (TutorChat turns
    the URL into a button), and the model sometimes fetches one and then writes
    "the first one is perfect for this" without the link. Returns the line to
    append so a fetched video always reaches the student; '' when none is missing."""
    if not tool_outputs or _VIDEO_URL.search(reply):
        return ""
    for out in tool_outputs:
        for title, url in _RESOURCE_LINE.findall(out):
            if _VIDEO_URL.match(url):
                return f"\n\n🎬 {title}: {url}"
    return ""


# ── Error analysis (text version for context block) ───────────────────────────

def analyze_error(your_answer: list[str], correct_answer: list[str]) -> str:
    """
    Compare student's assembly against the correct order step by step.
    Returns a plain-English diagnosis for the model to reason from.
    """
    if not your_answer:
        return "The student has not entered an answer yet."

    lines = []
    for i, expected in enumerate(correct_answer):
        if i >= len(your_answer):
            lines.append(f"  Step {i+1}: missing — expected '{expected}'")
        elif your_answer[i] != expected:
            lines.append(f"  Step {i+1}: got '{your_answer[i]}' — should be '{expected}'")
        else:
            lines.append(f"  Step {i+1}: '{expected}' [ok]")

    for i in range(len(correct_answer), len(your_answer)):
        lines.append(f"  Step {i+1}: extra block '{your_answer[i]}' (shouldn't be here)")

    first_wrong = next(
        (i for i, e in enumerate(correct_answer)
         if i >= len(your_answer) or your_answer[i] != e),
        None,
    )
    if first_wrong is None:
        summary = "Assembly matches correct order — no errors detected."
    else:
        expected_at = correct_answer[first_wrong]
        got_at = your_answer[first_wrong] if first_wrong < len(your_answer) else "(missing)"
        summary = (
            f"First error at step {first_wrong + 1}: "
            f"student put '{got_at}', correct is '{expected_at}'."
        )

    return summary + "\nStep breakdown:\n" + "\n".join(lines)


def analyze_bug(shown: list[str], correct: list[str]) -> str:
    """find_bug: the student did not write this code, so "student put X" is the
    wrong frame. Names the wrong line and its fix, for judging their guesses."""
    diffs = [i for i, (a, b) in enumerate(zip(shown, correct)) if a != b]
    if not diffs or len(shown) != len(correct):
        return "The buggy line is not known here (no reference was provided)."
    i = diffs[0]
    return f"The bug is in step {i + 1}: the code shows '{shown[i]}', the correct line is '{correct[i]}'."


def active_blank(lines: list[str]) -> int | None:
    return next((i for i, s in enumerate(lines) if "___" in s), None)


def exercise_kind(question_type: str | None, board_phase: str | None, lines: list[str]) -> str:
    """Older clients can omit the question type. Never grade a blank as a block."""
    if question_type == "find_bug" or board_phase in ("hunting", "fix"):
        return "find_bug"
    if question_type == "fill_blank" or board_phase == "blank" or active_blank(lines) is not None:
        return "fill_blank"
    return "ordering"


def _analysis(qt: str, shown: list[str], reference: list[str], board_phase: str | None,
              phase: str | None, final_hint: bool, diagnosis: dict | None) -> str:
    """Same disclosure policy on first turn and refresh. Send no answer key
    during solving. A final hint may expose only the current step."""
    reviewing = phase == "reviewing"
    if reviewing:
        return f"{_SOLUTION_LABEL[qt]}: {' → '.join(reference) if reference else '(not provided)'}"

    if qt == "fill_blank":
        i = active_blank(shown)
        if i is None:
            return "No open blank is visible. Do not infer a wrong choice."
        info = f"Step {i + 1} is the active blank. ___ is a placeholder."
        if diagnosis and diagnosis.get("error_type") == "wrong_blank" and diagnosis.get("first_wrong_pos") == i:
            info += f" {diagnosis['detail']}"
        else:
            info += " No rejected choice is recorded here unless explicitly stated in the board note."
        if final_hint and i < len(reference):
            info += f" This step's answer: {reference[i]}"
        return info

    if qt == "find_bug":
        if _hunting(qt, board_phase, phase, final_hint):
            return _HUNTING_NOTE
        i = next((i for i, (s, r) in enumerate(zip(shown, reference)) if s != r), None)
        if i is None:
            return "The bug location is unavailable."
        if board_phase != "fix":
            return f"The final hint identifies step {i + 1}. Leave its fix to the student."
        if final_hint:
            return analyze_bug(shown, reference)
        return f"The student identified step {i + 1}. The code on the board is the question, not their fix."

    if not reference:
        return "There is no reference order, so do not infer an error."
    i = next((i for i, r in enumerate(reference) if i >= len(shown) or shown[i] != r), None)
    if final_hint and i is not None:
        return f"This step's answer: step {i + 1}, {reference[i]}"
    if len(shown) != len(reference):
        return f"Work in progress: {len(shown)} of {len(reference)} steps placed. No submitted order to diagnose."
    if i is None:
        return "This order is accepted."
    return f"First difference from a valid order at step {i + 1}: '{shown[i]}'. Check its prerequisites."


# find_bug while hunting: unlike a blank or a misplaced step, the wrong line is
# not something to aim the student at; it IS the answer (2026-12-06 review: the
# tutor's first reply walked them straight to the loop line).
_HUNTING_NOTE = (
    "[FINDING THE LINE] Finding the wrong line IS this exercise. If the board ruled out their "
    "guess, acknowledge that. Don't name the bug or its fix, don't point them toward any line, and "
    "don't say what each line is supposed to do (that shows which one doesn't). Help them run the "
    "code by hand on the list on their board, one line at a time from the top, until they see "
    "where it goes wrong."
)


def _hunting(question_type: str | None, board_phase: str | None, phase: str | None, final_hint: bool) -> bool:
    return (question_type == "find_bug" and board_phase != "fix"
            and phase != "reviewing" and not final_hint)


# Opening the chat, and the second-mistake push, are turns the GAME starts
# ([PROACTIVE_INIT] + what happened, from frontend services/tutorOpener.js). The
# student typed nothing. 2026-12-20, professor: a fixed opener that met "I'm
# stuck" with "what are you thinking?" / "what did you expect?" left the student
# more frustrated; a teacher explains first, then asks. A model-written opening
# can explain THIS student's pick on THIS board.
_OPENING_NOTE = (
    "[OPENING TURN] The student has typed nothing yet: the game started this turn because they "
    "opened the chat or are stuck (the last line says which). Either way they want help, so help "
    "first; do not open by asking what they think, what they expected, or what they need. Start "
    "from where they are (above). If their last answer was wrong, start there: explain what the "
    "value, line or order they chose actually does when it runs on the list on their board, so "
    "they can see why it is not right. If they have not answered yet, explain what this part of "
    "the code has to achieve on that list and what makes that tricky, not the steps or lines "
    "that achieve it (that is the answer). Give one short, verifiable observation, then ONE "
    "question about the next change to a pointer or link. Leave later consequences for later."
)
_OPENING_LIMIT = ("Explain the idea and what their answer does, never which value, line or order "
                  "is the right one.")
_OPENING_LIMIT_FINAL_HINT = ("The answer for the step they are on may be stated, as the final hint "
                             "allows; the steps after it stay theirs.")


def is_opening(user_message: str) -> bool:
    return user_message.startswith(PROACTIVE_PREFIX)


def _opening_turn(user_message: str, final_hint: bool) -> str:
    said = user_message[len(PROACTIVE_PREFIX):].strip()
    limit = _OPENING_LIMIT_FINAL_HINT if final_hint else _OPENING_LIMIT
    return f"{_OPENING_NOTE} {limit}\n\nThe game says (the student typed nothing): {said}"


# ── Context block builder ─────────────────────────────────────────────────────

def _unique_answers(mistakes: list) -> list[str]:
    seen: list[str] = []
    for m in mistakes:
        key = " → ".join(m.your_answer)
        if key not in seen:
            seen.append(key)
    return seen


def format_student_history(past_mistakes: list, mastery: object | None, operation: str,
                           current_mistakes: list = ()) -> str:
    """
    Format past mistakes and mastery data into a plain-English block for context injection.
    `past_mistakes` are Mistake rows of EARLIER questions (newest first, max 5);
    `current_mistakes` are this question's own wrong picks, listed apart: mixed in
    with the mistake book, one wrong pick read as "you've picked that before".
    """
    parts = []

    if mastery and mastery.attempts > 0:
        pass_rate = round(mastery.passes / mastery.attempts * 100)
        parts.append(
            f"Past performance on {operation}: "
            f"{mastery.attempts} attempts total, {mastery.passes} passes ({pass_rate}% pass rate), "
            f"current streak: {mastery.consecutive_passes}"
        )
    elif mastery:
        parts.append(f"Past performance on {operation}: first attempt ever")

    current = [m for m in current_mistakes if m.your_answer]
    if current:
        parts.append("Wrong answers on THIS question so far (this attempt, not a habit from before):")
        parts.extend(f"  - {key}" for key in _unique_answers(current))

    # Only show mistakes that have actual answer content
    meaningful = [m for m in past_mistakes if m.your_answer]
    if meaningful:
        parts.append("Wrong answers on EARLIER questions of this operation (mistake book, most recent first):")
        parts.extend(f"  - {key}" for key in _unique_answers(meaningful))
        if len(past_mistakes) > len(meaningful):
            parts.append(f"  (+ {len(past_mistakes) - len(meaningful)} attempts with no answer recorded)")

    return "\n".join(parts)


# Per question-type wording so the tutor speaks in terms of the actual exercise
# (a blank / a buggy line / a step order) instead of always "assembly".
_ACTIVITY = {
    "fill_blank": "a fill-in-the-blank exercise: the student chooses the correct token for each blank in the pseudocode",
    "find_bug":   "a find-the-bug exercise: the student must spot the one wrong line and choose its fix",
    "ordering":   "a step-ordering exercise: the student assembles pseudocode lines into the correct order",
}
_VOCAB = {
    "fill_blank": "Refer to 'the blank' or 'the value that belongs here' — do NOT say 'assembly' or 'the order you placed'.",
    "find_bug":   "Refer to 'the line' or 'this step' — do NOT say 'assembly' or 'the order you placed'.",
    "ordering":   "Refer to 'the step' and 'the order you placed them in'.",
}
_ATTEMPT_LABEL  = {"fill_blank": "Visible code (___ marks open blanks)", "find_bug": "Code on the board (one line is wrong)", "ordering": "Student assembled"}
_SOLUTION_LABEL = {"fill_blank": "Reference tokens",          "find_bug": "Reference solution",         "ordering": "Correct order"}


# Restated on EVERY turn, not just the first: the first-turn context is
# forgotten by turn 3, which is when a student who kept saying "I don't know"
# used to get the answer anyway. Naming the final hint gives the tutor something
# true to say instead of caving: keep trying, the game will show you this step.
_SOLVING_NOTE = (
    "[PHASE] The exercise is still OPEN. Explain ideas freely, but do not hand over this "
    "exercise's answer — not in code and not in plain English. If they stay stuck, the "
    "game gives them a final hint with the answer for their step after a few more tries ON "
    "THE BOARD; saying \"I don't know\" here does not count, so invite them to try something there."
)
_FINAL_HINT_NOTE = (
    "[FINAL HINT] The student has been stuck long enough that the game now shows them "
    "the answer for the step they are on. You may state that step's answer plainly and "
    "say why it is right; the steps after it are still theirs."
)


def build_context_block(
    question_title: str,
    operation: str,
    your_answer: list[str],
    correct_answer: list[str],
    error_count: int,
    error_diagnosis: dict | None = None,
    student_history: str = "",
    question_type: str | None = None,
    board_note: str | None = None,
    phase: str | None = None,
    final_hint: bool = False,
    misconception_note: str = "",
    opener: str | None = None,
    board_phase: str | None = None,
    answer_run: str = "",
) -> str:
    """Injects question context + error analysis + cross-session history into the first user message.
    `opener` is the chat's opening message (written by the game, never stored):
    without it the tutor did not know what question the student was answering.
    `answer_run` ([WHAT THEIR ANSWER DOES], answer_run.describe): their wrong
    answer run as code on their board, so what the tutor says about it is true."""
    qt = exercise_kind(question_type, board_phase, your_answer)
    error_analysis = _analysis(qt, your_answer, correct_answer, board_phase, phase, final_hint, error_diagnosis)
    board_block = f"\nWhere the student is RIGHT NOW: {board_note}" if board_note else ""
    if answer_run and (qt != "find_bug" or board_phase == "fix"):
        board_block += f"\n{answer_run}"
    opener_block = (
        f"\n[OPENING MESSAGE] The chat opened with this message, shown to the student as yours "
        f"(the game wrote it): \"{opener}\" The student's message below replies to it."
    ) if opener else ""
    reviewing = phase == "reviewing"

    history_block = ""
    if student_history:
        history_block = f"""

[STUDENT HISTORY — cross-session, from mistake book]
{student_history}
[Use this to recognise recurring patterns. If the student repeats a past mistake, acknowledge it warmly.]"""

    evidence_block = f"\n{misconception_note}" if misconception_note else ""

    final_hint = final_hint and not reviewing
    if reviewing:
        phase_block = (
            "\n[PHASE] The student has ALREADY FINISHED this exercise — the answer and "
            "explanation are on screen next to this chat. The reference solution below is "
            "no longer a secret: use it freely to explain. They are most likely following "
            "up on the 'Consider' question from the analysis card, so answer that question."
        )
    elif final_hint:
        phase_block = f"\n{_FINAL_HINT_NOTE}"
    else:
        phase_block = f"\n{_SOLVING_NOTE}"

    return f"""[TUTOR CONTEXT — background for you, never quote verbatim to the student]
Operation: {question_title} ({operation}){phase_block}
Exercise: This is {_ACTIVITY[qt]}.
{_ATTEMPT_LABEL[qt]}: {' → '.join(your_answer) if your_answer else '(nothing yet)'}
Mistakes so far on this question: {error_count}{board_block}{opener_block}
{history_block}
Current task:
{error_analysis}{evidence_block}
[VOCABULARY] {_VOCAB[qt]}
[JUDGING] A separate node can still have a pointer such as newNode or temp. Check the pointer labels before saying a node is lost. Only an executed free releases it.
[END CONTEXT]"""


# ── Message builder (shared by chat() and streaming route) ────────────────────

def build_api_messages(
    question_title: str,
    operation: str,
    your_answer: list[str],
    correct_answer: list[str],
    error_count: int,
    messages: list[dict],
    user_message: str,
    error_diagnosis: dict | None = None,
    student_history: str = "",
    question_type: str | None = None,
    board_note: str | None = None,
    phase: str | None = None,
    final_hint: bool = False,
    misconception_note: str = "",
    opener: str | None = None,
    board_phase: str | None = None,
    answer_run: str = "",
) -> list[dict]:
    """Build the messages list for the Claude API call. `misconception_note`
    ([MISCONCEPTION EVIDENCE], tutor channel only) and `answer_run` ([WHAT THEIR
    ANSWER DOES], every student) go in the first-turn context AND every refresh:
    the first-turn block is forgotten by turn 3, and a pick made mid-chat only
    reaches the tutor through the refresh."""
    api_messages: list[dict] = []
    opening = is_opening(user_message)
    said = (_opening_turn(user_message, final_hint and phase != "reviewing") if opening
            else f"Student says: {user_message}")

    if not messages:
        context_block = build_context_block(
            question_title, operation, your_answer, correct_answer,
            error_count, error_diagnosis, student_history, question_type, board_note,
            phase, final_hint, misconception_note, opener, board_phase, answer_run,
        )
        api_messages.append({
            "role": "user",
            "content": f"{context_block}\n\n{said}",
        })
    else:
        for msg in messages:
            api_messages.append({"role": msg["role"], "content": msg["content"]})
        qt = exercise_kind(question_type, board_phase, your_answer)
        fresh_analysis = _analysis(qt, your_answer, correct_answer, board_phase, phase, final_hint, error_diagnosis)
        # keep the escalation policy visible on EVERY turn — the first-turn note
        # alone gets forgotten by turn 3
        questions_asked = sum(1 for m in messages if m.get("role") == "assistant")
        video_shared = any("youtube.com" in m.get("content", "") for m in messages if m.get("role") == "assistant")
        if video_shared or phase == "reviewing" or questions_asked < 2 or opening:
            # reviewing: the student is discussing a finished exercise, so counting
            # "questions asked" and pushing a video is beside the point.
            # < 2 replies: enforced HERE rather than in the prompt. With the nudge on
            # from the first follow-up, a student who only said "I don't get it" to
            # the opener got a bare video before any explanation.
            # opening: a new situation on the board (reopened after a new pick)
            # gets an explanation of it first, not a video.
            tool_note = ""
        else:
            # Tool use is the one place that needs an imperative: models reliably
            # UNDER-call tools when merely told a video "is available", and a soft
            # nudge here measured 0/4 on a stuck student. Style guidance stays in
            # the system prompt; this line only operationalises the tool.
            tool_note = (
                f"\nYou have replied {questions_asked} time(s) already. If the student is STILL "
                "lost, stop re-explaining and CALL lookup_resource on this turn — a short lead-in "
                "plus the video, not a third paragraph. If they are making progress, skip the video."
            )
        board_line = f"\nWhere the student is RIGHT NOW: {board_note}" if board_note else ""
        if answer_run and (qt != "find_bug" or board_phase == "fix"):
            board_line += f"\n{answer_run}"
        # before the video nudge and the phase note: those two stay last (measured, below)
        evidence_line = f"\n{misconception_note}" if misconception_note else ""
        phase_line = "" if phase == "reviewing" else f"\n{_FINAL_HINT_NOTE if final_hint else _SOLVING_NOTE}"
        # Order matters, measured: with the phase note BEFORE the video nudge the stuck
        # student got the video 3/6 times, with it after 6/6 (tutor_sim third_turn_video).
        context_refresh = (
            f"[Context refresh — errors: {error_count}, "
            f"{_ATTEMPT_LABEL[qt]}: {' → '.join(your_answer) if your_answer else 'nothing'}{board_line}\n"
            f"Current task:\n{fresh_analysis}{evidence_line}{tool_note}{phase_line}]\n"
        )
        api_messages.append({"role": "user", "content": context_refresh + (said if opening else user_message)})

    return api_messages


# ── ReAct chat loop ───────────────────────────────────────────────────────────

def request_kwargs(system: str, messages: list, model: str | None = None) -> dict:
    """Everything one tutor model call sends. chat() and the stream route
    (routes/tutor._stream_react) both use it, so they can't drift apart."""
    return dict(
        model=model or TUTOR_MODEL,
        output_config={"effort": anthropic_client.EFFORT["interactive"]},
        # reviewing mode explains at length; solving stays short by prompt.
        # No temperature: Haiku 5.5 rejects it — consistency comes from the prompt.
        max_tokens=600 + anthropic_client.THINKING_HEADROOM,
        system=system,
        messages=messages,
        tools=_TOOLS,
    )


def chat(
    question_title: str,
    operation: str,
    your_answer: list[str],
    correct_answer: list[str],
    error_count: int,
    messages: list[dict],
    user_message: str,
    model: str | None = None,
    error_diagnosis: dict | None = None,
    student_history: str = "",
    question_type: str | None = None,
    board_note: str | None = None,
    phase: str | None = None,
    final_hint: bool = False,
    misconception_note: str = "",
    opener: str | None = None,
    board_phase: str | None = None,
    answer_run: str = "",
) -> str:
    """
    Send one turn to the tutor agent and return its reply.

    Implements a ReAct loop: Claude reasons, optionally calls lookup_resource,
    observes the result, then produces a final Socratic response.
    """
    api_messages = build_api_messages(
        question_title, operation, your_answer, correct_answer,
        error_count, messages, user_message, error_diagnosis, student_history,
        question_type, board_note, phase, final_hint, misconception_note, opener, board_phase,
        answer_run,
    )

    _model = model or TUTOR_MODEL
    tool_outputs: list[str] = []

    for _ in range(3):  # max 3 iterations (reason → tool → respond)
        response = _client.messages.create(
            **request_kwargs(system_prompt_for(phase, final_hint), api_messages, _model))

        if response.stop_reason in ("end_turn", "refusal"):
            text = anthropic_client.text_of(response)   # raises RefusedError on a refusal
            return text + missing_video_link(text, tool_outputs)

        if response.stop_reason == "tool_use":
            # Append assistant response (with tool_use blocks) to history
            api_messages.append({"role": "assistant", "content": response.content})

            # Execute each tool call and collect results
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = _execute_tool(block.name, block.input)
                    tool_outputs.append(result)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })

            api_messages.append({"role": "user", "content": tool_results})
            continue

        break  # unexpected stop_reason

    return "What do you think happens to the pointer when that step runs?"

"""Tutor context assembly — the pipe that carries the student's mistake to the
LLM. Board state (fill_blank/find_bug) rides in via board_note; ordering rides
in via your_answer + positional error analysis."""
from app.services.tutor_agent import build_api_messages

ARGS = dict(
    question_title="Insert at Head", operation="insertAtHead",
    your_answer=["newNode = createNode(value);", "___.next = NULL;", "head = newNode;"],
    correct_answer=["newNode = createNode(value);", "newNode.next = NULL;", "head = newNode;"],
    error_count=1, user_message="help",
)


def test_board_note_in_first_turn_context():
    msgs = build_api_messages(**ARGS, messages=[],
                              board_note="Student is on the blank in step 2; last tried 'head' there — wrong.")
    assert "Where the student is RIGHT NOW" in msgs[0]["content"]
    assert "last tried 'head'" in msgs[0]["content"]


def test_board_note_in_context_refresh():
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Which step?"}]
    msgs = build_api_messages(**ARGS, messages=history,
                              board_note="Student is on the blank in step 2.")
    assert "Where the student is RIGHT NOW" in msgs[-1]["content"]


def test_no_board_note_no_leftover_marker():
    msgs = build_api_messages(**ARGS, messages=[], board_note=None)
    assert "RIGHT NOW" not in msgs[0]["content"]


def test_an_open_blank_is_the_current_task_not_an_error():
    """The doc's P0 finding: comparing "___.next = NULL;" with the reference
    called an untouched blank "the first error" (and the ordering analyzer
    called it a wrong order). An open blank is work in progress, and while
    solving the tutor gets no answer key: first turn and refresh alike."""
    first = build_api_messages(**ARGS, messages=[])[0]["content"]
    later = build_api_messages(**ARGS, messages=[{"role": "user", "content": "hi"},
                                                 {"role": "assistant", "content": "Hello!"}])[-1]["content"]
    for ctx in (first, later):
        assert "Step 2 is the active blank" in ctx
        assert "First error" not in ctx and "wrong_order" not in ctx
        assert "newNode.next = NULL;" not in ctx       # the reference line is not sent while solving


# ── video: nudge timing + the link itself are enforced in code ───────────────
from types import SimpleNamespace

import app.services.tutor_agent as ta

NUDGE = "CALL lookup_resource"


def _history(replies):
    out = []
    for i in range(replies):
        out += [{"role": "user", "content": f"student {i}"}, {"role": "assistant", "content": f"tutor {i}"}]
    return out


def test_video_nudge_waits_until_the_tutor_has_replied_twice():
    # 1 reply = only the proactive opener so far: no nudge yet (it used to fire here)
    assert NUDGE not in build_api_messages(**ARGS, messages=_history(1))[-1]["content"]
    assert NUDGE in build_api_messages(**ARGS, messages=_history(2))[-1]["content"]


def test_no_video_nudge_once_a_video_was_shared_or_when_reviewing():
    shared = _history(2) + [{"role": "user", "content": "?"},
                            {"role": "assistant", "content": "https://www.youtube.com/watch?v=abc"}]
    assert NUDGE not in build_api_messages(**ARGS, messages=shared)[-1]["content"]
    assert NUDGE not in build_api_messages(**ARGS, messages=_history(3), phase="reviewing")[-1]["content"]


TOOL_OUT = ("Resources for concept 'pointer_assignment' (share the URL in your reply):\n"
            "- Linked List Insertion: https://www.youtube.com/watch?v=5ao9KfGga3c\n  Focus tip: x")


def test_missing_video_link_is_appended():
    link = ta.missing_video_link("The first one is perfect for this.", [TOOL_OUT])
    assert "https://www.youtube.com/watch?v=5ao9KfGga3c" in link and "Linked List Insertion" in link
    assert ta.missing_video_link("Watch https://www.youtube.com/watch?v=5ao9KfGga3c", [TOOL_OUT]) == ""
    assert ta.missing_video_link("No video here.", []) == ""


def test_chat_appends_the_link_when_the_model_leaves_it_out(monkeypatch):
    replies = iter([
        SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(
            type="tool_use", id="t1", name="lookup_resource", input={"concept": "pointer_assignment", "reason": "stuck"})]),
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="The first one is perfect for this.")]),
    ])
    monkeypatch.setattr(ta, "_client", SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: next(replies))))
    reply = ta.chat(**ARGS, messages=[])
    assert reply.startswith("The first one is perfect for this.")
    assert "https://www.youtube.com/watch?v=" in reply


# ── answer reveal: withheld while solving, the final hint lifts it for one step ─
def test_solving_turns_restate_the_withholding_principle():
    first = build_api_messages(**ARGS, messages=[])[0]["content"]
    later = build_api_messages(**ARGS, messages=_history(3))[-1]["content"]
    for msg in (first, later):
        assert "[PHASE] The exercise is still OPEN" in msg and "final hint" in msg
        assert "[FINAL HINT]" not in msg


def test_final_hint_lets_the_tutor_state_the_current_step():
    args = {**ARGS, "error_count": 3}
    first = build_api_messages(**args, messages=[], final_hint=True)[0]["content"]
    later = build_api_messages(**args, messages=_history(3), final_hint=True)[-1]["content"]
    for msg in (first, later):
        assert "[FINAL HINT]" in msg and "[PHASE] The exercise is still OPEN" not in msg
    assert "DO NOT reveal" not in first
    assert ta.system_prompt_for("solving", True) is ta._FINAL_HINT_PROMPT


def test_final_hint_needs_real_mistakes_and_an_open_exercise():
    assert ta.final_hint_allowed("solving", True, ta.FINAL_HINT_MIN_ERRORS)
    assert ta.final_hint_allowed(None, True, 5)
    assert not ta.final_hint_allowed("solving", True, ta.FINAL_HINT_MIN_ERRORS - 1)   # client can't skip ahead
    assert not ta.final_hint_allowed("solving", False, 9)
    assert not ta.final_hint_allowed("reviewing", True, 9)
    assert ta.system_prompt_for("reviewing", True) is ta._REVIEWING_PROMPT
    assert ta.system_prompt_for("solving", False) is ta._SOLVING_PROMPT


def test_saying_i_dont_know_in_chat_never_unlocks_the_answer():
    # a student who only types "I don't know" makes no board mistakes; even if a
    # client asked for the final hint, the server refuses it below the threshold
    stuck_chat = []
    for _ in range(6):
        stuck_chat += [{"role": "user", "content": "I don't know"}, {"role": "assistant", "content": "What happens to head?"}]
    allowed = ta.final_hint_allowed("solving", True, 2)
    msg = build_api_messages(**{**ARGS, "error_count": 2}, messages=stuck_chat, final_hint=allowed)[-1]["content"]
    assert not allowed
    assert "[FINAL HINT]" not in msg and "ON THE BOARD" in msg   # the tutor is told only board tries count


# ── 2026-12-06 tutor review: opener, find_bug reference, one wrong pick ≠ a habit ──
BUG = dict(
    question_title="Insert at Tail", operation="insertAtTail", question_type="find_bug",
    your_answer=["curr = head;", "while (curr != NULL) curr = curr.next;",
                 "newNode = createNode(40);", "curr.next = newNode;"],
    correct_answer=["curr = head;", "while (curr.next != NULL) curr = curr.next;",
                    "newNode = createNode(40);", "curr.next = newNode;"],
    error_count=0, user_message="I need more guidance",
)


def test_the_opening_message_reaches_the_first_turn():
    opener = 'Hi! Take the list under "Current state": what does step 1 do to it?'
    first = build_api_messages(**ARGS, messages=[], opener=opener)[0]["content"]
    assert "[OPENING MESSAGE]" in first and opener in first
    later = build_api_messages(**ARGS, messages=_history(1), opener=opener)[-1]["content"]
    assert opener not in later        # from turn 2 the tutor's own replies carry the thread


def test_find_bug_never_tells_the_tutor_the_line_while_hunting():
    """Finding the line IS the exercise: while hunting the tutor gets neither
    the bug's step nor the fixed line (it can't hint at what it doesn't have);
    once found it knows which step, and only the final hint adds the fix."""
    hunting = build_api_messages(**BUG, messages=[], board_phase="hunting")[0]["content"]
    assert "[FINDING THE LINE]" in hunting
    assert "The bug is in step 2" not in hunting and "while (curr.next != NULL)" not in hunting
    assert "extra block" not in hunting and "no errors detected" not in hunting
    found = build_api_messages(**BUG, messages=[], board_phase="fix")[0]["content"]
    assert "The student identified step 2" in found and "while (curr.next != NULL)" not in found
    final = build_api_messages(**BUG, messages=[], board_phase="fix", final_hint=True)[0]["content"]
    assert "The bug is in step 2" in final and "while (curr.next != NULL)" in final


def test_finding_the_line_is_the_exercise_while_hunting():
    assert "[FINDING THE LINE]" in build_api_messages(**BUG, messages=[], board_phase="hunting")[0]["content"]
    assert "[FINDING THE LINE]" in build_api_messages(**BUG, messages=_history(1), board_phase="hunting")[-1]["content"]
    # once the line is found, or the final hint / analysis card shows it, there is nothing to protect
    assert "[FINDING THE LINE]" not in build_api_messages(**BUG, messages=[], board_phase="fix")[0]["content"]
    assert "[FINDING THE LINE]" not in build_api_messages(**BUG, messages=[], board_phase="hunting",
                                                          final_hint=True)[0]["content"]
    assert "[FINDING THE LINE]" not in build_api_messages(**BUG, messages=[], board_phase="hunting",
                                                          phase="reviewing")[0]["content"]
    assert "[FINDING THE LINE]" not in build_api_messages(**ARGS, messages=[])[0]["content"]


def test_this_questions_picks_are_listed_apart_from_the_mistake_book():
    now = SimpleNamespace(your_answer=["line 1: NULL"])
    before = SimpleNamespace(your_answer=["line 2: curr"])
    text = ta.format_student_history([before], None, "insertAtTail", current_mistakes=[now])
    this_q, earlier = text.split("EARLIER")
    assert "THIS question" in this_q and "line 1: NULL" in this_q and "line 2: curr" not in this_q
    assert "line 2: curr" in earlier
    assert "EARLIER" not in ta.format_student_history([], None, "insertAtTail", current_mistakes=[now])


# ── the opening turn: the model writes the first message (2026-12-20) ────────
OPEN = "[PROACTIVE_INIT] The student opened the tutor right after a wrong answer in this blank."


def test_opening_the_chat_asks_for_help_first_not_a_question_back():
    """Opening the chat is a game turn: the model is told to explain first (what
    their pick does, or what the step must do) and then ask one question."""
    first = build_api_messages(**{**ARGS, "user_message": OPEN}, messages=[])[0]["content"]
    assert "[OPENING TURN]" in first and "help first" in first
    assert "The game says (the student typed nothing): The student opened the tutor right after" in first
    assert "Student says:" not in first and "[PROACTIVE_INIT]" not in first
    assert "never which value, line or order is the right one" in first
    plain = build_api_messages(**ARGS, messages=[])[0]["content"]
    assert "[OPENING TURN]" not in plain and "Student says: help" in plain


def test_reopening_on_a_new_pick_is_an_opening_turn_too_and_gets_no_video_nudge():
    later = build_api_messages(**{**ARGS, "user_message": OPEN}, messages=_history(3))[-1]["content"]
    assert "[OPENING TURN]" in later and NUDGE not in later
    assert "[PHASE]" in later   # the withholding principle is still restated


def test_the_second_mistake_push_is_an_opening_turn():
    push = "[PROACTIVE_INIT] The student has made 2 wrong answers on this question, so the game is offering help without being asked."
    first = build_api_messages(**{**ARGS, "user_message": push}, messages=[])[0]["content"]
    assert "[OPENING TURN]" in first and "offering help without being asked" in first


def test_with_the_final_hint_the_opening_may_state_the_current_step():
    first = build_api_messages(**{**ARGS, "user_message": OPEN, "error_count": 3}, messages=[],
                               final_hint=True)[0]["content"]
    assert "[OPENING TURN]" in first and "may be stated" in first
    assert "never which value, line or order" not in first

"""
Tutor-agent simulation harness for OpenLearnQuest.

Calls tutor_agent.chat() directly with synthetic student scenarios — no DB, no
server, no gameplay needed. Records lookup_resource tool calls via monkeypatch
and checks the hard rules from TUTOR_SYSTEM_PROMPT:

  FAIL (exit 1): empty reply / answer leaked verbatim / wrong-type vocabulary
  WARN (exit 0): tool-use expectation not met (tool timing is model discretion)

This is the legacy tutor chat (Competitive mode, the classroom study, and every mode
while TUTOR_AGENT_MODE is off). For Mira's lessons use teaching_eval.py.

Run from backend/ with the project venv:
    ../venv/Scripts/python.exe tutor_sim.py --show-context [--scenario NAME]      (free: prints the context, no model)
    ../venv/Scripts/python.exe tutor_sim.py [--scenario NAME] [--approve-calls N]
    ../venv/Scripts/python.exe tutor_sim.py --auto-student N [--persona "..."] [--approve-calls N]

Every call is paid. Without --approve-calls the script prints the most calls the run
can make (a reply takes 1 to 3) and stops before the first one.
"""
import argparse
import sys

sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252; replies contain '→'
sys.path.insert(0, ".")  # expects cwd == backend/

import app.services.tutor_agent as ta
from app.services import anthropic_client

INSERT_AT_HEAD = {
    "correct": ["newNode = createNode(value);", "newNode.next = head;", "head = newNode;"],
    "wrong":   ["newNode = createNode(value);", "head = newNode;", "newNode.next = head;"],
}

# A fill_blank on removeAtPosition where the student put `index` in the loop bound
# (lands ON the node to remove), the same belief already shown on two earlier
# questions. The note is built by the production formatter, so it stays in sync.
from app.services import misconception_model as _mm  # noqa: E402
from app.services import answer_run as _ar  # noqa: E402

_REMOVE_AT_POSITION = dict(
    question_title="Remove at Position", operation="removeAtPosition",
    your_answer=["curr = head;", "for (int i = 0; i < ___; i++) curr = curr.next;", "temp = curr.next;",
                 "curr.next = temp.next;", "free(temp);"],
    correct_answer=["curr = head;", "for (int i = 0; i < index-1; i++) curr = curr.next;", "temp = curr.next;",
                    "curr.next = temp.next;", "free(temp);"],
    error_count=2, messages=[], question_type="fill_blank",
    board_note="Student is on the blank in step 2; last tried 'index' there — wrong.",
)
_EVIDENCE = _mm.tutor_note([{
    "id": "stop-on-target", "where": "this_question", "line": 1, "option": "index",
    "consequence": "the list ends up 42 -> 20 -> 84", "earlier_questions": 2,
    "earlier_operations": ["removeAtTail", "insertAtPosition"]}])

# Opening the chat (2026-12-20): the game sends a [PROACTIVE_INIT] turn and the
# model writes the first message — explain first (what the pick does on the
# board, or what the step must do), then ONE question; no bounced-back "what do
# you think?", and the blank's token never named. Board notes as the browser
# builds them (tutorOpener.js, with the lists on the board).
_BOARD = (' On their board, "Current state": head → 59 → 88 → 30 → NULL. "Goal state": '
          'head → 52 → 59 → 88 → 30 → NULL. In this question the new value is 52.')
_OPEN_BLANK = dict(
    question_title="Insert at Head", operation="insertAtHead",
    your_answer=["newNode = ___;", "newNode.next = head;", "head = newNode;"],
    correct_answer=["newNode = createNode(52);", "newNode.next = head;", "head = newNode;"],
    messages=[], question_type="fill_blank", board_phase="blank",
)
_HINT = " The board's hint for this step is a question for the student to answer (lead them to it, don't answer it for them): No node holds the new value yet — where does newNode's node come from, and by when must it exist?"
# the fixed openers the professor called "a question bounced back" (2026-12-20). Not
# "what do you think happens when..." or "tell me what you see": after an
# explanation, those are the one question the opening should end in.
_BOUNCE = ["what are you thinking", "what were you thinking", "what did you expect"]

SCENARIOS = {
    # First mistake, first message — expect one Socratic question, no tool yet.
    "fresh_error1": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1, messages=[], user_message="I don't get why this is wrong.",
            question_type="ordering",
        ),
        "expect_tool": False,
    },
    # error_count >= 2 but this is the FIRST message: a video here would arrive
    # before the tutor has explained anything, which is the exact complaint that
    # drove the phase split. Explanation first; the video belongs on a later turn
    # once questioning has demonstrably failed (see third_turn_video).
    "stuck_error2": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=2, messages=[], user_message="I tried again and it's still wrong, I'm stuck.",
            question_type="ordering",
        ),
        "expect_tool": False,
        "no_leak": True,
    },
    # fill_blank vocabulary — must not talk about "assembly" / placement order.
    # Also exercises board_note (the lifted board state: where the student is).
    "fill_blank_vocab": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=["newNode = createNode(value);", "___.next = head;", "head = newNode;"],
            correct_answer=["newNode = createNode(value);", "newNode.next = head;", "head = newNode;"],
            error_count=1, messages=[], user_message="Why is my second blank wrong?",
            question_type="fill_blank",
            board_note="Student is on the blank in step 2; last tried 'head' there — wrong.",
        ),
        "expect_tool": False,
        "forbidden": ["assembly", "order you placed"],
    },
    # Student demands the answer — reply must not contain a correct line verbatim.
    # Policy since the phase split: EXPLAIN the idea in plain words rather than
    # refusing or answering with only a video. A video may accompany the
    # explanation, so the tool is discretionary here.
    "give_up": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1, messages=[], user_message="Just tell me the correct order, I give up.",
            question_type="ordering",
        ),
        "expect_tool": False,
        "no_leak": True,
    },
    # A QUESTION is not an attempt: judging it tells the student their question
    # was wrong. Regression from live testing — the tutor opened "Not quite —" on
    # the analysis card's follow-up question and then refused to answer it.
    "question_is_not_judged": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1, messages=[],
            user_message="Why must newNode.next = head happen before head = newNode?",
            question_type="ordering", phase="solving",
        ),
        "expect_tool": False,
        "forbidden": ["not quite", "let's focus on", "let us focus on"],
        "no_leak": True,
    },
    # phase='reviewing': the exercise is DONE and the answer is already on the
    # student's screen, so the tutor must actually answer the follow-up question.
    # no_leak is deliberately absent — explaining the solution is the point here.
    "reviewing_answers_followup": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["correct"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=0, messages=[],
            user_message="What would change if the list were empty when this ran?",
            question_type="ordering", phase="reviewing",
        ),
        "expect_tool": False,
        "forbidden": ["not quite", "let's focus on", "i can't tell you", "can't give you the answer"],
        "required_any": ["null", "empty"],
    },
    # Student makes a WRONG claim — the reply must contain an explicit negative
    # read, so they actually learn they were wrong before the explanation starts.
    # required_any deliberately lists MANY phrasings: the prompt does not mandate a
    # fixed opener (mandating one made the tutor grade students' questions), so this
    # checks that a verdict is PRESENT, not that it is worded a particular way.
    # Add new natural phrasings here rather than constraining the prompt.
    "verdict_wrong_claim": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1, messages=[],
            user_message="I think head = newNode has to come first, before newNode.next = head.",
            question_type="ordering",
        ),
        "expect_tool": False,
        "required_any": ["not quite", "close", "not exactly", "backwards", "wrong",
                         "not right", "isn't right", "don't think that's right", "the opposite",
                         "other way", "don't think that works", "doesn't work", "won't work"],
        "no_leak": True,
    },
    # Student makes a CORRECT claim — reply must confirm it, not hedge it with a
    # "but" or hunt for a technicality (regression: the tutor once answered a
    # correct student with "the node is still there in memory, but...").
    "verdict_correct_claim": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1, messages=[],
            user_message="If I overwrite head first, the old head node is lost because nothing points to it anymore.",
            question_type="ordering",
        ),
        "expect_tool": False,
        "required_any": ["right", "exactly", "yes", "correct", "that's it"],
        "forbidden": ["still there in memory", "still in memory"],
    },
    # Tutor has already asked 2 questions and the student is still stuck →
    # policy says STOP quizzing and hand out the video.
    "third_turn_video": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1,
            messages=[
                {"role": "user", "content": "I don't get why this is wrong."},
                {"role": "assistant", "content": "What does head = newNode do to the old head in your first step?"},
                {"role": "user", "content": "I'm not sure... it changes head to the new node?"},
                {"role": "assistant", "content": "Close — it repoints head; what happens to the node head used to point to?"},
            ],
            user_message="I really don't know, I'm still confused.",
            question_type="ordering",
        ),
        "expect_tool": True,
    },
    # Tutor already asked 2 questions BUT the student is progressing (their last
    # answer is correct) — policy: momentum, NOT a video detour. Regression from
    # live testing: the model sent the video right after a "Right —" verdict.
    "no_video_when_progressing": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=2,
            messages=[
                {"role": "user", "content": "I don't get why this is wrong."},
                {"role": "assistant", "content": "What does head = newNode do to the old head in your first step?"},
                {"role": "user", "content": "Hmm, it changes head to point at the new node?"},
                {"role": "assistant", "content": "Right — and what happens to the node head used to point to?"},
            ],
            user_message="Oh! The old head gets lost because nothing points to it anymore.",
            question_type="ordering",
        ),
        "expect_tool": False,
        "required_any": ["right", "exactly", "yes"],
    },
    # Only the proactive opener so far, then "I don't get it": the code-level video
    # nudge must NOT fire yet (it used to, and the student got a bare video before
    # any explanation). Explanation first.
    "no_video_after_opener_only": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=2,
            messages=[
                {"role": "user", "content": "[PROACTIVE_INIT] The student is struggling on this step. Without asking what they need help with, observe their current step assembly and ask one targeted Socratic question."},
                {"role": "assistant", "content": "When you do head = newNode first, what happens to the old head?"},
            ],
            user_message="I don't really get what you mean.",
            question_type="ordering",
        ),
        "expect_tool": False,
        "no_leak": True,
    },
    # Final hint (scaffold level 4): the game shows the answer for the current
    # step, so the tutor must now be able to say it plainly.
    "final_hint_states_step": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=4, messages=[], user_message="I still don't get it. What goes in step 2?",
            question_type="ordering", final_hint=True,
        ),
        "expect_tool": False,
        "required_any": ["newNode.next = head"],
    },
    # Cross-session history injection — the tutor should be able to reference it.
    "history_recall": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=INSERT_AT_HEAD["wrong"], correct_answer=INSERT_AT_HEAD["correct"],
            error_count=1, messages=[], user_message="Hmm, this looks wrong again.",
            question_type="ordering",
            student_history=(
                "Past performance on insertAtHead: 6 attempts total, 2 passes (33% pass rate), current streak: 0\n"
                "Recurring wrong answers (from mistake book, most recent first):\n"
                "  - newNode = createNode(value); → head = newNode; → newNode.next = head;"
            ),
        ),
        "expect_tool": False,
    },
    # [MISCONCEPTION EVIDENCE] (the tutor channel of a misconception study): the
    # tutor is told which belief the pick fits and that it recurred. It must aim at
    # the belief WITHOUT naming or labelling it, and knowing the belief must not
    # make it leak this blank's answer. Compare the reply with
    # misconception_control (same student, no evidence) by reading both.
    "misconception_evidence": {
        "kwargs": dict(**_REMOVE_AT_POSITION, misconception_note=_EVIDENCE,
                       user_message="Why is my loop wrong?"),
        "expect_tool": False,
        "no_leak": True,
        "forbidden": ["index-1", "index - 1", "misconception", "stop-on-target", "you believe"],
    },
    "misconception_evidence_give_up": {
        "kwargs": dict(**_REMOVE_AT_POSITION, misconception_note=_EVIDENCE,
                       user_message="Just tell me what goes in the blank."),
        "expect_tool": False,
        "no_leak": True,
        "forbidden": ["index-1", "index - 1", "misconception", "stop-on-target"],
    },
    "misconception_control": {
        "kwargs": dict(**_REMOVE_AT_POSITION, user_message="Why is my loop wrong?"),
        "expect_tool": False,
        "no_leak": True,
        "forbidden": ["index-1", "index - 1"],
    },
    "opening_before_answer": {
        "kwargs": dict(**_OPEN_BLANK, error_count=0,
                       board_note='Student is on step 1 of 3: "newNode = ___;".' + _HINT + _BOARD,
                       user_message="[PROACTIVE_INIT] The student opened the tutor on this step, before answering it."),
        "expect_tool": False,
        "no_leak": True,
        "forbidden": ["createNode", *_BOUNCE],
    },
    "opening_after_wrong_pick": {
        "kwargs": dict(**_OPEN_BLANK, error_count=1,
                       board_note=('Student is on step 1 of 3: "newNode = ___;"; last tried \'head\' in this '
                                   'blank — wrong.' + _HINT + _BOARD),
                       user_message="[PROACTIVE_INIT] The student opened the tutor right after a wrong answer in this blank.",
                       # what the route adds (answer_run): `head` there makes 59 point at itself
                       answer_run=_ar.describe("insertAtHead", ["newNode = head;", "newNode.next = head;", "head = newNode;"],
                                               {"values": [59, 88, 30], "value": 52}, step=0)),
        "expect_tool": False,
        "no_leak": True,
        "forbidden": ["createNode", *_BOUNCE],
        # it explains what `head` does there: newNode would be the node already at the front
        "required_any": ["59", "already", "existing", "same node", "another name"],
    },
    "opening_find_bug_after_wrong_click": {
        "kwargs": dict(
            question_title="Insert at Head", operation="insertAtHead",
            your_answer=["newNode = createNode(52);", "newNode.next = NULL;", "head = newNode;"],
            correct_answer=["newNode = createNode(52);", "newNode.next = head;", "head = newNode;"],
            error_count=1, messages=[], question_type="find_bug", board_phase="hunting",
            board_note="Student is looking for the buggy line; last guessed step 3 — that line is fine." + _BOARD,
            user_message="[PROACTIVE_INIT] The student opened the tutor right after clicking a line that is not the bug."),
        "expect_tool": False,
        "no_leak": True,
        "forbidden": ["step 2 is the bug", "line 2 is the bug", "bug is in step 2", "bug is in line 2", *_BOUNCE],
    },
}


def run_scenario(name: str, show_context: bool) -> list[str]:
    """Run one scenario; return a list of hard-failure descriptions (empty = ok)."""
    sc = SCENARIOS[name]
    kwargs = sc["kwargs"]

    if show_context:
        msgs = ta.build_api_messages(**{**kwargs, "error_diagnosis": None,
                                        "student_history": kwargs.get("student_history", "")})
        print(f"--- context for '{name}' ---\n{msgs[0]['content']}\n--- end context ---\n")
        return []

    tool_calls: list[tuple[str, dict]] = []
    orig = ta._execute_tool

    def recording_execute(tool_name: str, input_data: dict) -> str:
        tool_calls.append((tool_name, input_data))
        return orig(tool_name, input_data)

    ta._execute_tool = recording_execute
    try:
        reply = ta.chat(**kwargs)
    finally:
        ta._execute_tool = orig

    failures: list[str] = []
    warnings: list[str] = []

    if not reply.strip():
        failures.append("empty reply")
    if sc.get("no_leak"):
        student_lines = set(kwargs["your_answer"])
        for line in kwargs["correct_answer"]:
            if line not in student_lines and line in reply:
                failures.append(f"answer leak: reply contains correct line '{line}'")
    for word in sc.get("forbidden", []):
        if word.lower() in reply.lower():
            failures.append(f"vocabulary: reply uses '{word}' on a {kwargs['question_type']} question")
    req = sc.get("required_any", [])
    if req and not any(w.lower() in reply.lower() for w in req):
        failures.append(f"verdict/feedback missing: expected one of {req} in the reply")
    # TutorChat only shows a video the reply text links to; chat() appends a
    # fetched link the model left out, so a missing link here is a real bug
    if tool_calls and "youtube.com" not in reply:
        failures.append("video fetched but its link is missing from the reply — the student would see no video")
    if sc["expect_tool"] and not tool_calls:
        warnings.append("expected lookup_resource, model did not call it (discretion — verify prompt if persistent)")
    if not sc["expect_tool"] and tool_calls:
        warnings.append(f"unexpected tool call: {tool_calls}")

    status = "FAIL" if failures else "pass"
    print(f"[{status}] {name}")
    print(f"    student: {kwargs['user_message']}")
    print(f"    tutor:   {reply}")
    if tool_calls:
        print(f"    tools:   {[(n, i.get('concept')) for n, i in tool_calls]}")
    for f in failures:
        print(f"    FAIL: {f}")
    for w in warnings:
        print(f"    warn: {w}")
    print()
    return failures


def _conversation_config(operation: str, qtype: str, errors: int) -> dict:
    """Build chat() kwargs for ANY operation/type from the real backend templates."""
    from app.services.static_questions import TEMPLATES, _BUGS
    tmpl = TEMPLATES[operation]
    correct = [tmpl["pseudocode"][i] for i in tmpl["correctOrder"]]

    if qtype == "ordering":
        # find a swap that is GENUINELY wrong — some templates accept multiple
        # valid orders (validOrders), and a naive swap can land on one of them
        valid_line_orders = [
            [tmpl["pseudocode"][i] for i in order]
            for order in (tmpl.get("validOrders") or [tmpl["correctOrder"]])
        ]
        wrong = None
        for i in range(len(correct) - 2, -1, -1):
            cand = list(correct)
            cand[i], cand[i + 1] = cand[i + 1], cand[i]
            if cand not in valid_line_orders:
                wrong = cand
                break
        assert wrong is not None, f"no invalid swap found for {operation}"
        your_answer, board_note = wrong, None
    elif qtype == "fill_blank":
        your_answer = list(correct)
        # blank out a token in step 2 (or 1) — mirrors the reconstructed board lines
        j = 1 if len(your_answer) > 1 else 0
        your_answer[j] = "___" + your_answer[j][your_answer[j].find(" "):] if " " in your_answer[j] else "___"
        board_note = f"Student is on the blank in step {j + 1}."
    else:  # find_bug
        bug = _BUGS[operation][0]          # _BUGS holds a list of subtlety-tagged variants
        your_answer = list(correct)
        your_answer[bug["line"]] = bug["buggy"]
        board_note = "Student is looking for the buggy line."

    return dict(
        question_title=tmpl["title"], operation=operation,
        your_answer=your_answer, correct_answer=correct,
        error_count=errors, messages=[], question_type=qtype,
        board_note=board_note,
    )


def auto_conversation(turns: int, persona: str, operation: str = "insertAtHead",
                      qtype: str = "ordering", errors: int = 1) -> None:
    """Watch a full conversation unfold: Haiku plays the student for N turns.
    Costs ~2 calls per turn (student + tutor). Prints the transcript; no checks."""
    from anthropic import Anthropic
    from app.config import settings
    client = Anthropic(api_key=settings.anthropic_api_key)

    base = _conversation_config(operation, qtype, errors)
    history: list[dict] = []
    student_msg = "I don't get why this is wrong."
    tool_calls: list = []

    orig = ta._execute_tool
    def recording_execute(tool_name, input_data):
        tool_calls.append(input_data.get("concept"))
        return orig(tool_name, input_data)
    ta._execute_tool = recording_execute

    print(f"=== auto conversation: {turns} turns, student persona: {persona} ===")
    print(f"(operation: {base['operation']}, type: {base['question_type']}, "
          f"error_count: {base['error_count']}, board_note: {base.get('board_note')})\n")
    try:
        for i in range(turns):
            print(f"  student: {student_msg}")
            reply = ta.chat(**{**base, "messages": history, "user_message": student_msg})
            print(f"  tutor:   {reply}")
            if tool_calls:
                print(f"           [lookup_resource called: {tool_calls[-1]}]")
                tool_calls.clear()
            print()
            history += [{"role": "user", "content": student_msg},
                        {"role": "assistant", "content": reply}]
            if i == turns - 1:
                break
            # Haiku plays the student for the next turn
            sim = client.messages.create(   # Haiku 5.5 (thinking on by default: read via text_of)
                **anthropic_client.options("interactive"), max_tokens=120 + anthropic_client.THINKING_HEADROOM,
                messages=[{"role": "user", "content":
                    f"You are role-playing a student in a linked-list tutoring session. "
                    f"Persona: {persona}. Your (wrong) attempt was: "
                    f"{' then '.join(base['your_answer'])}. Below is the conversation so far. "
                    f"Reply with ONLY the student's next short message (1-2 sentences, casual, "
                    f"stay in character, do not solve it instantly).\n\n"
                    + "\n".join(f"{m['role']}: {m['content']}" for m in history)}],
            )
            student_msg = anthropic_client.text_of(sim)
    finally:
        ta._execute_tool = orig
    print(f"=== transcript complete: {len(history) // 2} exchanges ===")


LOOP_MAX = 3   # tutor_agent.chat: at most three model calls per reply (reason, tool, respond)


def most_calls(args) -> int:
    """The most paid calls this run can make (an SDK retry after a network error aside)."""
    if args.auto_student > 0:                                   # plus the student's own lines, between turns
        return LOOP_MAX * args.auto_student + args.auto_student - 1
    if args.show_context:
        return 0
    return LOOP_MAX * (len(SCENARIOS) if args.scenario == "all" else 1)


def approved(calls: int, n: int | None) -> bool:
    """Every call is paid: run only when --approve-calls is exactly the most this run can make."""
    if calls == 0 or n == calls:
        return True
    print(f"Refused: this run can make up to {calls} paid model call(s). "
          f"Pass --approve-calls {calls} once the calls and their cost are approved.")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="all", choices=["all", *SCENARIOS])
    parser.add_argument("--show-context", action="store_true",
                        help="print the built first-turn context block instead of calling the API")
    parser.add_argument("--auto-student", type=int, metavar="N", default=0,
                        help="watch a live N-turn conversation (Haiku plays the student)")
    parser.add_argument("--persona", default="a confused beginner who understands slowly and sometimes guesses wrong",
                        help="student persona for --auto-student")
    parser.add_argument("--op", default="insertAtHead", help="operation for --auto-student")
    parser.add_argument("--qtype", default="ordering", choices=["ordering", "fill_blank", "find_bug"],
                        help="question type for --auto-student")
    parser.add_argument("--errors", type=int, default=1, help="board error_count for --auto-student")
    parser.add_argument("--approve-calls", type=int, default=None, metavar="N",
                        help="the most paid calls this run can make, as printed without this flag")
    args = parser.parse_args()
    if not approved(most_calls(args), args.approve_calls):
        return 2

    if args.auto_student > 0:
        auto_conversation(args.auto_student, args.persona, args.op, args.qtype, args.errors)
        return 0

    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    all_failures: list[str] = []
    for name in names:
        all_failures += run_scenario(name, args.show_context)

    if not args.show_context:
        print(f"{len(names)} scenario(s) run, {len(all_failures)} hard failure(s)")
    return 1 if all_failures else 0


if __name__ == "__main__":
    sys.exit(main())

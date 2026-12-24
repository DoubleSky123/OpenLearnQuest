"""[WHAT THEIR ANSWER DOES]: the student's wrong answer, run on their board, for the tutor.

2026-12-20: the tutor explained wrong picks by working the code out itself and
sometimes got it wrong (removeAtPosition: "99 is freed"; it frees 4, or
crashes). Now every student's tutor is told what really happens, by the
executor. These tests pin that the account is exact and agrees with the
executor's own verdict on every catalogued mistake, on every harness board.
"""
import pytest

from app.services import answer_run
from app.services import item_quality as iq
from app.services import misconceptions as mc
from app.services import pseudo_exec as px
from app.services.static_questions import TEMPLATES

T = {op: list(t["pseudocode"]) for op, t in TEMPLATES.items()}


def test_a_wrong_blank_that_makes_a_loop_says_where_it_loops_and_marks_their_line():
    lines = T["reverseList"][:]
    lines[0] = "prev = head;"
    text = answer_run.describe("reverseList", lines, {"values": [62, 92, 87]}, step=0)
    assert text.startswith("[WHAT THEIR ANSWER DOES]")
    assert "step 1: prev = head;  ← their answer" in text
    assert "after it: head → 62, prev → 62" in text
    assert "87 → 92 → 62 → back to 62 (62 points to itself), a loop" in text
    assert "The goal is 87 → 92 → 62 → NULL." in text


def test_a_crash_names_the_step_and_what_failed_and_nothing_after_it():
    lines = T["removeAtPosition"][:]
    lines[1] = "for (int i = 0; i < index; i++) curr = curr.next;"
    text = answer_run.describe("removeAtPosition", lines, {"values": [4, 99, 17], "index": 2}, step=1)
    assert "← their answer" in text.split("step 2:")[1].split("\n")[0]
    assert "step 4: curr.next = temp.next;\n   it fails here: NULL dereference" in text
    assert "step 5" not in text, "a step after the crash never ran"
    assert "The goal was: 4 → 99 → NULL." in text


def test_an_order_that_frees_a_node_still_in_the_list_says_so():
    """The 2026-12-20 matrix: the tutor said 99 is freed in an order where
    something else happens. The executor's account is the one it gets now."""
    s = T["removeAtPosition"]
    order = [s[0], s[2], s[1], s[3], s[4]]
    text = answer_run.describe("removeAtPosition", order, {"values": [4, 99, 17, 23], "index": 2},
                               ordering=True)
    assert "numbered in the order they placed them" in text
    assert "← their answer" not in text
    assert "Result: the list from head is 4 → 99 (freed) → 17 → 23 → NULL." in text
    assert "A freed node is still linked into the list." in text


def test_the_goals_values_with_a_freed_node_in_them_are_not_called_the_goal():
    s = T["removeAtHead"]
    text = answer_run.describe("removeAtHead", [s[1], s[0], s[2]], {"values": [4, 99, 17]}, ordering=True)
    assert "That is the goal." not in text and "right result" not in text
    assert "a node in it has been freed" in text
    assert "Node 4 can no longer be reached from head but was never freed" in text


def test_detect_cycle_says_what_it_returns_against_the_goal():
    lines = [T["detectCycle"][0], "return true;"]
    text = answer_run.describe("detectCycle", lines, {"values": [3, 86, 40]}, step=1)
    assert "it returns true, the wrong answer for this board (the goal is return false)" in text


def test_merge_shows_both_lists_and_the_new_dummy():
    lines = T["mergeSortedLists"][:]
    lines[2] = "curr.next = l2;"
    text = answer_run.describe("mergeSortedLists", lines, {"values": [1, 4, 9], "l2": [2, 3]}, step=2)
    assert "links: 1 → 4 → 9 → NULL; 2 → 3 → NULL; 0 → NULL" in text
    assert "Result: the list it returns is 1 → 2 → 3 → NULL." in text


def test_counters_and_hidden_parameters_are_not_in_the_trace():
    text = answer_run.describe("removeAtPosition", T["removeAtPosition"], {"values": [4, 99, 17], "index": 1})
    assert "__value" not in text and "__index" not in text
    assert "i →" not in text and "index →" not in text


def test_what_cannot_be_run_gives_nothing_and_never_raises():
    assert answer_run.describe("noSuchOp", ["x = 1;"], {"values": [1]}) is None
    assert answer_run.describe("reverseList", [], {"values": [1]}) is None
    assert answer_run.describe("detectCycle", T["detectCycle"], {"values": [1, 2], "cycle_to": 9}) is None
    text = answer_run.describe("reverseList", ["prev = makeNode(1);"], {"values": [1]})
    assert "It does not run at all" in text


def _wrong_programs():
    for m in mc.CATALOG.values():
        for op in m.mutants:
            yield op, m.id, mc.mutant_program(op, m.id)


@pytest.mark.parametrize("op,mid,lines", list(_wrong_programs()), ids=lambda v: v if isinstance(v, str) else "")
def test_the_account_agrees_with_the_executors_verdict_on_every_board(op, mid, lines):
    """Every catalogued mistake on every harness board: the account calls it
    right exactly when the executor's judge does, and always ends in a result,
    a crash or a compile error (never a bare trace)."""
    for inst in iq.boards(op):
        text = answer_run.describe(op, lines, inst.to_json())
        assert text is not None
        verdict = px.judge(op, lines, inst)
        said_right = ("their answer gives the right result" in text
                      or "the right answer for this board" in text)
        assert said_right == verdict.correct, (op, mid, inst, text)
        assert ("Result:" in text) or ("it fails here" in text) or ("It fails" in text) \
            or ("does not run" in text), text


def test_a_trace_does_not_change_what_a_run_decides():
    """trace=True only records: the harness's verdicts must not move."""
    for op in TEMPLATES:
        for inst in iq.boards(op)[:3]:
            a, b = px.run(op, T[op], inst), px.run(op, T[op], inst, trace=True)
            assert (a.outcome, a.values, a.returned, a.leaked, a.cyclic) == \
                   (b.outcome, b.values, b.returned, b.leaked, b.cyclic)
            assert a.trace is None and b.trace


def test_an_order_right_on_their_board_by_luck_names_a_list_where_it_fails():
    """sortList with its first two steps swapped sorts any list of 1+ nodes and
    crashes on an empty one: the game refuses it, so the tutor must be able to
    say why without inventing a reason."""
    s = T["sortList"]
    text = answer_run.describe("sortList", [s[1], s[0], *s[2:]], {"values": [8, 13, 31]}, ordering=True)
    assert "On this board their answer gives the right result." in text
    assert "on head → NULL (an empty list) it goes wrong (NULL dereference" in text


# ── a fill-in run stops before the next blank they have not answered ──────────
# The client fills every other blank with the reference's answer to make a whole
# program; the lines after their pick that still have a blank in front of the
# student are not theirs. P0 (docs/tutor-agent/background/ai-tutor-controller-zh.md): replaying
# the first blank must never attribute a later answer to them.

def test_a_fill_in_run_keeps_the_crash_their_pick_causes_on_the_boards_own_lines():
    lines = T["insertAtTail"][:]
    lines[0] = "curr = NULL;"            # their pick; line 2 (the loop) is the board's own
    text = answer_run.describe("insertAtTail", lines, {"values": [3, 8], "value": 5}, step=0, stop_before=3)
    assert "step 1: curr = NULL;  ← their answer" in text
    assert "step 2: while (curr.next != NULL) curr = curr.next;" in text and "it fails here" in text
    assert "curr.next = newNode" not in text and "Result:" not in text


def test_a_fill_in_run_without_a_crash_stops_and_claims_no_result():
    lines = ["newNode = createNode(5);", "newNode.next = head.next;", "head = newNode;"]
    text = answer_run.describe("insertAtHead", lines, {"values": [59, 88], "value": 5}, step=1, stop_before=2)
    assert "step 2: newNode.next = head.next;  ← their answer" in text
    assert "Run only up to step 2" in text and "Do not guess a final result" in text
    assert "head = newNode" not in text and "Result:" not in text and "goal" not in text.lower()


def test_a_stop_that_does_not_come_after_their_line_gives_nothing():
    lines = T["insertAtHead"][:]
    assert answer_run.describe("insertAtHead", lines, {"values": [1], "value": 5}, step=1, stop_before=1) is None
    assert answer_run.describe("insertAtHead", lines, {"values": [1], "value": 5}, step=None, stop_before=2) is None


def test_a_finished_program_that_leaves_a_loop_is_not_called_endless():
    """reverseList with prev = head: the program stops; only the list it left
    loops. A tutor said "the loop never ends" (the doc's P0 finding)."""
    lines = T["reverseList"][:]
    lines[0] = "prev = head;"
    text = answer_run.describe("reverseList", lines, {"values": [62, 92, 87]}, step=0)
    assert "The program itself finished" in text and "never stops" not in text

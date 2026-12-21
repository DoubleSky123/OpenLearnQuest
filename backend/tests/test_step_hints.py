"""Step-hint content integrity — one table serves all three question types,
so every operation must have exactly one hint per pseudocode line.

A step hint is shown while that step can still be open: the tutor's opening
message on a fill-in-the-blank step, under the line after a wrong pick, as the
ordering board's feedback, and in find-the-bug's fix phase. So it asks about
the idea and never names what goes in the blank ("start at the head" for
`curr = ___;` was the answer, found in the 2026-12-06 tutor review)."""
import re

from app.services.static_questions import _BLANKS, CONSIDER, TEMPLATES, step_hints_for


def test_every_operation_has_full_step_hint_coverage():
    for op, tmpl in TEMPLATES.items():
        hints = tmpl.get("step_hints")
        assert hints, f"{op} has no step_hints"
        assert len(hints) == len(tmpl["pseudocode"]), (
            f"{op}: {len(hints)} hints for {len(tmpl['pseudocode'])} pseudocode lines"
        )


def test_step_hints_are_socratic_not_answers():
    for op, tmpl in TEMPLATES.items():
        for i, hint in enumerate(tmpl["step_hints"]):
            assert len(hint) > 15, f"{op}[{i}] too short to be meaningful"
            # a hint must never restate the full line it belongs to
            assert tmpl["pseudocode"][i] not in hint, f"{op}[{i}] reveals its own line"


def test_step_hints_are_questions():
    for op, tmpl in TEMPLATES.items():
        for i, hint in enumerate(tmpl["step_hints"]):
            assert hint.rstrip().endswith("?"), f"{op} step {i + 1} is a statement: {hint!r}"


def _names(hint: str, answer: str) -> bool:
    """Does the hint name this blank answer? An identifier, field path, number or
    `index-1` counts as a whole word (any case: "Head" too); an expression counts
    literally; a createNode(...) answer is also named by "create"/"creating"."""
    if answer.startswith("createNode") and re.search(r"\bcreat", hint, re.I):
        return True
    if re.fullmatch(r"[\w.\-]+", answer):
        return re.search(rf"(?<!\w)(?<!\w\.){re.escape(answer)}(?!\w)(?!\.\w)", hint, re.I) is not None
    return answer in hint


def test_step_hints_never_name_their_blanks_answer():
    named = []
    for op, sets in _BLANKS.items():
        hints = TEMPLATES[op]["step_hints"]
        for n, blank_set in enumerate(sets):
            for i, blank in enumerate(blank_set):
                if blank and _names(hints[i], blank["a"]):
                    named.append(f"{op} step {i + 1} (set {n}): {blank['a']!r} in {hints[i]!r}")
    assert not named, "\n".join(named)


def test_the_answer_check_catches_the_old_hints():
    assert _names("A singly linked list cannot be traversed backwards — start at the head.", "head")
    assert _names("Why return dummy.next and not dummy itself?", "dummy.next")
    assert _names("This step creates the new node — nothing is linked yet.", "createNode({value})")
    assert _names("The traversal stops at index-1 — which node?", "index-1")
    assert not _names("which pointer marks the front of the list?", "head")
    assert not _names("where is that node, relative to curr?", "curr.next")


def test_helper_returns_parallel_array():
    assert step_hints_for("insertAtHead") == TEMPLATES["insertAtHead"]["step_hints"]
    assert step_hints_for("nonexistent") == []


def test_question_payload_carries_step_hints():
    from app.services.claude_service import generate_question
    q = generate_question("insertAtHead", type_unlocked=1)   # static path, no API call
    assert q["step_hints"] == TEMPLATES["insertAtHead"]["step_hints"]
    assert len(q["step_hints"]) == len(q["pseudocode"])

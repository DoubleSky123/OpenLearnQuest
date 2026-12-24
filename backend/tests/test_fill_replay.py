"""P0 replay (docs/tutor-agent/background/ai-tutor-controller-zh.md, section 13): "replaying
the first blank produces no invented wrong answer".

What was wrong: every fill-in question's opening state (nothing picked yet)
got a `wrong_order` diagnosis from the ordering analyzer (12 / 12), and 20 first
-blank wrong picks reached the tutor with the placeholder `___` as the student's
text. This replays the real static questions of all 12 operations, built the
way the board builds them (frontend services/tutorOpener.js fillBlankState /
tutorReference / boardOf), through the route's own helpers.
"""
import pytest

from app.routes.tutor import TutorRequest, _answer_run, _auto_diagnosis
from app.services.claude_service import generate_question
from app.services.static_questions import TEMPLATES
from app.services.tutor_agent import build_api_messages

CASES = [(op, intra, seed) for op in TEMPLATES for intra in (1, 2, 3) for seed in (0, 1)]


def _question(op, intra, seed):
    q = generate_question(op, "engaged", 1, intra, variant_seed=seed, static_only=True)
    assert q["question_type"] == "fill_blank"
    return q


def _reference(q):
    by_line = {b["line"]: b for b in q["blanks"]}
    return [line.replace("___", by_line[i]["answer"], 1) if i in by_line else line
            for i, line in enumerate(q["pseudocode"])]


def _board(q):
    if q.get("isMerge"):
        return {"values": q.get("l1Values") or [], "l2": q.get("l2Values") or []}
    return {"values": [n["value"] for n in q.get("initialNodes") or []],
            "value": q["operationValue"] if isinstance(q.get("operationValue"), int) else None,
            "index": q.get("operationPosition"), "cycle_to": q.get("cycleTo")}


def _request(q, run=None, **over):
    return TutorRequest(question_title=q["title"], operation=q["operation"], question_type="fill_blank",
                        board_phase="blank", your_answer=q["pseudocode"], correct_answer=_reference(q),
                        error_count=0, user_message="help", answer_run=run, **over)


@pytest.mark.parametrize("op,intra,seed", CASES)
def test_nothing_picked_yet_is_no_mistake(op, intra, seed):
    q = _question(op, intra, seed)
    body = _request(q)
    assert _auto_diagnosis(body) is None
    first = q["blanks"][0]["line"]
    ctx = build_api_messages(body.question_title, body.operation, body.your_answer, body.correct_answer,
                             0, [], "help", None, None, "fill_blank", None, board_phase="blank")[0]["content"]
    assert f"Step {first + 1} is the active blank" in ctx
    assert "wrong_order" not in ctx and "First error" not in ctx and "tried" not in ctx


@pytest.mark.parametrize("op,intra,seed", CASES)
def test_a_wrong_first_pick_is_their_pick_and_runs_only_what_they_wrote(op, intra, seed):
    q = _question(op, intra, seed)
    blank = q["blanks"][0]
    i = blank["line"]
    reference = _reference(q)
    later = sorted(b["line"] for b in q["blanks"][1:])
    for wrong in (o for o in blank["options"] if o != blank["answer"]):
        lines = list(reference)
        lines[i] = q["pseudocode"][i].replace("___", wrong, 1)
        body = _request(q, {"lines": lines, "board": _board(q), "step": i})
        diag = _auto_diagnosis(body)
        assert diag and diag["error_type"] == "wrong_blank"
        assert diag["selected_token"] == wrong and "___" not in diag["misplaced_step"]
        text = _answer_run(body)
        assert text and f"step {i + 1}: {lines[i]}  ← their answer" in text
        if later:
            # the run never reaches a line whose blank is still open on their board
            assert f"step {later[0] + 1}:" not in text or "it fails here" in text
            assert "Result:" not in text

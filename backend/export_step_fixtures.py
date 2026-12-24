"""Export the fill-in board's step oracle: what the executor's heap looks like
after every line of the correct program.

Writes frontend/src/services/fillBlankSteps.fixtures.json. The fill-in board
draws the list after each solved line with fillBlankSteps.computeStepStates
(hand-written, per operation), and the tutor is told that same picture as the
board's "Current state". fillBlankSteps.test.js checks every state against this
file, node by node and pointer by pointer, so the picture can't drift from what
the code does (P0, docs/tutor-agent/background/ai-tutor-controller-zh.md: the insertAtTail
board showed 69 already in the list right after createNode).

Cases = every harness board of each operation computeStepStates draws (the
boards the item harness runs), minus the ones the template itself can't run.
Node ids are the executor's in creation order, 0-based (the board's own ids).
tests/test_step_fixtures.py rebuilds this in memory and compares: re-run after
editing those operations' TEMPLATES.

Usage (from backend/):
  d:/openLearnquest/venv/Scripts/python.exe export_step_fixtures.py
"""
import json
import pathlib

from app.services import item_quality as iq
from app.services import pseudo_exec as px
from app.services.static_questions import TEMPLATES

# the operations fillBlankSteps.computeStepStates draws step by step
STEP_OPS = ["insertAtHead", "insertIntoEmpty", "insertAtTail", "insertAtPosition",
            "removeAtHead", "removeAtTail", "removeAtPosition", "deleteEntireList"]
FIXTURES_PATH = (pathlib.Path(__file__).resolve().parents[1]
                 / "frontend" / "src" / "services" / "fillBlankSteps.fixtures.json")


def _state(frame: dict) -> dict:
    """One 'step' frame in the board's own shape (0-based node ids)."""
    def sid(i):
        return None if i is None else i - 1
    return {
        "pointers": {k: sid(v) for k, v in sorted(frame["pointers"].items())},
        "nodes": [{"id": sid(n["id"]), "value": n["value"], "next": sid(n["next"]), "freed": n["freed"]}
                  for n in frame["nodes"]],
    }


def build_fixtures() -> list[dict]:
    cases = []
    for op in STEP_OPS:
        for inst in iq.boards(op):
            value = inst.value if inst.value is not None else 0
            lines = [line.replace("{value}", str(value)) for line in TEMPLATES[op]["pseudocode"]]
            frames: list[dict] = []
            r = px.run(op, lines, inst, frames=frames)
            if r.outcome != "ok":
                continue          # outside the template's precondition: never on a board
            steps = [_state(f) for f in frames if f["kind"] == "step"]
            assert len(steps) == len(lines), (op, inst)
            cases.append({"operation": op, "values": list(inst.values),
                          "value": inst.value, "index": inst.index, "steps": steps})
    return cases


def render(cases: list[dict]) -> str:
    return json.dumps(cases, indent=1) + "\n"


if __name__ == "__main__":
    cases = build_fixtures()
    FIXTURES_PATH.write_text(render(cases), encoding="utf-8")
    print(f"wrote {len(cases)} cases to {FIXTURES_PATH}")

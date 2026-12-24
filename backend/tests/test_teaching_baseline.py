"""TA0 baseline (docs/tutor-agent/engineering/tutor-agent-development-zh.md, section 09): how
the current teaching paths behave, recorded before the Tutor Agent work changes
anything, so every later phase can be checked against it.

- The Controller demo's five simulated students (the same JSON the demo page
  plays) and the extra lab branches in fixtures/teaching/lab_branches.json
  replay to the recorded summary and decision sequence, the same twice.
- The Game Master's question sequence (operation / type / purpose) for a few
  scripted students matches fixtures/teaching/gm_transcripts.json.

After an INTENDED change, rewrite the expectations and look at the diff:
    python tests/test_teaching_baseline.py --write
(a lab change also bumps POLICY_VERSION and runs lab_tool.py freeze). A rewrite
keeps a teacher's review mark only where the recorded result did not change.
"""
import json
import pathlib
import sys

BACKEND = pathlib.Path(__file__).resolve().parents[1]
for p in (BACKEND, BACKEND / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.services import adaptive_controller as ac   # noqa: E402
from app.services import adaptive_research as ar     # noqa: E402
from app.services import curriculum, lab_inspector   # noqa: E402

FIX = BACKEND / "tests" / "fixtures" / "teaching"
PROFILES = BACKEND.parent / "frontend" / "src" / "components" / "controllerStudioProfiles.json"
LAB_EXPECTED = FIX / "lab_expected.json"
GM_EXPECTED = FIX / "gm_transcripts.json"


# ── the lab ───────────────────────────────────────────────────────────────────

def _moves(steps: list[str]) -> list[tuple[str, str | None]]:
    """'/action' is a move without a choice; anything else answers the task on screen."""
    return [(s[1:], None) if s.startswith("/") else ("answer", s) for s in steps]


def lab_scripts() -> dict[str, list[str]]:
    out = {}
    for p in json.loads(PROFILES.read_text("utf-8"))["profiles"]:
        out["demo:" + p["key"]] = ["/begin", *p["entry"], "/start", *p["plan"]]
    for s in json.loads((FIX / "lab_branches.json").read_text("utf-8"))["scripts"]:
        out["branch:" + s["key"]] = s["moves"]
    return out


def run_lab(steps: list[str]) -> dict:
    """The controller move by move (what the server does), then the demo
    endpoint on the same moves (what the teacher page shows)."""
    moves = _moves(steps)
    state, decisions = ac.start_state(), []
    for action, choice in moves:
        state, event = ac.advance(state, action, choice)
        decisions.append(f'{event["decision"]["act"]}:{event["decision"]["rule"]}')
    demo = lab_inspector.preview(lab_inspector.DemoReplay(
        moves=[{"action": a, "choice": c} for a, c in moves]))
    assert demo["view"]["screen"] == state["screen"]
    return {
        "moves": len(moves),
        "screen": state["screen"],
        "summary": {r["task"]: r["how"] for r in ac.summary(state)},
        "exposure": {k: v for k, v in sorted(state["exposure"].items())},
        "decisions": decisions,
    }


# ── the Game Master ───────────────────────────────────────────────────────────

def _gm_students():
    """name -> a function(Student) returning [(op, type, purpose)]: the question
    the Game Master served each time, every Level Up taken (tests/mastery_helpers)."""
    def perfect(st):
        out = []
        for unit in curriculum.UNITS[:2]:
            for _ in range(40):
                if curriculum.unit_mastered(unit, _mm(st)):
                    break
                out.append(st.answer(unit.ops[0]))
        return out

    def stuck(st):
        return [st.answer("insertAtHead", errors=1) for _ in range(9)]

    def mixed(st):
        return [st.answer("insertAtHead", errors=e) for e in (0, 1, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0)]

    def with_reviews(st):
        out = []
        for _ in range(40):
            if curriculum.unit_mastered(curriculum.UNITS[0], _mm(st)):
                break
            out.append(st.answer("insertAtHead"))
        return out + [st.answer("insertAtTail", errors=e) for e in (0, 0, 1, 0, 0, 1, 1, 0, 0, 0, 0, 0)]

    return {"perfect_units_1_2": perfect, "stuck_on_the_anchor": stuck,
            "mixed_unit_1": mixed, "unit_2_with_reviews": with_reviews}


def _mm(st):
    from app.services.game_master import get_mastery_map
    return get_mastery_map(st.db, st.uid, st.module)


def run_gm(db) -> dict[str, list[str]]:
    from mastery_helpers import Student
    return {name: ["/".join(step) for step in fn(Student(db))] for name, fn in _gm_students().items()}


# ── tests ─────────────────────────────────────────────────────────────────────

def _expected(path):
    return json.loads(path.read_text("utf-8"))


def test_every_lab_script_replays_as_recorded():
    expected = _expected(LAB_EXPECTED)["results"]
    scripts = lab_scripts()
    assert set(expected) == set(scripts), "rewrite the expectations: python tests/test_teaching_baseline.py --write"
    for key, steps in scripts.items():
        first, second = run_lab(steps), run_lab(steps)
        assert first == second, f"{key}: two replays differ"
        assert first == expected[key], f"{key}: replay differs from {LAB_EXPECTED.name}"


def test_every_demo_student_reaches_the_done_page():
    """CLAUDE.md asked for this by hand after every lab change."""
    for key, steps in lab_scripts().items():
        if key.startswith("demo:"):
            assert run_lab(steps)["screen"] == "done", key


def test_the_game_master_serves_the_recorded_sequences(db):
    expected = _expected(GM_EXPECTED)["results"]
    assert run_gm(db) == expected


def test_the_baseline_starts_from_frozen_lab_versions():
    base = _expected(FIX / "baseline.json")
    frozen = {(v["policy"], v["bank"], v["trace"]) for v in ar.frozen_versions()}
    assert (base["lab"]["policy"], base["lab"]["bank"], base["lab"]["trace"]) in frozen


# ── rewriting the expectations ────────────────────────────────────────────────

def _write():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.models import Base

    old = _expected(LAB_EXPECTED) if LAB_EXPECTED.exists() else {"results": {}, "reviewed": {}}
    results = {k: run_lab(v) for k, v in lab_scripts().items()}
    reviewed = {k: (old.get("reviewed", {}).get(k) if old["results"].get(k) == r else None)
                for k, r in results.items()}
    LAB_EXPECTED.write_text(json.dumps({
        "_comment": "Written by tests/test_teaching_baseline.py --write from the current code. "
                    "'reviewed' = who checked that a script's result is the intended teaching "
                    "(null = not yet); a rewrite clears it where the result changed.",
        "lab_policy": ac.POLICY_VERSION, "results": results, "reviewed": reviewed,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        GM_EXPECTED.write_text(json.dumps({
            "_comment": "Written by tests/test_teaching_baseline.py --write: operation/type/purpose "
                        "of every question the Game Master served each scripted student.",
            "results": run_gm(db),
        }, indent=1) + "\n", encoding="utf-8")
    finally:
        db.close()
        engine.dispose()
    print(f"wrote {LAB_EXPECTED.name} ({len(results)} scripts) and {GM_EXPECTED.name}")


if __name__ == "__main__":
    if "--write" in sys.argv:
        _write()
    else:
        print(__doc__)

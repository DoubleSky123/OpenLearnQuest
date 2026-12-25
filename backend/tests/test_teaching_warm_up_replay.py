"""TA6.6 Phase A: the warm-up asks, grades and records what it did in TA6.5
(docs/tutor-agent/TA6.6.md section 8: "Replay D1-D4 and rechecks unchanged").

tests/fixtures/teaching/ta65_warm_up.json was written by the TA6.5 code itself (commit
b8451bc, before the first TA6.6 change): each of the seven questions as a learner sees it, how
each choice is graded and which skill it counts for; where every possible series of answers
leads; and eleven first lessons played through the server, with what each step shows and what
the record keeps. The same questions to today's code must give the same answers.

One difference is known and left out: the version tag on a warm-up answer (place1 then, place2
now). place2 changed which earlier answers a warm-up picks up again, not what it asks
(test_teaching_placement.py).

TA6.6 adds questions and routes behind a switch of its own. These stay as they are, so the
stored file is history and is never rewritten. To read a difference, write today's record next
to it:

    python tests/test_teaching_warm_up_replay.py --write today.json
"""
import dataclasses
import json
import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import pytest                                                     # noqa: E402
from sqlalchemy import func, select                               # noqa: E402

from app.models import QuestionAttempt                            # noqa: E402
from app.models.teaching import LearningEvidence, TeachingEvent   # noqa: E402
from app.services import adaptive_controller as lab               # noqa: E402
from app.services.adaptive_lessons import bank_fingerprint        # noqa: E402
from app.services.teaching import catalog, contracts, grading, placement, runtime, sandbox, tasks  # noqa: E402

STORED = Path(__file__).parent / "fixtures" / "teaching" / "ta65_warm_up.json"

# One first lesson for each place the answers can lead to, then the three other ways through it.
LESSONS = {
    "challenge": ["start", "right", "right", "right", "right"],
    "head_bug": ["start", "right", "right", "right", "wrong"],
    "trace": ["start", "right", "right", "wrong", "right"],
    "guard": ["start", "right", "right", "unsure", "wrong"],
    "pair_code": ["start", "right", "wrong", "right", "right"],       # the faculty demo (TA6.6 section 4.1)
    "two_node": ["start", "right", "wrong", "wrong", "unsure"],
    "move": ["start", "wrong", "right"],
    "read": ["start", "unsure", "unsure"],
    "an example first": ["help", "continue", "start", "wrong", "right"],
    "stopped after one": ["start", "right", "skip"],
    "skipped": ["skip"],
}


# ── the record ────────────────────────────────────────────────────────────────

def questions() -> dict:
    """Each warm-up question: what the learner sees, the grade of every choice, the skills."""
    out = {}
    for t in placement.TASKS:
        b = tasks.build(f"lab:{t}", rng=random.Random(0))
        sm = catalog.target_map(f"lab:{t}", "pick")
        out[t] = {"shows": b.public, "skill": sm.kc, "family": sm.family, "touches": list(sm.context),
                  "grades": {c["label"]: grading.grade(b.private, b.public, {}, contracts.ChoiceAnswer(
                      kind="choice", option_id=c["id"])).outcome for c in b.public["choices"]}}
    return out


def routes() -> dict[str, str]:
    """Every complete series of answers -> where the lab's rule says to start."""
    out = {}

    def on(answers: dict) -> None:
        t = placement.next_task(answers)
        if t is None:
            out[", ".join(f"{k} {v}" for k, v in answers.items())] = lab.route(answers, True)
            return
        for outcome in ("correct", "wrong", "unsure"):
            on({**answers, t: outcome})
    on({})
    return out


def play(moves: list[str]) -> dict:
    """A first lesson in the teacher's demo sandbox (the real server code on a throwaway
    database, fixed clock and seeds, no model), then its first ordinary question."""
    rp, steps = sandbox._Replay("rule"), []
    try:
        with runtime.use(dataclasses.replace(rp.overrides(), placement="on")):
            for word in ["lesson", *moves, "start"]:
                move = {"lesson": {"do": "lesson", "operation": "insertAtHead"}, "right": {"do": "submit", "right": True},
                        "wrong": {"do": "submit", "right": False}}.get(word, {"do": word})
                if word == "unsure":
                    pick = next(c["id"] for c in rp.view["task"]["choices"] if c["label"] == "Not sure")
                    move = {"do": "submit", "answer": {"kind": "choice", "option_id": pick}}
                rp.t += sandbox.STEP
                done = rp.apply(move)
                assert done.get("ok"), (word, done)
                rp.settle()
                v, turn = rp.view, rp.view.get("teacher_turn") or {}
                steps.append({"move": word, "screen": v["screen"], "asks": (v.get("task") or {}).get("item_key"),
                              "actions": v["actions"], "warm_up": v.get("placement"), "title": turn.get("title"),
                              "says": turn.get("text"), "result": v.get("result"), "done": v["progress"]["done"]})
            return {"steps": steps, "facts": _facts(rp.db), "evidence": _evidence(rp.db),
                    "game_attempts": rp.db.scalar(select(func.count()).select_from(QuestionAttempt))}
    finally:
        rp.close()


def _facts(db) -> list[dict]:
    keep = {"probe_answered": ("item_key", "purpose", "target", "exposure_key", "choice_text", "outcome", "attempt_index",
                               "prior_exposures", "misconception_candidates", "misconceptions_available"),
            "placement_ended": ("how", "answers", "lab_route", "asked")}
    rows = db.execute(select(TeachingEvent).where(TeachingEvent.kind.in_(keep)).order_by(TeachingEvent.seq)).scalars()
    return [{"kind": e.kind, **{k: e.payload.get(k) for k in keep[e.kind]},
             **({"help_before": len(e.payload["assistance_before"])} if "assistance_before" in e.payload else {})} for e in rows]


def _evidence(db) -> list[list]:
    rows = db.execute(select(LearningEvidence).order_by(LearningEvidence.seq, LearningEvidence.is_primary.desc(),
                                                        LearningEvidence.kc_id)).scalars()
    return [[r.kc_id, r.family_id, r.classification, r.exclusion_reason, r.counted] for r in rows]


def record() -> dict:
    made = {"_comment": "Written by tests/test_teaching_warm_up_replay.py --write. The stored copy is the TA6.5 code's "
                        "(commit b8451bc) and is never rewritten.",
            "bank": tasks.BANK_VERSION, "lab": bank_fingerprint(), "placement": placement.VERSION,
            "questions": questions(), "routes": routes(), "lessons": {name: play(moves) for name, moves in LESSONS.items()}}
    return json.loads(json.dumps(made, default=str))


# ── the checks ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def stored() -> dict:
    return json.loads(STORED.read_text(encoding="utf-8"))


def test_the_stored_record_is_ta65s_and_leaves_no_way_out(stored):
    assert stored["placement"] == "place1"                        # written before place2, by the code of that time
    assert list(stored["questions"]) == ["D1", "D1a", "D2", "D2a", "D3", "D3a", "D4"]
    assert len(stored["routes"]) == 33                            # 6 when D1 is not right, 27 when it is
    assert sum(r.startswith("D1 correct") for r in stored["routes"]) == 27
    ends = {f["lab_route"] for x in stored["lessons"].values() for f in x["facts"] if f["kind"] == "placement_ended"}
    assert ends == set(stored["routes"].values()) | {"basic"}     # every suggestion, and the one for a warm-up ended early
    assert stored["lessons"].keys() == LESSONS.keys()
    assert all(x["game_attempts"] == 0 and not any(e[4] for e in x["evidence"]) for x in stored["lessons"].values())


@pytest.mark.parametrize("task", placement.TASKS)
def test_a_warm_up_question_is_the_one_ta65_asked(stored, task):
    assert json.loads(json.dumps(questions()[task])) == stored["questions"][task]


def test_every_series_of_answers_leads_where_it_did(stored):
    assert routes() == stored["routes"]
    assert (tasks.BANK_VERSION, bank_fingerprint()) == (stored["bank"], stored["lab"])


@pytest.mark.parametrize("name", LESSONS)
def test_a_first_lesson_shows_and_records_what_it_did(stored, name):
    now, was = json.loads(json.dumps(play(LESSONS[name]), default=str)), stored["lessons"][name]
    for i, (a, b) in enumerate(zip(now["steps"], was["steps"], strict=True)):
        assert a == b, f"step {i} ({b['move']})"
    assert now == was


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--write" and Path(sys.argv[2]).resolve() != STORED.resolve():
        Path(sys.argv[2]).write_text(json.dumps(record(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {sys.argv[2]}")
    else:
        print(__doc__)

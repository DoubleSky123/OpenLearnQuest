"""The scripts that call the paid model stop before the first call unless exactly the
most calls they can make were approved (--approve-calls). teaching_eval.py has its own
test (test_teaching_eval.py). No model is called here: a call raises `Called`."""
import importlib.util
import pathlib
import sys

import pytest

from app.models import QuestionPool
from app.services import claude_service, question_pool
from app.services.static_questions import TEMPLATES

BACKEND = pathlib.Path(__file__).resolve().parents[1]
GEN_CHECK = BACKEND.parent / ".claude" / "skills" / "gen-check" / "gen_check.py"


class Called(Exception):
    """A paid call was about to be made."""


def _call(*args, **kwargs):
    raise Called


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def run(monkeypatch):
    def _run(module, *args):
        monkeypatch.setattr(sys, "argv", [module.__name__, *args])
        return module.main()
    return _run


def test_gen_check_waits_for_approval(run, monkeypatch, capsys):
    gc = _load(GEN_CHECK)
    monkeypatch.setattr(gc, "_call_model", _call)
    assert run(gc) == 2                                        # the default is every cell
    most = len(gc.OP_META) * len(gc.AI_TYPES) * gc.MAX_RETRIES
    assert f"--approve-calls {most} " in capsys.readouterr().out
    one = ("--ops", "insertAtHead", "--types", "find_bug")
    assert run(gc, *one, "--approve-calls", str(most)) == 2     # an approval for another run
    assert run(gc, "--targeted", "gaps") == 2
    with pytest.raises(Called):
        run(gc, *one, "--approve-calls", str(gc.MAX_RETRIES))


def test_tutor_sim_waits_for_approval_and_shows_the_context_for_free(run, monkeypatch, capsys):
    ts = _load(BACKEND / "tutor_sim.py")
    monkeypatch.setattr(ts.ta, "chat", _call)
    assert run(ts) == 2
    assert f"--approve-calls {ts.LOOP_MAX * len(ts.SCENARIOS)} " in capsys.readouterr().out
    assert run(ts, "--auto-student", "4") == 2
    assert run(ts, "--show-context") == 0
    with pytest.raises(Called):
        run(ts, "--scenario", "fresh_error1", "--approve-calls", str(ts.LOOP_MAX))


def test_opener_matrix_waits_for_approval(run, monkeypatch, capsys):
    om = _load(BACKEND / "opener_matrix.py")
    monkeypatch.setattr(om, "run", _call)
    one = ("--out", "unused.xlsx", "--ops", "insertAtHead", "--types", "find_bug")
    assert run(om, *one) == 2
    assert f"--approve-calls {om.REPLIES * om.LOOP_MAX} " in capsys.readouterr().out
    with pytest.raises(Called):
        run(om, *one, "--approve-calls", str(om.REPLIES * om.LOOP_MAX))


@pytest.fixture()
def refill(run, monkeypatch, db):
    """refill_pool.py on a throwaway pool, with a model whose answers are never usable:
    (run it with these arguments, the model calls so far)."""
    rp, calls = _load(BACKEND / "refill_pool.py"), []
    monkeypatch.setattr(rp, "SessionLocal", lambda: db)
    monkeypatch.setattr(claude_service, "_call_model", lambda prompt: calls.append(prompt) or "not a question")
    return (lambda *args: run(rp, *args)), calls


def test_refill_pool_waits_for_approval_and_never_deletes_a_good_question(refill, db, capsys):
    go, calls = refill
    good = {f"good{i}": TEMPLATES["removeAtHead"]["pseudocode"] for i in range(4)}
    old = {"old1": ["head = head.next;"], "old2": ["temp = head;", "head = head.next;"]}   # an older template
    for name, steps in {**good, **old}.items():
        db.add(QuestionPool(id=name, operation="removeAtHead", question_type="find_bug", intra_difficulty=2,
                            payload={"pseudocode": steps, "bug_line": 1}, content_hash=name))
    db.commit()

    def pool():
        return {r.id for r in db.query(QuestionPool)}

    scope = ("--ops", "removeAtHead", "--types", "find_bug", "--intra", "2", "--purge")
    assert go(*scope) == 2
    out = capsys.readouterr().out
    assert "1 question(s) to add, 2 outdated" in out      # six rows, but only four count toward the target of 5
    most = question_pool.TRIES_PER_ROW * claude_service.MAX_RETRIES
    assert f"--approve-calls {most} " in out
    assert pool() == {*good, *old} and not calls

    assert go(*scope, "--approve-calls", str(most)) == 1   # the model gives nothing usable
    assert len(calls) == most                              # the number asked for is what a run can really make
    assert pool() == {*good}


def test_refill_pool_counts_the_calls_of_a_targeted_run(refill, capsys):
    go, calls = refill
    scope = ("--misconceptions", "stop-on-target", "--ops", "removeAtPosition", "--types", "find_bug")
    assert go(*scope) == 2 and not calls
    most = 2 * question_pool.TRIES_PER_TARGETED_ROW * claude_service.MAX_RETRIES
    assert f"--approve-calls {most} " in capsys.readouterr().out
    assert go(*scope, "--approve-calls", str(most)) == 1 and len(calls) == most


def test_refill_pool_runs_its_free_modes_without_approval(refill):
    go, calls = refill
    assert go("--tag-existing") == 0 and go("--rehash") == 0 and not calls

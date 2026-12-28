"""ta66_demo.py: the local demo touches only its own databases and accounts, calls no model, and its
click lists lead where the guide says. No server and no PostgreSQL here."""
import json

import pytest

import ta66_demo as demo
from app.config import Settings, settings
from app.services.teaching import lesson_teacher, placement_first, placement_report as report
from app.services.teaching import placement_engine as engine


@pytest.fixture(autouse=True)
def _own_settings(monkeypatch):
    monkeypatch.setattr(settings, "database_url", "postgresql://me:pw@localhost:5432/my_own_database")
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-real")


@pytest.mark.parametrize("group, policy", [("A", "rule"), ("B", "agent_memory")])
@pytest.mark.parametrize("stand_in", [False, True])
def test_a_demo_server_gets_its_own_settings_and_no_key(monkeypatch, group, policy, stand_in):
    env = demo.demo_env(group, stand_in)
    assert "sk-ant-real" not in env.values() and "my_own_database" not in env["DATABASE_URL"]
    monkeypatch.setattr("os.environ", env)
    got = Settings(_env_file=None)
    assert got.database_url.endswith(f"/openlearnquest_demo_{group.lower()}") and got.secret_key != settings.secret_key
    assert (got.tutor_agent_mode, got.tutor_agent_policy, got.tutor_agent_placement, got.tutor_agent_map) == ("on", policy, "first", "open")
    assert got.tutor_agent_path == "on"
    assert got.tutor_agent_model == ("on" if stand_in and group == "B" else "off") and not got.unlock_all_emails
    assert not (got.study_enabled or got.adaptive_lab_enabled or got.adaptive_lab_pilot) and got.authored_only


def test_nothing_is_done_on_another_database(monkeypatch):
    for work in (demo._learners, demo._serve, lambda g: demo._reset(g, [1])):
        with pytest.raises(SystemExit, match="Not the demo database"):
            work("A")
    monkeypatch.setattr(settings, "database_url", "postgresql://me:pw@db.example.com/openlearnquest_demo_a")
    for work in (demo.demo_env, demo._learners):
        with pytest.raises(SystemExit):
            work("A")


def test_a_model_call_is_refused_and_the_stand_in_is_group_bs_planner_only():
    with pytest.raises(RuntimeError, match="calls no model"):
        demo._NoModel("interactive").with_options(timeout=1).messages.create(messages=[])
    with pytest.raises(RuntimeError, match="calls no model"):
        demo._NoModel("planner", stand_in=True).messages.stream()


@pytest.mark.parametrize("asked, planned", [
    ({"allowed_decisions": []}, "sandbox.next_choice"), ({"contract": lesson_teacher.CONTRACT}, "lesson_teacher.stand_in"), ({}, "sandbox.stand_in")])
def test_the_stand_in_answers_each_question_in_its_own_shape(monkeypatch, asked, planned):
    """What comes next is asked about in a message of its own. An answer in the shape of a lesson
    turn would be refused each time, and the demo would show the rules' choice as if it were Mira's."""
    from app.services.teaching import sandbox
    monkeypatch.setattr(demo.time, "sleep", lambda s: None)
    for where, name in ((sandbox, "next_choice"), (lesson_teacher, "stand_in"), (sandbox, "stand_in")):
        monkeypatch.setattr(where, name, lambda _, w=f"{where.__name__.split('.')[-1]}.{name}": {"by": w})
    sent = {"messages": [{"role": "user", "content": json.dumps(asked)}]}
    out = demo._NoModel("planner", stand_in=True)._call(**sent)
    assert json.loads(out.content[0].text) == {"by": planned}


def test_each_learner_has_something_to_do_after_the_questions(capsys):
    demo.clicks()
    assert set(demo.THEN) == set(demo.LEARNERS) and capsys.readouterr().out.count("Then:") == 4


@pytest.mark.parametrize("n, unit, reason, asked", [(1, "front", "need", 2), (2, "front", "mixed", 10), (3, "compose", "all_right", 9)])
def test_the_clicks_lead_to_the_place_the_guide_names(n, unit, reason, asked):
    clicks, log = demo.way_through(demo.LEARNERS[n][2])
    move = engine.next_move(engine.load(), demo_bank(), log)
    at = {"id": "pa_1", "version": placement_first.VERSION, "bank": "pb1", "rules": "pr1", "status": placement_first.ENDED,
          "log": [dict(e, instance=str(i)) for i, e in enumerate(log)], "preferred": None,
          "outcome": engine.outcome(engine.load(), demo_bank(), log, move)}
    s = report.start(report.found([at]))
    assert (s.unit, s.code, len(clicks)) == (unit, reason, asked) and all(c["click"] for c in clicks)


def demo_bank():
    from app.services.teaching import placement_bank
    return placement_bank.items()

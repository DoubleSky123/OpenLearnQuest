"""TA6.5 section 3: which teaching policy a student is taught by is stored once and
stamped on every plan; refresh, resume, restart, another device or a change of the
server's default never moves a student; only the server-side tool does, and it ends
the active plan so no plan changes policy halfway."""
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.models.teaching import LearningEpisode, TeachingAssignment, TeachingEvent, TeachingRun
from app.services.teaching import assign, decisions
from app.services.teaching import orchestrator as orch
from test_teaching_events import _script, agent, answer  # noqa: F401  (agent is a fixture)


def _assignments(db, user_id=None):
    q = select(TeachingAssignment)
    if user_id:
        q = q.where(TeachingAssignment.user_id == user_id)
    return list(db.execute(q).scalars())


def _started(db, run_id):
    return db.execute(select(TeachingEvent).where(TeachingEvent.run_id == run_id,
                                                  TeachingEvent.kind == "run_started")).scalar_one().payload


def test_the_first_plan_stores_the_configured_policy_and_stamps_it(agent, monkeypatch):
    _script(monkeypatch, "lab:tail")
    agent.open_run()
    rows = _assignments(agent.db, agent.alice.id)
    assert len(rows) == 1
    a = rows[0]
    assert (a.policy, a.source, a.module_id, a.scope) == ("rule", "config", "singly", "agent_practice")
    assert a.policy_version == decisions.POLICY_VERSION and a.detail["history"][0]["source"] == "config"
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    assert (run.assigned_policy, run.policy_version) == ("rule", decisions.POLICY_VERSION)
    assert _started(agent.db, run.id)["assignment"]["id"] == a.id


def test_a_change_of_default_never_moves_a_student(agent, monkeypatch):
    _script(monkeypatch, "lab:tail")
    agent.open_run()
    first = agent.view["run_id"]
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    monkeypatch.setattr(settings, "tutor_agent_model", "off")       # nothing here may call a model
    agent.open_run()                                                # refresh / another device: the same plan
    assert agent.view["run_id"] == first
    agent.open_run(restart=True)                                    # a new plan: still the stored policy
    second = agent.db.get(TeachingRun, agent.view["run_id"])
    assert second.id != first and second.assigned_policy == "rule"
    assert [a.policy for a in _assignments(agent.db, agent.alice.id)] == ["rule"]
    agent.current["user"] = agent.bob                               # a student who arrives now gets the new default
    agent.open_run()
    assert agent.db.get(TeachingRun, agent.view["run_id"]).assigned_policy == "agent_memory"
    assert [a.policy for a in _assignments(agent.db, agent.bob.id)] == ["agent_memory"]


@pytest.mark.parametrize("field", ["policy", "assigned_policy", "group", "arm"])
def test_a_browser_cannot_name_its_own_group(agent, monkeypatch, field):
    _script(monkeypatch, "lab:tail")
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), field: "agent_memory"})
    assert r.status_code == 422
    assert _assignments(agent.db) == []


def test_two_first_plans_at_once_store_one_assignment(agent, monkeypatch):
    """The loser of the race (the unique key) reads the winner's row; the rest of its
    request is kept (a savepoint)."""
    db = agent.db
    real = assign.current
    calls = {"n": 0}

    def late(db_, user_id, module_id, scope):
        calls["n"] += 1
        if calls["n"] == 1:                         # the other tab stores its row just after we looked
            db_.add(TeachingAssignment(id="tas_" + "0" * 24, user_id=user_id, module_id=module_id, scope=scope,
                                       policy="agent", policy_version="other", source="config",
                                       detail={"history": []}))
            db_.commit()
            return None
        return real(db_, user_id, module_id, scope)

    monkeypatch.setattr(assign, "current", late)
    row = assign.resolve(db, agent.alice.id, "singly", "agent_practice")
    assert row.id == "tas_" + "0" * 24 and row.policy == "agent"
    assert len(_assignments(db, agent.alice.id)) == 1


def test_an_unknown_stored_policy_is_never_taught_by_a_guess(agent):
    agent.db.add(TeachingAssignment(id="tas_" + "1" * 24, user_id=agent.alice.id, module_id="singly",
                                    scope="agent_practice", policy="gpt", policy_version="x", source="tool",
                                    detail={"history": []}))
    agent.db.commit()
    with pytest.raises(assign.AssignmentError):
        assign.resolve(agent.db, agent.alice.id, "singly", "agent_practice")


def test_the_tool_moves_a_student_and_ends_the_plan_halfway(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False))                 # an episode opens on the item on screen
    run_id = agent.view["run_id"]
    out = orch.reassign(agent.db, agent.alice.id, "agent_memory", by="test", reason="synthetic account")
    assert out == {"policy": "agent_memory", "previous": "rule", "ended_run": run_id}
    old = agent.db.get(TeachingRun, run_id)
    assert old.status == "ended" and old.assigned_policy == "rule"          # the old plan keeps its policy
    ended = agent.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == run_id,
                                                         TeachingEvent.kind == "run_ended")).scalar_one()
    assert ended.payload["reason"] == "reassigned"
    closed = agent.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == run_id,
                                                          TeachingEvent.kind == "item_closed")).scalars().all()
    assert [c.payload["how"] for c in closed] == ["skipped"]
    ep = agent.db.execute(select(LearningEpisode).where(LearningEpisode.run_id == run_id)).scalar_one()
    assert ep.status == "interrupted"
    a = _assignments(agent.db, agent.alice.id)[0]
    assert (a.policy, a.source) == ("agent_memory", "tool")
    assert [h["policy"] for h in a.detail["history"]] == ["rule", "agent_memory"]
    assert a.detail["history"][-1]["from"] == "rule" and a.detail["history"][-1]["by"] == "test"
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    agent.open_run()                                               # the next plan is taught by the new policy
    assert agent.view["run_id"] != run_id
    assert agent.db.get(TeachingRun, agent.view["run_id"]).assigned_policy == "agent_memory"


def test_the_tool_refuses_without_who_and_why_and_unknown_policies(agent):
    with pytest.raises(assign.AssignmentError):
        orch.reassign(agent.db, agent.alice.id, "agent", by="", reason="x")
    with pytest.raises(assign.AssignmentError):
        orch.reassign(agent.db, agent.alice.id, "gpt", by="t", reason="x")
    assert _assignments(agent.db) == []


def test_the_tool_command_is_a_dry_run_until_apply(agent, monkeypatch, capsys):
    import teaching_tool
    _script(monkeypatch, "lab:tail")
    agent.open_run()
    assert teaching_tool.assign_cmd(agent.db, "alice@example.com", "agent", "t", "why", apply=False) == 0
    assert "Dry run" in capsys.readouterr().out
    assert _assignments(agent.db, agent.alice.id)[0].policy == "rule"
    assert agent.db.get(TeachingRun, agent.view["run_id"]).status == "active"
    assert teaching_tool.assign_cmd(agent.db, "alice@example.com", "agent", "t", "why", apply=True) == 0
    assert _assignments(agent.db, agent.alice.id)[0].policy == "agent"
    assert agent.db.get(TeachingRun, agent.view["run_id"]).status == "ended"
    n = agent.db.execute(select(func.count()).select_from(TeachingAssignment)).scalar()
    assert n == 1


def test_an_assignment_race_loser_keeps_its_request(agent, monkeypatch):
    """A flush that fails on the unique key inside the savepoint leaves the session usable."""
    db = agent.db
    db.add(TeachingAssignment(id="tas_" + "2" * 24, user_id=agent.alice.id, module_id="singly",
                              scope="agent_practice", policy="rule", policy_version="p", source="config",
                              detail={"history": []}))
    db.commit()
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(TeachingAssignment(id="tas_" + "3" * 24, user_id=agent.alice.id, module_id="singly",
                                      scope="agent_practice", policy="agent", policy_version="p", source="config",
                                      detail={"history": []}))
            db.flush()
    assert [a.id for a in _assignments(db, agent.alice.id)] == ["tas_" + "2" * 24]

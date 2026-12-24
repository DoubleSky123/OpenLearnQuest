"""TA6.5 sections 5 and 7: what the planner may read, and when it may be asked.

`agent` (the ablation without memory): with the same current facts and the same
permitted pool, the whole serialized input the model receives and the order of its
cards are identical whatever the student did in earlier runs. `agent_memory` does
read earlier runs (the contrast shows the test can tell).

The budget and the student's rate are checked BEFORE asking: over either, the rule
decides inside the request (no 202, no call) and the record says why. Shadow
decisions count toward both.
"""
import copy
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import TeachingDecision, TeachingEvent
from app.services.teaching import candidates as C
from app.services.teaching import decisions, runtime

from test_teaching_events import _script, agent  # noqa: F401  (agent is a fixture)
from test_teaching_planner import FakeModel, NoClose, move, rows, tail_started, tutor  # noqa: F401
from test_teaching_policy import item, pick

POOL = C.between(C.Snapshot())          # one permitted pool for every student below


@pytest.fixture()
def same_pool(monkeypatch):
    monkeypatch.setattr(C, "between", lambda snap: copy.deepcopy(POOL))


def _old_history(s, monkeypatch):
    """A first run: a wrong pick tagged with a misconception, then the right one (an
    episode, a closed item, a misconception state)."""
    tail_started(s, monkeypatch)
    move(s, "submit", pick(s, "curr"))
    move(s, "submit", pick(s, "head"))


def _two_decisions(s, monkeypatch, restart=False):
    """A new plan: the first item asked for, then one wrong pick on it. Returns the
    two raw inputs the model received and the decisions' card order."""
    n = len(s.fake.calls)
    s.open_run(restart=restart)
    move(s, "start")
    assert item(s.view) == "lab:tail"
    move(s, "submit", pick(s, "curr"))
    calls = s.fake.calls[n:]
    assert [c["input"]["kind"] for c in calls[-2:]] == ["between", "in_item"]
    run_rows = rows(s)
    return [c["raw"] for c in calls[-2:]], [[c["id"] for c in r.candidates] for r in run_rows[-2:]]


def _as(s, user, policy, monkeypatch):
    s.current["user"] = user
    s.view = {}
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)


def test_agent_reads_only_this_run_whatever_came_before(tutor, monkeypatch, same_pool):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    _as(tutor, tutor.alice, "agent", monkeypatch)
    _old_history(tutor, monkeypatch)
    old = tutor.db.execute(select(TeachingEvent).where(TeachingEvent.user_id == tutor.alice.id,
                                                       TeachingEvent.kind == "answer_graded")).scalars().all()
    assert any(e.payload.get("misconception_candidates") for e in old)        # the old run did leave history
    with_history = _two_decisions(tutor, monkeypatch, restart=True)
    _as(tutor, tutor.bob, "agent", monkeypatch)
    without = _two_decisions(tutor, monkeypatch)
    assert with_history[0] == without[0]           # the complete serialized input, byte for byte
    assert with_history[1] == without[1]           # and the card order


def test_agent_memory_does_read_earlier_runs(tutor, monkeypatch, same_pool):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    _as(tutor, tutor.alice, "agent_memory", monkeypatch)
    _old_history(tutor, monkeypatch)
    with_history = _two_decisions(tutor, monkeypatch, restart=True)
    _as(tutor, tutor.bob, "agent_memory", monkeypatch)
    without = _two_decisions(tutor, monkeypatch)
    assert with_history[0] != without[0]


def test_over_the_budget_the_rule_decides_without_asking(tutor, monkeypatch):
    monkeypatch.setattr(decisions, "MAX_DECISIONS", 1)
    tail_started(tutor, monkeypatch)                     # the first item: the one decision of the budget
    assert len(tutor.fake.calls) == 1
    code, body = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 200 and "pending" not in body          # decided inside the request: no wait
    assert len(tutor.fake.calls) == 1                     # and no call
    row = rows(tutor)[-1]
    assert (row.kind, row.status, row.executor, row.fallback_reason) == ("in_item", "executed", "rule", "budget")
    assert row.input is None
    fb = tutor.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "fallback_used",
                                                      TeachingEvent.decision_id == row.id)).scalar_one()
    assert fb.payload["reason"] == "budget"
    assert decisions.says("budget").startswith("this plan's model calls were used up")


def test_over_the_students_rate_the_rule_decides_until_a_minute_has_passed(tutor, monkeypatch):
    monkeypatch.setattr(decisions, "RATE_PER_MIN", 1)
    tail_started(tutor, monkeypatch)
    assert len(tutor.fake.calls) == 1
    code, _ = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 200 and len(tutor.fake.calls) == 1
    assert rows(tutor)[-1].fallback_reason == "rate_limited"
    later = datetime.utcnow() + timedelta(seconds=61)
    monkeypatch.setattr(runtime, "now", lambda: later)
    code, _ = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 202 and len(tutor.fake.calls) == 2      # a minute later the model is asked again


def test_shadow_decisions_count_toward_the_budget(agent, monkeypatch):
    calls = []
    fake = FakeModel()
    fake.create_orig = fake.create

    def create(**kw):
        calls.append(kw)
        return fake.create_orig(**kw)
    fake.create = create
    monkeypatch.setattr(decisions, "open_session", lambda: NoClose(agent.db))
    monkeypatch.setattr(decisions, "make_client", lambda: fake)
    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    monkeypatch.setattr(decisions, "MAX_DECISIONS", 2)
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    agent.open_run()
    agent.act("start")
    for _ in range(3):
        agent.act("submit", pick(agent, "curr"))
    run_id = agent.view["run_id"]
    shadow = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == run_id,
                                                             TeachingDecision.mode == "shadow")).scalars().all()
    assert len(shadow) == 2 == decisions.used(agent.db, run_id)     # the third was never asked
    ran = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == run_id,
                                                          TeachingDecision.mode == "on")).scalars().all()
    assert ran and all(r.executor == "rule" for r in ran)           # the rule taught throughout

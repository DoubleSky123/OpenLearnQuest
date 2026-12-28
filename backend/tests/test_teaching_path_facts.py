"""Small things under Phases E-H: a fact keeps its number while a next step is decided, a request
is judged once, at its end, and the server does not start with a rule file or a question bank that
is not sound."""
import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import LearnerProfile, TeachingEvent
from app.services.teaching import assessment, catalog, events, next_rules, runtime, unit_bank
from app.services.teaching.contracts import DEFAULT_SCOPE

from path_walk import reads_the_record, switch_on
from placement_walk import LEARNERS, facts, place, walk
from test_teaching_events import agent  # noqa: F401  (fixture)
from test_teaching_planner import tutor  # noqa: F401  (fixture)


def test_a_fact_written_but_not_sent_yet_keeps_its_number(agent):
    """The app's sessions do not flush on their own: taking the profile's row again must not
    hand out the number of a fact that is still only in memory."""
    s = agent
    p = events.lock_profile(s.db, s.alice.id, "singly", DEFAULT_SCOPE)
    with s.db.no_autoflush:
        before = p.last_seq
        p.last_seq = before + 1                                                  # as append() does
        again = events.lock_profile(s.db, s.alice.id, "singly", DEFAULT_SCOPE)
        assert again.last_seq == before + 1
    s.db.rollback()
    assert s.db.query(TeachingEvent).filter_by(user_id=s.alice.id).count() == 0


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
@pytest.mark.parametrize("learner", sorted(LEARNERS))
def test_the_request_that_ends_a_starting_point_is_judged_once_at_its_end(tutor, monkeypatch, policy, learner):
    """What the map suggests is decided in that same request: the judgement is as of its last
    fact, and folding the facts again finds the same judgements."""
    s = tutor
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    s.fake.answer = reads_the_record
    place(s)
    walk(s, LEARNERS[learner])
    s.db.expire_all()
    ended = facts(s, "placement_ended")[-1]
    of_it = [e for e in facts(s) if e.request_id == ended.request_id]
    real = [e.seq for e in of_it if e.kind != "assessment_recorded"]
    assert all(e.payload["as_of_seq"] == real[-1] for e in of_it if e.kind == "assessment_recorded")
    decided = any(e.kind in ("decision_requested", "path_decided") for e in of_it)
    assert decided == (learner != "skips everything")                 # nothing answered: nothing to suggest from
    p = s.db.execute(select(LearnerProfile).where(LearnerProfile.user_id == s.alice.id)).scalar_one()
    judged = assessment.check(s.db, p)
    assert judged["state_equal"] and judged["records_equal"], judged


@pytest.mark.parametrize("module,name", [(unit_bank, "unit_bank"), (next_rules, "next_rules")])
def test_an_unsound_file_stops_the_server_only_while_the_path_is_on(monkeypatch, module, name):
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    assert runtime.path_on()
    catalog.startup_check()

    def broken():
        raise ValueError(f"{name} is not sound")
    monkeypatch.setattr(module, "check", broken)
    with pytest.raises(Exception, match="not sound"):
        catalog.startup_check()
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    catalog.startup_check()

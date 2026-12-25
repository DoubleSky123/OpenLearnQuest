"""clear_user_data.py clears one user's test data, the Tutor Agent's records
included, and nobody else's. Runs on the throwaway SQLite database only."""
import uuid
from datetime import datetime

import pytest
from sqlalchemy import func, select

import clear_user_data
from app.models import GameSession, Mistake, QuestionAttempt, User
from app.models.teaching import (LearnerProfile, LearningEpisode, LearningEvidence, MasteryAssessment,
                                 TeachingAssignment, TeachingDecision, TeachingEvent, TeachingInstance,
                                 TeachingRequest, TeachingRun)


@pytest.mark.parametrize("argv", [
    [], ["--apply"], ["--email", "  ", "--apply"], ["--email", "tester@example.com", "--app"],
])
def test_cli_rejects_invalid_arguments_before_opening_db(monkeypatch, argv):
    monkeypatch.setattr(clear_user_data, "SessionLocal", lambda: pytest.fail("unexpected DB access"))
    with pytest.raises(SystemExit) as exc:
        clear_user_data.main(argv)
    assert exc.value.code == 2


@pytest.mark.parametrize("apply", [False, True])
def test_cli_previews_unless_explicitly_applied(db, monkeypatch, apply):
    db.add_all([User(email="other@example.com", username="other", password_hash="x", xp=40),
                User(email="tester@example.com", username="tester", password_hash="x", xp=300)])
    db.commit()
    monkeypatch.setattr(clear_user_data, "SessionLocal", lambda: db)
    argv = ["--email", "tester@example.com"]
    clear_user_data.main(argv + (["--apply"] if apply else []))
    assert dict(db.query(User.username, User.xp).all()) == {"other": 40, "tester": 0 if apply else 300}


def _seed(db, user):
    gs = GameSession(user_id=user.id, module_id="singly", mode="stress-free")
    db.add(gs)
    db.flush()
    db.add(QuestionAttempt(session_id=gs.id, question_id=str(uuid.uuid4()), difficulty=1, passed=True))
    db.add(Mistake(user_id=user.id, question_id="q", source="agentic", title="t", your_answer=["x"],
                   correct_answer=[], explanation=""))
    run = TeachingRun(id="tr_" + uuid.uuid4().hex[:24], user_id=user.id, module_id="singly", scope="agent_practice",
                      assigned_policy="rule", revision=1, screen="task", state={}, status="active", active_slot="1",
                      course_session_id=gs.id)
    db.add(run)
    db.add(TeachingAssignment(id="tas_" + uuid.uuid4().hex[:24], user_id=user.id, module_id="singly",
                              scope="agent_practice", policy="rule", policy_version="p", source="config",
                              detail={"history": []}))
    db.flush()
    db.add(TeachingDecision(id="td_" + uuid.uuid4().hex[:24], user_id=user.id, module_id="singly",
                            scope="agent_practice", run_id=run.id, trigger="start", kind="between", mode="on",
                            policy="rule", executor="rule", status="executed", base_revision=0, as_of_seq=0,
                            candidates=[], rule_proposal={}, versions={}))
    inst = TeachingInstance(id="ti_" + uuid.uuid4().hex[:24], run_id=run.id, user_id=user.id, item_key="lab:tail",
                            exposure_key="lab:tail", bank_version="tb1", public_payload={}, private_grading={},
                            purpose="practice", status="issued")
    db.add(inst)
    event_id = "te_" + uuid.uuid4().hex[:24]
    db.add(TeachingEvent(id=event_id, user_id=user.id, module_id="singly",
                         scope="agent_practice", run_id=run.id, seq=1, revision=1, ordinal=0, kind="item_issued",
                         payload={}, instance_id=inst.id))
    db.flush()
    db.add(LearningEvidence(id="le_" + uuid.uuid4().hex[:24], event_id=event_id, user_id=user.id, module_id="singly",
                            scope="agent_practice", seq=1, kc_id="KC07", target_id="pick", direction=1,
                            classification="independent_correct", is_primary=True, eligible=True,
                            source_version="proj1/v1"))
    db.add(LearningEpisode(id="ep_" + uuid.uuid4().hex[:24], user_id=user.id, module_id="singly",
                           scope="agent_practice", run_id=run.id, instance_id=inst.id, item_key="lab:tail",
                           status="open", recurred=False, opened_seq=1, trigger={}, hypotheses=[],
                           observations=[], followups=[], summary="", source_version="mem1/proj1/v1"))
    judged = "te_" + uuid.uuid4().hex[:24]
    db.add(TeachingEvent(id=judged, user_id=user.id, module_id="singly", scope="agent_practice", run_id=run.id,
                         seq=2, revision=1, ordinal=1, kind="assessment_recorded", payload={}))
    db.flush()
    db.add(MasteryAssessment(id="ma_" + uuid.uuid4().hex[:24], event_id=judged, user_id=user.id, module_id="singly",
                             scope="agent_practice", kc_id="KC03", kind="skill", as_of_seq=1, recorded_seq=2,
                             assessed_at=datetime.utcnow(), candidate_ids=[], accepted_ids=[], counter_ids=[],
                             excluded=[], missing_requirements=[], result="learning", rubric_version="v1",
                             validator_version="asm1", source_version="proj2/v1", trigger="facts"))
    db.add(TeachingRequest(user_id=user.id, scope="agent_practice", run_id=run.id, request_id=str(uuid.uuid4()),
                           digest="d", accepted_revision=1, response={}))
    db.add(LearnerProfile(user_id=user.id, module_id="singly", scope="agent_practice", last_seq=2))
    db.commit()


def test_clear_removes_one_users_data_and_keeps_everyone_elses(db):
    me = User(email="me@example.com", username="me", password_hash="x", xp=300)
    other = User(email="other@example.com", username="other", password_hash="x", xp=40)
    db.add_all([me, other])
    db.commit()
    _seed(db, me)
    _seed(db, other)
    before_other = clear_user_data.counts(db, other.id)
    assert all(n >= 1 for k, n in clear_user_data.counts(db, me.id).items()
               if k in ("GameSession", "QuestionAttempt", "Mistake", "TeachingRun", "TeachingInstance",
                        "TeachingEvent", "TeachingRequest", "LearnerProfile", "LearningEvidence",
                        "LearningEpisode", "MasteryAssessment", "TeachingAssignment", "TeachingDecision"))
    clear_user_data.clear(db, me.id)
    assert set(clear_user_data.counts(db, me.id).values()) == {0}
    assert clear_user_data.counts(db, other.id) == before_other
    assert db.get(User, me.id).xp == 0 and db.get(User, other.id).xp == 40
    assert db.execute(select(func.count()).select_from(TeachingRun)).scalar() == 1

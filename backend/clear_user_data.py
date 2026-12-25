"""Clear all test data for one user (by email). Dry run unless --apply.

`clear(db, uid)` is what the script runs; tests/test_clear_user_data.py runs it on
a throwaway database. Never point this at a real student's account.
"""
import argparse

from app.database import SessionLocal
from app.models.user import User
from app.models.mastery import Mastery
from app.models.concept_mastery import ConceptMastery
from app.models.game_session import GameSession
from app.models.question_attempt import QuestionAttempt
from app.models.emotion_log import EmotionLog
from app.models.mistake import Mistake
from app.models.tutor_turn import TutorTurn
from app.models.misconception import MisconceptionEvent, MisconceptionState, ServedItem
from app.models.npc import NpcCase, NpcEvent
from app.models.teaching import (LearnerProfile, LearningEpisode, LearningEvidence, MasteryAssessment,
                                 TeachingAssignment, TeachingDecision, TeachingEvent, TeachingInstance,
                                 TeachingRequest, TeachingRun)


def counts(db, uid: str) -> dict[str, int]:
    sids = [s.id for s in db.query(GameSession.id).filter(GameSession.user_id == uid)]
    return {
        "GameSession": len(sids),
        "QuestionAttempt": db.query(QuestionAttempt).filter(QuestionAttempt.session_id.in_(sids)).count() if sids else 0,
        "Mastery": db.query(Mastery).filter(Mastery.user_id == uid).count(),
        "ConceptMastery": db.query(ConceptMastery).filter(ConceptMastery.user_id == uid).count(),
        "EmotionLog": db.query(EmotionLog).filter(EmotionLog.user_id == uid).count(),
        "Mistake": db.query(Mistake).filter(Mistake.user_id == uid).count(),
        "TutorTurn": db.query(TutorTurn).filter(TutorTurn.user_id == uid).count(),
        "MisconceptionState": db.query(MisconceptionState).filter(MisconceptionState.user_id == uid).count(),
        "MisconceptionEvent": db.query(MisconceptionEvent).filter(MisconceptionEvent.user_id == uid).count(),
        "ServedItem": db.query(ServedItem).filter(ServedItem.user_id == uid).count(),
        "NpcCase": db.query(NpcCase).filter(NpcCase.user_id == uid).count(),
        "NpcEvent": db.query(NpcEvent).filter(NpcEvent.user_id == uid).count(),
        "LearningEvidence": db.query(LearningEvidence).filter(LearningEvidence.user_id == uid).count(),
        "LearningEpisode": db.query(LearningEpisode).filter(LearningEpisode.user_id == uid).count(),
        "MasteryAssessment": db.query(MasteryAssessment).filter(MasteryAssessment.user_id == uid).count(),
        "TeachingRun": db.query(TeachingRun).filter(TeachingRun.user_id == uid).count(),
        "TeachingDecision": db.query(TeachingDecision).filter(TeachingDecision.user_id == uid).count(),
        "TeachingAssignment": db.query(TeachingAssignment).filter(TeachingAssignment.user_id == uid).count(),
        "TeachingInstance": db.query(TeachingInstance).filter(TeachingInstance.user_id == uid).count(),
        "TeachingEvent": db.query(TeachingEvent).filter(TeachingEvent.user_id == uid).count(),
        "TeachingRequest": db.query(TeachingRequest).filter(TeachingRequest.user_id == uid).count(),
        "LearnerProfile": db.query(LearnerProfile).filter(LearnerProfile.user_id == uid).count(),
    }


def clear(db, uid: str) -> None:
    """Delete in FK-safe order (children before parents) and reset XP. Tutor
    conversations are kept on purpose (memory belongs to the user); their
    telemetry is test noise."""
    sids = [s.id for s in db.query(GameSession.id).filter(GameSession.user_id == uid)]
    db.query(TutorTurn).filter(TutorTurn.user_id == uid).delete(synchronize_session=False)
    # misconception diagnosis: a fresh account starts with no evidence
    db.query(MisconceptionEvent).filter(MisconceptionEvent.user_id == uid).delete(synchronize_session=False)
    db.query(MisconceptionState).filter(MisconceptionState.user_id == uid).delete(synchronize_session=False)
    db.query(ServedItem).filter(ServedItem.user_id == uid).delete(synchronize_session=False)
    db.query(NpcEvent).filter(NpcEvent.user_id == uid).delete(synchronize_session=False)
    db.query(NpcCase).filter(NpcCase.user_id == uid).delete(synchronize_session=False)
    # the Tutor Agent's own records (facts, receipts and items before their runs)
    db.query(LearningEvidence).filter(LearningEvidence.user_id == uid).delete(synchronize_session=False)
    db.query(LearningEpisode).filter(LearningEpisode.user_id == uid).delete(synchronize_session=False)
    db.query(MasteryAssessment).filter(MasteryAssessment.user_id == uid).delete(synchronize_session=False)
    db.query(TeachingEvent).filter(TeachingEvent.user_id == uid).delete(synchronize_session=False)
    db.query(TeachingRequest).filter(TeachingRequest.user_id == uid).delete(synchronize_session=False)
    db.query(TeachingInstance).filter(TeachingInstance.user_id == uid).delete(synchronize_session=False)
    db.query(TeachingDecision).filter(TeachingDecision.user_id == uid).delete(synchronize_session=False)
    db.query(TeachingRun).filter(TeachingRun.user_id == uid).delete(synchronize_session=False)
    # which teaching policy the account was given: a cleared account is assigned again
    db.query(TeachingAssignment).filter(TeachingAssignment.user_id == uid).delete(synchronize_session=False)
    db.query(LearnerProfile).filter(LearnerProfile.user_id == uid).delete(synchronize_session=False)
    if sids:
        db.query(QuestionAttempt).filter(QuestionAttempt.session_id.in_(sids)).delete(synchronize_session=False)
        db.query(EmotionLog).filter(EmotionLog.session_id.in_(sids)).delete(synchronize_session=False)
    db.query(EmotionLog).filter(EmotionLog.user_id == uid).delete(synchronize_session=False)
    db.query(GameSession).filter(GameSession.user_id == uid).delete(synchronize_session=False)
    db.query(Mastery).filter(Mastery.user_id == uid).delete(synchronize_session=False)
    db.query(ConceptMastery).filter(ConceptMastery.user_id == uid).delete(synchronize_session=False)
    db.query(Mistake).filter(Mistake.user_id == uid).delete(synchronize_session=False)
    user = db.get(User, uid)
    if user is not None:
        user.xp = 0
    db.commit()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--email", required=True, help="Exact email of the test account")
    parser.add_argument("--apply", action="store_true", help="Delete the listed data and reset XP")
    args = parser.parse_args(argv)
    email = args.email.strip()
    if not email:
        parser.error("--email cannot be empty")

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one_or_none()
        if not user:
            raise SystemExit("No user found for the supplied email.")
        print(f"User: id={user.id}, username={user.username}, xp={user.xp}")
        for name, n in counts(db, user.id).items():
            print(f"  {name + ':':20} {n}")
        if not args.apply:
            print("\nDry run — pass --apply to actually delete.")
            return
        clear(db, user.id)
        print("\nDone. All test data cleared, XP reset to 0.")
    finally:
        db.close()


if __name__ == "__main__":
    main()

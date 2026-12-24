import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..database import get_db
from ..schemas.progress import XPUpdate, MistakeCreate, MistakeOut, SessionCreate, SessionOut, AttemptCreate
from ..models.user import User
from ..models.game_session import GameSession
from ..models.question_attempt import QuestionAttempt
from ..models.mistake import Mistake
from ..dependencies import get_current_user
from ..services import misconception_model
from ..services.teaching import course as lessons
from ..services.teaching.contracts import is_agent_instance
from datetime import datetime

router = APIRouter(prefix="/api/progress", tags=["progress"])


def _refuse_lesson(sess) -> None:
    """A lesson with Mira, or a Stress-Free session the lessons replace while the Tutor
    Agent is open, is recorded by /api/teaching only (TA6.5 B5)."""
    reason = lessons.legacy_refusal(sess)
    if reason:
        raise HTTPException(status_code=409, detail=reason)


def _refuse_agent_item(question_id: str) -> None:
    """A Tutor Agent item (`ti_` id) is recorded by /api/teaching only, never also
    in the mistake book or as a course attempt."""
    if is_agent_instance(question_id):
        raise HTTPException(status_code=422, detail="This exercise belongs to the tutor agent and is recorded there.")


# XP
@router.get("/xp")
def get_xp(current_user: User = Depends(get_current_user)):
    return {"xp": current_user.xp}


@router.post("/xp")
def add_xp(body: XPUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    current_user.xp += body.amount
    db.commit()
    return {"xp": current_user.xp}


# Sessions
@router.post("/sessions", response_model=SessionOut)
def create_session(body: SessionCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if lessons.replaces(body.module_id, body.mode):
        raise HTTPException(status_code=409, detail=lessons.LESSON_ONLY)
    session = GameSession(user_id=current_user.id, module_id=body.module_id, mode=body.mode)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


class SessionCompleteBody(BaseModel):
    lives_remaining: int | None = None
    game_mode_detail: str | None = None   # 'practice-comp' | 'challenge-comp'


@router.patch("/sessions/{session_id}/complete", response_model=SessionOut)
def complete_session(
    session_id: str,
    body: SessionCompleteBody | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = db.query(GameSession).filter(
        GameSession.id == session_id,
        GameSession.user_id == current_user.id,
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _refuse_lesson(session)
    if body and body.game_mode_detail == lessons.DETAIL:
        raise HTTPException(status_code=422, detail="Only the tutor agent marks a session as a lesson.")
    session.completed_at = datetime.utcnow()
    if body:
        if body.lives_remaining is not None:
            session.lives_remaining = body.lives_remaining
        if body.game_mode_detail:
            session.game_mode_detail = body.game_mode_detail
    db.commit()
    db.refresh(session)
    return session


# Question Attempts
@router.post("/sessions/{session_id}/attempts")
def record_attempt(
    session_id: str,
    body: AttemptCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _refuse_agent_item(body.question_id)
    session = db.query(GameSession).filter(GameSession.id == session_id, GameSession.user_id == current_user.id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _refuse_lesson(session)
    # one attempt per (session, question) (uq_question_attempts_session_question):
    # a repeat is acknowledged, not stored twice, and earns no XP twice
    attempt = QuestionAttempt(session_id=session_id, **body.model_dump())
    db.add(attempt)
    if body.passed and body.xp_gained > 0:
        current_user.xp += body.xp_gained
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return {"ok": True, "xp": current_user.xp}


# Mistakes
@router.get("/mistakes", response_model=list[MistakeOut])
def get_mistakes(
    source: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Mistake).filter(Mistake.user_id == current_user.id)
    if source:
        q = q.filter(Mistake.source == source)
    return q.order_by(Mistake.created_at.desc()).all()


@router.post("/mistakes", response_model=MistakeOut)
def add_mistake(body: MistakeCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _refuse_agent_item(body.question_id)
    mistake = Mistake(user_id=current_user.id, **body.model_dump(exclude={"pick_line", "pick_option"}))
    db.add(mistake)
    db.commit()
    db.refresh(mistake)
    if body.source == "agentic":
        # misconception evidence: tagged server-side from the served item (never
        # from the client); a no-op when MISCONCEPTION_MODE is off
        line, option = body.pick_line, body.pick_option
        if line is None:
            line, option = misconception_model.parse_pick(body.your_answer)
        misconception_model.record_pick(db, current_user.id, body.question_id, line=line, option=option,
                                        assembly=body.your_answer if line is None else None)
    return mistake


@router.delete("/mistakes")
def clear_mistakes(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    db.query(Mistake).filter(Mistake.user_id == current_user.id).delete()
    db.commit()
    return {"ok": True}


# Stats
@router.get("/stats")
def get_stats(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    total_attempts = (
        db.query(QuestionAttempt)
        .join(GameSession)
        .filter(GameSession.user_id == current_user.id)
        .count()
    )
    passed_attempts = (
        db.query(QuestionAttempt)
        .join(GameSession)
        .filter(GameSession.user_id == current_user.id, QuestionAttempt.passed == True)
        .count()
    )
    total_mistakes = db.query(Mistake).filter(Mistake.user_id == current_user.id).count()
    sessions_by_mode = (
        db.query(GameSession.mode, GameSession.module_id)
        .filter(GameSession.user_id == current_user.id, GameSession.completed_at.isnot(None))
        .all()
    )
    return {
        "xp": current_user.xp,
        "total_attempts": total_attempts,
        "passed_attempts": passed_attempts,
        "accuracy": round(passed_attempts / total_attempts * 100) if total_attempts else 0,
        "total_mistakes": total_mistakes,
        "completed_sessions": len(sessions_by_mode),
    }


# ── Leaderboard — one row per completed question_attempt in competitive sessions ──

class LeaderboardEntry(BaseModel):
    id: str
    question_id: str     # used as the display title
    module_id: str
    game_mode_detail: str
    difficulty: int
    time_seconds: float
    lives_after: int | None
    error_count: int
    xp_gained: int
    completed_at: datetime


@router.get("/leaderboard", response_model=list[LeaderboardEntry])
def get_leaderboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(
            QuestionAttempt.id,
            QuestionAttempt.question_id,
            QuestionAttempt.difficulty,
            QuestionAttempt.time_spent_ms,
            QuestionAttempt.error_count,
            QuestionAttempt.xp_gained,
            QuestionAttempt.lives_after,
            QuestionAttempt.completed_at,
            GameSession.module_id,
            GameSession.game_mode_detail,
        )
        .join(GameSession, GameSession.id == QuestionAttempt.session_id)
        .filter(
            GameSession.user_id == current_user.id,
            GameSession.game_mode_detail.in_(["practice-comp", "challenge-comp"]),
            QuestionAttempt.passed == True,
        )
        .order_by(QuestionAttempt.completed_at.desc())
        .all()
    )

    return [
        LeaderboardEntry(
            id=r.id,
            question_id=r.question_id,
            module_id=r.module_id,
            game_mode_detail=r.game_mode_detail,
            difficulty=r.difficulty,
            time_seconds=round(r.time_spent_ms / 1000, 1),
            lives_after=r.lives_after,
            error_count=r.error_count,
            xp_gained=r.xp_gained,
            completed_at=r.completed_at,
        )
        for r in rows
    ]

"""
Game Master API — AI-driven adaptive question generation.

POST /api/gm/session/start    — start session, get first question
POST /api/gm/session/next     — record result, get next question

While the Tutor Agent is open, its lessons are Stress-Free practice on singly linked
lists (TA6.5 B5): starting such a session here, or touching one (record, next,
prefetch, level-up), is 409; a lesson's own session is 409 whatever the switches say.
GET  /api/gm/mastery          — current user's mastery profile
POST /api/gm/test-generation  — Sprint-1 quality test
GET  /api/gm/operations       — list all supported operations
"""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..dependencies import get_current_user
from .admin import require_admin
from ..models.user import User
from ..services.claude_service import run_generation_test, OP_META
from ..services import game_master as gm
from ..services import study
from ..services import tutor_memory
from ..services.teaching import course as lessons

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/gm", tags=["game_master"])

GENERIC_ERROR = "Something went wrong — please try again in a moment."
STUDY_STEP_FIRST = "Please finish the step on the home screen first (the study consent or a short test)."


def _unavailable() -> HTTPException:
    """Call inside an except block: the real error goes to the log, the student
    gets a generic message (internal text, e.g. a database error, never leaves)."""
    logger.exception("game master request failed")
    return HTTPException(status_code=503, detail=GENERIC_ERROR)


def _study_gate(db: Session, user: User) -> None:
    """In a study, practice waits for consent and any test that is due (the
    pre-test decides the assignment). The client shows that step first; this is
    the server's check."""
    if study.blocks_practice(db, user):
        raise HTTPException(status_code=409, detail=STUDY_STEP_FIRST)


# ── Schemas ────────────────────────────────────────────────────────────────────

class StartSessionRequest(BaseModel):
    module_id: str                  # 'singly' | 'doubly'
    mode: str                       # 'stress-free' | 'competitive'
    emotion: str = "engaged"
    operation: str | None = None    # None = AI picks; set = user chose from skill tree


class RecordResultRequest(BaseModel):
    session_id: str
    operation: str
    question_id: str
    question_number: int
    passed: bool
    error_count: int
    time_ms: int
    intra_difficulty: int | None = None
    scaffold_level: int | None = None
    emotion: str | None = None
    variant: str | None = None
    question_type: str | None = None   # clamped server-side (game_master.played_level)
    purpose: str | None = None         # practice | detour | review — a review never changes mastery


class NextQuestionRequest(BaseModel):
    session_id: str
    operation: str
    question_id: str
    question_number: int
    passed: bool
    error_count: int
    time_ms: int
    emotion: str = "engaged"
    skip_record: bool = False
    planned_questions: int = 3
    pinned_operation: str | None = None
    intra_difficulty: int | None = None
    scaffold_level: int | None = None
    question_type: str | None = None
    variant: str | None = None
    purpose: str | None = None
    # the client already shows a prefetched question: record + state, no new question
    prefetched: bool = False


class PrefetchRequest(BaseModel):
    session_id: str
    last_operation: str | None = None
    emotion: str = "engaged"
    pinned_operation: str | None = None
    # question currently on screen — pool serving must not hand it back as "next"
    current_question_id: str | None = None


class LevelUpRequest(BaseModel):
    session_id: str
    operation: str
    emotion: str = "engaged"


class TestRequest(BaseModel):
    operation: str
    n: int = 10
    emotion: str = "engaged"


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.post("/session/start")
def start_session(
    body: StartSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Game Master starts a new learning session.
    Selects first operation based on mastery profile + emotion,
    generates first question via Question Agent.
    """
    _study_gate(db, current_user)
    if lessons.replaces(body.module_id, body.mode):
        raise HTTPException(status_code=409, detail=lessons.LESSON_ONLY)
    try:
        return gm.start_session(
            db=db,
            user_id=current_user.id,
            module_id=body.module_id,
            mode=body.mode,
            emotion=body.emotion,
            operation=body.operation,
        )
    except RuntimeError:
        raise _unavailable() from None


@router.post("/session/record")
def record_result(
    body: RecordResultRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Save the current question's result immediately when the student answers correctly.
    Frontend calls this before showing the success overlay so progress is never lost.
    Returns updated concept_mastery for immediate UI refresh.
    """
    _refuse_agent_item(body.question_id)
    _refuse_lesson(_assert_session_owner(db, body.session_id, current_user.id))
    # episodic memory: summarise any tutor conversation for this question (idempotent)
    background_tasks.add_task(tutor_memory.summarize_pending, body.session_id, body.operation, body.passed)
    return gm.record_result(
        db=db,
        user_id=current_user.id,
        module_id=_infer_module(db, body.session_id),
        session_id=body.session_id,
        operation=body.operation,
        passed=body.passed,
        error_count=body.error_count,
        time_ms=body.time_ms,
        question_id=body.question_id,
        question_number=body.question_number,
        intra_difficulty=body.intra_difficulty,
        scaffold_level=body.scaffold_level,
        emotion=body.emotion,
        variant=body.variant,
        question_type=body.question_type,
        purpose=body.purpose,
    )


@router.post("/session/next")
def next_question(
    body: NextQuestionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Record result of the current question.
    Game Master receives Emotion Agent output, updates mastery,
    selects next operation, generates next question.
    """
    _refuse_agent_item(body.question_id)
    _refuse_lesson(_assert_session_owner(db, body.session_id, current_user.id))
    # episodic memory: summarise any tutor conversation for this question (idempotent)
    background_tasks.add_task(tutor_memory.summarize_pending, body.session_id, body.operation, body.passed)
    try:
        return gm.next_question(
            db=db,
            user_id=current_user.id,
            module_id=_infer_module(db, body.session_id),
            session_id=body.session_id,
            operation=body.operation,
            passed=body.passed,
            error_count=body.error_count,
            time_ms=body.time_ms,
            question_id=body.question_id,
            question_number=body.question_number,
            emotion=body.emotion,
            skip_record=body.skip_record,
            planned_questions=body.planned_questions,
            pinned_operation=body.pinned_operation,
            intra_difficulty=body.intra_difficulty,
            scaffold_level=body.scaffold_level,
            question_type=body.question_type,
            variant=body.variant,
            purpose=body.purpose,
            prefetched=body.prefetched,
        )
    except RuntimeError:
        raise _unavailable() from None


@router.post("/session/prefetch")
def prefetch_next(
    body: PrefetchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Pre-generate the next AI question while student works on current one.
    Frontend calls this immediately after a question loads so 'Next' is instant.
    """
    _refuse_lesson(_assert_session_owner(db, body.session_id, current_user.id))
    try:
        return gm.prefetch_question(
            db=db,
            user_id=current_user.id,
            module_id=_infer_module(db, body.session_id),
            last_op=body.last_operation,
            emotion=body.emotion,
            pinned_operation=body.pinned_operation,
            session_id=body.session_id,
            current_question_id=body.current_question_id,
        )
    except Exception:
        raise _unavailable() from None


@router.post("/session/level-up")
def level_up(
    body: LevelUpRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Student opts into the highest unlocked question type for an operation.
    Sets the active level to the earned ceiling and returns a fresh question
    of the new type (replaces the current one).
    """
    _refuse_lesson(_assert_session_owner(db, body.session_id, current_user.id))
    try:
        return gm.level_up(
            db=db,
            user_id=current_user.id,
            module_id=_infer_module(db, body.session_id),
            session_id=body.session_id,
            operation=body.operation,
            emotion=body.emotion,
        )
    except RuntimeError:
        raise _unavailable() from None


@router.get("/mastery")
def get_mastery(
    module_id: str = "singly",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return current user's mastery profile for the given module."""
    mastery_map = gm.get_mastery_map(db, current_user.id, module_id)
    return gm.mastery_summary(mastery_map, module_id)


@router.post("/test-generation")
def test_generation(
    body: TestRequest,
    current_user: User = Depends(require_admin),   # up to 60 paid model calls: admins only
):
    """Sprint-1 quality test: generate N questions, report pass rate."""
    if body.operation not in OP_META:
        raise HTTPException(status_code=400, detail=f"Unknown operation: {body.operation}")
    if not 1 <= body.n <= 20:
        raise HTTPException(status_code=400, detail="n must be 1–20")
    return run_generation_test(body.operation, body.n, body.emotion)


@router.get("/operations")
def list_operations(current_user: User = Depends(get_current_user)):
    return [{"operation": op, **meta} for op, meta in OP_META.items()]


# ── Helper ─────────────────────────────────────────────────────────────────────

def _infer_module(db: Session, session_id: str) -> str:
    from ..models.game_session import GameSession
    sess = db.query(GameSession).filter(GameSession.id == session_id).first()
    return sess.module_id if sess else "singly"


def _refuse_agent_item(question_id: str) -> None:
    """A Tutor Agent item (`ti_` id) is recorded by /api/teaching only: never also
    as a course attempt (mastery, XP, misconception evidence would count it twice)."""
    from ..services.teaching.contracts import is_agent_instance
    if is_agent_instance(question_id):
        raise HTTPException(status_code=422, detail="This exercise belongs to the tutor agent and is recorded there.")


def _assert_session_owner(db: Session, session_id: str, user_id: str):
    from ..models.game_session import GameSession
    sess = db.query(GameSession).filter(GameSession.id == session_id).first()
    if not sess or sess.user_id != user_id:
        raise HTTPException(status_code=403, detail="Session not found or access denied")
    return sess


def _refuse_lesson(sess) -> None:
    """A lesson with Mira is graded, taught and credited by /api/teaching only: the old
    game loop never serves or records a question in one, nor in a Stress-Free session
    the lessons replace while the Tutor Agent is open (TA6.5 B5)."""
    reason = lessons.legacy_refusal(sess)
    if reason:
        raise HTTPException(status_code=409, detail=reason)

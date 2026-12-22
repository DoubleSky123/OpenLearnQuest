"""
/api/adaptive — the starting-point lab (services/adaptive_controller.py).

One server-owned checkpoint per learner plus an append-only event log. The
server judges every answer and decides every step; the client sends a move
(action + the choice it confirmed) and renders what comes back.

Never writes course data (mastery, attempts, XP, misconceptions, the study), and
is closed while a classroom study runs (it would change what one arm sees).

In a pilot (ADAPTIVE_LAB_PILOT) the lab first asks for its own consent
(`/consent`); a student who declines uses the lab as normal and is never
exported (lab_tool.py). Every event is stamped with the frozen versions, its
decision and what the page was sent (services/adaptive_research.py).
"""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..dependencies import get_current_user
from ..models import AdaptiveEvent, AdaptivePractice, User
from ..services import adaptive_controller as controller
from ..services import adaptive_research as research
from ..services import study
from ..services import lab_inspector
from .admin import require_admin

router = APIRouter(prefix="/api/adaptive", tags=["adaptive"])


class Move(BaseModel):
    revision: int = Field(ge=0)
    event_id: UUID
    action: str = Field(min_length=1, max_length=24)
    choice: str | None = Field(None, max_length=140)
    # how long the page this move was made on was open (client clock; research only)
    view_ms: int | None = Field(None, ge=0, le=86_400_000)


class ConsentAnswer(BaseModel):
    agree: bool


def available() -> bool:
    return settings.adaptive_lab_enabled and not study.enabled()


def _row(db: Session, user: User) -> AdaptivePractice | None:
    if not available():
        raise HTTPException(403, "The starting-point lab is not open.")
    return db.get(AdaptivePractice, user.id)


def consent_due(row: AdaptivePractice | None) -> bool:
    """A pilot asks once per consent version, before the first move."""
    return settings.adaptive_lab_pilot and (
        row is None or row.consented is None or row.consent_version != research.consent_version())


def _present(row: AdaptivePractice | None) -> dict:
    revision = row.revision if row else 0
    if consent_due(row):
        return {"screen": "consent", "consent": research.public_consent(), "actions": [], "revision": revision}
    state = row.state if row else controller.start_state()
    return {**controller.public_view(state), "revision": revision}


@router.get("/status")
def status(user: User = Depends(get_current_user)):
    return {"enabled": available()}


@router.post("/admin/preview")
def preview(body: lab_inspector.DemoReplay, admin: User = Depends(require_admin)):
    if not available():
        raise HTTPException(403, "The lab is not open.")
    try:
        return lab_inspector.preview(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/admin/decisions/{user_id}")
def decisions(user_id: str, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    # Do not expose classroom or pilot activity in the teaching dashboard.
    if not available() or settings.adaptive_lab_pilot:
        raise HTTPException(403, "Live observation is unavailable for this session.")
    row = db.get(AdaptivePractice, user_id)
    if not row:
        return None
    if row.consented is not None or row.consent_version or row.withdrawn_at:
        raise HTTPException(403, "Pilot history is private.")
    events = db.query(AdaptiveEvent).filter(
        AdaptiveEvent.user_id == user_id, AdaptiveEvent.revision <= row.revision,
    ).order_by(AdaptiveEvent.revision.desc()).limit(12).all()
    history = [{k: getattr(e, k) for k in ("revision", "policy", "task", "choice", "action", "outcome", "decision")}
               for e in reversed(events)]
    return lab_inspector.inspect(row.state, history, row.revision)


@router.get("/current")
def current(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _present(_row(db, user))


@router.post("/consent")
def consent(body: ConsentAnswer, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = _row(db, user)
    if not settings.adaptive_lab_pilot:
        raise HTTPException(409, "The lab is not asking for consent.")
    if row is None:
        row = AdaptivePractice(user_id=user.id, revision=0, state=controller.start_state())
        db.add(row)
    row.consent_version = research.consent_version()
    row.consented = body.agree
    row.consent_at = datetime.utcnow()
    row.withdrawn_at = None
    db.commit()
    return _present(row)


@router.post("/act")
def act(body: Move, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = _row(db, user)
    eid = str(body.event_id)
    # A resend of a move that already landed changes nothing (any earlier one,
    # not just the last): the student sees where they are now.
    if db.query(AdaptiveEvent.id).filter_by(user_id=user.id, event_id=eid).first():
        return _present(row)
    if consent_due(row):
        raise HTTPException(409, "Please answer the consent question first.")
    if body.revision != (row.revision if row else 0):
        raise HTTPException(409, "This page is out of date. Reload to continue where you are.")
    before = controller.normalize(row.state if row else None)
    try:
        state, event = controller.advance(before, body.action, body.choice, teach=settings.adaptive_lab_teach)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    # A replay starts over at a version boundary: the first move of a student, or
    # the first under another policy / bank, carries the state it started from.
    last = (db.query(AdaptiveEvent.policy, AdaptiveEvent.bank).filter_by(user_id=user.id)
            .order_by(AdaptiveEvent.id.desc()).first())
    base = None if last and tuple(last) == (controller.POLICY_VERSION, research.BANK) else before

    revision = body.revision + 1
    try:
        if row:
            # compare-and-set: of two tabs that read the same revision, one wins
            changed = db.execute(
                update(AdaptivePractice)
                .where(AdaptivePractice.user_id == user.id, AdaptivePractice.revision == body.revision)
                .values(revision=revision, state=state, updated_at=datetime.utcnow())
            )
            if changed.rowcount != 1:
                db.rollback()
                raise HTTPException(409, "This page is out of date. Reload to continue where you are.")
        else:
            db.add(AdaptivePractice(user_id=user.id, revision=revision, state=state))
        db.add(AdaptiveEvent(user_id=user.id, event_id=eid, revision=revision,
                             policy=controller.POLICY_VERSION, bank=research.BANK,
                             base_state=base, view_ms=body.view_ms, **event))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This page is out of date. Reload to continue where you are.") from exc
    return {**controller.public_view(state), "revision": revision}

"""
The starting-point lab (services/adaptive_controller.py, routes/adaptive.py).

adaptive_practice  one server-owned checkpoint per learner: where they are in the
                   lab (start card, an entry task, the recommendation, a demo, the
                   one-question trial). `revision` is a compare-and-set counter, so
                   two tabs can never both move it forward.
                   In a pilot (ADAPTIVE_LAB_PILOT) it also holds the student's answer
                   to the lab's own consent form (consent_*; withdrawn_at is set by
                   the researcher). A restart resets `state`, never the consent.
adaptive_events    every accepted move, in order: the lab's own evidence. It never
                   writes course data (mastery, attempts, XP, misconceptions, the
                   study): skipping, resuming or changing the suggestion cannot
                   change old progress. `event_id` is the client's idempotency key:
                   a resend of a move that already landed changes nothing.
                   P3: enough to rebuild every step without the code's memory:
                   the frozen versions (policy, bank), what the move was for
                   (purpose), why the controller did what it did (decision: act,
                   rule, the inputs it used), what the page was sent (shown), how
                   long the previous page was on screen (view_ms, client-measured),
                   and the state the move started from at a version boundary
                   (base_state) so a replay can restart there.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class AdaptivePractice(Base):
    __tablename__ = "adaptive_practice"

    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    # the lab pilot's own consent (app/data/adaptive/consent.json), never the classroom study's
    consent_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    consented: Mapped[bool | None] = mapped_column(Boolean, nullable=True)     # null = not answered
    consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AdaptiveEvent(Base):
    __tablename__ = "adaptive_events"
    __table_args__ = (UniqueConstraint("user_id", "event_id", name="uq_adaptive_events_user_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)        # the revision this move produced
    policy: Mapped[str] = mapped_column(String(32), nullable=False)       # adaptive_controller.POLICY_VERSION
    screen: Mapped[str] = mapped_column(String(16), nullable=False)       # where the move was made
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    task: Mapped[str | None] = mapped_column(String(24), nullable=True)   # lesson-bank key answered / shown
    skill: Mapped[str | None] = mapped_column(String(4), nullable=True)   # K1..K4
    choice: Mapped[str | None] = mapped_column(String(140), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(12), nullable=True)   # correct | wrong | unsure (server-judged)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)      # route, which trial, try number, example seen
    bank: Mapped[str | None] = mapped_column(String(16), nullable=True)   # adaptive_lessons.bank_fingerprint()
    purpose: Mapped[str | None] = mapped_column(String(12), nullable=True)  # entry | practice | probe | aside | transfer | support | navigate
    decision: Mapped[dict | None] = mapped_column(JSON, nullable=True)    # {act, rule, basis, teach}
    shown: Mapped[dict | None] = mapped_column(JSON, nullable=True)       # what the page was sent after this move
    base_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # the state this move started from, at a version boundary
    view_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)   # time the previous page was on screen (client)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)

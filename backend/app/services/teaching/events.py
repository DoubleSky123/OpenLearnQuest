"""Facts: append-only teaching_events in the student's own order (doc 03.2-03.4).

Every writer locks the student's learner_profiles row first (SELECT ... FOR
UPDATE; a first-time row is created with INSERT ... ON CONFLICT DO NOTHING) and
takes the next seq from it, so seq is gap-free and strictly ordered per (user,
module, scope) whatever run or request wrote it. Inside one run an event is also
unique by (revision, ordinal): the request that moved the run to revision r
writes its facts as (r, 0), (r, 1), ...; a page confirmation (/shown), which
changes nothing on screen and so moves no revision, appends after them.

Lock order, everywhere: the run row (the revision compare-and-set) before the
profile row, the profile row before instance rows. SQLite (tests) has no row
locks and writes one transaction at a time anyway.

Nothing here judges the student: the payloads are what the server saw and did.

Episodes (TA3): while an episode is open on an item (`Facts.episode` = {id,
instance, members}), every fact about that item carries its id, and so does every
fact about an item put on screen inside the episode (`members`: a prediction, a
demo, a repair; TA5 adds them); memory.py rebuilds the episode from those facts.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models.teaching import LearnerProfile, TeachingEvent, TeachingInstance, TeachingRun
from .contracts import EVENT_KINDS

PAYLOAD_VERSION = 1


def now() -> datetime:
    """The server's clock for facts and judgements (UTC). One function, so a test can
    move time across days (doc TA4: an injected clock); a sandbox sets its own
    (runtime.Overrides.clock)."""
    from . import runtime
    return runtime.now()


def new_id(prefix: str) -> str:
    from . import runtime
    return f"{prefix}_{runtime.hex24()}"


def _profile_query(user_id: str, module_id: str, scope: str):
    return (select(LearnerProfile)
            .where(LearnerProfile.user_id == user_id, LearnerProfile.module_id == module_id,
                   LearnerProfile.scope == scope)
            .with_for_update()
            .execution_options(populate_existing=True))


def _insert_profile(db: Session, user_id: str, module_id: str, scope: str) -> None:
    values = dict(user_id=user_id, module_id=module_id, scope=scope, last_seq=0, projected_seq=0,
                  updated_at=datetime.utcnow())
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:                                     # no upsert: a collision rolls the request back
        db.add(LearnerProfile(**values))
        db.flush()
        return
    db.execute(insert(LearnerProfile).values(**values)
               .on_conflict_do_nothing(index_elements=["user_id", "module_id", "scope"]))


def lock_profile(db: Session, user_id: str, module_id: str, scope: str) -> LearnerProfile:
    """The student's profile row for this module and scope, created if needed,
    locked until the transaction ends. What this transaction has already changed is written first:
    the row is read again from the database, and facts added but not yet written would lose their
    numbers (`last_seq`) to it."""
    db.flush()
    row = db.execute(_profile_query(user_id, module_id, scope)).scalar_one_or_none()
    if row is None:
        _insert_profile(db, user_id, module_id, scope)
        row = db.execute(_profile_query(user_id, module_id, scope)).scalar_one()
    return row


class Facts:
    """The facts one accepted request appends to one run, at one revision."""

    def __init__(self, db: Session, run: TeachingRun, revision: int, *,
                 request_id: str | None = None, digest: str | None = None):
        self.db, self.run, self.revision = db, run, revision
        self.request_id, self.digest = request_id, digest
        self.profile = lock_profile(db, run.user_id, run.module_id, run.scope)
        # the open episode as committed now, under the profile lock: a move that landed
        # while this request waited may have opened or closed one (a move sets it itself)
        now = db.execute(select(TeachingRun.state).where(TeachingRun.id == run.id)).scalar()
        self.episode: dict | None = ((now if now is not None else run.state) or {}).get("episode")
        last = db.execute(select(func.max(TeachingEvent.ordinal))
                          .where(TeachingEvent.run_id == run.id, TeachingEvent.revision == revision)).scalar()
        self._ordinal = 0 if last is None else last + 1
        self.events: list[TeachingEvent] = []

    def add(self, kind: str, payload: dict | None = None, *, instance_id: str | None = None,
            episode_id: str | None = None, decision_id: str | None = None) -> TeachingEvent:
        if kind not in EVENT_KINDS:
            raise ValueError(f"Unknown event kind {kind!r}.")
        if (episode_id is None and self.episode and instance_id
                and (instance_id == self.episode.get("instance") or instance_id in (self.episode.get("members") or ()))):
            episode_id = self.episode["id"]
        self.profile.last_seq += 1
        self.profile.updated_at = now()
        ev = TeachingEvent(
            id=new_id("te"), user_id=self.run.user_id, module_id=self.run.module_id, scope=self.run.scope,
            run_id=self.run.id, seq=self.profile.last_seq, revision=self.revision, ordinal=self._ordinal,
            request_id=self.request_id, request_digest=self.digest, instance_id=instance_id,
            episode_id=episode_id, kind=kind, payload_version=PAYLOAD_VERSION, payload=payload or {},
            decision_id=decision_id, occurred_at=now())
        self._ordinal += 1
        self.db.add(ev)
        self.events.append(ev)
        return ev


# ── reading ────────────────────────────────────────────────────────────────────

def last_seq(db: Session, user_id: str, module_id: str, scope: str) -> int:
    """The number of this learner's last fact, 0 without one."""
    return db.execute(select(func.max(TeachingEvent.seq)).where(
        TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
        TeachingEvent.scope == scope)).scalar() or 0


def of_run(db: Session, run_id: str) -> list[TeachingEvent]:
    return list(db.execute(select(TeachingEvent).where(TeachingEvent.run_id == run_id)
                           .order_by(TeachingEvent.seq)).scalars())


def of_instance(db: Session, instance_id: str) -> list[TeachingEvent]:
    return list(db.execute(select(TeachingEvent).where(TeachingEvent.instance_id == instance_id)
                           .order_by(TeachingEvent.seq)).scalars())


def withdrawn(db: Session, user_id: str, module_id: str, scope: str) -> dict[str, str]:
    """The student's questions that were found faulty (assessment.invalidate) so far:
    instance id -> item key. A correction is one fact in one run and may name questions of
    several, so whoever reads one run's answers asks here, never that run's facts alone. It
    says nothing about the student: it only takes answers away."""
    ids: set[str] = set()
    for payload in db.execute(select(TeachingEvent.payload).where(
            TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope,
            TeachingEvent.kind == "evidence_invalidated")).scalars():
        ids.update((payload or {}).get("instance_ids") or [])
    if not ids:
        return {}
    return {i: key for i, key in db.execute(select(TeachingInstance.id, TeachingInstance.item_key)
                                            .where(TeachingInstance.id.in_(ids)))}


def withdrawn_after(db: Session, user_id: str, module_id: str, scope: str, seq: int) -> set[str]:
    """The questions found faulty after this point of the record."""
    return {i for p in db.execute(select(TeachingEvent.payload).where(
        TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope,
        TeachingEvent.kind == "evidence_invalidated", TeachingEvent.seq > seq)).scalars()
        for i in (p or {}).get("instance_ids") or ()}


def last_closed(db: Session, run: TeachingRun, until: int, *, whole: bool) -> str | None:
    """The question closed last by this point of the record, in this plan or in any (`whole`)."""
    q = select(TeachingEvent.instance_id).where(
        TeachingEvent.user_id == run.user_id, TeachingEvent.module_id == run.module_id, TeachingEvent.scope == run.scope,
        TeachingEvent.kind == "item_closed", TeachingEvent.seq <= until)
    return db.execute((q if whole else q.where(TeachingEvent.run_id == run.id)).order_by(TeachingEvent.seq.desc()).limit(1)).scalar()


def instances_of(db: Session, user_id: str, module_id: str, scope: str, seqs) -> set[str]:
    """The questions these facts are about."""
    return set(db.execute(select(TeachingEvent.instance_id).where(
        TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope,
        TeachingEvent.seq.in_(list(seqs)), TeachingEvent.instance_id.isnot(None))).scalars())


def last_correction(db: Session, user_id: str, module_id: str, scope: str) -> int:
    """The number of the last fact that withdrew a question, 0 without one. Whatever was decided
    before it may rest on an answer that no longer counts."""
    return db.execute(select(func.max(TeachingEvent.seq)).where(
        TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope,
        TeachingEvent.kind == "evidence_invalidated")).scalar() or 0


HELP_KINDS = ("help_requested", "help_delivered", "help_shown", "help_declined")


def assistance(events: list[TeachingEvent]) -> list[dict]:
    """The help on one instance so far, in order, from its facts alone: what was
    delivered, whether the page confirmed showing it (an unconfirmed delivery is
    'unknown' and counts as help), and what was declined. A request that got
    nothing (refused, empty) is not help."""
    out: list[dict] = []
    shown = {e.payload.get("help_id") for e in events if e.kind == "help_shown"}
    for e in events:
        if e.kind == "help_delivered":
            hid = e.payload.get("help_id")
            out.append({"help_id": hid, "kind": e.payload.get("help_kind"), "ref": e.payload.get("ref"),
                        "target": e.payload.get("target"), "covers": e.payload.get("covers"), "seq": e.seq,
                        "shown": True if hid in shown else "unknown"})
        elif e.kind == "help_declined":
            out.append({"declined": True, "kind": e.payload.get("offered"), "target": e.payload.get("target"),
                        "seq": e.seq})
    return out


def story(db: Session, instance_id: str) -> dict:
    """One instance retold from the record alone (TA1's exit check): the board it
    was built on, the first choice, every answer and the help in the order it
    came. Uses the instance row only for its immutable board and item key."""
    from ...models.teaching import TeachingInstance
    inst = db.get(TeachingInstance, instance_id)
    evs = of_instance(db, instance_id)
    answers = [e for e in evs if e.kind in ("answer_graded", "probe_answered", "repair_performed")]
    return {
        "instance_id": instance_id,
        "item_key": inst.item_key if inst else None,
        "board": inst.board_json if inst else None,
        "issued": any(e.kind == "item_issued" for e in evs),
        "shown": any(e.kind == "item_shown" for e in evs),
        "first_choice": ({"target": answers[0].payload.get("target"), "choice": answers[0].payload.get("choice_text"),
                          "outcome": answers[0].payload.get("outcome")} if answers else None),
        "answers": [{"seq": e.seq, "target": e.payload.get("target"), "choice": e.payload.get("choice_text"),
                     "outcome": e.payload.get("outcome"), "attempt": e.payload.get("attempt_index"),
                     "help_before": [h.get("help_id") for h in e.payload.get("assistance_before") or []
                                     if not h.get("declined")]}
                    for e in answers],
        "help": assistance(evs),
        "order": [e.kind for e in evs],
    }

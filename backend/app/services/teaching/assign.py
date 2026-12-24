"""Which teaching policy a student is taught by (TA6.5 section 3).

The first time a student opens a plan in a scope, the server's TUTOR_AGENT_POLICY
(or, in the teacher's sandbox and the load test, `runtime.use(...)`'s policy) is
stored for them in `teaching_assignments`; every later plan, refresh, resume, retry
and other device is taught by the stored one, and each run is stamped with it
(`assigned_policy`, `policy_version`) before anything that differs between the
groups happens. A browser request, a route, a query parameter, a chat message or a
change of the server's default cannot move a student to another group: only
`reassign` (`teaching_tool.py assign`, a server-side tool) can, and the history
stays in `detail`.

Formal study randomisation (strata, consent, export) is TA7: until then the
assignment comes from configuration, for synthetic accounts in development.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...models.teaching import TeachingAssignment
from . import events as ev
from . import runtime
from .policies import POLICY_VERSION

POLICIES = ("rule", "agent", "agent_memory")


class AssignmentError(RuntimeError):
    """A stored assignment names a policy this server does not have: never taught by
    a guess (the tool fixes it)."""


def _query(user_id: str, module_id: str, scope: str):
    return select(TeachingAssignment).where(TeachingAssignment.user_id == user_id,
                                            TeachingAssignment.module_id == module_id,
                                            TeachingAssignment.scope == scope)


def current(db: Session, user_id: str, module_id: str, scope: str) -> TeachingAssignment | None:
    """The stored assignment, or None (read only: nothing is created)."""
    return db.execute(_query(user_id, module_id, scope)).scalars().first()


def resolve(db: Session, user_id: str, module_id: str, scope: str) -> TeachingAssignment:
    """The student's assignment in this scope; the first call stores one from the
    configuration. Two first calls at once (two tabs) store one: the loser reads the
    winner's row (a savepoint keeps the rest of the request)."""
    row = current(db, user_id, module_id, scope)
    if row is None:
        policy = runtime.policy()
        if policy not in POLICIES:
            raise AssignmentError(f"unknown teaching policy {policy!r}")
        now = runtime.now()
        row = TeachingAssignment(id=ev.new_id("tas"), user_id=user_id, module_id=module_id, scope=scope,
                                 policy=policy, policy_version=POLICY_VERSION, source="config",
                                 detail={"config": {"policy": policy, "mode": runtime.mode()},
                                         "history": [{"at": now.isoformat(), "policy": policy,
                                                      "policy_version": POLICY_VERSION, "source": "config"}]},
                                 assigned_at=now, updated_at=now)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            row = current(db, user_id, module_id, scope)
            if row is None:
                raise
    if row.policy not in POLICIES:
        raise AssignmentError(f"stored teaching policy {row.policy!r} is unknown")
    return row


def reassign(db: Session, user_id: str, module_id: str, scope: str, policy: str, *, by: str,
             reason: str) -> tuple[TeachingAssignment, str | None]:
    """Move one student to another policy (the server-side tool only). Returns the
    assignment and the previous policy (None when there was no assignment). The
    caller ends the student's active plan in the same transaction, so the next plan
    starts under the new policy and no plan ever changes policy halfway."""
    if policy not in POLICIES:
        raise AssignmentError(f"unknown teaching policy {policy!r}")
    if not by or not reason:
        raise AssignmentError("say who changes the assignment and why")
    row = current(db, user_id, module_id, scope)
    now = runtime.now()
    entry = {"at": now.isoformat(), "policy": policy, "policy_version": POLICY_VERSION, "source": "tool",
             "by": by, "reason": reason}
    if row is None:
        row = TeachingAssignment(id=ev.new_id("tas"), user_id=user_id, module_id=module_id, scope=scope,
                                 policy=policy, policy_version=POLICY_VERSION, source="tool",
                                 detail={"config": None, "history": [entry]}, assigned_at=now, updated_at=now)
        db.add(row)
        db.flush()
        return row, None
    before = row.policy
    detail = dict(row.detail or {})
    detail["history"] = [*(detail.get("history") or []), {**entry, "from": before}]
    row.policy, row.policy_version, row.source = policy, POLICY_VERSION, "tool"
    row.detail, row.updated_at = detail, now
    db.flush()
    return row, before

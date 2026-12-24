"""What one session of the Tutor Agent runs under: the clock, the board seeds, the
ids, the policy a new plan gets, the mode (on / shadow) and whether the model may be
called at all, and whether a first lesson opens with the warm-up.

By default: the real clock, a fresh secret seed per instance, random ids, and the
server's settings (TUTOR_AGENT_POLICY, TUTOR_AGENT_MODE, TUTOR_AGENT_MODEL,
TUTOR_AGENT_PLACEMENT). A sandbox replays a
session exactly: the same moves give the same seeds, the same ids (the page keeps
following one run) and the same times. The teacher's demo sandbox
(sandbox.py) and the load test set their own with `use(...)`: a ContextVar, so a
real request in another thread never sees them.
"""
from __future__ import annotations

import secrets
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from ...config import settings


@dataclass
class Overrides:
    clock: Callable[[], datetime] | None = None     # every stored time and every judgement
    seeds: Callable[[], int] | None = None          # each new instance's board seed
    ids: Callable[[], str] | None = None            # 24 hex characters for each new id
    policy: str | None = None                       # rule / agent / agent_memory for a new plan
    mode: str | None = None                         # on / shadow
    model: str | None = None                        # on / off: may the planner be asked at all
    placement: str | None = None                    # on / off: the first lesson's warm-up


_current: ContextVar[Overrides | None] = ContextVar("teaching_runtime", default=None)


def current() -> Overrides | None:
    return _current.get()


@contextmanager
def use(overrides: Overrides):
    token = _current.set(overrides)
    try:
        yield overrides
    finally:
        _current.reset(token)


def now() -> datetime:
    o = _current.get()
    return o.clock() if o is not None and o.clock is not None else datetime.utcnow()


def seed() -> int:
    o = _current.get()
    return o.seeds() if o is not None and o.seeds is not None else secrets.randbelow(10**9)


def hex24() -> str:
    o = _current.get()
    return o.ids() if o is not None and o.ids is not None else uuid.uuid4().hex[:24]


def policy() -> str:
    o = _current.get()
    return o.policy if o is not None and o.policy else settings.tutor_agent_policy


def mode() -> str:
    o = _current.get()
    return o.mode if o is not None and o.mode else settings.tutor_agent_mode


def placement_on() -> bool:
    """TUTOR_AGENT_PLACEMENT: does a student's first lesson open with the warm-up."""
    o = _current.get()
    return (o.placement if o is not None and o.placement else settings.tutor_agent_placement) == "on"


def model_on() -> bool:
    """TUTOR_AGENT_MODEL: off stops every model call of the Tutor Agent at once."""
    o = _current.get()
    return (o.model if o is not None and o.model else settings.tutor_agent_model) == "on"

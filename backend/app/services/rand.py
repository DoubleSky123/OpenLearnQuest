"""The random module, or one generator for the current context.

The authored question generators (static_questions, claude_service) draw node
values, blanks and option order from `random`. By default that is the process's
random module, exactly as before. Inside `seeded(seed)` it is a private
`random.Random(seed)` for this context only (a ContextVar: another request's
thread never sees it and never moves it), so one seed builds one board. The Tutor
Agent builds every instance this way (`teaching_instances.board_seed` rebuilds
it), and the teacher's demo sandbox replays a session exactly.
"""
from __future__ import annotations

import random as _random
from contextlib import contextmanager
from contextvars import ContextVar

_current: ContextVar[_random.Random | None] = ContextVar("openlearnquest_rng", default=None)


class _Random:
    """`random.choice(...)` etc.: the context's generator if one is set, else the module."""

    def __getattr__(self, name):
        rng = _current.get()
        return getattr(rng if rng is not None else _random, name)


random = _Random()


@contextmanager
def seeded(seed):
    token = _current.set(_random.Random(seed))
    try:
        yield
    finally:
        _current.reset(token)

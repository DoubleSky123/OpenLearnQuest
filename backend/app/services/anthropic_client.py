"""
The one place Anthropic clients are built, so every caller gets a timeout.

The SDK default is a 10-minute timeout: in a class of 30, one hung call holds a
worker thread while a student watches a spinner. Retries stay the SDK's own
(exponential backoff on 408/409/429/5xx, timeouts and connection errors), so one call
can be up to 1 + max_retries requests. A script that asks for approval first
(`approved`) is held to the number approved, retries included.

Profiles by who is waiting:
  interactive  a student is watching (tutor chat, chat emotion inference)
  generation   live question generation + pool refill
  background   compaction / episodic summaries, nobody waiting
  planner      the Tutor Agent's next-step decision (TA5): one call per trigger, no
               SDK retry, 4 s in all; past that the server's own rule decides
  lesson       Mira's move and words on a lesson question, Group B (TA6.5 phase C):
               one call per trigger, no SDK retry, 8 s in all; past that Group A's line
"""
from functools import lru_cache
from threading import Lock

from anthropic import Anthropic

from ..config import settings

# purpose -> (timeout seconds, max_retries). For streams the timeout bounds the
# gap between chunks, not the whole reply — the tutor route adds a per-turn
# deadline on top (TURN_DEADLINE_S in routes/tutor.py).
PROFILES: dict[str, tuple[float, int]] = {
    "interactive": (20.0, 1),
    "generation":  (30.0, 2),
    "background":  (60.0, 2),
    "planner":     (4.0, 0),
    "lesson":      (12.0, 0),
}


# ── The model, and what Claude Haiku 5.5 changed (from Haiku 4.5, 2026-10-27) ──
# - thinking is adaptive and ON by default; `effort` is the lever (default
#   medium) — `budget_tokens` 400s. Thinking counts toward max_tokens: every
#   caller adds THINKING_HEADROOM on top of the answer it expects.
# - temperature / top_p / top_k: any non-default value 400s. Steer by prompt.
# - assistant prefill 400s (messages must end with a user turn).
# - a response can START with thinking blocks: read the reply with text_of(),
#   never content[0].text. Pass thinking blocks back unmodified in a tool loop.
# - safety classifiers can decline (HTTP 200, stop_reason "refusal") and there
#   is no server-side fallback: text_of() raises RefusedError.
# - the same text is ~30% more tokens than on Haiku 4.5.
MODEL = "claude-haiku-5-5"

# effort by who is waiting: a student (fast, short), generation (quality —
# every item is still checked by the item harness), background summaries
EFFORT: dict[str, str] = {
    "interactive": "low",
    "generation":  "medium",
    "background":  "low",
    "planner":     "low",
    "lesson":      "low",
}
THINKING_HEADROOM = 1024

# What a model costs, US dollars per million tokens, copied by hand from
# PRICES_SOURCE on PRICES_CHECKED (teaching/cost.py estimates a call from it).
# Keyed by the model ID, never by MODEL: a new MODEL stays unpriced (no estimate,
# never a guess) until its rates are looked up and added here. A prompt over
# `long_over` input tokens (cache reads and writes included) is billed `long`.
PRICES_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_CHECKED = "2026-12-23"
PRICES: dict[str, dict] = {
    "claude-haiku-5-5": {
        "long_over": 100_000,
        "standard": {"input": 0.10, "cache_write": 0.125, "cache_read": 0.01, "output": 0.50},
        "long":     {"input": 0.50, "cache_write": 0.625, "cache_read": 0.05, "output": 2.50},
    },
}


class CallLimitReached(RuntimeError):
    """An approved script has sent every request it was approved for."""


_left: int | None = None      # requests an approved script may still send; None: no limit (the app)
_lock = Lock()


def approved(calls: int, n: int | None) -> bool:
    """The gate of the scripts that call the paid model: run only when --approve-calls (n)
    is exactly the most calls this run can make. Prints that number otherwise. From then
    on the process sends at most that many requests: a retry (the SDK's own, or the old
    tutor route's second try) is one of them, and the next one raises CallLimitReached."""
    global _left
    if calls and n != calls:
        print(f"Refused: this run can make up to {calls} paid model call(s). "
              f"Pass --approve-calls {calls} once the calls and their cost are approved.")
        return False
    _left = calls
    return True


class _Client(Anthropic):
    """The SDK's client. Every request passes here on its way out, each retry again, so
    this is where an approved script's requests are counted."""

    def _prepare_request(self, request) -> None:
        global _left
        with _lock:
            if _left is not None:
                if _left < 1:
                    raise CallLimitReached("Every approved model call has been used (a retry counts as one).")
                _left -= 1
        super()._prepare_request(request)


class RefusedError(RuntimeError):
    """The model declined the request (stop_reason "refusal")."""


def text_of(message) -> str:
    """The reply text of a Messages response, whatever thinking blocks precede it."""
    if getattr(message, "stop_reason", None) == "refusal":
        details = getattr(message, "stop_details", None)
        raise RefusedError(f"model declined: {getattr(details, 'category', None)}")
    return "".join(getattr(b, "text", "") for b in message.content
                   if getattr(b, "type", None) == "text").strip()


def options(purpose: str) -> dict:
    """Request kwargs shared by every call of a purpose."""
    return {"model": MODEL, "output_config": {"effort": EFFORT[purpose]}}


@lru_cache(maxsize=None)
def get_client(purpose: str = "interactive") -> Anthropic:
    timeout, max_retries = PROFILES[purpose]
    return _Client(api_key=settings.anthropic_api_key, timeout=timeout, max_retries=max_retries)

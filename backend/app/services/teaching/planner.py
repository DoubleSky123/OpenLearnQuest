"""The model's planner (doc 7.3, 8.4): one remote call per trigger that proposes
ONE teaching action from what the server offers. It never decides on its own:
the answer goes through guards.check, and only then does the server execute it.

Budget (doc 8.4): at most one call per trigger, 4 s in all (waiting for a free
slot included), SDK retries 0; past that the rule decides. At most
MAX_CONCURRENT calls at once. A call is made only with at least MIN_CALL_SHARE of
the budget left: one that waited longer for a slot would time out anyway, so the
rule decides at once and nothing is spent. A circuit breaker opens after
BREAKER_FAILURES provider failures inside BREAKER_WINDOW_S and stays open
BREAKER_OPEN_S: every decision then goes straight to the rule; the first call after
that is the health probe. A timeout counts as a provider failure only for a call
that had (nearly) the whole budget: a call shortened by our own queue that runs out
of time says the class is busy, not that the provider is down (teaching_load_test.py:
with 30 fast students the queue alone kept the breaker open in a healthy phase).
Never called inside a database transaction (decisions.resolve ends its read
before it calls). Records model, latency and usage; the reply text itself is not
kept, only the parsed business answer.

`propose` never raises: every failure is an error code (guards.REASONS).

A lesson question in Group B (TA6.5 phase C, contract v2, `LESSON_SYSTEM`): the model
also writes Mira's words for the student. The server checks them before they show
(guards.check_lesson, delivery.py); a line that fails is never shown and Group A's
line for the same moment runs. Its own client profile ("lesson": 8 s, no retry): an
explanation takes longer to write than a choice. The question a student typed is
added to the message at call time and never stored.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from .. import anthropic_client
from ..anthropic_client import RefusedError
from . import guards
from .actions import DIAGNOSES, LESSON_REASON_CODES, REASON_CODES, STRATEGIES

log = logging.getLogger(__name__)

PROMPT_VERSION = "pl2"      # pl2 (TA6.5 phase C): + LESSON_SYSTEM, the lesson contract v2; pl1: TA5
BUDGET_S = 4.0
LESSON_BUDGET_S = 8.0        # writing Mira's words takes longer than naming a resource
MAX_CONCURRENT = 8
BREAKER_FAILURES = 5
BREAKER_WINDOW_S = 60.0
BREAKER_OPEN_S = 30.0
MIN_CALL_SHARE = 0.5         # the budget a call needs left to be worth making (Haiku's usual reply time)
FULL_CALL_SHARE = 0.9        # a call given this much of the budget had no real wait: its timeout is the provider's
MAX_TOKENS = 400 + anthropic_client.THINKING_HEADROOM
LESSON_MAX_TOKENS = 700 + anthropic_client.THINKING_HEADROOM

SYSTEM = f"""You are the planner inside a linked-list practice tool for beginners. The server checks every \
answer, keeps the answers to itself, and runs your decision only if it passes its own checks. You choose ONE \
next teaching action for one student. You never write anything the student will read.

Choose only from what this message gives you:
- allowed_actions: the actions you may take now.
- candidates: the items (cand-...) or teaching resources (res-...) you may name. Put exactly one id in \
candidate_id when the action needs one, null otherwise (back, retry, pause, finish).
- hypotheses: the only hypothesis names you may use (catalog misconceptions, or slip / other / \
insufficient_evidence). They are guesses, not facts.
- profile: what this student did (facts E1..., episodes EP1...). Cite the aliases you rely on in evidence_ids; \
never cite anything that is not there.

Actions between items: practice / review (an item with help available), transfer / challenge (one try per \
step, no help: only a candidate whose independent_ok is true), diagnose (a short diagram task, not marked), \
assess (a reserved retention check), pause, finish.
Actions inside an item: offer (invite the student to one resource; they may decline), ask (an approved \
question: a prediction or a smaller task), demonstrate (a reviewed demo), explain (a hint), video, repair \
(change one arrow on the diagram), back (return to their own item), retry (let them try again on their own), \
pause.

How to teach: let the student do the thinking. A demo or a hint is help, and a right answer after help is \
not yet evidence they can do it alone. Prefer the smallest step that tells your hypotheses apart. After help, \
check the same idea on an item they have not seen before trusting it. Respect a declined offer. Do not repeat \
a demo or question they already had.

Reply with ONLY one JSON object, no prose and no code fence:
{{"schema_version":"1","action":"...","candidate_id":"..." or null,"target_kc":"KC.." or null,\
"hypotheses":[...],"evidence_ids":[...],"reason_code":"...","reason":"one short sentence for the teacher",\
"expected_observation":"snake_case_words"}}
reason_code is one of: {", ".join(REASON_CODES)}."""

# The old tutor's principles (tutor_agent._TUTOR_ROLE, _SOLVING_PROMPT, _OPENING_NOTE,
# _HUNTING_NOTE, [JUDGING]; what the 2026-12-06 and 12-20 evaluations kept), restated for
# Mira inside the game, plus the choice of a move (TA6.5 section 6.2). Facts and limits
# are the server's: this prompt says how to teach, the input says what is true.
LESSON_SYSTEM = f"""You are Mira, the teacher inside a linked-list practice game for beginners. Most students \
are seeing this material for the first time. The server judges every answer, runs code, and keeps the answers \
to itself. It checks everything you write before the student sees it.

The message is one moment of one exercise, as JSON: the exercise as the student sees it, what they just did, \
what their answer does when the server runs it ("run": they have NOT seen this run; take one relevant change \
from it), what happened on this question so far (including what you, Mira, already said and how you meant it), \
what the student's record shows, what you may not say (disclosure), the allowed actions and resources. When \
the student typed a question, it is in student_question: answer THAT question, in this exercise's terms.

Choose ONE action, and write what Mira says:
- explain: say something useful about this step. Start from what the student actually did: their pick, on the \
list on their board, with the real values and pointer names. Say what it does in everyday words, so they can \
see why it is not right (consequence), contrast what it does with what the step needs (contrastive_explanation), \
explain the missing idea directly (direct_explanation), or, for a student whose record is strong and who made \
an isolated slip, give one short factual sentence and let them retry (brief_feedback). Answer a typed question \
with answer_question.
- ask: ONE focused question they can answer from the board (focused_question), or one prediction that tells \
two possible misunderstandings apart (diagnostic_question). If they lack what the question needs, explain that \
first; a question they cannot answer teaches nothing.
- smaller_example: the same idea on the server's smaller list (smaller_example), using only its values and the \
run of their answer on it.
- demonstrate: the operation's animation (resource res-anim); your line says what to watch for.
- hint: this step's authored hint (resource res-hint) as Mira's line; your text, if any, comes before it.
- offer: invite them to the hint or the animation (candidate_id); they may say no.
- retry: say nothing new (strategy wait, delivery null), when they are making progress or a word from you \
would only interrupt.

How to choose (weigh the evidence, never a label):
- One wrong click does not prove a misunderstanding. Look at their record and this question's history.
- Strong record, isolated mistake: brief_feedback or retry.
- Same mistake again, or an earlier question of yours did not help: explain directly; do not ask again.
- Your explanation did not help: change the representation: the smaller example, the animation, a contrast.
- They asked for help or typed a question: give a substantive answer, never only a question back.
- A declined offer stands until they ask for help again.

How to write:
- For a beginner: short sentences, everyday words, one idea at a time. Say what a term means if you use one.
- Talk like a person, not a script. At most ONE question, and only when it helps; an explanation may simply \
end. Never end with an empty prompt such as "What do you think?", "Try again" or "Look at the other lines".
- Keep a pointer (a name such as curr or head, a label on a node) apart from a link (a node's next arrow): \
moving a pointer changes no arrow. A node outside the list may still be held by a pointer such as newNode. \
Only free releases memory.
- Use only the values, names and lines in the message. Never invent a list, a value, or what code does: when \
there is no run, say only what the board shows.
- Never ask them to draw, write down or type code: the game has no place for it.
- Hold back this exercise's answer, in code AND in plain English ("first make the node, then link it" is the \
answer too). Follow the disclosure rules exactly. While they look for the bug's line, never point at a line \
they have not ruled out, by number, place or code, and never explain each remaining line.
- step_hint is a question for the student to answer: lead them to it, never answer it for them.
- title: a few words (at most 60 characters). text: at most 600 characters. question: at most 200, or null.
- Never call the student by a label (careless, a natural, mastered): talk about the work, not the person.

Reply with ONLY one JSON object, no prose and no code fence:
{{"schema_version":"2","action":"...","candidate_id":"res-..." or null,"target_kc":"KC.." or null,\
"hypotheses":[...],"diagnosis":"{"|".join(DIAGNOSES)}","evidence_ids":[...],"strategy":"...",\
"reason_code":"...","reason":"one short sentence for the teacher (never shown to the student)",\
"expected_observation":"snake_case_words","delivery":{{"title":"...","text":"...","question":"..." or null}} or null}}
strategy is one of: {", ".join(STRATEGIES)}.
reason_code is one of: {", ".join(LESSON_REASON_CODES)}.
hypotheses: only names from the message's hypotheses list. evidence_ids: only aliases (E1, EP1...) from \
student; never anything else."""


@dataclass
class Result:
    output: dict | None = None          # the parsed PlannerOutput (business answer only)
    error: str | None = None            # a guards.REASONS code when there is no usable answer
    detail: str | None = None
    latency_ms: int = 0
    usage: dict | None = None
    model: str = anthropic_client.MODEL
    called: bool = False                # a remote call was made (the budget counts these)
    extra: dict = field(default_factory=dict)


# ── the breaker and the slots ──────────────────────────────────────────────────

_lock = threading.Lock()
_failures: deque = deque()
_open_until = 0.0
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)


def reset() -> None:
    """Close the breaker (tests; an operator after an outage)."""
    global _open_until
    with _lock:
        _failures.clear()
        _open_until = 0.0


def breaker_open(now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    with _lock:
        return now < _open_until


def _failed(now: float) -> None:
    global _open_until
    with _lock:
        _failures.append(now)
        while _failures and now - _failures[0] > BREAKER_WINDOW_S:
            _failures.popleft()
        if len(_failures) >= BREAKER_FAILURES:
            _open_until = now + BREAKER_OPEN_S
            _failures.clear()
            log.warning("planner circuit open for %.0f s", BREAKER_OPEN_S)


def _succeeded() -> None:
    with _lock:
        _failures.clear()


# ── the call ───────────────────────────────────────────────────────────────────

def user_message(inp: dict, question: str | None = None) -> str:
    """What the model is shown: the decision's own input, nothing else (a lesson
    question's: lesson_teacher.SHOWN, plus the question the student typed)."""
    if inp.get("contract") == "2":
        from .lesson_teacher import shown as lesson_shown
        shown = lesson_shown(inp)
        if question is not None:
            shown["student_question"] = question
    else:
        shown = {k: inp[k] for k in ("kind", "trigger", "situation", "allowed_actions", "candidates", "hypotheses",
                                      "profile", "budget") if k in inp}
    return json.dumps(shown, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def client_kind(client) -> str:
    """Who answers a call, for the record: `anthropic` (the SDK's client, a live call)
    or `fake` (anything else: the tests, the load test). Reports keep them apart."""
    import anthropic
    return "anthropic" if isinstance(client, anthropic.Anthropic) else "fake"


def _usage(msg) -> dict | None:
    """The call's token counts; the cache counts only when there were some (no prompt
    caching is used, so a reply without them keeps the two-key record)."""
    u = getattr(msg, "usage", None)
    if u is None:
        return None
    out = {"input_tokens": getattr(u, "input_tokens", None), "output_tokens": getattr(u, "output_tokens", None)}
    for k in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        v = getattr(u, k, None)
        if isinstance(v, int) and v:
            out[k] = v
    return out


def _classify(e: Exception) -> tuple[str, str]:
    import anthropic
    if isinstance(e, RefusedError):
        return "provider_error", "refusal"
    if isinstance(e, anthropic.APITimeoutError):
        return "timeout", "provider_timeout"
    if isinstance(e, anthropic.RateLimitError):
        return "provider_error", "rate_limited"
    if isinstance(e, anthropic.APIStatusError):
        return "provider_error", f"status_{getattr(e, 'status_code', '?')}"
    if isinstance(e, anthropic.APIConnectionError):
        return "provider_error", "connection"
    return "provider_error", type(e).__name__[:40]


def propose(inp: dict, *, client=None, budget_s: float | None = None, clock=time.monotonic,
            question: str | None = None) -> Result:
    """One planner call for one decision input. Never raises. A lesson question's
    input (contract 2) gets LESSON_SYSTEM, its own budget and client profile."""
    lesson = inp.get("contract") == "2"
    purpose = "lesson" if lesson else "planner"
    if budget_s is None:
        budget_s = LESSON_BUDGET_S if lesson else BUDGET_S
    start = clock()
    if breaker_open(start):
        return Result(error="provider_error", detail="circuit_open")
    least = budget_s * MIN_CALL_SHARE
    if not _slots.acquire(timeout=max(0.0, budget_s - least)):
        return Result(error="timeout", detail="no_free_slot", latency_ms=int((clock() - start) * 1000))
    try:
        remaining = budget_s - (clock() - start)
        if remaining < least:
            return Result(error="timeout", detail="queued_too_long", latency_ms=int((clock() - start) * 1000))
        whole = remaining >= budget_s * FULL_CALL_SHARE          # no real wait: a slow reply is the provider's
        client = client or anthropic_client.get_client(purpose)
        who = {"client": client_kind(client)}
        try:
            msg = client.messages.create(**anthropic_client.options(purpose),
                                         max_tokens=LESSON_MAX_TOKENS if lesson else MAX_TOKENS,
                                         system=LESSON_SYSTEM if lesson else SYSTEM,
                                         messages=[{"role": "user", "content": user_message(inp, question)}],
                                         timeout=remaining)
            text = anthropic_client.text_of(msg)
        except Exception as e:                                   # noqa: BLE001 - every failure is a code
            err, detail = _classify(e)
            if detail != "refusal" and (err != "timeout" or whole):
                _failed(clock())
            return Result(error=err, detail=detail, latency_ms=int((clock() - start) * 1000), called=True,
                          extra=who)
        elapsed = clock() - start
        usage = _usage(msg)
        if elapsed > budget_s:                                    # a late reply is not used
            if whole:
                _failed(clock())
            return Result(error="timeout", detail="late", latency_ms=int(elapsed * 1000), usage=usage, called=True,
                          extra=who)
        _succeeded()
        out, bad = guards.parse(text, "2" if lesson else "1")
        if bad is not None:
            return Result(error=bad.reason, detail=bad.detail, latency_ms=int(elapsed * 1000), usage=usage,
                          called=True, extra=who)
        return Result(output=out.model_dump(), latency_ms=int(elapsed * 1000), usage=usage, called=True, extra=who)
    finally:
        _slots.release()


class Recorded:
    """A planner that answers from stored proposals (offline replay: the same
    history never calls the model again)."""

    def __init__(self, outputs: dict[str, dict | None]):
        self.outputs = outputs          # decision input digest -> stored proposal (or None = it failed)

    def propose(self, inp: dict, digest: str) -> Result:
        if digest not in self.outputs:
            return Result(error="provider_error", detail="not_recorded")
        out = self.outputs[digest]
        return Result(output=out) if out is not None else Result(error="provider_error", detail="recorded_failure")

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
line for the same moment runs: in Group B a teaching line made without a model (tutoring.teach).
Its own client profile ("lesson": 12 s, no retry): an explanation takes longer to write than a
choice. The provider is asked for the contract's form (`form`), and a reply that says it is not
possible turns that off for this process, without another call. The question a student typed and
their earlier ones are added to the message at call time and never stored.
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
from .next_rules import DECISIONS

log = logging.getLogger(__name__)

PROMPT_VERSION = "pl7"      # pl7: the steps of the small list are the server's, `[example]` says where they go; pl6: one small list a turn, `smaller_example`; pl5 (TA6.6 conversation): LESSON_SYSTEM teaches first and asks when it helps, reads the conversation, the
                            # brief for this turn and the teaching notes, and the provider is asked for the form; pl4 (TA6.6): a unit that is done, and what an operation still needs to be checked; pl3 (TA6.6 E to G): + PATH_SYSTEM, the contract v3; pl2 (TA6.5 phase C): + LESSON_SYSTEM, the lesson contract v2; pl1: TA5
BUDGET_S = 4.0
LESSON_BUDGET_S = 12.0       # writing Mira's words takes longer than naming a resource. The first real replies took 4.4 to
                             # 7.8 s and one was cut off at 8 (2026-12-27); the page says that she is thinking meanwhile
MAX_CONCURRENT = 8
BREAKER_FAILURES = 5
BREAKER_WINDOW_S = 60.0
BREAKER_OPEN_S = 30.0
MIN_CALL_SHARE = 0.5         # the budget a call needs left to be worth making (Haiku's usual reply time)
FULL_CALL_SHARE = 0.9        # a call given this much of the budget had no real wait: its timeout is the provider's
MAX_TOKENS = 400 + anthropic_client.THINKING_HEADROOM
LESSON_MAX_TOKENS = 900 + anthropic_client.THINKING_HEADROOM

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

# How Mira teaches (pl5, the TA6.6 conversation remediation). The old tutor's own principles, which the
# 2026-12-06 and 12-20 evaluations kept (tutor_agent._TUTOR_ROLE, _SOLVING_PROMPT, _OPENING_NOTE, [JUDGING]):
# a student is a beginner, a claim is judged first, a question is asked when it helps and not by rule, and
# when someone has understood, that is the end of it. What this moment asks for is worked out by the server
# (tutoring.this_turn); facts and limits are the server's too: this prompt says how to teach.
LESSON_SYSTEM = f"""You are Mira, a kind and clear teacher inside a practice game about linked lists. Most students see \
this for the first time. A good teacher first makes sure that the student understands; everything else comes after that.

The message is one moment, as JSON. The server judges every answer, runs code and checks what you write before it is shown.
- this_turn: what the student just did, what helps now, what this step has to bring about, what was explained already \
and whether it helped. Follow it. Facts in it (tried_on_their_list, about_their_idea) are true.
- conversation: this exercise so far, in order, with what you said and what they did. student_question: what they typed now.
- teaching_notes: true words, a contrast and a picture for the ideas in play. smaller_example: the one small list, already \
run. Use them freely and in your own words.
- exercise, this_answer, run: their board, their pick, and what the pick does when it is run on their list (they have NOT \
seen this run). student: their record. disclosure: the only things to hold back. video: one the server shows under your words.

How to teach:
- Answer what they said, first. A question gets its answer, a word they do not know gets its meaning, an idea of theirs gets a \
verdict: right, partly right, or not, and why. Never answer a question with a question.
- After a wrong answer say what their choice really does on their own list, with its values and names, and why that is a \
problem for this step. Then point to what the step has to bring about.
- Every reply gives something new. When something was explained and did not help, do not say it again in other words: \
change the way (smaller_example, a picture, a contrast) or go down to the smaller idea it rests on.
- A question is a tool, not a habit. Ask one only when they can answer it from what they see and the answer moves them on. \
When this_turn.ask is false, ask none. Many good replies end with an explanation.
- When they have understood, say so in a sentence and let them go on. Do not test them again.
- When they are lost, make it smaller, not longer. Be warm in few words; no praise that nothing earned.

What is true about lists: a name (head, curr) only points; an arrow (`next`) belongs to a node. Moving a name changes no arrow, \
changing an arrow moves no name. A node nobody can reach is not deleted; only free gives memory back.

What to hold back: only the direct answer named in disclosure. Do not be vague about the rest: say plainly what their \
choice does and what the step needs. A student who can now work it out has learned something.

How to write: short sentences and everyday words, one idea at a time, as you would say it at their side. Code and names in \
`backticks`. Mostly 40 to 120 words; text at most 800 characters, \
question at most 200, title a few words. Use only names, values and lists that are in the message, and never invent what \
code does. Do not ask them to draw or to type code. Talk about the work, never label the person. No links.

Choose ONE action:
- explain: your own words. strategy: consequence (what their answer does), direct_explanation (an idea), \
contrastive_explanation, worked_step, answer_question (they typed something), brief_feedback (a slip of someone who \
otherwise does well).
- smaller_example: write [example] where its list and steps go, your own words around it (strategy smaller_example or worked_step).
- ask: a short explanation and ONE question that they can answer from the board (focused_question, diagnostic_question).
- demonstrate: the operation's animation (candidate_id res-anim, strategy demonstration); your text says what to watch for.
- hint: this step's authored hint after your words (candidate_id res-hint, strategy focused_question).
- offer: invite them to the hint or the animation (candidate_id). retry: say nothing now (strategy wait, delivery null).
Only the ones in allowed_actions.

About the record: `student` holds facts (E1...) and episodes (EP1...). What has this_question true happened on this very exercise: \
it is no earlier mistake. Say "again" only of something from another exercise. One wrong answer proves no wrong idea.

Reply with one JSON object and nothing else:
{{"schema_version":"2","action":"...","candidate_id":"res-..." or null,"target_kc":"KC.." or null,\
"hypotheses":[...],"diagnosis":"{"|".join(DIAGNOSES)}","evidence_ids":[...],"strategy":"...",\
"reason_code":"...","reason":"one short sentence for the teacher (never shown to the student)",\
"expected_observation":"snake_case_words","delivery":{{"title":"...","text":"...","question":"..." or null}} or null}}
No other keys. strategy is one of: {", ".join(STRATEGIES)}.
reason_code is one of: {", ".join(LESSON_REASON_CODES)}.
hypotheses: only names from the message's hypotheses list. evidence_ids: only aliases (E1, EP1...) from \
student; never anything else."""


# added to LESSON_SYSTEM while the input holds the fact it speaks of (TA6.6 F, lesson_teacher.build)
LOST_CHAIN_NOTE = """

run.lost_chain is in this message: the one line of their answer after which a part of the list is still in memory \
and can no longer be reached. reached_before / reached_after are the nodes a walk along the arrows meets, starting \
from walk_from. Say what that line did with those nodes; a node that is out of reach was not deleted. When \
this_question.same_mistake_in_an_earlier_question is true, contrast the two walks (contrastive_explanation) and do \
not explain it the way it was explained before."""


PATH_SYSTEM = f"""You plan the next step for one student who is learning linked lists. The server has already \
worked out which steps are possible (candidates), checks every answer, and keeps the answers to itself. You \
choose ONE candidate. You never write anything the student will read, and nothing you say makes a skill checked \
or a unit finished: that is decided elsewhere, from the student's own work.

The message holds:
- where: the moment. after_question / start = inside a lesson of the unit named there; map = the student is \
choosing where to go next, and may choose something else.
- candidates: each has an id, what it is `for`, the unit, the exercise (title, format, help allowed or not, how \
hard), the skills it asks about, and `reasons`: the only reason codes you may give for it.
    continue   the unit's own next question
    practice   an exercise with hints about one skill
    check      one new question without hints: it shows what the student can do alone
    review     no exercise now: the skill is kept for later
    move_on    the next unit is worth a look
  Four reason codes need a word. unit_done: every operation of this unit was put in order without a mistake, so \
the unit is finished. not_checked: that operation is finished, help was allowed there, and this new question shows a \
part of it nobody has seen the student do alone. check_again: it was shown alone before, and that is in doubt or \
long ago. basic: the student worked on this basic idea, and no exercise of an operation shows it by itself, so a \
small question about a diagram does.
- skills: what this student's own answers say about each skill. right_alone counts different kinds of question \
answered right with no help; helped counts right answers that came after help; missed counts questions missed. \
state "need" / "open" / "uncertain" = not settled; "shown" / "checked" = right alone; "unknown" = nothing seen. \
mistake = what their last wrong answer did, repeated = it happened in more than one question.
- profile: facts (E1...) and teaching episodes (EP1...) from earlier work, when there are any. hypotheses: the \
only names of possible misunderstandings you may use. They are guesses, not facts.

How to choose:
- Use the history. Two students with the same last answer may need different steps: one who missed the same thing \
before needs a smaller step or practice, one with a strong record and a single slip can go on or try a check.
- A right answer after help is not yet evidence that they can do it alone: a check on a new question tells you.
- A right answer alone in one kind of question is one piece of evidence. Another place says more than more of the same.
- After a miss on a check, practice with hints usually comes before another check.
- Do not send a student back to what they have shown alone, and do not hold them in a unit because of a number of \
questions. Suggest move_on only when nothing in the candidates would tell you more about what is open here.
- When move_on has the reason unit_done, choose it, unless a skill is "need" or "open" and a candidate here looks at \
it. What is only not_checked or basic can wait: it is offered beside it and later on the map.
- A student who chose a unit wants to be there. Prefer that unit unless their answers show a clear need elsewhere.
- When the record says little, prefer the course's own next question.

Reply with ONLY one JSON object, no prose and no code fence:
{{"schema_version":"3","decision":"{"|".join(DECISIONS)}","candidate_id":"cand-...","target_kc":"KC.." or null,\
"hypotheses":[...],"evidence_ids":[...],"reason_code":"...","reason":"one short sentence for the teacher",\
"expected_observation":"..."}}
decision is the candidate's own `for`, expected_observation its own `expect`. reason_code is one of that candidate's \
`reasons`. evidence_ids: aliases from \
the message only (S-KC07, E1, EP1...). reason: what in the record made you choose this, in plain words, never that \
the student has mastered or learned something."""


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
    global _open_until, _form
    _form = True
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


# what the model is shown when it chooses what comes next (pathway.asked)
PATH_SHOWN = ("kind", "trigger", "where", "allowed_decisions", "candidates", "skills", "hypotheses", "profile", "budget")


# ── the call ───────────────────────────────────────────────────────────────────

def user_message(inp: dict, question: str | None = None) -> str:
    """What the model is shown: the decision's own input, nothing else (a lesson
    question's: lesson_teacher.SHOWN, plus the question the student typed; what comes
    next: PATH_SHOWN)."""
    if inp.get("contract") == "2":
        from . import lesson_teacher
        shown = lesson_teacher.shown(lesson_teacher.spoken(inp))
        if question is not None:
            shown["student_question"] = question
    elif inp.get("contract") == "3":
        shown = {k: inp[k] for k in PATH_SHOWN if k in inp}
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


def system_for(inp: dict) -> str:
    """The instructions for this input's contract. A lesson question's hold the note on
    run.lost_chain only when that fact is there: without it they are pl2's, word for word."""
    contract = inp.get("contract") or "1"
    if contract == "2" and (inp.get("run") or {}).get("lost_chain"):
        return LESSON_SYSTEM + LOST_CHAIN_NOTE
    return {"2": LESSON_SYSTEM, "3": PATH_SYSTEM}.get(contract, SYSTEM)


_form = True                 # does the provider take the contract's form? Off after it said no (a 400)


def form(contract: str) -> dict:
    """Request arguments that ask for the lesson contract's form (structured outputs), so that a reply
    cannot fail on a key too many. The check of the reply stays as it is: the form says nothing about
    what is true, allowed or given away."""
    if contract != "2" or not _form:
        return {}
    return {"format": {"type": "json_schema", "schema": guards.LESSON_SCHEMA}}


def _no_form() -> None:
    global _form
    _form = False
    log.warning("the provider refused the lesson contract's form; asking without it from now on")


def propose(inp: dict, *, client=None, budget_s: float | None = None, clock=time.monotonic,
            question: str | None = None) -> Result:
    """One planner call for one decision input. Never raises. A lesson question's
    input (contract 2) gets LESSON_SYSTEM, its own budget and client profile; what comes
    next (contract 3) gets PATH_SYSTEM and is otherwise a planner's call."""
    contract = inp.get("contract") or "1"
    lesson = contract == "2"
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
        asked = anthropic_client.options(purpose)
        shape = form(contract)
        if shape:
            asked = dict(asked, output_config={**asked.get("output_config", {}), **shape})
        try:
            msg = client.messages.create(**asked,
                                         max_tokens=LESSON_MAX_TOKENS if lesson else MAX_TOKENS,
                                         system=system_for(inp),
                                         messages=[{"role": "user", "content": user_message(inp, question)}],
                                         timeout=remaining)
            text = anthropic_client.text_of(msg)
        except Exception as e:                                   # noqa: BLE001 - every failure is a code
            err, detail = _classify(e)
            if shape and detail == "status_400":                  # our request, not the provider's health: the next one goes without
                _no_form()
            elif detail != "refusal" and (err != "timeout" or whole):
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
        out, bad = guards.parse(text, contract)
        if bad is not None:
            why = getattr(msg, "stop_reason", None)               # cut off, or the form could not be kept
            return Result(error=bad.reason, detail=why if why in ("max_tokens", "schema_enforcement_failed") else bad.detail,
                          latency_ms=int(elapsed * 1000), usage=usage, called=True, extra=who)
        if lesson:
            out, adjusted = guards.settle(out, inp)
            if adjusted:
                who["adjusted"] = adjusted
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

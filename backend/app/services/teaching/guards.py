"""May a proposal run? (doc 7.3) Every check is the server's, before anything
reaches the student; a proposal that fails one does not run and the rule's own
proposal (computed from the same eligible set) runs in its place (doc 8.4).

Rejection reasons (doc 7.3 point 4), and what each covers here:
  invalid_schema     not one JSON object of PlannerOutput (unknown field, wrong enum, too
                     long), a hypothesis or skill that is not in the catalog's list, a
                     candidate on an action that names none, a between reason code the
                     student would read as the wrong "why" (actions.REASONS_FOR)
  stale              the run moved on (another move, a decline) before this could run
  unavailable        an action not allowed now, a candidate this decision never offered,
                     a purpose the item may not be served for, a transfer on a seen item,
                     help after "I'll fix it myself", a demo or question already used,
                     the plan's decision budget spent
  evidence_mismatch  an evidence id the context never contained (another student's, a
                     later fact, a chat line, an invented one)
  assessment_locked  content help while a check (transfer / challenge / retention check /
                     prediction) is on screen
  unsafe_content     the finished program before the student was wrong again after help,
                     or a link / markup / code in the planner's text fields
  bank_gap           an item was needed and there is none
  provider_error     the model could not be reached, refused, or the circuit is open
  timeout            no answer inside the budget

A lesson question in Group B (TA6.5 phase C, contract v2: `LessonOutput`, `check_lesson`)
adds Mira's own words, `delivery`, checked line by line (delivery.py) before they show:
  too_long / ungrounded / overclaim / vague / repeated   see delivery.py (unsafe_content
                     there too: the answer early, a link); `repeated` also covers the
                     strategy that just failed on this step chosen again (asking a
                     failed question again in other words is not a new move)

Only the business answer is checked and kept; no reasoning is asked for.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import catalog, delivery
from .actions import (ACTIONS, DIAGNOSES, HELP, LESSON_ACTIONS, LESSON_REASON_CODES, LESSON_STRATEGIES,
                      NEEDS_CANDIDATE, PURPOSE, QUESTION_STRATEGIES, REASON_CODES, STRATEGIES, reason_fits)
from .memory import verify_refs

VERSION = "g2"          # g2 (TA6.5 phase C): the lesson contract v2 and Mira's words checked; g1: TA5
REASONS = ("invalid_schema", "stale", "unavailable", "evidence_mismatch", "assessment_locked",
           "unsafe_content", "bank_gap", "provider_error", "timeout", "model_off",
           "too_long", "ungrounded", "overclaim", "vague", "repeated")


class PlannerOutput(BaseModel):
    """The planner's whole answer (doc 7.3's example). Unknown fields are refused."""
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1"]
    action: Literal[ACTIONS]                                         # type: ignore[valid-type]
    candidate_id: str | None = Field(None, max_length=48, pattern=r"^(cand|res)-[A-Za-z0-9_-]{1,44}$")
    target_kc: str | None = Field(None, pattern=r"^KC\d{2}$")
    hypotheses: list[Annotated[str, Field(max_length=48)]] = Field(default_factory=list, max_length=4)
    evidence_ids: list[Annotated[str, Field(max_length=16)]] = Field(default_factory=list, max_length=8)
    reason_code: Literal[REASON_CODES]                               # type: ignore[valid-type]
    reason: str = Field("", max_length=300)
    expected_observation: str = Field("", max_length=80, pattern=r"^[a-z0-9_]*$")


@dataclass
class Verdict:
    ok: bool
    reason: str | None = None
    detail: str | None = None

    def as_dict(self) -> dict:
        return {"ok": self.ok, "reason": self.reason, "detail": self.detail}


def reject(reason: str, detail: str | None = None) -> Verdict:
    assert reason in REASONS, reason
    return Verdict(False, reason, detail)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class Delivery(BaseModel):
    """Mira's words as the model wrote them (lengths: delivery.py, reason too_long)."""
    model_config = ConfigDict(extra="forbid")
    title: str = Field("", max_length=400)
    text: str = Field("", max_length=4000)
    question: str | None = Field(None, max_length=1000)


class LessonOutput(BaseModel):
    """The lesson contract v2 (TA6.5 section 7.1): one action, how it is meant
    (strategy, diagnosis), the evidence, and Mira's words. The teacher's `reason` is
    never shown to the student."""
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["2"]
    action: Literal[LESSON_ACTIONS]                                  # type: ignore[valid-type]
    candidate_id: str | None = Field(None, max_length=48, pattern=r"^res-[A-Za-z0-9_-]{1,44}$")
    target_kc: str | None = Field(None, pattern=r"^KC\d{2}$")
    hypotheses: list[Annotated[str, Field(max_length=48)]] = Field(default_factory=list, max_length=4)
    diagnosis: Literal[DIAGNOSES] = "unclear"                        # type: ignore[valid-type]
    evidence_ids: list[Annotated[str, Field(max_length=16)]] = Field(default_factory=list, max_length=8)
    strategy: Literal[STRATEGIES]                                    # type: ignore[valid-type]
    reason_code: Literal[LESSON_REASON_CODES]                        # type: ignore[valid-type]
    reason: str = Field("", max_length=300)
    expected_observation: str = Field("", max_length=80, pattern=r"^[a-z0-9_]*$")
    delivery: Delivery | None = None


def parse(text: str | None, contract: str = "1") -> tuple[BaseModel | None, Verdict | None]:
    """The model's reply text -> its answer, or invalid_schema. Exactly one JSON
    object (a code fence around it is tolerated); anything else is refused.
    `contract` "2" = a lesson question's (LessonOutput)."""
    if not text or not text.strip():
        return None, reject("invalid_schema", "empty")
    raw = _FENCE.sub("", text.strip())
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return None, reject("invalid_schema", "not_json")
    if not isinstance(obj, dict):
        return None, reject("invalid_schema", "not_an_object")
    try:
        return (LessonOutput if contract == "2" else PlannerOutput)(**obj), None
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(x) for x in first.get("loc") or ()) or "?"
        return None, reject("invalid_schema", f"{where}:{first.get('type')}"[:60])


# a link, markup, or an assignment written as code (the answer itself, e.g. `curr.next = newNode`)
_UNSAFE = re.compile(r"https?://|www\.|<\s*/?\s*[a-z][^>]*>|\b[A-Za-z_][\w.]*\s*=\s*[A-Za-z_(]", re.I)


def check(out: PlannerOutput, inp: dict) -> Verdict:
    """The proposal against the decision's own input (the candidates, the allowed
    actions, the hypotheses and the context trace it was given). The run's revision
    is checked again when it executes (stale)."""
    action = out.action
    cards = {c["id"]: c for c in inp.get("candidates") or []}
    in_item = inp.get("kind") == "in_item"
    if inp.get("check") and action in HELP:
        return reject("assessment_locked", "check_on_screen")
    if action not in (inp.get("allowed_actions") or ()):
        return reject("unavailable", "action_not_allowed")
    if (inp.get("budget") or {}).get("decisions_left", 1) <= 0 and action not in ("pause", "finish", "retry", "back"):
        return reject("unavailable", "budget")
    if inp.get("declined") and action in HELP:
        return reject("unavailable", "declined")
    unknown_h = [h for h in out.hypotheses if h not in (inp.get("hypotheses") or ())]
    if unknown_h:
        return reject("invalid_schema", "unknown_hypothesis")
    if out.target_kc and out.target_kc not in catalog.kcs():
        return reject("invalid_schema", "unknown_kc")
    missing = verify_refs(inp.get("trace") or {}, list(out.evidence_ids))
    if missing:
        return reject("evidence_mismatch", "not_in_context")
    if _UNSAFE.search(out.reason or "") or _UNSAFE.search(out.expected_observation or ""):
        return reject("unsafe_content", "text")
    if not in_item and not reason_fits(action, out.reason_code):
        return reject("invalid_schema", "reason_code_mismatch")     # the student would read a wrong "why"

    if action in NEEDS_CANDIDATE:
        if not cards and not in_item:
            return reject("bank_gap", "no_candidates")
        if not out.candidate_id:
            return reject("unavailable", "missing_candidate")
        card = cards.get(out.candidate_id)
        if card is None:
            return reject("unavailable", "no_such_candidate")
        if in_item:
            res = (inp.get("resources") or {}).get(out.candidate_id) or card     # the server's own record
            if action != "offer" and card.get("action") != action:
                return reject("unavailable", "wrong_resource")
            if (card.get("reveals_answer") or res.get("reveals_answer")) and not inp.get("reveal_ok"):
                return reject("unsafe_content", "answer_early")
            if res.get("ref") in (inp.get("helped") or ()) and res.get("action") != "explain":
                return reject("unavailable", "repeated")
        else:
            purpose = PURPOSE.get(action)
            if purpose is None or action not in card.get("purposes", ()) and not (
                    action == "assess" and "assess" in card.get("purposes", ())):
                return reject("unavailable", "purpose_not_allowed")
            if action in ("transfer", "challenge") and not card.get("independent_ok"):
                return reject("unavailable", "no_independent_family")
            if out.target_kc and card.get("skills") and out.target_kc not in card["skills"]:
                return reject("unavailable", "target_not_measured")
    elif out.candidate_id is not None:                  # back / retry / pause / finish name nothing
        return reject("invalid_schema", "unexpected_candidate")
    return Verdict(True)


def check_lesson(out: LessonOutput, inp: dict) -> Verdict:
    """A lesson proposal against its own input (lesson_teacher.build): the action is
    allowed now, its strategy fits it, it names only a resource it was offered, its
    hypotheses and evidence were given, it does not ask again the way that just
    failed, and Mira's words pass delivery.check."""
    action = out.action
    if action not in (inp.get("allowed_actions") or ()):
        return reject("unavailable", "action_not_allowed")
    if (inp.get("budget") or {}).get("decisions_left", 1) <= 0 and action != "retry":
        return reject("unavailable", "budget")
    if out.strategy not in LESSON_STRATEGIES.get(action, ()):
        return reject("invalid_schema", "strategy_mismatch")
    unknown_h = [h for h in out.hypotheses if h not in (inp.get("hypotheses") or ())]
    if unknown_h:
        return reject("invalid_schema", "unknown_hypothesis")
    if out.target_kc and out.target_kc not in catalog.kcs():
        return reject("invalid_schema", "unknown_kc")
    if verify_refs(inp.get("trace") or {}, list(out.evidence_ids)):
        return reject("evidence_mismatch", "not_in_context")
    if _UNSAFE.search(out.reason or "") or _UNSAFE.search(out.expected_observation or ""):
        return reject("unsafe_content", "text")
    refs = inp.get("resource_refs") or {}
    if action in ("demonstrate", "hint"):
        if out.candidate_id not in refs or refs[out.candidate_id] != action:
            return reject("unavailable", "wrong_resource")
    elif action == "offer":
        if out.candidate_id not in refs:
            return reject("unavailable", "no_such_candidate")
    elif out.candidate_id is not None:
        return reject("invalid_schema", "unexpected_candidate")
    failed = inp.get("failed_strategy")
    if failed and (out.strategy == failed or (out.strategy in QUESTION_STRATEGIES and failed in QUESTION_STRATEGIES)):
        return reject("repeated", "strategy")
    d = out.delivery.model_dump() if out.delivery is not None else None
    if action == "retry":
        if d and any((d.get(k) or "").strip() for k in ("title", "text", "question")):
            return reject("invalid_schema", "quiet_turn_with_words")
        return Verdict(True)
    if action == "ask" and not (d and (d.get("question") or "").strip()):
        return reject("invalid_schema", "ask_without_question")
    needs = action in ("explain", "ask", "smaller_example")
    bad = delivery.check(d, inp.get("guard") or {}, stuck=bool(inp.get("stuck")), needs_words=needs)
    if bad is not None:
        return reject(*bad)
    return Verdict(True)

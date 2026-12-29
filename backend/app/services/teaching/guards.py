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
adds Mira's own words, `delivery`, checked line by line (delivery.py) before they show. The
request asks the provider for exactly this form (`LESSON_SCHEMA`), and what is only a matter of
form is put right here, never refused (`parse`: a key that says null; `settle`: a line a little
too long, a question that has no place in this turn). What was changed is on record (`adjusted`):
  too_long / ungrounded / overclaim / vague / repeated   see delivery.py (unsafe_content
                     there too: the answer early, a link); `repeated` also covers the
                     strategy that just failed on this step chosen again (asking a
                     failed question again in other words is not a new move)

Only the business answer is checked and kept; no reasoning is asked for.

What comes next, in Group B (TA6.6 phases E to G, contract v3: `PathOutput`, `check_path`): the
model names one card the server offered and one of that card's own reasons. It writes nothing a
learner reads, so nothing it says can make an exercise eligible, a skill checked or a unit done:
  unavailable        a card that was not offered, or a decision that is not that card's
  invalid_schema     a reason this record does not give for that card
  overclaim          its sentence for the teacher labels the student or says a skill is mastered
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import catalog, concepts, delivery
from .actions import (ACTIONS, DIAGNOSES, HELP, LESSON_ACTIONS, LESSON_REASON_CODES, LESSON_STRATEGIES,
                      NEEDS_CANDIDATE, PURPOSE, QUESTION_STRATEGIES, REASON_CODES, STRATEGIES, reason_fits)
from .memory import BANNED, verify_refs
from .next_rules import DECISIONS
from .next_step import REASONS as PATH_REASONS

VERSION = "g9"          # g9: a reply may not say of lists in general what the catalog rules out ("NULL is another node", misstatements.contradicts). g8: the way that was chosen, and the list they asked for, are read off the words for every idea (delivery.explains); two numbers of a list are no example. g7: the steps of the small list are put in as the server ran them (`_with_steps`), and words about them are held against the step. g6: the small list a reply may speak of is the one it was given and the fallback shows. g5: a reply is held against what their own list says and what they asked to see (`must`). g4 (TA6.6 conversation): the form is asked of the provider and small faults of form are put right; a direct
                        # answer is refused, an explanation is not (delivery.py). g3 (TA6.6 E to G): the contract v3, what comes next; g2 (TA6.5 phase C): the lesson contract v2 and Mira's words checked; g1: TA5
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


def _maybe(kind: dict) -> dict:
    return {"anyOf": [kind, {"type": "null"}]}


_TEXT = {"type": "string"}
# The form of LessonOutput as the provider enforces it (structured outputs). One schema for every
# lesson call: what is allowed at this moment is in the message and is checked here. No lengths and
# no patterns: the provider does not take them, `parse` and delivery.py look at those
LESSON_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["schema_version", "action", "candidate_id", "target_kc", "hypotheses", "diagnosis", "evidence_ids", "strategy",
                 "reason_code", "reason", "expected_observation", "delivery"],
    "properties": {
        "schema_version": {"type": "string", "enum": ["2"]},
        "action": {"type": "string", "enum": list(LESSON_ACTIONS)},
        "candidate_id": _maybe(_TEXT), "target_kc": _maybe(_TEXT),
        "hypotheses": {"type": "array", "items": _TEXT}, "diagnosis": {"type": "string", "enum": list(DIAGNOSES)},
        "evidence_ids": {"type": "array", "items": _TEXT},
        "strategy": {"type": "string", "enum": list(STRATEGIES)},
        "reason_code": {"type": "string", "enum": list(LESSON_REASON_CODES)},
        "reason": _TEXT, "expected_observation": _TEXT,
        "delivery": _maybe({"type": "object", "additionalProperties": False, "required": ["title", "text", "question"],
                            "properties": {"title": _TEXT, "text": _TEXT, "question": _maybe(_TEXT)}}),
    },
}


class PathOutput(BaseModel):
    """The contract v3 (TA6.6 E to G): one of the cards on offer, why, and on what evidence.
    No words for the learner: the server says the reason (next_step.reason_text)."""
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["3"]
    decision: Literal[DECISIONS]                                     # type: ignore[valid-type]
    candidate_id: str = Field(max_length=49, pattern=r"^cand-[A-Za-z0-9_-]{1,44}$")
    target_kc: str | None = Field(None, pattern=r"^KC\d{2}$")
    hypotheses: list[Annotated[str, Field(max_length=48)]] = Field(default_factory=list, max_length=4)
    evidence_ids: list[Annotated[str, Field(max_length=16)]] = Field(default_factory=list, max_length=8)
    reason_code: Literal[PATH_REASONS]                               # type: ignore[valid-type]
    reason: str = Field("", max_length=300)
    expected_observation: str = Field("", max_length=80, pattern=r"^[a-z0-9_]*$")


OUTPUTS = {"1": PlannerOutput, "2": LessonOutput, "3": PathOutput}


def parse(text: str | None, contract: str = "1") -> tuple[BaseModel | None, Verdict | None]:
    """The model's reply text -> its answer, or invalid_schema. Exactly one JSON
    object (a code fence around it is tolerated); anything else is refused.
    `contract`: "2" = a lesson question's (LessonOutput), "3" = what comes next (PathOutput)."""
    if not text or not text.strip():
        return None, reject("invalid_schema", "empty")
    raw = _FENCE.sub("", text.strip())
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return None, reject("invalid_schema", "not_json")
    if not isinstance(obj, dict):
        return None, reject("invalid_schema", "not_an_object")
    if contract == "2":
        obj = _tidy(obj)
    try:
        return OUTPUTS[contract](**obj), None
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(x) for x in first.get("loc") or ()) or "?"
        return None, reject("invalid_schema", f"{where}:{first.get('type')}"[:60])


def _tidy(obj: dict) -> dict:
    """What a lesson reply may get wrong without saying anything wrong: a key the contract does not
    have that says null (8 of the first 19 real replies had one, and nothing else was the matter), an
    empty string or "null" where nothing is meant, notes for the teacher that are too long. A key that
    says something the contract does not know is still refused: nobody would have checked it."""
    known = set(LessonOutput.model_fields)
    out = {k: v for k, v in obj.items() if k in known or v is not None}
    d = out.get("delivery")
    if isinstance(d, dict):
        out["delivery"] = {k: v for k, v in d.items() if k in Delivery.model_fields or v is not None}
        for k in ("title", "text"):
            if k in out["delivery"] and out["delivery"][k] is None:
                out["delivery"][k] = ""
        if out["delivery"].get("question") in ("", "null"):
            out["delivery"]["question"] = None
    for k in ("candidate_id", "target_kc"):
        if out.get(k) in ("", "null", "none", "None"):
            out[k] = None
    if isinstance(out.get("reason"), str):
        out["reason"] = out["reason"][:300]
    if isinstance(out.get("expected_observation"), str) and not re.fullmatch(r"[a-z0-9_]{0,80}", out["expected_observation"]):
        out["expected_observation"] = re.sub(r"[^a-z0-9]+", "_", out["expected_observation"].lower()).strip("_")[:80]
    for k, most in (("hypotheses", 4), ("evidence_ids", 8)):
        if isinstance(out.get(k), list):
            out[k] = out[k][:most]
    return out


def settle(out: LessonOutput, inp: dict) -> tuple[LessonOutput, list[str]]:
    """The proposal as it will be checked and shown, and what was changed on it. Only what makes a
    good reply usable as it is meant, and only by leaving something out. The one thing put in is the
    server's own: the small list with its steps (`_with_steps`).
      own_steps_replaced she numbered the steps of the small list herself: the run's stand there instead
      question_dropped   a question where this turn has no place for one (`this_turn.ask` is false:
                         they are lost, asked what a word means, want the answer, or have understood)
      shortened          a line a little over the limit ends after its last whole sentence that fits
      title_dropped      a title that is too long gives way to the server's own
      ask_is_explain     "ask" where this turn has no place for a question, with an explanation in it: it
                         is that explanation (every check of an explanation applies to it)
      candidate_dropped  a resource named beside an action that uses none: the action and its words stand
      note_dropped       a note for the teacher with code or a link in it: nobody but the teacher reads
                         it, so it goes, and the line for the student is checked on its own
    """
    d = out.delivery
    done: list[str] = []
    if _UNSAFE.search(out.reason or "") or _UNSAFE.search(out.expected_observation or ""):
        out = out.model_copy(update={"reason": "", "expected_observation": ""})
        done.append("note_dropped")
    if out.candidate_id is not None and out.action not in ("demonstrate", "hint", "offer"):
        out = out.model_copy(update={"candidate_id": None})
        done.append("candidate_dropped")
    if d is None:
        return out, done
    title, text, question = d.title or "", (d.text or "").strip(), (d.question or "").strip() or None
    if question and text and ((inp.get("this_turn") or {}).get("ask") is False or len(question) > delivery.MAX_QUESTION):
        question = None
        done.append("question_dropped")
    if (out.action == "ask" and question is None and (inp.get("this_turn") or {}).get("ask") is False
            and "ask" not in (inp.get("allowed_actions") or []) and len(text.split()) >= 20 and not text.endswith("?")):
        out = out.model_copy(update={"action": "explain", "strategy": "direct_explanation"})
        done.append("ask_is_explain")
    if delivery.MAX_TEXT < len(text) <= 2 * delivery.MAX_TEXT:
        cut = _shorter(text, delivery.MAX_TEXT)
        if cut:
            text = cut
            done.append("shortened")
    text, more = _with_steps(text, out.action == "smaller_example" or _begins_it(text, inp), inp.get("smaller_example"))
    done += [x for x in more if x not in done]
    title, question = _HERE.sub("", title).strip(), _HERE.sub("", question or "").strip() or None
    if len(title) > delivery.MAX_TITLE:
        title = ""
        done.append("title_dropped")
    return out.model_copy(update={"delivery": Delivery(title=title, text=text, question=question)}), done


def _shorter(text: str, most: int) -> str | None:
    """Up to the last whole sentence that fits; None when that would leave too little of it."""
    cut = text[:most]
    end = max(cut.rfind(x) for x in (". ", ".\n", "! ", "? ", "!\n", "?\n"))
    return cut[:end + 1] if end >= most // 2 else None


_HERE = re.compile(r"[ \t]*`?\[example\]`?[ \t]*:?", re.I)
_NUMBERED = re.compile(r"^\s*\d+[.)]\s")


def _begins_it(text: str, inp: dict) -> bool:
    """Does she speak of the small list on a turn that has to show it? Then its steps belong there."""
    must = inp.get("must") or {}
    ex = (must.get("shows") or {}).get("example")
    return bool(ex) and (bool(must.get("other_list")) or (must.get("how") or {}).get("method") == "example") and delivery.names_list(text, ex["values"])


def _with_steps(text: str, shows: bool, ex: dict | None) -> tuple[str, list[str]]:
    """Her words with the small list as the server ran it: where she wrote `[example]`, in place of steps
    she numbered herself, else (`shows`: this reply has to show it) after her words. `ex`: what she was given of it."""
    done: list[str] = []
    if not ex:
        return _HERE.sub(" ", text).strip(), done
    values = {int(n) for n in re.findall(r"\d+", ex["list"])}
    rows: list[str | None] = []                          # None: the steps go here
    for ln in _HERE.sub("\n[example]\n", text).split("\n"):
        own = bool(_NUMBERED.match(ln)) and (any(delivery._has(st["code"], ln) for st in ex["steps"])
                                             or bool(values & {int(n) for n in re.findall(r"\d+", _NUMBERED.sub("", ln))}))
        if own and "own_steps_replaced" not in done:
            done.append("own_steps_replaced")
        if not own and ln.strip() != "[example]":
            rows.append(ln)
        elif None not in rows:
            rows.append(None)
    if None not in rows:
        if not shows:
            return text, done
        rows.append(None)
    k = rows.index(None)
    before, after = ("\n".join(part).strip() for part in (rows[:k], rows[k + 1:]))
    named = ex["list"].removeprefix("head → ") in re.sub(r"\s*(?:→|->)\s*", " → ", before.replace("`", ""))
    shown = concepts.example_text(ex, intro=not named, see=not after)
    room = delivery.MAX_TEXT - len(before) - len(shown) - 2
    if len(after) > room:                                # the steps are whole; her words around them give way
        after = _shorter(after, max(room, 0)) or ""
        done.append("shortened")
    return "\n".join(x for x in (before, shown, after) if x), done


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


def check_path(out: PathOutput, inp: dict) -> Verdict:
    """What the model wants next against what it was offered (pathway.asked). The card says what
    will be asked, for what purpose and how hard; the model only picks it, and may give one of
    the reasons this learner's record gives for it."""
    cards = {c["id"]: c for c in inp.get("candidates") or []}
    if (inp.get("budget") or {}).get("decisions_left", 1) <= 0:
        return reject("unavailable", "budget")
    if out.decision not in (inp.get("allowed_decisions") or ()):
        return reject("unavailable", "action_not_allowed")
    card = cards.get(out.candidate_id)
    if card is None:
        return reject("unavailable", "no_such_candidate")
    if card["for"] != out.decision:
        return reject("unavailable", "purpose_not_allowed")
    if out.reason_code not in card["reasons"]:
        return reject("invalid_schema", "reason_code_mismatch")
    if any(h not in (inp.get("hypotheses") or ()) for h in out.hypotheses):
        return reject("invalid_schema", "unknown_hypothesis")
    if out.target_kc and out.target_kc not in catalog.kcs():
        return reject("invalid_schema", "unknown_kc")
    if out.target_kc and card.get("asks") and out.target_kc not in card["asks"]:
        return reject("unavailable", "target_not_measured")
    skills = (inp.get("trace") or {}).get("skills") or {}
    if [r for r in verify_refs(inp.get("trace") or {}, list(out.evidence_ids)) if r not in skills]:
        return reject("evidence_mismatch", "not_in_context")
    if _UNSAFE.search(out.reason or "") or _UNSAFE.search(out.expected_observation or ""):
        return reject("unsafe_content", "text")
    if BANNED.search(out.reason or ""):
        return reject("overclaim", "claims_mastery")
    return Verdict(True)


def check_lesson(out: LessonOutput, inp: dict) -> Verdict:
    """A lesson proposal against its own input (lesson_teacher.build): the action is
    allowed now, its strategy fits it, it names only a resource it was offered, its
    hypotheses and evidence were given, it does not ask again the way that just
    failed, and Mira's words pass delivery.check."""
    action = out.action
    must = inp.get("must") or {}
    if must.get("other_list") and action in delivery.NOT_ANOTHER_LIST:
        return reject("unavailable", "their_own_exercise")
    if must.get("how") and action in delivery.NOT_ANOTHER_LIST:
        return reject("unavailable", "not_the_way_chosen")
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
    asked = inp.get("trigger")
    if needs and (asked == "question" or (asked == "help" and action != "ask")):       # they asked: they get an answer
        missing = delivery.answers(d, inp.get("guard") or {}, inp.get("asked_about") or (), concepts.patterns(inp.get("asked_ideas") or ()))
        if missing:
            return reject("vague", missing)
    broken = delivery.keeps(d, must)
    if broken is not None:
        return reject(*broken)
    return Verdict(True)

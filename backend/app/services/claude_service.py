"""
AI question generation — dispatches to question_registry based on mastery spec.
"""
import logging
from .rand import random

from .anthropic_client import get_client
from . import anthropic_client

from .question_spec import select_spec
from .question_registry import ai_can_target, get_handler
from .static_questions import consider_for, step_hints_for

logger = logging.getLogger(__name__)

_client = get_client("generation")

MAX_RETRIES = 3

OP_META: dict[str, dict] = {
    "insertAtHead":     {"title": "Insert at Head",         "needsValue": True,  "needsPosition": False, "minNodes": 1},
    "insertAtTail":     {"title": "Insert at Tail",         "needsValue": True,  "needsPosition": False, "minNodes": 1},
    "removeAtHead":     {"title": "Remove at Head",         "needsValue": False, "needsPosition": False, "minNodes": 2},
    "removeAtTail":     {"title": "Remove Last Node",       "needsValue": False, "needsPosition": False, "minNodes": 2},
    "insertIntoEmpty":  {"title": "Insert into Empty List", "needsValue": True,  "needsPosition": False, "minNodes": 0, "startsEmpty": True},
    "deleteEntireList": {"title": "Delete Entire List",     "needsValue": False, "needsPosition": False, "minNodes": 2},
    "insertAtPosition": {"title": "Insert at Position",     "needsValue": True,  "needsPosition": True,  "minNodes": 2},
    "removeAtPosition": {"title": "Remove at Position",     "needsValue": False, "needsPosition": True,  "minNodes": 3},
    "reverseList":      {"title": "Reverse Linked List",    "needsValue": False, "needsPosition": False, "minNodes": 2},
    "mergeSortedLists": {"title": "Merge Two Sorted Lists", "needsValue": False, "needsPosition": False, "minNodes": 0, "isMerge": True},
    "detectCycle":      {"title": "Linked List Cycle",      "needsValue": False, "needsPosition": False, "minNodes": 3},
    "sortList":         {"title": "Sort Linked List",       "needsValue": False, "needsPosition": False, "minNodes": 3},
}


def _call_model(prompt: str) -> str:
    msg = _client.messages.create(
        **anthropic_client.options("generation"),
        max_tokens=1200 + anthropic_client.THINKING_HEADROOM,
        messages=[{"role": "user", "content": prompt}],
    )
    return anthropic_client.text_of(msg)   # raises RefusedError on a refusal (generate_question retries it)


def run_generation_test(operation: str, n: int = 10, emotion: str = "engaged") -> dict:
    """Generate N questions and report pass rate. Used by /api/gm/test-generation."""
    results = []
    for i in range(n):
        try:
            q = generate_question(operation, emotion, type_unlocked=2)
            results.append({
                "attempt": i + 1, "status": "pass",
                "question_type": q.get("question_type"),
                "difficulty": q.get("difficulty"),
                "pseudocode_steps": len(q.get("pseudocode", [])),
            })
        except Exception as e:
            results.append({"attempt": i + 1, "status": "fail", "error": str(e)})
    passes = sum(1 for r in results if r["status"] == "pass")
    return {
        "operation": operation, "emotion": emotion, "model": anthropic_client.MODEL,
        "total": n, "passes": passes, "pass_rate": f"{passes / n * 100:.0f}%",
        "results": results,
    }


def generate_question(
    operation: str,
    emotion: str = "engaged",
    type_unlocked: int = 1,
    intra_difficulty: int | None = None,
    variant_seed: int = 0,
    target_misconception: str | None = None,
    static_only: bool = False,
) -> dict:
    """
    Generate a question whose type is chosen based on the student's unlocked level.
    intra_difficulty (state axis) sets the within-type difficulty. Falls back to
    static on repeated failures. variant_seed rotates static content variants.

    target_misconception: the item must show it — authored content is chosen for
    it, AI output is checked for it by execution (R4). The payload's
    `target_misconception` says whether that was achieved (None = not).
    static_only: authored content only, no model call (remediation serves these).
    """
    meta = OP_META.get(operation)
    if not meta:
        raise ValueError(f"Unknown operation: {operation}")

    spec    = select_spec(operation, emotion, type_unlocked, intra_difficulty, variant_seed,
                          target_misconception)
    handler = get_handler(spec.type)
    if target_misconception:
        meta = {**meta, "target_misconception": target_misconception}

    # fill_blank is a structured beginner exercise — static is more reliable than AI here.
    # A target the model can't be aimed at (swap / delete) is authored content or nothing.
    if spec.type == "fill_blank" or static_only or (
            target_misconception and not ai_can_target(operation, target_misconception)):
        q = handler.build_static(operation, spec)
        return _finalize(q, operation, spec)

    last_error = ""
    for attempt in range(1, MAX_RETRIES + 1):
        prompt = handler.build_prompt(operation, meta, spec)
        if last_error:
            prompt += f"\n\nPrevious attempt failed: {last_error}\nReturn valid JSON only."
        try:
            raw = _call_model(prompt)
        except anthropic_client.RefusedError:
            last_error = "the request was declined; produce the JSON the prompt asks for"
            logger.warning("generate_question attempt %d/%d: model declined", attempt, MAX_RETRIES)
            continue
        except Exception as e:   # API error / timeout: the same call fails again, so take the static item now
            logger.warning("generate_question: model call failed (%s: %s), using static fallback",
                           type(e).__name__, e)
            break
        try:
            q = handler.validate(raw, operation, meta)
            if target_misconception:
                q["target_misconception"] = target_misconception   # R4 passed in validate
            return _finalize(q, operation, spec)
        except Exception as e:
            last_error = str(e)
            logger.warning("generate_question attempt %d/%d failed: %s", attempt, MAX_RETRIES, last_error)

    logger.warning("All retries failed for '%s' (%s), using static fallback", operation, spec.type)
    fallback = handler.build_static(operation, spec)
    return _finalize(fallback, operation, spec)


def _finalize(q: dict, operation: str, spec) -> dict:
    """Fields every question carries regardless of generation path."""
    q["difficulty"]    = spec.difficulty
    q["question_type"] = spec.type
    q.setdefault("target_misconception", None)
    q["consider"]      = random.choice(consider_for(operation))  # analysis-card extension question
    q["step_hints"]    = step_hints_for(operation)               # per-line hints (parallel to pseudocode)
    return q

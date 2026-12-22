"""Teacher read model shared by the dashboard and the synthetic demo.

Uses actual controller decisions. No grade, inference or model call at read
time. This payload must never go to the student's /current or /act routes.
"""
from pydantic import BaseModel, Field

from . import adaptive_controller as ac
from .adaptive_lessons import TASKS

SKILLS = {
    "K1": "Read a node and move a pointer",
    "K2": "Variables and next links",
    "K3": "Traversal and stopping conditions",
    "K4": "Order and preserving a reference",
}
HYPOTHESES = {
    "create": "The learner may expect creating a node to attach it automatically.",
    "move": "The learner may expect moving curr to change the node’s next link.",
    "head": "The learner may be moving the list’s entry point instead of editing the last link.",
    "slip": "Both predictions were correct. An accidental choice or a coding slip is possible.",
}
ENTRY_REASONS = {
    "D1a": "Try following one visible arrow to separate diagram reading from code tracing.",
    "D2": "The learner followed an arrow. Check whether assigning a variable changes a link.",
    "D3": "Check loop traversal separately before choosing a starting point.",
    "D2a": "The first assignment was unclear. Try assigning NULL to isolate the effect on a link.",
    "D3a": "Check one loop condition to distinguish reading the guard from tracing repeated steps.",
    "D4": "The first three checks passed. Test whether overwriting head loses a reference.",
}
ROUTE_REASONS = {
    "read": "Neither pointer check was conclusive. Model one move before asking the learner to try it.",
    "move": "The learner can follow a visible arrow. Practice the corresponding line of code.",
    "two_node": "Both assignment checks were inconclusive. Start with one editable arrow.",
    "pair_code": "The learner traced p = NULL correctly but missed p = q. Check the difference between moving a variable and changing a link.",
    "guard": "Both loop checks were inconclusive. Start with one evaluation of the condition.",
    "trace": "The learner evaluated one condition correctly but missed where the loop stops. Trace a complete loop.",
    "head_bug": "The first three checks passed. The head update was missed, so practice preserving the old reference.",
    "challenge": "All four checks passed. Ask for a complete program without scaffolding.",
}


def _reason(event, decision):
    rule, basis = decision["rule"], decision.get("basis") or {}
    fallback = ac.RULES.get(rule, rule)
    if rule == "entry.next":
        return ENTRY_REASONS.get(basis.get("task"), fallback)
    if rule == "entry.route":
        return ROUTE_REASONS.get(basis.get("route"), fallback)
    if rule == "student.next":
        if decision["act"] == "DONE":
            return "Review practice and the transfer task separately. Distinguish first attempts from corrections and help."
        if decision["act"] == "TRANSFER":
            if event.get("task") == "order":
                return "The learner completed the full insertion. Skip the blank and test deletion without hints."
            return "Test whether the learner can change a link on a different list without hints."
        return "Continue with the next exercise in the recommended plan."
    if rule == "answer.correct":
        if event["task"] == ac.RECHECK:
            return "The new list was solved after an example. Record the transfer as assisted."
        return {
            ac.ASSISTED: "The learner solved this exercise with support. Check independence on a new task.",
            ac.CORRECTED: "The learner corrected an earlier attempt without a worked example.",
            ac.INDEPENDENT: "The learner solved this exercise on the first attempt without help.",
        }.get(basis.get("how"), fallback)
    return fallback


class DemoMove(BaseModel):
    action: str = Field(max_length=24)
    choice: str | None = Field(None, max_length=64)


class DemoReplay(BaseModel):
    moves: list[DemoMove] = Field(default_factory=list, max_length=100)


def _observation(event):
    task = TASKS.get(event.get("task"))
    choice = event.get("choice")
    if not choice or not task:
        return ac.ACTION_LABELS.get(event["action"], event["action"])
    labels = {c["id"]: c["label"] for c in task.choices()}
    if task.interaction == "order":
        value = " → ".join(choice.split(","))
    elif task.interaction == "link":
        value = " → ".join(labels.get(x, x) for x in choice.split(">"))
    else:
        value = labels.get(choice, choice)
    return f"{task.title} · {value}"


def inspect(state, events, revision):
    """Events in ascending order, limited to the current plan and version."""
    state = ac.normalize(state)
    recent = []
    for e in reversed(events):
        if e.get("policy", ac.POLICY_VERSION) != ac.POLICY_VERSION:
            break
        dec = e.get("decision") or {}
        if dec:
            recent.append({
                "step": e["revision"], "observation": _observation(e),
                "outcome": e.get("outcome"), "act": dec["act"], "rule": dec["rule"],
                "reason": _reason(e, dec),
                "mode": dec.get("teach"), "task": e.get("task"),
            })
        if e["action"] in ("begin", "restart", "redo") or len(recent) == 12:
            break
    route = ac.ROUTES.get(state.get("route"))
    trial = state.get("trial") or {}
    key = state.get("task")
    screen = state["screen"]
    if screen == "recommend" and route:
        key = route.trial
    elif screen == "result":
        key = trial.get("task")
    task = TASKS.get(key)
    hypothesis = HYPOTHESES.get(trial.get("hypothesis"))
    if screen == "probe":
        hypothesis = ("Creation was traced correctly. Check whether assignment and linking are confused."
                      if key == "Q2" else "Creation, pointer movement or a slip could explain this choice.")
    elif screen in ("recommend", "done", "start"):
        hypothesis = None
    return {
        "revision": revision, "screen": screen, "policy": ac.POLICY_VERSION,
        "focus": task.title if task else None, "concept": SKILLS[task.skill] if task else None,
        "phase": task.phase if task else None,
        "route": route.title if route else None, "hypothesis": hypothesis,
        "entry": [{"key": k, "skill": TASKS[k].skill, "outcome": state["answers"][k]}
                  for k in state["order"]],
        "results": ac.summary(state), "recent": recent,
    }


def preview(body: DemoReplay):
    """Synthetic moves only. Replay from scratch, never read or write an account."""
    state, events = ac.start_state(), []
    for revision, move in enumerate(body.moves, 1):
        state, event = ac.advance(state, move.action, move.choice)
        events.append({**event, "revision": revision})
    return {"view": {**ac.public_view(state), "revision": len(events)},
            "teacher": inspect(state, events, len(events))}


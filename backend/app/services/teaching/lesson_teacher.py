"""Group B on a lesson's own question (TA6.5 phase C, contract v2): what the model is
shown, what it may do, and what the server checks its words against.

When: every wrong answer, "Show me a hint", a typed question (how the page works and
why this question comes stay the reviewed replies). Never for a right step, a
finished question, a greeting or Mira's earlier lines read again. After "I'll fix it
myself" on a step, a wrong answer on that step gets a quiet line and no call.

What the model is shown (`build`), all of it facts the server holds:
  exercise        operation, type, title, the board (the list, the new value, the
                  index), the goal, the code as the student sees it (open blanks as
                  ___, solved ones filled; find the bug: the code with its bug, never
                  which line; ordering: the blocks, distractors included), the step on
                  screen
  this_answer     their pick, as they picked it, and the server's verdict
  run             what that answer does, run by pseudo_exec on their board
                  (answer_run.describe); while the bug line is looked for only the
                  lines they already ruled out, and only when they all come before it
                  (anything more would point at the bug); "the student has not seen
                  this run"
  smaller_example a 3-node list the server picked and the same answer run on it
  this_question   their answers and the verdicts, Mira's lines so far (and how each was
                  meant: the strategy), the help given and whether it was seen, a decline
  student         agent = this run only; agent_memory = the structured history
                  (memory.build_context): never the old tutor's chat, a pilot or a study
  disclosure      what may not be said at this step, in words
  step_hint       the authored hint, marked as a question to lead them to, not to answer
  allowed_actions, resources (ids only), hypotheses (catalog ids + slip / other / ...)
Never the answer: not the blank's token, not the bug line, not the fix, not an order.
The question the student typed reaches the model at call time and is never stored
(decisions.hold_question).

What the server keeps for itself (`_server` in the decision row): the guard material
(delivery.check), whether the student is stuck, the strategy that just failed on this
step (asking the same way again is refused), the resources' refs.
"""
from __future__ import annotations

import re

from .. import answer_run
from .. import pseudo_exec as px
from . import actions as A
from . import baseline, grading

CONTRACT = "2"
RUN_CHARS = 1600                     # a run longer than this is cut (sortList's recursion)
SAID_KEEP = 8                        # Mira's lines kept per question for the repetition check
SHOW_SAID = 4                        # ... and shown to the model
EXAMPLE_POOL = (10, 20, 30, 50, 60, 70)
EXAMPLE_OPS = frozenset({"insertAtHead", "insertAtTail", "insertAtPosition", "removeAtHead", "removeAtTail",
                         "removeAtPosition", "deleteEntireList", "reverseList", "insertIntoEmpty"})
# typed questions Mira answers in Group B (how the page works / why this question: the reviewed replies)
SUBSTANTIVE = ("content_help", "self_explanation", "other")
BASE_NAMES = ("head", "NULL", "next", "value", "true", "false")
SHOWN = ("contract", "kind", "trigger", "exercise", "this_answer", "run", "smaller_example", "this_question",
         "student", "disclosure", "final_hint", "step_hint", "allowed_actions", "resources", "hypotheses",
         "budget", "question")
SERVER = ("guard", "stuck", "failed_strategy", "resource_refs", "check", "declined")
WHERE = {"blank": "filling the blank on {step}", "hunt": "finding the line with the bug (finding it IS the exercise)",
         "fix": "choosing the right version of {step}, the line they found", "order": "putting the steps in order",
         "done": "the question is finished; the answer is on screen"}
RESOURCES = {
    "res-anim": ("demonstrate", "The operation's animation: the whole operation on a list, one step at a time, "
                                "over the board (it shows every step, so it is strong help)"),
    "res-hint": ("hint", "This step's authored hint, shown as Mira's line (a question that never names the answer)"),
}
# Mira's own words when an action carries none (reviewed, like every Group A line)
DEFAULT = {
    "demonstrate": ("Watch it run", "Watch the whole operation run on a list, one step at a time."),
    "offer-res-hint": ("Want a hint?", "Would a hint for this step help? You can also keep going on your own."),
    "offer-res-anim": ("Want to watch it?", "Would it help to watch the operation run, one step at a time?"),
    "hint": ("A hint for this step", ""),
}
TITLE = {"explain": "Here’s what happened", "ask": "A question for you", "smaller_example": "A smaller example",
         "demonstrate": "Watch it run", "hint": "A hint for this step", "offer": "Want some help?",
         "answer": "About your question"}


# ── the exercise as the student sees it ───────────────────────────────────────

def phase(priv: dict, prog: dict | None) -> str:
    target = grading.open_target(priv, prog)
    if target is None:
        return "done"
    if priv["qtype"] == "fill_blank":
        return "blank"
    if priv["qtype"] == "find_bug":
        return "hunt" if target == "line" else "fix"
    return "order"


def code_shown(priv: dict, prog: dict | None) -> list[str]:
    """The program as it is on the board now (fill-in: solved blanks filled)."""
    q = priv["question"]
    lines = list(q.get("pseudocode") or [])
    if priv["qtype"] == "fill_blank":
        solved = (prog or {}).get("solved") or {}
        for sid, slot in priv["slots"].items():
            if sid in solved:
                lines[slot["line"]] = lines[slot["line"]].replace("___", solved[sid].get("text") or "___", 1)
    return lines


def blocks_shown(priv: dict) -> list[str]:
    return [b["label"] for b in priv["blocks"].values()]


def step_words(priv: dict, prog: dict | None) -> str:
    target = grading.open_target(priv, prog)
    if priv["qtype"] == "fill_blank" and target in (priv.get("slots") or {}):
        return f"line {priv['slots'][target]['line'] + 1}"
    if priv["qtype"] == "find_bug" and target == "fix":
        return f"line {priv['bug_line'] + 1}"
    if priv["qtype"] == "find_bug":
        return "the line with the bug"
    return "the order"


def board_words(priv: dict) -> dict:
    op = priv["operation"]
    inst = baseline.board(priv["question"])
    out = {"list": answer_run._board_text(op, inst)}
    if inst.value is not None:
        out["new_value"] = inst.value
    if inst.index is not None:
        out["index"] = inst.index
    try:
        out["goal"] = answer_run._goal(op, px.expected(op, inst))
    except Exception:   # noqa: BLE001 - a board the executor cannot read: no goal line
        pass
    return out


def _numbered(lines: list[str]) -> list[str]:
    return [f"{i + 1}: {ln}" for i, ln in enumerate(lines)]


# ── what their answer does, run as code ───────────────────────────────────────

def _cap(text: str | None) -> str | None:
    if not text:
        return None
    return text if len(text) <= RUN_CHARS else text[:RUN_CHARS].rsplit("\n", 1)[0] + "\n(the rest is cut)"


def _prefix(operation: str, lines: list[str], upto: int, board: dict) -> str | None:
    """The board's own code up to the line they clicked, all of it ruled out by the
    server (it comes before the bug): what those lines do on this list."""
    try:
        r = px.run(operation, lines[:upto + 1], px.Instance.from_json(board), trace=True)
    except Exception:   # noqa: BLE001
        return None
    if r.outcome != "ok" or not r.trace:
        return None
    out = [f"[WHAT THE LINES THEY RULED OUT DO] Lines 1-{upto + 1} run on the starting list (the server confirmed "
           f"line {upto + 1} is not the bug, and the lines before it come before the bug too). The student has "
           "not seen this run. Nothing after it ran."]
    for snap in r.trace:
        i = snap["line"]
        pointers = ", ".join(f"{k} → {v}" for k, v in snap["pointers"]) or "none"
        out.append(f"line {i + 1}: {lines[i]}\n   after it: {pointers}; links: {'; '.join(snap['nodes']) or 'none'}")
    return "\n".join(out)


def _run_on(priv: dict, prog: dict, pick: dict, board: dict) -> str | None:
    op, qtype, q = priv["operation"], priv["qtype"], priv["question"]
    target = pick.get("target")
    if qtype == "fill_blank":
        slot = priv["slots"].get(target)
        if slot is None:
            return None
        solved = prog.get("solved") or {}
        later = sorted(s["line"] for sid, s in priv["slots"].items()
                       if sid != target and sid not in solved and s["line"] > slot["line"])
        lines = baseline.program(priv, target, pick.get("choice") or "")
        return answer_run.describe(op, lines, board, step=slot["line"], stop_before=later[0] if later else None)
    if qtype == "find_bug" and target == "fix":
        lines = baseline.program(priv, "fix", pick.get("choice") or "")
        return answer_run.describe(op, lines, board, step=priv["bug_line"])
    if qtype == "find_bug":
        clicked = pick.get("line")
        if clicked is None or clicked >= priv["bug_line"]:
            return None
        return _prefix(op, list(q.get("pseudocode") or []), clicked, board)
    lines = (pick.get("choice") or "").split("\n")
    return answer_run.describe(op, lines, board, ordering=True)


def last_wrong(prog: dict, target: str | None) -> dict | None:
    return next((p for p in reversed(prog.get("picks") or [])
                 if p.get("outcome") == "wrong" and (target is None or p.get("target") == target)), None)


def run_for(priv: dict, prog: dict, pick: dict | None) -> dict:
    """The run of this pick on the student's board, or why there is none."""
    if pick is None:
        return {"text": None, "why_none": "They have not answered this step yet."}
    if priv["qtype"] == "find_bug" and pick.get("target") == "line":
        if pick.get("line") is None or pick["line"] >= priv["bug_line"]:
            return {"text": None, "why_none": "While they look for the line, nothing is run: a run would show "
                                              "where the code goes wrong, which is the exercise."}
    try:
        text = _run_on(priv, prog, pick, baseline.board(priv["question"]).to_json())
    except Exception:   # noqa: BLE001 - a teaching aid, never worth failing a move
        text = None
    if not text:
        return {"text": None, "why_none": "This answer could not be run."}
    return {"text": _cap(text), "note": "The student has NOT seen this run. Use one relevant change from it."}


def example_board(priv: dict) -> px.Instance | None:
    """A smaller list of the server's for the same idea: 3 nodes (insertIntoEmpty: none),
    the same new value, the index kept inside it. None for operations whose idea needs
    their own board (cycles, two lists, sorting)."""
    op = priv["operation"]
    if op not in EXAMPLE_OPS:
        return None
    real = baseline.board(priv["question"])
    used = set(real.values) | ({real.value} if real.value is not None else set())
    pool = [v for v in EXAMPLE_POOL if v not in used]
    if len(pool) < 3:
        return None
    values = () if op == "insertIntoEmpty" else tuple(pool[:3])
    index = None
    if real.index is not None:
        index = max(0, min(real.index, len(values) - (1 if op == "removeAtPosition" else 0)))
    return px.Instance(values, value=real.value, index=index)


def example_for(priv: dict, prog: dict, pick: dict | None) -> dict | None:
    inst = example_board(priv)
    if inst is None:
        return None
    out = {"list": answer_run._board_text(priv["operation"], inst)}
    if inst.value is not None:
        out["new_value"] = inst.value
    if inst.index is not None:
        out["index"] = inst.index
    if pick is not None:
        try:
            ran = _run_on(priv, prog, pick, inst.to_json())
        except Exception:   # noqa: BLE001
            ran = None
        if ran:
            out["run_of_their_answer"] = _cap(ran)
    return out


# ── the guard material (server-only) ──────────────────────────────────────────

def _ints(*texts) -> set[int]:
    out: set[int] = set()
    for t in texts:
        out |= {int(n) for n in re.findall(r"\d+", str(t or ""))}
    return out


def options_shown(priv: dict, prog: dict | None) -> list[str]:
    """The options on the board now: an open blank's choices; the fixes once the line
    is found. Naming one is grounded (the student sees it); giving the right one away
    is a leak all the same (delivery's unsafe checks never read this list)."""
    solved = (prog or {}).get("solved") or {}
    if priv["qtype"] == "fill_blank":
        return [lab for sid, s in priv["slots"].items() if sid not in solved for lab in s["labels"].values()]
    if priv["qtype"] == "find_bug" and "line" in solved:
        return list(priv["labels"].values())
    return []


def guard_material(priv: dict, prog: dict, *, final_ok: bool, said: list[dict], runs: list[str | None],
                   example: px.Instance | None) -> dict:
    q = priv["question"]
    ph = phase(priv, prog)
    qtype = priv["qtype"]
    picks = []
    for p in prog.get("picks") or []:
        picks += (p.get("choice") or "").split("\n") if qtype == "ordering" else [p.get("choice") or ""]
    lines = blocks_shown(priv) if qtype == "ordering" else code_shown(priv, prog)
    options = options_shown(priv, prog)
    g = {"phase": ph, "qtype": qtype, "final_ok": bool(final_ok), "open_book": ph == "done", "lines": lines,
         "picks": [p for p in picks if p], "said": [s.get("text") or "" for s in said[-3:]],
         "asked": [s["question"] for s in said if s.get("question")][-3:]}
    if ph == "blank":
        solved = prog.get("solved") or {}
        g["open_answers"] = [
            {"slot": sid, "line": priv["slots"][sid]["line"], "token": priv["slots"][sid]["answer_text"],
             "filled": q["pseudocode"][priv["slots"][sid]["line"]].replace("___", priv["slots"][sid]["answer_text"], 1)}
            for sid in priv["order"] if sid not in solved]
    if qtype == "find_bug":
        g.update(bug_line=priv["bug_line"], buggy=priv["buggy_text"], fix=priv["fix_text"],
                 wrong_fixes=[lab for oid, lab in priv["labels"].items() if oid != priv["fix"]],
                 ruled_out=sorted({p["line"] for p in prog.get("picks") or []
                                   if p.get("target") == "line" and p.get("outcome") == "wrong"
                                   and p.get("line") is not None}))
    if qtype == "ordering":
        g["valid_orders"] = [[q["pseudocode"][i] for i in o] for o in priv.get("valid_orders") or []]
        last = last_wrong(prog, "order")
        g["attempt"] = (last.get("choice") or "").split("\n") if last else []
    inst = baseline.board(q)
    numbers = set(inst.values) | set(inst.l2 or ()) | ({inst.value} if inst.value is not None else set())
    numbers |= {inst.index} if inst.index is not None else set()
    numbers |= set(range(0, max(len(lines), len(inst.values) + 1) + 1))
    numbers |= _ints(*lines, *picks, *options, *runs)
    if example is not None:
        numbers |= set(example.values) | ({example.value} if example.value is not None else set())
        numbers |= {example.index} if example.index is not None else set()
    g["numbers"] = sorted(numbers)
    names = set(BASE_NAMES)
    for text in list(lines) + list(picks) + list(options) + list(q.get("pseudocode") or []):
        names |= set(re.findall(r"[A-Za-z_]\w*", text or ""))
    g["names"] = sorted(names)
    return g


# ── the decision's input ─────────────────────────────────────────────────────

def failed_strategy(said: list[dict], step: str | None, trigger: str) -> str | None:
    """The strategy of the model's last line on this step, if the student's next move
    says it did not work: another wrong answer, or asking for help after a question."""
    last = next((s for s in reversed(said) if s.get("step") == step), None)
    if last is None or last.get("by") != "model" or not last.get("strategy"):
        return None
    if trigger == "wrong_answer" or last.get("strategy") in A.QUESTION_STRATEGIES:
        return last["strategy"]
    return None


def _help_words(helps: list[dict]) -> list[dict]:
    out = []
    for h in helps:
        if h.get("declined"):
            out.append({"declined": h.get("kind") or "help"})
        else:
            out.append({"kind": h.get("kind"), "seen": h.get("shown") is True})
    return out[-8:]


def _answers(priv: dict, prog: dict) -> list[dict]:
    out = []
    for p in (prog.get("picks") or [])[-8:]:
        step = (f"line {p['line'] + 1}" if p.get("target") == "line" and p.get("line") is not None else
                f"line {priv['slots'][p['target']]['line'] + 1}" if p.get("target") in (priv.get("slots") or {}) else
                f"line {priv['bug_line'] + 1} (the fix)" if p.get("target") == "fix" else "the order")
        choice = p.get("choice") or ""
        out.append({"step": step, "choice": choice.split("\n") if priv["qtype"] == "ordering" else choice,
                    "verdict": p.get("outcome")})
    return out


def disclosure(priv: dict, prog: dict, *, final_ok: bool) -> list[str]:
    ph = phase(priv, prog)
    step = step_words(priv, prog)
    rules = []
    if ph == "blank":
        rules.append(f"Do not name the token that fills the blank on {step} or a later blank, and never write a "
                     "blank's line filled in. Talk about what their pick does, and what the line has to achieve.")
    elif ph == "hunt":
        ruled = sorted({p["line"] + 1 for p in prog.get("picks") or [] if p.get("target") == "line"
                        and p.get("outcome") == "wrong" and p.get("line") is not None})
        rules.append("Finding the line IS the exercise. Do not say which line has the bug, and do not point at a "
                     "line by number, by place (the next line, the line after, the other lines) or by code only "
                     "it has, except lines they already ruled out"
                     + (f" (line{'s' if len(ruled) > 1 else ''} {', '.join(map(str, ruled))})" if ruled else "")
                     + ". Do not say what each line is supposed to do, and never give the fix.")
    elif ph == "fix":
        rules.append(f"They found the bug: {step}. Do not give the right version of it, in code or in words.")
    elif ph == "order":
        rules.append("Do not give the order: never quote two steps in an order that works, and never say which "
                     "step comes first or last.")
    else:
        rules.append("The question is finished and the answer is on screen: explain freely.")
    if final_ok and ph != "done":
        rules.append("The final hint for this step is available to the student (a button on the board): you may "
                     "tell them it is there.")
    rules.append("Use only the values, names and lines given here; never invent a list, a value or what code does.")
    return rules


def build(*, priv: dict, prog: dict, game: dict, trigger: str, hint: dict | None, final_ok: bool,
          declined: bool, profile: dict, trace: dict, hypotheses: list[str], used: int, decisions_max: int,
          helps: list[dict], question_class: str | None = None) -> dict:
    """The whole input of one lesson decision: what the model is shown (SHOWN) and what
    only the server reads (SERVER, `trace`)."""
    ph = phase(priv, prog)
    target = grading.open_target(priv, prog)
    said = list(game.get("said") or [])
    pick = last_wrong(prog, target) if ph != "done" else last_wrong(prog, None)
    run = run_for(priv, prog, pick) if pick is not None else {"text": None,
                                                              "why_none": "They have not answered this step yet."}
    ex = example_board(priv)
    example = example_for(priv, prog, pick)
    q = priv["question"]
    board = board_words(priv)
    goal = board.pop("goal", None)
    exercise = {"operation": priv["operation"], "type": priv["qtype"], "title": q.get("title"), "goal": goal,
                "board": board, "where": WHERE[ph].format(step=step_words(priv, prog))}
    if priv["qtype"] == "ordering":
        exercise["blocks"] = blocks_shown(priv)
        exercise["slots"] = priv.get("steps")
        exercise["note"] = "Some blocks may not belong to this operation."
    else:
        exercise["code"] = _numbered(code_shown(priv, prog))
    this_answer = None
    if trigger == "wrong_answer" and pick is not None:
        this_answer = {"step": _answers(priv, {"picks": [pick]})[0]["step"],
                       "choice": (pick.get("choice") or "").split("\n") if priv["qtype"] == "ordering"
                       else pick.get("choice"), "verdict": "wrong (the server ran it)"}
    wrong_here = (prog.get("wrong") or {}).get(target, 0) if target else 0
    step_key = target
    failed = failed_strategy(said, step_key, trigger)
    has_hint = bool(hint and hint.get("text")) and ph != "done"
    allowed = (("explain", "ask", "smaller_example") if ph == "done" else
               A.allowed_lesson(trigger, declined=declined, has_hint=has_hint, offered_before=bool(game.get("offered"))))
    if example is None:
        allowed = tuple(a for a in allowed if a != "smaller_example")
    resources = []
    for rid, (action, title) in RESOURCES.items():
        if (action in allowed or "offer" in allowed) and (rid != "res-hint" or has_hint):
            resources.append({"id": rid, "action": action, "title": title})
    inp = {
        "contract": CONTRACT, "kind": "lesson", "trigger": trigger, "exercise": exercise,
        "this_answer": this_answer, "run": run, "smaller_example": example,
        "this_question": {"answers": _answers(priv, prog), "wrong_on_this_step": wrong_here,
                          "mira_said": [{k: s.get(k) for k in ("action", "strategy", "text", "question")}
                                        for s in said[-SHOW_SAID:]],
                          "help": _help_words(helps), "declined_help": bool(declined),
                          "last_strategy_failed": failed},
        "student": profile,
        "disclosure": disclosure(priv, prog, final_ok=final_ok),
        "final_hint": {"available": bool(final_ok) and ph != "done"},
        "step_hint": ({"text": hint["text"], "use": "A question to lead the student to. Never answer it for them."}
                      if has_hint else None),
        "allowed_actions": list(allowed), "resources": resources, "hypotheses": hypotheses,
        "budget": {"decisions_left": max(0, decisions_max - used)},
        "question": ({"class": question_class} if trigger == "question" else None),
        # server-only
        "guard": guard_material(priv, prog, final_ok=final_ok, said=said, runs=[run.get("text"),
                                (example or {}).get("run_of_their_answer")], example=ex),
        "stuck": wrong_here >= 2 or trigger in ("help", "question"),
        "failed_strategy": failed,
        "resource_refs": {r["id"]: r["action"] for r in resources},
        "check": False, "declined": bool(declined), "trace": trace,
    }
    return inp


def shown(inp: dict) -> dict:
    return {k: inp[k] for k in SHOWN if k in inp}


# ── the stand-in (no model): the teacher's demo and the tests' default ────────

def _first_after(run_text: str | None) -> str | None:
    """`after it: curr → 72, head → 72` of the last step in a run, for a plain line."""
    if not run_text:
        return None
    found = re.findall(r"after it: ([^;\n]+)", run_text)
    return found[-1].strip() if found else None


def stand_in(inp: dict) -> dict:
    """What a careful teacher with no model might say, from the input's facts only:
    what their answer does (the run), the hint when they asked, a quiet turn when
    nothing else is allowed. Checked by the real guards like any proposal."""
    allowed = inp.get("allowed_actions") or []
    base = {"schema_version": CONTRACT, "candidate_id": None, "target_kc": None, "hypotheses": [],
            "diagnosis": "unclear", "evidence_ids": [], "reason_code": "retry_own", "reason": "Stand-in, no model.",
            "expected_observation": "", "delivery": None}
    run = (inp.get("run") or {}).get("text")
    after = _first_after(run)
    trigger = inp.get("trigger")
    if trigger in ("help", "question") and "hint" in allowed and inp.get("step_hint"):
        text = ("This demo has no model to read your question, so here is this step’s hint." if trigger == "question"
                else "")
        return dict(base, action="hint", candidate_id="res-hint", strategy="focused_question",
                    reason_code="offer_help", delivery={"title": TITLE["hint"], "text": text, "question": None})
    step = (inp.get("this_answer") or {}).get("step") or ""
    if "explain" in allowed and after and inp.get("exercise", {}).get("type") == "find_bug" and \
            step.startswith("line ") and not step.endswith("(the fix)"):    # a line wrongly suspected, not a fix
        return dict(base, action="explain", strategy="brief_feedback", reason_code="retry_own",
                    delivery={"title": f"{step[0].upper()}{step[1:]} runs fine",
                              "text": f"{step[0].upper()}{step[1:]} does what it should here: after it, {after}.",
                              "question": None})
    if "explain" in allowed and run:
        text = ("On this list your answer stops the program with an error before it finishes." if "fails here" in run
                else f"Here is where your answer leaves things on this list: {after}." if after else None)
        if text:
            return dict(base, action="explain", strategy="consequence", reason_code="diagnose_hypothesis",
                        delivery={"title": TITLE["explain"], "text": text, "question": None})
    if "demonstrate" in allowed:
        return dict(base, action="demonstrate", candidate_id="res-anim", strategy="demonstration",
                    reason_code="demonstrate_step", delivery=None)
    return dict(base, action="retry", strategy="wait", delivery=None)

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

import json
import re

from .. import answer_run
from .. import pseudo_exec as px
from . import actions as A
from . import baseline, chain, concepts, delivery, grading, tutoring

CONTRACT = "2"
RUN_CHARS = 1600                     # a run longer than this is cut (sortList's recursion)
SAID_KEEP = 12                       # Mira's lines kept per question: the repetition check, the conversation, the page's earlier lines
EXAMPLE_POOL = (10, 20, 30, 50, 60, 70)
# typed questions Mira answers in Group B (how the page works / why this question: the reviewed replies)
SUBSTANTIVE = ("content_help", "self_explanation", "other")
BASE_NAMES = ("head", "NULL", "next", "value", "true", "false")
SHOWN = ("contract", "kind", "trigger", "this_turn", "conversation", "teaching_notes", "video", "exercise", "this_answer", "run",
         "smaller_example", "this_question", "student", "disclosure", "final_hint", "step_hint", "allowed_actions",
         "resources", "hypotheses", "budget", "question")
SERVER = ("guard", "must", "how", "stuck", "asked_about", "asked_ideas", "failed_strategy", "resource_refs", "check", "declined", "teaches", "instance")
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
    """A list of the server's for the same program, as small as the idea allows: two nodes, three when a
    walk or a position needs one in between. The new value stays theirs, because the code on the board
    names it. The really tiny lists with other numbers are the teaching notes' (concepts.py)."""
    op = priv["operation"]
    real = baseline.board(priv["question"])
    used = set(real.values) | set(real.l2 or ()) | ({real.value} if real.value is not None else set())
    pool = [v for v in EXAMPLE_POOL if v not in used]
    if len(pool) < 4:
        return None
    many = 0 if op == "insertIntoEmpty" else 3 if op in ("detectCycle", "sortList") else 2
    index = None
    if real.index is not None:
        index = max(0, min(real.index, 2))
        many = max(many, index + (1 if op == "removeAtPosition" else 0))
    values = tuple(pool[:many])
    if op == "sortList":
        values = (values[1], values[0], values[2])
    return px.Instance(values, value=real.value, index=index, l2=(pool[2], pool[3]) if op == "mergeSortedLists" else real.l2,
                       cycle_to=None if real.cycle_to is None else min(real.cycle_to, many - 1))


def example_for(priv: dict, prog: dict, pick: dict | None) -> dict | None:
    inst = example_board(priv)
    if inst is None:
        return None
    out = {"list": answer_run._board_text(priv["operation"], inst)}
    if len(inst.values) >= len(baseline.board(priv["question"]).values):
        out["note"] = "No shorter than their list: call it another list, not a smaller one."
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
                   example: px.Instance | None, notes: list[dict] = (), theirs: tuple = (), asked_line: int | None = None) -> dict:
    """What delivery.check reads. `notes`: the teaching notes, whose lists and names may be spoken of;
    `theirs`: the option the student proposed with a reason; `asked_line`: the line they asked about."""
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
         "asked": [s["question"] for s in said if s.get("question")][-3:], "theirs": list(theirs),
         **({"asked_line": asked_line} if asked_line else {})}
    if ph == "blank":
        solved = prog.get("solved") or {}
        g["open_answers"] = [
            {"slot": sid, "line": priv["slots"][sid]["line"], "token": priv["slots"][sid]["answer_text"],
             "others": [lab for lab in priv["slots"][sid]["labels"].values() if lab != priv["slots"][sid]["answer_text"]],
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
    told = [x for n in notes if (e := n.get("tiny_example")) for x in (e["list"], e["see"], *(t for st in e["steps"] for t in (st["code"], st["then"])))]
    numbers |= _ints(*told)
    if example is not None:
        numbers |= set(example.values) | ({example.value} if example.value is not None else set())
        numbers |= {example.index} if example.index is not None else set()
    g["numbers"] = sorted(numbers)
    names = set(BASE_NAMES)
    for text in list(lines) + list(picks) + list(options) + list(q.get("pseudocode") or []) + [
            st["code"] for n in notes if n.get("tiny_example") for st in n["tiny_example"]["steps"]]:
        names |= set(re.findall(r"[A-Za-z_]\w*", text or ""))
    g["names"] = sorted(names)
    g["true"] = concepts.true_places(notes, true_places(priv, prog, inst, example))
    return g


def true_places(priv: dict, prog: dict, board: px.Instance, example: px.Instance | None) -> dict:
    """Every node a name ever pointed to and every place an arrow ever led, on the student's list
    and on the smaller one: before anything ran, in a working program, in the code on screen and in
    each wrong answer of theirs. A line of Mira's that says otherwise is wrong (delivery)."""
    q, op = priv["question"], priv["operation"]
    programs: list[list[str]] = []
    if priv["qtype"] == "fill_blank":
        lines = list(q.get("pseudocode") or [])
        for s in priv["slots"].values():
            lines[s["line"]] = lines[s["line"]].replace("___", s["answer_text"], 1)
        programs.append(lines)
    elif priv["qtype"] == "find_bug":
        lines = list(q.get("pseudocode") or [])
        programs += [lines, [priv["fix_text"] if i == priv["bug_line"] else ln for i, ln in enumerate(lines)]]
    else:
        programs += [[q["pseudocode"][i] for i in o] for o in priv.get("valid_orders") or []]
    programs += [p for x in prog.get("picks") or [] if (p := baseline.program(priv, x.get("target"), x.get("choice") or ""))]
    points: dict[str, set] = {}
    links: dict[str, set] = {}
    for inst in (board, example):
        if inst is None:
            continue
        for lines in [[], *programs[:12]]:
            frames: list[dict] = [chain.start(op, inst)]
            try:
                if lines:
                    px.run(op, lines, inst, frames=frames)
            except Exception:   # noqa: BLE001 - what cannot be run says nothing
                continue
            for f in frames:
                value = {n["id"]: n["value"] for n in f["nodes"]}
                for name, nid in f["pointers"].items():
                    points.setdefault(name, set()).add(value.get(nid))
                for n in f["nodes"]:
                    links.setdefault(str(n["value"]), set()).add(value.get(n["next"]))
    listed = {k: sorted(v, key=lambda x: (x is None, x)) for k, v in points.items()}
    return {"points": listed, "links": {k: sorted(v, key=lambda x: (x is None, x)) for k, v in links.items()}}


def asked_about(text: str | None, g: dict) -> list[str]:
    """The names and values of this exercise a typed question speaks of. The question itself is
    never stored; which of the names on the board it holds is no more than that."""
    known = set(g.get("names") or []) - {"next", "value", "true", "false", "int", "while", "if", "for", "return"}
    found = {w for w in re.findall(r"[A-Za-z_]\w*", text or "") if w in known or w.upper() == "NULL"}
    nums = {n for n in re.findall(r"(?<![\w.])\d+(?!\w)", text or "") if int(n) in set(g.get("numbers") or [])}
    return sorted({"NULL" if w.upper() == "NULL" else w for w in found} | nums)


# ── the decision's input ─────────────────────────────────────────────────────

ABOUT_THE_CHOICE = ("consequence", "brief_feedback")       # what this very answer does


def failed_strategy(said: list[dict], step: str | None, trigger: str, *, another: bool = False) -> str | None:
    """The strategy of the model's last line on this step, if the student's next move
    says it did not work: another wrong answer, or asking for help after a question. `another`:
    the wrong answer is not the one before it, so what it does is new to them."""
    last = next((s for s in reversed(said) if s.get("step") == step), None)
    if last is None or last.get("by") != "model" or not last.get("strategy"):
        return None
    if another and last["strategy"] in ABOUT_THE_CHOICE:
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


def disclosure(priv: dict, prog: dict, *, final_ok: bool, solution: bool = False) -> list[str]:
    """What may not be said at this step, in words. Only a direct answer is kept back: the rest is
    teaching, and the first line says so."""
    ph = phase(priv, prog)
    step = step_words(priv, prog)
    if ph == "done":
        rules = ["The question is finished and the answer is on screen: explain freely."]
    else:
        rules = ["Explain as much as they need: what their choice does, why it is a problem, what the step has to bring about, how names and arrows "
                 "behave, another list with other numbers. It is fine when they can work the answer out from that. Only the answer itself is held back:"]
    if ph == "blank":
        rules.append(f"never say which option fills the blank on {step} or a later one, and never write that line filled in, in code or in words "
                     "(\"it has to point to ...\").")
    elif ph == "hunt":
        ruled = sorted({p["line"] + 1 for p in prog.get("picks") or [] if p.get("target") == "line"
                        and p.get("outcome") == "wrong" and p.get("line") is not None})
        rules.append("finding the line IS the exercise. Never say which line has the bug, never point at a line they have not clicked or say that it is fine, by "
                     "number, by place (\"the line after\") or by quoting it, and never give the fix. How to check a line, what a kind of code does and what they "
                     "ruled out may all be said" + (f" (line{'s' if len(ruled) > 1 else ''} {', '.join(map(str, ruled))})" if ruled else "") + ".")
    elif ph == "fix":
        rules.append(f"they found the bug, {step}. Never say which version of it is right, in code or in words.")
    elif ph == "order":
        rules.append("never give the order: not three steps in a row that work, not \"put this one before that one\", not which step comes first or last. What a "
                     "step of theirs does at its place, and what it needs to be there already, may be said.")
    if final_ok and ph != "done":
        rules.append("The final hint for this step is available to the student (a button on the board): you may tell them it is there.")
    if solution and ph != "done":
        rules.append("The whole solution can be opened by the student (a card under the code): tell them it is there, do not write it out.")
    rules.append("Use only the values, names and lines given here; never invent a list, a value or what code does.")
    return rules


def build(*, priv: dict, prog: dict, game: dict, trigger: str, hint: dict | None, final_ok: bool,
          declined: bool, profile: dict, trace: dict, hypotheses: list[str], used: int, decisions_max: int,
          helps: list[dict], question_class: str | None = None, asked: str | None = None, lost: dict | None = None,
          seen_before: bool = False, reading: tutoring.Reading | None = None, scene: tutoring.Scene | None = None,
          video: dict | None = None, solution: bool = False, instance: str | None = None, how: dict | None = None) -> dict:
    """The whole input of one lesson decision: what the model is shown (SHOWN) and what
    only the server reads (SERVER, `trace`). `asked`: a typed question, looked at for the names in
    it and not kept. `lost`, `seen_before` (TA6.6 F): the part of the list their answer loses
    (chain.facts), and that an earlier question showed this mistake too. `reading`, `scene`: what the
    message does and where the exercise stands (tutoring.py); `video`: the one that goes with this
    reply; `solution`: the whole solution can be opened; `how`: the way to explain the idea they ask about,
    chosen from this learner's earlier lessons (memory.how_to_explain), the same as for the fallback. The student's own sentences are never in
    here: they are laid over `conversation` for the call itself (`spoken`)."""
    ph = phase(priv, prog)
    target = grading.open_target(priv, prog)
    said = list(game.get("said") or [])
    talk = tutoring.talk_of(game)
    scene = scene or tutoring.scene(priv, prog)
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
    tried = [(p.get("choice"), p.get("line")) for p in prog.get("picks") or [] if p.get("target") == target and p.get("outcome") == "wrong"]
    failed = failed_strategy(said, step_key, trigger, another=len(tried) > 1 and tried[-1] != tried[-2])
    has_hint = bool(hint and hint.get("text")) and ph != "done"
    allowed = (("explain", "ask", "smaller_example") if ph == "done" else
               A.allowed_lesson(trigger, declined=declined, has_hint=has_hint, offered_before=bool(game.get("offered"))))
    if example is None:
        allowed = tuple(a for a in allowed if a != "smaller_example")
    now = _this_turn(trigger, reading, scene, talk, priv, prog, wrong_here, solution, how)
    if not now["ask"]:
        allowed = tuple(a for a in allowed if a != "ask") or allowed
    if ph != "done" and trigger == "question":                     # a question is answered in her own words
        allowed = tuple(a for a in allowed if a != "hint")
    notes = tutoring.notes(reading, scene, talk)
    must = must_hold(trigger, reading, scene, priv, prog, notes, ex, how)
    if must.get("other_list") or must.get("how"):                  # another list was asked for, or an explanation: not this one, run to its end
        allowed = tuple(a for a in allowed if a not in delivery.NOT_ANOTHER_LIST) or allowed
    resources = []
    for rid, (action, title) in RESOURCES.items():
        if (action in allowed or "offer" in allowed) and (rid != "res-hint" or has_hint):
            resources.append({"id": rid, "action": action, "title": title})
    if lost:
        run = dict(run, lost_chain=lost)
    tiny = [{"idea": n["idea"], "key": e["key"], "values": e["values"]}
            for n in notes if (e := n.get("tiny_example"))]
    theirs = (reading.proposes,) if reading is not None and reading.proposes and reading.reasoned else ()
    guard = guard_material(priv, prog, final_ok=final_ok, said=said, runs=[run.get("text"),
                           (example or {}).get("run_of_their_answer"), json.dumps(now, ensure_ascii=False)], example=ex, notes=notes,
                           theirs=theirs, asked_line=reading.line if reading is not None else None)
    guard["failed_question"] = failed in A.QUESTION_STRATEGIES
    inp = {
        "contract": CONTRACT, "kind": "lesson", "trigger": trigger, "this_turn": now, "conversation": tutoring.conversation(talk, said),
        "teaching_notes": [dict(n, tiny_example={k: v for k, v in n["tiny_example"].items() if k not in ("frames", "key", "values")})
                           if n.get("tiny_example") else n for n in notes],
        "video": ({"title": video["title"], "watch_for": video["focus"],
                   "note": "The server puts this video under your words. Say what to watch for. Never write a link."} if video else None),
        "exercise": exercise,
        "this_answer": this_answer, "run": run, "smaller_example": example,
        "this_question": {"answers": _answers(priv, prog), "wrong_on_this_step": wrong_here,
                          "help": _help_words(helps), "declined_help": bool(declined),
                          "last_strategy_failed": failed,
                          **({"same_mistake_in_an_earlier_question": True} if seen_before else {})},
        "student": profile,
        "disclosure": disclosure(priv, prog, final_ok=final_ok, solution=solution),
        "final_hint": {"available": bool(final_ok) and ph != "done"},
        "step_hint": ({"text": hint["text"], "use": "A question to lead the student to. Never answer it for them."}
                      if has_hint else None),
        "allowed_actions": list(allowed), "resources": resources, "hypotheses": hypotheses,
        "budget": {"decisions_left": max(0, decisions_max - used)},
        "question": ({"class": question_class} if trigger == "question" else None),
        # server-only
        "guard": guard, "must": must, "asked_about": asked_about(asked, guard) if trigger == "question" else [],
        "asked_ideas": list(reading.topics) if reading is not None and trigger == "question" else [],
        "teaches": {"ideas": tutoring.in_play(reading, talk, scene), "video": video, "solution": bool(solution), "tiny": tiny}, "instance": instance,
        "stuck": wrong_here >= 2 or trigger in ("help", "question"),
        "failed_strategy": failed,
        "resource_refs": {r["id"]: r["action"] for r in resources}, **({"how": how} if how else {}),
        "check": False, "declined": bool(declined), "trace": trace,
    }
    return inp


def must_hold(trigger: str, reading: tutoring.Reading | None, scene: tutoring.Scene, priv: dict, prog: dict, notes: list[dict],
              example: px.Instance | None, how: dict | None = None) -> dict:
    """What the reply to this message has to keep to, whoever writes it (server-only, delivery.keeps):
      moved       they ask what would happen if a name moved: what their own list says to that
      other_list  they ask to see it on other numbers: the lists that count as one, never their own exercise
      how         the way to explain it that was chosen, with the numbers that show it was that way"""
    if trigger != "question" or reading is None:
        return {}
    out: dict = {}
    moved = tutoring.where_it_leads(priv, prog, scene, reading.if_moved)
    if moved and not reading.verdict:
        out["moved"] = dict(moved, answer=tutoring.holds(moved, reading.wonders))
    if reading.has("example") and not reading.has("animation", "video", "no_video", "video_broken"):
        lists = other_lists(notes, example)
        if lists:
            out["other_list"] = lists
    if how:
        board = tutoring.on_their_board(priv, prog, scene)
        out["how"] = {"method": how["method"], "level": how["level"], "lists": other_lists(notes[:1], None), "others": other_lists(notes, example),
                      "board": board[1] if board else []}
    return out


def other_lists(notes: list[dict], example: px.Instance | None) -> list[list[int]]:
    """The numbers of the small lists that are not the student's own: the notes' and the server's."""
    return [x for x in [*(list(n["tiny_example"]["values"]) for n in notes if n.get("tiny_example")),
                        list(example.values) if example is not None else []] if len(x) > 1]


def _this_turn(trigger: str, reading, scene, talk: dict, priv: dict, prog: dict, tries: int, solution: bool, how: dict | None = None) -> dict:
    moved = idea = None
    if reading is not None:
        moved = tutoring.if_moved(priv, prog, scene, reading.if_moved, reading.wonders)
        if reading.proposes:
            right = reading.proposes == tutoring.answer_of(priv, scene.target)
            if reading.reasoned and right:
                idea = {"option": reading.proposes, "verdict": "right, and they gave a reason: tell them so"}
            elif not right:
                e = tutoring.effect(priv, prog, {"target": scene.target, "choice": reading.proposes}) or {}
                idea = {"option": reading.proposes, "verdict": "not right", "what_it_does": " ".join(x for x in (e.get("did"), e.get("why")) if x)}
            else:
                idea = {"note": "They name an option without a reason. Do not say whether it is right: they can choose it and see at once."}
    seen = tutoring._on_board(priv, prog, scene, reading.says) if reading is not None else None
    board = None if seen is None else f"{'right' if seen[0] else 'wrong'}. On their list, just before this step runs, `{reading.says[0]}` holds {seen[1]}."
    both = tutoring._same_there(priv, prog, scene, reading.same) if reading is not None and board is None else None
    if both:
        board = f"{'right' if both[0] else 'wrong'}. {both[1]}"
    return tutoring.this_turn(trigger, reading, scene, talk, tries=tries, solution=solution, moved=moved, idea=idea, board=board, how=how)


def shown(inp: dict) -> dict:
    return {k: inp[k] for k in SHOWN if k in inp and not (k in ("video", "smaller_example", "step_hint") and inp[k] is None)}


def spoken(inp: dict) -> dict:
    """The input for the call itself: the conversation with the student's own sentences, as long as this
    process still has them. This copy is sent and thrown away; the decision's record keeps the labels."""
    return dict(inp, conversation=tutoring.with_words(inp.get("conversation") or [], tutoring.recall(inp.get("instance"))))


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
    lost = (inp.get("run") or {}).get("lost_chain")
    if "explain" in allowed and lost:
        again = (inp.get("this_question") or {}).get("same_mistake_in_an_earlier_question")
        reach = [chain.named(lost["reached_before"]), chain.named(lost["reached_after"])]
        text = (f"Before `{lost['after_this_line']}` ran, a walk from {lost['walk_from']} reached {reach[0]}. After it, the same "
                f"walk reaches {reach[1]}." + (" The same thing happened in an earlier question." if again else ""))
        return dict(base, action="explain", strategy="contrastive_explanation" if again else "consequence",
                    reason_code="counter_misconception" if again else "diagnose_hypothesis",
                    delivery={"title": TITLE["explain"], "text": text, "question": None})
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

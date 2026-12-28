"""TA6.5 Group A, the rule baseline (services/teaching/baseline.py; architecture doc
section 8): the regular game's teaching inside a lesson question, on the server,
with no model.

The scaffold and the rule against useScaffold.js written out by hand. On the routes:
the first wrong answer opens the animation and says the step's hint; the second says
what the answer does on this list, run as code (never while the bug line is still
looked for); the final hint opens at scaffold 4 after three wrong answers (the 4th
for an engaged student, the 3rd for a confused or frustrated one), only when asked,
for the step on screen only; every line Mira says that carries help is help on the
record; a new question type waits for the student's choice and that choice binds the
next question; the banner says why a question comes now, as the game's does; Group A
asks for no model client, ever; Group B's fallback inside a question is this rule.
Every authored wrong answer of every operation is run and told truly.

The golden record (tests/fixtures/teaching/rule_baseline.json): fixed students
replayed through the demo sandbox (fixed clock, seeds and ids), every decision, fact
and line Mira says, and what the course recorded. A changed rule, line or authored
content fails here: bump baseline.RULE_BASELINE_VERSION, then
    python tests/test_teaching_baseline_a.py --write
and read the diff (--write refuses new content under an old version).
"""
import dataclasses
import json
import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
for _p in (BACKEND, BACKEND / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pytest                                                     # noqa: E402
from sqlalchemy import func, select                               # noqa: E402

from app.config import settings                                   # noqa: E402
from app.models import Mastery, QuestionAttempt                   # noqa: E402
from app.models.teaching import (LearningEvidence, TeachingDecision, TeachingEvent, TeachingInstance,  # noqa: E402
                                 TeachingRun)
from app.services import game_master as gm                        # noqa: E402
from app.services import item_quality as iq                       # noqa: E402
from app.services import pseudo_exec as px                        # noqa: E402
from app.services import rand                                     # noqa: E402
from app.services.static_questions import TEMPLATES               # noqa: E402
from app.services.teaching import baseline, course, grading, runtime, sandbox, tasks  # noqa: E402
from app.services.teaching import orchestrator as orch            # noqa: E402

from test_teaching_events import _inst, _state, agent, answer     # noqa: E402,F401  (agent is a fixture)
from test_teaching_lesson import lesson, solve                    # noqa: E402

GOLDEN = Path(__file__).parent / "fixtures" / "teaching" / "rule_baseline.json"
A, P, F, W = "baseline.first_mistake", "baseline.push", "baseline.final_hint", "baseline.wrong"


# ── the scaffold and the rule (pure) ──────────────────────────────────────────

def test_the_scaffold_is_the_games():
    base = {"engaged": 0, "confused": 1, "frustrated": 2, "bored": 0}     # useScaffold.js, written out again
    first_final = {"engaged": 4, "bored": 4, "confused": 3, "frustrated": 3}
    for emotion, b in base.items():
        for n in range(7):
            level = min(b + n, 4)                                           # no mastery passed: the full ladder
            assert baseline.scaffold(emotion, n) == level
            assert baseline.final_hint_ok(level, n) == (level >= 4 and n >= 3)
        assert min(n for n in range(1, 7) if baseline.final_hint_ok(baseline.scaffold(emotion, n), n)) \
            == first_final[emotion]
    assert baseline.scaffold(None, 2) == baseline.scaffold("unheard-of", 2) == 2


def _walk(emotion, animated=False):
    game = dict(baseline.fresh(emotion), animated=animated)
    rules = []
    for n in range(1, 7):
        p = baseline.decide(game, n)
        assert (p.action, p.reason_code, p.basis["version"]) == ("feedback", "retry_own",
                                                                 baseline.RULE_BASELINE_VERSION)
        rules.append(p.rule)
        game["animated"] |= p.basis["animation"]
        game["pushed"] |= p.basis["push"]
        game["final_ready"] |= p.basis["final_hint"]
    return rules


def test_the_rule_opens_the_animation_then_says_what_the_answer_does_then_offers_the_final_hint():
    assert _walk("engaged") == _walk("bored") == [A, P, W, F, W, W]
    assert _walk("confused") == _walk("frustrated") == [A, P, F, W, W, W]
    assert _walk("engaged", animated=True) == [W, P, W, F, W, W]     # opened by the rule already: once


def test_an_open_question_type_is_offered_when_new_or_once_per_lesson(monkeypatch):
    new = {"operation": "insertAtHead", "purpose": "practice", "ceiling_before": 1, "ceiling": 2, "active": 1}
    assert orch._unlock_due({}, new) == {"operation": "insertAtHead", "active": 1, "ceiling": 2, "fresh": True}
    old = dict(new, ceiling_before=2)                                     # earned before, never chosen
    assert orch._unlock_due({}, old)["fresh"] is False
    asked = {"unlock_asked": {"insertAtHead": 2}, "unlock_asked_at": {"insertAtHead": 1}, "finished": [{}] * 9}
    assert orch._unlock_due(asked, old) is None                           # asked in this lesson
    monkeypatch.setattr(orch.runtime, "path_on", lambda: True)            # with Mira's next steps: again, but not at once
    assert orch._unlock_due(asked, old)["fresh"] is False
    assert orch._unlock_due(dict(asked, finished=[{}] * 3), old) is None
    assert orch._unlock_due({}, dict(new, active=2)) is None              # already playing it
    assert orch._unlock_due({}, dict(new, purpose="review")) is None      # a review never moves a level
    assert orch._unlock_due({}, None) is None


# ── every authored wrong answer, run (pure) ───────────────────────────────────

def _built(op, qtype, intra, seed):
    with rand.seeded(seed):
        b = tasks.build(f"op:{op}:{qtype}", intra=intra, seed=seed, rng=random.Random(seed))
    return dict(b.private, targets=b.targets)


def _program_with(priv, sid, choice):
    """The fill-in program with only this pick differing from a working one (written out again)."""
    lines = list(priv["question"]["pseudocode"])
    for s, slot in priv["slots"].items():
        lines[slot["line"]] = lines[slot["line"]].replace("___", choice if s == sid else slot["answer_text"], 1)
    return lines


def _told_truly(priv, target, choice, lines):
    op = priv["operation"]
    board = baseline.board(priv["question"])
    said = baseline.consequence(priv, target, choice)
    assert said is not None, (op, target, choice)
    v = px.judge(op, lines, board)
    if v.correct:                     # works on their list: said for the smallest test list where it fails
        assert said["elsewhere"] and said["what"] != "works", (op, choice)
        assert any(not px.judge(op, lines, b).correct for b in iq.boards(op))
        return said
    assert said["elsewhere"] is None and said["what"] != "works", (op, choice)
    r = px.run(op, lines, board)
    if r.outcome == "compile_error":
        assert said["what"].startswith("cannot run"), (op, choice, said)
    elif r.outcome == "runtime_error":
        assert said["what"].startswith(("crashes", "never stops")), (op, choice, said)
    elif v.reason.startswith("the list ends up") and r.values:
        assert " → ".join(map(str, r.values)) + " → NULL" in said["what"], (op, choice, said, r.values)
    elif "memory leak" in v.reason:                 # every lost node, not only the judge's first
        assert all(str(n) in said["what"] for n in r.leaked), (op, choice, said, r.leaked)
        assert ("nodes" in said["what"]) == (len(r.leaked) > 1), (op, choice, said, r.leaked)
    return said


@pytest.mark.parametrize("op", sorted(TEMPLATES))
def test_every_authored_wrong_answer_is_run_and_told_truly(op):
    for intra in (1, 2, 3):
        for seed in range(3):
            priv = _built(op, "fill_blank", intra, seed)
            for sid, slot in priv["slots"].items():
                right = priv["question"]["pseudocode"][slot["line"]].replace("___", slot["answer_text"], 1)
                for choice in slot["labels"].values():
                    if choice == slot["answer_text"]:
                        continue
                    _told_truly(priv, sid, choice, _program_with(priv, sid, choice))
                    title, text = baseline.push_line(priv, {"target": sid, "choice": choice}, None)
                    assert right not in text, (op, choice, text)           # what THEIR answer does
            priv = _built(op, "find_bug", intra, seed)
            n = len(priv["question"]["pseudocode"])
            for line in range(n):                       # while the line is looked for: nothing is run
                assert baseline.consequence(priv, "line", priv["question"]["pseudocode"][line]) is None
                said = baseline.feedback(priv, {"target": "line", "choice": "x", "line": line}, 2, None, push=True)
                assert said["text"].endswith(baseline.HUNT_PUSH) and "→" not in said["text"]
            for fix in priv["labels"].values():
                if fix == priv["fix_text"]:
                    continue
                lines = list(priv["question"]["pseudocode"])
                lines[priv["bug_line"]] = fix
                _told_truly(priv, "fix", fix, lines)
                assert priv["fix_text"] not in baseline.push_line(priv, {"target": "fix", "choice": fix}, None)[1]
            priv = _built(op, "ordering", intra, seed)
            q = priv["question"]
            steps = [q["pseudocode"][i] for i in priv["valid_orders"][0]]
            wrong = [steps[:-1] + [d] for d in (q.get("distractors") or [])]       # a foreign block in the end
            wrong += [steps[::-1]] if [q["pseudocode"].index(x) for x in steps[::-1]] not in priv["valid_orders"] \
                else []
            for order in wrong:
                _told_truly(priv, "order", "\n".join(order), order)


def test_a_lost_list_names_every_node_it_loses():
    """The judge names the first lost node; Mira names them all (found in the walk:
    `curr = NULL;` in deleteEntireList frees nothing, yet she said "loses node 29")."""
    lines = list(TEMPLATES["deleteEntireList"]["pseudocode"])
    lines[0] = "curr = NULL;"
    assert baseline._what("deleteEntireList", lines, px.Instance(values=(29, 80, 96)), "line") == \
        (False, "loses nodes 29, 80 and 96 without freeing them (a memory leak)")
    one = [x for x in TEMPLATES["removeAtHead"]["pseudocode"] if not x.startswith("free")]
    assert baseline._what("removeAtHead", one, px.Instance(values=(29, 80, 96)), "line") == \
        (False, "loses node 29 without freeing it (a memory leak)")


# ── on the routes ─────────────────────────────────────────────────────────────

def _seq(s):
    return s.db.execute(select(func.max(TeachingEvent.seq)).where(TeachingEvent.user_id == s.alice.id)).scalar() or 0


def _facts(s, kind, since):
    return list(s.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == s.view["run_id"],
                                                         TeachingEvent.seq > since, TeachingEvent.kind == kind)
                             .order_by(TeachingEvent.seq)).scalars())


def _rules(s, since):
    return [e.payload["rule"] for e in _facts(s, "action_executed", since)]


def _serve(monkeypatch, op, qtype):
    """The lesson's next question is this one (the game's rule picks the op and type
    from the student's record; these tests need a given type)."""
    monkeypatch.setattr(course, "rule_next", lambda db, run, state: course.item_of(
        db, run, course.mastery(db, run), op, "practice", qtype=qtype, rule="game.practice"))


def _open(agent):
    lesson(agent)
    agent.act("start")
    inst = _inst(agent)
    return inst, inst.private_grading


def test_the_first_wrong_answer_opens_the_animation_and_says_the_steps_hint(agent):
    inst, priv = _open(agent)
    target = grading.open_target(priv, _state(agent)["progress"])
    slot = priv["slots"][target]
    before = _seq(agent)
    wrong = answer(agent, right=False)
    agent.act("submit", wrong)
    v, turn = agent.view, agent.view["teacher_turn"]
    hint = priv["question"]["step_hints"][slot["line"]]
    assert turn["title"] == "Not that one"
    assert turn["text"] == f"`{slot['labels'][wrong['option_id']]}` doesn’t fit line {slot['line'] + 1}. {hint}"
    assert v["effect"]["kind"] == "animation" and v["effect"]["operation"] == priv["operation"]
    helps = {e.payload["help_kind"]: e.payload for e in _facts(agent, "help_delivered", before)}
    assert set(helps) == {"hint", "animation"} and all(h["inline"] for h in helps.values())
    assert (helps["hint"]["help_id"], helps["hint"]["ref"]) == (turn["help_id"], f"step_hint:{slot['line']}")
    assert helps["hint"]["covers"] == grading.covered(priv, _state(agent)["progress"], target)
    assert helps["animation"]["help_id"] == v["effect"]["help_id"]
    assert sorted(helps["animation"]["covers"]) == sorted(priv["targets"])     # it shows every step
    assert _rules(agent, before) == [A]
    row = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == v["run_id"],
                                                          TeachingDecision.kind == "in_item")).scalars().one()
    assert (row.executor, row.rule_proposal["rule"], row.input) == ("rule", A, None)
    agent.shown(turn["help_id"])                               # the page showed Mira's line
    agent.shown(v["effect"]["help_id"])
    assert len(_facts(agent, "help_shown", before)) == 2
    right = _seq(agent)
    agent.act("submit", answer(agent))
    assert "effect" not in agent.view                          # the animation opened once, on that move
    graded = _facts(agent, "answer_graded", right)[0]
    ev = agent.db.execute(select(LearningEvidence).where(LearningEvidence.event_id == graded.id)).scalars().all()
    assert ev and {r.classification for r in ev if r.is_primary} == {"assisted"}   # a hint counts as help


def test_the_second_wrong_answer_says_what_the_answer_does_on_this_list(agent):
    inst, priv = _open(agent)
    target = grading.open_target(priv, _state(agent)["progress"])
    slot = priv["slots"][target]
    wrong = answer(agent, right=False)
    agent.act("submit", wrong)
    before = _seq(agent)
    agent.act("submit", wrong)
    turn = agent.view["teacher_turn"]
    choice = slot["labels"][wrong["option_id"]]
    q = priv["question"]
    lines = _program_with(priv, target, choice)
    v = px.judge(priv["operation"], lines, baseline.board(q))
    hint = q["step_hints"][slot["line"]]
    assert turn["title"] == "Let’s look at your answer" and turn["text"].endswith(hint)
    n = slot["line"] + 1
    if v.correct:
        assert turn["text"].startswith(f"With `{choice}` in line {n}, the program works on this list, but not on "
                                       "every list: on ")
    else:
        assert turn["text"].startswith(f"On this list, with `{choice}` in line {n}, the program ")
    assert q["pseudocode"][slot["line"]].replace("___", slot["answer_text"], 1) not in turn["text"]
    helps = [e.payload for e in _facts(agent, "help_delivered", before)]
    assert [(h["help_kind"], h["help_id"]) for h in helps] == [("consequence", turn["help_id"])]
    assert _rules(agent, before) == [P] and "effect" not in agent.view
    agent.act("submit", wrong)
    assert agent.view["teacher_turn"]["title"] == "Still not it"          # once per question


def test_while_the_bug_line_is_looked_for_nothing_is_run(agent, monkeypatch):
    _serve(monkeypatch, "insertAtHead", "find_bug")
    inst, priv = _open(agent)
    hints = priv["question"]["step_hints"]
    wrong = answer(agent, right=False)                         # a line that is not the bug
    n = wrong["line"] + 1
    agent.act("submit", wrong)
    t1 = agent.view["teacher_turn"]
    assert (t1["title"], t1["text"]) == (f"Line {n} isn’t the bug", f"Line {n} does its job. {hints[wrong['line']]}")
    assert hints[priv["bug_line"]] not in t1["text"] or hints[priv["bug_line"]] == hints[wrong["line"]]
    before = _seq(agent)
    agent.act("submit", wrong)
    t2 = agent.view["teacher_turn"]
    assert t2["text"] == f"Line {n} does its job. {hints[wrong['line']]} {baseline.HUNT_PUSH}"
    assert "On this list" not in t2["text"] and "→" not in t2["text"]
    assert _rules(agent, before) == [P]
    assert [e.payload["help_kind"] for e in _facts(agent, "help_delivered", before)] == ["hint"]
    agent.act("submit", answer(agent))
    assert agent.view["teacher_turn"]["text"] == (f"Line {priv['bug_line'] + 1} is the bug. Now choose the version "
                                                  f"of line {priv['bug_line'] + 1} that works.")


def test_a_wrong_fix_is_run_on_this_list(agent, monkeypatch):
    _serve(monkeypatch, "insertAtHead", "find_bug")
    inst, priv = _open(agent)
    agent.act("submit", answer(agent))                         # the line, first try
    assert agent.view["teacher_turn"]["title"] == "You found it"
    wrong = answer(agent, right=False)
    agent.act("submit", wrong)                                 # the fix's hint, the animation
    assert agent.view["teacher_turn"]["title"] == "Not that fix" and agent.view["effect"]["kind"] == "animation"
    agent.act("submit", wrong)                                 # what that fix does
    fix, n = priv["labels"][wrong["option_id"]], priv["bug_line"] + 1
    lines = list(priv["question"]["pseudocode"])
    lines[priv["bug_line"]] = fix
    v = px.judge(priv["operation"], lines, baseline.board(priv["question"]))
    text = agent.view["teacher_turn"]["text"]
    lead = (f"With line {n} as `{fix}`, the program works on this list, but not on every list" if v.correct
            else f"On this list, with line {n} as `{fix}`, the program ")
    assert text.startswith(lead) and priv["fix_text"] not in text


def test_a_wrong_order_names_the_step_and_its_run(agent, monkeypatch):
    _serve(monkeypatch, "insertAtHead", "ordering")
    inst, priv = _open(agent)
    agent.act("submit", answer(agent, right=False))            # a block from another program, in the end
    t1 = agent.view["teacher_turn"]
    assert t1["title"] == "One block doesn’t belong" and t1["text"].startswith('"')
    agent.act("submit", answer(agent, right=False))
    t2 = agent.view["teacher_turn"]
    assert t2["title"] == "Let’s look at your answer" and t2["text"].startswith("On this list, the program in your "
                                                                                "order ")


@pytest.mark.parametrize("emotion,at", [("engaged", 4), ("frustrated", 3)])
def test_the_final_hint_opens_at_scaffold_4_only_when_asked_for_the_step_on_screen(agent, monkeypatch, emotion, at):
    monkeypatch.setattr(course, "behaviour_emotion", lambda db, run: emotion)
    inst, priv = _open(agent)
    assert priv["emotion"] == emotion
    target = grading.open_target(priv, _state(agent)["progress"])
    slot = priv["slots"][target]
    right_line = priv["question"]["pseudocode"][slot["line"]].replace("___", slot["answer_text"], 1)
    wrong = answer(agent, right=False)
    for _ in range(at - 1):
        agent.act("submit", wrong)
        assert "final_hint" not in agent.view and "reveal" not in agent.view["actions"]
    agent.act("reveal", expect=422)                            # not before scaffold 4
    agent.act("submit", wrong)
    assert agent.view["final_hint"] == {"available": True} and "reveal" in agent.view["actions"]
    assert right_line not in json.dumps(agent.view, ensure_ascii=False)       # no answer until asked
    assert agent.view["teacher_turn"]["text"].endswith(baseline.FINAL_HINT_NOTE)
    before = _seq(agent)
    agent.act("reveal")
    fh = agent.view["final_hint"]
    assert (fh["label"], fh["answer"], fh["step"]) == (f"Step {slot['line'] + 1} is", right_line, slot["line"] + 1)
    assert [e.payload["kind"] for e in _facts(agent, "help_requested", before)] == ["final_hint"]
    delivered = [e.payload for e in _facts(agent, "help_delivered", before)]
    assert [(d["help_kind"], d["covers"], d["by"]) for d in delivered] == [("final_hint", [target], "student")]
    assert agent.view["teacher_turn"]["help_id"] == fh["help_id"] == delivered[0]["help_id"]
    assert agent.view["teacher_turn"]["text"].startswith(f"Step {slot['line'] + 1} is: `{right_line}`")
    agent.act("submit", answer(agent))
    if agent.view["screen"] == "task":                         # the next step: closed again, theirs to open
        assert agent.view["final_hint"] == {"available": True}


def test_the_animation_button_is_help_and_the_game_still_opens_it_once_by_itself(agent, monkeypatch):
    inst, priv = _open(agent)
    before = _seq(agent)
    agent.act("animate")
    assert agent.view["effect"]["kind"] == "animation"
    assert [e.payload["kind"] for e in _facts(agent, "help_requested", before)] == ["animation"]
    d = [e.payload for e in _facts(agent, "help_delivered", before)]
    assert [(x["help_kind"], x["by"]) for x in d] == [("animation", "student")]
    assert sorted(d[0]["covers"]) == sorted(priv["targets"])
    agent.act("submit", answer(agent))                         # the next move: the effect was for that one
    assert "effect" not in agent.view
    before = _seq(agent)
    agent.act("submit", answer(agent, right=False))            # the game's own opening, as AgenticSession's
    assert agent.view["effect"]["kind"] == "animation" and _rules(agent, before) == [A]
    before = _seq(agent)
    agent.act("submit", answer(agent, right=False))
    assert "effect" not in agent.view and _rules(agent, before) == [P]
    from test_teaching_events import _script
    _script(monkeypatch, "lab:tail")                           # not on a lab exercise: the game's button only
    agent.open_run(restart=True)
    agent.act("start")
    agent.act("animate", expect=422)


def test_help_asked_for_on_a_lesson_question_is_mira_s_line_and_the_board_stays(agent):
    inst, priv = _open(agent)
    target = grading.open_target(priv, _state(agent)["progress"])
    hint = priv["question"]["step_hints"][priv["slots"][target]["line"]]
    before = _seq(agent)
    agent.act("help")
    v = agent.view
    assert v["screen"] == "task" and "help" not in v                       # no help screen over the board
    assert (v["teacher_turn"]["title"], v["teacher_turn"]["text"]) == (baseline.HINT_TITLE, hint)
    d = [e.payload for e in _facts(agent, "help_delivered", before)]
    assert [(x["help_kind"], x["by"], x["inline"], x["help_id"]) for x in d] == [
        ("hint", "student", True, v["teacher_turn"]["help_id"])]
    assert len(_facts(agent, "help_requested", before)) == 1
    before = _seq(agent)
    r = agent.client.post(f"/api/teaching/runs/{v['run_id']}/questions",
                          json={"request_id": "ask-hint-01", "revision": v["revision"], "instance_id": inst.id,
                                "text": "I don't get it, can I have a hint?"})
    out = r.json()
    assert r.status_code == 200 and out["reply"]["class"] == "content_help"
    assert out["view"]["screen"] == "task" and out["view"]["teacher_turn"]["text"] == hint
    assert [e.payload["help_kind"] for e in _facts(agent, "help_delivered", before)] == ["hint"]   # the same help


def test_a_new_question_type_waits_for_the_students_choice_and_binds_the_next_question(agent):
    inst, priv = _open(agent)
    op = priv["operation"]
    solve(agent)
    v = agent.view
    assert v["unlock"] == {"operation": op, "from": "Fill in the Blank", "to": "Find the Bug", "fresh": True}
    assert "next" not in v["actions"] and {"advance", "stay"} <= set(v["actions"])
    assert [b["action"] for b in v["teacher_turn"]["buttons"]] == ["advance", "stay"]
    agent.act("next", expect=422)
    prepared = agent.db.get(TeachingRun, v["run_id"]).state["prepared"]["instance"]
    before = _seq(agent)
    agent.act("advance")
    m = agent.db.execute(select(Mastery).where(Mastery.user_id == agent.alice.id, Mastery.operation == op)).scalar_one()
    assert (m.type_unlocked, m.active_type_level) == (2, 2)
    chosen = [(e.payload["choice"], e.payload["from"], e.payload["to"]) for e in _facts(agent, "level_chosen", before)]
    assert chosen == [("advance", 1, 2)]
    assert agent.db.get(TeachingInstance, prepared).status == "discarded"      # chosen again with the new level
    assert "unlock" not in agent.view and "next" in agent.view["actions"]
    assert agent.view["teacher_turn"]["text"] == "Find the Bug it is, from your next Insert at Head question."
    for _ in range(3):                                         # the game's next questions, at the chosen levels
        mmap = gm.get_mastery_map(agent.db, agent.alice.id, "singly")
        plan = gm.plan_next(agent.db, agent.alice.id, "singly", op, mmap)
        agent.act("next")
        key = _inst(agent).item_key
        assert key == f"op:{plan.operation}:{gm._TYPE_BY_LEVEL[gm.played_level(mmap, plan.operation)]}"
        if plan.operation == op:
            assert key.endswith(":find_bug")
            break
        solve(agent)
        if "stay" in agent.view["actions"]:
            agent.act("stay")


def test_staying_keeps_the_type_and_the_question_chosen_ahead(agent):
    inst, priv = _open(agent)
    solve(agent)
    prepared = agent.db.get(TeachingRun, agent.view["run_id"]).state["prepared"]["instance"]
    agent.act("stay")
    m = agent.db.execute(select(Mastery).where(Mastery.user_id == agent.alice.id,
                                               Mastery.operation == priv["operation"])).scalar_one()
    assert (m.type_unlocked, m.active_type_level) == (2, 1)
    assert agent.view["teacher_turn"]["text"] == "More Fill in the Blank first, then."
    agent.act("next")
    assert agent.view["task"]["instance_id"] == prepared


def test_a_question_says_why_it_comes_now_as_the_game_does(agent, monkeypatch):
    _, priv = _open(agent)
    assert "banner" not in agent.view and "why" not in agent.view            # plain practice: no banner
    monkeypatch.setattr(course, "rule_next", lambda db, run, state: course.item_of(
        db, run, course.mastery(db, run), "removeAtHead", "detour", rule="game.detour"))
    solve(agent)
    if "stay" in agent.view["actions"]:
        agent.act("stay")
    agent.act("next")
    assert agent.view["banner"] == {"kind": "detour", "text": baseline.BANNER["detour"]}
    rows = orch.decisions.for_run(agent.db, agent.view["run_id"])
    assert rows[-1]["why"] == baseline.BANNER["detour"]                     # the teacher reads what they read


def test_group_a_never_asks_for_a_model(agent, monkeypatch):
    from app.services import anthropic_client
    from app.services.teaching import memory
    asked = []

    def no_model(purpose="interactive", *a, **k):
        asked.append(purpose)
        raise AssertionError(f"Group A asked for a model client ({purpose})")
    monkeypatch.setattr(anthropic_client, "get_client", no_model)
    monkeypatch.setattr(memory, "summarize_in_background", lambda user_id: asked.append("retelling"))
    monkeypatch.setattr(settings, "tutor_agent_memory_summary", "model")       # retellings on: still none
    _open(agent)
    agent.act("animate")
    wrong = answer(agent, right=False)
    for _ in range(4):
        agent.act("submit", wrong)
    agent.act("reveal")
    r = agent.client.post(f"/api/teaching/runs/{agent.view['run_id']}/questions",
                          json={"request_id": "q-" + "1" * 10, "revision": agent.view["revision"],
                                "instance_id": agent.view["task"]["instance_id"], "text": "why is this line wrong?"})
    assert r.status_code == 200, r.text
    agent.view = r.json().get("view") or agent.view
    solve(agent)
    for a in ("stay", "next"):
        if a in agent.view["actions"]:
            agent.act(a)
    solve(agent)
    assert asked == []
    rows = agent.db.execute(select(TeachingDecision)).scalars().all()
    assert rows and {(r.executor, r.input is None, r.model) for r in rows} == {("rule", True, None)}


def test_group_b_without_its_model_teaches_and_does_not_read_out_group_as_hint(agent, monkeypatch):
    """Until the conversation repair of TA6.6, Group B ran this file's rule when its model failed: a
    student who asked got the same hint again. Group A keeps that rule, Group B has Mira's own teaching."""
    from app.services.teaching import decisions, planner
    from test_teaching_planner import FakeModel, NoClose, default_answer, move
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    planner.reset()
    fake = FakeModel()
    fake.answer = lambda inp: default_answer(inp) if inp["kind"] == "between" else RuntimeError("provider down")
    monkeypatch.setattr(decisions, "open_session", lambda: NoClose(agent.db))
    monkeypatch.setattr(decisions, "make_client", lambda: fake)
    try:
        lesson(agent)
        agent.act("start")
        priv = _inst(agent).private_grading
        if priv["qtype"] != "fill_blank":
            pytest.skip("the planner chose another type")
        status, _ = move(agent, "submit", answer(agent, right=False))
        assert status == 202                                   # the page waits for the teacher
        row = agent.db.execute(select(TeachingDecision).where(TeachingDecision.kind == "in_item")).scalars().one()
        assert (row.status, row.executor, row.rule_proposal["rule"]) == ("executed", "rule", "mira.effect")
        assert row.fallback_reason == "provider_error"
        turn = agent.view["teacher_turn"]
        assert turn["title"] == "Here’s what your answer does" and turn["text"].startswith("With `")
        assert "effect" not in agent.view                      # no animation of the whole operation on a first slip
    finally:
        planner.reset()


# ── the golden record ──────────────────────────────────────────────────────────

L = {"do": "lesson", "operation": "insertAtHead"}
START, NEXT, SOLVE = {"do": "start"}, {"do": "next"}, {"do": "solve"}
RIGHT, WRONG = {"do": "submit", "right": True}, {"do": "submit", "right": False}
ADVANCE, STAY = {"do": "advance?"}, {"do": "stay?"}          # the choice, when the screen offers one
REVEAL = {"do": "reveal"}

STUDENTS = {
    "A1": {"name": "Clean through unit 1",
           "says": "Right first time everywhere; tries each new question type at once. Unit 1 is mastered.",
           "moves": [L, START] + [SOLVE, ADVANCE, NEXT] * 7 + [SOLVE]},
    "A2": {"name": "Struggles on the first fill-in",
           "says": "Four wrong picks on one blank: the animation, what the pick does, the final hint; opens it.",
           "moves": [L, START, WRONG, WRONG, WRONG, WRONG, REVEAL, SOLVE, STAY, NEXT]},
    "A3": {"name": "Frustrated by the third question",
           "says": "Keeps missing: from the third question the game reads frustration, the final hint opens at "
                   "the third wrong answer; a detour follows.",
           "moves": [L, START] + [WRONG, WRONG, WRONG, WRONG, REVEAL, SOLVE, STAY, NEXT] * 3 + [WRONG, SOLVE]},
    "A4": {"name": "Finds the bug the long way",
           "says": "Two wrong lines (no run while looking), the line, two wrong fixes, the final hint for the fix.",
           "moves": [L, START, SOLVE, ADVANCE, NEXT, SOLVE, STAY, NEXT,
                     WRONG, WRONG, RIGHT, WRONG, WRONG, REVEAL, SOLVE, NEXT]},
    "A5": {"name": "A wrong fix, run",
           "says": "Finds the line first, then a wrong fix twice: what that fix does on this list.",
           "moves": [L, START, SOLVE, ADVANCE, NEXT, SOLVE, STAY, NEXT, RIGHT, WRONG, WRONG, SOLVE, NEXT]},
    "A6": {"name": "Ordering with a block that does not belong",
           "says": "Gets to ordering, puts another program's line last four times, opens the final hint.",
           "moves": [L, START] + [SOLVE, ADVANCE, NEXT] * 4 + [WRONG, WRONG, WRONG, WRONG, REVEAL, SOLVE]},
    "A7": {"name": "Stays, uses the buttons, asks",
           "says": "Keeps practising fill-ins, opens the animation by hand, asks Mira for help and why this "
                   "question, presses the hint button.",
           "moves": [L, START, {"do": "animate"}, {"do": "ask", "text": "why does the order of these lines matter?"},
                     WRONG, {"do": "help"}, SOLVE, STAY, NEXT, {"do": "ask", "text": "why this question?"},
                     SOLVE, STAY, NEXT]},
}


def _fact_words(e) -> str:
    p = e.payload or {}
    if e.kind in ("answer_graded", "probe_answered", "repair_performed"):
        return f"{e.kind} {p.get('target')} {p.get('outcome')} try {p.get('attempt_index')}"
    if e.kind == "help_delivered":
        return f"help_delivered {p.get('help_kind')} {p.get('ref')} covers {len(p.get('covers') or [])}"
    if e.kind in ("help_requested", "help_shown"):
        return f"{e.kind} {p.get('kind') or p.get('help_kind')}"
    if e.kind == "action_executed":
        return f"action_executed {p.get('action')} {p.get('rule')}"
    if e.kind == "level_chosen":
        return f"level_chosen {p.get('operation')} {p.get('choice')} {p.get('from')}->{p.get('to')}"
    if e.kind in ("item_issued", "candidate_prepared"):
        return f"{e.kind} {p.get('item_key')} {p.get('purpose')}"
    if e.kind == "item_closed":
        return f"item_closed {p.get('how')}"
    return e.kind


SKIP_FACTS = {"assessment_recorded", "milestone_seen", "item_shown", "decision_requested"}


def _record(rp, move, out, seq_before, decisions_before, attempts_before) -> dict:
    db, v = rp.db, rp.view
    task = v.get("task") or {}
    inst = db.get(TeachingInstance, task["instance_id"]) if task.get("instance_id") else None
    turn = v.get("teacher_turn") or {}
    facts = db.execute(select(TeachingEvent).where(TeachingEvent.seq > seq_before)
                       .order_by(TeachingEvent.seq)).scalars().all()
    made = [d for d in db.execute(select(TeachingDecision).order_by(TeachingDecision.created_at)).scalars()
            if d.id not in decisions_before]
    step = {
        "move": move, "ok": out.get("ok"), "refused": out.get("refused"), "reply": out.get("reply"),
        "screen": v.get("screen"), "item": task.get("item_key"),
        "course": ((inst.private_grading.get("course") or {}).get("purpose") if inst else None),
        "emotion": inst.private_grading.get("emotion") if inst else None,
        "actions": v.get("actions"), "message": v.get("message"),
        "mira": ({"title": turn.get("title"), "text": turn.get("text"),
                  "buttons": [b["action"] for b in turn.get("buttons") or []], "help": bool(turn.get("help_id"))}
                 if turn else None),
        "effect": (v.get("effect") or {}).get("kind"), "banner": (v.get("banner") or {}).get("kind"),
        "final_hint": ({k: v["final_hint"].get(k) for k in ("available", "label", "answer")}
                       if v.get("final_hint") else None),
        "unlock": v.get("unlock"),
        "decisions": [f"{d.kind} {d.executor} {(d.rule_proposal or {}).get('rule')}" for d in made],
        "facts": [_fact_words(e) for e in facts if e.kind not in SKIP_FACTS],
    }
    rows = db.execute(select(QuestionAttempt).order_by(QuestionAttempt.completed_at)).scalars().all()
    if len(rows) > attempts_before:
        a = rows[-1]
        m = db.execute(select(Mastery).where(Mastery.operation == a.operation)).scalar_one_or_none()
        step["recorded"] = {"operation": a.operation, "type": a.question_type, "purpose": a.purpose,
                            "passed": a.passed, "errors": a.error_count, "scaffold": a.scaffold_level,
                            "emotion": a.emotion,
                            "mastery": [m.type_unlocked, m.active_type_level, m.best_perfect_type] if m else None}
    return {k: x for k, x in step.items() if x not in (None, [], False) or k in ("ok", "screen")}


def replay(moves, planner="rule", **switches) -> list[dict]:
    """A student's moves through the sandbox (planner `rule`; `switches` = other runtime
    switches, e.g. mode="shadow"): `solve` = right answers until the question closes;
    `advance?` / `stay?` = that choice, when it is offered."""
    rp = sandbox._Replay(planner)
    steps = []
    try:
        with runtime.use(dataclasses.replace(rp.overrides(), **switches)):
            for move in moves:
                do = move["do"]
                if do.endswith("?"):
                    if do[:-1] not in (rp.view.get("actions") or []):
                        continue
                    move = {"do": do[:-1]}
                solving = do == "solve"
                for _ in range(12 if solving else 1):
                    if solving and rp.view.get("screen") != "task":
                        break
                    one = RIGHT if solving else move
                    rp.t += sandbox.STEP
                    seq = rp.db.execute(select(func.max(TeachingEvent.seq))).scalar() or 0
                    ds = set(rp.db.execute(select(TeachingDecision.id)).scalars())
                    n = rp.db.execute(select(func.count()).select_from(QuestionAttempt)).scalar()
                    try:
                        out = rp.apply(one)
                    except sandbox.SandboxError as e:
                        out = {"ok": False, "refused": str(e)}
                    if out.get("ok"):
                        rp.settle()
                    steps.append(_record(rp, one, out, seq, ds, n))
                    if not out.get("ok"):
                        return steps
    finally:
        rp.close()
    return steps


def golden() -> dict:
    return {"_comment": "Written by tests/test_teaching_baseline_a.py --write: Group A's fixed students "
                        "(the rule baseline, TA6.5) replayed through the demo sandbox. Read the diff when it "
                        "changes: every line Mira says and every decision.",
            "version": baseline.RULE_BASELINE_VERSION,
            "students": {k: {"name": s["name"], "says": s["says"], "steps": replay(s["moves"])}
                         for k, s in STUDENTS.items()}}


def test_the_rule_baseline_is_frozen():
    assert GOLDEN.exists(), "run: python tests/test_teaching_baseline_a.py --write"
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))
    got = json.loads(json.dumps(golden(), ensure_ascii=False))
    assert want["version"] == baseline.RULE_BASELINE_VERSION, \
        "RULE_BASELINE_VERSION changed: rewrite the golden record (--write) and read the diff"
    for sid, student in got["students"].items():
        old = want["students"].get(sid, {}).get("steps")
        for i, step in enumerate(student["steps"]):
            assert old is not None and i < len(old) and old[i] == step, (
                f"{sid} step {i} differs from the frozen rule baseline: bump baseline.RULE_BASELINE_VERSION, "
                f"rewrite (--write) and read the diff.\nfrozen: {old[i] if old and i < len(old) else None}\n"
                f"now:    {step}")
        assert len(student["steps"]) == len(old), f"{sid}: a different number of steps"
    assert set(got["students"]) == set(want["students"])


def test_the_golden_students_show_every_rule():
    """The frozen students reach every rule of the baseline and every Mira line kind."""
    got = golden()
    every = [s for st in got["students"].values() for s in st["steps"]]
    facts = " ".join(f for s in every for f in s.get("facts", []))
    for rule in (A, P, F, W):
        assert f"feedback {rule}" in facts, rule
    titles = {(s.get("mira") or {}).get("title") for s in every}
    for title in ("Hi, I’m Mira", "Not that one", "Still not it", "Let’s look at your answer", baseline.HINT_TITLE,
                  "The answer for this step", "You found it", "There it is", "Not that fix",
                  "One block doesn’t belong", "New question type unlocked", "Unit 1 is done", "Solved on your own"):
        assert title in titles, title
    assert any(s.get("banner") == "detour" for s in every)
    assert any((s.get("recorded") or {}).get("emotion") == "frustrated" for s in every)
    assert any(s.get("reply") for s in every)


SEEN = ("move", "ok", "refused", "reply", "screen", "item", "course", "emotion", "actions", "message", "mira",
        "effect", "banner", "final_hint", "unlock", "recorded", "facts")


def test_shadow_shows_every_golden_student_what_the_rule_shows():
    """TA6.5 B exit: under TUTOR_AGENT_MODE=shadow with policy agent_memory (the stand-in
    planner proposes at every decision), each golden student sees exactly Group A's
    screens and lines, the record holds the same facts and the game the same attempts.
    The proposals are only logged."""
    for sid, student in STUDENTS.items():
        rule = replay(student["moves"])
        shadow = replay(student["moves"], planner="stand_in", mode="shadow", policy="agent_memory")
        assert [{k: s.get(k) for k in SEEN} for s in shadow] == [{k: s.get(k) for k in SEEN} for s in rule], sid
        made = [sum(len(s.get("decisions", [])) for s in steps) for steps in (rule, shadow)]
        assert made[1] > made[0], (sid, made)              # the planner was asked; nothing it said was shown


def _write() -> None:
    new = golden()
    if GOLDEN.exists():
        old = json.loads(GOLDEN.read_text(encoding="utf-8"))
        if old.get("version") == new["version"] and old.get("students") != json.loads(
                json.dumps(new["students"], ensure_ascii=False)):
            sys.exit(f"The rule baseline changed under the same version {new['version']}: bump "
                     "baseline.RULE_BASELINE_VERSION first, then --write again.")
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {GOLDEN} ({sum(len(s['steps']) for s in new['students'].values())} steps)")


if __name__ == "__main__":
    if "--write" in sys.argv:
        _write()
    else:
        print(__doc__)

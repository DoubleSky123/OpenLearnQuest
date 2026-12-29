"""TA6.5 phase C: Group B teaches on a lesson question (contract v2).

A fake model stands in for Haiku: it answers with the moves a test hands it, and keeps
what it was shown. What is checked here is the server's side: what the planner is
given (the question, the student's answers, what each does when run, the help so far,
the student's record; never the answer, never the typed question in the record), which
of its moves may run (guards.check_lesson, delivery.py), how a move reaches the screen
(Mira's line, the help it counts as, the animation, an offer, a quiet line), and what
runs instead: Mira's own teaching without a model (tutoring.py, since the conversation repair of
TA6.6; before it, Group A's hint). Group A itself makes no model call. What she teaches there is
checked in test_teaching_tutoring.py and test_teaching_conversation.py.

The line-1 example is TA6.5 section 6.4's authoring fixture: Find the Bug in tail
insertion, appending 40 to 72 -> 52 -> 86 -> NULL, the bug on line 3
(`newNode = createNode(head.value);`), the student clicks line 1. Its four students
are synthetic records (`PROFILES`) handed to the planner as its memory context; each
gets the move the section's table describes, and every one of them passes the checks.
"""
import json
import random
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Base
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingRun
from app.services.static_questions import TEMPLATES
from app.services.teaching import (baseline, decisions, delivery, grading, guards, lesson_teacher, planner, questions, sandbox,
                                   solution, tutoring, tasks, turns)

from test_teaching_events import _inst, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import lesson
from test_teaching_planner import NoClose, default_answer, move, rows, tutor  # noqa: F401  (tutor is a fixture)


# ── the fake model's moves ─────────────────────────────────────────────────────

V2 = {"schema_version": "2", "candidate_id": None, "target_kc": None, "hypotheses": [], "diagnosis": "unclear",
      "evidence_ids": [], "reason": "Synthetic test move.", "expected_observation": ""}


def mira(action, strategy, text="", *, question=None, title="", code="diagnose_hypothesis", **kw):
    """One lesson move (contract v2) with Mira's words."""
    out = dict(V2, action=action, strategy=strategy, reason_code=code,
               delivery=None if action == "retry" else {"title": title, "text": text, "question": question})
    out.update(kw)
    return out


def teach(*moves):
    """The fake model: between questions the first card; on a lesson question the next
    of `moves` (the last one repeats), each a move or a function of the input."""
    queue = list(moves)

    def answer_(inp):
        if inp.get("contract") != lesson_teacher.CONTRACT:
            return default_answer(inp)
        m = queue.pop(0) if len(queue) > 1 else queue[0]
        return m(inp) if callable(m) else m
    return answer_


def asked(s):
    """What the planner was shown on lesson questions, in order."""
    return [c["input"] for c in s.fake.calls if c["input"].get("contract") == lesson_teacher.CONTRACT]


def ask(s, text, expect=200):
    v = s.view
    r = s.client.post(f"/api/teaching/runs/{v['run_id']}/questions",
                      json={"request_id": str(uuid.uuid4()), "revision": v["revision"],
                            "instance_id": (v.get("task") or {}).get("instance_id"), "text": text})
    assert r.status_code == expect, r.text
    s.view = s.client.get(f"/api/teaching/runs/{v['run_id']}").json()
    return r.json()


def turn(s):
    return s.view.get("teacher_turn") or {}


def helps(s):
    """The help delivered on the question on screen: (kind, by) in order."""
    evs = s.db.execute(select(TeachingEvent).where(TeachingEvent.instance_id == s.view["task"]["instance_id"],
                                                   TeachingEvent.kind == "help_delivered")
                       .order_by(TeachingEvent.seq)).scalars()
    return [(e.payload["help_kind"], e.payload.get("by")) for e in evs]


def lesson_rows(s):
    return [d for d in rows(s) if d.kind == "in_item"]


# ── a lesson question on screen ───────────────────────────────────────────────

LINE1 = ["curr = head;", "while (curr.next != NULL) curr = curr.next;", "newNode = createNode(head.value);",
         "curr.next = newNode;"]
FIX = "newNode = createNode(40);"
WRONG_FIXES = ["newNode = createNode(curr.value);", "newNode = curr;"]


def line1(private, public):
    """TA6.5 section 6.4's fixture: append 40 to 72 -> 52 -> 86 -> NULL; line 3 copies
    head's value instead."""
    nodes = [{"id": 1, "value": 72, "next": 2}, {"id": 2, "value": 52, "next": 3},
             {"id": 3, "value": 86, "next": None}]
    board = {"initialNodes": nodes, "operationValue": 40, "operationPosition": None,
             "goalPattern": [72, 52, 86, 40], "isMerge": False}
    labels = {"f1": FIX, "f2": WRONG_FIXES[0], "f3": WRONG_FIXES[1]}
    q = dict(private["question"], pseudocode=list(LINE1), bug_line=2, fix=FIX, options=[FIX] + WRONG_FIXES,
             initialNodes=nodes, operationValue=40, goalPattern=[72, 52, 86, 40],
             bug_explanation="head.value copies the first node's value: the new node has to hold 40.",
             step_hints=list(TEMPLATES["insertAtTail"]["step_hints"]))
    private.update(question=q, bug_line=2, fix="f1", labels=labels, fix_text=FIX, buggy_text=LINE1[2],
                   tags={"lines": {"2": {"answer": FIX, "options": {w: [] for w in WRONG_FIXES}}}, "bug": []})
    public.update(board=board, pseudocode=list(LINE1), fix_options=[{"id": k, "label": v} for k, v in labels.items()])


def put(s, item_key, *, edit=None, emotion=None, seed=7):
    """Make the question on screen `item_key`, built as the bank builds it (`edit`
    changes its payloads, e.g. the line-1 fixture; `emotion` the game's scaffold base)."""
    inst = _inst(s)
    built = tasks.build(item_key, intra=2, seed=seed, rng=random.Random(seed))
    private = dict(built.private, target_keys=built.target_keys, targets=built.targets,
                   course=inst.private_grading.get("course"), intra=2,
                   emotion=emotion or inst.private_grading.get("emotion"))
    public = dict(built.public)
    if edit:
        edit(private, public)
    inst.item_key, inst.exposure_key = built.item_key, built.exposure_key
    inst.private_grading, inst.public_payload, inst.board_json = private, public, public.get("board")
    run = s.db.get(TeachingRun, s.view["run_id"])
    run.state = dict(run.state, game=baseline.fresh(private.get("emotion")))
    s.db.commit()
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    return inst


def open_b(s, item_key=None, **kw):
    """A unit-1 lesson in Group B (agent_memory, the fake model) with `item_key` on
    screen (none: the lesson's own first question; `kw` = put's)."""
    lesson(s, "insertAtHead")
    move(s, "start")
    if item_key or kw:
        put(s, item_key or _inst(s).item_key, **kw)
    return _inst(s)


CLICK_LINE_1 = {"kind": "line", "line": 0}


# ── the line-1 click ──────────────────────────────────────────────────────────

def test_the_line_1_click_asks_the_planner_with_the_evidence_and_never_the_answer(tutor):
    tutor.fake.answer = teach(mira("explain", "brief_feedback", "Line 1 does what it should: `curr` starts at 72."))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    code, body = move(tutor, "submit", CLICK_LINE_1)
    assert code == 202 and body["teacher_turn"]["intent"] == "think" and body["result"]["outcome"] == "wrong"
    assert 0 < body["pending"]["wait_ms"] <= (planner.LESSON_BUDGET_S + decisions.GRACE_S) * 1000
    assert body["pending"]["about"] == "wrong_answer"
    [inp] = asked(tutor)
    raw = tutor.fake.calls[-1]["raw"]
    assert inp["kind"] == "lesson" and inp["trigger"] == "wrong_answer"
    ex = inp["exercise"]
    assert ex["code"] == [f"{i + 1}: {ln}" for i, ln in enumerate(LINE1)]          # the board's own code
    assert ex["board"] == {"list": "head → 72 → 52 → 86 → NULL", "new_value": 40}
    assert inp["this_answer"]["step"] == "line 1"
    assert "[WHAT THE LINES THEY RULED OUT DO] Lines 1-1" in inp["run"]["text"] and "curr → 72" in inp["run"]["text"]
    assert "NOT seen" in inp["run"]["note"]
    assert inp["smaller_example"]["list"] == "head → 4 → 9 → 2 → NULL"    # the one list of this turn, run by the server
    assert "tiny_example" not in raw and all(set(st) == {"code", "then"} for st in inp["smaller_example"]["steps"])
    assert any("finding the line IS the exercise" in r and "(line 1)" in r for r in inp["disclosure"])
    assert "Only the answer itself is held back" in inp["disclosure"][0]   # the rest is teaching, and is asked for
    assert inp["step_hint"] and "Never answer it" in inp["step_hint"]["use"]
    assert {r["id"] for r in inp["resources"]} == {"res-anim", "res-hint"}
    assert set(inp["allowed_actions"]) == {"explain", "ask", "smaller_example", "demonstrate", "hint", "offer",
                                           "retry"}
    # what the server keeps for itself never reaches the model; nor does the answer
    for hidden in ('"guard"', '"bug_line"', '"fix"', '"failed_strategy"', '"resource_refs"', '"trace"',
                   "createNode(40)", '"stuck"'):
        assert hidden not in raw, hidden
    # the move ran: Mira's own words, counted as help on the open step
    v = tutor.view
    assert "pending" not in v and turn(tutor)["text"] == "Line 1 does what it should: `curr` starts at 72."
    assert turn(tutor)["intent"] == "explain" and turn(tutor).get("help_id")
    assert helps(tutor) == [("explanation", "teacher")]
    d = lesson_rows(tutor)[-1]
    assert (d.status, d.executor, d.verdict["ok"]) == ("executed", "agent", True)
    ex_fact = tutor.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "action_executed",
                                                           TeachingEvent.decision_id == d.id)).scalar_one()
    assert ex_fact.payload["strategy"] == "brief_feedback" and ex_fact.payload["executor"] == "agent"


PROFILES = {
    # TA6.5 section 6.4's four students, as the memory context their planner is given (synthetic)
    "variable_vs_link": {
        "context": {"episodes": [{"alias": "EP1", "summary": "Moved head itself where a link had to change; "
                                                               "right after the animation."}],
                    "facts": [{"alias": "E1", "says": "picked head = newNode before linking, twice"}]},
        "trace": {"aliases": {"E1": "le_1", "EP1": "ep_1"}},
        "move": mira("explain", "contrastive_explanation",
                     "Line 1 is fine. Now both `curr` and `head` point to 72. Only a label changed. Every arrow "
                     "between nodes stayed where it was.", diagnosis="conceptual", evidence_ids=["E1"],
                     code="counter_misconception"),
        "shows": ("game_teach", "explanation"),
    },
    "traversal": {
        "context": {"facts": [{"alias": "E1", "says": "assignment lines right on their own, three times"},
                              {"alias": "E2", "says": "stop condition of a walk wrong twice"}]},
        "trace": {"aliases": {"E1": "le_1", "E2": "le_2"}},
        "move": mira("ask", "focused_question", "You placed `curr` at 72 correctly. Follow one arrow at a time "
                     "on the diagram.", question="Where does `curr` stop?", diagnosis="procedural",
                     evidence_ids=["E2"]),
        "shows": ("game_ask", "question"),
    },
    "experienced": {
        "context": {"facts": [{"alias": "E1", "says": "nine questions right on the first try, no help"}]},
        "trace": {"aliases": {"E1": "le_1"}},
        "move": mira("explain", "brief_feedback", "That starting position works. Compare the list the code "
                     "builds with the requested goal.", diagnosis="slip", hypotheses=["slip"],
                     code="retry_own"),
        "shows": ("game_teach", "explanation"),
    },
    "failed_similar": {
        "context": {"episodes": [{"alias": "EP1", "summary": "Find the bug in a walk: missed, after two hints."}]},
        "trace": {"aliases": {"EP1": "ep_1"}},
        "move": mira("smaller_example", "worked_step", "On a separate list, 4 → 9 → 2 → NULL, `p` starts at "
                     "4 and moves on, one node at a time. Every step follows one arrow.",
                     diagnosis="procedural", evidence_ids=["EP1"], code="simplify"),
        "shows": ("game_teach", "example"),
    },
}


@pytest.mark.parametrize("who", sorted(PROFILES))
def test_four_students_click_line_1_and_each_gets_the_move_their_record_calls_for(tutor, monkeypatch, who):
    """The same click, four records: the planner is given each student's own record,
    and each move of section 6.4's table passes every check and reaches the screen."""
    prof = PROFILES[who]
    monkeypatch.setattr(decisions, "_profile_context",
                        lambda db, run, cards, goal=None: {"context": prof["context"], "trace": prof["trace"]})
    tutor.fake.answer = teach(prof["move"])
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    [inp] = asked(tutor)
    assert inp["student"] == prof["context"]                                # their record reached the planner
    d = lesson_rows(tutor)[-1]
    assert d.verdict == {"ok": True, "reason": None, "detail": None}, d.verdict
    # the teacher reads how the move was meant: the strategy and the model's read of the student
    plain = decisions.plain(d)
    assert f"({prof['move']['strategy']})" in plain["model_proposed"]
    assert plain["model_read"] == decisions.DIAGNOSIS_SAYS[prof["move"]["diagnosis"]]
    key, kind = prof["shows"]
    t = turn(tutor)
    words = prof["move"]["delivery"]
    assert tutor.db.get(TeachingRun, tutor.view["run_id"]).state["turn"]["key"] == key
    assert t["text"].startswith(words["text"]) and t.get("question") == words.get("question")
    assert t["text"] == words["text"] or prof["move"]["action"] == "smaller_example" and "\n1. `" in t["text"]      # her words, then the list as it was run
    assert helps(tutor) == [(kind, "teacher")]
    assert tutor.view["task"]["phase"] == "line"                            # still looking for the bug
    assert "createNode(40)" not in json.dumps(tutor.view)


def test_group_a_says_the_same_line_on_every_click_of_line_1(agent, monkeypatch):
    """Section 6.4: the rule's answer to the click is a template; repeating the click
    repeats it (kept for the comparison with Group B)."""
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    lesson(agent, "insertAtHead")
    agent.act("start")
    put(agent, "op:insertAtTail:find_bug", edit=line1)
    said = []
    for _ in range(2):
        agent.act("submit", CLICK_LINE_1)
        said.append(turn(agent)["text"])
    assert said[0].startswith("Line 1 does its job.") and said[1].startswith(said[0])


# ── a move that did not help is not made again ────────────────────────────────

def test_the_same_mistake_after_a_question_that_did_not_help_gets_another_kind_of_move(tutor):
    first = mira("ask", "focused_question", "Look at where `curr` is after the loop on this list.",
                 question="Which node does `curr` stand on when the loop ends?")
    again = mira("ask", "diagnostic_question", "Think about the new node on this list.",
                 question="What value does the node you append hold?")
    tutor.fake.answer = teach(first, again)
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    move(tutor, "submit", {"kind": "line", "line": 1})
    inp = asked(tutor)[-1]
    assert inp["this_question"]["last_strategy_failed"] == "focused_question"
    assert inp["this_question"]["wrong_on_this_step"] == 2
    d = lesson_rows(tutor)[-1]
    # the second mistake is no time for another question: it is not on offer, and one is refused
    assert inp["this_turn"]["ask"] is False and "ask" not in inp["allowed_actions"]
    assert (d.verdict["ok"], d.verdict["reason"], d.executor) == (False, "unavailable", "rule")
    # Mira's own teaching ran instead: what line 2 does on their list, and a tiny example
    assert d.executed["rule"] == "mira.effect" and turn(tutor)["text"].startswith("Line 2 does its job: when it runs, ")
    assert "`curr` points to 86" in turn(tutor)["text"] and "question" not in turn(tutor)


def test_after_a_question_that_did_not_help_an_explanation_runs(tutor):
    first = mira("ask", "focused_question", "Look at where `curr` is after the loop on this list.",
                 question="Which node does `curr` stand on when the loop ends?")
    explain = mira("explain", "contrastive_explanation", "Line 2 walks `curr` along the arrows: from 72 to 52, "
                   "then to 86, and it stops there because 86 has no next node. That part does its job.")
    tutor.fake.answer = teach(first, explain)
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    move(tutor, "submit", {"kind": "line", "line": 1})
    d = lesson_rows(tutor)[-1]
    assert d.verdict["ok"] and d.executor == "agent"
    assert turn(tutor)["text"] == explain["delivery"]["text"]
    assert helps(tutor) == [("question", "teacher"), ("explanation", "teacher")]


def test_the_same_mistake_after_an_explanation_that_did_not_help_changes_the_explanation(tutor):
    """A fill-in: the same wrong blank twice. Explaining the same way again is refused;
    another representation (the smaller example) runs."""
    def example(inp):
        return mira("smaller_example", "smaller_example", f"Take a smaller list: {inp['smaller_example']['list']}. "
                    "Your pick does the same thing there, one arrow at a time.", code="simplify")
    tutor.fake.answer = teach(
        mira("explain", "consequence", "With that pick, the list on the board does not change the way the goal "
             "needs."),
        mira("explain", "consequence", "Your pick leaves the arrows where they were, so the goal list is not "
             "built on this board."),
        example)
    inst = open_b(tutor)
    wrong = answer(tutor, right=False)
    move(tutor, "submit", wrong)
    move(tutor, "submit", wrong)
    d = lesson_rows(tutor)[-1]
    assert (d.verdict["reason"], d.verdict["detail"]) == ("repeated", "strategy")
    assert asked(tutor)[-1]["this_question"]["last_strategy_failed"] == "consequence"
    assert inst.private_grading["qtype"] == "fill_blank"
    # the same mistake a third time: another representation passes and reaches the screen
    move(tutor, "submit", wrong)
    d = lesson_rows(tutor)[-1]
    assert d.verdict["ok"] and d.executor == "agent", d.verdict
    assert turn(tutor)["text"].startswith("Take a smaller list: head → ")
    assert helps(tutor)[-1] == ("example", "teacher")


# ── the three kinds of exercise ───────────────────────────────────────────────

def _blank_leak(priv, prog):
    slot = priv["slots"][grading.open_target(priv, prog)]
    filled = priv["question"]["pseudocode"][slot["line"]].replace("___", slot["answer_text"], 1)
    return f"The line should read `{filled}` here."


def _fix_leak(priv, prog):
    return f"Line {priv['bug_line'] + 1} should read `{priv['fix_text']}`."


def _order_leak(priv, prog):
    first, second = (priv["question"]["pseudocode"][i] for i in priv["valid_orders"][0][-2:])
    return f"Put `{first}` and then `{second}` at the end."


def _wrong_fix(s):
    move(s, "submit", answer(s))                                      # the line, found
    return answer(s, right=False)


def _misplaced(s):
    inst = _inst(s)
    blocks = inst.private_grading["blocks"]
    by_index = {v["index"]: b for b, v in blocks.items() if v["role"] == "step"}
    order = list(inst.private_grading["valid_orders"][0])
    order[-1], order[-2] = order[-2], order[-1]
    assert order not in inst.private_grading["valid_orders"]          # really misplaced
    return {"kind": "order", "blocks": [by_index[i] for i in order]}


KINDS = {      # (item, the wrong answer, the phase, a line that gives the answer away, the check that stops it)
    "wrong_blank": ("op:insertAtTail:fill_blank", lambda s: answer(s, right=False), "blank", _blank_leak,
                    "blank_line"),
    "wrong_fix": ("op:insertAtTail:find_bug", _wrong_fix, "fix", _fix_leak, "fix"),
    "misplaced_step": ("op:insertAtTail:ordering", _misplaced, "order", _order_leak, "order_pair"),
    "distractor": ("op:insertAtTail:ordering", lambda s: answer(s, right=False), "order", _order_leak,
                   "order_pair"),
}


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_every_kind_of_wrong_answer_is_run_and_a_line_that_gives_the_answer_never_shows(tutor, kind):
    item_key, wrong, phase, leak, stopped_by = KINDS[kind]
    replies = []

    def model(inp):
        priv = _inst(tutor).private_grading
        prog = tutor.db.get(TeachingRun, tutor.view["run_id"]).state["progress"]
        text = leak(priv, prog)
        replies.append(text)
        return mira("explain", "consequence", text)
    tutor.fake.answer = teach(model)
    open_b(tutor, item_key)
    ans = wrong(tutor)
    move(tutor, "submit", ans)
    inp = asked(tutor)[-1]
    assert inp["run"]["text"], inp["run"]                               # what their answer does, run on the board
    assert inp["this_answer"]["verdict"].startswith("wrong")
    d = lesson_rows(tutor)[-1]
    assert (d.verdict["reason"], d.verdict["detail"]) == ("unsafe_content", stopped_by)
    assert d.executor == "rule" and d.executed["rule"] == "mira.effect"    # what the answer does, in Mira's own words
    assert len(turn(tutor)["text"]) > 80 and turn(tutor)["title"]
    assert replies[0] not in json.dumps(tutor.view)
    assert decisions.full_input(d)["guard"]["phase"] == phase


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_every_kind_of_wrong_answer_gets_a_line_about_what_it_does(tutor, kind):
    item_key, wrong, *_ = KINDS[kind]
    tutor.fake.answer = teach(lambda inp: mira(
        "explain", "consequence", "The server ran your answer on this list. "
        + ("It stops with an error before it finishes." if "fails" in (inp["run"]["text"] or "") else
           "The list it leaves is not the goal list.")))
    open_b(tutor, item_key)
    move(tutor, "submit", wrong(tutor))
    d = lesson_rows(tutor)[-1]
    assert d.verdict["ok"] and d.executor == "agent", d.verdict
    assert turn(tutor)["text"].startswith("The server ran your answer on this list.")


def test_another_valid_order_is_right_and_asks_nothing(tutor):
    tutor.fake.answer = teach(mira("retry", "wait"))
    inst = open_b(tutor, "op:insertAtTail:ordering")
    priv = inst.private_grading
    assert len(priv["valid_orders"]) > 1
    by_index = {v["index"]: b for b, v in priv["blocks"].items() if v["role"] == "step"}
    move(tutor, "submit", {"kind": "order", "blocks": [by_index[i] for i in priv["valid_orders"][-1]]})
    assert tutor.view["screen"] == "result" and tutor.view["result"]["outcome"] == "correct"
    assert asked(tutor) == []


# ── what reaches the screen, and what runs in its place ───────────────────────

def test_a_refused_line_runs_miras_own_and_she_never_says_the_same_words_twice(tutor):
    """The model's line fails a check every time; what she teaches without it goes on from what was
    said before: the same wrong click again gets another explanation, not the same line."""
    tutor.fake.answer = teach(mira("explain", "consequence", "Look at line 3 now."))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    first = turn(tutor)["text"]
    d1 = lesson_rows(tutor)[-1]
    assert (d1.verdict["reason"], d1.verdict["detail"]) == ("unsafe_content", "line_number")
    kinds = [e.kind for e in tutor.db.execute(select(TeachingEvent).where(TeachingEvent.decision_id == d1.id)
                                              .order_by(TeachingEvent.seq)).scalars()]
    record = ("decision_requested", "action_rejected", "fallback_used", "action_executed")
    assert [k for k in kinds if k in record] == list(record)
    assert set(kinds) - set(record) <= {"help_delivered"}
    assert first.startswith("Line 1 does its job: when it runs, `curr` now points to 72.")
    assert "run the code on your list by hand" in first                   # how to look, the first time
    said = [first]
    for _ in range(2):                                                     # at the third the final hint may name the line
        move(tutor, "submit", CLICK_LINE_1)
        text = turn(tutor)["text"]
        assert text.startswith("That is the same choice as before") and "Line 1 does its job" in text and text not in said
        assert "run the code on your list by hand" not in text            # ... and not every time after it
        said.append(text)
    assert [k for k, _ in helps(tutor)][:3] == ["explanation"] * 3


def test_a_decline_quiets_the_step_and_asks_the_model_nothing_until_the_next_step(tutor):
    tutor.fake.answer = teach(mira("offer", "brief_feedback", "", candidate_id="res-hint", code="offer_help"),
                              mira("explain", "consequence", "The server ran your answer on this list: the "
                                   "list it leaves is not the goal list."))
    open_b(tutor)                                                       # insertAtHead fill-in: three blanks
    move(tutor, "submit", answer(tutor, right=False))
    assert tutor.view["offer"] == {"help": "hint"} and [b["action"] for b in turn(tutor)["buttons"]] == [
        "accept", "decline"]
    assert turn(tutor)["text"] == lesson_teacher.DEFAULT["offer-res-hint"][1] and helps(tutor) == []
    move(tutor, "decline")
    assert turn(tutor)["text"] == "OK. Keep going on your own; ask whenever you want a hint."
    calls = len(asked(tutor))
    move(tutor, "submit", answer(tutor, right=False))                   # the same step: a quiet line, no call
    assert len(asked(tutor)) == calls
    d = lesson_rows(tutor)[-1]
    assert (d.executor, d.executed["rule"], d.input) == ("rule", "lesson.declined", None)
    assert turn(tutor)["intent"] == "feedback" and "help_id" not in turn(tutor) and helps(tutor) == []
    move(tutor, "submit", answer(tutor))                                # the step, solved
    move(tutor, "submit", answer(tutor, right=False))                   # the next step: the model again
    assert len(asked(tutor)) == calls + 1
    assert asked(tutor)[-1]["this_question"]["declined_help"] is False


def test_an_accepted_offer_puts_the_hint_on_the_board(tutor):
    tutor.fake.answer = teach(mira("offer", "brief_feedback", "", candidate_id="res-hint", code="offer_help"))
    inst = open_b(tutor)
    move(tutor, "submit", answer(tutor, right=False))
    move(tutor, "accept")
    target = grading.open_target(inst.private_grading, tutor.db.get(TeachingRun, tutor.view["run_id"]).state["progress"])
    hint = inst.private_grading["question"]["step_hints"][inst.private_grading["slots"][target]["line"]]
    assert turn(tutor)["text"] == hint and turn(tutor)["title"] == baseline.HINT_TITLE
    assert helps(tutor) == [("hint", "student")] and "offer" not in tutor.view


def test_the_planner_may_show_the_animation(tutor):
    tutor.fake.answer = teach(mira("demonstrate", "demonstration", "Watch the whole operation run, step by step.",
                                   candidate_id="res-anim", code="demonstrate_step"))
    open_b(tutor)
    move(tutor, "submit", answer(tutor, right=False))
    assert tutor.view["effect"]["kind"] == "animation" and helps(tutor) == [("animation", "teacher")]
    assert turn(tutor)["text"] == "Watch the whole operation run, step by step."


def test_help_and_a_typed_question_are_asked_of_the_planner(tutor):
    tutor.fake.answer = teach(
        mira("hint", "focused_question", "Here is a question to start from.", candidate_id="res-hint",
             code="offer_help"),
        mira("explain", "answer_question", "`newNode` is a name for a node. Changing it moves the name; the "
             "arrows between nodes stay where they were.", code="answer_question"))
    inst = open_b(tutor)
    move(tutor, "help")
    assert asked(tutor)[-1]["trigger"] == "help" and "answers_question" not in turn(tutor)
    assert turn(tutor)["text"].startswith("Here is a question to start from. ") and helps(tutor) == [
        ("hint", "student")]
    out = ask(tutor, "I thought changing curr would change the next pointer")
    assert out["reply"] == {"class": "other", "text": None, "pending": True, "in_turn": True}
    assert out["view"]["pending"]["about"] == "question" and out["view"]["teacher_turn"]["intent"] == "think"
    inp = asked(tutor)[-1]
    assert inp["trigger"] == "question" and inp["question"] == {"class": "other"}
    assert tutor.fake.calls[-1]["input"]["student_question"] == "I thought changing curr would change the next pointer"
    assert turn(tutor)["title"] == lesson_teacher.TITLE["answer"] and turn(tutor)["text"].startswith("`newNode` is")
    assert turn(tutor)["answers_question"] is True                     # the page shows the question above it
    assert helps(tutor) == [("hint", "student"), ("explanation", "student")]
    # how the page works is the reviewed reply, as in Group A: no call
    calls = len(tutor.fake.calls)
    out = ask(tutor, "how do I answer this?")
    assert out["reply"]["text"] and "pending" not in out["reply"] and len(tutor.fake.calls) == calls
    assert inst.private_grading["qtype"] == "fill_blank"


SAID = {"Why can't I use head here?": "`head` names the first node, 72. On this board it never moves.",
        "What happens if curr is NULL?": "`curr` would name no node then, so there is no arrow to follow.",
        "I thought changing curr would change the next pointer":
            "`curr` is a name for a node. Giving it another node changes no arrow in the list.",
        "I still don't understand this.": "`head` names the first node, 72. The walk starts there and follows the arrows."}


@pytest.mark.parametrize("text", list(SAID))
def test_section_7_3s_questions_are_answered_by_mira(tutor, text):
    tutor.fake.answer = teach(mira("explain", "answer_question", SAID[text], code="answer_question"))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    ask(tutor, text)
    assert asked(tutor)[-1]["trigger"] == "question"
    assert turn(tutor)["text"] == SAID[text]


@pytest.mark.parametrize("text, words, question, why", [
    ("Why can't I use head here?", "", "What does `head` name on this board?", "question_only"),
    ("Why can't I use head here?", "Good question!", "Where does `head` point now?", "question_only"),
    ("What happens if curr is NULL?", "`head` names the first node, 72. It never moves.", None, "off_topic"),
    ("I still don't understand this.", "That is fine, everybody finds this part a little hard.", None, "no_fact"),
])
def test_an_answer_that_answers_nothing_is_never_shown(tutor, text, words, question, why):
    """TA6.6 section 6.3: a question back, even filed as an explanation, a kind word, or something
    else than what was asked is no answer. Mira's own answer runs, and the record says why."""
    tutor.fake.answer = teach(mira("explain", "answer_question", words, question=question, code="answer_question"))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    ask(tutor, text)
    row = lesson_rows(tutor)[-1]
    assert (row.fallback_reason, row.verdict["detail"]) == ("vague", why) and row.executor == "rule"
    assert turn(tutor)["text"] and not (words and words in turn(tutor)["text"])


def test_the_typed_question_is_never_stored(tutor):
    secret = "Is curr like a bookmark zebra7 in my list?"
    tutor.fake.answer = teach(mira("explain", "answer_question", "Yes: `head` marks one node, like a bookmark.",
                                   code="answer_question"))
    open_b(tutor)
    ask(tutor, secret)
    assert tutor.fake.calls[-1]["input"]["student_question"] == secret       # the model read it
    for table in Base.metadata.sorted_tables:
        for row in tutor.db.execute(table.select()).mappings():
            assert "zebra7" not in json.dumps(dict(row), default=str), table.name


def test_a_finished_question_keeps_its_buttons_while_mira_answers(tutor):
    line = "Every blank was right, and the list on the board is the one the goal asks for."
    tutor.fake.answer = teach(mira("explain", "answer_question", line, code="answer_question"))
    open_b(tutor)
    while tutor.view["screen"] == "task":
        move(tutor, "submit", answer(tutor))
    before = [b["action"] for b in turn(tutor)["buttons"]]
    assert before
    ask(tutor, "I still don't understand this.")
    assert turn(tutor)["text"] == line
    assert [b["action"] for b in turn(tutor)["buttons"]] == before
    assert asked(tutor)[-1]["exercise"]["where"].startswith("the question is finished")


@pytest.mark.parametrize("third", ["model", "rule"])
def test_the_final_hint_stays_the_rules(tutor, third):
    """A confused student's third wrong answer: the final hint opens, as in Group A,
    whoever chose Mira's line; the planner is told, and may then name this step's answer."""
    tutor.fake.answer = teach(
        mira("explain", "consequence", "The server ran it: the goal list is not what it builds."),
        mira("explain", "contrastive_explanation", "Compare the list it builds with the goal, one arrow at a time."),
        (lambda inp: mira("smaller_example", "worked_step", f"On another list, {inp['smaller_example']['list']}, take it one "
                          "arrow at a time.")) if third == "model" else (lambda inp: "not a reply that can be used"))
    open_b(tutor, emotion="confused")
    wrong = answer(tutor, right=False)
    for _ in range(3):
        move(tutor, "submit", wrong)
    assert tutor.view["final_hint"] == {"available": True} and "reveal" in tutor.view["actions"]
    assert solution.NOTE_BOTH in turn(tutor)["text"] and tutoring.OFFER not in turn(tutor)["text"]            # this step's answer, and in Group B the whole solution
    assert tutor.view["solution"] == {"available": True, "opened": False} and "solution" in tutor.view["actions"]
    inp = asked(tutor)[-1]
    assert inp["final_hint"] == {"available": True} and decisions.full_input(lesson_rows(tutor)[-1])["guard"][
        "final_ok"] is True


# ── who is asked, and how often ───────────────────────────────────────────────

def _three_triggers(s):
    move(s, "submit", answer(s, right=False))
    move(s, "help")
    ask(s, "I still don't understand this.")


def test_group_a_never_calls_the_model(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    open_b(tutor)
    _three_triggers(tutor)
    assert tutor.fake.calls == [] and all(d.input is None for d in rows(tutor))


def test_with_the_model_off_group_b_still_gets_miras_teaching_and_the_record_says_why(tutor, monkeypatch):
    """No model: no hint read out and no list of what she can do, but her own explanations."""
    open_b(tutor)
    calls = len(tutor.fake.calls)
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    _three_triggers(tutor)
    assert len(tutor.fake.calls) == calls
    d = lesson_rows(tutor)[-1]
    assert (d.executor, d.fallback_reason) == ("rule", "model_off")
    assert [r.executed["rule"].split(".")[0] for r in lesson_rows(tutor)] == ["mira"] * 3
    assert turn(tutor)["answers_question"] and turn(tutor)["text"] not in questions.REPLIES.values()


def test_agent_one_call_per_trigger_and_shadow_shows_group_as_moves(tutor, monkeypatch):
    tutor.fake.answer = teach(mira("explain", "consequence", "The server ran it: the goal list is not built."))
    open_b(tutor)
    _three_triggers(tutor)
    assert [i["trigger"] for i in asked(tutor)] == ["wrong_answer", "help", "question"]

    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    tutor.current["user"] = tutor.bob                                    # a second student, in shadow mode
    tutor.fake.calls.clear()
    open_b(tutor)
    _three_triggers(tutor)
    assert [i["trigger"] for i in asked(tutor)] == ["wrong_answer", "help", "question"]   # asked, after the fact
    shadow = [d for d in lesson_rows(tutor) if d.mode == "shadow"]
    assert [d.status for d in shadow] == ["shadowed"] * 3
    assert "The server ran it" not in json.dumps(tutor.view)                       # never shown


# ── the record ────────────────────────────────────────────────────────────────

def test_replay_rechecks_a_lesson_move_without_a_call(tutor):
    tutor.fake.answer = teach(mira("explain", "consequence", "Look at line 3 now."))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    d = lesson_rows(tutor)[-1]
    calls = len(tutor.fake.calls)
    out = decisions.replay(tutor.db, d.id)
    assert out["same"] and out["now"]["reason"] == "unsafe_content" and len(tutor.fake.calls) == calls
    plain = decisions.plain(d)
    assert plain["model_proposed"].startswith("explain (consequence):") and "line 3" in plain["model_proposed"]
    assert "the answer away" in plain["refused_says"]


def test_the_sandbox_stand_in_teaches_a_lesson_question():
    steps = sandbox.preview([{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"},
                             {"do": "submit", "right": False}], planner_kind="stand_in")["steps"]
    last = steps[-1]
    t = last["view"]["teacher_turn"]
    assert last["ok"] and t["intent"] == "explain"
    [d] = [d for d in last["decisions"] if d.get("trigger") == "wrong_answer"]
    assert d["allowed"] is True


# ── the checks on Mira's words (delivery.py) ──────────────────────────────────

def _guard(item_key="op:insertAtTail:find_bug", *, edit=line1, prog=None, final_ok=False, said=()):
    built = tasks.build(item_key, intra=2, seed=7, rng=random.Random(7))
    private = dict(built.private, targets=built.targets)
    public = dict(built.public)
    if edit:
        edit(private, public)
    prog = prog or {"solved": {}, "attempts": {}, "wrong": {}, "helps": [], "picks": []}
    return private, lesson_teacher.guard_material(private, prog, final_ok=final_ok, said=list(said), runs=[],
                                                   example=None)


CLICKED = {"solved": {}, "attempts": {"line": 1}, "wrong": {"line": 1}, "helps": [],
           "picks": [{"target": "line", "choice": LINE1[0], "outcome": "wrong", "line": 0}]}


@pytest.mark.parametrize("words, why", [
    ("Line 1 is fine: `curr` and `head` both point to 72.", None),
    ("Look at line 3.", ("unsafe_content", "line_number")),
    ("The third line is worth a look.", ("unsafe_content", "line_number")),
    ("Check the line after the loop.", ("unsafe_content", "line_place")),
    ("Ask the same kind of question about the other lines.", ("vague", "other_lines")),    # names no line: no leak, and no help
    ("`createNode(head.value)` copies a value.", ("unsafe_content", "bug_line_code")),
    ("It should be `newNode = createNode(40);`", ("unsafe_content", "fix")),
    ("The new node should hold `createNode(40)`.", ("unsafe_content", "fix")),
    ("See https://example.com for more.", ("unsafe_content", "markup")),
    ("Now `curr` points to 99.", ("ungrounded", "number:99")),
    ("Now `tail` points to 72.", ("ungrounded", "name:tail")),
    ("You've mastered this.", ("overclaim", "words")),
    ("x" * 901, ("too_long", "text")),
])
def test_what_mira_may_not_say_while_the_bug_is_looked_for(words, why):
    _, g = _guard(prog=CLICKED)
    assert delivery.check({"title": "", "text": words, "question": None}, g, stuck=False, needs_words=True) == why


def test_an_empty_prompt_a_repeat_and_the_same_question_in_other_words():
    _, g = _guard(prog=CLICKED, said=[{"text": "Line 1 is fine: `curr` and `head` both point to 72.",
                                       "question": "Where does `curr` stop?"}])
    check = delivery.check
    assert check({"text": "What do you think?"}, g, stuck=True, needs_words=True) == ("vague", "empty_prompt")
    assert check({"text": ""}, g, stuck=False, needs_words=True) == ("vague", "empty")
    assert check({"text": "Line 1 is fine: `curr` and `head` both point to 72 here."}, g, stuck=False,
                 needs_words=True) == ("repeated", "said")
    assert check({"text": "Follow the arrows from 72.", "question": "Where does `curr` stop at the end?"}, g,
                 stuck=False, needs_words=True) == ("repeated", "question")


@pytest.mark.parametrize("words, why", [
    ("`head` points to 72, and the arrow out of 72 leads to another node.", None),
    ("If `head` pointed to 40, the first node would be lost.", None),
    ("`head` does not point to 40.", None),
    ("`head` points to 40.", ("ungrounded", "claim:head→40")),
    ("Now 52 → NULL.", ("ungrounded", "claim:52→NULL")),
    ("The first node is 40.", ("ungrounded", "claim:first=40")),
    ("After line 1 `curr` is at 72.", None),
    ("`curr` is now at 40.", ("ungrounded", "claim:curr→40")),
])
def test_a_wrong_claim_about_the_list_is_refused_although_its_numbers_are_on_the_board(words, why):
    _, g = _guard(prog=CLICKED)
    assert {40, 72} <= set(g["numbers"])
    assert delivery.check({"text": words, "question": None}, g, stuck=False, needs_words=True) == why


def test_every_true_sentence_about_every_program_is_let_through():
    """What the engine says a run does is never called a wrong claim."""
    for op in ("insertAtHead", "insertAtTail", "removeAtTail", "reverseList", "deleteEntireList", "mergeSortedLists"):
        _, g = _guard(f"op:{op}:fill_blank", edit=None)
        for name, spots in g["true"]["points"].items():
            for v in spots:
                line = f"`{name}` points to {'NULL' if v is None else v}."
                assert delivery._wrong_claim(line, g) is None, line
        for node, spots in g["true"]["links"].items():
            for v in spots:
                for line in (f"{node} → {'NULL' if v is None else v}.", f"The arrow out of {node} leads to {'NULL' if v is None else v}."):
                    assert delivery._wrong_claim(line, g) is None, line


@pytest.mark.parametrize("again", ["Which node does `curr` reach when the walk ends?", "When `curr` stops, where is it?"])
def test_after_a_question_that_did_not_help_the_same_thing_is_not_asked_in_other_words(again):
    _, g = _guard(prog=CLICKED, said=[{"text": "Follow the arrows.", "question": "Where does `curr` stop walking?"}])
    said = {"text": "Line 1 is fine here, and `head` names 72.", "question": again}
    assert delivery.check(said, dict(g, failed_question=True), stuck=True, needs_words=True) == ("repeated", "question_again")
    other = {"text": "Line 1 is fine here, and `head` names 72.", "question": "How many nodes does the list have now?"}
    assert delivery.check(other, dict(g, failed_question=True), stuck=True, needs_words=True) is None


def test_the_final_hint_frees_the_step_it_shows_and_nothing_else():
    priv, g = _guard("op:insertIntoEmpty:fill_blank", edit=None, final_ok=True)
    first, *rest = g["open_answers"]
    line = f"Line {first['line'] + 1} reads `{first['filled']}`."
    assert delivery.check({"text": line}, g, stuck=False, needs_words=True) is None
    if rest:
        later = f"Line {rest[0]['line'] + 1} reads `{rest[0]['filled']}`."
        assert delivery.check({"text": later}, g, stuck=False, needs_words=True) == ("unsafe_content", "blank_line")
    closed = lesson_teacher.guard_material(priv, {"solved": {}, "picks": []}, final_ok=False, said=[], runs=[],
                                           example=None)      # the same question
    assert delivery.check({"text": line}, closed, stuck=False, needs_words=True) == ("unsafe_content", "blank_line")
    # the options on the board are names the student sees: naming one is no invention
    shown = priv["slots"][priv["order"][0]]["labels"].values()
    assert set(lesson_teacher.options_shown(priv, {"solved": {}})) >= set(shown)


def test_a_lesson_move_is_checked_against_its_own_input():
    priv, _ = _guard(prog=CLICKED)
    game = baseline.fresh("engaged")
    hint = {"kind": "hint", "ref": "step_hint:0", "text": priv["question"]["step_hints"][0]}
    inp = lesson_teacher.build(priv=priv, prog=CLICKED, game=game, trigger="wrong_answer", hint=hint,
                               final_ok=False, declined=False, profile={}, trace={"aliases": {"E1": "le_1"}},
                               hypotheses=["slip", "other"], used=0, decisions_max=60, helps=[])

    def verdict(**kw):
        out = mira(**{"action": "explain", "strategy": "brief_feedback", "text": "Line 1 is fine.", **kw})
        return guards.check_lesson(guards.LessonOutput(**out), inp).as_dict()
    assert verdict()["ok"]
    assert verdict(strategy="demonstration")["detail"] == "strategy_mismatch"
    assert verdict(action="hint", strategy="focused_question", candidate_id="res-anim")["detail"] == "wrong_resource"
    assert verdict(action="demonstrate", strategy="demonstration", candidate_id="res-anim")["ok"]
    assert verdict(evidence_ids=["E9"])["reason"] == "evidence_mismatch"
    assert verdict(hypotheses=["believes-in-magic"])["detail"] == "unknown_hypothesis"
    assert verdict(reason="they need curr.next = newNode")["reason"] == "unsafe_content"
    assert verdict(action="ask", strategy="focused_question")["detail"] == "ask_without_question"
    assert guards.check_lesson(guards.LessonOutput(**mira("retry", "wait")), inp).ok
    quiet = dict(mira("retry", "wait"), delivery={"title": "", "text": "Try again.", "question": None})
    assert guards.check_lesson(guards.LessonOutput(**quiet), inp).detail == "quiet_turn_with_words"
    declined = dict(inp, allowed_actions=["retry"])
    assert guards.check_lesson(guards.LessonOutput(**mira("explain", "brief_feedback", "Line 1 is fine.")),
                               declined).detail == "action_not_allowed"
    out, bad = guards.parse(json.dumps(dict(mira("retry", "wait"), schema_version="1")), "2")
    assert out is None and bad.reason == "invalid_schema"


def test_mira_s_turn_keys_are_reviewed_lines_or_built_words():
    for key in ("game_teach", "game_ask", "game_answer", "game_offer", "game_quiet"):
        assert key in turns.LINES and turns.LINES[key][1] == ""
    state = {"turn": None}
    turns.set_turn(state, "game_teach", 3, text="A set {1, 2} is not a list.", title="Here’s what happened")
    out = turns.compose(state, {"actions": []})
    assert out["text"] == "A set {1, 2} is not a list."                      # model words are never formatted

"""Tutor Agent TA5: the rule decides, the server executes.

The rule's teaching inside the tail scenario (the lab's section 7 branches, now in
the Tutor Agent: an offer first, a prediction on a new list, a demo of the step that
differs, the change on the diagram, back to the student's own blank with their picks
shown; wrong again after help: name the arrow, then the finished program), what the
student's page gets for it (UI doc 6.2: the teacher's turn and its buttons, why this
task, the explain-back, questions to the teacher, milestones, the resume line), the
plan after the opening path (the old Game Master's selection on the student's own
record), shadow mode (the student's view is exactly the rule's) and the teacher's
decision view (admin only).

The model's planner and its failure cases (a fake model): test_teaching_planner.py.
"""
import copy
import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import User
from app.models.teaching import (LearningEvidence, TeachingDecision, TeachingEvent, TeachingInstance,
                                 TeachingRun)
from app.services.teaching import candidates as C
from app.services.teaching import decisions, policies, questions, turns
from app.services.teaching import events as ev
from app.services.teaching import orchestrator as orch
from app.services.static_questions import TEMPLATES
from app.services.teaching.candidates import ItemSituation, Snapshot

from test_teaching_events import _inst, _script, _state, agent, answer, solve  # noqa: F401  (agent is a fixture)


# ── helpers ────────────────────────────────────────────────────────────────────

def pick(s, own_id):
    """A lab / ta choice by the item's own id (the page only ever sees opaque ids)."""
    inst = _inst(s)
    inv = {lab_id: oid for oid, lab_id in inst.private_grading["ids"].items()}
    return {"kind": "choice", "option_id": inv[own_id]}


def facts(db, run_id, *kinds):
    rows = db.execute(select(TeachingEvent).where(TeachingEvent.run_id == run_id)
                      .order_by(TeachingEvent.seq)).scalars()
    return [e for e in rows if (not kinds or e.kind in kinds) and e.kind != "assessment_recorded"]


def buttons(view):
    return [b["action"] for b in (view.get("teacher_turn") or {}).get("buttons") or []]


def item(view):
    return (view.get("task") or {}).get("item_key")


def start_tail(s, monkeypatch, *rest):
    _script(monkeypatch, "lab:tail", *(rest or ("op:insertAtTail:fill_blank",)))
    s.open_run()
    s.act("start")
    assert item(s.view) == "lab:tail"
    return s.view["task"]["instance_id"]


# ── the tail scenario: section 7, run by the rule ─────────────────────────────

def test_the_tail_episode_runs_the_labs_branches(agent, monkeypatch):
    tail = start_tail(agent, monkeypatch)
    v = agent.view
    assert v["why"]["code"] == "start_scenario" and v["teacher_turn"]["intent"] == "intro"
    title = v["task"]["title"]

    agent.act("submit", pick(agent, "curr"))             # wrong: an offer, nothing shown yet
    v = agent.view
    assert v["screen"] == "task" and v["offer"] == {"help": "trace"} and buttons(v) == ["accept", "decline"]
    assert len(v["task"]["earlier"]) == 1

    agent.act("accept")                                  # a prediction on a NEW list
    v = agent.view
    assert item(v) == "lab:Q1" and v["task"]["purpose"] == "probe" and v["side"] == {"of": title}
    assert "why" not in v and "offer" not in v and "earlier" not in v["task"]
    assert set(v["actions"]) == {"submit", "decline", "pause"} and buttons(v) == ["decline"]
    agent.act("submit", pick(agent, "null"))             # Q1 NULL: then their own assignment (Q2)
    assert item(agent.view) == "lab:Q2"
    agent.act("submit", pick(agent, "d"))                # Q2 "the new node": the demo of their line
    v = agent.view
    assert v["screen"] == "help" and v["help"]["kind"] == "demo" and "teach" not in v["help"]
    assert v["task"]["instance_id"] == tail and set(v["actions"]) == {"continue", "decline", "pause"}
    assert buttons(v) == ["continue", "decline"]
    agent.act("continue")                                # after the demo: the change on the diagram
    v = agent.view
    assert item(v) == "lab:repair" and v["task"]["purpose"] == "guided" and v["side"] == {"of": title}
    agent.act("submit", answer(agent, right=False))      # not yet: stay on the diagram
    assert item(agent.view) == "lab:repair" and agent.view["teacher_turn"]["intent"] == "feedback"
    agent.act("submit", answer(agent))                   # repaired: back on THEIR blank, picks kept
    v = agent.view
    assert v["task"]["instance_id"] == tail and v["screen"] == "task" and "side" not in v
    assert v["teacher_turn"]["intent"] == "praise" and len(v["task"]["earlier"]) == 1

    agent.act("submit", pick(agent, "curr"))             # wrong again after help: name the arrow
    assert item(agent.view) == "lab:edgeName"
    agent.act("submit", pick(agent, "curr.next"))
    v = agent.view
    assert v["task"]["instance_id"] == tail and "line 4" in v["message"]
    assert [p["choice"] for p in v["task"]["earlier"]] == [p["choice"] for p in v["task"]["earlier"][:1]] * 2
    agent.act("submit", pick(agent, "curr.next"))
    v = agent.view
    assert v["screen"] == "result" and v["result"]["outcome"] == "correct"
    assert "explain" in v["actions"] and buttons(v) == ["explain", "next"]

    st = _state(agent)
    assert [(f["item_key"], f["how"]) for f in st["finished"]] == [("lab:tail", "assisted")]
    assert st["episode"] is None and st["parent"] is None
    assert st["step"] == 2 and st["prepared"]["instance"]      # side items never count: the tail, then the next

    # the record: predictions are predictions, the diagram steps are guided, the demo is help on THEIR item
    run_id = v["run_id"]
    answers = {(_inst(agent, e.instance_id).item_key, e.kind) for e in
               facts(agent.db, run_id, "answer_graded", "probe_answered", "repair_performed")}
    assert answers == {("lab:tail", "answer_graded"), ("lab:Q1", "probe_answered"), ("lab:Q2", "probe_answered"),
                       ("lab:repair", "repair_performed"), ("lab:edgeName", "repair_performed")}
    demo = facts(agent.db, run_id, "help_delivered")
    assert [(d.instance_id, d.payload["ref"], d.payload["by"]) for d in demo] == [(tail, "lab:moveDemo", "teacher")]
    side = {i.id for i in agent.db.execute(select(TeachingInstance).where(TeachingInstance.run_id == run_id))
            .scalars() if i.purpose in ("probe", "guided")}
    assert len(side) == 4
    ep_ids = {e.episode_id for e in facts(agent.db, run_id) if e.instance_id in side}
    tail_ep = {e.episode_id for e in facts(agent.db, run_id, "help_delivered", "help_requested")}
    assert len(ep_ids) == 1 and None not in ep_ids and ep_ids == tail_ep     # side items: the tail's episode
    closes = {_inst(agent, e.instance_id).item_key: e.payload for e in facts(agent.db, run_id, "item_closed")}
    assert all(closes[k].get("side") for k in ("lab:Q1", "lab:Q2", "lab:repair", "lab:edgeName"))
    assert closes["lab:repair"]["how"] == "guided" and closes["lab:Q1"]["how"] == "recorded"
    rows = agent.db.execute(select(LearningEvidence.classification, TeachingInstance.item_key)
                            .join(TeachingInstance, TeachingInstance.id == LearningEvidence.instance_id)
                            .where(LearningEvidence.run_id == run_id)).all()
    cls = {(k, c) for c, k in rows}
    assert ("lab:Q1", "diagnostic") in cls and ("lab:repair", "guided") in cls and ("lab:edgeName", "guided") in cls
    assert not any(c.startswith("independent") for c, k in rows if k != "lab:tail")


def test_earlier_picks_are_the_ones_on_the_step_on_screen(agent, monkeypatch):
    """A wrong blank on one line is no earlier try at the next line, nor a wrong line an earlier try at its fix."""
    _script(monkeypatch, "op:insertAtTail:fill_blank", "op:insertAtHead:find_bug")
    agent.open_run()
    agent.act("start")
    assert item(agent.view) == "op:insertAtTail:fill_blank"
    first = agent.view["task"]["active_slot"]
    agent.act("submit", answer(agent, right=False))
    assert [p["target"] for p in agent.view["task"]["earlier"]] == [first]
    agent.act("submit", answer(agent))
    assert agent.view["task"]["active_slot"] != first and "earlier" not in agent.view["task"]
    solve(agent)
    agent.act("next")
    assert item(agent.view) == "op:insertAtHead:find_bug"
    agent.act("submit", answer(agent, right=False))        # a line that is not the bug
    assert [p["target"] for p in agent.view["task"]["earlier"]] == ["line"]
    agent.act("submit", answer(agent))                     # the bug line: now its fix
    assert agent.view["task"]["phase"] == "fix" and "earlier" not in agent.view["task"]
    agent.act("submit", answer(agent, right=False))
    assert [p["target"] for p in agent.view["task"]["earlier"]] == ["fix"]


def test_a_pick_of_head_shows_what_moving_head_does(agent, monkeypatch):
    tail = start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "head"))
    assert agent.view["offer"] == {"help": "demo"}
    agent.act("accept")
    v = agent.view
    assert v["screen"] == "help" and v["help"]["kind"] == "demo" and v["task"]["instance_id"] == tail
    ref = facts(agent.db, v["run_id"], "help_delivered")[-1].payload["ref"]
    assert ref == "lab:headMoveDemo"
    agent.act("continue")
    assert item(agent.view) == "lab:repair"


def test_q1_says_the_new_node_then_the_creation_demo_and_unsure_gets_a_smaller_list(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))
    agent.act("accept")
    agent.act("submit", pick(agent, "d"))                # creating 32 links it? -> what creating does
    v = agent.view
    assert v["screen"] == "help" and facts(agent.db, v["run_id"], "help_delivered")[-1].payload["ref"] == \
        "lab:createDemo"

    agent.act("submit", None, expect=422)                # no answer on a help screen
    agent.open_run(restart=True)
    agent.act("start")
    agent.act("submit", pick(agent, "curr"))
    agent.act("accept")
    agent.act("submit", pick(agent, "unsure"))           # "Not sure": a one-node list
    assert item(agent.view) == "lab:oneNode" and agent.view["task"]["purpose"] == "guided"


def test_twice_wrong_after_help_shows_the_finished_program_then_back(agent, monkeypatch):
    tail = start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))
    agent.act("accept")
    agent.act("submit", pick(agent, "null"))
    agent.act("submit", pick(agent, "null"))             # Q2 NULL too: "you traced both steps right"
    v = agent.view
    assert v["task"]["instance_id"] == tail and v["teacher_turn"]["intent"] == "praise"
    agent.act("submit", pick(agent, "curr"))             # a prediction is no help: questions used, `curr` again
    v = agent.view                                       # -> what their line does (the lab's teach.questions_used)
    assert v["screen"] == "help" and facts(agent.db, v["run_id"], "help_delivered")[-1].payload["ref"] == \
        "lab:moveDemo"
    agent.act("continue")
    agent.act("submit", answer(agent))                   # the diagram step, then back to their blank
    assert agent.view["task"]["instance_id"] == tail
    agent.act("submit", pick(agent, "curr"))             # wrong after help (1): name the arrow
    assert item(agent.view) == "lab:edgeName"
    agent.act("submit", pick(agent, "curr.next"))
    agent.act("submit", pick(agent, "head"))             # wrong after help (2): the finished program
    v = agent.view
    assert v["screen"] == "help" and facts(agent.db, v["run_id"], "help_delivered")[-1].payload["ref"] == "lab:linked"
    assert buttons(v) == ["continue"]                    # no "I'll fix it myself" on the answer itself
    agent.act("continue")                                # after the program: back to their blank
    v = agent.view
    assert v["screen"] == "task" and v["task"]["instance_id"] == tail
    agent.act("submit", pick(agent, "curr"))             # wrong after help (3): their own retry
    assert agent.view["screen"] == "task" and agent.view["task"]["instance_id"] == tail


def test_ill_fix_it_myself_ends_automatic_help_until_they_ask(agent, monkeypatch):
    tail = start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))
    agent.act("accept")
    assert item(agent.view) == "lab:Q1"
    agent.act("decline")                                 # on the prediction: "I'll fix it myself"
    v = agent.view
    assert v["task"]["instance_id"] == tail and "offer" not in v and "decline" not in v["actions"]
    q1 = facts(agent.db, v["run_id"], "item_closed")[-1]
    assert q1.payload["how"] == "skipped" and q1.payload["side"] is True       # nothing was predicted
    assert facts(agent.db, v["run_id"], "help_declined")[-1].payload["offered"] == "side"
    agent.act("submit", pick(agent, "head"))             # declined: no offer, no demo
    v = agent.view
    assert v["screen"] == "task" and "offer" not in v
    last = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == v["run_id"])
                            .order_by(TeachingDecision.created_at.desc())).scalars().first()
    assert (last.trigger, last.rule_proposal["rule"], last.executed["action"]) == ("wrong_answer", "teach.declined",
                                                                                  "retry")
    agent.act("help")                                    # "Show me one step": the demo of their last pick
    v = agent.view
    assert v["screen"] == "help" and facts(agent.db, v["run_id"], "help_delivered")[-1].payload["ref"] == \
        "lab:headMoveDemo"
    assert "decline" not in v["actions"] and buttons(v) == ["continue"]      # asked for: nothing to decline


def test_a_teaching_demo_closed_early_counts_as_declined(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "head"))
    agent.act("accept")
    agent.act("decline")                                 # closes the demo: "I'll fix it myself"
    v = agent.view
    assert v["screen"] == "task" and "offer" not in v
    d = facts(agent.db, v["run_id"], "help_declined")[-1]
    assert d.payload["after_delivery"] is True and d.payload["help_id"]
    agent.act("submit", pick(agent, "curr"))
    assert "offer" not in agent.view


# ── explain-back (UI doc 3.4) ──────────────────────────────────────────────────

def _solve_tail_alone(s, monkeypatch, *rest):
    start_tail(s, monkeypatch, *rest)
    s.act("submit", pick(s, "curr.next"))
    assert s.view["screen"] == "result" and buttons(s.view) == ["explain", "next"]


def test_explain_back_right_goes_back_to_the_result(agent, monkeypatch):
    _solve_tail_alone(agent, monkeypatch)
    agent.act("explain")
    v = agent.view
    assert item(v) == "ta:tailWhy" and v["task"]["purpose"] == "explain" and v["side"]["of"]
    assert {c["id"] for c in v["task"]["choices"]} <= {"o1", "o2", "o3"}      # opaque ids only
    agent.act("submit", pick(agent, "link"))
    v = agent.view
    assert v["screen"] == "result" and "explain" not in v["actions"] and v["teacher_turn"]["intent"] == "praise"
    st = _state(agent)
    assert [f["item_key"] for f in st["finished"]] == ["lab:tail"]              # never a plan item
    e = facts(agent.db, v["run_id"], "probe_answered")[-1]
    assert e.payload["item_key"] == "ta:tailWhy" and e.payload["outcome"] == "correct"
    agent.act("next")
    assert item(agent.view) == "op:insertAtTail:fill_blank"


def test_explain_back_wrong_compares_the_two_programs(agent, monkeypatch):
    _solve_tail_alone(agent, monkeypatch)
    agent.act("explain")
    agent.act("submit", pick(agent, "move"))
    v = agent.view
    assert v["screen"] == "help" and v["help"]["kind"] == "compare"
    assert set(v["help"]["compare"]) == {"say", "yours", "right"}
    e = facts(agent.db, v["run_id"], "probe_answered")[-1]
    assert e.payload["misconception_candidates"] == ["move-pointer-not-link"]
    agent.act("continue")
    v = agent.view
    assert v["screen"] == "result" and v["actions"] == ["next", "pause"]
    rows = agent.db.execute(select(LearningEvidence.eligible).where(LearningEvidence.event_id == e.id)).all()
    assert not any(ok for (ok,) in rows)                 # a reason picked is never a sample of a skill


def test_explain_back_never_mind_and_only_after_the_tail(agent, monkeypatch):
    _solve_tail_alone(agent, monkeypatch)
    agent.act("explain")
    agent.act("decline")                                 # never mind: back to the result
    v = agent.view
    assert v["screen"] == "result" and "explain" not in v["actions"]
    agent.act("next")
    solve(agent)                                         # a game item: no explain-back
    assert agent.view["screen"] == "result" and "explain" not in agent.view["actions"]
    agent.act("explain", expect=422)


# ── questions to the teacher ───────────────────────────────────────────────────

def _ask(s, text, instance=True, expect=200):
    body = {"request_id": str(uuid.uuid4()), "revision": s.view["revision"], "text": text}
    if instance and s.view.get("task"):
        body["instance_id"] = s.view["task"]["instance_id"]
    out = s.post(f"/api/teaching/runs/{s.view['run_id']}/questions", body, expect)
    if expect == 200:
        s.view = out["view"]
    return out


@pytest.mark.parametrize("text,cls", [
    ("How do I answer this?", "how_to"), ("why am I doing this exercise?", "why_task"),
    ("I'm stuck, can I get a hint", "content_help"), ("I think curr should stop earlier", "self_explanation"),
    ("hello", "other"), ("", "other"),
    # the lesson page invites "how this kind of question works": that is how_to, not a hint request
    ("how does this kind of question work?", "how_to"), ("How do these questions work?", "how_to"),
    ("how does this line work?", "content_help")])
def test_the_classifier(text, cls):
    assert questions.classify(text) == cls


def test_questions_are_answered_from_reviewed_lines_and_never_stored(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    rev = agent.view["revision"]
    out = _ask(agent, "Why this exercise? secret-words-xyz")
    assert out["reply"]["class"] == "why_task" and out["reply"]["text"].startswith("We start with")
    out = _ask(agent, "How do I answer this?")
    assert out["reply"]["class"] == "how_to" and agent.view["revision"] == rev       # a reply changes nothing
    out = _ask(agent, "I'm stuck, help")              # content help on practice = "Show me one step"
    assert out["reply"]["class"] == "content_help" and agent.view["screen"] == "help"
    assert agent.view["revision"] == rev + 1
    run_id = agent.view["run_id"]
    asked = facts(agent.db, run_id, "question_asked")
    assert [a.payload["class"] for a in asked] == ["why_task", "how_to", "content_help"]
    assert [a.payload["answered"] for a in asked] == ["reply", "reply", "help"]
    assert facts(agent.db, run_id, "help_requested")
    text = " ".join(str(e.payload) for e in facts(agent.db, run_id))
    assert "secret-words-xyz" not in text and "stuck" not in text                    # the text is never kept
    _ask(agent, "help", instance=False, expect=200)
    body = {"request_id": str(uuid.uuid4()), "revision": agent.view["revision"] - 1, "text": "hi"}
    agent.post(f"/api/teaching/runs/{run_id}/questions", body, 409)                   # an old page


def test_on_a_check_a_question_gets_no_help(agent, monkeypatch):
    _script(monkeypatch, "lab:unlink")
    agent.open_run()
    agent.act("start")
    rev = agent.view["revision"]
    out = _ask(agent, "I don't understand, hint please")
    assert out["reply"]["text"] == questions.REPLIES["check"] and agent.view["revision"] == rev
    assert agent.view["screen"] == "task" and not facts(agent.db, agent.view["run_id"], "help_requested")


# ── milestones (UI doc 5) ──────────────────────────────────────────────────────

def _judgement(s, payload):
    run = s.db.get(TeachingRun, s.view["run_id"])
    f = ev.Facts(s.db, run, run.revision)
    e = f.add("assessment_recorded", dict({"kind": "skill", "rubric_version": "test", "retention": {}}, **payload))
    s.db.commit()
    return e.id


def test_a_milestone_is_shown_until_the_page_says_it_showed_it(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    eid = _judgement(agent, {"subject": "KC03", "result": "verified", "previous": "provisional"})
    _judgement(agent, {"subject": "KC05", "result": "learning", "previous": "unknown"})      # not a milestone
    v = agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()
    assert [(m["event_id"], m["type"], m["scope"]) for m in v["milestones"]] == [(eid, "verified", "KC03")]
    assert "KC03" not in v["milestones"][0]["says"]                                # words, not ids
    url = f"/api/teaching/runs/{v['run_id']}/milestones/{eid}/seen"
    out = agent.post(url, {"request_id": str(uuid.uuid4())})
    assert out["confirmed"] is True and "milestones" not in out and out["revision"] == v["revision"]
    assert agent.post(url, {"request_id": str(uuid.uuid4())})["confirmed"] is False
    other = _judgement(agent, {"subject": "KC03", "result": "needs_check", "previous": "verified"})
    v = agent.client.get(f"/api/teaching/runs/{v['run_id']}").json()
    assert [(m["type"], m["allowed_action"]) for m in v["milestones"]] == [("needs_check", "challenge")]
    not_a_judgement = facts(agent.db, v["run_id"], "item_issued")[0].id
    agent.post(f"/api/teaching/runs/{v['run_id']}/milestones/{not_a_judgement}/seen",
               {"request_id": str(uuid.uuid4())}, 422)
    agent.current["user"] = agent.bob                   # another student's run
    agent.post(f"/api/teaching/runs/{v['run_id']}/milestones/{other}/seen", {"request_id": str(uuid.uuid4())}, 404)


def test_a_replaced_judgement_never_shows_and_never_takes_a_place(agent, monkeypatch):
    """TA6.5 section 8: only a subject's current conclusion appears, and a replaced one
    is dropped before the last three are kept (it used to push KC01's card out)."""
    start_tail(agent, monkeypatch)
    kc01 = _judgement(agent, {"subject": "KC01", "result": "verified", "previous": "provisional"})
    kc02 = _judgement(agent, {"subject": "KC02", "result": "verified", "previous": "provisional"})
    _judgement(agent, {"subject": "KC03", "result": "verified", "previous": "provisional"})       # never shown
    kc03 = _judgement(agent, {"subject": "KC03", "result": "needs_check", "previous": "verified"})
    v = agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()
    assert [(m["event_id"], m["type"]) for m in v["milestones"]] == [(kc01, "verified"), (kc02, "verified"),
                                                                    (kc03, "needs_check")]
    again = _judgement(agent, {"subject": "KC03", "result": "verified", "previous": "needs_check"})
    v = agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()
    assert [m["event_id"] for m in v["milestones"] if m["scope"] == "KC03"] == [again]
    _judgement(agent, {"subject": "KC01", "result": "learning", "previous": "verified"})   # no longer checked
    v = agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()
    assert "KC01" not in [m["scope"] for m in v["milestones"]]


# ── the resume line ────────────────────────────────────────────────────────────

def test_the_resume_line_names_the_students_own_exercise(agent, monkeypatch):
    agent.open_run()
    st = agent.client.get("/api/teaching/status").json()["active_run"]["resume"]
    assert st["text"] == "Your plan is ready to start." and st["done"] == 0 and st["planned"] == 5
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    agent.open_run(restart=True)
    agent.act("start")
    title = agent.view["task"]["title"]
    agent.act("submit", pick(agent, "curr"))
    agent.act("accept")                                   # a side question is on screen
    st = agent.client.get("/api/teaching/status").json()["active_run"]["resume"]
    assert st["title"] == title and st["text"] == f"You were working on: {title}." and st["planned"] == 2
    assert [turns._done(n) for n in (0, 1, 3)] == ["", "1 exercise done so far.", "3 exercises done so far."]


# ── the plan after the opening path ────────────────────────────────────────────

def _closed(*items):
    """Closed plan items, oldest first: (op, qtype, perfect[, purpose])."""
    out = []
    for i, it in enumerate(items):
        op, qtype, perfect = it[:3]
        purpose = it[3] if len(it) > 3 else "practice"
        out.append({"item_key": f"op:{op}:{qtype}", "op": op, "qtype": qtype, "purpose": purpose,
                    "perfect": perfect, "how": "independent" if perfect else "corrected",
                    "at": f"2026-12-20T09:{i:02d}:00"})
    return out


def test_the_game_masters_selection_on_the_students_own_record():
    p = policies.gm_next([])
    assert (p.item_key, p.rule) == ("op:insertAtHead:fill_blank", "gm.practice")
    # a clean fill-in: the anchor climbs to find-the-bug, the unit's other ops join
    p = policies.gm_next(_closed(("insertAtHead", "fill_blank", True)))
    mmap, _, _ = policies.mastery_map(_closed(("insertAtHead", "fill_blank", True)))
    assert mmap["insertAtHead"]["type_unlocked"] == 2 and p.rule == "gm.practice"
    # three in a row with mistakes on one op: a detour to another op of the unit
    stuck = _closed(("insertAtHead", "fill_blank", True), ("insertAtHead", "find_bug", False),
                    ("insertAtHead", "find_bug", False), ("insertAtHead", "find_bug", False))
    p = policies.gm_next(stuck)
    assert p.rule == "gm.detour" and not p.item_key.startswith("op:insertAtHead:")
    assert p.reason_code == "detour"
    # a mastered unit: a review (ordering) every 5th unit item
    unit1 = []
    for op in ("insertAtHead", "removeAtHead"):
        unit1 += [(op, "fill_blank", True), (op, "find_bug", True), (op, "ordering", True)]
    unit1 += [("insertIntoEmpty", "ordering", True)]
    unit2 = [("insertAtTail", "fill_blank", True), ("insertAtTail", "find_bug", False),
             ("insertAtTail", "find_bug", False), ("insertAtTail", "find_bug", True)]
    p = policies.gm_next(_closed(*unit1, *unit2))
    assert p.rule == "gm.review" and p.action == "review" and p.item_key.endswith(":ordering")
    assert p.item_key.split(":")[1] in ("insertAtHead", "removeAtHead", "insertIntoEmpty")
    # a review never changes an op's level
    with_review = _closed(*unit1, *unit2, ("insertAtHead", "ordering", False, "review"))
    assert policies.mastery_map(with_review)[0] == policies.mastery_map(_closed(*unit1, *unit2))[0]


def test_a_due_retention_check_comes_first_on_the_reserved_item():
    cards = C.between(Snapshot(retention_due=("KC03",)))
    assess = [c for c in cards if "assess" in c["purposes"]]
    assert [c["item_key"] for c in assess] == ["lab:unlink2"]
    p = policies.RulePolicy().next({"plan": "adaptive", "finished": []}, Snapshot(retention_due=("KC03",)), cards)
    assert (p.action, p.item_key, p.purpose) == ("assess", "lab:unlink2", "assessment")
    # not due: the reserved item is never a card
    assert "lab:unlink2" not in {c["item_key"] for c in C.between(Snapshot())}


def test_a_plan_of_five_then_finish():
    st = {"plan": "adaptive", "finished": [{}] * C.SESSION_LEN}
    p = policies.RulePolicy().next(st, Snapshot(), C.between(Snapshot()))
    assert (p.action, p.reason_code) == ("finish", "finish_plan")


def test_after_the_opening_path_the_next_plan_is_adaptive(agent, monkeypatch):
    _script(monkeypatch, "op:insertAtHead:fill_blank")
    agent.open_run()
    started = facts(agent.db, agent.view["run_id"], "run_started")[0].payload
    assert started["plan"] == "opening" and started["mode"] == "rule"
    agent.act("start")
    solve(agent)
    agent.act("next")
    assert agent.view["screen"] == "summary"
    agent.open_run(restart=True)
    started = facts(agent.db, agent.view["run_id"], "run_started")[0].payload
    assert started["plan"] == "adaptive" and agent.view["progress"]["planned"] == C.SESSION_LEN
    agent.act("start")
    snap = decisions.snapshot(agent.db, agent.db.get(TeachingRun, agent.view["run_id"]), {"finished": []})
    assert item(agent.view) == policies.gm_next(snap.closed).item_key
    assert agent.view["why"]["code"] in ("practice_next", "detour", "review_due")
    d = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == agent.view["run_id"])
                         .order_by(TeachingDecision.created_at.desc())).scalars().first()
    assert (d.kind, d.executor, d.status, d.mode) == ("between", "rule", "executed", "on")
    assert d.executed["item_key"] == item(agent.view)


def test_a_skipped_opening_item_is_offered_again(agent, monkeypatch):
    _script(monkeypatch, "op:insertAtHead:fill_blank")
    agent.open_run()
    agent.act("start")
    agent.act("skip")
    agent.open_run(restart=True)
    assert facts(agent.db, agent.view["run_id"], "run_started")[0].payload["plan"] == "opening"


# ── shadow mode: the student's view is exactly the rule's ──────────────────────

def _norm(v):
    """A view without per-instance ids (option ids are a new shuffle per instance)."""
    out = {k: v.get(k) for k in ("screen", "actions", "message", "progress", "why", "offer", "side")}
    t = v.get("task") or {}
    out["task"] = {k: t.get(k) for k in ("item_key", "purpose", "kind", "title")}
    out["earlier"] = len(t.get("earlier") or [])
    out["result"] = {k: (v.get("result") or {}).get(k) for k in ("outcome", "complete", "attempt")}
    tt = v.get("teacher_turn") or {}
    out["turn"] = (tt.get("intent"), tt.get("text"), [b["action"] for b in tt.get("buttons") or []])
    out["help"] = (v.get("help") or {}).get("kind")
    out["pending"] = "pending" in v
    return out


def _walk(s):
    """One student's moves through the tail and a game item; returns the views."""
    out = []
    s.open_run(restart=True)
    s.act("start")
    out.append(_norm(s.view))
    for move in (("submit", "curr"), ("accept", None), ("submit", "unsure"), ("submit", None), ("submit", "x"),
                 ("submit", "curr.next"), ("next", None)):
        action, own = move
        if action == "submit" and own is None:
            s.act("submit", answer(s, right=False))
        elif action == "submit" and own == "x":
            s.act("submit", answer(s))
        elif action == "submit":
            s.act("submit", pick(s, own))
        else:
            s.act(action)
        out.append(_norm(s.view))
    return out


def test_shadow_mode_shows_the_student_exactly_what_the_rule_shows(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    rule_views = _walk(agent)
    rule_run = agent.view["run_id"]
    calls = []
    monkeypatch.setattr(decisions, "open_session", lambda: _NoClose(agent.db))
    monkeypatch.setattr(decisions, "make_client", lambda: _Fake(calls))
    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    agent.current["user"] = agent.bob
    shadow_views = _walk(agent)
    shadow_run = agent.view["run_id"]
    assert shadow_views == rule_views
    assert not any(v["pending"] for v in shadow_views)
    kinds = [e.kind for e in facts(agent.db, rule_run)]
    assert [e.kind for e in facts(agent.db, shadow_run)] == kinds                    # not one extra fact
    rows = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == shadow_run)).scalars().all()
    shadow = [r for r in rows if r.mode == "shadow"]
    assert shadow and all(r.status == "shadowed" and r.executed is None for r in shadow)
    assert {r.kind for r in shadow} == {"between", "in_item"} and len(calls) == len(shadow)
    assert all(r.verdict is not None and r.input and r.rule_proposal for r in shadow)
    ran = [r for r in rows if r.mode == "on"]
    assert ran and all(r.executor == "rule" and r.status == "executed" for r in ran)


# ── the teacher's view ─────────────────────────────────────────────────────────

def test_the_decision_view_is_admin_only_and_in_plain_words(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))
    run_id = agent.view["run_id"]
    alice = agent.alice
    assert agent.client.get(f"/api/teaching/admin/runs/{run_id}/decisions").status_code == 403
    admin = User(email="t@example.com", username="teacher", password_hash="x", is_admin=True)
    agent.db.add(admin)
    agent.db.commit()
    agent.current["user"] = admin
    runs = agent.client.get(f"/api/teaching/admin/students/{alice.id}/runs").json()
    assert [r["run_id"] for r in runs] == [run_id] and runs[0]["plan"] == "opening"
    out = agent.client.get(f"/api/teaching/admin/runs/{run_id}/decisions").json()
    did = [(d["trigger"], d["kind"], d["executor"], d["did"]) for d in out["decisions"]]
    assert did[0][:3] == ("start", "between", "rule") and did[0][3].startswith("practice ")
    assert "lab:" not in did[0][3]                                        # the exercise's name, not its key
    offer = out["decisions"][-1]
    assert (offer["trigger"], offer["rule"], offer["executor"]) == ("wrong_answer", "teach.ask_q1", "rule")
    assert offer["did"].startswith("offer") and offer["why"]
    later = agent.client.get(f"/api/teaching/admin/runs/{run_id}/decisions",
                             params={"after_revision": offer["revision"]}).json()
    assert later["decisions"] == []
    for flag in ("study_enabled", "adaptive_lab_pilot"):
        monkeypatch.setattr(settings, flag, True)
        assert agent.client.get(f"/api/teaching/admin/runs/{run_id}/decisions").status_code == 403
        monkeypatch.setattr(settings, flag, False)
    assert agent.client.get("/api/teaching/admin/runs/tr_nope/decisions").status_code == 404


# ── the fake model for shadow mode (the planner's own tests: test_teaching_planner.py) ─

class _NoClose:
    def __init__(self, s):
        self._s = s

    def __getattr__(self, k):
        return getattr(self._s, k)

    def close(self):
        pass


class _Fake:
    """Answers every decision with the rule's own first candidate or a retry."""

    def __init__(self, calls):
        self.calls = calls
        self.messages = self

    def create(self, **kw):
        import json
        from types import SimpleNamespace
        inp = json.loads(kw["messages"][0]["content"])
        self.calls.append((inp["kind"], inp["trigger"]))
        cands = inp.get("candidates") or []
        if inp["kind"] == "between":
            out = {"action": "practice", "candidate_id": cands[0]["id"] if cands else None}
        else:
            out = {"action": "retry", "candidate_id": None}
        out.update(schema_version="1", reason_code="practice_next", reason="Next.", hypotheses=[], evidence_ids=[])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(out))], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def test_the_board_and_mira_say_the_same_line_for_one_moment():
    """A key both the board's note (orchestrator.SAY) and Mira's turn (turns.LINES) know
    is one reviewed sentence: two wordings for one moment read as two teachers."""
    from app.services.teaching import orchestrator as o
    for key in set(o.SAY) & set(turns.LINES):
        assert o.SAY[key] == turns.LINES[key][1], key


# ── which hint an exercise gets (the main game's own rule) ─────────────────────

OPS = sorted(TEMPLATES)


def _two_wrong_then_help(s, key, monkeypatch):
    _script(monkeypatch, key)
    s.open_run()
    s.act("start")
    s.act("submit", answer(s, right=False))
    s.act("submit", answer(s, right=False))
    assert s.view["offer"] == {"help": "hint"}, s.view.get("offer")
    s.act("accept")
    assert s.view["screen"] == "help" and s.view["help"]["kind"] == "hint"
    return facts(s.db, s.view["run_id"], "help_delivered")[-1].payload["ref"], s.view["help"]["text"]


@pytest.mark.parametrize("op", OPS)
def test_while_the_bug_line_is_looked_for_the_hint_is_never_about_the_bug(agent, monkeypatch, op):
    ref, text = _two_wrong_then_help(agent, f"op:{op}:find_bug", monkeypatch)
    inst = _inst(agent)
    priv = inst.private_grading
    hints = priv["question"].get("step_hints") or []
    suspected = (priv["bug_line"] + 1) % len(inst.public_payload["pseudocode"])    # the line answer() clicks
    assert text != TEMPLATES[op].get("hint")                     # the operation's hint can name the bug's idea
    if priv["bug_line"] < len(hints):
        assert text != hints[priv["bug_line"]]
    if suspected < len(hints) and hints[suspected]:
        assert (ref, text) == (f"step_hint:{suspected}", hints[suspected])   # as the game says it on that click
    else:
        assert (ref, text) == ("hunt_hint", orch.FALLBACK_HINT["item"])


@pytest.mark.parametrize("op", OPS)
def test_a_wrong_order_gets_the_hint_the_game_would_give_it(agent, monkeypatch, op):
    ref, text = _two_wrong_then_help(agent, f"op:{op}:ordering", monkeypatch)
    priv = _inst(agent).private_grading
    last = [p for p in _state(agent)["progress"]["picks"] if p["outcome"] == "wrong"][-1]["choice"].split("\n")
    assert (ref, text) == tuple(orch.ordering_hint(priv["question"], priv["valid_orders"], last)[k]
                                for k in ("ref", "text"))
    if 1 < -(-priv["steps"] // 2):                               # answer() put another operation's line last
        assert ref == "foreign" and last[-1][:40] in text
    else:                                                        # one of two slots wrong is "mostly wrong"
        assert (ref, text) == ("item_hint", priv["question"]["hint"])


def test_the_ordering_hint_follows_the_games_rule_on_every_operation():
    from app.services.teaching import tasks
    for op in OPS:
        q = tasks._generate(op, "ordering", 2, 7, None)            # as the Tutor Agent builds it
        code, orders, hints = q["pseudocode"], q.get("validOrders") or [q["correctOrder"]], q["step_hints"]
        right = [code[i] for i in orders[0]]
        n = len(right)
        assert orch.ordering_hint(q, orders, right) is None
        assert orch.ordering_hint(q, orders, list(reversed(right)))["text"] == q["hint"]      # mostly wrong
        for a in range(n - 1):                                    # one swap of neighbours
            swapped = right[:a] + [right[a + 1], right[a]] + right[a + 2:]
            best = max(orders, key=lambda o: sum(swapped[k] == code[o[k]] for k in range(n)))   # first best
            wrong = [i for i in range(n) if swapped[i] != code[best[i]]]
            if not wrong or len(wrong) >= -(-n // 2):
                continue
            i = code.index(swapped[wrong[0]])
            assert orch.ordering_hint(q, orders, swapped) == {"kind": "hint", "ref": f"step_hint:{i}",
                                                              "text": hints[i]}, (op, a)

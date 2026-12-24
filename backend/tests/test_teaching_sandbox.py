"""Tutor Agent TA6: the teacher's demo sandbox (doc TA6 item 2, 8.3, 10.2).

The scripted students S01-S06 run through the real orchestrator on a throwaway
database and keep the doc's expectations (S01: the tail is helped and the missed
new problem is never independent; S02: the tail assisted, unlinking independent,
the teacher sees what the guess rests on; S03: the tail corrected with no answer
shown; S04: find and fix are two results of ONE exercise; S05: another valid order
is right, one exercise never checks everything, a challenge is open; S06: no help
pushed after "I'll fix it myself", one step when asked). The same moves give the
same screens (undo = one move fewer), the teacher's own clicks replay by their
opaque ids, the model-down planner falls back on every decision with the rule's
screens, and nothing real is read or written: no row, no model client, no planner
slot, no circuit breaker.
"""
import copy

import pytest
from sqlalchemy import func, select

from app.models import Base
from app.models.teaching import LearningEvidence, TeachingEvent, TeachingInstance, TeachingRun
from app.services import anthropic_client
from app.services.teaching import planner, sandbox

from test_teaching_admin import _admin
from test_teaching_events import agent  # noqa: F401  (a fixture)

IDS = {"run_id", "instance_id", "help_id", "event_id", "shown_id", "decision_id", "id", "request_id", "at",
       "checked_on", "as_of", "started_at", "ended_at", "occurred_at"}


def _strip(obj):
    """A view without the ids and times that differ between two replays."""
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in IDS}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _closes(db):
    """item_key -> how, for every plan item closed (side items apart)."""
    rows = db.execute(select(TeachingEvent.payload, TeachingInstance.item_key)
                      .join(TeachingInstance, TeachingInstance.id == TeachingEvent.instance_id)
                      .where(TeachingEvent.kind == "item_closed")).all()
    return {k: p.get("how") for p, k in rows if not p.get("side")}


def _classes(db, item_key):
    return {c for c, in db.execute(select(LearningEvidence.classification)
                                   .join(TeachingInstance, TeachingInstance.id == LearningEvidence.instance_id)
                                   .where(TeachingInstance.item_key == item_key,
                                          LearningEvidence.is_primary.is_(True)))}


def _run(script, planner_kind="rule", inspect=None, moves=None):
    return sandbox.preview(moves, script=script, planner_kind=planner_kind, inspect=inspect)


def _plain(move):
    """A move without where it was given (`on`) and its verdict (`was`)."""
    return {k: v for k, v in move.items() if k not in ("on", "was")}


# ── the doc's students ─────────────────────────────────────────────────────────

def test_s01_first_encounter_is_helped_and_the_missed_problem_is_never_independent():
    out = _run("S01", inspect=lambda db: (_closes(db), _classes(db, "lab:unlink"), _classes(db, "lab:tail")))
    closes, unlink, tail = out["inspected"]
    assert all(s["ok"] for s in out["steps"]) and out["steps"][-1]["view"]["screen"] == "summary"
    assert closes["lab:tail"] == "assisted" and closes["lab:unlink"] == "missed"
    assert unlink == {"independent_wrong"} and "independent_correct" not in tail
    created = [d for s in out["steps"] for d in s["decisions"] if d["rule"] == "probe.q1_new"]
    assert created and created[0]["did"].startswith("demonstrate")      # what creating a node changes
    verified = [x for x in out["summary"]["latest"] if x["result"] == "verified"]
    assert verified == []


def test_s02_pointer_confusion_tail_assisted_unlink_independent_and_the_guess_shows_its_basis():
    out = _run("S02", inspect=lambda db: _closes(db))
    assert out["inspected"]["lab:tail"] == "assisted" and out["inspected"]["lab:unlink"] == "independent"
    offer = next(d for s in out["steps"] for d in s["decisions"] if d["rule"] == "teach.ask_q1")
    assert "move-pointer-not-link" in [g["id"] for g in offer["guesses"]]
    assert offer["student_did"].endswith("answered curr (wrong)")
    assert offer["evidence"]["against"] and offer["then"] and "predicted" in offer["then"]
    demo = next(d for s in out["steps"] for d in s["decisions"] if d["rule"] == "probe.q2_new")
    assert demo["did"].startswith("demonstrate") and demo["student_did"].endswith("(wrong)")


def test_s03_loop_tracing_corrects_itself_and_is_never_shown_the_answer():
    def look(db):
        tail = db.execute(select(TeachingInstance.id).where(TeachingInstance.item_key == "lab:tail")).scalar_one()
        helps = db.execute(select(func.count()).select_from(TeachingEvent).where(
            TeachingEvent.instance_id == tail, TeachingEvent.kind == "help_delivered")).scalar_one()
        return _closes(db), helps
    out = _run("S03", inspect=look)
    closes, helps = out["inspected"]
    assert closes["lab:tail"] == "corrected" and helps == 0


def test_s04_find_and_fix_are_two_results_of_one_exercise():
    def look(db):
        inst = db.execute(select(TeachingInstance.id).where(
            TeachingInstance.item_key == "op:insertAtHead:find_bug")).scalar_one()
        targets = [p["target"] for p, in db.execute(select(TeachingEvent.payload).where(
            TeachingEvent.instance_id == inst, TeachingEvent.kind == "answer_graded").order_by(TeachingEvent.seq))]
        counted = db.execute(select(LearningEvidence.kc_id, LearningEvidence.family_id).where(
            LearningEvidence.instance_id == inst, LearningEvidence.counted.is_(True))).all()
        return targets, counted, _closes(db)
    out = _run("S04", inspect=look)
    targets, counted, closes = out["inspected"]
    assert targets == ["line", "fix"] and closes["op:insertAtHead:find_bug"] == "independent"
    assert len({kc for kc, _ in counted}) == len(counted)               # one sample per skill per exercise
    steps = [s["view"] for s in out["steps"] if (s["view"].get("task") or {}).get("item_key") ==
             "op:insertAtHead:find_bug" and s["view"].get("result")]
    assert [v["result"]["outcome"] for v in steps] == ["correct", "correct"]


def test_s05_another_valid_order_is_right_and_one_exercise_never_checks_everything():
    out = _run("S05", inspect=lambda db: _closes(db))
    assert all(how == "independent" for how in out["inspected"].values())
    assert out["inspected"]["op:insertAtTail:ordering"] == "independent"
    assert not [x for x in out["summary"]["latest"] if x["result"] == "verified"]
    assert {x["id"] for x in out["summary"]["latest"] if x["result"] == "provisional"} >= {"KC03", "KC08"}


def test_s06_no_help_is_pushed_after_declining_and_one_step_comes_when_asked():
    def look(db):
        kinds = [e.kind for e in db.execute(select(TeachingEvent).order_by(TeachingEvent.seq)).scalars()]
        return kinds
    out = _run("S06", inspect=look)
    kinds = out["inspected"]
    declined = kinds.index("help_declined")
    asked = kinds.index("help_requested", declined)
    assert "help_delivered" not in kinds[declined:asked]                 # nothing pushed in between
    assert "help_delivered" in kinds[asked:]
    after = [s for s in out["steps"] if _plain(s["move"]) == {"do": "submit", "pick": "head"}][0]
    assert after["view"].get("offer") is None and after["decisions"][0]["rule"] == "teach.declined"


# ── determinism, undo and the teacher's own clicks ─────────────────────────────

def test_the_same_moves_give_the_same_screens_and_one_fewer_is_undo():
    a, b = _run("S02"), _run("S02")
    assert [s["view"] for s in a["steps"]] == [s["view"] for s in b["steps"]]       # ids and times too:
    assert a["steps"][-1]["view"]["run_id"] == b["steps"][-1]["view"]["run_id"]     # the page follows one run
    moves = sandbox.SCRIPTS["S02"]["moves"]
    undo = _run(None, moves=moves[:-3])
    assert [s["view"] for s in undo["steps"]] == [s["view"] for s in a["steps"][:-3]]
    assert [_plain(m) for m in a["moves"]] == moves and a["progress"]["skills"]
    answers = [m for m in a["moves"] if "pick" in m or "right" in m]          # each bound where it was given
    assert answers and all(m["on"]["item"] and m["was"] in ("correct", "wrong") for m in answers)


def test_the_teachers_own_clicks_replay_by_their_opaque_ids():
    first = _run(None, moves=[{"do": "open"}, {"do": "start"}])
    choices = first["steps"][-1]["view"]["task"]["choices"]
    curr = next(c for c in choices if c.get("text", c.get("label", "")).strip().startswith("curr") and
                "next" not in c.get("text", c.get("label", "")))
    moves = [{"do": "open"}, {"do": "start"},
             {"do": "submit", "answer": {"kind": "choice", "option_id": curr["id"]}}]
    out = _run(None, moves=moves)
    assert out["steps"][-1]["ok"] and out["steps"][-1]["view"]["result"]["outcome"] == "wrong"
    assert out["steps"][-1]["decisions"][0]["rule"] == "teach.ask_q1"


def test_a_move_the_screen_does_not_offer_stops_the_replay_with_a_reason():
    out = _run(None, moves=[{"do": "open"}, {"do": "continue"}, {"do": "start"}])
    assert len(out["steps"]) == 2 and out["steps"][-1]["ok"] is False and out["steps"][-1]["refused"]
    assert out["branch"]["index"] == 1 and out["branch"]["compatible"] is None


def _clicked_q2():
    """S02's first five moves under the rule (a wrong tail pick: the rule asks Q1, then
    Q2), then the teacher's own click on Q2 by its opaque id."""
    head = sandbox.SCRIPTS["S02"]["moves"][:5]
    first = _run(None, moves=head)
    task = first["steps"][-1]["view"]["task"]
    assert task["item_key"] == "lab:Q2"
    return head + [{"do": "submit", "answer": {"kind": "choice", "option_id": task["choices"][0]["id"]}}]


def test_switching_planners_keeps_the_original_moves_and_never_sends_a_stale_answer():
    moves = _clicked_q2()
    rule = _run(None, moves=moves)
    assert all(s["ok"] for s in rule["steps"]) and rule["branch"] is None
    bound = rule["moves"]
    assert bound[-1]["on"]["item"] == "lab:Q2" and bound[-1]["on"]["seed"] and bound[-1]["was"] in ("correct", "wrong")
    assert [_plain(m) for m in bound[:-1]] == moves[:-1]             # a script's answers are bound too,
    assert bound[2]["on"]["item"] == "lab:tail" and bound[2]["was"] == "wrong"   # but sent on any board
    # the stand-in planner keeps the student on the tail: the click on Q2 does not fit its screen
    other = _run(None, "stand_in", moves=bound)
    *done, last = other["steps"]
    assert all(s["ok"] for s in done) and last["ok"] is False and last["stale"]
    assert last["view"] == done[-1]["view"]                           # nothing was sent
    b = other["branch"]
    assert b["index"] == 5 and b["why"].startswith("This answer was given on ")
    assert "never applied to another" in b["why"]
    assert b["compatible"] == {"do": "submit", "right": bound[-1]["was"] == "correct"}
    assert other["moves"] == bound[:5]                                # the accepted prefix, apart
    # its compatible continuation fits the stand-in's board
    cont = _run(None, "stand_in", moves=bound[:5] + [b["compatible"]])
    assert all(s["ok"] for s in cont["steps"]) and cont["branch"] is None
    # back under the rule, the original moves replay in full: the same screens as before
    again = _run(None, moves=bound)
    assert all(s["ok"] for s in again["steps"]) and len(again["steps"]) == len(moves)
    assert [s["view"] for s in again["steps"]] == [s["view"] for s in rule["steps"]]


def test_a_bound_answer_needs_the_same_board_not_only_the_same_exercise():
    bound = _run(None, moves=_clicked_q2())["moves"]
    moved = dict(bound[-1], on=dict(bound[-1]["on"], seed="another-board"))
    out = _run(None, moves=bound[:-1] + [moved])
    assert out["steps"][-1]["stale"] and out["branch"]["index"] == 5
    with pytest.raises(sandbox.SandboxError):
        sandbox.preview([{"do": "open", "on": {"item": "x", "board": "y"}}])
    with pytest.raises(sandbox.SandboxError):
        sandbox.preview([{"do": "open", "was": "maybe"}])


# ── the planners ───────────────────────────────────────────────────────────────

def _screen(view):
    """A view as the student reads it: a decision that waited for the planner takes one
    more revision, which the page never shows."""
    return {k: v for k, v in _strip(view).items() if k not in ("revision", "teacher_turn")} | \
        {"turn": {k: v for k, v in _strip(view.get("teacher_turn") or {}).items() if k not in ("turn_id", "revision")}}


def test_the_planner_down_falls_back_on_every_decision_and_shows_the_rules_screens():
    rule, down = _run("S01"), _run("S01", "down")
    assert [_screen(s["view"]) for s in down["steps"]] == [_screen(s["view"]) for s in rule["steps"]]
    ds = [d for s in down["steps"] for d in s["decisions"]]
    assert ds and all(d["fallback"] == "provider_error" and d["executor"] == "rule" for d in ds)


def test_the_stand_in_planner_proposes_and_the_guards_allow_or_refuse():
    out = _run("S06", "stand_in")
    ds = [d for s in out["steps"] for d in s["decisions"]]
    assert ds and all(d["model_proposed"] for d in ds) and all(d["allowed"] is not None for d in ds)
    assert any(d["executor"] == "agent" for d in ds)


# ── nothing real ───────────────────────────────────────────────────────────────

def _rows(db):
    return {t.name: db.execute(select(func.count()).select_from(t)).scalar_one() for t in Base.metadata.sorted_tables}


def test_nothing_real_is_read_or_written_and_no_model_or_breaker_is_touched(agent, monkeypatch):
    before = _rows(agent.db)
    failures = list(planner._failures)
    monkeypatch.setattr(anthropic_client, "get_client", lambda *a, **k: pytest.fail("a model client was built"))
    for kind in sandbox.PLANNERS:
        for sid in sandbox.SCRIPTS:
            _run(sid, kind)
    assert _rows(agent.db) == before
    assert list(planner._failures) == failures and not planner.breaker_open(0)


def test_the_route_is_admin_only_capped_and_strict(agent, monkeypatch):
    c = agent.client
    assert c.post("/api/teaching/admin/preview", json={"script": "S04"}).status_code == 403
    assert c.get("/api/teaching/admin/sandbox").status_code == 403
    agent.current["user"] = _admin(agent)
    before = _rows(agent.db)
    out = c.post("/api/teaching/admin/preview", json={"script": "S04", "planner": "down"})
    assert out.status_code == 200 and out.json()["steps"][-1]["ok"]
    assert _rows(agent.db) == before
    listing = c.get("/api/teaching/admin/sandbox").json()
    assert [s["id"] for s in listing["scripts"]] == list(sandbox.SCRIPTS) and listing["limit"] == 100
    assert c.post("/api/teaching/admin/preview", json={"moves": [{"do": "open"}] * 101}).status_code == 422
    assert c.post("/api/teaching/admin/preview", json={"moves": [{"do": "open", "passed": True}]}).status_code == 422
    assert c.post("/api/teaching/admin/preview", json={"script": "S99"}).status_code == 422
    assert c.post("/api/teaching/admin/preview", json={"planner": "rule"}).status_code == 422
    assert c.post("/api/teaching/admin/preview", json={"script": "S01", "planner": "gpt"}).status_code == 422
    monkeypatch.setattr("app.config.settings.study_enabled", True)
    assert c.post("/api/teaching/admin/preview", json={"script": "S04"}).status_code == 403


def test_a_scripts_moves_are_a_copy():
    moves = copy.deepcopy(sandbox.SCRIPTS["S03"]["moves"])
    _run("S03")
    assert sandbox.SCRIPTS["S03"]["moves"] == moves


def test_the_local_demo_server_serves_the_sandbox_on_loopback_only():
    from fastapi.testclient import TestClient

    import lab_demo
    local = TestClient(lab_demo.create_demo(), base_url="http://127.0.0.1")
    assert [s["id"] for s in local.get("/teaching/sandbox").json()["scripts"]] == list(sandbox.SCRIPTS)
    out = local.post("/teaching/preview", json={"script": "S04"})
    assert out.status_code == 200 and out.json()["steps"][-1]["ok"]
    assert local.post("/teaching/preview", json={"script": "S04", "planner": "gpt"}).status_code == 422
    assert local.post("/teaching/preview", json={}).status_code == 422
    remote = TestClient(lab_demo.create_demo(), base_url="http://example.com")
    assert remote.get("/teaching/sandbox").status_code == 400


def test_bound_moves_go_back_through_both_routes_and_stay_strict(agent):
    """The page sends back the moves a preview returned (an own click carries its board
    and verdict): both preview routes accept them, and nothing else inside them."""
    from fastapi.testclient import TestClient

    import lab_demo
    bound = _run(None, moves=_clicked_q2())["moves"]
    assert bound[-1]["on"] and bound[-1]["was"]
    agent.current["user"] = _admin(agent)
    local = TestClient(lab_demo.create_demo(), base_url="http://127.0.0.1")
    for post in (lambda body: agent.client.post("/api/teaching/admin/preview", json=body),
                 lambda body: local.post("/teaching/preview", json=body)):
        same = post({"moves": bound, "planner": "rule"})
        assert same.status_code == 200 and same.json()["branch"] is None
        assert same.json()["moves"] == bound
        other = post({"moves": bound, "planner": "stand_in"}).json()
        assert other["branch"]["index"] == 5 and other["steps"][-1]["stale"]
        forged = dict(bound[-1], on=dict(bound[-1]["on"], correct=True))
        assert post({"moves": bound[:-1] + [forged]}).status_code == 422
        assert post({"moves": bound[:-1] + [dict(bound[-1], was="right")]}).status_code == 422
        assert post({"moves": bound[:-1] + [dict(bound[-1], on={"seed": "1"})]}).status_code == 422



def test_a_scripts_pick_another_screen_refuses_is_explained_with_a_move_that_fits():
    """A scripted student switched to another planner: their picks are behaviours, sent on
    whatever screen comes, until one names a choice the new screen does not have. The
    branch says where it was given, and offers the same verdict on the board now on
    screen; going back replays every original move."""
    rule = _run("S02")
    bound = rule["moves"]
    assert rule["branch"] is None and len(bound) == len(sandbox.SCRIPTS["S02"]["moves"])
    other = _run(None, "stand_in", moves=bound)
    b = other["branch"]
    assert b["index"] == 5 and b["move"]["pick"] == "d" and b["move"]["was"] == "wrong"
    assert b["why"].startswith("This answer was given on Try your assignment. With this planner the screen shows ")
    assert "refuses it" in b["why"] and b["compatible"] == {"do": "submit", "right": False}
    assert other["moves"] == bound[:5] and other["steps"][-1]["ok"] is False
    cont = _run(None, "stand_in", moves=other["moves"] + [b["compatible"]])
    assert all(s["ok"] for s in cont["steps"]) and cont["branch"] is None
    assert cont["steps"][-1]["view"]["result"]["outcome"] == "wrong"          # the same verdict, on this board
    again = _run(None, moves=bound)                                            # back: all of it, the same screens
    assert all(s["ok"] for s in again["steps"]) and len(again["steps"]) == len(bound)
    assert [s["view"] for s in again["steps"]] == [s["view"] for s in rule["steps"]]

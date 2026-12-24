"""The starting-point lab as a research pilot: P3 of docs/tutor-agent/background/ai-tutor-controller-zh.md.

Section 13: "冻结题库与策略版本，分开记录练习和测验 → 能从日志重建触发依据、实际呈现、
修正和后续独立表现". So: the lab's tasks and rules are frozen (a pilot refuses
unfrozen code, a test fails on any change that is not a new version); practice,
predictions and the transfer test are logged apart; a student's log alone replays
to the same states, and reads back as why the controller acted, what was shown
(and for how long), how the episode ended and the first transfer attempt after it.
Plus the rollout switch (teaching in shadow: record, don't show) and the lab's own
consent (decliners use the lab, are never exported).
"""
import csv
import dataclasses
import json
import random
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

import lab_tool
from app.config import Settings, settings
from app.database import get_db
from app.dependencies import get_current_user
from app.main import app
from app.models import AdaptiveEvent, AdaptivePractice, Base, Mastery, User
from app.services import adaptive_controller as ac
from app.services import adaptive_lessons
from app.services import adaptive_research as research
from app.services.adaptive_lessons import TASKS


def _at_scenario(teach="on"):
    state = ac.advance(ac.start_state(), "begin", teach=teach)[0]
    for choice in ("b", "c", "c", "b"):                 # D1 right, D2 wrong, D3 right, D2a right
        state = ac.advance(state, "answer", choice, teach=teach)[0]
    state = ac.advance(state, "start", teach=teach)[0]
    assert (state["screen"], state["task"]) == ("trial", "tail")
    return state


def _play(state, *moves, teach="on"):
    events = []
    for m in moves:
        action, choice = m if isinstance(m, tuple) else (m, None)
        state, event = ac.advance(state, action, choice, teach=teach)
        events.append(event)
    return state, events


# ── freezing ─────────────────────────────────────────────────────────────────

def test_the_lab_is_the_frozen_version():
    problem = research.frozen_problem()
    assert problem is None, (
        f"{problem}. The lab's tasks, rules or texts changed. If you meant it: bump "
        "adaptive_controller.POLICY_VERSION, then run `python lab_tool.py freeze` (never during a pilot).")


def test_a_changed_line_or_task_is_caught_and_needs_a_new_version(monkeypatch, tmp_path):
    current = research.fingerprint()
    assert research.fingerprint() == current                         # deterministic
    monkeypatch.setitem(ac.SAY, "ask", "Not yet. One question first.")
    changed = research.fingerprint()
    assert changed["trace"] != current["trace"] and changed["bank"] == current["bank"]
    assert "bump" in research.frozen_problem(changed)
    monkeypatch.setitem(ac.SAY, "ask", ac.SAY["ask"])
    monkeypatch.undo()
    task = TASKS["tail"]
    monkeypatch.setitem(TASKS, "tail", dataclasses.replace(task, hint="Look at 65."))
    assert adaptive_lessons.bank_fingerprint() != current["bank"]
    assert "tasks" in research.frozen_problem(research.fingerprint())
    # freezing refuses to put new content under a version that was frozen before
    monkeypatch.setattr(research, "FROZEN_FILE", tmp_path / "frozen.json")
    (tmp_path / "frozen.json").write_text(json.dumps({"versions": [{**current, "frozen_at": "x"}]}))
    changed_ok, message = research.freeze()
    assert not changed_ok and "bump POLICY_VERSION" in message
    monkeypatch.setattr(ac, "POLICY_VERSION", "p-next")
    changed_ok, message = research.freeze()
    assert changed_ok and [v["policy"] for v in research.frozen_versions()] == [current["policy"], "p-next"]


def test_a_pilot_starts_only_on_the_frozen_lab(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "adaptive_lab_pilot", True)
    research.pilot_startup_check()                                    # the shipped file matches
    monkeypatch.setattr(research, "FROZEN_FILE", tmp_path / "none.json")
    with pytest.raises(RuntimeError, match="never been frozen"):
        research.pilot_startup_check()
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    research.pilot_startup_check()                                    # not a pilot: nothing checked


def test_an_unknown_teach_mode_refuses_to_start():
    with pytest.raises(ValueError):
        Settings(adaptive_lab_teach="maybe")
    assert Settings(adaptive_lab_teach=" Shadow ").adaptive_lab_teach == "shadow"


# ── every move says why, and what was shown ──────────────────────────────────

def test_every_move_names_its_rule_and_every_rule_is_reachable():
    used = set()
    for teach, action, choice, event, view in research.golden_trace():
        d = event["decision"]
        assert d["act"] in ac.ACTS and d["rule"] in ac.RULES and d["teach"] == teach
        assert event["purpose"] in ("entry", "practice", "probe", "aside", "transfer", "support", "navigate")
        assert event["shown"]["screen"] == view["screen"]
        assert event["shown"]["actions"] == [a["id"] for a in view["actions"]]
        used.add(d["rule"])
    assert set(ac.RULES) - used == set(), "rules nothing reaches (drop them, or test them)"


def test_predictions_and_the_transfer_are_never_counted_as_practice():
    state, events = _play(_at_scenario(), ("answer", "curr"), ("answer", "null"), ("answer", "d"), "continue",
                          ("answer", "c>d"), ("answer", "curr.next"), "next", ("answer", "c>null"), "continue",
                          ("answer", "b>null"))
    purposes = [(e["task"], e["purpose"]) for e in events if e["action"] == "answer"]
    assert purposes == [("tail", "practice"), ("Q1", "probe"), ("Q2", "probe"), ("repair", "aside"),
                        ("tail", "practice"), ("unlink", "transfer"), ("unlink2", "transfer")]
    tables = research.reconstruct(research._plain(events))
    assert [r["task"] for r in tables["practice"]] == ["tail", "tail"]
    assert [(r["task"], r["first_try"], r["outcome"]) for r in tables["tests"]] == \
        [("unlink", True, "wrong"), ("unlink2", True, "correct")]
    assert all(r["hints_shown"] == 0 for r in tables["tests"])


def test_an_episode_reads_back_from_the_log():
    state, events = _play(_at_scenario(), ("answer", "curr"), ("answer", "null"), ("answer", "d"), "continue",
                          ("answer", "c>d"), ("answer", "curr.next"), "next", ("answer", "b>null"))
    events = research._plain(events)
    events[3]["view_ms"] = 5400                     # "continue": the move demo was open 5.4 s
    (ep,) = research.reconstruct(events)["episodes"]
    assert ep["trigger"] == "curr" and ep["questions"] == "Q1=null, Q2=d" and ep["hypothesis"] == "move"
    assert ep["steps"].split(" > ") == ["ASK:teach.ask_q1", "ASK:probe.q1_null", "DEMO:probe.q2_new",
                                        "TRY:demo.then_diagram", "RETRY:aside.done", "RESULT:answer.correct"]
    assert ep["demos"] == "moveDemo" and ep["demo_ms"] == "5400"
    assert ep["how"] == ac.ASSISTED and ep["corrected"] and ep["errors"] == 1
    assert ep["later_transfer_first_try"] == "correct" and not ep["declined"]
    # the trigger's basis: the inputs the rule read, as they were
    assert events[0]["decision"]["basis"] == {"trial": 1, "errors": 1, "asked": 0, "declined": False, "helped": 0,
                                              "after_help": 0, "pick": "curr", "task": "Q1"}


# ── shadow: record what the teaching would do, show the plain result ─────────

def test_shadow_teaching_shows_the_plain_result_and_logs_what_it_would_do():
    state = _at_scenario("shadow")
    assert "help" not in ac.allowed(state)
    state, (event,) = _play(state, ("answer", "curr"), teach="shadow")
    assert state["screen"] == "result"
    assert [a["id"] for a in ac.public_view(state)["actions"]] == ["retry", "example", "next", "choose"]
    assert event["decision"]["rule"] == "teach.shadow"
    assert event["decision"]["basis"]["would"] == {"act": "ASK", "rule": "teach.ask_q1", "task": "Q1"}
    state, events = _play(state, "retry", ("answer", "head"), teach="shadow")
    assert events[-1]["decision"]["basis"]["would"]["rule"] == "teach.head"
    # the transfer: no example after a miss, the plain result
    state, events = _play(_at_scenario("shadow"), ("answer", "curr.next"), "next", ("answer", "c>null"),
                          teach="shadow")
    assert state["screen"] == "result" and events[-1]["decision"]["rule"] == "transfer.missed.shadow"
    assert ac.public_view(state)["result"]["hint"] is None
    # a random class in shadow never sees a question, a side step or a teaching demo
    rng = random.Random(3)
    for _ in range(300):
        state = ac.start_state()
        for _ in range(40):
            action = rng.choice(sorted(ac.allowed(state) - {"restart"}) or ["restart"])
            choice = research._choices_for(state["task"], rng) if action == "answer" else None
            state, _ = ac.advance(state, action, choice, teach="shadow")
            assert state["screen"] not in ("probe", "aside")
            assert state["task"] not in ("createDemo", "moveDemo", "headMoveDemo", "cutDemo", "repair")


# ── the routes: consent, the stamps, a replay from the database ──────────────

@pytest.fixture()
def lab(db, monkeypatch):
    user = User(email="pilot@example.com", username="pilot", password_hash="x", xp=50)
    other = User(email="decline@example.com", username="nope", password_hash="x", xp=0)
    db.add_all([user, other])
    db.commit()
    db.add(Mastery(user_id=user.id, operation="insertAtTail", module_id="singly", attempts=3, passes=1,
                   consecutive_passes=1, type_unlocked=2, active_type_level=2, best_perfect_type=1))
    db.commit()
    monkeypatch.setattr(settings, "adaptive_lab_enabled", True)
    monkeypatch.setattr(settings, "adaptive_lab_pilot", True)
    monkeypatch.setattr(settings, "adaptive_lab_teach", "on")
    monkeypatch.setattr(settings, "study_enabled", False)
    who = {"user": user}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(app)
    view = {"revision": 0}

    def move(action, choice=None, view_ms=1200, expect=200, event_id=None):
        body = {"revision": view["revision"], "event_id": event_id or str(uuid.uuid4()), "action": action,
                "choice": choice, "view_ms": view_ms}
        r = client.post("/api/adaptive/act", json=body)
        assert r.status_code == expect, r.text
        if r.status_code == 200:
            view.clear()
            view.update(r.json())
        return r.json()

    def be(u):
        who["user"] = u
        view.clear()
        view.update(client.get("/api/adaptive/current").json())

    yield SimpleNamespace(db=db, user=user, other=other, client=client, move=move, view=view, be=be)
    app.dependency_overrides.clear()


def _course_rows(db):
    return {t.name: sorted(map(repr, db.execute(select(t)).all()))
            for t in Base.metadata.sorted_tables if not t.name.startswith("adaptive_")}


def _scenario_session(lab):
    lab.move("begin")
    for choice in ("b", "c", "c", "b"):
        lab.move("answer", choice)
    lab.move("start")
    lab.move("answer", "curr")
    lab.move("answer", "null")
    lab.move("answer", "d")
    lab.move("continue", view_ms=5400)
    lab.move("answer", "c>d")
    lab.move("answer", "curr.next")
    lab.move("next")
    lab.move("answer", "b>null")
    lab.move("next")
    assert lab.view["screen"] == "done"


def test_a_pilot_asks_for_the_labs_own_consent_first(lab, monkeypatch):
    before = _course_rows(lab.db)
    view = lab.client.get("/api/adaptive/current").json()
    assert view["screen"] == "consent" and view["consent"]["draft"] and view["actions"] == []
    assert "starting-point lab" in view["consent"]["title"]
    lab.move("begin", expect=409)                                       # nothing before an answer
    r = lab.client.post("/api/adaptive/consent", json={"agree": True})
    assert r.status_code == 200 and r.json()["screen"] == "start"
    row = lab.db.get(AdaptivePractice, lab.user.id)
    assert row.consented and row.consent_version == research.consent_version()
    lab.be(lab.user)
    lab.move("begin")
    # a new consent text asks again; the lab state is kept
    monkeypatch.setattr(research, "consent_version", lambda: "approved-2027-01")
    assert lab.client.get("/api/adaptive/current").json()["screen"] == "consent"
    lab.client.post("/api/adaptive/consent", json={"agree": False})
    assert lab.client.get("/api/adaptive/current").json()["task"]["key"] == "D1"   # declining keeps the lab
    assert _course_rows(lab.db) == before
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    assert lab.client.post("/api/adaptive/consent", json={"agree": True}).status_code == 409


def test_the_database_log_replays_to_the_stored_state(lab, monkeypatch):
    lab.client.post("/api/adaptive/consent", json={"agree": True})
    lab.be(lab.user)
    _scenario_session(lab)
    lab.move("restart")
    lab.move("begin")
    monkeypatch.setattr(settings, "adaptive_lab_teach", "shadow")      # the switch flips mid-pilot
    for choice in ("b", "c", "c", "b"):
        lab.move("answer", choice)
    lab.move("start")
    lab.move("answer", "curr")
    assert lab.view["screen"] == "result"
    events = lab_tool.events_by_user(lab.db)[lab.user.id]
    assert events[0]["base_state"] == ac.start_state() and all(e["base_state"] is None for e in events[1:])
    assert all(e["policy"] == ac.POLICY_VERSION and e["bank"] == research.BANK for e in events)
    assert [e["view_ms"] for e in events][:2] == [1200, 1200]
    state, problems = research.replay(events)
    assert problems == [] and state == lab.db.get(AdaptivePractice, lab.user.id).state
    assert {e["decision"]["teach"] for e in events} == {"on", "shadow"}
    # the trial numbers stay unique across a restart
    trials = [research._trial_of(e) for e in events if e["action"] == "answer" and e["task"] == "tail"]
    assert trials[0] != trials[-1]
    # a log that was changed afterwards does not replay
    tampered = [dict(e) for e in events]
    tampered[10] = {**tampered[10], "choice": "d"}
    assert research.replay(tampered)[1]
    ok, bad, other, _ = lab_tool.check(lab.db)
    assert (ok, bad, other) == (1, 0, 0)


def test_a_version_boundary_carries_the_state_it_started_from(lab):
    lab.client.post("/api/adaptive/consent", json={"agree": True})
    lab.be(lab.user)
    lab.move("begin")
    lab.move("answer", "b")
    # moves logged by an older lab version, then this one
    lab.db.query(AdaptiveEvent).filter_by(user_id=lab.user.id).update({"policy": "p2-old"})
    lab.db.commit()
    lab.move("answer", "c")
    events = lab_tool.events_by_user(lab.db)[lab.user.id]
    assert events[2]["base_state"] is not None and events[2]["base_state"]["task"] == "D2"
    state, problems = research.replay(events)
    assert len(problems) == 2 and all("logged under p2-old" in p for p in problems)
    assert state == lab.db.get(AdaptivePractice, lab.user.id).state       # replayed from the boundary
    assert lab_tool.check(lab.db)[:3] == (0, 0, 1)


def test_view_ms_is_checked(lab):
    lab.client.post("/api/adaptive/consent", json={"agree": True})
    lab.be(lab.user)
    lab.move("begin", view_ms=-1, expect=422)
    lab.move("begin", view_ms=None)
    assert lab_tool.events_by_user(lab.db)[lab.user.id][0]["view_ms"] is None


# ── the export ───────────────────────────────────────────────────────────────

def test_the_export_holds_consented_students_only_and_names_nobody(lab, monkeypatch, tmp_path):
    lab.client.post("/api/adaptive/consent", json={"agree": True})
    lab.be(lab.user)
    _scenario_session(lab)
    lab.be(lab.other)
    lab.client.post("/api/adaptive/consent", json={"agree": False})
    lab.be(lab.other)
    lab.move("begin")
    lab.move("answer", "a")
    monkeypatch.setattr(lab_tool, "SessionLocal", sessionmaker(bind=lab.db.get_bind()))
    assert lab_tool.export(tmp_path) == 0
    files = {p.name for p in tmp_path.iterdir()}
    assert files == {"README.txt", "students.csv", "moves.csv", "practice.csv", "tests.csv", "episodes.csv",
                     "rules.csv", "versions.csv"}
    def read(name, where=tmp_path):
        with (where / name).open(encoding="utf-8") as f:
            return list(csv.DictReader(f))
    (student,) = read("students.csv")
    assert student["pid"] == lab_tool.pid(lab.user.id) and student["route"] == "pair_code"
    assert student["scenario_how"] == "assisted" and student["transfer_first_try"] == "correct"
    assert student["replayed_exactly"] == "True" and student["reached_end"] == "True"
    assert {r["pid"] for r in read("moves.csv")} == {student["pid"]}
    (episode,) = read("episodes.csv")
    assert episode["trigger"] == "curr" and episode["demo_ms"] == "5400"
    assert [r["task"] for r in read("tests.csv")] == ["unlink"]
    everything = "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    for secret in (lab.user.id, lab.other.id, "pilot@example.com", "decline@example.com"):
        assert secret not in everything
    assert lab_tool.pid(lab.user.id) != __import__("study_tool").pid(lab.user.id)   # not the study's pseudonym
    # a withdrawal takes the student out of the next export
    lab.db.get(AdaptivePractice, lab.user.id).withdrawn_at = __import__("datetime").datetime.utcnow()
    lab.db.commit()
    lab_tool.export(tmp_path / "again")
    assert read("students.csv", tmp_path / "again") == []

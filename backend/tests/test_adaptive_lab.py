"""The starting-point lab: P1 and P2 of docs/tutor-agent/background/ai-tutor-controller-zh.md.

Acceptance (section 13), P1: every branch can be replayed with fixed moves; skipping,
resuming and changing the suggestion never change old progress. P2 (below the line
"P2"): the two-question episode on the tail insertion, demos, back to their own
blank, the removeAtTail transfer. Plus what the
lab owes the rest of the system: closed by default and during a study, answers
judged on the server and never sent to the client, a resend changes nothing.
"""
import itertools
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user
from app.main import app
from app.models import AdaptiveEvent, AdaptivePractice, Base, Mastery, User
from app.services import adaptive_controller as ac
from app.services.adaptive_lessons import TASKS

# a right / wrong / unsure pick for every entry task (wrong = a real other option)
RIGHT = {"D1": "b", "D1a": "b", "D2": "b", "D2a": "b", "D3": "c", "D3a": "no", "D4": "b"}
WRONG = {"D1": "a", "D1a": "null", "D2": "c", "D2a": "null", "D3": "b", "D3a": "yes", "D4": "a"}


def _pick(task, outcome):
    return {"correct": RIGHT, "wrong": WRONG}[outcome][task] if outcome != "unsure" else "unsure"


# ── routing: the design's table, every branch ────────────────────────────────

def _doc_table(o):
    """Section 4, written out independently of the controller."""
    if o["D1"] != "correct":
        return ["D1", "D1a"], ("move" if o["D1a"] == "correct" else "read")
    if o["D2"] != "correct":
        return ["D1", "D2", "D3", "D2a"], ("pair_code" if o["D2a"] == "correct" else "two_node")
    if o["D3"] != "correct":
        return ["D1", "D2", "D3", "D3a"], ("trace" if o["D3a"] == "correct" else "guard")
    return ["D1", "D2", "D3", "D4"], ("challenge" if o["D4"] == "correct" else "head_bug")


OUTCOMES = ("correct", "wrong", "unsure")
ALL = [dict(zip(ac.ENTRY_TASKS, combo)) for combo in itertools.product(OUTCOMES, repeat=len(ac.ENTRY_TASKS))]


def _replay(outcomes):
    state = ac.advance(ac.start_state(), "begin")[0]
    seen = []
    while state["screen"] == "diagnostic":
        task = state["task"]
        seen.append(task)
        state, event = ac.advance(state, "answer", _pick(task, outcomes[task]))
        assert event["outcome"] == outcomes[task]           # judged on the server
    return seen, state


def test_every_branch_of_the_routing_table_replays_with_fixed_moves():
    for outcomes in ALL:
        seen, state = _replay(outcomes)
        tasks, route = _doc_table(outcomes)
        assert (seen, state["route"]) == (tasks, route), outcomes
        assert state["screen"] == "recommend" and state["finished"]
        assert len(seen) in (2, 4)


def test_the_acceptance_script():
    # D1 wrong, D1a unsure: ends after 2 tasks; reading + a one-step demo, no ordering
    seen, state = _replay({**dict.fromkeys(ac.ENTRY_TASKS, "correct"), "D1": "wrong", "D1a": "unsure"})
    assert seen == ["D1", "D1a"] and state["route"] == "read"
    state, _ = ac.advance(state, "start")
    assert (state["screen"], state["task"]) == ("demo", "intro")
    state, _ = ac.advance(state, "continue")
    assert (state["screen"], state["task"]) == ("trial", "move") and TASKS["move"].interaction != "order"
    # three right answers each, different first exercises
    _, a = _replay({**dict.fromkeys(ac.ENTRY_TASKS, "correct"), "D2": "wrong"})
    _, b = _replay({**dict.fromkeys(ac.ENTRY_TASKS, "correct"), "D3": "wrong"})
    assert (a["route"], ac.ROUTES[a["route"]].trial) == ("pair_code", "tail")
    assert (b["route"], ac.ROUTES[b["route"]].trial) == ("trace", "walk")


def test_reasons_repeat_only_what_the_student_did():
    _, state = _replay({**dict.fromkeys(ac.ENTRY_TASKS, "correct"), "D2": "wrong"})
    why = ac.public_view(state)["recommendation"]["why"]
    assert why[0] == "You moved p one node forward along its arrow."
    assert why[1] == "After p = q, you said 5's arrow points to 2."      # their pick, by value
    assert not any("%" in w or "misconception" in w.lower() for w in why)
    _, unsure = _replay(dict.fromkeys(ac.ENTRY_TASKS, "unsure"))
    assert ac.public_view(unsure)["recommendation"]["why"][0].startswith("You weren't sure about these yet")


def test_stopping_early_suggests_a_basic_exercise_with_a_way_up():
    state = ac.advance(ac.start_state(), "begin")[0]
    state = ac.advance(state, "answer", "b")[0]
    state = ac.advance(state, "stop")[0]
    assert state["route"] == "basic" and not state["finished"]
    acts = {a["id"] for a in ac.public_view(state)["actions"]}
    assert "harder" in acts


def test_the_client_never_sees_an_answer_key():
    def screens():
        for outcomes in ALL[::97]:
            state = ac.advance(ac.start_state(), "begin")[0]
            while state["screen"] == "diagnostic":
                yield state
                state = ac.advance(state, "answer", _pick(state["task"], outcomes[state["task"]]))[0]
            yield state
            for act in ("example", "start", "harder", "easier"):
                if act in ac.allowed(state):
                    nxt = ac.advance(state, act)[0]
                    yield nxt
                    if nxt["screen"] == "demo":
                        yield ac.advance(nxt, "continue")[0]
    for state in screens():
        view = json.dumps(ac.public_view(state))
        assert '"answer"' not in view and '"correct"' not in view and '"hint"' not in view


def test_a_trial_is_judged_on_the_server_and_a_retry_is_not_a_first_try():
    _, state = _replay(dict.fromkeys(ac.ENTRY_TASKS, "correct"))
    assert ac.ROUTES[state["route"]].trial == "order"
    state, _ = ac.advance(state, "start")
    state, event = ac.advance(state, "answer", "start,walk,create,decoy")
    assert event["outcome"] == "wrong" and event["detail"]["first_try"]
    assert ac.public_view(state)["result"]["hint"]
    state, _ = ac.advance(state, "retry")
    state, event = ac.advance(state, "answer", "create,start,walk,link")    # another valid order
    assert event["outcome"] == "correct" and not event["detail"]["first_try"] and event["detail"]["attempt"] == 2


def test_moves_that_are_not_on_offer_are_refused():
    state = ac.start_state()
    with pytest.raises(ValueError):
        ac.advance(state, "answer", "b")          # no task on the start card
    state = ac.advance(state, "begin")[0]
    for action, choice in (("answer", "zzz"), ("answer", None), ("stop", "b"), ("harder", None)):
        with pytest.raises(ValueError):
            ac.advance(state, action, choice)


def test_a_stored_state_this_code_cannot_read_starts_over():
    assert ac.normalize({"v": 0})["screen"] == "start"
    assert ac.normalize({**ac.start_state(), "screen": "trial", "task": "gone"})["screen"] == "start"


# ── the routes ───────────────────────────────────────────────────────────────

@pytest.fixture()
def lab(db, monkeypatch):
    user = User(email="lab@example.com", username="lab", password_hash="x", xp=120)
    db.add(user)
    db.commit()
    db.add(Mastery(user_id=user.id, operation="insertAtTail", module_id="singly", attempts=4, passes=2,
                   consecutive_passes=1, type_unlocked=2, active_type_level=2, best_perfect_type=1))
    db.commit()
    monkeypatch.setattr(settings, "adaptive_lab_enabled", True)
    monkeypatch.setattr(settings, "study_enabled", False)
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    monkeypatch.setattr(settings, "adaptive_lab_teach", "on")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    client = TestClient(app)
    view = {"revision": 0}

    def move(action, choice=None, event_id=None, revision=None, expect=200):
        body = {"revision": view["revision"] if revision is None else revision,
                "event_id": event_id or str(uuid.uuid4()), "action": action, "choice": choice}
        r = client.post("/api/adaptive/act", json=body)
        assert r.status_code == expect, r.text
        if r.status_code == 200:
            view.clear()
            view.update(r.json())
        return r.json()

    yield SimpleNamespace(db=db, user=user, client=client, move=move, view=view)
    app.dependency_overrides.clear()


def _course_rows(db):
    """Every row of every table the lab does not own."""
    out = {}
    for table in Base.metadata.sorted_tables:
        if table.name.startswith("adaptive_"):
            continue
        out[table.name] = sorted(map(repr, db.execute(select(table)).all()))
    return out


def test_closed_by_default_and_during_a_study(lab, monkeypatch):
    monkeypatch.setattr(settings, "adaptive_lab_enabled", False)
    assert lab.client.get("/api/adaptive/status").json() == {"enabled": False}
    assert lab.client.get("/api/adaptive/current").status_code == 403
    monkeypatch.setattr(settings, "adaptive_lab_enabled", True)
    monkeypatch.setattr(settings, "study_enabled", True)
    assert lab.client.get("/api/adaptive/status").json() == {"enabled": False}
    lab.move("begin", expect=403)


def test_teacher_replay_is_read_only_and_matches_the_student(lab):
    preview = "/api/adaptive/admin/preview"
    live = f"/api/adaptive/admin/decisions/{lab.user.id}"
    assert lab.client.post(preview, json={}).status_code == 403
    assert lab.client.get(live).status_code == 403
    moves = [{"action": v[1:]} if v.startswith("/") else {"action": "answer", "choice": v}
             for v in ("/begin", "b", "c", "c", "b", "/start", "curr", "null", "d")]
    lab.user.is_admin = True
    assert lab.client.get(live).json() is None
    assert lab.client.post(preview, json={"moves": [{"action": "answer"}]}).status_code == 422
    demo = lab.client.post(preview, json={"moves": moves}).json()
    assert demo["teacher"]["recent"][0]["act"] == "DEMO"
    assert "curr" in demo["teacher"]["hypothesis"]
    assert lab.db.query(AdaptivePractice).count() == lab.db.query(AdaptiveEvent).count() == 0
    lab.user.is_admin = False
    for move in moves:
        result = lab.move(**move)
        assert not {"teacher", "decision", "hypothesis", "recent"} & result.keys()
    assert lab.view == demo["view"]
    lab.user.is_admin = True
    assert lab.client.get(live).json() == demo["teacher"]
    assert lab.db.query(AdaptiveEvent).count() == len(moves)


def test_teacher_cannot_watch_pilot_or_classroom_activity(lab, monkeypatch):
    lab.move("begin")
    lab.user.is_admin = True
    live = f"/api/adaptive/admin/decisions/{lab.user.id}"
    monkeypatch.setattr(settings, "study_enabled", True)
    assert lab.client.get(live).status_code == 403
    assert lab.client.post("/api/adaptive/admin/preview", json={}).status_code == 403
    monkeypatch.setattr(settings, "study_enabled", False)
    monkeypatch.setattr(settings, "adaptive_lab_pilot", True)
    assert lab.client.get(live).status_code == 403
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    lab.db.get(AdaptivePractice, lab.user.id).consented = False
    lab.db.commit()
    assert lab.client.get(live).status_code == 403


def test_skip_resume_and_changing_the_suggestion_never_change_old_progress(lab):
    before = _course_rows(lab.db)
    lab.move("skip")
    assert lab.view["screen"] == "start" and lab.view["skipped"]
    lab.move("begin")
    lab.move("answer", "b")                                  # D1
    # leave and come back: the same task, the same revision
    resumed = lab.client.get("/api/adaptive/current").json()
    assert resumed["task"]["key"] == "D2" and resumed["revision"] == lab.view["revision"]
    lab.move("answer", "c")                                  # D2 wrong
    lab.move("answer", "c")                                  # D3 right
    lab.move("answer", "b")                                  # D2a right
    assert lab.view["recommendation"]["key"] == "pair_code"
    lab.move("harder")
    assert lab.view["task"]["key"] == "order"
    lab.move("choose")
    lab.move("easier")
    assert lab.view["task"]["key"] == "pair"
    lab.move("answer", "a>b")
    assert lab.view["result"]["correct"] is True
    lab.move("choose")
    lab.move("redo")
    lab.move("restart")
    assert _course_rows(lab.db) == before                    # mastery, XP, attempts: untouched
    events = lab.db.query(AdaptiveEvent).order_by(AdaptiveEvent.id).all()
    assert [e.action for e in events][:3] == ["skip", "begin", "answer"]
    assert all(e.policy == ac.POLICY_VERSION for e in events)
    trial = next(e for e in events if e.task == "pair" and e.action == "answer")
    assert trial.outcome == "correct" and trial.detail["chosen"] == "easier" and trial.skill == "K2"


def test_a_resend_changes_nothing_and_a_stale_page_is_refused(lab):
    lab.move("begin")
    eid = str(uuid.uuid4())
    lab.move("answer", "b", event_id=eid)
    after = dict(lab.view)
    again = lab.move("answer", "b", event_id=eid, revision=after["revision"] - 1)   # the same move, resent
    assert again["task"]["key"] == "D2" and again["revision"] == after["revision"]
    assert lab.db.query(AdaptiveEvent).filter_by(event_id=eid).count() == 1
    lab.move("answer", "b", revision=after["revision"] - 1, expect=409)            # a new move from an old page
    lab.move("answer", "not-a-node", expect=422)
    lab.move("harder", expect=422)
    assert lab.db.get(AdaptivePractice, lab.user.id).revision == after["revision"]


def test_the_page_never_carries_an_answer(lab):
    lab.move("begin")
    view = lab.client.get("/api/adaptive/current").json()
    assert view["task"]["key"] == "D1" and view["progress"] == {"index": 1, "max": 4}
    assert "answer" not in view["task"] and {c["id"] for c in view["task"]["choices"]} == {"a", "b", "null", "unsure"}


# ── the lesson bank's answer keys, checked by running the code ───────────────
from app.services.adaptive_boards import board as run_board            # noqa: E402
from app.services.adaptive_lessons import TAIL, WALK                    # noqa: E402


def _next_of(b, node):
    return next(n["next"] for n in b["nodes"] if n["id"] == node)


@pytest.mark.parametrize("key,actual", [
    ("D1", lambda: run_board((8, 13), "p = head;", "p = p.next;")["pointers"]["p"]),
    ("D1a", lambda: _next_of(run_board((4, 7)), "a")),
    ("D2", lambda: _next_of(run_board((5, 9), "p = head;", "q = createNode(2);", "p = q;"), "a")),
    ("D2a", lambda: _next_of(run_board((4, 7), "p = head;", "p = NULL;"), "a")),
    ("D3", lambda: run_board((3, 6, 8), "p = head;", WALK)["pointers"]["p"]),
    ("D4", lambda: _next_of(run_board((4,), "n = createNode(1);", "head = n;", "n.next = head;"), "b")),
    ("move", lambda: run_board((6, 21, 38), "p = head.next;", "p = p.next;")["pointers"]["p"]),
    ("walk", lambda: run_board((15, 17, 26), "p = head;", WALK)["pointers"]["p"]),
])
def test_every_node_answer_is_what_the_code_does(key, actual):
    assert actual() == TASKS[key].answer


def test_the_option_answers_are_what_the_code_does():
    # D3a / guard: is p.next != NULL true where p stands?
    assert (_next_of(TASKS["D3a"].board, TASKS["D3a"].board["pointers"]["p"]) is not None) == (TASKS["D3a"].answer == "yes")
    assert (_next_of(TASKS["guard"].board, TASKS["guard"].board["pointers"]["p"]) is not None) == (TASKS["guard"].answer == "yes")
    # tail: only the answer makes the walk from head 16, 41, 65, 69
    for opt, _ in TASKS["tail"].options:
        b = run_board((16, 41, 65), *TAIL[:3], f"{opt} = newNode;")
        walk, at = [], b["pointers"]["head"]
        while at and len(walk) < 6:
            node = next(n for n in b["nodes"] if n["id"] == at)
            walk.append(node["value"])
            at = node["next"]
        assert (walk == [16, 41, 65, 69]) == (opt == TASKS["tail"].answer), opt
    # pair: drawing a>b is the only single arrow that walks 11 -> 32
    assert TASKS["pair"].score("a>b") and not TASKS["pair"].score("b>a") and not TASKS["pair"].score("a>null")


def test_find_names_the_first_line_after_which_nothing_holds_22():
    from app.services.adaptive_lessons import HEAD_BUG
    for k in range(1, len(HEAD_BUG) + 1):
        b = run_board((22, 40), *HEAD_BUG[:k])
        held = "a" in b["pointers"].values() or any(n["next"] == "a" for n in b["nodes"])
        if not held:
            assert TASKS["find"].answer == f"line{k}"
            return
    pytest.fail("22 is never lost")


def test_loop_bug_answer_stops_on_the_last_node():
    stops = {}
    for opt, cond in TASKS["loopBug"].options:
        b = run_board((5, 9, 12), "p = head;", f"while ({cond}) p = p.next;") if opt != "after" else None
        stops[opt] = b and b["pointers"]["p"]
    assert stops["next"] == "c" and stops["same"] is None and TASKS["loopBug"].answer == "next"


# ══ P2: the teaching loop on the shared scenario, then the transfer ══════════
# Section 13's acceptance: "尾插选 curr，依次测试 69、先 NULL 后 69、两次 NULL →
# 依次触发创建演示、移动演示、直接重试。每条路径最多两问"; exiting is allowed, a
# refusal ends the automatic pop-ups, an assisted success is not independent; a
# resend after the task changed counts nothing twice and never switches back;
# no teaching move during the study (the lab is closed then, tested above).
import random                                                            # noqa: E402

from app.services.adaptive_lessons import CUT, MOVE, HEAD_MOVE, TAIL_READY   # noqa: E402


def _at_scenario():
    """pair_code: D1 right, D2 wrong, D3 right, D2a right -> the trial is the scenario."""
    state = ac.advance(ac.start_state(), "begin")[0]
    for choice in ("b", "c", "c", "b"):
        state = ac.advance(state, "answer", choice)[0]
    assert state["route"] == "pair_code"
    state = ac.advance(state, "start")[0]
    assert (state["screen"], state["task"]) == ("trial", ac.SCENARIO)
    return state


def _play(state, *moves):
    events = []
    for m in moves:
        action, choice = m if isinstance(m, tuple) else (m, None)
        state, event = ac.advance(state, action, choice)
        events.append(event)
    return state, events


@pytest.mark.parametrize("predictions,lands_on,asked,hypothesis", [
    (["d"], ("demo", "createDemo"), 1, "create"),           # 69 after creating: creation links
    (["null", "d"], ("demo", "moveDemo"), 2, "move"),       # NULL, then 69: moving curr links
    (["null", "null"], ("trial", "tail"), 2, "slip"),       # both right: straight back, no help
    (["unsure"], ("aside", "oneNode"), 1, None),            # not sure: a smaller list first
])
def test_a_wrong_curr_starts_the_two_question_episode(predictions, lands_on, asked, hypothesis):
    state, events = _play(_at_scenario(), ("answer", "curr"), *[("answer", p) for p in predictions])
    ep = state["trial"]
    assert (state["screen"], state["task"]) == lands_on
    assert ep["asked"] == asked <= ac.MAX_ASKED and ep["hypothesis"] == hypothesis
    assert ep["errors"] == 1                                  # a prediction is not a mistake on line 4
    assert events[0]["outcome"] == "wrong" and events[0]["decision"]["rule"] == "teach.ask_q1"
    assert events[0]["decision"]["act"] == "ASK" and events[0]["decision"]["basis"]["task"] == "Q1"
    assert [e["task"] for e in events[1:]] == ["Q1", "Q2"][:len(predictions)]
    assert all(e["detail"]["phase"] == "probe" for e in events[1:])
    if lands_on == ("trial", "tail"):
        assert not ep["helped"] and ac.public_view(state)["earlier"] == ["curr"]


def test_never_more_than_two_questions_per_episode():
    # the slip path used both questions: `curr` again shows what the line does, no third question
    state, _ = _play(_at_scenario(), ("answer", "curr"), ("answer", "null"), ("answer", "null"), ("answer", "curr"))
    assert (state["screen"], state["task"]) == ("demo", "moveDemo") and state["trial"]["asked"] == 2
    # a random student, many times over: the probe screen is entered at most twice per episode
    rng = random.Random(7)
    for _ in range(400):
        state, probes = _at_scenario(), 0
        for _ in range(30):
            acts = sorted(ac.allowed(state) - {"restart", "choose", "next"})
            if not acts or state["screen"] not in ("trial", "probe", "aside", "demo", "result"):
                break
            action = rng.choice(acts)
            choice = rng.choice([c["id"] for c in TASKS[state["task"]].choices()]) if action == "answer" else None
            if action == "answer" and TASKS[state["task"]].interaction == "link":
                ids = [c["id"] for c in TASKS[state["task"]].choices()]
                choice = f"{rng.choice([i for i in ids if i != 'null'])}>{rng.choice(ids)}"
            state, _ = ac.advance(state, action, choice)
            probes += state["screen"] == "probe"      # every move off a question leaves the probe screen
            if state.get("trial") and state["trial"]["task"] == ac.SCENARIO:
                assert state["trial"]["asked"] <= ac.MAX_ASKED
        assert probes <= ac.MAX_ASKED


def test_a_wrong_head_shows_what_moving_head_does_then_back_to_their_own_blank():
    state, events = _play(_at_scenario(), ("answer", "head"))
    assert (state["screen"], state["task"]) == ("demo", "headMoveDemo")
    assert ac.public_view(state)["message"].startswith("Not quite.")
    state, _ = _play(state, "continue")
    assert (state["screen"], state["task"]) == ("aside", "repair")       # change the arrow on the diagram
    state, _ = _play(state, ("answer", "b>d"))                            # 65 lost: not yet, same board
    assert (state["screen"], state["task"]) == ("aside", "repair") and "Not yet" in ac.public_view(state)["message"]
    state, _ = _play(state, ("answer", "c>d"))
    view = ac.public_view(state)
    assert (state["screen"], state["task"]) == ("trial", "tail") and view["earlier"] == ["head"]
    assert "write that change" in view["message"]
    state, events = _play(state, ("answer", "curr.next"))
    assert events[-1]["outcome"] == "correct" and events[-1]["detail"]["how"] == ac.ASSISTED
    assert state["finished_tasks"]["tail"] == ac.ASSISTED                # help is recorded: never "on your own"


def test_how_the_scenario_went_is_recorded_honestly():
    state, _ = _play(_at_scenario(), ("answer", "curr.next"))
    assert state["finished_tasks"]["tail"] == ac.INDEPENDENT
    state, _ = _play(_at_scenario(), ("answer", "curr"), ("answer", "null"), ("answer", "null"), ("answer", "curr.next"))
    assert state["finished_tasks"]["tail"] == ac.CORRECTED                # two questions, no demo: their own fix
    state, _ = _play(_at_scenario(), ("answer", "curr"), ("answer", "d"), "continue", ("answer", "c>d"),
                     ("answer", "curr.next"))
    assert state["finished_tasks"]["tail"] == ac.ASSISTED
    # coming back to an exercise they left is never a first try
    state, _ = _play(_at_scenario(), ("answer", "curr"), "decline", ("answer", "curr"), "choose", "start",
                     ("answer", "curr.next"))
    assert state["finished_tasks"]["tail"] == ac.CORRECTED


def test_declining_ends_the_automatic_help_until_they_ask():
    state, events = _play(_at_scenario(), ("answer", "curr"), "decline")
    assert (state["screen"], state["task"]) == ("trial", "tail") and state["trial"]["declined"]
    assert events[-1]["detail"]["declined"]
    state, events = _play(state, ("answer", "curr"))
    assert state["screen"] == "result" and events[-1]["decision"]["rule"] == "teach.declined"   # no question pops up
    assert ac.public_view(state)["result"]["hint"] is None and not events[-1]["shown"]["hint"]
    assert {a["id"] for a in ac.public_view(state)["actions"]} >= {"retry", "help", "next", "choose"}
    state, _ = _play(state, "help")                                       # asked: one step, for their last pick
    assert (state["screen"], state["task"]) == ("demo", "moveDemo") and not state["trial"]["declined"]
    # a demo or a question can be declined too, and help on an untouched blank shows creation
    state, _ = _play(_at_scenario(), "help")
    assert state["task"] == "createDemo" and "decline" in ac.allowed(state)
    state, events = _play(state, "decline")
    assert (state["screen"], state["task"]) == ("trial", "tail")
    assert events[-1]["task"] == "createDemo" and events[-1]["detail"]["declined"]


def test_help_survives_reselect_and_new_plan():
    state, _ = _play(_at_scenario(), "help", "continue", ("answer", "c>d"), "choose")
    for route in (["start"], ["redo", *(("answer", p) for p in ("b", "c", "c", "b")), "start"]):
        done, events = _play(state, *route, ("answer", "curr.next"))
        assert done["finished_tasks"]["tail"] == ac.ASSISTED
        assert events[-1]["detail"]["helped_before"] and not events[-1]["detail"]["first_try"]
    first, events = _play(_at_scenario(), ("answer", "head"))
    assert not events[-1]["detail"]["helped_before"]
    _, events = _play(first, "continue", ("answer", "c>d"), ("answer", "curr.next"))
    assert events[-1]["detail"]["helped_before"]


def test_head_insertion_reports_both_locating_and_fixing_in_sequence():
    state, _ = _play(ac.start_state(), "begin", *(("answer", p) for p in ("b", "b", "c", "null")),
                     "start", ("answer", "line2"), "next", ("answer", "preserve"), "next",
                     ("answer", "curr.next"), "next", ("answer", "b>null"), "next")
    assert [item["task"] for item in ac.public_view(state)["summary"]] == ["find", "fix", "tail", "unlink"]


def test_wrong_again_after_help_names_the_arrow_then_shows_the_program():
    state, _ = _play(_at_scenario(), ("answer", "head"), "continue", ("answer", "c>d"), ("answer", "curr"))
    assert (state["screen"], state["task"]) == ("aside", "edgeName")
    state, _ = _play(state, ("answer", "curr.next"))
    assert (state["screen"], state["task"]) == ("trial", "tail")
    state, _ = _play(state, ("answer", "head"))
    assert (state["screen"], state["task"]) == ("demo", "linked")
    state, _ = _play(state, "continue", ("answer", "curr"))
    assert state["screen"] == "result" and state["trial"]["asked"] == 0   # the head path asked nothing
    # stuck on the diagram twice: the finished program, then back to the blank
    state, _ = _play(_at_scenario(), ("answer", "curr"), ("answer", "d"), "continue", ("answer", "a>d"), ("answer", "b>d"))
    assert (state["screen"], state["task"]) == ("demo", "linked")
    assert (_play(state, "continue")[0]["screen"]) == "trial"


ROUTE_PATHS = {
    "read": ["move", "pair", "tail", "unlink"],
    "move": ["move", "pair", "tail", "unlink"],
    "basic": ["move", "pair", "tail", "unlink"],
    "two_node": ["pair", "tail", "unlink"],
    "pair_code": ["tail", "unlink"],
    "guard": ["guard", "walk", "tail", "unlink"],
    "trace": ["walk", "loopBug", "tail", "unlink"],
    "head_bug": ["find", "fix", "tail", "unlink"],
    "challenge": ["order", "unlink"],          # a whole tail insertion on their own: the scenario is not needed
}
RIGHT_ANSWER = {**{k: TASKS[k].answer for k in TASKS}, "order": "start,walk,create,link"}


@pytest.mark.parametrize("key", sorted(ROUTE_PATHS))
def test_every_route_leads_to_the_scenario_and_then_the_transfer(key):
    state = {**ac.start_state(), "screen": "recommend", "route": key, "finished": key != "basic"}
    state, _ = ac.advance(state, "start")
    if state["screen"] == "demo":                      # read: the example first
        state, _ = ac.advance(state, "continue")
    seen = []
    while state["screen"] == "trial":
        seen.append(state["task"])
        state, _ = ac.advance(state, "answer", RIGHT_ANSWER[state["task"]])
        assert state["screen"] == "result"
        state, _ = ac.advance(state, "next")
    assert seen == ROUTE_PATHS[key] and state["screen"] == "done"
    assert ac.public_view(state)["actions"] == [{"id": "restart", "label": "Start over"}]


def test_the_transfer_has_no_hints_and_a_miss_is_rechecked_on_a_new_list():
    state, _ = _play(_at_scenario(), ("answer", "curr.next"), "next")
    assert (state["screen"], state["task"]) == ("trial", "unlink")
    assert "help" not in ac.allowed(state)
    state, events = _play(state, ("answer", "c>null"))                    # the cut one node too late
    assert events[-1]["outcome"] == "wrong"
    assert (state["screen"], state["task"]) == ("demo", "cutDemo") and "decline" not in ac.allowed(state)
    state, _ = _play(state, "continue")
    assert (state["screen"], state["task"]) == ("trial", "unlink2")
    assert ac.public_view(state)["message"] == ac.SAY["recheck"]
    state, _ = _play(state, ("answer", "c>null"))                         # the second 65 is not the first
    view = ac.public_view(state)
    assert view["result"]["hint"] is None and {a["id"] for a in view["actions"]} == {"retry", "next", "choose"}
    state, _ = _play(state, "retry", ("answer", "b>null"), "next")
    assert state["screen"] == "done"
    lines = {s["task"]: s for s in ac.public_view(state)["summary"]}
    assert lines["tail"]["how"] == ac.INDEPENDENT and lines["unlink"]["how"] == ac.AFTER_EXAMPLE
    assert lines["unlink"]["kind"] == "transfer" and lines["tail"]["kind"] == "practice"


def test_the_summary_keeps_help_and_independence_apart():
    state, _ = _play(_at_scenario(), ("answer", "head"), "continue", ("answer", "c>d"), ("answer", "curr.next"),
                     "next", ("answer", "b>null"), "next")
    lines = {s["task"]: s["how"] for s in ac.public_view(state)["summary"]}
    assert lines == {"tail": ac.ASSISTED, "unlink": ac.INDEPENDENT}
    texts = " ".join(s["text"] for s in ac.public_view(state)["summary"])
    assert "%" not in texts and "score" not in texts.lower()


def test_two_nodes_with_one_value_are_told_apart_by_their_id():
    t = TASKS["unlink2"]
    labels = {c["id"]: c["label"] for c in t.choices()}
    assert labels == {"a": "30", "b": "65 (B)", "c": "65 (C)", "null": "NULL"}
    assert t.score("b>null") and not t.score("c>null")


def test_moving_creation_before_the_walk_is_a_valid_order():
    order = TASKS["order"]
    assert order.score("create,start,walk,link") and order.score("start,create,walk,link")
    assert not order.score("start,walk,link,create") and not order.score("start,walk,decoy,link")


def test_the_p2_views_never_carry_an_answer():
    paths = [[("answer", "curr")], [("answer", "curr"), ("answer", "null")], [("answer", "head")],
             [("answer", "head"), "continue"], [("answer", "curr"), ("answer", "unsure")],
             [("answer", "head"), "continue", ("answer", "c>d"), ("answer", "curr")]]
    for path in paths:
        state, _ = _play(_at_scenario(), *path)
        view = ac.public_view(state)
        assert "answer" not in view.get("task", {})
        assert "curr.next" not in (view.get("message") or "")
    # Q1 / Q2 hide the very arrow they ask about
    assert next(n for n in TASKS["Q1"].board["nodes"] if n["id"] == "c")["next"] == "?"
    assert next(n for n in TASKS["Q2"].board["nodes"] if n["id"] == "c")["next"] == "?"


# the P2 answer keys and captions, checked by running the code

def _walk(b, limit=8, ids=False):
    """The values a walk from head visits (ids=True: which nodes, so two 65s differ)."""
    out, at = [], b["pointers"]["head"]
    while at and at != "?" and len(out) < limit:
        node = next(n for n in b["nodes"] if n["id"] == at)
        out.append(node["id"] if ids else node["value"])
        at = node["next"]
    return out


def _with_link(b, choice):
    src, _, dst = choice.partition(">")
    nodes = [{**n, "next": (None if dst == "null" else dst) if n["id"] == src else n["next"]} for n in b["nodes"]]
    return {**b, "nodes": nodes}


def _links(t):
    ids = [c["id"] for c in t.choices()]
    return [f"{s}>{d}" for s in ids if s != "null" for d in ids]


def test_the_p2_answer_keys_are_what_the_code_does():
    vals = (16, 41, 65)
    # Verify the actual, fresh probe program and the masked edge.
    for name in ("Q1", "Q2"):
        probe = TASKS[name]
        assert not set(vals + (69,)).intersection(n["value"] for n in probe.board["nodes"])
        assert _next_of(run_board((9, 17, 26), *probe.code), "c") is None and probe.answer == "null"
        assert run_board((9, 17, 26), *probe.code[:3], mask="c") == probe.board
    # repair: of every single arrow, only the one the right line draws walks 16, 41, 65, 69
    goal = _walk(run_board(vals, *TAIL))
    assert goal == [16, 41, 65, 69]
    fits = [c for c in _links(TASKS["repair"]) if _walk(_with_link(TAIL_READY, c)) == goal]
    assert fits == [TASKS["repair"].answer] == ["c>d"]
    # oneNode: the only arrow that lets the walk reach 69
    one = TASKS["oneNode"]
    done = run_board((65,), "curr = head;", "newNode = createNode(69);", "curr.next = newNode;")
    assert [c for c in _links(one) if _walk(_with_link(one.board, c)) == _walk(done)] == [one.answer]
    # edgeName: the line that names that arrow is the only one that makes the walk
    for opt, _ in TASKS["edgeName"].options:
        assert (_walk(run_board(vals, *TAIL[:3], f"{opt} = newNode;")) == goal) == (opt == TASKS["edgeName"].answer)
    # unlink / unlink2: the arrow the next line of removeAtTail changes, and only that one.
    # Compared by node, not by value: on 30 -> 65 -> 65, a>c also READS "30, 65" but
    # keeps the 65 that temp holds and drops the other one.
    for key, values in (("unlink", (12, 28, 43)), ("unlink2", (30, 65, 65))):
        t, after = TASKS[key], run_board(values, *CUT)
        assert t.board == run_board(values, *CUT[:3])
        fits = [c for c in _links(t) if _walk(_with_link(t.board, c), ids=True) == _walk(after, ids=True)]
        assert fits == [t.answer] and after["pointers"]["temp"] == "c"
    assert _walk(_with_link(TASKS["unlink2"].board, "a>c")) == [30, 65] and not TASKS["unlink2"].score("a>c")


def test_the_p2_demo_captions_say_what_the_code_does():
    vals = (16, 41, 65)
    create = run_board(vals, *TAIL[:3])
    assert create["pointers"]["newNode"] == "d" and _next_of(create, "c") is None               # createDemo
    move = run_board(vals, *TAIL[:3], MOVE)
    assert move["pointers"]["curr"] == "d" and _next_of(move, "c") is None                      # moveDemo
    head = run_board(vals, *TAIL[:3], HEAD_MOVE)
    assert head["pointers"]["head"] == "d" and 16 not in _walk(head)                            # headMoveDemo
    assert _next_of(run_board(vals, *TAIL), "c") == "d"                                         # linked
    cut = run_board((8, 17), *CUT)
    assert _next_of(cut, "a") is None and cut["pointers"]["temp"] == "b"                        # cutDemo
    for key in ("createDemo", "moveDemo", "headMoveDemo", "linked", "cutDemo"):
        assert TASKS[key].phase == "demo" and TASKS[key].before


# the routes: a resend after the task changed, a stale page, the course untouched

def test_a_resent_wrong_pick_after_the_question_appeared_counts_once_and_never_switches_back(lab):
    before = _course_rows(lab.db)
    lab.move("begin")
    for choice in ("b", "c", "c", "b"):
        lab.move("answer", choice)
    lab.move("start")
    assert lab.view["task"]["key"] == "tail"
    eid, rev = str(uuid.uuid4()), lab.view["revision"]
    lab.move("answer", "curr", event_id=eid)
    assert lab.view["screen"] == "probe" and lab.view["task"]["key"] == "Q1"
    again = lab.move("answer", "curr", event_id=eid, revision=rev)        # the same submit, resent late
    assert again["task"]["key"] == "Q1" and again["revision"] == lab.view["revision"]
    lab.move("answer", "head", revision=rev, expect=409)                  # a new pick from the old page
    state = lab.db.get(AdaptivePractice, lab.user.id).state
    assert state["task"] == "Q1" and state["trial"]["errors"] == 1 and state["trial"]["picks"] == ["curr"]
    lab.move("answer", "null")                                            # Q1
    lab.move("answer", "d")                                               # Q2 -> what moving curr does
    assert lab.view["screen"] == "demo" and lab.view["task"]["key"] == "moveDemo"
    lab.move("continue")
    lab.move("answer", "c>d")
    lab.move("answer", "curr.next")
    lab.move("next")
    lab.move("answer", "b>null")
    lab.move("next")
    assert lab.view["screen"] == "done"
    assert {s["task"]: s["how"] for s in lab.view["summary"]} == {"tail": "assisted", "unlink": "independent"}
    assert _course_rows(lab.db) == before                                 # no mastery, no attempts, no XP
    events = lab.db.query(AdaptiveEvent).order_by(AdaptiveEvent.id).all()
    assert sum(e.task == "tail" and e.outcome == "wrong" for e in events) == 1
    probe = [e for e in events if e.task in ("Q1", "Q2")]
    assert [e.detail["phase"] for e in probe] == ["probe", "probe"] and probe[-1].detail["hypothesis"] == "move"
    from app.services.adaptive_research import BANK
    assert all(e.policy == ac.POLICY_VERSION and e.bank == BANK for e in events)


def test_next_names_where_it_leads_not_the_exercise_on_screen():
    state, _ = _play(_at_scenario(), ("answer", "curr"), "decline", ("answer", "curr"))
    view = ac.public_view(state)
    nxt = next(a for a in view["actions"] if a["id"] == "next")
    assert view["next"]["key"] == "unlink" and nxt["label"].endswith(TASKS["unlink"].title)
    state, _ = ac.advance(state, "next")
    assert state["task"] == "unlink" and state["finished_tasks"]["tail"] == ac.SKIPPED

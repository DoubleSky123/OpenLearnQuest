"""TA6.6 Phase D: the open learning map (learning_path.py, course.opening, TUTOR_AGENT_MAP=open),
through the real routes.

What has to hold: a fresh account opens any of the five units, in both groups, and gets a
question of that unit graded, after a skip too. A unit chosen after the questions is bound to
their run once. Looking at the map writes nothing. Work under way is never closed without
asking, and the answer closes that one run. What is not a unit is refused. Competitive mode, the
old game and the course's own order keep their locks. Group A and a switched-off model make no
call. Switched back, a lesson that the map had opened goes on.

Synthetic learners, an in-memory database, a fake model (Group B's planner) or one that must not
be called at all. So nothing here says that an open map helps anyone, what a real model would
write, or what two requests at the same moment do on two connections (teaching_pg_check.py).
"""
import base64
import itertools
import json
import uuid
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import Settings, settings
from app.models import Base, GameSession, Mastery, Mistake, QuestionAttempt, User
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from app.services import curriculum
from app.services import game_master as gm
from app.services.teaching import course, decisions, learning_path, placement_report, receipts, runtime
from app.services.teaching import orchestrator as orch

from placement_walk import agree, ask, attempts as placements, choose, facts, key, one, place, run_of, walk
from test_teaching_events import _inst, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson import attempts, lesson, mastery
from test_teaching_planner import move, tutor  # noqa: F401  (tutor is a fixture: the fake model)
from test_teaching_withdrawn import shown, withdraw

GROUPS = ("rule", "agent_memory")                    # Group A, Group B
UNITS = {u.id: u for u in curriculum.UNITS}
FIRST_LOCKED = [True, False, False, False, False]    # what the course says to an account that has done nothing


@pytest.fixture(autouse=True)
def _ta66(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    monkeypatch.setattr(settings, "tutor_agent_map", "open")


def the_map(s, expect=200, tz=0):
    r = s.client.get(f"/api/teaching/me/path?tz={tz}")
    assert r.status_code == expect, r.text
    return r.json()


def profile(s):
    r = s.client.get("/api/teaching/me/placement")
    assert r.status_code == 200, r.text
    return r.json()


def opened(page):
    """A page with its receipt opened: what it holds, without when it was read."""
    if "receipt" not in page:
        return page
    body = page["receipt"].split(".")[1]
    return {**page, "receipt": json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["says"]}


def card(s, unit):
    return next(c for c in the_map(s)["units"] if c["id"] == unit)


def press(s, op):
    """A unit opened from the map as its page does it: with the receipt that came with that page."""
    return choose(s, op, receipt=the_map(s)["receipt"])


def kept_map(s, kind="run_started"):
    """What the last lesson's record keeps of the map it was opened from."""
    return facts(s, kind)[-1].payload["map"]


def the_whole_database(db):
    """Every row of every table: what a page that only looks must leave as it was."""
    db.flush()
    return {t.name: sorted(map(repr, db.execute(select(t)).all())) for t in Base.metadata.sorted_tables}


def solve(s, wrong_first=False):
    """The question on screen, to its end, in either group."""
    if wrong_first:
        move(s, "submit", answer(s, right=False))
    while s.view["screen"] == "task":
        move(s, "submit", answer(s))


def next_question(s):
    if "stay" in s.view["actions"]:
        move(s, "stay")
    if s.view["screen"] == "result":
        move(s, "next")


def as_group(monkeypatch, group):
    monkeypatch.setattr(settings, "tutor_agent_policy", group)


def unlocked(s):
    """The course's own word on the units, as Competitive mode and the old page read it."""
    return [u["unlocked"] for u in s.client.get("/api/gm/mastery?module_id=singly").json()["units"]]


def done_with(s, *ops, user=None, level=3):
    """These operations as the course records them after a clean ordering pass."""
    for op in ops:
        s.db.add(Mastery(user_id=(user or s.current["user"]).id, module_id="singly", operation=op, attempts=3, passes=3,
                         type_unlocked=3, active_type_level=3, best_perfect_type=level, last_seen=datetime(2026, 1, 1)))
    s.db.commit()


# ── any unit, for anyone, in both groups ───────────────────────────────────────

@pytest.mark.parametrize("unit", list(UNITS))
@pytest.mark.parametrize("group", GROUPS)
def test_a_fresh_account_opens_any_unit_and_a_question_of_it_is_graded(tutor, monkeypatch, group, unit):
    as_group(monkeypatch, group)
    page = the_map(tutor)
    assert [c["available"] for c in page["units"]] == [True] * 5 and page["suggestion"] is None
    assert choose(tutor, card(tutor, unit)["open"]["operation"]) is None          # nothing under way: nothing is asked
    run = run_of(tutor)
    assert (run.assigned_policy, run.objective) == (group, f"lesson:{unit}")
    assert run.focus == {"operation": UNITS[unit].ops[0], "unit": unit, "access": "open", "map": "map1"}
    assert tutor.view["lesson"]["unit"]["number"] == list(UNITS).index(unit) + 1
    move(tutor, "start")
    inst = _inst(tutor)
    op = inst.private_grading["operation"]
    assert tutor.view["screen"] == "task" and inst.purpose == "practice" and op in UNITS[unit].ops
    assert attempts(tutor.db) == []                                               # not before it closes
    solve(tutor, wrong_first=True)
    (row,) = attempts(tutor.db, tutor.alice.id)
    assert (row.operation, row.passed, row.question_id, row.purpose) == (op, True, inst.id, "practice")
    assert row.error_count == 1 and row.session_id == run.course_session_id
    m = mastery(tutor.db, tutor.alice.id, op)
    assert (m.attempts, m.passes, m.best_perfect_type) == (1, 1, 0)
    assert tutor.db.execute(select(Mistake)).scalars().one().question_id == inst.id
    assert unlocked(tutor) == FIRST_LOCKED                                        # the course itself opened nothing
    assert (len(tutor.fake.calls) > 0) == (group == "agent_memory")               # Group A never asks the model


@pytest.mark.parametrize("group", GROUPS)
def test_after_a_skip_unit_5_is_one_press_away(tutor, monkeypatch, group):
    as_group(monkeypatch, group)
    place(tutor)
    tutor.act("skip")
    run_id = tutor.view["run_id"]
    assert "All five are open" in tutor.view["teacher_turn"]["text"]              # neutral: no unit comes first
    page = the_map(tutor)
    assert (page["mira"]["kind"], page["suggestion"], page["report"]) == ("explore", None, None)
    assert page["placement"] == {"state": "again", "label": "Find my starting point"}      # still there, never required
    assert choose(tutor, "sortList") is None
    assert tutor.view["run_id"] == run_id and run_of(tutor).focus["unit"] == "compose"      # the same run goes on
    move(tutor, "start")
    assert _inst(tutor).private_grading["operation"] == "sortList"
    solve(tutor)
    (row,) = attempts(tutor.db, tutor.alice.id)
    assert (row.operation, row.passed, row.error_count) == ("sortList", True, 0)
    assert card(tutor, "compose")["progress"]["state"] == "started"
    assert (len(tutor.fake.calls) > 0) == (group == "agent_memory")


@pytest.mark.parametrize("group", GROUPS)
def test_from_the_questions_through_the_profile_and_the_map_to_a_graded_exercise(tutor, monkeypatch, group):
    as_group(monkeypatch, group)
    assert the_map(tutor)["mira"]["kind"] == "first_visit"
    place(tutor)
    asked = walk(tutor, {"D2": "wrong"})
    run_id = tutor.view["run_id"]
    page = profile(tutor)
    assert [i["name"] for i in page["groups"][2]["items"]] == ["Moving a pointer or changing an arrow"]       # worth checking
    assert page["primary"]["do"] == "map"
    plan = the_map(tutor)
    assert plan["suggestion"] == page["suggestion"] and plan["suggestion"]["unit"] == "front"
    assert [c["id"] for c in plan["units"] if c["suggested"]] == ["front"]
    assert all(c["available"] for c in plan["units"]) and not any(c["verified"]["count"] for c in plan["units"])
    first = plan["mira"]["moves"][0]
    assert first == {"do": "lesson", "operation": "insertAtHead", "label": "Start Unit 1"}
    assert len(tutor.fake.calls) == 0                                             # no model spoke on any of this
    count = lambda model: len(tutor.db.execute(select(model)).scalars().all())    # noqa: E731
    assert (count(GameSession), count(TeachingInstance), count(QuestionAttempt)) == (0, len(asked), 0)
    choose(tutor, first["operation"], receipt=plan["receipt"])
    run = run_of(tutor)
    assert run.id == run_id and count(TeachingRun) == count(GameSession) == 1
    (chosen,) = facts(tutor, "unit_chosen")
    said = {"source": "placement", "report": "rp1", "attempt": page["attempt"], "unit": "front", "operation": "insertAtHead",
            "reason_code": "mixed"}
    kept = dict(chosen.payload["map"])
    assert set(kept.pop("issued")) == {"receipt", "as_of_seq", "at"}
    assert kept == {"version": "map1", "path": "path2", "access": "open", "open": list(UNITS), "shown": "same",
                    "receipt": "verified", "suggested": said, "mira": "suggested", "followed": True, "now": said}
    assert chosen.payload["policy_version"] == decisions.POLICY_VERSION
    move(tutor, "start")
    solve(tutor)
    (row,) = attempts(tutor.db, tutor.alice.id)
    assert row.operation in UNITS["front"].ops and row.passed
    assert (len(tutor.fake.calls) > 0) == (group == "agent_memory")


def test_in_an_open_lesson_every_question_is_of_its_unit(tutor, monkeypatch):
    """Group A by the game's own rules, Group B from the cards it is given: opening a unit out of
    order brings no question from a unit the learner did not choose."""
    for group in GROUPS:
        as_group(monkeypatch, group)
        user = User(email=f"{group}@example.com", username=group, password_hash="x", xp=0)
        tutor.db.add(user)
        tutor.db.commit()
        tutor.current["user"], tutor.view = user, {}
        choose(tutor, "detectCycle")
        move(tutor, "start")
        seen = []
        for _ in range(5):
            seen.append(_inst(tutor).private_grading["operation"])
            solve(tutor)
            next_question(tutor)
        assert set(seen) == set(UNITS["two_pointers"].ops), (group, seen)
    offered = [c for d in tutor.db.execute(select(TeachingDecision)).scalars() if d.kind == "between"
               for c in (decisions.full_input(d) or {}).get("candidates") or []]
    assert offered and {c["operation"] for c in offered} <= set(UNITS["two_pointers"].ops)


@pytest.mark.parametrize("picks, helped", [({"P04": "wrong"}, False), ({"D1": "unsure", "D1a": "wrong"}, False), ({}, True)])
def test_every_group_sees_the_same_map(tutor, monkeypatch, picks, helped):
    """Before the questions, after them, and once a lesson in the suggested unit has one question
    done. Which of the unit's operations that lesson took is each group's own."""
    pages = []
    for group in ("rule", "agent", "agent_memory"):
        as_group(monkeypatch, group)
        user = User(email=f"{group}@example.com", username=group, password_hash="x", xp=0)
        tutor.db.add(user)
        tutor.db.commit()
        tutor.current["user"], tutor.view = user, {}
        first = opened(the_map(tutor))
        place(tutor)
        if helped:
            tutor.act("help")
            tutor.act("continue")
        walk(tutor, picks)
        said = [first, opened(the_map(tutor)), opened(profile(tutor))]
        assert run_of(tutor).assigned_policy == group
        press(tutor, said[1]["suggestion"]["operation"])
        move(tutor, "start")
        solve(tutor)
        later = the_map(tutor)
        said.append({**{k: later[k] for k in ("access", "placement", "suggestion", "report")}, "profile": opened(profile(tutor)),
                     "units": [{k: u[k] for k in ("id", "available", "suggested", "under_way", "verified")} for u in later["units"]]})
        text = json.dumps(said)
        pages.append(text.replace(placements(tutor)[-1]["id"], "ATTEMPT"))
        assert later["suggestion"] is None and not any(w in text for w in ("agent", "policy", "Group", '"rule'))
    pages = [json.loads(p) for p in pages]
    for p in pages:
        for one_page in p[:2]:
            one_page.pop("as_of_seq")
    assert pages[0] == pages[1] == pages[2]


# ── four things that never stand for each other ────────────────────────────────

def _here(**kw):
    titles = {op: x["title"] for op, x in gm.OP_META.items()}
    mmap = curriculum.MasteryMap(kw.pop("mastery", {}))
    access = kw.pop("access", course.OPEN)
    mmap.open_units = access == course.OPEN
    return learning_path.Here(access=access, mastery=mmap, titles=titles, **kw)


def _found(picks):
    from test_teaching_placement_engine import walk as answers
    from test_teaching_placement_report import ended
    return placement_report.found([ended(*answers(picks))])


DONE = {"attempts": 3, "best_perfect_type": 3, "last_seen": datetime(2026, 1, 1)}


def _marks(page):
    return {u["id"]: {"available": u["available"], "suggested": u["suggested"], "progress": u["progress"]["state"],
                      "verified": u["verified"]["count"]} for u in page["units"]}


def test_available_suggested_checked_and_done_move_one_at_a_time():
    plain = _marks(learning_path.page(_here()))
    assert all(m == {"available": True, "suggested": False, "progress": "new", "verified": 0} for m in plain.values())

    def only(changed, **kw):
        """What is different from the plain map when this one thing is."""
        got = _marks(learning_path.page(_here(**kw)))
        diff = {(u, k): v for u, m in got.items() for k, v in m.items() if v != plain[u][k]}
        assert set(diff) == set(changed), diff
        return diff
    assert only([("walk", "suggested")], found=_found({"P04": "wrong", "P03": "wrong", "D3": "wrong"}))
    assert only([("front", "verified"), ("two_pointers", "verified")], verified=frozenset({"insertAtHead", "detectCycle"}))
    assert only([("front", "progress")], mastery={op: DONE for op in UNITS["front"].ops})
    assert only([(u, "available") for u in list(UNITS)[1:]], access=course.ORDERED)
    # every operation checked is still no finished unit, and a finished unit is not checked
    page = learning_path.page(_here(verified=frozenset(curriculum.ALL_UNIT_OPS)))
    assert page["totals"]["units_done"] == 0 and {u["progress"]["state"] for u in page["units"]} == {"new"}
    page = learning_path.page(_here(mastery={op: DONE for op in curriculum.ALL_UNIT_OPS}))
    assert page["totals"]["units_done"] == 5 and not any(u["verified"]["count"] for u in page["units"])


def test_a_suggestion_ends_with_practice_in_that_unit_and_with_nothing_else(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    assert the_map(agent)["suggestion"]["unit"] == "front"
    # another unit is a choice: it stays suggested, and Mira meets them where they are
    press(agent, "deleteEntireList")
    assert kept_map(agent, "unit_chosen")["followed"] is False
    agent.act("start")
    solve(agent)
    page = the_map(agent)
    assert page["suggestion"]["unit"] == "front" and page["mira"]["kind"] == "continue_lesson"
    # opened, but the only question skipped: nothing was practised there
    press(agent, "insertAtHead")
    assert kept_map(agent)["followed"] is True
    agent.act("start")
    agent.act("skip")
    assert the_map(agent)["suggestion"]["unit"] == "front"
    next_question(agent)
    solve(agent)
    page = the_map(agent)
    assert page["suggestion"] is None and profile(agent)["suggestion"] is None
    assert page["report"]["label"] == "See my learning profile"                    # the profile stays


def test_a_withdrawn_answer_suggests_nothing(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    assert the_map(agent)["suggestion"]["reason_code"] == "mixed"
    withdraw(agent, *shown(agent, "D2"))
    page = the_map(agent)
    assert page["suggestion"]["reason_code"] == "all_right" and page["suggestion"]["unit"] == "compose"
    assert "pointer and changing an arrow" not in json.dumps(page["mira"]) + json.dumps(page["suggestion"])
    press(agent, "insertAtHead")
    assert (kept_map(agent, "unit_chosen")["suggested"]["reason_code"], kept_map(agent, "unit_chosen")["followed"]) == ("all_right", False)


def test_practice_on_a_faulty_question_is_no_practice(agent):
    """The suggestion ends with a question done in that unit. When that question is found faulty,
    nothing was practised there, and the suggestion is back."""
    place(agent)
    walk(agent, {"D2": "wrong"})
    choose(agent, "insertAtHead")
    agent.act("start")
    done = agent.view["task"]["instance_id"]
    solve(agent)
    assert the_map(agent)["suggestion"] is None
    withdraw(agent, done)
    page = the_map(agent)
    assert page["suggestion"]["unit"] == "front" == profile(agent)["suggestion"]["unit"]
    assert page["units"][0]["progress"]["state"] == "started"                     # the course's own record is not rewritten


# ── what the learner chose, against what the page showed ───────────────────────

def test_a_choice_is_held_against_the_page_it_was_made_on(agent):
    """The page is open, and an answer behind its suggestion is found faulty. The learner takes the
    unit they see suggested: that is following it, whatever the server would suggest by now."""
    place(agent)
    walk(agent, {"D2": "wrong"})
    old = the_map(agent)
    withdraw(agent, *shown(agent, "D2"))
    choose(agent, "insertAtHead", receipt=old["receipt"])
    kept = kept_map(agent, "unit_chosen")
    assert (kept["shown"], kept["followed"]) == ("other", True)
    assert (kept["suggested"]["unit"], kept["suggested"]["reason_code"]) == ("front", "mixed")
    assert (kept["now"]["unit"], kept["now"]["reason_code"]) == ("compose", "all_right")


def _page(says):
    """The receipt of a map that suggested `says` (None: nothing), as orchestrator._chosen reads it."""
    return receipts.Receipt("r1", {"suggestion": says, "mira": "suggested"}, 9, "2026-12-26T10:00:00")


def test_a_suggestion_that_was_not_on_the_page_was_not_refused():
    here = _here(found=_found({"D2": "wrong"}), profile={"attempt": "pa_1", "on": "2026-12-25"})
    earlier = {"source": "placement", "report": "rp1", "attempt": "pa_1", "unit": "walk", "operation": "insertAtTail",
               "reason_code": "need"}
    for page, sent, how in ((None, False, "missing"), (None, True, "unverified"), (_page(None), True, "none"), (_page(earlier), True, "other")):
        kept = learning_path.chosen(here, UNITS["compose"], course.OPEN, page, sent=sent)
        assert (kept["shown"], kept["receipt"]) == ((how, "verified") if page else ("unknown", how))
        assert kept["now"]["unit"] == "front"                                     # what the server would say is kept beside it
        if how == "other":
            assert (kept["suggested"], kept["followed"]) == (earlier, False)
        else:
            assert (kept["suggested"], kept["followed"]) == (None, None), how     # not known is not a no


# ── looking changes nothing ────────────────────────────────────────────────────

def test_looking_at_the_map_and_the_profile_writes_nothing(agent):
    def look():
        before = the_whole_database(agent.db)
        pages = [(opened(the_map(agent)), opened(profile(agent)), agent.client.get("/api/teaching/status").json()) for _ in range(3)]
        assert pages[0] == pages[1] == pages[2]
        assert the_whole_database(agent.db) == before
    look()                                                                        # a fresh account
    place(agent)
    look()
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    look()                                                                        # in the middle of the questions
    walk(agent)
    look()                                                                        # back on the map after them
    assert agent.db.execute(select(GameSession)).first() is None
    choose(agent, "insertAtTail")
    look()
    agent.act("start")
    agent.act("submit", answer(agent, right=False))
    look()                                                                        # in the middle of an exercise
    solve(agent)
    look()


def test_going_back_to_the_map_makes_no_exercise(agent):
    place(agent)
    asked = walk(agent)
    run_id = agent.view["run_id"]
    for _ in range(3):
        the_map(agent)
    issued = [e.instance_id for e in facts(agent, "item_issued")]
    assert len(issued) == len(asked) and run_of(agent).id == run_id and run_of(agent).course_session_id is None
    choose(agent, "insertAtHead")
    agent.act("start")
    task = agent.view["task"]["instance_id"]
    for _ in range(3):
        the_map(agent)
    choose(agent, "insertAtHead")                                                 # the card says Continue
    assert agent.view["task"]["instance_id"] == task and len(facts(agent, "item_issued")) == len(asked) + 1


# ── one run, bound once ────────────────────────────────────────────────────────

def test_a_unit_is_bound_to_the_run_of_the_questions_once(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    run_id = agent.view["run_id"]
    rid = str(uuid.uuid4())
    body = {"request_id": rid, "intent": "lesson", "focus": {"operation": "insertAtTail"}}
    first = agent.client.post("/api/teaching/runs", json=body)
    again = agent.client.post("/api/teaching/runs", json=body)                     # the answer was lost: sent again
    assert first.status_code == again.status_code == 200 and again.json().pop("replayed") is True
    assert first.json() == {k: v for k, v in again.json().items() if k not in ("replayed", "current_revision")}
    agent.view = first.json()
    n = len(facts(agent))
    choose(agent, "insertAtTail")                                                 # the other tab presses the same card
    assert agent.view["run_id"] == run_id and len(facts(agent)) == n
    assert len(facts(agent, "unit_chosen")) == len(agent.db.execute(select(GameSession)).all()) == 1
    # the other tab presses another card before anything was done in the lesson: nothing is lost, nothing asked
    assert choose(agent, "sortList") is None
    assert agent.view["run_id"] != run_id and run_of(agent).focus["unit"] == "compose"
    assert len(facts(agent, "unit_chosen")) == 1                                  # the questions' run was bound once
    assert agent.client.get("/api/teaching/status").json()["active_run"]["run_id"] == agent.view["run_id"]


def test_an_old_page_of_the_questions_finds_the_lesson(agent):
    """The tab that still shows a question, after a unit was chosen in another one."""
    place(agent)
    walk(agent, stop_at="P04")
    old = dict(agent.view)
    choose(agent, "insertAtHead")
    n = len(facts(agent))
    r = agent.client.post(f"/api/teaching/runs/{old['run_id']}/actions", json={
        "request_id": str(uuid.uuid4()), "revision": old["revision"], "action": "skip",
        "instance_id": old["task"]["instance_id"]})
    assert r.status_code == 409 and len(facts(agent)) == n
    now = agent.client.get(f"/api/teaching/runs/{old['run_id']}").json()
    assert now["lesson"]["unit"]["number"] == 1 and "placement" not in now
    # and "Find my starting point" pressed there does not start over
    assert ask(agent, intent="placement").json() == {"detail": "These questions can be done only once. Your answers are saved."}


@pytest.mark.parametrize("busy", [False, True])
def test_two_tabs_open_two_units_at_once_and_neither_gets_the_others(agent, monkeypatch, busy):
    """Both read that nothing is open. The second to write loses the one active place, and starts
    over from what is there by then: its own unit, or the question about the work in the other.
    (Here the order is forced on one connection.)"""
    choose(agent, "insertAtHead")
    first = agent.view["run_id"]
    if busy:
        agent.act("start")
        solve(agent)
    real, reads = orch.active_run, []

    def blind(*a, **k):
        reads.append(1)
        return None if len(reads) == 1 else real(*a, **k)
    monkeypatch.setattr(orch, "active_run", blind)
    got = ask(agent, "sortList", expect=409 if busy else 200).json()
    assert len(reads) == 2
    if busy:
        assert got["title"] == "Leave your lesson in Unit 1?" and agent.db.get(TeachingRun, first).status == "active"
    else:
        assert got["lesson"]["unit"]["number"] == 5 and got["run_id"] != first
        assert agent.db.get(TeachingRun, first).status == "ended"


@pytest.mark.parametrize("group", ["rule", "agent", "agent_memory"])
def test_a_lesson_ends_the_questions_that_were_cut_off(tutor, monkeypatch, group):
    """A learner is moved to another group in the middle of the questions, which closes their run.
    Choosing a unit ends the questions as it does while they are on screen: the profile and the
    suggestion are there, and nobody goes on with them after a lesson, with answers from before
    and after the teaching in one attempt."""
    as_group(monkeypatch, "rule")
    place(tutor)
    walk(tutor, {"D1": "wrong"}, stop_at="D2")
    at = placements(tutor)[-1]["id"]
    orch.reassign(tutor.db, tutor.alice.id, group, by="test", reason="synthetic account")
    assert placements(tutor)[-1]["status"] == "interrupted" and the_map(tutor)["mira"]["kind"] == "continue_placement"
    tutor.fake.calls[:] = []
    assert choose(tutor, "insertAtTail") is None                                  # nothing is open: nothing to ask about
    (over,) = facts(tutor, "placement_ended")
    assert (over.run_id, over.payload["attempt"], over.payload["exit"]["reason"]) == (tutor.view["run_id"], at, "chose_unit")
    (last,) = placements(tutor)
    assert last["status"] == "ended" and [e["item"] for e in last["log"]] == ["lab:D1", "lab:D1a", "pb:P01"]
    page = the_map(tutor)
    assert page["placement"] is None and page["report"] and page["suggestion"]["unit"] == "front"
    assert profile(tutor)["partial"].startswith("You ended the questions early.")
    assert ask(tutor, intent="placement").json()["detail"].startswith("These questions can be done only once")
    move(tutor, "start")
    solve(tutor)
    assert run_of(tutor).assigned_policy == group and attempts(tutor.db, tutor.alice.id)[0].passed
    # the memory group may read those answers; without memory they are another run's, and so is their outcome
    sent = "".join(c["raw"] for c in tutor.fake.calls)
    assert bool(sent) == (group != "rule") and ("short placement" in sent) == (group == "agent_memory")
    choose(tutor, "sortList")
    assert len(facts(tutor, "placement_ended")) == 1                              # once, whatever is opened after


def test_an_answer_found_faulty_after_the_cut_is_left_out_of_how_the_questions_end(agent):
    """What is recorded when the lesson ends them reads the correction, as at any other end."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D2")
    orch.reassign(agent.db, agent.alice.id, "rule", by="test", reason="synthetic account")
    withdraw(agent, *shown(agent, "D1"))
    choose(agent, "insertAtTail")
    (over,) = facts(agent, "placement_ended")
    assert over.payload["exit"]["reason"] == "chose_unit" and over.run_id == agent.view["run_id"]
    assert [(e["item"], e["withdrawn"]) for e in over.payload["log"]] == [("lab:D1", True), ("lab:D1a", False), ("pb:P01", False)]
    assert (over.payload["asked"], over.payload["answered"], over.payload["withdrawn"]) == (3, 2, 1)
    assert over.payload["groups"]["worth_checking"] == [] and over.payload["skills"]["KC02"]["why"] == "withdrawn"


def test_a_cut_off_attempt_without_an_answer_can_still_be_begun(agent):
    place(agent)
    agent.act("start")
    orch.reassign(agent.db, agent.alice.id, "rule", by="test", reason="synthetic account")
    choose(agent, "insertAtHead")
    assert facts(agent, "placement_ended") == [] and the_map(agent)["placement"]["state"] == "new"


# ── what is not a unit ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("focus", [{"operation": "notAnOperation"}, {"operation": "front"}, {"operation": "insertAtHead", "unit": "compose"},
                                   {"operation": ""}, {}, None])
def test_an_unknown_target_is_refused_and_nothing_is_written(agent, focus):
    place(agent)
    walk(agent, {"D2": "wrong"})
    before = the_whole_database(agent.db)
    body = {"request_id": str(uuid.uuid4()), "intent": "lesson"}
    if focus is not None:
        body["focus"] = focus
    r = agent.client.post("/api/teaching/runs", json=body)
    assert r.status_code == 422, r.text
    if (focus or {}).get("operation") in ("notAnOperation", "front"):
        assert r.json()["detail"] == "Choose a unit of this path."
    assert the_whole_database(agent.db) == before
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson", "module_id": "doubly",
                                                      "focus": {"operation": "insertAtHead"}})
    assert r.status_code == 422 and the_whole_database(agent.db) == before


# ── other modes keep their locks ───────────────────────────────────────────────

def test_the_open_map_opens_nothing_outside_the_lessons(agent, monkeypatch):
    choose(agent, "sortList")
    agent.act("start")
    solve(agent)
    assert settings.unlock_all_units_for == "" or agent.alice.email not in settings.unlock_all_units_for
    mmap = gm.get_mastery_map(agent.db, agent.alice.id, "singly")
    assert not mmap.open_units and not mmap.unlock_all and curriculum.available_ops(mmap) == list(UNITS["front"].ops)
    assert unlocked(agent) == FIRST_LOCKED
    in_lesson = course.mastery(agent.db, run_of(agent))
    assert in_lesson.open_units and not in_lesson.unlock_all                       # the lesson's own copy, by the lesson's own word
    seen = {}
    for where in ("open", "ordered"):
        monkeypatch.setattr(settings, "tutor_agent_map", where)
        # Competitive: a pin into a locked unit is dropped, as ever
        r = agent.client.post("/api/gm/session/start", json={"module_id": "singly", "mode": "competitive", "operation": "sortList"})
        assert r.status_code == 200, r.text
        assert r.json()["question"]["operation"] in UNITS["front"].ops
        assert agent.db.get(GameSession, r.json()["session_id"]).mode == "competitive"
        r = agent.client.post("/api/gm/session/start", json={"module_id": "singly", "mode": "stress-free", "operation": "sortList"})
        seen[where] = (r.status_code, r.json()["detail"], unlocked(agent),
                       agent.client.get("/api/gm/mastery?module_id=singly").json())
    assert seen["open"] == seen["ordered"] and seen["open"][0] == 409              # the old game stays closed here


def test_a_unit_finished_out_of_order_opens_nothing_in_the_course(agent):
    """Unit 3 is done on the open map. The course opens a unit when all the ones before it are
    done, not only the last of them, so Competitive mode and the old page open nothing more."""
    done_with(agent, *UNITS["sweep"].ops)
    assert card(agent, "sweep")["progress"]["state"] == "done" and unlocked(agent) == FIRST_LOCKED
    assert curriculum.available_ops(gm.get_mastery_map(agent.db, agent.alice.id, "singly")) == list(UNITS["front"].ops)
    r = agent.client.post("/api/gm/session/start", json={"module_id": "singly", "mode": "competitive", "operation": "detectCycle"})
    assert r.status_code == 200 and r.json()["question"]["operation"] in UNITS["front"].ops
    done_with(agent, *UNITS["front"].ops)
    assert unlocked(agent) == [True, True, False, False, False]
    done_with(agent, *UNITS["walk"].ops)                                          # caught up: what is done counts
    assert unlocked(agent) == [True, True, True, True, False]


def test_the_courses_own_order_is_as_it_was(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    page = the_map(agent)
    assert [c["available"] for c in page["units"]] == FIRST_LOCKED and page["access"] == "ordered"
    assert page["units"][1]["locked_text"] == "Finish “Change the front” to open this unit."
    for op in ("insertAtTail", "sortList", "notAnOperation"):
        assert ask(agent, op).json() == {"detail": "This unit is not open yet."}
    assert agent.db.execute(select(TeachingRun)).first() is None
    lesson(agent)
    assert run_of(agent).focus == {"operation": "insertAtHead", "unit": "front"}   # written as it always was
    done_with(agent, *UNITS["front"].ops)
    assert [c["available"] for c in the_map(agent)["units"]] == [True, True, False, False, False] and unlocked(agent)[1]


def test_it_is_closed_with_the_tutor_agent_a_study_and_both_switches_off(agent, monkeypatch):
    for name, value in (("tutor_agent_mode", "off"), ("study_enabled", True)):
        with monkeypatch.context() as m:
            m.setattr(settings, name, value)
            the_map(agent, expect=403)
            assert agent.client.get("/api/teaching/status").json() == {"open": False, "active_run": None}
            ask(agent, "sortList", expect=403)
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    assert agent.client.get("/api/teaching/status").json() == {"open": True, "active_run": None, "map": "open"}
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    assert the_map(agent, expect=403)["detail"] == "The learning map is not open."
    assert agent.client.get("/api/teaching/status").json() == {"open": True, "active_run": None}          # TA6.5's, to the letter
    assert agent.db.execute(select(TeachingRun)).first() is None


def test_an_unknown_kind_of_map_refuses_to_start():
    for bad in ("all", "unlocked", "true"):
        with pytest.raises(Exception):
            Settings(tutor_agent_map=bad)
    assert Settings(tutor_agent_map="open").tutor_agent_map == "open"
    assert Settings.model_fields["tutor_agent_map"].default == "ordered"          # off until someone turns it on


def test_a_learner_who_chose_another_unit_is_met_there(agent):
    """Mira does not send them back to the unit she had suggested, nor to the one before the unit
    they opened last. The card keeps its mark."""
    place(agent)
    walk(agent, {"D2": "wrong"})
    page = the_map(agent)
    assert page["mira"]["kind"] == "suggested" and page["suggestion"]["number"] == 1
    choose(agent, "deleteEntireList")
    agent.act("start")
    solve(agent)
    choose(agent, "sortList")                                                     # that lesson closes; this one is untouched
    page = the_map(agent)
    assert page["mira"]["kind"] == "returning" and page["mira"]["text"] == (
        "You opened Unit 5, “Put it together: sort a list”. It is ready when you are. Or choose another unit.")
    assert page["mira"]["moves"][0] == {"do": "lesson", "operation": "sortList", "label": "Start Unit 5"}
    assert page["unfinished"] is None and [c["suggested"] for c in page["units"]] == [True, False, False, False, False]
    run = agent.view["run_id"]
    assert choose(agent, "sortList") is None and agent.view["run_id"] == run         # the same lesson, still on its first screen
    closed = run_of(agent)                                                        # and with no lesson open: where they practised
    closed.screen = closed.status = "ended"
    agent.db.commit()
    page = the_map(agent)
    assert "You were working on Unit 3" in page["mira"]["text"] and "Unit 1" not in page["mira"]["text"]
    assert page["mira"]["moves"][0]["label"] == "Go on with Unit 3"


def test_a_unit_only_looked_at_takes_nothing_from_a_first_visit(agent):
    """They open Unit 5, read its first screen and go back: the questions and the example are
    offered as before."""
    before = the_map(agent)["mira"]
    choose(agent, "sortList")
    assert the_map(agent)["mira"] == before and before["kind"] == "first_visit"


def test_only_practice_in_that_unit_after_the_questions_ends_the_suggestion(agent, monkeypatch):
    """Not a lesson from before them, and not a review of that unit in another unit's lesson."""
    choose(agent, "insertAtHead")
    agent.act("start")
    solve(agent)                                                                  # Unit 1, before the questions
    choose(agent, "sortList")
    place(agent)
    walk(agent, {"D2": "wrong"})
    assert the_map(agent)["suggestion"]["number"] == 1
    choose(agent, "deleteEntireList")
    with monkeypatch.context() as now:                                            # this question is a review of Unit 1
        now.setattr(course, "rule_next", lambda db, run, state: course.item_of(
            db, run, course.mastery(db, run), "insertAtHead", "review", rule="test"))
        agent.act("start")
    assert (_inst(agent).item_key, _inst(agent).purpose) == ("op:insertAtHead:ordering", "review")
    solve(agent)
    assert the_map(agent)["suggestion"]["number"] == 1
    choose(agent, "insertAtHead")
    agent.act("start")
    solve(agent)
    assert the_map(agent)["suggestion"] is None


# ── leaving work under way ─────────────────────────────────────────────────────

BOTH = ("mistake", "help")


def _under_way(s, op="insertAtTail", touched=BOTH):
    """A lesson with one question done, and the next one on screen: after a wrong answer, a hint or
    both, or as it came."""
    choose(s, op)
    s.act("start")
    solve(s)
    next_question(s)
    if "mistake" in touched:
        s.act("submit", answer(s, right=False))
    if "help" in touched:
        s.act("help")
    return dict(s.view)


def test_another_unit_asks_first_and_changes_nothing_until_the_answer(agent):
    view = _under_way(agent)
    before = the_whole_database(agent.db)
    asked = ask(agent, "sortList").json()
    assert the_whole_database(agent.db) == before
    assert asked["title"] == "Leave your lesson in Unit 2?" and asked["unfinished"]["done"] == 1
    assert asked["detail"] == ("If you open Unit 5 now, your lesson in Unit 2 closes. Your answers stay saved. The question on "
                               "screen is recorded as not finished. You can open Unit 2 again whenever you like.")
    # stay: the same lesson, the same question, the same hint
    stay = asked["choices"]["stay"]
    assert stay == {"do": "lesson", "operation": "insertAtTail", "label": "Continue Unit 2"}
    assert choose(agent, stay["operation"]) is None
    assert {k: agent.view[k] for k in ("run_id", "revision", "screen", "task")} == {k: view[k] for k in ("run_id", "revision", "screen", "task")}


@pytest.mark.parametrize("access, touched, counted", [
    ("open", BOTH, True), ("open", ("help",), True), ("open", (), False), ("ordered", BOTH, True), ("ordered", (), True)])
def test_yes_closes_that_lesson_and_keeps_its_answers_and_help(agent, monkeypatch, access, touched, counted):
    """The question left on screen. With a wrong answer or help on it, it goes on record as a try that
    was not passed: leaving wipes no mistake out. As it came, it is no try on the open map, and
    one in the course's own order (TA6.5's rule). The words before it say which."""
    if access == "ordered":
        monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
        done_with(agent, *UNITS["front"].ops)
    view = _under_way(agent, touched=touched)
    left = view["task"]["instance_id"]
    kept = {e.id: json.dumps(e.payload) for e in facts(agent)}
    asked = choose(agent, "insertAtHead")
    assert ("will not count" in asked["detail"]) == (not counted)
    assert ("recorded as not finished" in asked["detail"]) == counted
    assert ("open Unit 2 again whenever you like" in asked["detail"]) == (access == "open")    # said only where every unit is
    old = agent.db.get(TeachingRun, view["run_id"])
    assert old.status == "ended" and agent.view["run_id"] != old.id and run_of(agent).focus["unit"] == "front"
    assert all(json.dumps(e.payload) == kept[e.id] for e in facts(agent) if e.id in kept) and len(kept) < len(facts(agent))
    kinds = [e.kind for e in facts(agent) if e.instance_id == left]
    assert "item_closed" in kinds and any(k.startswith("help") for k in kinds) == ("help" in touched)
    (closed,) = [e for e in facts(agent, "item_closed") if e.instance_id == left]
    assert closed.payload["reason"] == "restart" and closed.payload["how"] == "skipped"
    assert sum(closed.payload["attempts"].values()) == ("mistake" in touched)      # on record
    assert bool(closed.payload["helps"]) == ("help" in touched)
    assert closed.payload.get("in_course", True) is counted                       # and whether the course has it
    rows = attempts(agent.db, agent.alice.id)
    assert len(rows) == 1 + counted and rows[0].passed
    assert (left in {r.question_id for r in rows}) == counted
    if counted:
        assert not rows[1].passed


def test_a_mistake_counts_when_miras_answer_to_it_never_came(tutor, monkeypatch):
    """A wrong answer brings an explanation, which is help. In Group B it takes a moment, and a learner
    who leaves in that moment had none: the mistake alone puts the question on record."""
    as_group(monkeypatch, "agent_memory")
    choose(tutor, "insertAtTail")
    move(tutor, "start")
    monkeypatch.setattr(decisions, "resolve", lambda did: None)                   # she is still thinking
    move(tutor, "submit", answer(tutor, right=False))
    assert tutor.view["pending"]["about"] == "wrong_answer"
    left = tutor.view["task"]["instance_id"]
    assert "recorded as not finished" in choose(tutor, "sortList")["detail"]
    (closed,) = facts(tutor, "item_closed")
    assert closed.payload["helps"] == [] and sum(closed.payload["attempts"].values()) == 1
    assert [(r.question_id, r.passed) for r in attempts(tutor.db, tutor.alice.id)] == [(left, False)]


BUSY = {"lesson": "lesson", "questions": "placement", "check": "check"}      # work under way -> its kind on the page


def _busy(s, what):
    if what == "lesson":
        _under_way(s)
    elif what == "questions":
        place(s)
        walk(s, stop_at="D2")
    else:
        agree(s, "challenge", goal="KC03")
        s.act("start")


@pytest.mark.parametrize("what", list(BUSY))
def test_a_check_and_a_bare_restart_ask_before_they_close_other_work(agent, what):
    """`restart` alone starts the same thing over; it is no yes to closing something else. No page
    of a learner's starts a check or an old practice plan today: one that does later is asked too."""
    _busy(agent, what)
    kind = BUSY[what]
    before = the_whole_database(agent.db)
    for body in ({"intent": "challenge", "goal": "KC07"}, {"intent": "lesson", "op": "sortList"},
                 *([] if what == "questions" else [{"intent": "placement"}])):
        for more in ({}, {"restart": True}):
            asked = ask(agent, **body, **more).json()
            assert (asked["code"], asked["unfinished"]["kind"]) == ("unfinished", kind), (body, more)
            assert asked["choices"]["go"]["send"]["leaving"] == f"{agent.view['run_id']}:{kind}"
    # `restart` without a word of what is the old practice plan: it closes no less than the others
    asked = ask(agent, intent="practice", restart=True).json()
    assert (asked["code"], asked["unfinished"]["kind"]) == ("unfinished", kind)
    assert asked["choices"]["go"]["label"] == "Start the practice plan" and "If you start a practice plan now" in asked["detail"]
    assert ask(agent, intent="practice", expect=200).json()["run_id"] == agent.view["run_id"]     # and without it: go on
    assert the_whole_database(agent.db)["teaching_runs"] == before["teaching_runs"]
    old = agent.view["run_id"]
    asked = agree(agent, "challenge", goal="KC07")
    assert asked["choices"]["go"]["label"] == "Start the check" and "If you start a new check now" in asked["detail"]
    assert facts(agent, "run_ended")[-1].run_id == old and facts(agent, "run_ended")[-1].payload["reason"] == "challenge"


@pytest.mark.parametrize("what", list(BUSY))
def test_an_old_practice_plan_opens_after_a_yes_and_starts_over_without_one(agent, what):
    _busy(agent, what)
    old = agent.view["run_id"]
    assert agree(agent, "practice", restart=True)["unfinished"]["kind"] == BUSY[what]
    assert agent.db.get(TeachingRun, old).status == "ended" and facts(agent, "run_ended")[-1].payload["reason"] == "restart"
    assert run_of(agent).objective == "singly_basics"
    agent.act("start")
    mine = agent.view["run_id"]
    assert agree(agent, "practice", restart=True) is None and agent.view["run_id"] != mine       # the same thing over


def test_only_what_was_done_is_called_done(agent):
    """A skipped question is behind the learner and was not done."""
    choose(agent, "insertAtTail")
    agent.act("start")
    assert the_map(agent)["unfinished"]["text"] == "Your first question is waiting."
    agent.act("skip")
    assert (the_map(agent)["unfinished"]["done"], the_map(agent)["unfinished"]["text"]) == (0, "No question finished yet.")
    next_question(agent)
    solve(agent)
    assert the_map(agent)["unfinished"]["text"] == "1 question finished so far."
    assert card(agent, "walk")["progress"]["text"] == "0 of 4 operations done"        # another thing, and it says which


def test_the_warm_ups_question_is_not_said_to_count_or_not(agent, monkeypatch):
    """With TA6.5's warm-up on the open map: its questions are in no course record, either way."""
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    choose(agent, "insertAtTail")
    agent.act("start")
    assert agent.view["placement"]["status"] == "running"
    detail = ask(agent, "sortList").json()["detail"]
    assert detail == ("If you open Unit 5 now, your lesson in Unit 2 closes. Your answers stay saved. You can open Unit 2 again "
                      "whenever you like.")


def test_a_yes_closes_the_run_it_was_said_about_and_no_other(agent):
    _under_way(agent)
    asked = ask(agent, "sortList").json()
    yes = asked["choices"]["go"]["send"]
    assert yes == {"restart": True, "leaving": f"{agent.view['run_id']}:lesson"}
    choose(agent, "deleteEntireList")                                             # meanwhile, in the other tab
    agent.act("start")
    other = run_of(agent).id
    before = the_whole_database(agent.db)
    late = ask(agent, "sortList", **yes).json()                                   # the first tab says yes now
    assert late["code"] == "unfinished" and late["title"] == "Leave your lesson in Unit 3?"
    assert late["choices"]["go"]["send"]["leaving"] == f"{other}:lesson" and the_whole_database(agent.db) == before
    r = ask(agent, "sortList", expect=200, **late["choices"]["go"]["send"])
    assert r.json()["lesson"]["unit"]["number"] == 5
    assert agent.db.get(TeachingRun, other).status == "ended"


def test_the_questions_end_only_when_they_say_so(agent):
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    before = the_whole_database(agent.db)
    asked = ask(agent, "deleteEntireList").json()
    assert the_whole_database(agent.db) == before and asked["unfinished"]["kind"] == "placement"
    stay = asked["choices"]["stay"]
    place(agent, op=stay["operation"])                                            # go on: the unit is kept as a wish
    assert key(agent) == "P04" and agent.view["placement"]["preferred"] == {"operation": "deleteEntireList", "unit": "sweep"}
    walk(agent)
    assert "Unit 3" in profile(agent)["preferred"]


def test_a_request_without_a_yes_is_told_apart_as_before():
    """A resend is found by the request's digest. The new field does not change the digest of a
    request that does not use it, so one sent before the update is still recognised after it."""
    body = orch.CreateRun(request_id=str(uuid.uuid4()), intent="lesson", focus={"operation": "insertAtHead"}).model_dump(mode="json")
    older = {k: v for k, v in body.items() if k != "leaving"}
    assert orch.digest_of("runs", body) == orch.digest_of("runs", older)
    assert orch.digest_of("runs", {**body, "leaving": "tr_1:lesson"}) != orch.digest_of("runs", body)


def test_two_tabs_say_yes_to_ending_the_questions_and_get_one_lesson(agent):
    """The questions' run goes on as the lesson: same run, other work. A second yes (the other
    tab, a double click) finds that lesson. It does not close it to start it over."""
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    run_id = agent.view["run_id"]
    yes = ask(agent, "insertAtHead").json()["choices"]["go"]["send"]
    first = ask(agent, "insertAtHead", expect=200, **yes).json()
    n = len(facts(agent))
    second = ask(agent, "insertAtHead", expect=200, **yes).json()
    assert first["run_id"] == second["run_id"] == run_id and first["revision"] == second["revision"]
    assert len(facts(agent)) == n and len(facts(agent, "unit_chosen")) == 1 and not facts(agent, "run_ended")
    assert len(agent.db.execute(select(GameSession)).all()) == 1


def test_a_yes_to_ending_the_questions_never_closes_the_lesson_they_became(agent):
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    yes = ask(agent, "detectCycle").json()["choices"]["go"]["send"]                # asked in one tab, left open
    choose(agent, "insertAtHead")                                                 # answered in the other one
    agent.act("start")
    solve(agent)
    before = the_whole_database(agent.db)
    late = ask(agent, "detectCycle", **yes).json()                                 # and now the first tab says yes
    assert late["code"] == "unfinished" and late["title"] == "Leave your lesson in Unit 1?"
    assert the_whole_database(agent.db) == before and run_of(agent).status == "active"
    r = ask(agent, "detectCycle", expect=200, **late["choices"]["go"]["send"])
    assert r.json()["lesson"]["unit"]["number"] == 4 and len(attempts(agent.db, agent.alice.id)) == 1


def test_on_a_result_there_is_no_open_question_to_warn_about(agent):
    choose(agent, "insertAtTail")
    agent.act("start")
    solve(agent)
    assert agent.view["screen"] == "result"
    asked = ask(agent, "sortList").json()
    assert asked["unfinished"]["done"] == 1 and "stay saved" in asked["detail"] and "on screen" not in asked["detail"]
    next_question(agent)
    assert "on screen will not count" in ask(agent, "sortList").json()["detail"]


def test_a_finished_lesson_is_no_work_under_way(agent):
    _under_way(agent)
    run = run_of(agent)
    assert learning_path.under_way(run)["done"] == 1
    over = SimpleNamespace(id=run.id, screen="summary", state={**run.state, "screen": "summary"}, focus=run.focus)
    assert learning_path.under_way(over) is None and learning_path.under_way(None) is None


def test_nothing_is_asked_when_nothing_would_be_lost(agent):
    place(agent)                                                                  # the invitation, unanswered
    assert choose(agent, "insertAtHead") is None
    agent.view = agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()
    assert choose(agent, "insertAtTail") is None                                  # a lesson on its first screen
    assert agent.db.execute(select(QuestionAttempt)).first() is None


def test_starting_over_and_the_old_page_are_not_asked(agent, monkeypatch):
    """`restart` without a run is the old page's own button: it means what it says. With both
    switches off nothing is asked either, as before."""
    _under_way(agent)
    assert ask(agent, "insertAtTail", expect=200, restart=True).json()["screen"] == "welcome"
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    done_with(agent, *UNITS["front"].ops)
    choose(agent, "insertAtTail")
    agent.act("start")
    agent.view = ask(agent, "insertAtHead", expect=200).json()
    assert agent.view["lesson"]["unit"]["number"] == 1
    agent.act("start")
    assert ask(agent, intent="practice", restart=True, expect=200).json()["run_id"] != agent.view["run_id"]


# ── no model where none belongs ────────────────────────────────────────────────

@pytest.mark.parametrize("group, model, asks", [("rule", "on", False), ("agent_memory", "off", False), ("agent", "off", False),
                                                ("agent_memory", "on", True), ("agent", "on", True)])
def test_group_a_and_a_switched_off_model_make_no_call(tutor, monkeypatch, group, model, asks):
    """Every client that is made is counted. (One that only raises would prove nothing: the rule
    steps in for a planner that fails.) With the model on, Group B does ask for one here, so
    the count can go up."""
    from app.services import anthropic_client
    made = []

    def client(*a, **k):
        made.append(a)
        raise RuntimeError("no model in this test")
    monkeypatch.setattr(decisions, "make_client", client)
    monkeypatch.setattr(anthropic_client, "get_client", client)
    monkeypatch.setattr(settings, "tutor_agent_model", model)
    as_group(monkeypatch, group)
    the_map(tutor)
    place(tutor)
    move(tutor, "help")
    move(tutor, "continue")
    walk(tutor, {"D2": "wrong", "P04": "wrong"})
    page = profile(tutor)
    tutor.post("/api/teaching/me/placement/shown", {"request_id": str(uuid.uuid4()), "receipt": page["receipt"]})
    the_map(tutor)
    assert made == []                                                             # up to here no group ever asks
    choose(tutor, "sortList")
    move(tutor, "start")
    move(tutor, "submit", answer(tutor, right=False))
    move(tutor, "help")
    solve(tutor)
    next_question(tutor)
    choose(tutor, "insertAtHead")
    the_map(tutor)
    assert attempts(tutor.db, tutor.alice.id)[0].operation == "sortList"
    assert bool(made) == asks and tutor.fake.calls == []
    if not asks:
        assert {d.model for d in tutor.db.execute(select(TeachingDecision)).scalars()} <= {None, ""}


def test_what_a_learner_chose_against_the_suggestion_is_not_told_to_a_planner(tutor, monkeypatch):
    """A choice is a preference. It is in the record for research, and in no planner's input."""
    for group in ("agent_memory", "agent"):
        as_group(monkeypatch, group)
        user = User(email=f"{group}@example.com", username=group, password_hash="x", xp=0)
        tutor.db.add(user)
        tutor.db.commit()
        tutor.current["user"], tutor.view, tutor.fake.calls[:] = user, {}, []
        place(tutor)
        walk(tutor, {"D2": "wrong"})
        page = profile(tutor)
        tutor.post("/api/teaching/me/placement/shown", {"request_id": str(uuid.uuid4()), "receipt": page["receipt"]})
        press(tutor, "sortList")
        move(tutor, "start")
        solve(tutor)
        next_question(tutor)
        press(tutor, "insertAtTail")                                              # a later lesson reads the record too
        move(tutor, "start")
        solve(tutor)
        assert kept_map(tutor, "unit_chosen")["followed"] is False and kept_map(tutor)["followed"] is False
        assert facts(tutor, "profile_shown")[-1].payload["explained"] == ["lab:D2"]
        sent = "".join(c["raw"] for c in tutor.fake.calls)
        assert len(tutor.fake.calls) >= 3
        assert not any(w in sent for w in ('"followed"', '"suggested"', "map1", "path2", "rp1", "receipt", '"access"', '"explained"',
                                           "profile_shown", "reason_code\": \"mixed")), group


def test_the_record_of_a_lesson_without_the_ta66_path_is_the_one_it_was(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    lesson(agent)
    assert "map" not in facts(agent, "run_started")[-1].payload and "access" not in run_of(agent).focus


# ── what a finished question says about the next unit ──────────────────────────

@pytest.mark.parametrize("access", ["open", "ordered"])
def test_finishing_a_unit_counts_and_opens_no_door_that_is_open(agent, monkeypatch, access):
    """The last operation of Unit 1, put in order with no mistake."""
    monkeypatch.setattr(settings, "tutor_agent_map", access)
    front = UNITS["front"].ops
    done_with(agent, *front)
    row = mastery(agent.db, agent.alice.id, front[0])
    row.best_perfect_type = 2                                                     # all but this one's ordering
    agent.db.commit()
    lesson(agent, front[0])
    agent.act("start")
    for _ in range(4):
        inst = _inst(agent)
        solve(agent)
        if inst.private_grading["operation"] == front[0] and inst.private_grading["qtype"] == "ordering":
            break
        next_question(agent)
    said = run_of(agent).state["finished"][-1]["course"]
    assert said["unit_done"]["number"] == 1
    assert (said["next_unit"] is None) == (access == "open")
    assert unlocked(agent)[:2] == [True, True]                                    # the course knows Unit 1 is done, either way


# ── switched back ──────────────────────────────────────────────────────────────

def test_switched_back_a_unit_that_is_over_is_not_opened_again(agent, monkeypatch):
    """Only the lesson under way goes on. Once it is over its unit is locked again, and Mira
    points to a unit that is open."""
    choose(agent, "sortList")
    agent.act("start")
    solve(agent)
    run = run_of(agent)
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    assert course.opening(agent.db, agent.alice.id, "singly", "sortList", run)[1] == "open"
    over = SimpleNamespace(focus=run.focus, screen="summary")
    assert course.opening(agent.db, agent.alice.id, "singly", "sortList", over) == (None, None)
    monkeypatch.setattr(settings, "tutor_agent_map", "open")
    choose(agent, "insertAtHead")                                                 # the lesson in Unit 5 closes
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    assert ask(agent, "sortList").json()["detail"] == "This unit is not open yet."
    page = the_map(agent)
    assert [c["available"] for c in page["units"]] == FIRST_LOCKED and "Unit 5" not in json.dumps(page["mira"])
    assert page["units"][4]["progress"]["state"] == "started"                     # what was done there stays on record
    orch.reassign(agent.db, agent.alice.id, "rule", by="test", reason="synthetic account")         # now no lesson is open
    says = the_map(agent)["mira"]
    assert says["kind"] == "first_visit" and says["moves"][-1]["label"] == "Start Unit 1"
    assert "Unit 5" not in json.dumps(says)                                       # the unit practised last is locked again


def test_switched_back_a_lesson_on_its_first_screen_is_not_locked_away(agent, monkeypatch):
    choose(agent, "sortList")
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    c = card(agent, "compose")
    assert c["available"] and c["locked_text"] is None and not card(agent, "sweep")["available"]
    assert choose(agent, c["open"]["operation"]) is None and run_of(agent).focus["access"] == "open"
    agent.act("start")
    assert _inst(agent).private_grading["operation"] == "sortList"


@pytest.mark.parametrize("placement", ["first", "on"])
def test_switched_back_a_lesson_the_map_had_opened_goes_on(agent, monkeypatch, placement):
    choose(agent, "sortList")
    agent.act("start")
    agent.act("submit", answer(agent, right=False))
    view = dict(agent.view)
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    monkeypatch.setattr(settings, "tutor_agent_placement", placement)
    status = agent.client.get("/api/teaching/status").json()
    assert status["active_run"]["lesson"] == {"unit": "compose", "operation": "sortList"} and status.get("map") != "open"
    if placement == "first":                                                      # the new page: this one card stays usable
        page = the_map(agent)
        assert [c["available"] for c in page["units"]] == [True, False, False, False, True]
        assert page["mira"]["moves"][0] == {"do": "lesson", "operation": "sortList", "label": "Continue Unit 5"}
    lesson(agent, "sortList")
    assert (agent.view["run_id"], agent.view["revision"], agent.view["screen"]) == (view["run_id"], view["revision"], "task")
    solve(agent)
    (row,) = attempts(agent.db, agent.alice.id)
    assert (row.operation, row.passed, row.error_count) == ("sortList", True, 1)
    next_question(agent)
    assert agent.view["screen"] == "task" and _inst(agent).private_grading["operation"] == "sortList"      # and it goes on
    # no other locked unit opens, and starting this one over is not a way in either
    n = len(facts(agent))
    for op, more in (("insertAtTail", {}), ("detectCycle", {"restart": True}), ("sortList", {"restart": True})):
        assert ask(agent, op, **more).json()["detail"] == "This unit is not open yet."
    assert run_of(agent).status == "active" and len(facts(agent)) == n
    # Unit 1 opens as ever, and then the way back is closed
    choose(agent, "insertAtHead")
    assert run_of(agent).focus == {"operation": "insertAtHead", "unit": "front"}
    assert ask(agent, "sortList").json()["detail"] == "This unit is not open yet."


def test_switched_back_in_the_middle_of_the_questions(agent, monkeypatch):
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    before = the_whole_database(agent.db)
    assert ask(agent, "sortList").json()["detail"] == "This unit is not open yet."      # said before the questions are touched
    assert the_whole_database(agent.db) == before
    walk(agent, {"P04": "wrong", "P03": "wrong", "D3": "wrong"})
    page = the_map(agent)
    s = page["suggestion"]
    assert s["unit"] == "front" and [c["id"] for c in page["units"] if c["suggested"]] == ["front"]    # never a locked unit
    if s.get("later"):
        assert not next(c for c in page["units"] if c["id"] == s["later"])["available"]
    choose(agent, "insertAtHead")
    assert "access" not in run_of(agent).focus


def test_switched_on_a_lesson_under_way_keeps_its_own_access(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    lesson(agent)                                                                 # TA6.5: the warm-up comes first
    assert agent.view["placement"]["status"] == "running"
    agent.act("start")
    run_id, before = agent.view["run_id"], dict(run_of(agent).focus)
    monkeypatch.setattr(settings, "tutor_agent_map", "open")
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    assert choose(agent, "insertAtHead") is None                                  # its card: the same lesson, where it was
    assert agent.view["run_id"] == run_id and agent.view["placement"]["status"] == "running"
    assert run_of(agent).focus == before and course.access_of(run_of(agent)) == "ordered"
    while (agent.view.get("placement") or {}).get("status") == "running":         # the warm-up's own questions, to their end
        agent.act("skip")
    agent.act("start") if agent.view["screen"] == "welcome" else None
    solve(agent)
    assert attempts(agent.db, agent.alice.id)[0].operation == "insertAtHead"


# ── the learner's place on the map ─────────────────────────────────────────────

def test_a_returning_learner_is_met_where_they_were(agent):
    done_with(agent, "insertAtTail", level=1)
    page = the_map(agent)
    assert page["mira"]["kind"] == "returning" and page["mira"]["moves"][0]["label"] == "Go on with Unit 2"
    assert page["placement"]["state"] == "new"                                    # still offered, beside it
    _under_way(agent, "detectCycle")
    page = the_map(agent)
    assert page["mira"]["kind"] == "continue_lesson" and "1 question finished so far" in page["mira"]["text"]
    assert page["unfinished"]["unit"] == "two_pointers" and card(agent, "two_pointers")["open"]["label"] == "Continue"
    assert page["mira"]["moves"][1] == {"do": "units", "label": "Choose another unit"}


def test_the_same_place_has_the_same_message_key_and_a_new_one_another(agent):
    keys = [the_map(agent)["mira"]["key"], the_map(agent)["mira"]["key"]]
    assert keys[0] == keys[1]
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="P04")
    keys.append(the_map(agent)["mira"]["key"])
    walk(agent)
    keys.append(the_map(agent)["mira"]["key"])
    choose(agent, "insertAtTail")
    agent.act("start")
    keys.append(the_map(agent)["mira"]["key"])
    solve(agent)
    keys.append(the_map(agent)["mira"]["key"])
    assert len(set(keys)) == len(keys) - 1


def test_words_that_change_are_a_new_message(agent):
    """The page says a message once a visit, by its key. A correction that leaves the unit and changes
    the reason is a new message."""
    place(agent)
    walk(agent, {"D1": "wrong", "D2": "wrong"})
    before = the_map(agent)
    withdraw(agent, *shown(agent, "D1"))
    after = the_map(agent)
    assert before["suggestion"]["unit"] == after["suggestion"]["unit"] == "front" and before["mira"]["kind"] == after["mira"]["kind"]
    assert before["mira"]["text"] != after["mira"]["text"] and before["mira"]["key"] != after["mira"]["key"]


def test_a_locked_card_names_a_unit_that_is_not_done(agent, monkeypatch):
    """After a time on the open map the unit before may be done and an earlier one not."""
    done_with(agent, *UNITS["sweep"].ops)
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    cards = {c["id"]: c for c in the_map(agent)["units"]}
    assert cards["two_pointers"]["locked_text"] == "Finish “Walk to the node before” to open this unit."
    assert cards["walk"]["locked_text"] == "Finish “Change the front” to open this unit."


def test_a_map_never_shows_another_learners_work(agent):
    place(agent)
    walk(agent, {"D2": "wrong"})
    choose(agent, "insertAtHead")
    agent.act("start")
    solve(agent)
    agent.current["user"] = agent.bob
    page = the_map(agent)
    assert page["mira"]["kind"] == "first_visit" and page["report"] is None and page["unfinished"] is None
    assert page["totals"]["operations_done"] == 0 and page["as_of_seq"] == 0
    assert {u["progress"]["state"] for u in page["units"]} == {"new"}


def test_every_line_of_the_map_can_be_filled_in_and_promises_nothing():
    """No leftover blank, no verdict, and nothing that says a unit is checked or mastered."""
    from test_teaching_placement_report import VERDICTS
    lines = [t for _, _, t in learning_path.texts()]
    assert len(lines) > 40 and set(learning_path.GOING) == set(learning_path.GO) == {"unit", "placement", "check", "practice"}
    for t in lines:
        assert not VERDICTS.search(t), t
    way = {"unit": "walk", "number": 2, "title": "Walk", "operation": "insertAtTail"}
    for kind, (to, unit), (done, first), on_screen, counts, open_map in itertools.product(
            learning_path.LEAVE, (("unit", UNITS["compose"]), ("placement", None), ("check", None), ("practice", None)),
            ((0, True), (0, False), (1, False), (3, False)), (True, False), (True, False), (True, False)):
        body = learning_path.leaving({**way, "kind": kind, "done": done, "first": first, "open_question": on_screen,
                                      "counts": counts}, "tr_1:lesson", to, unit, open_map=open_map)
        said = [body["detail"], body["title"], body["unfinished"]["text"], body["choices"]["go"]["label"]]
        assert not any("{" in t or "None" in t or "  " in t for t in said) and body["detail"].endswith("."), said
        assert ("on screen" in body["detail"]) == (kind == "lesson" and on_screen)
        assert body["detail"].endswith("You can open Unit 2 again whenever you like.") == (kind == "lesson" and open_map)


def test_the_choice_is_read_from_the_same_suggestion_the_page_shows():
    here = _here(found=_found({"D2": "wrong"}))
    plan = learning_path.page(here)
    s = plan["suggestion"]
    page = receipts.Receipt("r1", learning_path.issued(plan), 9, "2026-12-26T10:00:00")
    took = learning_path.chosen(here, UNITS["front"], course.OPEN, page)
    other = learning_path.chosen(here, UNITS["compose"], course.OPEN, page)
    assert took["suggested"] == other["suggested"] == {k: s[k] for k in ("source", "report", "attempt", "unit", "operation",
                                                                         "reason_code")}
    assert (took["followed"], other["followed"]) == (True, False) and took["shown"] == other["shown"] == "same"
    nothing = learning_path.chosen(_here(), UNITS["front"], course.OPEN, _page(None))
    assert (nothing["shown"], nothing["suggested"], nothing["followed"], nothing["now"]) == ("none", None, None, None)
    done = learning_path.chosen(replace(here, practised=frozenset({"front"})), UNITS["front"], course.OPEN)
    assert done["now"] is None and done["followed"] is None


def test_the_switches_are_read_from_one_place(monkeypatch):
    assert runtime.map_open() and runtime.ta66() and runtime.placement_first()
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    assert not runtime.map_open() and runtime.ta66()
    monkeypatch.setattr(settings, "tutor_agent_placement", "on")
    assert not runtime.ta66()
    assert orch.course.OPEN == learning_path.OPEN == "open"


def test_a_question_answered_on_the_first_screen_of_nothing_is_not_lost(agent):
    """One answer to the questions, then the map: they can go on, and Mira says so."""
    place(agent)
    agent.act("start")
    one(agent, "wrong")
    page = the_map(agent)
    assert page["mira"]["kind"] == "continue_placement" and "1 question " in page["mira"]["text"]
    assert page["unfinished"] == {"kind": "placement", "unit": None, "number": None, "title": None, "operation": None,
                                  "done": 1, "text": "1 question so far."}
    assert agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "placement_ended")).first() is None

"""What Mira suggests next, through the real routes (TA6.6 Phases E and G): the exercise on screen
is the one that was named, in both groups; a learner is free to do something else; two tabs, a
resend, an old page and a planner that fails never leave them without a next question. No real
model: Group B's planner here is a made-up one (path_walk.reads_the_record)."""
import json
import uuid

import pytest

from app.config import settings
from app.models.teaching import TeachingRun
from app.services import game_master as gm
from app.services.teaching import decisions, next_step, planner

from path_walk import (agree, asked, by_the_book, facts, go, helped, miss, on_screen, onward, place, reads_the_record, right, rows,
                       suggested, switch_on, the_map, walk)
from test_teaching_events import PRIVATE_KEYS, _inst, _keys, agent  # noqa: F401  (fixture)
from test_teaching_planner import FAILURES, move, tutor  # noqa: F401  (fixture)

BEGINNER = {"D1": "wrong", "D1a": "wrong"}
WALKS_TOO_FAR = {"P04": "stops_on_the_target"}
WEAK_AT_MERGING = {"P08": "both_move_on"}


@pytest.fixture()
def s(tutor, monkeypatch):
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    tutor.fake.answer = reads_the_record
    return tutor


def group(monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)


def fits(s, card):
    """The question on screen is the card's: the item, its purpose, a step about its skill."""
    inst = _inst(s)
    ran = next(r for r in reversed(rows(s, kind="between")) if (r.rendered or {}).get("instance") == inst.id).executed
    differs = next_step.serves({"skill": None, "intra": None, **card}, inst.item_key, inst.purpose,
                               list(inst.private_grading.get("targets") or ()), ran.get("intra"), inst.private_grading.get("bug_line"))
    assert differs is None, (differs, card["id"], inst.item_key)
    return inst


# ── from the starting point to the first exercise (section 8, scenarios 1 to 3) ────────────────

@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_new_learner_who_stops_early_gets_unit_1_and_every_unit_stays_open(s, monkeypatch, policy):
    group(monkeypatch, policy)
    place(s)
    walk(s, BEGINNER)
    page = the_map(s)
    first = page["mira"]["moves"][0]
    assert first["choice"] == "suggestion" and page["suggestion"]["unit"] == "front" and page["suggestion"]["kind"] == "practice"
    assert all(u["open"] for u in page["units"]) and len(page["units"]) == 5
    assert "not how good you are" in page["mira"]["text"]
    suggested(s)
    inst = _inst(s)
    assert inst.item_key.startswith("ub:") and inst.purpose == "practice"        # the basics, not a whole program
    assert "help" in s.view["actions"] and s.view["activity"]["kind"] == "practice"


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_someone_who_stops_on_the_wrong_node_gets_where_to_stop_and_may_choose_unit_5(s, monkeypatch, policy):
    group(monkeypatch, policy)
    place(s)
    walk(s, WALKS_TOO_FAR)
    page = the_map(s)
    assert page["suggestion"]["unit"] == "walk" and page["suggestion"]["operation"] == "removeAtTail"
    five = next(u for u in page["units"] if u["id"] == "compose")
    choices = {m["choice"]: m for m in five["choices"]["moves"]}
    assert set(choices) == {"quick_check", "start", "suggestion"} and "can start Unit 5 now" in five["choices"]["text"]
    go(s, choices["start"])
    run = s.db.get(TeachingRun, s.view["run_id"])
    assert s.view["screen"] == "welcome" and run.focus["unit"] == "compose"
    f = [x for x in facts(s) if x.kind in ("run_started", "unit_chosen")][-1].payload["map"]
    assert (f["choice"], f["followed"]) == ("start", False)                      # a choice, on record as one
    move(s, "start")
    assert on_screen(s)[0].startswith("op:sortList")


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_strong_basics_and_weak_merging_open_with_a_merge_check(s, monkeypatch, policy):
    group(monkeypatch, policy)
    place(s)
    walk(s, WEAK_AT_MERGING)
    page = the_map(s)
    assert (page["suggestion"]["unit"], page["suggestion"]["kind"]) == ("two_pointers", "check")
    suggested(s)
    item, purpose, _ = on_screen(s)
    assert item.startswith("op:mergeSortedLists") and purpose == "challenge"
    assert "help" not in s.view["actions"]                                       # a check has no hints


def test_a_beginner_and_a_strong_learner_begin_with_different_questions(s):
    """The same map, the same policy: only their answers differ."""
    first = {}
    for who, answers in ((s.alice, BEGINNER), (s.bob, WEAK_AT_MERGING)):
        s.current["user"] = who
        place(s)
        walk(s, answers)
        suggested(s)
        inst = _inst(s)
        first[who.username] = (inst.item_key.split(":")[0], inst.purpose, "help" in s.view["actions"], s.view["unit"]["id"] if s.view.get("unit") else None)
    assert first["alice"][:3] == ("ub", "practice", True) and first["bob"][:3] == ("op", "challenge", False)


@pytest.mark.parametrize("policy", ["rule", "agent_memory", "agent"])
@pytest.mark.parametrize("answers", [BEGINNER, WALKS_TOO_FAR, WEAK_AT_MERGING, {}, {"P01": "wrong"}, {"D2": "wrong", "D2a": "wrong"}],
                         ids=["arrows", "stops", "merging", "right", "order", "link"])
def test_what_is_on_screen_is_what_was_suggested(s, monkeypatch, policy, answers):
    group(monkeypatch, policy)
    place(s)
    walk(s, answers)
    ran = rows(s, kind="path")[-1].executed["basis"]["path"]
    suggested(s)
    fits(s, ran)
    for _ in range(4):                                                           # and so it goes on in the lesson
        right(s)
        if "stay" in s.view["actions"]:
            move(s, "stay")
        assert s.view["screen"] == "result"
        row = rows(s, kind="between")[-1]
        card = row.executed["basis"]["path"]
        move(s, "next")
        if card["for"] not in ("review", "move_on"):
            fits(s, card)


# ── the learner's own way ─────────────────────────────────────────────────────

def test_a_quick_check_is_one_question_without_hints_from_that_unit(s):
    place(s)
    walk(s, BEGINNER)
    four = next(u for u in the_map(s)["units"] if u["id"] == "two_pointers")
    go(s, next(m for m in four["choices"]["moves"] if m["choice"] == "quick_check"))
    item, purpose, _ = on_screen(s)
    assert purpose == "challenge" and item.split(":")[1] in ("detectCycle", "mergeSortedLists") and "help" not in s.view["actions"]
    row = rows(s, kind="between")[-1]
    assert (row.trigger, row.executor, row.executed["rule"]) == ("chosen", "learner", "path.quick_check")
    before = gm.get_mastery_map(s.db, s.alice.id, "singly")
    miss(s)                                                                      # one try: it says what happened, and it is over
    assert s.view["screen"] == "result" and s.view["teacher_turn"]["text"]
    after = gm.get_mastery_map(s.db, s.alice.id, "singly")
    assert {k: v.get("attempts") for k, v in dict(before).items()} == {k: v.get("attempts") for k, v in dict(after).items()}


def test_the_other_way_on_is_there_and_both_are_on_record(s):
    place(s)
    walk(s, BEGINNER)
    suggested(s)
    miss(s)
    right(s)
    move(s, "next")
    miss(s)
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    offered = s.view["advice"]
    assert "instead" in s.view["actions"] and offered["instead"]["kind"] != offered["kind"]
    was = rows(s, kind="between")[-1]
    move(s, "instead")
    now = rows(s, kind="between")[-1]
    assert (now.trigger, now.executor) == ("instead", "learner")
    assert now.executed["basis"]["path"]["for"] == offered["instead"]["kind"]
    assert (s.view.get("activity") or {"kind": "continue"})["kind"] == offered["instead"]["kind"]
    fits(s, now.executed["basis"]["path"])
    nav = [f for f in facts(s, "navigated") if f.payload["action"] == "instead"][-1].payload
    assert nav["offered"] == was.executed["basis"]["path"]["id"] and nav["chosen"] == now.executed["basis"]["path"]["id"]


def test_a_plain_unit_card_opens_the_unit_as_before(s):
    """No `choice`: the page of a unit someone opened without any suggestion."""
    place(s)
    walk(s, {})
    agree(s, op="reverseList")
    assert s.view["screen"] == "welcome"
    move(s, "start")
    assert on_screen(s)[0].split(":")[1] in ("deleteEntireList", "reverseList")


def test_skipping_a_check_is_allowed_and_it_is_not_pushed(s):
    place(s)
    walk(s, WEAK_AT_MERGING)
    suggested(s)
    first = on_screen(s)[0]
    move(s, "skip")
    assert s.view["screen"] in ("task", "result")
    shown = [a for a in asked(s) if a[2]]
    assert first not in [a[0] for a in shown[1:3]]


# ── old pages, resends, two tabs ──────────────────────────────────────────────

def test_a_suggestion_that_is_gone_opens_nothing_and_says_what_there_is(s):
    place(s)
    walk(s, BEGINNER)
    old = the_map(s)
    step = old["mira"]["moves"][0]
    suggested(s)
    right(s)                                                                     # that very question is done
    agree(s, op="deleteEntireList")                                              # and they went somewhere else
    runs = s.db.query(TeachingRun).count()
    body = go(s, step, expect=409, receipt=old["receipt"])
    if body["code"] == "unfinished":                                             # a lesson is open: it asks first
        body = go(s, step, expect=409, receipt=old["receipt"], **body["choices"]["go"]["send"])
    assert body["code"] == "changed" and body["title"] and body["moves"], body
    assert s.db.query(TeachingRun).count() == runs
    assert not (PRIVATE_KEYS & set(_keys(body)))


def test_the_same_request_twice_is_one_lesson(s):
    place(s)
    walk(s, WEAK_AT_MERGING)
    page = the_map(s)
    step = page["mira"]["moves"][0]
    body = {"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]}, "receipt": page["receipt"],
            "choice": step["choice"], "card": step["card"]}
    a = s.client.post("/api/teaching/runs", json=body)
    n = len(asked(s))
    b = s.client.post("/api/teaching/runs", json=body)
    assert a.status_code == b.status_code == 200 and a.json()["run_id"] == b.json()["run_id"] and len(asked(s)) == n
    other = s.client.post("/api/teaching/runs", json={**body, "choice": "start", "card": None})      # the same id, another press
    assert other.status_code == 422 and len(asked(s)) == n


def test_a_second_tab_finds_the_same_question(s):
    """The suggestion is pressed in two tabs that both show the map: one lesson, one question."""
    place(s)
    walk(s, WEAK_AT_MERGING)
    page = the_map(s)
    step = page["mira"]["moves"][0]

    def press():
        return s.client.post("/api/teaching/runs", json={
            "request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]},
            "receipt": page["receipt"], "choice": step["choice"], "card": step["card"]})
    one, two = press(), press()
    assert one.status_code == two.status_code == 200, two.text
    assert one.json()["run_id"] == two.json()["run_id"] and one.json()["task"] == two.json()["task"]
    assert [a for a in asked(s) if a[1] == "challenge"].__len__() == 1


def test_an_open_lesson_goes_on_and_says_so(s):
    place(s)
    walk(s, BEGINNER)
    suggested(s)
    task = s.view["task"]
    again = the_map(s)
    assert again["mira"]["kind"] == "continue_lesson" and again["next"] == {"waiting": False, "ask": False, "retry_after_ms": decisions.RETRY_AFTER_MS}
    go(s, again["mira"]["moves"][0])
    assert s.view["task"] == task


# ── Group B: asked once, never waited for ─────────────────────────────────────

def test_group_b_decides_on_the_map_and_reading_it_asks_nobody(s, monkeypatch):
    group(monkeypatch, "agent_memory")
    s.fake.answer = lambda inp: dict(by_the_book(inp), candidate_id=inp["candidates"][1]["id"], decision=inp["candidates"][1]["for"],
                                     target_kc=inp["candidates"][1].get("skill"), reason_code=inp["candidates"][1]["reasons"][0],
                                     expected_observation=inp["candidates"][1]["expect"])
    place(s)
    walk(s, BEGINNER)
    assert len(s.fake.calls) == 1 and s.fake.calls[0]["input"]["kind"] == "path"
    for _ in range(5):
        page = the_map(s)
    assert len(s.fake.calls) == 1
    row = rows(s, kind="path")[-1]
    assert (row.status, row.executor) == ("executed", "agent") and row.executed["candidate"] != row.rule_proposal["candidate"]
    assert page["suggestion"]["card"] == next_step.handle(row.executed["candidate"])
    suggested(s)
    assert fits(s, row.executed["basis"]["path"])


def test_while_it_chooses_the_map_and_the_lesson_can_be_used(s, monkeypatch):
    group(monkeypatch, "agent_memory")
    s.hold()                                                                     # its answer never comes
    place(s)
    walk(s, BEGINNER)
    page = the_map(s)
    assert page["next"]["waiting"] and page["mira"]["kind"] == "waiting" and all(u["open"] for u in page["units"])
    assert page["suggestion"] is None
    choices = next(u for u in page["units"] if u["id"] == "front")
    assert choices["open"]
    agree(s, op="insertAtHead")
    move(s, "start")
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    assert s.view["advice"]["waiting"] and "next" in s.view["actions"]
    code, _ = move(s, "next")                                                    # pressed before the answer: the rule's card, at once
    assert code == 200 and s.view["screen"] == "task"
    late = [r for r in rows(s, kind="between") if r.fallback_reason == "not_ready"]
    assert late and late[-1].executor == "rule"


@pytest.mark.parametrize("case", ["timeout", "refusal", "outage", "not_json", "unknown_card", "made_up_evidence", "wrong_decision",
                                  "code_in_reason"])
def test_every_failure_of_the_planner_runs_the_rules_card(s, monkeypatch, case):
    group(monkeypatch, "agent_memory")
    own = {
        "unknown_card": (lambda inp: dict(by_the_book(inp), candidate_id="cand-check-nothing-order-KC01-2"), "unavailable"),
        "made_up_evidence": (lambda inp: dict(by_the_book(inp), evidence_ids=["S-KC99"]), "evidence_mismatch"),
        "wrong_decision": (lambda inp: dict(by_the_book(inp), decision="move_on"), None),
        "code_in_reason": (lambda inp: dict(by_the_book(inp), reason="They need curr.next = newNode"), "unsafe_content")}
    make, why = own.get(case) or FAILURES[case][:2]
    s.fake.answer = make
    place(s)
    walk(s, WALKS_TOO_FAR)
    row = rows(s, kind="path")[-1]
    assert (row.status, row.executor) == ("executed", "rule") and row.fallback_reason
    assert why is None or row.fallback_reason == why
    assert row.executed["candidate"] == row.rule_proposal["candidate"]
    page = the_map(s)
    assert page["suggestion"]["card"] == next_step.handle(row.rule_proposal["candidate"]) and not page["next"]["waiting"]
    suggested(s)
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    inner = rows(s, kind="between")[-1]
    assert inner.executor == "rule" and inner.fallback_reason
    move(s, "next")
    assert s.view["screen"] == "task"
    assert "curr.next = newNode" not in json.dumps(s.view)


def test_an_answer_after_the_time_limit_is_not_used(s, monkeypatch):
    group(monkeypatch, "agent_memory")
    monkeypatch.setattr(planner, "BUDGET_S", 0.2)
    s.fake.delay = 0.3
    place(s)
    walk(s, BEGINNER)
    row = rows(s, kind="path")[-1]
    assert (row.executor, row.fallback_reason, row.proposal) == ("rule", "timeout", None)
    assert the_map(s)["suggestion"]["card"] == next_step.handle(row.rule_proposal["candidate"])


def test_the_rule_and_a_switched_off_model_call_nobody(s, monkeypatch):
    for who, policy, model in ((s.alice, "rule", "on"), (s.bob, "agent_memory", "off")):
        s.current["user"] = who
        group(monkeypatch, policy)
        monkeypatch.setattr(settings, "tutor_agent_model", model)
        place(s)
        walk(s, WEAK_AT_MERGING)
        suggested(s)
        miss(s)
        onward(s)
        right(s)
        the_map(s)
    assert s.fake.calls == []
    made = rows(s, user=s.bob)
    assert {r.fallback_reason for r in made if r.kind == "path"} == {"model_off"}
    same = [[(r.kind, r.trigger, (r.executed or {}).get("candidate")) for r in rows(s, user=u) if r.kind in ("path", "between")] for u in (s.alice, s.bob)]
    assert same[0] == same[1]                                                    # with the model off, Group B is Group A


def test_in_shadow_mode_the_rule_runs_and_the_planner_is_only_logged(s, monkeypatch):
    group(monkeypatch, "agent_memory")
    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    s.fake.answer = lambda inp: dict(by_the_book(inp), candidate_id=inp["candidates"][-1]["id"], decision=inp["candidates"][-1]["for"],
                                     target_kc=inp["candidates"][-1].get("skill"), reason_code=inp["candidates"][-1]["reasons"][0],
                                     expected_observation=inp["candidates"][-1]["expect"])
    place(s)
    walk(s, BEGINNER)
    ran, side = rows(s, kind="path", status="executed")[-1], [r for r in rows(s, kind="path") if r.mode == "shadow" and r.executor != "rule"]
    assert ran.executor == "rule" and len(s.fake.calls) >= 1
    assert the_map(s)["suggestion"]["card"] == next_step.handle(ran.executed["candidate"])
    logged = [r for r in rows(s, kind="path") if r.id != ran.id]
    assert logged and logged[-1].proposal["candidate_id"] != ran.executed["candidate"], [(r.status, r.executor) for r in side]
    assert all(r.executed is None for r in logged)


def test_a_returning_learner_is_asked_about_once(s, monkeypatch):
    """The switch came on after the answers: nobody was asked yet. Two tabs ask, one decision."""
    group(monkeypatch, "agent_memory")
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    place(s)
    walk(s, WEAK_AT_MERGING)
    assert s.fake.calls == []
    monkeypatch.setattr(settings, "tutor_agent_path", "on")
    page = the_map(s)
    assert page["next"]["ask"] and page["suggestion"] is None and page["mira"]["kind"] == "waiting"
    assert not any(u["suggested"] for u in page["units"]) and all(u["open"] for u in page["units"])       # no hint of the rule's meanwhile
    after = s.client.get("/api/teaching/me/path?asked=true").json()              # the question did not get through: the rule's choice
    assert after["suggestion"]["unit"] == "two_pointers" and not after["next"]["ask"] and not after["next"]["waiting"]
    assert s.fake.calls == [] and rows(s, kind="path") == []                     # reading asks nobody
    for _ in range(3):
        r = s.client.post("/api/teaching/me/path/ask", json={"request_id": str(uuid.uuid4())})
        assert r.status_code == 200, r.text
    assert len(s.fake.calls) == 1 and len(rows(s, kind="path")) == 1
    assert not the_map(s)["next"]["ask"]


def test_asking_is_closed_with_the_switch_and_for_group_a_it_asks_nobody(s, monkeypatch):
    place(s)
    walk(s, BEGINNER)
    r = s.client.post("/api/teaching/me/path/ask", json={"request_id": str(uuid.uuid4())})
    assert r.status_code == 200 and r.json() == {"waiting": False} and s.fake.calls == []
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    assert s.client.post("/api/teaching/me/path/ask", json={"request_id": str(uuid.uuid4())}).status_code == 403


# ── leaving a unit (Phase G) ──────────────────────────────────────────────────

def _until(s, kind, most=20):
    for _ in range(most):
        right(s)
        if "stay" in s.view["actions"]:
            move(s, "stay")
        if s.view["screen"] != "result":
            return False
        if (s.view.get("advice") or {}).get("kind") == kind:
            return True
        move(s, "next")
    return False


def test_the_next_unit_is_named_after_different_questions_and_never_closes_this_one(s):
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    assert _until(s, "move_on")
    n = sum(1 for a in asked(s) if a[1] == "practice")
    checks = [a for a in asked(s) if a[1] == "challenge"]
    assert checks, "it was named without one question on their own in a new format"
    adv = s.view["advice"]
    assert adv["go"]["do"] == "unit" and adv["stay"]["do"] == "next" and "mastered" not in json.dumps(adv).lower()
    assert the_map(s)["units"][0]["progress"]["done"] < the_map(s)["units"][0]["progress"]["total"], n      # not the course's progress
    move(s, "next")                                                              # they stay
    assert s.view["screen"] == "task" and s.db.get(TeachingRun, s.view["run_id"]).focus["unit"] == "front"


def test_going_to_the_unit_mira_names_needs_no_second_question(s):
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    assert _until(s, "move_on")
    go_to = s.view["advice"]["go"]
    old = s.view["run_id"]
    r = s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                  "focus": {"operation": go_to["operation"]}, "choice": "move_on"})
    assert r.status_code == 200, r.text
    assert r.json()["run_id"] != old and s.db.get(TeachingRun, r.json()["run_id"]).focus["unit"] == go_to["unit"]
    assert s.db.get(TeachingRun, old).status in ("finished", "ended", "superseded", "abandoned", "completed")


def test_move_on_is_no_way_around_the_question_about_open_work(s):
    """The word is taken only from a result that really named that unit."""
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    miss(s)
    r = s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                  "focus": {"operation": "insertAtTail"}, "choice": "move_on"})
    assert r.status_code == 409 and r.json()["code"] == "unfinished"


def test_five_right_answers_on_the_same_question_name_no_other_unit(s):
    place(s)
    walk(s, BEGINNER)
    agree(s, op="insertAtHead")
    move(s, "start")
    kinds = []
    for _ in range(5):
        helped(s) if "help" in s.view["actions"] else right(s)                   # right, each time after a hint; a check has none
        if "stay" in s.view["actions"]:
            move(s, "stay")
        kinds.append(s.view["advice"]["kind"])
        move(s, "next")
    assert "move_on" not in kinds


def test_the_end_of_a_lesson_keeps_four_things_apart(s):
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    for _ in range(25):
        right(s)
        if "stay" in s.view["actions"]:
            move(s, "stay")
        if s.view["screen"] != "result":
            break
        move(s, "next")
        if s.view["screen"] == "summary":
            break
    o = s.view["outcomes"]
    assert list(o) == ["session", "course", "verified", "suggested"]
    assert o["session"]["text"] == "20 questions finished."
    verified = s.client.get("/api/teaching/me/progress").json()
    names = [x["name"] for part in ("skills", "operations") for x in verified[part] if x["status"] == "verified"]
    assert ("Topics checked so far" in o["verified"]["text"]) == bool(names), (o["verified"], names)
    assert o["suggested"]["moves"][0]["choice"] == "suggestion"


# ── nobody else's record, nothing private ─────────────────────────────────────

def test_two_learners_never_meet(s, monkeypatch):
    group(monkeypatch, "agent_memory")
    place(s)
    walk(s, BEGINNER)
    alices = the_map(s)
    s.current["user"] = s.bob
    page = the_map(s)
    assert page["suggestion"] is None and page["mira"]["kind"] != "suggested"
    step = alices["mira"]["moves"][0]
    r = s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]},
                                                  "receipt": alices["receipt"], "choice": step["choice"], "card": step["card"]})
    assert r.status_code == 409 and r.json()["code"] == "changed"                # not Bob's suggestion
    place(s)
    walk(s, WEAK_AT_MERGING)
    sent = [c["raw"] for c in s.fake.calls]
    assert "KC01" in sent[0] and '"state":"need"' in sent[0].replace(" ", "")
    assert not any(str(s.alice.id) in x or "alice" in x for x in sent)
    bobs = s.fake.calls[-1]["input"]
    assert all(r["state"] != "need" for r in bobs["skills"])


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_no_payload_gives_an_answer_or_a_code_away(s, monkeypatch, policy):
    group(monkeypatch, policy)
    place(s)
    walk(s, WALKS_TOO_FAR)
    seen = [the_map(s)]
    suggested(s)
    for _ in range(6):
        seen.append(s.view)
        assert not {f"line{i}" for i in range(9)} & {str(v) for v in (s.view.get("activity") or {}).values()}
        miss(s)
        seen.append(s.view)
        right(s)
        seen.append(s.view)
        onward(s)
    for v in seen:
        turn = v.get("teacher_turn") or {}
        assert isinstance(turn.get("question", ""), str)          # Mira's closing question, not the item's own record
        assert not (PRIVATE_KEYS & set(_keys(dict(v, teacher_turn={k: x for k, x in turn.items() if k != "question"}))))
        for text in _texts(v):
            assert "KC" not in text and "cand-" not in text and "reason_code" not in text, text


def _texts(v):
    out = []
    for part in ("advice", "activity", "mira", "outcomes", "teacher_turn"):
        def dig(x):
            if isinstance(x, dict):
                for k, y in x.items():
                    if k in ("text", "title", "note", "label", "says"):
                        if isinstance(y, str):
                            out.append(y)
                    dig(y)
            elif isinstance(x, list):
                for y in x:
                    dig(y)
        dig(v.get(part))
    return out


def test_switched_off_the_page_and_the_record_are_as_before(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    place(s)
    walk(s, WALKS_TOO_FAR)
    page = the_map(s)
    assert "choice" not in json.dumps(page["mira"]["moves"]) and not any(u.get("choices") for u in page["units"])
    agree(s, op="insertAtHead")
    move(s, "start")
    right(s)
    assert s.view.get("advice") is None and s.view.get("activity") is None
    assert not any((r.executed or {}).get("basis", {}).get("path") for r in rows(s) if isinstance((r.executed or {}).get("basis"), dict))
    assert all(r.kind != "path" for r in rows(s))


def test_a_lesson_opened_before_the_switch_goes_on_after_it_and_back(s, monkeypatch):
    """Rolling the switch out, and back, in the middle of a lesson."""
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    right(s)
    monkeypatch.setattr(settings, "tutor_agent_path", "on")
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    onward(s)
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    assert s.view["advice"]["go"]
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    assert s.view.get("advice") is None and "instead" not in s.view["actions"]
    move(s, "next")
    assert s.view["screen"] == "task"
    right(s)
    assert s.view["screen"] == "result"

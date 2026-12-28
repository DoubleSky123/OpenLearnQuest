"""After a unit is done (TA6.6): the next one is the way on, the finished one is there to review, and
nothing that is open is closed or lost on the way. Through the real routes, for both groups."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.teaching import TeachingEvent, TeachingRun
from app.services import curriculum
from app.services.teaching import events as ev, learning_path, next_rules, next_step

from follow_walk import follow, look, open_map, standing, unit_now
from mastery_helpers import master_op, master_units
from path_walk import go, miss, on_screen, place, reads_the_record, right, suggested, switch_on, the_map, walk
from test_teaching_events import agent  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)

FRONT = ("insertAtHead", "removeAtHead", "insertIntoEmpty")
BEGINNER = {"D1": "wrong", "D1a": "wrong"}


@pytest.fixture()
def s(tutor, monkeypatch):
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    tutor.fake.answer = reads_the_record
    tutor.at = timedelta()
    began = ev.now()
    monkeypatch.setattr(ev, "now", lambda: began + tutor.at)
    return tutor


def unit_done(s, unit="front"):
    ops = next(u for u in curriculum.UNITS if u.id == unit).ops
    return all(d for d, _ in standing(s, ops).values())


def finish_unit_1(s, answers=BEGINNER):
    place(s)
    walk(s, answers)
    suggested(s)

    def step(s, n, item, purpose):
        s.at += timedelta(hours=2)
        right(s)
    follow(s, unit_done, most=40, answer=step, finish=True)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    for _ in range(3):                                  # what is still open is asked first
        if look(s)["advice"]["go"]["do"] == "unit":
            return
        move(s, "next")
        step(s, 0, None, None)
    raise AssertionError(s.view["advice"])


def post(s, op, **more):
    return s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": op}, **more})


def count(s, *kinds):
    return s.db.execute(select(func.count()).select_from(TeachingEvent).where(
        TeachingEvent.user_id == s.current["user"].id, TeachingEvent.kind.in_(kinds))).scalar()


def labels(page):
    return [m["label"] for m in page["mira"]["moves"]]


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_next_unit_is_the_main_button_in_the_lesson_and_on_the_map(s, monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    finish_unit_1(s)
    adv = s.view["advice"]
    assert adv["title"] == "Unit 1 is done" and adv["go"]["unit"] == "walk" and adv["go"]["label"] == "Go to Unit 2"
    assert adv["stay"]["label"] == "Review Unit 1" and "Unit 2" in adv["text"]
    page = open_map(s)
    first = page["mira"]["moves"][0]
    assert page["mira"]["title"] == "Unit 1 is done" and "in order without a mistake" in page["mira"]["text"]
    assert first["operation"] == "insertAtTail" and page["suggestion"]["unit"] == "walk"
    assert not any(x.startswith("Continue Unit 1") for x in labels(page)) and "Review Unit 1" in labels(page)
    units = {u["id"]: u for u in page["units"]}
    assert units["walk"]["suggested"] and not units["front"]["suggested"] and units["front"]["open"]["choice"] == "review"
    assert page["unfinished"] is None, "a unit that is done is not work in progress"


def test_going_on_loses_nothing_and_asks_nothing(s):
    finish_unit_1(s)
    old, answers, help_ = s.view["run_id"], count(s, "answer_graded"), count(s, "help_requested", "help_delivered")
    r = post(s, "insertAtTail", choice="move_on")
    assert r.status_code == 200, r.text
    s.view = r.json()
    assert unit_now(s) == "walk"
    run = s.db.get(TeachingRun, old)
    assert run.status != "active" and run.state["finished"], "the old lesson keeps what was done in it"
    assert (count(s, "answer_graded"), count(s, "help_requested", "help_delivered")) == (answers, help_)
    assert unit_done(s)


def test_a_card_on_the_map_opens_the_next_unit_without_a_question_about_leaving(s):
    finish_unit_1(s)
    r = post(s, "deleteEntireList")                      # any other unit: nothing would be lost
    assert r.status_code == 200, r.text


def test_staying_is_a_review_and_the_way_on_stays_there(s):
    finish_unit_1(s)
    old = s.view["run_id"]
    move(s, "next")                                      # "Review Unit 1" beside the main button
    assert s.view["run_id"] == old and s.view["screen"] == "task" and unit_now(s) == "front"
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    assert look(s)["advice"]["go"]["do"] == "unit", "the next unit is still the way on"


def test_a_question_that_is_open_is_never_closed_without_a_yes(s):
    finish_unit_1(s)
    move(s, "next")
    before = s.view["run_id"]
    miss(s)
    r = post(s, "insertAtTail", choice="move_on")
    assert r.status_code == 409 and r.json()["code"] == "unfinished"
    s.view = s.client.get(f"/api/teaching/runs/{before}").json()
    assert s.view["screen"] == "task" and s.view["status"] == "active"
    page = the_map(s)
    assert page["unfinished"] and page["unfinished"]["unit"] == "front"
    assert labels(page)[0].startswith("Continue Unit 1"), "an open question is gone on with first"


def test_review_starts_the_unit_again_when_they_ask_for_it(s):
    finish_unit_1(s)
    page = the_map(s)
    review = next(m for m in page["mira"]["moves"] if m.get("choice") == "review")
    old = s.view["run_id"]
    go(s, review)
    assert unit_now(s) == "front" and s.view["run_id"] != old
    assert unit_done(s), "what was done stays done"


def test_the_same_page_after_a_refresh_and_the_next_day(s):
    finish_unit_1(s)
    adv = s.view["advice"]
    assert look(s)["advice"] == adv
    s.at += timedelta(days=1)
    page = the_map(s)
    assert page["mira"]["title"] == "Welcome back" and "Unit 1 is done" in page["mira"]["text"]
    assert page["mira"]["moves"][0]["operation"] == "insertAtTail"


def test_an_open_mistake_comes_before_the_next_unit(s):
    """Two of three are done; the last ordering of the unit is right, but a skill is still open."""
    place(s)
    walk(s, BEGINNER)
    suggested(s)

    def step(s, n, item, purpose):
        s.at += timedelta(hours=2)
        if item == "op:insertIntoEmpty:ordering" and not getattr(s, "missed", False):
            s.missed = True
            miss(s)
        right(s)
    follow(s, unit_done, most=40, answer=step, finish=True)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    kinds = []
    for _ in range(6):
        kinds.append(look(s)["advice"]["kind"])
        if kinds[-1] == "move_on":
            break
        move(s, "next")
        step(s, 0, on_screen(s)[0], None)
    assert kinds[-1] == "move_on" and set(kinds[:-1]) <= {"check", "practice"}


def test_a_unit_that_is_half_done_goes_on(s):
    place(s)
    walk(s, BEGINNER)
    suggested(s)
    follow(s, lambda s: standing(s, FRONT)["insertAtHead"][0], most=30, finish=True)
    assert not unit_done(s)
    page = the_map(s)
    assert page["mira"]["moves"][0]["label"].startswith("Continue Unit 1") or page["suggestion"]["unit"] == "front"
    assert "is done" not in page["mira"]["title"]


def test_the_last_unit_ends_on_the_map_with_everything_to_review(s):
    place(s)
    walk(s, {})
    user = s.current["user"]
    master_units(s.db, user.id)
    page = the_map(s)
    assert all(u["progress"]["state"] == "done" for u in page["units"])
    assert "All five units are done" in page["mira"]["title"] + page["mira"]["text"] or page["suggestion"]["kind"] == "check"
    assert not any(x.startswith("Start Unit") for x in labels(page)[:1])
    r = post(s, "sortList", choice="review")
    assert r.status_code == 200, r.text
    s.view = s.client.get(f"/api/teaching/runs/{r.json()['run_id']}").json()
    move(s, "start")
    kinds = []
    for _ in range(8):
        s.at += timedelta(hours=2)
        right(s)
        if "stay" in s.view["actions"]:
            move(s, "stay")
        adv = look(s)["advice"]
        kinds.append(adv["kind"])
        if adv["go"]["do"] == "map":
            break
        move(s, "next")
    assert adv["title"] == "All five units are done" and adv["go"]["do"] == "map", kinds
    assert adv["stay"]["label"] == "Review Unit 5"


def test_out_of_order_the_way_on_follows_what_was_shown(s):
    """They began in Unit 3 and it is done. Unit 4 rests on ideas of Unit 2 that nobody has seen from
    them, so the first unit they left out is suggested; every unit stays open to them."""
    place(s)
    walk(s, BEGINNER, stop_at=2)
    if s.view["screen"] != "summary":
        r = s.client.get("/api/teaching/me/path")
        assert r.status_code == 200
    for op in ("deleteEntireList", "reverseList"):
        master_op(s.db, s.current["user"].id, op)
    r = post(s, "deleteEntireList", choice="review")
    if r.status_code == 409:
        r = post(s, "deleteEntireList", choice="review", **r.json()["choices"]["go"]["send"])
    assert r.status_code == 200, r.text
    s.view = s.client.get(f"/api/teaching/runs/{r.json()['run_id']}").json()
    move(s, "start")
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    for _ in range(4):
        adv = look(s)["advice"]
        if adv["go"]["do"] == "unit":
            break
        move(s, "next")
        s.at += timedelta(hours=2)
        right(s)
    assert adv["go"]["do"] == "unit" and adv["title"] == "Unit 3 is done"
    assert adv["go"]["unit"] == "front", adv["go"]
    assert all(u["available"] for u in the_map(s)["units"])


def test_without_the_next_steps_the_map_offers_the_next_unit_first(s, monkeypatch):
    """The ordered map, TUTOR_AGENT_PATH off: the same rule, by the course's own order."""
    finish_unit_1(s)
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    page = the_map(s)
    first = page["mira"]["moves"][0]
    assert first["operation"] == "insertAtTail" and "Unit 1" not in first["label"], labels(page)
    assert "Unit 1 is done" in page["mira"]["text"]


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_finished_unit_opens_again_when_the_course_would_go_over_another_one(s, monkeypatch, policy):
    """After a few questions the course's own rule goes over an earlier unit. "Review Unit 2" still opens Unit 2."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    master_units(s.db, s.current["user"].id, curriculum.UNITS[:2])
    s.db.commit()

    def review():
        unit = next(u for u in open_map(s)["units"] if u["id"] == "walk")["open"]
        go(s, {"do": "lesson", **{k: v for k, v in unit.items() if k in ("operation", "choice")}})
        if s.view["screen"] == "welcome":
            move(s, "start")
        assert s.view["screen"] == "task" and unit_now(s) == "walk"
        return next_step.OP_UNIT[on_screen(s)[0].split(":")[1]]
    assert review() == "walk"
    own = 0
    for _ in range(12):
        op, purpose = on_screen(s)[0].split(":")[1], on_screen(s)[1]
        s.at += timedelta(minutes=20)
        right(s)
        own += purpose == "practice" and next_step.OP_UNIT.get(op) == "walk"
        if own == curriculum.REVIEW_EVERY:                 # the course's next question is from Unit 1 now
            break
        if "stay" in s.view["actions"]:
            move(s, "stay")
        move(s, "next")
    assert own == curriculum.REVIEW_EVERY and review() == "walk"


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_what_is_not_checked_yet_is_reached_from_the_finished_unit_and_each_check_says_where_it_stands(s, monkeypatch, policy):
    """Remove at Head was done and could never be checked. Its unit offers the missing question on the map; the
    page says after each one whether the operation is checked now, and the map says the same."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    place(s)
    walk(s, BEGINNER)
    suggested(s)
    seen = set()

    def step(s, n, item, purpose):                      # Remove at Head goes wrong the first time it is met
        s.at += timedelta(hours=2)
        if "removeAtHead" in item and purpose == "practice" and item not in seen:
            seen.add(item)
            miss(s)
        right(s)
    follow(s, unit_done, most=60, answer=step, finish=True)
    assert standing(s, FRONT)["removeAtHead"] != (True, "verified"), "the walk leaves something to check"

    said = []
    for _ in range(8):
        s.at += timedelta(hours=26)                     # what Mira explained is not asked on the same day
        page = open_map(s)
        unit = next(u for u in page["units"] if u["id"] == "front")
        quick = [m for m in (unit.get("choices") or {}).get("moves") or () if m.get("choice") == "quick_check"]
        if standing(s, FRONT)["removeAtHead"][1] == "verified":
            assert "Remove at Head" not in (unit["verified"]["left"] or "") and "Remove at Head" in unit["verified"]["text"]
            break
        assert "Remove at Head" in unit["verified"]["left"]
        if not quick:                                   # what the mistake left open comes first, by the main button
            assert page["suggestion"]["unit"] == "front", (page["mira"], unit["open"])
        go(s, quick[0] if quick else page["mira"]["moves"][0])
        if s.view["screen"] == "welcome":
            move(s, "start")
        item, purpose = on_screen(s)[:2]
        right(s)
        if purpose in ("practice", "review"):
            assert not quick
            continue
        assert "help" not in s.view["actions"]
        text = s.view["teacher_turn"]["text"]
        now = standing(s, FRONT)["removeAtHead"][1] == "verified"
        assert ("Remove at Head is checked now" in text) == now, (item, text)
        if quick:                                       # this one was about Remove at Head: it says so either way
            assert ("Remove at Head is not checked yet" in text) == (not now), (item, text)
        said.append(now)
        assert "mastered" not in text.lower()
    assert said and said[-1], said


def test_the_words_for_it_are_drafts_for_the_teacher():
    waits = " ".join(str(x) for x in next_rules.load()["waits_for_the_teacher"])
    assert "unit" in waits.lower() and next_rules.check() == []
    assert learning_path.SAYS["suggested:done"][0] == "Unit {number} is done"

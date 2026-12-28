"""TA6.6, the fixes after the simulated learner's walk: what four independent reviews found on December
27 (the code, the evidence, the teaching, the learner's side), as tests that fail on the code they read.
Those about one part alone stand with it: next_step, standing, check_bank, assessment, unit_done."""
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.config import settings
from app.models.teaching import TeachingRun
from app.services import curriculum
from app.services.teaching import events as ev, next_record, next_step, pathway

from follow_walk import open_map
from mastery_helpers import master_units
from path_walk import on_screen, place, right, suggested, the_map, walk
from test_teaching_events import agent  # noqa: F401  (fixture)
from test_teaching_path_follow import lesson, s  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)


def test_each_planted_bug_of_an_operation_is_a_question_of_its_own(s, monkeypatch):
    """A check that was announced went away when another bug of the same operation had been on screen, and
    the learner heard the same announcement again."""
    bugs = [f for f in next_step.every() if f["item"] == "op:insertAtTail:find_bug"]
    assert len(bugs) == 3
    run = SimpleNamespace(user_id=1, module_id="singly", scope="agent_practice")
    for one in bugs:
        monkeypatch.setattr(pathway.next_record, "read", lambda *a, **k: next_step.Record(at=None, seen=frozenset(one["exposures"])))
        for f in bugs:
            card = {"for": "check", "item": f["item"], "skill": f["skill"], "target": f["target"], "intra": f["build"]["intra"]}
            assert pathway.still(s.db, run, card) is (f is not one)


@pytest.mark.parametrize("fast", [False, True])
def test_the_word_about_the_next_unit_is_not_used_up_when_nobody_read_it(s, monkeypatch, fast):
    """Group B's learner presses Next before the planner has answered: the next question opens at once, and
    what the rule would have said was on no page. It is said another time."""
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    s.fake.answer = lambda inp: {"decision": "move_on", "candidate_id": "cand-move_on-walk", "reason_code": "unit_ready"}
    real = pathway.lesson

    def ready(db, run, state, own, **kw):
        step = real(db, run, state, own, **kw)
        if state.get("finished") and not state.get("said_ready"):
            c = next_step.begin(step.rec, next_step.skills(step.rec), "walk", "unit_ready", "move_on")
            step.cards.insert(0, dict(c, id="cand-move_on-walk", kept=[]))
        return step
    lesson(s, monkeypatch, "op:insertAtHead:fill_blank")
    monkeypatch.setattr(pathway, "lesson", ready)
    if fast:
        s.hold()
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    assert bool(s.view["advice"].get("waiting")) is fast
    move(s, "next")
    s.db.expire_all()
    assert bool(s.db.get(TeachingRun, s.view["run_id"]).state.get("said_ready")) is not fast


def test_the_profile_explains_nothing_while_one_of_miras_checks_is_open(s):
    """In another tab: what really happens in the questions that were missed is help."""
    place(s)
    walk(s, {"P04": "stops_on_the_target"})
    page = s.client.get("/api/teaching/me/placement").json()
    assert any(x["happened"] for g in page["groups"] for x in g["items"])
    suggested(s)
    if s.view["screen"] == "welcome":
        move(s, "start")
    assert on_screen(s)[1] == "challenge"
    page = s.client.get("/api/teaching/me/placement").json()
    assert not any(x["happened"] for g in page["groups"] for x in g["items"])


def test_a_unit_that_is_done_says_what_is_not_checked_yet(s):
    place(s)
    walk(s, {})
    before = {u["id"]: u["verified"] for u in the_map(s)["units"]}
    assert all(v["left"] is None for v in before.values()), "nothing is said of a unit they have not done"
    master_units(s.db, s.current["user"].id, curriculum.UNITS[:1])
    s.db.commit()
    front = next(u for u in open_map(s)["units"] if u["id"] == "front")
    assert front["progress"]["state"] == "done" and front["verified"]["text"] is None
    assert front["verified"]["left"].startswith("Not checked yet: ") and "Remove at Head" in front["verified"]["left"]


def test_who_reads_the_profile_every_day_still_gets_a_check(s, monkeypatch):
    """What the profile explains puts a check of that idea off by a day. It explains a missed question again
    until the first lesson, and only once after that: else a daily reader would never be checked on it."""
    began, clock = ev.now(), {"at": timedelta()}
    monkeypatch.setattr(ev, "now", lambda: began + clock["at"])
    place(s)
    walk(s, {"D4": "wrong", "P01": "wrong"})

    def read():
        page = s.client.get("/api/teaching/me/placement").json()
        r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": str(uuid.uuid4()), "receipt": page["receipt"]})
        assert r.status_code == 200, r.text
        return page, [x["number"] for g in page["groups"] for i in g["items"] for x in i["happened"]]

    def told():
        rec = next_record.read(s.db, s.current["user"].id)
        return next_step.told(rec, "KC07")
    first, happened = read()
    assert happened and told()
    clock["at"] = timedelta(days=1)
    assert read()[1] == happened and told(), "no lesson yet: it is there to be read again"
    suggested(s)
    if s.view["screen"] == "welcome":
        move(s, "start")
    right(s)
    clock["at"] = timedelta(days=2, hours=1)
    page, again = read()
    assert not again and not told() and page["since"], "a check may come today"

    def bare(groups):
        return [{**g, "items": [{**i, "happened": []} for i in g["items"]]} for g in groups]
    assert bare(page["groups"]) == bare(first["groups"]), "what the first answers showed is all there"

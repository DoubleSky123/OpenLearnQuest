"""One learner from a missed starting question to a skill that is still there a week later (TA6.6),
through the real routes, for both groups: the walk on which a page said "mastered" for an operation
that was not checked, the profile never said that anything had got better, and a unit that was done
offered itself again. No real model: Group B's planner is path_walk.reads_the_record."""
import json
from datetime import timedelta

import pytest

from app.config import settings
from app.services.teaching import assessment, events as ev

from follow_walk import follow, look, open_map, standing, unit_now
from path_walk import (asked, facts, go, helped, miss, on_screen, place, reads_the_record, right, rows, suggested, switch_on, the_map,
                       walk)
from test_teaching_events import agent  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)

KC07 = "Keeping a way to reach the rest of the list"
FRONT = ("insertAtHead", "removeAtHead", "insertIntoEmpty")
INTERNAL = ("kc0", "kc1", "verified", "provisional", "rubric", "mastered", "misconception", "evidence", "family", "ck:", "op:")


@pytest.fixture()
def s(tutor, monkeypatch):
    switch_on(monkeypatch, settings)
    tutor.fake.answer = reads_the_record
    tutor.at = timedelta()
    began = ev.now()
    monkeypatch.setattr(ev, "now", lambda: began + tutor.at)
    return tutor


def profile(s):
    r = s.client.get("/api/teaching/me/placement")
    assert r.status_code == 200, r.text
    return r.json()


def judged(s, subject):
    return assessment.current(s.db, s.current["user"].id)["judgements"][subject]


def its_row(page, name=KC07):
    rows_ = page["since"]["rows"] + ((page["since"]["also"] or {}).get("rows") or [])
    return next((r for r in rows_ if r["name"] == name), None)


def reader(page):
    """What a page says, without its codes."""
    if isinstance(page, dict):
        return " ".join(reader(v) for k, v in page.items() if k not in ("receipt", "code", "ref", "version", "id", "item", "operation", "card",
                                                                       "reason_code", "choice", "kind", "screen", "questions", "report", "attempt"))
    return " ".join(map(reader, page)) if isinstance(page, list) else page if isinstance(page, str) else ""


def plain(page):
    text = reader(page).lower()
    assert "{" not in text, text[max(0, text.find("{") - 80):][:160]
    assert not [w for w in INTERNAL if w in text], [w for w in INTERNAL if w in text]


def hours(s, n):
    s.at += timedelta(hours=n)


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_from_a_missed_starting_question_to_a_later_review(s, monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    # 1 to 3: both questions about keeping the rest are missed, and that is what is suggested
    place(s)
    walk(s, {"D4": "wrong", "P01": "wrong"})
    before = profile(s)
    assert "since" not in before and "baseline" not in before                      # nothing to compare yet
    weak = next(g for g in before["groups"] if g["key"] == "needs_practice")
    assert KC07 in [i["name"] for i in weak["items"]]
    page = the_map(s)
    assert page["mira"]["moves"][0]["choice"] == "suggestion"
    suggested(s)
    card = on_screen(s)[2]
    assert card["skill"] == "KC07", card

    # 4 and 5: a mistake, then a hint. Right with help is no proof
    miss(s)
    helped(s)
    j = judged(s, "KC07")
    assert j["result"] != "verified" and not j["accepted_ids"]
    now = profile(s)
    row = its_row(now)
    assert row["start"] == {"code": "needs_practice", "label": "Needs practice"} and not row["improved"]
    assert row["now"]["code"] in ("open", "practising") and row["later"] is None
    assert [g for g in now["groups"]] == [g for g in before["groups"]], "the first answers stay as they were"
    plain(now)

    # 6 to 8: new questions of different kinds, until the skill is checked
    seen = []

    def step(s, n, item, purpose):
        hours(s, 2.2)
        seen.append(judged(s, "KC07")["result"])
        right(s)
    def checked(s):
        return judged(s, "KC07")["result"] == "verified"

    def unit_1(s):
        return all(d for d, _ in standing(s, FRONT).values())

    def skill_is_checked():
        j = judged(s, "KC07")
        assert "provisional" in seen
        assert len(j["coverage"]["families"]) >= 3 and j["coverage"]["transfer"]
        row = its_row(profile(s))
        assert row["start"]["code"] == "needs_practice" and row["improved"]
        assert row["now"] == {"code": "checked", "label": "Checked", "text": "Right on your own, in new questions of different kinds."}
        assert row["later"]["code"] == "not_due" and row["later"]["label"].startswith("From ")

    def unit_is_done():
        """12 and 13: the next unit is the way on, and nothing is lost there."""
        done = {op for op, x in standing(s).items() if x[0]}
        assert done == set(FRONT)
        pending = []
        while (adv := look(s)["advice"])["go"]["do"] != "unit":              # a check that is still open comes first, and only that
            assert adv["kind"] in ("check", "practice") and len(pending) < 3, (adv, pending)
            pending.append(adv["kind"])
            move(s, "next")
            hours(s, 2.2)
            right(s)
        assert adv["go"]["do"] == "unit" and adv["go"]["unit"] == "walk" and adv["stay"]["label"] == "Review Unit 1"
        page = open_map(s)
        first = page["mira"]["moves"][0]
        assert page["suggestion"]["unit"] == "walk" and first["operation"] == "insertAtTail" and first["label"] in ("Start Unit 2", "Start the check")
        assert "Unit 1 is done" in page["mira"]["title"] + page["mira"]["text"]
        assert any(m.get("choice") == "review" for m in page["mira"]["moves"])
        kept, old = {k: judged(s, k)["result"] for k in ("KC07", *(f"op:{op}" for op in FRONT))}, s.view["run_id"]
        go(s, first)
        assert s.view["run_id"] != old and unit_now(s) == "walk"
        assert {k: judged(s, k)["result"] for k in kept} == kept
        assert {op for op, x in standing(s).items() if x[0]} == done
        plain(the_map(s))
    todo = [(checked, skill_is_checked), (unit_1, unit_is_done)]
    while todo:                                                   # whichever comes first on this learner's way
        if not any(is_so(s) for is_so, _ in todo):
            follow(s, lambda s: any(is_so(s) for is_so, _ in todo), most=40, answer=step, finish=True)
        if "stay" in s.view["actions"]:
            move(s, "stay")
        now_so = [x for x in todo if x[0](s)]
        for x in now_so:
            x[1]()
            todo.remove(x)

    # 9 to 11: eight days later the review is due, one new question answers it
    if s.view["screen"] == "welcome":
        move(s, "start")
    right(s)
    s.at += timedelta(days=8)
    row = its_row(profile(s))
    assert row["now"]["code"] == "checked" and row["later"] == {"code": "due", "label": "Time for it now"}
    follow(s, lambda s: judged(s, "KC07")["retention"]["status"] == "retained", most=60, answer=step)
    assert judged(s, "KC07")["retention"]["status"] == "retained"
    now = profile(s)
    row = its_row(now)
    assert row["start"]["code"] == "needs_practice" and row["now"]["code"] == "checked"
    assert row["later"]["code"] == "retained" and row["later"]["label"].startswith("Still right on your own on ")
    assert now["mira"]["title"] == "Then and now" and "later review" in now["mira"]["text"]
    assert now["groups"] == before["groups"]
    plain(now)

    # 14: what it rests on is taken out: the page says so at once, and not that they made a mistake
    kept = judged(s, "KC07")["accepted_ids"]
    from app.models.teaching import LearningEvidence
    gone = sorted({s.db.get(LearningEvidence, x).instance_id for x in kept})
    assessment.invalidate(s.db, gone, reason="Two right answers", by="QA")
    assert judged(s, "KC07")["result"] != "verified"
    now = profile(s)
    row = its_row(now)
    assert row["now"]["code"] != "checked" and row["later"] is None and row["start"]["code"] == "needs_practice"
    assert "went wrong since" not in row["now"]["text"], "the miss was before the check"
    assert now["groups"] == before["groups"]
    plain(now)

    if policy == "rule":
        assert not s.fake.calls, "Group A never asks a model"
        assert not [r for r in rows(s) if r.executor == "agent"]
    assert facts(s, "placement_ended") and asked(s)


CLAIMS = ("got it right", "right on your own in", "right with help", "were right", "was right")


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_after_a_first_mistake_no_page_says_that_it_went_right(s, monkeypatch, policy):
    """The profile was read, the first question went wrong and the learner looks at the profile before another
    try. It said "Right with help, or on a question you had seen before"."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    place(s)
    walk(s, {"D4": "wrong", "P01": "wrong"})
    page = profile(s)
    r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": "confirm-page-1", "receipt": page["receipt"]})
    assert r.status_code == 200 and r.json()["recorded"]
    suggested(s)
    miss(s)

    def says(page):
        return [w for w in CLAIMS if w in reader(page).lower()]
    page = profile(s)
    row = its_row(page)
    assert row["now"] == {"code": "open", "label": "To try again", "text": "It has not come right yet. You can try again, and a hint is there if you want one."}
    assert not says(page["since"]) and not says(page["mira"]) and "You are working on it" in page["mira"]["text"]
    lesson = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    skill = next(x for x in s.client.get("/api/teaching/me/progress").json()["skills"] if x["id"] == "KC07")
    assert not says(the_map(s)["mira"]) and not says(lesson.get("advice") or {}) and not says(lesson["teacher_turn"])
    assert skill["status"] == "learning" and "Nothing done fully on your own yet" in skill["says"] and not skill["sources"]

    right(s)                                              # Mira explained the mistake, so this is right with help
    row = its_row(profile(s))
    assert row["now"]["code"] == "practising" and row["now"]["text"] == "You got it right with help. A new one on your own comes next."
    assert not row["improved"]
    plain(profile(s))
    if policy == "rule":
        assert not s.fake.calls

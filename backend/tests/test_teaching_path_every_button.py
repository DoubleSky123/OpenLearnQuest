"""A learner who presses anything there is to press (TA6.6 Phases E to G): from a starting point
through lessons, the map and back, with random but repeatable choices. No page may offer a button
that fails, a check never has help, and what is on record adds up at every step."""
import json
import os
import random
import re
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import LearnerProfile, TeachingEvent
from app.services.teaching import assessment, next_step, projection, teacher_path

import path_walk as pw
from path_walk import go, on_screen, place, reads_the_record, switch_on, the_map
from test_teaching_admin import TEACHER_ONLY
from test_teaching_events import _inst, _keys, agent  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)

QUESTIONS = ("what does this line do?", "give me a hint", "is my answer right?", "I am lost", "tell me the answer")
STEPS = 55


def _any(rng):
    """A planner that takes any card it is offered: every card must be one that can be carried out."""
    def answer(inp):
        cards = inp.get("candidates") or []
        if cards and "for" in cards[0]:
            return pw._say(inp, rng.choice(cards))
        return reads_the_record(inp) if cards and "skills" in inp else {"not": "an answer"}
    return answer


def _press(s, rng, map_move):
    """One thing this learner does now."""
    v = s.view
    actions = v["actions"]
    if v["screen"] == "summary" or not actions or rng.random() < 0.04:
        moves = the_map(s)
        found = [m for m in moves["mira"]["moves"] if m["do"] == "lesson"]
        found += [m for u in moves["units"] for m in ((u.get("choices") or {}).get("moves") or [])]
        step = rng.choice(found or [{"do": "lesson", "operation": moves["units"][0]["open"]["operation"]}])
        map_move.append(step["label"] if "label" in step else "unit")
        r = s.client.post("/api/teaching/runs", json={
            "request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]},
            "receipt": moves["receipt"], **{k: step[k] for k in ("choice", "card") if k in step}})
        if r.status_code == 409 and r.json().get("code") == "unfinished":
            send = r.json()["choices"]["go"]["send"]
            r = s.client.post("/api/teaching/runs", json={
                "request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]},
                "receipt": moves["receipt"], **{k: step[k] for k in ("choice", "card") if k in step}, **send})
        assert r.status_code in (200, 409), r.text
        if r.status_code == 200:
            s.view = s.client.get(f"/api/teaching/runs/{r.json()['run_id']}").json()
        else:
            assert r.json().get("code") == "changed", r.text
        return "map"
    if v["screen"] == "task" and rng.random() < 0.12:
        r = s.client.post(f"/api/teaching/runs/{v['run_id']}/questions", json={
            "request_id": str(uuid.uuid4()), "revision": v["revision"], "instance_id": v["task"]["instance_id"],
            "text": rng.choice(QUESTIONS)})
        assert r.status_code in (200, 202, 409), r.text
        s.view = s.client.get(f"/api/teaching/runs/{v['run_id']}").json()
        return "ask"
    rare = ("pause", "skip", "finish")
    action = rng.choices(actions, [0.3 if a in rare else 5 if a == "submit" else 1 for a in actions])[0]
    if action == "submit":
        right = rng.random() < 0.6
        priv = _inst(s).private_grading
        ans = pw._own(s, right) if priv["source"] in ("ub", "pb") else pw.answer(s) if right else pw.wrong_choice(s)
        move(s, "submit", ans)
    else:
        iid = (v.get("task") or {}).get("instance_id")
        move(s, action, **({"instance_id": iid} if iid else {}))            # the page names the exercise it shows
    return action


def _holds(s):
    v = s.view
    if v["screen"] == "task" and v.get("activity") and v["activity"]["kind"] == "check":
        assert "help" not in v["actions"] and "animate" not in v["actions"]
        assert on_screen(s)[1] in (next_step.CHECK, next_step.TRANSFER)
    page = json.dumps({k: x for k, x in v.items() if k != "milestones"})          # a milestone names its skill by id
    assert not re.search(r"KC\d\d", page) and "misconception" not in page and not (TEACHER_ONLY & set(_keys(v)))
    seqs = [e for e in s.db.execute(select(TeachingEvent.seq).where(TeachingEvent.user_id == s.alice.id)
                                    .order_by(TeachingEvent.seq)).scalars()]
    assert seqs == list(range(1, len(seqs) + 1))


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
@pytest.mark.parametrize("seed", range(int(os.environ.get("LEARNERS", 6))))
def test_no_button_fails_whatever_is_pressed(tutor, monkeypatch, policy, seed):
    s = tutor
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    rng = random.Random(seed)
    s.fake.answer = _any(rng)
    did, mapped, short = [], [], assessment._caught_up

    def caught_up(db, profile, version, manifest):               # the look in the middle of a request, against a full replay
        led = short(db, profile, version, manifest)
        if led is not None:
            whole = assessment.replay(assessment._events(db, profile.user_id, profile.module_id, profile.scope), version, manifest)
            assert led == whole.led
            looks.append(1)
        return led
    looks = []
    monkeypatch.setattr(assessment, "_caught_up", caught_up)
    place(s)
    for _ in range(STEPS):
        did.append(_press(s, rng, mapped))
        try:
            _holds(s)
        except AssertionError as e:
            raise AssertionError(f"after {did[-6:]} on {s.view['screen']}: {e}") from e
    s.db.expire_all()
    p = s.db.execute(select(LearnerProfile).where(LearnerProfile.user_id == s.alice.id)).scalar_one()
    replay = projection.check(s.db, p)
    assert replay["state_equal"] and not replay["evidence_missing"] and not replay["evidence_extra"], replay
    judged = assessment.check(s.db, p)
    assert judged["state_equal"] and judged["records_equal"], judged
    w = teacher_path.read(s.db, s.alice.id)                                      # and a teacher can read all of it
    assert w["steps"] and all(x["served"] is None or x["served"]["as_named"] is not False for x in w["steps"])
    assert looks and "submit" in did and (mapped or "next" in did)

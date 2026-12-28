"""Helpers for the tests of what Mira suggests next (TA6.6 Phases E to G): opening units from the
learning map, answering, and two made-up planners for Group B.

`by_the_book` takes the server's first card. `reads_the_record` is a rule in a model's clothes: it
looks only at what the planner was sent (its cards, the skill counts, the teaching memory) and
changes its choice when those change. It shows that history reaches the planner and that its
choice is carried out. It says nothing about what a real model would choose, or whether that
helps anyone.
"""
import uuid

from sqlalchemy import select

from app.models.teaching import TeachingDecision, TeachingInstance

from placement_walk import agree, choose, facts, key, one, pick, place, walk  # noqa: F401
from test_teaching_events import _inst, answer
from test_teaching_planner import move


def switch_on(monkeypatch, settings):
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    monkeypatch.setattr(settings, "tutor_agent_map", "open")
    monkeypatch.setattr(settings, "tutor_agent_path", "on")


# ── the map ────────────────────────────────────────────────────────────────────

def the_map(s):
    r = s.client.get("/api/teaching/me/path")
    assert r.status_code == 200, r.text
    return r.json()


def go(s, step, expect=200, **more):
    """One press on a move of the map or a summary, as the page does it: with that page's receipt."""
    assert step["do"] == "lesson", step
    body = {"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]},
            "receipt": the_map(s)["receipt"], **{k: step[k] for k in ("choice", "card") if k in step}, **more}
    r = s.client.post("/api/teaching/runs", json=body)
    assert r.status_code == expect, r.text
    if expect == 200:
        s.view = r.json()
        s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    return r.json()


def suggested(s, **more):
    """Follow Mira's suggestion on the map."""
    return go(s, the_map(s)["mira"]["moves"][0], **more)


# ── a question ─────────────────────────────────────────────────────────────────

def on_screen(s):
    """What is asked, by the server's own record: (item, purpose, its card)."""
    inst = _inst(s)
    return inst.item_key, inst.purpose, inst.private_grading.get("path")


def _own(s, right=True):
    """An answer to one of Unit 1's short questions."""
    priv = _inst(s).private_grading
    own = priv["answer"] if right else next(iter(priv["errors"]))
    return {"kind": "choice", "option_id": {lab: oid for oid, lab in (priv.get("ids") or {}).items()}.get(own, own)}


def right(s):
    """The question on screen, right, to its end."""
    while s.view["screen"] == "task":
        move(s, "submit", _own(s) if _inst(s).private_grading["source"] == "ub" else answer(s))
        if s.view["screen"] == "help":
            move(s, "continue")


def wrong_choice(s, mid=None):
    """A wrong answer for the step on screen; `mid`: one that shows this mistake."""
    priv = _inst(s).private_grading
    if priv["source"] == "ub":
        return _own(s, right=False)
    if mid and priv["source"] == "game" and priv["qtype"] == "fill_blank":
        from app.services.teaching import grading
        from test_teaching_events import _state
        t = grading.open_target(priv, _state(s)["progress"])
        for oid in priv["slots"][t]["labels"]:
            if mid in ((priv.get("tags") or {}).get(t) or {}).get(oid, []):
                return {"kind": "blank", "slot_id": t, "option_id": oid}
    return answer(s, right=False)


def miss(s, mid=None):
    """One wrong answer on the step on screen."""
    move(s, "submit", wrong_choice(s, mid))


def helped(s):
    """One hint on the step on screen, then right to the end."""
    move(s, "help")
    if s.view["screen"] == "help":
        move(s, "continue")
    right(s)


def onward(s):
    """Past a result: keep the question type, then the next question."""
    if "stay" in s.view["actions"]:
        move(s, "stay")
    move(s, "next")


def rows(s, user=None, **where):
    q = select(TeachingDecision).where(TeachingDecision.user_id == (user or s.current["user"]).id)
    for k, v in where.items():
        q = q.where(getattr(TeachingDecision, k) == v)
    return list(s.db.execute(q.order_by(TeachingDecision.created_at)).scalars())


def asked(s, user=None):
    """Every question put on screen, oldest first: (item, purpose, what it was for)."""
    q = (select(TeachingInstance).where(TeachingInstance.user_id == (user or s.current["user"]).id,
                                        TeachingInstance.issued_at.isnot(None)).order_by(TeachingInstance.issued_at))
    return [(i.item_key, i.purpose, (i.private_grading.get("path") or {}).get("for")) for i in s.db.execute(q).scalars()]


# ── two planners that are no model ─────────────────────────────────────────────

def _say(inp, card, reason=None, why="", evidence=()):
    return {"schema_version": "3", "decision": card["for"], "candidate_id": card["id"], "target_kc": card.get("skill"),
            "hypotheses": [], "evidence_ids": list(evidence), "reason_code": reason or card["reasons"][0], "reason": why,
            "expected_observation": card["expect"]}


def by_the_book(inp):
    return _say(inp, inp["candidates"][0])


def reads_the_record(inp):
    """A skill missed again and again gets practice; one that was right after help gets a check;
    one settled in two kinds of question is left; else the unit goes on."""
    cards, skills = inp["candidates"], {r["skill"]: r for r in inp["skills"]}

    def of(kind, kc=None):
        return next((c for c in cards if c["for"] == kind and (kc is None or c.get("skill") == kc)), None)
    open_ = sorted((r for r in skills.values() if r["state"] in ("need", "open")), key=lambda r: (-r["missed"], r["skill"]))
    for r in open_:
        want = "practice" if r["missed"] >= 2 or r.get("repeated") else "check"
        c = of(want, r["skill"]) or of("practice", r["skill"])
        if c:
            return _say(inp, c, why=f"{r['skill']}: missed {r['missed']}, with help {r['helped']}.", evidence=[r["id"]])
    strong = sum(r["state"] in ("shown", "checked") for r in skills.values()) >= 4
    c = (of("move_on") if strong else None) or (of("check") if strong else None) or of("continue") or cards[0]
    return _say(inp, c, why="Nothing is open.")

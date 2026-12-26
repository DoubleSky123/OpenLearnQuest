"""Walks a placement-first run through the real routes, for tests (TA6.6 Phase B).

Synthetic learners only. A learner is what they do at each question: `right`, `wrong` (a real
wrong choice), `unsure`, `skip`, or the bank's own word for one wrong choice. What they pick is
read from the server's private answer key, the way a test may and a page never can.
"""
import json
import uuid

from sqlalchemy import func, select

from app.models import GameSession, Mastery, Mistake, QuestionAttempt, User
from app.models.teaching import LearningEvidence, TeachingEvent, TeachingInstance, TeachingRun
from app.services.teaching import placement_first, projection
from app.services.teaching import placement_engine as engine
from app.services.teaching.contracts import LEFT

from test_teaching_events import _inst, answer

# question -> what they do there (right when not named), and how many questions that makes.
LEARNERS = {
    "all right": {},
    "cannot read arrows": {"D1": "wrong", "D1a": "wrong"},
    "the demo's mixed answers": {"D2": "wrong"},
    "stops on the wrong node": {"P04": "stops_on_the_target"},
    "strong, weak at merging": {"P08": "both_move_on"},
    "not sure": {"D1": "unsure", "P04": "unsure", "P03": "unsure", "P07": "unsure"},
    "skips two": {"P01": "skip", "P05": "skip"},
    "cannot walk": {"P04": "wrong", "P03": "wrong", "D3": "wrong"},
    "misses many": {"D1": "wrong", "P01": "wrong", "D2": "wrong", "P04": "wrong", "P03": "wrong", "D3": "wrong"},
    "skips everything": {q: "skip" for q in ("D1", "D1a", "P01", "D2", "P04", "P05", "P07")},
}


def place(s, expect=200, op=None, restart=False, request_id=None):
    """Open "Find your starting point" (`op`: from that operation's unit card)."""
    body = {"request_id": request_id or str(uuid.uuid4()), "intent": "placement", "restart": restart}
    if op:
        body["focus"] = {"operation": op}
    r = s.client.post("/api/teaching/runs", json=body)
    assert r.status_code == expect, r.text
    if expect == 200:
        s.view = r.json()
    return r


def ask(s, op=None, expect=409, intent="lesson", **more):
    """One request to open a unit (or a starting point), whatever comes back."""
    body = {"request_id": str(uuid.uuid4()), "intent": intent, **more}
    if op:
        body["focus"] = {"operation": op}
    r = s.client.post("/api/teaching/runs", json=body)
    assert r.status_code == expect, r.text
    return r


def agree(s, intent="lesson", op=None, **more):
    """Open something the way a page does: when the server asks before work is closed, the same
    request again with the yes it gave. Returns the question it asked, or None."""
    body = {"intent": intent, **({"focus": {"operation": op}} if op else {}), **more}

    def post(**yes):
        return s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), **body, **yes})
    r = post()
    asked = r.json() if r.status_code == 409 else None
    if asked is not None:
        assert asked.get("code") == "unfinished", asked
        r = post(**asked["choices"]["go"]["send"])
    assert r.status_code == 200, r.text
    s.view = r.json()
    return asked


def choose(s, op="insertAtHead", **more):
    """Choose a unit (`agree`)."""
    return agree(s, op=op, **more)


def key(s):
    """The question on screen, short: D1, P04, ... (None: no question)."""
    return (s.view.get("task") or {}).get("key")


def pick(s, how="right"):
    """The answer body for the question on screen."""
    inst = _inst(s)
    priv = inst.private_grading
    if priv["source"] != "pb":
        return answer(s, right=how == "right", lab_pick="unsure" if how == "unsure" else None)
    if how == "right":
        own = priv["answer"]
    elif how == "unsure":
        own = "unsure"
    elif how == "wrong":
        own = next(iter(priv["errors"]))
    else:
        own = next(c for c, e in priv["errors"].items() if e == how)
    on_page = {lab: oid for oid, lab in (priv.get("ids") or {}).items()}
    return {"kind": "choice", "option_id": on_page.get(own, own)}


def one(s, how="right"):
    """Answer or skip the question on screen."""
    if how == "skip":
        s.act("skip")
    else:
        s.act("submit", pick(s, how))


def walk(s, learner=None, stop_at=None, each=None):
    """Go through the questions as `learner` does, until the end or until question `stop_at` is
    on screen. Returns the questions asked, in order. `each(s)` runs after every move."""
    seen, learner = [], learner or {}
    if s.view["screen"] == "welcome":
        s.act("start")
        if each:
            each(s)
    while s.view["screen"] == "task" and key(s) != stop_at:
        seen.append(key(s))
        one(s, learner.get(key(s), "right"))
        if each:
            each(s)
    return seen


def facts(s, *kinds, user=None):
    user = user or s.current["user"]
    q = select(TeachingEvent).where(TeachingEvent.user_id == user.id)
    if kinds:
        q = q.where(TeachingEvent.kind.in_(kinds))
    return list(s.db.execute(q.order_by(TeachingEvent.seq)).scalars())


def run_of(s) -> TeachingRun:
    return s.db.get(TeachingRun, s.view["run_id"])


def attempts(s, user=None):
    return placement_first.history(s.db, (user or s.current["user"]).id, "singly", "agent_practice")


def outcome(s, user=None):
    """The one outcome of the last attempt."""
    return attempts(s, user)[-1]["outcome"]


def from_every_fact(s):
    """The last attempt, rebuilt from the whole record as anyone may export it, not only from the
    kinds of facts the server looks up."""
    return placement_first.attempts([projection.as_event(e) for e in facts(s)])[-1]


def withdrawn(s, before=None) -> dict:
    """Every showing of a question that this learner's corrections name (with `before`: only the
    corrections already on record at that fact) -> its question. Read from the facts here, not
    through the code under test."""
    ids = {i for e in facts(s, "evidence_invalidated") if before is None or e.seq < before
           for i in e.payload["instance_ids"]}
    return {i: s.db.get(TeachingInstance, i).item_key for i in ids}


def made_again(s, a):
    """The outcome of an ended attempt, made again from its answers, the versions it recorded and
    the questions withdrawn by then. Who ended it and what was left open are read from the request
    that ended it (a button, a unit on the map, or an answer after which nothing was left to ask),
    nothing from the outcome."""
    rules, bank = placement_first.files(a)
    (over,) = [e for e in facts(s, "placement_ended") if e.payload.get("attempt") == a["id"]]
    gone = withdrawn(s, before=over.seq)
    log, barred = placement_first.marked(a["log"], gone), set(gone.values())
    request = [e for e in facts(s) if (e.run_id, e.revision) == (over.run_id, over.revision)]
    pressed = [e for e in request if e.kind == "navigated" and e.payload["action"] in ("finish", "skip")]
    chose = [e for e in request if e.kind == "unit_chosen"]
    ended = engine.by_learner(log, unit=bool(chose)) if pressed or chose else engine.next_move(rules, bank, log, barred)
    left = [s.db.get(TeachingInstance, e.instance_id).item_key for e in request
            if e.kind == "item_closed" and e.payload["reason"] in LEFT]
    return engine.outcome(rules, bank, log, ended, left_open=left[0] if left else None, barred=barred)


def the_record_agrees(s):
    """The run's state and the facts tell one story: the attempt rebuilt from the facts alone is
    the one the run works on, and the outcome it recorded is the one its answers give."""
    at, last = run_of(s).state["attempt"], attempts(s)[-1]
    assert at["id"] == last["id"] and at["status"] == last["status"]
    assert {k: at[k] for k in ("version", "bank", "rules")} == {k: last[k] for k in ("version", "bank", "rules")}
    if "log" in at:                                   # a run that is a lesson by now keeps a reference only
        # the run marks a withdrawn question at its next step: until then the facts know more
        assert placement_first.marked(at["log"], withdrawn(s)) == last["log"]
        assert at["examples"] == last["examples"] and at["preferred"] == last["preferred"]
    whole = from_every_fact(s)
    assert {k: whole[k] for k in whole if not k.endswith("_at")} == {k: last[k] for k in last if not k.endswith("_at")}
    if last["status"] == placement_first.ENDED:
        again = json.loads(json.dumps(made_again(s, last)))
        assert again == {k: last["outcome"][k] for k in again}


XP = {"alice": 50}                                    # what the shared fixture starts them with (others: 0)


def course_untouched(s, user=None):
    """No grade, no XP, no mastery, no mistake, no sample: what placement must never leave."""
    user = user or s.current["user"]
    for model in (QuestionAttempt, Mistake, Mastery):
        assert s.db.execute(select(func.count()).select_from(model)).scalar() == 0, model.__name__
    assert s.db.execute(select(func.count()).select_from(GameSession)).scalar() == 0
    account = s.db.get(User, user.id)
    s.db.refresh(account)
    assert account.xp == XP.get(account.username, 0)
    rows = list(s.db.execute(select(LearningEvidence).where(LearningEvidence.user_id == user.id)).scalars())
    assert not [r for r in rows if r.counted or r.eligible or r.misconception_id]
    assert {r.classification for r in rows} <= {"diagnostic", "context", "unknown", *(["invalid"] if withdrawn(s) else [])}
    assert not [r for r in rows if r.target_id.startswith("pb:")]
    return rows

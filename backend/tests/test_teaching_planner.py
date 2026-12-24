"""Tutor Agent TA5: the model's planner proposes, the server decides (doc 7.3, 8.1, 8.4).

A fake model stands in for Haiku. Every way the planner can fail (a timeout, a
refusal, a 429, an outage, text that is not the schema, a resource or a piece of
evidence it was never given, help after "I'll fix it myself", the finished program
before it may be shown, a reply after the budget) ends in the rule's own proposal,
computed from the same eligible set: the student never sees a broken decision, and
the record says what failed. The model is never called inside a request's
transaction, at most once per trigger; a move made while it thinks makes its answer
stale; a next item asked for ahead and not ready is decided by the rule at once; a
decision left waiting past its deadline is finished by the rule when the student comes
back; an offline replay re-checks stored proposals without calling the model.
"""
import copy
import json
import time
import uuid
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingRun
from app.services import anthropic_client
from app.services.teaching import actions as A
from app.services.teaching import candidates as C
from app.services.teaching import catalog, decisions, guards, memory, planner, policies

from test_teaching_events import _inst, _script, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_policy import buttons, facts, item, pick

REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
BASE = {"schema_version": "1", "candidate_id": None, "target_kc": None, "hypotheses": [], "evidence_ids": [],
        "reason": "One small step.", "expected_observation": "picks_null"}


class NoClose:
    """resolve's own session = the test's (SQLite in memory), never closed by it."""

    def __init__(self, s):
        self._s = s

    def __getattr__(self, k):
        return getattr(self._s, k)

    def close(self):
        pass


def default_answer(inp):
    """What a sensible planner says: the first card / resource it was offered."""
    cands, allowed = inp.get("candidates") or [], inp["allowed_actions"]
    if inp["kind"] == "between":
        c = next((c for c in cands if "practice" in c["purposes"]), None)
        if c is None:
            return dict(BASE, action="finish", reason_code="finish_plan")
        return dict(BASE, action="practice", candidate_id=c["id"], reason_code="practice_next")
    if "offer" in allowed and cands:
        return dict(BASE, action="offer", candidate_id=cands[0]["id"], reason_code="offer_help")
    for a in ("back", "retry"):
        if a in allowed:
            return dict(BASE, action=a, reason_code="return_to_task" if a == "back" else "retry_own")
    return dict(BASE, action="pause", reason_code="pause_break")


class FakeModel:
    """The planner's client. `answer(inp)` returns a dict (the JSON reply), a str (raw
    text), "REFUSE", or an exception to raise; `delay` sleeps before answering."""

    def __init__(self):
        self.calls = []
        self.answer = default_answer
        self.delay = 0.0
        self.messages = self

    def create(self, **kw):
        inp = json.loads(kw["messages"][0]["content"])
        self.calls.append({"input": inp, "raw": kw["messages"][0]["content"],
                           "kw": {k: v for k, v in kw.items() if k != "messages"}})
        if self.delay:
            time.sleep(self.delay)
        out = self.answer(inp)
        if isinstance(out, Exception):
            raise out
        usage = SimpleNamespace(input_tokens=900, output_tokens=40)
        if out == "REFUSE":
            return SimpleNamespace(content=[], stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"),
                                   usage=usage)
        text = out if isinstance(out, str) else json.dumps(out)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn", usage=usage)

    def kinds(self):
        return [(c["input"]["kind"], c["input"]["trigger"]) for c in self.calls]


@pytest.fixture()
def tutor(agent, monkeypatch):
    """`agent` with TUTOR_AGENT_MODE=on, the agent_memory policy and the fake model.
    `s.hold()` stops resolving after the response (the test resolves by hand)."""
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    planner.reset()
    fake = FakeModel()
    monkeypatch.setattr(decisions, "open_session", lambda: NoClose(agent.db))
    monkeypatch.setattr(decisions, "make_client", lambda: fake)
    agent.fake = fake

    def hold():
        monkeypatch.setattr(decisions, "to_resolve", lambda db, run_id: [])
    agent.hold = hold
    yield agent
    planner.reset()


def move(s, action, ans=None, expect=(200, 202), **extra):
    """A move that may wait for the teacher: returns (status, body) and re-reads the
    run (a decision resolved after the response has moved it on)."""
    v = s.view
    body = {"request_id": str(uuid.uuid4()), "revision": v["revision"], "action": action}
    iid = (v.get("task") or {}).get("instance_id")
    if iid and action in ("submit", "help", "accept", "decline", "skip"):
        body["instance_id"] = iid
    if ans is not None:
        body["answer"] = ans
    body.update(extra)
    r = s.client.post(f"/api/teaching/runs/{v['run_id']}/actions", json=body)
    assert r.status_code in expect, r.text
    s.view = s.client.get(f"/api/teaching/runs/{v['run_id']}").json()
    return r.status_code, r.json()


def rows(s, **where):
    q = select(TeachingDecision).where(TeachingDecision.run_id == s.view["run_id"])
    for k, v in where.items():
        q = q.where(getattr(TeachingDecision, k) == v)
    return list(s.db.execute(q.order_by(TeachingDecision.created_at)).scalars())


def last(s, **where):
    return rows(s, **where)[-1]


def tail_started(s, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank", "op:insertAtHead:find_bug",
            "op:insertAtTail:ordering", "lab:unlink")
    s.open_run()
    move(s, "start")
    assert item(s.view) == "lab:tail"
    return s.view["task"]["instance_id"]


# ── the agent decides ──────────────────────────────────────────────────────────

def test_the_agent_decides_and_the_page_waits_for_it(tutor, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    out = tutor.open_run()
    assert out["screen"] == "welcome" and "pending" not in out           # the first item is asked for ahead
    first = rows(tutor)[0]
    assert (first.kind, first.trigger, first.status, first.executor) == ("between", "start", "executed", "agent")
    assert first.model == anthropic_client.MODEL and first.usage == {"input_tokens": 900, "output_tokens": 40}
    assert first.verdict == {"ok": True, "reason": None, "detail": None}
    move(tutor, "start")
    v = tutor.view
    assert item(v) == "lab:tail" and v["why"]["code"] == "practice_next"     # the agent's reason, in reviewed words

    n = tutor.db.execute(select(func.count()).select_from(TeachingEvent)).scalar()
    code, body = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 202 and body["pending"] == {"retry_after_ms": decisions.RETRY_AFTER_MS}
    assert body["teacher_turn"]["intent"] == "think" and body["result"]["outcome"] == "wrong"
    v = tutor.view                                                           # re-read after the decision
    assert "pending" not in v and v["offer"] == {"help": "trace"} and buttons(v) == ["accept", "decline"]
    d = last(tutor)
    assert (d.kind, d.trigger, d.status, d.executor) == ("in_item", "wrong_answer", "executed", "agent")
    assert d.executed["candidate"] == "res-q1" and d.base_revision == body["revision"]
    kinds = [e.kind for e in facts(tutor.db, v["run_id"]) if e.decision_id == d.id]
    assert kinds == ["decision_requested", "action_executed"]
    ex = facts(tutor.db, v["run_id"], "action_executed")[-1].payload
    assert ex["executor"] == "agent" and ex["policy"] == "agent"
    assert tutor.fake.kinds() == [("between", "start"), ("in_item", "wrong_answer")]
    # reading writes nothing and decides nothing
    m = tutor.db.execute(select(func.count()).select_from(TeachingEvent)).scalar()
    for _ in range(3):
        assert tutor.client.get(f"/api/teaching/runs/{v['run_id']}").json()["revision"] == v["revision"]
    assert tutor.db.execute(select(func.count()).select_from(TeachingEvent)).scalar() == m > n
    assert len(tutor.fake.calls) == 2


def test_the_agent_may_choose_another_item_from_its_cards(tutor, monkeypatch):
    _script(monkeypatch, "lab:tail")

    def choose(inp):
        if inp["kind"] == "between":
            c = next(c for c in inp["candidates"] if c["id"] == "cand-op-insertAtHead-fill_blank")
            return dict(BASE, action="practice", candidate_id=c["id"], reason_code="practice_gap")
        return default_answer(inp)
    tutor.fake.answer = choose
    tutor.open_run()
    move(tutor, "start")
    assert item(tutor.view) == "op:insertAtHead:fill_blank" and tutor.view["why"]["code"] == "practice_gap"
    first = rows(tutor)[0]
    assert first.rule_proposal["item_key"] == "lab:tail" and first.executed["item_key"] == "op:insertAtHead:fill_blank"


def test_the_planner_is_given_its_own_input_and_nothing_else(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    move(tutor, "submit", pick(tutor, "curr"))
    for call in tutor.fake.calls:
        inp, kw = call["input"], call["kw"]
        assert set(inp) == {"kind", "trigger", "situation", "allowed_actions", "candidates", "hypotheses",
                            "profile", "budget"}
        assert kw["model"] == anthropic_client.MODEL and kw["system"] == planner.SYSTEM
        assert "temperature" not in kw and kw["timeout"] <= planner.BUDGET_S
        for secret in ("private_grading", "card_keys", "resources", "\"trace\"", "\"answer\"", "\"ids\"",
                       "\"tags\"", "curr.next", "bob@", "alice@", tutor.alice.id):
            assert secret not in call["raw"], secret
        assert "allowed_actions" not in inp["profile"] and "candidates" not in inp["profile"]
        assert inp["profile"]["memory"] == "structured" and inp["profile"]["sources"]["chat"] == "not_included"
    wrong = tutor.fake.calls[-1]["input"]
    assert wrong["allowed_actions"] == ["offer", "retry", "pause"]
    assert [c["id"] for c in wrong["candidates"]] == ["res-q1", "res-demo-move", "res-onenode", "res-hint"]
    assert not any(c["reveals_answer"] for c in wrong["candidates"])


def test_the_agent_policy_without_memory_sees_this_run_only(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent")
    tail_started(tutor, monkeypatch)
    prof = tutor.fake.calls[0]["input"]["profile"]
    assert prof["memory"] == "none" and prof["sources"]["facts"] == "this_run"


# ── every failure ends in the rule's proposal ──────────────────────────────────

def _rate_limited(inp):
    return anthropic.RateLimitError("rate limited", response=httpx.Response(429, request=REQ), body=None)


FAILURES = {
    "timeout": (lambda inp: anthropic.APITimeoutError(request=REQ), "timeout", False),
    "refusal": (lambda inp: "REFUSE", "provider_error", False),
    "rate_limited": (_rate_limited, "provider_error", False),
    "outage": (lambda inp: anthropic.InternalServerError("down", response=httpx.Response(500, request=REQ),
                                                         body=None), "provider_error", False),
    "not_json": (lambda inp: "I would offer the student a hint here.", "invalid_schema", False),
    "unknown_field": (lambda inp: dict(BASE, action="retry", reason_code="retry_own", mood="kind"),
                      "invalid_schema", False),
    "no_such_resource": (lambda inp: dict(BASE, action="offer", candidate_id="res-nope", reason_code="offer_help"),
                         "unavailable", True),
    "finished_program_now": (lambda inp: dict(BASE, action="demonstrate", candidate_id="res-demo-linked",
                                              reason_code="demonstrate_step"), "unavailable", True),
    "invented_evidence": (lambda inp: dict(BASE, action="offer", candidate_id="res-q1", reason_code="offer_help",
                                           evidence_ids=["E99"]), "evidence_mismatch", True),
    "unknown_hypothesis": (lambda inp: dict(BASE, action="offer", candidate_id="res-q1", reason_code="offer_help",
                                            hypotheses=["believes-in-magic"]), "invalid_schema", True),
    "code_in_reason": (lambda inp: dict(BASE, action="offer", candidate_id="res-q1", reason_code="offer_help",
                                        reason="They need curr.next = newNode"), "unsafe_content", True),
    "a_link_in_reason": (lambda inp: dict(BASE, action="offer", candidate_id="res-q1", reason_code="offer_help",
                                          reason="see https://example.com"), "unsafe_content", True),
    "candidate_on_retry": (lambda inp: dict(BASE, action="retry", candidate_id="res-q1", reason_code="retry_own"),
                           "invalid_schema", True),
}


@pytest.mark.parametrize("case", sorted(FAILURES))
def test_every_failure_falls_back_to_the_rule(tutor, monkeypatch, case):
    tail_started(tutor, monkeypatch)
    make, reason, parsed = FAILURES[case]
    tutor.fake.answer = lambda inp: make(inp) if inp["kind"] == "in_item" else default_answer(inp)
    code, _ = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 202
    v = tutor.view
    assert "pending" not in v and v["offer"] == {"help": "trace"}           # exactly what the rule offers
    d = last(tutor)
    assert (d.status, d.executor, d.fallback_reason, d.error) == ("executed", "rule", reason, reason)
    assert d.executed == d.rule_proposal and d.verdict["ok"] is False
    kinds = [e.kind for e in facts(tutor.db, v["run_id"]) if e.decision_id == d.id]
    assert kinds == ["decision_requested"] + (["action_rejected"] if parsed else []) + ["fallback_used",
                                                                                       "action_executed"]
    used = facts(tutor.db, v["run_id"], "fallback_used")[-1].payload
    assert used == {"decision_id": d.id, "reason": reason}
    assert "lab:linked" not in json.dumps(v)                                 # never the answer early
    assert len(tutor.fake.calls) == 2                                        # one call per trigger, no retry


def test_a_late_reply_is_not_used(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    monkeypatch.setattr(planner, "BUDGET_S", 0.3)
    tutor.fake.delay = 0.45
    move(tutor, "submit", pick(tutor, "curr"))
    d = last(tutor)
    assert (d.executor, d.fallback_reason, d.status) == ("rule", "timeout", "executed")
    assert d.proposal is None and d.usage == {"input_tokens": 900, "output_tokens": 40}  # what it cost is kept
    assert tutor.view["offer"] == {"help": "trace"}


def test_help_after_ill_fix_it_myself_is_refused(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    move(tutor, "submit", pick(tutor, "curr"))
    move(tutor, "decline")
    tutor.fake.answer = lambda inp: dict(BASE, action="offer", candidate_id="res-hint", reason_code="offer_help")
    move(tutor, "submit", pick(tutor, "head"))
    d = last(tutor)
    assert d.input["allowed_actions"] == ["retry", "pause"] and d.input["candidates"] == []
    assert (d.executor, d.fallback_reason, d.executed["rule"]) == ("rule", "unavailable", "teach.declined")
    assert "offer" not in tutor.view


def test_the_agent_teaches_through_a_whole_episode(tutor, monkeypatch):
    """Offer, prediction, demo, the diagram, back: every step the agent's, every one checked."""
    tail = tail_started(tutor, monkeypatch)
    move(tutor, "submit", pick(tutor, "curr"))
    move(tutor, "accept")
    assert item(tutor.view) == "lab:Q1" and tutor.view["side"]["of"]

    def plan(inp):
        trig = inp["trigger"]
        if trig == "probe_answered":
            return dict(BASE, action="demonstrate", candidate_id="res-demo-create", reason_code="demonstrate_step",
                        hypotheses=["insufficient_evidence"])
        if trig == "demo_done":
            return dict(BASE, action="repair", candidate_id="res-repair", reason_code="simplify")
        if trig == "guided_answered":
            return dict(BASE, action="back", reason_code="return_to_task")
        return default_answer(inp)
    tutor.fake.answer = plan
    code, _ = move(tutor, "submit", pick(tutor, "d"))
    assert code == 202 and tutor.view["screen"] == "help" and tutor.view["help"]["kind"] == "demo"
    move(tutor, "continue")
    assert item(tutor.view) == "lab:repair"
    move(tutor, "submit", answer(tutor))
    v = tutor.view
    assert v["task"]["instance_id"] == tail and v["screen"] == "task" and len(v["task"]["earlier"]) == 1
    ran = [(r.trigger, r.executor, (r.executed or {}).get("action")) for r in rows(tutor, kind="in_item")]
    assert ran == [("wrong_answer", "agent", "offer"), ("probe_answered", "agent", "demonstrate"),
                   ("demo_done", "agent", "repair"), ("guided_answered", "agent", "back")]
    assert last(tutor).executed["hypotheses"] == [] and rows(tutor, kind="in_item")[1].executed["hypotheses"] == [
        "insufficient_evidence"]


# ── what the guards check (no route needed) ────────────────────────────────────

def _out(**kw):
    return guards.PlannerOutput(**dict(BASE, **kw))


def _in_item(**kw):
    inp = {"kind": "in_item", "allowed_actions": ["ask", "demonstrate", "explain", "video", "retry", "pause"],
           "candidates": [{"id": "res-demo-linked", "action": "demonstrate", "title": "x", "reveals_answer": True},
                          {"id": "res-demo-move", "action": "demonstrate", "title": "y", "reveals_answer": False}],
           "resources": {"res-demo-linked": {"id": "res-demo-linked", "action": "demonstrate", "ref": "lab:linked",
                                             "reveals_answer": True},
                         "res-demo-move": {"id": "res-demo-move", "action": "demonstrate", "ref": "lab:moveDemo",
                                           "reveals_answer": False}},
           "hypotheses": ["move-pointer-not-link", "slip"], "budget": {"decisions_left": 5}, "trace": {},
           "check": False, "declined": False, "reveal_ok": False, "helped": []}
    inp.update(kw)
    return inp


def test_the_guards_refuse_what_the_server_would_not_do():
    demo_linked = _out(action="demonstrate", candidate_id="res-demo-linked", reason_code="demonstrate_step")
    assert guards.check(demo_linked, _in_item()).as_dict() == {"ok": False, "reason": "unsafe_content",
                                                               "detail": "answer_early"}
    assert guards.check(demo_linked, _in_item(reveal_ok=True)).ok
    move_demo = _out(action="demonstrate", candidate_id="res-demo-move", reason_code="demonstrate_step")
    assert guards.check(move_demo, _in_item(helped=["lab:moveDemo"])).detail == "repeated"
    assert guards.check(move_demo, _in_item(check=True)).reason == "assessment_locked"
    assert guards.check(move_demo, _in_item(declined=True)).detail == "declined"
    assert guards.check(move_demo, _in_item(budget={"decisions_left": 0})).detail == "budget"
    retry = _out(action="retry", reason_code="retry_own")
    assert guards.check(retry, _in_item(budget={"decisions_left": 0})).ok          # stopping is always allowed
    wrong_kind = _out(action="video", candidate_id="res-demo-move", reason_code="offer_help")
    assert guards.check(wrong_kind, _in_item()).detail == "wrong_resource"


def test_the_guards_on_items_between():
    snap = C.Snapshot(exposures={"insertAtHead:fill_blank:line0": {"issued": 1}})
    cards = [C.public(c) for c in C.between(snap)]
    inp = {"kind": "between", "allowed_actions": list(A.BETWEEN), "candidates": cards,
           "hypotheses": list(A.HYPOTHESIS_EXTRA), "budget": {"decisions_left": 3}, "trace": {}}
    seen = "cand-op-insertAtHead-fill_blank"
    v = guards.check(_out(action="transfer", candidate_id=seen, reason_code="transfer_check"), inp)
    assert v.detail == "purpose_not_allowed"                       # a seen item is never a transfer
    fresh = "cand-op-removeAtHead-fill_blank"
    assert guards.check(_out(action="transfer", candidate_id=fresh, reason_code="transfer_check"), inp).ok
    assert guards.check(_out(action="review", candidate_id=fresh, reason_code="review_due"), inp).detail == \
        "purpose_not_allowed"                                       # never practised: nothing to review
    v = guards.check(_out(action="practice", candidate_id=fresh, reason_code="retention_due"), inp)
    assert v.detail == "reason_code_mismatch"                       # the student would read a wrong "why"
    measured = next(c for c in cards if c["id"] == fresh)["skills"]
    other = next(k for k in sorted(catalog.kcs()) if k not in measured)
    assert measured and guards.check(_out(action="practice", candidate_id=fresh, reason_code="practice_next",
                                          target_kc=measured[0]), inp).ok
    v = guards.check(_out(action="practice", candidate_id=fresh, reason_code="practice_next", target_kc=other), inp)
    assert v.detail == "target_not_measured"                        # the item does not measure that skill
    assert guards.check(_out(action="practice", candidate_id=fresh, reason_code="practice_next"),
                        dict(inp, candidates=[])).reason == "bank_gap"
    assert guards.check(_out(action="finish", candidate_id=fresh, reason_code="finish_plan"), inp).detail == \
        "unexpected_candidate"
    assert guards.check(_out(action="finish", reason_code="finish_plan"), inp).ok


def test_every_rule_proposal_gives_the_student_a_fitting_why():
    """The rule is held to the same table as the agent (actions.REASONS_FOR)."""
    for purpose in ("practice", "transfer", "challenge", "diagnose", "assessment", "review"):
        action = policies.PURPOSE_ACTION[purpose]
        for first in (True, False):
            code = policies.code_for(purpose, first)
            if action in A.REASONS_FOR:
                assert A.reason_fits(action, code), (purpose, code)
    for state in ({"step": 0, "script": list(policies.SCRIPT)}, {"step": 4, "script": list(policies.SCRIPT)},
                  {"step": 5, "script": list(policies.SCRIPT)}):
        p = policies.script_next(state)
        assert A.reason_fits(p.action, p.reason_code), p
    snap = C.Snapshot()
    p = policies.RulePolicy().next({"plan": "agent", "finished": [{}] * 3}, snap, C.between(snap))
    assert A.reason_fits(p.action, p.reason_code)
    for unlink_left in (C.Snapshot(closed=[{"item_key": k, "how": "independent", "op": None}
                                           for k in policies.SCRIPT[:-1]]),):
        p = policies.RulePolicy().next({"plan": "agent", "finished": []}, unlink_left, C.between(unlink_left))
        assert (p.item_key, p.reason_code) == ("lab:unlink", "transfer_check")


# ── the budget of one call ─────────────────────────────────────────────────────

INPUT = {"kind": "in_item", "trigger": "wrong_answer", "situation": {}, "allowed_actions": ["retry"],
         "candidates": [], "hypotheses": ["slip"], "profile": {}, "budget": {"decisions_left": 3}}


class _Client:
    def __init__(self, fn):
        self.fn, self.n = fn, 0
        self.messages = self

    def create(self, **kw):
        self.n += 1
        return self.fn(kw)


def _ok(kw):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(dict(
        BASE, action="retry", reason_code="retry_own")))], stop_reason="end_turn", usage=None)


def test_the_circuit_opens_after_five_outages_and_a_refusal_never_opens_it():
    planner.reset()
    t = [1000.0]

    def down(kw):
        raise anthropic.APIConnectionError(request=REQ)
    c = _Client(down)
    for _ in range(planner.BREAKER_FAILURES):
        assert planner.propose(INPUT, client=c, clock=lambda: t[0]).detail == "connection"
    r = planner.propose(INPUT, client=c, clock=lambda: t[0])
    assert (r.error, r.detail, r.called, c.n) == ("provider_error", "circuit_open", False, planner.BREAKER_FAILURES)
    t[0] += planner.BREAKER_OPEN_S + 1                               # then one probe goes through
    ok = _Client(_ok)
    assert planner.propose(INPUT, client=ok, clock=lambda: t[0]).output["action"] == "retry" and ok.n == 1
    planner.reset()
    refuse = _Client(lambda kw: SimpleNamespace(content=[], stop_reason="refusal", stop_details=None, usage=None))
    for _ in range(planner.BREAKER_FAILURES + 2):
        assert planner.propose(INPUT, client=refuse, clock=lambda: t[0]).detail == "refusal"
    assert not planner.breaker_open(t[0])
    planner.reset()


def test_a_late_reply_and_a_full_house_are_timeouts():
    planner.reset()
    t = [0.0]

    def slow(kw):
        t[0] += planner.BUDGET_S + 0.5
        return _ok(kw)
    r = planner.propose(INPUT, client=_Client(slow), clock=lambda: t[0])
    assert (r.error, r.detail, r.output) == ("timeout", "late", None)
    for _ in range(planner.MAX_CONCURRENT):
        planner._slots.acquire()
    try:
        c = _Client(_ok)
        r = planner.propose(INPUT, client=c, budget_s=0.05)
        assert (r.error, r.detail, c.n) == ("timeout", "no_free_slot", 0)
    finally:
        for _ in range(planner.MAX_CONCURRENT):
            planner._slots.release()
    planner.reset()


def test_switching_the_model_off_stops_every_call_at_once_and_the_record_says_why(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    run_id = tutor.view["run_id"]
    code, _ = move(tutor, "submit", pick(tutor, "curr"))
    waiting = last(tutor)
    assert code == 202 and waiting.status == "requested"
    calls = len(tutor.fake.calls)
    monkeypatch.setattr(settings, "tutor_agent_model", "off")            # switched off while it waits
    assert decisions.resolve(waiting.id) == "executed"
    tutor.db.expire_all()
    w = tutor.db.get(TeachingDecision, waiting.id)
    assert (w.executor, w.fallback_reason, w.model) == ("rule", "model_off", None)
    tutor.view = tutor.client.get(f"/api/teaching/runs/{run_id}").json()
    assert "pending" not in tutor.view
    if "decline" in tutor.view.get("actions", []):
        move(tutor, "decline")
    code, _ = move(tutor, "submit", pick(tutor, "head"))                  # the next decision: the rule, at once
    now = last(tutor)
    assert code == 200 and (now.status, now.executor, now.fallback_reason) == ("executed", "rule", "model_off")
    used = [e.payload for e in tutor.db.execute(select(TeachingEvent).where(
        TeachingEvent.run_id == run_id, TeachingEvent.kind == "fallback_used")).scalars()]
    assert {"decision_id": now.id, "reason": "model_off"} in used
    assert len(tutor.fake.calls) == calls                                 # no call at all
    assert tutor.db.get(TeachingRun, run_id).assigned_policy == "agent_memory"   # the plan keeps what it was given
    says = decisions.for_run(tutor.db, run_id, -1)
    assert any(d.get("fallback_says") == decisions.REASON_SAYS["model_off"] for d in says)
    tutor.open_run(restart=True)                                          # a new plan: no decision asked ahead
    assert tutor.db.get(TeachingRun, tutor.view["run_id"]).assigned_policy == "agent_memory"
    assert not rows(tutor, status="requested")
    move(tutor, "start")
    first = rows(tutor)[0]
    assert (first.kind, first.executor, first.fallback_reason) == ("between", "rule", "model_off")
    assert len(tutor.fake.calls) == calls
    monkeypatch.setattr(settings, "tutor_agent_model", "on")             # and back on: the model decides again
    tutor.open_run(restart=True)
    assert rows(tutor)[0].status in ("requested", "executed") and rows(tutor)[0].fallback_reason is None


def test_the_model_switch_also_stops_the_episode_retellings(monkeypatch):
    called = []
    monkeypatch.setattr(memory, "summarize_pending", lambda *a, **k: called.append(1) or 0)
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    memory.summarize_in_background("u1")
    assert called == []


def test_an_unknown_model_switch_value_refuses_to_start():
    from app.config import Settings
    with pytest.raises(ValueError):
        Settings(tutor_agent_model="maybe")
    assert Settings(tutor_agent_model=" OFF ").tutor_agent_model == "off"


def test_a_call_our_own_queue_shortened_never_opens_the_circuit():
    """A busy class is not an outage: a decision that waited for a slot and then ran
    out of time falls back without opening the circuit; one with too little time left
    is not even sent. A provider that is slow on calls given the whole budget is."""
    planner.reset()

    def timeout(kw):
        raise anthropic.APITimeoutError(request=REQ)

    def queued(wait):
        ticks = iter([0.0, wait])                       # start, then after the slot was free
        last = [wait]

        def clock():
            last[0] = next(ticks, last[0])
            return last[0]
        return clock

    c = _Client(timeout)
    for _ in range(planner.BREAKER_FAILURES + 2):       # waited 1 s: 3 s left, sent, timed out
        r = planner.propose(INPUT, client=c, clock=queued(1.0))
        assert (r.error, r.detail, r.called) == ("timeout", "provider_timeout", True)
    assert not planner.breaker_open(1.0) and c.n == planner.BREAKER_FAILURES + 2     # (the test's clock)
    r = planner.propose(INPUT, client=c, clock=queued(planner.BUDGET_S * 0.6))    # too little left: not sent
    assert (r.error, r.detail, r.called, c.n) == ("timeout", "queued_too_long", False, planner.BREAKER_FAILURES + 2)
    for _ in range(planner.BREAKER_FAILURES):           # the whole budget, still too slow: the provider
        planner.propose(INPUT, client=c, clock=queued(0.0))
    assert planner.breaker_open(1.0)
    planner.reset()


def test_one_call_per_trigger(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    code, body = move(tutor, "submit", pick(tutor, "curr"))
    assert code == 202 and tutor.view["pending"]                         # still waiting: nothing resolved it
    d = last(tutor)
    assert d.status == "requested"
    n = len(tutor.fake.calls)
    assert decisions.resolve(d.id) == "executed"
    assert decisions.resolve(d.id) is None and decisions.resolve(d.id) is None
    assert len(tutor.fake.calls) == n + 1


# ── races with the student ─────────────────────────────────────────────────────

def test_a_move_while_the_teacher_thinks_makes_the_decision_stale(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    move(tutor, "submit", pick(tutor, "curr"))
    d = last(tutor)
    assert tutor.view["pending"] and "help" in tutor.view["actions"]
    move(tutor, "help")                                     # the student asks for a step first
    assert tutor.view["screen"] == "help" and "pending" not in tutor.view
    tutor.db.refresh(d)
    assert d.status == "stale"
    n = len(tutor.fake.calls)
    assert decisions.resolve(d.id) is None and len(tutor.fake.calls) == n          # never asked
    assert not [e for e in facts(tutor.db, tutor.view["run_id"]) if e.decision_id == d.id
                and e.kind != "decision_requested"]


def test_an_answer_that_arrives_after_a_move_runs_nothing(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    move(tutor, "submit", pick(tutor, "curr"))
    d = last(tutor)
    assert decisions._claim(tutor.db, d.id) is not None                 # the planner is thinking ...
    move(tutor, "pause")                                                # ... and the student pauses
    rev = tutor.view["revision"]
    out = default_answer(decisions.full_input(tutor.db.get(TeachingDecision, d.id)))
    assert decisions.finish(tutor.db, d.id, planner.Result(output=out, called=True)) == "stale"
    tutor.db.refresh(d)
    assert d.status == "stale" and d.executed is None and d.proposal == out
    assert tutor.db.get(TeachingRun, tutor.view["run_id"]).revision == rev
    assert not [e for e in facts(tutor.db, tutor.view["run_id"], "action_executed", "fallback_used",
                                 "action_rejected") if e.decision_id == d.id]


def test_a_next_item_not_ready_is_decided_by_the_rule_at_once(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    move(tutor, "submit", pick(tutor, "curr.next"))
    assert tutor.view["screen"] == "result"
    d = last(tutor)
    assert (d.kind, d.trigger, d.status) == ("between", "item_done", "requested")
    move(tutor, "next")
    assert item(tutor.view) == "op:insertAtTail:fill_blank"            # the rule's: the opening path goes on
    tutor.db.refresh(d)
    assert (d.status, d.executor, d.fallback_reason) == ("superseded", "rule", "not_ready")
    assert facts(tutor.db, tutor.view["run_id"], "fallback_used")[-1].payload == {"reason": "not_ready",
                                                                                 "decision_id": d.id}
    assert decisions.resolve(d.id) is None


def test_a_next_item_resolved_while_the_result_is_read_is_used(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()

    def choose(inp):
        if inp["kind"] == "between":
            return dict(BASE, action="practice", candidate_id="cand-op-insertAtHead-fill_blank",
                        reason_code="practice_gap")
        return default_answer(inp)
    tutor.fake.answer = choose
    move(tutor, "submit", pick(tutor, "curr.next"))
    d = last(tutor)
    rev = tutor.view["revision"]
    assert decisions.resolve(d.id) == "executed"
    assert tutor.db.get(TeachingRun, tutor.view["run_id"]).revision == rev       # nothing on screen changed
    move(tutor, "next")                                 # the page still had the old state: it is read again
    assert item(tutor.view) == "op:insertAtHead:fill_blank" and tutor.view["why"]["code"] == "practice_gap"


def test_a_decision_left_waiting_is_finished_by_the_rule_on_resume(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    tutor.hold()
    move(tutor, "submit", pick(tutor, "curr"))
    d = last(tutor)
    run = tutor.db.get(TeachingRun, tutor.view["run_id"])
    st = copy.deepcopy(run.state)
    st["pending"]["deadline"] = "2000-01-01T00:00:00"          # the server restarted while it waited
    run.state = st
    tutor.db.commit()
    tutor.open_run()                                            # the student comes back
    v = tutor.view
    assert "pending" not in v and v["offer"] == {"help": "trace"}
    tutor.db.refresh(d)
    assert (d.status, d.executor, d.fallback_reason) == ("executed", "rule", "orphaned")
    assert facts(tutor.db, v["run_id"], "fallback_used")[-1].payload == {"reason": "orphaned", "decision_id": d.id}


def test_a_resent_move_gets_the_same_answer_and_no_second_decision(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    v = tutor.view
    body = {"request_id": str(uuid.uuid4()), "revision": v["revision"], "action": "submit",
            "instance_id": v["task"]["instance_id"], "answer": pick(tutor, "curr")}
    url = f"/api/teaching/runs/{v['run_id']}/actions"
    first = tutor.client.post(url, json=body)
    again = tutor.client.post(url, json=body)
    assert first.status_code == again.status_code == 202 and again.json()["replayed"] is True
    assert len(rows(tutor, kind="in_item")) == 1 and len(tutor.fake.calls) == 2


# ── offline replay ─────────────────────────────────────────────────────────────

def test_replay_rechecks_stored_proposals_without_calling_the_model(tutor, monkeypatch):
    tail_started(tutor, monkeypatch)
    move(tutor, "submit", pick(tutor, "curr"))
    tutor.fake.answer = FAILURES["invented_evidence"][0]
    move(tutor, "submit", pick(tutor, "head"))
    n = len(tutor.fake.calls)
    for d in rows(tutor):
        r = decisions.replay(tutor.db, d.id)
        assert r["same"] is True and r["now"] == d.verdict
    assert len(tutor.fake.calls) == n
    stored = {decisions.digest(decisions.full_input(d)): d.proposal for d in rows(tutor)}
    rec = planner.Recorded(stored)
    for d in rows(tutor):
        key = decisions.digest(decisions.full_input(d))
        assert rec.propose(decisions.full_input(d), key).output == d.proposal
    assert rec.propose({}, "unknown").detail == "not_recorded"


# ── the researcher's tool ──────────────────────────────────────────────────────

def test_the_tool_compares_blind_and_keeps_the_key_apart(tutor, monkeypatch, tmp_path, capsys):
    import teaching_tool
    from openpyxl import load_workbook
    tail_started(tutor, monkeypatch)

    def differ(inp):                    # the model prefers the smaller list where the rule asks a prediction
        if inp["kind"] == "in_item" and "res-onenode" in [c["id"] for c in inp["candidates"]]:
            return dict(BASE, action="offer", candidate_id="res-onenode", reason_code="offer_help")
        return default_answer(inp)
    tutor.fake.answer = differ
    move(tutor, "submit", pick(tutor, "curr"))
    tutor.fake.answer = FAILURES["invented_evidence"][0]
    move(tutor, "decline")
    move(tutor, "submit", pick(tutor, "head"))
    sheet = tmp_path / "blind.xlsx"
    assert teaching_tool.compare_cmd(tutor.db, None, sheet, 7) == 0
    out = capsys.readouterr().out
    assert "the server refused" in out and "calls" in out and "would now be judged differently" in out
    ws = load_workbook(sheet)["compare"]
    cells = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert ws.max_row == 3              # two decisions differ: another resource, and a refused offer vs retry
    for secret in ("agent", "rule", "td_", "ti_", "tr_", "@", tutor.alice.id, "res-", "cand-", "lab:"):
        assert secret not in cells, secret
    key = json.loads((tmp_path / "blind.key.json").read_text(encoding="utf-8"))
    assert [r["row"] for r in key["rows"]] == [1, 2]
    assert all({r["A"], r["B"]} == {"agent", "rule"} for r in key["rows"])
    assert sorted(r["allowed"] for r in key["rows"]) == [False, True]
    assert teaching_tool.decisions_cmd(tutor.db, tutor.alice.email, None) == 0
    out = capsys.readouterr().out
    assert "refused: unavailable" in out and "a wrong answer" in out      # help after "I'll fix it myself"
    assert "Append 69" in out and "lab:" not in out                        # titles, never keys

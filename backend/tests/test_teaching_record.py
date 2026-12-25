"""TA6.5 phase E (section 9): one decision read back as five questions, from the
versioned records alone.

What happened (the exercise, the step, the try, the server's verdict, the help so
far), why this move (the policy, the mode, the options, the strategy, the evidence it
cited), what Mira did (what was proposed, what the page was given, what the page
confirmed it showed; an offer taken or not), whether it helped (the next answer and its
class, the time it took, the help after, the episode's later exercises: unknown until
a later answer says) and the audit (versions, provider calls, tokens, the estimated
cost and its rate source; live, fake, stand-in, fallback and shadow kept apart).
Reading the record calls no model and writes nothing.
"""
import json
import uuid
from types import SimpleNamespace

import anthropic
import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.teaching import TeachingDecision, TeachingEvent
from app.services.teaching import cost, decisions, placement, planner, teacher

from test_teaching_admin import _admin, _detail
from test_teaching_events import agent  # noqa: F401  (a fixture)
from test_teaching_lesson import lesson
from test_teaching_lesson_b import CLICK_LINE_1, ask, lesson_rows, line1, mira, open_b, teach, turn
from test_teaching_planner import move, tutor  # noqa: F401  (a fixture)
from test_teaching_policy import pick, start_tail


def _as_teacher(s):
    student = s.current["user"]
    s.current["user"] = getattr(s, "teacher_user", None) or _admin(s)
    s.teacher_user = s.current["user"]
    return student


def _record(s, did):
    student = _as_teacher(s)
    calls = len(s.fake.calls) if hasattr(s, "fake") else 0
    n = s.db.execute(select(func.count()).select_from(TeachingEvent)).scalar_one()
    out = _detail(s, did)["record"]
    assert s.db.execute(select(func.count()).select_from(TeachingEvent)).scalar_one() == n      # writes nothing
    assert (len(s.fake.calls) if hasattr(s, "fake") else 0) == calls                         # calls no model
    s.current["user"] = student
    return out


def _shown(s, shown_id):
    r = s.client.post(f"/api/teaching/runs/{s.view['run_id']}/shown",
                      json={"request_id": str(uuid.uuid4()), "shown_id": shown_id})
    assert r.status_code == 200, r.text


WORDS = "Line 1 does what it should: `curr` starts at 72."


def test_a_group_b_line_reads_back_from_what_happened_to_what_it_cost(tutor):
    tutor.fake.answer = teach(mira("explain", "brief_feedback", WORDS,
                                   expected_observation="looks_past_line_1"))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    hid = turn(tutor)["help_id"]
    d = lesson_rows(tutor)[-1]
    r = _record(tutor, d.id)

    h = r["happened"]                                 # 1. what happened
    assert h["item_key"] == "op:insertAtTail:find_bug" and h["step"] == "finding the bug line"
    assert (h["attempt"], h["outcome"], h["outcome_says"]) == (1, "wrong", "wrong")
    assert h["run"] == tutor.view["run_id"] and h["revision"] == d.base_revision and h["help_before"] == []
    assert h["family"] and h["skill"] and h["bank"]

    w = r["why"]                                      # 2. why this move
    assert (w["assigned_policy"], w["mode"], w["trigger"], w["decided_by"]) == ("agent_memory", "on",
                                                                                "wrong_answer", "agent")
    assert {"explain", "ask", "hint", "retry"} <= set(w["eligible_actions"])
    assert (w["strategy"], w["rationale"], w["expected"]) == ("brief_feedback", "Synthetic test move.",
                                                              "looks_past_line_1")
    assert w["cited"] == []

    m = r["mira"]                                     # 3. proposed, rendered, seen
    assert m["proposed"]["text"] == WORDS and m["proposed"]["action"] == "explain"
    assert m["rendered"]["text"] == WORDS and m["rendered"]["help_id"] == hid and not m["rendered"]["reviewed"]
    assert m["executed"] == {"action": "explain", "option": None, "by": "agent"}
    assert m["help"] == ["Mira's explanation"] and m["checked"] == "allowed" and m["fallback"] is None
    assert m["seen"] == "not_confirmed"
    _shown(tutor, hid)
    assert _record(tutor, d.id)["mira"]["seen"] == "yes"

    e = r["effect"]                                   # 4. no later answer yet: unknown, not "no"
    assert e["next_answer"] is None and e["seconds_to_next_answer"] is None
    assert "next answer" in e["unknown"] and e["later_independent"] is None
    assert e["episode"]["status"] == "open"
    move(tutor, "submit", {"kind": "line", "line": 2})                  # then they find the bug line
    e = _record(tutor, d.id)["effect"]
    assert e["next_answer"] == "right" and e["next_answer_class"] == "right after help"
    assert e["seconds_to_next_answer"] is not None and e["seconds_to_next_answer"] >= 0
    assert "(right, try 2)" in e["next_move"] and "next answer" not in e["unknown"]

    a = r["audit"]                                    # 5. the audit
    assert (a["source"], a["provider_calls"], a["client"], a["model"]) == ("fake", 1, "fake", planner.anthropic_client.MODEL)
    assert a["tokens"]["input_tokens"] == 900 and a["tokens"]["output_tokens"] == 40
    c = a["cost"]
    assert c["usd"] == pytest.approx((900 * 0.10 + 40 * 0.50) / 1_000_000) and c["billed"] is False
    assert (c["source"], c["checked"], c["tier"]) == (cost.SOURCE, cost.CHECKED, "standard")
    assert a["versions"]["prompt"] == planner.PROMPT_VERSION and a["policy_version"] and a["rubric"]
    assert a["created_at"] and a["resolved_at"]


def test_a_refused_line_reads_as_a_fallback_with_group_as_line_on_the_page(tutor):
    tutor.fake.answer = teach(mira("explain", "consequence", "Look at line 3 now."))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    on_page = turn(tutor)["text"]
    d = lesson_rows(tutor)[-1]
    r = _record(tutor, d.id)
    assert (r["audit"]["source"], r["audit"]["provider_calls"], r["audit"]["fallback"]) == ("fallback", 1,
                                                                                            "unsafe_content")
    m = r["mira"]
    assert m["checked"] == "refused" and m["refused_because"] == "unsafe_content"
    assert m["proposed"]["text"] == "Look at line 3 now." and m["rendered"]["text"] == on_page
    assert m["executed"]["by"] == "rule" and "Look at line 3" not in on_page


def test_shadow_keeps_the_rules_line_as_rendered_and_the_models_as_proposed(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    tutor.fake.answer = teach(mira("explain", "consequence", "The server ran it: the goal list is not built."))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    on_page = turn(tutor)["text"]
    d = [x for x in lesson_rows(tutor) if x.mode == "shadow"][-1]
    r = _record(tutor, d.id)
    assert r["audit"]["source"] == "shadow" and r["audit"]["provider_calls"] == 1
    assert r["mira"]["proposed"]["text"].startswith("The server ran it")
    assert r["mira"]["rendered"]["text"] == on_page and "The server ran it" not in on_page
    assert r["why"]["mode"] == "shadow"


def test_group_a_s_next_question_is_a_rule_decision_with_no_call_and_no_cost(agent, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    lesson(agent, "insertAtHead")
    agent.act("start")
    iid = agent.view["task"]["instance_id"]
    d = agent.db.execute(select(TeachingDecision).where(TeachingDecision.kind == "between")
                         .order_by(TeachingDecision.created_at.desc())).scalars().first()
    r = _record(agent, d.id)
    a = r["audit"]
    assert (a["source"], a["provider_calls"], a["cost"], a["tokens"], a["client"]) == ("rule", 0, None, None, None)
    m = r["mira"]
    assert m["proposed"] is None and m["executed"]["by"] == "rule" and m["exercise_shown"]
    assert m["rendered"]["key"] == "game_intro" and m["rendered"]["text"]
    assert m["seen"] == "not_confirmed"
    _shown(agent, iid)
    assert _record(agent, d.id)["mira"]["seen"] == "yes"


def test_a_reviewed_line_is_kept_by_its_key_with_its_words(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))                              # wrong: the rule offers a prediction
    d = agent.db.execute(select(TeachingDecision).where(TeachingDecision.kind == "in_item")).scalars().first()
    r = _record(agent, d.id)
    assert r["audit"]["source"] == "rule" and r["mira"]["offer"]
    rendered = r["mira"]["rendered"]
    assert rendered["reviewed"] and rendered["key"] and rendered["text"]
    assert r["mira"]["offer_taken"] == "no answer yet"
    agent.act("accept")
    assert _record(agent, d.id)["mira"]["offer_taken"] == "accepted"


# ── where a move came from, and what a call cost ──────────────────────────────

def _row(**kw):
    base = dict(mode="on", status="executed", executor="rule", client=None, model=None, fallback_reason=None)
    return SimpleNamespace(**dict(base, **kw))


@pytest.mark.parametrize("kw,source", [
    ({"executor": "agent", "client": "anthropic", "model": "claude-haiku-5-5"}, "live"),
    ({"executor": "agent", "client": "fake", "model": "claude-haiku-5-5"}, "fake"),
    ({"executor": "agent"}, "stand_in"),
    ({"executor": "agent", "model": "claude-haiku-5-5"}, "unrecorded"),
    ({"fallback_reason": "unsafe_content", "client": "anthropic", "model": "claude-haiku-5-5"}, "fallback"),
    ({"fallback_reason": "model_off"}, "fallback"),
    ({"status": "superseded"}, "fallback"),
    ({"mode": "shadow", "status": "shadowed", "client": "anthropic", "model": "claude-haiku-5-5"}, "shadow"),
    ({"status": "requested", "executor": None}, "waiting"),
    ({"status": "stale", "executor": None}, "stale"),
    ({}, "rule"),
])
def test_every_decision_says_where_its_move_came_from(kw, source):
    assert decisions.source_of(_row(**kw)) == source


def test_a_call_is_priced_from_its_tokens_and_the_dated_rates():
    e = cost.estimate("claude-haiku-5-5", {"input_tokens": 2000, "output_tokens": 300}, client="anthropic")
    assert e["usd"] == pytest.approx((2000 * 0.10 + 300 * 0.50) / 1e6) and e["billed"] is True
    assert e["tier"] == "standard" and e["source"].startswith("https://") and e["checked"] == cost.CHECKED
    big = cost.estimate("claude-haiku-5-5", {"input_tokens": 90_000, "cache_read_input_tokens": 20_000,
                                             "output_tokens": 100}, client="fake")
    assert big["tier"] == "long" and big["billed"] is False          # cache reads count toward the prompt length
    assert big["usd"] == pytest.approx((90_000 * 0.50 + 20_000 * 0.05 + 100 * 2.50) / 1e6)
    assert cost.estimate(None, {"input_tokens": 1}) is None                                  # no call, no cost
    assert cost.estimate("another-model", {"input_tokens": 1})["usd"] is None                # never a guess
    assert cost.estimate("claude-haiku-5-5", None)["why"] == "no_tokens"                     # failed before tokens
    assert cost.estimate("claude-haiku-5-5", {"input_tokens": 1})["billed"] is None          # client not recorded
    total = cost.add_up([e, None, cost.estimate("claude-haiku-5-5", None)])
    assert (total["calls"], total["priced"], total["unpriced"]) == (2, 1, 1)
    assert total["usd"] == pytest.approx(e["usd"]) and total["input_tokens"] == 2000


def test_the_planner_says_which_client_answered_and_keeps_cache_counts():
    assert planner.client_kind(anthropic.Anthropic(api_key="sk-test-not-used")) == "anthropic"
    assert planner.client_kind(object()) == "fake"
    msg = SimpleNamespace(usage=SimpleNamespace(input_tokens=10, output_tokens=2, cache_read_input_tokens=7,
                                                cache_creation_input_tokens=0))
    assert planner._usage(msg) == {"input_tokens": 10, "output_tokens": 2, "cache_read_input_tokens": 7}
    assert planner._usage(SimpleNamespace(usage=SimpleNamespace(input_tokens=1, output_tokens=1))) == {
        "input_tokens": 1, "output_tokens": 1}
    assert planner._usage(SimpleNamespace()) is None


def test_the_cost_report_keeps_live_fake_fallback_and_shadow_apart(tutor, monkeypatch):
    import teaching_tool
    tutor.fake.answer = teach(mira("explain", "brief_feedback", WORDS),        # allowed: a fake call that ran
                              mira("explain", "consequence", "Look at line 3 now."))   # refused: a fallback
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    move(tutor, "submit", CLICK_LINE_1)
    rows = list(tutor.db.execute(select(TeachingDecision)).scalars())
    rep = teaching_tool.cost_report(rows)
    by = {(g["policy"], g["mode"], g["source"]): g for g in rep["groups"]}
    fake, fallback = by[("agent_memory", "on", "fake")], by[("agent_memory", "on", "fallback")]
    # the first question (Group B's planner picks it too) and the first line: two fake calls that ran
    assert (fake["decisions"], fake["calls"], fake["input_tokens"], fake["output_tokens"]) == (2, 2, 1800, 80)
    assert fallback["calls"] == 1 and fallback["usd"] == pytest.approx(0.00011)      # a refused move still cost
    assert rep["totals"]["billed"]["calls"] == 0 and rep["totals"]["fake"]["calls"] == 3
    assert rep["rates"]["source"] == cost.SOURCE and rep["rates"]["checked"] == cost.CHECKED


def test_a_typed_question_is_their_next_move_and_a_line_seen_before_is_said_apart(tutor):
    """Found in the phase E browser walk. A typed question right after Mira's line is the
    student's next move (its class, never its text), counted apart from help asked for;
    and a first try on a line answered in an earlier exercise does not read as a second try."""
    tutor.fake.answer = teach(mira("explain", "brief_feedback", WORDS),
                              mira("explain", "answer_question", "`head` names the first node, 72.",
                                   code="answer_question"))
    open_b(tutor, "op:insertAtTail:find_bug", edit=line1)
    move(tutor, "submit", CLICK_LINE_1)
    d = lesson_rows(tutor)[-1]
    ask(tutor, "Why is line one fine, zebra8?")
    r = _record(tutor, d.id)
    e = r["effect"]
    said = e["next_move"].split("typed a question to Mira (", 1)[1]           # its class in words
    assert said.endswith("; the text is not kept)") and said[:-len("; the text is not kept)")] in \
        teacher.QUESTION_WORDS.values()
    help_words = said.startswith(teacher.QUESTION_WORDS["content_help"])   # help asked for in words
    assert (e["questions_after"], e["asked_after"]) == (1, 1 if help_words else 0)
    assert "zebra8" not in json.dumps(r)                                   # the text, never
    # inside a lesson question the student reads Mira's line, never a "why" sentence
    assert lesson_rows(tutor) and all(decisions.plain(x)["why"] is None for x in lesson_rows(tutor))

    assert teacher.class_words("corrected", "seen_before").startswith("right on the first try here")
    assert teacher.class_words("retry_wrong", "seen_before").startswith("wrong on the first try here")
    assert teacher.class_words("corrected", "not_first_attempt") == teacher.CLASS_WORDS["corrected"]
    assert "later try" in teacher.CLASS_WORDS["corrected"] and "earlier exercise" in teacher.CLASS_WORDS["corrected"]
    assert teacher.class_words("independent_correct") == "right on the first try, on their own"
    assert teacher.class_words(None) is None


def test_a_warm_up_answer_and_not_sure_read_as_what_they_are():
    """Left from phase D: the teacher's words called every warm-up answer, "Not sure"
    included, a prediction. The same diagram question in ordinary practice is not the warm-up."""
    def ev(kind, **p):
        return SimpleNamespace(kind=kind, payload=p, instance_id="ti_x")
    titles = {"ti_x": "Pause after creation"}
    warm_up = {"purpose": "diagnose", "placement": placement.VERSION}
    assert teacher.fact_words(ev("probe_answered", outcome="unsure", choice="unsure", **warm_up),
                              titles) == "Pause after creation: said they were not sure"
    assert teacher.fact_words(ev("probe_answered", outcome="correct", choice_text="32", **warm_up),
                              titles) == "Pause after creation: chose 32 in the warm-up (right)"
    assert teacher.fact_words(ev("probe_answered", outcome="correct", choice_text="32", purpose="diagnose"),
                              titles) == "Pause after creation: predicted 32 (right)"        # ordinary practice
    assert teacher.fact_words(ev("probe_answered", outcome="wrong", choice_text="NULL", purpose="probe"),
                              titles) == "Pause after creation: predicted NULL (wrong)"    # the lab's prediction
    assert teacher.fact_words(ev("answer_graded", outcome="unsure", target="line0"), titles).endswith(
        "said they were not sure")
    assert "warm-up" in teacher.CLASS_WORDS["diagnostic"]

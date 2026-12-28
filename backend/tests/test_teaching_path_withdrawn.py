"""A question is withdrawn after Mira chose what comes next (TA6.6 Phases E to H).

What she chose rested on answers. When one of them stops counting, the choice is looked at again
at every place it could still be used: the page that says it, the question prepared ahead, the
other way on, the learning map, a planner's answer that is still on its way, and what is said
about a wrong answer. What had been decided stays on record as it was, and the teacher can tell
it from what holds now. Synthetic learners, and made-up planners in the place of a model.
"""
import copy
import json
import uuid

import pytest

from app.config import settings
from app.models.teaching import TeachingDecision, TeachingInstance, TeachingRun
from app.services.teaching import assessment, course, decisions, follow_ups, next_rules, pathway, teacher_path
from app.services.teaching import events as ev
from app.services.teaching import orchestrator as orch

from path_walk import (agree, by_the_book, facts, go, helped, miss, on_screen, place, reads_the_record, right, rows, suggested, the_map, walk,
                       wrong_choice)
from test_teaching_events import _inst, agent  # noqa: F401  (fixture)
from test_teaching_lesson_b import mira, teach
from test_teaching_path_follow import first_question, lesson, order, record, s, to_result  # noqa: F401  (fixture)
from test_teaching_planner import BASE, FAILURES, move, tutor  # noqa: F401  (fixture)

FILL = "op:removeAtHead:fill_blank"
EVERYONE = ["rule", "agent_memory", "agent"]
AFTER_HELP = "after_help"


def group(monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)


def reread(s):
    s.db.expire_all()
    r = s.client.get(f"/api/teaching/runs/{s.view['run_id']}")
    assert r.status_code == 200, r.text
    s.view = r.json()


def withdraw(s, *instances):
    assessment.invalidate(s.db, list(instances), reason="Two right answers", by="QA")
    reread(s)


def way(s):
    s.db.expire_all()
    return teacher_path.read(s.db, s.current["user"].id)


def steps(s):
    return {x["id"]: x for x in way(s)["steps"]}


def as_stored(row):
    return {c.key: copy.deepcopy(getattr(row, c.key)) for c in TeachingDecision.__table__.columns}


def dropped(s):
    return facts(s, "suggestion_dropped")


def a_check_is_ready(s, monkeypatch, policy, **kw):
    """Right after a hint: Mira says a check comes next, and it is prepared. Returns the question
    it rests on, and the decision."""
    group(monkeypatch, policy)
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL, **kw)
    source = _inst(s).id
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    row = rows(s, kind="between")[-1]
    card = row.executed["basis"]["path"]
    assert card["for"] == "check" and AFTER_HELP in card["reasons"] and s.view["advice"]["kind"] == "check"
    return source, row


# ── the question that was prepared ─────────────────────────────────────────────

@pytest.mark.parametrize("policy", EVERYONE)
def test_a_prepared_check_whose_reason_is_gone_is_never_given(s, monkeypatch, policy):
    source, row = a_check_is_ready(s, monkeypatch, policy)
    was, said, calls = as_stored(row), s.view["advice"]["text"], len(s.fake.calls)
    prepared = s.db.get(TeachingInstance, ev_run(s).state["prepared"]["instance"])
    earlier = [(e.seq, e.kind, copy.deepcopy(e.payload)) for e in facts(s)]
    withdraw(s, source)

    # the page says it no more, and gives no reason it does not have
    assert s.view["advice"]["kind"] == "again" and said not in json.dumps(s.view)
    assert "next" in s.view["actions"] and "instead" not in s.view["actions"] and not s.view["advice"]["instead"]
    assert not dropped(s)                                                            # reading decides nothing

    move(s, "next")
    assert s.view["screen"] == "task"
    served = on_screen(s)[2] or {}
    assert AFTER_HELP not in served.get("reasons", []) and _inst(s).id != prepared.id
    s.db.refresh(prepared)
    assert prepared.issued_at is None and prepared.status != "issued"                # never seen: no exposure of it
    assert not [e for e in facts(s, "item_issued") if e.instance_id == prepared.id]

    fact = dropped(s)[0]
    assert len(dropped(s)) == 1 and fact.payload["why"] == pathway.WITHDRAWN and fact.payload["decision_id"] == row.id
    assert fact.payload["after_seq"] == facts(s, "evidence_invalidated")[-1].seq
    # what had been decided, and every fact before, is as it was
    s.db.refresh(row)
    now = as_stored(row)
    assert {k: v for k, v in now.items() if k != "rendered"} == {k: v for k, v in was.items() if k != "rendered"}
    assert [(e.seq, e.kind, e.payload) for e in facts(s)][:len(earlier)] == earlier
    # the rule chose instead, and no planner was asked while the learner waited for a question
    new = next(r for r in reversed(rows(s, kind="between")) if (r.rendered or {}).get("instance") == _inst(s).id)
    assert new.id != row.id and new.executor == "rule" and new.as_of_seq >= fact.payload["after_seq"]
    assert new.fallback_reason == (None if policy == "rule" else pathway.WITHDRAWN) and len(s.fake.calls) == calls


def ev_run(s):
    s.db.expire_all()
    return s.db.get(TeachingRun, s.view["run_id"])


@pytest.mark.parametrize("policy", EVERYONE)
def test_a_correction_that_does_not_touch_the_reason_leaves_the_choice_alone(s, monkeypatch, policy):
    """Everything is looked at again, and what still holds goes on: the same question, with the same words."""
    source, row = a_check_is_ready(s, monkeypatch, policy)
    said = copy.deepcopy(s.view["advice"])
    prepared = ev_run(s).state["prepared"]["instance"]
    other = next(e.instance_id for e in facts(s, "probe_answered") if e.instance_id != source)
    withdraw(s, other)                                                               # one of the starting point's
    assert s.view["advice"] == said
    move(s, "next")
    assert _inst(s).id == prepared and on_screen(s)[2]["reasons"][0] == AFTER_HELP and not dropped(s)
    assert next(r for r in rows(s, kind="between") if r.id == row.id).rendered["instance"] == prepared


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_same_press_sent_twice_drops_it_once(s, monkeypatch, policy):
    source, _ = a_check_is_ready(s, monkeypatch, policy)
    withdraw(s, source)
    body = {"request_id": str(uuid.uuid4()), "revision": s.view["revision"], "action": "next"}
    url = f"/api/teaching/runs/{s.view['run_id']}/actions"
    first = s.client.post(url, json=body)
    n, k = len(rows(s)), len(facts(s))
    again = s.client.post(url, json=body)
    assert first.status_code == again.status_code == 200 and again.json()["task"] == first.json()["task"]
    assert (len(rows(s)), len(facts(s)), len(dropped(s))) == (n, k, 1)
    late = s.client.post(url, json=dict(body, request_id=str(uuid.uuid4())))         # another tab, on the old page
    assert late.status_code == 409 and len(dropped(s)) == 1


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_question_withdrawn_twice_is_one_correction_to_look_at(s, monkeypatch, policy):
    source, _ = a_check_is_ready(s, monkeypatch, policy)
    withdraw(s, source)
    move(s, "next")
    chosen = _inst(s).id
    withdraw(s, source)                                                              # the tool was run again
    assert s.view["screen"] == "task" and _inst(s).id == chosen and len(dropped(s)) == 1


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_other_way_on_is_looked_at_again_too(s, monkeypatch, policy):
    """The page is old: it still shows the button. What it starts would rest on the withdrawn question."""
    source, row = a_check_is_ready(s, monkeypatch, policy)
    other = ev_run(s).state["next"]["other"]
    if not other:
        pytest.skip("no other way on was offered here")
    assert s.view["advice"]["instead"]
    assessment.invalidate(s.db, [source], reason="Two right answers", by="QA")
    s.db.expire_all()
    r = s.client.post(f"/api/teaching/runs/{s.view['run_id']}/actions",
                      json={"request_id": str(uuid.uuid4()), "revision": s.view["revision"], "action": "instead"})
    assert r.status_code == 200, r.text
    s.view = r.json()
    served = on_screen(s)[2] or {}
    assert s.view["screen"] == "task" and AFTER_HELP not in served.get("reasons", [])
    assert not set(served.get("reasons", [])) & {AFTER_HELP, "after_miss", "same_again", "new_place", "no_new_question"}
    assert facts(s, "navigated")[-1].payload["chosen"] == other["id"]                # what the learner pressed is on record


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_it_is_said_the_same_way_after_coming_back(s, monkeypatch, policy):
    source, _ = a_check_is_ready(s, monkeypatch, policy)
    withdraw(s, source)
    if "pause" in s.view["actions"]:
        move(s, "pause")
        s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
        move(s, "resume")
        assert s.view["advice"]["kind"] == "again"
    move(s, "next")
    assert s.view["screen"] == "task" and AFTER_HELP not in (on_screen(s)[2] or {}).get("reasons", [])


@pytest.mark.parametrize("path", ["on", "off"])
@pytest.mark.parametrize("policy", EVERYONE)
def test_a_prepared_question_that_was_itself_withdrawn_is_never_given(s, monkeypatch, policy, path):
    """Its reason still holds: the question is what is wrong. Whoever chose it, another one comes."""
    if path == "on":
        a_check_is_ready(s, monkeypatch, policy)
    else:
        group(monkeypatch, policy)
        lesson(s, monkeypatch, FILL)
        monkeypatch.setattr(settings, "tutor_agent_path", "off")
        right(s)
        if "stay" in s.view["actions"]:
            move(s, "stay")
    prepared = ev_run(s).state["prepared"]["instance"]
    withdraw(s, prepared)
    if path == "on":
        assert s.view["advice"]["kind"] == "again" and "instead" not in s.view["actions"]
    move(s, "next")
    assert s.view["screen"] == "task" and _inst(s).id != prepared
    assert s.db.get(TeachingInstance, prepared).issued_at is None
    assert [e.payload["why"] for e in dropped(s)] == [pathway.WITHDRAWN]


def test_a_choice_without_cards_stands_when_its_planner_would_be_told_the_same(s, monkeypatch):
    """Without Mira's next steps Group B's planner chooses from the course's list. Its choice goes when what it
    read changes, and only then."""
    group(monkeypatch, "agent_memory")
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL)
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    source = _inst(s).id
    s.fake.answer = lambda inp: dict(BASE, action="practice", candidate_id=inp["candidates"][0]["id"], reason_code="practice_next")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    row = rows(s, kind="between")[-1]
    assert row.executor == "agent", (row.status, row.fallback_reason, row.verdict)
    other = TeachingInstance(**{c.key: copy.deepcopy(getattr(_inst(s), c.key)) for c in TeachingInstance.__table__.columns})
    other.id = "ti_never_answered"
    s.db.add(other)
    s.db.commit()
    withdraw(s, other.id)
    run = ev_run(s)
    assert pathway.corrected(s.db, run, row.as_of_seq) and decisions.still_reads(s.db, run, row)
    withdraw(s, source)
    assert not decisions.still_reads(s.db, ev_run(s), row)
    prepared = ev_run(s).state["prepared"]["instance"]
    move(s, "next")
    assert _inst(s).id != prepared and dropped(s)[0].payload["decision_id"] == row.id


def only_the_other_way_is_gone(s, monkeypatch, policy):
    """The way beside the suggestion rested on a withdrawn question, and the suggestion did not."""
    source, row = a_check_is_ready(s, monkeypatch, policy)
    other = ev_run(s).state["next"]["other"]
    assert other and s.view["advice"]["instead"]
    real = pathway.outdated
    monkeypatch.setattr(pathway, "outdated",
                        lambda db, run, st, card, **kw: pathway.WITHDRAWN if card["id"] == other["id"] else real(db, run, st, card, **kw))
    withdraw(s, next(e.instance_id for e in facts(s, "probe_answered") if e.instance_id != source))
    return row, other


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_page_keeps_the_suggestion_and_offers_no_way_beside_it_that_is_gone(s, monkeypatch, policy):
    row, other = only_the_other_way_is_gone(s, monkeypatch, policy)
    assert s.view["advice"]["kind"] == "check" and s.view["advice"]["text"]
    assert s.view["advice"]["instead"] is None and "instead" not in s.view["actions"] and "next" in s.view["actions"]
    # an older page still had the button: the learner gets what was suggested first, and nothing is said to have been dropped of that
    move(s, "instead")
    assert on_screen(s)[2]["for"] == "check" and on_screen(s)[2]["id"] == row.executed["basis"]["path"]["id"]
    fact = dropped(s)[0]
    assert (fact.payload["card"], fact.payload["decision_id"], fact.payload["beside"]) == (other["id"], None, row.id)
    assert steps(s)[row.id]["standing"]["state"] != "dropped"


# ── while the planner is still thinking ───────────────────────────────────────

def asked_and_waiting(s, monkeypatch, policy="agent_memory"):
    group(monkeypatch, policy)
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL)
    source = _inst(s).id
    move(s, "help")
    s.hold()
    if s.view["screen"] == "help":
        move(s, "continue")
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    row = rows(s, kind="between")[-1]
    assert row.status == "requested" and s.view["advice"]["waiting"]
    return source, row


@pytest.mark.parametrize("policy", ["agent_memory", "agent"])
def test_an_answer_that_comes_after_the_correction_is_kept_and_not_used(s, monkeypatch, policy):
    source, row = asked_and_waiting(s, monkeypatch, policy)
    withdraw(s, source)
    assert decisions.resolve(row.id) == "stale"
    s.db.expire_all()
    assert row.proposal and row.executed is None                                     # what she answered is on record
    fact = dropped(s)[-1]
    assert (fact.payload["why"], fact.payload["decision_id"]) == (pathway.WITHDRAWN, row.id)
    new = rows(s, kind="between")[-1]
    assert new.id != row.id and (new.executor, new.fallback_reason) == ("rule", pathway.WITHDRAWN)
    assert AFTER_HELP not in (new.executed["basis"].get("path") or {}).get("reasons", [])
    reread(s)
    assert not s.view["advice"].get("waiting") and s.view["advice"]["kind"] not in (None, "again", "check")
    assert decisions.resolve(row.id) is None and len(dropped(s)) == 1
    move(s, "next")
    assert s.view["screen"] == "task" and AFTER_HELP not in (on_screen(s)[2] or {}).get("reasons", [])


@pytest.mark.parametrize("policy", ["agent_memory", "agent"])
def test_an_answer_whose_reason_still_holds_is_used_like_a_choice_that_was_ready(s, monkeypatch, policy):
    """Another question was withdrawn meanwhile. Group A's prepared question stands then, and so does hers."""
    source, row = asked_and_waiting(s, monkeypatch, policy)
    withdraw(s, next(e.instance_id for e in facts(s, "probe_answered") if e.instance_id != source))
    assert decisions.resolve(row.id) == "executed"
    s.db.expire_all()
    assert (row.executor, row.fallback_reason) == ("agent", None) and not dropped(s)
    reread(s)
    assert s.view["advice"]["kind"] == "check"
    move(s, "next")
    assert on_screen(s)[2]["reasons"][0] == AFTER_HELP


def test_a_late_answer_that_was_no_answer_is_made_up_for_from_the_corrected_record(s, monkeypatch):
    """She failed, and the stand-in kept with the question rests on the withdrawn one: the rule decides again."""
    source, row = asked_and_waiting(s, monkeypatch)
    s.fake.answer = FAILURES["not_json"][0]
    withdraw(s, source)
    assert decisions.resolve(row.id) == "stale"
    move(s, "next")
    assert s.view["screen"] == "task" and AFTER_HELP not in (on_screen(s)[2] or {}).get("reasons", [])


def test_a_learner_who_does_not_wait_gets_no_choice_from_before_the_correction(s, monkeypatch):
    source, row = asked_and_waiting(s, monkeypatch)
    assert AFTER_HELP in row.rule_proposal["basis"]["path"]["reasons"]               # the stand-in kept with it, too
    withdraw(s, source)
    move(s, "next")
    assert s.view["screen"] == "task" and AFTER_HELP not in (on_screen(s)[2] or {}).get("reasons", [])
    s.db.expire_all()
    assert row.status in ("stale", "superseded") and decisions.resolve(row.id) is None


# ── the learning map ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_map_suggests_anew_and_the_old_card_opens_nothing(s, monkeypatch, policy):
    group(monkeypatch, policy)
    s.fake.answer = by_the_book
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    page = the_map(s)
    old = page["mira"]["moves"][0]
    card = page["suggestion"]["card"]
    row = rows(s, kind="path")[-1]
    gone = [e.instance_id for e in facts(s, "probe_answered", "answer_graded") if e.payload.get("outcome") != "correct"]
    assert gone
    withdraw(s, *gone)
    now = the_map(s)
    assert now["suggestion"] is None or now["suggestion"]["card"] != card, "the reason of that card was withdrawn"
    r = s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson", "receipt": page["receipt"],
                                                 "focus": {"operation": old["operation"]}, **{k: old[k] for k in ("choice", "card") if k in old}})
    if r.status_code == 200:                                                         # the old page: the unit opens, not that exercise
        s.view = s.client.get(f"/api/teaching/runs/{r.json()['run_id']}").json()
        if s.view["screen"] == "welcome":
            move(s, "start")
        assert next_card(s) != row.executed["basis"]["path"]["id"]
    s.db.expire_all()
    assert row.executed["basis"]["path"]["id"] and rows(s, kind="path")[0].id == row.id      # what it suggested then is on record


def next_card(s):
    return (on_screen(s)[2] or {}).get("id")


def test_a_correction_between_the_press_on_the_map_and_the_first_question(s, monkeypatch):
    """The lesson was opened for one exercise, its first page is on screen, and then its reason goes."""
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    gone = [e.instance_id for e in facts(s, "probe_answered", "answer_graded") if e.payload.get("outcome") != "correct"]
    step, real = the_map(s)["mira"]["moves"][0], orch._first_question
    card = rows(s, kind="path")[-1].executed["basis"]["path"]["id"]

    def then_withdrawn(*a, **kw):
        out = real(*a, **kw)
        assert out and out["card"]["id"] == card                                     # looked up and found ...
        assessment.invalidate(s.db, gone, reason="Two right answers", by="QA")       # ... and its reason goes before the lesson has it
        return out
    monkeypatch.setattr(orch, "_first_question", then_withdrawn)
    go(s, step)
    if s.view["screen"] == "welcome":
        move(s, "start")
    assert s.view["screen"] == "task" and next_card(s) != card
    assert [e.payload["card"] for e in dropped(s)] == [card]


# ── a wrong answer that was met with an earlier one ───────────────────────────

ORDER = "op:insertAtHead:ordering"
EARLY = ("newNode =", "head =", "newNode.next =")


def too_early(s):
    lines = _inst(s).private_grading["question"]["pseudocode"]
    return order(s, [next(i for i, ln in enumerate(lines) if ln.startswith(w)) for w in EARLY])


def test_this_happened_before_is_not_said_when_before_was_withdrawn(s, monkeypatch):
    lesson(s, monkeypatch, ORDER, intra=3, every=True)
    first = _inst(s).id
    move(s, "submit", too_early(s))
    to_result(s)
    withdraw(s, first)
    agree(s, op="insertAtHead", restart=True)
    if s.view["screen"] == "welcome":
        move(s, "start")
    assert on_screen(s)[0] == ORDER
    move(s, "submit", too_early(s))
    assert s.view["teacher_turn"]["title"] != "This happened before"


def an_earlier_one_like_it(s, monkeypatch, policy, says=None):
    """The same mistake as in the lesson before, answered with a word about that one. Returns the earlier question."""
    group(monkeypatch, policy)
    s.fake.answer = lambda inp: by_the_book(inp) if inp.get("candidates") and inp.get("contract") != "2" else says(inp)
    lesson(s, monkeypatch, ORDER, intra=3, every=True)
    first = _inst(s).id
    move(s, "submit", too_early(s))
    to_result(s)
    agree(s, op="insertAtHead", restart=True)
    if s.view["screen"] == "welcome":
        move(s, "start")
    assert on_screen(s)[0] == ORDER
    return first


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_word_about_an_earlier_question_is_taken_back_when_that_one_is_withdrawn(s, monkeypatch, policy):
    from app.services.teaching import lesson_teacher
    first = an_earlier_one_like_it(s, monkeypatch, policy, says=lesson_teacher.stand_in)
    move(s, "submit", too_early(s))
    was = copy.deepcopy(s.view["teacher_turn"])
    assert "earlier question" in was["text"]
    reread(s)
    assert s.view["teacher_turn"] == was                                             # nothing withdrawn: the same line
    withdraw(s, first)
    now = s.view["teacher_turn"]
    assert "earlier question" not in now["text"] and now["title"] != "This happened before"
    assert now["text"] and now.get("help_id") == was.get("help_id")                  # what their answer did, and the same help on record
    assert "earlier question" in ev_run(s).state["turn"]["text"]                     # what was said then stays


def test_the_reason_said_with_a_question_goes_when_what_it_named_is_withdrawn(s, monkeypatch):
    """The learner went on before Group B's planner answered: the reason stands beside the question itself."""
    source, _ = asked_and_waiting(s, monkeypatch)
    move(s, "next")
    assert (on_screen(s)[2] or {}).get("reason") == AFTER_HELP
    was = s.view["teacher_turn"]["text"]
    reread(s)
    assert s.view["teacher_turn"]["text"] == was
    withdraw(s, source)
    now = s.view["teacher_turn"]["text"]
    assert now and now != was and was.endswith(now)                                  # what to do is still said, why is not


def test_mira_answers_when_an_unrelated_question_was_withdrawn(s, monkeypatch):
    """What she read would be the same without it. Her answer is used, as a ready one would be."""
    says = teach(mira("explain", "consequence", "head moved first, and the next line used that new value."))
    first = an_earlier_one_like_it(s, monkeypatch, "agent_memory", says=says)
    s.hold()
    move(s, "submit", too_early(s))
    row = rows(s, kind="in_item")[-1]
    run = ev_run(s)
    other = TeachingInstance(**{c.key: copy.deepcopy(getattr(s.db.get(TeachingInstance, first), c.key)) for c in TeachingInstance.__table__.columns})
    other.id = "ti_never_answered"
    s.db.add(other)
    s.db.commit()
    withdraw(s, other.id)
    assert pathway.corrected(s.db, run, row.as_of_seq) and decisions.still_reads(s.db, run, row)
    assert decisions.resolve(row.id) == "executed"
    s.db.expire_all()
    assert (row.executor, row.fallback_reason) == ("agent", None)
    reread(s)
    assert "head moved first" in s.view["teacher_turn"]["text"]


def test_mira_does_not_answer_from_a_record_that_changed_meanwhile(s, monkeypatch):
    """Group B: her words about a wrong answer are on their way when an earlier question is withdrawn."""
    group(monkeypatch, "agent_memory")
    says = teach(mira("explain", "consequence", "You moved head too early before as well. The next line then used that new value."))
    s.fake.answer = lambda inp: by_the_book(inp) if inp.get("candidates") and inp.get("contract") != "2" else says(inp)
    lesson(s, monkeypatch, ORDER, intra=3, every=True)
    first = _inst(s).id
    move(s, "submit", too_early(s))
    to_result(s)
    agree(s, op="insertAtHead", restart=True)
    if s.view["screen"] == "welcome":
        move(s, "start")
    s.hold()
    move(s, "submit", wrong_choice(s) if on_screen(s)[0] != ORDER else too_early(s))
    row = rows(s, kind="in_item")[-1]
    assert row.status == "requested" and s.view["pending"]
    withdraw(s, first)
    assert decisions.resolve(row.id) == "executed"
    s.db.expire_all()
    assert (row.executor, row.fallback_reason) == ("rule", pathway.WITHDRAWN) and row.proposal
    reread(s)
    assert s.view["teacher_turn"]["text"] and s.view["teacher_turn"]["title"] != "This happened before"
    assert not s.view.get("pending")


# ── Unit 1's short questions ──────────────────────────────────────────────────

def a_basic_is_needed(s, monkeypatch, policy):
    group(monkeypatch, policy)
    s.fake.answer = by_the_book
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    suggested(s)
    inst = _inst(s)
    assert inst.item_key.startswith("ub:")
    return inst, inst.private_grading["path"]["skill"]


def everywhere(s, kc):
    """What the lesson's record, the teacher's page and the map say of one skill."""
    s.db.expire_all()
    page = the_map(s)
    return (record(s)[1][kc].state, next(k for k in way(s)["skills"] if k["id"] == kc)["state"],
            page["suggestion"]["skill"] if page["suggestion"] and "skill" in page["suggestion"] else None)


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_another_valid_showing_of_the_question_still_counts(s, monkeypatch, policy):
    inst, kc = a_basic_is_needed(s, monkeypatch, policy)
    item, first = inst.item_key, inst.id
    right(s)
    assert record(s)[1][kc].state != "need"
    first_run = s.view["run_id"]
    # the same question once more, in another lesson
    row = s.db.get(TeachingInstance, first)
    second = TeachingInstance(**{c.key: copy.deepcopy(getattr(row, c.key)) for c in TeachingInstance.__table__.columns})
    second.id = "ti_second"
    s.db.add(second)
    s.db.flush()
    closed = next(e for e in facts(s, "item_closed") if e.instance_id == first)
    run = ev_run(s)
    f = ev.Facts(s.db, run, run.revision, request_id="t_second")
    f.add("item_closed", dict(closed.payload, how="corrected"), instance_id="ti_second")
    s.db.commit()
    from app.services.teaching import next_record
    done = lambda: next_record.read(s.db, s.current["user"].id).done.get(item)       # noqa: E731
    assert done() == "corrected"                                                     # the last showing
    withdraw(s, "ti_second")
    assert done() == "independent" and record(s)[1][kc].state != "need"              # the one before it stands
    withdraw(s, first)
    assert done() is None and record(s)[1][kc].state == "need"
    assert s.view["run_id"] == first_run


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_withdrawn_short_question_is_no_practice_for_anyone(s, monkeypatch, policy):
    inst, kc = a_basic_is_needed(s, monkeypatch, policy)
    before = everywhere(s, kc)
    right(s)
    assert everywhere(s, kc)[:2] != before[:2]
    n = len(facts(s))
    withdraw(s, inst.id)
    assert everywhere(s, kc)[:2] == before[:2] == ("need", "need")
    # the need is back in every place, and nothing was rewritten
    kept = facts(s)
    assert kept[n].kind == "evidence_invalidated" and [e.kind for e in kept[:n]].count("item_closed") >= 1
    assert s.db.get(TeachingInstance, inst.id).issued_at is not None
    assert "withdrawn" in json.dumps([x["result"] for x in way(s)["steps"]])


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_withdrawn_short_question_is_not_put_in_a_second_time(s, monkeypatch, policy):
    inst, kc = a_basic_is_needed(s, monkeypatch, policy)
    right(s)
    withdraw(s, inst.id)
    own = next_rules.load()["foundations"][kc]
    given = []
    for _ in range(4):
        move(s, "stay") if "stay" in s.view["actions"] else None
        move(s, "next")
        given.append(on_screen(s)[0])
        right(s)
    assert inst.item_key not in given and set(given) & set(own), given               # the other one about the same basic
    # with none left the need stays, and nobody is kept in the unit for it
    import dataclasses
    from app.services.teaching import next_step
    rec = dataclasses.replace(record(s)[0], done={}, barred=frozenset(own), skills={}, judged={})
    assert next_step.skills(rec)[kc].state == "need"
    cards = next_step.on_map(rec)
    assert cards and not [c for c in cards if c["item"] in own]


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_all_done_is_not_all_done_when_one_was_withdrawn(s, monkeypatch, policy):
    """Doing all of a basic's short questions ends the need, right at first or not. A withdrawn one is not done."""
    inst, kc = a_basic_is_needed(s, monkeypatch, policy)
    own = next_rules.load()["foundations"][kc]
    from app.services.teaching import next_record, next_step
    rec = record(s)[0]
    import dataclasses
    all_done = dataclasses.replace(rec, done={k: "corrected" for k in own})
    assert next_step.skills(all_done)[kc].state != "need"
    one_less = dataclasses.replace(rec, done={k: "corrected" for k in own[1:]})
    assert next_step.skills(one_less)[kc].state == "need"
    assert next_record.read(s.db, s.current["user"].id).done == {}                   # not finished yet: nothing done


# ── what the teacher reads ────────────────────────────────────────────────────

@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_teacher_can_tell_what_was_decided_then_from_what_holds_now(s, monkeypatch, policy):
    source, row = a_check_is_ready(s, monkeypatch, policy)
    page = way(s)
    assert page["now"]["lesson"]["valid"] and page["now"]["lesson"]["decision_id"] == row.id
    assert steps(s)[row.id]["standing"]["state"] == "now" and steps(s)[row.id]["standing"]["withdrawn"] == 0
    withdraw(s, source)
    page, step = way(s), steps(s)[row.id]
    assert not page["now"]["lesson"]["valid"] and step["standing"]["state"] == "not_valid"
    assert 0 < step["standing"]["withdrawn"] <= step["standing"]["rested_on"]
    assert step["ran"]["for"] == "check"                                            # what was decided is still told as it was
    move(s, "next")
    old = steps(s)[row.id]
    assert old["standing"]["state"] == "dropped" and old["standing"]["seq"] == dropped(s)[-1].seq and old["ran"]["id"] == step["ran"]["id"]
    assert not [k for k in way(s)["skills"] if k["id"] == "KC07" and k["open"]]
    now = way(s)["now"]["lesson"]
    assert now is None or now["decision_id"] != row.id
    new = next(r for r in reversed(rows(s, kind="between")) if (r.rendered or {}).get("instance") == _inst(s).id)
    assert steps(s)[new.id]["standing"]["withdrawn"] == 0


# ── what a planner is told, and what is counted ───────────────────────────────

def test_the_planner_is_not_told_how_a_withdrawn_question_went(s, monkeypatch):
    """The lesson's own list still says "assisted": that was an answer to a question that does not count."""
    source, _ = a_check_is_ready(s, monkeypatch, "agent_memory")
    assert s.fake.calls[-1]["input"]["where"]["last_question"]["how"] == "assisted"
    withdraw(s, source)
    run, rec = ev_run(s), record(s)[0]
    assert run.state["finished"][-1]["how"] == "assisted"                            # the lesson's own list is as it was
    asked = pathway.asked(s.db, run, run.state, rec, pathway.startable(rec), kind="path", trigger="return")
    assert asked["where"]["last_question"]["how"] == "withdrawn"
    assert not [r for r in asked["skills"] if r.get("helped") or r["state"] in ("open", "need")]


def test_what_mira_counts_of_the_last_lesson_leaves_a_withdrawn_question_out(s, monkeypatch):
    group(monkeypatch, "agent_memory")
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL)
    source = _inst(s).id
    to_result(s)
    withdraw(s, source)
    agree(s, op="insertAtTail", restart=True)
    assert "Last lesson" not in json.dumps(s.view["teacher_turn"])


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_choice_that_was_dropped_is_not_counted_as_one_that_was_made_for_the_learner(s, monkeypatch, policy):
    from app.models.teaching import LearnerProfile
    from app.services.teaching import outcomes

    def made_by():
        s.db.expire_all()
        return outcomes.report(s.db, s.db.query(LearnerProfile).all())["groups"][policy]["made_by"]
    source, _ = a_check_is_ready(s, monkeypatch, policy)
    before = made_by()
    withdraw(s, source)
    move(s, "next")
    after, mine = made_by(), "rule" if policy == "rule" else "fake"
    assert after["dropped"] == 1 and after.get(mine, 0) == before[mine] - 1 + (policy == "rule")
    assert after.get("fallback", 0) == before.get("fallback", 0) + (policy != "rule")
    assert "dropped" in outcomes.SOURCES


@pytest.mark.parametrize("kind", ["between", "path"])
def test_an_answer_lost_to_a_correction_says_so_on_its_row(s, monkeypatch, kind):
    if kind == "between":
        source, row = asked_and_waiting(s, monkeypatch)
    else:
        group(monkeypatch, "agent_memory")
        s.fake.answer = by_the_book
        s.hold()
        place(s)
        walk(s, {"D1": "wrong", "D1a": "wrong"})
        row, source = rows(s, kind="path")[-1], facts(s, "probe_answered")[0].instance_id
        assert row.status == "requested"
    withdraw(s, source)
    assert decisions.resolve(row.id) == "stale"
    s.db.expire_all()
    assert row.fallback_reason == pathway.WITHDRAWN and decisions.source_of(row) == "stale"


def test_a_decision_names_the_rule_that_closes_what_is_open(s, monkeypatch):
    _, row = a_check_is_ready(s, monkeypatch, "agent_memory")
    assert row.versions["follow_ups"] == follow_ups.rule() and row.versions["rubric"] == assessment.RUBRIC_VERSION


def test_the_memory_ablation_is_offered_checks_by_its_own_plan_alone(s, monkeypatch):
    """Which units offer a check first says something about the learner's answers, so it goes by the same plan."""
    group(monkeypatch, "agent")
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL)
    helped(s)
    agree(s, op="insertAtTail", restart=True)
    from app.services.teaching import next_record
    uid, run = s.current["user"].id, ev_run(s)
    now = pathway.for_map(s.db, uid, run.module_id, run.scope)
    own, whole = (next_record.read(s.db, uid, only_run=x) for x in (run.id, None))
    assert now.plan == run.id and {u: c["id"] for u, c in now.offers.items()} == {u: c["id"] for u, c in pathway._offers(own).items()}
    assert pathway._offers(own) == {} != pathway._offers(whole)                      # nothing was answered in this plan yet


# ── two tabs on one page of the map ────────────────────────────────────────────

@pytest.mark.parametrize("moved", [True, False])
def test_a_refusal_from_before_another_tab_moved_the_plan_is_looked_at_again(s, monkeypatch, moved):
    """The second tab read the plan before the first one opened the lesson and the map after it: "This suggestion
    has changed" was no answer to its press. When nothing moved, the refusal is the answer (races: teaching_pg_check.py)."""
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    step, real, tries = the_map(s)["mira"]["moves"][0], orch._first_question, []
    body = lambda: {"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": step["operation"]},    # noqa: E731
                    "receipt": the_map(s)["receipt"], **{k: step[k] for k in ("choice", "card") if k in step}}
    other, mine = body(), body()

    def late(*a, **kw):
        tries.append(1)
        if len(tries) > 1:
            return real(*a, **kw)
        if moved:
            assert s.client.post("/api/teaching/runs", json=other).status_code == 200
        raise orch.Conflict("This suggestion has changed since you opened the page.")
    monkeypatch.setattr(orch, "_first_question", late)
    r = s.client.post("/api/teaching/runs", json=mine)
    if not moved:
        assert r.status_code == 409 and len(tries) == 1
        return
    assert r.status_code == 200, r.text
    assert r.json()["run_id"] == s.client.post("/api/teaching/runs", json=other).json()["run_id"]        # the one lesson there is
    assert s.db.query(TeachingRun).filter_by(user_id=s.current["user"].id, active_slot="1").count() == 1


# ── what does not change ──────────────────────────────────────────────────────

def test_without_miras_next_steps_the_courses_own_question_stands(s, monkeypatch):
    """With the switch off the course gives its own next question, which rests on no evidence."""
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    first_question(monkeypatch, FILL)
    place(s)
    walk(s, {})
    agree(s, op="removeAtHead")
    move(s, "start")
    source = _inst(s).id
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    prepared = ev_run(s).state["prepared"]["instance"]
    withdraw(s, source)
    move(s, "next")
    assert _inst(s).id == prepared and not dropped(s)


def test_the_reason_a_choice_was_dropped_has_words(s):
    assert decisions.says(pathway.WITHDRAWN) and decisions.says(pathway.WITHDRAWN) != pathway.WITHDRAWN
    w = next_rules.words()["again"]
    assert w["title"] and w["text"] and w["label"] and "withdrawn" not in w["text"].lower() + w["title"].lower()


# ── the second look: what else reads a record that changed ─────────────────────

def test_a_summary_names_no_choice_of_the_rule_while_group_bs_planner_has_not_been_asked_again(s, monkeypatch):
    """A question is withdrawn after the lesson ended. The planner's choice is out of date, and she is asked when
    the map opens. Until then the summary says nothing: the rule's choice there would be Group A's."""
    group(monkeypatch, "agent_memory")
    monkeypatch.setattr(course, "MAX_ITEMS", 2)
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL)
    source = _inst(s).id
    helped(s)
    for _ in range(4):
        if "stay" in s.view["actions"]:
            move(s, "stay")
        if s.view["screen"] == "summary":
            break
        move(s, "next")
        if s.view["screen"] == "task":
            right(s)
    reread(s)
    assert s.view["screen"] == "summary" and s.view["outcomes"]["suggested"]["text"], s.view["screen"]
    withdraw(s, source)
    now = s.view["outcomes"]["suggested"]
    assert (now["waiting"], now["text"], now["moves"]) == (False, None, []) and now["title"]
    r = s.client.post("/api/teaching/me/path/ask", json={"request_id": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    reread(s)
    assert s.view["outcomes"]["suggested"]["text"]                                   # she was asked, and it is hers


def test_a_choice_goes_when_the_question_before_it_was_withdrawn_even_from_another_lesson(s, monkeypatch):
    """What the planner reads names the question that was closed last and how it went. At the start of a lesson
    that is one from the lesson before."""
    group(monkeypatch, "agent_memory")
    s.fake.answer = by_the_book
    lesson(s, monkeypatch, FILL)
    source = _inst(s).id
    right(s)
    run = ev_run(s)
    row = rows(s, kind="between")[-1]
    row.as_of_seq = facts(s)[-1].seq
    s.db.commit()
    other = copy.deepcopy(run.state)
    other["finished"] = []                                                           # a lesson that has only begun
    run.state = other
    s.db.commit()
    assert decisions.still_reads(s.db, run, row)
    assessment.invalidate(s.db, [source], reason="Two right answers", by="QA")
    s.db.expire_all()
    run = ev_run(s)
    assert not decisions.still_reads(s.db, run, row)


@pytest.mark.parametrize("claimed", [False, True], ids=["not asked yet", "being asked"])
def test_a_choice_dropped_while_the_planner_thinks_says_so_on_its_row_at_once(s, monkeypatch, claimed):
    """The learner goes on first. The row is closed then, whether or not the planner is at work on it, and what
    she answers later is kept beside it. A process that ends in between leaves no row that waits for ever."""
    source, row = asked_and_waiting(s, monkeypatch)
    late = {}
    if claimed:
        def slow(inp):
            withdraw(s, source)
            move(s, "next")
            s.db.expire_all()
            late["row"] = (row.status, row.fallback_reason, row.resolved_at is not None)
            return by_the_book(inp)
        s.fake.answer = slow
        assert decisions.resolve(row.id) == "stale"
        assert late["row"] == ("stale", pathway.WITHDRAWN, True)
    else:
        withdraw(s, source)
        move(s, "next")
        assert decisions.resolve(row.id) is None
    s.db.expire_all()
    assert (row.status, row.fallback_reason) == ("stale", pathway.WITHDRAWN) and row.executed is None
    assert bool(row.proposal) == claimed and [f.payload["decision_id"] for f in dropped(s)] == [row.id]
    new = next(r for r in reversed(rows(s, kind="between")) if (r.rendered or {}).get("instance") == _inst(s).id)
    assert new.id != row.id and new.fallback_reason == pathway.WITHDRAWN


def test_an_unrelated_correction_takes_nothing_from_a_learner_who_does_not_wait(s, monkeypatch):
    """The planner had not answered, and another question was withdrawn. The stand-in kept with the question still
    holds: it runs like on any other day, and the record names no correction as the reason."""
    source, row = asked_and_waiting(s, monkeypatch)
    withdraw(s, next(e.instance_id for e in facts(s, "probe_answered") if e.instance_id != source))
    move(s, "next")
    assert s.view["screen"] == "task" and not dropped(s)
    s.db.expire_all()
    assert (row.status, row.executor, row.fallback_reason) == ("superseded", "rule", "not_ready")
    assert row.rendered["instance"] == _inst(s).id

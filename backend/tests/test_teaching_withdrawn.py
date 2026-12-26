"""A question that is found faulty is withdrawn (assessment.invalidate). From then on its answer
says nothing: not to a placement that is still running, not to its groups, not to a planner,
whichever of the student's runs holds the correction. What was asked and answered stays on
record as it was. (Two faults found by the independent review of TA6.6 Phase B.)

One correction can name questions of several runs and is one fact in one of them. Both cases
are tested everywhere: the fact in an earlier run, and in the run at hand. `withdraw` decides
which through the order of the names, and checks it.

The planner's part reads what the (fake) model was really sent, and the input its decision row
keeps. Synthetic learners, an in-memory database, no paid call.
"""
import itertools
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import TeachingDecision, TeachingInstance
from app.services.teaching import (assessment, decisions, grading, lesson_teacher, memory, placement_first, projection,
                                   teacher)
from app.services.teaching import candidates as C
from app.services.teaching import events as ev
from app.services.teaching import placement_engine as engine

from placement_walk import (LEARNERS, agree, attempts, choose, course_untouched, facts, key, one, outcome, place, run_of,
                            the_record_agrees, walk)
from test_teaching_events import _inst, _script, _state, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_isolation import same_pool  # noqa: F401  (a fixture)
from test_teaching_lesson import lesson
from test_teaching_lesson_b import put
from test_teaching_planner import move, tutor  # noqa: F401  (tutor is a fixture: the fake model)
from test_teaching_policy import item, pick

MODEL_GROUPS = ("agent", "agent_memory")


@pytest.fixture(autouse=True)
def _placement_first(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")


def shown(s, question):
    """Every time this question was on this student's screen, oldest first (`D1`, `P01`, or a
    whole item key)."""
    name = question if ":" in question else f"{'pb' if question[0] == 'P' else 'lab'}:{question}"
    return [e.instance_id for e in facts(s, "item_issued") if e.payload["item_key"] == name]


def withdraw(s, *instance_ids):
    """The real correction. Its one fact is in the run of the question named last."""
    out = assessment.invalidate(s.db, list(instance_ids), reason="two right answers", by="test")
    assert out["unknown"] == [] and out["students"] == 1
    fact = facts(s, "evidence_invalidated")[-1]
    assert fact.run_id == s.db.get(TeachingInstance, instance_ids[-1]).run_id
    assert set(fact.payload["instance_ids"]) == set(instance_ids)
    return fact


def exit_of(s):
    return s.view["placement"]["exit"]["reason"]


# ── a placement that is still running ─────────────────────────────────────────

def test_a_withdrawn_miss_ends_nothing_and_is_in_no_group(agent):
    """The review's first case: D1 is missed, and found faulty while D1a is on screen. Then D1a
    is missed too. That is one miss, not the two that end the questions."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    withdraw(agent, *shown(agent, "D1"))
    the_record_agrees(agent)
    one(agent, "wrong")
    assert (agent.view["screen"], key(agent), agent.view["placement"]["status"]) == ("task", "P01", "running")
    the_record_agrees(agent)
    assert walk(agent, each=the_record_agrees) == ["P01", "D2", "P04", "P05", "P07", "P08", "P10", "P11"]
    out = outcome(agent)
    assert (out["exit"]["reason"], out["exit"]["missing"]) == (engine.COMPLETE, [])
    assert out["groups"]["needs_practice"] == [] and out["groups"]["worth_checking"] == ["KC01"]
    assert (out["skills"]["KC02"]["group"], out["skills"]["KC02"]["why"]) == ("not_assessed", "withdrawn")
    assert (out["asked"], out["answered"], out["withdrawn"]) == (10, 9, 1)
    assert agent.view["placement"]["coverage"][0] == {"area": "foundations", "asked": 3, "answered": 2, "withdrawn": 1}
    course_untouched(agent)
    # the same answers from someone whose questions were fine: two misses, and it ends
    agent.current["user"], agent.view = agent.bob, {}
    place(agent)
    assert walk(agent, {"D1": "wrong", "D1a": "wrong"}) == ["D1", "D1a"]
    assert exit_of(agent) == engine.MISSING and outcome(agent)["groups"]["needs_practice"] == ["KC01", "KC02"]
    the_record_agrees(agent)


@pytest.mark.parametrize("named", [("D2",), ("D2", "D2a"), ("D2a", "D2")],
                         ids=["one, held by the run before", "both, held by this run", "both, held by the run before"])
def test_over_a_restart_whichever_run_holds_the_correction(agent, named):
    """D2 was missed in the run before; D2a is on screen in this one, and is missed as well."""
    place(agent)
    walk(agent, {"D2": "wrong"}, stop_at="D2a")
    before = run_of(agent).id
    place(agent, restart=True)
    walk(agent, stop_at="D2a")
    fact = withdraw(agent, *[shown(agent, q)[-1] for q in named])
    assert (fact.run_id == before) == (named[-1] == "D2") and run_of(agent).id != before
    the_record_agrees(agent)
    one(agent, "wrong")
    assert (key(agent), agent.view["placement"]["status"]) == ("P04", "running")
    walk(agent, each=the_record_agrees)
    out = outcome(agent)
    assert out["exit"]["reason"] == engine.COMPLETE and out["groups"]["needs_practice"] == []
    assert (out["skills"]["KC03"]["group"], out["skills"]["KC03"]["why"]) == (
        ("worth_checking", "missed_once") if named == ("D2",) else ("not_assessed", "withdrawn"))
    assert out["withdrawn"] == len(named)
    course_untouched(agent)


def test_a_withdrawn_right_answer_is_looked_at_again_with_another_question(agent):
    """It says nothing in either direction. The route's other question about arrows comes, never the
    same one, and the decision says why it is asked after a right answer."""
    place(agent)
    walk(agent, stop_at="P01")
    withdraw(agent, *shown(agent, "D1"))
    one(agent)
    assert key(agent) == "D1a"
    row = agent.db.execute(select(TeachingDecision).order_by(TeachingDecision.created_at)).scalars().all()[-1]
    assert row.executed["item_key"] == "lab:D1a" and row.executed["basis"]["placement"]["withdrawn"] == ["lab:D1"]
    assert "found faulty" in row.executed["reason"]
    assert "found faulty" in teacher.decision_detail(agent.db, row.id)["record"]["why"]["rationale"]     # the teacher's page
    walk(agent, each=the_record_agrees)
    assert len(shown(agent, "D1")) == 1
    assert "KC02" in outcome(agent)["groups"]["not_assessed"] and "KC01" in outcome(agent)["groups"]["demonstrated"]


def test_a_question_withdrawn_while_it_is_on_screen_is_answered_for_the_record_only(agent):
    place(agent)
    agent.act("start")
    task = agent.view["task"]
    withdraw(agent, *shown(agent, "D1"))
    assert agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json()["task"] == task      # it stays
    one(agent, "wrong")
    (said,) = facts(agent, "probe_answered")
    assert (said.payload["item_key"], said.payload["outcome"]) == ("lab:D1", "wrong")
    assert key(agent) == "D1a"
    one(agent, "wrong")
    assert key(agent) == "P01"                                       # one miss that counts
    the_record_agrees(agent)


@pytest.mark.parametrize("question, comes_next, step", [("D1", "D1a", "arrows"), ("P01", "D4", None), ("D2", "P04", "links")],
                         ids=["the route's other question", "the step's second question", "nothing else asks it"])
@pytest.mark.parametrize("cut_off", ["a restart", "a practice plan"])
def test_a_question_withdrawn_before_its_answer_is_never_asked_again(agent, monkeypatch, cut_off, question, comes_next,
                                                                     step):
    """It was on screen when the attempt was cut off. A question left open is asked again when the
    attempt goes on (nothing was answered), but not when it was found faulty in between."""
    place(agent)
    walk(agent, stop_at=question)
    withdraw(agent, *shown(agent, question))
    if cut_off == "a practice plan":
        _script(monkeypatch, "lab:unlink")
        agree(agent, "practice", restart=True)
    place(agent, restart=True)
    assert agent.view["placement"]["asked"] == ["D1", "P01", "D2"].index(question)
    then = walk(agent, each=the_record_agrees)
    assert then[0] == comes_next and question not in then and len(shown(agent, question)) == 1
    out = outcome(agent)
    assert [n["step"] for n in out["not_asked"] if n["why"] == "withdrawn"] == ([step] if step else [])
    assert out["withdrawn"] == 0                                     # no answer was taken back: there was none


def test_a_question_left_open_is_asked_again_when_nothing_is_wrong_with_it(agent):
    place(agent)
    agent.act("start")
    place(agent, restart=True)
    agent.act("start")
    assert key(agent) == "D1" and len(shown(agent, "D1")) == 2


def test_a_question_withdrawn_elsewhere_is_not_asked_here(agent, monkeypatch):
    """In a practice plan, and in an attempt that was skipped: this one is another attempt."""
    _script(monkeypatch, "lab:D2")
    agent.open_run()
    agent.act("start")
    one(agent, "wrong")
    agent.act("next")
    place(agent)
    agent.act("start")
    agent.act("finish")
    assert exit_of(agent) == engine.SKIPPED
    withdraw(agent, *shown(agent, "D2"), *shown(agent, "D1"))
    place(agent)
    then = walk(agent, each=the_record_agrees)
    assert then[:3] == ["D1a", "P01", "P04"] and {"D1", "D2"}.isdisjoint(then)
    assert [n["step"] for n in outcome(agent)["not_asked"] if n["why"] == "withdrawn"] == ["arrows", "links"]


def test_an_answer_that_stands_here_is_not_named_when_another_showing_was_faulty(agent, monkeypatch):
    """Each showing draws its own board and choices. The one in a practice plan had the fault: the
    answer given here counts, and no decision says that a question of this route is out."""
    _script(monkeypatch, "lab:D1")
    agent.open_run()
    agent.act("start")
    one(agent, "wrong")
    agent.act("next")
    place(agent)
    walk(agent, stop_at="P01")
    withdraw(agent, shown(agent, "D1")[0])
    one(agent)
    assert key(agent) == "D2"                                        # D1 was right here: no second look at arrows
    row = agent.db.execute(select(TeachingDecision).order_by(TeachingDecision.created_at)).scalars().all()[-1]
    assert row.executed["item_key"] == "lab:D2" and "withdrawn" not in row.executed["basis"]["placement"]
    assert "found faulty" not in row.executed["reason"]
    walk(agent, each=the_record_agrees)
    assert len(shown(agent, "D1")) == 2 and outcome(agent)["withdrawn"] == 0
    assert outcome(agent)["skills"]["KC02"]["why"] == "right_seen_before"      # it counts, as a question seen before does


@pytest.mark.parametrize("how", ["wrong", "right"])
def test_withdrawals_add_nothing_to_the_limits(agent, how):
    """Every answer is taken back as soon as the next question is up: the attempt still asks at most
    six questions and four more, none of them twice, and ends once."""
    place(agent)
    agent.act("start")
    seen = []
    while agent.view["screen"] == "task":
        seen.append(key(agent))
        one(agent, how)
        withdraw(agent, *shown(agent, seen[-1]))
        the_record_agrees(agent)
    parts = {s["id"]: s["part"] for s in engine.load()["route"]}
    log = outcome(agent)["log"]
    assert len(set(seen)) == len(seen) == len(log) <= engine.most(engine.load())
    assert sum(parts[e["step"]] == "first" for e in log) == 6 and sum(parts[e["step"]] == "more" for e in log) <= 4
    assert len(facts(agent, "placement_ended")) == 1 and all(len(shown(agent, q)) == 1 for q in seen)
    assert outcome(agent)["groups"]["needs_practice"] == [] and exit_of(agent) in (engine.COMPLETE, engine.LIMIT)
    course_untouched(agent)


@pytest.mark.parametrize("ends", ["the button", "a unit on the map"])
def test_the_learner_ends_it_after_a_correction(agent, ends):
    """Between the last answer and the end nothing is asked: the outcome reads the correction too.
    Taking back the only answer is no skip, so it opens no second attempt."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    withdraw(agent, *shown(agent, "D1"))
    if ends == "the button":
        agent.act("finish")
        assert agent.view["placement"]["coverage"][0]["withdrawn"] == 1
    else:
        choose(agent)
    out = outcome(agent)
    assert out["exit"]["reason"] == (engine.STOPPED if ends == "the button" else engine.CHOSE_UNIT)
    assert (out["asked"], out["answered"], out["withdrawn"], out["left_open"]) == (1, 0, 1, "lab:D1a")
    assert out["groups"]["worth_checking"] == [] and out["skills"]["KC02"]["why"] == "withdrawn"
    the_record_agrees(agent)
    assert place(agent, expect=409, restart=True).json()["detail"] == placement_first.DONE


def test_ending_it_on_a_question_that_was_just_withdrawn_is_still_their_choice(agent):
    """The last question of the route is on screen when it is found faulty. The rules have nothing
    left to ask, but the learner pressed the button: the record says who ended it."""
    place(agent)
    walk(agent, stop_at="P11")
    withdraw(agent, *shown(agent, "P11"))
    agent.act("finish")
    out = outcome(agent)
    assert (exit_of(agent), out["exit"]["by"], out["left_open"]) == (engine.STOPPED, "learner", "pb:P11")
    assert [n for n in out["not_asked"] if n["why"] == "withdrawn"] == [{"step": "one_node", "part": "more", "why": "withdrawn"}]
    the_record_agrees(agent)


# ── what a correction never changes ───────────────────────────────────────────

def test_the_first_answers_the_facts_and_the_exposures_stay_as_they_were(agent):
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")

    def record():
        agent.db.expire_all()
        return [(e.id, e.seq, e.run_id, e.instance_id, e.kind, json.dumps(e.payload, sort_keys=True)) for e in facts(agent)]
    before = record()
    withdraw(agent, *shown(agent, "D1"))
    walk(agent, {"D1a": "wrong"})
    lesson(agent)
    assert record()[:len(before)] == before
    first = attempts(agent)[-1]["log"][0]
    assert (first["item"], first["outcome"], first["withdrawn"], first["instance"]) == (
        "lab:D1", "wrong", True, shown(agent, "D1")[0])
    snap = decisions.snapshot(agent.db, run_of(agent), _state(agent))
    assert snap.exposures["lab:D1"] == {"issued": 1}                 # seen is seen: it is new to nobody
    assert not [c for c in C.between(snap) if c["item_key"] == "lab:D1" and not c["seen"]]


@pytest.mark.parametrize("named", [("D1", "D1a"), ("D1a", "D1")], ids=["held by this run", "held by the run before"])
def test_an_attempt_that_is_over_stays_over_as_it_was_recorded(agent, named):
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    place(agent, restart=True)
    walk(agent, {"D1a": "wrong"})
    told, screen = outcome(agent), agent.view
    withdraw(agent, *[shown(agent, q)[-1] for q in named])
    assert outcome(agent) == told and told["groups"]["needs_practice"] == ["KC01", "KC02"]
    assert agent.client.get(f"/api/teaching/runs/{screen['run_id']}").json() == screen
    assert [e["withdrawn"] for e in attempts(agent)[-1]["log"]] == [True, True]      # and what counts now can be read
    the_record_agrees(agent)
    assert place(agent, expect=409, restart=True).json()["detail"] == placement_first.DONE
    lesson(agent)                                                    # a unit can be chosen as before
    assert agent.view["screen"] == "welcome" and len(facts(agent, "placement_ended")) == 1


def test_one_correction_for_two_students_is_one_fact_each(agent):
    """The same tool call for a whole class: each student's fact names that student's questions only."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    alices = agent.view
    mine = shown(agent, "D1")
    agent.current["user"], agent.view = agent.bob, {}
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    theirs = shown(agent, "D1")
    out = assessment.invalidate(agent.db, [*theirs, *mine], reason="two right answers", by="test")
    assert out["students"] == 2
    for user, ids in ((agent.alice, mine), (agent.bob, theirs)):
        assert set(ev.withdrawn(agent.db, user.id, "singly", "agent_practice")) == set(ids)
    one(agent, "wrong")
    assert key(agent) == "P01"
    agent.current["user"], agent.view = agent.alice, alices
    one(agent, "wrong")
    assert key(agent) == "P01"
    assert ev.withdrawn(agent.db, agent.alice.id, "singly", "another_scope") == {}


@pytest.mark.parametrize("order", list(itertools.permutations(("D1", "P01", "D2"))))
def test_the_run_of_the_last_named_question_holds_the_correction(agent, order):
    """It is one fact in one run, and which one no longer depends on the order the database answers in."""
    runs = {}
    place(agent)
    for q in ("D1", "P01", "D2"):
        walk(agent, stop_at=q)
        runs[q] = run_of(agent).id
        one(agent)
        place(agent, restart=True)
    ids = [shown(agent, q)[-1] for q in order]
    out = assessment.invalidate(agent.db, [ids[0], "ti_nope", *ids], reason="two right answers", by="test")
    assert out["unknown"] == ["ti_nope"] and out["students"] == 1
    (fact,) = facts(agent, "evidence_invalidated")
    assert fact.run_id == runs[order[-1]] and fact.payload["instance_ids"] == sorted(ids)


# ── what a planner is sent: a placement over two runs ─────────────────────────

def sent(s):
    """What the model was sent last, and what is said about the student in it."""
    inp = s.fake.calls[-1]["input"]
    return inp, inp["student"] if inp.get("contract") == lesson_teacher.CONTRACT else inp["profile"]


def about(inp):
    """Everything in an input that is about the student. (A card also says which misconceptions its
    question can show: that is about the question.)"""
    return json.dumps({k: v for k, v in inp.items() if k != "candidates"})


def kept(s):
    """The input the last decision's row keeps (what a replay or a teacher reads)."""
    rows = s.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == s.view["run_id"],
                                                       TeachingDecision.input.isnot(None))
                        .order_by(TeachingDecision.created_at)).scalars().all()
    return {k: v for k, v in rows[-1].input.items() if k != "_server"}


def _two_misses_in_two_runs(s):
    """D1 missed in run 1, D1a in run 2, where the attempt ends early."""
    place(s)
    walk(s, {"D1": "wrong"}, stop_at="D1a")
    first = run_of(s).id
    place(s, restart=True)
    walk(s, {"D1a": "wrong"})
    assert exit_of(s) == engine.MISSING and run_of(s).id != first
    return first, run_of(s).id


BOTH = [("D1a", "D1"), ("D1", "D1a")]
HELD = ["held by the first run", "held by this run"]


@pytest.mark.parametrize("policy", MODEL_GROUPS)
@pytest.mark.parametrize("named", BOTH, ids=HELD)
@pytest.mark.parametrize("when", ["before the unit is chosen", "in the lesson"])
def test_a_batch_correction_reaches_the_planner_whichever_run_holds_it(tutor, monkeypatch, policy, named, when):
    """The review's second case: both answers withdrawn in one call. The planner of this run reads
    nothing of the placement any more, also when the one correction is a fact of the run before."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    first, this = _two_misses_in_two_runs(tutor)

    def correct():
        fact = withdraw(tutor, *[shown(tutor, q)[-1] for q in named])
        assert fact.run_id == (first if named[-1] == "D1" else this)
    if when == "before the unit is chosen":
        correct()
        lesson(tutor)
        assert len(tutor.fake.calls) == 1                            # the lesson's first question
        assert sent(tutor)[0]["situation"]["last_item"] == {"item": "lab:D1a", "how": "withdrawn"}
    else:
        lesson(tutor)
        placed = sent(tutor)[1]["placement"]                         # until then it did read them: each its own part
        assert (placed["needs_practice"], placed["worth_checking"]) == (
            ([], ["KC01"]) if policy == "agent" else (["KC01", "KC02"], []))
        asked_before = kept(tutor)
        correct()
        assert kept(tutor) == asked_before                           # a decision keeps the input of its moment
        move(tutor, "start")
        move(tutor, "submit", answer(tutor, right=False))
        assert len(tutor.fake.calls) == 2 and sent(tutor)[0]["trigger"] == "wrong_answer"
    assert run_of(tutor).id == this and kept(tutor) == sent(tutor)[0]
    inp, student = sent(tutor)
    assert "placement" not in student and student["context_version"] == memory.CONTEXT_VERSION
    # that this run asked D1a may be read, never how it went. Run 1's question is another run's.
    theirs = {f["task"]: f["result"] for f in student["facts"] if f["task"] in ("D1", "D1a")}
    assert set(theirs.values()) <= {"invalid"} and not (policy == "agent" and "D1" in theirs)
    text = json.dumps(inp)
    assert "prediction" not in json.dumps(student["facts"]) and "short placement" not in text
    assert "two right answers" not in text and first not in text and this not in text


@pytest.mark.parametrize("policy, gone, reads", [
    ("agent", "D1", ("not_in_this_record", [], ["KC01"], 1)),        # its own answer, which stands
    ("agent", "D1a", None),                                          # nothing of its own left, and not a word of run 1
    ("agent_memory", "D1", ("not_in_this_record", [], ["KC01"], 1)),
    ("agent_memory", "D1a", ("not_in_this_record", [], ["KC02"], 1)),
])
def test_only_the_question_that_was_named_is_withdrawn(tutor, monkeypatch, policy, gone, reads):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    _two_misses_in_two_runs(tutor)
    withdraw(tutor, shown(tutor, gone)[-1])
    lesson(tutor)
    placed = sent(tutor)[1].get("placement")
    assert (placed and (placed["exit"], placed["needs_practice"], placed["worth_checking"], placed["answered"])) == reads


@pytest.mark.parametrize("policy", MODEL_GROUPS)
def test_a_question_withdrawn_before_the_end_is_named_no_exit_it_rests_on(tutor, monkeypatch, policy):
    """The correction came while the questions were running, in the run before. The attempt ended
    knowing it, so this run's part is all it needs: how it ended can be said."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    place(tutor)
    walk(tutor, {"D1": "wrong"}, stop_at="D1a")
    place(tutor, restart=True)
    walk(tutor, {}, stop_at="D1a")
    withdraw(tutor, *shown(tutor, "D1"))
    walk(tutor, LEARNERS["stops on the wrong node"])
    lesson(tutor)
    placed = sent(tutor)[1]["placement"]
    assert placed["worth_checking"] == ["KC06"] and "KC02" not in json.dumps(placed)
    # agent: the first question is not in its record at all, so it cannot say how the whole ended
    assert placed["exit"] == (placement_first.PARTLY if policy == "agent" else engine.COMPLETE)


# ── what a planner is sent: ordinary questions over two runs ──────────────────

TAG = "move-pointer-not-link"                                        # what a wrong pick of `curr` is tagged with


def _as(s, user, policy, monkeypatch):
    s.current["user"], s.view = user, {}
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)


def _tail_missed(s, restart=False):
    """The tail question, open after one wrong pick that execution tagged. Returns its showing."""
    s.open_run(restart=restart)
    move(s, "start")
    assert item(s.view) == "lab:tail"
    move(s, "submit", pick(s, "curr"))
    return s.view["task"]["instance_id"]


@pytest.mark.parametrize("policy", MODEL_GROUPS)
@pytest.mark.parametrize("last_named", [0, 1], ids=HELD)
def test_ordinary_answers_withdrawn_in_one_call_say_nothing_to_either_group(tutor, monkeypatch, policy, last_named):
    """The same rule outside a placement: the tagged guess, the state, the result of the last
    question. In the question that is on screen, and at the next choice."""
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    ids = [_tail_missed(tutor), _tail_missed(tutor, restart=True)]
    assert TAG in sent(tutor)[0]["hypotheses"]                       # what it starts from until the correction
    withdraw(tutor, ids[1 - last_named], ids[last_named])
    move(tutor, "submit", pick(tutor, "curr"))                       # missed again: the planner is asked again
    inp, profile = sent(tutor)
    assert (inp["kind"], inp["trigger"]) == ("in_item", "wrong_answer") and inp["situation"]["wrong_on_this_step"] == 2
    assert TAG not in about(inp) and kept(tutor) == inp
    _finish(tutor)                                                   # what comes next is asked for ahead
    inp, profile = sent(tutor)
    assert inp["kind"] == "between" and TAG not in about(inp) and profile["misconceptions"] == []
    # that the tail was asked may be read, never how it went
    assert {f["result"] for f in profile["facts"] if f["task"] == "tail"} <= {"invalid"}
    move(tutor, "next")
    _finish(tutor)
    inp, profile = sent(tutor)
    assert inp["kind"] == "between" and inp["situation"]["last_item"] == {"item": "lab:tail", "how": "withdrawn"}
    assert TAG not in about(inp) and {f["result"] for f in profile["facts"] if f["task"] == "tail"} <= {"invalid"}


def _finish(s):
    """The question on screen, answered right to its end."""
    while s.view["screen"] == "task":
        move(s, "submit", answer(s))


def test_the_result_of_the_last_question_is_still_said_when_it_stands(tutor, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    first = _tail_missed(tutor)
    _tail_missed(tutor, restart=True)
    withdraw(tutor, first)                                           # another showing: not the one that closes now
    _finish(tutor)
    assert TAG in about(sent(tutor)[0])
    move(tutor, "next")
    _finish(tutor)
    last = sent(tutor)[0]["situation"]["last_item"]
    assert last["item"] == "lab:tail" and last["how"] not in (None, "withdrawn")


@pytest.mark.parametrize("policy", MODEL_GROUPS)
def test_which_run_holds_the_correction_is_nowhere_in_the_input(tutor, monkeypatch, same_pool, policy):
    """Alice's correction is a fact of the run before, Bob's of the run at hand. Everything else is
    the same, and so is every byte the model is sent, in the question and at the next choice."""
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    read = {}
    for user, last_named in ((tutor.alice, 0), (tutor.bob, 1)):
        _as(tutor, user, policy, monkeypatch)
        ids = [_tail_missed(tutor), _tail_missed(tutor, restart=True)]
        withdraw(tutor, ids[1 - last_named], ids[last_named])
        read[user.username] = _next_three(tutor)
    assert read["alice"] == read["bob"]


def _next_three(s):
    """The next three inputs the model is sent, byte for byte: inside the withdrawn question, then
    two choices of what comes next (the second one says how the withdrawn question went)."""
    n = len(s.fake.calls)
    move(s, "submit", pick(s, "curr"))
    _finish(s)
    move(s, "next")
    _finish(s)
    raw = [c["raw"] for c in s.fake.calls[n:]]
    assert [json.loads(r)["kind"] for r in raw] == ["in_item", "between", "between"]
    assert json.loads(raw[-1])["situation"]["last_item"]["how"] == "withdrawn"
    return raw


def test_a_correction_brings_nothing_of_the_other_run_into_the_ablation(tutor, monkeypatch, same_pool):
    """`agent` reads this run and nothing else. A learner with an earlier run whose answer was
    withdrawn in the same call, and one who never had an earlier run: the same input."""
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank")
    read = {}
    for user in (tutor.alice, tutor.bob):
        _as(tutor, user, "agent", monkeypatch)
        earlier = [_tail_missed(tutor)] if user is tutor.alice else []
        here = _tail_missed(tutor, restart=bool(earlier))
        fact = withdraw(tutor, here, *earlier)                       # Alice's is held by the earlier run
        assert (fact.run_id != tutor.view["run_id"]) == bool(earlier)
        read[user.username] = _next_three(tutor)
    assert read["alice"] == read["bob"]


@pytest.mark.parametrize("policy", MODEL_GROUPS)
@pytest.mark.parametrize("last_named", [0, 1], ids=HELD)
def test_a_lesson_question_on_screen_suggests_no_guess_once_it_is_withdrawn(tutor, monkeypatch, policy, last_named):
    """Group B inside a unit's question (contract v2): the guesses it may start from."""
    monkeypatch.setattr(settings, "tutor_agent_placement", "off")
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)

    def missed(restart):
        lesson(tutor, restart=restart)
        move(tutor, "start")
        put(tutor, "op:insertAtHead:fill_blank")                     # the first blank offers `head`: alias-not-new
        move(tutor, "submit", _tagged(tutor))
        return tutor.view["task"]["instance_id"]
    ids = [missed(False), missed(True)]
    guesses = [h for h in sent(tutor)[0]["hypotheses"] if h not in C.HYPOTHESIS_EXTRA]
    assert guesses
    withdraw(tutor, ids[1 - last_named], ids[last_named])
    move(tutor, "submit", _tagged(tutor))
    inp, student = sent(tutor)
    assert inp["contract"] == lesson_teacher.CONTRACT and inp["this_question"]["wrong_on_this_step"] == 2
    assert inp["hypotheses"] == list(C.HYPOTHESIS_EXTRA) and student["misconceptions"] == []
    assert not [g for g in guesses if g in json.dumps(student)]
    assert {f["result"] for f in student["facts"]} == {"invalid"}


def _tagged(s):
    """A wrong pick on the blank that is open, one that execution tags with a misconception."""
    inst = _inst(s)
    priv = inst.private_grading
    target = grading.open_target(priv, _state(s)["progress"])
    for option in priv["slots"][target]["labels"]:
        g = grading.grade(priv, inst.public_payload, _state(s)["progress"],
                          SimpleNamespace(kind="blank", slot_id=target, option_id=option))
        if g.outcome == "wrong" and g.misconception_candidates:
            return {"kind": "blank", "slot_id": target, "option_id": option}
    raise AssertionError(f"no tagged choice on {target}")


# ── the moment a decision was made, and a consent epoch ───────────────────────

@pytest.mark.parametrize("mode", ["none", "structured"])
@pytest.mark.parametrize("named", BOTH, ids=HELD)
def test_a_correction_counts_from_its_own_moment_on(agent, mode, named):
    """A context rebuilt for a decision made before the correction reads what could be read then,
    whichever run the correction is in. One made after it does not read the answer."""
    _, this = _two_misses_in_two_runs(agent)
    fact = withdraw(agent, *[shown(agent, q)[-1] for q in named])

    evs = [projection.as_event(e) for e in facts(agent)]             # the whole record, the correction too

    def read(as_of):
        ctx = memory.build_context(agent.db, agent.alice.id, run_id=this, mode=mode, as_of_seq=as_of)
        assert ctx["trace"]["as_of_seq"] == as_of
        whole = memory.assemble(evs, as_of_seq=as_of, run={"run_id": this}, mode=mode)
        assert whole["context"].get("placement") == ctx["context"].get("placement")
        return ctx["context"].get("placement")
    before = read(fact.seq - 1)
    assert (before["needs_practice"], before["worth_checking"]) == (
        ([], ["KC01"]) if mode == "none" else (["KC01", "KC02"], []))
    assert read(fact.seq) is None


def test_a_decision_that_is_waiting_keeps_the_input_it_was_asked_with(tutor, monkeypatch):
    """The model is called after the response. A correction that comes in between is a later fact."""
    _two_misses_in_two_runs(tutor)
    lesson(tutor)
    move(tutor, "start")
    tutor.hold()
    move(tutor, "submit", answer(tutor, right=False))
    waiting, n = kept(tutor), len(tutor.fake.calls)
    assert tutor.view["pending"] and waiting["student"]["placement"]["needs_practice"] == ["KC01", "KC02"]
    withdraw(tutor, *[shown(tutor, q)[-1] for q in ("D1a", "D1")])
    decisions.resolve(_state(tutor)["pending"]["decision"])
    assert len(tutor.fake.calls) == n + 1 and sent(tutor)[0] == waiting == kept(tutor)


@pytest.mark.parametrize("mode", ["none", "structured"])
def test_a_consent_epoch_hides_answers_and_never_a_correction(agent, mode):
    """A new epoch began between the two answers. The first is not read at all, corrected or not.
    A correction made before the epoch still holds for a question that was answered after it."""
    place(agent)
    walk(agent, {"D1": "wrong"}, stop_at="D1a")
    place(agent, restart=True)
    walk(agent, stop_at="D1a")
    early = withdraw(agent, *shown(agent, "D1"), shown(agent, "D1a")[-1])      # D1a is still open
    one(agent, "wrong")
    walk(agent, LEARNERS["stops on the wrong node"])
    evs = [projection.as_event(e) for e in facts(agent)]
    run = {"run_id": run_of(agent).id}

    def read(since):
        out = memory.assemble(evs, as_of_seq=10**6, since_seq=since, run=run, mode=mode)
        placed = out["context"]["placement"]
        return (placed["demonstrated"], placed["worth_checking"], placed["answered"]), json.dumps(out["trace"])
    whole, _ = read(0)
    assert whole[1] == ["KC06"] and "KC01" not in json.dumps(whole)
    after, trace = read(early.seq)
    assert after == whole                                            # the epoch began after the correction: it holds
    d1 = next(e for e in evs if e["kind"] == "probe_answered" and e["payload"]["item_key"] == "lab:D1")
    assert d1["id"] not in trace and shown(agent, "D1")[0] not in trace        # and names nothing from before it

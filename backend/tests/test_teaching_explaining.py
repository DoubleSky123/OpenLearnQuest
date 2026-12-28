"""What a reply has to keep to, and how an idea is explained in a later lesson (TA6.6, the feedback loop).

Two learners do the same first lesson: the same exercise, the same questions, the same answers and
help. Only what they say after the last example differs. The next lesson, on the same new board,
explains a pointer to each in the way that their own record speaks for. Everything runs through the
real controller in a database in memory; no model is called."""
import dataclasses
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

import mira_conversation_eval as play
import mira_conversations as talks
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from app.services.teaching import assessment, decisions, delivery, learning_path, lesson_teacher, memory, planner, runtime, sandbox, tutoring
from app.services.teaching import orchestrator as orch
from app.services.teaching.contracts import CreateRun, LessonFocus

ASK, LOST, CLEAR, ALONE = "What's a pointer?", "I'm lost.", "I understand now.", "Let me try on my own."
RECORDED = json.loads(play.PILOT.read_text(encoding="utf-8"))["replies"]


# ── two recorded replies that must not reach the student ───────────────────────

@pytest.fixture(scope="module")
def replayed():
    """The pilot's recorded replies, unchanged, through today's server: {step: turn}."""
    by_id = {x["id"]: x for x in talks.TALKS}
    return {t["pilot"]: t for k in ("S1", "S3") for t in play.converse(by_id[k], "recorded", recorded=RECORDED)["turns"] if t["pilot"]}


def test_a_yes_that_their_own_list_denies_never_reaches_them(replayed):
    """S1-15: "If I move head to the new node, can I still reach the old list?" The model said yes."""
    t = replayed["S1-15"]
    assert "Yes: if head moves" in RECORDED["S1-15"]["raw"]
    assert t["source"] == "rules" and t["why"] == "the model’s reply was held back: ungrounded (other_answer)"
    assert t["reply"].startswith("No. Try it on your list. If `head` moved to 27 right now, a walk from `head` would go 27 → NULL. 96 and 5 would still exist")
    assert "out of reach" in t["reply"] and t["assistance"] == ["explanation"]
    assert "head.next" not in t["reply"] and "`head`, " not in t["reply"].split("Line 2")[1]              # the choice stays open


def test_other_numbers_were_asked_for_and_the_exercise_is_not_run_instead(replayed):
    """S3-12: "show what happens to two boxes with different numbers". The model ran the original insert."""
    t = replayed["S3-12"]
    assert '"action":"demonstrate"' in RECORDED["S3-12"]["raw"].replace(" ", "")
    assert t["source"] == "rules" and t["why"] == "the model’s reply was held back: unavailable (their_own_exercise)"
    assert "head → 4 → 9 → NULL" in t["reply"] and "1. `p = head;` → `p` now points to 4." in t["reply"] and "2. `p = p.next;` → `p` now points to 9." in t["reply"]
    assert not {"85", "40", "18"} & set(t["reply"].replace(".", " ").split())                             # nothing of their own exercise
    assert t["assistance"] == ["smaller example"], "no animation ran"


def test_a_right_answer_to_the_same_question_still_goes_through(replayed):
    t = replayed["S3-8"]
    assert t["did"] == replayed["S1-15"]["did"] and t["source"] == "recorded"


GONE = {"moved": {"name": "head", "to": 27, "met": [27], "end": "end", "gone": [96, 5], "answer": "no"}}


@pytest.mark.parametrize("text,bad", [
    ("Yes, you can still reach it.", "other_answer"),
    ("Good question! Yes, but only through head.", "other_answer"),
    ("Once head is on 27 you can still reach 96 and 5.", "other_answer"),
    ("Moving a name changes no arrow in the list.", "what_happens"),
    ("No. From 27 a walk meets NULL, so 96 and 5 are out of reach.", None),
    ("Not once head has moved: nothing leads to 96 any more.", None),
    ("The only way into the old list right now is head. If head moves first, 96 and 5 would be cut off.", None),
])
def test_what_their_list_says_is_what_the_reply_says(text, bad):
    got = delivery.keeps({"text": text}, GONE)
    assert (got and got[1]) == bad


@pytest.mark.parametrize("text,wonders", [
    ("If I move head to the new node, can I still reach the old list?", ("reach", ())),
    ("If I move head to newNode, would I lose 96?", ("lose", (96,))),
    ("If I move head to the new node, can I still reach 27?", ("reach", (27,))),
    ("If I move head to the new node, can I reach the new node?", None),
    ("What happens if I move head to the new node?", None),
])
def test_what_they_wonder_about(text, wonders):
    r = tutoring.read(text, ("head", "newNode"))
    assert r.if_moved == ("head", "newNode") and r.wonders == wonders
    said = {("reach", ()): "no", ("lose", (96,)): "yes", ("reach", (27,)): "yes", None: None}[wonders]
    assert tutoring.holds({"gone": [96, 5]}, wonders) == said


# ── the next lesson ────────────────────────────────────────────────────────────

def reply(text, action="explain", strategy="direct_explanation"):
    """A fixed planner's answer, whoever asks."""
    return json.dumps({"schema_version": "2", "action": action, "candidate_id": None, "target_kc": None, "hypotheses": [], "diagnosis": "unclear",
                       "evidence_ids": [], "strategy": strategy, "reason_code": "answer_question", "reason": "", "expected_observation": "",
                       "delivery": {"title": "What a pointer is", "text": text, "question": None}})


class Learner(play.Player):
    def __init__(self, policy="agent_memory", raw=None):
        tutoring.forget()
        super().__init__("recorded" if raw else "rules")
        self.policy, self.raw, self.asked = policy, raw, []

    def overrides(self):
        return dataclasses.replace(super().overrides(), policy=self.policy)

    def propose(self, row, inp):
        if inp.get("contract") != lesson_teacher.CONTRACT:
            return super().propose(row, inp)
        self.asked.append(inp)
        return planner.propose(inp, client=play._Recorded(self.raw), question=decisions.take_question(row.id))

    def open(self, **how):
        now = self.db.get(TeachingRun, self.view["run_id"]) if self.view else None
        leaving = learning_path.named(now) if now is not None and (now.objective.startswith("challenge") or how.get("intent") == "challenge") else None
        self.view = orch.open_run(self.db, sandbox.STUDENT, CreateRun(request_id=sandbox._rid(), restart=now is not None, leaving=leaving, **how))
        self.settle()
        self._do({"do": "start"})

    def lesson(self, spec):
        self.open(intent="lesson", focus=LessonFocus(operation="insertAtHead"))
        self.put(spec)

    def say(self, text):
        self._do({"do": "ask", "text": text})
        return self.view["teacher_turn"]

    def first_lesson(self, reaction):
        self.lesson(talks.P2)
        self.say(ASK)
        self.say(LOST)
        self.say(reaction)
        while self.view["screen"] == "task":
            self._do({"do": "submit", "answer": self._answer(True)})
        return self

    def check(self, right):
        """A skill check on moving a pointer: a new question, one try, no hints."""
        self.open(intent="challenge", goal="KC02")
        inst = self.db.get(TeachingInstance, self.view["task"]["instance_id"])
        asked = self.say(ASK)
        self._do({"do": "submit", "answer": sandbox.answer_for(inst, {}, right=right)})
        return inst, asked

    def facts(self, kind):
        return list(self.db.execute(select(TeachingEvent).where(TeachingEvent.kind == kind).order_by(TeachingEvent.seq)).scalars())

    def last(self):
        return self.db.execute(select(TeachingDecision).where(TeachingDecision.trigger == "question")
                               .order_by(TeachingDecision.created_at.desc())).scalars().first()

    def chosen(self):
        return ((self.last().executed or {}).get("basis") or {}).get("how")


@pytest.fixture
def learner():
    made = []

    def make(policy="agent_memory", raw=None):
        p = Learner(policy, raw)
        p._in = runtime.use(p.overrides())
        p._in.__enter__()
        made.append(p)
        return p
    yield make
    for p in reversed(made):
        p._in.__exit__(None, None, None)
        p.close()
    tutoring.forget()


def test_the_matched_pair(learner):
    """The acceptance case: one reaction apart, and the next lesson explains it differently."""
    said, facts = {}, {}
    for reaction in (CLEAR, ALONE):
        p = learner().first_lesson(reaction)
        first = p.view["run_id"]
        p.lesson(talks.P1)
        assert p.view["run_id"] != first
        said[reaction] = p.say(ASK)["text"]
        fb = p.facts("explanation_feedback")
        facts[reaction] = [(e.payload["topic"], e.payload["method"], e.payload["reaction"]) for e in fb]
        how = p.chosen()
        assert how["evidence"] == [e.id for e in fb] and how["record"]["right_on_their_own"] is None
        assert all(p.db.get(TeachingDecision, e.payload["source"]["decision"]).executed["basis"]["mira"]["what"] for e in fb)      # the very explanation
        kept = json.dumps([e.payload for e in p.facts("explanation_feedback") + p.facts("question_asked")])
        assert not any(x in kept for x in (ASK, LOST, CLEAR, ALONE, "lost", "own."))
        assert how["method"] == {CLEAR: "example", ALONE: "board"}[reaction]
    assert facts == {CLEAR: [("pointer", "definition", "still_confused"), ("pointer", "example", "reports_understanding")],
                     ALONE: [("pointer", "definition", "still_confused"), ("pointer", "example", "unknown")]}
    assert "head → 2 → 7 → NULL" in said[CLEAR] and "96" not in said[CLEAR]          # new numbers: 4 and 9 were in the one they had
    assert "It tells you to start at 96. Trace the arrow out of 96: it leads to 5. That arrow belongs to the node at 96" in said[ALONE]


def test_without_memory_both_histories_read_the_same(learner):
    """`agent`, with a fixed planner: the same input, the same choice, the same reply."""
    text = "A pointer is a name that tells you which node to look at. On your list, `head` points to 96."
    got = []
    for reaction in (CLEAR, ALONE):
        p = learner("agent", reply(text)).first_lesson(reaction)
        assert len(p.facts("explanation_feedback")) == 2          # on record all the same
        p.lesson(talks.P1)
        turn = p.say(ASK)
        inp = p.asked[-1]
        assert "how" not in inp and "why_this_way" not in inp["this_turn"]
        got.append((lesson_teacher.shown(inp), inp["must"], inp["allowed_actions"], p.last().executor, p.last().proposal, turn["text"]))
    assert got[0] == got[1] and got[0][3] == "agent"


@pytest.mark.parametrize("raw,runs", [
    (reply("A pointer is a name that holds one thing: which node to look at. Follow it and you arrive at a node."), {CLEAR: "rule", ALONE: "rule"}),
    (reply("A pointer tells you which node to look at. Take a small list, 2 → 7 → NULL. Put `p` on 2. Move it one step and it is on 7. The arrow from 2 to 7 stays.",
           "smaller_example", "smaller_example"), {CLEAR: "agent", ALONE: "rule"}),
    (reply("On your board `head` is a pointer. It tells you to start at 96. The arrow out of 96 leads to 5, and it belongs to that node."), {CLEAR: "rule", ALONE: "agent"}),
])
def test_a_planner_is_held_to_the_way_that_was_chosen(learner, raw, runs):
    """The same planner's reply for both: it reaches the one it fits. The other gets the server's own words, in the way chosen."""
    for reaction, executor in runs.items():
        p = learner().first_lesson(reaction)
        p.raw, p.source = raw, "recorded"
        with runtime.use(p.overrides()):
            p.lesson(talks.P1)
            turn = p.say(ASK)
        row, how = p.last(), p.chosen()
        assert row.executor == executor and how["method"] == {CLEAR: "example", ALONE: "board"}[reaction]
        assert row.input["this_turn"]["why_this_way"].startswith("Earlier a definition alone left them confused")
        if executor == "rule":
            assert (row.fallback_reason, row.verdict["detail"]) == ("vague", "not_the_way_chosen")
            assert ("2 → 7" in turn["text"]) is (reaction == CLEAR) and ("start at 96" in turn["text"]) is (reaction == ALONE)
        p.say(LOST)                                                  # what is on record is the way it was really explained
        assert p.facts("explanation_feedback")[-1].payload["method"] == how["method"]


def test_right_on_a_new_question_without_help_fades_the_help(learner):
    p = learner().first_lesson(CLEAR)
    inst, asked = p.check(right=True)
    assert inst.purpose == "challenge" and "pointer" not in asked["text"]                    # the check itself stays without hints
    p.lesson(talks.P1)
    turn = p.say(ASK)
    how = p.chosen()
    assert (how["level"], how["because"]) == ("light", "right_on_their_own")
    assert how["record"] == {"said": {"definition": "still_confused", "example": "reports_understanding"},         # three things, kept apart
                             "right_on_their_own": "within_a_day", "missed_on_their_own": None}
    assert len(turn["text"].split()) < 20 and turn["question"] and "→" not in turn["text"]
    assert "2 → 7" in p.say(LOST)["text"] and p.chosen()["level"] == "full"                  # not enough: the whole explanation is back


def test_a_day_later_is_told_apart(learner):
    p = learner().first_lesson(CLEAR)
    p.check(right=True)
    facts = memory.facts_of(p.db, sandbox.STUDENT)
    last = max(f["seq"] for f in facts if f["kind"] == "explanation_feedback")
    later = [dict(f, occurred_at=(datetime.fromisoformat(f["occurred_at"]) + timedelta(hours=25)).isoformat()) if f["seq"] > last else f for f in facts]
    how = memory.how_to_explain(later, "pointer", as_of_seq=facts[-1]["seq"], here="ti_new", possible=memory_ways())
    assert how["level"] == "light" and how["record"]["right_on_their_own"] == "a_day_later"


def test_a_miss_makes_her_think_again_about_the_way(learner):
    p = learner().first_lesson(CLEAR)
    p.check(right=False)
    p.lesson(talks.P1)
    assert "start at 96" in p.say(ASK)["text"]
    assert (p.chosen()["method"], p.chosen()["because"], len(p.chosen()["evidence"])) == ("board", "missed_since", 3)
    p.say(LOST)
    assert p.chosen()["method"] == "contrast"                                                # not the way that has just failed


def test_what_they_ask_for_comes_first(learner):
    p = learner().first_lesson(ALONE)
    p.lesson(talks.P1)
    assert "→ NULL.\n1. " in p.say("Can you show me an example of a pointer?")["text"] and p.chosen() is None
    assert "NULL means" in p.say("What does NULL mean?")["text"] and p.chosen() is None


def test_a_withdrawn_question_or_another_learner_says_nothing(learner):
    p = learner().first_lesson(CLEAR)
    facts = memory.facts_of(p.db, sandbox.STUDENT)
    ask = {"as_of_seq": facts[-1]["seq"], "here": "ti_new", "possible": memory_ways(), "used": ()}
    assert memory.how_to_explain(facts, "pointer", **ask)["method"] == "example"
    on = p.facts("explanation_feedback")[0]
    assert memory.how_to_explain(facts, "pointer", **dict(ask, as_of_seq=on.seq - 1)) is None                       # only what was known by then
    assert memory.how_to_explain(facts, "pointer", **ask, withdrawn={on.instance_id}) is None
    assert memory.how_to_explain(memory.facts_of(p.db, "someone-else"), "pointer", **dict(ask, as_of_seq=0)) is None
    assessment.invalidate(p.db, [on.instance_id], reason="test", by="test")
    p.db.commit()
    p.lesson(talks.P1)
    p.say(ASK)
    assert p.chosen() is None


def memory_ways():
    return tuple(tutoring.METHODS.values())


def test_a_question_withdrawn_while_the_planner_thinks(learner):
    """What was chosen rested on it: the reply is dropped, and the way is chosen again from what is left."""
    raw = reply("A pointer tells you which node to look at. Take a small list, 2 → 7 → NULL. Put `p` on 2. One step on, it is on 7.", "smaller_example", "smaller_example")
    p = learner().first_lesson(CLEAR)
    on = p.facts("explanation_feedback")[0].instance_id

    def meanwhile(row, inp):
        if inp.get("contract") == lesson_teacher.CONTRACT and not p.asked:
            p.asked.append(inp)
            decisions.take_question(row.id)
            p.db.rollback()
            assessment.invalidate(p.db, [on], reason="test", by="test")
            p.db.commit()
            return planner.propose(inp, client=play._Recorded(raw), question=ASK)
        return Learner.propose(p, row, inp)
    p.raw, p.source, p.propose = raw, "recorded", meanwhile
    with runtime.use(p.overrides()):
        p.lesson(talks.P1)
        turn = p.say(ASK)
    row = p.last()
    assert (row.executor, row.fallback_reason) == ("rule", "evidence_withdrawn") and p.chosen() is None
    assert turn["text"].startswith("A pointer is a name that holds one thing") and "2 → 7" not in turn["text"]


# ── what counts as a reaction ──────────────────────────────────────────────────

@pytest.mark.parametrize("text,reaction", [
    (LOST, "still_confused"), (CLEAR, "reports_understanding"), (ALONE, "unknown"),
    ("I understand pointers now, but I still don't know what NULL means.", "reports_understanding"),
    ("What does NULL mean?", None), ("I don't understand NULL.", None), ("Can you show me a video?", None),
])
def test_what_a_message_says_of_the_last_explanation(text, reaction):
    talk = tutoring.told(tutoring.fresh(), 3, "line1", by="rule", what=[["pointer", "example"]], ref="td_1", numbers=(4, 9))
    got = tutoring.feedback(talk, "line1", tutoring.read(text), memory.EXPLAINS)
    assert [f["reaction"] for f in got] == ([reaction] if reaction else [])
    if got:
        assert got[0]["source"] == {"decision": "td_1", "revision": 3, "by": "rule"} and got[0]["numbers"] == [4, 9]
        assert tutoring.feedback(talk, "line1", tutoring.read(text), memory.EXPLAINS) == []                         # said once


def test_a_reaction_belongs_to_what_was_explained_last():
    talk = tutoring.told(tutoring.fresh(), 3, "line1", by="rule", what=[["pointer", "example"]])
    talk = tutoring.told(talk, 5, "line1", by="rule", what=[["null", "words"]])
    assert tutoring.feedback(talk, "line1", tutoring.read(LOST), memory.EXPLAINS) == []
    assert tutoring.feedback(talk, "line2", tutoring.read(ALONE), memory.EXPLAINS) == []


def test_group_a_has_none_of_this(learner):
    p = learner("rule")
    p.lesson(talks.P2)
    p.say(ASK)
    p.say(LOST)
    assert not p.facts("explanation_feedback") and p.last() is None
    assert decisions.how_to_explain(p.db, SimpleNamespace(assigned_policy="rule"), "pointer") is None

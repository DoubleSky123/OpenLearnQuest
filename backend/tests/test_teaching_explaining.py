"""What a reply has to keep to, and how an idea is explained in a later lesson (TA6.6, the feedback loop).

Two learners do the same first lesson: the same exercise, the same questions, the same answers and
help. Only what they say after the last example differs. The next lesson, on the same new board,
explains the same idea to each in the way that their own record speaks for: a pointer, and any other
idea of the catalog, through one loop. Everything runs through the real controller in a database in
memory; no model is called."""
import dataclasses
import json
import re
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

import mira_conversation_eval as play
import mira_conversations as talks
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from app.services import curriculum
from app.services import pseudo_exec as px
from app.services.static_questions import TEMPLATES
from app.services.teaching import (assessment, baseline, catalog, check_bank, concepts, decisions, delivery, guards, learning_path, lesson_teacher, memory, misstatements, planner, runtime, sandbox,
                                   tasks, tutoring)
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
    """S3-12: "show what happens to two boxes with different numbers", after NULL twice where the new node's
    arrow is set. The model ran the original insert. The list shown is about that mistake, not about the
    pointer they had asked about before it."""
    t = replayed["S3-12"]
    assert '"action":"demonstrate"' in RECORDED["S3-12"]["raw"].replace(" ", "")
    assert t["source"] == "rules" and t["why"] == "the model’s reply was held back: unavailable (their_own_exercise)"
    assert "head → 4 → 9 → NULL" in t["reply"] and "2. `p.next = NULL;` → the arrow out of 4 now leads to NULL." in t["reply"] and "p = p.next" not in t["reply"]
    assert "Now it stops at 4: 9 still exists, but no arrow leads to it." in t["reply"] and "Line 2 has to join the new node to the rest of the list" in t["reply"]
    assert not {"85", "40", "18"} & set(t["reply"].replace(".", " ").split())                             # nothing of their own exercise
    assert t["assistance"] == ["smaller example"], "no animation ran"


@pytest.mark.parametrize("steps,moves", [
    ([{"wrong": "NULL"}, {"again": 1}, {"ask": LOST}, {"ask": "show me an example"}], "`head.next = NULL;` → the arrow out of 4"),     # the first list was shown at the second NULL
    ([{"wrong": "NULL"}, {"again": 1}, {"ask": ASK}, {"ask": "show me an example"}], "`p = p.next;` → `p` now points to 9"),           # asked about since: a pointer
    ([{"wrong": "NULL"}, {"ask": ASK}, {"ask": "show me an example"}], "`p = p.next;` → `p` now points to 9"),                         # once is no habit
])
def test_the_mistake_they_go_on_making_chooses_the_small_list(steps, moves):
    said = play.converse({"id": "T", "origin": "new", "title": "", "exercise": talks.P3, "steps": [dict(s, at=1) for s in steps]}, "rules")["turns"]
    assert moves in said[-1]["reply"] and "head → 4 → 9 → NULL" in said[-1]["reply"]


def test_what_the_mistakes_lists_say_is_what_their_runs_show():
    o = concepts.Open(())
    o.mistake, seen = "link", []
    for _ in concepts.MISTAKEN["link"]:
        ex = concepts.example("link", (40, 18, 85), o, seen)
        seen.append(ex["key"])
        assert ex["list"] == "head → 4 → 9 → NULL" and concepts.walk(ex["frames"][0]) == ([4, 9], "end") and concepts.walk(ex["frames"][-1]) == ([4], "end")
        assert not any(n["freed"] for n in ex["frames"][-1]["nodes"]) and "stops at 4" in ex["see"]
    assert "t" in ex["frames"][-1]["pointers"] and concepts.walk(ex["frames"][-1], "t") == ([9], "end")


def test_the_mistakes_list_gives_no_answer_away_on_any_exercise():
    seen = 0
    for op, form in ((op, f) for u in curriculum.UNITS for op in u.ops for f in range(4)):
        b = tasks.at(f"op:{op}:fill_blank", intra=2, seed=3, form=form)
        priv = dict(b.private, targets=b.targets, target_keys=b.target_keys)
        for i, sid in enumerate(priv["order"]):
            line, slot = priv["question"]["pseudocode"][priv["slots"][sid]["line"]], priv["slots"][sid]
            if not line.split("=")[0].strip().endswith(".next") or "NULL" not in slot["labels"].values() or slot["answer_text"] == "NULL":
                continue
            prog = {"solved": {x: {"text": priv["slots"][x]["answer_text"]} for x in priv["order"][:i]}, "wrong": {sid: 2}, "helps": [], "attempts": {},
                    "picks": [{"target": sid, "choice": "NULL", "outcome": "wrong"}] * 2}
            s, talk = tutoring.scene(priv, prog), tutoring.fresh()
            line = tutoring.teach("question", tutoring.Reading(("example", "still_confused")), s, talk, priv=priv, prog=prog)
            ex, g = line.example, lesson_teacher.guard_material(priv, prog, final_ok=False, said=[], runs=[], example=line.example)
            assert s.mistake == "link" and len(ex["values"]) == 2 and ".next = NULL;" in ex["steps"][-1]["code"], (op, form)
            assert delivery.check({"text": line.text}, g, stuck=True, needs_words=True) is None, line.text
            seen += 1
    assert seen >= 5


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


# ── one small list a turn: the model's, the checks' and the fallback's ─────────

def _inputs():
    """Every operation, format and idea, asked in three ways: (what she says without a model, its small list, the model's input)."""
    for op, f in ((op, f) for u in curriculum.UNITS for op in u.ops for f in ("fill_blank", "find_bug", "ordering")):
        b = tasks.at(f"op:{op}:{f}", intra=2, seed=3, form=3)
        priv = dict(b.private, targets=b.targets, target_keys=b.target_keys)
        prog = {"solved": {}, "picks": [], "wrong": {}, "helps": [], "attempts": {}}
        s, game = tutoring.scene(priv, prog), baseline.fresh("engaged")
        for topic, kind in ((t, k) for t in concepts.TOPICS for k in ("definition", "example", "confused")):
            r, talk = tutoring.Reading((kind,), (topic,)), tutoring.talk_of(game)
            line = tutoring.teach("question", r, s, talk, priv=priv, prog=prog)
            ex = tutoring.one_example(line, r, s, talk)
            yield line, ex, lesson_teacher.build(
                priv=priv, prog=prog, game=game, trigger="question", hint=None, final_ok=False, declined=False, profile={}, trace={"aliases": {}},
                hypotheses=[], used=0, decisions_max=60, helps=[], asked="", reading=r, scene=s, example=ex)


def test_what_the_model_is_given_it_may_say_and_the_fallback_shows_the_same_list():
    """The first live run lost right explanations to this: a list of ours that nobody had run, and `something.next` out of our own notes."""
    shown = 0
    for line, ex, inp in _inputs():
        g = inp["guard"]
        for note in inp["teaching_notes"]:
            for k in ("in_words", "often_mixed_up", "picture"):
                assert note[k] and (delivery.unknown(note[k], g) or delivery._wrong_claim(note[k], g)) is None, (note["idea"], k)
        assert inp["smaller_example"] == {k: ex[k] for k in ("list", "steps", "see")} and "tiny_example" not in json.dumps(inp["teaching_notes"])
        said = {"title": "", "text": concepts.example_text(ex)}
        assert delivery.check(said, g, stuck=False, needs_words=True) is None and delivery.keeps(said, inp["must"]) is None, said
        assert guards._with_steps("[example]", "smaller_example", inp["smaller_example"]) == (said["text"], [])
        if any(w == "example" for _, w in line.what):
            assert line.example is ex and ex["list"] in line.text
            shown += 1
    assert shown > 500


FIRST = "A pointer is a name that holds one thing: which node to look at. On your board, `head` is a pointer. Follow it and you arrive at the node holding 11. "


def _walk(a, b):
    return (f"Take another list: `head → {a} → {b} → NULL`.\n1. `p = head;` now `p` points to {a}.\n2. `p = p.next;` now `p` points to {b}.\n"
            "Only the name moved. Every arrow stayed where it was.")


@pytest.mark.parametrize("first,then,why", [
    (FIRST + "The arrow `next` belongs to a box, so only a line that writes to `next` changes it.", _walk(4, 9), (None, None)),
    (FIRST + "The arrow is changed only by writing `something.next = ...`.", _walk(10, 20), ("name:something", "number:10")),       # as in the live run
    (FIRST, _walk(4, 9) + " After that `p` points to 4.", (None, "step:p→4")),                                                       # it was there, but not then
    (FIRST, _walk(4, 9) + " Your line 2 is `newNode.next = head;`.", (None, "blank_line")),                                          # its list, and the answer
])
def test_her_own_words_about_the_list_she_was_given(learner, first, then, why):
    p = learner(raw=reply(first))
    p.lesson(talks.P2)
    p.say(ASK)
    one = p.last()
    p.raw = reply(then, "smaller_example", "smaller_example")
    text = p.say(LOST)["text"]
    assert ((one.verdict or {}).get("detail"), (p.last().verdict or {}).get("detail")) == why
    assert p.asked[-1]["smaller_example"]["list"] == "head → 4 → 9 → NULL" and "4 → 9" in text              # whoever says it, the same list
    assert p.last().executor == ("rule" if why[1] else "agent") and "newNode.next = head" not in text


SWAPPED = "A pointer is only a name. Take another list: `head → 4 → 9 → NULL`.\n1. `p = head;` → `p` points to 9.\n2. `p = p.next;` → `p` points to 4.\nEvery arrow stayed where it was."
RUN = "\n1. `p = head;` → `p` now points to 4.\n2. `p = p.next;` → `p` now points to 9.\n"


@pytest.mark.parametrize("text,shown", [
    (SWAPPED, "A pointer is only a name. Take another list: `head → 4 → 9 → NULL`." + RUN + "Every arrow stayed where it was."),
    ("A pointer is only a name.\n[example]\nEvery arrow stayed where it was.",
     "A pointer is only a name.\nTake a tiny list with other numbers: head → 4 → 9 → NULL." + RUN + "Every arrow stayed where it was."),
    ("A pointer is only a name.", "A pointer is only a name.\nTake a tiny list with other numbers: head → 4 → 9 → NULL." + RUN + "Only `p` moved. The boxes and the arrow between them did not."),
])
def test_the_steps_are_the_servers_and_the_words_around_them_hers(learner, text, shown):
    """Two steps told the wrong way round went through: `p` had been at both places at some time."""
    p = learner(raw=reply(FIRST))
    p.lesson(talks.P2)
    p.say(ASK)
    p.raw = reply(text, "smaller_example", "smaller_example")
    assert p.say(LOST)["text"] == shown and p.last().executor == "agent"
    assert (p.last().verdict.get("adjusted") or []) == (["own_steps_replaced"] if text is SWAPPED else [])


@pytest.mark.parametrize("idea,words,bad", [
    ("pointer", "`p` now points to 9, and 4 is still first.", None), ("pointer", "`p` moved from 4 to 9.", None), ("pointer", "At first `p` was on 4, then on 9.", None),
    ("pointer", "`p` points to 9, not to 4. On your list `head` points to 11.", None), ("pointer", "If `p` pointed to 4 again, no arrow would change.", None),
    ("pointer", "`p` moved from 9 to 4.", "step:p→9"), ("pointer", "First `p` was on 9, then on 4.", "step:p→9"), ("pointer", "`p = p.next;` puts `p` on 4.", "step:p→4"),
    ("link", "The arrow out of 4 leads to NULL now. Before, it was head → 4 → 9 → NULL.", None), ("link", "The arrow out of 4 still leads to 9.", "step:4→9"),
])
def test_her_words_about_the_small_list_are_held_against_its_steps(idea, words, bad):
    o = concepts.Open(())
    o.mistake = "link"
    ex = concepts.example(idea, (11, 70, 73), o)
    g = {"example": {"run": concepts.run_of(ex), "numbers": ex["values"], "names": ["p"]}}
    assert delivery._wrong_step(f"{concepts.example_text(ex)}\n{words}", g) == bad


def test_a_question_may_follow_the_list_just_shown_and_not_when_they_are_lost(learner):
    raw = reply("A pointer tells you which node to look at. " + _walk(2, 7), "smaller_example", "smaller_example")
    p = learner().first_lesson(CLEAR)
    p.raw, p.source = raw.replace('"question": null', '"question": "On your own list, which node does `head` tell you to look at?"'), "recorded"
    with runtime.use(p.overrides()):
        p.lesson(talks.P1)
        turn = p.say(ASK)
        assert p.last().executor == "agent" and p.chosen()["method"] == "example" and turn["question"].startswith("On your own list")
        assert not p.say(LOST).get("question")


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

    def first_lesson(self, reaction, ask=ASK):
        self.lesson(talks.P2)
        self.say(ask)
        self.say(LOST)
        self.say(reaction)
        while self.view["screen"] == "task":
            self._do({"do": "submit", "answer": self._answer(True)})
        return self

    def check(self, right, goal="KC02"):
        """A skill check (KC02: moving a pointer): a new question, one try, no hints."""
        self.open(intent="challenge", goal=goal)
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
            other_list = reaction == ALONE and '"action": "smaller_example"' in raw         # not given one on this turn, so there is none to show
            assert (row.fallback_reason, row.verdict["detail"]) == (("unavailable", "action_not_allowed") if other_list else ("vague", "not_the_way_chosen"))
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


# ── the same loop for every idea ───────────────────────────────────────────────

ASKS = {"pointer": ASK, "link": "What is a link?", "list": "What is a linked list?", "null": "What does NULL mean?", "head": "What is head for?", "node": "What is a node?",
        "walk": "How does a traversal work?", "before": "Why do I have to stop on the node before?", "reach": "How can I check what can still be reached?",
        "order": "Why does the order of the lines matter?", "alias": "What does it mean when two names point to the same node?", "save": "Why do we save a node in temp?",
        "free": "What does free do?", "cycle": "How is a cycle found?", "halves": "How do I find the middle?", "base": "What is a base case?",
        "merge": "How are two sorted lists merged?", "dummy": "What is the dummy node for?", "place": "How is a position counted?", "keep": "What has to stay true after every line?"}
# what each of the two is told in the next lesson: (a new small list, their own list 96 → 5). None: this list cannot show it, so another way is taken
NEXT = {"null": ("`p` now holds NULL, so it points to no node", "The arrow out of 5 leads to NULL, because no node comes after 5."),
        "node": ("a walk from `head` still meets only", "That node holds two things: the value 96, and one arrow, which leads to 5."),
        "walk": ("This walk went past the last node", "a walk starts at 96, because `head` points there. One step follows the arrow out of 96 to 5."),
        "before": ("That was enough to take", "the arrow that leads to 5 is inside the node at 96. And from 5 no arrow leads back to 96."),
        "order": ("can still be reached", "Right now `head` leads to 96, and the arrow there leads to 5."),
        "free": ("then its memory goes", "If `free` gave back the memory of 5 right now, that arrow would not change"),
        "merge": ("In front stand", None)}


def test_every_idea_has_its_question_and_only_real_question_kinds_speak_for_one():
    """A question is about the idea it names, a word like "node" in it only says where; and an idea is no skill: the ones that
    no question measures have nothing but what the learner said."""
    assert set(ASKS) == set(concepts.TOPICS) == set(concepts.BOARDS) == set(concepts.APART)
    for topic, text in ASKS.items():
        talk = tutoring.heard(tutoring.fresh(), 1, "line1", tutoring.read(text))
        assert tutoring.asks_what_it_is(tutoring.read(text), tutoring.fresh()) == topic == tutoring.asks_what_it_is(tutoring.read(LOST), talk), text
    kinds = {(e["skill"], e["family"]) for e in check_bank.items().values()} | {(sm.kc, sm.family) for sm in _step_kinds()}
    assert set(memory.MEASURED_BY) <= set(concepts.TOPICS) and not {"null", "list", "reach", "place", "keep"} & set(memory.MEASURED_BY)
    for topic, skills in memory.MEASURED_BY.items():
        for kc, families in skills.items():
            known = {f for k, f in kinds if k == kc}
            assert known and (families is None or families & known), (topic, kc)


def _step_kinds():
    for op, f in ((op, f) for u in curriculum.UNITS for op in u.ops for f in ("fill_blank", "find_bug", "ordering")):
        for form in range(4):
            b = tasks.at(f"op:{op}:{f}", intra=2, seed=3, form=form)
            yield from (sm for t in b.targets if (sm := catalog.target_map(b.item_key, t["id"] if isinstance(t, dict) else t)))


@pytest.mark.parametrize("text", ["What is a node and what is NULL?", "What's the difference between head and a node?", "What should head point to?", "Why does head have to move here?",
                                  "Does the order matter?", "What happens after this line?", "How does the walk stop at 96?"])
def test_a_question_about_a_step_or_two_ideas_is_answered_as_always(text):
    assert tutoring.asks_what_it_is(tutoring.read(text, ("head", "96") if "96" in text or "head" in text else ()), tutoring.fresh()) is None


@pytest.mark.parametrize("topic", NEXT)
def test_the_matched_pair_for_any_idea(learner, topic):
    """The reported failure: NULL, a node and a walk were answered with the pointer's line in the next lesson."""
    said, how = {}, {}
    for reaction in (CLEAR, ALONE):
        p = learner().first_lesson(reaction, ASKS[topic])
        assert [(e.payload["topic"], e.payload["method"]) for e in p.facts("explanation_feedback")] == [(topic, "definition"), (topic, "example")]
        p.lesson(talks.P1)
        said[reaction] = p.say(ASKS[topic])["text"]
        how[reaction] = p.chosen()
        assert how[reaction]["topic"] == topic and "`head` is a pointer" not in said[reaction]
        assert re.search(concepts.TOPICS[topic].asks, said[reaction], re.I)
    small, own = NEXT[topic]
    assert how[CLEAR]["method"] == "example" and small in said[CLEAR] and "96" not in said[CLEAR]
    assert how[ALONE]["method"] == ("board" if own else "contrast") and (own or concepts.TOPICS[topic].contrast) in said[ALONE]
    assert "Take a tiny list" not in said[ALONE] and "Take two tiny lists" not in said[ALONE]


def test_whichever_way_was_clear_comes_back(learner):
    """A dummy node is shown in an everyday picture where the exercise has no small list for it: that is what was clear to one of them."""
    how = {}
    for reaction in (CLEAR, ALONE):
        p = learner().first_lesson(reaction, ASKS["dummy"])
        assert [e.payload["method"] for e in p.facts("explanation_feedback")] == ["definition", "picture"]
        p.lesson(talks.P1)
        text = p.say(ASKS["dummy"])["text"]
        how[reaction] = p.chosen()["method"], p.chosen()["because"], "empty first page of a notebook" in text
    assert how == {CLEAR: ("picture", "was_clear", True), ALONE: ("contrast", "example_unknown", False)}


def test_without_memory_no_idea_reads_differently(learner):
    got = []
    for reaction in (CLEAR, ALONE):
        p = learner("agent", reply("NULL means no node. On your list the arrow out of 5 leads to NULL.")).first_lesson(reaction, ASKS["null"])
        p.lesson(talks.P1)
        got.append((p.say(ASKS["null"])["text"], lesson_teacher.shown(p.asked[-1])))
        assert p.chosen() is None and "how" not in p.asked[-1]
    assert got[0] == got[1]


@pytest.mark.parametrize("text,executor", [
    ("On your list the walk goes 96 → 5 → NULL. The arrow out of 5 leads to NULL: no node comes after it.", "agent"),
    ("On your board `head` is a pointer. It tells you to start at 96. The arrow out of 96 leads to 5. NULL is something else.", "rule"),       # the pointer's line is not NULL's
])
def test_a_planner_is_held_to_that_ideas_own_board(learner, text, executor):
    p = learner().first_lesson(ALONE, ASKS["null"])
    p.raw, p.source = reply(text), "recorded"
    with runtime.use(p.overrides()):
        p.lesson(talks.P1)
        turn = p.say(ASKS["null"])
    brief = p.last().input["this_turn"]
    assert brief["now"].startswith("Explain what NULL means on their own list") and "The arrow out of 5 leads to NULL" in brief["on_their_list"]
    assert p.last().executor == executor and (turn["text"] == text) is (executor == "agent")
    assert executor == "agent" or p.last().verdict["detail"] == "not_the_way_chosen" and "The arrow out of 5 leads to NULL, because" in turn["text"]


def test_only_answers_about_the_idea_fade_its_help(learner):
    """Right on a traversal question, alone: less help with a walk. It says nothing about NULL, which no question measures."""
    p = learner().first_lesson(CLEAR, ASKS["walk"])
    inst, _ = p.check(right=True, goal="KC05")
    p.lesson(talks.P1)
    turn = p.say(ASKS["walk"])
    assert (p.chosen()["level"], p.chosen()["because"]) == ("light", "right_on_their_own") and turn["question"].startswith("Walk your own list from `head`")
    other = learner().first_lesson(CLEAR, ASKS["null"])
    other.check(right=True, goal="KC05")
    other.lesson(talks.P1)
    other.say(ASKS["null"])
    assert (other.chosen()["level"], other.chosen()["because"]) == ("full", "was_clear")
    assert other.chosen()["record"]["right_on_their_own"] is None


# ── what a reply is put on record as ───────────────────────────────────────────

@pytest.mark.parametrize("text,action,strategy,method", [
    ("NULL means no node. Think of a list with 4 and 9: after 9 there is NULL.", "explain", "worked_step", "picture"),
    ("NULL means no node. In a list with 4 and 9, NULL comes after 9.", "explain", "worked_step", "definition"),                     # two numbers, called a worked step
    ("NULL means no node: the list ends there.\n[example]\nSo the arrow after 9 is the end.", "smaller_example", "smaller_example", "example"),
    ("NULL is not the number 0: it means that there is no node.", "explain", "direct_explanation", "contrast"),
    ("NULL means no node. On your list, the arrow out of 70 leads to NULL.", "explain", "direct_explanation", "board"),
])
def test_the_method_on_record_is_the_one_that_was_delivered(learner, text, action, strategy, method):
    p = learner(raw=reply(text, action, strategy))
    p.lesson(talks.P2)
    p.say(ASKS["null"])
    assert p.last().executor == "agent", p.last().verdict
    p.say(LOST)
    f = p.facts("explanation_feedback")[-1].payload
    assert (f["topic"], f["method"], "numbers" in f) == ("null", method, method == "example")


def _everywhere():
    for op, f in ((op, f) for u in curriculum.UNITS for op in u.ops for f in ("fill_blank", "find_bug", "ordering")):
        b = tasks.at(f"op:{op}:{f}", intra=2, seed=3, form=3)
        priv = dict(b.private, targets=b.targets, target_keys=b.target_keys)
        prog = {"solved": {}, "picks": [], "wrong": {}, "helps": [], "attempts": {}}
        for sid in [None, *(priv["order"][:-1] if f == "fill_blank" else ())]:
            if sid:
                prog = dict(prog, solved={**prog["solved"], sid: {"text": priv["slots"][sid]["answer_text"]}})
            yield op, priv, prog, tutoring.scene(priv, prog)


def test_every_way_of_every_idea_says_that_idea_and_is_what_it_is_called():
    """One loop for all of them: whichever way is chosen, on every exercise and step, the server's own line is that way, about that
    idea, and passes the checks a model's line has to pass."""
    seen = set()
    for op, priv, prog, s in _everywhere():
        talk = tutoring.fresh()
        for topic in concepts.TOPICS:
            for method in (*(m for m in tutoring.possible(topic, priv, prog, s, talk) if m != "definition"), "light"):
                how = {"topic": topic, "method": "definition" if method == "light" else method, "level": "light" if method == "light" else "full"}
                r = tutoring.Reading(("definition",), (topic,))
                line = tutoring.teach("question", r, s, talk, priv=priv, prog=prog, how=how)
                ex = tutoring.one_example(line, r, s, talk, how)
                d, g = {"title": line.title, "text": line.text, "question": line.question}, lesson_teacher.guard_material(
                    priv, prog, final_ok=False, said=[], runs=[], example=ex)
                shows = lesson_teacher.what_shows([topic], s, priv, prog, ex)
                assert delivery.check(d, g, stuck=False, needs_words=True) is None and delivery.keeps(d, {"how": how, "shows": shows}) is None, (op, topic, method, d)
                assert delivery.answers(d, g, (), concepts.patterns((topic,))) is None, (op, topic, method, d)
                seen.add((topic, method))
    assert {t for t, m in seen if m == "board"} == set(concepts.TOPICS) and len(seen) == 5 * len(concepts.TOPICS)


def test_what_is_said_of_their_own_list_is_so():
    """Every arrow, name and walk in those lines, looked up on the list a second way."""
    seen = 0
    for op, priv, prog, s in _everywhere():
        f = (tutoring._board_now(priv, prog, s) if s.line is not None else None) or concepts.start(op, baseline.board(priv["question"]))
        value = {n["id"]: str(n["value"]) for n in f["nodes"] if not n["freed"]}
        leads = {str(n["value"]): value.get(n["next"], "NULL") for n in f["nodes"]}
        points = {k: value.get(v, "NULL") for k, v in f["pointers"].items()}
        for topic in concepts.TOPICS:
            got = tutoring.on_their_board(topic, priv, prog, s)
            text = got["text"] if got else ""
            assert all(leads[a] == b for a, b in re.findall(r"arrow out of (\d+)[^.;]*? leads (?:back )?to (\d+|NULL)", text)), (op, text)
            assert all(points[a] == b for a, b in re.findall(r"`(\w+)` (?:points|leads) to (\d+|NULL)", text)), (op, text)
            if topic != "halves":
                assert all(leads[a] == b for w in re.findall(r"\d+(?: → (?:\d+|NULL))+", text) for a, b in zip(w.split(" → "), w.split(" → ")[1:])), (op, text)
            seen += bool(got)
    assert seen > 500


def test_the_halves_are_those_the_banks_own_program_makes():
    lines, many = TEMPLATES["sortList"]["pseudocode"], set()
    cut = list(lines[:next(i for i, ln in enumerate(lines) if "mid" in ln) + 1])
    for _, priv, prog, s in _everywhere():
        found = tutoring._found(priv, prog, s)
        if "n" in found:
            values = tuple(int(x) for x in found["walked"].split(" → ")[:-1])
            now = concepts.frames("sortList", cut, px.Instance(values))[0][-1]
            value = {n["id"]: n["value"] for n in now["nodes"]}
            assert (found["mid"], found["second"], found["n"]) == (value[now["pointers"]["slow"]], value[now["pointers"]["mid"]], len(values))
            many.add(len(values))
    assert len(many) > 1


# ── what counts as a reaction ──────────────────────────────────────────────────

@pytest.mark.parametrize("text,reaction", [
    (LOST, "still_confused"), (CLEAR, "reports_understanding"), (ALONE, "unknown"),
    ("I understand pointers now, but I still don't know what NULL means.", "reports_understanding"),
    ("What does NULL mean?", None), ("I don't understand NULL.", None), ("Can you show me a video?", None),
])
def test_what_a_message_says_of_the_last_explanation(text, reaction):
    talk = tutoring.told(tutoring.fresh(), 3, "line1", by="rule", what=[["pointer", "example"]], ref="td_1", numbers=(4, 9))
    got = tutoring.feedback(talk, "line1", tutoring.read(text))
    assert [f["reaction"] for f in got] == ([reaction] if reaction else [])
    if got:
        assert got[0]["source"] == {"decision": "td_1", "revision": 3, "by": "rule"} and got[0]["numbers"] == [4, 9]
        assert tutoring.feedback(talk, "line1", tutoring.read(text)) == []                         # said once


def test_a_reaction_belongs_to_what_was_explained_last():
    talk = tutoring.told(tutoring.fresh(), 3, "line1", by="rule", what=[["pointer", "example"]])
    talk = tutoring.told(talk, 5, "line1", by="rule", what=[["null", "words"]])
    assert [f["topic"] for f in tutoring.feedback(talk, "line1", tutoring.read(LOST))] == ["null"]
    assert tutoring.feedback(talk, "line2", tutoring.read(ALONE)) == []


# ── what no reply may say, and which idea a question is about ──────────────────

# for every idea: a sentence that the catalog rules out, and a close one that is so
FALSE_TRUE = {
    "pointer": ("Moving a pointer also changes the arrows of the list.", "Moving a pointer changes no arrow of the list."),
    "link": ("Each node's `next` arrow leads to the node before it.", "The arrow of a node leads to the node after it, not to the one before it."),
    "list": ("In a linked list you can jump straight to the third node.", "In an array you can jump straight to the third value. In a linked list you cannot."),
    "null": ("NULL is another node.", "NULL is not another node."),
    "head": ("`head` is the first node.", "`head` is not the first node, it is a name that points to it."),
    "node": ("`createNode` puts the new node into the list.", "`createNode` makes the node, but does not put it into the list."),
    "walk": ("With `p != NULL` the walk stops on the last node.", "With `p.next != NULL` the walk stops on the last node."),
    "before": ("From a node you can go back to the one before it.", "From a node there is no way to go back to the one before it."),
    "reach": ("A node that nothing points to is deleted.", "A node that nothing points to is not deleted, it is out of reach."),
    "order": ("The order of the lines does not matter.", "The order of the lines matters."),
    "alias": ("Moving one name also moves the other one.", "Moving one name does not move the other one."),
    "save": ("Saving a node makes a copy of it.", "Saving a node copies nothing."),
    "free": ("`free` repairs the arrow that led to the node.", "`free` repairs no arrow."),
    "cycle": ("A list with a cycle ends at NULL.", "A list with a cycle never ends at NULL."),
    "halves": ("Finding the middle already splits the list.", "Finding the middle does not split the list."),
    "base": ("A list with one node still has to be sorted.", "A list with one node is already sorted."),
    "merge": ("Merging makes a copy of every node.", "Merging copies no node."),
    "dummy": ("The dummy node is part of the answer.", "The dummy node is not part of the answer."),
    "place": ("Positions count from 1.", "Positions count from 0, so the second node is at position 1."),
    "keep": ("It is fine if a node you still need is out of reach for a moment.", "It is not fine if a node you still need is out of reach, not even for a moment."),
}


@pytest.mark.parametrize("topic", FALSE_TRUE)
def test_a_false_sentence_about_an_idea_leaves_no_trace(learner, topic):
    """The planner says it after a true sentence about their list. They get the server's line, and what is on record, and what the
    next lesson makes of it, are as if the planner had never answered."""
    false, true = FALSE_TRUE[topic]
    assert set(FALSE_TRUE) == set(concepts.TOPICS) and misstatements.contradicts(false) == topic and misstatements.contradicts(true) is None
    seen = []
    for raw in (reply(f"On your list, the arrow out of 70 leads to NULL. {false}"), None):
        p = learner()
        p.lesson(talks.P2)
        p.say(ASKS[topic])
        p.raw, p.source = raw, "recorded" if raw else "rules"
        with runtime.use(p.overrides()):
            shown, d = p.say(LOST), p.last()
            p.say(CLEAR)
        if raw:
            assert (d.executor, d.verdict["reason"], d.verdict["detail"]) == ("rule", "ungrounded", f"false:{topic}")
        p.source = "rules"
        with runtime.use(p.overrides()):
            while p.view["screen"] == "task":
                p._do({"do": "submit", "answer": p._answer(True)})
            p.lesson(talks.P1)
            later = p.say(ASKS[topic])["text"]
        assert false not in shown["text"] and false not in later
        seen.append((shown["text"], [(e.payload["topic"], e.payload["method"], e.payload["reaction"]) for e in p.facts("explanation_feedback")], later))
    assert seen[0] == seen[1] and seen[0][1][-1][::2] == (topic, "reports_understanding")


@pytest.mark.parametrize("policy", ["agent_memory", "agent"])
def test_the_same_words_denied_are_shown_and_recorded(learner, policy):
    p = learner(policy)
    p.lesson(talks.P2)
    p.say(ASKS["null"])
    for said, executor in (("NULL is another node.", "rule"), ("NULL is not another node.", "agent")):
        p.raw, p.source = reply(f"On your list, the arrow out of 70 leads to NULL. {said}"), "recorded"
        with runtime.use(p.overrides()):
            shown = p.say(LOST)
            assert p.last().executor == executor and (said in shown["text"]) is (executor == "agent")


@pytest.mark.parametrize("text", [
    "It is easy to think that NULL is a node, but there is no box there.", "Some people think NULL is another node.", "If NULL were a node, it would have a value.", "Is NULL another node?",
    "The node whose arrow leads to NULL is the last node.", "The arrow out of 5 leads to NULL. It is the last node.", "The idea that “NULL is a node” is wrong.", "Nothing comes after NULL.",
    "The walk stops at the first node.", "`head` points to 5. It is the first node.", "Here `fast` takes one step at a time, just like `slow`.", "With your line the dummy node is part of the answer.",
    "Setting an arrow to NULL deletes nothing.", "The slower one stands on the last node of the first half.", "First change the arrow, then call `free`.", "If you leave out the base case, the calls never end.",
    "In a list with a cycle neither of them ever meets NULL.", "When `slow` moves one node, `fast` moves two.", "The order of these two lines does not matter.", "Without a cycle the two names never meet."])
def test_what_only_sounds_like_a_false_sentence_goes_through(text):
    assert misstatements.contradicts(text) is None


@pytest.mark.parametrize("text,topic", [
    ("On your list, the arrow out of 5 leads to NULL.\nNULL is another node.", "null"), ("The arrow out of 5 leads to NULL. It is another node.", "null"), ("The arrow out of 5 leads to NULL, which is another node.", "null"), ("After 5 comes one more box: NULL.", "null"),
    ("No, NULL is just another box.", "null"), ("NULL is not a number, but it is easy: NULL is a node.", "null"), ("The last node of the list is NULL.", "null"), ("NULL has a value and an arrow.", "null"),
    ("`curr` is on 5. After `free`, you can still read its value.", "free"), ("When `p` moves, `q` moves as well.", "alias"), ("The program can still find a node that nothing points to.", "reach"),
    ("To delete a node, stop the walk on the node you want to delete.", "before"), ("When fast reaches the end, slow has reached the end too.", "halves")])
def test_a_false_sentence_is_known_in_other_words(text, topic):
    assert misstatements.contradicts(text) == topic


def test_nothing_the_server_teaches_with_is_called_false():
    """The catalog, the lines of the jobs and what is said of a student's own belief, sentence by sentence."""
    lines = [x for t in concepts.TOPICS.values() for x in (t.words, t.picture, t.contrast, *(y.see for y in t.tiny), *(b.says for b in concepts.BOARDS[t.id]))]
    lines += [*concepts.IN_SHORT.values(), *(so for _, so, _ in tutoring._BELIEFS), *(why for steps in concepts.JOBS.values() for why, _ in steps)]
    assert [x for x in lines if misstatements.contradicts(x)] == [] and len(lines) > 150


# the same question in a beginner's words; "in a linked list", "in this code" only say where
PARAPHRASES = {
    "pointer": ["what are pointers", "What is a pointer in a linked list?", "can you explain what a pointer is in this code"],
    "link": ["what does next do in a linked list?", "What is the next pointer in a node?", "can you explain the arrow that every node has"],
    "list": ["how does a linked list work?", "What does a linked list look like?", "How is a linked list different from an array?"],
    "null": ["explain NULL to me", "What does NULL mean in a linked list?", "what is a null pointer?"],
    "head": ["What is the head of a linked list?", "Why do we need head in a linked list?", "what's the head pointer?"],
    "node": ["What is a node in a linked list?", "what's a linked list node", "What does a node look like?"],
    "walk": ["What does traversing a linked list mean?", "i dont get how curr goes along the list one by one"],
    "before": ["why cant i just stand on the node i want to remove in a linked list", "Why does the walk stop at the previous node in this code?"],
    "reach": ["What does out of reach mean in a linked list?", "what happens to a node when nothing points to it anymore"],
    "order": ["why does the order of the lines matter", "i dont get why the same lines in a different order give a different list"],
    "alias": ["What is an alias?", "what's aliasing in a linked list", "What does it mean when a node has two names?"],
    "save": ["what is temp for in this code", "i dont get the point of keeping a node in an extra variable"],
    "free": ["What does it mean to free a node?", "Why do we have to call free on a node in a linked list?"],
    "cycle": ["What is a cycle in a linked list?", "how do you find a loop in a linked list"],
    "halves": ["How does slow end up in the middle in this code?", "can you explain how a list gets split into two halves"],
    "base": ["whats a base case in this code", "why do we just return when the list has only one node"],
    "merge": ["What does merging two linked lists mean?", "can you explain how the two sorted halves get joined in this code"],
    "dummy": ["What is a dummy node in a linked list?", "Why is there a fake node in front of the result in a linked list merge?"],
    "place": ["What does index mean in a linked list?", "do positions start at 0 or 1 in a linked list"],
    "keep": ["what should i check after each line of this code", "Is it ok if the list looks broken halfway through?"],
}


@pytest.mark.parametrize("topic", PARAPHRASES)
def test_a_question_is_about_the_idea_it_names_whatever_else_is_in_it(learner, topic):
    """And what they say of the answer is put on record there, and under nothing else."""
    assert set(PARAPHRASES) == set(concepts.TOPICS)
    for text in PARAPHRASES[topic]:
        p = learner()
        p.lesson(talks.P2)
        p.say(text)
        p.say(CLEAR)
        assert [(e.payload["topic"], e.payload["reaction"]) for e in p.facts("explanation_feedback")] == [(topic, "reports_understanding")], text


@pytest.mark.parametrize("topic", ["node", "alias", "list", "null", "head", "keep"])
def test_it_is_found_again_in_the_next_lesson_when_asked_in_other_words(learner, topic):
    first, later = PARAPHRASES[topic][:2]
    p = learner().first_lesson(CLEAR, first)
    was = [(e.payload["topic"], e.payload["method"], e.payload["reaction"]) for e in p.facts("explanation_feedback")]
    assert {t for t, _, _ in was} == {topic} and was[0][1:] == ("definition", "still_confused") and was[-1][2] == "reports_understanding"
    p.lesson(talks.P1)
    said = p.say(later)
    assert (p.chosen()["topic"], p.chosen()["method"], p.chosen()["because"]) == (topic, was[-1][1], "was_clear")
    q = learner("agent").first_lesson(CLEAR, first)                 # without memory nothing is chosen, and nothing changes
    q.lesson(talks.P1)
    assert q.say(later)["text"] != said["text"] and not q.chosen()


@pytest.mark.parametrize("text", ["What is a node and what is a linked list?", "What's the difference between a node and a pointer?", "should head move first here?", "Why does the arrow have to change here?",
                                  "What does this line do to the list?", "why is option B wrong", "thanks, the nodes make sense", "I already know what a linked list is, lets go on", "can we do another one with merging?",
                                  "I need to change the arrow of the node, right?", "is it head or newNode"])
def test_a_message_that_asks_for_no_idea_is_taken_for_none(text):
    r = tutoring.read(text, tuple(n for n in ("head", "newNode") if n in text))
    assert tutoring.asks_what_it_is(r, tutoring.fresh()) is None and not r.asks_idea


def test_group_a_has_none_of_this(learner):
    p = learner("rule")
    p.lesson(talks.P2)
    p.say(ASK)
    p.say(LOST)
    assert not p.facts("explanation_feedback") and p.last() is None
    assert decisions.how_to_explain(p.db, SimpleNamespace(assigned_policy="rule"), "pointer") is None

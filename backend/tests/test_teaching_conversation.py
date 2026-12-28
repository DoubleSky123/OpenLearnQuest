"""Mira in conversation, through the real endpoints (TA6.6, conversation repair): the messages the
first real-model pilot answered badly, what a student reads when the model's reply is late, broken
or not allowed, videos, the whole solution, and that nothing of this reaches Group A.

No model is called: a fake one replies, or the pilot's saved raw replies are given again
(fixtures/teaching/mira_pilot_replies.json, said by synthetic students)."""
import json
import pathlib
import uuid

import anthropic
import httpx
import pytest
from sqlalchemy import select, text as sql

import mira_conversation_eval as ev
import mira_conversations as talks
from app.config import settings
from app.models import Base
from app.models.teaching import TeachingEvent, TeachingRun
from app.services.teaching import decisions, next_record, planner, projection, questions, solution, tutoring

from test_teaching_events import _inst, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_lesson_b import ask, asked, helps, lesson_rows, mira, open_b, put, teach, turn
from test_teaching_planner import REQ, move, tutor  # noqa: F401  (tutor is a fixture)

PILOT = json.loads((pathlib.Path(__file__).parent / "fixtures" / "teaching" / "mira_pilot_replies.json").read_text(encoding="utf-8"))["replies"]
S2, S3 = (next(t for t in talks.TALKS if t["id"] == i) for i in ("S2", "S3"))


@pytest.fixture(autouse=True)
def _clean():
    yield
    tutoring.forget()


def board(spec):
    """put()'s `edit` for an exercise of the evaluation: the pilot's own list, code and options."""
    def edit(private, public):
        mine, shown = ev.build(spec)
        course, emotion = private.get("course"), private.get("emotion")
        private.clear()
        private.update(mine, course=course, intra=2, emotion=emotion)
        public.clear()
        public.update(shown)
    return edit


def on(s, spec):
    open_b(s, spec["key"], edit=board(spec))


def pick(s, label):
    """Answer the open blank with this option."""
    slot = next(x for x in s.view["task"]["slots"] if x["slot_id"] == s.view["task"]["active_slot"])
    move(s, "submit", {"kind": "blank", "slot_id": slot["slot_id"], "option_id": next(o["id"] for o in slot["options"] if o["label"] == label)})


def play(s, steps):
    """The steps of a scripted conversation up to the first one the pilot did not have: [(step, turn)]."""
    out = []
    for step in steps:
        if "pilot" not in step:
            break
        ask(s, step["ask"]) if "ask" in step else pick(s, step.get("wrong") or "NULL" if step.get("again") else step["wrong"])
        out.append((step, turn(s)))
    return out


def words(t):
    return " ".join(x for x in (t.get("text"), t.get("question")) if x)


def events(s, *kinds):
    return list(s.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == s.view["run_id"], TeachingEvent.kind.in_(kinds))
                             .order_by(TeachingEvent.seq)).scalars())


# ── the pilot's failed steps ───────────────────────────────────────────────────

@pytest.mark.parametrize("talk, spec, n", [(S2, talks.P2, 5), (S3, talks.P3, 6)], ids=["S2-12to16", "S3-8to13"])
def test_the_pilots_failed_steps_without_any_model_are_taught_and_not_put_off(tutor, monkeypatch, talk, spec, n):
    """In the pilot the student read a menu of what Mira can do, or the same hint again."""
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    on(tutor, spec)
    got = play(tutor, talk["steps"])
    assert len(got) == n
    said = [words(t) for _, t in got]
    assert len(set(said)) == len(said) and not set(said) & set(questions.REPLIES.values())
    assert all(d.executed["rule"].startswith("mira.") for d in lesson_rows(tutor))
    for (step, t), text in zip(got, said):
        if step["at"] in (4, 6, 8):                      # what a word means, still unclear, the answer: no question back
            assert "question" not in t, step
        if step["at"] == 6:
            assert "1. `" in text                          # one change at a time, on another list
        if step["at"] == 8:
            assert "Line 2 has to" in text
            # after two wrong answers and two explanations that did not help, the whole solution is there; before that it is not
            assert ("whole solution" in text) is (talk is S3) and ("I won’t pick it for you yet" in text) is (talk is S2)
    if talk is S3:
        assert said[2].startswith("A pointer is a name that holds one thing") and "arrow called `next`" in said[2]


@pytest.mark.parametrize("talk, spec, lost", [(S2, talks.P2, {"S2-12", "S2-15"}), (S3, talks.P3, {"S3-9", "S3-12"})], ids=["S2", "S3"])
def test_the_pilots_own_replies_reach_the_student_now(tutor, talk, spec, lost):
    """Word for word what the model wrote then. Eight were thrown away for one extra empty field or a
    resource named beside an explanation. The ones still held back: no reply in time, no JSON at
    all, numbers of a smaller list that is not on this page, and their own exercise run to its end
    for someone who had asked to see it on other numbers."""
    queue = [PILOT[s["pilot"]] for s in talk["steps"] if "pilot" in s]
    tutor.fake.answer = teach(*[(lambda r: lambda inp: anthropic.APITimeoutError(REQ) if not r["raw"] else r["raw"].replace(
        '"evidence_ids":["E', '"evidence_ids":["X'))(r) for r in queue])
    # the facts it cites belong to the pilot's run: none is cited here
    plain = tutor.fake.answer
    tutor.fake.answer = lambda inp: (lambda out: ev._Recorded(out).raw if isinstance(out, str) else out)(plain(inp))
    on(tutor, spec)
    got = play(tutor, talk["steps"])
    by = {step["pilot"]: d.executor for (step, _), d in zip(got, lesson_rows(tutor))}
    assert {k for k, who in by.items() if who == "rule"} == lost
    assert len(asked(tutor)) == len(got)                                    # one call for each, whatever became of it


# ── a reply that cannot be used ────────────────────────────────────────────────

def _status(code):
    kind = {400: anthropic.BadRequestError, 429: anthropic.RateLimitError, 529: anthropic.InternalServerError}[code]
    return kind("no", response=httpx.Response(code, request=REQ), body=None)


BROKEN = {
    "late": (anthropic.APITimeoutError(REQ), "timeout"), "overloaded": (_status(529), "provider_error"), "too many": (_status(429), "provider_error"),
    "refused form": (_status(400), "provider_error"), "prose": ("Sure! A pointer is like a sticky note.", "invalid_schema"),
    "cut off": ('{"schema_version":"2","action":"explain","delivery":{"title":"Poin', "invalid_schema"), "empty": ("", "invalid_schema"),
    "names the answer": (mira("explain", "direct_explanation", "Put newNode in the blank and go on with the next line."), "unsafe_content"),
    "a link of its own": (mira("explain", "direct_explanation", "Watch https://example.com/list and come back to this line."), "unsafe_content"),
    "a wrong number": (mira("explain", "direct_explanation", "On your list `head` points to 55, so the walk begins at 55."), "ungrounded"),
}


@pytest.mark.parametrize("kind", BROKEN)
def test_whatever_the_model_gives_a_question_about_an_idea_is_answered_and_asked_once(tutor, kind):
    reply, why = BROKEN[kind]
    tutor.fake.answer = teach(reply if not isinstance(reply, (str, Exception)) else (lambda inp: reply))
    on(tutor, talks.P2)
    ask(tutor, "sorry, what even is a pointer?")
    d = lesson_rows(tutor)[-1]
    assert (d.executor, d.fallback_reason) == ("rule", why) or d.verdict["reason"] == why, (d.fallback_reason, d.verdict)
    assert len(asked(tutor)) == 1                                           # never sent again
    t = turn(tutor)
    assert t["text"].startswith("A pointer is a name that holds one thing") and "question" not in t and t["answers_question"]
    assert "pending" not in tutor.view


def test_small_faults_of_form_are_put_right_and_on_record(tutor):
    """An empty extra field, a resource beside an explanation, a question where none belongs."""
    reply = mira("explain", "direct_explanation", "A pointer is a name that says which node to look at. It is not the node.",
                 question="So what is head?", candidate_id="res-anim", _note=None)
    tutor.fake.answer = teach(lambda inp: json.dumps(reply))
    on(tutor, talks.P2)
    ask(tutor, "I don't understand what a pointer is")
    d = lesson_rows(tutor)[-1]
    assert d.executor == "agent" and {"question_dropped", "candidate_dropped"} <= set(d.verdict["adjusted"])
    assert turn(tutor)["text"].startswith("A pointer is a name that says") and "question" not in turn(tutor)


# ── what the model is told about the conversation ──────────────────────────────

def test_the_conversation_goes_with_the_call_and_the_students_words_are_never_stored(tutor):
    tutor.fake.answer = teach(mira("explain", "direct_explanation", "An arrow leads from one node to the one after it."))
    on(tutor, talks.P3)
    pick(tutor, "NULL")
    ask(tutor, "zebrafish: I do not get what the arrow does")
    ask(tutor, "still nope, quokka")
    inp = asked(tutor)[-1]
    did = [e["did"] for e in inp["conversation"] if e["who"] == "student"]
    assert did[0] == "answered" and did.count("asked") == 2
    assert any("zebrafish" in (e.get("said") or "") for e in inp["conversation"])                       # her words, for the call only
    assert any("An arrow leads from" in (e.get("said") or "") for e in inp["conversation"] if e["who"] == "mira")
    now = inp["this_turn"]
    assert "still not clear" in now["they"] and now["ask"] is False and now["explained_already"]
    assert any("helped" in e and e["helped"] is False for e in now["explained_already"])
    assert now["still_open"]                                                     # what is unresolved
    for table in Base.metadata.sorted_tables:
        for row in tutor.db.execute(sql(f'SELECT * FROM "{table.name}"')):
            assert "zebrafish" not in str(tuple(row)) and "quokka" not in str(tuple(row)), table.name


def test_the_next_exercise_begins_a_new_conversation(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    on(tutor, talks.P2)
    first = _inst(tutor).id
    ask(tutor, "I don't understand pointers")
    assert tutoring.recall(first) and tutor.view["thread"] is not None
    while tutor.view["screen"] == "task":
        move(tutor, "submit", answer(tutor, right=True))
    move(tutor, "advance" if "advance" in tutor.view["actions"] else "next")
    if "next" in (tutor.view.get("actions") or []):
        move(tutor, "next")
    assert _inst(tutor).id != first and not tutoring.recall(first)
    talk = tutoring.talk_of((tutor.db.get(TeachingRun, tutor.view["run_id"]).state or {}).get("game"))
    assert talk["lost"] == 0 and not talk["told"] and not talk["videos"]


# ── left to it ─────────────────────────────────────────────────────────────────

def outcomes(s):
    return [projection.classify({"kind": e.kind, "payload": e.payload})[0] for e in events(s, *projection.ANSWER_KINDS)]


@pytest.mark.parametrize("said", [None, "Let me try on my own.", "no hints please, I'll try"])
def test_who_wants_to_try_alone_gets_no_help_and_no_call_and_the_answer_is_their_own(tutor, said):
    on(tutor, talks.P2)
    if said:
        ask(tutor, said)
        assert turn(tutor)["text"] == "Go ahead. I’m here if you need me." and "question" not in turn(tutor) and "pending" not in tutor.view
    assert not asked(tutor) and not helps(tutor) and not events(tutor, "help_requested", "help_delivered")
    pick(tutor, "newNode")
    assert outcomes(tutor) == ["independent_correct"]


def test_going_on_alone_takes_nothing_back(tutor):
    tutor.fake.answer = teach(mira("explain", "direct_explanation", "A pointer is a name. It says which node to look at."))
    on(tutor, talks.P2)
    ask(tutor, "What's a pointer?")
    before = helps(tutor)
    ask(tutor, "ok let me try it myself now")
    assert helps(tutor) == before and len(asked(tutor)) == 1
    pick(tutor, "newNode")
    assert outcomes(tutor) == ["assisted"]


def test_left_to_it_a_wrong_answer_is_only_named_and_asking_brings_mira_back(tutor):
    tutor.fake.answer = teach(mira("explain", "direct_explanation", "An arrow leads from one node to the one after it."))
    on(tutor, talks.P2)
    ask(tutor, "let me try first")
    pick(tutor, "head")
    assert not helps(tutor) and not asked(tutor) and "just ask" in turn(tutor)["text"]
    ask(tutor, "what does an arrow do")
    assert len(asked(tutor)) == 1 and helps(tutor)
    pick(tutor, "head")
    assert len(asked(tutor)) == 2                                                # and she speaks again after a wrong answer


def test_the_same_request_twice_is_one_step_back(tutor):
    on(tutor, talks.P2)
    v = tutor.view
    body = {"request_id": str(uuid.uuid4()), "revision": v["revision"], "instance_id": v["task"]["instance_id"], "text": "let me try on my own"}
    got = [tutor.client.post(f"/api/teaching/runs/{v['run_id']}/questions", json=body) for _ in range(2)]
    assert [r.status_code for r in got] == [200, 200] and got[0].json()["view"]["revision"] == got[1].json()["view"]["revision"] == v["revision"] + 1
    assert len(events(tutor, "question_asked")) == 1


def test_a_reply_still_under_way_does_not_speak_after_they_asked_to_be_left_to_it(tutor):
    on(tutor, talks.P2)
    tutor.hold()
    ask(tutor, "What's a pointer?")
    d = lesson_rows(tutor)[0]
    assert tutor.view["pending"] and decisions._claim(tutor.db, d.id) is not None                     # the model is writing ...
    ask(tutor, "never mind, let me try it myself")                                                   # ... and is not needed any more
    assert "pending" not in tutor.view
    late = planner.Result(output=json.loads(json.dumps(mira("explain", "direct_explanation", "A pointer is a name."))), called=True)
    assert decisions.finish(tutor.db, d.id, late) == "stale"
    tutor.view = tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()
    assert turn(tutor)["text"].startswith("Go ahead.") and not helps(tutor)


def test_thanks_alone_is_no_help(tutor):
    on(tutor, talks.P2)
    ask(tutor, "ok thanks, got it")
    assert not helps(tutor) and not asked(tutor) and turn(tutor)["text"].startswith("Then use it in line 2.")


def test_the_model_is_told_what_is_clear_and_what_is_not(tutor):
    tutor.fake.answer = teach(mira("explain", "direct_explanation", "A pointer is a name. It says which node to look at."))
    on(tutor, talks.P2)
    ask(tutor, "What is a pointer?")
    ask(tutor, "I understand pointers now, but I still don't know what NULL means.")
    now = asked(tutor)[-1]["this_turn"]
    assert "what a pointer is" in now["they_have_got"] and now["still_open"] == ["what NULL means"]
    assert [e["helped"] for e in now["explained_already"] if e["idea"] == "pointer"] == [True]


def test_coming_back_mira_says_where_they_were_and_that_is_no_help(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    on(tutor, talks.P2)
    pick(tutor, "head")
    given = helps(tutor)
    move(tutor, "pause")
    move(tutor, "resume")
    assert turn(tutor)["text"].startswith("Welcome back.") and "Your last try" in turn(tutor)["text"]
    assert helps(tutor) == given and events(tutor, "resumed")[-1].payload["mira"] == "back"
    assert any(e["who"] == "mira" for e in tutor.view["thread"])                      # and what was said is still there


def test_coming_back_to_an_exercise_nobody_spoke_about_is_quiet(tutor):
    on(tutor, talks.P2)
    assert tutor.view["thread"] == []
    move(tutor, "pause")
    move(tutor, "resume")
    assert not (turn(tutor).get("text") or "").startswith("Welcome back.")


# ── videos ─────────────────────────────────────────────────────────────────────

LIBRARY = {v["url"]: v for rows in tutoring.library().values() for v in rows}


def seen(s, help_id, what="shown", expect=200):
    v = s.view
    r = s.client.post(f"/api/teaching/runs/{v['run_id']}/shown", json={"request_id": str(uuid.uuid4()), "shown_id": help_id, "what": what})
    assert r.status_code == expect, r.text


def test_a_video_is_asked_for_opened_and_the_exercise_is_still_there(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    on(tutor, talks.P2)
    task = tutor.view["task"]
    ask(tutor, "is there a video on this")
    one = turn(tutor)["video"]
    assert one["url"] in LIBRARY and one["title"] == LIBRARY[one["url"]]["title"] and one["focus"]
    assert ("video", "student") in helps(tutor)
    seen(tutor, one["help_id"])
    for _ in range(2):
        seen(tutor, one["help_id"], "opened")
    seen(tutor, one["help_id"], "watched")
    assert [e.payload["how"] for e in events(tutor, "help_opened")] == ["opened", "watched"]       # recommended, opened, watched: three facts
    fresh = tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()
    assert fresh["task"]["instance_id"] == task["instance_id"] and fresh["teacher_turn"]["video"]["url"] == one["url"]
    ask(tutor, "any other video?")
    two = turn(tutor)["video"]
    assert two["url"] in LIBRARY and two["url"] != one["url"]
    ask(tutor, "it says video unavailable")
    assert "video" not in turn(tutor) and len(turn(tutor)["text"]) > 80
    pick(tutor, "newNode")                                                      # and on with the exercise
    assert tutor.view["result"]["outcome"] == "correct"


def test_the_model_may_speak_of_the_video_but_the_link_is_the_servers(tutor):
    tutor.fake.answer = teach(mira("explain", "direct_explanation", "The video below shows how each node leads to the next one. Watch the arrows, not the names."))
    on(tutor, talks.P2)
    ask(tutor, "can you recommend a video?")
    inp = asked(tutor)[-1]
    assert inp["video"]["title"] and "http" not in json.dumps(inp["video"])
    assert turn(tutor)["video"]["url"] in LIBRARY and lesson_rows(tutor)[-1].executor == "agent"


def test_unasked_a_video_comes_once_and_only_after_explanations_did_not_help(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    on(tutor, talks.P2)
    got = []
    for text in ("I don't understand this", "I still don't get it", "still confused", "no, still lost"):
        ask(tutor, text)
        got.append("video" in turn(tutor))
    assert got[0] is False and sum(got) == 1


# ── the whole solution ─────────────────────────────────────────────────────────

def test_the_whole_solution_opens_after_several_tries_and_stays_through_a_break(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    on(tutor, talks.P2)
    assert "solution" not in tutor.view["actions"] and "solution" not in tutor.view
    move(tutor, "solution", expect=(422,))
    for _ in range(tutoring.SOLUTION_WRONG):
        pick(tutor, "head")
    assert tutor.view["solution"] == {"available": True, "opened": False} and "solution" in tutor.view["actions"]
    assert "whole solution" in turn(tutor)["text"]
    inst = _inst(tutor)
    move(tutor, "solution", instance_id=inst.id)
    s = tutor.view["solution"]
    assert s["opened"] and [x["code"] for x in s["steps"]] == ["newNode = createNode(73);", "newNode.next = head;", "head = newNode;"]
    assert s["end"] == "73 → 11 → 70 → NULL" and "leads to itself" in s["yours"]["text"] and s["idea"]["text"]

    given = next(e.payload for e in events(tutor, "help_delivered") if e.payload["help_kind"] == "solution")
    assert (given["operation"], given["qtype"]) == ("insertAtHead", "fill_blank") and given["kcs"]
    assert set(given["covers"]) and tutor.view["screen"] == "task"            # a help, and the exercise is still theirs to finish

    move(tutor, "pause")
    move(tutor, "resume")
    assert tutor.view["solution"]["opened"] and tutor.view["solution"]["steps"] == s["steps"]          # back, and still there
    while tutor.view["screen"] == "task":
        move(tutor, "submit", answer(tutor, right=True))
    assert turn(tutor)["text"].endswith("for you to do on your own.")             # done, and said plainly that it was not alone
    made = [e for e in events(tutor, *projection.ANSWER_KINDS) if e.payload.get("outcome") == "correct"]
    assert len(made) == 2 and {projection.classify({"kind": e.kind, "payload": e.payload})[0] for e in made} == {"assisted"}   # nobody's own work
    run = tutor.db.get(TeachingRun, tutor.view["run_id"])
    skills = next_record.read(tutor.db, run.user_id, only_run=run.id).skills
    assert any(t.get("open") for t in skills.values())                        # so the question of it comes back another day


def test_the_whole_solution_is_for_practice_only(tutor):
    on(tutor, talks.P2)
    private, _ = ev.build(talks.P2)
    slot = private["order"][0]
    prog = {"picks": [{"target": slot, "choice": "head", "outcome": "wrong"}] * 4, "wrong": {slot: 4}, "solved": {}, "helps": [], "attempts": {}}
    due = {p: solution.due(private, prog, tutoring.fresh(), p) for p in ("practice", "review", "transfer", "assessment", "challenge", "probe", "diagnose")}
    assert due.pop("practice") is True and not any(due.values())


# ── Group A ────────────────────────────────────────────────────────────────────

def test_group_a_has_none_of_it(tutor, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    on(tutor, talks.P2)
    for _ in range(4):
        pick(tutor, "head")
    ask(tutor, "is there a video on this")
    ask(tutor, "I still don't understand what a pointer is")
    assert "video" not in turn(tutor) and "solution" not in tutor.view and "thread" not in tutor.view and "solution" not in tutor.view["actions"]
    move(tutor, "solution", expect=(422,), instance_id=_inst(tutor).id)
    assert tutor.fake.calls == [] and not any((d.executed or {}).get("rule", "").startswith("mira.") for d in lesson_rows(tutor))
    assert "talk" not in ((tutor.db.get(TeachingRun, tutor.view["run_id"]).state or {}).get("game") or {})

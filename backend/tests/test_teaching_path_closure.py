"""TA6.6 Phases E to H: what the closing audit of Phase 6 (December 26) found without a test, or with
one that could pass without showing it."""
import pytest

from app.config import settings
from app.models.teaching import LearningEvidence
from app.services.teaching import decisions, next_step

from path_walk import (by_the_book, facts, on_screen, onward, place, reads_the_record, right, rows, suggested, switch_on, the_map, walk)
from test_teaching_events import _inst, agent, answer  # noqa: F401  (fixture)
from test_teaching_lesson_b import ask, lesson_rows, mira, open_b, teach, turn
from test_teaching_next_step import Learner, closed
from test_teaching_next_step import lesson as offered
from test_teaching_path_follow import lesson, record, s  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)

MIXED = {"D2": "wrong"}                                    # the plan's section 4.1: D2 wrong, D2a right, the rest right


# ── the example the faculty saw ───────────────────────────────────────────────

def _read_the_profile(s):
    page = s.client.get("/api/teaching/me/placement").json()
    r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": "r-shown-0009", "receipt": page["receipt"]})
    assert r.status_code == 200, r.text
    return page


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_faculty_example_begins_with_the_short_question_about_head_and_an_arrow(s, monkeypatch, policy):
    """Section 4.1: the profile says what happened, then a short head insertion in Unit 1 sets moving
    `head` against changing a link. The button, the reason and the question are about the same thing."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    s.fake.answer = by_the_book
    place(s)
    walk(s, MIXED)
    page = _read_the_profile(s)
    assert page["suggestion"]["unit"] == "front"                                 # the same as on the map
    assert "KC03" in str(facts(s, "profile_shown")[-1].payload["skills"]) and "arrow" in str(page)
    m = the_map(s)
    assert (m["suggestion"]["unit"], m["suggestion"]["operation"], m["suggestion"]["kind"]) == ("front", "insertAtHead", "practice")
    assert "moving a pointer and changing an arrow" in m["mira"]["text"]
    suggested(s)
    item, purpose, card = on_screen(s)
    assert (item, purpose, card["skill"]) == ("ub:U05", "practice", "KC03") and "help" in s.view["actions"]
    # Group B's planner chose the check before the profile was read: its choice of the skill stands, asked once
    assert len(s.fake.calls) == (1 if policy == "agent_memory" else 0) + sum(c["input"].get("kind") == "between" for c in s.fake.calls)


def test_without_the_explanation_the_same_answers_lead_to_a_question_without_hints(s):
    """Nothing was explained, so a new question can still show it: the same idea, no help."""
    place(s)
    walk(s, MIXED)
    m = the_map(s)["suggestion"]
    assert m["kind"] == "check"
    suggested(s)
    _, purpose, card = on_screen(s)
    assert purpose == "challenge" and card["skill"] == "KC03" and "help" not in s.view["actions"]


# ── nobody to ask ─────────────────────────────────────────────────────────────

def test_a_first_visit_waits_for_nobody(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    page = the_map(s)
    assert not page["next"]["ask"] and not page["next"]["waiting"] and page["mira"]["kind"] != "waiting"
    assert s.fake.calls == []


def test_a_decision_is_kept_with_what_the_servers_own_card_is_to_show(s, monkeypatch):
    """The planner's own word for what it expects is not what is recorded, and costs no fallback."""
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    s.fake.answer = lambda inp: dict(by_the_book(inp), expected_observation="mastery_of_everything")
    place(s)
    walk(s, MIXED)
    row = rows(s, kind="path")[-1]
    path = row.executed["basis"]["path"]
    assert row.executor == "agent" and path["expect"] == next_step.OBSERVE[path["for"]]
    assert row.executed["basis"]["model"]["expected_observation"] == path["expect"]


# ── a question typed while Mira is choosing her line ──────────────────────────

def test_a_typed_question_takes_the_place_of_a_line_still_on_its_way(tutor):
    late = mira("explain", "brief_feedback", "Too late to be read.")
    tutor.fake.answer = teach(late)
    tutor.hold()
    open_b(tutor)
    move(tutor, "submit", answer(tutor, right=False))
    old = tutor.view["pending"]
    [first] = lesson_rows(tutor)
    out = ask(tutor, "why can't I use head here?")
    assert out["reply"]["pending"] and out["view"]["pending"]["about"] == "question" and out["view"]["pending"] != old
    tutor.db.expire_all()
    [second] = [r for r in lesson_rows(tutor) if r.id != first.id]
    assert first.status == "stale" and second.trigger == "question" and second.status in decisions.ACTIVE
    decisions.resolve(first.id)                                                  # its answer comes after all
    tutor.db.expire_all()
    tutor.view = tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()
    assert first.status == "stale" and "Too late" not in str(tutor.view) and tutor.view["pending"]["about"] == "question"
    tutor.fake.answer = teach(mira("explain", "answer_question", "`head` is the name of the first node.", code="answer_question"))
    decisions.resolve(second.id)
    tutor.view = tutor.client.get(f"/api/teaching/runs/{tutor.view['run_id']}").json()
    assert "pending" not in tutor.view and turn(tutor)["text"].startswith("`head` is the name") and turn(tutor)["answers_question"]


# ── the switch, with a check on the screen ────────────────────────────────────

@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_check_on_screen_stays_a_check_when_the_switch_goes_off(s, monkeypatch, policy):
    """Rollback with an unfinished assessment (section 8): no help appears, the answer counts for what
    it is, the course's own record is not touched, and the lesson goes on."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    place(s)
    walk(s, {"P08": "both_move_on"})
    suggested(s)
    inst = _inst(s)
    assert inst.purpose == "challenge"
    monkeypatch.setattr(settings, "tutor_agent_path", "off")
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    assert s.view["screen"] == "task" and _inst(s).id == inst.id and "help" not in s.view["actions"]
    right(s)
    e = s.db.query(LearningEvidence).filter_by(instance_id=inst.id, is_primary=True).all()
    assert e and all(x.classification == "independent_correct" for x in e)
    assert not facts(s, "course_result") and s.view["screen"] == "result"
    onward(s)
    assert s.view["screen"] == "task" and _inst(s).id != inst.id and _inst(s).purpose == "practice"


# ── counterevidence (Phase G) ─────────────────────────────────────────────────

def _ready_to_leave():
    s = Learner()
    for item, t in (("op:insertAtHead:fill_blank", "line0"), ("op:removeAtHead:fill_blank", "line0"), ("op:insertIntoEmpty:find_bug", "line"),
                    ("op:insertIntoEmpty:ordering", "order"), ("lab:find", "pick")):
        s.did(item, t, **({"purpose": "challenge"} if item == "lab:find" else {}))
    return s, s.did("op:removeAtHead:find_bug", "line", intra=1)


def test_a_later_mistake_takes_back_the_reason_to_leave():
    """What was right before stays on record and does not outvote the new mistake: Mira stops naming
    the next unit until it is settled, and never says that the skill was lost."""
    s, last = _ready_to_leave()
    _, cards = offered(s, "op:insertIntoEmpty:fill_blank", [closed(last, "independent")])
    assert any(c["for"] == "move_on" for c in cards)
    i = s.did("op:insertAtHead:ordering", "order", "corrected", mids=["move-before-link"])
    rec, cards = offered(s, "op:insertIntoEmpty:fill_blank", [closed(last, "independent"), closed(i)])
    table = next_step.skills(rec)
    assert table["KC07"].follow and table["KC07"].right and table["KC07"].wrong          # both sides are kept
    assert not next_step.ready(rec, "front", table) and not any(c["for"] == "move_on" for c in cards)
    assert cards[0]["skill"] == "KC07" and cards[0]["for"] in ("check", "practice")
    assert "KC07" in next_step.remaining(rec, "front")["open"]

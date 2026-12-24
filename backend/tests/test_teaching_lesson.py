"""TA6.5 section 5: a Tutor Agent lesson IS the regular game. A unit card opens one
lesson run with its own course session; Group A picks what comes next with the
game's own rules (game_master.plan_next at the type the student plays); a question
that closes writes the game's record once (one attempt, its mastery update, one
mistake row per wrong pick), in the request that closed it, never the student's XP
total; a resend, a second close or a retold story writes nothing more."""
import uuid

import pytest
from sqlalchemy import func, select

from app.models import GameSession, Mastery, Mistake, QuestionAttempt, User
from app.models.teaching import TeachingEvent, TeachingInstance, TeachingRun
from app.services import game_master as gm
from app.services.teaching import course
from app.services.teaching import orchestrator as orch
from app.services.teaching.contracts import CreateRun

from test_teaching_events import _inst, answer, agent  # noqa: F401  (agent is a fixture)


def lesson(s, op="insertAtHead", expect=200, restart=False):
    r = s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                  "focus": {"operation": op}, "restart": restart})
    assert r.status_code == expect, r.text
    if expect == 200:
        s.view = r.json()
    return r


def solve(s):
    while s.view["screen"] == "task":
        s.act("submit", answer(s))


def attempts(db, user_id=None):
    q = select(QuestionAttempt).join(GameSession, GameSession.id == QuestionAttempt.session_id)
    if user_id:
        q = q.where(GameSession.user_id == user_id)
    return list(db.execute(q.order_by(QuestionAttempt.completed_at)).scalars())


def mastery(db, user_id, op):
    return db.execute(select(Mastery).where(Mastery.user_id == user_id, Mastery.operation == op)).scalar_one_or_none()


def test_a_unit_card_opens_one_lesson_with_its_own_course_session(agent):
    lesson(agent)
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    assert run.objective == "lesson:" + course.unit_for(gm.get_mastery_map(agent.db, agent.alice.id, "singly"),
                                                        "insertAtHead").id
    assert run.state["plan"] == "game" and run.focus["operation"] == "insertAtHead"
    gs = agent.db.get(GameSession, run.course_session_id)
    assert (gs.user_id, gs.module_id, gs.mode, gs.game_mode_detail) == (agent.alice.id, "singly", "stress-free",
                                                                       "tutor-agent")
    lesson(agent)                                                    # the same card again: the same lesson
    assert agent.view["run_id"] == run.id
    assert agent.db.execute(select(func.count()).select_from(GameSession)).scalar() == 1


def test_a_locked_unit_is_refused_and_nothing_is_written(agent):
    r = lesson(agent, "reverseList", expect=409)
    assert "not open" in r.json()["detail"]
    assert agent.db.execute(select(func.count()).select_from(TeachingRun)).scalar() == 0
    assert agent.db.execute(select(func.count()).select_from(GameSession)).scalar() == 0
    lesson(agent, "notAnOperation", expect=409)
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                      "focus": {"operation": "insertAtHead", "unit": 5}})
    assert r.status_code == 422                                       # the server decides the unit


def test_group_a_serves_what_the_game_would_and_a_clean_answer_counts_once(agent):
    lesson(agent)
    mmap = gm.get_mastery_map(agent.db, agent.alice.id, "singly")
    plan = gm.plan_next(agent.db, agent.alice.id, "singly", "insertAtHead", mmap)
    agent.act("start")
    inst = _inst(agent)
    expect_type = gm._TYPE_BY_LEVEL[gm.played_level(mmap, plan.operation)]
    assert inst.item_key == f"op:{plan.operation}:{expect_type}" and inst.purpose == "practice"
    assert inst.private_grading["course"] == {"purpose": plan.purpose, "target": None}
    xp = agent.db.get(User, agent.alice.id).xp
    solve(agent)
    rows = attempts(agent.db, agent.alice.id)
    assert len(rows) == 1
    a = rows[0]
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    assert (a.session_id, a.question_id, a.operation) == (run.course_session_id, inst.id, plan.operation)
    assert (a.passed, a.error_count, a.question_type, a.purpose) == (True, 0, expect_type, "practice")
    assert a.xp_gained == gm._calc_xp(plan.operation, 0)
    m = mastery(agent.db, agent.alice.id, plan.operation)
    assert (m.attempts, m.passes, m.consecutive_passes, m.best_perfect_type) == (1, 1, 1, 1)
    assert m.type_unlocked == 2 and m.active_type_level == 1          # unlocked, not moved: the student chooses
    assert agent.db.get(User, agent.alice.id).xp == xp                 # Stress-Free: no XP total
    assert agent.db.execute(select(func.count()).select_from(Mistake)).scalar() == 0
    assert agent.view["screen"] == "result"
    assert run.state["course"]["ceiling_before"] == 1 and run.state["course"]["ceiling"] == 2


def test_wrong_picks_reach_the_mistake_book_when_the_question_closes(agent):
    lesson(agent)
    agent.act("start")
    inst = _inst(agent)
    agent.act("submit", answer(agent, right=False))
    assert agent.db.execute(select(func.count()).select_from(Mistake)).scalar() == 0     # not before it closes
    assert attempts(agent.db) == []
    solve(agent)
    a = attempts(agent.db)[0]
    assert (a.passed, a.error_count) == (True, 1)
    rows = agent.db.execute(select(Mistake)).scalars().all()
    assert len(rows) == 1 and rows[0].question_id == inst.id and rows[0].source == "tutor_agent"
    assert rows[0].your_answer and rows[0].correct_answer
    m = mastery(agent.db, agent.alice.id, inst.private_grading["operation"])
    assert (m.attempts, m.passes, m.consecutive_passes, m.type_unlocked) == (1, 1, 0, 1)


def test_a_resend_or_a_second_record_writes_nothing_more(agent):
    lesson(agent)
    agent.act("start")
    inst = _inst(agent)
    rid = str(uuid.uuid4())
    while agent.view["screen"] == "task":
        last = answer(agent)
        body = {"request_id": rid, "revision": agent.view["revision"], "action": "submit",
                "instance_id": inst.id, "answer": last}
        r = agent.client.post(f"/api/teaching/runs/{agent.view['run_id']}/actions", json=body)
        assert r.status_code == 200
        agent.view = r.json()
        if agent.view["screen"] == "task":
            rid = str(uuid.uuid4())
    again = agent.client.post(f"/api/teaching/runs/{agent.view['run_id']}/actions", json=body)
    replay = again.json()
    assert again.status_code == 200 and replay.pop("replayed") is True     # the stored reply
    replay.pop("current_revision")
    assert replay == agent.view
    run = agent.db.get(TeachingRun, agent.view["run_id"])
    assert course.record(agent.db, run, agent.db.get(TeachingInstance, inst.id),
                         run.state["progress"], "independent") is None
    assert len(attempts(agent.db)) == 1
    assert mastery(agent.db, agent.alice.id, inst.private_grading["operation"]).attempts == 1


def test_a_skipped_question_is_recorded_as_not_passed(agent):
    lesson(agent)
    agent.act("start")
    inst = _inst(agent)
    agent.act("skip")
    a = attempts(agent.db)[0]
    assert a.question_id == inst.id and not a.passed and a.xp_gained == 0
    m = mastery(agent.db, agent.alice.id, inst.private_grading["operation"])
    assert (m.attempts, m.passes) == (1, 0)


def test_an_old_practice_plan_moves_into_the_game_and_keeps_its_exposure(agent, monkeypatch):
    from test_teaching_events import _script
    _script(monkeypatch, "lab:tail")
    agent.open_run()
    agent.act("start")
    old = agent.view["run_id"]
    seen = agent.db.execute(select(func.count()).select_from(TeachingEvent)
                            .where(TeachingEvent.kind == "item_issued")).scalar()
    lesson(agent)
    assert agent.view["run_id"] != old
    ended = agent.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == old,
                                                         TeachingEvent.kind == "run_ended")).scalar_one()
    assert ended.payload["reason"] == "migrated"
    assert attempts(agent.db) == []                                   # the old plan's work is not course credit
    assert agent.db.execute(select(func.count()).select_from(TeachingEvent)
                            .where(TeachingEvent.kind == "item_issued")).scalar() == seen


def test_the_next_question_follows_the_game_after_each_close(agent):
    lesson(agent)
    agent.act("start")
    for _ in range(3):
        solve(agent)
        if "stay" in agent.view["actions"]:              # a new question type opened: keep practising
            agent.act("stay")
        mmap = gm.get_mastery_map(agent.db, agent.alice.id, "singly")
        plan = gm.plan_next(agent.db, agent.alice.id, "singly", "insertAtHead", mmap)
        agent.act("next")
        inst = _inst(agent)
        qtype = "ordering" if plan.purpose == "review" else gm._TYPE_BY_LEVEL[gm.played_level(mmap, plan.operation)]
        assert inst.item_key == f"op:{plan.operation}:{qtype}"
    assert len(attempts(agent.db)) == 3


def to_summary(s):
    while s.view["screen"] not in ("summary", "ended"):
        if s.view["screen"] == "task":
            solve(s)
        else:
            s.act("advance" if "advance" in s.view["actions"] else "next")


def test_a_lesson_at_its_summary_is_over_and_its_unit_card_opens_a_new_one(agent):
    """The browser walk: after the last question the unit card still said Continue, and
    opening it again only showed the old summary."""
    lesson(agent)
    agent.act("start")
    to_summary(agent)
    old = agent.view["run_id"]
    status = agent.client.get("/api/teaching/status").json()
    assert "lesson" not in (status.get("active_run") or {})        # its card says Review / Continue as the game does
    lesson(agent)                                                   # the unit card again
    assert agent.view["run_id"] != old and agent.view["screen"] == "welcome"
    agent.db.expire_all()
    assert agent.db.get(TeachingRun, old).status == "ended"
    ended = agent.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == old,
                                                         TeachingEvent.kind == "run_ended")).scalar_one()
    assert ended.payload["reason"] == "finished"


@pytest.mark.parametrize("same_request", [True, False], ids=["double_mount", "two_tabs"])
def test_two_opens_at_once_end_the_old_lesson_once_and_answer_alike(agent, monkeypatch, same_request):
    """The browser walk: after a finished lesson, a unit card showed "This plan just
    changed" (React's development double mount sends the same open twice, and the
    second lost the race to end the old plan). Here the other request ends it between
    this one's read and its write: this one reads again and answers like a resend (the
    same request id) or resumes the lesson the other opened (two tabs)."""
    lesson(agent)
    agent.act("start")
    to_summary(agent)
    old = agent.view["run_id"]
    mine = {"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": "insertAtHead"},
            "restart": False}
    other = dict(mine, request_id=mine["request_id"] if same_request else str(uuid.uuid4()))
    real, twin = orch._bump, {}

    def racing(db, run, expected, new_rev):
        if run.id == old and not twin:                 # the other request gets there first
            twin["running"] = True
            twin["view"] = orch.open_run(db, agent.alice.id, CreateRun(**other))
        return real(db, run, expected, new_rev)

    monkeypatch.setattr(orch, "_bump", racing)
    r = agent.client.post("/api/teaching/runs", json=mine)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["run_id"] == twin["view"]["run_id"] != old and got["screen"] == "welcome"
    assert got.get("replayed") is (True if same_request else None)
    agent.db.expire_all()
    runs = list(agent.db.execute(select(TeachingRun).where(TeachingRun.user_id == agent.alice.id)).scalars())
    assert sorted(r.status for r in runs) == ["active", "ended"]          # one new lesson, not two
    ended = list(agent.db.execute(select(TeachingEvent).where(TeachingEvent.run_id == old,
                                                              TeachingEvent.kind == "run_ended")).scalars())
    assert [e.payload["reason"] for e in ended] == ["finished"]


def test_the_recap_never_says_another_try_was_needed_when_none_was(agent):
    """"corrected" also covers a question right on the first try that repeats one seen
    before. Each finished item says whether an answer was wrong, so the page can group a
    first-try repeat with the ones done on the student's own (the browser walk showed 14
    of them under "Right after another try")."""
    lesson(agent)
    agent.act("start")
    agent.act("submit", answer(agent, right=False))     # the first question: one wrong pick
    solve(agent)
    to_summary(agent)
    first, *later = agent.view["summary"]
    assert first["how"] == "assisted" and first["retried"] is True    # the step hint came with it
    repeats = [i for i in later if i["how"] == "corrected"]
    assert repeats, "a 20-question lesson repeats a kind of question"
    assert all(i["retried"] is False for i in later)
    # and the end of a lesson is called a lesson, by the board and by Mira alike
    assert agent.view["message"] == agent.view["teacher_turn"]["text"] == "That is the end of this lesson."
    agent.act("finish")
    assert agent.view["screen"] == "ended" and agent.view["teacher_turn"]["text"] == "This lesson is finished."


def test_group_b_chooses_among_the_units_questions_and_counts_the_same_way(agent, monkeypatch):
    from app.config import settings
    from app.models.teaching import TeachingDecision
    from app.services.teaching import decisions, planner
    from test_teaching_planner import FakeModel, NoClose, move
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    planner.reset()
    fake = FakeModel()
    monkeypatch.setattr(decisions, "open_session", lambda: NoClose(agent.db))
    monkeypatch.setattr(decisions, "make_client", lambda: fake)
    lesson(agent)
    first = agent.db.execute(select(TeachingDecision).where(TeachingDecision.run_id == agent.view["run_id"])
                             ).scalars().one()
    assert (first.kind, first.executor, first.status) == ("between", "agent", "executed")
    cards = fake.calls[0]["input"]["candidates"]
    unit = course.unit_for(gm.get_mastery_map(agent.db, agent.alice.id, "singly"), "insertAtHead")
    assert cards and all(c["operation"] in unit.ops and c["type"] in course.TYPES for c in cards)
    assert {c["type"] for c in cards} == {"fill_blank"}       # a new student has unlocked nothing above it
    move(agent, "start")
    inst = _inst(agent)
    assert inst.item_key == f"op:{cards[0]['operation']}:fill_blank"          # the model's own choice
    assert inst.private_grading["course"]["purpose"] == "practice"
    while agent.view["screen"] == "task":
        move(agent, "submit", answer(agent))
    a = attempts(agent.db)
    assert len(a) == 1 and a[0].question_id == inst.id and a[0].passed
    planner.reset()


def test_a_skill_milestone_reads_with_every_skill_name():
    """A skill's name is a noun phrase: "Checked: you did A variable versus a link on your
    own" read badly in the browser walk. The name now stands as a phrase of its own."""
    from app.services.teaching import catalog, orchestrator as o
    for kc in catalog.kcs():
        name = o._subject_name(kc)
        says = o.MILESTONE_SAY["verified"].format(name=name)
        assert says.startswith(f"Checked: {name}. ") and "you did" not in says


def test_a_milestone_says_only_what_was_checked():
    """One full fill-in, first try, verifies insertAtHead (its rubric lists no boundary
    case): the card says so in the operation's own words, counts one exercise (not its
    three steps' evidence rows) and never claims kinds of exercise there were not."""
    from app.services.teaching import sandbox
    moves = [{"do": "lesson", "operation": "insertAtHead"}, {"do": "start"}] + [{"do": "submit", "right": True}] * 3
    view = sandbox.preview(moves, planner_kind="rule")["steps"][-1]["view"]
    assert view["task"]["kind"] == "fill_blank" and len(view["task"]["slots"]) == 3
    [m] = [m for m in view["milestones"] if m["scope"] == "op:insertAtHead"]
    assert m["type"] == "verified" and m["name"] == "Insert at Head"
    assert m["says"] == "Checked: every step of Insert at Head on your own, first try, and the whole operation once."
    assert m["evidence_summary"] == "From 1 exercise done on your own, first try."
    assert "kinds" not in m["says"]

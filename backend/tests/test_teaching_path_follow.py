"""After a mistake (TA6.6 Phase F), through the real routes: which idea was missed and how, help
that fits, a new question about that same idea, and nothing that was explained, shown or
withdrawn counted as the learner's own. The example of the plan's section 6.2 is replayed whole.
No real model: Group B's planner is path_walk's made-up one."""
import copy
import json

import pytest

from app.config import settings
from app.models.teaching import LearningEvidence
from app.services.teaching import assessment, course, next_record, next_step, pathway
from app.services.teaching import events as ev

from path_walk import (agree, facts, helped, miss, on_screen, place, reads_the_record, right, rows, switch_on, the_map, walk)
from test_teaching_events import _inst, agent, answer  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)


@pytest.fixture()
def s(tutor, monkeypatch):
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    tutor.fake.answer = reads_the_record
    return tutor


def first_question(monkeypatch, item, intra=2, seed=None, every=False):
    """The unit's own first question is this one (a later one is the course's own again; `every`:
    all of them are this one)."""
    real, given = course.rule_next, []

    def rule_next(db, run, state):
        p = real(db, run, state)
        if (every or not given) and p.action != "finish":
            given.append(1)
            p = copy.deepcopy(p)
            p.item_key, p.intra, p.seed = item, intra, seed
        return p
    monkeypatch.setattr(course, "rule_next", rule_next)


def lesson(s, monkeypatch, item, op=None, **kw):
    first_question(monkeypatch, item, **kw)
    place(s)
    walk(s, {})
    agree(s, op=op or item.split(":")[1])
    move(s, "start")
    assert on_screen(s)[0] == item


def order(s, wanted):
    """The lines in this order (their own numbers in the program)."""
    blocks = _inst(s).private_grading["blocks"]
    by_index = {v["index"]: b for b, v in blocks.items() if v["role"] == "step"}
    return {"kind": "order", "blocks": [by_index[i] for i in wanted]}


def record(s, only_run=None):
    rec = next_record.read(s.db, s.current["user"].id, only_run=only_run)
    return rec, next_step.skills(rec)


def to_result(s):
    right(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    assert s.view["screen"] == "result", s.view["screen"]


def classes(s, kc):
    return [e.classification for e in s.db.query(LearningEvidence).filter_by(user_id=s.current["user"].id, kc_id=kc, is_primary=True)
            .order_by(LearningEvidence.seq)]


# ── the plan's own example, whole ─────────────────────────────────────────────

def test_head_moved_too_early_from_the_mistake_to_the_new_place(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtHead:ordering", intra=3)
    lines = _inst(s).private_grading["question"]["pseudocode"]
    at = {w: next(i for i, ln in enumerate(lines) if ln.startswith(w)) for w in ("newNode =", "head =", "newNode.next =")}
    wrong = order(s, [at["newNode ="], at["head ="], at["newNode.next ="]])

    move(s, "submit", wrong)                                                     # the learner tries first
    said = [s.view["teacher_turn"]["text"]]
    move(s, "submit", wrong)                                                     # the second time: what the line did
    said.append(s.view["teacher_turn"]["text"])
    board = _inst(s).public_payload["board"]
    new = board["operationValue"]
    assert said[1] == (f"When you moved head, it began pointing to {new}. The next line used that new value, so {new} now points to itself. "
                       "The old chain still exists. You need a way to reach its first node while you change the links.")
    assert "newNode.next = head;" not in said[1] and "first" not in s.view["teacher_turn"]["title"].lower()

    to_result(s)
    rec, table = record(s)
    f = table["KC07"].follow
    assert (f.step, f.how, f.mids) == ("order", "corrected", ("move-before-link",)) or f.how == "helped", f
    assert table["KC07"].state == "open" and "KC07" not in {k for k, v in table.items() if v.state == "shown"}

    # a fresh question about the same idea in another form, never the same one again
    card = rows(s, kind="between")[-1].executed["basis"]["path"]
    assert (card["for"], card["skill"], card["item"], card["purpose"]) == ("check", "KC07", "lab:find", "challenge")
    assert "head moved before the new node was linked" in s.view["advice"]["text"]
    move(s, "next")
    assert on_screen(s)[0] == "lab:find" and "help" not in s.view["actions"]
    right(s)
    rec, table = record(s)
    assert table["KC07"].follow.needs == "transfer" and len(table["KC07"].follow.done) == 1      # one is not enough after a miss
    assert (rec.judged.get("KC07") or {}).get("result") != "verified"

    # later: another operation, where a node is deleted. First its other ideas have to be in place
    card = rows(s, kind="between")[-1].executed["basis"]["path"]
    assert card.get("skill") != "KC07" or card["for"] == "review" or card["operation"] != "insertAtHead"


def test_later_the_same_idea_is_checked_where_a_node_is_deleted_and_that_closes_it(s, monkeypatch):
    """The end of the plan's example: the new place is offered once the program there can be read,
    says that it is a new place, gives no help, and only then is the mistake settled."""
    lesson(s, monkeypatch, "op:insertAtHead:ordering", intra=3)
    lines = _inst(s).private_grading["question"]["pseudocode"]
    at = [next(i for i, ln in enumerate(lines) if ln.startswith(w)) for w in ("newNode =", "head =", "newNode.next =")]
    move(s, "submit", order(s, at))
    to_result(s)
    move(s, "next")
    assert on_screen(s)[0] == "lab:find"
    first_question(monkeypatch, "op:removeAtHead:find_bug", intra=1)             # the course gets to deleting: which node is let go
    right(s)
    card = rows(s, kind="between")[-1].executed["basis"]["path"]
    assert (card["for"], card.get("skill"), card["reasons"][0]) == ("review", "KC07", "not_yet")
    move(s, "next")
    assert on_screen(s)[:2] == ("op:removeAtHead:find_bug", "practice")
    to_result(s)
    card = rows(s, kind="between")[-1].executed["basis"]["path"]
    assert (card["for"], card["skill"], card["operation"], card["purpose"], card["reasons"][0]) == (
        "check", "KC07", "removeAtHead", "transfer", "new_place"), card
    _, before = record(s)
    assert before["KC07"].follow.needs == "transfer"
    move(s, "next")
    assert _inst(s).purpose == "transfer" and "help" not in s.view["actions"]
    right(s)
    _, after = record(s)
    assert after["KC07"].follow is None and after["KC07"].state in ("shown", "checked")
    last = s.db.query(LearningEvidence).filter_by(kc_id="KC07", is_primary=True).order_by(LearningEvidence.seq.desc()).first()
    assert (last.classification, last.instance_id) == ("independent_correct", _inst(s).id)


# ── each kind of mistake ──────────────────────────────────────────────────────

def test_a_wrong_blank_gets_the_same_idea_in_another_question(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtTail:fill_blank")
    move(s, "submit", answer(s))
    miss(s)
    kc = [e.kc_id for e in s.db.query(LearningEvidence).filter_by(is_primary=True).order_by(LearningEvidence.seq)][-1]
    to_result(s)
    _, table = record(s)
    f = table[kc].follow
    assert f.step == "fill" and f.op == "insertAtTail" and f.misses == 1
    card = rows(s, kind="between")[-1].executed["basis"]["path"]
    assert kc == "KC06" and f.how == "helped" and [k for k, v in table.items() if v.follow] != ["KC06"]      # later lines had help too
    assert card["skill"] == kc and card["for"] in ("check", "practice") and card["reasons"][0] in ("after_miss", "after_help")
    move(s, "next")
    inst = _inst(s)
    assert inst.exposure_key != "insertAtTail:fill_blank" or card["for"] == "practice"


def test_suspecting_a_right_line_is_about_finding_not_about_fixing(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtHead:find_bug")
    miss(s)                                                                      # a line that is right
    said = s.view["teacher_turn"]
    bug = _inst(s).private_grading["bug_line"]
    assert f"line {bug + 1}" not in (said["text"] + (said.get("title") or "")).lower()        # where it is stays theirs to find
    to_result(s)
    evs = [(e.kc_id, e.classification, e.family_id) for e in s.db.query(LearningEvidence).filter_by(is_primary=True).order_by(LearningEvidence.seq)]
    kc = evs[-1][0]
    _, table = record(s)
    f = table[kc].follow
    assert f.step == "locate" and f.misses == 1
    assert "another line was picked" in s.view["advice"]["text"], s.view["advice"]
    assert any(c == "independent_wrong" and fam.endswith(".find") for _, c, fam in evs)
    assert not any(c.endswith("wrong") and not fam.endswith(".find") for _, c, fam in evs)          # nothing says the fix was


def test_a_wrong_fix_is_about_fixing(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtHead:find_bug")
    move(s, "submit", answer(s))                                                 # the line, found
    miss(s)                                                                      # the fix, wrong
    to_result(s)
    _, table = record(s)
    f = next(x.follow for x in table.values() if x.follow is not None)
    assert f.step == "repair" and f.misses == 1
    evs = [(e.classification, e.family_id.endswith(".find")) for e in s.db.query(LearningEvidence).filter_by(is_primary=True)
           .order_by(LearningEvidence.seq) if e.family_id]
    assert ("independent_correct", True) in evs and ("independent_wrong", False) in evs


def test_another_order_that_works_is_right_and_opens_nothing(s, monkeypatch):
    """The dependencies are checked by running the lines, not against one listed answer."""
    lesson(s, monkeypatch, "op:insertAtTail:ordering", intra=3)
    valid = _inst(s).private_grading["valid_orders"]
    assert len(valid) > 1
    move(s, "submit", order(s, valid[-1]))
    assert s.view["screen"] == "result"
    _, table = record(s)
    assert not any(x.follow for x in table.values())


# ── what is not the learner's own ─────────────────────────────────────────────

def test_right_after_a_hint_is_followed_by_a_new_question_without_one(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    _, table = record(s)
    open_ = {k: v.follow for k, v in table.items() if v.follow}
    assert open_ and all(f.how == "helped" and f.needs == "fresh" for f in open_.values())
    card = rows(s, kind="between")[-1].executed["basis"]["path"]
    assert (card["for"], card["reasons"][0]) == ("check", "after_help") and card["skill"] in open_
    move(s, "next")
    assert on_screen(s)[0] != "op:removeAtHead:fill_blank" and "help" not in s.view["actions"]
    right(s)
    _, after = record(s)
    assert after[card["skill"]].follow is None and after[card["skill"]].state in ("shown", "checked")


def test_reading_the_profile_postpones_the_check_it_explains(s, monkeypatch):
    place(s)
    walk(s, {"P04": "stops_on_the_target"})
    before = the_map(s)["suggestion"]
    assert before["kind"] == "check"
    page = s.client.get("/api/teaching/me/placement").json()
    r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": "r-shown-0001", "receipt": page["receipt"]})
    assert r.status_code == 200
    after = the_map(s)["suggestion"]
    assert after["kind"] != "check" or after["card"] != before["card"], after
    [f] = facts(s, "profile_shown")
    assert f.payload["skills"] == ["KC06"] and f.payload["as_of_seq"] < f.seq
    rec, _ = record(s)
    assert next_step.told(rec, "KC06") and not next_step.told(rec, "KC07")
    # an answer about it now is not on their own
    agree(s, op="insertAtTail")
    move(s, "start")
    right(s)
    assert "independent_correct" not in classes(s, "KC06") and classes(s, "KC06")


def test_a_withdrawn_question_leaves_no_need_behind(s, monkeypatch):
    lesson(s, monkeypatch, "op:insertAtTail:fill_blank")
    move(s, "submit", answer(s))
    miss(s)
    to_result(s)
    _, table = record(s)
    assert any(x.follow and x.follow.misses for x in table.values())
    iid = facts(s, "answer_graded")[-1].instance_id
    assessment.invalidate(s.db, [iid], reason="the board was wrong", by="teacher")
    s.db.commit()
    _, after = record(s)
    assert not any(x.follow for x in after.values())
    assert not any(x.wrong or x.right or x.helped for x in after.values())         # the only question there was: nothing is left of it
    page = the_map(s)
    assert "was not right" not in json.dumps(page) and "one blank" not in json.dumps(page)


def test_what_is_open_is_still_open_the_next_day_and_in_another_lesson(s, monkeypatch):
    from datetime import timedelta
    lesson(s, monkeypatch, "op:insertAtHead:fill_blank")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    _, table = record(s)
    open_ = {k for k, v in table.items() if v.follow}
    move(s, "pause")
    clock = ev.now()
    monkeypatch.setattr(ev, "now", lambda: clock + timedelta(days=3))
    rec, later = record(s)
    assert {k for k, v in later.items() if v.follow} == open_
    page = the_map(s)
    assert page["mira"]["kind"] == "continue_lesson"
    agree(s, op="insertAtTail")                                                  # another unit, another run
    move(s, "start")
    to_result(s)
    _, now = record(s)
    assert "KC04" in open_ and now["KC04"].follow, "another lesson closed it without a new question about it"
    for kc in open_ - {k for k, v in now.items() if v.follow}:                   # closed: by a new question, right on their own
        assert classes(s, kc)[-1] == "independent_correct", kc


def test_no_new_question_left_is_said_and_never_filled_with_an_old_one(s, monkeypatch):
    """Every question about the open idea was seen: it stays open, and the card is no check of it."""
    lesson(s, monkeypatch, "op:insertAtHead:fill_blank")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    rec, table = record(s)
    kc = next(k for k, v in table.items() if v.follow)
    mine = {x for f in next_step.every() if f["skill"] == kc for x in f["exposures"]}
    import dataclasses
    seen = dataclasses.replace(rec, seen=rec.seen | mine)
    t = next_step.skills(seen)
    got, why = next_step.checks(seen, t[kc].follow, t)
    assert got == [] and why == "no_new_question" and t[kc].follow is not None
    cards = next_step.on_map(seen)
    assert not any(c["for"] == "check" and c.get("skill") == kc for c in cards)


# ── the same mistake again ────────────────────────────────────────────────────

@pytest.mark.parametrize("policy", ["rule", "agent_memory", "agent"])
def test_the_same_mistake_in_a_later_question_is_met_with_before_and_after(s, monkeypatch, policy):
    """`move-before-link` in an order, then again in another lesson. Group A shows the list before
    and after the line; Group B's planner is told of the earlier one; the ablation, which reads
    this lesson only, is not."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    lesson(s, monkeypatch, "op:insertAtHead:ordering", intra=3)
    lines = _inst(s).private_grading["question"]["pseudocode"]
    at = [next(i for i, ln in enumerate(lines) if ln.startswith(w)) for w in ("newNode =", "head =", "newNode.next =")]
    move(s, "submit", order(s, at))
    to_result(s)
    agree(s, op="insertAtTail")                                                  # leaves that lesson
    monkeypatch.undo()
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    _again(s, monkeypatch)
    first_question(monkeypatch, "op:insertAtHead:ordering", intra=3, seed=11, every=True)
    agree(s, op="insertAtHead")
    move(s, "start")
    if policy == "agent_memory":                                                 # it reads the open skill, and begins with practice on it
        assert on_screen(s)[:2] == ("op:removeAtHead:fill_blank", "practice")
        move(s, "skip")
        move(s, "next") if s.view["screen"] == "result" else None
    assert on_screen(s)[0] == "op:insertAtHead:ordering"                         # else the unit's own question: no check unannounced
    lines = _inst(s).private_grading["question"]["pseudocode"]
    at = [next(i for i, ln in enumerate(lines) if ln.startswith(w)) for w in ("newNode =", "head =", "newNode.next =")]
    n = len(s.fake.calls)
    move(s, "submit", order(s, at))
    if policy == "rule":
        t = s.view["teacher_turn"]
        assert t["title"] == "This happened before" and "Before" in t["text"], t
        assert s.fake.calls[n:] == []
        move(s, "submit", order(s, at))
        assert s.view["teacher_turn"]["title"] != "This happened before"         # said once, then something else
    else:
        inp = [c["input"] for c in s.fake.calls[n:] if c["input"]["kind"] == "lesson"][-1]
        assert inp["run"]["lost_chain"]["still_in_memory_but_out_of_reach"]
        assert bool(inp["this_question"].get("same_mistake_in_an_earlier_question")) is (policy == "agent_memory")


def _again(s, monkeypatch):
    """monkeypatch.undo() took the fake model away with the rest."""
    from app.services.teaching import decisions, planner
    from test_teaching_planner import NoClose
    planner.reset()
    monkeypatch.setattr(settings, "study_enabled", False)
    monkeypatch.setattr(settings, "adaptive_lab_pilot", False)
    monkeypatch.setattr(settings, "tutor_agent_model", "on")
    monkeypatch.setattr(decisions, "open_session", lambda: NoClose(s.db))
    monkeypatch.setattr(decisions, "make_client", lambda: s.fake)


def test_a_check_gives_no_answer_away_and_ends_after_one_try(s, monkeypatch):
    lesson(s, monkeypatch, "op:removeAtHead:fill_blank")
    helped(s)
    if "stay" in s.view["actions"]:
        move(s, "stay")
    move(s, "next")
    inst = _inst(s)
    assert inst.purpose == "challenge"
    code, body = move(s, "help", expect=(422, 409))
    assert "not available" in body["detail"]
    miss(s)
    assert s.view["screen"] == "result"
    said = json.dumps([s.view["teacher_turn"], s.view.get("advice")])
    assert pathway.told and "KC0" not in said



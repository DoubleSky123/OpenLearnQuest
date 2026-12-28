"""When one exercise shows a whole operation on one's own (assessment.py, asm4; TA6.6).

A whole exercise says so only when every step of it is independent evidence in that very exercise.
Pure, on made-up facts: every operation, every kind of whole question and every step of it; help and
explanations a day ago and longer; a reading confirmed late; questions taken out. Through the real
routes for both groups: the walk that led to the fix, and a learner whose record was judged by the
version before it."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.teaching import LearnerProfile, LearningEvidence, MasteryAssessment, TeachingInstance
from app.services import curriculum
from app.services.teaching import assessment as A
from app.services.teaching import catalog, next_step, pathway, projection

from follow_walk import follow, open_map, press, standing
from path_walk import agree, go, on_screen, place, right, rows, the_map, walk
from teaching_streams import Stream
from test_teaching_assessment import judge, whole_fill
from test_teaching_events import _inst, agent  # noqa: F401  (fixture)
from test_teaching_planner import move, tutor  # noqa: F401  (fixture)
from test_teaching_progress_walk import hours, profile, s  # noqa: F401  (fixture)

OPS = curriculum.ALL_UNIT_OPS
QUESTIONS = {op: [(f["item"], f["target"]) for f, parts in next_step.shows(op) if next_step.WHOLE in parts] for op in OPS}
SKILLS = {op: sorted({kc for _, _, kc in A.op_steps(op)}) for op in OPS}
CASES = [(op, item) for op in OPS for item in ("fill", *(i for i, _ in QUESTIONS[op]))]


def answer_whole(s: Stream, op: str, item: str, outcome="correct") -> str:
    """The whole operation in one exercise: every line blanked, or a question on the whole program."""
    if item == "fill":
        return whole_fill(s, op, outcome)
    target = dict(QUESTIONS[op])[item]
    inst = s.issue(item, [target])
    s.answer(inst, item, target, outcome)
    s.close(inst, "independent" if outcome == "correct" else "missed")
    return inst


def read(s: Stream, *skills, seq=None, at=None) -> dict:
    """The profile explained these skills. `seq`, `at`: when the page was made, if that was earlier."""
    return s.add("profile_shown", {"as_of_seq": len(s.events) if seq is None else seq, "issued_at": at or s.t.isoformat(),
                                   "receipt": f"r{len(s.events)}", "skills": list(skills)})


def step_with_help(s: Stream, op: str, line: int = 0) -> str:
    """One step of the operation, right with a hint, in a question of its own."""
    item, target = f"op:{op}:fill_blank", f"line{line}"
    inst = s.issue(item, [target])
    h = s.help(inst, target, item_key=item, covers=[target], step=line)
    s.answer(inst, item, target, step=line, helps=[h])
    s.close(inst, "assisted")
    return inst


def whole(s: Stream, op: str, **kw) -> str | None:
    j = judge(s, f"op:{op}", **kw)
    assert (j["coverage"]["end_to_end"] is None) == ("end_to_end" in j["codes"])
    return j["coverage"]["end_to_end"]


def wait_days(s: Stream, days: float):
    s.wait(24 * days)


# ── every operation, every kind of whole question ─────────────────────────────

def test_every_operation_has_whole_questions_left_after_one_did_not_count():
    assert all(len(QUESTIONS[op]) >= 3 for op in OPS), QUESTIONS


@pytest.mark.parametrize("op, item", CASES)
def test_a_whole_exercise_done_on_ones_own_still_counts(op, item):
    s = Stream()
    inst = answer_whole(s, op, item)
    kept = {x["id"]: x["instance"] for x in A.replay(s.events).led["rows"]}
    got = whole(s, op)
    assert got == f"instance:{inst}" if item == "fill" else kept[got] == inst


@pytest.mark.parametrize("op, item", CASES)
def test_no_step_of_it_may_have_been_explained_the_day_before(op, item):
    for kc in SKILLS[op]:
        s = Stream()
        read(s, kc)
        answer_whole(s, op, item)
        assert whole(s, op) is None, (op, item, kc)
        wait_days(s, 1.1)
        assert whole(s, op, at=s.t.isoformat()) is None, "it does not become one with time"
        other = next(i for _, i in CASES if _ == op and i != item)
        answer_whole(s, op, other)
        assert whole(s, op), (op, item, kc, "the next whole exercise on one's own counts")


@pytest.mark.parametrize("op, item", CASES)
def test_no_step_of_it_may_have_been_helped_with_the_day_before(op, item):
    for line, fam, _ in A.op_steps(op):
        s = Stream()
        step_with_help(s, op, line)
        answer_whole(s, op, item)
        assert whole(s, op) is None, (op, item, fam)
        s = Stream()
        step_with_help(s, op, line)
        wait_days(s, 1.1)
        answer_whole(s, op, item)
        if item == "fill":                                     # its lines were on screen in that question, so they are not new
            assert whole(s, op) is None, (op, fam)
        else:
            assert whole(s, op), (op, item, fam, "a day later it is one's own again")


@pytest.mark.parametrize("wait, counts", [(0, False), (1.1, True)])
def test_help_on_the_same_step_in_another_operation_counts_for_a_day(wait, counts):
    s = Stream()
    step_with_help(s, "insertAtTail", 2)                       # making the new node is one piece of code in both
    wait_days(s, wait)
    whole_fill(s, "insertAtHead")
    assert bool(whole(s, "insertAtHead")) is counts


@pytest.mark.parametrize("op", OPS)
def test_an_explanation_of_something_else_changes_nothing(op):
    for item, target in (("fill", None), *QUESTIONS[op]):
        scored = catalog.target_map(item, target).kc if target else None
        s = Stream()
        read(s, *sorted({"KC01", "KC02", *(k for o in OPS for k in SKILLS[o])} - {*SKILLS[op], scored}))
        answer_whole(s, op, item)
        assert whole(s, op), (op, item)


# ── a fill-in, line by line ───────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [dict(outcome="wrong"), dict(prior=1), dict(attempt=2), dict(outcome="unsure")])
def test_one_line_that_is_not_ones_own_is_enough(bad):
    """The closing fact alone never says it: here it claims `independent` whatever the lines were."""
    s, item = Stream(), "op:removeAtHead:fill_blank"
    inst = s.issue(item, ["line0", "line1", "line2"])
    for i in range(3):
        s.answer(inst, item, f"line{i}", step=i, **(bad if i == 1 else {}))
    s.close(inst, "independent")
    assert whole(s, "removeAtHead") is None
    assert {x["target"] for x in A.replay(s.events).led["rows"] if x["outcome"] == "+"} == {"line0", "line2"}


def test_lines_of_two_exercises_do_not_add_up_to_a_whole_one():
    s, item = Stream(), "op:removeAtHead:fill_blank"
    for lines in ((0, 1), (2,)):
        inst = s.issue(item, [f"line{i}" for i in lines])
        for i in lines:
            s.answer(inst, item, f"line{i}", step=i)
        s.close(inst)
    assert len([x for x in A.replay(s.events).led["rows"] if x["outcome"] == "+"]) == 2      # the third was on screen in the first
    assert whole(s, "removeAtHead") is None


def test_what_the_other_steps_showed_is_kept():
    """Only the whole is not shown. The two lines about the head pointer are evidence as before."""
    def of(told):
        s = Stream()
        if told:
            read(s, "KC07")
        whole_fill(s, "removeAtHead")
        return s, A.replay(s.events)
    (_, plain), (s, told) = of(False), of(True)
    ids = {(x["target"], x["outcome"], x["counted"]) for x in told.led["rows"]}
    assert ids == {(x["target"], x["outcome"], x["counted"]) for x in plain.led["rows"] if x["target"] != "line0"}
    j = judge(s, "op:removeAtHead")
    assert {"code": "steps", "lines": [0]} in j["missing"] and len(j["accepted_ids"]) == 2
    assert told.prior["KC09"]["result"] == plain.prior["KC09"]["result"]


def test_a_question_on_the_whole_program_keeps_its_own_skill():
    s = Stream()
    read(s, "KC04")                                            # a step of it; the question itself is scored on another skill
    inst = answer_whole(s, "insertAtHead", "op:insertAtHead:ordering")
    rows_ = [x for x in A.replay(s.events).led["rows"] if x["instance"] == inst]
    assert len(rows_) == 1 and rows_[0]["counted"] and judge(s, rows_[0]["kc"])["result"] == "provisional"
    assert whole(s, "insertAtHead") is None


# ── what came before it, and what comes after ─────────────────────────────────

def test_one_that_does_not_count_neither_replaces_nor_repairs_anything():
    s = Stream()
    first = answer_whole(s, "removeAtHead", "op:removeAtHead:ordering")
    read(s, "KC09")
    answer_whole(s, "removeAtHead", "ck:R3")
    got = whole(s, "removeAtHead")
    assert {x["id"]: x["instance"] for x in A.replay(s.events).led["rows"]}[got] == first, "the earlier success stands"
    s = Stream()
    answer_whole(s, "removeAtHead", "op:removeAtHead:ordering", "wrong")
    read(s, "KC09")
    answer_whole(s, "removeAtHead", "ck:R3")
    assert whole(s, "removeAtHead") is None, "a miss is not taken back by it"
    wait_days(s, 1.1)
    answer_whole(s, "removeAtHead", "ck:R6")
    assert whole(s, "removeAtHead")


def test_a_miss_on_the_whole_still_takes_back_an_earlier_success():
    """Only a right answer has to be one's own in every step. A wrong one is a miss as it always was."""
    s = Stream()
    answer_whole(s, "insertAtHead", "op:insertAtHead:ordering")
    read(s, "KC04")                                            # a step of it, not the skill the question is scored on
    answer_whole(s, "insertAtHead", "ck:H1", "wrong")
    assert whole(s, "insertAtHead") is None


def test_a_reading_that_is_confirmed_late_is_read_where_it_happened():
    s = Stream()
    at, seq = s.t.isoformat(), len(s.events)
    answer_whole(s, "insertAtHead", "op:insertAtHead:ordering")
    assert whole(s, "insertAtHead")
    read(s, "KC04", seq=seq, at=at)                            # its own skill is another one: only a step of it was explained
    assert whole(s, "insertAtHead") is None
    late = Stream()
    answer_whole(late, "insertAtHead", "op:insertAtHead:ordering")
    read(late, "KC04")                                         # read after it: nothing changes
    assert whole(late, "insertAtHead")


@pytest.mark.parametrize("item", ["fill", "op:removeAtHead:ordering"])
def test_a_withdrawn_whole_exercise_is_gone_and_a_withdrawn_miss_gives_nothing_back(item):
    s = Stream()
    inst = answer_whole(s, "removeAtHead", item)
    s.add("evidence_invalidated", {"instance_ids": [inst], "reason": "two right answers"})
    assert whole(s, "removeAtHead") is None
    s = Stream()
    read(s, "KC07")
    answer_whole(s, "removeAtHead", item)
    missed = s.item("op:insertAtHead:fill_blank", "line0", "wrong", step=0)
    s.add("evidence_invalidated", {"instance_ids": [missed], "reason": "two right answers"})
    assert whole(s, "removeAtHead") is None, "reading everything again does not bring it back"


def test_one_fact_at_a_time_and_all_of_them_again_give_the_same(op="removeAtHead"):
    s = Stream()
    step_with_help(s, op)
    answer_whole(s, op, "ck:R3")
    wait_days(s, 1.1)
    read(s, "KC09")
    answer_whole(s, op, "op:removeAtHead:ordering")
    wait_days(s, 1.1)
    answer_whole(s, op, "ck:R6")
    step = A.Replay()
    for e in s.events:
        step.feed(json.loads(json.dumps(e)))
    state, out = projection.fold(s.events)
    led, by = A.ledger_empty(), {}
    for r in out:
        by.setdefault(r["event_id"], []).append(r)
    for e in s.events:
        A.ledger_add(led, e, by.get(e["id"], []))
    assert led == step.led == json.loads(json.dumps(led)) and state["told"] == step.pstate["told"]
    assert whole(s, op)


# ── what is asked next ────────────────────────────────────────────────────────

def test_a_check_of_the_whole_waits_until_it_can_count(s):
    begin(s)
    agree(s, op="insertAtHead")
    follow(s, lambda s: standing(s, ["removeAtHead"])["removeAtHead"][0], most=25)
    from app.services.teaching import next_record
    from dataclasses import replace
    rec = next_record.read(s.db, s.current["user"].id, "singly", s.view.get("scope") or "agent_practice")
    op = "removeAtHead"
    ids = {x["family"]: x for x, _ in next_step.shows(op)}
    whole_only = {"result": "provisional", "missing": [{"code": "end_to_end"}], "codes": ["end_to_end"]}
    rec = replace(rec, judged={**rec.judged, f"op:{op}": whole_only}, told={}, taught={},
                  seen=rec.seen - {e for f, p in next_step.shows(op) if next_step.WHOLE in p for e in f["exposures"]})
    card, _ = next_step.finishing(rec, op)
    assert card and A.wholes()[card["family"]] == op and ids
    for fresh in (replace(rec, told={"KC09": rec.at}), replace(rec, taught={"remove.free_saved": rec.at})):
        assert next_step.finishing(fresh, op) == (None, "wait")
        assert next_step.wasted(fresh, op, {"family": card["family"]})
    # only what is still to be shown is kept back: a smallest list asked on the whole program is not
    edge = {"result": "provisional", "missing": [{"code": "boundary", "case": c["id"]} for c in A.rubric()["operations"][op]["boundary_cases"]]}
    assert next_step.finishing(replace(rec, judged={f"op:{op}": edge}, told={"KC04": rec.at}), op)[0]


def test_a_whole_check_prepared_ahead_is_dropped_when_a_step_was_explained_since(monkeypatch):
    f = next(f for f, p in next_step.shows("insertAtHead") if f["item"] == "ck:H1")
    seen = {"told": {}, "judged": {"op:insertAtHead": {"missing": [{"code": "end_to_end"}]}}}
    from datetime import datetime
    from types import SimpleNamespace
    now = datetime(2026, 12, 27, 12)

    def rec(**more):
        return SimpleNamespace(at=now, seen=frozenset(), taught={}, **{**seen, **more})
    card = next_step.card("check", f["unit"], ["not_checked"], item=f["item"], target=f["target"], skill=f["skill"], intra=2,
                          op="insertAtHead", exact=True)
    run = SimpleNamespace(user_id="u", module_id="singly", scope="x")
    for record, may in ((rec(), True), (rec(told={"KC04": now - timedelta(hours=2)}), False), (rec(told={"KC04": now - timedelta(hours=25)}), True)):
        monkeypatch.setattr(pathway.next_record, "read", lambda *a, record=record, **k: record)
        assert pathway.still(None, run, card) is may


# ── both groups, through the real routes ──────────────────────────────────────

def begin(s, read_profile=True):
    place(s)
    walk(s, {"P01": "wrong", "D4": "wrong"})
    if read_profile:
        page = profile(s)
        r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": "confirm-page-1", "receipt": page["receipt"]})
        assert r.status_code == 200 and r.json()["recorded"]


def whole_remove(s) -> str:
    """Insert at Head, then Remove at Head with every line blanked, all right."""
    agree(s, op="insertAtHead")
    if s.view["screen"] == "welcome":
        move(s, "start")
    right(s)
    press(s)
    inst = _inst(s)
    assert on_screen(s)[0] == "op:removeAtHead:fill_blank" and set(inst.private_grading["targets"]) == {"line0", "line1", "line2"}
    right(s)
    return inst.id


def now(s):
    s.db.expire_all()
    return A.current(s.db, s.current["user"].id)


def its_profile(s) -> LearnerProfile:
    s.db.expire_all()
    return s.db.execute(select(LearnerProfile).where(LearnerProfile.user_id == s.current["user"].id)).scalar_one()


def agrees(s):
    """What is stored is what the facts give."""
    out = A.check(s.db, its_profile(s))
    assert out["version_current"] and out["state_equal"] and out["records_equal"], {k: str(v)[:300] for k, v in out.items()}


def exercise_of(s, evidence: str) -> str:
    return evidence.split(":", 1)[1] if evidence.startswith("instance:") else s.db.get(LearningEvidence, evidence).instance_id


def finish_unit_1(s):
    """The rest of Unit 1, all right, within the same day."""
    def on(s, n, item, purpose):
        hours(s, 0.2)
        right(s)
    front = ("insertAtHead", "removeAtHead", "insertIntoEmpty")
    follow(s, lambda s: all(d for d, _ in standing(s, front).values()), most=30, answer=on, finish=True)


def until_checked(s, op="removeAtHead", most=8, opened=lambda: None):
    """A question a day, from the map: the quick check of the finished unit, or what Mira suggests first.
    `opened`: called with each one on screen."""
    asked = []
    for _ in range(most):
        if standing(s, [op])[op] == (True, "verified"):
            return asked
        hours(s, 26)
        page = open_map(s)
        moves = (next(u for u in page["units"] if u["id"] == "front").get("choices") or {}).get("moves") or ()
        go(s, next((m for m in moves if m.get("choice") == "quick_check"), page["mira"]["moves"][0]))
        if s.view["screen"] == "welcome":
            move(s, "start")
        asked.append(on_screen(s)[0])
        opened()
        right(s)
    raise AssertionError((asked, now(s)["judgements"][f"op:{op}"]["missing"]))


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
@pytest.mark.parametrize("read_profile", [False, True])
def test_the_operation_is_checked_by_a_whole_exercise_of_ones_own(s, monkeypatch, policy, read_profile):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    begin(s, read_profile)
    inst = whole_remove(s)
    j = now(s)["judgements"]["op:removeAtHead"]
    assert (j["coverage"]["end_to_end"] == f"instance:{inst}") is (not read_profile), j["coverage"]
    agrees(s)
    finish_unit_1(s)                                           # its ordering question too, on the day of the explanation
    j = now(s)["judgements"]["op:removeAtHead"]
    assert (j["coverage"]["end_to_end"] is None) is read_profile and standing(s, ["removeAtHead"])["removeAtHead"][0], "done, and not checked"
    until_checked(s)
    j = now(s)["judgements"]["op:removeAtHead"]
    assert j["result"] == "verified", "a success of one's own is still Checked"
    if read_profile:
        whole_one = exercise_of(s, j["coverage"]["end_to_end"])
        assert s.db.get(TeachingInstance, whole_one).item_key in ("ck:R3", "ck:R6"), "a new one, asked when it could count"
    agrees(s)
    if policy == "rule":
        assert not s.fake.calls and not [r for r in rows(s) if r.executor == "agent"], "Group A never asks a model"


# ── a record judged by the version before ─────────────────────────────────────

def as_before(m):
    """asm3: a fill-in with every line blanked counted by its closing word alone, and any right answer on the whole program."""
    add, issued = A.ledger_add, {}

    def ledger_add(led, e, given, version=A.RUBRIC_VERSION):
        p, iid = e["payload"] or {}, e.get("instance_id")
        if e["kind"] == "item_issued":
            issued[iid] = p
        n = len(led["e2e"])
        add(led, e, given, version)
        led.pop("helped", None) if e["kind"] == "item_closed" else None
        led.setdefault("helped", {})
        key = (issued.get(iid) or {}).get("item_key") or ""
        if e["kind"] == "item_closed" and p.get("how") == "independent" and key.endswith(":fill_blank") and len(led["e2e"]) == n:
            op = key.split(":")[1]
            if len(issued[iid].get("target_keys") or {}) == len(A.TEMPLATES[op]["pseudocode"]):
                led["e2e"].append({"instance": iid, "op": op, "seq": e["seq"], "at": e["occurred_at"]})
    m.setattr(A, "VERSION", "asm3")
    m.setattr(A, "ledger_add", ledger_add)
    m.setattr(A, "_whole", lambda *a: True)


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_learner_judged_before_is_judged_again_and_loses_nothing_else(s, monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    op, subject = "removeAtHead", "op:removeAtHead"

    with monkeypatch.context() as before:
        as_before(before)
        begin(s)
        inst = whole_remove(s)
        finish_unit_1(s)
        until_checked(s)
        old = now(s)
        assert old["judgements"][subject]["coverage"]["end_to_end"] == f"instance:{inst}", "wrongly: this is the defect"
        assert [m["scope"] for m in s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()["milestones"]].count(subject) == 1
        done = standing(s)
        facts = its_profile(s).last_seq
    was = {k: v for k, v in its_profile(s).assessment_state.items() if k != "ledger"}
    assert was["version"].startswith("asm3/")

    # at once, before anything new is written: every page reads the record as it is read now
    new = now(s)
    j = new["judgements"][subject]
    assert j["result"] == "provisional" and j["codes"] == ["end_to_end"], "never checked, so not `check again` either"
    assert {k: (x["result"], x["codes"]) for k, x in new["judgements"].items() if k.startswith("KC")} == \
        {k: (x["result"], x["codes"]) for k, x in old["judgements"].items() if k.startswith("KC")}, "every skill stands as it did"
    assert {k: v[0] for k, v in standing(s).items()} == {k: v[0] for k, v in done.items()} and standing(s)[op][0], "done is done"
    view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    assert subject not in [m["scope"] for m in view["milestones"]], "a page does not announce what no longer holds"
    page = next(x for x in s.client.get("/api/teaching/me/progress").json()["operations"] if x["id"] == subject)
    assert page["checked_on"] is None and page["status"] == "provisional" and page["still_needed"]
    assert its_profile(s).last_seq == facts, "reading writes nothing"
    the_map(s), profile(s)

    # the next request stores it, and the way to Checked is open
    def opened():
        assert its_profile(s).assessment_state["version"].startswith("asm4/")
        agrees(s)
    assert until_checked(s, opened=opened)[-1] in ("ck:R3", "ck:R6")
    assert all(standing(s)[k][0] for k, v in done.items() if v[0])
    j = now(s)["judgements"][subject]
    assert j["result"] == "verified" and exercise_of(s, j["coverage"]["end_to_end"]) != inst
    agrees(s)
    kept = s.db.execute(select(MasteryAssessment.validator_version, MasteryAssessment.result)
                        .where(MasteryAssessment.kc_id == subject).order_by(MasteryAssessment.recorded_seq)).all()
    assert ("asm3", "verified") in [tuple(x) for x in kept] and tuple(kept[-1]) == ("asm4", "verified"), "what was recorded stays on record"


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_a_learner_who_was_rightly_checked_before_keeps_all_of_it(s, monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    subject = "op:removeAtHead"

    def pages():
        view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
        page = next(x for x in s.client.get("/api/teaching/me/progress").json()["operations"] if x["id"] == subject)
        return page, [m["event_id"] for m in view["milestones"]]
    with monkeypatch.context() as before:
        as_before(before)
        begin(s, read_profile=False)
        whole_remove(s)
        finish_unit_1(s)
        until_checked(s)
        old, seen, done = now(s), pages(), standing(s)
        facts = its_profile(s).last_seq
    assert old["judgements"][subject]["result"] == "verified" and seen[0]["checked_on"] and seen[1]
    new = now(s)

    def said(x):
        return {k: {a: b for a, b in j.items() if a != "at"} for k, j in x["judgements"].items()}
    assert said(new) == said(old), "every judgement, what it rests on and since when"
    assert pages() == seen and standing(s) == done and its_profile(s).last_seq == facts
    press(s)
    if s.view["screen"] == "task":
        right(s)
    assert its_profile(s).assessment_state["version"].startswith("asm4/") and now(s)["judgements"][subject]["result"] == "verified"
    agrees(s)
    again = s.db.execute(select(MasteryAssessment.validator_version).where(MasteryAssessment.kc_id == subject, MasteryAssessment.result == "verified")).scalars().all()
    assert again == ["asm3"], "nothing is announced a second time"

"""Tutor Agent TA4: when the server may say a skill, an operation or the basic
scope is verified (assessment.py, rubric.v1.json; doc 06).

Pure, on hand-made fact streams: the doc's worked example E1-E9 step by step, and
the cases that must NOT verify (three right answers in one family, only after
hints, a skill the bank cannot cover, coverage that aged out, counters from one
operation only), help timing, an unrelated failure, a corrected item, the samples
agreeing with the projection's, operations and the scope, the calibration sweep.
End to end on SQLite: every request judges and records only what changed, the
record equals a replay, a resume past the window records the expiry, the
student's progress view hides the internals, a challenge plans unseen items,
`assess` refuses forged ids and reads the whole history, a correction through the
tool path, and every verified conclusion traces back to real independent items.
"""
import copy
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).parent))

from teaching_streams import Stream  # noqa: E402
from test_teaching_events import _script, agent, answer, solve  # noqa: E402,F401

from app.config import settings  # noqa: E402
from app.models.teaching import LearnerProfile, MasteryAssessment, TeachingEvent, TeachingInstance  # noqa: E402
from app.services import misconceptions as mc  # noqa: E402
from app.services.teaching import assessment as A  # noqa: E402
from app.services.teaching import events as ev  # noqa: E402
from app.services.teaching import projection  # noqa: E402
from app.services.teaching import orchestrator as orch  # noqa: E402

M = "move-pointer-not-link"
TAIL, UNLINK, UNLINK2 = "lab:tail", "lab:unlink", "lab:unlink2"
FB_MID, FILL_RTAIL, FILL_MID = "op:insertAtPosition:find_bug", "op:removeAtTail:fill_blank", "op:insertAtPosition:fill_blank"


def judge(s: Stream, subject: str = "KC03", at: str | None = None, **kw) -> dict:
    rp = A.replay(s.events)
    seq = s.events[-1]["seq"] if s.events else 0
    when = at or (s.events[-1]["occurred_at"] if s.events else s.t.isoformat())
    return A.judge_all(when, seq, rp.pstate, rp.led, rp.prior, **kw)[subject]


def later(s: Stream, days: float) -> str:
    return (datetime.fromisoformat(s.events[-1]["occurred_at"]) + timedelta(days=days)).isoformat()


# ── the worked example (doc 6.4) ───────────────────────────────────────────────

def e1(s):
    tail = s.issue(TAIL, ["pick"])
    s.answer(tail, TAIL, "pick", "wrong", avail=[M], cands=[M], choice="curr")
    return tail


def e2_e4(s, tail):
    q1 = s.issue("lab:Q1", ["pick"], purpose="probe", member=True)
    s.answer(q1, "lab:Q1", "pick", "correct", kind="probe_answered", purpose="probe")
    s.close(q1, "recorded")
    q2 = s.issue("lab:Q2", ["pick"], purpose="probe", member=True)
    s.answer(q2, "lab:Q2", "pick", "wrong", kind="probe_answered", purpose="probe")
    s.close(q2, "recorded")
    h = s.help(tail, "pick", item_key=TAIL, covers=["pick"], ref="lab:moveDemo", kind="demo")
    s.shown(tail, h["help_id"])
    s.answer(tail, TAIL, "pick", "correct", attempt=2, helps=[h], avail=[M])
    s.close(tail, "assisted")


def e5(s):
    s.session("tr_day2", hours=20)
    return s.item(UNLINK, "pick", "correct", purpose="transfer")


def e6(s, fix_avail=(M,)):
    fb = s.issue(FB_MID, ["line", "fix"], variant="bug1-s1")
    s.answer(fb, FB_MID, "line", "correct", step=4, variant="bug1-s1")
    s.answer(fb, FB_MID, "fix", "correct", step=4, variant="bug1-s1", avail=list(fix_avail))
    s.close(fb)
    return fb


def e7(s):
    fill = s.issue(FILL_RTAIL, ["line3"])
    s.answer(fill, FILL_RTAIL, "line3", "correct", step=3, avail=[M])
    s.close(fill)
    return fill


def verified_student(user="u1") -> Stream:
    s = Stream(user)
    tail = e1(s)
    e2_e4(s, tail)
    e5(s)
    e6(s)
    e7(s)
    return s


def test_the_worked_example_step_by_step():
    s = Stream()
    tail = e1(s)
    j = judge(s)
    assert j["result"] == "learning" and not j["accepted_ids"]
    assert {"need_families", "need_targeted_counterevidence", "need_after_failure"} <= set(j["codes"])
    e2_e4(s, tail)                                   # two predictions and an assisted retry: still no evidence
    j = judge(s)
    assert j["result"] == "learning" and not j["accepted_ids"]
    e5(s)                                            # a transfer, on a diagram: one family, no counter
    j = judge(s)
    assert j["result"] == "provisional" and j["coverage"]["families"] == ["link.cut_edge"]
    assert {"need_families", "need_facets", "need_targeted_counterevidence", "need_after_failure"} == set(j["codes"])
    e6(s)                                            # a new family and facet, and one targeted counter
    j = judge(s)
    assert j["result"] == "provisional" and len(j["coverage"]["families"]) == 2
    counter = next(m for m in j["missing"] if m["code"] == "need_targeted_counterevidence")
    assert counter["have"] == 1 and counter["by"] == "operations" and counter["got"] == ["insertAtPosition"]
    e7(s)                                            # a third family, a second operation's counter
    j = judge(s)
    assert j["result"] == "verified" and j["missing"] == []
    assert sorted(j["coverage"]["facets"]) == ["construct", "debug", "modify"]
    assert j["retention"]["status"] == "not_due"
    s.session("tr_day9", hours=24 * 8)               # E8: a week later, the reserved parallel
    s.item(UNLINK2, "pick", "correct", purpose="assessment")
    j = judge(s)
    assert j["result"] == "verified" and j["retention"]["status"] == "retained"
    assert j["retention"]["retained_at"] == s.events[-2]["occurred_at"]
    f2 = s.issue(FILL_MID, ["line4"])                # E9: the same mistake, on an item not seen before
    s.answer(f2, FILL_MID, "line4", "wrong", step=4, avail=[M], cands=[M], choice="curr")
    s.close(f2, "missed")
    j = judge(s)
    assert j["result"] == "needs_check"
    assert {"need_after_failure", "need_targeted_counterevidence"} <= set(j["codes"])
    history = [(c["previous"], c["judgement"]["result"]) for c in A.replay(s.events).changes if c["subject"] == "KC03"]
    assert ("provisional", "verified") in history and history[-1] == ("verified", "needs_check")


def test_the_baseline_estimate_is_not_the_verdict():
    """E7's descriptive estimate (1+3)/(2+4) includes the early error; verified is
    decided by coverage and counter-evidence, not by that number (doc 6.4)."""
    st, _ = projection.fold(verified_student().events)
    kc = st["kcs"]["KC03"]
    assert (kc["alpha"], kc["beta"]) == (4, 2)


# ── what must not verify ───────────────────────────────────────────────────────

def test_three_right_answers_in_one_family_are_one_family():
    s = Stream()
    s.item(TAIL, "pick", "correct", avail=[M])
    s.wait(25)
    fill = s.issue("op:insertAtTail:fill_blank", ["line3"])
    s.answer(fill, "op:insertAtTail:fill_blank", "line3", "correct", step=3, avail=[M])
    s.close(fill)
    s.wait(25)
    fb = s.issue("op:insertAtTail:find_bug", ["fix"], variant="bug0-s1")
    s.answer(fb, "op:insertAtTail:find_bug", "fix", "correct", step=3, variant="bug0-s1")
    s.close(fb)
    j = judge(s)
    assert j["coverage"]["families"] == ["append.final_assignment"]
    assert j["result"] == "provisional" and "need_families" in j["codes"]


def test_only_after_hints_is_never_verified():
    s = Stream()
    for key, target, step in ((UNLINK, "pick", None), (FB_MID, "fix", 4), (FILL_RTAIL, "line3", 3)):
        inst = s.issue(key, [target], variant="bug1-s1")
        h = s.help(inst, target, item_key=key, covers=[target], step=step)
        s.answer(inst, key, target, "correct", helps=[h], step=step, variant="bug1-s1")
        s.close(inst, "assisted")
    j = judge(s)
    assert j["result"] == "learning" and j["accepted_ids"] == []


def test_help_after_an_answer_does_not_change_it_and_declined_help_is_not_help():
    s = Stream()
    inst = s.issue(UNLINK, ["pick"], purpose="transfer")
    s.answer(inst, UNLINK, "pick", "correct", purpose="transfer")
    s.help(inst, "pick", item_key=UNLINK, covers=["pick"])          # came after: the answer stays independent
    s.close(inst)
    fb = s.issue(FB_MID, ["line", "fix"], variant="bug1-s1")
    d = s.decline(fb, "line")
    s.answer(fb, FB_MID, "line", "correct", step=4, variant="bug1-s1",
             helps=[{"declined": True, "kind": "hint", "target": "line", "seq": d["seq"]}])
    s.close(fb)
    j = judge(s)
    assert j["coverage"]["families"] == ["link.cut_edge", "link.insert_middle.find"]


def test_an_unrelated_skills_failure_changes_nothing():
    s = verified_student()
    before = judge(s)
    inst = s.issue("op:removeAtTail:fill_blank", ["line0"])
    s.answer(inst, "op:removeAtTail:fill_blank", "line0", "wrong", step=0)   # KC05: where the walk starts
    s.close(inst, "missed")
    after = judge(s)
    assert after["result"] == before["result"] == "verified"
    assert after["accepted_ids"] == before["accepted_ids"] and after["missing"] == []
    assert judge(s, "KC05")["result"] == "learning"


@pytest.mark.parametrize("kc", ["KC01", "KC02", "KC04"])
def test_a_skill_the_bank_cannot_cover_is_insufficient_bank(kc):
    """The first rubric reads no check bank: these three could never be verified, whatever a learner did."""
    s = Stream()
    for e in [e for e in A.bank("v1") if e["kc"] == kc and not e["reserved"]]:
        inst = s.issue(e["item_key"], [e["target"]], variant="bug0-s1")
        s.answer(inst, e["item_key"], e["target"], "correct", step=e["step"])
        s.close(inst)
        s.wait(25)
    j = judge(s, kc, version="v1")
    assert j["result"] != "verified"
    assert "insufficient_bank" in j["codes"]
    assert "request_review" in j["next_allowed"]


def test_counters_from_one_operation_are_not_enough():
    s = Stream()
    tail = e1(s)
    e2_e4(s, tail)
    e5(s)
    e6(s)
    fill = s.issue(FILL_MID, ["line4"])               # a new family, but a counter on the same operation
    s.answer(fill, FILL_MID, "line4", "correct", step=4, avail=[M])
    s.close(fill)
    j = judge(s)
    assert len(j["coverage"]["families"]) == 3
    assert j["result"] == "provisional" and j["codes"] == ["need_targeted_counterevidence"]
    e7(s)
    assert judge(s)["result"] == "verified"


def test_a_misconception_never_shown_needs_nothing():
    s = Stream()
    e5(s)
    e6(s, fix_avail=())
    e7(s)
    j = judge(s)
    assert j["result"] == "verified"
    assert not any(m["code"] == "need_targeted_counterevidence" for m in j["missing"])


def test_coverage_that_ages_out_of_the_window_asks_for_a_recheck():
    s = verified_student()
    assert judge(s, at=later(s, 29))["result"] == "verified"
    j = judge(s, at=later(s, 31))
    assert j["result"] == "needs_check" and j["codes"] == ["recheck_due"]
    assert j["retention"]["status"] == "not_verified"


def test_retention_is_due_a_week_after_the_check_and_after_the_last_teaching():
    s = verified_student()
    j = judge(s, at=later(s, 6.9))
    assert j["retention"]["status"] == "not_due"
    assert judge(s, at=later(s, 7.1))["retention"]["status"] == "due"
    s.wait(24 * 3)
    inst = s.issue("op:insertAtTail:fill_blank", ["line3"])          # taught again on the skill
    h = s.help(inst, "line3", item_key="op:insertAtTail:fill_blank", covers=["line3"], step=3)
    s.answer(inst, "op:insertAtTail:fill_blank", "line3", "correct", helps=[h], step=3)
    s.close(inst, "assisted")
    j = judge(s, at=later(s, 5))
    assert j["result"] == "verified" and j["retention"]["status"] == "not_due"


# ── corrections, samples, operations, scope ────────────────────────────────────

def test_a_corrected_item_stops_counting_and_a_verified_skill_needs_a_check():
    s = verified_student()
    fill = next(e["instance_id"] for e in reversed(s.events) if e["kind"] == "item_issued")
    s.add("evidence_invalidated", {"instance_ids": [fill], "reason": "two right answers", "by": "teacher"})
    rp = A.replay(s.events)
    j = A.judge_all(s.events[-1]["occurred_at"], s.events[-1]["seq"], rp.pstate, rp.led, rp.prior)["KC03"]
    assert j["result"] == "needs_check" and "need_families" in j["codes"]
    rows = [r for r in rp.rows.values() if r["instance_id"] == fill and r["is_primary"]]
    assert rows and {r["classification"] for r in rows} == {"invalid"}
    assert [c["judgement"]["result"] for c in rp.changes if c["subject"] == "KC03"][-2:] == ["verified", "needs_check"]


def test_the_ledgers_samples_are_the_projections():
    s = verified_student()
    s.wait(30)
    s.item(UNLINK2, "pick", "correct", purpose="assessment")
    inst = s.issue("op:insertAtTail:fill_blank", ["line0", "line1", "line2", "line3"])
    for i, out in enumerate(("correct", "wrong", "correct", "correct")):
        s.answer(inst, "op:insertAtTail:fill_blank", f"line{i}", out, step=i)
    s.close(inst, "corrected")
    rp = A.replay(s.events)
    ix = A._Index(rp.led, rp.pstate, "v1")
    for kc, st in rp.pstate["kcs"].items():
        mine = {f: x["id"] for f, x in A._samples(ix.by_kc.get(kc, [])).items()}
        assert mine == {f: x["evidence"] for f, x in st["samples"].items()}, kc


def whole_fill(s: Stream, op: str, outcome="correct", how="independent"):
    n = len(A.TEMPLATES[op]["pseudocode"])
    key = f"op:{op}:fill_blank"
    inst = s.issue(key, [f"line{i}" for i in range(n)])
    for i in range(n):
        s.answer(inst, key, f"line{i}", outcome, step=i)
    s.close(inst, how)
    return inst


def test_an_operation_needs_every_step_an_end_to_end_success_and_its_boundary_case():
    s = Stream()
    whole_fill(s, "insertAtHead")
    j = judge(s, "op:insertAtHead")
    assert j["result"] == "verified" and j["coverage"]["end_to_end"].startswith("instance:")
    whole_fill(s, "insertAtTail")
    j = judge(s, "op:insertAtTail")
    assert j["result"] == "provisional" and j["codes"] == ["boundary"]
    s.item("lab:oneNode", "pick", "correct")
    assert judge(s, "op:insertAtTail")["result"] == "verified"
    s.wait(25)
    inst = s.issue("op:removeAtTail:fill_blank", ["line0"])     # the same first step, wrong, on its own
    s.answer(inst, "op:removeAtTail:fill_blank", "line0", "wrong", step=0)
    s.close(inst, "missed")
    j = judge(s, "op:insertAtTail")
    assert j["result"] == "needs_check" and j["missing"] == [{"code": "steps", "lines": [0]}]
    assert judge(s, "op:removeAtTail")["result"] == "provisional"


def test_a_boundary_case_is_asked_for_now_that_there_is_a_question_about_it():
    """Rubric v1 named the list with one node and had no question for it: Remove at Head could never be
    checked. Under v2 it is one question away. A judgement made under v1 still reads as it was made."""
    s = Stream()
    whole_fill(s, "removeAtHead")
    assert judge(s, "op:removeAtHead", version="v1")["missing"] == [
        {"code": "insufficient_bank", "what": "boundary", "case": "one_node"}]
    j = judge(s, "op:removeAtHead")
    assert (j["result"], j["missing"]) == ("provisional", [{"code": "boundary", "case": "one_node"}])
    inst = s.issue("ck:R1", ["pick"], purpose="challenge")
    s.answer(inst, "ck:R1", "pick", "correct")
    s.close(inst)
    assert judge(s, "op:removeAtHead")["result"] == "verified"


def under_v1(s, subject):
    """The whole record read and judged by the older rubric."""
    rp, last = A.replay(s.events, "v1"), s.events[-1]
    return A.judge_all(last["occurred_at"], last["seq"], rp.pstate, rp.led, rp.prior, "v1")[subject]


def test_a_later_miss_takes_the_part_back_whatever_kind_of_question_it_was():
    """Rubric v2: a wrong line in a bug hunt was a miss of that step, and v1 looked only at the fix. A
    boundary case goes by its latest answer. v1 judges as it always did."""
    def checked():
        s = Stream()
        whole_fill(s, "removeAtHead")
        s.answer(inst := s.issue("ck:R1", ["pick"], purpose="challenge"), "ck:R1", "pick", "correct", step=2)
        s.close(inst)
        assert judge(s, "op:removeAtHead")["result"] == "verified"
        s.wait(25)
        return s
    s = checked()
    bug = "op:removeAtHead:find_bug"
    s.answer(inst := s.issue(bug, ["line", "fix"], variant="bug2-s1", purpose="challenge"), bug, "line", "wrong", step=1, variant="bug2-s1")
    s.close(inst, "missed")
    j = judge(s, "op:removeAtHead")
    assert j["result"] == "needs_check" and j["missing"] == [{"code": "steps", "lines": [1]}]
    assert "steps" not in under_v1(s, "op:removeAtHead")["codes"]

    s = checked()
    s.answer(inst := s.issue("ck:R7", ["pick"], purpose="challenge"), "ck:R7", "pick", "wrong")
    s.close(inst, "missed")
    assert {"code": "boundary", "case": "one_node"} in judge(s, "op:removeAtHead")["missing"]


def test_the_old_rubric_never_reads_an_answer_to_the_check_bank():
    """A judgement made under v1 has to come out the same when it is made again."""
    s, t = Stream(), Stream()
    for x in (s, t):
        whole_fill(x, "removeAtHead")
    s.answer(inst := s.issue("ck:R1", ["pick"], purpose="challenge"), "ck:R1", "pick", "correct", step=2)
    s.close(inst)
    for subject in ("op:removeAtHead", "KC09", "KC10"):
        a, b = under_v1(s, subject), under_v1(t, subject)
        assert (a["result"], a["missing"], a["accepted_ids"]) == (b["result"], b["missing"], b["accepted_ids"]), subject


def test_the_scope_is_its_skills_and_its_operations():
    s = verified_student()
    j = judge(s, "scope:singly.basics.v1")
    assert j["result"] == "provisional"
    skills = next(m for m in j["missing"] if m["code"] == "skills")["ids"]
    assert "KC03" not in skills and {"KC01", "KC02", "KC04", "KC10"} <= set(skills)
    assert "insufficient_bank" not in j["codes"], "every skill of the scope can be verified"
    first = judge(s, "scope:singly.basics.v1", version="v1")
    assert {"KC01", "KC02", "KC04"} <= set(next(m for m in first["missing"] if m["code"] == "insufficient_bank")["ids"])


def test_a_replay_records_only_changes():
    s = verified_student()
    rp = A.replay(s.events)
    seen = {}
    for c in rp.changes:
        key = (c["judgement"]["result"], tuple(c["judgement"]["codes"]),
               (c["judgement"].get("retention") or {}).get("status"))
        assert seen.get(c["subject"]) != key, c
        seen[c["subject"]] = key


# ── calibration (doc TA4 item 4) ───────────────────────────────────────────────

def test_calibration_counts_false_passes_and_false_blocks_per_threshold():
    mastered = verified_student("m1")
    lucky = Stream("n1")                                    # two families: enough only at 2
    lucky.item(TAIL, "pick", "correct", avail=[M])
    lucky.wait(25)
    lucky.item(UNLINK, "pick", "correct", purpose="transfer")
    recur = verified_student("n2")                          # the mistake came back
    f2 = recur.issue(FILL_MID, ["line4"])
    recur.answer(f2, FILL_MID, "line4", "wrong", step=4, avail=[M], cands=[M])
    recur.close(f2, "missed")
    cases = [{"student": "m1", "kc": "KC03", "truth": True, "events": mastered.events},
             {"student": "n1", "kc": "KC03", "truth": False, "events": lucky.events},
             {"student": "n2", "kc": "KC03", "truth": False, "events": recur.events}]
    out = A.calibrate(cases, {"min_distinct_families": [2, 3]})
    by = {tuple(sorted(r["knobs"].items())): r for r in out["grid"]}
    assert by[(("min_distinct_families", 3),)]["false_pass"] == 0
    assert by[(("min_distinct_families", 3),)]["false_block"] == 0
    assert by[(("min_distinct_families", 2),)]["false_pass"] == 1          # the lucky one passes at 2
    assert {c["split"] for c in out["cases"]} <= {"calibration", "evaluation"}
    assert A.knobs("KC03")["min_distinct_families"] == 3                    # the sweep left the rubric alone


# ── end to end ─────────────────────────────────────────────────────────────────

VERIFY = ({"item": UNLINK}, {"item": FB_MID, "intra": 1, "seed": 0}, {"item": FILL_RTAIL})


def _verify_kc03(agent, monkeypatch):
    _script(monkeypatch, *VERIFY)
    agent.open_run()
    agent.act("start")
    for _ in VERIFY:
        solve(agent)
        agent.act("next")
    assert agent.view["screen"] == "summary"


def _profile(db, user):
    return db.execute(select(LearnerProfile).where(LearnerProfile.user_id == user.id)).scalar_one()


def _recorded(db, user, subject=None):
    q = select(MasteryAssessment).where(MasteryAssessment.user_id == user.id).order_by(MasteryAssessment.recorded_seq)
    if subject:
        q = q.where(MasteryAssessment.kc_id == subject)
    return list(db.execute(q).scalars())


def test_every_request_judges_and_records_only_what_changed(agent, monkeypatch):
    _script(monkeypatch, TAIL)
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False, lab_pick="curr"))
    rows = _recorded(agent.db, agent.alice, "KC03")
    assert [r.result for r in rows] == ["learning"] and rows[0].trigger == "facts"
    fact = agent.db.get(TeachingEvent, rows[0].event_id)
    assert fact.kind == "assessment_recorded" and fact.payload["subject"] == "KC03"
    assert fact.seq == rows[0].recorded_seq and rows[0].as_of_seq < fact.seq
    n = len(_recorded(agent.db, agent.alice))
    agent.act("pause")
    agent.act("resume")
    assert len(_recorded(agent.db, agent.alice)) == n                  # nothing changed: nothing recorded
    p = _profile(agent.db, agent.alice)
    assert p.projected_seq == p.last_seq
    report = A.check(agent.db, p)
    assert report["state_equal"] and report["records_equal"], report


def test_a_verified_skill_lapses_on_a_resume_past_the_window_and_the_record_replays(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    rows = _recorded(agent.db, agent.alice, "KC03")
    assert rows[-1].result == "verified" and rows[-1].trigger == "facts"
    later_now = datetime.utcnow() + timedelta(days=31)
    monkeypatch.setattr(ev, "now", lambda: later_now)
    agent.open_run()                                                   # resume: a clock check
    rows = _recorded(agent.db, agent.alice, "KC03")
    assert rows[-1].result == "needs_check" and rows[-1].trigger == "clock"
    assert rows[-1].supersedes_id == rows[-2].id and rows[-1].missing_requirements[0]["code"] == "recheck_due"
    report = A.check(agent.db, _profile(agent.db, agent.alice))
    assert report["state_equal"] and report["records_equal"], report


@pytest.mark.parametrize("how", ["expiry", "invalidation"])
def test_kc03_checked_then_worth_checking_again_shows_only_the_current_conclusion(agent, monkeypatch, how):
    """TA6.5 section 8's audit case: KC03 is verified and its card is not shown yet; then
    the check lapses (the window passed) or a correction withdraws its evidence. Only
    "worth checking again" may appear, never the old "checked" beside it."""
    _verify_kc03(agent, monkeypatch)
    url = f"/api/teaching/runs/{agent.view['run_id']}"
    assert [m["type"] for m in agent.client.get(url).json()["milestones"] if m["scope"] == "KC03"] == ["verified"]
    if how == "expiry":
        later_now = datetime.utcnow() + timedelta(days=31)
        monkeypatch.setattr(ev, "now", lambda: later_now)
        agent.open_run()                                               # resume: a clock check
    else:
        fill = agent.db.execute(select(TeachingInstance).where(TeachingInstance.item_key == FILL_RTAIL)).scalar_one()
        A.invalidate(agent.db, [fill.id], reason="two right answers on this board", by="teacher")
    assert _recorded(agent.db, agent.alice, "KC03")[-1].result == "needs_check"
    shown = [m for m in agent.client.get(url).json()["milestones"] if m["scope"] == "KC03"]
    assert [m["type"] for m in shown] == ["needs_check"]


def test_a_lost_checkpoint_is_rebuilt_from_the_facts(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    p = _profile(agent.db, agent.alice)
    p.assessment_state = None
    agent.db.commit()
    agent.act("finish")
    p = _profile(agent.db, agent.alice)
    assert p.assessment_state["subjects"]["KC03"]["result"] == "verified"
    report = A.check(agent.db, p)
    assert report["state_equal"] and report["records_equal"], report


def test_progress_says_what_is_checked_and_hides_the_rest(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    out = agent.client.get("/api/teaching/me/progress").json()
    kc03 = next(x for x in out["skills"] if x["id"] == "KC03")
    assert kc03["status"] == "verified" and kc03["checked_on"] and len(kc03["sources"]) == 3
    assert all(x["how"] == "on your own, first try" for x in kc03["sources"])
    # the kind beside the title: a lab task has its own title, the game's items share one per operation
    assert sorted(x["kind"] or "" for x in kc03["sources"]) == ["", "fill_blank", "find_bug"]
    assert kc03["later_check"]["status"] == "not_due"
    kc01 = next(x for x in out["skills"] if x["id"] == "KC01")
    assert kc01["status"] == "unknown" and kc01["still_needed"] and not any("not enough" in t for t in kc01["still_needed"])
    text = str(out)
    for mid in mc.CATALOG:
        assert mid not in text
    for word in ("le_", "te_", "ti_", "p_hold", "alpha", "unlink2"):
        assert word not in text
    monkeypatch.setattr(settings, "tutor_agent_mode", "off")
    assert agent.client.get("/api/teaching/me/progress").status_code == 403


def test_progress_days_are_the_students_own(agent, monkeypatch):
    """A lesson finished at 19:10 in California (03:10 UTC the next day) reads as the
    23rd there: the page sends Date.getTimezoneOffset(); without it, the UTC day."""
    at = datetime(2026, 12, 24, 3, 10)
    monkeypatch.setattr(ev, "now", lambda: at)
    _verify_kc03(agent, monkeypatch)
    utc = next(x for x in agent.client.get("/api/teaching/me/progress").json()["skills"] if x["id"] == "KC03")
    out = agent.client.get("/api/teaching/me/progress?tz=480").json()
    pst = next(x for x in out["skills"] if x["id"] == "KC03")
    assert utc["checked_on"] == "2026-12-24" and {x["on"] for x in utc["sources"]} == {"2026-12-24"}
    assert pst["checked_on"] == "2026-12-23" and {x["on"] for x in pst["sources"]} == {"2026-12-23"}
    assert out["as_of"] == "2026-12-23"
    assert "2026-12-31" in utc["later_check"]["says"] and "2026-12-30" in pst["later_check"]["says"]
    east = next(x for x in agent.client.get("/api/teaching/me/progress?tz=-600").json()["skills"]
                if x["id"] == "KC03")
    assert east["checked_on"] == "2026-12-24"                          # 13:10 in Sydney, same day
    for bad in ("5000", "-900", "x"):
        assert agent.client.get(f"/api/teaching/me/progress?tz={bad}").status_code == 422


def test_a_day_is_read_in_the_readers_time_zone():
    assert A._day("2026-12-24T03:10:00", 480) == "2026-12-23"           # naive = UTC
    assert A._day("2026-12-24T03:10:00+00:00", 480) == "2026-12-23"
    assert A._day("2026-12-23T22:10:00-05:00", 0) == "2026-12-23"       # no offset: the text as written
    assert A._day("2026-12-23T22:10:00-05:00", 300) == "2026-12-23"     # 03:10 UTC, then Boston's evening
    assert A._day("2026-12-23T20:00:00+00:00", -600) == "2026-12-24"    # Sydney's next morning
    assert A._day(None, 480) is None


def test_a_challenge_plans_unseen_items_one_try_each(agent, monkeypatch):
    _script(monkeypatch, TAIL)
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False, lab_pick="curr"))   # KC03: a miss, and the mistake shown
    out = agent.post("/api/teaching/runs", {"request_id": str(uuid.uuid4()), "intent": "challenge", "goal": "KC03"})
    run = agent.db.get(orch.TeachingRun, out["run_id"])
    assert run.objective == "challenge:KC03"
    plan = run.state["script"]
    assert 1 <= len(plan) <= A.MAX_PLAN and all(x["purpose"] == "challenge" for x in plan)
    assert TAIL not in [x["item"] for x in plan]                         # seen: never independent again
    assert any(x["target"] == M for x in plan)                           # something to show the mistake is gone
    agent.view = out
    agent.act("start")
    assert "help" not in agent.view["actions"]
    agent.act("submit", answer(agent, right=False))
    assert agent.view["screen"] == "result" and agent.view["result"]["complete"]   # one try


def test_a_check_is_one_try_per_step(agent, monkeypatch):
    """A challenge's fill-in asks every blank: a right one goes on, the first wrong one
    ends the item. A retention check (no feedback) ends at its first answer, says
    nothing about it and opens no episode."""
    _script(monkeypatch, {"item": "op:insertAtTail:fill_blank", "purpose": "challenge"},
            {"item": "op:insertAtTail:ordering", "purpose": "assessment"})
    agent.open_run()
    agent.act("start")
    assert "help" not in agent.view["actions"]
    agent.act("submit", answer(agent))
    assert agent.view["screen"] == "task" and agent.view["result"]["outcome"] == "correct"
    assert not agent.view["result"]["complete"]
    agent.act("submit", answer(agent, right=False))
    assert agent.view["screen"] == "result" and agent.view["result"]["complete"]
    state = agent.db.get(orch.TeachingRun, agent.view["run_id"]).state
    assert state["finished"][-1]["how"] == "missed"
    agent.act("next")
    agent.act("submit", answer(agent, right=False))
    assert agent.view["screen"] == "result" and "outcome" not in agent.view["result"]
    assert agent.view["message"] == orch.SAY["recorded"]
    state = agent.db.get(orch.TeachingRun, agent.view["run_id"]).state
    assert state["finished"][-1]["how"] == "saved" and state["episode"] is None
    fact = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "answer_graded")
                            .order_by(TeachingEvent.seq.desc())).scalars().first()
    assert fact.payload["purpose"] == "assessment" and fact.episode_id is None


def test_the_rubric_is_checked_before_it_judges(monkeypatch):
    assert A.rubric_check() == []
    bad = copy.deepcopy(A.rubric())
    bad["reserved"]["op:insertAtTail:fill_blank"] = {"use": "retention", "family": "append.final_assignment"}
    bad["skills"]["KC03"]["relevant_mids"] = []
    bad["defaults"].pop("window_days")
    monkeypatch.setattr(A, "rubric", lambda version=A.RUBRIC_VERSION: bad)
    problems = " | ".join(A.rubric_check())
    assert "op:insertAtTail:fill_blank must be answerable in one step" in problems
    assert f"{M} is not listed under KC03" in problems
    assert "no default window_days" in problems


def test_nothing_to_challenge_is_a_conflict(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "challenge",
                                                      "goal": "KC03"})
    assert r.status_code == 409 and "not due" in r.json()["detail"]
    left = tuple(e for e in A.bank() if e["kc"] != "KC01")                # a skill with no question at all
    with monkeypatch.context() as m:
        m.setattr(A, "bank", lambda *a, **k: left)
        r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "challenge",
                                                          "goal": "KC01"})
        assert r.status_code == 409
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "challenge",
                                                      "goal": "KC99"})
    assert r.status_code == 422


def test_assess_refuses_forged_ids_and_reads_the_whole_history(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    db, alice, bob = agent.db, agent.alice, agent.bob
    rows = _recorded(db, alice, "KC03")
    good = rows[-1].accepted_ids
    ok = A.assess(db, alice.id, "KC03", proposed_ids=good)
    assert ok["result"] == "verified" and ok["accepted_ids"] == good and not ok["excluded"]
    agent.current["user"] = bob                                         # Bob's own evidence
    _script(monkeypatch, UNLINK)
    agent.open_run()
    agent.act("start")
    solve(agent)
    bobs = A.replay(A._events(db, bob.id, "singly", "agent_practice")).rows
    for forged in (["le_" + "0" * 24], ["chat:I know this"], [next(iter(bobs))], [None]):
        assert A.assess(db, alice.id, "KC03", proposed_ids=good + forged) == {"rejected": True,
                                                                              "reason": "evidence_mismatch"}
    early = rows[0].as_of_seq
    assert A.assess(db, alice.id, "KC03", as_of_seq=early, proposed_ids=good)["rejected"]
    assert A.assess(db, alice.id, "KC03", as_of_seq=10**6)["rejected"]
    # a failure after the cited successes: citing only the successes cannot hide it
    agent.current["user"] = alice
    _script(monkeypatch, FILL_MID)
    agent.open_run(restart=True)
    agent.act("start")
    while agent.view["screen"] == "task":
        target = orch.grading.open_target(agent.db.get(TeachingInstance, agent.view["task"]["instance_id"])
                                          .private_grading, agent.db.get(orch.TeachingRun, agent.view["run_id"])
                                          .state["progress"])
        agent.act("submit", answer(agent, right=target != "line4"))
        if agent.view["screen"] == "task" and agent.view.get("result", {}).get("outcome") == "wrong":
            agent.act("submit", answer(agent))
    out = A.assess(db, alice.id, "KC03", proposed_ids=good)
    assert out["result"] == "needs_check"
    assert out["counter_ids"] and not set(out["counter_ids"]) & set(good)
    excl = A.assess(db, alice.id, "KC03", proposed_ids=out["counter_ids"][:1])
    assert excl["excluded"] and excl["excluded"][0]["reason"] == "counter_evidence"


def test_a_correction_through_the_tool_path(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    fill = agent.db.execute(select(TeachingInstance).where(TeachingInstance.item_key == FILL_RTAIL)).scalar_one()
    out = A.invalidate(agent.db, [fill.id, "ti_nope"], reason="two right answers on this board", by="teacher")
    assert out["unknown"] == ["ti_nope"] and out["students"] == 1 and out["recorded"] >= 1
    assert _recorded(agent.db, agent.alice, "KC03")[-1].result == "needs_check"
    p = _profile(agent.db, agent.alice)
    report = A.check(agent.db, p)
    assert report["state_equal"] and report["records_equal"], report
    assert projection.check(agent.db, p)["state_equal"]


def test_every_verified_conclusion_traces_back_to_real_independent_items(agent, monkeypatch):
    _verify_kc03(agent, monkeypatch)
    db, alice = agent.db, agent.alice
    rp = A.replay(A._events(db, alice.id, "singly", "agent_practice"))
    facts = {e.id: e for e in db.execute(select(TeachingEvent).where(TeachingEvent.user_id == alice.id)).scalars()}
    verified = [r for r in _recorded(db, alice) if r.result == "verified"]
    assert verified
    for r in verified:
        for i in r.accepted_ids:
            if i.startswith("instance:"):
                inst = db.get(TeachingInstance, i.split(":", 1)[1])
                assert inst.user_id == alice.id and inst.issued_at is not None
                continue
            row = rp.rows[i]
            assert row["classification"] in ("independent_correct", "misconception_avoid") and row["eligible"]
            fact = facts[row["event_id"]]
            assert fact.user_id == alice.id and fact.kind == "answer_graded"
            assert fact.payload["attempt_index"] == 1 and not fact.payload["assistance_before"]
            assert db.get(TeachingInstance, fact.instance_id).issued_at is not None

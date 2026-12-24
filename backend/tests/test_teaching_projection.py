"""Tutor Agent TA2: the student model is one pure fold over the facts.

Hand-computed cases (what counts as a sample, what does not and why), the same
pass with different help before it, zero history, a duplicate, a gap, a checkpoint
then the rest, a retest a day later, one sample per item, several versions of an
item, and on the database: every request projects inside its own transaction, a
failed projection keeps nothing of the request, a stale profile is folded again
from the first fact, each scope has its own profile, and the stored profile always
equals a full replay of its facts.
"""
import json

import pytest
from sqlalchemy import func, select

from app.models import User
from app.models.teaching import LearnerProfile, LearningEvidence, TeachingEvent, TeachingRequest, TeachingRun
from app.services.teaching import events as ev
from app.services.teaching import projection as proj
from teaching_streams import Stream
from test_teaching_events import _script, agent, answer, solve  # noqa: F401  (agent is a fixture)

TAIL = "lab:tail"                          # KC03 append.final_assignment; context KC04, KC05
UNLINK = "lab:unlink"                      # KC03 link.cut_edge (a diagram); context KC06, KC09
FILL_TAIL = "op:insertAtTail:fill_blank"   # line0 KC05, line1 KC06, line2 KC04, line3 KC03 (append.final_assignment)
FILL_RTAIL = "op:removeAtTail:fill_blank"  # line0 KC05 walk.start_at_head, line3 KC03 link.cut_tail
FIND_HEAD = "op:insertAtHead:find_bug"     # line 1: KC08 insert.link_new_to_rest


def _primary(rows):
    return [(r["kc_id"], r["target_id"], r["classification"], r["counted"], r["exclusion_reason"])
            for r in rows if r["is_primary"]]


# ── what counts ────────────────────────────────────────────────────────────────

def test_hand_computed_samples():
    s = Stream()
    s.item(TAIL, "pick")                                              # KC03 append.final_assignment: +
    i = s.issue(FILL_TAIL, ["line1", "line3"])
    s.answer(i, FILL_TAIL, "line1", "wrong")                          # KC06 walk.stop_at_last: -
    s.answer(i, FILL_TAIL, "line1", "correct", attempt=2)             # corrected: no sample
    s.answer(i, FILL_TAIL, "line3", "correct")                        # KC03 again, the same family
    s.close(i)
    s.item(UNLINK, "pick")                                            # KC03 link.cut_edge: +
    state, rows = proj.fold(s.events)
    k3, k6 = state["kcs"]["KC03"], state["kcs"]["KC06"]
    assert (k3["s"], k3["f"], k3["alpha"], k3["beta"], k3["families"], k3["status"]) == (2, 0, 3, 1, 2, "observed")
    assert (k6["s"], k6["f"], k6["alpha"], k6["beta"], k6["status"]) == (0, 1, 1, 2, "observed")
    assert k6["by_class"] == {"independent_wrong": 1, "corrected": 1}
    assert _primary(rows) == [
        ("KC03", "pick", "independent_correct", True, None),
        ("KC06", "line1", "independent_wrong", True, None),
        ("KC06", "line1", "corrected", False, "not_first_attempt"),
        ("KC03", "line3", "independent_correct", False, "family_already_sampled"),
        ("KC03", "pick", "independent_correct", True, None),
    ]
    summary = proj.summary(state)["kcs"]
    assert summary["KC03"]["mean"] == 0.75 and summary["KC06"]["mean"] == round(1 / 3, 3)


def test_a_correct_tail_raises_its_own_skill_not_traversal():
    s = Stream()
    s.item(TAIL, "pick")
    state, rows = proj.fold(s.events)
    assert state["kcs"]["KC03"]["status"] == "observed" and state["kcs"]["KC03"]["s"] == 1
    k5 = state["kcs"]["KC05"]
    assert k5["status"] == "unknown" and k5["samples"] == {} and k5["touched"] == 1
    assert [(r["classification"], r["eligible"], r["direction"], r["exclusion_reason"])
            for r in rows if r["kc_id"] == "KC05"] == [("context", False, 0, "context_only")]
    assert proj.summary(state)["kcs"]["KC05"]["mean"] is None


def test_the_same_pass_with_different_help_before_it_counts_differently():
    out = {}
    for who in ("plain", "hinted", "unconfirmed", "declined"):
        s = Stream(who)
        i = s.issue(TAIL, ["pick"])
        helps = {"plain": [], "hinted": [s.help(i, "pick")], "unconfirmed": [s.help(i, "pick", shown="unknown")],
                 "declined": [{"declined": True, "kind": "hint", "target": "pick", "seq": 0}]}[who]
        s.answer(i, TAIL, "pick", helps=helps)
        s.close(i)
        state, rows = proj.fold(s.events)
        k = state["kcs"]["KC03"]
        out[who] = (rows[0]["classification"], k["status"], k["s"])
    assert out == {"plain": ("independent_correct", "observed", 1),
                   "hinted": ("assisted", "unknown", 0),
                   "unconfirmed": ("assisted", "unknown", 0),          # delivered, never confirmed: still help
                   "declined": ("independent_correct", "observed", 1)}


def test_help_covers_its_step_and_the_later_steps_not_the_earlier_ones():
    s = Stream()
    i = s.issue(FILL_TAIL, ["line1", "line3"])
    s.answer(i, FILL_TAIL, "line1")
    h = s.help(i, "line3")
    s.answer(i, FILL_TAIL, "line3", helps=[h])
    s.close(i)
    j = s.issue(FIND_HEAD, ["line", "fix"])
    h2 = s.help(j, "line")
    s.answer(j, FIND_HEAD, "line", step=1, helps=[h2])
    s.answer(j, FIND_HEAD, "fix", step=1, helps=[h2])                 # help while finding the line covers the fix
    s.close(j)
    _, rows = proj.fold(s.events)
    assert [c for _, _, c, _, _ in _primary(rows)] == ["independent_correct", "assisted", "assisted", "assisted"]
    assert proj.covering_help([{"help_id": "h", "target": "line3"}], "line1") == []
    assert proj.covering_help([{"help_id": "h", "target": None}], "line1") != []   # help on the whole item


def test_predictions_repairs_unsure_and_skips_are_never_success_or_failure():
    s = Stream()
    i = s.issue("lab:Q1", ["pick"])
    s.answer(i, "lab:Q1", "pick", "wrong", kind="probe_answered")
    s.close(i)
    i = s.issue("lab:repair", ["pick"])
    s.answer(i, "lab:repair", "pick", kind="repair_performed")
    s.close(i)
    i = s.issue("lab:D1", ["pick"])
    s.answer(i, "lab:D1", "pick", "unsure")
    s.close(i)
    i = s.issue(TAIL, ["pick"])
    s.skip(i, TAIL, "pick")
    s.close(i)
    state, rows = proj.fold(s.events)
    assert [(c, n, why) for _, _, c, n, why in _primary(rows)] == [
        ("diagnostic", False, "prediction"), ("guided", False, "diagram_repair"),
        ("unknown", False, "unsure"), ("unknown", False, "skipped")]
    assert all(k["samples"] == {} and k["status"] == "unknown" for k in state["kcs"].values())


def test_an_item_seen_before_is_not_independent():
    s = Stream()
    s.item(TAIL, "pick", prior=1)
    state, rows = proj.fold(s.events)
    assert _primary(rows) == [("KC03", "pick", "corrected", False, "seen_before")]
    assert state["kcs"]["KC03"]["status"] == "unknown"


def test_one_item_gives_one_sample_per_skill():
    s = Stream()
    i = s.issue(FIND_HEAD, ["line", "fix"])
    s.answer(i, FIND_HEAD, "line", step=1)
    s.answer(i, FIND_HEAD, "fix", step=1)
    s.close(i)
    state, rows = proj.fold(s.events)
    assert [(r["family_id"], r["counted"], r["exclusion_reason"]) for r in rows if r["is_primary"]] == [
        ("insert.link_new_to_rest.find", True, None), ("insert.link_new_to_rest", False, "one_sample_per_item")]
    assert state["kcs"]["KC08"]["s"] == 1


def test_one_sample_per_family_until_a_retest_a_day_later():
    """walk.start_at_head is one structure on every operation that walks from head."""
    s = Stream()
    s.item(FILL_TAIL, "line0", "wrong", step=0)           # walk.start_at_head: -
    s.item(FILL_RTAIL, "line0", step=0)                   # minutes later, the same family: no new sample
    s.wait(25)
    s.item("op:insertAtPosition:fill_blank", "line0", step=0)   # a day later, not seen before: replaces it
    state, rows = proj.fold(s.events)
    k = state["kcs"]["KC05"]
    first = rows[0]["id"]
    assert (k["s"], k["f"], k["families"]) == (1, 0, 1)
    sample = k["samples"]["walk.start_at_head"]
    assert sample["outcome"] == "+" and sample["replaced"] == first
    assert k["counter"] == [first]                        # the first failure is kept
    assert [why for *_, why in _primary(rows)] == [None, "family_already_sampled", None]


def test_the_design_docs_worked_example():
    """Doc 4.3: the tail wrong on the first try, right after a hint, the next day the
    unlink (another family) right on its own: s=1, f=1, alpha=2, beta=2."""
    s = Stream()
    i = s.issue(TAIL, ["pick"])
    s.answer(i, TAIL, "pick", "wrong")
    h = s.help(i, "pick", item_key=TAIL, covers=["pick"])
    s.answer(i, TAIL, "pick", attempt=2, helps=[h])
    s.close(i)
    s.wait(24)
    s.item(UNLINK, "pick")
    state, rows = proj.fold(s.events)
    k = state["kcs"]["KC03"]
    assert (k["s"], k["f"], k["alpha"], k["beta"]) == (1, 1, 2, 2)
    assert [c for _, _, c, _, _ in _primary(rows)] == ["independent_wrong", "assisted", "independent_correct"]


def test_a_missed_transfer_an_example_then_another_item_is_after_example():
    """Doc 4.3 / scenario S01: the missed transfer stays a failure; the item right after
    the example is a retest, not independent; a day later a new item counts again."""
    s = Stream()
    i = s.issue(UNLINK, ["pick"])
    s.answer(i, UNLINK, "pick", "wrong")                          # the transfer: missed
    s.help(i, "pick", item_key=UNLINK, covers=["pick"])            # the example
    s.close(i)
    s.item("lab:unlink2", "pick")                                 # minutes later, another list
    state, rows = proj.fold(s.events)
    k = state["kcs"]["KC03"]
    assert _primary(rows)[-1] == ("KC03", "pick", "after_example", False, "after_example")
    assert k["samples"]["link.cut_edge"]["outcome"] == "-" and (k["s"], k["f"]) == (0, 1)
    s.wait(25)
    s.item(FILL_RTAIL, "line3")                                   # a day later: the code for the same cut
    state, rows = proj.fold(s.events)
    assert _primary(rows)[-1] == ("KC03", "line3", "independent_correct", True, None)
    k = state["kcs"]["KC03"]
    assert k["samples"]["link.cut_tail"]["outcome"] == "+" and k["samples"]["link.cut_edge"]["outcome"] == "-"
    assert k["counter"] == [rows[0]["id"]]                        # the missed transfer is still on record


def test_help_covers_exactly_the_steps_its_fact_lists():
    s = Stream()
    i = s.issue(FILL_TAIL, ["line1", "line2", "line3"])
    s.answer(i, FILL_TAIL, "line1")
    h = s.help(i, "line2", item_key=FILL_TAIL, covers=["line2", "line3"])
    s.answer(i, FILL_TAIL, "line2", helps=[h])
    s.answer(i, FILL_TAIL, "line3", helps=[h])
    s.close(i)
    state, rows = proj.fold(s.events)
    assert [c for _, _, c, _, _ in _primary(rows)] == ["independent_correct", "assisted", "assisted"]
    assert set(state["taught"]) == {"create.new_node", "append.final_assignment"}
    assert proj.covering_help([{"help_id": "h", "target": "line2", "covers": ["line2"]}], "line3") == []


def test_versions_of_an_item_share_a_family_and_an_unknown_item_is_unmapped():
    s = Stream()
    s.item(FIND_HEAD, "line", step=1, variant="bug1-s0")
    later = s.item(FIND_HEAD, "line", step=1, variant="bug2-s1")      # another bug version: another exposure
    s.events[-2]["payload"]["bank_version"] = "tb2"
    i = s.issue("op:noSuchOp:fill_blank", ["line0"])
    s.answer(i, "op:noSuchOp:fill_blank", "line0")
    j = s.issue(FILL_TAIL, ["line9"])
    s.answer(j, FILL_TAIL, "line9")                                   # a line the map does not have
    state, rows = proj.fold(s.events)
    assert later and state["kcs"]["KC08"]["families"] == 1 and state["kcs"]["KC08"]["s"] == 1
    assert [why for *_, why in _primary(rows)] == [None, "family_already_sampled"]
    assert state["unmapped"] == 2


# ── order, duplicates, checkpoints ─────────────────────────────────────────────

def test_zero_history_is_unknown_never_fifty_percent():
    state, rows = proj.fold([])
    assert state == proj.empty() and rows == []
    assert proj.summary(state) == {"version": proj.source_version(), "events": 0, "kcs": {}, "misconceptions": {},
                                   "unmapped": 0}
    s = Stream()
    s.add("run_started", {})
    s.add("navigated", {"action": "start"})
    state, rows = proj.fold(s.events)
    assert state["kcs"] == {} and rows == [] and state["last_seq"] == 2


def test_a_duplicate_an_older_fact_a_gap_or_another_version_is_refused():
    s = Stream()
    s.item(TAIL, "pick")
    state, _ = proj.fold(s.events[:2])
    for bad in (s.events[1], s.events[0], dict(s.events[2], seq=5)):
        with pytest.raises(proj.ProjectionError):
            proj.reduce(state, bad)
    with pytest.raises(proj.ProjectionError):
        proj.reduce(dict(state, version="proj0/v1"), s.events[2])


def _long_stream():
    s = Stream()
    s.item(TAIL, "pick", "wrong", avail=["move-pointer-not-link"], cands=["move-pointer-not-link"])
    i = s.issue(FILL_TAIL, ["line1", "line3"])
    s.answer(i, FILL_TAIL, "line1", "wrong")
    h = s.help(i, "line1")
    s.answer(i, FILL_TAIL, "line1", attempt=2, helps=[h])
    s.answer(i, FILL_TAIL, "line3", helps=[h], avail=["move-pointer-not-link"])
    s.close(i)
    j = s.issue(FIND_HEAD, ["line", "fix"])
    s.answer(j, FIND_HEAD, "line", "wrong", step=1)
    s.answer(j, FIND_HEAD, "line", attempt=2, step=1)
    s.answer(j, FIND_HEAD, "fix", step=1, avail=["move-before-link", "unlinked-new-node"])
    s.close(j)
    s.wait(30)
    s.item(UNLINK, "pick")
    s.item("op:insertAtTail:ordering", "order", avail=["move-pointer-not-link", "walk-off-end"])
    k = s.issue(TAIL, ["pick"])
    s.skip(k, TAIL, "pick")
    s.close(k)
    return s


def test_a_checkpoint_then_the_rest_equals_one_full_replay():
    s = _long_stream()
    full, rows = proj.fold(s.events)
    for k in range(len(s.events) + 1):
        head, first_rows = proj.fold(s.events[:k])
        stored = json.loads(json.dumps(head))                     # as the database keeps it
        rest, more_rows = proj.fold(s.events[k:], state=stored)
        assert proj.normalized(rest) == proj.normalized(full), k
        assert [r["id"] for r in first_rows + more_rows] == [r["id"] for r in rows], k
    assert len({r["id"] for r in rows}) == len(rows)
    again, rows2 = proj.fold(s.events)
    assert again == full and rows2 == rows                        # deterministic, ids included


# ── on the database ────────────────────────────────────────────────────────────

def _profile(db):
    return db.execute(select(LearnerProfile).execution_options(populate_existing=True)).scalar_one()


def _count(db, model):
    return db.execute(select(func.count()).select_from(model)).scalar()


def test_every_request_projects_and_the_profile_equals_a_full_replay(agent):
    agent.open_run()
    agent.act("start")
    while agent.view["screen"] != "summary":
        if agent.view["screen"] == "task":
            agent.shown(agent.view["task"]["instance_id"])
            if agent.view["task"]["purpose"] == "practice":
                agent.act("submit", answer(agent, right=False))
                agent.act("help")
                agent.shown(agent.view["help"]["help_id"])
                agent.act("continue")
            solve(agent)
        p = _profile(agent.db)
        assert p.projected_seq == p.last_seq and p.state_version == proj.source_version()
        agent.act("next")
    p = _profile(agent.db)
    report = proj.check(agent.db, p)
    assert report == {"state_equal": True, "projected_seq": p.last_seq, "events": p.last_seq,
                      "evidence_missing": [], "evidence_extra": [],
                      "kept_after_correction": []}
    samples = p.kc_states["KC03"]["samples"]
    assert samples["append.final_assignment"]["outcome"] == "-"      # the tail: wrong on the first try
    assert samples["link.cut_edge"]["outcome"] == "+"                # the transfer: right, first try, no help
    assert proj.apply(agent.db, p) == []                             # nothing left to fold
    delivered = agent.db.execute(select(TeachingEvent).where(TeachingEvent.kind == "help_delivered")).scalars().all()
    assert delivered and all(e.payload["covers"] and e.payload["item_key"] for e in delivered)
    assert p.recent_exposures["taught"]
    rows = agent.db.execute(select(LearningEvidence)).scalars().all()
    assert rows and {r.source_version for r in rows} == {proj.source_version()}
    assert {r.classification for r in rows} >= {"independent_wrong", "independent_correct", "assisted", "context"}


def test_a_failed_projection_keeps_nothing_of_the_request(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "lab:unlink")
    agent.open_run()
    agent.act("start")
    db = agent.db
    run_id, rev = agent.view["run_id"], agent.view["revision"]
    before = (_count(db, TeachingEvent), _count(db, LearningEvidence), _count(db, TeachingRequest))
    real = proj.reduce

    def broken(*a, **k):
        raise proj.ProjectionError("broken on purpose")
    monkeypatch.setattr(proj, "reduce", broken)
    rid = "11111111-1111-4111-8111-111111111111"
    with pytest.raises(proj.ProjectionError):
        agent.act("submit", answer(agent), request_id=rid)
    db.rollback()
    assert (_count(db, TeachingEvent), _count(db, LearningEvidence), _count(db, TeachingRequest)) == before
    assert db.get(TeachingRun, run_id).revision == rev
    monkeypatch.setattr(proj, "reduce", real)
    agent.act("submit", answer(agent), request_id=rid)               # the same request, now in full
    assert agent.view["result"]["outcome"] == "correct"
    assert proj.check(db, _profile(db))["state_equal"] is True


@pytest.mark.parametrize("stale", [{"state_version": "proj0/v1", "kc_states": {"KC99": {}}, "projected_seq": 2},
                                   {"state_version": None, "kc_states": None, "projected_seq": 0}])
def test_a_profile_from_another_version_or_from_before_ta2_is_folded_again(agent, monkeypatch, stale):
    _script(monkeypatch, "lab:tail", "lab:unlink")
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False))
    p = _profile(agent.db)
    for k, v in stale.items():
        setattr(p, k, v)
    agent.db.commit()
    agent.act("submit", answer(agent))
    p = _profile(agent.db)
    assert p.state_version == proj.source_version() and "KC99" not in p.kc_states
    assert proj.check(agent.db, p) == {"state_equal": True, "projected_seq": p.last_seq, "events": p.last_seq,
                                       "evidence_missing": [], "evidence_extra": [],
                      "kept_after_correction": []}


def test_each_scope_has_its_own_profile(db):
    user = User(email="scopes@example.com", username="scopes", password_hash="x", xp=0)
    db.add(user)
    db.commit()
    for scope, outcome in (("agent_practice", "correct"), ("agent_pilot", "wrong")):
        run = TeachingRun(id=ev.new_id("tr"), user_id=user.id, module_id="singly", scope=scope,
                          assigned_policy="rule", revision=1, screen="task", state={}, status="active",
                          active_slot="1")
        db.add(run)
        db.flush()
        s = Stream(user.id, scope=scope)
        s.item(TAIL, "pick", outcome)
        facts = ev.Facts(db, run, 1)
        for e in s.events:
            facts.add(e["kind"], e["payload"], instance_id=e["instance_id"])
        proj.apply(db, facts.profile)
    db.commit()
    profiles = {p.scope: p for p in db.execute(select(LearnerProfile)).scalars()}
    assert set(profiles) == {"agent_practice", "agent_pilot"}
    assert (profiles["agent_practice"].kc_states["KC03"]["s"], profiles["agent_practice"].kc_states["KC03"]["f"]) == (1, 0)
    assert (profiles["agent_pilot"].kc_states["KC03"]["s"], profiles["agent_pilot"].kc_states["KC03"]["f"]) == (0, 1)
    for p in profiles.values():
        assert proj.check(db, p)["state_equal"] is True
        assert {r.scope for r in db.execute(select(LearningEvidence).where(
            LearningEvidence.event_id.in_(select(TeachingEvent.id).where(TeachingEvent.scope == p.scope)))
        ).scalars()} == {p.scope}


def test_a_deidentified_fixture_folds_to_the_same_student(agent, tmp_path, capsys):
    import re

    import teaching_tool
    agent.open_run()
    agent.act("start")
    agent.act("submit", answer(agent, right=False))
    agent.act("help")
    agent.shown(agent.view["help"]["help_id"])
    agent.act("continue")
    solve(agent)
    agent.act("next")
    solve(agent)
    out = tmp_path / "student.json"
    teaching_tool.fixture(agent.db, "alice@example.com", out)
    raw = out.read_text(encoding="utf-8")
    assert agent.alice.id not in raw and "alice" not in raw
    assert not re.search(r"\b(te|tr|ti|th)_[0-9a-f]{24}\b", raw)
    for row in agent.db.execute(select(TeachingRequest.request_id)).scalars():
        assert row not in raw
    state, _ = proj.fold(json.loads(raw))
    assert proj.summary(state) == proj.summary(proj.state_of(_profile(agent.db)))
    assert teaching_tool.check(agent.db, None) == 0
    assert teaching_tool.rebuild(out) == 0
    assert "KC03" in capsys.readouterr().out

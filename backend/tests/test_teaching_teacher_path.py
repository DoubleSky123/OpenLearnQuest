"""What a teacher reads about one student's way (TA6.6 Phase H, teacher_path.py): rebuilt from the
stored facts alone, with every source kept apart and what is not known said. Admin only; reading
it calls nobody and writes nothing."""
import json
import re
import uuid

import pytest

from app.config import settings
from app.models.teaching import TeachingDecision, TeachingEvent, TeachingRun
from app.services.teaching import assessment, decisions, sandbox, teacher, teacher_path

from path_walk import agree, by_the_book, helped, miss, place, reads_the_record, right, rows, suggested, switch_on, the_map, walk
from test_teaching_admin import TEACHER_ONLY, _admin
from test_teaching_events import _keys, agent  # noqa: F401  (fixture)
from test_teaching_path import _until
from test_teaching_planner import FAILURES, move, tutor  # noqa: F401  (fixture)

STOPS = {"P04": "stops_on_the_target"}


@pytest.fixture()
def s(tutor, monkeypatch):
    switch_on(monkeypatch, settings)
    monkeypatch.setattr(settings, "tutor_agent_policy", "rule")
    tutor.fake.answer = reads_the_record
    return tutor


def way(s, who=None, expect=200):
    student = who or s.alice
    s.current["user"], was = getattr(s, "teacher", None) or _admin(s), s.current["user"]
    s.teacher = s.current["user"]
    r = s.client.get(f"/api/teaching/admin/students/{student.id}/path")
    s.current["user"] = was
    assert r.status_code == expect, r.text
    return r.json()


def a_lesson(s):
    """A starting point, the suggestion followed and missed, practice with a mistake put right, and on."""
    place(s)
    walk(s, STOPS)
    page = s.client.get("/api/teaching/me/placement").json()
    s.client.post("/api/teaching/me/placement/shown", json={"request_id": "shown-00001", "receipt": page["receipt"]})
    suggested(s)
    if "help" in s.view["actions"]:
        miss(s)
        s.shown(s.view["teacher_turn"]["help_id"]) if (s.view.get("teacher_turn") or {}).get("help_id") else None
        s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    right(s)
    for _ in range(3):
        if "stay" in s.view["actions"]:
            move(s, "stay")
        move(s, "next")
        right(s)


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_going_to_the_unit_mira_named_is_told_as_that(s, monkeypatch, policy):
    """The lesson ends before the next one begins. The teacher reads that they went, not that they left."""
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    s.fake.answer = by_the_book
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    assert _until(s, "move_on")
    step = rows(s, kind="between")[-1]
    r = s.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                  "focus": {"operation": s.view["advice"]["go"]["operation"]}, "choice": "move_on"})
    assert r.status_code == 200, r.text
    after = next(x for x in way(s)["steps"] if x["id"] == step.id)["learner"]
    assert after["followed"] is True and after["says"] == teacher_path.OPENED["move_on"]


@pytest.mark.parametrize("policy", ["rule", "agent_memory"])
def test_the_whole_way_can_be_read_back(s, monkeypatch, policy):
    monkeypatch.setattr(settings, "tutor_agent_policy", policy)
    a_lesson(s)
    w = way(s)
    [p] = w["placements"]
    assert [q["n"] for q in p["questions"]] == list(range(1, len(p["questions"]) + 1)) and p["ended"]["says"] and p["suggests"]["unit"] == 2
    assert p["profile_on_screen"][0]["explained"] == ["Choosing where to stop"]
    first = w["steps"][0]
    assert first["kind"] == "path" and first["ran"]["skill"]["id"] == "KC06" and first["learner"]["followed"] is True
    assert first["source"] == ("rule" if policy == "rule" else "fake")
    assert (first["proposed"] is None) is (policy == "rule")
    if policy == "agent_memory":
        assert first["proposed"]["allowed"] and first["rule_would"]["id"] and first["rested_on"]["memory"]["sources"]["facts"] == "all_runs"
    opened = w["steps"][1]
    assert opened["source"] == "learner" and opened["served"]["as_named"] is True and opened["served"]["seen"] in (True, False)
    assert opened["result"]["ended"] and opened["result"]["answers"]
    for step in w["steps"]:
        assert step["served"] is None or step["served"]["as_named"] is not False, step["served"]
        assert step["options"] and step["moment"] and step["group"]
        if step["result"] and step["result"]["next_alone"]:
            assert step["result"]["next_alone"]["skill"] == step["ran"]["skill"]["id"]
    assert w["now"]["open"] and w["now"]["card"]["told_the_learner"]
    assert {d["version"] for d in w["drafts"]} == {"nx1", "ub1", "pb1", "rp1", "ck1", "v2"}     # nobody has reviewed them


def test_help_is_told_apart_given_seen_and_not_confirmed(s):
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    helped(s)
    step = next(x for x in way(s)["steps"] if x["result"])
    given = [h for h in step["result"]["help"] if h["what"] == "given"]
    assert given and {h["seen"] for h in given} <= {"yes", "not_confirmed"}
    assert step["result"]["help_seen"] == sum(h["seen"] == "yes" for h in given)
    assert any(h["what"] == "asked" for h in step["result"]["help"])
    assert not any(a["on_their_own"] for a in step["result"]["answers"] if "after help" in a["says"])


def test_every_source_is_its_own_number_and_a_fake_model_is_no_real_one(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    place(s)
    walk(s, STOPS)                                                               # decided by the fake model
    s.fake.answer = FAILURES["timeout"][0]
    suggested(s)                                                                 # the learner's own
    right(s)                                                                     # a fallback
    w = way(s)
    n = {x["source"]: x["n"] for x in w["sources"]}
    assert n["fake"] == 1 and n["learner"] == 1 and n["fallback"] >= 1 and n["rule"] >= 1 and "live" not in n
    assert w["real_model_calls"] == 0
    assert "not a real call" in next(x for x in w["sources"] if x["source"] == "fake")["says"]
    failed = w["steps"][-1]
    assert failed["source"] == "fallback" and "too long" in failed["fallback"] and failed["proposed"] is None
    made = s.db.query(TeachingDecision).filter_by(user_id=s.alice.id).count()
    assert sum(n.values()) == made


def test_a_refused_proposal_shows_both_what_was_proposed_and_what_ran(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    s.fake.answer = lambda inp: dict(by_the_book(inp), evidence_ids=["S-KC99"])
    place(s)
    walk(s, STOPS)
    step = way(s)["steps"][-1]
    assert step["proposed"]["allowed"] is False and "never shown" in step["proposed"]["refused"]
    assert step["ran"]["id"] == step["rule_would"]["id"] and step["source"] == "fallback"
    assert step["proposed"]["cited"] == [{"id": "S-KC99", "says": None}]


def test_shadow_is_beside_what_ran_and_never_counted_as_it(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    monkeypatch.setattr(settings, "tutor_agent_mode", "shadow")
    place(s)
    walk(s, STOPS)
    w = way(s)
    [step] = [x for x in w["steps"] if x["kind"] == "path"]
    assert step["source"] == "rule" and step["shadow"]["proposed"]["card"]["id"] and step["shadow"]["same_as_ran"] in (True, False)
    assert {x["source"] for x in w["sources"]} >= {"rule", "shadow"}


def test_a_choice_of_their_own_is_on_record_as_a_choice(s):
    place(s)
    walk(s, STOPS)
    five = next(u for u in the_map(s)["units"] if u["id"] == "compose")
    from path_walk import go
    go(s, next(m for m in five["choices"]["moves"] if m["choice"] == "start"))
    step = way(s)["steps"][0]
    assert step["learner"] == {**step["learner"], "followed": False, "unit": 5} and "from its start" in step["learner"]["says"]


def test_what_is_not_known_is_said(s):
    w = way(s)
    assert w["placements"] == [] and w["steps"] == [] and w["sources"] == [] and w["now"]["card"] is None
    assert {g["key"] for g in w["uncertain"]} >= {"not_seen"} and len(w["uncertain"][0]["skills"]) == 12
    place(s)
    walk(s, {"D1": "wrong", "D1a": "wrong"})
    w = way(s)
    assert w["steps"][-1]["unknown"] == ["what the learner did with it"]
    groups = {g["key"]: [x["id"] for x in g["skills"]] for g in w["uncertain"]}
    assert "KC01" in groups["placement_only"] and "KC06" in groups["not_seen"] and "no_questions" not in groups
    assert not any(x["verified"] for x in w["skills"])


def test_a_withdrawn_answer_stays_visible_and_says_so(s):
    place(s)
    walk(s, {})
    agree(s, op="insertAtHead")
    move(s, "start")
    miss(s)
    iid = s.view["task"]["instance_id"]
    right(s)
    assessment.invalidate(s.db, [iid], reason="the board was wrong", by="teacher")
    s.db.commit()
    w = way(s)
    all_ = [a for x in w["skills"] for a in x["answers"] if a["withdrawn"]]
    assert all_ and all(not a["counts"] and not a["on_their_own"] and a["says"].startswith("withdrawn") for a in all_)
    assert not any(x["open"] for x in w["skills"])


def test_reading_writes_nothing_and_asks_nobody(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    a_lesson(s)
    n, calls = [s.db.query(t).count() for t in (TeachingEvent, TeachingDecision, TeachingRun)], len(s.fake.calls)
    one, two = way(s), way(s)
    assert one == two and [s.db.query(t).count() for t in (TeachingEvent, TeachingDecision, TeachingRun)] == n and len(s.fake.calls) == calls


def test_admins_only_one_student_at_a_time_and_readable_after_a_rollback(s, monkeypatch):
    a_lesson(s)
    r = s.client.get(f"/api/teaching/admin/students/{s.alice.id}/path")
    assert r.status_code == 403                                                  # the student themselves
    assert way(s, s.bob)["steps"] == [] and way(s)["steps"]
    monkeypatch.setattr(settings, "tutor_agent_path", "off")                     # the switch goes back: the record stays readable
    w = way(s)
    assert w["steps"] and w["now"]["open"] is False
    monkeypatch.setattr(settings, "tutor_agent_mode", "off")
    assert way(s)["steps"]
    monkeypatch.setattr(settings, "study_enabled", True)
    way(s, expect=403)
    monkeypatch.setattr(settings, "study_enabled", False)
    s.current["user"] = s.teacher
    assert s.client.get("/api/teaching/admin/students/nobody/path").status_code == 404


def test_the_students_own_pages_carry_none_of_it(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    a_lesson(s)
    for page in (s.view, the_map(s), s.client.get("/api/teaching/me/placement").json()):
        assert not (TEACHER_ONLY & set(_keys(page))), TEACHER_ONLY & set(_keys(page))


def test_a_decision_on_its_own_reads_the_same_way(s, monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_policy", "agent_memory")
    a_lesson(s)
    s.current["user"] = _admin(s)
    for row in [r for r in rows(s, user=s.alice) if teacher._next_card(r)]:
        d = s.client.get(f"/api/teaching/admin/decisions/{row.id}").json()
        assert d["rule_says"] or d["rule"] == "agent" or d["rule"] is None, d["rule"]
        card = teacher._next_card(row)
        assert d["goal"] is None or not card.get("skill") or d["goal"]["id"] == card["skill"]
        if row.input:
            assert d["record"]["why"]["eligible_actions"] == row.input["allowed_decisions"]
            assert row.proposal is None or d["record"]["mira"]["proposed"]["action"] == row.proposal["decision"]


def test_every_rule_and_source_of_the_path_has_words():
    from app.services.teaching import next_rules
    names = {f"path.{k}" for k in (*next_rules.DECISIONS, "suggestion", "quick_check", "instead")}
    names |= {f"map.{k}" for k in ("continue", "practice", "check")}
    assert names <= set(teacher.RULE_WORDS)
    assert set(decisions.SOURCES) == set(teacher.SOURCE_WORDS)
    assert set(teacher_path.FOR_WORDS) == set(next_rules.DECISIONS)


# ── the teacher's demo on the path ────────────────────────────────────────────

@pytest.mark.parametrize("script", sorted(sandbox.PATH_SCRIPTS))
def test_the_four_stories_replay_under_every_planner_with_the_teachers_view(script):
    first = {}
    for kind in sandbox.PATH_PLANNERS:
        out = sandbox.preview(script=script, planner_kind=kind)
        assert out["branch"] is None and all(x["ok"] for x in out["steps"]), (script, kind, out["branch"])
        w = out["way"]
        assert w["steps"] and w["real_model_calls"] == 0
        n = {x["source"]: x["n"] for x in w["sources"]}
        assert ("stand_in" in n) is kind.startswith("stand_in") and "live" not in n
        assert ("fallback" in n) is (kind == "down"), n
        first[kind] = w["steps"][0]["ran"]["id"]
    assert first["down"] == first["rule"]                                        # nothing answers: the rule's choice, said to be that


def test_the_demo_route_offers_the_path_and_stays_strict(s):
    s.current["user"] = _admin(s)
    d = s.client.get("/api/teaching/admin/sandbox").json()
    assert [x["id"] for x in d["path"]["scripts"]] == sorted(sandbox.PATH_SCRIPTS) and d["path"]["planners"] == list(sandbox.PATH_PLANNERS)

    def post(body, expect=200):
        r = s.client.post("/api/teaching/admin/preview", json=body)
        assert r.status_code == expect, r.text
        return r.json()
    out = post({"script": "N02", "planner": "stand_in_run"})
    assert out["path"] and out["way"]["group"]["policy"] == "agent" and out["steps"][-1].get("view") is not None
    moves = [{"do": "placement"}, {"do": "start"}, {"do": "submit", "right": False}, {"do": "map"}, {"do": "unit", "unit": "compose", "choice": "start"}]
    assert post({"moves": moves, "path": True})["steps"][-1]["ok"]
    post({"moves": moves, "path": True, "planner": "live"}, 422)
    post({"script": "S01", "planner": "stand_in_run"}, 422)                       # the ablation is on the path only
    post({"moves": [{"do": "unit", "unit": "../x"}], "path": True}, 422)
    assert not re.search(r"KC\d\d", json.dumps([x.get("page") for x in out["steps"]]))


def test_every_move_the_demo_offers_on_the_map_can_be_played():
    for script, kind in (("N02", "rule"), ("N03", "stand_in")):
        out = sandbox.preview(script=script, planner_kind=kind)
        k = max(i for i, x in enumerate(out["steps"]) if x.get("page"))
        offered = out["steps"][k]["page"]["moves"]
        assert len(offered) >= 6 and len({json.dumps(m["move"], sort_keys=True) for m in offered}) == len(offered)
        for m in offered:
            again = sandbox.preview(moves=[*out["moves"][:k + 1], m["move"]], planner_kind=kind, path=True)
            assert again["branch"] is None, (m, again["branch"])


def _unread(kind="rule"):
    seen = {}

    def look(db):
        d = [x for x in db.query(TeachingDecision).order_by(TeachingDecision.created_at) if decisions.next_step(x.input) or decisions._told(x, x.executed or {})]
        seen.update(plain=[decisions.plain(x) for x in d], detail=[teacher.decision_detail(db, x.id) for x in d],
                    cards=[teacher_path.card_of(x) for x in d], by=[x.executor for x in d])
    way_ = sandbox.preview(script="N01", planner_kind=kind, inspect=look)["way"]
    return way_, seen


def test_an_answer_to_a_draft_question_is_read_back_and_never_counts():
    """The short questions of Unit 1 are no evidence while no teacher has approved what they
    measure. The teacher still reads what the student answered, and why it does not count."""
    w, _ = _unread()
    kc01 = next(k for k in w["skills"] if k["id"] == "KC01")
    asked = next(x for x in w["steps"] if x["served"] and x["served"]["as_named"])
    first = kc01["answers"][:2]                                             # the first question, answered twice
    assert first and asked["result"]["answers"] == first
    assert [a["says"] for a in first] == [teacher.class_words("independent_wrong"), teacher.class_words("assisted")]          # the first miss was explained
    assert kc01["answers"][2]["on_their_own"]                               # the next one was right at once, and does not count either
    assert all(a["counts"] is False and a["why_not"] == teacher_path.DRAFT_WORDS for a in kc01["answers"])
    assert w["placements"][0]["profile_on_screen"][0]["explained"] and not kc01["verified"]
    assert "KC01" not in [k["id"] for g in w["uncertain"] if g["key"] == "not_seen" for k in g["skills"]]


def test_one_decision_says_the_line_the_student_read_and_which_rows_it_cited():
    _, seen = _unread("stand_in")
    assert "agent" in seen["by"]
    for plain, detail, card, by in zip(seen["plain"], seen["detail"], seen["cards"], seen["by"], strict=True):
        if by != "learner" and plain["did"]:
            assert plain["why"] and plain["why"] != card["title"] and plain["why"] != plain["model_reason"]
        assert all(c["in_context"] for c in detail["record"]["why"]["cited"])
        if detail["record"]["mira"]["executed"]:
            assert detail["record"]["mira"]["executed"]["action"] == card["for"]


def test_the_teachers_page_fixture_is_up_to_date():
    """The frontend's tests draw these payloads. Out of date: run export_teacher_views.py."""
    import export_teacher_views as export
    assert export.PATH.read_text(encoding="utf-8") == export.render(export.build())

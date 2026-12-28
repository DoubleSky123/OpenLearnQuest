"""Tutor Agent TA6: what a teacher reads, and that a student never reads it.

The teacher's two read-only views (doc 8.3): one decision in detail (the goal at the
time, what the student had just done, the evidence for and against up to the
decision, what was still missing, the guesses still open, the options, what came
next or "no result yet") and one student's summary (latest judgements, content
gaps, misconceptions, episodes). Admin only, closed during the study or the lab
pilot; switching students never mixes their data; a decision is read at its own
cut (a later answer never leaks into it); and no student response carries a
teacher field. The demo sandbox (nothing real read or written): test_teaching_sandbox.py.
"""
import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import User
from app.models.teaching import TeachingDecision, TeachingEvent
from app.services.teaching import check_bank, teacher

from test_teaching_events import _keys, _script, agent, answer  # noqa: F401  (agent is a fixture)
from test_teaching_policy import pick, start_tail

TEACHER_ONLY = {"rule", "rule_says", "rule_would", "model_proposed", "model_reason", "refused_because", "fallback",
                "hypotheses", "guesses", "evidence", "student_did", "candidates", "belief", "misconceptions",
                "counter", "support", "codes", "executor", "verdict", "latency_ms", "usage", "record", "rendered",
                "provider_calls", "client", "proposed", "rule_would"}


def _admin(s):
    a = User(email="t@example.com", username="teacher", password_hash="x", is_admin=True)
    s.db.add(a)
    s.db.commit()
    return a


def _decisions(s, run_id):
    return s.client.get(f"/api/teaching/admin/runs/{run_id}/decisions").json()["decisions"]


def _detail(s, did, expect=200):
    r = s.client.get(f"/api/teaching/admin/decisions/{did}")
    assert r.status_code == expect, r.text
    return r.json()


def _summary(s, user_id, expect=200):
    r = s.client.get(f"/api/teaching/admin/students/{user_id}/summary")
    assert r.status_code == expect, r.text
    return r.json()


def test_the_teacher_views_are_admin_only_and_closed_during_a_study(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))
    did = agent.db.execute(select(TeachingDecision.id)).scalars().first()
    alice = agent.alice
    for path in (f"/api/teaching/admin/decisions/{did}", f"/api/teaching/admin/students/{alice.id}/summary"):
        assert agent.client.get(path).status_code == 403                  # a student
    teacher = agent.current["user"] = _admin(agent)
    assert _detail(agent, did)["id"] == did
    assert _summary(agent, alice.id)["latest"]
    run_id = agent.view["run_id"]
    records = (f"/api/teaching/admin/decisions/{did}", f"/api/teaching/admin/students/{alice.id}/summary",
               f"/api/teaching/admin/students/{alice.id}/runs", f"/api/teaching/admin/runs/{run_id}/decisions")
    for flag in ("study_enabled", "adaptive_lab_pilot"):
        monkeypatch.setattr(settings, flag, True)
        assert [agent.client.get(path).status_code for path in records] == [403] * 4
        status = agent.client.get("/api/teaching/admin/status").json()
        assert (status["records"], status["plans"], status["open"]) == (False, 0, False)
        monkeypatch.setattr(settings, flag, False)
    # the entry switched off: students are closed out, what they did stays readable; the demo does not
    monkeypatch.setattr(settings, "tutor_agent_mode", "off")
    monkeypatch.setattr(settings, "tutor_agent_model", "off")
    assert [agent.client.get(path).status_code for path in records] == [200] * 4
    assert agent.client.get("/api/teaching/admin/sandbox").status_code == 403
    status = agent.client.get("/api/teaching/admin/status").json()
    assert status == {"open": False, "mode": "off", "model": "off", "policy": settings.tutor_agent_policy,
                      "records": True, "plans": 1}
    agent.current["user"] = alice
    assert agent.client.get("/api/teaching/admin/status").status_code == 403         # a student
    assert agent.client.get("/api/teaching/status").json() == {"open": False, "active_run": None}
    agent.current["user"] = teacher
    monkeypatch.setattr(settings, "tutor_agent_mode", "on")
    monkeypatch.setattr(settings, "tutor_agent_model", "on")
    _detail(agent, "td_nope", 404)
    _detail(agent, "x" * 200, 404)
    _summary(agent, "no-such-user", 404)


def test_a_decision_reads_its_goal_the_move_the_evidence_and_what_came_next(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))                              # wrong: the rule offers a prediction
    run_id = agent.view["run_id"]
    student = agent.current["user"]
    agent.current["user"] = _admin(agent)
    start, offer = _decisions(agent, run_id)

    d = _detail(agent, start["id"])
    assert d["trigger"] == "start" and d["rule_says"] == teacher.RULE_WORDS["script_next"]
    assert d["student_did"] == "pressed Start" and d["goal"]["id"] == "KC03" and d["goal"]["name"]
    assert d["evidence"] == {"for": [], "against": []}                    # nothing yet at that point
    assert d["missing"]["result"] == "unknown"
    assert d["then"].endswith("answered curr (wrong)")                    # what the student did next

    d = _detail(agent, offer["id"])
    assert d["rule"] == "teach.ask_q1" and d["rule_says"] == teacher.RULE_WORDS["teach.ask_q1"]
    assert d["student_did"].endswith("answered curr (wrong)") and d["goal"]["id"] == "KC03"
    assert d["evidence"]["for"] == [] and len(d["evidence"]["against"]) == 1
    against = d["evidence"]["against"][0]
    assert against["counts"] and against["why_not"] is None and "first try" in against["what"]
    assert d["missing"]["result"] == "learning"
    assert any("last miss" in w for w in d["missing"]["still_needed"])
    assert not any("your last miss" in w for w in d["missing"]["still_needed"])   # the teacher's words
    ids = [g["id"] for g in d["guesses"]]
    assert "move-pointer-not-link" in ids and all(g["says"] for g in d["guesses"])
    assert [o["id"] for o in d["options"]][0] == "res-q1" and all(o["says"] for o in d["options"])
    assert d["then"] is None                                              # no result yet

    agent.current["user"] = student
    agent.act("accept")
    agent.act("submit", pick(agent, "null"))                              # the prediction
    agent.current["user"] = agent.db.get(User, _admin_id(agent))
    later = _detail(agent, offer["id"])
    assert later["then"] and "predicted" in later["then"]
    assert later["evidence"] == d["evidence"] and later["missing"] == d["missing"]   # read at its own cut


def _admin_id(s):
    return s.db.execute(select(User.id).where(User.is_admin.is_(True))).scalar_one()


def test_switching_students_never_mixes_their_data(agent, monkeypatch):
    start_tail(agent, monkeypatch)
    agent.act("submit", pick(agent, "curr"))                              # alice: a wrong idea
    alice_run = agent.view["run_id"]
    agent.current["user"] = agent.bob
    agent.view = {}
    agent.open_run()
    agent.act("start")
    agent.act("submit", pick(agent, "curr.next"))                         # bob: right first time
    bob_run = agent.view["run_id"]
    agent.current["user"] = _admin(agent)

    a, b = _summary(agent, agent.alice.id), _summary(agent, agent.bob.id)
    assert [m["id"] for m in a["misconceptions"]] == ["move-pointer-not-link"] and b["misconceptions"] == []
    assert a["misconceptions"][0]["picks"] == 1 and a["misconceptions"][0]["belief"]
    assert a["episodes"]["open"] == 1 and b["episodes"]["open"] == 0
    kc = {x["id"]: x for x in b["latest"]}["KC03"]
    assert kc["result"] == "provisional" and not any("last miss" in w for w in kc["still_needed"])

    for run_id, user in ((alice_run, agent.alice), (bob_run, agent.bob)):
        for d in _decisions(agent, run_id):
            det = _detail(agent, d["id"])
            assert det["run_id"] == run_id
            row = agent.db.get(TeachingDecision, d["id"])
            assert row.user_id == user.id
    bob_offerless = [_detail(agent, d["id"]) for d in _decisions(agent, bob_run)]
    assert all(not x["evidence"]["against"] for x in bob_offerless)       # alice's miss is not bob's
    assert all("move-pointer-not-link" not in [g["id"] for g in x["guesses"]] for x in bob_offerless)


def test_the_students_own_pages_never_carry_teacher_fields(agent, monkeypatch):
    _script(monkeypatch, "lab:tail", "op:insertAtTail:fill_blank", "op:insertAtHead:find_bug")
    seen = []
    seen.append(agent.client.get("/api/teaching/status").json())
    seen.append(agent.open_run())
    seen.append(agent.act("start"))
    seen.append(agent.act("submit", pick(agent, "curr")))
    seen.append(agent.act("accept"))
    seen.append(agent.act("submit", pick(agent, "null")))
    seen.append(agent.act("submit", pick(agent, "d")))
    seen.append(agent.act("continue"))
    seen.append(agent.act("submit", answer(agent)))
    seen.append(agent.act("submit", pick(agent, "curr.next")))
    seen.append(agent.client.get(f"/api/teaching/runs/{agent.view['run_id']}").json())
    seen.append(agent.client.get("/api/teaching/me/progress").json())
    seen.append(agent.client.get("/api/teaching/status").json())
    for out in seen:
        leaked = set(_keys(out)) & TEACHER_ONLY
        assert not leaked, leaked
    n = agent.db.execute(select(func.count()).select_from(TeachingEvent)).scalar_one()
    admin = _admin(agent)
    agent.current["user"] = admin
    for d in _decisions(agent, agent.view["run_id"]):
        _detail(agent, d["id"])
    _summary(agent, agent.alice.id)
    assert agent.db.execute(select(func.count()).select_from(TeachingEvent)).scalar_one() == n   # reading writes nothing


@pytest.mark.parametrize("code,expect", [
    ({"code": "need_families", "have": 1, "need": 3}, "(1 of 3)"),
    ({"code": "steps", "lines": [0, 2]}, "line 1, 3"),
    ({"code": "insufficient_bank", "what": "boundary", "case": "one_node"}, "a list with one node"),
    ({"code": "insufficient_bank", "what": "families", "have": 1, "need": 3}, "the bank has 1, the rule needs 3"),
    ({"code": "need_targeted_counterevidence", "misconception": "move-pointer-not-link", "have": 0, "need": 2,
      "by": "operations"}, "Moving your own pointer"),
])
def test_every_missing_requirement_has_teacher_words(code, expect):
    words = teacher.need_words(code, cases={"one_node": "a list with one node"})
    assert expect in words, words


def test_every_rule_the_policies_can_name_has_teacher_words():
    import ast
    import pathlib
    names = set()
    for f in ("policies.py", "orchestrator.py", "baseline.py", "course.py", "placement.py", "placement_first.py"):
        tree = ast.parse(pathlib.Path("app/services/teaching", f).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "rule" and isinstance(node.value, ast.Constant):
                names.add(node.value.value)
            if (isinstance(node, ast.Dict)):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == "rule" and isinstance(v, ast.Constant):
                        names.add(v.value)
    names.discard(None)
    assert names, "no rule names found"
    from app.services.teaching import tutoring
    names |= {f"mira.{k}" for k in tutoring.LINE_KINDS}            # Mira's own lines in Group B
    assert names <= set(teacher.RULE_WORDS), sorted(names - set(teacher.RULE_WORDS))


def test_every_refusal_and_fallback_reason_has_teacher_words():
    from app.services.teaching import decisions, guards
    assert set(guards.REASONS) | {"orphaned", "not_ready"} <= set(decisions.REASON_SAYS)


def test_the_teachers_sheet_holds_every_line_a_student_can_see(tmp_path):
    import teaching_tool
    from app.services import adaptive_lessons
    from app.services import misconceptions as mc
    from app.services.static_questions import TEMPLATES
    from app.services.teaching import assessment, questions, turns
    from app.services.teaching import orchestrator as orch
    from app.services.teaching import tasks as T
    rows = teaching_tool.student_lines()
    texts = {r["text"] for r in rows}
    want = [t for _, t, _ in turns.LINES.values() if t] + [b for _, _, bs in turns.LINES.values() for _, b in bs]
    want += [*turns.WHY.values(), *questions.REPLIES.values(), *questions.HOW_TO.values(),
             *assessment.SAY_RESULT.values(), *assessment.SAY_RESULT_OPERATION.values(),
             *assessment.SAY_RESULT_SCOPE.values(), *assessment.SAY_RETENTION.values(), *assessment.SAY_PLAN.values(),
             *orch.MILESTONE_SAY.values(), *orch.HOW.values(), *orch.FALLBACK_HINT.values()]
    want += [x for n in T.LAB_TASKS for x in (adaptive_lessons.TASKS[n].prompt, adaptive_lessons.TASKS[n].hint) if x]
    want += [h for t in TEMPLATES.values() for h in (t.get("step_hints") or []) + [t.get("hint")] if h]
    from app.services.teaching import baseline, lesson_teacher
    want += [t for _, _, t, _ in baseline.all_lines()]
    want += [x for pair in lesson_teacher.DEFAULT.values() for x in pair if x] + list(lesson_teacher.TITLE.values())
    want += [label for bs in orch.OFFER_BUTTONS.values() for _, label in bs]
    from app.services.teaching import placement                    # the first lesson's warm-up
    want += [placement.WARM_UP, placement.INTRO.format(n=1), placement.EXAMPLE_LINE, *placement.DONE_TITLE.values(),
             *(f"{t} {baseline.LESSON_HOW}" for t in placement.DONE.values()),
             *placement.LABELS.values(), *placement.AFTER.values()]
    from app.services.teaching import placement_bank, placement_engine, placement_first    # before any unit (TA6.6)
    want += [placement_first.TITLE, placement_first.AGAIN, placement_first.EXAMPLE_LINE, placement_first.GO_ON,
             placement_first.CLOSED, placement_first.DONE, placement_first.CHANGED, placement_first.UNDER_WAY,
             placement_first.CLOSED_NOW, placement_first.SKIPPED_OPEN, placement_first.question_text(1),
             placement_first.QUESTION.format(n=2), placement_first.welcome_text(placement_engine.load()),
             placement_first.welcome({**placement_first.fresh(), "examples": ["th_1"]})[1],
             *placement_first.RESUME.values(),
             *(title for title, _ in placement_first.EXIT.values()),
             *(text for r, (_, text) in placement_first.EXIT.items() if r != placement_engine.MISSING),
             *(label for table in placement_first.LABELS.values() for label in table.values()),
             *(placement_first.EXIT[placement_engine.MISSING][1].format(about=s["about"], say=place["say"])
               for s in placement_engine.load()["start_with"].values() for place in (s, *s.get("unless", ())))]
    from app.services.teaching import learning_path as lp, placement_report       # the profile and the map (TA6.6 C, D)
    want += [x for pair in (*lp.SAYS.values(), *lp.LEAVE.values()) for x in pair]
    want += [x for table in (lp.MOVE, lp.CARD, lp.OFFER, lp.SO_FAR, lp.ASKED_SO_FAR, lp.GOING, lp.OPEN_QUESTION, lp.GO, lp.ABOUT, lp.PROGRESS)
             for x in table.values()]
    want += [lp.PROFILE, lp.LOCKED, lp.COME_BACK, lp.CHECKED, lp.UNKNOWN_UNIT]
    said = placement_report.words()
    want += [said["title"], said["button"], said["preferred"], *said["happened"].values(), *said["nothing"].values(),
             *(x for s in said["skills"].values() for x in s.values()), *(g[k] for g in said["groups"] for k in ("title", "note", "empty")),
             *(x for p in said["places"].values() for x in p["says"].values()), *said["cause"].values()]
    about_them = [r for r in rows if r["key"].startswith("profile:")]
    about_them += [r for r in rows if r["key"] in ("map:suggested", "map:returning", "map:all_done", "map_checked", "map_so_far:one", "map_progress:one")]
    assert len(about_them) > 100 and all(r["risk"] == "high" for r in about_them)     # what it says of a learner is read first
    new = {k: it for k, it in placement_bank.items().items() if placement_bank.is_own(k)}
    assert len(new) == 12
    want += [x for it in new.values() for x in (it["task"]["title"], it["task"]["prompt"],
                                                *(o["label"] for o in it["options"] if "label" in o))]
    from app.services.teaching import next_rules                                  # what comes next (TA6.6 E to G)
    want += [t for _, _, t in next_rules.texts()]
    says = [r for r in rows if r["key"].startswith(("next:reason", "next:mistake", "next:tell", "next:lost", "next:outcome"))]
    assert len(says) > 60 and all(r["risk"] == "high" for r in says)
    assert not [w for w in want if w not in texts]
    assert all(r["why"] for r in rows if r["risk"] == "high")
    assert [r["risk"] for r in rows] == sorted((r["risk"] for r in rows), key=lambda x: x != "high")   # high first
    hints = [r for r in rows if r["key"].startswith(("step_hint:", "op_hint:", "fallback:"))
             or r["key"].endswith(":hint") or r["key"] == "foreign"]
    assert len(hints) > 70 and all(r["risk"] == "high" for r in hints)         # every hint is a high-risk line
    assert {m["id"] for m in teaching_tool.misconception_texts()} == set(mc.CATALOG)
    sheet = tmp_path / "lines.xlsx"
    assert teaching_tool.lines_cmd(sheet) == 0
    from openpyxl import load_workbook
    wb = load_workbook(sheet)
    assert wb.sheetnames == ["Read me", "Lines", "Check questions", "Misconceptions", "Decisions"]
    asked = list(wb["Check questions"].iter_rows(min_row=2, values_only=True))
    assert len(asked) == len(check_bank.items()) and all(all(r[k] not in (None, "") for k in (1, 2, 3, 4, 5, 6, 8, 10)) for r in asked)
    assert any("Not on that sheet" in str(c.value) for c in wb["Read me"]["A"])     # it does not claim to be everything
    assert wb["Lines"].max_row == len(rows) + 1 and wb["Misconceptions"].max_row == len(mc.CATALOG) + 1
    # what a teacher still has to decide about the starting point, the profile and the map (TA6.6)
    todo = teaching_tool.open_decisions()
    assert wb["Decisions"].max_row == len(todo) + 1 and all(d["about"] and d["now"] for d in todo)
    asked = {d["about"] for d in todo}
    for file in (placement_engine.load(), said, next_rules.load()):
        assert {d["about"] for d in file["waits_for_the_teacher"]} <= asked


def test_the_tool_says_what_no_teacher_has_read_yet(agent, capsys):
    import teaching_tool
    teaching_tool.status(agent.db)
    said = capsys.readouterr().out
    for what in ("questions pb1", "rules pr1", "words rp1", "next steps nx1", "Unit 1 short questions ub1"):
        assert f"{what}: DRAFT, not reviewed by a teacher" in said


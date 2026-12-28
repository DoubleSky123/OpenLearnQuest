"""frontend/src/components/teaching/lessonViews.fixtures.json holds real views of a
Group A lesson and of Group B's waits and turns (export_lesson_views.py: the teacher's
demo sandbox, the real orchestrator, rules and guards, no model). lesson.test.js runs
the lesson page's helpers on them.
Replayed here: a difference means a lesson view changed shape or content without
re-running the export (and the page's tests saw the old one)."""
import export_lesson_views as elv


def test_the_lesson_page_fixture_matches_a_fresh_replay():
    assert elv.FIXTURES_PATH.read_text(encoding="utf-8") == elv.render(elv.build()), (
        "lessonViews.fixtures.json is stale: from backend/ run "
        "d:/openLearnquest/venv/Scripts/python.exe export_lesson_views.py, read the diff, then cd frontend && npm test")


def test_the_fixture_covers_every_board_and_every_lesson_moment():
    views = elv.build()["views"]
    kinds = {(v.get("task") or {}).get("kind") for v in views.values()}
    assert {"fill_blank", "find_bug", "ordering"} <= kinds
    assert views["fill_wrong_first"]["effect"]["kind"] == "animation"
    assert views["fill_final_open"]["final_hint"]["answer"]
    assert {"advance", "stay"} <= set(views["unlock"]["actions"])
    assert views["bug_fix_phase"]["task"]["fix_options"]
    assert views["bug_done"]["task"]["explanation"]
    b = elv.build()["b_views"]
    assert b["b_wrong_waiting"]["pending"]["about"] == "wrong_answer" and b["b_wrong_waiting"]["pending"]["wait_ms"]
    assert b["b_wrong_waiting"]["teacher_turn"]["intent"] == "think"
    assert "pending" not in b["b_wrong_answered"]
    assert b["b_question_waiting"]["pending"]["about"] == "question"
    assert b["b_question_answered"]["teacher_turn"]["answers_question"] is True
    w = elv.build()["w_views"]
    assert w["w_welcome"]["placement"]["status"] == "running" and {"start", "help", "skip"} <= set(w["w_welcome"]["actions"])
    assert w["w_example"]["screen"] == "help" and w["w_example"]["help"]["demo"]
    assert w["w_back"]["screen"] == "welcome"
    assert (w["w_first"]["task"]["kind"], w["w_first"]["task"]["purpose"]) == ("lab", "diagnose")
    assert w["w_second"]["task"]["key"] == "D1a" and w["w_second"]["placement"]["asked"] == 1
    assert w["w_done"]["screen"] == "welcome" and w["w_done"]["placement"]["status"] == "finished"
    assert w["w_first_question"]["task"]["kind"] == "fill_blank"
    t = elv.build()["t_views"]                                      # one exercise talked through with Mira
    assert t["t_new"]["thread"] == [] and len(t["t_lost"]["thread"]) > len(t["t_wrong"]["thread"])
    assert t["t_video"]["teacher_turn"]["video"]["url"].startswith("https://www.youtube.com/watch?v=")
    assert t["t_wait"]["teacher_turn"]["text"].startswith("Go ahead.") and "help_id" not in t["t_wait"]["teacher_turn"]
    assert t["t_solution_ready"]["solution"] == {"available": True, "opened": False} and t["t_solution_open"]["solution"]["steps"]
    assert t["t_back"]["teacher_turn"]["text"].startswith("Welcome back.")
    # nothing the page could grade with: no answer key in any view (the final hint and the whole
    # solution, each opened by the student, are the answers a view may hold)
    text = elv.render(elv.build())
    for key in ('"answer_key":', '"correct":', '"bug_line":', '"valid_orders":', '"private_grading":',
                '"misconception', '"tags":'):
        assert key not in text, key

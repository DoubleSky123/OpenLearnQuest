"""tests/fixtures/teaching/ta66_path_views.json: what a page receives of Mira's next steps, and
synthetic learners step by step; ta66Path.fixtures.json: the same for the page's own tests (both
written by export_path_views.py: the real orchestrator, no model). Replayed here: a difference
means a payload changed without the export being re-run and its diff read."""
import json

import pytest

import export_path_views as epv
from app.services.teaching import next_rules, next_step

from test_teaching_events import PRIVATE_KEYS, _keys


@pytest.fixture(scope="module")
def fresh():
    return epv.build()


def test_both_files_match_a_fresh_replay(fresh):
    for path, data in ((epv.FIXTURES_PATH, fresh), (epv.PAGE_PATH, epv.page_part(fresh))):
        assert path.read_text(encoding="utf-8") == epv.render(data), (
            f"{path.name} is stale: from backend/ run ../venv/Scripts/python.exe export_path_views.py and read the diff")


def test_everything_the_page_has_to_draw_is_there(fresh):
    kinds = {v["advice"]["kind"] for v in fresh["views"].values() if v.get("advice")}
    assert kinds == {*next_rules.DECISIONS, "again", None}              # None: while Group B's planner chooses; again: its reason was withdrawn
    assert {v["activity"]["kind"] for v in fresh["views"].values() if v.get("activity")} == {"check", "practice"}
    assert fresh["path"]["waiting"]["next"]["waiting"] and fresh["path"]["ask"]["next"]["ask"]
    assert set(fresh["refused"]["changed"]) == {"detail", "code", "title", "suggestion", "moves"}
    assert list(fresh["views"]["summary"]["outcomes"]) == ["session", "course", "verified", "suggested"]
    assert fresh["versions"] == {"rules": next_rules.VERSION, "step": next_step.VERSION, "orchestrator": fresh["versions"]["orchestrator"]}


def test_nothing_private_and_nothing_that_judges_a_person(fresh):
    for part in ("views", "path", "refused"):
        for name, v in fresh[part].items():
            ended = v.get("screen") == "result" and v["task"]["kind"] == "find_bug"      # a bug that was found and fixed is explained
            assert (PRIVATE_KEYS & set(_keys(v))) <= ({"explanation"} if ended else set()), (part, name)
    words = json.dumps([[v.get("advice"), v.get("outcomes"), v.get("activity")] for v in fresh["views"].values()]
                       + [p["mira"] for p in fresh["path"].values()]).lower()
    for bad in ("mastered", "weak", "smart", "failed", "you are good", "talent"):
        assert bad not in words, bad

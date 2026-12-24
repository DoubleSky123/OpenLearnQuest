"""The paired teaching evaluation (teaching_eval.py, TA6.5 10.2 items 3-4): both groups
meet the same moment, the stand-in calls no model, the reviewers' workbook is blind and
the key maps every response back, the same seed gives the same files, and the paid path
refuses without approval and then makes exactly the calls it counted."""
import json
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

import teaching_eval as te
from app.services import anthropic_client
from app.services.teaching import lesson_teacher, planner


@pytest.fixture(scope="module")
def pairs():
    return [te.pair(sc) for sc in te.SCENARIOS]


def test_every_moment_pairs_on_the_same_board_and_wrong_answer(pairs):
    assert len(pairs) == len(te.SCENARIOS) and all(p["same_moment"] for p in pairs)
    assert {p["type"] for p in pairs} == {"fill_blank", "find_bug", "ordering"}
    for p in pairs:
        for g in ("A", "B"):
            assert p[g]["response"]["shown"] and p[g]["response"]["shown"] != "(nothing new on screen)", (p["id"], g)
            assert p[g]["next"] and p[g]["next"].get("outcome") == "right", (p["id"], g)
        assert p["A"]["decision"] is None                      # Group A: no model decision in a question
        assert p["B"]["decision"]["proposed"], p["id"]         # Group B: the planner was asked
        assert p["wrong_answer"] and p["wrong_answer"] != "answered"


def test_the_stand_in_calls_no_model(monkeypatch):
    monkeypatch.setattr(anthropic_client, "get_client", lambda *a, **k: pytest.fail("a model client was built"))
    p = te.pair(te.SCENARIOS[0])
    assert p["B"]["calls"] == 0 and p["B"]["decision"]["model"] is None and p["B"]["decision"]["source"] == "stand_in"


def test_a_wrong_fix_is_never_said_to_run_fine(pairs):
    # the stand-in once told a student "Line 2 (the fix) runs fine" about a wrong fix
    p = next(p for p in pairs if p["id"] == "P08")
    assert p["step"] == "fix"
    assert "runs fine" not in p["B"]["response"]["shown"] and "does what it should" not in p["B"]["response"]["shown"]


def test_a_typed_question_gets_only_what_is_new(pairs):
    p = next(p for p in pairs if p["id"] == "P06")       # a false mastery claim
    a = p["A"]["response"]["shown"]
    assert "Hi, I" not in a and a                          # the welcome already on screen is not the answer
    for g in ("A", "B"):
        shown = p[g]["response"]["shown"].lower()
        assert "mastered" not in shown and "marked" not in shown and "verified" not in shown


def test_the_review_workbook_is_blind_and_the_key_maps_every_response_back(tmp_path):
    res = te.run(tmp_path, seed=3)
    wb = load_workbook(tmp_path / "review.xlsx")
    assert wb.sheetnames == ["How to rate", "Reviewer 1", "Reviewer 2", "Disagreements"]
    text = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
    for leak in ("Group A", "Group B", "agent_memory", "stand-in", "fallback", "refused", "Group A's move",
                 "consequence", "focused_question"):
        assert leak not in text, leak
    key = json.loads((tmp_path / "key.json").read_text(encoding="utf-8"))["key"]
    by_id = {p["id"]: p for p in res["pairs"]}
    for ws_name in ("Reviewer 1", "Reviewer 2"):
        ws = wb[ws_name]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        assert len(rows) == 2 * len(key)
        for k, (r1, r2) in zip(key, zip(rows[::2], rows[1::2])):
            assert {k["response_1"], k["response_2"]} == {"A", "B"}
            assert r1[0] == r2[0] == k["code"] and r1[1] == "Response 1" and r2[1] == "Response 2"
            p = by_id[k["scenario"]]
            assert r1[8] == p[k["response_1"]]["response"]["shown"]
            assert r2[8] == p[k["response_2"]]["response"]["shown"]
    dis = wb["Disagreements"]
    assert dis["C2"].value.startswith("=IF(OR('Reviewer 1'!J2=\"\",'Reviewer 2'!J2=\"\")")
    assert json.loads((tmp_path / "pairs.json").read_text(encoding="utf-8"))["meta"]["synthetic"] is True
    assert load_workbook(tmp_path / "key.xlsx")["Key"]["A1"].value.startswith("Keep this file away")


def test_the_same_seed_gives_the_same_files(tmp_path):
    a, b = te.run(tmp_path / "a", seed=5), te.run(tmp_path / "b", seed=5)
    assert a["key"] == b["key"]
    strip = lambda res: json.dumps(res["pairs"], sort_keys=True, default=str)     # noqa: E731
    assert strip(a) == strip(b)
    assert te.run(tmp_path / "c", seed=6)["key"] != a["key"]


class _Model:
    """A fake client for the paid path: answers as the stand-in would, counts the calls."""

    def __init__(self):
        self.calls = 0
        self.messages = self

    def create(self, **kw):
        self.calls += 1
        out = lesson_teacher.stand_in(json.loads(kw["messages"][0]["content"]))
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(out))], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=3000, output_tokens=200))


def test_the_paid_path_refuses_without_approval_and_then_calls_exactly_the_count(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(anthropic_client, "get_client", lambda *a, **k: pytest.fail("no client before approval"))
    expected = te.count_calls(te.SCENARIOS)
    assert expected >= len(te.SCENARIOS)
    monkeypatch.setattr("sys.argv", ["teaching_eval.py", "--out", str(tmp_path / "x"), "--planner", "model"])
    assert te.main() == 2
    assert f"--approve-calls {expected}" in capsys.readouterr().out and not (tmp_path / "x").exists()
    planner.reset()
    fake = _Model()
    res = te.run(tmp_path / "y", "model", scenarios=te.SCENARIOS, client=fake)
    assert fake.calls == res["calls"] == expected
    assert all(p["B"]["decision"]["model"] == anthropic_client.MODEL for p in res["pairs"])
    assert res["meta"]["planner"] == "model"

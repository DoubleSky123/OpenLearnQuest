"""The conversation evaluation (mira_conversation_eval.py): what it plays, whose words it shows and
what it may cost. No model is called: a fake client stands in, or the pilot's saved replies."""
import json
import pathlib
import re
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from openpyxl import load_workbook

import mira_conversation_eval as ev
import mira_conversations as talks
from app.services import anthropic_client, curriculum
from app.services.teaching import planner, tutoring

APP = pathlib.Path(ev.__file__).resolve().parent / "app" / "services"


@pytest.fixture(autouse=True)
def _clean():
    yield
    planner.reset()
    tutoring.forget()


class Fake:
    """A client that gives one fixed reply (or raises) and counts."""

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls, self.messages = reply, error, [], self

    def create(self, **kw):
        self.calls.append(kw)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.reply)], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0))


REPLY = json.dumps({"schema_version": "2", "action": "explain", "candidate_id": None, "target_kc": None, "hypotheses": [], "diagnosis": "unclear",
                    "evidence_ids": [], "strategy": "direct_explanation", "reason_code": "answer_question", "reason": "Synthetic.",
                    "expected_observation": "", "delivery": {"title": "A fake reply", "question": None,
                                                             "text": "A name only says where to look. Every node keeps its own arrow until a line changes it."}})


def _words(text):
    return re.findall(r"[a-z']+", text.lower().replace("’", "'"))


def test_no_scripted_sentence_is_known_to_miras_code():
    """She is judged on these conversations, so nothing of them may be written into her rules."""
    code = " ".join(" ".join(_words(p.read_text(encoding="utf-8"))) for p in (*(APP / "teaching").glob("*.py"), APP / "tutor_agent.py"))
    said = [s["ask"] for t in talks.TALKS for s in t["steps"] if "ask" in s]
    assert len(said) > 45
    parts = {" ".join(w[i:i + 6]) for w in map(_words, said) if len(w) > 3 for i in range(max(1, len(w) - 5))}
    known = sorted(p for p in parts if p in code)           # (never `assert x not in code`: pytest would compare the whole code)
    assert known == []


def test_the_set_covers_every_moment_the_pilots_steps_and_the_whole_december_table():
    steps = [s for t in talks.TALKS for s in t["steps"]]
    assert {s["at"] for s in steps if s.get("at")} == set(talks.MOMENTS)
    assert {s["pilot"] for s in steps if s.get("pilot")} >= {*(f"S2-{n}" for n in range(12, 17)), *(f"S3-{n}" for n in range(8, 14))}
    ops = [op for u in curriculum.UNITS for op in u.ops]
    assert len(ops) == 12 and len(talks.matrix(ops)) == 12 * 3 * 2
    assert {t["exercise"]["key"].split(":")[2] for t in talks.TALKS} == set(talks.TYPES)


def test_an_exercise_is_the_same_in_every_run_and_the_pilots_are_the_pilots():
    def same(spec):
        private, public = ev.build(spec)
        return dict(private, question={k: v for k, v in private["question"].items() if k != "id"}), public     # an id is drawn anew, and never shown

    for t in (*talks.TALKS, *talks.matrix(["reverseList"])):
        assert same(t["exercise"]) == same(t["exercise"])
    private, public = ev.build(talks.P2)
    assert [n["value"] for n in public["board"]["initialNodes"]] == [11, 70] and private["question"]["operationValue"] == 73
    assert private["question"]["pseudocode"] == talks.P2["code"]


def test_her_first_line_on_a_new_exercise_is_about_the_one_the_reader_sees():
    talk = next(t for t in talks.TALKS if t["id"] == "S1")
    turn = next(t for t in ev.converse(talk, "rules")["turns"] if "gets the next one" in t["did"])
    assert turn["reply"].startswith(f"Insert {turn['exercise']['value']} at the tail.") and turn["exercise"]["key"] == "op:insertAtTail:fill_blank"


def test_the_servers_own_words_answer_every_step_and_are_called_that():
    done = [ev.converse(t, "rules") for t in talks.TALKS if t["id"] in ("S2", "N1", "N9")]
    turns = [t for c in done for t in c["turns"]]
    assert all(t["reply"] for t in turns if t["did"] != "[leaves the lesson and comes back]")
    assert {t["source"] for t in turns if t["reply"]} == {"rules"}
    s2 = done[0]["turns"]
    assert any("the whole solution" in t["assistance"] for t in s2) and s2[-1]["title"] == "That’s right"
    assert all(a["reply"] != b["reply"] for a, b in zip(s2, s2[1:]))


def test_the_pilots_replies_are_called_recorded_and_the_rest_says_why():
    recorded = json.loads(ev.PILOT.read_text(encoding="utf-8"))["replies"]
    turns = [t for x in talks.TALKS if x["origin"] == "pilot" for t in ev.converse(x, "recorded", recorded=recorded)["turns"]]
    mine = [t for t in turns if t["pilot"]]
    usable = [t for t in mine if t["source"] == "recorded"]
    assert len(mine) == 16 and len(usable) >= 10                 # in the pilot itself 8 of these 16 reached the student
    assert {t["pilot"] for t in usable} >= {"S2-14", "S2-16", "S3-10", "S1-16", "S1-28"}      # all five were thrown away for their form
    why = {t["pilot"]: t["why"] for t in mine if t["source"] == "rules"}
    assert "other_answer" in why["S1-15"] and "their_own_exercise" in why["S3-12"]            # these two for what they say and do
    assert all(t["why"] for t in mine if t["source"] == "rules")
    assert not [t for t in turns if t["source"] == "model"]


def test_the_template_has_the_students_and_no_reply(tmp_path):
    got = ev.run(tmp_path, "template", only="S2,N13")
    saved = json.loads((tmp_path / "mira-conversations-real-model-EMPTY.json").read_text(encoding="utf-8"))
    assert saved["meta"]["source"] == "none" and all(t["did"] for c in saved["conversations"] for t in c["turns"])
    assert not [t for c in saved["conversations"] for t in c["turns"] if t["reply"] or t["title"] or t["video"] or t["why"]]
    wb = load_workbook(got["path"])
    assert "NOT RUN YET" in " ".join(str(c.value) for row in wb["Read me"].iter_rows() for c in row)
    assert "Counts" not in wb.sheetnames
    head = [c.value for c in wb["Conversations"][1]]
    reply = head.index("Mira’s whole reply") + 1
    assert all(wb["Conversations"].cell(row=r, column=reply).value is None for r in range(2, wb["Conversations"].max_row + 1))


def test_nobody_but_a_person_judges(tmp_path):
    got = ev.run(tmp_path, "rules", which="all", only="N13,reverseList-ordering-before,reverseList-ordering-after")
    wb = load_workbook(got["path"])
    ws = wb["Judgements"]
    head = [c.value for c in ws[1]]
    assert sum(any(h.startswith(q) for q in ev.QUESTIONS) for h in head) == 8
    assert all(ws.cell(row=r, column=c).value is None for r in range(2, ws.max_row + 1) for c in range(5, len(head) + 1))
    assert "THE SERVER’S OWN WORDS. No model was called." in wb["Read me"]["B4"].value + str(wb["Read me"]["B5"].value) + str(wb["Read me"]["B3"].value)
    assert wb["Every operation and format"].max_row == 2


def test_a_paid_run_makes_the_calls_it_counted_and_names_the_model(tmp_path, monkeypatch):
    fake = Fake(REPLY)
    monkeypatch.setattr(anthropic_client, "get_client", lambda purpose=None: fake)
    monkeypatch.setattr(anthropic_client, "_left", None)
    n = ev.count(ev.chosen("talks", "N13")[0])["calls"]
    args = ["--source", "model", "--only", "N13", "--out", str(tmp_path)]
    assert ev.main(args) == 2 and ev.main([*args, "--approve-calls", str(n + 1)]) == 2 and not fake.calls
    assert ev.main([*args, "--approve-calls", str(n)]) == 0
    assert len(fake.calls) == n == 3
    saved = json.loads((tmp_path / "mira-conversations-real-model.json").read_text(encoding="utf-8"))
    assert saved["meta"]["model"] == anthropic_client.MODEL and saved["meta"]["calls"] == n
    assert [t["source"] for t in saved["conversations"][0]["turns"]].count("model") >= 1


@pytest.mark.parametrize("status", [400, 401, 404])
def test_a_refused_first_call_ends_the_paid_run(tmp_path, status):
    request = httpx.Request("POST", "https://example.invalid")
    kind = {400: anthropic.BadRequestError, 401: anthropic.AuthenticationError, 404: anthropic.NotFoundError}[status]
    fake = Fake(error=kind("no", response=httpx.Response(status, request=request), body=None))
    got = ev.run(tmp_path, "model", client=fake)
    assert len(fake.calls) == 1 and got["stopped"] and got["done"] == []


def test_a_provider_that_keeps_failing_ends_the_paid_run(tmp_path):
    request = httpx.Request("POST", "https://example.invalid")
    fake = Fake(error=anthropic.InternalServerError("no", response=httpx.Response(500, request=request), body=None))
    got = ev.run(tmp_path, "model", client=fake)
    assert got["stopped"] and len(fake.calls) < 12


def test_plain_goes_without_the_enforced_form(tmp_path):
    for plain in (False, True):
        fake = Fake(REPLY)
        ev.run(tmp_path, "model", only="N13", client=fake, plain=plain)
        assert all(bool((c.get("output_config") or {}).get("format")) is not plain for c in fake.calls)

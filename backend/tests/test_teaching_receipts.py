"""What a page of the learning path said is on record as it was said (receipts.py): the profile
that was on screen, the suggestion a unit was chosen against. Through the real routes.

Both were once worked out again, from the state at the moment of the second request or from the
words of the browser. So a learner who saw no explanation was recorded as having read one, and a
suggestion that was never made was recorded as taken. Each test here is one way that happened or
could: the state changed in between, the page is old, sent twice, somebody else's, or made up.

A receipt shows that the server made a page. That it was on screen is the browser's word, here too.
"""
import base64
import json
import uuid
from datetime import timedelta

import pytest

from app.config import settings
from app.models.teaching import TeachingEvent
from app.services.teaching import events as ev
from app.services.teaching import placement_report, receipts

from placement_walk import agree, choose, course_untouched, facts, place, walk
from test_teaching_events import agent  # noqa: F401  (a fixture)
from test_teaching_lesson import solve
from test_teaching_withdrawn import shown, withdraw

UNVERIFIED, AGAIN = {"recorded": False, "why": "unverified"}, {"recorded": False, "why": "again"}
D2_TOLD = placement_report.words()["happened"]["lab:D2"]


@pytest.fixture(autouse=True)
def _the_whole_path(monkeypatch):
    monkeypatch.setattr(settings, "tutor_agent_placement", "first")
    monkeypatch.setattr(settings, "tutor_agent_map", "open")


def get(s, page):
    r = s.client.get(f"/api/teaching/me/{page}")
    assert r.status_code == 200, r.text
    return r.json()


def confirm(s, receipt, request_id=None):
    r = s.client.post("/api/teaching/me/placement/shown", json={"request_id": request_id or str(uuid.uuid4()), "receipt": receipt})
    assert r.status_code == 200, r.text
    return r.json()


def told(s):
    return [e.payload for e in facts(s, "profile_shown")]


def kept(s):
    """What the last opened lesson keeps of the map."""
    return facts(s, "run_started", "unit_chosen")[-1].payload["map"]


def placed(s, does=None):
    place(s)
    walk(s, does or {})


# ── the profile that was on screen ─────────────────────────────────────────────

def test_a_profile_that_explained_nothing_is_never_on_record_as_an_explanation(agent):
    """The review's case: read during a check, confirmed after another tab ended the check."""
    placed(agent, {"D2": "wrong"})
    agree(agent, "challenge", goal="KC03")
    agent.act("start")
    page = get(agent, "placement")
    assert D2_TOLD not in json.dumps(page, ensure_ascii=False)
    choose(agent, "insertAtHead")                                       # the other tab: the check is over
    assert D2_TOLD in json.dumps(get(agent, "placement"), ensure_ascii=False)
    assert confirm(agent, page["receipt"]) == {"recorded": True}
    (said,) = told(agent)
    assert (said["explained"], said["skills"]) == ([], [])


def test_a_profile_that_explained_is_on_record_as_that_also_when_a_check_has_begun(agent):
    """The other way round. It matters more: the check's answers come after the explanation."""
    placed(agent, {"D2": "wrong"})
    page = get(agent, "placement")
    agree(agent, "challenge", goal="KC03")
    agent.act("start")
    assert confirm(agent, page["receipt"]) == {"recorded": True}
    (said,) = told(agent)
    assert (said["explained"], said["skills"]) == (["lab:D2"], ["KC03"])
    issued = [e.seq for e in facts(agent, "item_issued") if e.seq > said["as_of_seq"]]
    assert issued and max(issued) < facts(agent, "profile_shown")[-1].seq       # confirmed after the question, read before it


@pytest.mark.parametrize("read_first", [True, False])
def test_an_answer_withdrawn_in_between_does_not_change_what_was_read(agent, read_first):
    placed(agent, {"D2": "wrong"})
    page = get(agent, "placement") if read_first else None
    withdraw(agent, *shown(agent, "D2"))
    page = page or get(agent, "placement")
    assert confirm(agent, page["receipt"]) == {"recorded": True}
    (said,) = told(agent)
    assert said["explained"] == (["lab:D2"] if read_first else [])
    assert said["suggestion"].endswith(":front:mixed" if read_first else ":compose:all_right")


def test_one_page_is_on_record_once_whatever_was_said_since(agent, monkeypatch):
    placed(agent, {"D2": "wrong", "P08": "wrong"})
    first = get(agent, "placement")["receipt"]
    rid = str(uuid.uuid4())
    assert confirm(agent, first, rid) == {"recorded": True}
    assert confirm(agent, first, rid) == AGAIN == confirm(agent, first)                 # sent again, or a second time
    withdraw(agent, *shown(agent, "D2"))
    second = get(agent, "placement")["receipt"]
    assert confirm(agent, second) == {"recorded": True}
    assert confirm(agent, first) == AGAIN                                               # late, over what came after it
    later = ev.now() + timedelta(days=3)
    monkeypatch.setattr(ev, "now", lambda: later)
    assert confirm(agent, first) == AGAIN == confirm(agent, second)                     # an hour later is no new page
    assert [p["explained"] for p in told(agent)] == [["lab:D2", "pb:P08"], ["pb:P08"]]


def test_the_other_tabs_page_adds_nothing_unless_an_answer_came_between(agent):
    """Two tabs say the same within the hour: once. But when the page confirmed last was read
    before something the learner did, and the other after it, then only the first one shows that
    the explanation came before what they did."""
    placed(agent, {"D2": "wrong"})
    one, two = get(agent, "placement")["receipt"], get(agent, "placement")["receipt"]
    assert one != two
    assert confirm(agent, two) == {"recorded": True} and confirm(agent, one) == AGAIN
    choose(agent, "sortList")
    agent.act("start")
    early = get(agent, "placement")["receipt"]
    assert confirm(agent, early) == AGAIN                                               # nothing new was said


def test_a_page_read_before_an_answer_is_not_covered_by_one_read_after_it(agent):
    placed(agent, {"D2": "wrong"})
    before = get(agent, "placement")["receipt"]
    choose(agent, "sortList")
    agent.act("start")
    solve(agent)
    after = get(agent, "placement")["receipt"]
    assert confirm(agent, after) == confirm(agent, before) == {"recorded": True}
    late, early = told(agent)
    answered = [e.seq for e in facts(agent, "answer_graded") if e.instance_id == facts(agent, "item_closed")[-1].instance_id]
    assert early["explained"] == late["explained"] and early["as_of_seq"] < min(answered) < late["as_of_seq"]
    assert early["issued_at"] < late["issued_at"]


def test_a_record_from_before_the_receipts_vouches_for_nothing(agent):
    placed(agent, {"D2": "wrong"})
    page = get(agent, "placement")["receipt"]
    confirm(agent, page)
    old = facts(agent, "profile_shown")[-1]
    old.payload = {k: v for k, v in old.payload.items() if k not in ("receipt", "as_of_seq", "issued_at")}
    agent.db.commit()
    assert confirm(agent, page) == {"recorded": True}


def test_nothing_is_recorded_for_a_page_the_server_did_not_make(agent):
    placed(agent, {"D2": "wrong"})
    page, plan = get(agent, "placement"), get(agent, "path")
    version, body, signed = page["receipt"].split(".")
    held = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    held["says"]["explained"] = []                                                      # "I was told nothing"
    forged = base64.urlsafe_b64encode(json.dumps(held).encode()).decode().rstrip("=")
    n = len(facts(agent))
    for no in (f"{version}.{forged}.{signed}", f"{version}.{body}.{signed[:-1]}", f"{version}.{body}.", f"{version}.{body}",
               f"rc0.{body}.{signed}", page["receipt"] + "=", "none", page["attempt"], "rc1.….…", plan["receipt"]):
        assert confirm(agent, no) == UNVERIFIED, no
    agent.current["user"] = agent.bob
    assert confirm(agent, page["receipt"]) == UNVERIFIED and facts(agent) == []         # another learner's page
    agent.current["user"] = agent.alice
    assert len(facts(agent)) == n
    assert confirm(agent, page["receipt"]) == {"recorded": True}
    course_untouched(agent)


def test_a_page_of_a_record_that_is_gone_is_not_known(agent):
    """A test account that was cleared: the answers behind the page are not there any more."""
    placed(agent, {"D2": "wrong"})
    page, plan = get(agent, "placement")["receipt"], get(agent, "path")["receipt"]
    from clear_user_data import clear
    clear(agent.db, agent.alice.id)
    assert confirm(agent, page) == {"recorded": False, "why": "gone"} and facts(agent) == []
    choose(agent, "insertAtHead", receipt=plan)
    assert (kept(agent)["shown"], kept(agent)["receipt"], kept(agent)["followed"]) == ("unknown", "unverified", None)


def test_a_receipt_is_for_one_learner_one_place_and_one_secret(monkeypatch):
    who = {"user_id": "u1", "module_id": "singly", "scope": "agent_practice"}
    token = receipts.seal(receipts.MAP, {"suggestion": None}, **who, as_of_seq=4, at="2026-12-26T10:00:00")
    page = receipts.read(token, receipts.MAP, **who)
    assert (page.says, page.as_of_seq, page.at) == ({"suggestion": None}, 4, "2026-12-26T10:00:00")
    assert receipts.read(token, receipts.PROFILE, **who) is None
    for other in ({"user_id": "u2"}, {"module_id": "doubly"}, {"scope": "x"}):
        assert receipts.read(token, receipts.MAP, **{**who, **other}) is None
    assert receipts.read(None, receipts.MAP, **who) is receipts.read("x" * 9000, receipts.MAP, **who) is None
    monkeypatch.setattr(settings, "secret_key", "another")
    assert receipts.read(token, receipts.MAP, **who) is None


# ── the suggestion a unit was chosen against ───────────────────────────────────

def test_a_suggestion_that_was_never_made_is_not_taken(agent):
    """The review's case: everything right, Unit 5 suggested, and a request that names the
    learner's own attempt, Unit 1 and a reason that exists."""
    placed(agent)
    page = get(agent, "path")
    s = page["suggestion"]
    assert (s["unit"], s["reason_code"]) == ("compose", "all_right")
    choose(agent, "insertAtHead", receipt=f"{s['attempt']}:front:need")
    assert (kept(agent)["shown"], kept(agent)["receipt"]) == ("unknown", "unverified")
    assert (kept(agent)["suggested"], kept(agent)["followed"], kept(agent)["issued"]) == (None, None, None)
    assert kept(agent)["now"]["unit"] == "compose"                      # what the server suggests is on record, as that


def test_every_word_about_the_page_that_cannot_be_checked_is_unknown(agent):
    placed(agent)
    page, profile = get(agent, "path"), get(agent, "placement")
    version, body, signed = page["receipt"].split(".")
    held = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    held["says"]["suggestion"].update(unit="front", reason_code="need")
    forged = base64.urlsafe_b64encode(json.dumps(held).encode()).decode().rstrip("=")
    for op, no in zip(("insertAtHead", "insertAtTail") * 3,
                      (f"{version}.{forged}.{signed}", page["suggestion"]["ref"], "none", profile["receipt"], "<b>hello</b>", None)):
        choose(agent, op, **({"receipt": no} if no else {}))
        assert (kept(agent)["shown"], kept(agent)["suggested"], kept(agent)["followed"]) == ("unknown", None, None), no
        assert kept(agent)["receipt"] == ("unverified" if no else "missing")
        assert "hello" not in json.dumps(kept(agent))
    agent.current["user"], agent.view = agent.bob, {}
    choose(agent, "sortList", receipt=page["receipt"])                  # another learner's map
    assert (kept(agent)["shown"], kept(agent)["followed"]) == ("unknown", None)


@pytest.mark.parametrize("op, followed", [("insertAtHead", True), ("sortList", False)])
def test_an_older_suggestion_that_was_made_counts_as_what_was_on_the_page(agent, op, followed):
    placed(agent, {"D2": "wrong"})
    page = get(agent, "path")
    withdraw(agent, *shown(agent, "D2"))                                # by now it is Unit 5
    choose(agent, op, receipt=page["receipt"])
    k = kept(agent)
    assert (k["shown"], k["receipt"], k["followed"]) == ("other", "verified", followed)
    assert (k["suggested"]["unit"], k["now"]["unit"]) == ("front", "compose")
    assert k["issued"]["as_of_seq"] < facts(agent, "evidence_invalidated")[-1].seq and k["issued"]["at"]


def test_another_unit_while_mira_offered_that_unit_can_be_told_from_passing_her_suggestion_over(agent):
    """The suggestion stays marked on its card until its unit is practised, but once a lesson was
    done elsewhere Mira offers to go on there. Her own button is no refusal of anything she said."""
    placed(agent, {"D2": "wrong"})
    choose(agent, "deleteEntireList", receipt=get(agent, "path")["receipt"])
    assert (kept(agent)["followed"], kept(agent)["mira"]) == (False, "suggested")
    agent.act("start")
    solve(agent)
    choose(agent, "sortList")                                           # opened, and left on its first screen
    plan = get(agent, "path")
    assert plan["suggestion"]["unit"] == "front" and plan["mira"]["kind"] == "returning"
    assert plan["mira"]["moves"][0]["operation"] == "sortList"
    choose(agent, "detectCycle", receipt=plan["receipt"])
    assert (kept(agent)["followed"], kept(agent)["mira"]) == (False, "returning")


def test_what_a_profile_says_a_learner_did_states_no_rule():
    """Those lines are on the page during a check too, and `explained` does not name them."""
    did = [s["did"] for s in placement_report.words()["skills"].values()]
    assert not [d for d in did if "changes no" in d or "only" in d.split() or "never" in d.split()]


def test_a_map_without_a_suggestion_was_neither_taken_nor_refused(agent):
    page = get(agent, "path")
    assert page["suggestion"] is None
    placed(agent)                                                       # another tab finds the starting point meanwhile
    choose(agent, "insertAtHead", receipt=page["receipt"])
    k = kept(agent)
    assert (k["shown"], k["receipt"], k["suggested"], k["followed"]) == ("none", "verified", None, None)
    assert k["now"]["unit"] == "compose"


def test_a_receipt_opens_no_unit_and_reading_a_page_makes_no_record(agent, monkeypatch):
    placed(agent)
    n = agent.db.query(TeachingEvent).count()
    page = get(agent, "path")
    get(agent, "placement")
    assert agent.db.query(TeachingEvent).count() == n
    monkeypatch.setattr(settings, "tutor_agent_map", "ordered")
    r = agent.client.post("/api/teaching/runs", json={"request_id": str(uuid.uuid4()), "intent": "lesson",
                                                      "focus": {"operation": "sortList"}, "receipt": page["receipt"]})
    assert r.status_code == 409 and agent.db.query(TeachingEvent).count() == n


def test_the_same_request_again_is_the_same_answer(agent):
    placed(agent)
    body = {"request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": "sortList"},
            "receipt": get(agent, "path")["receipt"]}
    first, again = (agent.client.post("/api/teaching/runs", json=body).json() for _ in range(2))
    assert again["replayed"] and again["run_id"] == first["run_id"] and len(facts(agent, "unit_chosen")) == 1
    other = agent.client.post("/api/teaching/runs", json={**body, "receipt": get(agent, "path")["receipt"]})
    assert other.status_code == 422                                     # one id, another page: another request

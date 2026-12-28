"""Then and now on the learning profile, and one word for one thing on every page (TA6.6)."""
import copy
import re
from types import SimpleNamespace

import pytest

from app.services.teaching import assessment, baseline, learning_path, next_rules, placement_report, standing, tally

from teaching_streams import Stream

W = placement_report.words()
NAME = {kc: v["name"] for kc, v in W["skills"].items()}
START = {"KC07": "needs_practice", "KC06": "worth_checking", "KC03": "demonstrated"}


def found(words=W, **groups):
    table = {kc: {"group": g, "wrong": 2 if g == "needs_practice" else 1 if g == "worth_checking" else 0, "unsure": 0}
             for kc, g in (groups or START).items()}
    return SimpleNamespace(words=words, table=table, log=[{"item": kc} for kc in table], bank={kc: {"skill": kc} for kc in table})


def judgement(result="provisional", *missing, retention=None):
    return {"result": result, "missing": [m if isinstance(m, dict) else {"code": m} for m in missing],
            "codes": [m["code"] if isinstance(m, dict) else m for m in missing], "retention": retention or {"status": "not_verified"}}


def helped(n=3, **more):
    """The tally of that many answers, right with help."""
    return dict(tally.empty(), answers=n, came=["help"] * bool(n), ever=bool(n), **more)


def since(judged, answers=None, words=W, start=None, short=(), rows=(), checked_at=None, corrected=()):
    whole = {kc: helped(n) for kc, n in (answers or {kc: 3 for kc in judged}).items()}
    return standing.since(found(words, **(start or {})), {"judgements": judged, "pstate": {"whole": {"skills": whole}}, "ledger": {"rows": list(rows)}},
                          day=lambda at: str(at)[:10], short=short, checked_at=checked_at, corrected=corrected)


def row(page, kc="KC07"):
    rows = page["rows"] + ((page["also"] or {}).get("rows") or [])
    return next((r for r in rows if r["name"] == NAME[kc]), None)


NOT_DUE = {"status": "not_due", "due_at": "2026-12-30T10:00:00"}
DUE = {"status": "due", "due_at": "2026-12-20T10:00:00"}
RETAINED = {"status": "retained", "due_at": "2026-12-20T10:00:00", "retained_at": "2026-12-28T10:00:00"}


def test_nothing_to_compare_before_the_first_lesson():
    assert since({}, answers={}) is None
    assert since({"KC07": judgement("unknown")}, answers={"KC07": 0}) is None


MISSED = [{"id": "le_1", "seq": 20}]                      # the last answer that went wrong


def missed(*missing, **more):
    return dict(judgement("needs_check", *missing, **more), coverage={"failure": "le_1"})


@pytest.mark.parametrize("judged, code, later, improved", [
    (judgement("learning"), "practising", None, False),                                                # right with help only
    (judgement("learning", {"code": "need_after_failure", "have": 0, "need": 2}), "open", None, False),    # missed, nothing since
    (judgement("provisional", {"code": "need_after_failure", "have": 1, "need": 2}), "some", None, False),      # on the way: not improved yet
    (judgement("provisional", "need_families"), "some", None, False),
    (judgement("provisional", {"code": "insufficient_bank", "what": "facets"}), "some", None, False),
    (judgement("verified", retention=NOT_DUE), "checked", "not_due", True),
    (judgement("verified", retention=DUE), "checked", "due", True),
    (judgement("verified", retention=RETAINED), "checked", "retained", True),
    (judgement("needs_check", {"code": "need_after_failure", "have": 0, "need": 2}, retention=RETAINED), "again", None, False),  # missed later
    (judgement("needs_check", {"code": "recheck_due", "window_days": 30}), "again", None, False),       # too long ago
    (judgement("needs_check", "need_families"), "again", None, False),                                  # an answer was taken out
])
def test_each_stage_has_its_own_words(judged, code, later, improved):
    page = since({"KC07": judged})
    r = row(page)
    assert r["now"]["code"] == code and r["now"]["label"] == standing.LABEL[code] and r["improved"] is improved
    assert (r["later"] or {}).get("code") == later and r["better"] == {"checked": "Improved", "some": "On the way"}.get(code)
    assert r["start"] == {"code": "needs_practice", "label": "Needs practice"}, "where they started never changes"


def test_why_it_is_worth_another_look_is_said_and_a_correction_is_not_their_mistake():
    def text(j, **more):
        return row(since({"KC07": j}, rows=MISSED, checked_at={"KC07": 10}, **more))["now"]["text"]
    wrong = text(missed({"code": "need_after_failure", "have": 0, "need": 2}))
    old = text(judgement("needs_check", {"code": "recheck_due", "window_days": 30}))
    corrected = text(judgement("needs_check", "need_families"), corrected={"KC07"})
    assert "went wrong since" in wrong and "a while ago" in old and "not your mistake" in corrected
    assert len({wrong, old, corrected}) == 3


def test_our_mistake_is_only_named_when_there_was_one():
    """A later check on another planted bug went wrong, and two new questions right since: what is missing
    is one kind of question. Nothing was withdrawn."""
    j = missed("need_facets")
    part = row(since({"KC07": j}, rows=MISSED, checked_at={"KC07": 10}))["now"]["text"]
    assert "went wrong since" in part and "our questions" not in part
    neither = row(since({"KC07": judgement("needs_check", "need_facets")}, checked_at={"KC07": 10}))["now"]["text"]
    assert "went wrong" not in neither and "not your mistake" not in neither and "new question" in neither
    other = row(since({"KC07": judgement("needs_check", "need_facets")}, checked_at={"KC07": 10}, corrected={"KC03"}))["now"]["text"]
    assert other == neither, "a question about another skill was withdrawn"


def test_a_checked_skill_says_when_it_went_wrong_where_the_rubric_does_not_count_it():
    whole = {"KC07": dict(helped(6), open={"missed": {"n": 1}})}
    page = standing.since(found(), {"judgements": {"KC07": judgement("verified", retention=NOT_DUE)}, "pstate": {"whole": {"skills": whole}}}, day=str)
    r = row(page)
    assert r["now"]["code"] == "checked" and "went wrong in another exercise since" in r["now"]["text"]


def test_a_check_that_fell_with_a_withdrawn_answer_is_not_called_a_miss():
    """There was a miss, but before the check: what changed is that our question was found faulty."""
    fell = dict(judgement("needs_check", {"code": "need_after_failure", "have": 1, "need": 2}), coverage={"failure": "le_1"})
    now = {"judgements": {"KC07": fell}, "pstate": {"whole": {"skills": {"KC07": helped(5)}}}, "ledger": {"rows": [{"id": "le_1", "seq": 20}]}}

    def text(checked_at):
        return row(standing.since(found(), now, day=str, checked_at=checked_at, corrected={"KC07"}))["now"]["text"]
    assert "not your mistake" in text({"KC07": 60}) and "went wrong since" in text({"KC07": 10})


# ── what is said of the answers is what happened (sd2) ─────────────────────────

FILL, SAVE = "op:removeAtHead:fill_blank", "line0"         # saving the old head: KC07


class Lesson:
    """Answers on one skill, as the lessons put them on record. The step is asked in several operations, and in
    a bug hunt, so that each question can be a new one."""
    NEW = [("op:removeAtHead:fill_blank", "line0", 0), ("op:removeAtTail:fill_blank", "line2", 2), ("op:removeAtPosition:fill_blank", "line2", 2),
           ("op:deleteEntireList:fill_blank", "line1", 1)]

    def __init__(self):
        self.s, self.n, self.asked = Stream(), 0, []

    def ask(self, *outcomes, hint=False, seen=0, read=False):
        """One new question: its answers in turn."""
        if read:
            self.s.add("profile_shown", {"as_of_seq": len(self.s.events), "issued_at": self.s.t.isoformat(), "receipt": f"r{self.n}", "skills": ["KC07"]})
        item, target, line = self.NEW[self.n]
        self.n += 1
        inst = self.s.issue(item, [target])
        self.asked.append(inst)
        helps = [self.s.help(inst, target, item_key=item, covers=[target], step=line)] if hint else []
        for i, outcome in enumerate(outcomes, 1):
            self.s.answer(inst, item, target, outcome, attempt=i, prior=seen, helps=helps, step=line)
        self.s.close(inst, "missed")
        return self

    def later(self, days=1.1):
        self.s.wait(24 * days)
        return self

    def withdraw(self, n):
        self.s.add("evidence_invalidated", {"instance_ids": [self.asked[n]], "reason": "two right answers"})
        return self

    def now(self, corrected=()):
        r = assessment.replay(self.s.events)
        judged = assessment.judge_all(self.s.t.isoformat(), len(self.s.events), r.pstate, r.led, r.prior)
        state = {"judgements": judged, "pstate": r.pstate, "ledger": r.led}
        page = standing.since(found(), state, day=str, corrected=corrected, short={"KC01"})
        return row(page)["now"], page


W_, R_ = "wrong", "correct"
WENT = [
    # nothing yet
    ("nothing yet", lambda x: x, "none", "Nothing in your lessons shows this yet."),
    ("left unanswered", lambda x: x.ask("unsure"), "none", "Nothing in your lessons shows this yet."),
    ("the only answer was taken out", lambda x: x.ask(R_).withdraw(0), "none", "Nothing in your lessons shows this yet."),
    # wrong answers only: nothing came right, in whatever way it was wrong
    ("one miss", lambda x: x.ask(W_), "open", "It has not come right yet. You can try again, and a hint is there if you want one."),
    ("a miss after the explanation", lambda x: x.ask(W_, read=True), "open", "It has not come right yet. "),
    ("two misses in one question", lambda x: x.ask(W_, W_), "open", "It has not come right yet. "),
    ("wrong with a hint", lambda x: x.ask(W_, hint=True), "open", "It has not come right yet. "),
    ("wrong on a question seen before", lambda x: x.ask(W_, seen=1), "open", "It has not come right yet. "),
    ("the right one was taken out", lambda x: x.ask(W_, read=True).ask(R_, hint=True).withdraw(1), "open", "It has not come right yet. "),
    # right, and how
    ("with a hint", lambda x: x.ask(R_, hint=True), "practising", "You got it right with help. A new one on your own comes next."),
    ("a hint after a miss", lambda x: x.ask(W_, R_, hint=True), "practising", "You got it right with help. "),
    ("on another try, after the explanation", lambda x: x.ask(W_, R_, read=True), "practising", "You got it right after another try. "),
    ("soon after the explanation", lambda x: x.ask(R_, read=True), "practising", "You got it right soon after it was explained. "),
    ("on a question seen before", lambda x: x.ask(R_, seen=1), "practising", "You got it right on a question you had seen before. "),
    ("in three ways", lambda x: x.ask(R_, seen=1).ask(R_, read=True).ask(R_, hint=True), "practising",
     "You got it right with help, on a question you had seen before and soon after it was explained. "),
    ("the miss was taken out", lambda x: x.ask(W_).ask(R_, hint=True).withdraw(0), "practising", "You got it right with help. "),
    # it went wrong and nothing has shown it since
    ("right, then wrong", lambda x: x.ask(R_, read=True).ask(W_), "open", "It went wrong in a lesson. A new question will show how it goes now."),
    ("a miss, then another try", lambda x: x.ask(W_, R_), "open", "It went wrong in a lesson, then you got it right after another try. "),
    ("a miss, then a hint", lambda x: x.ask(W_).ask(R_, hint=True), "open", "It went wrong in a lesson, then you got it right with help. "),
    ("right with help, then a miss of one's own", lambda x: x.ask(R_, hint=True).later().ask(W_), "open", "It went wrong in a lesson. "),
    # some of it on one's own
    ("one of one's own", lambda x: x.ask(R_), "some", "Right on your own in part of the exercises. "),
    ("a miss, then one of one's own", lambda x: x.ask(W_).later().ask(R_), "some", "Right on your own in part of the exercises. "),
    ("one of one's own, then a hint", lambda x: x.ask(R_).ask(R_, hint=True), "some", "Right on your own in part of the exercises. "),
]


@pytest.mark.parametrize("went, code, text", [x[1:] for x in WENT], ids=[x[0] for x in WENT])
def test_the_profile_says_what_happened_and_no_more(went, code, text):
    now, page = went(Lesson()).now()
    assert now["code"] == code and now["text"].startswith(text), now
    assert now["label"] == standing.LABEL[code]
    if code != "some":
        assert "were right" not in page["text"] and "was right" not in page["text"], page["text"]


@pytest.mark.parametrize("answers", [(a, b, c) for a in (0, 1, 2) for b in (0, 1, 2) for c in (0, 1, 2)])
@pytest.mark.parametrize("read", [False, True])
def test_right_is_only_said_when_something_was_right(answers, read):
    """Every mix of three questions, each wrong, wrong then right, or right with a hint."""
    x = Lesson()
    for n in answers:
        x.ask(*((W_,), (W_, R_), (R_,))[n], hint=n == 2, read=read)
    now, _ = x.now()
    came_right = any(answers)
    assert ("right" in now["text"].replace("not come right", "")) <= came_right, now
    assert (standing.SAY["open:wrong"] == now["text"]) is (not came_right), now
    assert not re.search(r"right .*on your own(?! comes next)", now["text"]), now
    assert "{" not in now["text"]


def test_how_it_came_right_is_kept_answer_by_answer():
    """The same from the facts one by one and from the whole list, and a wrong answer begins anew."""
    t = tally.empty()
    assert (t["came"], t["ever"]) == ([], False)
    e = {"seq": 1, "cls": "assisted", "why": "help_before", "instance": "a", "op": "removeAtHead", "family": "f", "item": FILL, "target": SAVE,
         "at": "2026-12-27T10:00:00", "mids": [], "run": "r", "purpose": "practice"}
    kinds = [("assisted", "help_before", ["help"]), ("corrected", "seen_before", ["help", "again"]), ("corrected", "seen_before", ["help", "again"]),
             ("diagnostic", "prediction", ["help", "again"]), ("after_example_wrong", "after_profile", []), ("corrected", "not_first_attempt", ["retry"]),
             ("after_example", "after_profile", ["retry", "told"]), ("independent_correct", None, ["retry", "told", "own"]), ("independent_wrong", None, [])]
    skills = {}
    for n, (cls, why, came) in enumerate(kinds, 1):
        tally.add(skills, "KC07", dict(e, seq=n, cls=cls, why=why, instance=f"i{n}"))
        assert skills["KC07"]["came"] == came and skills["KC07"]["ever"], (cls, why)
    assert set(standing.HOW) == set(tally.WAYS)


def test_the_summary_counts_only_what_its_rows_say():
    page = since({"KC07": judgement("verified", retention=RETAINED), "KC06": judgement("provisional", "need_families"), "KC03": judgement("learning")})
    assert page["text"] == ("At the start, two topics were not clear yet. One of them is checked now. One more was right on your own. "
                            "One was still right in a later review.")
    none = since({"KC07": judgement("learning"), "KC06": judgement("learning")})
    assert "You are working on it" in none["text"] and "checked now" not in none["text"]
    fine = since({"KC03": judgement("verified", retention=NOT_DUE)}, start={"KC03": "demonstrated"})
    assert fine["rows"] == [] and fine["text"] == "At the start, no topic clearly needed work."
    assert fine["checked"] == f"Also checked since then: {NAME['KC03']}."


def test_something_that_was_fine_and_went_wrong_since_is_not_hidden():
    page = since({"KC07": judgement("verified", retention=NOT_DUE),
                  "KC03": judgement("learning", {"code": "need_after_failure", "have": 0, "need": 2})})
    assert [r["name"] for r in page["also"]["rows"]] == [NAME["KC03"]]
    assert page["also"]["rows"][0]["start"]["code"] == "demonstrated"


def test_a_topic_of_several_skills_is_as_far_as_its_weakest_one():
    words = copy.deepcopy(W)
    words["skills"]["KC07"]["skills"] = ["KC07", "KC09"]
    part = since({"KC07": judgement("verified", retention=RETAINED), "KC09": judgement("learning")}, words=words)
    assert row(part)["now"]["code"] == "practising" and row(part)["later"] is None and not row(part)["improved"]
    never = since({"KC07": judgement("verified", retention=RETAINED), "KC09": judgement("unknown")}, answers={"KC07": 4, "KC09": 0}, words=words)
    assert row(never)["now"]["code"] == "none"
    both = since({"KC07": judgement("verified", retention=RETAINED), "KC09": judgement("verified", retention=DUE)}, words=words)
    assert row(both)["now"]["code"] == "checked" and row(both)["later"]["code"] == "due", "one of them has yet to be reviewed"


def test_short_questions_are_practice_and_check_nothing():
    page = since({}, answers={}, short={"KC07"})
    r = row(page)
    assert r["now"]["code"] == "practising" and "practice only" in r["now"]["text"] and not r["improved"]


def _texts():
    out = [(f"standing:{k}", t) for _, k, t in standing.texts()]
    out += [(f"map:{k}", " ".join(t)) for k, t in learning_path.SAYS.items()]
    out += [(k, t) for k, t in assessment.SAY_RESULT.items()]
    out += [("mastery_news", " ".join(baseline.mastery_news(c, j))) for j in (None, {"result": "verified"}, {"result": "provisional"})
            for c in ({"operation": "insertAtHead", "mastered": True, "mastered_before": False},
                      {"operation": "removeAtHead", "mastered": True, "mastered_before": False, "unit_mastered": True, "unit_mastered_before": False,
                       "unit": "front", "unit_title": "Work at the front"})]
    out += [("rules", str(next_rules.words()))]
    return out


def test_no_page_says_mastered_and_no_line_shows_a_code():
    for where, text in _texts():
        assert not re.search(r"master(ed|y)?\b", text, re.I), (where, text)
        if where != "rules":
            assert not re.search(r"\bKC\d|provisional|verified|rubric|evidence", text), (where, text)


def test_done_says_whether_it_is_checked():
    credit = {"operation": "removeAtHead", "mastered": True, "mastered_before": False}
    title, text = baseline.mastery_news(credit, {"result": "provisional"})
    assert title.endswith(": done") and "not checked yet" in text
    title, text = baseline.mastery_news(credit, {"result": "verified"})
    assert title.endswith(": done") and "is checked too" in text and "not checked" not in text

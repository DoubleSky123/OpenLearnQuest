"""Tutor Agent TA2: misconception evidence (doc 4.4) in the projection.

Only where an option showing m was on offer (no opportunity, no evidence; an option
that was not offered can never count as avoided); a wrong pick tagged m supports m
once per item, however often it is repeated; a pick carrying two tags supports both,
marked ambiguous; two different items make it active; a counter is strong only when
independent and from a family no support came from; picked-then-corrected is not a
counter; the old diagnosis runs alongside on the same evidence.
"""
from app.services import misconception_model as old
from app.services.teaching import projection as proj
from teaching_streams import Stream

M = "move-pointer-not-link"        # KC03: offered on the lab tail, insertAtTail line 3, the ordering
M2 = "walk-off-end"                # KC06
TAIL = "lab:tail"
FILL_TAIL = "op:insertAtTail:fill_blank"
FILL_RTAIL = "op:removeAtTail:fill_blank"
UNLINK = "lab:unlink"


def _m(state, mid=M):
    return state["misconceptions"].get(mid)


def test_no_option_showing_it_no_evidence():
    s = Stream()
    s.item(TAIL, "pick")                                       # right, nothing on offer
    s.item(UNLINK, "pick", "wrong", cands=[M])                 # a tag that was not on offer is ignored
    state, rows = proj.fold(s.events)
    assert state["misconceptions"] == {}
    assert not [r for r in rows if r["misconception_id"]]
    assert proj.summary(state)["misconceptions"] == {}


def test_a_right_answer_counts_only_against_what_was_offered():
    s = Stream()
    s.item(TAIL, "pick", avail=[M])
    state, rows = proj.fold(s.events)
    assert set(state["misconceptions"]) == {M}                 # M2 was never offered: nothing about it
    assert _m(state)["counter"][0]["strong"] is True and _m(state)["status"] == "not_seen"
    avoid = [r for r in rows if r["classification"] == "misconception_avoid"]
    assert [(r["misconception_id"], r["kc_id"], r["direction"], r["eligible"]) for r in avoid] == [(M, "KC03", -1, True)]


def test_repeated_wrong_picks_on_one_item_count_once():
    s = Stream()
    i = s.issue(TAIL, ["pick"])
    s.answer(i, TAIL, "pick", "wrong", avail=[M], cands=[M])
    s.answer(i, TAIL, "pick", "wrong", attempt=2, avail=[M], cands=[M])
    s.close(i)
    s.item(TAIL, "pick", "wrong", prior=1, avail=[M], cands=[M])      # the same item another day: not a new trigger
    state, rows = proj.fold(s.events)
    ms = _m(state)
    assert len(ms["support"]) == 1 and ms["status"] == "suspected" and ms["recurrence"] == 0
    picks = [(r["eligible"], r["exclusion_reason"]) for r in rows if r["classification"] == "misconception_pick"]
    assert picks == [(True, None), (False, "same_item_again"), (False, "same_item_again")]
    assert ms["legacy"]["n_picked"] == 1


def test_two_different_items_make_it_active():
    s = Stream()
    s.item(TAIL, "pick", "wrong", avail=[M], cands=[M])
    s.item(FILL_TAIL, "line3", "wrong", avail=[M], cands=[M])
    state, _ = proj.fold(s.events)
    ms = _m(state)
    assert ms["status"] == "active" and ms["recurrence"] == 1 and ms["offered_ops"] == ["insertAtTail"]
    assert ms["legacy"]["status"] == "active" and ms["legacy"]["p"] > old.ACTIVE_P   # the old rule agrees here


def test_a_pick_with_two_tags_supports_both_and_says_so():
    s = Stream()
    s.item("op:insertAtTail:ordering", "order", "wrong", avail=[M, M2], cands=[M, M2])
    state, rows = proj.fold(s.events)
    for mid in (M, M2):
        assert _m(state, mid)["support"][0]["ambiguous"] is True and _m(state, mid)["ambiguous"] == 1
    assert {r["misconception_id"]: r["detail"]["ambiguous"] for r in rows
            if r["classification"] == "misconception_pick"} == {M: True, M2: True}


def test_a_strong_counter_needs_an_independent_answer_from_another_family():
    s = Stream()
    s.item(TAIL, "pick", "wrong", avail=[M], cands=[M])               # support, family append.final_assignment
    s.item(FILL_TAIL, "line3", avail=[M])                             # right, but the same family: weak
    i = s.issue(UNLINK, ["pick"])
    s.answer(i, UNLINK, "pick", helps=[s.help(i, "pick")], avail=[M])  # right after help: weak
    s.close(i)
    state, rows = proj.fold(s.events)
    assert _m(state)["status"] == "suspected"
    assert [(r["eligible"], r["exclusion_reason"]) for r in rows if r["classification"] == "misconception_avoid"] == [
        (False, "same_family_as_support"), (False, "not_independent")]
    s.wait(25)                                                        # the help on the unlink was a day ago
    s.item(FILL_RTAIL, "line3", avail=[M])                            # independent, another family: strong
    state, _ = proj.fold(s.events)
    assert _m(state)["status"] == "countered"
    s.item("op:insertAtTail:ordering", "order", "wrong", avail=[M], cands=[M])   # it shows again
    state, _ = proj.fold(s.events)
    assert _m(state)["status"] == "active" and _m(state)["recurrence"] == 1


def test_picked_then_corrected_is_not_a_counter():
    s = Stream()
    i = s.issue(TAIL, ["pick"])
    s.answer(i, TAIL, "pick", "wrong", avail=[M], cands=[M])
    s.answer(i, TAIL, "pick", "correct", attempt=2, avail=[M])
    s.close(i)
    state, rows = proj.fold(s.events)
    assert _m(state)["counter"] == [] and _m(state)["status"] == "suspected"
    assert not [r for r in rows if r["classification"] == "misconception_avoid"]


def test_unsure_says_nothing_about_a_misconception():
    s = Stream()
    s.item(TAIL, "pick", "unsure", avail=[M])
    state, rows = proj.fold(s.events)
    assert _m(state)["support"] == [] and _m(state)["counter"] == [] and _m(state)["status"] == "not_seen"
    assert not [r for r in rows if r["misconception_id"]]

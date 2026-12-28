"""tests/fixtures/teaching/ta66_placement_views.json holds what a page receives on the TA6.6
path (the learning map, the questions, the profile, the refusals), and synthetic learners'
whole paths; ta66Views.fixtures.json holds the same without the paths, for the page's own
tests (both written by export_placement_views.py: the real orchestrator, no model). Replayed
here: a difference means a payload changed without the export being re-run and its diff read."""
import json

import export_placement_views as epv
from app.services import curriculum
from app.services.teaching import course, learning_path, placement_bank, placement_first, placement_report
from app.services.teaching import placement_engine as engine

from test_teaching_events import PRIVATE_KEYS, _keys


def _saved() -> dict:
    return json.loads(epv.FIXTURES_PATH.read_text(encoding="utf-8"))


def test_both_files_match_a_fresh_replay():
    fresh = epv.build()
    for path, data in ((epv.FIXTURES_PATH, fresh), (epv.PAGE_PATH, epv.for_page(fresh))):
        assert path.read_text(encoding="utf-8") == epv.render(data), (
            f"{path.name} is stale: from backend/ run "
            "d:/openLearnquest/venv/Scripts/python.exe export_placement_views.py and read the diff")


def test_every_question_and_every_way_it_ends_is_there():
    d = _saved()
    assert d["versions"] == {"version": placement_first.VERSION, "bank": placement_bank.VERSION, "rules": engine.VERSION,
                             "report": placement_report.VERSION, "path": learning_path.VERSION, "map": course.MAP_VERSION}
    rules, views = engine.load(), d["views"]
    first_choice = {step["ask"][0].split(":")[1] for step in rules["route"]}
    seen = {name.split(":")[1] for name in views if name.startswith("question:")}
    assert seen == first_choice                                  # an `ask` with two: the second only stands in for the first
    assert {v["task"]["pick"] for n, v in views.items() if n.startswith("question:")} == {"node", "option"}
    assert all(v["task"]["choices"][-1]["label"] == epv.UNSURE for n, v in views.items() if n.startswith("question:"))
    ends = {v["placement"]["exit"]["reason"] for v in views.values() if (v.get("placement") or {}).get("exit")}
    assert ends == set(engine.EXITS) - {engine.CHOSE_UNIT}       # a unit chosen: its lesson is on screen instead
    assert views["lesson_chosen"]["screen"] == "welcome" and "placement" not in views["lesson_chosen"]
    assert views["lesson_chosen_in_the_middle"]["teacher_turn"]["text"].startswith(placement_first.CLOSED_NOW)
    starts = {n.split(":")[2] for n in views if n.startswith(f"placed:{engine.MISSING}:")}
    assert starts == {"front", "walk"}                           # both places to begin, with their words
    for name, screen in (("welcome", "welcome"), ("example", "help"), ("paused", "paused"), ("picked_up", "welcome")):
        assert views[name]["screen"] == screen and views[name]["placement"]["status"] == "running"
    assert views["picked_up"]["placement"]["asked"] == 2 and views["picked_up"]["placement"]["labels"]["start"] == "Go on"
    assert views["welcome_from_a_unit_card"]["placement"]["preferred"] == {"operation": "insertAtTail", "unit": "walk"}


def test_a_question_withdrawn_in_the_middle_changes_what_comes_next_and_nothing_on_screen():
    d = _saved()
    short, on = d["journeys"]["short"]["steps"], d["journeys"]["one_withdrawn"]["steps"]
    at = next(i for i, step in enumerate(on) if step["does"].startswith("does nothing"))
    assert on[at]["then"] == on[at - 1]["then"]                                        # the page says nothing of it
    picks, same = ([s for s in steps if s["does"].startswith("picks ")] for steps in (short, on))
    assert [s["does"] for s in picks] == [s["does"] for s in same[:2]] and len(picks) == 2      # the same two answers
    assert picks[1]["then"]["ends"] == engine.MISSING                                  # both misses count: it stops
    assert same[1]["then"]["question"]["key"] == "P01"                                 # one is left: it goes on
    ended = d["views"]["placed:after_a_correction"]["placement"]
    assert ended["coverage"][0] == {"area": "foundations", "asked": 3, "answered": 2, "withdrawn": 1}
    assert ended["exit"] == {"reason": engine.COMPLETE}


def test_no_view_holds_what_was_right_or_what_an_answer_was_taken_to_mean():
    d = _saved()
    while_placing = {n: v for n, v in d["views"].items() if not n.startswith("lesson_")}
    for name, v in while_placing.items():
        assert not (PRIVATE_KEYS - {"labels"}) & set(_keys(v)), name      # placement.labels = the buttons' words
        text = json.dumps(v)
        assert "KC" not in text and "misconception" not in text and '"groups"' not in text, name
    assert not any(x in json.dumps(d["status"]) for x in ("KC0", "groups", "demonstrated"))


def _maps() -> dict:
    return _saved()["path"]


def test_the_map_is_there_in_every_state_a_page_has_to_draw():
    maps = _maps()
    for access in (course.OPEN, course.ORDERED):
        assert [p for p in maps.values() if p["access"] == access]
    assert {p["mira"]["kind"] for p in maps.values() if p["access"] == course.OPEN} == set(learning_path.KINDS)
    assert {(p["placement"] or {}).get("state") for p in maps.values()} == {None, "new", "again", "go_on"}
    assert {(p["unfinished"] or {}).get("kind") for p in maps.values()} == {None, "lesson", "placement", "check"}
    assert {u["progress"]["state"] for p in maps.values() for u in p["units"]} == {"new", "started", "done"}
    assert {(p["suggestion"] or {}).get("reason_code") for p in maps.values()} >= {
        None, "need", "mixed", "one_wrong", "one_unsure", "not_looked_at", "all_right"}


def test_every_map_shows_the_same_five_units_and_never_mixes_up_what_they_say():
    for name, p in _maps().items():
        assert [u["id"] for u in p["units"]] == [u.id for u in curriculum.UNITS], name
        marked = [u["id"] for u in p["units"] if u["suggested"]]
        assert marked == ([p["suggestion"]["unit"]] if p["suggestion"] else []), name            # one at most, and the named one
        under_way = [u["id"] for u in p["units"] if u["under_way"]]
        mine = p["unfinished"] if (p["unfinished"] or {}).get("kind") == "lesson" else None
        assert under_way == ([mine["unit"]] if mine else []), name
        for u in p["units"]:
            assert (u["locked_text"] is None) == u["available"], name
            if p["access"] == course.OPEN:
                assert u["available"], name
            assert u["progress"]["done"] == sum(o["state"] == "done" for o in u["operations"]), name
            assert u["verified"]["count"] == sum(o["verified"] for o in u["operations"]), name
        assert 1 <= len(p["mira"]["moves"]) <= 3, name
        # a button never opens a unit that is locked
        closed = {o["operation"] for u in p["units"] if not u["available"] for o in u["operations"]}
        assert not closed & {m.get("operation") for m in p["mira"]["moves"]}, name
        assert (p["suggestion"] or {}).get("operation") not in closed, name


def test_a_card_never_answers_a_question_that_can_still_be_asked():
    """A unit's idea ("stand on the node BEFORE it") is the answer to some of the questions, and it is
    written in code words. Until the learner has begun there the card says what one does in the
    unit, the same before and after the questions. A unit already begun has shown its idea."""
    held = shown = 0
    for name, p in _maps().items():
        for u, unit in zip(p["units"], curriculum.UNITS):
            if u["progress"]["state"] == "new":
                assert (u["big_idea"], u["watch_for"]) == (learning_path.ABOUT[unit.id], []), name
                held += 1
            else:
                assert (u["big_idea"], u["watch_for"]) == (unit.big_idea, list(unit.watch_for)), name
                shown += 1
    assert held > 20 and shown > 10                                             # few units of the samples are begun
    assert set(learning_path.ABOUT) == {u.id for u in curriculum.UNITS}


def test_mira_says_something_besides_what_the_card_under_her_says():
    said = [p for p in _maps().values() if p["mira"]["kind"] == "suggested"]
    assert len(said) >= 5
    for p in said:
        text, reason = p["mira"]["text"], p["suggestion"]["reason"]
        assert text.endswith(reason) and len(text) > len(reason) + 10, text


def test_checked_is_said_of_one_operation_and_not_of_a_unit():
    p = _maps()["checked"]
    front = p["units"][0]
    assert front["progress"]["state"] == "done"                                       # and one of its three is not checked
    assert [(o["operation"], o["state"], o["verified"]) for o in front["operations"]] == [
        ("insertAtHead", "done", True), ("removeAtHead", "done", False), ("insertIntoEmpty", "done", True)]
    assert front["verified"] == {
        "count": 2, "text": "Checked: Insert at Head, Insert into Empty List", "left": "Not checked yet: Remove at Head"}
    assert not any(o["verified"] for u in p["units"][1:] for o in u["operations"])


def test_a_sample_whose_state_was_written_in_says_so():
    """A sample no learner's answers led to is no evidence that a learner gets there."""
    d = _saved()
    by_hand = d["by_hand"]
    assert set(by_hand) == {"path", "profile", "refused", "journeys"}
    for kind, names in by_hand.items():
        assert set(names) <= set(d[kind]) and all(text.endswith(".") for text in names.values()), kind
    # done or checked without a lesson before it: only where the file says it was written in
    for name, p in d["path"].items():
        if any(o["state"] == "done" or o["verified"] for u in p["units"] for o in u["operations"]):
            assert name in by_hand["path"], name


def test_what_a_map_or_a_profile_suggests_can_be_named_when_a_unit_is_opened():
    """`suggestion.ref` goes back with the choice: whose result, which unit, which reason."""
    d = _saved()
    pages = [(n, p) for kind in ("path", "profile") for n, p in d[kind].items() if p.get("suggestion")]
    assert len(pages) > 25
    for name, p in pages:
        s = p["suggestion"]
        attempt, unit, code = s["ref"].split(":")
        assert (unit, code) == (s["unit"], s["reason_code"]) and attempt.startswith("pa_"), name
        assert s["report"] == placement_report.VERSION and len(s["ref"]) <= 80, name


def test_every_profile_has_the_four_groups_the_five_units_and_one_way_on():
    d = _saved()
    shown = {n: p for n, p in d["profile"].items() if p["available"]}
    assert {p["reason"] for p in d["profile"].values() if not p["available"]} == set(placement_report.REASONS)
    for name, p in shown.items():
        assert [g["title"] for g in p["groups"]] == ["Demonstrated here", "Needs practice", "Worth checking", "Not assessed"]
        assert [c["number"] for c in p["coverage"]] == [None, 1, 2, 3, 4, 5], name
        assert len({i["name"] for g in p["groups"] for i in g["items"]}) == sum(len(g["items"]) for g in p["groups"]), name
        assert p["size"]["asked"] == sum(c["asked"] for c in p["coverage"]), name
        assert p["suggestion"] and p["on"], name
    assert all(p["primary"] == {"do": "map", "label": "View my learning plan"} for p in d["profile"].values())


def test_the_map_and_the_profile_suggest_the_same_place():
    d = _saved()
    both = [n.split(":", 1)[1] for n in d["path"] if n.startswith("suggested:") and n.split(":", 1)[1] in d["profile"]]
    assert len(both) == 12
    for name in both:
        assert d["path"][f"suggested:{name}"]["suggestion"] == d["profile"][name]["suggestion"], name
    assert d["path"]["ordered:later"]["suggestion"] == d["profile"]["ordered:later"]["suggestion"]


def test_a_refusal_is_a_question_with_two_answers_or_a_sentence():
    d = _saved()["refused"]
    for name, body in d.items():
        if not name.startswith("unfinished_"):
            assert set(body) == {"detail"} and body["detail"].endswith("."), name
            continue
        assert body["code"] == "unfinished" and body["title"].endswith("?"), name
        assert body["choices"]["go"]["send"] == {"restart": True, "leaving": body["choices"]["go"]["send"]["leaving"]}
        assert (body["choices"]["stay"] is None) == (body["unfinished"]["kind"] == "check"), name
        assert "saved" in body["detail"], name                                   # what stays is said before what closes
    # a question on screen counts for nothing until something was done with it, and the page says which of the two
    untouched, touched = (d[f"unfinished_lesson{x}"]["detail"] for x in ("_first_question", "_with_a_mistake"))
    again = " You can open Unit 2 again whenever you like."                       # these come from the open map
    assert untouched.endswith("The question on screen will not count." + again)
    assert touched.endswith("The question on screen is recorded as not finished." + again)
    assert not any("starts with a new one" in body["detail"] for body in d.values())     # no promise of a clean start


def test_no_map_profile_or_refusal_holds_what_only_the_server_knows():
    d = _saved()
    for kind in ("path", "profile", "refused"):
        for name, p in d[kind].items():
            assert not (PRIVATE_KEYS - {"question"}) & set(_keys(p)), (kind, name)
            for item in (i for g in p.get("groups") or [] for i in g["items"]):      # there `question` is its title only
                assert all(isinstance(h["question"], str) and len(h["question"]) < 60 for h in item["happened"]), name
            text = json.dumps(p)
            assert not any(x in text for x in ("KC0", "KC1", "misconception", '"policy', '"agent', '"rule', '"skill"')), (kind, name)


def _on(then: dict) -> list[str]:
    """Everything on a screen that can be pressed, as the steps name it."""
    links = [x.split(" (")[0] for x in then.get("links") or []]
    return [b.lower() for b in (*then.get("buttons", ()), *links)]


def test_a_synthetic_learner_only_presses_what_is_on_screen():
    pressed_cards = 0
    for name, j in _saved()["journeys"].items():
        before = None
        for step in j["steps"]:
            does = step["does"]
            if does.startswith("presses “"):
                pressed = does.split("“")[1].split("”")[0]
                if " on the card of " in does:
                    pressed_cards += 1
                    card = next(c for c in before["cards"] if does.endswith(f"({c['unit'].split(': ', 1)[1]})"))
                    assert card["button"] == pressed, (name, does)
                else:
                    assert pressed.lower() in _on(before), (name, pressed, before)
            if does.startswith("picks “"):
                assert does[len("picks “"):-1] in before["question"]["choices"], (name, does)
            before = step["then"]
    assert pressed_cards >= 8


def test_the_demo_learner_is_told_of_both_answers_and_called_neither_good_nor_bad_at_it():
    """Two answers about one idea, one right and one not: worth checking, whatever else was right."""
    p = _saved()["profile"]["conflicting"]
    in_group = {i["name"]: g["key"] for g in p["groups"] for i in g["items"]}
    assert in_group["Moving a pointer or changing an arrow"] == "worth_checking"
    (item,) = next(g for g in p["groups"] if g["key"] == "worth_checking")["items"]
    assert item["why"] == "Two questions: one right, one not right."
    assert item["happened"] == [{"number": 3, "question": "Two pointers",
                                 "text": "In 5 → 9, p = q moved only p. The arrow still led to 9."}]
    assert (p["suggestion"]["unit"], p["suggestion"]["operation"], p["suggestion"]["reason_code"]) == ("front", "insertAtHead", "mixed")
    assert "One of your two answers about moving a pointer and changing an arrow was right." in p["mira"]["text"]
    assert "Question 3: In 5 → 9, p = q moved only p." in p["mira"]["text"]

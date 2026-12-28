"""A made-up learner who only ever presses the main button (TA6.6): what Mira suggests on the map, the
way on after a question, the next unit when a unit is done. For the tests that ask where that
leads: is an operation that is done ever checked, and does a unit that is done lead on?"""
import uuid

from app.models.teaching import TeachingRun
from app.services import curriculum
from app.services import game_master as gm
from app.services.teaching import assessment

from path_walk import go, helped, miss, on_screen, right, the_map
from test_teaching_planner import move


def standing(s, ops=curriculum.ALL_UNIT_OPS):
    """{operation: (done in the course, the rubric's word)} now."""
    user = s.current["user"]
    done = gm.get_mastery_map(s.db, user.id, "singly")
    now = assessment.current(s.db, user.id)["judgements"]
    return {op: (curriculum.op_mastered(done.get(op)), now[f"op:{op}"]["result"]) for op in ops}


def press(s, finish=False):
    """The main button of a result, a summary or a lesson's first screen. Returns what it was. `finish`:
    a learner who stays in a unit until every operation in it is done, when Mira names the next one."""
    v = look(s)
    if v["screen"] == "welcome":
        move(s, "start")
        return "start"
    way = (v.get("advice") or {}).get("go") or {"do": "next"}
    if v["screen"] == "summary" or way["do"] == "map":
        page = open_map(s)
        first = page["mira"]["moves"][0]
        if first["do"] != "lesson":
            return "nothing"
        go(s, first)
        return "map"
    if "advance" in v["actions"]:                      # a new question type: they try it
        move(s, "advance")
        way = (s.view.get("advice") or {}).get("go") or {"do": "next"}
    if way["do"] == "unit" and not (finish and any(o["state"] != "done" for o in _unit(s)["operations"])):
        r = s.client.post("/api/teaching/runs", json={
            "request_id": str(uuid.uuid4()), "intent": "lesson", "focus": {"operation": way["operation"]}, "choice": "move_on"})
        assert r.status_code == 200, r.text
        s.view = s.client.get(f"/api/teaching/runs/{r.json()['run_id']}").json()
        return "unit"
    move(s, "next")
    return "next"


def look(s):
    """The page as it is now: Group B's planner answers after the question has closed."""
    s.view = s.client.get(f"/api/teaching/runs/{s.view['run_id']}").json()
    return s.view


def open_map(s):
    """The learning map as a learner sees it: for Group B the page has the planner asked when nobody
    has chosen yet, and shows the map again when there is an answer."""
    page = the_map(s)
    if (page.get("next") or {}).get("ask"):
        r = s.client.post("/api/teaching/me/path/ask", json={"request_id": str(uuid.uuid4())})
        assert r.status_code == 200, r.text
        page = the_map(s)
    return page


def unit_now(s):
    """The unit of the lesson on screen."""
    return s.db.get(TeachingRun, s.view["run_id"]).focus["unit"]


def _unit(s):
    return next(u for u in the_map(s)["units"] if u["id"] == unit_now(s))


def follow(s, until, most=120, answer=None, before=None, finish=False):
    """Press the main button and answer, until `until(s)` holds after a question. `answer(s, n, item,
    purpose)`: how the n-th question is answered (right when it is None). Returns the questions, each
    with what was pressed to get there."""
    out, pressed = [], None
    for _ in range(most * 3):
        if s.view["screen"] == "task":
            item, purpose, card = on_screen(s)
            out.append({"item": item, "purpose": purpose, "for": (card or {}).get("for"), "why": (card or {}).get("reason"), "by": pressed})
            (answer or (lambda s, *_: right(s)))(s, len(out), item, purpose)
            if until(s) or len(out) >= most:
                return out
            continue
        if before:
            before(s)
        pressed = press(s, finish)
        if pressed == "nothing":
            return out
    raise AssertionError("this walk goes nowhere")


def first_miss(s, n, item, purpose):
    """Every question with hints is first answered wrong, every check is right."""
    if purpose in ("practice", "review"):
        miss(s)
    right(s)


def with_help(s, n, item, purpose):
    (helped if purpose in ("practice", "review") else right)(s)

"""Export what the lesson page (frontend LessonSession) receives from the server:
real views of a Group A lesson, replayed through the teacher's demo sandbox
(app/services/teaching/sandbox.py: the real orchestrator and rules on a throwaway
in-memory database, a fixed clock and seeds, no model, nothing real touched), and of
a Group B lesson with the sandbox's stand-in planner (no model either): the views
while the page waits for Mira (a pending decision, before the planner answers) and
her own turns after it, of a Group B exercise a student talks about with Mira while no
model answers (`t_*`: her own words, a video, the whole solution, a break), and of a first
lesson's warm-up (`w_*`, placement.py: the sandbox's own replays start past it, this one
alone switches it on).

Writes frontend/src/components/teaching/lessonViews.fixtures.json: named views (the
welcome, each board's task, a wrong pick, the animation, the final hint, the unlock
choice, each board's finished result, a pause; Group B's: `b_*`, `t_*`). lesson.test.js runs the page's pure
helpers (lesson.js) on them, so the page is tested against the server's actual shapes
rather than shapes written by hand. tests/test_lesson_view_fixtures.py replays the same
moves and fails when this file is out of date: after changing what a lesson view
holds (orchestrator.view, tasks.view, baseline, turns), re-run this and read the diff.

Usage (from backend/):
  d:/openLearnquest/venv/Scripts/python.exe export_lesson_views.py
"""
import dataclasses
import json
import pathlib

from app.services.teaching import orchestrator, runtime, sandbox

FIXTURES_PATH = (pathlib.Path(__file__).resolve().parents[1]
                 / "frontend" / "src" / "components" / "teaching" / "lessonViews.fixtures.json")

def _task(v: dict) -> dict:
    return v.get("task") or {}


# What the student does, step by step: (name to keep the view under, or None, and the
# move), or ("until", test) = right answers, Next and "try the new type" until the test
# holds (what comes next is the rule's choice, so the way there is not written out).
PLAN = [
    ("welcome", {"do": "lesson", "operation": "insertAtHead"}),
    ("fill_task", {"do": "start"}),
    ("fill_hint", {"do": "help"}),
    ("fill_wrong_first", {"do": "submit", "right": False}),        # the animation opens
    ("fill_wrong_second", {"do": "submit", "right": False}),       # what the answer does
    (None, {"do": "submit", "right": False}),
    ("fill_final_available", {"do": "submit", "right": False}),    # scaffold 4: the final hint
    ("fill_final_open", {"do": "reveal"}),
    ("fill_step_right", {"do": "submit", "right": True}),
    ("paused", {"do": "pause"}),
    ("resumed", {"do": "resume"}),
    ("until", lambda v: v["screen"] == "result"),
    ("fill_done", None),
    ("next_task", {"do": "next"}),
    ("until", lambda v: v["screen"] == "result" and "advance" in v["actions"]),
    ("unlock", None),
    ("unlock_chosen", {"do": "advance"}),
    ("until", lambda v: v["screen"] == "task" and _task(v).get("kind") == "find_bug"),
    ("bug_task", None),
    ("bug_line_wrong", {"do": "submit", "right": False}),
    ("bug_fix_phase", {"do": "submit", "right": True}),
    ("bug_fix_wrong", {"do": "submit", "right": False}),
    ("bug_done", {"do": "submit", "right": True}),
    ("until", lambda v: v["screen"] == "task" and _task(v).get("kind") == "ordering"),
    ("order_task", None),
    ("order_wrong", {"do": "submit", "right": False}),
    ("order_done", {"do": "submit", "right": True}),
]


# Group B (agent_memory) with the sandbox's stand-in planner: (name for the view while
# the page waits, before the planner answers, or None; name for the view after; move).
PLAN_B = [
    (None, None, {"do": "lesson", "operation": "insertAtHead"}),
    (None, "b_task", {"do": "start"}),
    ("b_wrong_waiting", "b_wrong_answered", {"do": "submit", "right": False}),
    ("b_question_waiting", "b_question_answered", {"do": "ask", "text": "I still don't understand this."}),
]


# A conversation in Group B with a planner that never answers: Mira's own words (tutoring.py), so
# the page's video card, whole solution and earlier messages are tested on what the server sends.
PLAN_T = [
    (None, {"do": "lesson", "operation": "insertAtHead"}),
    ("t_new", {"do": "start"}),
    ("t_wrong", {"do": "submit", "right": False}),
    ("t_word", {"do": "ask", "text": "What does head mean?"}),
    ("t_lost", {"do": "ask", "text": "I still don't understand"}),
    ("t_video", {"do": "ask", "text": "I'm still lost"}),
    ("t_wait", {"do": "ask", "text": "ok, let me try it myself"}),
    ("t_solution_ready", {"do": "submit", "right": False}),
    ("t_solution_open", {"do": "solution"}),
    (None, {"do": "pause"}),
    ("t_back", {"do": "resume"}),
    ("t_right", {"do": "submit", "right": True}),
]


# The first lesson's warm-up (TA6.5 phase D): (name, move); `not_sure` = the page's
# "Not sure" button on the question on screen (its id read from the view, as the page does).
PLAN_W = [
    ("w_welcome", {"do": "lesson", "operation": "insertAtHead"}),
    ("w_example", {"do": "help"}),
    ("w_back", {"do": "continue"}),
    ("w_first", {"do": "start"}),
    ("w_second", {"do": "submit", "not_sure": True}),     # "Not sure" on D1: D1a next, then it ends
    ("w_done", {"do": "submit", "right": True}),
    ("w_first_question", {"do": "start"}),
]


def _not_sure(v: dict) -> dict:
    choice = next(c for c in _task(v).get("choices") or [] if c.get("label") == "Not sure")
    return {"kind": "choice", "option_id": choice["id"]}


def _apply(rp, move: dict) -> None:
    rp.t += sandbox.STEP
    out = rp.apply(move)
    if not out.get("ok"):
        raise RuntimeError(f"move refused: {move} -> {out}")
    rp.settle()


def _snapshot(v: dict) -> dict:
    return json.loads(json.dumps(v, default=str))


def build_b() -> tuple[dict, list]:
    """Group B's views: each move's view before the planner answered (the page's wait)
    and after (Mira's own turn, checked by the real guards)."""
    rp = sandbox._Replay("stand_in")
    views, moves = {}, []
    try:
        with runtime.use(rp.overrides()):
            for waiting, after, move in PLAN_B:
                rp.t += sandbox.STEP
                out = rp.apply(move)
                if not out.get("ok"):
                    raise RuntimeError(f"move refused: {move} -> {out}")
                moves.append(move)
                if waiting:
                    if not rp.view.get("pending"):
                        raise RuntimeError(f"{waiting}: the page was not waiting for Mira")
                    views[waiting] = _snapshot(rp.view)
                rp.settle()
                if after:
                    views[after] = _snapshot(rp.view)
    finally:
        rp.close()
    return views, moves


def build_t() -> tuple[dict, list]:
    """One Group B exercise talked through with Mira, no model answering."""
    rp = sandbox._Replay("down")
    views, moves = {}, []
    try:
        with runtime.use(rp.overrides()):
            for name, move in PLAN_T:
                moves.append(move)
                _apply(rp, move)
                if name:
                    views[name] = _snapshot(rp.view)
    finally:
        rp.close()
    return views, moves


def build_w() -> tuple[dict, list]:
    """The warm-up's views: its welcome, the example, its questions, its end and the
    lesson's first question after it."""
    rp = sandbox._Replay("rule")
    views, moves = {}, []
    try:
        with runtime.use(dataclasses.replace(rp.overrides(), placement="on")):
            for name, step in PLAN_W:
                move = dict(step)                   # PLAN_W itself stays as written (build runs more than once)
                if move.pop("not_sure", False):
                    move["answer"] = _not_sure(rp.view)
                moves.append(move)
                _apply(rp, move)
                views[name] = _snapshot(rp.view)
    finally:
        rp.close()
    return views, moves


def _forward(v: dict) -> dict:
    """The next move of a student who answers right and takes every new type."""
    if v["screen"] == "result":
        return {"do": "advance"} if "advance" in v["actions"] else {"do": "next"}
    return {"do": "submit", "right": True}


def build() -> dict:
    rp = sandbox._Replay("rule")
    views, moves = {}, []
    try:
        with runtime.use(rp.overrides()):
            for name, step in PLAN:
                if name == "until":
                    for _ in range(60):
                        if step(rp.view):
                            break
                        moves.append(_forward(rp.view))
                        _apply(rp, moves[-1])
                    else:
                        raise RuntimeError("the lesson never reached the next view the export needs")
                    continue
                if step is not None:
                    moves.append(step)
                    _apply(rp, step)
                if name:
                    views[name] = _snapshot(rp.view)
    finally:
        rp.close()
    b_views, b_moves = build_b()
    t_views, t_moves = build_t()
    w_views, w_moves = build_w()
    return {"_about": "Generated by backend/export_lesson_views.py from the sandbox (Group A, rule; b_*: "
                      "Group B with the stand-in planner, no model; t_*: Group B in conversation, her own words; "
                      "w_*: a first lesson's warm-up). "
                      "Do not edit by hand.",
            # the server's contract the page must keep: a move that names the exercise on screen
            "needs_instance": sorted(orchestrator.NEEDS_INSTANCE),
            "moves": moves, "views": views, "b_moves": b_moves, "b_views": b_views,
            "t_moves": t_moves, "t_views": t_views, "w_moves": w_moves, "w_views": w_views}


def render(data: dict) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main() -> None:
    data = build()
    FIXTURES_PATH.write_text(render(data), encoding="utf-8")
    print(f"wrote {len(data['views'])} views ({len(data['moves'])} moves) to {FIXTURES_PATH}")


if __name__ == "__main__":
    main()

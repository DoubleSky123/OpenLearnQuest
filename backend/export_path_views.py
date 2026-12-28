"""Export what a page receives from Mira's next steps (TA6.6 Phases E to G, TUTOR_AGENT_PATH=on):
the advice beside a finished question, the question it leads to, the end of a lesson, the learning
map with a suggested exercise, and the refusal when a suggestion is gone. Real payloads, replayed
through the real orchestrator on a throwaway in-memory database with a fixed clock, ids and seeds.
No model: Group B's planner is the sandbox's stand-in, a fixed rule (sandbox.next_choice).

Writes two files:
- tests/fixtures/teaching/ta66_path_views.json, everything:
  `views`     whole lesson views, one for each thing the page has to draw
  `path`      the learning map: a suggestion after a starting point and after lessons, the choices on a
              unit's card, while Group B's planner chooses, and when nobody was asked yet
  `profile`   the learning profile before a lesson, while a weak topic gets better, once it is checked, after
              its later review, and when an answer it rested on was taken out
  `refused`   409 `changed`: the suggestion on the page is no longer there
  `journeys`  synthetic learners step by step (sandbox.PATH_SCRIPTS and longer ones): what they do and
              what they read then. For a review of what a learner sees
- frontend/src/components/teaching/ta66Path.fixtures.json, the same without the journeys.

tests/test_teaching_path_views.py replays the same moves and fails when a file is out of date.
Do not edit them by hand.

Usage (from backend/):
  d:/openLearnquest/venv/Scripts/python.exe export_path_views.py
"""
import dataclasses
import json
import pathlib
from datetime import timedelta

from app.models.mastery import Mastery
from app.models.teaching import LearningEvidence, TeachingInstance
from app.services import curriculum
from app.services.teaching import assessment, orchestrator, runtime, sandbox
from app.services.teaching import next_rules, next_step

HERE = pathlib.Path(__file__).resolve().parent
FIXTURES_PATH = HERE / "tests" / "fixtures" / "teaching" / "ta66_path_views.json"
PAGE_PATH = HERE.parent / "frontend" / "src" / "components" / "teaching" / "ta66Path.fixtures.json"
RIGHT, WRONG, NEXT = sandbox.RIGHT, sandbox.WRONG, sandbox.NEXT


def _whole(v) -> dict:
    return json.loads(json.dumps(v, default=str))


class Replay(sandbox._Replay):
    """One synthetic learner on the TA6.6 path. `kept`: the payloads kept under a name."""

    def __init__(self, kept: dict, kind: str = "rule"):
        super().__init__(kind, path=True)
        self.kept, self.steps, self.pause = kept, [], sandbox.STEP

    def do(self, *moves, keep: str | None = None) -> dict:
        for move in moves:
            self.t += self.pause
            out = self.apply(dict(move))
            if not out["ok"]:
                raise RuntimeError(f"refused: {move} -> {out}")
            self.settle()
            self.steps.append({"does": said(move), "then": on_screen(self)})
        if keep:
            self.keep(keep)
        return self.view

    def keep(self, name: str) -> None:
        self.kept["views"].setdefault(name, _whole(self.view))

    def look(self, keep: str) -> dict:
        page = _whole(orchestrator.path(self.db, sandbox.STUDENT))
        self.kept["path"].setdefault(keep, page)
        return page

    def profile(self, keep: str) -> dict:
        page = _whole(orchestrator.placement_profile(self.db, sandbox.STUDENT))
        self.kept["profile"].setdefault(keep, page)
        return page

    def item(self) -> str:
        return self.db.get(TeachingInstance, self.view["task"]["instance_id"]).item_key

    def place_missing(self, *items: str) -> None:
        """The questions about a starting point, right but for these."""
        self.do(*sandbox.PLACE)
        while self.view["screen"] == "task":
            self.do(WRONG if self.item() in items else RIGHT)

    def to_the_next_unit(self, most: int = 40) -> None:
        """The main button, right answers, until every operation of the unit is done and Mira names the
        next one. A new kind of question is taken when it is offered."""
        for _ in range(most):
            if self.view["screen"] == "task":
                name = self.item()
                if name.startswith("ck:"):
                    self.keep("task:ck_order" if self.view["task"].get("pick") == "order" else "task:ck")
            self.finish_question()
            if "advance" in self.view["actions"]:
                self.do({"do": "advance"})
            advice = self.view.get("advice") or {}
            if advice.get("title", "").endswith(" is done"):
                return
            self.t += timedelta(hours=2)
            self.do(NEXT)
        raise RuntimeError("the unit was never done")

    def withdraw(self) -> str:
        """The question on screen is found faulty by someone else (assessment.invalidate). Nothing
        moves on screen; the page is read again."""
        self.t += sandbox.STEP
        iid = self.view["task"]["instance_id"]
        assessment.invalidate(self.db, [iid], reason="found faulty", by="export")
        self.view = orchestrator.view(self.db, orchestrator.owned_run(self.db, sandbox.STUDENT, self.view["run_id"]))
        self.steps.append({"does": "does nothing; meanwhile the question is found faulty and withdrawn", "then": on_screen(self)})
        return iid

    def finish_question(self) -> None:
        while self.view["screen"] == "task":
            self.do(RIGHT)

    def onward(self) -> None:
        if "stay" in self.view["actions"]:
            self.do({"do": "stay"})

    def until(self, kind: str, most: int = 16) -> bool:
        """Right answers until Mira's advice is of this kind."""
        for _ in range(most):
            self.finish_question()
            self.onward()
            if self.view["screen"] != "result":
                return False
            if (self.view.get("advice") or {}).get("kind") == kind:
                return True
            self.do(NEXT)
        return False


def judged(rp: Replay, subject: str) -> dict:
    return assessment.current(rp.db, sandbox.STUDENT)["judgements"][subject]


def helped_then_withdrawn(rp: Replay) -> None:
    """Right after a hint, so Mira suggests a check of that idea; then the question is withdrawn."""
    rp.do({"do": "unit", "unit": "walk"}, {"do": "start"}, {"do": "help"}, RIGHT)
    rp.finish_question()
    rp.onward()
    if (rp.view.get("advice") or {}).get("kind") != "check":
        raise RuntimeError(f"no check was suggested: {rp.view.get('advice')}")
    rp.withdraw()


def said(move: dict) -> str:
    do = move["do"]
    if do == "submit":
        return "answers it right" if move.get("right", True) else "gives a wrong answer"
    return {"map": "opens the learning map", "suggestion": "follows Mira's suggestion", "placement": "opens the short questions",
            "unit": f"opens the unit {move.get('unit')}" + (f" ({move['choice']})" if move.get("choice") else ""),
            "help": "asks for a hint", "instead": "takes the other way on", "later": f"comes back {move.get('days')} days later",
            "next": "presses the button of Mira's advice", "stay": "keeps this kind of question", "profile": "reads the learning profile",
            "move_on": "goes to the unit Mira names"}.get(do, f"presses “{do}”")


def on_screen(rp: Replay) -> dict:
    if rp.page:
        return {"screen": rp.page.get("kind") or "map", **{k: v for k, v in sandbox._page_words(rp.page).items() if v}}
    v = rp.view
    turn, task, advice = v.get("teacher_turn") or {}, v.get("task") or {}, v.get("advice")
    out = {"screen": v["screen"], "question": task.get("title"), "prompt": task.get("prompt"),
           "said_about_it": v.get("activity"), "mira": {k: turn[k] for k in ("title", "text") if turn.get(k)},
           "buttons": v["actions"], "advice": advice, "summary": v.get("outcomes")}
    return {k: x for k, x in out.items() if x not in (None, {}, [])}


def build() -> dict:
    kept: dict = {"views": {}, "path": {}, "profile": {}, "refused": {}}
    journeys: dict = {}

    def play(moves, kind: str = "rule") -> Replay:
        rp = Replay(kept, kind)
        try:
            with runtime.use(rp.overrides()):
                moves(rp)
        finally:
            rp.close()
        return rp

    def journey(name: str, about: str, moves, kind: str = "rule") -> None:
        journeys[name] = {"about": about, "planner": kind, "steps": play(moves, kind).steps}

    for name, s in sandbox.PATH_SCRIPTS.items():
        journey(name, f"{s['name']}. {s['says']}", lambda rp, s=s: rp.do(*s["moves"]))

    # ── a beginner: practice first, a mistake twice, a check that is missed ──
    def beginner(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(2, 1, 2))
        rp.look("practice")
        rp.do(sandbox.FOLLOW, keep="task:short")
        rp.do(WRONG, keep="task:short_wrong")
        rp.do(RIGHT, keep="advice:short_again")
        rp.do(NEXT, RIGHT, NEXT, RIGHT, keep="advice:continue")     # Unit 1's basics, one after the other, then its code
        rp.do(NEXT, WRONG)
        rp.finish_question()
        rp.onward()
        rp.do(NEXT, keep="task:check_basic")                         # a new question about the idea they missed ...
        rp.do(WRONG)                                                 # ... is missed too: an exercise with hints comes first
        if rp.view["advice"]["kind"] != "practice":
            raise RuntimeError(f"no practice was suggested: {rp.view['advice']}")
        rp.keep("advice:practice")
        rp.do(NEXT, keep="task:practice")
        rp.do(WRONG)
        rp.finish_question()
        rp.onward()
        rp.keep(f"advice:{rp.view['advice']['kind']}")
        rp.do(NEXT)
        rp.look("lesson_under_way")
    journey("beginner", "Cannot read an arrow yet. Follows the suggestion, does Unit 1's first short questions, then misses the same line twice.", beginner)

    def missed_alone(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(9), {"do": "unit", "unit": "walk"}, {"do": "start"}, RIGHT, WRONG)
        rp.finish_question()
        rp.onward()
        rp.do(NEXT, keep="task:check")
        rp.do(WRONG, keep="result:check_missed")
        rp.do(NEXT)
    journey("missed_alone", "Misses one line of Unit 2, misses the new question about it too, then practises with hints.", missed_alone)

    def after_a_miss(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(9), {"do": "unit", "unit": "walk"}, {"do": "start"}, RIGHT, WRONG)
        rp.finish_question()
        rp.onward()
        rp.keep("advice:check")
        rp.do(NEXT)
        rp.finish_question()
        rp.onward()
        rp.keep(f"advice:{rp.view['advice']['kind']}")
    journey("after_a_miss", "Misses one line of Unit 2, puts it right, and answers a new question about the same idea alone.", after_a_miss)

    def strong(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(7, 7))
        rp.look("check")
        rp.do(sandbox.FOLLOW, keep="task:check_bug")
        rp.finish_question()
        rp.keep("result:check_right")
        rp.do({"do": "unit", "unit": "front"}, {"do": "start"})
        if not rp.until("move_on"):
            raise RuntimeError("no advice to move on was reached")
        rp.keep("advice:move_on")
        rp.do({"do": "move_on"})
        rp.keep("moved_on")
    journey("strong", "Right nearly everywhere: a check first, then Unit 1 on their own until Mira names the next unit.", strong)

    def whole_lesson(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(9), {"do": "unit", "unit": "front"}, {"do": "start"}, sandbox.HINT)
        for _ in range(20):
            rp.finish_question()
            rp.onward()
            if (rp.view.get("advice") or {}).get("kind") == "review":
                rp.keep("advice:review")
            if (rp.view.get("advice") or {}).get("leave"):
                rp.keep("advice:leave")
            if (rp.view.get("advice") or {}).get("kind") == "check":
                rp.keep("advice:check")
            if rp.view["screen"] != "result":
                break
            rp.do(NEXT)
            if rp.view["screen"] == "summary":
                break
        rp.keep("summary")
        rp.look("after_lesson")
        rp.do({"do": "later", "days": 9}, sandbox.MAP)
        rp.look("returning")
    journey("whole_lesson", "One hint at the start, then a whole lesson to its end, and back after nine days.", whole_lesson)

    # ── a weak topic from the start to its later review, and a unit that is done ──
    def then_and_now(rp: Replay) -> None:
        rp.place_missing("lab:D4", "pb:P01")
        rp.profile("start")
        rp.do(sandbox.FOLLOW, WRONG, sandbox.HINT)
        rp.finish_question()
        rp.profile("practising")
        rp.onward()
        rp.do(NEXT)
        rp.to_the_next_unit()
        rp.keep("advice:unit_done")
        rp.look("unit_done")
        rp.profile("improved")
        rp.do({"do": "move_on"}, {"do": "start"})
        rp.do({"do": "later", "days": 8})
        rp.profile("due")
        for _ in range(12):
            if judged(rp, "KC07")["retention"]["status"] == "retained":
                break
            rp.finish_question()
            rp.onward()
            rp.do(NEXT)
        rp.profile("retained")
        gone = {rp.db.get(LearningEvidence, x).instance_id for x in judged(rp, "KC07")["accepted_ids"]}
        assessment.invalidate(rp.db, sorted(gone), reason="found faulty", by="export")
        rp.profile("corrected")
    play(then_and_now)

    def all_done(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(9))
        for op in curriculum.ALL_UNIT_OPS:
            rp.db.add(Mastery(user_id=sandbox.STUDENT, module_id="singly", operation=op, consecutive_passes=0, type_unlocked=3,
                              active_type_level=3, best_perfect_type=3))
        rp.db.commit()
        rp.do({"do": "unit", "unit": "compose"}, {"do": "start"})
        for _ in range(12):
            rp.finish_question()
            rp.onward()
            if ((rp.view.get("advice") or {}).get("go") or {}).get("do") == "map":
                break
            rp.do(NEXT)
        rp.keep("advice:all_done")
        rp.look("all_done")
    play(all_done)

    # ── Group B: while its planner chooses ──
    def waiting(rp: Replay) -> None:
        def silent(moves) -> None:                                # the page after a move, before the planner answers
            settle, rp.settle, rp.pause = rp.settle, lambda: False, timedelta(seconds=2)
            for move in moves:
                rp.do(move)
            rp.settle, rp.pause = settle, sandbox.STEP
        rp.do(*sandbox.PLACE, *sandbox._answers_to(6, 4))
        silent([RIGHT])
        rp.look("waiting")
        rp._asked()
        rp.look("group_b")
        rp.do({"do": "unit", "unit": "front"}, {"do": "start"}, RIGHT, RIGHT)
        silent([RIGHT, {"do": "stay"}])
        rp.keep("advice:waiting")
        rp.settle()
        rp.do(NEXT)
    journey("group_b", "Group B, the moments in which its planner has not answered yet.", waiting, "stand_in")

    def on_return(rp: Replay) -> None:                             # answers from before the switch was on: nobody asked yet
        with runtime.use(dataclasses.replace(rp.overrides(), path="off")):
            rp.do(*sandbox.PLACE, *sandbox._answers_to(6, 4), RIGHT)
        rp.look("ask")
    play(on_return, "stand_in")

    # ── the question a suggestion rests on is withdrawn while the page shows it ──
    def withdrawn(rp: Replay) -> None:
        helped_then_withdrawn(rp)
        rp.keep("advice:again")
        rp.do(NEXT)
    journey("withdrawn", "Right after a hint, so a check is next. Then that question is found faulty: the check does not come.", withdrawn)

    # ── a suggestion that is gone when it is pressed ──
    def gone(rp: Replay) -> None:
        rp.do(*sandbox.PLACE, *sandbox._answers_to(2, 1, 2))
        old = _whole(orchestrator.path(rp.db, sandbox.STUDENT))
        rp.do(sandbox.FOLLOW, RIGHT, NEXT, WRONG)
        step = next(m for m in old["mira"]["moves"] if m.get("choice") == "suggestion")
        body = orchestrator.CreateRun(request_id=sandbox._rid(), intent="lesson", receipt=old["receipt"], leaving=None, restart=False,
                                      focus={"operation": "insertAtTail"}, choice="suggestion", card=step["card"])
        try:
            orchestrator.open_run(rp.db, sandbox.STUDENT, body)
        except orchestrator.Changed as e:
            kept["refused"]["changed"] = _whole(e.body)
        except orchestrator.Asked as e:                           # the question before a lesson closes comes first
            go = e.body["choices"]["go"]["send"]
            try:
                orchestrator.open_run(rp.db, sandbox.STUDENT, body.model_copy(update={"request_id": sandbox._rid(), **go}))
            except orchestrator.Changed as e2:
                kept["refused"]["changed"] = _whole(e2.body)
    play(gone)

    versions = {"rules": next_rules.VERSION, "step": next_step.VERSION, "orchestrator": orchestrator.STATE_VERSION}
    return {"_about": "Written by backend/export_path_views.py. Do not edit by hand.", "versions": versions, **kept, "journeys": journeys}


def render(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def page_part(data: dict) -> dict:
    return {k: v for k, v in data.items() if k != "journeys"}


def main() -> None:
    data = build()
    FIXTURES_PATH.write_text(render(data), encoding="utf-8", newline="\n")
    PAGE_PATH.write_text(render(page_part(data)), encoding="utf-8", newline="\n")
    print({k: sorted(v) for k, v in data.items() if isinstance(v, dict)})


if __name__ == "__main__":
    main()

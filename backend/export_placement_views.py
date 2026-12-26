"""Export what a page receives on the TA6.6 path (Phases B, C and D): the learning map, the
questions that find a starting point, the learning profile, and the lesson a unit card opens.
Real payloads, replayed through the real orchestrator on a throwaway in-memory database with a
fixed clock, ids and seeds. No model, nothing real touched.

Writes two files:
- tests/fixtures/teaching/ta66_placement_views.json, everything:
  `views`     one whole view for everything the question page has to draw: the first screen,
              the example, every question the route can ask, a pause, the first screen when
              earlier answers are picked up, each way it ends (once after a question was
              withdrawn), and the lesson's first screen after a unit is chosen
  `status`    what the entry gets
  `path`      the learning map as different learners get it, in both kinds of access
  `profile`   the learning profile for different answers, and each reason there is none
  `refused`   the body of every refusal: the question before work is closed (409, `unfinished`)
              and the plain sentences
  `journeys`  synthetic learners, step by step: what they do, then what is on screen (the
              title, Mira's words, the question and its choices, the cards, the buttons). To
              read as a learner would, for a UX review. What a learner picks is named here; the
              page never says whether it was right
  `by_hand`   the samples that no replay reached: what was written into the throwaway database,
              or built from a state that was changed by hand, because the way there is long.
              Their shapes and words are the server's; that a learner gets there is not shown here
- frontend/src/components/teaching/ta66Views.fixtures.json, the same without the journeys: the
  page's own tests run on these, so they meet the server's actual shapes.

tests/test_teaching_placement_views.py replays the same moves and fails when a file is out of
date. Do not edit them by hand.

Usage (from backend/):
  d:/openLearnquest/venv/Scripts/python.exe export_placement_views.py
"""
import dataclasses
import json
import pathlib
from datetime import timedelta

from app.models import Mastery
from app.models.teaching import TeachingInstance
from app.services import curriculum
from app.services.teaching import (assessment, course, learning_path, orchestrator, placement_bank, placement_first,
                                   placement_report, runtime, sandbox)
from app.services.teaching import placement_engine as engine
from app.services.teaching.contracts import CreateRun, LessonFocus, ProfileShown

HERE = pathlib.Path(__file__).resolve().parent
FIXTURES_PATH = HERE / "tests" / "fixtures" / "teaching" / "ta66_placement_views.json"
PAGE_PATH = HERE.parent / "frontend" / "src" / "components" / "teaching" / "ta66Views.fixtures.json"
PAGE_KEYS = ("_about", "by_hand", "versions", "views", "status", "path", "profile", "refused")
UNSURE = "Not sure"
UNIT_OPS = {u.id: u.ops for u in curriculum.UNITS}

_WRITTEN = "The course's record was written in (`on_record`): no learner practised it here."
BY_HAND = {
    "path": {**{k: _WRITTEN for k in ("unit_done", "returning", "all_done", "ordered:unit_done", "ordered:lesson_under_way")},
             "checked": "Two operations were marked as verified by hand. No answers here verify them."},
    "profile": {"changed": "Built directly: this server still has every version of the questions."},
    "refused": {"unfinished_ordered_lesson": _WRITTEN},
    "journeys": {"in_order": "Unit 1's other operations were written into the course's record in the last steps."},
}

# question -> what they do there (right when it is not named): wrong = a real wrong choice
WALKS = {
    "complete": ({}, "Every answer is right."),
    "short": ({"D1": "wrong", "D1a": "wrong"}, "They cannot read an arrow yet: it ends after two questions."),
    "conflicting": ({"D2": "wrong"}, "The first question about links is wrong, the second one right (the faculty demo)."),
    "one_unsure": ({"D1": "unsure"}, "They are not sure once, at the first question. Everything after it is right."),
    "unsure": ({"D1": "unsure", "P04": "unsure", "P03": "unsure", "P07": "unsure"}, "Often not sure."),
    "skipped": ({"P01": "skip", "P05": "wrong", "P07": "skip"}, "They skip two questions and miss one."),
    "cannot_walk": ({"P04": "wrong", "P03": "wrong", "D3": "wrong"},
                    "Unit 1's questions are right, walking a list is missed three times: it ends there."),
    "many_misses": ({"D1": "wrong", "P01": "wrong", "D2": "wrong", "P04": "wrong", "P03": "wrong", "D3": "wrong"},
                    "Most answers are wrong, Unit 1's too: it ends at the same place, and Unit 1 comes first."),
    "weak_at_merging": ({"P08": "wrong"}, "Right until two lists are merged."),
    "ten_and_still_open": ({"D1": "wrong", "D2": "wrong", "P04": "wrong", "P03": "wrong", "P07": "wrong"},
                           "Right and wrong in turn: the last question allowed, and something is still open."),
}


class Replay(sandbox._Replay):
    """One synthetic learner on the TA6.6 path. `access`: which learning map is on;
    `placement`: whether a starting point can be found before a unit."""

    def __init__(self, kept: dict, access: str = course.OPEN, placement: str = "first"):
        super().__init__("rule")
        self.kept, self.steps, self.page = kept, [], None
        self.access, self.placement = access, placement

    def overrides(self) -> runtime.Overrides:
        return dataclasses.replace(super().overrides(), placement=self.placement, map=self.access)

    # ── what is on screen ──

    def _step(self, does: str, then: dict) -> None:
        self.steps.append({"does": does, "then": then})

    def _seen(self, does: str) -> None:
        self.settle()
        self.page = None
        self._step(does, on_screen(self.view))
        if self.view.get("placement") and self.key:
            self.keep(f"question:{self.key}")

    def keep(self, name: str) -> None:
        """This view, whole, under a name (the first one seen under it)."""
        self.kept["views"].setdefault(name, _whole(self.view))

    def look(self, does: str = "opens the learning path", keep: str | None = None) -> dict:
        """The learning map. Reading it changes nothing."""
        self.page = _whole(orchestrator.path(self.db, sandbox.STUDENT))
        self._step(does, map_on_screen(self.page))
        if keep:
            self.kept["path"].setdefault(keep, self.page)
        return self.page

    def read(self, does: str = "sees the learning profile", keep: str | None = None) -> dict:
        """The learning profile. Reading it changes nothing; the page then says that it is on screen."""
        self.page = _whole(orchestrator.placement_profile(self.db, sandbox.STUDENT))
        self._step(does, profile_on_screen(self.page))
        if keep:
            self.kept["profile"].setdefault(keep, self.page)
        if self.page["available"]:
            orchestrator.profile_shown(self.db, sandbox.STUDENT,
                                       ProfileShown(request_id=sandbox._rid(), receipt=self.page["receipt"]))
        return self.page

    # ── opening something ──

    def request(self, **body) -> dict:
        """POST /runs. The view, or the refusal as the page gets it."""
        self.t += sandbox.STEP
        op = body.pop("op", None)
        try:
            self.view = orchestrator.open_run(self.db, sandbox.STUDENT, CreateRun(
                request_id=sandbox._rid(), **({"focus": LessonFocus(operation=op)} if op else {}), **body))
        except orchestrator.Unfinished as e:
            return _whole(e.body)
        except (orchestrator.Conflict, orchestrator.Invalid) as e:
            return {"detail": str(e)}
        return {}

    def open(self, does: str, **body) -> None:
        no = self.request(**body)
        if no:
            raise RuntimeError(f"refused: {body} -> {no}")
        self._seen(does)

    def refused(self, keep: str | None = None, **body) -> dict:
        """The body of a refusal, for the file. It must be one."""
        no = self.request(**body)
        if not no:
            raise RuntimeError(f"it opened: {body}")
        if keep:
            self.kept["refused"].setdefault(keep, no)
        return no

    def place(self, does: str = "opens “Find your starting point”", op: str | None = None, **body) -> None:
        self.open(does, intent="placement", op=op, **body)

    def unit(self, op: str, does: str, yes: bool = True, keep: str | None = None) -> None:
        """A unit card, or a button that opens a unit, with the receipt of that page. When
        the server asks before work is closed, the question is a step of its own, and `yes`
        the answer."""
        shown = {"receipt": self.page["receipt"]} if (self.page or {}).get("receipt") else {}
        no = self.request(intent="lesson", op=op, **shown)
        if not no:
            self._seen(does)
            return
        if keep:
            self.kept["refused"].setdefault(keep, no)
        self._step(does, dialog_on_screen(no))
        if yes:
            go = no["choices"]["go"]
            self.open(f"presses “{go['label']}”", intent="lesson", op=op, **shown, **go["send"])
        else:
            self._move(no["choices"]["stay"])

    def _move(self, move: dict) -> None:
        """A move as the page makes it: a button beside Mira, a link, a choice of the question."""
        does = f"presses “{move['label']}”"
        if move["do"] == "lesson":
            self.unit(move["operation"], does)
        elif move["do"] == "placement":
            # the page sends the first button at once: the same invitation is not shown twice
            no = self.request(intent="placement", op=move.get("operation"))
            if no:
                raise RuntimeError(f"refused: {move} -> {no}")
            if self.view["screen"] == "welcome":
                self.quietly("help" if move.get("begin") == "help" else "start")
            elif self.view["screen"] == "paused":
                self.quietly("resume")
            self._seen(does)
        elif move["do"] == "profile":
            self.read(does)
        elif move["do"] == "map":
            self.look(does)
        else:                                          # units: the page moves to the cards
            self._step(does, map_on_screen(self.page))

    def tap(self, label: str) -> None:
        """A button or a link of the map or the profile, by its words."""
        p = self.page
        moves = [*((p.get("mira") or {}).get("moves") or []), *([p["primary"]] if p.get("primary") else []),
                 *([{"do": "profile", **p["report"]}] if p.get("report") else []),
                 *([{"do": "placement", **p["placement"]}] if p.get("placement") else [])]
        self._move(next(m for m in moves if m["label"] == label))

    def first_move(self) -> None:
        self.tap(self.page["mira"]["moves"][0]["label"])

    def card(self, unit: str, **kw) -> None:
        """The button on a unit's card."""
        c = next(c for c in self.page["units"] if c["id"] == unit)
        if not c["available"]:
            raise RuntimeError(f"{unit} is locked")
        self.unit(c["open"]["operation"], f"presses “{c['open']['label']}” on the card of {_unit(c['open']['operation'])}", **kw)

    # ── inside a run ──

    def quietly(self, action: str, answer: dict | None = None) -> None:
        self.t += sandbox.STEP
        out = self.apply({"do": action, **({"answer": answer} if answer else {})})
        if not out.get("ok"):
            raise RuntimeError(f"move refused: {action} -> {out}")

    def press(self, action: str, answer: dict | None = None, does: str | None = None) -> None:
        label = ((self.view.get("placement") or {}).get("labels") or {}).get(action) or action
        self.quietly(action, answer)
        self._seen(does or f"presses “{label}”")

    @property
    def key(self) -> str | None:
        return (self.view.get("task") or {}).get("key")

    def answer(self, how: str) -> None:
        """Right, a real wrong choice, or not sure (read from the server's private key, as a
        test may and a page never can)."""
        task = self.view["task"]
        inst = self.db.get(TeachingInstance, task["instance_id"])
        priv = inst.private_grading
        if how == "unsure":
            body = {"kind": "choice", "option_id": next(c["id"] for c in task["choices"] if c["label"] == UNSURE)}
        elif priv["source"] == "pb":
            own = priv["answer"] if how == "right" else next(iter(priv["errors"]))
            body = {"kind": "choice", "option_id": {o: i for i, o in (priv.get("ids") or {}).items()}.get(own, own)}
        else:
            body = sandbox.answer_for(inst, None, right=how == "right")
        self.press("submit", body, does=f"picks {picked(task, body['option_id'])}")

    def withdraw(self, instance_id: str, what: str) -> None:
        """Someone else finds a question faulty (assessment.invalidate). Nothing moves on
        screen; the learner's next answer is the first one that is read without it."""
        self.t += sandbox.STEP
        assessment.invalidate(self.db, [instance_id], reason="found faulty", by="export")
        self.view = orchestrator.view(self.db, orchestrator.owned_run(self.db, sandbox.STUDENT, self.view["run_id"]))
        self._seen(f"does nothing; meanwhile {what} is found faulty and withdrawn")

    def walk(self, does: dict | None = None, stop_at: str | None = None) -> None:
        if self.view["screen"] == "welcome":
            self.press("start")
        while self.view["screen"] == "task" and self.key != stop_at:
            how = (does or {}).get(self.key, "right")
            if how == "skip":
                self.press("skip")
            else:
                self.answer(how)

    def practise(self, questions: int = 1) -> None:
        """Answers this many of the lesson's questions right, step by step."""
        for n in range(questions):
            if n:
                self.next()
            while self.view["screen"] == "task":
                self.quietly("submit", self.semantic({"right": True}))
                self.settle()
            self._seen("answers it right")

    def next(self) -> None:
        """From a question's result to the next one, past the choice of a new question type."""
        if "stay" in self.view["actions"]:
            self.press("stay", does="chooses to stay with this kind of question")
        if self.view["screen"] == "result":
            self.press("next", does="presses “Next”")

    def on_record(self, done: tuple[str, ...], tried: tuple[str, ...] = ()) -> None:
        """What the course would hold after these operations were practised: written straight into
        the throwaway database, because the way there is dozens of questions long."""
        for i, op in enumerate((*done, *tried)):
            level = curriculum.MASTERY_TYPE if op in done else 1
            self.db.add(Mastery(user_id=sandbox.STUDENT, module_id="singly", operation=op, attempts=3, passes=2,
                                type_unlocked=level, active_type_level=level, best_perfect_type=level if op in done else 0,
                                last_seen=self.t + timedelta(minutes=i)))
        self.db.commit()


def _unit(op: str) -> str:
    unit = curriculum.unit_of(op)
    return f"Unit {curriculum.UNITS.index(unit) + 1} ({unit.title})"


def picked(task: dict, option_id: str) -> str:
    label = next(c["label"] for c in task["choices"] if c["id"] == option_id)
    return f"“{label}”"


def _said(d: dict) -> dict:
    return {k: x for k, x in d.items() if x not in (None, [], "")}


def on_screen(v: dict) -> dict:
    """What a learner can read and press, without the board's drawing data."""
    turn, task, placing = v.get("teacher_turn") or {}, v.get("task") or {}, v.get("placement") or {}
    out = {"screen": v["screen"], "title": turn.get("title"), "mira": turn.get("text"),
           "buttons": [(placing.get("labels") or {}).get(a, a) for a in v["actions"]]}
    if v.get("lesson"):
        out["lesson"] = "Unit {number}: {title}".format(**v["lesson"]["unit"])
    if task:
        out["question"] = {k: task.get(k) for k in ("key", "title", "prompt", "code", "pick", "caption") if task.get(k)}
        out["question"]["choices"] = [c["label"] for c in task.get("choices") or []]
    if v["screen"] == "help":
        demo = (v.get("help") or {}).get("demo") or {}
        out["example"] = {k: demo.get(k) for k in ("title", "prompt", "caption") if demo.get(k)}
    if placing.get("exit"):
        out["ends"] = placing["exit"]["reason"]
    return {k: x for k, x in out.items() if x is not None}


def map_on_screen(p: dict) -> dict:
    """The learning map as a learner reads it. The link to the questions is drawn only when none
    of the buttons beside Mira opens them."""
    moves = p["mira"]["moves"]
    asks = any(m["do"] == "placement" for m in moves)
    links = [f"{p['report']['label']} ({p['report']['on']})"] if p["report"] else []
    links += [p["placement"]["label"]] if p["placement"] and not asks else []
    cards = []
    for u in p["units"]:
        marks = [*(["Suggested"] if u["suggested"] else []), *(["Under way"] if u["under_way"] else []),
                 *([u["verified"]["text"]] if u["verified"]["text"] else [])]
        cards.append(_said({"unit": f"Unit {u['number']}: {u['title']}", "progress": u["progress"]["text"], "marks": marks,
                            "button": u["open"]["label"] if u["available"] else None, "locked": u["locked_text"]}))
    s = p["suggestion"]
    return _said({"screen": "map", "title": p["mira"]["title"], "mira": p["mira"]["text"],
                  "buttons": [m["label"] for m in moves], "links": links,
                  "suggested": f"Unit {s['number']} · {s['activity']}: {s['reason']}" if s else None, "cards": cards})


def profile_on_screen(p: dict) -> dict:
    if not p["available"]:
        return {"screen": "profile", "title": p["title"], "text": p["text"], "buttons": [p["primary"]["label"]]}
    s = p["suggestion"]
    return _said({
        "screen": "profile", "title": p["title"], "date": p["on"], "mira": f"{p['mira']['title']}. {p['mira']['text']}",
        "size": p["size"]["text"], "partial": p["partial"],
        "groups": {g["title"]: [_said({"skill": i["name"], "why": i["why"],
                                       "what_happened": [f"{h['question']}: {h['text']}" for h in i["happened"]]})
                                for i in g["items"]] or g["empty"] for g in p["groups"]},
        "looked_at": {(f"Unit {c['number']}: " if c["number"] else "") + c["title"]: c["text"] for c in p["coverage"]},
        "suggested": f"Unit {s['number']} · {s['activity']}: {s['reason']}" if s else None, "preferred": p["preferred"],
        "buttons": [p["primary"]["label"]]})


def dialog_on_screen(no: dict) -> dict:
    stay = no["choices"]["stay"]
    return {"screen": "question", "title": no["title"], "text": no["detail"],
            "buttons": [no["choices"]["go"]["label"], stay["label"] if stay else "Back"]}


def _whole(v: dict) -> dict:
    return json.loads(json.dumps(v, default=str))


def _status(rp: Replay) -> dict:
    return _whole(orchestrator.status(rp.db, sandbox.STUDENT))


def build() -> dict:
    kept = {"views": {}, "status": {}, "path": {}, "profile": {}, "refused": {}}
    status, journeys = kept["status"], {}

    def play(moves, **switches) -> Replay:
        rp = Replay(kept, **switches)
        try:
            with runtime.use(rp.overrides()):
                moves(rp)
        finally:
            rp.close()
        return rp

    def journey(name: str, about: str, moves, **switches) -> None:
        journeys[name] = {"about": about, "steps": play(moves, **switches).steps}

    # ── one attempt after another, from the map and back to it ──

    def walked(name: str, does: dict):
        def moves(rp: Replay) -> None:
            rp.look()
            rp.tap("Find my starting point")
            rp.walk(does)
            end = rp.view["placement"]["exit"]
            start = end.get("start_with")
            rp.keep(f"placed:{end['reason']}" + (f":{start['unit']}" if start else ""))
            rp.read(keep=name)
            rp.tap("View my learning plan")
            kept["path"].setdefault(f"suggested:{name}", rp.page)
            rp.first_move()
        return moves

    for name, (does, about) in WALKS.items():
        journey(name, about, walked(name, does))
    journey("goes_back", "A miss in Unit 1 and one in Unit 2: each is looked at once more.",
            walked("goes_back", {"P01": "wrong", "P04": "wrong"}))

    def assisted(rp: Replay) -> None:                  # the example first
        status["never_opened"] = _status(rp)
        rp.look(keep="first_visit")
        rp.read("opens the profile's address by hand", keep="none")
        rp.look("goes back to the learning path")
        rp.tap("See an example")
        rp.keep("example")
        rp.press("continue")
        rp.walk({"D1": "wrong"})
        rp.read(keep="assisted")
    journey("assisted", "They watch the example first, and miss the question it was about.", assisted)

    def helped(rp: Replay) -> None:
        rp.look()
        rp.tap("See an example")
        rp.press("continue")
        rp.walk()
        rp.read(keep="right_after_the_example")
        rp.tap("View my learning plan")
        kept["path"].setdefault("suggested:right_after_the_example", rp.page)
    journey("helped", "They watch the example first, and then every answer is right.", helped)

    def resumed(rp: Replay) -> None:
        rp.place()
        rp.keep("welcome")
        status["not_started"] = _status(rp)
        rp.walk(stop_at="D2")
        rp.press("pause", does="presses “Pause”")
        rp.keep("paused")
        status["under_way"] = _status(rp)
        rp.look("closes the page, and comes back to the learning path", keep="continue_placement")
        rp.read("opens the profile's address by hand", keep="running")
        rp.look("goes back to the learning path")
        rp.first_move()
        rp.walk()
        status["ended"] = _status(rp)
        rp.read()
        rp.tap("View my learning plan")
        rp.tap("See my learning profile")
        rp.tap("View my learning plan")
    journey("resumed", "They take a break in the middle, go on, and open the profile again from the map.", resumed)

    def interrupted(rp: Replay) -> None:
        rp.place()
        rp.walk({"D1": "wrong"}, stop_at="P01")
        asked = rp.refused(restart=True)                # the server asks before it ends the questions, and they agree
        rp.open("opens an old practice plan instead, and agrees to end the questions", **asked["choices"]["go"]["send"])
        rp.look(keep="go_on_from_answers")
        rp.place("opens “Find your starting point” again", restart=True)
        rp.keep("picked_up")
        rp.walk()
        rp.read()
    journey("interrupted", "Another plan cuts it off; later they go on from their answers.", interrupted)

    def stopped(rp: Replay) -> None:
        rp.look()
        rp.tap("Find my starting point")
        rp.walk(stop_at="D2")
        rp.press("finish")
        rp.keep(f"placed:{engine.STOPPED}")
        rp.read(keep="stopped")
        rp.tap("View my learning plan")
        rp.card("front")
        rp.keep("lesson_chosen")
        status["in_the_lesson"] = _status(rp)
        rp.refused(keep="done", intent="placement")
        rp.press("start", does="presses “Start” in the lesson")
        rp.keep("lesson_first_question")
        rp.look("goes back to the learning path", keep="lesson_first_question")
    journey("stopped", "They end the questions after two, read what was seen, then choose Unit 1.", stopped)

    def straight_to_unit_5(rp: Replay) -> None:
        rp.look()
        rp.tap("Find my starting point")
        rp.press("finish")
        rp.look("goes back to the learning path")
        rp.card("compose")
        rp.keep("lesson_unit_5")
        rp.press("start", does="presses “Start” in the lesson")
        rp.practise()
        rp.look("goes back to the learning path", keep="lesson_in_unit_5")
    journey("straight_to_unit_5", "They open the questions, answer none, and go straight to Unit 5.", straight_to_unit_5)

    def no_questions(rp: Replay) -> None:              # the invitation itself, declined
        rp.place()
        rp.press("skip")
        rp.keep(f"placed:{engine.SKIPPED}")
        rp.read("opens the profile's address by hand", keep="skipped_all")
        rp.look(keep="skipped")
        rp.card("two_pointers")
    journey("no_questions", "They choose a unit instead of any question.", no_questions)

    def unit_in_the_middle(rp: Replay) -> None:
        rp.place("opens “Find your starting point” from the card of Unit 2", op="insertAtTail")
        rp.keep("welcome_from_a_unit_card")
        rp.walk(stop_at="D2")
        rp.look("goes back to the learning path")
        rp.card("sweep", yes=False, keep="unfinished_placement")
        rp.walk({"D2": "wrong"}, stop_at="P04")
        rp.look("goes back to the learning path")
        rp.card("front")
        rp.keep("lesson_chosen_in_the_middle")
        rp.look("goes back to the learning path")
        rp.tap("See my learning profile")
    journey("unit_in_the_middle", "In the middle of the questions they look at Unit 3, go on, then choose Unit 1 after all.",
            unit_in_the_middle)

    def one_withdrawn(rp: Replay) -> None:             # the same two answers end `short` after two questions
        rp.place()
        rp.press("start")
        first = rp.view["task"]["instance_id"]
        rp.answer("wrong")
        rp.withdraw(first, "the first question")
        rp.walk({"D1a": "wrong"})
        rp.keep("placed:after_a_correction")
        rp.read(keep="one_withdrawn")
        rp.tap("View my learning plan")
        kept["path"].setdefault("suggested:after_a_correction", rp.page)
    journey("one_withdrawn", "They miss two questions about arrows, but the first one was faulty: one miss is left, "
                             "and the questions go on.", one_withdrawn)

    # ── the learner's own way ──

    def another_unit(rp: Replay) -> None:
        rp.look()
        rp.tap("Find my starting point")
        rp.walk({"D2": "wrong"})
        rp.read()
        rp.tap("View my learning plan")
        rp.tap("Choose another unit")
        rp.card("sweep")
        rp.press("start", does="presses “Start” in the lesson")
        rp.look("goes back to the learning path", keep="another_unit_under_way")
        rp.first_move()
        rp.practise(2)
        rp.t += timedelta(days=1)
        rp.look("leaves, and comes back the next day", keep="comes_back_to_a_lesson")
        rp.tap("See my learning profile")
    journey("another_unit", "Unit 1 is suggested. They choose Unit 3, and are met there from then on.", another_unit)

    def changes_units(rp: Replay) -> None:
        rp.look()
        rp.tap("Choose a unit")
        rp.card("walk")
        rp.press("start", does="presses “Start” in the lesson")
        rp.look("goes back to the learning path")
        rp.card("compose", yes=False, keep="unfinished_lesson_first_question")
        rp.practise(2)
        rp.next()
        rp.look("goes back to the learning path", keep="lesson_under_way")
        rp.refused(keep="unfinished_lesson_to_placement", intent="placement")
        rp.card("compose", keep="unfinished_lesson")
        rp.look("goes back to the learning path")
        rp.card("walk")
    journey("changes_units", "They start in Unit 2, want Unit 5, stay once, then change over and come back.", changes_units)

    def leaves_a_mistake(rp: Replay) -> None:          # the question on screen has a wrong answer already
        rp.look()
        rp.card("walk")
        rp.press("start")
        rp.quietly("submit", rp.semantic({"right": False}))
        rp.settle()
        rp.refused(keep="unfinished_lesson_with_a_mistake", intent="lesson", op="sortList")
        rp.refused(keep="unfinished_lesson_to_check", intent="challenge", goal="KC03")
    play(leaves_a_mistake)

    def checking(rp: Replay) -> None:                  # a check of one skill, from the profile menu
        rp.refused(keep="unknown_unit", intent="lesson", op="insertAtMiddle")
        rp.open("opens a check of one skill", intent="challenge", goal="KC03")
        if rp.view["screen"] == "welcome":
            rp.press("start", does="presses “Start”")
        rp.look("goes back to the learning path", keep="check_under_way")
        rp.card("front", keep="unfinished_check")
    play(checking)

    # ── later on the course, and the course's own order ──

    def unit_done(rp: Replay) -> None:
        rp.on_record(UNIT_OPS["front"], tried=())
        rp.look(keep="unit_done")
        here = orchestrator._here(rp.db, sandbox.STUDENT, "singly", "agent_practice", None, judged=True)
        kept["path"]["checked"] = _whole(learning_path.page(dataclasses.replace(
            here, verified=frozenset({"insertAtHead", "insertIntoEmpty"}))))
    play(unit_done, placement="on")
    play(lambda rp: (rp.on_record((), tried=("insertAtTail",)), rp.look(keep="returning")))
    play(lambda rp: (rp.on_record(tuple(curriculum.ALL_UNIT_OPS)), rp.look(keep="all_done")), placement="on")
    play(lambda rp: rp.look(keep="no_placement"), placement="on")

    def in_order(rp: Replay) -> None:
        rp.look(keep="ordered:first_visit")
        rp.tap("Find my starting point")
        rp.walk({"P04": "wrong", "P03": "wrong", "D3": "wrong"})
        rp.read(keep="ordered:later")
        rp.tap("View my learning plan")
        kept["path"].setdefault("ordered:later", rp.page)
        rp.refused(keep="locked", intent="lesson", op="insertAtTail")
        rp.first_move()
        rp.press("start", does="presses “Start” in the lesson")
        rp.on_record(UNIT_OPS["front"][1:], tried=())
        rp.practise()
        rp.look("goes back to the learning path")
    journey("in_order", "The units open one after another. Unit 2 is suggested, and Unit 1 comes first.", in_order,
            access=course.ORDERED)

    def in_order_changes(rp: Replay) -> None:
        rp.on_record(UNIT_OPS["front"])
        rp.look(keep="ordered:unit_done")
        rp.first_move()
        rp.press("start", does="presses “Start” in the lesson")
        rp.look(keep="ordered:lesson_under_way")
        rp.card("front", yes=False, keep="unfinished_ordered_lesson")
    play(in_order_changes, access=course.ORDERED)
    play(lambda rp: rp.look(keep="ordered:no_placement"), access=course.ORDERED, placement="on")

    def switched_back(rp: Replay) -> None:             # a lesson the open map opened, and the map is ordered again
        rp.look()
        rp.card("compose")
        rp.press("start", does="presses “Start” in the lesson")
        rp.access = course.ORDERED
        with runtime.use(rp.overrides()):
            rp.look(keep="ordered:open_lesson_goes_on")
            rp.refused(keep="closed_again", intent="lesson", op="insertAtTail")
    play(switched_back)

    # ── the profiles that say why there is none ──

    def nothing_counts(rp: Replay) -> None:
        rp.place()
        rp.walk({"D1": "wrong"}, stop_at="D1a")
        rp.press("finish")
        ids = [e["instance"] for e in rp.db.get(orchestrator.TeachingRun, rp.view["run_id"]).state["attempt"]["log"]]
        assessment.invalidate(rp.db, ids, reason="found faulty", by="export")
        rp.read(keep="nothing_counts")
        rp.look(keep="nothing_counts")
    play(nothing_counts)
    kept["profile"]["changed"] = placement_report.nothing(placement_report.CHANGED)

    def closed(rp: Replay) -> None:
        rp.refused(keep="closed", intent="placement")
    play(closed, placement="on")

    # signed with this machine's own secret: a name stands in the file (what one holds: test_teaching_receipts.py)
    for kind in ("path", "profile"):
        for name, p in kept[kind].items():
            if p.get("available", True):
                p["receipt"] = f"receipt:{kind}:{name}"

    return {"_about": "Generated by backend/export_placement_views.py: synthetic learners through the real server code, "
                      "no model. Every question marked 'pb', every rule behind the order, and every sentence of the "
                      "profile and the map is an unreviewed draft. The samples in `by_hand` rest on a state that was "
                      "written in, not reached. Do not edit by hand.",
            "by_hand": BY_HAND,
            "versions": {"version": placement_first.VERSION, "bank": placement_bank.VERSION, "rules": engine.VERSION,
                         "report": placement_report.VERSION, "path": learning_path.VERSION, "map": course.MAP_VERSION},
            **kept, "journeys": journeys}


def render(data: dict) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def for_page(data: dict) -> dict:
    return {k: data[k] for k in PAGE_KEYS}


def main() -> None:
    data = build()
    FIXTURES_PATH.write_text(render(data), encoding="utf-8", newline="\n")
    PAGE_PATH.write_text(render(for_page(data)), encoding="utf-8", newline="\n")
    counts = ", ".join(f"{len(data[k])} {k}" for k in ("views", "path", "profile", "refused", "journeys"))
    print(f"wrote {counts}\n  {FIXTURES_PATH}\n  {PAGE_PATH} (without the journeys)")


if __name__ == "__main__":
    main()

"""The learning map (TA6.6 Phase D): what the path page shows a learner, and what Mira says there.

Pure: what orchestrator.path read once (`Here`) goes in, the page comes out. Reading the map
creates no plan, no exercise and no fact, and asks no model. It rests on the course's record, the
placement's own answers and what the rubric has verified. With Mira's next steps on
(TUTOR_AGENT_PATH, `Here.next`) it also says which exercise comes next: the rule's choice in
Group A, and in Group B the one its planner chose earlier from the same list (pathway.for_map).

Four things that never stand for each other on a unit card:
  available   the unit can be opened now. On the open map (course.OPEN) all five can, always;
              in the course's order a unit opens when the one before it is done
  suggested   at most one unit, the unit of the one suggestion there is. A suggestion is not a
              result, and choosing another unit is not one either
  verified    single operations the rubric verified from independent work (assessment.py).
              There is no verified unit, and nothing here makes one
  progress    the course's own record: an operation is done after a clean ordering pass (help is
              allowed there)

`suggestion` is the one place a recommendation comes from. With Mira's next steps on it is one
exercise (`here.next`, Phase E). Off, it is the placement's place to begin (placement_report.start)
for as long as the learner has not practised there. The card's mark, the reason Mira gives, the
profile and what is recorded when a unit is opened (`chosen`) all read it, and so does what Mira
says before the reason (`mira`, `_of_next`).

`under_way` says what opening something else would close, and `leaving` the question the
learner is asked first. While a part of TA6.6 is on, nothing else that is opened (a unit, the
questions, a check, an old practice plan) closes a lesson, a check or answered questions before
they say so (orchestrator.Unfinished). A bare `restart` starts the same thing over, and that asks
nothing. Two more things end without a question: an old practice plan (no page opens one now; it
moves into what is opened, as in TA6.5), and a plan whose learner is moved to another group
(teaching_tool.py assign).

A lesson is over when its unit is done and no question is on screen (`over`): there is nothing
in it to go back to. Mira then says that the unit is done and what comes next, and that is the main
button; the unit stays there to review. A question still open keeps the lesson open, whatever the
unit says: it is gone on with, or closed after a yes.

The words are drafts, in the teacher's sheet (teaching_tool.py lines).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .. import curriculum
from . import next_rules, next_step, pathway, placement
from . import placement_engine as engine
from . import placement_first as first
from . import placement_report as report
from .course import MAP_VERSION, OPEN, ORDERED, access_of, cut_off_counts
from .receipts import Receipt

VERSION = "path4"                                       # path4 (TA6.6): a lesson whose unit is done is over once
                                                        # no question is open, and what comes next leads
                                                        # path3 (TA6.6 E): with TUTOR_AGENT_PATH=on the suggestion is
                                                        # one exercise, and a unit card may offer a check first
                                                        # path2: what a page suggested is read from its receipt
NEW, AGAIN, GO_ON = "new", "again", "go_on"            # how "Find my starting point" stands, when it may be opened
CONTINUE_LESSON, CONTINUE_PLACEMENT, SUGGESTED = "continue_lesson", "continue_placement", "suggested"
RETURNING, FIRST_VISIT, EXPLORE = "returning", "first_visit", "explore"
KINDS = (CONTINUE_LESSON, CONTINUE_PLACEMENT, SUGGESTED, RETURNING, FIRST_VISIT, EXPLORE)
WAITING = "waiting"                                     # Group B's planner was asked: nothing is suggested yet
NOTHING = "none"                                        # on record: a page that suggested nothing
UNIT = report.UNIT                                      # unit id -> (its number, the unit)
FIRST_UNIT = curriculum.UNITS[0].id

# ── the words (drafts) ─────────────────────────────────────────────────────────

SAYS = {                                                # Mira on the map: (title, text)
    "continue_lesson": ("Welcome back", "Your lesson in Unit {number}, “{title}”, is still open. {done}"),
    "continue_placement": ("Welcome back", "You stopped after {questions} about your starting point. Go on there, or choose "
                                           "a unit. Choosing a unit ends the questions."),
    "suggested": ("A place to start", "{strength} {reason}"),
    "suggested:next": ("What comes next", "{reason}"),
    "suggested:back": ("Welcome back", "Last time you worked on {titles}. {reason}"),
    "suggested:done": ("Unit {number} is done", "You put every operation in it in order without a mistake. {reason}"),
    "suggested:done_back": ("Welcome back", "Unit {number} is done. {reason}"),
    "suggested:done_first": ("Unit {number} is done", "One thing from it is worth another look before you go on. {reason}"),
    "suggested:all_done": ("All five units are done", "{reason}"),
    "waiting": ("One moment", "{text}"),
    "returning": ("Welcome back", "You were working on Unit {number}, “{title}”. Go on there, or choose another unit."),
    "chosen": ("Welcome back", "You opened Unit {number}, “{title}”. It is ready when you are. Or choose another unit."),
    "unit_done": ("Welcome back", "Unit {number}, “{title}”, is done. Which unit would you like next?"),
    "unit_done:ordered": ("Welcome back", "Unit {before} is done. Unit {number}, “{title}”, comes next."),
    "all_done": ("Welcome back", "All five units are done. Review any of them whenever you like."),
    "first_visit": ("Where would you like to start?",
                    "I can ask you up to {most} short questions to see where to begin. No points, no timer, and “Not sure” "
                    "is fine. New to p = p.next? See an example first. Or choose any unit."),
    "first_visit:ordered": ("Where would you like to start?",
                            "I can ask you up to {most} short questions to see where to begin. No points, no timer, and "
                            "“Not sure” is fine. New to p = p.next? See an example first. Or start with Unit {number}."),
    "explore": ("All five units are open", "Start with Unit 1, or go straight to the idea you want to practise. You can "
                                           "change units whenever you like."),
    "explore:ordered": ("Your learning path", "Start with Unit {number}. Each unit opens when the one before it is done."),
}
MOVE = {"start": "Start Unit {number}", "continue": "Continue Unit {number}", "go_on": "Go on with Unit {number}",
        "review": "Review Unit {number}", "choose": "Choose a unit", "another": "Choose another unit",
        "questions": "Go on with the questions"}
CARD = {"new": "Start", "started": "Continue", "done": "Review"}
# What one does in a unit. Its card says this until the learner has begun there: the unit's idea
# (curriculum.UNITS) is written in code words, and it answers some of the starting point's questions.
ABOUT = {"front": "Add or remove the first node.", "walk": "Add or remove a node further along.",
         "sweep": "Go through a whole list to delete it or turn it around.",
         "two_pointers": "Use two pointers in one list, or to join two lists.",
         "compose": "Sort a list with ideas from the other units."}
OFFER = {NEW: "Find my starting point", AGAIN: "Find my starting point", GO_ON: MOVE["questions"]}
PROFILE = "See my learning profile"
LOCKED = "Finish “{title}” to open this unit."
PROGRESS = {"one": "{done} of 1 operation done", "many": "{done} of {total} operations done"}
CHECKED = "Checked: {names}"
UNCHECKED = "Not checked yet: {names}"                  # on the card of a unit that is done
SO_FAR = {"first": "Your first question is waiting.", "none": "No question finished yet.",    # a unit's card counts operations
          "one": "1 question finished so far.", "many": "{n} questions finished so far."}
ASKED_SO_FAR = {"one": "1 question so far.", "many": "{n} questions so far."}      # the questions about a starting point

# Opening something while other work is under way (409, code `unfinished`): what happens to it.
LEAVE = {
    "lesson": ("Leave your lesson in Unit {number}?", "{going}, your lesson in Unit {number} closes. Your answers stay saved."),
    "check": ("Leave the check?", "{going}, your check closes. Your answers stay saved."),
    "placement": ("End the questions?",
                  "{going}, the questions end here, after {questions}. You cannot go on with them later. Your answers stay "
                  "saved, and your learning profile shows what they say."),
}
OPEN_QUESTION = {                                       # what becomes of the question on screen (course.cut_off_counts)
    False: "The question on screen will not count.", True: "The question on screen is recorded as not finished."}
COME_BACK = "You can open Unit {number} again whenever you like."      # on the open map: a lesson that closes is not over
GOING = {"unit": "If you open Unit {number} now", "placement": "If you look for your starting point now",
         "check": "If you start a new check now", "practice": "If you start a practice plan now"}
GO = {"unit": "Open Unit {number}", "placement": "Find my starting point", "check": "Start the check",
      "practice": "Start the practice plan"}
UNKNOWN_UNIT = "Choose a unit of this path."
RETRY_MS = 600                                          # how often the page looks again while Group B's planner chooses


def texts() -> list[tuple[str, str, str]]:
    """Every line above for the teacher's sheet: (where, key, text). The blanks in curly brackets
    are filled in for each learner."""
    out = []
    for key, (title, text) in SAYS.items():
        out += [(f"The learning map: Mira ({key})", f"map:{key}:title", title), (f"The learning map: Mira ({key})",
                                                                                  f"map:{key}", text)]
    for kind, (title, text) in LEAVE.items():
        out += [(f"The learning map: before a {kind} is closed", f"leave:{kind}:title", title),
                (f"The learning map: before a {kind} is closed", f"leave:{kind}", text)]
    lines = [("a button", "button", MOVE), ("a card's button", "card", CARD), ("a link", "link", OFFER),
             ("a card before the learner has begun the unit", "about", ABOUT), ("a card's progress", "progress", PROGRESS),
             ("how far a lesson is", "so_far", SO_FAR), ("how far the questions are", "asked_so_far", ASKED_SO_FAR),
             ("before work is closed", "going", GOING),
             ("the question on screen, before a lesson is closed", "open_question", OPEN_QUESTION),
             ("a button that closes the work under way", "go", GO)]
    for where, key, table in lines:
        out += [(f"The learning map: {where}", f"map_{key}:{k}", t) for k, t in table.items()]
    out += [(f"The learning map: {where}", f"map_{key}", t) for where, key, t in (
        ("a link", "profile", PROFILE), ("a locked card", "locked", LOCKED), ("before a lesson is closed", "come_back", COME_BACK),
        ("what was checked on a card", "checked", CHECKED), ("a unit that does not exist", "unknown_unit", UNKNOWN_UNIT))]
    return out


def _questions(n: int) -> str:
    return f"{n} question{'s' if n != 1 else ''}"


# ── the work under way, and leaving it ─────────────────────────────────────────

WORK = {first.PLAN: "placement", "game": "lesson", "fixed": "check"}      # a run's plan -> what leaving it is about


def named(run) -> str:
    """What a learner's yes names (CreateRun.leaving): this run, and what it is now. A starting
    point that has become a lesson is the same run and other work (orchestrator._begin_unit), so
    a yes to ending the questions never closes the lesson they became."""
    return f"{run.id}:{WORK.get((run.state or {}).get('plan'), 'plan')}"


def _plan(run) -> str | None:
    """What a run is, while it is open: its plan. None: no run, or one on its summary."""
    return None if run is None or run.screen in ("summary", "ended") else (run.state or {}).get("plan")


def open_lesson(run) -> str | None:
    """The unit whose lesson is open, on its first screen too: it can be gone on with, whatever
    the map says about its unit by now (course.opening)."""
    return (run.focus or {}).get("unit") if _plan(run) == "game" else None


def checking(run) -> bool:
    return _plan(run) == "fixed"


def on_screen(run) -> str | None:
    """The question on screen that is not answered to its end, or None. On its result it is closed."""
    st = (run.state if run is not None else None) or {}
    screen = st.get("paused_from") if st.get("screen") == "paused" else st.get("screen")
    return st.get("instance") if screen != "result" else None


def over(run, mastery) -> bool:
    """Is a lesson over although it was never closed? Its unit is done in the course's record,
    something was finished in it, and no question is open: nothing would be lost by leaving."""
    return (_plan(run) == "game" and bool((run.state or {}).get("finished")) and on_screen(run) is None
            and curriculum.unit_mastered(UNIT[run.focus["unit"]][1], mastery))


def busy(run, mastery) -> bool:
    """Is a lesson, a check or the questions about a starting point open? Then the map asks no
    planner: what comes next is decided when that is over."""
    return _plan(run) in WORK and run.screen != "placed" and not over(run, mastery)


def under_way(run, mastery=None) -> dict | None:
    """The work that opening something else would close: a lesson or a check with a question
    answered or on screen, or a starting point with an answer. None when nothing would be
    lost: no plan, one on its first screen or its summary, a lesson that is `over`, an old practice
    plan (it moves into the lesson, as before). `mastery`: the course's record. `done`: the questions done, the skipped ones left out.
    `counts`: would the question on screen go into the course's record as it is now."""
    if run is None or run.screen in ("summary", "ended") or (mastery is not None and over(run, mastery)):
        return None
    st = run.state or {}
    plan = st.get("plan")
    none = {"unit": None, "number": None, "title": None, "operation": None}
    if plan == first.PLAN:
        at = st["attempt"]
        if at["status"] != first.RUNNING or not first.usable(at) or not any(engine.given(e) for e in at["log"]):
            return None
        return {"kind": WORK[plan], **none, "done": len(at["log"]), "first": False, "open_question": bool(st.get("instance"))}
    if plan not in ("game", "fixed"):
        return None
    asked = on_screen(run)
    finished = st.get("finished") or []
    if not finished and not asked:
        return None
    way = {"kind": WORK[plan], "done": sum(f.get("how") != "skipped" for f in finished), "first": not finished,
           "open_question": asked}
    if plan == "fixed":
        return {**way, **none}
    number, unit = UNIT[run.focus["unit"]]
    prog = (st.get("parent") or st).get("progress")                  # the lesson's question, under a side question too
    return {**way, "unit": unit.id, "number": number, "title": unit.title, "operation": run.focus["operation"],
            "open_question": asked and not placement.running(st),    # the warm-up's are in no course record
            "counts": cut_off_counts(run, "restart", prog)}


def _so_far(way: dict) -> str:
    n = way["done"]
    if way["kind"] == "placement":
        return ASKED_SO_FAR["one" if n == 1 else "many"].format(n=n)
    return SO_FAR["first" if way["first"] else "none" if not n else "one" if n == 1 else "many"].format(n=n)


def unfinished(way: dict | None) -> dict | None:
    """The work under way as the page gets it."""
    if way is None:
        return None
    return {**{k: way[k] for k in ("kind", "unit", "number", "title", "operation", "done")}, "text": _so_far(way)}


def _back_to(way: dict, unit) -> dict | None:
    """The move that keeps the work under way. Going on with the questions takes the unit they
    were about to open along: the profile comes back to it (placement_first.preferred_of). A
    check has none: no page of the learner's opens one yet."""
    if way["kind"] == "lesson":
        return {"do": "lesson", "operation": way["operation"], "label": MOVE["continue"].format(number=way["number"])}
    if way["kind"] == "placement":
        return {"do": "placement", **({"operation": unit.ops[0]} if unit is not None else {}), "label": MOVE["questions"]}
    return None


def leaving(way: dict, name: str, to: str, unit=None, *, open_map: bool = False) -> dict:
    """The question before work is closed, for `to`: a `unit` (which one), finding a starting
    point (`placement`), a `check` or an old `practice` plan. It changes nothing. `choices.go.send`
    is what says yes: to closing the work `name` stands for (`named`), and no other that may be
    open by then.
    `open_map`: every unit can be opened now, the one that closes too."""
    number = UNIT[unit.id][0] if unit is not None else None
    title, text = LEAVE[way["kind"]]
    detail = text.format(number=way["number"], going=GOING[to].format(number=number), questions=_questions(way["done"]))
    if way["kind"] == "lesson":
        detail += " " + OPEN_QUESTION[way["counts"]] if way["open_question"] else ""
        detail += " " + COME_BACK.format(number=way["number"]) if open_map else ""
    return {"detail": detail, "code": "unfinished", "title": title.format(number=way["number"]),
            "unfinished": unfinished(way),
            "choices": {"stay": _back_to(way, unit), "go": {"label": GO[to].format(number=number),
                                                            "send": {"restart": True, "leaving": name}}}}


# ── what the map is made from ──────────────────────────────────────────────────

@dataclass(frozen=True)
class Here:
    """Where one learner stands, read once by the server (orchestrator._here)."""
    access: str                                         # course.OPEN | course.ORDERED
    mastery: dict                                       # the course's record, with the locks this access has
    titles: dict                                        # operation -> its name
    found: report.Found | str = report.NONE             # the profile's answers, or why there is no profile
    profile: dict | None = None                         # {attempt, on}: the ended attempt a profile page is about
    offer: str | None = None                            # new | again | go_on: "Find my starting point" may be opened
    asked: int = 0                                      # the questions behind the learner in an attempt cut off
    practised: frozenset = frozenset()                  # the units practised in a lesson since that attempt ended
    way: dict | None = None                             # the work under way (under_way)
    lesson: str | None = None                           # the unit whose lesson is open (open_lesson)
    verified: frozenset = frozenset()                   # the operations the rubric has verified
    next: object = None                                 # what Mira suggests now (pathway.Next); None: TUTOR_AGENT_PATH=off
    as_of_seq: int = 0

    @property
    def open_units(self) -> tuple[str, ...]:
        return tuple(u.id for i, u in enumerate(curriculum.UNITS) if curriculum.unit_unlocked(i, self.mastery))


def _tried(here: Here, op: str) -> bool:
    return (here.mastery.get(op) or {}).get("attempts", 0) > 0


def unit_state(here: Here, unit) -> str:
    """The course's record of a unit, in one word."""
    if curriculum.unit_mastered(unit, here.mastery):
        return "done"
    return "started" if any(_tried(here, op) for op in unit.ops) else "new"


def next_operation(here: Here, unit) -> str:
    """What a lesson of this unit practises next, by the course's own order."""
    seen = {op: (here.mastery.get(op) or {}).get("last_seen") for op in unit.ops}
    return curriculum.next_op_in_unit(unit, here.mastery, seen)


def _last_unit(here: Here):
    """The unit practised last, by the course's record (whatever mode it was in)."""
    seen = [(m["last_seen"], op) for op in curriculum.ALL_UNIT_OPS
            if (m := here.mastery.get(op)) and m.get("attempts") and m.get("last_seen")]
    return curriculum.unit_of(max(seen)[1]) if seen else None


def _frontier(here: Here):
    """In the course's order: the unit to do now, the first open one that is not done."""
    units = [UNIT[u][1] for u in here.open_units]
    return next((u for u in units if not curriculum.unit_mastered(u, here.mastery)), units[-1])


# ── the one suggestion ─────────────────────────────────────────────────────────

_BUTTON = {"new": "start", "started": "go_on", "done": "review"}


def _begins(here: Here, card: dict) -> str:
    """The button that starts a card's exercise."""
    if card["for"] == "continue":
        return MOVE[_BUTTON[unit_state(here, UNIT[card["unit"]][1])]].format(number=card["number"])
    return next_rules.words()["decision"][card["for"]]["label"].format(number=card["number"])


def _instead(here: Here, card: dict) -> str:
    """The second button. On the map "the unit" could be any of the five, so it is named."""
    w = next_rules.words()
    if card["for"] == "continue":
        return w["map"]["instead"].format(begin=_begins(here, card))
    return next_step.instead(card)


def _start(card: dict, label: str) -> dict:
    """A move that opens a unit with this very exercise."""
    return {"do": "lesson", "operation": card["operation"], "label": label, "choice": "suggestion", "card": next_step.handle(card)}


def _exercise(here: Here) -> dict | None:
    """The one exercise suggested now (TA6.6 E, pathway.for_map), in the shape of a unit's suggestion."""
    now = here.next
    if now.card is None:
        return None
    c, other = now.card, now.other
    number, unit = UNIT[c["unit"]]
    placed = not isinstance(here.found, str)
    reason = now.text if not now.lessons else next_rules.words()["map"]["lesson"].format(reason=now.text)
    return {"ref": f"next:{next_step.handle(c)}", "source": "lessons" if now.lessons else "placement",
            "report": here.found.words["version"] if placed else None, "attempt": here.found.at["id"] if placed else None,
            "unit": unit.id, "number": number, "title": unit.title, "operation": c["operation"], "activity": c["title"],
            "reason_code": now.reason or c["reasons"][0], "reason": reason, "card": next_step.handle(c), "kind": c["for"], "choice": "suggestion",
            "note": next_step.note(c), "button": _begins(here, c),
            "instead": _start(other, _instead(here, other)) if other else None}


def suggestion(here: Here) -> dict | None:
    """The one unit suggested now, with its reason and its button, or None. It comes from the
    placement's own answers, counted again each time, and ends when the learner has practised
    in that unit since. In the course's order a unit that is not open yet is never the
    button: the open one is, and the reason says so. With TUTOR_AGENT_PATH=on it is one
    exercise, from everything on record (`_exercise`), and it changes with each answer."""
    if here.next is not None:
        return _exercise(here)
    if isinstance(here.found, str):
        return None
    s = report.start(here.found)
    if s.unit in here.practised:
        return None
    unit, reason, later = UNIT[s.unit][1], s.reason, None
    if s.unit not in here.open_units:
        now = _frontier(here)
        w = here.found.words
        reason = (w["later"].format(cause=s.cause, number=s.number, open_number=UNIT[now.id][0]) if s.skill
                  else w["later_any"].format(number=s.number, open_number=UNIT[now.id][0]))
        unit, later = now, s.unit
        if unit.id in here.practised:
            return None
    number, op = UNIT[unit.id][0], next_operation(here, unit)
    attempt = here.found.at["id"]
    return {"ref": f"{attempt}:{unit.id}:{s.code}", "source": "placement", "report": here.found.words["version"],
            "attempt": attempt, "unit": unit.id, "number": number, "title": unit.title,
            "operation": op, "activity": here.titles.get(op, op), "reason_code": s.code, "reason": reason,
            **({"later": later} if later else {}),
            "button": MOVE[_BUTTON[unit_state(here, unit)]].format(number=number)}


_KEPT = ("source", "report", "attempt", "unit", "operation", "reason_code", "later", "card", "kind")


def _kept(s: dict | None) -> dict | None:
    return {k: s[k] for k in _KEPT if s.get(k) is not None} if s else None


def issued(page: dict) -> dict:
    """What a map's receipt holds (receipts.py): the suggestion on it, or that there was none, and
    what Mira's message was about (KINDS)."""
    return {"suggestion": _kept(page["suggestion"]), "mira": page["mira"]["kind"]}


def chosen(here: Here, unit, access: str, page: Receipt | None = None, *, sent: bool = False) -> dict:
    """What a lesson's record keeps of the map it was opened from. Three things that are never
    read from one another:
      now        what the server suggests at this moment
      suggested  what it suggested on the page the learner chose from. Only from that page's
                 receipt (`page`): without one, or with one the server did not make (`sent`), it
                 is not known, whatever the request says. `issued` names the page and its age
      followed   the learner's choice: was the unit they opened the one suggested there? None
                 when nothing was suggested or that is not known. Not known is not a no. And
                 False says only that it was another unit: `mira` is what her message on that
                 page was about. Unless it is `suggested`, she was offering something else (the
                 lesson they were in) and the suggestion was a mark on a card
    `shown` puts the first two side by side:
      same     the page suggested what is suggested now, to the last detail
      other    an earlier suggestion: the page was read before something changed
      none     the page suggested nothing
      unknown  `receipt` says why: `missing` or `unverified`
    That the page was on screen is the browser's word. The choice is a preference, never a sign
    of what they can do, and no planner reads it."""
    now = _kept(suggestion(here))
    seen = page.says["suggestion"] if page else None
    how = "unknown" if page is None else "none" if seen is None else "same" if seen == now else "other"
    return {"version": MAP_VERSION, "path": VERSION, "access": access, "open": list(here.open_units), "shown": how,
            "receipt": "verified" if page else "unverified" if sent else "missing",
            "issued": {"receipt": page.id, "as_of_seq": page.as_of_seq, "at": page.at} if page else None,
            "suggested": seen, "mira": page.says["mira"] if page else None,
            "followed": seen["unit"] == unit.id if seen else None, "now": now}


# ── Mira on the map ────────────────────────────────────────────────────────────

def _open(here: Here, unit, label: str, operation: str | None = None) -> dict:
    return {"do": "lesson", "operation": operation or next_operation(here, unit),
            "label": MOVE[label].format(number=UNIT[unit.id][0]), **({"choice": "review"} if label == "review" else {})}


def _units(here: Here, label: str) -> list[dict]:
    """"Choose a unit": only where there is one to choose."""
    return [{"do": "units", "label": MOVE[label]}] if len(here.open_units) > 1 else []


def _message(kind: str, moves: list[dict], says: str | None = None, **fill) -> dict:
    """`key` names the message by its words: the same words are said once per visit, and words
    that changed (another question done, a correction) are new ones."""
    title, text = SAYS[says or kind]
    title, text = title.format(**fill), " ".join(text.format(**fill).split())
    name = hashlib.sha256(f"{title}|{text}".encode()).hexdigest()[:10]
    return {"key": f"{kind}:{name}", "kind": kind, "title": title, "text": text, "moves": moves}


def mira(here: Here, s: dict | None) -> dict:
    """One message and the moves that stay beside it. Unfinished work first; then the
    suggestion, for as long as nothing was practised since; then the unit they opened last and
    have not begun, or where they were; then the first visit. A learner who chose another unit
    is met there, not sent back."""
    way, ordered = here.way, here.access == ORDERED
    if way and way["kind"] == "lesson":
        return _message(CONTINUE_LESSON,
                        [_open(here, UNIT[way["unit"]][1], "continue", way["operation"]), *_units(here, "another")],
                        number=way["number"], title=way["title"], done=_so_far(way))
    asked = way["done"] if way and way["kind"] == "placement" else here.asked if here.offer == GO_ON else 0
    if asked:
        return _message(CONTINUE_PLACEMENT,
                        [{"do": "placement", "begin": "start", "label": MOVE["questions"]}, *_units(here, "choose")],
                        questions=_questions(asked))
    if here.next is not None and (told := _of_next(here, s)):
        return told
    if here.next is None and s and not here.practised:
        return _message(SUGGESTED,
                        [{"do": "lesson", "operation": s["operation"], "label": s["button"]}, *_units(here, "another")],
                        strength=report.opening(here.found, report.start(here.found)), reason=s["reason"])
    last = _last_unit(here)
    if here.lesson and here.lesson != (last.id if last else None) and (last is not None or here.next is not None):      # opened, and left again on its first screen
        number, unit = UNIT[here.lesson]
        return _message(RETURNING, [_open(here, unit, _BUTTON[unit_state(here, unit)]), *_units(here, "another")], "chosen",
                        number=number, title=unit.title)
    if last is not None and last.id in here.open_units:        # not a unit that a switch back to the order closed
        return _returning(here, last, ordered)
    if here.offer:
        label = first.LABELS["welcome"]
        if here.offer != AGAIN:
            begin = [{"do": "placement", "begin": "start", "label": label["start"]},
                     {"do": "placement", "begin": "help", "label": label["help"]}]
            unit = _frontier(here)
            return _message(FIRST_VISIT, begin + (_units(here, "choose") or [_open(here, unit, "start")]),
                            "first_visit:ordered" if ordered else None, number=UNIT[unit.id][0],
                            most=first.most_text(engine.load()))
    if ordered:
        unit = _frontier(here)
        return _message(EXPLORE, [_open(here, unit, "start"), *_units(here, "another")], "explore:ordered",
                        number=UNIT[unit.id][0])
    return _message(EXPLORE, _units(here, "choose"))


def _of_next(here: Here, s: dict | None) -> dict | None:
    """Mira with what comes next (TA6.6 E): the exercise, why, and the other way to begin. A learner
    who has just opened another unit is met there instead (None)."""
    if here.next.waiting:
        return _message(WAITING, _units(here, "choose"), text=next_rules.words()["waiting"]["map"])
    if s is None or (here.lesson and here.lesson != s["unit"]):
        return None
    last = _last_unit(here)                                  # a unit that is done is there to review, never the way on
    done = last if last is not None and curriculum.unit_mastered(last, here.mastery) else None
    moves = [_start(here.next.card, s["button"]), *([s["instead"]] if s["instead"] else []),
             *([_open(here, done, "review")] if done else []), *_units(here, "another")]
    if s["source"] == "placement":
        return _message(SUGGESTED, moves, strength=report.opening(here.found, report.start(here.found)), reason=s["reason"])
    if done:
        says = ("suggested:all_done" if curriculum.all_mastered(here.mastery) else "suggested:done_back" if here.next.back
                else "suggested:done" if s["unit"] != done.id else "suggested:done_first")
        return _message(SUGGESTED, moves, says, number=UNIT[done.id][0], reason=here.next.text if here.next.back else s["reason"])
    if here.next.back:                                       # a day or more later: where they were, then what comes
        titles = [here.titles.get(op, op) for op in here.next.back]
        said = titles[0] if len(titles) == 1 else f"{', '.join(titles[:-1])} and {titles[-1]}"
        return _message(SUGGESTED, moves, "suggested:back", titles=said, reason=here.next.text)
    return _message(SUGGESTED, moves, "suggested:next", reason=s["reason"])


def brief(here: Here) -> dict:
    """The suggestion at the end of a lesson: its reason and the moves, as on the map. None while Group B's
    planner has yet to be asked again (a question was withdrawn since, or answers came from elsewhere):
    she is asked when the map opens, and the rule's choice in the meantime would be Group A's."""
    now, s = here.next, None if here.next.ask else suggestion(here)
    w = next_rules.words()
    if now.waiting:
        return {"waiting": True, "text": w["waiting"]["map"], "moves": [], "retry_after_ms": RETRY_MS}
    if s is None:
        return {"waiting": False, "text": None, "moves": []}
    return {"waiting": False, "text": s["reason"], "activity": s["activity"], "note": s["note"],
            "moves": [_start(now.card, s["button"]), *([s["instead"]] if s["instead"] else [])]}


def changed(here: Here, text: str, unit) -> dict:
    """409, code `changed`: the exercise a unit was to open with is not to be had any more. Nothing
    was opened; what Mira suggests now, and the unit as its own first screen."""
    s = suggestion(here)
    moves = ([_start(here.next.card, s["button"])] if s else []) + [{**_open(here, unit, "start"), "choice": "start"}]
    return {"detail": text, "code": "changed", "title": next_rules.words()["map"]["changed_title"], "suggestion": s, "moves": moves}


def _choices(here: Here, unit, s: dict | None) -> dict | None:
    """What a unit's card offers when the answers so far do not speak for beginning there: one
    check first, the unit as it is, or what Mira suggests. The unit opens at once either way. In a
    unit that is done, one new question for what is not checked yet, or the unit once more."""
    offer = here.next.offers.get(unit.id) if here.next is not None else None
    if offer is None or (s and s["unit"] == unit.id):
        return None
    w, number, done = next_rules.words()["map"], UNIT[unit.id][0], curriculum.unit_mastered(unit, here.mastery)
    first = {"do": "lesson", "operation": offer["operation"], "label": w["quick"], "choice": "quick_check"}
    if done:                                        # what is done and not checked yet, or the unit once more
        moves = [first, _open(here, unit, "review")]
    else:
        moves = [first, {"do": "lesson", "operation": next_operation(here, unit), "label": w["start"].format(number=number), "choice": "start"}]
    if s:
        moves.append(_start(here.next.card, w["follow"].format(suggested=s["number"])))
    return {"text": w["left" if done else "unsure"].format(number=number), "moves": moves}


def _returning(here: Here, last, ordered: bool) -> dict:
    number = UNIT[last.id][0]
    done = sum(curriculum.op_mastered(here.mastery.get(op)) for op in last.ops)
    if done < len(last.ops):
        return _message(RETURNING, [_open(here, last, "go_on"), *_units(here, "another")], number=number, title=last.title)
    if curriculum.all_mastered(here.mastery):
        return _message(RETURNING, _units(here, "choose"), "all_done")
    if ordered:
        unit = _frontier(here)
        label = _BUTTON[unit_state(here, unit)]
        return _message(RETURNING, [_open(here, unit, label), *_units(here, "another")], "unit_done:ordered",
                        before=number, number=UNIT[unit.id][0], title=unit.title)
    return _message(RETURNING, _units(here, "choose"), "unit_done", number=number, title=last.title)


# ── the page ───────────────────────────────────────────────────────────────────

def _card(here: Here, i: int, unit, s: dict | None) -> dict:
    state = unit_state(here, unit)
    mine = bool(here.way) and here.way["kind"] == "lesson" and here.way["unit"] == unit.id
    available = unit.id == here.lesson or unit.id in here.open_units      # an open lesson can always be gone on with
    before = next((u for u in reversed(curriculum.UNITS[:i]) if not curriculum.unit_mastered(u, here.mastery)), None)
    ops = [{"operation": op, "title": here.titles.get(op, op),
            "state": "done" if curriculum.op_mastered(here.mastery.get(op)) else "started" if _tried(here, op) else "new",
            "verified": op in here.verified} for op in unit.ops]
    checked, left = ([o["title"] for o in ops if o["verified"] == is_so] for is_so in (True, False))
    done = sum(o["state"] == "done" for o in ops)
    held = state == "new"                               # the idea is met in the lesson first (ABOUT)
    return {
        "id": unit.id, "number": i + 1, "title": unit.title,
        "big_idea": ABOUT[unit.id] if held else unit.big_idea, "watch_for": [] if held else list(unit.watch_for),
        "groups": [list(g) for g in unit.groups], "operations": ops,
        "available": available, "locked_text": None if available else LOCKED.format(title=before.title),
        "suggested": bool(s) and s["unit"] == unit.id, "under_way": mine,
        "progress": {"state": state, "done": done, "total": len(ops), "text": PROGRESS["one" if len(ops) == 1 else "many"].format(done=done, total=len(ops))},
        "verified": {"count": len(checked), "text": CHECKED.format(names=", ".join(checked)) if checked else None,
                     "left": UNCHECKED.format(names=", ".join(left)) if left and state == "done" else None},
        "open": {"operation": here.way["operation"] if mine else next_operation(here, unit),
                 "label": CARD["started" if mine else state], **({"choice": "review"} if state == "done" and not mine else {})},
        **({"choices": _choices(here, unit, s) if available else None} if here.next is not None else {}),
    }


def page(here: Here) -> dict:
    s = suggestion(here)
    units = [_card(here, i, u, s) for i, u in enumerate(curriculum.UNITS)]
    says = mira(here, s)
    return {
        "version": VERSION, "access": here.access, "as_of_seq": here.as_of_seq, "mira": says,
        "unfinished": unfinished(here.way), "suggestion": s,
        **({"next": {"waiting": here.next.waiting, "ask": here.next.ask, "retry_after_ms": RETRY_MS}} if here.next is not None else {}),
        "report": {**here.profile, "label": PROFILE} if here.profile else None,
        "placement": {"state": here.offer, "label": OFFER[here.offer]} if here.offer else None,
        "units": units,
        "totals": {"units_done": sum(u["progress"]["state"] == "done" for u in units), "units": len(units),
                   "operations_done": sum(u["progress"]["done"] for u in units),
                   "operations": sum(u["progress"]["total"] for u in units)},
    }

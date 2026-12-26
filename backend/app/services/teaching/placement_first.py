"""A placement-first run (TA6.6 Phase B): "Find your starting point", before a unit is
chosen. Here: its words, its state, and what its facts say. The controller's part is in
orchestrator.py, the choices in placement_engine.py and its rules file, the questions in
placement_bank.py.

- One attempt is a few short questions (placement_rules: six, up to four more; it can end
  sooner). The same for every group: code decides every step, no model is asked, and a
  decision row says which step of the route asked and why.
- The run has no unit, no focus and no course session. A unit chosen on the map (intent
  "lesson") turns the same run into that unit's lesson, once (`unit_chosen`).
- Each answer is a prediction (`probe_answered`, purpose `diagnose`): never marked on
  screen, never a sample. The lab's tasks keep their own skill, as in the warm-up. A new
  question's skill is a proposal, so its answer counts for nothing anywhere else.
- Every fact of an attempt carries `placement: place3` and the attempt's id, and only
  those are ever read back as its answers: not ordinary practice on the same tasks, not
  the first lesson's warm-up (place2), not another attempt.
- The example, once watched, stays help that came before the answers: in an attempt that
  was skipped, in the first lesson's warm-up (`watched`).
- An attempt keeps the bank and the rules it began with. Cut off (a restart, a
  reassignment, another plan) it is not over: the next opening goes on from its facts.
  When this server no longer has those versions its answers are never read under others:
  the run closes, and a new attempt begins.
- It ends once, with one `placement_ended` fact: the exit (placement_engine.EXITS), every
  answer in order, the groups, what each unit was asked, what was not asked and why.
- A question found faulty is withdrawn (assessment.invalidate: an `evidence_invalidated`
  fact, written in any one of the student's runs). What was asked and answered stays on
  record; from then on that answer chooses no question, stops nothing and is in no group.
  The question keeps its place in the attempt and is never asked again. The marks are read
  from the facts before every step of the route (`marked`); the outcome of an attempt that
  is over stays as it was recorded, and the attempt stays over.

The first lesson's warm-up (placement.py, place2) is TA6.5's and unchanged.
TUTOR_AGENT_PLACEMENT picks one: on = the warm-up, first = this, off = neither.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import TeachingEvent
from .. import adaptive_controller as lab
from .. import curriculum
from . import events as ev
from . import placement_bank, projection, runtime
from . import placement_engine as engine
from .policies import Proposal

VERSION = "place3"
PLAN = "placement"                      # run.state["plan"] and run.objective, until a unit is chosen
RUNNING, ENDED, INTERRUPTED = "running", "ended", "interrupted"

# ── the words (drafts, in the teacher's sheet: teaching_tool.py lines) ─────────

NUMBER = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
TITLE = "Find your starting point"
PURPOSE = ("I ask up to {most} short questions about diagrams, to see where to start. No points, no timer, and “Not "
           "sure” is a fine answer. The number of questions is not a score, and a few look alike on purpose.")
WELCOME = PURPOSE + " New to code like p = p.next? See the example first. Or choose a unit yourself."
WATCHED = "You have seen the example. " + PURPOSE + " Start when you are ready, or choose a unit yourself."
AGAIN = ("You stopped in the middle, and your answers are saved. Go on where you left off. If you choose a unit, the "
         "questions close.")
QUESTION = "Question {n}. No marks: your best guess, or “Not sure”."
MORE = "The number of questions is not a score."        # beside the first one: the map opens it past the first screen
EXAMPLE_LINE = ("Each circle is a node, and its arrow leads to the next node. NULL means the list ends there. Labels "
                "such as head and p each point to one node. Go back when you are ready.")
CHOOSE = "Choose a unit on your learning path when you are ready."
CLOSED_NOW = "The questions are closed now, and your answers so far are saved."
# exit -> (title, text). A unit chosen on the map has none: the lesson's own first screen comes
# next, after CLOSED_NOW when the questions were still running.
EXIT = {
    engine.COMPLETE: ("That is all I need", f"Thanks. Your answers are saved. {CHOOSE}"),
    engine.LIMIT: ("That is enough for now",
                   "Thanks. Your answers are saved. I would still like to look at a few things, and we can do that "
                   f"while you practise. {CHOOSE}"),
    engine.MISSING: ("One idea to practise first",
                     "Your answers are saved. I stop here because the other questions build on one idea: {about}. {say}"),
    engine.STOPPED: ("We stop here", f"OK. {CLOSED_NOW} {CHOOSE}"),
    engine.SKIPPED: ("No questions for now", "OK. Choose a unit on your learning path. Unit 1 comes first."),
}
SKIPPED_OPEN = "OK. Choose a unit on your learning path. All five are open."    # on the open map no unit comes first
LABELS = {
    "welcome": {"start": "Find my starting point", "help": "See an example", "skip": "Choose a unit"},
    "task": {"submit": "Save my answer", "skip": "Skip this question", "finish": "End the questions"},
    "help": {"continue": "Back to the questions"},      # the page has a Back of its own: to the map
}
GO_ON = "Go on"                         # the first screen's Start, when earlier answers are picked up
# Why it did not open (409). Nothing was ended or written.
CLOSED = "Finding a starting point is not open right now."
DONE = "These questions can be done only once. Your answers are saved."
CHANGED = "These questions have changed since you started. Open “Find your starting point” again."
# A lesson or a check under way is another matter: learning_path.leaving asks before it closes.
RESUME = {"welcome": "Find your starting point: ready when you are.",
          "placed": "Your answers are saved. Choose a unit to start.",
          engine.SKIPPED: "Choose a unit on your learning path to start."}
UNDER_WAY = "You were finding your starting point."


def texts() -> list[tuple[str, str, str]]:
    """Every line above as a learner can read it: (where, key, text)."""
    rules = engine.load()
    where = "Find your starting point"
    out = [(f"{where}: the title", "title", TITLE), (f"{where}: Mira on its first screen", "welcome", welcome_text(rules)),
           (f"{where}: Mira on its first screen, after the example", "watched", WATCHED.format(most=most_text(rules))),
           (f"{where}: Mira when earlier answers are picked up", "again", AGAIN),
           (f"{where}: Mira on the first question", "question:first", question_text(1)),
           (f"{where}: Mira on each other question (n = 2, 3, ...)", "question", QUESTION.format(n=2)),
           (f"{where}: Mira beside the example", "example", EXAMPLE_LINE)]
    for reason, (title, text) in EXIT.items():
        out.append((f"{where}: the title when it ends ({reason})", f"exit_title:{reason}", title))
        if reason != engine.MISSING:
            out.append((f"{where}: Mira when it ends ({reason})", f"exit:{reason}", text))
    out.append((f"{where}: Mira when it ends ({engine.SKIPPED}), on the open map", f"exit:{engine.SKIPPED}:open", SKIPPED_OPEN))
    out.append((f"{where}: Mira before a unit's welcome, when it was chosen in the middle", "closed_now", CLOSED_NOW))
    for skill, s in rules["start_with"].items():
        for place in (s, *s.get("unless", ())):
            out.append((f"{where}: Mira when it ends ({engine.MISSING}, {skill}, {place['unit']})",
                        f"exit:{engine.MISSING}:{skill}:{place['unit']}",
                        EXIT[engine.MISSING][1].format(about=s["about"], say=place["say"])))
    for screen, table in LABELS.items():
        out += [(f"{where}: a button", f"button:{screen}:{action}", label) for action, label in table.items()]
    out.append((f"{where}: a button when earlier answers are picked up", "button:welcome:go_on", GO_ON))
    out += [(f"{where}: why it did not open", f"refused:{k}", t)
            for k, t in (("closed", CLOSED), ("done", DONE), ("changed", CHANGED))]
    out += [(f"{where}: the entry card's line", f"resume:{k}", t) for k, t in (*RESUME.items(), ("under_way", UNDER_WAY))]
    return out


def most_text(rules: dict) -> str:
    most = engine.most(rules)
    return NUMBER[most] if most < len(NUMBER) else str(most)


def welcome_text(rules: dict) -> str:
    return WELCOME.format(most=most_text(rules))


def question_text(n: int) -> str:
    return QUESTION.format(n=n) + (f" {MORE}" if n == 1 else "")


def welcome(at: dict) -> tuple[str, str]:
    rules = engine.load(at["rules"])
    return TITLE, AGAIN if at["log"] else WATCHED.format(most=most_text(rules)) if at["examples"] else welcome_text(rules)


def end_line(ended: dict) -> tuple[str, str] | None:
    """The exit's title and words, or None (a unit was chosen: its lesson speaks next)."""
    if ended["reason"] not in EXIT:
        return None
    title, text = EXIT[ended["reason"]]
    if ended["reason"] == engine.SKIPPED and runtime.map_open():
        text = SKIPPED_OPEN
    start = ended.get("start_with") or {}
    return title, text.format(about=start.get("about"), say=start.get("say"))


def resume_hint(state: dict) -> str:
    at = state.get("attempt") or {}
    screen, n = state.get("screen"), len(at.get("log") or [])
    if screen == "placed" and (at.get("exit") or {}).get("reason") == engine.SKIPPED:     # there are no answers
        return RESUME[engine.SKIPPED]
    return RESUME.get(screen) or (f"{UNDER_WAY} {n} question{'s' if n != 1 else ''} so far." if n else UNDER_WAY)


# ── the state of an attempt (run.state["attempt"]) ─────────────────────────────

def usable(at: dict | None) -> bool:
    """Does this server still have the questions and the rules the attempt began with?"""
    return bool(at and at.get("version") == VERSION and engine.known(at.get("rules"))
                and placement_bank.known(at.get("bank")) and engine.load(at["rules"])["bank"] == at["bank"])


def files(at: dict) -> tuple[dict, dict]:
    return engine.load(at["rules"]), placement_bank.items(at["bank"])


def fresh(preferred: dict | None = None) -> dict:
    return {"id": ev.new_id("pa"), "version": VERSION, "bank": engine.load()["bank"], "rules": engine.VERSION,
            "status": RUNNING, "log": [], "examples": [], "preferred": preferred, "picked_up": None, "exit": None}


def opening(past: list[dict], preferred: dict | None, seen: list[tuple[str, str]] = ()) -> dict:
    """The attempt a new run works on: the last one, when it was cut off and its versions
    are still here (its answers come from its own facts), else a new one. `seen`: the
    examples this student has watched (`watched`); the ones its rules show are help."""
    last = past[-1] if past else None
    if last is None or last["status"] == ENDED or not usable(last):
        at = fresh(preferred)
    else:
        at = {**{k: last[k] for k in ("id", "version", "bank", "rules")}, "status": RUNNING,
              "log": [dict(e) for e in last["log"]], "preferred": preferred or last["preferred"],
              "picked_up": len(last["log"]), "exit": None}
    ref = engine.load(at["rules"])["example"]["ref"]
    return {**at, "examples": [help_id for help_id, shown in seen if shown == ref]}


def entry(step: str, item: str, outcome: str, *, instance: str | None, assisted: bool = False,
          seen_before: bool = False) -> dict:
    return {"step": step, "item": item, "instance": instance, "outcome": outcome, "assisted": bool(assisted),
            "seen_before": bool(seen_before), "withdrawn": False}


def marked(log: list[dict], withdrawn) -> list[dict]:
    """The same questions in the same order with the same first answers, and which of them
    are withdrawn by now (`withdrawn`: the instance ids the student's corrections name)."""
    return [{**e, "withdrawn": e["instance"] in withdrawn} for e in log]


def tags(at: dict) -> dict:
    """What marks a fact as this attempt's own."""
    return {"placement": at["version"], "attempt": at["id"]}


def versions(at: dict) -> dict:
    return {k: at[k] for k in ("version", "bank", "rules")}


def reference(at: dict) -> dict:
    """What the lesson keeps of the attempt it came from (the rest is in the facts)."""
    return {"id": at["id"], **versions(at), "status": at["status"], "exit": (at.get("exit") or {}).get("reason")}


def proposal(ask: engine.Ask, at: dict, barred=()) -> Proposal:
    """The route's step as its decision row keeps it, with the rules file's reason. When a
    question of the route is out because it was withdrawn (`barred`), the row says so and
    names it: the reason alone would read as if the learner had missed or skipped it."""
    route = [k for s in engine.load(at["rules"])["route"] for k in s["ask"]]
    counted = {e["item"] for e in at["log"] if not e["withdrawn"]}      # this showing was not the faulty one
    gone = [k for k in dict.fromkeys(route) if k in barred and k not in counted]
    note = " A question was found faulty: no answer to it counts, and it is not asked again." if gone else ""
    return Proposal("diagnose", item_key=ask.item, purpose="diagnose", rule="placement.route", reason=ask.why + note,
                    basis={"placement": {**versions(at), "attempt": at["id"], "step": ask.step, "part": ask.part,
                                         "asked": len(at["log"]), **({"withdrawn": gone} if gone else {})}},
                    reason_code="diagnose_start")


def example_view(rules: dict) -> dict:
    return lab._public_task(rules["example"]["ref"][len("lab:"):])


def preferred_of(operation: str | None) -> dict | None:
    """The unit card the learner came from, kept as a wish: the unit need not be open."""
    unit = curriculum.unit_of(operation) if operation else None
    return {"operation": operation, "unit": unit.id} if unit is not None else None


# ── what the page sees ─────────────────────────────────────────────────────────

def view(state: dict, actions: list[str]) -> dict:
    """The attempt as the page may show it: how far it is, the buttons' words, and when it
    is over why, and how much of each unit was asked. Never what was right, what an answer
    was taken to mean, a skill or a group."""
    at = state["attempt"]
    if not usable(at):
        return {"version": at.get("version"), "status": "unavailable", "asked": len(at.get("log") or []), "text": CHANGED}
    rules, bank = files(at)
    out = {"version": at["version"], "status": at["status"], "asked": len(at["log"]), "most": engine.most(rules),
           "labels": {a: t for a, t in LABELS.get(state["screen"], {}).items() if a in actions},
           "preferred": at.get("preferred")}
    if at["log"] and "start" in out["labels"]:
        out["labels"]["start"] = GO_ON
    if at["status"] == ENDED:
        out["exit"] = dict(at["exit"])
        out["coverage"] = engine.coverage(bank, at["log"])
    return out


def public_exit(outcome: dict) -> dict:
    """The exit as the page gets it: the reason, and where to begin when a skill is missing
    (a unit and what it practises; never the skill's id or the answers)."""
    e = outcome["exit"]
    out = {"reason": e["reason"]}
    if e.get("start_with"):
        out["start_with"] = {k: e["start_with"][k] for k in ("unit", "operation", "about", "say")}
    return out


# ── an attempt read back from its facts ────────────────────────────────────────

KINDS = ("run_started", "navigated", "help_delivered", "probe_answered", "skipped", "placement_ended", "unit_chosen",
         "run_ended", "evidence_invalidated")


def _own(e: dict) -> str | None:
    """The attempt a fact belongs to, or None (ordinary practice, the warm-up, anything else)."""
    p = e.get("payload") or {}
    return p.get("attempt") if p.get("placement") == VERSION else None


def _logged(e: dict) -> dict | None:
    """One question of an attempt, from the fact that closed it."""
    p = e.get("payload") or {}
    if e["kind"] not in ("probe_answered", "skipped"):
        return None
    return entry(p.get("route_step"), p.get("item_key"), p.get("outcome") if e["kind"] == "probe_answered" else "skipped",
                 instance=e.get("instance_id"), assisted=p.get("assisted"), seen_before=p.get("seen_before"))


def attempts(events: list[dict]) -> list[dict]:
    """Every attempt in one student's facts (oldest first), rebuilt from the facts alone:
    its versions, its log, the examples watched, how it stands, the outcome it recorded and
    the unit chosen after it. Pure; the run's state must agree with it. A question that these
    facts withdraw, whichever run did, stays in the log and is marked; the recorded outcome
    keeps the marks of the moment the attempt ended."""
    out: dict[str, dict] = {}
    of_run: dict[str, str] = {}
    for e in events:
        p, kind = e.get("payload") or {}, e["kind"]
        if kind == "run_started":
            pl = p.get("placement") if isinstance(p.get("placement"), dict) else {}
            if pl.get("version") != VERSION:
                continue
            a = out.setdefault(pl["attempt"], {
                "id": pl["attempt"], "version": VERSION, "bank": pl.get("bank"), "rules": pl.get("rules"), "log": [],
                "examples": [], "preferred": None, "outcome": None, "unit": None, "runs": [],
                "started_at": e.get("occurred_at"), "ended_at": None, "ended_seq": None})
            a["status"] = RUNNING
            a["preferred"] = pl.get("preferred") or a["preferred"]
            a["examples"] = list(pl.get("examples") or [])          # every one watched until then
            a["runs"].append(e.get("run_id"))
            of_run[e.get("run_id")] = a["id"]
            continue
        a = out.get(of_run.get(e.get("run_id"), "") if kind == "run_ended" else _own(e) or "")
        if a is None:
            continue
        if kind == "run_ended":
            a["status"] = INTERRUPTED if a["status"] == RUNNING else a["status"]
        elif kind == "help_delivered":
            a["examples"].append(p.get("help_id"))
        elif kind == "placement_ended":
            a.update(status=ENDED, outcome=p, ended_at=e.get("occurred_at"), ended_seq=e.get("seq"))
        elif kind == "unit_chosen":
            a["unit"] = {k: p.get(k) for k in ("operation", "unit")}
        elif kind == "navigated":
            a["preferred"] = p.get("preferred") or a["preferred"]
        elif (question := _logged(e)) is not None:
            a["log"].append(question)
    gone = projection.invalidated(events)
    for a in out.values():
        a["log"] = marked(a["log"], gone)
    return list(out.values())


def history(db: Session, user_id: str, module_id: str, scope: str) -> list[dict]:
    rows = db.execute(select(TeachingEvent.kind, TeachingEvent.payload, TeachingEvent.run_id, TeachingEvent.instance_id,
                             TeachingEvent.occurred_at, TeachingEvent.seq)
                      .where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
                             TeachingEvent.scope == scope, TeachingEvent.kind.in_(KINDS))
                      .order_by(TeachingEvent.seq)).all()
    return attempts([{"kind": k, "payload": p or {}, "run_id": r, "instance_id": i, "seq": n,
                      "occurred_at": at.isoformat() if at else None} for k, p, r, i, at, n in rows])


def watched(db: Session, user_id: str, module_id: str, scope: str) -> list[tuple[str, str]]:
    """Every time an example was on this student's screen before a placement's questions, in
    any version of it: (help id, what it showed)."""
    rows = db.execute(select(TeachingEvent.payload)
                      .where(TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id,
                             TeachingEvent.scope == scope, TeachingEvent.kind == "help_delivered",
                             TeachingEvent.instance_id.is_(None)).order_by(TeachingEvent.seq)).scalars()
    return [(p["help_id"], p.get("ref")) for p in rows if (p or {}).get("placement")]


def may_begin(past: list[dict]) -> bool:
    """May this student begin (or go on)? An attempt with answers is done once: asking its
    questions again would give a second answer to each (today's rules say after which exits
    it may be done again, whatever rules it had)."""
    last = past[-1] if past else None
    if last is None or last["status"] != ENDED:
        return True
    return ((last["outcome"] or {}).get("exit") or {}).get("reason") in engine.load()["again_after"]


def status(past: list[dict]) -> dict:
    """For the entry: is it open to this student, and how does it stand."""
    last = past[-1] if past else None
    out = {"open": runtime.placement_first() and may_begin(past), "attempt": last["status"] if last else "none"}
    if last is not None and last["status"] == ENDED:
        out.update(exit=((last["outcome"] or {}).get("exit") or {}).get("reason"), ended_at=last["ended_at"])
    return out


# ── what a planner may read of it (memory.assemble) ────────────────────────────

ABOUT = ("First observations from a short placement on the day in `at`, not from a lesson. Not graded, not evidence of "
         "mastery and not citable: later answers say more. Do not tell the student how it went. The skills in "
         "`unreviewed` rest on labels no teacher has reviewed.")
PARTLY = "not_in_this_record"


def _read(log: list[dict]) -> dict:
    """What the rules read of each question of a log."""
    return {e["instance"]: engine.says(e) for e in log}


def observed(events: list[dict], withdrawn=()) -> dict | None:
    """The last ended attempt as a planner may read it, made from the answers that are in
    these facts: the ones the caller may read (this run's for `agent`, after a consent
    epoch's start, up to the decision). An answer to a question withdrawn by then says
    nothing; `withdrawn` adds the corrections written outside these facts (another run may
    hold the one that names this run's question). The recorded outcome rests on every
    answer, so nothing is taken from it: the groups are made again, and how it ended is
    named only when every question it rests on is here and says what it said then. None when
    there is nothing to read or this server does not have the attempt's versions."""
    end = next((e for e in reversed(events) if e["kind"] == "placement_ended" and _own(e)), None)
    if end is None:
        return None
    p = end["payload"]
    if not usable(p):
        return None
    rules, bank = files(p)
    log = marked([x for e in events if _own(e) == p["attempt"] and (x := _logged(e)) is not None],
                 projection.invalidated(events) | set(withdrawn))
    table = engine.grouped(rules, bank, log)
    if not any(c["answered"] for c in table.values()):
        return None
    out = {"about": ABOUT, "at": (end.get("occurred_at") or "")[:10] or None,
           "exit": (p.get("exit") or {}).get("reason") if _read(log) == _read(p["log"]) else PARTLY,
           "answered": sum(c["answered"] for c in table.values()), "skipped": sum(c["skipped"] for c in table.values())}
    for g in ("demonstrated", "needs_practice", "worth_checking"):
        out[g] = [k for k in sorted(table) if table[k]["group"] == g]
    out["unreviewed"] = [k for k in sorted(table) if table[k]["answered"] and table[k]["proposed"]]
    return out

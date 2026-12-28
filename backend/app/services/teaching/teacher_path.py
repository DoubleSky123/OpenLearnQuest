"""One learner's path as a teacher reads it (TA6.6 Phase H). Admin only and never part of a
student's view. Reading it calls no model and writes nothing: everything here comes from the
append-only facts, the stored decisions and the versioned files.

    read(db, user_id) ->
      placements   every attempt at finding a starting point: each question, the answer, how it
                   ended, what it said about each skill, and when the profile was on screen
      skills       what the answers say about each skill now, answer by answer, what is still open
                   after a mistake, and what the rubric has verified (never the same thing)
      now          what is suggested to this learner now, who chose it and why: on the learning map,
                   and beside the finished question of an open lesson (`lesson`)
      steps        every next step on record, the oldest first (`step_of`). A step is a decision as it
                   was made. `standing` says whether it is still what is suggested, and how many of
                   the answers it rested on were withdrawn since. Only `now` is a suggestion that holds
      uncertain    what nobody knows yet about this learner, said as such
      sources      who decided, counted: a real model, a fake one, a stand-in, the rule, a
                   fallback, shadow. They are never one number
      drafts       the files these decisions rest on that no teacher has reviewed

One step answers, in this order: when it was decided and with which answers, what the options
were, what the model proposed and whether it was allowed, what the rule would have done, what ran,
what the learner did with it, whether the question on screen was the one that was named, the help
there was and whether the page confirmed it, how it went, and the next answer on the same skill
without help. What is not on record is None and is named in `unknown`.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from .. import misconceptions as mc
from . import (assessment, assign, check_bank, cost, decisions, follow_ups, next_record, next_rules, next_step, pathway, placement_bank,
               placement_first, placement_report, projection, runtime, teacher, unit_bank)
from . import events as ev
from .contracts import DEFAULT_SCOPE
from .policies import Proposal

VERSION = "tp3"          # tp3: a finished unit opened again, and the checks an operation still needs; tp2: whether a decision is still what is suggested (`standing`); Unit 1's withdrawn answers say so
MOST = 60                                   # steps in one answer; the ones before are counted in `earlier`

MOMENTS = {
    ("path", "placement_done"): "On the map, after the short questions",
    ("path", "return"): "Back on the map",
    ("path", None): "On the map, after a lesson",
    ("between", "start"): "When the lesson began",
    ("between", "chosen"): "The learner opened this exercise from the map",
    ("between", "instead"): "The learner took the other way on",
    ("between", None): "After a question",
}
STATE_WORDS = {"checked": "verified by the rubric", "shown": "shown on their own", "open": "something is still open",
               "need": "needs practice", "uncertain": "not sure yet", "practised": "practised, not shown yet",
               "unknown": "not seen yet"}
BASIS_WORDS = {"lesson": "from their lessons", "placement": "from the short questions"}
HOW_WORDS = {"helped": "right only with help", "corrected": "wrong first, then put right", "missed": "wrong, and not put right"}
NEEDS_WORDS = {"fresh": "a new kind of question, right on the first try without help",
               "transfer": "one more such answer, in another operation than the mistake"}
STEP_WORDS = {"locate": "finding the wrong line", "repair": "fixing the line", "order": "putting the lines in order",
              "pick": "a question about a diagram", "fill": "filling in a line"}
FOR_WORDS = {"continue": "Go on with the unit", "practice": "Practise one idea", "check": "A check without hints",
             "review": "Keep it for a later day", "move_on": "Go to the next unit"}
DIFFERS = {"item": "another exercise than the one named", "purpose": "the exercise named, with other rules about help",
           "difficulty": "the exercise named, at another difficulty", "skill": "the exercise named, asking about another skill",
           "step": "the exercise named, asking about another step"}
LEFT_BEFORE = "left the lesson before it"
# Is a decision still what is suggested? A decision on record is never rewritten, so this stands beside it
STANDING = {
    "now": "Suggested to the learner now",
    "not_valid": "Not suggested any more: a question it rested on was withdrawn. Another choice takes its place when the learner goes on",
    "dropped": "Dropped before the learner acted on it",
    "past": "A past decision, shown as it was made",
}
DROPPED = {pathway.WITHDRAWN: "a question it rested on was withdrawn", pathway.NOT_NEW: "what it asks was explained or shown in the meantime"}
OPENED = {"suggestion": "followed the suggestion", "quick_check": "asked for a quick check first", "start": "opened the unit from its start",
          "move_on": "went on to the unit Mira named", "review": "opened a finished unit again"}


# On the map the same two words mean something else than inside a lesson (pathway.for_map)
NOW_WHY = {"not_asked": "the planner has not been asked since the last answer",
           "changed": "what the planner chose may not be asked any more"}
BY_WORDS = {"rule": "the rule", "agent": "Group B's planner", "fallback": "the rule, in the planner's place",
            "stood_in": "the server, for the question Group B's planner chose: that one may not be asked today, and this one asks "
                        "about the same skill"}
# An answer to a short question of Unit 1: no teacher has approved what it measures, so the evidence leaves it out
GONE_WORDS = "withdrawn: the question was faulty"
DRAFT_WORDS = "a draft question: no teacher has approved what it measures"


def _at(when) -> str | None:
    return when.isoformat() if when is not None else None


def _skill(kc: str | None) -> dict | None:
    return {"id": kc, "name": next_rules.skill_words(kc)["name"]} if kc else None


def _belief(mid: str) -> str:
    return mc.CATALOG[mid].belief if mid in mc.CATALOG else mid


# ── the facts, read once ───────────────────────────────────────────────────────

class _Facts:
    """One learner's facts, evidence and questions, by what they are looked up with."""

    def __init__(self, db: Session, user_id: str, module_id: str, scope: str):
        self.db = db
        self.all = list(db.execute(select(TeachingEvent).where(
            TeachingEvent.user_id == user_id, TeachingEvent.module_id == module_id, TeachingEvent.scope == scope)
            .order_by(TeachingEvent.seq)).scalars())
        self.evidence = teacher.answers_now(db, user_id, module_id, scope)
        self.instances = {i.id: i for i in db.execute(select(TeachingInstance).where(
            TeachingInstance.user_id == user_id)).scalars()}
        self.issued = {e.instance_id: e for e in self.all if e.kind == "item_issued"}
        self.closed = {e.instance_id: e for e in self.all if e.kind == "item_closed"}
        self.withdrawn = {str(x) for x in ev.withdrawn(db, user_id, module_id, scope)}
        self.dropped = {(e.payload or {}).get("decision_id"): e for e in self.all
                        if e.kind == "suggestion_dropped" and (e.payload or {}).get("decision_id")}       # not the way beside one
        self.on_page = _on_the_page(db, user_id, module_id, scope)

        self.answers = sorted([self.answer(r) for r in self.evidence if r.direction != 0 or r.instance_id in self.withdrawn]
                              + [a for e in self.all if (a := self.draft(e)) is not None], key=lambda a: a["seq"])

    def title(self, instance_id: str | None) -> str | None:
        i = self.instances.get(instance_id)
        return teacher._title(i.item_key, i.public_payload) if i is not None else None

    def answer(self, r) -> dict:
        """One answer about one skill, in words. A withdrawn question's answer says that first."""
        gone = r.instance_id in self.withdrawn
        return {"seq": r.seq, "exercise": self.title(r.instance_id) or "an exercise", "skill": r.kc_id, "instance_id": r.instance_id,
                "says": GONE_WORDS if gone else teacher.class_words(r.classification, r.exclusion_reason),
                "on_their_own": r.classification == "independent_correct" and not gone, "withdrawn": gone,
                "counts": bool(r.counted) and not gone,
                "why_not": None if r.counted else teacher.REASON_WORDS.get(r.exclusion_reason or "", r.exclusion_reason)}

    def draft(self, e: TeachingEvent) -> dict | None:
        """An answer to a short question of Unit 1. It is no evidence yet (`DRAFT_WORDS`), and it
        was given all the same: a teacher reads it, and that it does not count."""
        p = e.payload or {}
        if e.kind != "answer_graded" or not unit_bank.known(p.get("item_key")):
            return None
        cls, _, why, _ = projection.classify({"kind": e.kind, "payload": p})
        gone = e.instance_id in self.withdrawn
        return {"seq": e.seq, "exercise": self.title(e.instance_id) or "an exercise", "skill": unit_bank.items()[p["item_key"]]["skill"],
                "instance_id": e.instance_id, "says": GONE_WORDS if gone else teacher.class_words(cls, why),
                "on_their_own": cls == "independent_correct" and not gone, "withdrawn": gone, "counts": False,
                "why_not": teacher.REASON_WORDS["item_invalidated"] if gone else DRAFT_WORDS}


# ── the starting point ─────────────────────────────────────────────────────────

def placements(facts: _Facts, past: list[dict], barred) -> list[dict]:
    """Every attempt, the oldest first. The skills and the coverage are read under the attempt's
    own versions; with files the server no longer has, the answers stay and nothing is read from them."""
    shown = [e for e in facts.all if e.kind == "profile_shown"]
    out = []
    for at in past:
        f = placement_report.found([at], barred)
        exit_ = (at.get("outcome") or {}).get("exit") or {}
        row = {
            "attempt": at["id"], "status": at["status"], "started_at": at["started_at"], "ended_at": at["ended_at"],
            "versions": {k: at.get(k) for k in ("version", "bank", "rules")}, "examples_watched": len(at["examples"]),
            "questions": [{"n": n, "question": _question(facts, e), "outcome": teacher.OUTCOME.get(e["outcome"], e["outcome"]),
                           "withdrawn": bool(e["withdrawn"])} for n, e in enumerate(at["log"], 1)],
            "ended": ({"reason": exit_.get("reason"), "says": exit_.get("why"), "by": exit_.get("by")} if exit_ else None),
            "came_for": (at.get("preferred") or {}).get("unit"), "chose": (at.get("unit") or {}).get("unit"),
            "profile_on_screen": [{"at": _at(e.occurred_at), "seq": e.seq, "explained": [_skill(k)["name"] for k in e.payload.get("skills") or ()]}
                                  for e in shown if (e.payload or {}).get("attempt") == at["id"]],
            "skills": [], "coverage": [], "suggests": None}
        if not isinstance(f, str):
            row["skills"] = [{"group": g["title"], "names": [i["name"] for i in g["items"]], "why": [i["why"] for i in g["items"]]}
                             for g in placement_report.groups(f, False)]
            row["coverage"] = [{k: c[k] for k in ("number", "title", "text")} for c in placement_report.coverage(f)]
            s = placement_report.start(f)
            row["suggests"] = {"unit": s.number, "why": s.reason}
        out.append(row)
    return out


def _question(facts: _Facts, e: dict) -> str:
    return facts.title(e.get("instance")) or e["item"]


# ── what the answers say about each skill ──────────────────────────────────────

def _open(f: follow_ups.FollowUp | None) -> dict | None:
    if f is None:
        return None
    return {"how": HOW_WORDS[f.how], "where": STEP_WORDS[f.step], "exercise": next_step.title(f.item), "since": f.at, "seq": f.seq,
            "questions_missed": f.misses, "mistakes": [_belief(m) for m in f.mids], "again": [_belief(m) for m in f.repeated],
            "right_since": len(f.done), "checks_skipped": f.skipped, "needs": NEEDS_WORDS[f.needs]}


def skills(facts: _Facts, rec: next_step.Record, table: dict) -> list[dict]:
    out = []
    for s in table.values():
        judged = rec.judged.get(s.kc) or {}
        mine = [a for a in facts.answers if a["skill"] == s.kc]
        out.append({"id": s.kc, "name": next_rules.skill_words(s.kc)["name"], "state": s.state, "says": STATE_WORDS[s.state],
                    "from": BASIS_WORDS.get(s.basis), "kinds_right_alone": s.right, "kinds_there_are": next_step.kinds(s.kc) + len(check_bank.basics().get(s.kc, ())),
                    "right_with_help": s.helped, "questions_missed": s.wrong, "open": _open(s.follow),
                    "verified": judged.get("result") == "verified", "check_due": s.due,
                    "answers": mine[-8:], "answers_before": max(0, len(mine) - 8)})
    return out


def uncertain(rec: next_step.Record, table: dict) -> list[dict]:
    """What nobody knows yet, in groups. An idea the questions there are can never check is in the
    last one, whatever its answers were."""
    core = {kc for u in next_rules.load()["units"].values() for kc in u["core"]}
    groups = (("not_seen", "No answer yet", [s for s in table.values() if s.state == "unknown"]),
              ("practised", "Practised, but never shown on their own", [s for s in table.values() if s.state == "practised"]),
              ("placement_only", "Only the short questions say something", [s for s in table.values() if s.state in ("shown", "need", "uncertain")
                                                                            and s.basis == "placement"]),
              ("open", "Open after a mistake or after help", [s for s in table.values() if s.follow is not None]),
              ("no_questions", "Not enough different questions to verify it", [s for s in table.values() if s.state != "checked"
                                                                             and s.kc in core and assessment.bank_gaps(s.kc)]))
    return [{"key": key, "title": title, "skills": [_skill(s.kc) for s in rows]} for key, title, rows in groups if rows]


# ── one step ───────────────────────────────────────────────────────────────────

card_of = teacher._next_card            # the next step a decision ran, when it was one of next_step.py's


def _exercise(card: dict) -> str | None:
    """What a card opens, by its own title. The learner's page says only which operation a question of
    the check bank is about. Two cards name none: something kept for later, and a unit."""
    if card["for"] in ("review", "move_on"):
        return None
    own = next((k for k in check_bank.items() if f"-lab-{k.split(':')[1]}-" in card["id"]), None)
    return next_step.title(own) if own else card["title"]


def _card(card: dict | None, reason: str | None = None) -> dict | None:
    if not card:
        return None
    reason = reason if reason in card["reasons"] else card["reasons"][0]
    return {"id": card["id"], "for": card["for"], "says": FOR_WORDS[card["for"]], "exercise": _exercise(card), "unit": card["number"],
            "skill": _skill(card.get("skill")), "help": card.get("purpose") in ("practice", "review"), "level": card.get("intra"),
            "reasons": card["reasons"], "told_the_learner": next_step.reason_text(card, reason)}


def _option(c: dict) -> dict:
    return {"id": c["id"], "says": FOR_WORDS[c["for"]], "exercise": _exercise(c),
            "unit": next_step.UNIT[c["unit"]][0], "skill": c.get("skill"), "help": bool(c.get("help")), "level": c.get("intra"),
            "reasons": c["reasons"]}


def _rested_on(facts: _Facts, row: TeachingDecision, card: dict) -> dict:
    """What the decision went by. A planner's rows are the ones it was given; the answers are the
    facts the card itself names, as they are judged now."""
    given = {s["skill"]: s for s in (row.input or {}).get("skills") or ()}
    named = set(card.get("evidence") or ())
    mine = given.get(card.get("skill"))
    return {"answers_up_to": row.as_of_seq, "answers": [facts.answer(r) for r in facts.evidence if r.seq in named and r.kc_id == card.get("skill")],
            "from": BASIS_WORDS.get(card.get("basis")), "mistake": _belief(card["mistake"]) if card.get("mistake") else None,
            "given_to_the_model": ({k: mine[k] for k in ("state", "from", "right_alone", "helped", "missed", "mistake", "repeated", "open_since_days")
                                    if k in mine} if mine else None),
            "memory": ({"sources": ((row.input or {}).get("profile") or {}).get("sources"),
                        "earlier_lessons": len(((row.input or {}).get("profile") or {}).get("episodes") or [])} if row.input else None)}


def _on_the_page(db: Session, user_id: str, module_id: str, scope: str) -> dict | None:
    """What an open lesson suggests beside its finished question: {decision, card, reason, valid}. It
    is on the learner's page now, or it was when they paused. None: nothing is."""
    run = db.execute(select(TeachingRun).where(TeachingRun.user_id == user_id, TeachingRun.module_id == module_id, TeachingRun.scope == scope,
                                               TeachingRun.status == "active").order_by(TeachingRun.updated_at.desc())).scalars().first()
    st = (run.state or {}) if run is not None else {}
    nxt = st.get("next")
    if not nxt or nxt.get("waiting") or not nxt.get("card") or not runtime.path_on():
        return None
    row = db.get(TeachingDecision, nxt["decision"])
    if row is None:
        return None
    reason = (card_of(row) or {}).get("reason")
    why = pathway.outdated(db, run, st, nxt["card"], reason=reason, as_of_seq=row.as_of_seq, own=Proposal.from_dict(nxt["own"]), said=nxt.get("said"))
    return {"decision": row.id, "card": nxt["card"], "reason": reason, "valid": why is None, "why": DROPPED.get(why)}


def _standing(facts: _Facts, row: TeachingDecision, answers: list[dict], current: str | None) -> dict:
    """A decision against the record as it reads now (`STANDING`). `current`: the decision the map's
    suggestion comes from. `withdrawn`: how many of the answers it named no longer count."""
    gone, page = sum(a["withdrawn"] for a in answers), facts.on_page
    fell = facts.dropped.get(row.id)
    state = ("dropped" if fell is not None else "now" if row.id == current
             else "past" if page is None or page["decision"] != row.id else "now" if page["valid"] else "not_valid")
    says = STANDING[state]
    if state == "dropped":
        says += f": {DROPPED.get(fell.payload.get('why'), fell.payload.get('why'))}"
    return {"state": state, "says": says, "withdrawn": gone, "rested_on": len(answers),
            "at": _at(fell.occurred_at) if fell is not None else None, "seq": fell.seq if fell is not None else None}


def _proposed(row: TeachingDecision) -> dict | None:
    """What a planner answered, whether it was allowed, and which rows it gave as its reasons."""
    p = row.proposal
    if not p:
        return None
    cards = {c["id"]: c for c in decisions.full_input(row).get("cards") or ()} if row.input else {}
    v = row.verdict or {}
    known = {s["id"]: s for s in (row.input or {}).get("skills") or ()}
    cited = [{"id": i, "says": f"{known[i]['name']}: {STATE_WORDS.get(known[i]['state'], known[i]['state'])}" if i in known else None}
             for i in p.get("evidence_ids") or ()]
    return {"decision": p.get("decision"), "card": _card(cards.get(p.get("candidate_id")), p.get("reason_code")), "reason": p.get("reason"),
            "cited": cited, "allowed": bool(v.get("ok")), "refused": None if v.get("ok") else decisions.says(v.get("reason"), v.get("detail"))}


def _opened(facts: _Facts, row: TeachingDecision, card: dict, until: int) -> dict | None:
    """The first lesson opened after a decision on the map, and how it was opened."""
    for e in facts.all:
        if row.as_of_seq < e.seq < until and e.kind in ("run_started", "unit_chosen"):
            at = (e.payload or {}).get("map") or {}
            unit = (e.payload or {}).get("unit") or ((e.payload or {}).get("focus") or {}).get("unit")
            if not unit:
                continue
            choice = at.get("choice")
            # what the page itself suggested, from its receipt: it may have changed since this decision
            # (the profile was read, a day went by), and then another question stood in for it
            page = (at.get("suggested") or {}).get("card")
            mine = next_step.handle(card)
            followed = choice == "suggestion" and at.get("card") in (mine, page)
            says = OPENED.get(choice, "opened a unit")
            if choice == "suggestion" and not followed:
                says = "took the second suggestion"
            elif followed and at["card"] != mine:
                says = "followed the suggestion (another question about it stood in by then)"
            return {"followed": followed, "says": says, "unit": next_step.UNIT[unit][0] if unit in next_step.UNIT else None,
                    "at": _at(e.occurred_at), "seq": e.seq}
    return None


def _on_screen(facts: _Facts, row: TeachingDecision) -> TeachingInstance | None:
    """The question a step put on screen (kept when it was shown, never when it was only built)."""
    iid = (row.rendered or {}).get("instance") if row.kind == "between" else None
    return facts.instances.get(iid) if iid in facts.issued else None


def _after(facts: _Facts, row: TeachingDecision, inst: TeachingInstance | None, named: bool) -> dict | None:
    """What the learner did with a step inside a lesson. `named`: it was a word about the next unit."""
    if row.executor == "learner":
        return {"followed": None, "says": "chose this themselves", "at": _at(row.created_at), "seq": row.as_of_seq}
    for e in facts.all:
        p = e.payload or {}
        if e.kind == "navigated" and p.get("action") == "instead" and p.get("decision_id") == row.id:
            return {"followed": False, "says": "took the other way on", "at": _at(e.occurred_at), "seq": e.seq}
    if inst is not None:
        issued = facts.issued[inst.id]
        return {"followed": True, "says": "went on with it", "at": _at(issued.occurred_at), "seq": issued.seq}
    if named:                                       # going to the next unit ends this lesson first: the fact before it is no other choice
        begun = next((e for e in facts.all if e.seq > (row.as_of_seq or 0) and e.kind == "run_started"), None)
        if begun is not None and ((begun.payload or {}).get("map") or {}).get("choice") == "move_on":
            return {"followed": True, "says": OPENED["move_on"], "at": _at(begun.occurred_at), "seq": begun.seq}
    for e in facts.all:
        if e.seq > (row.as_of_seq or 0) and e.run_id == row.run_id and e.kind == "level_chosen" and e.payload["from"] != e.payload["to"]:
            return {"followed": None, "says": "chose another question type, so this step was made again", "at": _at(e.occurred_at), "seq": e.seq}
        if e.seq > (row.as_of_seq or 0) and (e.kind == "run_started" or (e.kind == "run_ended" and e.run_id == row.run_id)):
            return {"followed": False, "says": LEFT_BEFORE, "at": _at(e.occurred_at), "seq": e.seq}
    return None


def _on_page(facts: _Facts, row: TeachingDecision, card: dict, opened: dict | None, until: int) -> bool | None:
    """Was the line of this step on the student's page? None: not on record. Inside a lesson it stands
    beside the finished question, so whoever pressed a button there had it; not when they went on
    before it was there. On the map the page's own receipt says what it suggested."""
    if row.kind == "path":
        seen = any(((e.payload or {}).get("map") or {}).get("suggested", {}).get("card") == next_step.handle(card) for e in facts.all
                   if row.as_of_seq < e.seq < until and e.kind in ("run_started", "unit_chosen") and ((e.payload or {}).get("map") or {}).get("suggested"))
        return True if seen else None
    if row.executor == "learner" or ((row.executed or {}).get("basis") or {}).get("now"):
        return False
    return True if opened is not None and opened["followed"] is not None and opened["says"] != LEFT_BEFORE else None


def _served(card: dict, inst: TeachingInstance, by_card: bool, level: int | None) -> dict:
    """The question that was on screen against the one that was named."""
    grading = inst.private_grading or {}
    card = {"skill": None, "intra": None, **card}                    # a kept card leaves out what is None
    differs = next_step.serves(card, inst.item_key, inst.purpose, list(grading.get("targets") or ()), level,
                               grading.get("bug_line")) if by_card else None
    return {"exercise": teacher._title(inst.item_key, inst.public_payload), "purpose": inst.purpose, "instance_id": inst.id,
            "as_named": differs is None if by_card else None, "differs": DIFFERS.get(differs or ""),
            "seen": inst.shown_at is not None}


def _result(facts: _Facts, inst: TeachingInstance, card: dict) -> dict:
    """How one question went, the help in it, and the next answer about the same skill that was on
    their own: right or wrong, in another question."""
    closed = facts.closed.get(inst.id)
    until = closed.seq if closed is not None else (facts.all[-1].seq if facts.all else 0)
    rows = ([facts.answer(r) for r in facts.evidence if r.instance_id == inst.id]
            or [a for a in facts.answers if a["instance_id"] == inst.id])
    skill = card.get("skill")
    later = next((r for r in facts.evidence if skill and r.kc_id == skill and r.seq > until and r.instance_id != inst.id
                  and r.classification in ("independent_correct", "independent_wrong")), None)
    return {"ended": (closed.payload or {}).get("how") if closed is not None else None, "answers": rows,
            "help": teacher._help_history(facts.all, inst.id, until),
            "help_seen": sum(1 for h in teacher._help_history(facts.all, inst.id, until) if h.get("seen") == "yes"),
            "next_alone": {**facts.answer(later), "right": later.classification == "independent_correct"} if later is not None else None}


def _teaching(rows: list[TeachingDecision]) -> list[dict]:
    """What was decided inside one question: help, an explanation, a reply."""
    out = []
    for r in rows:
        p = decisions.plain(r)
        out.append({"decision_id": r.id, "trigger": r.trigger, "source": p["source"], "source_says": teacher.SOURCE_WORDS.get(p["source"]),
                    "did": p["did"], "proposed": p["model_proposed"], "refused": p["refused_says"] if p["model_proposed"] else None, "fallback": p["fallback_says"]})
    return out


def step_of(facts: _Facts, row: TeachingDecision, *, until: int, side: TeachingDecision | None = None,
            inside: dict | None = None, current: str | None = None) -> dict:
    """One next step (the module's docstring). `until`: the fact at which the next decision on the
    map took over. `side`: the shadow decision made at the same moment. `current`: the decision
    behind what the map suggests now."""
    card = card_of(row)
    source = decisions.source_of(row)
    inst = _on_screen(facts, row)
    rule_card = ((row.rule_proposal or {}).get("basis") or {}).get("path")
    ran = row.status in ("executed", "superseded") and bool(row.executed)
    on_map = row.kind == "path"
    opened = _opened(facts, row, card, until) if on_map else _after(facts, row, inst, card["for"] == "move_on")
    # what a "keep it for later" or a "next unit" puts on screen is the course's own next question
    named = card["for"] not in ("review", "move_on") and not (row.fallback_reason == "bank_gap")
    result = _result(facts, inst, card) if inst is not None else None
    base = _rested_on(facts, row, card)
    if fell := facts.dropped.get(row.id):
        opened = {"followed": None, "says": "never got it: it was dropped first", "at": _at(fell.occurred_at), "seq": fell.seq}
    unknown = []
    if opened is None:
        unknown.append("what the learner did with it")
    if inst is not None and result["ended"] is None:
        unknown.append("how the question ended")
    if card.get("skill") and inst is not None and result["next_alone"] is None:
        unknown.append("a later answer about this skill on their own")
    return {
        "id": row.id, "run_id": row.run_id, "at": _at(row.created_at), "kind": row.kind, "trigger": row.trigger,
        "moment": MOMENTS.get((row.kind, row.trigger)) or MOMENTS[(row.kind, None)],
        "group": decisions.group_words(row.policy), "policy": row.policy, "mode": row.mode, "status": row.status,
        "source": source, "source_says": teacher.SOURCE_WORDS.get(source), "client": row.client, "model": row.model,
        "rested_on": base, "standing": _standing(facts, row, base["answers"], current if opened is None else None),
        "options": [_option(c) for c in row.candidates or () if c.get("for")],
        "proposed": _proposed(row),
        "rule_would": _card(rule_card, (row.rule_proposal or {}).get("reason_code")),
        "ran": dict(_card(card, card.get("reason")), rule=(row.executed or {}).get("rule"),
                    on_page=_on_page(facts, row, card, opened, until),
                    **({"told_the_learner": None} if row.executor == "learner" else {})) if ran else None,
        "fallback": decisions.says(row.fallback_reason) if row.fallback_reason else None,
        "learner": opened, "served": _served(card, inst, named, (row.executed or {}).get("intra")) if inst is not None else None, "result": result,
        "teaching": _teaching((inside or {}).get(inst.id, [])) if inst is not None else [],
        "shadow": ({"id": side.id, "proposed": _proposed(side), "client": side.client,
                    "same_as_ran": (side.proposal or {}).get("candidate_id") == card["id"] if side.proposal else None,
                    "failed": decisions.says(side.fallback_reason or side.error) if not side.proposal else None} if side is not None else None),
        "unknown": unknown, "versions": dict(row.versions or {})}


# ── the whole of it ────────────────────────────────────────────────────────────

def _drafts() -> list[dict]:
    out = []
    for what, data in (("The rules and words of Mira's next steps", next_rules.load()),
                       ("The short questions of Unit 1", unit_bank.load()),
                       ("The checks for the smallest lists, whole operations and basics", check_bank.load()),
                       ("When something counts as checked", assessment.rubric()),
                       ("The words of the starting-point profile", placement_report.words()),
                       ("The questions that find a starting point", placement_bank.load())):
        if not data.get("reviewed_by"):
            out.append({"what": what, "version": data["version"]})
    return out


def _now(db: Session, user_id: str, module_id: str, scope: str, page: dict | None) -> dict:
    if not runtime.path_on():
        return {"open": False, "card": None, "lesson": None, "says": "Mira's next steps are switched off (TUTOR_AGENT_PATH=off)."}
    n = pathway.for_map(db, user_id, module_id, scope)
    by = BY_WORDS[n.by] if n.by else None
    return {"open": True, "waiting": n.waiting, "card": _card(n.card, n.reason) if n.card else None, "by": by,
            "why": NOW_WHY.get(n.why) or decisions.says(n.why) if n.why else None, "decision_id": n.decision,
            "lesson": {"card": _card(page["card"], page["reason"]), "decision_id": page["decision"], "valid": page["valid"],
                       "says": STANDING["now" if page["valid"] else "not_valid"]} if page else None}


def _current(db: Session, last: TeachingDecision | None, now: dict) -> str | None:
    """The decision behind what the map suggests now: the last one there, while no answer came and
    none was withdrawn after it and its exercise, or the one that stands in for it, is the one named."""
    if last is None or not now["card"] or not card_of(last):
        return None
    if next_record.last_answer_seq(db, last.user_id, last.module_id, last.scope) > (last.as_of_seq or 0):
        return None
    return last.id if now["card"]["id"] == card_of(last)["id"] or now["by"] == BY_WORDS["stood_in"] else None


def read(db: Session, user_id: str, *, module_id: str = "singly", scope: str = DEFAULT_SCOPE, most: int = MOST) -> dict:
    facts = _Facts(db, user_id, module_id, scope)
    rows = list(db.execute(select(TeachingDecision).where(
        TeachingDecision.user_id == user_id, TeachingDecision.module_id == module_id, TeachingDecision.scope == scope)
        .order_by(TeachingDecision.created_at, TeachingDecision.as_of_seq, TeachingDecision.id)).scalars())
    past = placement_first.history(db, user_id, module_id, scope)
    barred = ev.withdrawn(db, user_id, module_id, scope).values()
    rec = next_record.read(db, user_id, module_id, scope)
    table = next_step.skills(rec)

    inside: dict[str, list] = {}
    sides: dict[tuple, TeachingDecision] = {}
    sources = {s: 0 for s in decisions.SOURCES}
    for r in rows:
        sources[decisions.source_of(r)] += 1
        if r.kind == "in_item" and r.instance_id:
            inside.setdefault(r.instance_id, []).append(r)
        if r.mode == "shadow" and (r.status or "").startswith("shadow"):
            sides[(r.run_id, r.kind, r.trigger, r.base_revision)] = r
    path = [r for r in rows if card_of(r) is not None and not (r.status or "").startswith("shadow")]
    path.sort(key=lambda r: (r.as_of_seq or 0, r.created_at))
    on_map = [r.as_of_seq for r in path if r.kind == "path"] + [10**12]
    now = _now(db, user_id, module_id, scope, facts.on_page)
    current = _current(db, pathway.latest(db, user_id, module_id, scope), now)
    steps = [step_of(facts, r, current=current, until=next(s for s in on_map if s > (r.as_of_seq or 0)), inside=inside,
                     side=sides.get((r.run_id, r.kind, r.trigger, r.base_revision))) for r in path[-most:]]
    row = assign.current(db, user_id, module_id, scope)
    policy = row.policy if row is not None else runtime.policy()
    return {
        "version": VERSION, "as_of_seq": ev.last_seq(db, user_id, module_id, scope),
        "group": {"policy": policy, "says": decisions.group_words(policy), "assigned": row is not None},
        "placements": placements(facts, past, barred), "skills": skills(facts, rec, table), "uncertain": uncertain(rec, table),
        "now": now, "steps": steps, "earlier": max(0, len(path) - most),
        "sources": [{"source": s, "says": teacher.SOURCE_WORDS[s], "n": n} for s, n in sources.items() if n],
        "real_model_calls": sum(1 for r in rows if cost.billed(r.client)), "drafts": _drafts()}


__all__ = ["read", "step_of", "card_of", "VERSION"]

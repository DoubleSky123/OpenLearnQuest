"""Mira's next step, from a learner's facts to the page (TA6.6 Phases E to G). Used only while
TUTOR_AGENT_PATH=on (runtime.path_on).

next_step.py decides from a Record and knows no database. This module reads the record, makes
the server's own proposal of a card, asks Group B's planner (`asked`, contract v3) and says what
the page gets. orchestrator.py puts the chosen question on screen and writes the facts.

Two moments, one list of cards each:
  in a lesson   when it begins and after each question: a `between` decision, its cards are
                next_step.in_lesson. Group A runs the first card. Group B is asked ahead; until
                its answer is there the page says "One moment", and pressing Next runs the
                rule's card at once
  on the map    when a starting point ended, a lesson ended, or a learner comes back to a map
                that has no decision for the answers there are now: a `path` decision, its cards
                are next_step.on_map. Reading the map asks nobody anything

What a decision may rest on (`scope_of`): the whole record for Group A and `agent_memory`; for the
memory ablation `agent` the one plan it is made in. What was seen, explained or reserved is
always the whole record's: that decides what may be asked at all.

What was chosen ahead is looked at again before it goes on (`outdated`), under the locks of the
move that would use it. It is dropped when a question it rests on was withdrawn since, so that its
reason is no longer true of the record, when the question it prepared was withdrawn itself, or when a
check asks nothing new any more. A withdrawal that touches none of this changes nothing. The decision and
its question stay on record as they were; a fact says why it went no further (`suggestion_dropped`)
and another decision takes its place.

A decision on the map holds for the answers it was made with (`for_map`). After a newer answer, or
after one was withdrawn, it is over. When only what may be asked today has changed (the profile was read, a day went by), the
same skill's next card stands in for it; with none the rule's card does.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import TeachingDecision, TeachingRun
from .. import curriculum
from . import assessment, assign, baseline, check_bank, course, decisions, next_record, next_rules, next_step, planner, runtime, tasks
from . import candidates as C
from . import events as ev
from .policies import Proposal

ACTION = {"practice": "practice", "review": "review", "challenge": "challenge", "transfer": "transfer", "assessment": "assess"}
FRESH_FOR = timedelta(hours=24)             # after this a map whose choices have changed asks again
TRIES = 24                                  # boards tried until one asks what the card says
EXTRA = ("check", "practice")               # questions Mira puts in; the rest is the course's own


# ── who may read what ──────────────────────────────────────────────────────────

def mode_of(policy: str) -> str:
    """rule | agent | shadow for this policy's next steps, whatever plan the run has."""
    return decisions.mode_for(SimpleNamespace(state={}, assigned_policy=policy))


def scope_of(policy: str, run_id: str | None) -> str | None:
    """The one plan the memory ablation may read; None = the whole record."""
    return run_id if policy == "agent" and mode_of(policy) != "rule" else None


# ── in a lesson ────────────────────────────────────────────────────────────────

@dataclass
class Step:
    """What a lesson may do next: `cards` in the rule's order, `own` the course's next question."""
    rec: next_step.Record
    cards: list
    own: Proposal
    unit: str
    left: list                              # what is not known about the unit, in words


def lesson(db: Session, run, state: dict, own: Proposal, *, only_run: str | None = None) -> Step:
    """`own`: the course's next question (course.rule_next)."""
    unit = (run.focus or {})["unit"]
    rec = replace(next_record.read(db, run.user_id, run.module_id, run.scope, mastery=course.mastery(db, run),
                                   only_run=only_run), unit=unit)
    table = next_step.skills(rec)

    def card(item: str, purpose: str, intra: int) -> dict:
        return next_step.of_course(item, next_step.OP_UNIT[item.split(":")[1]], table, purpose=purpose, intra=intra)
    mine = card(own.item_key, own.purpose, own.intra)
    others = [card(own.item_key, own.purpose, i) for i in (own.intra - 1, own.intra + 1) if 1 <= i <= 3]
    others += [card(c["item_key"], c["purposes"][0], own.intra) for c in course.cards(db, run, own) if c["item_key"] != own.item_key]
    # a withdrawn question has no result. It was asked all the same, and counts for how many Mira may put in
    gone = ev.withdrawn(db, run.user_id, run.module_id, run.scope)
    here = next_step.Lesson(unit=unit, run=run.id, course=mine, others=tuple(others), said_ready=bool(state.get("said_ready")), said_enough=bool(state.get("said_enough")),
                            finished=tuple({**{k: f.get(k) for k in ("purpose", "instance", "extra")}, "how": _how(f, gone)}
                                           for f in state.get("finished") or ()))
    return Step(rec, next_step.in_lesson(rec, here), own, unit, next_step.remaining_text(next_step.remaining(rec, unit, table)))


def _how(f: dict, gone) -> str | None:
    """How a finished question went, as far as that may still be said."""
    return "withdrawn" if f.get("instance") in gone else f.get("how")


_KEEP = ("id", "for", "unit", "number", "operation", "item", "target", "skill", "purpose", "intra", "title", "format", "reasons",
         "evidence", "basis", "expect", "mistake", "step", "again", "when", "same", "cause", "kept", "exact")


def basis(rec: next_step.Record) -> dict:
    """What a choice was made from that is in no fact, kept with the decision: the course's own
    record moves on, and the choice has to be made again from its row. The answers themselves are
    the facts up to the decision's `as_of_seq`."""
    table = next_step.skills(rec)
    return {"states": {kc: s.state for kc, s in table.items() if s.state != "unknown"}, "levels": dict(rec.levels),
            "next_op": dict(rec.next_op), "open_units": list(rec.open_units), "unit": rec.unit,
            "started": sorted(op for op, x in rec.mastery.items() if (x or {}).get("attempts")),
            "done": sorted(u.id for u in curriculum.UNITS if curriculum.unit_mastered(u, rec.mastery)),
            "short": dict(rec.done), "at": rec.at.isoformat()}


def about(card: dict) -> dict:
    """What a decision and a fact keep of a card."""
    return {k: card[k] for k in _KEEP if card.get(k) not in (None, [], ())}


def proposal(db: Session, run, card: dict, own: Proposal, *, rule: str, reason: str | None = None, **more) -> Proposal:
    """A card as the server's own Proposal. What is kept for later, or a word about the next unit,
    leaves the course's question next. A check is never one of the course's questions; practice
    on one of them is recorded as the course does. `more`: kept beside the card."""
    code = reason or card["reasons"][0]
    if card["for"] in ("review", "move_on") or (card["for"] == "continue" and card["item"] == own.item_key and card["intra"] == own.intra):
        p = copy.deepcopy(own)
    elif card["for"] == "continue":
        p = course.proposal_for_card(db, run, card["item"], "review" if card["purpose"] == "review" else "practice", own)
        p.intra = card["intra"]
    elif card["for"] == "practice" and card.get("course"):
        _, op, qtype = card["item"].split(":")
        p = course.item_of(db, run, course.mastery(db, run), op, "practice", qtype=qtype, rule=rule)
        p.intra, p.target = card["intra"], card.get("misconception")       # the short version may need the mistake to ask that line
    else:
        p = Proposal(ACTION[card["purpose"]], card["item"], card["purpose"], target=card.get("misconception"),
                     intra=card["intra"], seed=card["seed"], basis={"unit": card["unit"]})
    p.rule, p.candidate, p.reason_code, p.reason = rule, card["id"], code, card["title"]
    p.basis = dict(p.basis or {}, path=dict(about(card), reason=code, **more))
    p.evidence = list(card.get("evidence") or [])
    return p


def board(card: dict, p: Proposal) -> dict | None:
    """The first board that asks exactly what the card says: {seed, form}, for orchestrator._prepare.
    None: there is none, and nothing else is served in the card's name."""
    first = runtime.seed()
    form = p.seed if p.seed is not None else first % 1000
    want = card if card["for"] not in ("review", "move_on") else dict(card, item=p.item_key, purpose=p.purpose, intra=p.intra, skill=None)
    for k in range(TRIES):
        spot = {"seed": first + k * 7919, "form": form + k}
        built = tasks.at(p.item_key, seed=spot["seed"], form=spot["form"], intra=p.intra, target_misconception=p.target)
        if next_step.serves(want, built.item_key, p.purpose, built.targets, p.intra, built.private.get("bug_line")) is None:
            return spot
    return None


def still(db: Session, run, card: dict | None) -> bool:
    """May a check that was built ahead still be asked? Not when its question was on screen since,
    or what it asks was explained (the learning profile, in another tab): the skill it asks for, or a
    step of the operation it was to show whole."""
    if not card or card["for"] != "check":
        return True
    rec = next_record.read(db, run.user_id, run.module_id, run.scope)
    f = next((x for x in next_step.every() if x["item"] == card["item"] and x["skill"] == card["skill"] and x["target"] == card["target"]
              and (x["kind"] != "find_bug" or x["build"].get("intra") in (None, card["intra"]))), None)      # each planted bug is a question
    return (f is not None and not (f["exposures"] & rec.seen) and not next_step.told(rec, card["skill"])
            and not (card.get("exact") and next_step.wasted(rec, card["operation"], f)))


# what a page says of a card and what it will serve: the same card again is one where all of this is the same
_SAID = ("id", "for", "unit", "item", "target", "skill", "purpose", "intra", "mistake", "step", "again", "when", "same", "cause", "kept")
WITHDRAWN, NOT_NEW = "evidence_withdrawn", "not_new"      # why a choice made ahead goes no further


def corrected(db: Session, run, as_of_seq: int | None) -> bool:
    """Was a question of this learner withdrawn after this point of the record?"""
    return ev.last_correction(db, run.user_id, run.module_id, run.scope) > (as_of_seq or 0)


def outdated(db: Session, run, state: dict, card: dict | None, *, reason: str | None, as_of_seq: int | None, own: Proposal | None,
             said: dict | None = None) -> str | None:
    """Why a card chosen at `as_of_seq` may not go on any more (WITHDRAWN | NOT_NEW). None: it may.
    After a question was withdrawn the lesson's cards are worked out again from the record as it
    reads now, by whoever may read it: the card stands only if it is still among them, for the same
    reason and with the same words. `said`: what Mira had said before it (`said_ready`,
    `said_enough`), so that her own words about this card do not count against it."""
    if not card:
        return None
    if corrected(db, run, as_of_seq):
        if own is None:
            return WITHDRAWN
        scope = scope_of(run.assigned_policy, run.id) if decisions.mode_for(run) == "agent" else None
        now = lesson(db, run, {**state, **(said or {})}, own, only_run=scope).cards
        same = next((c for c in now if all((c.get(k) or None) == (card.get(k) or None) for k in _SAID)), None)
        if same is None or (reason or card["reasons"][0]) not in same["reasons"]:
            return WITHDRAWN
    return None if still(db, run, card) else NOT_NEW


def seen_before(db: Session, run, inst, mids, *, only_run: str | None = None) -> bool:
    """Did an earlier question show one of these mistakes, and is that still open? `only_run`: the
    one plan the memory ablation may go by."""
    if not mids:
        return False
    rec = next_record.read(db, run.user_id, run.module_id, run.scope, only_run=only_run)
    return any(s.follow.shown_elsewhere(mids, inst.id) for s in next_step.skills(rec).values() if s.follow)


# ── what the learner reads ─────────────────────────────────────────────────────

def advice(unit: str, cards: list, card: dict, reason: str | None = None, left=()) -> dict:
    """Mira's advice beside a finished question: why, what comes, and the other way on."""
    w = next_rules.words()
    other = next_step.alternative(cards, card)
    label = w["decision"][card["for"]]["label"].format(number=card["number"])
    out = {"kind": card["for"], "title": w["decision"][card["for"]]["title"],
           "text": next_step.reason_text(card, reason, from_unit=unit),
           "note": next_step.note(card) if card["for"] in EXTRA else None,
           "go": {"do": "next", "label": label}, "stay": None, "leave": None, "remaining": [],
           "instead": {"label": next_step.instead(other), "kind": other["for"]} if other else None}
    if card["for"] == "move_on":
        here = next_step.UNIT[unit][0]
        out["go"] = {"do": "unit", "unit": card["unit"], "operation": card["operation"], "label": label}
        out["stay"] = {"do": "next", "label": w["stay"].format(number=here)}
        if (reason or card["reasons"][0]) == "unit_done":
            out["title"], out["stay"]["label"] = (w["unit_done"][k].format(number=here) for k in ("title", "stay"))
        out["remaining"] = list(left)
    if (reason or card["reasons"][0]) == "all_done":
        out["title"] = w["unit_done"]["all"]
        out["go"] = {"do": "map", "label": w["unit_done"]["map"]}
        out["stay"] = {"do": "next", "label": w["unit_done"]["stay"].format(number=next_step.UNIT[unit][0])}
    if (reason or card["reasons"][0]) == "right_many_times":
        out["leave"] = {"do": "map", "label": w["leave"]}
    return out


def again() -> dict:
    """The place of an advice whose reason is not true any more: a question it rested on was
    withdrawn. Nothing is suggested in its name; the way on works it out again."""
    w = next_rules.words()["again"]
    return {"kind": "again", "title": w["title"], "text": w["text"], "note": None, "go": {"do": "next", "label": w["label"]},
            "stay": None, "leave": None, "remaining": [], "instead": None}


def activity(card: dict | None) -> dict | None:
    """What the page says of a question Mira put in: what it is, and its rules. It stands over the
    question, so her own line (`intro`) does not say it again."""
    if not card or card["for"] not in EXTRA:
        return None
    return {"kind": card["for"], "title": next_rules.words()["decision"][card["for"]]["title"], "note": next_step.note(card)}


def intro(card: dict) -> dict:
    """Mira's line beside that question."""
    return next_rules.words()["intro"][card["for"]]


def told(priv: dict, pick: dict) -> str:
    """How a missed check ends: what the answer did, or what would have worked. It gives the
    question away, so it is recorded as help on it, and the question is never a check again."""
    w = next_rules.words()
    if priv["source"] == "lab":
        return w["tell"][f"lab:{priv['task']}"]
    if priv["source"] == "ck":
        return check_bank.told(priv, pick)
    if priv["qtype"] == "find_bug" and pick.get("target") == "line":
        why = w["checked"]["bug"].get(f"{priv['operation']}:{priv['variant']}", "")
        return w["checked"]["bug_line"].format(line=int(pick.get("line", 0)) + 1, bug=priv["bug_line"] + 1, why=why).strip()
    said = baseline.ran_line(priv, pick) or ""             # the program's own word for it is no word for a beginner
    return re.sub(r"NULL dereference \(\w+ (\.\w+) of NULL\)", lambda f: w["checked"]["null"].format(part=f[1]), said)


def outcomes(db: Session, run, state: dict) -> dict:
    """The end of a lesson, in things that are never one another (the brief, section 7): what was
    done in this sitting, the course's progress, and what the rubric has verified. What Mira
    suggests is a fourth (orchestrator adds it from the map)."""
    w = next_rules.words()["outcome"]
    n = sum(1 for f in state.get("finished") or () if f.get("how") != "skipped")
    unit = next_step.UNIT[(run.focus or {})["unit"]][1]
    mmap = course.mastery(db, run)
    done = sum(curriculum.op_mastered(mmap.get(op)) for op in unit.ops)
    judged = assessment.current(db, run.user_id, module_id=run.module_id, scope=run.scope)["judgements"]
    subjects = [(f"op:{op}", baseline.op_title(op)) for op in unit.ops]
    subjects += [(kc, next_rules.skill_words(kc)["name"]) for kc in next_rules.load()["units"][unit.id]["core"]]
    checked = [name for s, name in subjects if (judged.get(s) or {}).get("result") == "verified"]
    return {"session": {"title": w["session"]["title"], "text": w["session"]["text"]["none" if not n else "one" if n == 1 else "many"].format(n=n)},
            "course": {"title": w["course"]["title"], "text": w["course"]["text"].format(done=done, total=len(unit.ops))},
            "verified": {"title": w["verified"]["title"], "text": w["verified"]["text"]["some" if checked else "none"].format(names=", ".join(checked))}}


# ── Group B: what the planner is asked (contract v3) ───────────────────────────

def _days(rec: next_step.Record, at: str | None) -> int | None:
    return max(0, (rec.at - datetime.fromisoformat(at)).days) if at else None


def skill_rows(rec: next_step.Record, table: dict) -> list[dict]:
    """What the answers this decision may read say about each skill, counted. A skill without a
    word in them is left out: the planner is told so. An answer to a later check of a verified skill
    counts here like any other; the earlier-lessons part of the input (memory.HIDDEN_PURPOSES) never
    names the question of such a check."""
    out = []
    for s in table.values():
        if s.state == "unknown" and not (s.wrong or s.helped):
            continue
        f = s.follow
        row = {"id": f"S-{s.kc}", "skill": s.kc, "name": next_rules.skill_words(s.kc)["name"], "state": s.state, "from": s.basis,
               "right_alone": s.right, "helped": s.helped, "missed": s.wrong}
        if f is not None:
            row.update(open_since_days=_days(rec, f.at), last=f.how, mistake=f.mids[0] if f.mids else None, step=f.step,
                       repeated=bool(f.repeated), checks_left="transfer" if f.needs == "transfer" else "fresh")
        if s.due:
            row["check_due"] = True
        out.append({k: v for k, v in row.items() if v is not None})
    return out


def asked(db: Session, run, state: dict, rec: next_step.Record, cards: list, *, kind: str, trigger: str, own: Proposal | None = None,
          left=()) -> dict:
    """One decision's whole input: what the model is shown (planner.PATH_SHOWN) and what only the
    server reads (the full cards, the course's own question, the context's trace)."""
    table = next_step.skills(rec)
    rows = skill_rows(rec, table)
    ctx = decisions._profile_context(db, run, [])
    structured = decisions.memory_mode(run) == "structured"
    states = (ev.lock_profile(db, run.user_id, run.module_id, run.scope).misconception_states or {}) if structured else {}
    unresolved = (tuple(sorted(m for m, v in states.items() if (v or {}).get("status") in ("active", "suspected"))) if structured
                  else decisions.run_tags(db, run))
    finished = state.get("finished") or []
    last = finished[-1] if finished else None
    where = {"moment": "map" if kind == "path" else "after_question" if finished else "start",
             "unit": next_step.UNIT[rec.unit][0] if rec.unit else None, "questions_done": len(finished),
             "last_question": {"title": last.get("title"), "how": _how(last, ev.withdrawn(db, run.user_id, run.module_id, run.scope))}
             if last else None}
    return {
        "contract": "3", "kind": kind, "trigger": trigger, "where": {k: v for k, v in where.items() if v is not None},
        "allowed_decisions": sorted({c["for"] for c in cards}, key=next_rules.DECISIONS.index),
        "candidates": [next_step.public(c) for c in cards], "skills": rows,
        "hypotheses": C.hypotheses((), unresolved), "profile": ctx["context"],
        "budget": {"decisions_left": max(0, decisions.MAX_DECISIONS - decisions.used(db, run.id))},
        # server-only
        "trace": dict(ctx["trace"], skills={r["id"]: list(table[r["skill"]].evidence) for r in rows}),    # the rows it was sent, no other
        "cards": cards, "own": own.as_dict() if own else None, "left": list(left),
    }


def of_model(db: Session, run, inp: dict, picked: Proposal) -> tuple[dict, Proposal]:
    """The model's checked choice as the server's own card and proposal."""
    card = next(c for c in inp["cards"] if c["id"] == picked.candidate)
    if inp["kind"] == "path":
        p = on_map(card, rule="agent", reason=picked.reason_code)
    else:
        p = proposal(db, run, card, Proposal.from_dict(inp["own"]), rule="agent", reason=picked.reason_code)
    p.reason, p.hypotheses = picked.reason or p.reason, picked.hypotheses
    p.basis = dict(p.basis, model={**picked.basis, "evidence_ids": picked.evidence})
    return card, p


# ── on the map ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Next:
    """What the map suggests now. `by`: rule | agent | fallback | stood_in (Group B's planner chose,
    and today another question about the same skill has to stand in for its choice). `why` a
    fallback: for the record and the teacher, never on the learner's page."""
    card: dict | None = None
    reason: str | None = None
    by: str = "rule"
    why: str | None = None
    decision: str | None = None
    waiting: bool = False                       # Group B's planner was asked and may still answer
    ask: bool = False                           # nobody was asked for the answers there are now (`before_asking`)
    lessons: bool = False                       # it rests on lessons, not on the starting point alone
    cards: tuple = ()                           # what else there is to start
    offers: dict = field(default_factory=dict)  # unit -> its quick check, where a choice is offered
    back: tuple = ()                            # the operations of the last sitting, once some time has gone by
    plan: str | None = None                     # the one plan all of this was read from (the memory ablation)

    @property
    def text(self) -> str | None:
        return next_step.reason_text(self.card, self.reason) if self.card else None

    @property
    def other(self) -> dict | None:
        """The other way to begin beside it: a check for who is given practice, and so on."""
        return next_step.alternative(list(self.cards), self.card) if self.card else None


def startable(rec: next_step.Record) -> list[dict]:
    """The cards of the map that open an exercise (what is kept for later opens none)."""
    return [c for c in next_step.on_map(rec) if c["item"]]


def latest(db: Session, user_id: str, module_id: str, scope: str) -> TeachingDecision | None:
    """The learner's last decision on the map, not counting those made on the side (shadow)."""
    return db.execute(select(TeachingDecision).where(
        TeachingDecision.user_id == user_id, TeachingDecision.module_id == module_id, TeachingDecision.scope == scope,
        TeachingDecision.kind == "path", TeachingDecision.mode == "on")
        .order_by(TeachingDecision.created_at.desc(), TeachingDecision.id.desc()).limit(1)).scalars().first()


def in_time(row: TeachingDecision) -> bool:
    """Is a decision still being made? Past the planner's budget nobody waits for it."""
    return row.status in decisions.ACTIVE and ev.now() < row.created_at + timedelta(seconds=planner.BUDGET_S + decisions.GRACE_S)


def last_run(db: Session, user_id: str, module_id: str, scope: str) -> TeachingRun | None:
    """The plan a decision for a returning learner is kept with: the last one they were in."""
    return db.execute(select(TeachingRun).where(TeachingRun.user_id == user_id, TeachingRun.module_id == module_id,
                                                TeachingRun.scope == scope)
                      .order_by(TeachingRun.updated_at.desc(), TeachingRun.started_at.desc()).limit(1)).scalars().first()


def before_asking(n: Next) -> Next:
    """The map while Group B's planner is about to be asked: nobody has chosen, so nothing is
    suggested. The rule's choice is not shown in the meantime: it would be a hint of Group A's."""
    return replace(n, card=None, reason=None, waiting=True) if n.ask else n


def _moved(db: Session, user_id: str, module_id: str, scope: str, policy: str) -> bool:
    """Is there no plan of this group to keep a decision with: none at all, or one in another group?"""
    run = last_run(db, user_id, module_id, scope)
    return run is None or run.assigned_policy != policy


def _stands_in(card: dict, cards: list) -> dict | None:
    """The chosen card, or what may be asked today about the same skill, in the same unit first. After
    the profile explained a skill, a check of it has to wait, and practice on it does not."""
    same = [c for c in cards if card.get("skill") and c["skill"] == card["skill"]]
    return next((c for c in cards if c["id"] == card["id"]), None) or next(
        (c for c in same if c["unit"] == card["unit"]), same[0] if same else None)


def for_map(db: Session, user_id: str, module_id: str, scope: str, *, mastery=None, found=None, told=(),
            policy: str | None = None, busy: bool = False) -> Next:
    """What the learning map suggests to this learner now. Only reads. `told`: skills this very
    page is about to explain (the learning profile). `busy`: a lesson is open, nobody is asked."""
    if policy is None:
        row = assign.current(db, user_id, module_id, scope)
        policy = row.policy if row is not None else runtime.policy()
    mode = mode_of(policy)

    def read(only_run=None) -> next_step.Record:
        rec = next_record.read(db, user_id, module_id, scope, mastery=mastery, found=found, only_run=only_run)
        return replace(rec, told={**rec.told, **{kc: rec.at for kc in told}}) if told else rec
    whole = read()
    cards = startable(whole)
    more = {"offers": _offers(whole), "lessons": _lessons(whole), "back": _last_sitting(whole)}
    if mode != "agent":
        off = policy != "rule" and runtime.mode() == "on"          # the model would decide, and is switched off
        return _by_rule(cards, "fallback" if off else "rule", "model_off" if off else None, **more)
    last = latest(db, user_id, module_id, scope)
    if policy == "agent" and (run := last_run(db, user_id, module_id, scope)) is not None:
        own = read(run.id)                                          # what the ablation may go by
        cards, more = startable(own), {"offers": _offers(own), "lessons": _lessons(own), "back": _last_sitting(own), "plan": run.id}
        if last is not None and last.run_id != run.id:
            last = None
    # a decision is kept with a plan: who came to this group since their last one is asked in the next
    ask = bool(cards) and not busy and not _moved(db, user_id, module_id, scope, policy)
    if last is None or last.policy != policy or next_record.last_answer_seq(db, user_id, module_id, scope) > last.as_of_seq:
        return _by_rule(cards, "fallback", "not_asked", ask=ask, **more)
    if in_time(last):
        return Next(waiting=True, decision=last.id, cards=tuple(cards), **more)
    ran = ((last.executed or {}).get("basis") or {}).get("path")
    if last.status != "executed" or not ran:
        return _by_rule(cards, "fallback", last.fallback_reason or "orphaned", decision=last.id, **more)
    card = _stands_in(ran, cards)
    aged = ev.now() - last.created_at > FRESH_FOR and {c["id"] for c in cards} != {c["id"] for c in last.candidates or ()}
    if card is None or aged:
        return _by_rule(cards, "fallback", "changed", ask=ask, decision=last.id, **more)
    reason = ran["reason"] if card["id"] == ran["id"] and ran["reason"] in card["reasons"] else None
    if last.executor == "agent":
        return Next(card, reason, "agent" if card["id"] == ran["id"] else "stood_in", None, last.id, cards=tuple(cards), **more)
    return Next(card, reason, "fallback", last.fallback_reason, last.id, cards=tuple(cards), **more)


def _by_rule(cards: list, by: str, why: str | None = None, **more) -> Next:
    return Next(cards[0] if cards else None, None, by, why, cards=tuple(cards), **more)


def _lessons(rec: next_step.Record) -> bool:
    return bool(rec.unit) or any(s.basis == "lesson" for s in next_step.skills(rec).values())


def _last_sitting(rec: next_step.Record) -> tuple:
    """The operations of the last lessons, when they were half a day ago or more: what Mira
    reminds a returning learner of. Only what they answered, no word on how it went."""
    es = [(datetime.fromisoformat(at), op) for op, at in rec.worked.items() if op in next_step.OP_UNIT]
    if not es or rec.at - (last := max(es)[0]) < timedelta(hours=12):
        return ()
    ops = {op for at, op in es if last - at < timedelta(hours=3)}
    return tuple(op for op in curriculum.ALL_UNIT_OPS if op in ops)[:3]


def _offers(rec: next_step.Record) -> dict:
    """The units where one check first is offered, never asked for: nothing was done there, and
    either the answers so far do not speak for beginning in it, or so much was right that the
    learner may want to skip ahead. In a unit that is done, a new question for what is not checked
    yet. With nothing on record there is nothing to say."""
    table = next_step.skills(rec)
    if all(s.basis is None for s in table.values()):
        return {}
    out, able = {}, next_step.strong(table)
    for u in curriculum.UNITS:
        if curriculum.unit_mastered(u, rec.mastery):
            if left := next_step.unit_checks(rec, u.id, table):
                out[u.id] = left[0]
            continue
        fresh = u.id in rec.open_units and u.id != rec.unit and not any((rec.mastery.get(op) or {}).get("attempts") for op in u.ops)
        if fresh and (able or not next_step.fair_start(u.id, table)) and (c := next_step.quick(rec, u.id, table)):
            out[u.id] = c
    return out


def on_map(card: dict, *, rule: str, reason: str | None = None) -> Proposal:
    """What a decision on the map says: a card, not yet a question on screen."""
    code = reason or card["reasons"][0]
    return Proposal(card["for"], card["item"], card["purpose"], rule=rule, reason=card["title"], reason_code=code,
                    candidate=card["id"], intra=card["intra"], evidence=list(card["evidence"]),
                    basis={"path": dict(about(card), reason=code)})


# ── a lesson that opens with a question ────────────────────────────────────────

@dataclass(frozen=True)
class Gone:
    """A suggestion that is no longer there: what to say. `now`: what there is instead."""
    text: str
    now: Next


def chosen(db: Session, user_id: str, module_id: str, scope: str, *, choice: str | None, card_id: str | None, unit: str,
           now: Next) -> dict | Gone | None:
    """The first question of a lesson opened from the map: the card named there (next_step.handle), or the unit's
    quick check. Both are looked up again: it must still be one of the things to start. None: the
    unit begins the ordinary way."""
    if choice not in ("quick_check", "suggestion"):
        return None
    w = next_rules.words()["map"]
    if choice == "quick_check":
        got = now.offers.get(unit)
        if got is None:
            rec = next_record.read(db, user_id, module_id, scope, only_run=now.plan)
            got = next_step.quick(rec, unit) if unit in rec.open_units else None
    else:
        got = next((c for c in now.cards if next_step.handle(c) == card_id and c["unit"] == unit), None)
        if got is not None and now.card is not None and got["id"] == now.card["id"] and now.reason:
            got = dict(got, reasons=[now.reason, *(r for r in got["reasons"] if r != now.reason)])
    if got is not None:
        return got
    return Gone(w["changed"].format(reason=now.text) if now.card else w["gone"], now)


__all__ = ["Next", "Gone", "Step", "about", "activity", "advice", "asked", "board", "chosen", "for_map", "lesson", "of_model",
           "on_map", "outcomes", "outdated", "proposal", "still", "told"]

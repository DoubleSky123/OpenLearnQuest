"""What came after a difficulty, counted over learners (TA6.6 section 8, "Evaluation and release").

Read-only: facts and the evidence as it is read now (a withdrawn question is not in it). No model,
no fact, no judgement, and nothing here is read by a policy.

A *difficulty* is one skill of one learner, from an answer that was wrong on their own or came after
help, until that skill is right on their own in another question. For each one:
  next_alone    the next answer on their own about this skill, in another question: right or wrong
  success       the first right one: how many questions, and how much working time, until then
  recurrence    the same mistake again in a later question (where the answer named one)
  new_format    the first answer on their own in another kind of question
  new_place     ... in another operation
Beside them:
  help          questions finished with help seen, out of all that were answered
  retention     a skill that was right on their own, asked again a week or more after the last answer
  needs         what Mira's next steps call open (follow_ups.py): opened, closed by answers of their own,
                settled by the rubric instead, and still open. "Right on their own again" is less than
                closed: after a mistake it takes a second one, in another operation. And an answer to a
                question met before can open a need without beginning a difficulty, which counts only new ones

What was not observed is `not_seen` and never counted as wrong. Working time leaves out breaks (a gap
counts for IDLE_S at most) and, apart from it, the seconds a planner took.

What it is not: a comparison of the groups. Who met which question depends on their answers, so the
numbers of two groups differ for that reason alone, and answers of made-up learners say nothing about
learning. `made_by` says how much of a group's record a real model had a part in.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import LearnerProfile, TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from . import assessment, decisions, projection

VERSION = "oc2"                                       # oc2: `needs`; a choice dropped before it was on screen is `dropped`
IDLE_S = 300                                          # a longer silence is a break, not work
ALONE = {"independent_correct": "right", "independent_wrong": "wrong"}
AFTER_HELP = ("assisted", "assisted_wrong")
PARTS = ("next_alone", "recurrence", "new_format", "new_place")


def _kind(inst: TeachingInstance | None) -> tuple[str, str]:
    """(kind of question, operation) of an exercise, by its key: op:<operation>:<format>, ub:U01, lab:find."""
    parts = (inst.item_key if inst is not None else "").split(":")
    if parts[0] == "op" and len(parts) == 3:
        return parts[2], parts[1]
    return f"short:{parts[-1]}", parts[-1]


class _Learner:
    """One learner's facts and evidence, read once."""

    def __init__(self, db: Session, profile: LearnerProfile):
        mine = dict(user_id=profile.user_id, module_id=profile.module_id, scope=profile.scope)

        def rows(table, *order):
            return list(db.execute(select(table).filter_by(**mine).order_by(*order)).scalars())
        self.events = rows(TeachingEvent, TeachingEvent.seq)
        self.at = {e.seq: e.occurred_at for e in self.events}
        self.runs = {r.id: r for r in rows(TeachingRun, TeachingRun.id)}
        self.instances = {i.id: i for i in db.execute(select(TeachingInstance).where(TeachingInstance.user_id == profile.user_id)).scalars()
                          if i.run_id in self.runs}
        self.decisions = rows(TeachingDecision, TeachingDecision.created_at)
        evidence = projection.rebuild(db, profile)[1]
        self.dropped = {(e.payload or {}).get("decision_id") for e in self.events if e.kind == "suggestion_dropped"}
        self.answers = [r for r in evidence if r["is_primary"] and (r["classification"] in ALONE or r["classification"] in AFTER_HELP)]
        self.picks = [r for r in evidence if r["classification"] == "misconception_pick"]

    def policy(self, run_id: str | None) -> str:
        run = self.runs.get(run_id)
        return run.assigned_policy if run is not None else "unknown"

    def worked(self, start: int, end: int) -> tuple[float, float]:
        """Seconds of work between two facts, breaks left out, and the seconds a planner took in them."""
        times = [self.at[s] for s in sorted(self.at) if start <= s <= end]
        active = sum(min((b - a).total_seconds(), IDLE_S) for a, b in zip(times, times[1:]))
        waited = sum((d.latency_ms or 0) / 1000 for d in self.decisions
                     if d.model and decisions.source_of(d) != "shadow" and times[0] <= d.created_at <= times[-1])
        return active, waited


def _first(rows: list[dict], fits) -> str:
    return next((ALONE[r["classification"]] for r in rows if fits(r)), "not_seen")


def difficulties(who: _Learner) -> list[dict]:
    """Every difficulty of one learner, in the order they began."""
    by_skill = defaultdict(list)
    for r in who.answers:
        by_skill[r["kc_id"]].append(r)
    out = []
    for kc, rows in by_skill.items():
        n = 0
        while n < len(rows):
            r = rows[n]
            if r["classification"] == "independent_correct":
                n += 1
                continue
            later = [x for x in rows[n + 1:] if x["instance_id"] != r["instance_id"] and x["classification"] in ALONE]
            done = next((x for x in later if ALONE[x["classification"]] == "right"), None)
            kind, op = _kind(who.instances.get(r["instance_id"]))
            mids = {p["misconception_id"] for p in who.picks if p["instance_id"] == r["instance_id"] and p["kc_id"] == kc} - {None}
            again = any(p["misconception_id"] in mids and p["seq"] > r["seq"] and p["instance_id"] != r["instance_id"] for p in who.picks)
            seconds, waited = who.worked(r["seq"], done["seq"]) if done else (None, None)
            between = {x["instance_id"] for x in who.answers if done and r["seq"] < x["seq"] <= done["seq"]} - {r["instance_id"]}
            out.append({
                "skill": kc, "policy": who.policy(r["run_id"]), "seq": r["seq"], "began": "missed" if r["classification"] in ALONE else "helped",
                "next_alone": _first(later, lambda x: True),
                "recurrence": None if not mids else "again" if again else "not_again" if later else "not_seen",
                "new_format": _first(later, lambda x: _kind(who.instances.get(x["instance_id"]))[0] != kind),
                "new_place": _first(later, lambda x: _kind(who.instances.get(x["instance_id"]))[1] != op),
                "questions": len(between) if done else None, "seconds": seconds, "planner_seconds": waited,
            })
            n = rows.index(done) + 1 if done else len(rows)
    return sorted(out, key=lambda d: d["seq"])


def needs(who: _Learner) -> list[dict]:
    """Every time something was left open about a skill, by the same rule Mira's next steps go by:
    {skill, policy, seq, end}."""
    return [dict(x, policy=who.policy(x["run"])) for x in followed([projection.as_event(e) for e in who.events])]


def followed(events: list[dict]) -> list[dict]:
    """The same from the facts alone: {skill, run, seq, end: closed (by answers of their own) | settled
    (the rubric verified the skill) | open}."""
    out, open_ = [], {}
    for e, state, _rows in projection.steps(events):
        for kc, t in state["whole"]["skills"].items():
            if (t["open"] is not None) == (kc in open_):
                continue
            if kc in open_:
                open_.pop(kc)["end"] = "closed" if t["ended"]["by"] == "answers" else "settled"
            else:
                open_[kc] = {"skill": kc, "run": e["run_id"], "seq": e["seq"], "end": "open"}
                out.append(open_[kc])
    return out


def retention(who: _Learner, days: int) -> list[dict]:
    """Every skill that was right on one's own: the first answer on their own that came `days` or more
    after the last one before it."""
    by_skill, out = defaultdict(list), []
    for r in who.answers:
        if r["classification"] in ALONE:
            by_skill[r["kc_id"]].append(r)
    for kc, rows in by_skill.items():
        first = next((n for n, r in enumerate(rows) if ALONE[r["classification"]] == "right"), None)
        if first is None:
            continue
        got = next((b for a, b in zip(rows[first:], rows[first + 1:]) if who.at[b["seq"]] - who.at[a["seq"]] >= timedelta(days=days)), None)
        out.append({"skill": kc, "policy": who.policy(rows[first]["run_id"]), "later": ALONE[got["classification"]] if got else "not_seen"})
    return out


def _spread(values: list[float]) -> dict | None:
    return {"n": len(values), "median": round(median(values), 1), "most": round(max(values), 1)} if values else None


def report(db: Session, profiles: list[LearnerProfile], since: datetime | None = None) -> dict:
    """The counts by assigned group. `since`: only difficulties that began, and questions answered, from then."""
    days = assessment.knobs()["retention_interval_days"]
    groups: dict = defaultdict(lambda: {"learners": set(), "found": [], "needs": [], "kept": [], "helped": 0, "asked": 0, "answered": 0, "made_by": Counter()})
    for n, p in enumerate(profiles):
        who = _Learner(db, p)
        for d in difficulties(who):
            if since is None or who.at[d["seq"]] >= since:
                groups[d["policy"]]["found"].append(d)
        for x in needs(who):
            if since is None or who.at[x["seq"]] >= since:
                groups[x["policy"]]["needs"].append(x)
        for r in retention(who, days):
            groups[r["policy"]]["kept"].append(r)
        help_on, asked_on = defaultdict(bool), defaultdict(bool)
        for e in who.events:
            if e.kind == "help_delivered":
                help_on[e.instance_id] = True
            elif e.kind == "help_requested":
                asked_on[e.instance_id] = True
        for iid in {r["instance_id"]: 0 for r in who.answers}:
            inst = who.instances.get(iid)
            if inst is None or (since and inst.issued_at and inst.issued_at < since):
                continue
            g = groups[who.policy(inst.run_id)]
            g["learners"].add(n)
            g["answered"] += 1
            g["helped"] += help_on[iid]
            g["asked"] += asked_on[iid]
        for d in who.decisions:
            if since is None or d.created_at >= since:
                groups[d.policy]["made_by"]["dropped" if d.id in who.dropped and d.status != "stale" else decisions.source_of(d)] += 1
    return {"version": VERSION, "retention_days": days, "idle_s": IDLE_S, "groups": {k: _group(g) for k, g in sorted(groups.items())}}


def _group(g: dict) -> dict:
    found = g["found"]
    done = [d for d in found if d["seconds"] is not None]
    return {
        "learners": len(g["learners"]), "questions": g["answered"], "difficulties": len(found),
        "began": dict(Counter(d["began"] for d in found)),
        **{part: dict(Counter(d[part] for d in found if d[part] is not None)) for part in PARTS},
        "success": {"reached": len(done), "not_seen": len(found) - len(done),
                    "questions": _spread([d["questions"] for d in done]),
                    "work_s": _spread([max(0.0, d["seconds"] - d["planner_seconds"]) for d in done]),
                    "planner_s": _spread([d["planner_seconds"] for d in done])},
        "needs": {"opened": len(g["needs"]), **{end: sum(n["end"] == end for n in g["needs"]) for end in ("closed", "settled", "open")}},
        "help": {"with_help": g["helped"], "asked_for": g["asked"], "of": g["answered"]},
        "retention": dict(Counter(r["later"] for r in g["kept"])),
        "made_by": dict(g["made_by"]),
    }


WORDS = {
    "right": "right", "wrong": "wrong", "not_seen": "not seen", "again": "came back", "not_again": "did not come back",
    "missed": "missed on their own", "helped": "answered after help",
    "next_alone": "next answer on their own", "recurrence": "the same mistake", "new_format": "in another kind of question",
    "new_place": "in another operation",
}
SOURCES = {"live": "a real model", "fake": "a made-up model", "stand_in": "a stand-in", "rule": "the rules", "fallback": "the rules, for the model",
           "learner": "the learner's own choice", "shadow": "model asked, rules used", "stale": "not used", "dropped": "dropped before it was on screen", "waiting": "not answered yet",
           "unrecorded": "a model, client not recorded"}


def _counts(c: dict) -> str:
    return ", ".join(f"{WORDS.get(k, k)} {v}" for k, v in sorted(c.items())) or "none"


def lines(rep: dict) -> list[str]:
    """The report in plain words, for the terminal."""
    out = ["Counts of what was observed. This is no comparison of the groups: which question a learner meets depends on",
           "their answers. Made-up learners and made-up models say nothing about learning."]
    for policy, g in rep["groups"].items():
        s = g["success"]
        out += ["", f"{policy}: {g['learners']} learners, {g['questions']} questions answered, {g['difficulties']} difficulties ({_counts(g['began'])})",
                *(f"  {WORDS[p] + ':':<30}{_counts(g[p])}" for p in PARTS),
                f"  {'right on their own again:':<30}{s['reached']}, not seen {s['not_seen']}"]
        if s["questions"]:
            out.append(f"  {'  until then (the middle one):':<30}{s['questions']['median']:g} questions, {s['work_s']['median']:g} s of work, "
                       f"and {s['planner_s']['median']:g} s in which a planner was choosing")
        out += [f"  {'left open about a skill:':<30}{g['needs']['opened']} times: {g['needs']['closed']} closed by answers of their own, "
                f"{g['needs']['settled']} settled by the rubric, {g['needs']['open']} still open",
                f"  {'questions with help:':<30}{g['help']['with_help']} of {g['help']['of']}, asked for in {g['help']['asked_for']}",
                f"  {'right before, asked again later:':<30}{_counts(g['retention'])} ({rep['retention_days']} days or more)",
                f"  {'steps were chosen by:':<30}{', '.join(f'{SOURCES.get(k, k)} {v}' for k, v in sorted(g['made_by'].items())) or 'nobody'}"]
    return out

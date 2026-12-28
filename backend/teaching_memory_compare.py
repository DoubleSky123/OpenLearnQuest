"""Does Group B's planner get to use what a learner did before? A controlled comparison on synthetic
learners (TA6.6, Phases E to G). No model is called and nobody's data is touched: every run is a
replay on a throwaway in-memory database, and the "planner" is sandbox.next_choice, a fixed rule
that reads only what a real planner would be sent.

Each pair is two learners who do exactly the same thing now, in the same unit, on the same
question, and who differ in one earlier thing. Each pair is played under:
  rule           Group A: the course's rule reads the whole record. No planner is asked
  agent_memory   Group B: the planner is sent the whole record
  agent          the memory ablation: the same planner, sent this one lesson only. One thing it is
                 not blind to: which questions were on screen before. They are left out of what it
                 may choose from, because an old question would check nothing

What it can show: whether the history reaches the planner, whether a different history can change
what it chooses, and whether that choice is then really on screen. What it cannot show: what a
real model would choose, or whether any of it helps someone learn. Those need a live run and
learners. That no learner's history reaches another's is tested elsewhere
(tests/test_teaching_path_memory.py).

Usage (from backend/):
  ../venv/Scripts/python.exe teaching_memory_compare.py                 print the table
  ../venv/Scripts/python.exe teaching_memory_compare.py --write         and write it to
      docs/tutor-agent/evaluation/ta6.6-memory-comparison.{md,json}
"""
import argparse
import json
import pathlib
import sys

from sqlalchemy import select

from app.models.teaching import TeachingDecision, TeachingInstance, TeachingRun
from app.services.teaching import catalog, decisions, grading, planner, runtime, sandbox, teacher_path

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "tutor-agent" / "evaluation" / "ta6.6-memory-comparison"
POLICIES = {"rule": "rule", "agent_memory": "stand_in", "agent": "stand_in_run"}
R, W, NEXT, START = sandbox.RIGHT, sandbox.WRONG, sandbox.NEXT, {"do": "start"}
PLACED = (*sandbox.PLACE, *sandbox._answers_to(7, 4))        # one answer about where to stop was wrong, the same for everyone


def _open(unit):
    return ({"do": "unit", "unit": unit}, START)


def _do(rp, move):
    rp.t += sandbox.STEP
    out = rp.apply(dict(move))
    if not out["ok"]:
        raise RuntimeError(f"{move}: {out}")
    rp.settle()


def _about(rp) -> str | None:
    """The skill of the step on screen (the server's own map; the page never has it)."""
    inst = rp.db.get(TeachingInstance, rp.view["task"]["instance_id"])
    state = rp.db.get(TeachingRun, rp.view["run_id"]).state
    target = grading.open_target(inst.private_grading, state.get("progress"))
    sm = catalog.target_map(inst.item_key, target, step=grading.step_of(inst.private_grading, target))
    return sm.kc if sm else None


def _earlier(rp, unit: str, skill: str, first: dict | None) -> None:
    """One lesson in `unit`, right alone, but for `first` (a wrong answer) at the first step
    about `skill`. It ends after that question: opening another unit's first page closes it."""
    for move in _open(unit):
        _do(rp, move)
    met = False
    while not met:
        while rp.view["screen"] == "task":
            if _about(rp) == skill and not met:
                met = True
                if first:
                    _do(rp, first)
            _do(rp, R)
        if "stay" in rp.view["actions"]:
            _do(rp, {"do": "stay"})
        if not met:
            _do(rp, NEXT)
    _do(rp, {"do": "unit", "unit": "walk"})


def _miss_at(skill: str) -> dict:
    """The first step about `skill` wrong, everything else right, to the end of the question."""
    return {"miss_at": skill}


# what they did before -> then both the same: some days later, the same moves
PAIRS = {
    "the same question, missed in the same way": {
        "about": "Two days ago one of them lost some nodes while merging two lists (KC12) and put it right; the other had it right. "
                 "Now both open Unit 5, get the same first question, lose nodes in it in the same way and put it right. What comes next?",
        "first": ("Missed that idea before", ("two_pointers", "KC12", W)), "second": ("Had it right before", ("two_pointers", "KC12", None)),
        "days": 2, "now": (*_open("compose"), _miss_at("KC12"))},
    "the same question, answered right": {
        "about": "The same two learners. Now both get that first question right. What comes next?",
        "first": ("Missed that idea before", ("two_pointers", "KC12", W)), "second": ("Had it right before", ("two_pointers", "KC12", None)),
        "days": 2, "now": (*_open("compose"), R)},
    "a new unit that uses the same idea": {
        "about": "Two days ago one of them lost the rest of the list in Unit 1 (KC07) and put it right; the other had it right. Now both open Unit 3, which is new to both, and get its first question right. What comes next?",
        "first": ("Missed that idea before", ("front", "KC07", W)), "second": ("Had it right before", ("front", "KC07", None)),
        "days": 2, "now": (*_open("sweep"), R)},
}


class _Replay(sandbox._Replay):
    """While the history is made, the planner takes the rule's own card, so every policy has the same
    earlier lesson behind it. Only what comes after is the comparison."""
    before = True

    def propose(self, row, inp):
        if self.before and inp.get("contract") == "3":
            c = inp["candidates"][0]
            return planner.Result(output={
                "schema_version": "3", "decision": c["for"], "candidate_id": c["id"], "target_kc": c.get("skill"), "hypotheses": [],
                "evidence_ids": [], "reason_code": c["reasons"][0], "reason": "The first card.", "expected_observation": c["expect"]}, model="stand-in (no model)")
        return super().propose(row, inp)


def play(kind: str, before: tuple, days: int, now: tuple) -> dict:
    rp = _Replay(kind, path=True)
    try:
        with runtime.use(rp.overrides()):
            for move in PLACED:
                _do(rp, move)
            _earlier(rp, *before)
            rp.before = False
            _do(rp, {"do": "later", "days": days})
            same = []
            for move in now:
                while move.get("miss_at") and _about(rp) != move["miss_at"]:
                    _do(rp, R)
                _do(rp, W if move.get("miss_at") else move)
                if rp.view.get("task") and rp.view["screen"] in ("task", "result"):
                    same.append([rp.view["task"]["title"], rp.view["task"]["kind"], bool(move.get("right"))])
            while rp.view["screen"] == "task":
                _do(rp, R)
            if "stay" in rp.view["actions"]:
                _do(rp, {"do": "stay"})
            advice = (rp.view.get("advice") or {}).get("text")
            if rp.view["screen"] == "result":
                _do(rp, NEXT)
            inst = rp.view["task"]["instance_id"]
            steps = teacher_path.read(rp.db, sandbox.STUDENT)["steps"]
            step = next(s for s in steps if (s["served"] or {}).get("instance_id") == inst)
            row = rp.db.get(TeachingDecision, step["id"])
            sent = decisions.full_input(row) if row.input else {}
            asked = sum(1 for r in rp.db.execute(select(TeachingDecision)).scalars() if r.input is not None)
    finally:
        rp.close()
    skills = [{k: r[k] for k in ("skill", "state", "right_alone", "helped", "missed", "last", "repeated", "open_since_days") if k in r}
              for r in sent.get("skills") or [] if r.get("from") == "lesson"]
    return {"now": same, "planner_asked": asked, "sent_about_lessons": skills, "sent": json.loads(planner.user_message(sent)) if sent else None,
            "sources": ((sent.get("profile") or {}).get("sources") or {}).get("facts"),
            "chose": {k: step["ran"][k] for k in ("for", "exercise", "id", "reasons", "level")} | {"skill": (step["ran"]["skill"] or {}).get("id")},
            "told": advice, "on_screen": step["served"]["exercise"], "as_named": step["served"]["as_named"], "source": step["source"]}


def compare() -> dict:
    out = {}
    for name, p in PAIRS.items():
        rows = {}
        for policy, kind in POLICIES.items():
            one, two = (play(kind, p[side][1], p["days"], p["now"]) for side in ("first", "second"))
            if one["now"] != two["now"]:
                raise RuntimeError(f"{name}, {policy}: not the same question now: {one['now']} / {two['now']}")
            sent = one.pop("sent"), two.pop("sent")             # the whole message, as a model would get it
            differs = None if None in sent else sorted(k for k in {*sent[0], *sent[1]} if sent[0].get(k) != sent[1].get(k))
            rows[policy] = {"first": one, "second": two, "sent_differs_in": differs,
                            "same_history_sent": None if differs is None else not differs,
                            "same_choice": one["chose"]["id"] == two["chose"]["id"] and one["told"] == two["told"]}
        out[name] = {"about": p["about"], "learners": [p["first"][0], p["second"][0]], "policies": rows}
    return out


PARTS = {"skills": "what is on record about each skill", "profile": "the earlier lessons", "candidates": "the exercises to choose from",
         "allowed_decisions": "the kinds of step to choose from", "where": "where they are", "hypotheses": "the possible mistakes",
         "budget": "how many choices are left"}
SAYS = {"rule": "Group A, `rule`", "agent_memory": "Group B, `agent_memory`", "agent": "Memory ablation, `agent`"}


def _what(x: dict) -> str:
    c = x["chose"]
    kind = {"check": "check without hints", "practice": "practice with hints", "continue": "the unit's next question",
            "review": "kept for later, then the unit's next question", "move_on": "a word about the next unit"}[c["for"]]
    level = {1: "the easy setting", 2: "the middle setting", 3: "the hard setting"}.get(c["level"])
    said = f" She says: “{x['told']}”" if x["told"] else ""
    return f"{kind}{f' on {c['skill']}' if c.get('skill') else ''}: {x['on_screen']}{f', {level}' if level else ''}.{said}"


def report(data: dict) -> str:
    out = ["# Does the history reach Group B's planner? A controlled comparison", "",
           "Written by `backend/teaching_memory_compare.py --write`. Synthetic learners, no model, no real data.", "",
           "**What this shows.** Whether earlier work reaches the planner, whether it can change the choice, and whether the chosen exercise is then on screen. "
           "The planner here is a stand-in: a fixed rule that reads only what a real model would be sent. "
           "**It says nothing about what a real model would choose, or about learning.**", "",
           "The skill codes: KC07 keeping a way to reach the rest of the list, KC11 following two pointers, KC12 keeping every node in the right list.", ""]
    for name, p in data.items():
        out += [f"## {name[0].upper()}{name[1:]}", "", p["about"], "",
                f"| Policy | Planner asked | {p['learners'][0]} | {p['learners'][1]} | Same message sent | Same choice |", "|---|---|---|---|---|---|"]
        for policy, r in p["policies"].items():
            a, b = r["first"], r["second"]
            sent = ("no planner" if policy == "rule" else "yes, the whole message is the same" if r["same_history_sent"]
                    else f"no: {', '.join(PARTS.get(k, k) for k in r['sent_differs_in'])}")
            out.append(f"| {SAYS[policy]} | {'no' if not a['planner_asked'] else 'yes'} | {_what(a)} | {_what(b)} | {sent} | {'yes' if r['same_choice'] else 'no'} |")
        out.append("")
    named = [x["as_named"] for p in data.values() for r in p["policies"].values() for x in (r["first"], r["second"])]
    rest = named.count(None)
    out += [f"The step named one exercise in {len(named) - rest} of {len(named)} runs. In {named.count(True)} of those {len(named) - rest} the question on screen was that one"
            + (f". The other {rest} named none (a skill kept for later, or a word about the next unit), so there is nothing to compare." if rest else "."), "",
            "The ablation reads the answers of this one lesson only. Three things it shares with every group, because they decide what may be asked "
            "at all and say nothing about how an earlier answer went: which questions were on screen before (an old question would check nothing), what "
            "was explained in the last day, and the course's own progress (which operation and question type the lesson is at). Where that changes its "
            "list, the table says so.", ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    data = compare()
    text = report(data)
    print(text)
    if args.write:
        OUT.with_name(OUT.name + ".md").write_text(text, encoding="utf-8", newline="\n")
        OUT.with_name(OUT.name + ".json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"written: {OUT}.md / .json")


if __name__ == "__main__":
    main()

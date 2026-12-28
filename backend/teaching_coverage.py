"""TA6.6: can every operation be checked? For each part the rubric asks for (every step, every
boundary case, the whole operation) this counts the questions that can show it, in all five units.
Free and read-only: no model call, no database, no student data.

    cd backend
    ../venv/Scripts/python.exe teaching_coverage.py              # one line for each part
    ../venv/Scripts/python.exe teaching_coverage.py --markdown   # the tables of docs/tutor-agent/TA6.6-coverage.md
    ../venv/Scripts/python.exe teaching_coverage.py --json

Two kinds of questions, because only a first try without help on a question never seen before counts:
  lesson   the lessons' own questions. They come with hints, so one hint uses the question up
  check    they only ever come as a check, one try and no hints (check_bank.py, the entry lab's
           tasks), so practice can never use them up
The rule this holds the bank to (`problems`): every part has a check question, and at least three
questions in all. So a learner who took a hint on one and missed another has one more try. `before` is the bank and the rubric as
they were without the check bank (rubric v1).

A count says a part CAN be checked. That a learner who only follows the main button gets there is
tests/test_teaching_path_checked.py. Nothing here says a question is good: the check bank is an
unreviewed draft, and so are the skill map and the rubric.
"""
from __future__ import annotations

import argparse
import json
import sys

from app.services.static_questions import TEMPLATES
from app.services.teaching import assessment, catalog, check_bank, next_step

WHOLE = "the whole operation, in order"
MOST_THIN = 3


def parts() -> list[dict]:
    """One row for each part of each operation, in the course's order."""
    out = []
    old = assessment.rubric("v1")["operations"]
    for op, unit in next_step.OP_UNIT.items():
        steps = {line: (kc, family) for line, family, kc in assessment.op_steps(op)}
        cases = assessment.rubric()["operations"][op].get("boundary_cases") or []
        had = {c["id"]: set(c.get("items") or ()) for c in (old.get(op) or {}).get("boundary_cases") or ()}
        rows = [(("steps", line), "step", TEMPLATES[op]["pseudocode"][line], kc) for line, (kc, _) in steps.items()]
        rows += [(("boundary", c["id"]), "case", c["say"], None) for c in cases]
        rows.append((("end_to_end", None), "whole", WHOLE, None))
        for key, kind, says, kc in rows:
            asked = [f for f, shown in next_step.shows(op) if key in shown]
            names = {(f["item"], f["target"] if f["kind"] == "fill_blank" else ""): f for f in asked}
            check = sorted({f["item"] for f in names.values() if f["kind"] == "lab"})
            lesson = sorted({i + (f" {t}" if t else "") for (i, t), f in names.items() if f["kind"] != "lab"})
            before = [i for i in check if not check_bank.is_own(i)] + lesson
            if kind == "case":
                before = [i for i in before if i in had.get(key[1], ())]
            out.append({"operation": op, "unit": unit, "number": next_step.UNIT[unit][0], "part": kind, "key": key[1], "says": says,
                        "skill": kc, "lesson": lesson, "check": check, "total": len(lesson) + len(check),
                        "before": len(before) if op in old else 0, "had_rule": op in old})
    return out


def skills() -> list[dict]:
    """What the rubric still cannot verify about a single skill, whatever a learner does."""
    return [{"skill": kc, "name": catalog.kcs()[kc].get("name") or kc, "missing": gaps}
            for kc in next_step.SKILLS if (gaps := assessment.bank_gaps(kc))]


def problems(rows: list[dict] | None = None) -> list[str]:
    """Parts a learner may never be able to show after one hint and one missed check."""
    out = []
    for r in rows or parts():
        enough = r["check"] and r["total"] >= MOST_THIN
        if not enough:
            out.append(f"{r['operation']} {r['part']} {r['key']}: {len(r['lesson'])} lesson and {len(r['check'])} check questions")
    return out


def _count(rows: list[dict], op: str) -> dict:
    own = [r for r in rows if r["operation"] == op]
    thin = [r for r in own if r["before"] == 0]
    return {"parts": len(own), "never": len(thin), "rule": own[0]["had_rule"], "least": min(r["total"] for r in own),
            "least_check": min(len(r["check"]) for r in own)}


def markdown(rows: list[dict]) -> str:
    out = ["| Unit | Operation | Parts the rubric asks for | Parts with no question before | Fewest questions for a part now | of these, check only |",
           "| --- | --- | --- | --- | --- | --- |"]
    for op, unit in next_step.OP_UNIT.items():
        c = _count(rows, op)
        never = str(c["never"]) if c["rule"] else "no rule for this operation, so never checked"
        out.append(f"| {next_step.UNIT[unit][0]} | {op} | {c['parts']} | {never} | {c['least']} | {c['least_check']} |")
    out += ["", "| Unit | Operation | Part | Lesson questions | Check questions | In all | Before |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        says = f"`{r['says']}`" if r["part"] == "step" else r["says"]
        out.append(f"| {r['number']} | {r['operation']} | {says.replace('|', chr(92) + '|')} | {len(r['lesson'])} | "
                   f"{len(r['check'])}: {', '.join(r['check'])} | {r['total']} | {r['before'] if r['had_rule'] else 'no rule'} |")
    return "\n".join(out)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    how = ap.add_mutually_exclusive_group()
    how.add_argument("--markdown", action="store_true")
    how.add_argument("--json", action="store_true")
    args = ap.parse_args()
    rows = parts()
    if args.json:
        print(json.dumps({"rubric": assessment.RUBRIC_VERSION, "check_bank": check_bank.VERSION, "parts": rows,
                          "skills": skills(), "problems": problems(rows)}, ensure_ascii=False, indent=1))
    elif args.markdown:
        print(markdown(rows))
    else:
        for r in rows:
            print(f"Unit {r['number']}  {r['operation']:<17} {r['part']:<5} lesson {len(r['lesson'])}  check {len(r['check'])}  "
                  f"before {r['before'] if r['had_rule'] else '-'}   {r['says'][:70]}")
    if not args.json:
        for s in skills():
            print(f"\n{s['skill']} {s['name']}: cannot be verified as a single skill yet: "
                  + ", ".join(f"{g['what']} {g['have']} of {g['need']}" for g in s["missing"]))
        print(f"\n{len(rows)} parts, {len(problems(rows))} with too few questions")
        print("\n".join(problems(rows)))
    return 1 if problems(rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())

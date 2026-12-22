"""
The researcher's tool for the starting-point lab's pilot (P3 of the AI Tutor
Controller; services/adaptive_research.py).

    cd backend
    d:/openLearnquest/venv/Scripts/python.exe lab_tool.py freeze
    d:/openLearnquest/venv/Scripts/python.exe lab_tool.py status
    d:/openLearnquest/venv/Scripts/python.exe lab_tool.py check
    d:/openLearnquest/venv/Scripts/python.exe lab_tool.py withdraw student@example.edu
    d:/openLearnquest/venv/Scripts/python.exe lab_tool.py export ../docs/lab-export-2027-01-15

freeze    records the lab's current tasks and rules as a frozen version
          (app/data/adaptive/frozen.json). Refuses to change a version that was
          frozen with other content: bump POLICY_VERSION first. A pilot
          (ADAPTIVE_LAB_PILOT) only starts on the frozen version.
status    consent answers, students, moves per version, the frozen check.
check     replays every student's log through this code: each logged outcome,
          decision, purpose and page must come out the same, and the last state
          must be the one stored. Moves logged under another version are listed
          as not replayable with this code.
withdraw  excludes a student from every later export.
export    CSV files for analysis, ONLY for students who agreed to the lab's own
          consent form and did not withdraw. Nobody is named: every student is a
          pseudonym (`pid`, a keyed hash of the account id; not the classroom
          study's pseudonym, so the two datasets don't join without the key).
          The lab has no free text.

Read-only except `freeze` (a file) and `withdraw`. Free: no model calls.
"""
import argparse
import csv
import hashlib
import hmac
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.database import SessionLocal
from app.models import AdaptiveEvent, AdaptivePractice, User
from app.services import adaptive_controller as ac
from app.services import adaptive_research as research


def pid(user_id: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"lab:{user_id}".encode(), hashlib.sha256).hexdigest()[:12]


def as_dict(e: AdaptiveEvent) -> dict:
    return {k: getattr(e, k) for k in ("revision", "policy", "bank", "screen", "action", "task", "skill", "choice",
                                       "outcome", "detail", "purpose", "decision", "shown", "base_state",
                                       "view_ms", "created_at")}


def events_by_user(db, user_ids=None) -> dict[str, list[dict]]:
    q = db.query(AdaptiveEvent).order_by(AdaptiveEvent.user_id, AdaptiveEvent.revision, AdaptiveEvent.id)
    if user_ids is not None:
        q = q.filter(AdaptiveEvent.user_id.in_(user_ids))
    out: dict[str, list[dict]] = {}
    for e in q:
        out.setdefault(e.user_id, []).append(as_dict(e))
    return out


def _write(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
                        for k, v in r.items()})


def check(db) -> tuple[int, int, int, list[str]]:
    """(students replayed exactly, with problems, with moves of another version, sample problems)."""
    ok = bad = other = 0
    sample: list[str] = []
    rows = {r.user_id: r for r in db.query(AdaptivePractice)}
    for uid, events in events_by_user(db).items():
        state, problems = research.replay(events)
        foreign = [p for p in problems if "logged under" in p or "no state to start" in p]
        real = [p for p in problems if p not in foreign]
        row = rows.get(uid)
        if not real and not foreign and row is not None and ac.normalize(row.state) != state:
            real.append("the replayed last state is not the stored state")
        if real:
            bad += 1
            sample += [f"{pid(uid)}: {p}" for p in real[:3]]
        elif foreign:
            other += 1
        else:
            ok += 1
    return ok, bad, other, sample


def status(db) -> None:
    rows = db.query(AdaptivePractice).all()
    answered = Counter("agreed" if r.consented else "declined" if r.consented is False else "not asked"
                       for r in rows)
    withdrawn = sum(1 for r in rows if r.withdrawn_at)
    print(f"lab: {'open' if settings.adaptive_lab_enabled else 'closed'}; pilot: "
          f"{'on' if settings.adaptive_lab_pilot else 'off'}; teaching: {settings.adaptive_lab_teach}")
    print(f"consent form: {research.consent_version()}"
          f"{' (DRAFT: replace with the approved text)' if research.consent_doc().get('draft') else ''}")
    print(f"students with a lab state: {len(rows)}  " + ", ".join(f"{k} {v}" for k, v in sorted(answered.items()))
          + f", withdrawn {withdrawn}")
    per_version = Counter((e.policy, e.bank) for e in db.query(AdaptiveEvent.policy, AdaptiveEvent.bank))
    for (policy, bank), n in sorted(per_version.items(), key=lambda x: str(x)):
        print(f"  moves under {policy} / bank {bank}: {n}")
    done = db.query(AdaptiveEvent.user_id).filter(AdaptiveEvent.shown["screen"].as_string() == "done").distinct().count()
    print(f"students who reached the end page: {done}")
    problem = research.frozen_problem()
    print("frozen: " + ("this code is the frozen version " + research.frozen()["policy"] if not problem else problem))


def export(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    db = SessionLocal()
    try:
        rows = [r for r in db.query(AdaptivePractice) if r.consented and not r.withdrawn_at]
        consent = {r.user_id: r for r in rows}
        logs = events_by_user(db, list(consent))
        students, moves, practice, tests, episodes = [], [], [], [], []
        for uid, events in logs.items():
            p = pid(uid)
            _, problems = research.replay(events)
            tables = research.reconstruct(events)
            for t in ("practice", "tests", "episodes"):
                for r in tables[t]:
                    {"practice": practice, "tests": tests, "episodes": episodes}[t].append({"pid": p, **r})
            for i, e in enumerate(events):
                dec, shown = e.get("decision") or {}, e.get("shown") or {}
                moves.append({"pid": p, "seq": i + 1, "created_at": e["created_at"], "revision": e["revision"],
                              "policy": e["policy"], "bank": e["bank"], "teach": dec.get("teach"),
                              "screen": e["screen"], "action": e["action"], "purpose": e["purpose"],
                              "task": e["task"], "skill": e["skill"], "choice": e["choice"], "outcome": e["outcome"],
                              "act": dec.get("act"), "rule": dec.get("rule"), "basis": dec.get("basis"),
                              "shown_screen": shown.get("screen"), "shown_task": shown.get("task"),
                              "shown_say": shown.get("say"), "shown_hint": shown.get("hint"),
                              "view_ms": e["view_ms"], "trial": research._trial_of(e)})
            recs = [e for e in events if (e.get("decision") or {}).get("act") == "RECOMMEND"]
            last_rec = (recs[-1]["decision"] if recs else {}) or {}
            answers = (last_rec.get("basis") or {}).get("answers") or {}
            scen = [r for r in tables["practice"] if r["task"] == ac.SCENARIO and r["how"]]
            first_transfer = next((r for r in tables["tests"] if r["task"] == ac.TRANSFER), None)
            recheck = next((r for r in tables["tests"] if r["task"] == ac.RECHECK), None)
            students.append({
                "pid": p, "consent_version": consent[uid].consent_version, "consent_at": consent[uid].consent_at,
                "policies": " ".join(sorted({e["policy"] for e in events})),
                "first_move_at": events[0]["created_at"], "last_move_at": events[-1]["created_at"],
                "moves": len(events), "minutes_on_pages": round(sum(e["view_ms"] or 0 for e in events) / 60000, 1),
                "route": (last_rec.get("basis") or {}).get("route"),
                "entry_stopped": last_rec.get("rule") == "entry.stopped",
                **{f"entry_{k}": answers.get(k) for k in ac.ENTRY_TASKS},
                "scenario_how": scen[0]["how"] if scen else None,
                "episodes": sum(1 for r in tables["episodes"]),
                "transfer_first_try": first_transfer["outcome"] if first_transfer else None,
                "transfer_recheck": recheck["outcome"] if recheck else None,
                "reached_end": any((e.get("shown") or {}).get("screen") == "done" for e in events),
                "replayed_exactly": not problems,
            })
        _write(out / "students.csv", students, list(students[0]) if students else ["pid"])
        _write(out / "moves.csv", moves, ["pid", "seq", "created_at", "revision", "policy", "bank", "teach", "screen",
                                          "action", "purpose", "task", "skill", "choice", "outcome", "act", "rule",
                                          "basis", "shown_screen", "shown_task", "shown_say", "shown_hint",
                                          "view_ms", "trial"])
        _write(out / "practice.csv", practice, ["pid", "seq", "trial", "task", "skill", "chosen", "attempt",
                                                "first_try", "outcome", "how", "saw_example", "helped_before",
                                                "teach"])
        _write(out / "tests.csv", tests, ["pid", "seq", "trial", "task", "attempt", "first_try", "outcome",
                                          "after_example", "hints_shown", "teach"])
        _write(out / "episodes.csv", episodes, ["pid", "trial", "teach", "trigger", "errors", "questions",
                                                "hypothesis", "steps", "demos", "demo_ms", "declined", "asked_help",
                                                "how", "corrected", "later_transfer_first_try", "first_seq",
                                                "last_seq"])
        _write(out / "rules.csv", [{"rule": k, "meaning": v} for k, v in ac.RULES.items()], ["rule", "meaning"])
        _write(out / "versions.csv", research.frozen_versions(), ["policy", "bank", "trace", "frozen_at"])
        (out / "README.txt").write_text(README, encoding="utf-8")
        print(f"exported {len(students)} students (agreed to the lab's consent, not withdrawn) to {out}")
        for f in sorted(out.glob("*.csv")):
            print(f"  {f.name}: {sum(1 for _ in f.open(encoding='utf-8')) - 1} rows")
        return 0
    finally:
        db.close()


README = """Starting-point lab pilot export (lab_tool.py export). One pseudonym per student: pid
(a keyed hash of the account id; not the classroom study's pid). Only students who
agreed to the lab's consent form and did not withdraw. The lab has no free text.

What the lab is: a few diagram tasks that suggest a first exercise, a short plan to one
shared exercise (append 69 to 16 -> 41 -> 65: the blank `___ = newNode;`), where a wrong
answer gets at most two questions about what the code does, a one-step demo and a change
on the diagram, then a new problem with no hints (cut the tail link of another list).

students.csv   one row per student
  route                   the first exercise suggested (the routing table's result)
  entry_stopped           the student stopped the entry tasks early (route = basic)
  entry_<task>            correct | wrong | unsure on each entry task they were given
  scenario_how            how the shared exercise was finished: independent (first try, no
                          help) | corrected (own retry) | assisted (any demo, example or
                          diagram step) | empty = not finished
  transfer_first_try      the new problem, first try, no hints: correct | wrong
  transfer_recheck        after missing it: an example, then a second new list
  minutes_on_pages        sum of view_ms (client clock)
  replayed_exactly        the log rebuilds every step with the frozen code (lab_tool.py check)

moves.csv      every accepted move, in order (seq). Nothing else is logged.
  purpose        entry (placement) | practice | probe (a prediction question: never a
                 mistake) | aside (a step on the side of a teaching episode) | transfer
                 (no hints, no help: the test of independence) | support (asked for or
                 turned down help, an example) | navigate
  act, rule      what the controller did and the rule that fired (rules.csv); basis = the
                 inputs the rule read, as they were then (would = what shadow mode would
                 have done)
  shown_*        what the page was sent after the move (screen, task, the controller's
                 line by key, whether a hint was on it)
  view_ms        how long the page this move was made on was open (client clock): read
                 a demo's time on the NEXT move
  teach          on | shadow (ADAPTIVE_LAB_TEACH when the move was made)
  policy, bank   the frozen versions (versions.csv)

practice.csv   every exercise attempt (purpose practice). helped_before = a demo, an
               example or a diagram step came before this attempt.
tests.csv      every transfer attempt (purpose transfer). Never mixed with practice.
episodes.csv   one row per teaching episode on the shared exercise: the trigger (the
               wrong pick), the questions and answers (Q1/Q2 use d for the new node), the
               hypothesis (create | move | head | slip), every step as act:rule, the
               demos shown and the ms on each, declined / asked for help, how it ended
               (how, corrected) and the first transfer attempt after it.
rules.csv      every rule, in plain words.
versions.csv   every frozen version of the lab (policy, a hash of the tasks, a hash of
               the rules' behaviour).
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze", help="record the current tasks and rules as a frozen version")
    sub.add_parser("status", help="consent answers, students, moves per version, the frozen check")
    sub.add_parser("check", help="replay every student's log through this code")
    w = sub.add_parser("withdraw", help="exclude a student from every later export")
    w.add_argument("email")
    e = sub.add_parser("export", help="CSV files for the consented students")
    e.add_argument("out")
    args = ap.parse_args()
    if args.cmd == "freeze":
        changed, message = research.freeze()
        print(message)
        return 0 if changed or message.startswith("already") else 1
    if args.cmd == "export":
        return export(Path(args.out))
    db = SessionLocal()
    try:
        if args.cmd == "status":
            status(db)
            return 0
        if args.cmd == "check":
            ok, bad, other, sample = check(db)
            print(f"replayed exactly: {ok}; with differences: {bad}; with moves of another version: {other}")
            for line in sample[:20]:
                print("  " + line)
            return 1 if bad else 0
        user = db.query(User).filter(User.email == args.email).first()
        row = user and db.get(AdaptivePractice, user.id)
        if not row:
            print("no lab record for that account")
            return 1
        row.withdrawn_at = datetime.utcnow()
        db.commit()
        print("withdrawn: excluded from lab exports from now on")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

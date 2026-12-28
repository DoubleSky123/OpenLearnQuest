"""Try the TA6.6 path by hand: four made-up learners, Group A and Group B, on this computer only.

    cd backend
    ../venv/Scripts/python.exe ta66_demo.py start                  both groups, until Ctrl+C
    ../venv/Scripts/python.exe ta66_demo.py start --group A        one group
    ../venv/Scripts/python.exe ta66_demo.py start --stand-in       Group B's Mira with fixed words in place of a model
    ../venv/Scripts/python.exe ta66_demo.py clicks                 what to click for each learner (needs no server)
    ../venv/Scripts/python.exe ta66_demo.py reset --group A --learner 2     one learner starts over
    ../venv/Scripts/python.exe ta66_demo.py reset                  every learner of both groups
    ../venv/Scripts/python.exe ta66_demo.py remove                 stop first: deletes the two demo databases

The guide is docs/tutor-agent/TA6.6-demo.md.

- Nothing of yours is changed. The switches are given to the servers this starts and to nothing
  else: backend/.env, your own database and its accounts are never written. Stopping is all there
  is to restore.
- Each group has a database of its own (openlearnquest_demo_a, openlearnquest_demo_b) on the
  PostgreSQL of DATABASE_URL, which has to be on this computer. `reset` and `remove` work on
  those two names only, and `reset` on the four made-up accounts.
- No model is ever called. The servers get no API key, every model client is replaced by one
  that refuses, and the address of the provider is a closed port on this computer. There is no
  option to change that here: a real model is a separate, paid step that is approved by itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.request
from types import SimpleNamespace

HERE = pathlib.Path(__file__).resolve().parent
FRONTEND = HERE.parent / "frontend"
GROUPS = {
    "A": {"db": "openlearnquest_demo_a", "policy": "rule", "api": 8041, "page": 5181},
    "B": {"db": "openlearnquest_demo_b", "policy": "agent_memory", "api": 8042, "page": 5182},
}
PASSWORD = "demo-learner"
# number -> (name, who, what they do at a question when it is not right; None: they skip the questions)
LEARNERS = {
    1: ("beginner", "Beginner, weak on pointers", {"D1": "wrong", "D1a": "wrong"}),
    2: ("intermediate", "Intermediate, D2 and D2a disagree", {"D2": "wrong"}),
    3: ("advanced", "Advanced, everything right", {}),
    4: ("direct", "Skips the questions, opens Unit 5", None),
}


def email(n: int) -> str:
    return f"{LEARNERS[n][0]}@demo.example.com"


# ── the settings of a demo server, for its own process only ────────────────────

def demo_env(group: str, stand_in: bool = False) -> dict:
    """The environment of everything that touches a demo database."""
    from sqlalchemy.engine import make_url

    from app.config import settings
    url = make_url(settings.database_url)
    if url.host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit(f"DATABASE_URL points at {url.host!r}. The demo runs only with a PostgreSQL on this computer.")
    g = GROUPS[group]
    return dict(
        os.environ, DATABASE_URL=url.set(database=g["db"]).render_as_string(hide_password=False),
        SECRET_KEY=hashlib.sha256(f"ta66-demo:{group}:{settings.secret_key}".encode()).hexdigest(),
        FRONTEND_ORIGIN=f"http://localhost:{g['page']}", TUTOR_AGENT_MODE="on", TUTOR_AGENT_POLICY=g["policy"],
        TUTOR_AGENT_PLACEMENT="first", TUTOR_AGENT_MAP="open", TUTOR_AGENT_PATH="on",
        TUTOR_AGENT_MODEL="on" if stand_in and group == "B" else "off",
        TUTOR_AGENT_MEMORY_SUMMARY="off", STUDY_ENABLED="false", ADAPTIVE_LAB_PILOT="false", ADAPTIVE_LAB_ENABLED="false",
        NPC_ENABLED="false", MISCONCEPTION_MODE="off", QUESTION_SOURCE="authored", UNLOCK_ALL_UNITS_FOR="", DEBUG="false",
        ANTHROPIC_API_KEY="demo-no-model", ANTHROPIC_BASE_URL="http://127.0.0.1:9", PYTHONIOENCODING="utf-8")


def inside(group: str, *args: str, stand_in: bool = False, **popen) -> subprocess.Popen:
    """This file again, in a process that has only the demo's settings."""
    return subprocess.Popen([sys.executable, str(HERE / "ta66_demo.py"), "_inside", group, *args], cwd=HERE,
                            env=demo_env(group, stand_in), **popen)


def _in_the_demo(group: str) -> None:
    """Refuses to go on unless this process really is on the demo's database."""
    from sqlalchemy.engine import make_url

    from app.config import settings
    url = make_url(settings.database_url)
    if url.database != GROUPS[group]["db"] or url.host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("Not the demo database: nothing was done.")


# ── the databases ──────────────────────────────────────────────────────────────

def _server():
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    demo_env("A")                                     # a PostgreSQL elsewhere is refused
    from app.config import settings
    return create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")


def _exists(c, name: str) -> bool:
    from sqlalchemy import text
    return bool(c.execute(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": name}).scalar())


def ready(group: str) -> None:
    """The group's database, up to date, with its four learners."""
    from sqlalchemy import text
    name = GROUPS[group]["db"]
    with _server().connect() as c:
        if not _exists(c, name):
            c.execute(text(f'CREATE DATABASE "{name}"'))
    alembic = pathlib.Path(sys.executable).with_name("alembic.exe" if os.name == "nt" else "alembic")
    up = subprocess.run([str(alembic), "upgrade", "head"], cwd=HERE, env=demo_env(group), capture_output=True, text=True)
    if up.returncode:
        raise SystemExit(f"The demo database could not be prepared:\n{up.stderr[-1500:]}")
    if inside(group, "learners").wait():
        raise SystemExit("The demo learners could not be made.")


def _learners(group: str) -> None:
    _in_the_demo(group)
    from app.database import SessionLocal
    from app.models import User
    from app.services.auth import create_user
    with SessionLocal() as db:
        for n, (name, _, _) in LEARNERS.items():
            user = db.query(User).filter(User.email == email(n)).one_or_none() or create_user(db, email(n), f"demo_{name}", PASSWORD)
            user.onboarding_singly_done = True        # the app's own first welcome is not part of this
        db.commit()


def _reset(group: str, numbers: list[int]) -> None:
    _in_the_demo(group)
    from app.database import SessionLocal
    from app.models import User
    from clear_user_data import clear
    with SessionLocal() as db:
        for n in numbers:
            user = db.query(User).filter(User.email == email(n)).one_or_none()
            if user is not None:
                clear(db, user.id)
                print(f"  Group {group}: {email(n)} starts over")


def reset(groups: list[str], numbers: list[int]) -> None:
    with _server().connect() as c:
        there = [g for g in groups if _exists(c, GROUPS[g]["db"])]
    for g in there:
        if inside(g, "reset", ",".join(map(str, numbers))).wait():
            raise SystemExit(1)
    print("Reload the page of a learner who was reset." if there else "There is no demo database yet.")


def remove() -> None:
    from sqlalchemy import text
    if running := [g for g in GROUPS if _up(f"http://127.0.0.1:{GROUPS[g]['api']}/health")]:
        raise SystemExit(f"Group {' and '.join(running)} is still running. Stop it first (Ctrl+C in its window).")
    with _server().connect() as c:
        for g in GROUPS.values():
            c.execute(text(f'DROP DATABASE IF EXISTS "{g["db"]}"'))
            print(f"  deleted {g['db']}")


# ── the servers ────────────────────────────────────────────────────────────────

class _NoModel:
    """Stands where a model client would: every call is refused and named in the window."""

    def __init__(self, purpose: str, stand_in: bool = False):
        self.purpose, self.stand_in = purpose, stand_in
        self.messages = SimpleNamespace(create=self._call, stream=self._refuse)

    def with_options(self, **_):
        return self

    def _refuse(self, **_):
        print(f"  a model call was refused ({self.purpose})", flush=True)
        raise RuntimeError("The demo calls no model.")

    def _call(self, **kw):
        if not self.stand_in:
            self._refuse()
        from app.services.teaching import lesson_teacher, sandbox
        asked = json.loads(kw["messages"][0]["content"])
        if "allowed_decisions" in asked:              # what comes next: its message names no contract
            out = sandbox.next_choice(asked)
        else:
            out = (lesson_teacher if asked.get("contract") == lesson_teacher.CONTRACT else sandbox).stand_in(asked)
        time.sleep(0.6)                               # long enough to see "Mira is thinking"
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(out))],
                               usage=SimpleNamespace(input_tokens=0, output_tokens=0))


def _serve(group: str) -> None:
    _in_the_demo(group)
    from app.config import settings
    from app.services import anthropic_client
    stand_in = settings.tutor_agent_model == "on"
    # before the app is loaded: some modules make their client while they load
    anthropic_client.get_client = lambda purpose="interactive": _NoModel(purpose, stand_in and purpose in ("planner", "lesson"))
    import uvicorn

    import main as entry

    def with_the_window():                            # ends with the window that started it, however that closes
        sys.stdin.read()
        os._exit(0)
    threading.Thread(target=with_the_window, daemon=True).start()
    uvicorn.run(entry.app, host="127.0.0.1", port=GROUPS[group]["api"], log_level="warning")


def _up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def start(groups: list[str], stand_in: bool) -> None:
    vite = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.exists():
        raise SystemExit("The page's packages are missing. Run `npm install` in frontend/ first.")
    for g in groups:
        for port, path in ((GROUPS[g]["api"], "/health"), (GROUPS[g]["page"], "/")):
            if _up(f"http://localhost:{port}{path}"):
                raise SystemExit(f"Port {port} is in use: a demo is running already, or another program. Nothing was started.")
    for g in groups:
        print(f"Group {g}: preparing {GROUPS[g]['db']} ...", flush=True)
        ready(g)
    # each server ends when its input does, so none is left behind when this window is closed
    children = []
    try:
        for g in groups:
            children.append(inside(g, "serve", stand_in=stand_in, stdin=subprocess.PIPE))
            children.append(subprocess.Popen(
                ["node", str(vite), "--port", str(GROUPS[g]["page"]), "--strictPort"], cwd=FRONTEND, stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, env=dict({k: v for k, v in os.environ.items() if k != "CI"},
                                                    VITE_API_URL=f"http://127.0.0.1:{GROUPS[g]['api']}",
                                                    VITE_CACHE_DIR=f"node_modules/.vite_demo_{g.lower()}")))
        wanted = [u for g in groups for u in (f"http://127.0.0.1:{GROUPS[g]['api']}/health", f"http://localhost:{GROUPS[g]['page']}/")]
        for _ in range(120):
            if all(map(_up, wanted)):
                break
            if any(c.poll() is not None for c in children):
                raise SystemExit("A server stopped while starting. Its message is above.")
            time.sleep(0.5)
        else:
            raise SystemExit("The servers did not come up within a minute.")
        for g in groups:
            how = ("rules, no model" if g == "A" else "Mira's planner with fixed words, no model" if stand_in
                   else "the model is off: the rules step in for Mira's planner")
            print(f"\n  Group {g}  http://localhost:{GROUPS[g]['page']}   ({how})")
        print("\n  Learners (the same four in each group), password " + PASSWORD)
        for n, (_, who, _) in LEARNERS.items():
            print(f"    {n}  {email(n):36} {who}")
        print("\n  What to click: ta66_demo.py clicks\n  Stop: Ctrl+C\n", flush=True)
        while all(c.poll() is None for c in children):
            time.sleep(1)
        print("A server stopped, so the demo ends.")
    except KeyboardInterrupt:
        print("Stopped. Your own settings and database were not touched.")
    finally:
        for c in children:
            c.terminate()


# ── what to click ──────────────────────────────────────────────────────────────

def way_through(does: dict) -> tuple[list[dict], list[dict]]:
    """A learner's questions in order with what to click, from the bank and the rules themselves,
    and the answers those clicks make."""
    from app.services.adaptive_lessons import TASKS
    from app.services.teaching import placement_bank, placement_report
    from app.services.teaching import placement_engine as engine
    rules, bank, log, out = engine.load(), placement_bank.items(), [], []
    while not isinstance(move := engine.next_move(rules, bank, log), engine.Exit):
        short, how = move.item.split(":")[1], does.get(move.item.split(":")[1], "right")
        if placement_bank.is_own(move.item):
            wrong = next(label for _, label, o in placement_bank._own_choices(bank[move.item]) if not o.get("right") and o.get("error"))
        else:
            task = TASKS[short]
            wrong = next(c["label"] for c in task.choices() if c["id"] not in (task.answer, "unsure"))
        out.append({"key": short, "title": placement_report.question_title(bank, move.item), "how": how,
                    "click": placement_report._right_answer(bank, placement_bank.VERSION, move.item) if how == "right" else str(wrong)})
        log.append({"step": move.step, "item": move.item, "outcome": "correct" if how == "right" else "wrong",
                    "assisted": False, "seen_before": False, "withdrawn": False})
    return out, log


THEN = {
    1: ["Press “View my learning plan”, then “Practise it” in Mira's card. A short question about one arrow opens.",
        "Answer it wrong once, then right. Mira offers the next short question, and “Go on with the unit instead”.",
        "Do two more. Then the unit's code begins. Choose one wrong answer, finish the question, and read what comes next."],
    2: ["Open Unit 2, whatever Mira suggests. Choose one wrong answer in the first question, then put it right.",
        "Her next step is one question without hints about the same idea, in another form. Get it right.",
        "The unit goes on. On the map, no operation of Unit 2 is marked as checked: one right answer is not enough for that."],
    3: ["Press “View my learning plan”. Mira suggests a question without hints, not a lesson from the start. Do it.",
        "Her reasons are only what you showed. “Start Unit 5 instead” and any other unit work just as well."],
    4: ["Ask for one hint, finish the question, turn down a new question type if one is offered, and press Pause.",
        "Go back to the map and press “Continue Unit 5”. What was still open is still open: a new question without hints."],
}


def clicks() -> None:
    for n, (_, who, does) in LEARNERS.items():
        print(f"\n{n}. {who}  ({email(n)})")
        if does is None:
            print("   On the map, scroll to Unit 5 and press Start. Do not open the questions.")
        else:
            print("   Press “Find my starting point”, then:")
            for i, q in enumerate(way_through(does)[0], 1):
                print(f"   {i}. {q['key']:4} {q['title']:32} click: {q['click']}{'' if q['how'] == 'right' else '   (wrong on purpose)'}")
        print("   Then:")
        for line in THEN[n]:
            print(f"   - {line}")


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "_inside":
        group, what, *rest = sys.argv[2:]
        {"learners": _learners, "serve": _serve, "reset": lambda g: _reset(g, [int(n) for n in rest[0].split(",")])}[what](group)
        return
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    sub = p.add_subparsers(dest="what", required=True)
    s = sub.add_parser("start")
    s.add_argument("--group", choices=("A", "B", "both"), default="both")
    s.add_argument("--stand-in", action="store_true", help="Group B: fixed words where the model would speak")
    r = sub.add_parser("reset")
    r.add_argument("--group", choices=("A", "B", "both"), default="both")
    r.add_argument("--learner", type=int, choices=tuple(LEARNERS), help="1 to 4 (all four when left out)")
    sub.add_parser("clicks")
    sub.add_parser("remove")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    groups = list(GROUPS) if getattr(a, "group", "both") == "both" else [a.group]
    if a.what == "start":
        start(groups, a.stand_in)
    elif a.what == "reset":
        reset(groups, [a.learner] if a.learner else list(LEARNERS))
    elif a.what == "clicks":
        clicks()
    else:
        remove()


if __name__ == "__main__":
    main()

"""
Tutor Agent load test (TA6; lessons since TA6.5 phase E): a class of 30 at once.

Answers before a class: with every student in an agent-mode plan at the same time,
does one backend process keep grading fast, does every decision arrive (from the
model or, when the model fails, from the rule), and does the record stay exact?
The model is a fake with a real model's latency and failures (slow, rate limited,
down), so this costs nothing and measures OUR side. Phases switch the fake's
health during the run, so it also shows the fallback and the recovery.

Runs against a throwaway Postgres database (openlearnquest_teachingload on the
server in DATABASE_URL, dropped and rebuilt each run), never the dev database.
From backend/:

    d:/openLearnquest/venv/Scripts/python.exe teaching_load_test.py
        [--students 30] [--phases healthy:45,outage:45,healthy:60] [--policy agent_memory]
        [--pace stress|class] [--mode lesson|practice] [--placement on|off] [--path off|on]

Mode: lesson (default) = what a student does today: the Stress-Free unit card opens
the unit 1 lesson (intent "lesson", Insert at Head's unit): the warm-up first
(--placement on, the default for a first lesson), then the game's questions, each
of which writes the game's record (attempt, mastery, mistakes) once when it closes;
after a summary the card opens the next lesson. --policy rule = Group A (the test
fails if any model call is made); agent_memory = Group B (the model words Mira's
help after a wrong answer, a "Show me a hint" or a typed question; when it fails,
Group A's move runs). practice = the TA5 practice plans this test drove before.

--path on = Mira's next steps (TA6.6 phases E to G): every student first finds a starting
point, then goes from the learning map into units (her suggestion, the card's choices or a
unit of their own), and from a result to what she suggests or the other way on. Group B's
planner then also chooses what comes next (contract v3).

Pace: stress (default) = a move every 0.5-2.5 s, far faster than a class, to find
the limits; class = 4-15 s to answer, 2-6 s to read anything else, for the
fallback rate a real class would see.

Phases (name:seconds, in order):
  healthy       replies in 0.8-2.5 s
  slow          2-7 s, so some pass the planner's 4 s budget (a timeout)
  rate_limited  half the calls are 429
  outage        every call fails: the circuit breaker opens, the rule decides
  mixed         mostly healthy, some 429s, some failures

Every student: opens (or resumes) its plan or lesson, confirms what is on screen, answers
(right 65% of the time, read from the server's private grading as a test may),
takes or declines offered help, sometimes asks for help or pauses, sends some
moves twice (the same request id: once right after, once from two threads at
the same instant) and sometimes leaves while Mira is choosing and comes back a
few seconds later. A finished plan is followed by a new one until the run ends.
In a lesson a student also asks typed questions, opens the animation, takes the
final hint when offered, advances or stays on an unlock, and sometimes keeps
working while Mira is choosing (the move makes her decision stale).
The page's own behaviour is copied: re-read every retry_after_ms while a decision
is pending, reopen the plan after 7 s (a lesson question: after pending.wait_ms + 1 s,
as runState.recoverAfterMs does; the rule then decides).

Checks (exit code 0 = all pass):
  grading p95 <= 0.5 s      answers that came back at once (200)
  decision p95 <= 5 s       a 202 until the screen with what comes next (model or rule);
                            in a lesson <= the lesson budget + 2 s (Mira writes her line)
  no server errors          no 5xx and no 4xx other than a 409 for an old page
  resends                   every resend got the first answer back, unchanged
  record                    per student: facts numbered 1..n without a gap, the profile
                            at the last fact, the stored student model, episodes and
                            judgements equal a full replay of the facts
  nothing left waiting      after everyone comes back at the end, no decision is
                            still requested or calling
  recovery                  after an outage, the model decides again in a later
                            healthy phase (only when the phases contain one)
  provider calls            every call the fake model answered belongs to one decision,
                            none twice; Group A (--policy rule) makes none at all
  isolation                 no fact, item, decision or game attempt is filed under
                            another student's plan
  game record (lessons)     every closed lesson question has exactly one attempt in its
                            lesson's game session, and each student's mastery counts
                            one update per attempt (no repeated credit)

Latency here is SIMULATED (the fake model sleeps); it measures our side, never the
provider. Token counts are the fake's, estimated from the text length: a projection,
not a measurement (teaching_tool.py cost keeps fake calls apart from billed ones).
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime
from types import SimpleNamespace

import anthropic
import httpx
import uvicorn
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import app.database as database
from app.config import settings
from app.main import app
from app.models import Base, User
from app.models.game_session import GameSession
from app.models.mastery import Mastery
from app.models.question_attempt import QuestionAttempt
from app.models.teaching import LearnerProfile, TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
from app.services import auth
from app.services.teaching import assessment, course, decisions, lesson_teacher, memory, planner, sandbox, teacher_path
from app.services.teaching import projection as proj

DB_NAME = "openlearnquest_teachingload"
THRESHOLDS = {"grading_p95": 0.5, "decision_p95": 5.0, "decision_p95_lesson": planner.LESSON_BUDGET_S + 2.0,
              "probe_p95": 1.0}
P_RIGHT = 0.65
PAGE_REOPEN_S = 7.0          # useTeachingRun: after 7 s of waiting the page reopens the plan
PAGE_STOP_S = 30.0           # ... and stops polling after 30 s
LESSON_OPERATION = "insertAtHead"      # the unit 1 card's operation
QUESTIONS = ("why is my answer wrong?", "what does this line do?", "how do I start?",
             "what does head point to here?", "I don't understand this step")


def reopen_after(pending: dict | None) -> float:
    """runState.recoverAfterMs: 7 s, or a lesson question's wait_ms + 1 s (at most
    5 s before the page stops polling)."""
    wait = (pending or {}).get("wait_ms")
    if not isinstance(wait, (int, float)):
        return PAGE_REOPEN_S
    return min(max(PAGE_REOPEN_S, wait / 1000 + 1), PAGE_STOP_S - 5)
PHASES = ("healthy", "slow", "rate_limited", "outage", "mixed")


# ── the fake model ─────────────────────────────────────────────────────────────

class FakePlanner:
    """messages.create like the SDK's: sleeps, then answers with the stand-in
    planner's proposal (checked by the real guards) or raises a real SDK error."""

    def __init__(self):
        self.phase = "healthy"
        self.lock = threading.Lock()
        self.calls: Counter = Counter()
        self.kinds: Counter = Counter()
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        phase = self.phase
        content = kw["messages"][0]["content"]
        shown = json.loads(content)
        lesson = shown.get("contract") == lesson_teacher.CONTRACT
        with self.lock:
            self.calls[phase] += 1
            self.kinds["lesson question" if lesson else "what comes next" if "allowed_decisions" in shown
                       else str(shown.get("kind"))] += 1
        timeout = float(kw.get("timeout") or planner.BUDGET_S)
        req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        roll = random.random()
        if phase == "outage" or (phase == "mixed" and roll < 0.1):
            time.sleep(random.uniform(0.05, 0.6))
            raise anthropic.APIConnectionError(request=req)
        if (phase == "rate_limited" and roll < 0.5) or (phase == "mixed" and roll < 0.2):
            time.sleep(random.uniform(0.05, 0.3))
            raise anthropic.RateLimitError("rate limited", response=httpx.Response(429, request=req), body=None)
        lo, hi = (2.0, 7.0) if phase == "slow" else (0.8, 2.5)
        latency = random.uniform(lo, hi)
        if latency > timeout:
            time.sleep(timeout)
            raise anthropic.APITimeoutError(request=req)
        time.sleep(latency)
        out = (lesson_teacher.stand_in(shown) if lesson else sandbox.next_choice(shown) if "allowed_decisions" in shown
               else sandbox.stand_in(shown))
        reply = json.dumps(out)
        # made-up counts, estimated from the text (~3.5 characters a token, plus a guess
        # for low-effort thinking): a projection for the cost report, never a measurement
        tokens_in = round((len(kw.get("system") or "") + len(content)) / 3.5)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=reply)],
                               usage=SimpleNamespace(input_tokens=tokens_in, output_tokens=round(len(reply) / 3.5) + 150))


# ── throwaway database ─────────────────────────────────────────────────────────

def _prepare_db() -> str:
    base = make_url(settings.database_url)
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {DB_NAME} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {DB_NAME}"))
    admin.dispose()
    url = base.set(database=DB_NAME)
    engine = create_engine(url)                  # the same settings as app/database.py
    Base.metadata.create_all(engine)
    database.engine = engine
    database.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return url.render_as_string(hide_password=True)


def _make_students(n: int) -> list[tuple[str, str]]:
    db = database.SessionLocal()
    out = []
    for i in range(n):
        tag = uuid.uuid4().hex[:6]
        u = User(email=f"teachload{i}-{tag}@example.com", username=f"teachload{i}-{tag}", password_hash="x")
        db.add(u)
        db.commit()
        out.append((u.id, auth.create_access_token(u.id)))
    db.close()
    return out


# ── what the class did ─────────────────────────────────────────────────────────

class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.samples: dict[str, list[float]] = defaultdict(list)
        self.counts: Counter = Counter()
        self.errors: list[str] = []

    def add(self, key, value):
        with self.lock:
            self.samples[key].append(value)

    def count(self, key, n=1):
        with self.lock:
            self.counts[key] += n

    def error(self, msg):
        with self.lock:
            self.errors.append(msg)


REPLAY_FIELDS = ("replayed", "current_revision")     # what a replayed answer adds to the stored one


def _json(r: httpx.Response):
    try:
        out = r.json()
    except ValueError:
        return r.text
    return {k: v for k, v in out.items() if k not in REPLAY_FIELDS} if isinstance(out, dict) else out


def _rid() -> str:
    return uuid.uuid4().hex[:24]


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else float("nan")


PACES = {"stress": {"task": (0.5, 2.5), "other": (0.5, 2.5)},
         "class": {"task": (4.0, 15.0), "other": (2.0, 6.0)}}


class Student:
    def __init__(self, base: str, user_id: str, token: str, stop: dict, stats: Stats, seed: int,
                 pace: str = "stress", mode: str = "lesson", phase=lambda: "", path: bool = False):
        self.pace = PACES[pace]
        self.mode, self.phase, self.path, self.placed = mode, phase, path, False
        self.user_id = user_id
        self.http = httpx.Client(base_url=base, timeout=60, headers={"Authorization": f"Bearer {token}"})
        self.stop, self.stats = stop, stats
        self.rng = random.Random(seed)
        self.view: dict = {}
        self.confirmed: set[str] = set()

    # one request, timed; a 409 (an old page) is the page's normal re-read, anything
    # else >= 400 is an error of ours
    def call(self, key: str, method: str, path: str, body: dict | None = None) -> httpx.Response | None:
        t0 = time.monotonic()
        try:
            r = self.http.request(method, path, json=body)
        except httpx.HTTPError as e:
            self.stats.error(f"{key}: {type(e).__name__}")
            return None
        took = time.monotonic() - t0
        self.stats.add(key, took)
        if r.status_code == 409:
            self.stats.count("conflict_409")
        elif r.status_code >= 400:
            self.stats.error(f"{key} HTTP {r.status_code}: {r.text[:160]}")
        return r

    def open(self, restart: bool = False, key: str = "open") -> None:
        body = {"request_id": _rid(), "restart": restart}
        if self.mode == "lesson" and key == "open":      # the unit card; a resume is the page's plain open
            body.update(intent="lesson", focus={"operation": LESSON_OPERATION})
        r = self.call(key, "POST", "/api/teaching/runs", body)
        if r is not None and r.status_code < 400:
            self.view = r.json()

    # ── Mira's next steps: from the learning map ──
    def find_a_start(self) -> None:
        self.placed = True
        r = self.call("open", "POST", "/api/teaching/runs", {"request_id": _rid(), "intent": "placement"})
        if r is not None and r.status_code < 400:
            self.view = r.json()

    def from_the_map(self, step: dict | None = None) -> None:
        """Read the map (Group B's planner is asked when nobody was), then follow her suggestion,
        a card's choice or a unit of their own. `step`: a move that was already on the page."""
        r = self.call("map", "GET", "/api/teaching/me/path")
        if r is None or r.status_code >= 400:
            return
        page = r.json()
        if (page.get("next") or {}).get("ask"):
            self.stats.count("map_asked")
            self.call("map_ask", "POST", "/api/teaching/me/path/ask", {"request_id": _rid()})
        t0 = time.monotonic()
        while ((page.get("next") or {}).get("waiting") or (page.get("next") or {}).get("ask")) and time.monotonic() - t0 < 6:
            time.sleep(0.6)
            r = self.call("map", "GET", "/api/teaching/me/path")
            if r is None or r.status_code >= 400:
                return
            page = r.json()
        if step is None:
            hers = [m for m in page["mira"]["moves"] if m.get("choice") == "suggestion"]
            own = [m for u in page["units"] for m in [u["open"], *((u.get("choices") or {}).get("moves") or [])]]
            step = self.rng.choice(hers) if hers and self.rng.random() < 0.6 else self.rng.choice(own)
        body = {"request_id": _rid(), "intent": "lesson", "focus": {"operation": step["operation"]}, "receipt": page["receipt"],
                **{k: step[k] for k in ("choice", "card") if step.get(k)}}
        self.stats.count(f"map:{step.get('choice') or 'unit'}")
        r = self.call("open", "POST", "/api/teaching/runs", body)
        if r is not None and r.status_code == 409 and r.json().get("code") == "unfinished":
            send = r.json()["choices"]["go"]["send"]
            r = self.call("open", "POST", "/api/teaching/runs", {**body, "request_id": _rid(), **send})
        if r is not None and r.status_code < 400:
            self.view = r.json()

    def reread(self) -> None:
        r = self.call("get_run", "GET", f"/api/teaching/runs/{self.view['run_id']}")
        if r is not None and r.status_code < 400:
            self.view = r.json()

    # the page while Mira is choosing: re-read, give up after 7 s and reopen the plan,
    # or (sometimes) the student leaves and comes back later
    def wait_for_decision(self) -> None:
        t0 = time.monotonic()
        phase = self.phase()
        reopen = reopen_after(self.view.get("pending"))
        roll = self.rng.random()
        if roll < 0.15:
            self.stats.count("left_while_waiting")
            time.sleep(self.rng.uniform(3.0, 9.0))
            self.open(key="resume")
            self.stats.add("decision_wait_left", time.monotonic() - t0)
            return
        if self.mode == "lesson" and roll < 0.25 and "submit" in (self.view.get("actions") or []):
            # "You can keep working": a while later they answer anyway; a move makes
            # Mira's decision stale and the page shows the move's answer
            time.sleep(self.rng.uniform(0.5, 2.0))
            self.reread()
            if self.view.get("pending") and "submit" in (self.view.get("actions") or []):
                ans = self.answer()
                if ans is not None:
                    self.stats.count("moved_while_waiting")
                    self.send("submit", ans)
                    self.stats.add("decision_wait_moved", time.monotonic() - t0)
                    return
        while self.view.get("pending"):
            time.sleep(self.view["pending"].get("retry_after_ms", 600) / 1000)
            if time.monotonic() - t0 > reopen:
                self.stats.count("page_reopened")
                self.open(key="resume")
                break
            self.reread()
        took = time.monotonic() - t0
        self.stats.add("decision_wait", took)
        self.stats.add(f"decision_wait@{phase}", took)

    def confirm(self) -> None:
        v = self.view
        for m in v.get("milestones") or []:
            if m.get("event_id") and m["event_id"] not in self.confirmed:
                self.confirmed.add(m["event_id"])
                self.call("seen", "POST", f"/api/teaching/runs/{v['run_id']}/milestones/{m['event_id']}/seen",
                          {"request_id": _rid()})
        shown = (v.get("help") or {}).get("help_id") if v.get("screen") == "help" else \
            (v.get("task") or {}).get("instance_id") if v.get("screen") == "task" else None
        if shown and shown not in self.confirmed:
            self.confirmed.add(shown)
            self.call("shown", "POST", f"/api/teaching/runs/{v['run_id']}/shown",
                      {"request_id": _rid(), "shown_id": shown})

    def answer(self) -> dict | None:
        task = self.view.get("task") or {}
        db = database.SessionLocal()
        try:
            inst = db.get(TeachingInstance, task.get("instance_id") or "")
            run = db.get(TeachingRun, self.view["run_id"])
            if inst is None or run is None:
                return None
            return sandbox.answer_for(inst, (run.state or {}).get("progress"), right=self.rng.random() < P_RIGHT,
                                      alt=self.rng.random() < 0.3)
        except Exception as e:                                  # noqa: BLE001 - a test helper gap, not the server
            self.stats.count(f"no_answer:{type(e).__name__}")
            return None
        finally:
            db.close()

    def choose(self) -> tuple[str, dict | None]:
        v, rng = self.view, self.rng
        acts = v.get("actions") or []
        screen = v.get("screen")
        if screen == "welcome" and "help" in acts and rng.random() < 0.15:
            return "help", None                    # the warm-up's "See an example first"
        if screen == "welcome" and "skip" in acts and rng.random() < 0.08:
            return "skip", None                    # "Skip the warm-up"
        if "start" in acts:
            return "start", None
        if "advance" in acts:                      # an unlock: level up or stay
            return ("advance" if rng.random() < 0.7 else "stay"), None
        if screen == "task":
            if v.get("offer") and "accept" in acts:
                return ("accept" if rng.random() < 0.6 else "decline"), None
            if "reveal" in acts and rng.random() < 0.4:
                return "reveal", None                # the final hint, when offered
            if "animate" in acts and rng.random() < 0.04:
                return "animate", None
            if self.mode == "lesson" and "help" in acts and rng.random() < 0.05:
                return "ask", None                   # a typed question to Mira
            if "help" in acts and rng.random() < 0.07:
                return "help", None
            if "pause" in acts and rng.random() < 0.02:
                return "pause", None
            if "submit" in acts:
                ans = self.answer()
                if ans is not None:
                    return "submit", ans
            for a in ("continue", "decline", "skip", "next"):
                if a in acts:
                    return a, None
        if "explain" in acts and rng.random() < 0.3:
            return "explain", None
        if "instead" in acts and rng.random() < 0.25:
            return "instead", None                       # the other way on
        for a in ("continue", "next", "retry", "resume", "finish"):
            if a in acts:
                return a, None
        return "", None

    def send(self, action: str, answer: dict | None) -> None:
        v = self.view
        body = {"request_id": _rid(), "revision": v["revision"], "action": action}
        if (v.get("task") or {}).get("instance_id"):
            body["instance_id"] = v["task"]["instance_id"]
        if answer is not None:
            body["answer"] = answer
        path = f"/api/teaching/runs/{v['run_id']}/actions"
        twin: list = []
        tab = None
        if self.rng.random() < 0.05:              # the same move from two tabs at the same instant
            tab = threading.Thread(target=lambda: twin.append(self.http.post(path, json=body)))
            tab.start()
        t0 = time.monotonic()
        r = self.call("act", "POST", path, body)
        took = time.monotonic() - t0
        if tab is not None:
            tab.join()
        if r is None:
            return
        if r.status_code == 200:
            self.stats.add("act_200", took)
            if action == "submit":
                self.stats.add("grading", took)
        elif r.status_code == 202:
            self.stats.add("act_202", took)
            self.stats.count("pending_202")
        for other in twin:
            self._same(r, other, "twin")
        if r.status_code in (200, 202) and self.rng.random() < 0.15:   # a resend after a lost reply
            again = self.http.post(path, json=body)
            self._same(r, again, "resend")
        if r.status_code in (200, 202):
            self.view = r.json()
        elif r.status_code == 409:
            self.reread()

    def ask(self) -> None:
        v = self.view
        body = {"request_id": _rid(), "revision": v["revision"], "text": self.rng.choice(QUESTIONS)}
        if (v.get("task") or {}).get("instance_id"):
            body["instance_id"] = v["task"]["instance_id"]
        r = self.call("ask", "POST", f"/api/teaching/runs/{v['run_id']}/questions", body)
        if r is None:
            return
        if r.status_code == 200:
            self.view = r.json().get("view") or self.view
        elif r.status_code == 409:
            self.reread()

    def _same(self, first: httpx.Response, other: httpx.Response, kind: str) -> None:
        # the stored answer of a landed move comes back unchanged (as JSON: the database
        # keeps it with its keys in another order); two tabs at once may also see 409 for
        # the one that lost the race (the page then re-reads), never a second move
        if other.status_code == first.status_code and _json(other) == _json(first):
            self.stats.count(f"{kind}_same")
            if not (other.json() or {}).get("replayed") and not (first.json() or {}).get("replayed"):
                self.stats.error(f"{kind}: neither answer says it was replayed (two moves landed?)")
        elif kind == "twin" and 409 in (other.status_code, first.status_code):
            self.stats.count("twin_one_landed")
        else:
            a, b = _json(first), _json(other)
            keys = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)) if isinstance(a, dict) \
                and isinstance(b, dict) else "?"
            self.stats.error(f"{kind} differs: {first.status_code} vs {other.status_code}, fields {keys}")

    def _on_the_path(self) -> bool:
        """What only a learner on the path does: go to the map when a lesson or the questions are
        over (or, now and then, in the middle), read her advice, go on to the unit she names."""
        v = self.view
        advice = v.get("advice") or {}
        if advice.get("waiting") and self.rng.random() < 0.7:            # reads the page while she chooses
            t0 = time.monotonic()
            while (self.view.get("advice") or {}).get("waiting") and time.monotonic() - t0 < 6:
                time.sleep(0.6)
                self.reread()
            self.stats.add("advice_wait", time.monotonic() - t0)
            return True
        over = v.get("screen") in ("summary", "ended") or not v.get("actions")
        away = v.get("screen") == "result" and self.rng.random() < 0.08
        go = advice.get("go") or {}
        if go.get("do") == "unit" and self.rng.random() < 0.6:
            self.stats.count("went_to_the_next_unit")
            self.from_the_map({"operation": go["operation"], "choice": "move_on"})
        elif over or away:
            self.stats.count("plans_finished" if over else "left_a_lesson")
            self.from_the_map()
        else:
            return False
        self.read_welcome()
        return True

    def read_welcome(self) -> None:
        # a plan opens on its welcome page: a student reads it before pressing Start
        # (pressing at once leaves the first decision no time: the rule takes it)
        lo, hi = self.pace["other"]
        time.sleep(self.rng.uniform(lo, hi))

    def run(self) -> None:
        try:
            time.sleep(self.rng.uniform(0, 3))
            self.find_a_start() if self.path else self.open()
            self.read_welcome()
            while time.monotonic() < self.stop["at"] and self.view:
                if self.view.get("pending"):
                    self.wait_for_decision()
                    continue
                self.confirm()
                if self.path and self._on_the_path():
                    continue
                if self.view.get("screen") in ("summary", "ended") and not set(self.view.get("actions") or []) \
                        - {"finish"}:
                    if "finish" in (self.view.get("actions") or []):
                        self.send("finish", None)
                    self.stats.count("plans_finished")
                    self.open(restart=self.mode != "lesson")     # a lesson: the unit card again
                    self.read_welcome()
                    continue
                action, answer = self.choose()
                if not action:
                    self.stats.count(f"stuck_on:{self.view.get('screen')}")
                    self.open(key="resume")
                    time.sleep(1)
                    continue
                self.stats.count(f"move:{action}")
                if action == "ask":
                    self.ask()
                else:
                    self.send(action, answer)
                lo, hi = self.pace["task" if self.view.get("screen") == "task" else "other"]
                time.sleep(self.rng.uniform(lo, hi))             # thinking before the next move
        except Exception as e:                                  # noqa: BLE001 - reported, the run goes on
            self.stats.error(f"student crashed: {type(e).__name__}: {e}")


def _probe(base: str, token: str, stop: dict, stats: Stats) -> None:
    """A cheap request every half second: a starved thread or DB pool shows here."""
    with httpx.Client(base_url=base, timeout=60, headers={"Authorization": f"Bearer {token}"}) as http:
        while time.monotonic() < stop["at"]:
            t0 = time.monotonic()
            http.get("/api/teaching/status")
            stats.add("probe", time.monotonic() - t0)
            stats.add("pool_checked_out", database.engine.pool.checkedout())
            time.sleep(0.5)


# ── after the run ──────────────────────────────────────────────────────────────

def _phase_of(marks: list[tuple[str, datetime]], t: datetime) -> str:
    label = marks[0][0]
    for name, start in marks:
        if t >= start:
            label = name
    return label


def _decisions_by_phase(marks: list[tuple[str, datetime]]) -> dict:
    out: dict = {}
    for row in _all_decisions():
        p = out.setdefault(_phase_of(marks, row.created_at), {"n": 0, "by": Counter(), "fallback": Counter(),
                                                       "latency": [], "tokens_in": 0, "tokens_out": 0,
                                                       "called": 0, "agent": 0})
        p["n"] += 1
        p["by"][f"{row.kind}/{row.status}/{row.executor}"] += 1
        if row.fallback_reason or (row.verdict and not row.verdict.get("ok") and row.executor == "rule"):
            p["fallback"][row.fallback_reason or (row.verdict or {}).get("reason") or "?"] += 1
        if row.model:
            p["called"] += 1
            if row.latency_ms is not None:
                p["latency"].append(row.latency_ms / 1000)
        if row.executor == "agent":
            p["agent"] += 1
        if row.usage:
            p["tokens_in"] += row.usage.get("input_tokens") or 0
            p["tokens_out"] += row.usage.get("output_tokens") or 0
    return out


def _record_checks(students: list[tuple[str, str]]) -> list[str]:
    problems = []
    db = database.SessionLocal()
    try:
        for user_id, _ in students:
            seqs = db.execute(select(TeachingEvent.seq).where(TeachingEvent.user_id == user_id)
                              .order_by(TeachingEvent.seq)).scalars().all()
            if seqs != list(range(1, len(seqs) + 1)):
                problems.append(f"{user_id}: facts not numbered 1..{len(seqs)}")
            for p in db.execute(select(LearnerProfile).where(LearnerProfile.user_id == user_id)).scalars():
                if p.last_seq != len(seqs) or p.projected_seq != len(seqs):
                    problems.append(f"{user_id}: profile at {p.last_seq}/{p.projected_seq}, facts {len(seqs)}")
                r, m, a = proj.check(db, p), memory.check(db, p), assessment.check(db, p)
                if not (r["state_equal"] and not r["evidence_missing"] and not r["evidence_extra"]):
                    problems.append(f"{user_id}: student model differs from a replay")
                if not (m["state_equal"] and not (m["missing"] or m["extra"] or m["different"])):
                    problems.append(f"{user_id}: episodes differ from a replay")
                if a["version_current"] and not (a["state_equal"] and a["records_equal"]):
                    problems.append(f"{user_id}: judgements differ from a replay")
    finally:
        db.close()
    return problems


def _waiting() -> int:
    db = database.SessionLocal()
    try:
        return db.execute(select(func.count()).select_from(TeachingDecision).where(
            TeachingDecision.status.in_(decisions.ACTIVE + decisions.SHADOW_ACTIVE))).scalar_one()
    finally:
        db.close()


def _isolation_checks() -> list[str]:
    """Nothing filed under another student's plan: facts, items, decisions, and the
    game attempts of a lesson's session."""
    db = database.SessionLocal()
    try:
        out = []
        for name, model in (("facts", TeachingEvent), ("items", TeachingInstance), ("decisions", TeachingDecision)):
            n = db.execute(select(func.count()).select_from(model).join(TeachingRun, TeachingRun.id == model.run_id)
                           .where(TeachingRun.user_id != model.user_id)).scalar_one()
            if n:
                out.append(f"{n} {name} filed under another student's plan")
        n = db.execute(select(func.count()).select_from(QuestionAttempt)
                       .join(GameSession, GameSession.id == QuestionAttempt.session_id)
                       .join(TeachingRun, TeachingRun.course_session_id == GameSession.id)
                       .where(TeachingRun.user_id != GameSession.user_id)).scalar_one()
        if n:
            out.append(f"{n} game attempts in another student's lesson")
        return out
    finally:
        db.close()


def _lesson_checks(students: list[tuple[str, str]]) -> tuple[list[str], Counter]:
    """Every closed lesson question has one attempt in its lesson's game session, no
    attempt without one, and the student's mastery counts one update per attempt
    that applies to it (a review never does)."""
    problems, counts = [], Counter()
    db = database.SessionLocal()
    try:
        for user_id, _ in students:
            applied: Counter = Counter()
            for run in db.execute(select(TeachingRun).where(TeachingRun.user_id == user_id)).scalars():
                if (run.state or {}).get("plan") != "game":
                    continue
                counts["lessons"] += 1
                sess = db.get(GameSession, run.course_session_id) if run.course_session_id else None
                if sess is None or sess.user_id != user_id:
                    problems.append(f"{user_id}: lesson {run.id} has no game session of its own")
                    continue
                attempts = db.execute(select(QuestionAttempt).where(QuestionAttempt.session_id == sess.id)).scalars().all()
                qids = [a.question_id for a in attempts]
                closed = {i.id for i in db.execute(select(TeachingInstance).where(TeachingInstance.run_id == run.id))
                          .scalars() if i.status == "closed" and course.counts_for_course(run, i)}
                counts["attempts"] += len(qids)
                counts["closed questions"] += len(closed)
                if len(qids) != len(set(qids)):
                    problems.append(f"{user_id}: lesson {run.id} recorded a question twice")
                if set(qids) != closed:
                    problems.append(f"{user_id}: lesson {run.id}: {len(closed)} closed questions, "
                                    f"{len(set(qids))} attempts ({len(set(qids) - closed)} without a closed question)")
                for a in attempts:
                    if a.purpose != "review":
                        applied[a.operation] += 1
            for m in db.execute(select(Mastery).where(Mastery.user_id == user_id)).scalars():
                if (m.attempts or 0) != applied.get(m.operation, 0):
                    problems.append(f"{user_id}: mastery of {m.operation} counts {m.attempts} attempts, "
                                    f"the lessons recorded {applied.get(m.operation, 0)}")
            for op in set(applied) - {m.operation for m in db.execute(select(Mastery).where(
                    Mastery.user_id == user_id)).scalars()}:
                problems.append(f"{user_id}: {applied[op]} attempts on {op} but no mastery row")
        return problems, counts
    finally:
        db.close()


def _named_checks(students: list[tuple[str, str]]) -> list[str]:
    """Mira's next steps: the question on screen is the one her decision named, for everybody."""
    db = database.SessionLocal()
    try:
        return [f"{uid}: {x['id']} served {x['served']['differs']}" for uid, _ in students
                for x in teacher_path.read(db, uid, most=10**6)["steps"] if x["served"] and x["served"]["as_named"] is False]
    finally:
        db.close()


def _with_model() -> int:
    db = database.SessionLocal()
    try:
        return db.execute(select(func.count()).select_from(TeachingDecision)
                          .where(TeachingDecision.model.is_not(None))).scalar_one()
    finally:
        db.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--students", type=int, default=30)
    ap.add_argument("--phases", default="healthy:45,outage:45,healthy:60")
    ap.add_argument("--policy", default="agent_memory", choices=("rule", "agent", "agent_memory"))
    ap.add_argument("--port", type=int, default=8797)
    ap.add_argument("--pace", default="stress", choices=sorted(PACES))
    ap.add_argument("--mode", default="lesson", choices=("lesson", "practice"))
    ap.add_argument("--placement", default="on", choices=("on", "off"))
    ap.add_argument("--path", default="off", choices=("off", "on"))
    args = ap.parse_args()
    phases = []
    for part in args.phases.split(","):
        name, _, secs = part.partition(":")
        if name not in PHASES or not secs.isdigit():
            ap.error(f"bad phase {part!r}: use name:seconds with a name from {', '.join(PHASES)}")
        phases.append((name, int(secs)))

    random.seed(11)
    settings.tutor_agent_mode = "on"
    settings.tutor_agent_policy = args.policy
    settings.study_enabled = False
    settings.adaptive_lab_pilot = False
    settings.tutor_agent_memory_summary = "off"
    settings.tutor_agent_model = "on"                   # the fake model answers (the .env's switch is not this test's)
    settings.tutor_agent_placement = "first" if args.path == "on" else args.placement
    settings.tutor_agent_map, settings.tutor_agent_path = ("open" if args.path == "on" else "ordered"), args.path
    settings.unlock_all_units_for = ""                  # the .env's testing accounts are not this test's
    fake = FakePlanner()
    decisions.make_client = lambda: fake
    planner.reset()
    print(f"database: {_prepare_db()}")
    students = _make_students(args.students + 1)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.1)
    base = f"http://127.0.0.1:{args.port}"

    stats = Stats()
    total = sum(s for _, s in phases)
    stop = {"at": time.monotonic() + total}
    marks: list[tuple[str, datetime]] = []
    crowd = [Student(base, uid, tok, stop, stats, seed=i, pace=args.pace, mode=args.mode,
                     phase=lambda: marks[-1][0] if marks else "", path=args.path == "on")
             for i, (uid, tok) in enumerate(students[:-1])]
    threads = [threading.Thread(target=s.run) for s in crowd]
    probe_stop = {"at": float("inf")}
    probe = threading.Thread(target=_probe, args=(base, students[-1][1], probe_stop, stats))
    print(f"{args.students} students, {args.mode}s, pace {args.pace}, policy {args.policy}, "
          f"placement {settings.tutor_agent_placement}, path {args.path}, phases " + ", ".join(f"{n} {s}s" for n, s in phases) + " ...")
    probe.start()
    for t in threads:
        t.start()
    for i, (name, secs) in enumerate(phases):
        fake.phase = name
        marks.append((f"{i + 1} {name}", datetime.utcnow()))
        print(f"  {time.strftime('%H:%M:%S')} phase {name} ({secs}s)")
        time.sleep(secs)
    for t in threads:
        t.join()

    # the end of class: everyone comes back once more (a decision left waiting is decided
    # by the rule), then once more after the planner's budget has passed
    time.sleep(planner.BUDGET_S + decisions.GRACE_S + 1)
    for s in crowd:
        s.open(key="resume")
    time.sleep(planner.BUDGET_S + 1)
    for s in crowd:
        s.open(key="resume")
    time.sleep(1)
    left = _waiting()
    probe_stop["at"] = 0
    probe.join()

    print(f"\n{'request':<20}{'n':>7}{'p50':>8}{'p95':>8}{'max':>8}   (seconds)")
    for key in ("open", "resume", "map", "map_ask", "advice_wait", "act_200", "grading", "act_202", "ask", "get_run", "shown", "seen",
                "decision_wait", "decision_wait_left", "decision_wait_moved", "probe",
                *[f"decision_wait@{label}" for label, _ in marks]):
        xs = stats.samples.get(key, [])
        if xs:
            print(f"{key:<20}{len(xs):>7}{statistics.median(xs):>8.2f}{_pct(xs, 95):>8.2f}{max(xs):>8.2f}")
    pool = stats.samples.get("pool_checked_out", [])
    if pool:
        print(f"DB connections checked out: median {statistics.median(pool):.0f}, max {max(pool):.0f} "
              f"(pool 5 + overflow 10)")
    print("\nmoves and events: " + ", ".join(f"{k} {v}" for k, v in sorted(stats.counts.items())))
    print(f"model calls by phase: {dict(fake.calls)}; by kind: {dict(fake.kinds)}")

    by_phase = _decisions_by_phase(marks)
    print(f"\n{'phase':<16}{'decisions':>10}{'model':>7}{'agent':>7}{'fallback':>9}{'model p95':>10}{'tokens':>10}")
    for label, _ in marks:
        p = by_phase.get(label)
        if p is None:
            print(f"{label:<16}{0:>10}")
            continue
        fb = sum(p["fallback"].values())
        print(f"{label:<16}{p['n']:>10}{p['called']:>7}{p['agent']:>7}{fb / max(1, p['n']):>8.0%} "
              f"{_pct(p['latency'], 95):>9.2f}{p['tokens_in'] + p['tokens_out']:>10}")
        if p["fallback"]:
            print("                fallbacks: " + ", ".join(f"{k} {v}" for k, v in p["fallback"].most_common()))
        print("                decisions: " + ", ".join(f"{k} {v}" for k, v in sorted(p["by"].items())))
    print(f"errors: {len(stats.errors)}")
    for e in stats.errors[:12]:
        print(f"  - {e}")

    problems = _record_checks(students[:-1])
    for p in problems[:12]:
        print(f"  RECORD: {p}")
    isolation = _isolation_checks()
    for p in isolation:
        print(f"  ISOLATION: {p}")
    game, game_counts = _lesson_checks(students[:-1]) if args.mode == "lesson" else ([], Counter())
    if args.mode == "lesson":
        print("lessons: " + ", ".join(f"{k} {v}" for k, v in sorted(game_counts.items())))
    for p in game[:12]:
        print(f"  GAME RECORD: {p}")
    made, with_model = sum(fake.calls.values()), _with_model()
    print(f"provider calls: {made} made, {with_model} decisions record a model call")

    s = stats.samples
    names = [n for n, _ in phases]
    recovered = None
    if "outage" in names and "healthy" in names[names.index("outage"):]:
        # after the outage, in a healthy phase, the model must decide again
        k = names.index("healthy", names.index("outage"))
        recovered = by_phase.get(marks[k][0], {}).get("agent", 0) > 0
    limit = THRESHOLDS["decision_p95_lesson" if args.mode == "lesson" else "decision_p95"]
    checks = {
        f"grading p95 <= {THRESHOLDS['grading_p95']}s": bool(s.get("grading"))
        and _pct(s["grading"], 95) <= THRESHOLDS["grading_p95"],
        f"decision p95 <= {limit}s": not s.get("decision_wait") or _pct(s["decision_wait"], 95) <= limit,
        f"probe p95 <= {THRESHOLDS['probe_p95']}s": bool(s.get("probe")) and _pct(s["probe"], 95) <= THRESHOLDS["probe_p95"],
        "no server errors": not stats.errors,
        "every resend got the first answer back": not any("differs" in e for e in stats.errors),
        "the record equals a replay for every student": not problems,
        "nothing left waiting": left == 0,
        "every provider call belongs to one decision": made == with_model,
        "no record filed under another student": not isolation,
    }
    if args.policy == "rule":
        checks["Group A makes no model call"] = made == 0
    if args.path == "on":
        wrong_one = _named_checks(students[:-1])
        for p in wrong_one[:6]:
            print(f"  PATH: {p}")
        checks["every question put on screen is the one that was chosen"] = not wrong_one
    if args.mode == "lesson":
        checks["one game attempt per closed question, mastery counted once"] = not game and \
            game_counts["attempts"] > 0
    if recovered is not None and args.policy != "rule":
        checks["the model decides again after the outage"] = recovered
    server.should_exit = True
    print()
    for name, ok in checks.items():
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if left:
        print(f"  {left} decision(s) still requested or calling")
    return 0 if all(checks.values()) else 1


def _all_decisions() -> list[TeachingDecision]:
    db = database.SessionLocal()
    try:
        return db.execute(select(TeachingDecision)).scalars().all()
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

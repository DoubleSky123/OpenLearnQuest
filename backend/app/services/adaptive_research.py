"""
The starting-point lab as a research pilot: P3 of docs/tutor-agent/background/ai-tutor-controller-zh.md.

"Freeze the bank and the policy version, record practice and tests apart; from
the logs alone, rebuild why the controller acted, what the student was shown,
the correction, and later independent performance."

Freezing. `fingerprint()` = the policy version + a hash of the lesson bank
(every task as student and judge see it) + a hash of the controller's behaviour
(`golden_trace`: every entry path in both teach modes and seeded random
students, every view and every logged event). `frozen.json` lists every version
ever frozen; the last one is current. A pilot (ADAPTIVE_LAB_PILOT) refuses to
start unless the code matches it (`check_frozen`), and a test fails as soon as
they differ: change the lab, bump POLICY_VERSION, run `lab_tool.py freeze`
(never in the middle of a pilot). Comments and refactors that change nothing
the student sees or the log records keep the fingerprint.

Rebuilding. Every event carries what `replay` needs: the move (action, choice),
the teach mode, the versions, and at a version boundary the state it started
from. `replay` re-runs a student's log through this code and checks that every
logged outcome, decision, purpose and view comes out the same. `reconstruct`
turns logs into the tables a researcher reads (episodes, practice, tests).

The lab's own consent form lives here too (not the classroom study's).
"""
from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path

from . import adaptive_controller as ac
from .adaptive_lessons import TASKS, bank_fingerprint

DATA = Path(__file__).resolve().parent.parent / "data" / "adaptive"
FROZEN_FILE = DATA / "frozen.json"
CONSENT_FILE = DATA / "consent.json"
BANK = bank_fingerprint()


# ── freezing ─────────────────────────────────────────────────────────────────

def _choices_for(task_key: str, rng: random.Random) -> str:
    """A random answer the task accepts (any node / option / arrow / order)."""
    t = TASKS[task_key]
    ids = [c["id"] for c in t.choices()]
    if t.interaction == "link":
        return f"{rng.choice([i for i in ids if i != 'null'])}>{rng.choice(ids)}"
    if t.interaction == "order":
        return ",".join(rng.sample(ids, 4))
    return rng.choice(ids)


def _pick(task_key: str, outcome: str) -> str:
    t = TASKS[task_key]
    if outcome == "unsure":
        return "unsure"
    if outcome == "correct":
        return t.answer
    return next(c["id"] for c in t.choices() if c["id"] not in (t.answer, "unsure"))


# Every way through the teaching episode, from the scenario's blank (random
# students rarely get this deep, and a fingerprint must see every rule).
TO_SCENARIO = [("begin", None), ("answer", "b"), ("answer", "c"), ("answer", "c"), ("answer", "b"), ("start", None)]
_A = "answer"
SCRIPTS = [
    [(_A, "curr.next"), ("next", None), (_A, "b>null"), ("next", None), ("restart", None)],
    [(_A, "curr"), (_A, "d"), ("continue", None), (_A, "c>d"), (_A, "curr.next")],                  # create
    [(_A, "curr"), (_A, "null"), (_A, "d"), ("continue", None), (_A, "c>d"), (_A, "curr.next")],     # move
    [(_A, "curr"), (_A, "null"), (_A, "null"), (_A, "curr"), ("continue", None), (_A, "c>d")],       # slip, again
    [(_A, "curr"), (_A, "unsure"), (_A, "b>a"), (_A, "a>b"), (_A, "curr.next")],                     # one node
    [(_A, "curr"), (_A, "null"), (_A, "unsure"), ("decline", None), (_A, "curr")],                   # Q2 not sure
    [(_A, "head"), ("continue", None), (_A, "c>d"), (_A, "curr"), (_A, "curr"), (_A, "curr.next"),
     (_A, "head"), ("continue", None), (_A, "curr"), ("help", None), ("decline", None)],              # after help
    [(_A, "curr"), (_A, "d"), ("continue", None), (_A, "a>d"), (_A, "b>d"), ("continue", None),
     (_A, "curr.next")],                                                                              # stuck
    [("help", None), ("continue", None), ("decline", None), (_A, "head"), ("retry", None), ("help", None)],
    [(_A, "curr.next"), ("next", None), (_A, "c>null"), ("continue", None), (_A, "c>null"),
     ("retry", None), (_A, "b>null"), ("next", None)],                                                # transfer missed
    [(_A, "curr"), ("decline", None), (_A, "curr"), ("next", None), (_A, "a>null"), ("continue", None)],
]


def golden_trace() -> list:
    """The controller's behaviour, as data: for both teach modes, every path
    through the entry tasks (each outcome, and stopping at each point), every
    way through the teaching episode (SCRIPTS), then 300 seeded random
    students. Each step = the move, the logged event and the page the student
    got."""
    steps: list = []

    def play(moves, teach):
        state = ac.start_state()
        for action, choice in moves:
            state, event = ac.advance(state, action, choice, teach=teach)
            steps.append([teach, action, choice, event, ac.public_view(state)])
        return state

    def entries(prefix, answers):
        task = ac.next_entry(answers)
        if task is None:
            yield prefix
            return
        yield [*prefix, ("stop", None)]
        for outcome in ("correct", "wrong", "unsure"):
            yield from entries([*prefix, ("answer", _pick(task, outcome))], {**answers, task: outcome})

    for teach in ac.TEACH_MODES:
        for moves in entries([("begin", None)], {}):
            play(moves, teach)
        for script in SCRIPTS:
            play(TO_SCENARIO + _runnable(script, teach), teach)
        for seed in range(300):
            rng = random.Random(seed)
            state = ac.start_state()
            for _ in range(40):
                acts = sorted(ac.allowed(state) - {"restart"}) or ["restart"]
                action = rng.choice(acts)
                choice = _choices_for(state["task"], rng) if action == "answer" else None
                state, event = ac.advance(state, action, choice, teach=teach)
                steps.append([teach, action, choice, event, ac.public_view(state)])
    return steps


def _runnable(script: list, teach: str) -> list:
    """A script cut where its next move is not on offer (shadow mode has no
    questions or side steps, so a teaching script ends at the plain result)."""
    state, out = ac.start_state(), []
    for action, choice in TO_SCENARIO:
        state, _ = ac.advance(state, action, choice, teach=teach)
    for action, choice in script:
        try:
            state, _ = ac.advance(state, action, choice, teach=teach)
        except ValueError:
            break
        out.append((action, choice))
    return out


def fingerprint() -> dict:
    trace = json.dumps(golden_trace(), sort_keys=True, ensure_ascii=False, default=str)
    return {"policy": ac.POLICY_VERSION, "bank": bank_fingerprint(),
            "trace": hashlib.sha256(trace.encode()).hexdigest()[:16]}


def frozen_versions() -> list[dict]:
    if not FROZEN_FILE.exists():
        return []
    return json.loads(FROZEN_FILE.read_text(encoding="utf-8"))["versions"]


def frozen() -> dict | None:
    versions = frozen_versions()
    return versions[-1] if versions else None


def _same(a: dict | None, b: dict) -> bool:
    return bool(a) and all(a[k] == b[k] for k in ("policy", "bank", "trace"))


def frozen_problem(current: dict | None = None) -> str | None:
    """None when the code is the frozen version; otherwise what differs, in words."""
    current = current or fingerprint()
    last = frozen()
    if _same(last, current):
        return None
    if not last:
        return "the lab has never been frozen: run `lab_tool.py freeze`"
    if last["policy"] == current["policy"]:
        what = [k for k in ("bank", "trace") if last[k] != current[k]]
        return (f"the lab's {' and '.join('tasks' if k == 'bank' else 'rules or texts' for k in what)} "
                f"changed but POLICY_VERSION is still {current['policy']}: bump it, then `lab_tool.py freeze`")
    return (f"this code is policy {current['policy']}, the frozen version is {last['policy']}: "
            "run `lab_tool.py freeze` (never in the middle of a pilot)")


def check_frozen() -> None:
    """A pilot runs frozen code only (called at startup when ADAPTIVE_LAB_PILOT is on)."""
    problem = frozen_problem()
    if problem:
        raise RuntimeError(f"ADAPTIVE_LAB_PILOT: {problem}")


def pilot_startup_check() -> None:
    """Both app entry points call this: with ADAPTIVE_LAB_PILOT on, the server
    starts only on the frozen lab, and says what the pilot runs."""
    from ..config import settings
    if not settings.adaptive_lab_pilot:
        return
    import logging
    check_frozen()
    logging.getLogger(__name__).warning(
        "ADAPTIVE_LAB_PILOT: the lab asks for consent (%s); frozen %s; teaching=%s; lab %s",
        consent_version(), frozen()["policy"], settings.adaptive_lab_teach,
        "open" if settings.adaptive_lab_enabled else "CLOSED (ADAPTIVE_LAB_ENABLED is off)")


def freeze() -> tuple[bool, str]:
    """Add the current version to frozen.json. Refuses to change a version
    that was frozen before (a new behaviour needs a new POLICY_VERSION)."""
    current = fingerprint()
    versions = frozen_versions()
    if versions and _same(versions[-1], current):
        return False, f"already frozen: {current['policy']} (bank {current['bank']}, rules {current['trace']})"
    if any(v["policy"] == current["policy"] for v in versions):
        return False, (f"{current['policy']} was frozen with other content: bump POLICY_VERSION "
                       "in adaptive_controller.py first")
    entry = {**current, "frozen_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    FROZEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    FROZEN_FILE.write_text(json.dumps({"versions": [*versions, entry]}, indent=2) + "\n", encoding="utf-8")
    return True, f"frozen: {current['policy']} (bank {current['bank']}, rules {current['trace']})"


# ── replay ───────────────────────────────────────────────────────────────────

LOGGED = ("task", "outcome", "purpose", "decision", "shown", "detail")


def _plain(x):
    return json.loads(json.dumps(x, default=str))


def replay(events: list[dict]) -> tuple[dict | None, list[str]]:
    """Re-run one student's logged moves (in order) through this code. Returns
    the final state and every disagreement; [] = the log rebuilds exactly.
    Events of another policy or bank can't be replayed here (said so); a
    version boundary carries the state it started from (base_state)."""
    problems: list[str] = []
    state = None
    for i, e in enumerate(events):
        where = f"move {i + 1} ({e['action']} on {e.get('screen')})"
        if e.get("base_state") is not None:
            state = e["base_state"]
        if e.get("policy") != ac.POLICY_VERSION or e.get("bank") != BANK:
            problems.append(f"{where}: logged under {e.get('policy')} / bank {e.get('bank')}, "
                            f"this code is {ac.POLICY_VERSION} / {BANK}")
            state = None
            continue
        if state is None:
            problems.append(f"{where}: no state to start from")
            continue
        teach = (e.get("decision") or {}).get("teach", "on")
        try:
            state, again = ac.advance(state, e["action"], e.get("choice"), teach=teach)
        except ValueError as exc:
            problems.append(f"{where}: refused on replay ({exc})")
            state = None
            continue
        again = _plain(again)
        for k in LOGGED:
            if again[k] != e.get(k):
                problems.append(f"{where}: {k} differs: logged {e.get(k)!r}, replayed {again[k]!r}")
    return state, problems


# ── reconstruction: logs -> the tables a researcher reads ────────────────────

def _trial_of(e: dict) -> int | None:
    basis = (e.get("decision") or {}).get("basis") or {}
    return (e.get("detail") or {}).get("trial") or basis.get("trial")


def reconstruct(events: list[dict]) -> dict[str, list[dict]]:
    """One student's events (in order) -> practice attempts, test attempts
    (the transfer: no hints, no help), teaching episodes. An episode row says
    why the controller acted (the trigger and each rule), what the student was
    shown and for how long (the next move's view_ms), how it ended (the
    correction), and the first transfer attempt after it (later independent
    performance)."""
    practice, tests, episodes = [], [], {}
    # which exercise numbers are the scenario (a decision names the trial with its task)
    scenario = {_trial_of(e) for e in events
                if _trial_of(e) and (e.get("task") == ac.SCENARIO
                                     or ((e.get("decision") or {}).get("basis") or {}).get("task") == ac.SCENARIO)}
    for i, e in enumerate(events):
        d = e.get("detail") or {}
        dec = e.get("decision") or {}
        n = _trial_of(e)
        if e["action"] == "answer" and e.get("purpose") == "practice":
            practice.append({"seq": i + 1, "trial": n, "task": e["task"], "skill": e.get("skill"),
                             "chosen": d.get("chosen"), "attempt": d.get("attempt"), "first_try": d.get("first_try"),
                             "outcome": e["outcome"], "how": d.get("how"), "saw_example": d.get("saw_example"),
                             "helped_before": d.get("helped_before", bool(d.get("helped")) or bool(d.get("saw_example"))),
                             "teach": dec.get("teach")})
        if e["action"] == "answer" and e.get("purpose") == "transfer":
            tests.append({"seq": i + 1, "trial": n, "task": e["task"], "attempt": d.get("attempt"),
                          "first_try": d.get("first_try"), "outcome": e["outcome"],
                          "after_example": e["task"] == ac.RECHECK, "hints_shown": 0, "teach": dec.get("teach")})
        if n not in scenario or (dec.get("rule") == "student.next" and n not in episodes):
            continue
        if n not in episodes:
            if not (e["action"] == "answer" and e.get("task") == ac.SCENARIO and e["outcome"] == "wrong") \
                    and e["action"] != "help":
                continue                        # an episode starts at a wrong pick (or a request for help)
            episodes[n] = {"trial": n, "teach": dec.get("teach"), "trigger": e.get("choice") or "help",
                           "steps": [], "questions": [], "demos": [], "demo_ms": [], "declined": False,
                           "asked_help": 0, "errors": 0, "how": None, "first_seq": i + 1, "last_seq": i + 1}
        ep = episodes[n]
        ep["last_seq"] = i + 1
        ep["steps"].append(f"{dec.get('act')}:{dec.get('rule')}")
        if e.get("purpose") == "probe":
            ep["questions"].append(f"{e['task']}={e['choice']}")
        if e["action"] == "decline":
            ep["declined"] = True
        if e["action"] == "help":
            ep["asked_help"] += 1
        if e["action"] == "answer" and e.get("task") == ac.SCENARIO:
            ep["errors"] = d.get("errors", ep["errors"])
            ep["hypothesis"] = d.get("hypothesis")
            if e["outcome"] == "correct":
                ep["how"] = d.get("how")
        if dec.get("rule") == "teach.shadow":
            ep["steps"][-1] += f" (would {dec['basis']['would']['act']}:{dec['basis']['would']['rule']})"
        shown = e.get("shown") or {}
        if shown.get("screen") == "demo":
            ep["demos"].append(shown.get("task"))
            later = events[i + 1] if i + 1 < len(events) else None
            ep["demo_ms"].append(later.get("view_ms") if later else None)
    rows = []
    for ep in episodes.values():
        after = next((t for t in tests if t["seq"] > ep["last_seq"] and t["task"] == ac.TRANSFER), None)
        rows.append({**ep, "steps": " > ".join(ep["steps"]), "questions": ", ".join(ep["questions"]),
                     "demos": ", ".join(ep["demos"]),
                     "demo_ms": ", ".join("" if m is None else str(m) for m in ep["demo_ms"]),
                     "corrected": ep["how"] is not None,
                     "later_transfer_first_try": after["outcome"] if after and after["first_try"] else None})
    return {"practice": practice, "tests": tests, "episodes": rows}


# ── the lab's own consent form ───────────────────────────────────────────────

def consent_doc() -> dict:
    return json.loads(CONSENT_FILE.read_text(encoding="utf-8"))


def consent_version() -> str:
    return consent_doc()["version"]


def public_consent() -> dict:
    doc = consent_doc()
    return {k: doc[k] for k in ("version", "draft", "title", "paragraphs", "agree", "decline") if k in doc}

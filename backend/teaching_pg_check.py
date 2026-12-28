"""Tutor Agent TA1-TA6.6 G on real Postgres: the migration chain and the race guarantees
that SQLite (the pytest database) cannot show, because it has no row locks.

    cd backend
    d:/openLearnquest/venv/Scripts/python.exe teaching_pg_check.py [path map ...]

With names, only those races run (after the migrations). Uses a throwaway database, openlearnquest_teachingcheck, on the server in
DATABASE_URL (dropped and rebuilt each run; nothing else is touched). Costs no
model call. Checks:
  migrate    every Alembic migration from an empty database up to head; down one
             step (TA6.5's teaching_assignments and the run's lesson columns go), down
             another (teaching_decisions goes), down another (mastery_assessments and
             the profile's judgement checkpoint go), down another (learning_episodes
             and the profile's memory go), down another (learning_evidence goes, the
             TA1 tables stay), down another (they go), and up to head again
  resend     one request sent by 10 threads at once: one set of facts, 10 equal answers
  same_rev   10 different moves on one revision at once: exactly one lands
  first_run  5 tabs open the first plan at once: one run, one profile, same run id
  seq        moves and page confirmations interleaved from threads: seq is 1..n
             with no gap, (run, revision, ordinal) never collides, the profile has
             folded every fact
  projection three tabs send a wrong answer on one revision while two confirm the
             item: one answer lands, counted once; the stored profile, its
             evidence rows and its episodes equal a full replay of the facts
  judgements an answer races three resumes (each a clock check that judges again):
             every recorded judgement is one fact and one row, none twice, and the
             stored judgements and their history equal a replay of the facts
  decision   (TA5) the planner's answer for a wrong pick lands while the student
             moves on the same revision, over several rounds: exactly one of the two
             runs (the decision executes and the move is 409, or the move lands and
             the decision is stale with nothing executed), the revision moves once
  prepared   (TA5) the next item, asked for ahead, is built while the student presses
             Next: one item goes on screen, either the agent's (the decision executed)
             or the rule's (the decision superseded: not ready, the rule's item built
             in its place), never both and none left waiting
  json_null  (TA5) an empty JSON field is SQL NULL: the planner's budget counts only
             the decisions it was asked for
  assignment (TA6.5) a new student opens the first lesson from 6 tabs at once: one
             stored teaching policy, one lesson, every tab on it
  lesson_open (TA6.5) a unit card opened from 6 tabs at once while another plan is
             active, 3 of them the same request (React's development double mount):
             no error, one new lesson, the old plan ended once
  lesson_attempt (TA6.5) a lesson question's closing answer from 5 tabs on one
             revision, then a closing answer resent 5 times at once: the course
             record (attempt, mastery) written once per question
  lesson_decision (TA6.5 phase C) Group B: Mira's line for a wrong answer on a lesson
             question lands while the student answers again on the same revision,
             over several rounds: exactly one of the two runs (her line and the move
             409, or the move and her line stale, nothing of it executed)
  placement  (TA6.6 phase B) "Find your starting point" opened from 6 tabs at once: one
             run, one attempt; one question answered from 5 tabs: one answer; a unit
             chosen from 6 tabs in the middle of a question, each with the learner's yes: the
             same run becomes one lesson, which none of the yeses closes again, one
             outcome, one course session; and, over several rounds, an
             answer and a unit chosen at the same moment: whichever lands first, one
             outcome, no question left open, and the run's state equals its facts
  withdrawn  (TA6.6 phase B) the second miss, which would end the questions, and the
             correction of the first one at the same moment, over several rounds: both
             land; with the correction on record first the questions go on, else they
             ended, once, and stay ended
  profile    (TA6.6 phase C) "Your learning profile" on screen in 6 tabs at once, each with a
             page of its own, or all with the same one: on record once, and a new page again
             only after an hour; a page read during a check and confirmed at the moment the
             other tab ends the check, or a page confirmed at the moment one of its questions
             is found faulty: on record as it was read, whichever lands first; and, over
             several rounds, on screen in one
             tab at the moment the other says its question is on screen (the same revision
             of the same run), answers it, or chooses the unit: both land, no fact lost or
             numbered twice
  map        (TA6.6 phase D) a new account opens Unit 5 on the open map from 6 tabs while 4
             more read the map: one lesson, no error; two different units from two tabs of a
             new account at the same moment: each tab gets the unit it asked for, one plan is
             active; two units chosen at the same moment in the middle of the questions (both
             tabs said yes to ending them), over several rounds: the questions end once and
             are bound to one of them, the other gets a lesson of its own, one plan is active;
             and two units opened over questions a check had cut off: they end once
  leave      (TA6.6 phase D) "Open Unit 3" said from 5 tabs over a lesson under way: that
             lesson ends once, one new lesson, every tab on it; two different units said at
             the same moment: it ends once and one plan is active; and, over several
             rounds, the answer that closes a question and the yes at the same moment: the
             question counts once when the answer was first and not at all when the yes was
  path       (TA6.6 phases E to G) what Mira suggests next: her way and the other one pressed in
             two tabs, her suggestion on the map pressed in 6 tabs, a check answered in 5, a
             question withdrawn at the moment the learner goes on to the check that rests on it
             (what is on record first decides: the check, or it is dropped once and the rule
             chooses again), the same Next sent 5 times and from 3 more tabs after a withdrawal,
             Group B's choice landing at the moment the question behind it is withdrawn, and at
             the moment they press Next, and a returning learner's map in 6 tabs: one question,
             the one that was named, nothing left waiting, and the profile equals a replay after
             every one of them
Exit code 0 = all pass.
"""
from __future__ import annotations

import os
import pathlib
import random
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import settings

DB_NAME = "openlearnquest_teachingcheck"
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}  {detail}")


def fresh_database() -> str:
    base = make_url(settings.database_url)
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {DB_NAME} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {DB_NAME}"))
    admin.dispose()
    return base.set(database=DB_NAME).render_as_string(hide_password=False)


def alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, DATABASE_URL=url, PYTHONIOENCODING="utf-8")
    exe = os.path.join(os.path.dirname(sys.executable), "alembic")
    return subprocess.run([exe, *args], cwd=os.path.dirname(os.path.abspath(__file__)), env=env,
                          capture_output=True, text=True)


def migrate(url: str) -> None:
    up = alembic(url, "upgrade", "head")
    check("migrate: empty -> head", up.returncode == 0, up.stderr.strip().splitlines()[-1] if up.returncode else "")
    if up.returncode:
        print(up.stderr[-2000:])
        sys.exit(1)
    eng = create_engine(url)
    with eng.connect() as c:
        tables = set(c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars())
    ta1 = {"teaching_runs", "teaching_instances", "teaching_events", "teaching_requests", "learner_profiles"}
    need = ta1 | {"learning_evidence", "learning_episodes", "mastery_assessments", "teaching_decisions",
                  "teaching_assignments"}
    check("migrate: teaching tables exist", need <= tables, str(sorted(need - tables)))

    def tables_now():
        with eng.connect() as c:
            return set(c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars())

    def profile_column(name):
        with eng.connect() as c:
            return bool(c.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name="
                                       "'learner_profiles' AND column_name=:c"), {"c": name}).first())

    def memory_column():
        return profile_column("memory_state")

    def run_column(name):
        with eng.connect() as c:
            return bool(c.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name="
                                       "'teaching_runs' AND column_name=:c"), {"c": name}).first())

    def decision_column(name):
        with eng.connect() as c:
            return bool(c.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name="
                                       "'teaching_decisions' AND column_name=:c"), {"c": name}).first())

    lesson_columns = ("course_session_id", "policy_version", "focus")
    record_columns = ("client", "rendered")
    check("migrate: the profile keeps its memory and judgement checkpoints",
          memory_column() and profile_column("assessment_state"))
    check("migrate: a run keeps its lesson columns", all(run_column(c) for c in lesson_columns))
    check("migrate: a decision keeps who answered and what the page was given",
          all(decision_column(c) for c in record_columns))
    down = alembic(url, "downgrade", "-1")
    check("migrate: one step down drops the decision record's two columns only",
          down.returncode == 0 and not any(decision_column(c) for c in record_columns)
          and "teaching_assignments" in tables_now() and all(run_column(c) for c in lesson_columns))
    down = alembic(url, "downgrade", "-1")
    now = tables_now()
    check("migrate: the next step down drops the assignments and the run's lesson columns only",
          down.returncode == 0 and "teaching_assignments" not in now and "teaching_decisions" in now
          and not any(run_column(c) for c in lesson_columns))
    down = alembic(url, "downgrade", "-1")
    now = tables_now()
    check("migrate: the next step down drops the decisions only",
          down.returncode == 0 and "teaching_decisions" not in now and "mastery_assessments" in now)
    down = alembic(url, "downgrade", "-1")
    now = tables_now()
    check("migrate: then the judgements and their checkpoint only",
          down.returncode == 0 and "mastery_assessments" not in now and "learning_episodes" in now
          and not profile_column("assessment_state") and memory_column())
    down = alembic(url, "downgrade", "-1")
    now = tables_now()
    check("migrate: then the episodes and the memory checkpoint only",
          down.returncode == 0 and "learning_episodes" not in now and "learning_evidence" in now
          and ta1 <= now and not memory_column())
    down = alembic(url, "downgrade", "-1")
    now = tables_now()
    check("migrate: then learning_evidence only",
          down.returncode == 0 and "learning_evidence" not in now and ta1 <= now)
    down = alembic(url, "downgrade", "-1")
    check("migrate: then the TA1 tables", down.returncode == 0 and not need & tables_now())
    up = alembic(url, "upgrade", "head")
    check("migrate: and up again", up.returncode == 0 and need <= tables_now()
          and all(run_column(c) for c in lesson_columns) and all(decision_column(c) for c in record_columns))
    eng.dispose()


def main() -> int:
    print(f"Throwaway database: {DB_NAME}")
    url = fresh_database()
    migrate(url)

    # the app's own code, on the throwaway database
    settings.tutor_agent_mode = "on"
    settings.study_enabled = False
    settings.adaptive_lab_pilot = False
    settings.tutor_agent_placement = "off"          # the lesson races begin at the first question
    from app.models import User
    from app.models.teaching import (LearnerProfile, LearningEpisode, LearningEvidence, MasteryAssessment,
                                     TeachingEvent, TeachingInstance, TeachingRequest, TeachingRun)
    from app.services.adaptive_lessons import TASKS
    from app.services.teaching import orchestrator as orch
    from app.services.teaching import assessment, memory, projection
    from app.services.teaching.contracts import ActionRequest, CreateRun, ShownRequest

    engine = create_engine(url, pool_size=20, max_overflow=10)
    Session = sessionmaker(bind=engine, autoflush=False)

    def new_user() -> str:
        with Session() as db:
            u = User(email=f"pg{uuid.uuid4().hex[:8]}@example.com", username=f"pg{uuid.uuid4().hex[:8]}",
                     password_hash="x")
            db.add(u)
            db.commit()
            return u.id

    def run_threads(fns):
        out = [None] * len(fns)
        barrier = threading.Barrier(len(fns))

        def go(i, fn):
            barrier.wait()
            with Session() as db:
                try:
                    out[i] = ("ok", fn(db))
                except orch.Conflict:
                    db.rollback()
                    out[i] = ("conflict", None)
                except Exception as e:      # noqa: BLE001 — reported as a failure below
                    db.rollback()
                    out[i] = ("error", repr(e))
        ts = [threading.Thread(target=go, args=(i, f)) for i, f in enumerate(fns)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        return out

    def count(db, model, **where):
        q = select(func.count()).select_from(model)
        for k, v in where.items():
            q = q.where(getattr(model, k) == v)
        return db.execute(q).scalar()

    races = {"decision": decision_races, "lesson": lesson_races, "lesson_decision": lesson_decision_races,
             "placement": placement_races, "map": map_races, "path": path_races}
    if len(sys.argv) > 1:                             # only these races, on a fresh database
        for name in sys.argv[1:]:
            races[name](Session, new_user, run_threads, count)
        return _finish(engine)

    def opened(uid):
        with Session() as db:
            view = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4())))
        with Session() as db:
            return orch.act(db, uid, view["run_id"], ActionRequest(request_id=str(uuid.uuid4()),
                                                                     revision=view["revision"], action="start"))

    # resend: one request, 10 threads
    uid = new_user()
    v = opened(uid)
    body = ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"], action="pause")
    res = run_threads([lambda db: orch.act(db, uid, v["run_id"], body)] * 10)
    kinds = [r[0] for r in res]
    answers = [{k: x for k, x in r[1].items() if k not in ("replayed", "current_revision")} for r in res if r[0] == "ok"]
    with Session() as db:
        n_paused = count(db, TeachingEvent, run_id=v["run_id"], kind="paused")
        n_req = db.execute(select(func.count()).select_from(TeachingRequest)
                           .where(TeachingRequest.request_id == body.request_id)).scalar()
    check("resend: 10 equal answers", kinds == ["ok"] * 10 and all(a == answers[0] for a in answers), str(kinds))
    check("resend: one set of facts", n_paused == 1 and n_req == 1, f"paused={n_paused} receipts={n_req}")

    # same revision, 10 different moves
    uid = new_user()
    v = opened(uid)
    bodies = [ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"], action="pause") for _ in range(10)]
    res = run_threads([(lambda b: (lambda db: orch.act(db, uid, v["run_id"], b)))(b) for b in bodies])
    with Session() as db:
        run = db.get(TeachingRun, v["run_id"])
        n_paused = count(db, TeachingEvent, run_id=v["run_id"], kind="paused")
    check("same_rev: exactly one lands", [r[0] for r in res].count("ok") == 1
          and [r[0] for r in res].count("conflict") == 9 and n_paused == 1 and run.revision == v["revision"] + 1,
          str([r[0] for r in res]))

    # first plan opened from 5 tabs at once
    uid = new_user()
    res = run_threads([lambda db: orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4())))] * 5)
    with Session() as db:
        n_runs = count(db, TeachingRun, user_id=uid)
        n_prof = count(db, LearnerProfile, user_id=uid)
    ids = {r[1]["run_id"] for r in res if r[0] == "ok"}
    check("first_run: one run, one profile", n_runs == 1 and n_prof == 1 and len(ids) == 1
          and all(r[0] == "ok" for r in res), f"runs={n_runs} profiles={n_prof} kinds={[r[0] for r in res]}")

    # seq: moves and confirmations interleaved
    uid = new_user()
    v = opened(uid)
    iid = v["task"]["instance_id"]
    state = {"view": v}
    lock = threading.Lock()

    def mover(db):
        for action in ("pause", "resume", "pause", "resume"):
            for _ in range(20):
                with lock:
                    cur = state["view"]
                try:
                    out = orch.act(db, uid, cur["run_id"], ActionRequest(request_id=str(uuid.uuid4()),
                                                                          revision=cur["revision"], action=action))
                    with lock:
                        state["view"] = out
                    break
                except orch.Conflict:
                    db.rollback()
        return True

    def confirmer(db):
        for _ in range(5):
            orch.shown(db, uid, v["run_id"], ShownRequest(request_id=str(uuid.uuid4()), shown_id=iid))
        return True

    res = run_threads([mover, confirmer, confirmer, confirmer])
    with Session() as db:
        seqs = list(db.execute(select(TeachingEvent.seq).where(TeachingEvent.user_id == uid)
                               .order_by(TeachingEvent.seq)).scalars())
        keys = list(db.execute(select(TeachingEvent.run_id, TeachingEvent.revision, TeachingEvent.ordinal)
                               .where(TeachingEvent.user_id == uid)).all())
        shown_n = count(db, TeachingEvent, instance_id=iid, kind="item_shown")
        last_seq, projected = db.execute(select(LearnerProfile.last_seq, LearnerProfile.projected_seq)
                                         .where(LearnerProfile.user_id == uid)).one()
    check("seq: no errors", all(r[0] == "ok" for r in res), str(res))
    check("seq: 1..n without a gap", seqs == list(range(1, len(seqs) + 1)) and last_seq == len(seqs),
          f"n={len(seqs)} last_seq={last_seq}")
    check("seq: the profile folded every fact", projected == last_seq, f"projected={projected} last={last_seq}")
    check("seq: (run, revision, ordinal) unique", len(set(keys)) == len(keys))
    check("seq: the item confirmed once", shown_n == 1, f"item_shown={shown_n}")

    # projection: racing answers and confirmations, then the profile against a replay
    uid = new_user()
    v = opened(uid)
    iid = v["task"]["instance_id"]

    def choice(right):
        with Session() as db:
            inst = db.get(TeachingInstance, iid)
            inv = {lab_id: oid for oid, lab_id in inst.private_grading["ids"].items()}
            t = TASKS[inst.private_grading["task"]]
            lab_id = t.answer if right else next(c["id"] for c in t.choices() if c["id"] not in (t.answer, "unsure"))
            return {"kind": "choice", "option_id": inv[lab_id]}
    wrong = choice(False)

    def submit(db):
        return orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="submit", instance_id=iid, answer=wrong))

    def confirm(db):
        return orch.shown(db, uid, v["run_id"], ShownRequest(request_id=str(uuid.uuid4()), shown_id=iid))
    res = run_threads([submit, submit, submit, confirm, confirm])
    with Session() as db:
        rev = db.get(TeachingRun, v["run_id"]).revision
    with Session() as db:
        orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=rev, action="submit",
                                                     instance_id=iid, answer=choice(True)))
    with Session() as db:
        prof = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == uid)).scalar_one()
        report = projection.check(db, prof)
        mem = memory.check(db, prof)
        eps = db.execute(select(LearningEpisode).where(LearningEpisode.user_id == uid)).scalars().all()
        stamped = db.execute(select(TeachingEvent.kind).where(TeachingEvent.user_id == uid,
                                                            TeachingEvent.episode_id.isnot(None))
                             .order_by(TeachingEvent.seq)).scalars().all()
        kc = (prof.kc_states or {}).get("KC03") or {}
        n_rows = count(db, LearningEvidence, user_id=uid)
        n_ids = db.execute(select(func.count(func.distinct(LearningEvidence.id)))
                           .where(LearningEvidence.user_id == uid)).scalar()
    kinds = [r[0] for r in res]
    check("projection: one of three answers lands", kinds[:3].count("ok") == 1 and kinds[:3].count("conflict") == 2
          and kinds[3:] == ["ok", "ok"], str(kinds))
    check("projection: profile equals a full replay", report["state_equal"] and not report["evidence_missing"]
          and not report["evidence_extra"] and prof.projected_seq == prof.last_seq, str(report)[:200])
    check("projection: the first try counted once", kc.get("f") == 1 and kc.get("s") == 0
          and kc.get("by_class") == {"independent_wrong": 1, "corrected": 1} and n_rows == n_ids,
          f"KC03={ {k: kc.get(k) for k in ('s', 'f', 'by_class')} } rows={n_rows}")
    check("memory: one episode, opened by the wrong answer, closed with the item",
          len(eps) == 1 and eps[0].status == "resolved" and stamped[0] == "answer_graded"
          and stamped[-1] == "item_closed" and mem["state_equal"]
          and not (mem["missing"] or mem["extra"] or mem["different"]),
          f"episodes={[(e.status, e.trigger.get('kind')) for e in eps]} stamped={stamped} {mem}")

    # judgements: an answer races three resumes (each judges again with the clock)
    uid = new_user()
    v = opened(uid)
    iid = v["task"]["instance_id"]
    with Session() as db:
        inst = db.get(TeachingInstance, iid)
        inv = {lab_id: oid for oid, lab_id in inst.private_grading["ids"].items()}
        t = TASKS[inst.private_grading["task"]]
        wrong = {"kind": "choice", "option_id": inv[next(c["id"] for c in t.choices()
                                                         if c["id"] not in (t.answer, "unsure"))]}

    def answer_it(db):
        return orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="submit", instance_id=iid, answer=wrong))

    def resume(db):
        return orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4())))
    res = run_threads([answer_it, resume, resume, resume])
    with Session() as db:
        prof = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == uid)).scalar_one()
        report = assessment.check(db, prof)
        rows = db.execute(select(MasteryAssessment).where(MasteryAssessment.user_id == uid)).scalars().all()
        facts = db.execute(select(TeachingEvent).where(TeachingEvent.user_id == uid,
                                                       TeachingEvent.kind == "assessment_recorded")).scalars().all()
        points = [(r.kc_id, r.as_of_seq) for r in rows]
        kc03 = [r.result for r in rows if r.kc_id == "KC03"]
        after = db.execute(select(TeachingEvent.kind).where(
            TeachingEvent.user_id == uid, TeachingEvent.seq > prof.assessment_state["point_seq"])).scalars().all()
    check("judgements: no errors", all(r[0] == "ok" for r in res), str([r if r[0] == "error" else r[0] for r in res]))
    check("judgements: one fact and one row each, none twice",
          len(rows) == len(facts) and {r.event_id for r in rows} == {f.id for f in facts}
          and len(set(points)) == len(points) and kc03 == ["learning"], f"rows={len(rows)} facts={len(facts)} "
          f"KC03={kc03}")
    check("judgements: stored judgements and their history equal a replay",
          report["state_equal"] and report["records_equal"]
          and all(k == "assessment_recorded" for k in after), f"{str(report)[:200]} after the checkpoint: {after}")

    for race in races.values():
        race(Session, new_user, run_threads, count)
    return _finish(engine)


def _finish(engine) -> int:
    engine.dispose()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks pass.")
    return 1 if failed else 0


def decision_races(Session, new_user, run_threads, count, rounds: int = 8) -> None:
    """TA5: a decision resolved after the response races the student's next move."""
    from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
    from app.services.adaptive_lessons import TASKS
    from app.services.teaching import decisions, planner
    from app.services.teaching import orchestrator as orch
    from app.services.teaching.contracts import ActionRequest, CreateRun

    settings.tutor_agent_policy = "agent_memory"            # the agent decides; the planner is never called here
    settings.tutor_agent_model = "on"
    decisions.open_session = Session

    def lab_pick(db, iid, right):
        inst = db.get(TeachingInstance, iid)
        inv = {lab_id: oid for oid, lab_id in inst.private_grading["ids"].items()}
        t = TASKS[inst.private_grading["task"]]
        lab_id = t.answer if right else "curr"
        return {"kind": "choice", "option_id": inv[lab_id]}

    def on_tail(uid):
        with Session() as db:
            v = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4())))
        with Session() as db:                                # the first item asked ahead is not ready: the rule's
            return orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()),
                                                                 revision=v["revision"], action="start"))

    def late(fn, i):
        """Every other round the other side gets a head start, so both orders happen."""
        def go(db):
            if i % 2:
                time.sleep(0.05)
            return fn(db)
        return go

    def gap_free(db, uid):
        seqs = list(db.execute(select(TeachingEvent.seq).where(TeachingEvent.user_id == uid)
                               .order_by(TeachingEvent.seq)).scalars())
        return seqs == list(range(1, len(seqs) + 1))

    # in item: the planner's offer vs the student's "Show me one step"
    outcomes, bad = [], []
    for i in range(rounds):
        uid = new_user()
        v = on_tail(uid)
        iid = v["task"]["instance_id"]
        with Session() as db:
            v = orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="submit", instance_id=iid,
                                                             answer=lab_pick(db, iid, False)))
        rev = v["revision"]
        with Session() as db:
            did = db.get(TeachingRun, v["run_id"]).pending_decision_id
            decisions._claim(db, did)                       # the planner is thinking
        offer = {"schema_version": "1", "action": "offer", "candidate_id": "res-q1", "target_kc": None,
                 "hypotheses": [], "evidence_ids": [], "reason_code": "offer_help", "reason": "A prediction.",
                 "expected_observation": "picks_null"}
        res = run_threads([late(lambda db: decisions.finish(db, did, planner.Result(output=offer, called=True)), i),
                           late(lambda db: orch.act(db, uid, v["run_id"], ActionRequest(
                               request_id=str(uuid.uuid4()), revision=rev, action="help", instance_id=iid)), i + 1)])
        with Session() as db:
            run = db.get(TeachingRun, v["run_id"])
            row = db.get(TeachingDecision, did)
            ran = count(db, TeachingEvent, decision_id=did, kind="action_executed")
            ok = gap_free(db, uid) and run.revision == rev + 1 and res[0][0] == "ok"
            if row.status == "executed":
                ok = ok and res[1][0] == "conflict" and ran == 1 and run.state["offer"] is not None
            elif row.status == "stale":
                ok = ok and res[1][0] == "ok" and ran == 0 and run.screen == "help"
            else:
                ok = False
        outcomes.append(row.status)
        if not ok:
            bad.append((row.status, [r[0] for r in res], run.revision - rev))
    check("decision: one of the two lands, never both (both orders seen)",
          not bad and {"executed", "stale"} <= set(outcomes),
          f"{ {s: outcomes.count(s) for s in set(outcomes)} } bad={bad}")

    # between: the next item built ahead vs the student's Next
    outcomes, bad = [], []
    for i in range(rounds):
        uid = new_user()
        v = on_tail(uid)
        iid = v["task"]["instance_id"]
        with Session() as db:
            v = orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="submit", instance_id=iid,
                                                             answer=lab_pick(db, iid, True)))
        rev = v["revision"]
        with Session() as db:
            run = db.get(TeachingRun, v["run_id"])
            did = run.state["prepared"]["decision"]
            decisions._claim(db, did)
            inp = decisions.full_input(db.get(TeachingDecision, did))
        card = next(c for c in inp["candidates"] if c["id"] == "cand-op-insertAtHead-fill_blank")
        pick = {"schema_version": "1", "action": "practice", "candidate_id": card["id"], "target_kc": None,
                "hypotheses": [], "evidence_ids": [], "reason_code": "practice_gap", "reason": "A gap.",
                "expected_observation": "solves_it"}
        res = run_threads([late(lambda db: decisions.finish(db, did, planner.Result(output=pick, called=True)), i),
                           late(lambda db: orch.act(db, uid, v["run_id"], ActionRequest(
                               request_id=str(uuid.uuid4()), revision=rev, action="next")), i + 1)])
        with Session() as db:
            run = db.get(TeachingRun, v["run_id"])
            row = db.get(TeachingDecision, did)
            issued = db.execute(select(TeachingEvent.instance_id).where(
                TeachingEvent.run_id == run.id, TeachingEvent.kind == "item_issued")
                .order_by(TeachingEvent.seq)).scalars().all()
            built = db.execute(select(TeachingEvent.instance_id).where(
                TeachingEvent.decision_id == did, TeachingEvent.kind == "candidate_prepared")).scalars().all()
            on_screen = db.get(TeachingInstance, run.state["instance"])
            waiting = count(db, TeachingInstance, run_id=run.id, status="prepared")
            ok = (gap_free(db, uid) and all(r[0] == "ok" for r in res) and len(issued) == 2
                  and run.revision == rev + 1 and waiting == 0)
            if row.status == "executed":
                ok = ok and built == [on_screen.id] and on_screen.item_key == "op:insertAtHead:fill_blank"
            elif row.status == "superseded":                # the rule's item, built under the same decision
                fell = count(db, TeachingEvent, decision_id=did, kind="fallback_used")
                ok = (ok and built == [on_screen.id] and on_screen.item_key == "op:insertAtTail:fill_blank"
                      and fell == 1 and row.executor == "rule" and row.fallback_reason == "not_ready")
            else:
                ok = False
        outcomes.append(row.status)
        if not ok:
            bad.append((row.status, [r[0] for r in res], len(issued), waiting))
    check("prepared: one item on screen, the one built or the rule's (both orders seen)",
          not bad and {"executed", "superseded"} <= set(outcomes),
          f"{ {s: outcomes.count(s) for s in set(outcomes)} } bad={bad}")

    agent_run = on_tail(new_user())["run_id"]               # the agent was asked for the first item
    settings.tutor_agent_policy = "rule"
    rule_run = on_tail(new_user())["run_id"]                # the rule decided it: nothing was asked
    null = text("SELECT count(*) FROM teaching_decisions WHERE run_id=:r AND input IS NULL")
    with Session() as db:
        nulls = [db.execute(null, {"r": r}).scalar() for r in (agent_run, rule_run)]
        used = [decisions.used(db, r) for r in (agent_run, rule_run)]
    check("json_null: an empty field is SQL NULL; the budget counts the planner's decisions only",
          nulls[0] == 0 and nulls[1] >= 1 and used == [1, 0], f"input IS NULL={nulls} used={used}")


def lesson_races(Session, new_user, run_threads, count) -> None:
    """TA6.5: a lesson is the regular game. Opening one and its course record, raced."""
    from app.models import Mastery, QuestionAttempt
    from app.models.teaching import TeachingAssignment, TeachingEvent, TeachingInstance, TeachingRun
    from app.services.teaching import grading
    from app.services.teaching import orchestrator as orch
    from app.services.teaching.contracts import ActionRequest, CreateRun

    settings.tutor_agent_policy = "rule"                  # Group A: the game's own rules, no model

    def lesson_body(request_id=None):
        return CreateRun(request_id=request_id or str(uuid.uuid4()), intent="lesson",
                         focus={"operation": "insertAtHead"})

    # assignment: a new student, the first lesson from 6 tabs at once
    uid = new_user()
    res = run_threads([lambda db: orch.open_run(db, uid, lesson_body())] * 6)
    with Session() as db:
        n_assigned = count(db, TeachingAssignment, user_id=uid)
        n_runs = count(db, TeachingRun, user_id=uid)
    ids = {r[1]["run_id"] for r in res if r[0] == "ok"}
    check("assignment: 6 first opens = one stored policy, one lesson, every tab on it",
          n_assigned == 1 and n_runs == 1 and len(ids) == 1 and all(r[0] == "ok" for r in res),
          f"assignments={n_assigned} runs={n_runs} kinds={[r if r[0] == 'error' else r[0] for r in res]}")

    # lesson_open: another plan is active; the unit card from 6 tabs, 3 of them one request
    uid = new_user()
    with Session() as db:
        old = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4())))["run_id"]
    same = str(uuid.uuid4())
    res = run_threads([lambda db: orch.open_run(db, uid, lesson_body(same))] * 3
                      + [lambda db: orch.open_run(db, uid, lesson_body())] * 3)
    with Session() as db:
        runs = db.execute(select(TeachingRun).where(TeachingRun.user_id == uid)).scalars().all()
        ended = count(db, TeachingEvent, run_id=old, kind="run_ended")
    ids = {r[1]["run_id"] for r in res if r[0] == "ok"}
    check("lesson_open: 6 opens at once = no error, one new lesson, the old plan ended once",
          all(r[0] == "ok" for r in res) and len(ids) == 1 and old not in ids and len(runs) == 2
          and sum(r.status == "active" for r in runs) == 1 and ended == 1,
          f"kinds={[r if r[0] == 'error' else r[0] for r in res]} lessons={len(ids)} runs={len(runs)} ended={ended}")

    # lesson_attempt: a closing answer from 5 tabs (5 requests), then one resent 5 times
    uid = new_user()
    with Session() as db:
        v = orch.open_run(db, uid, lesson_body())
    with Session() as db:
        v = orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                         action="start"))

    def right_answer(view):
        """The open step's right answer, and whether it closes the question."""
        with Session() as db:
            priv = db.get(TeachingInstance, view["task"]["instance_id"]).private_grading
            progress = db.get(TeachingRun, view["run_id"]).state["progress"]
        if priv["qtype"] != "fill_blank":
            return None, False
        target = grading.open_target(priv, progress)
        last = [s for s in priv["order"] if s not in (progress.get("solved") or {})] == [target]
        return {"kind": "blank", "slot_id": target, "option_id": priv["slots"][target]["answer"]}, last

    def to_closing(view):
        while True:
            ans, last = right_answer(view)
            if ans is None or last:
                return view, ans
            with Session() as db:
                view = orch.act(db, uid, view["run_id"], ActionRequest(
                    request_id=str(uuid.uuid4()), revision=view["revision"], action="submit",
                    instance_id=view["task"]["instance_id"], answer=ans))

    def attempts(db):
        return db.execute(select(func.count()).select_from(QuestionAttempt)
                          .join(TeachingRun, TeachingRun.course_session_id == QuestionAttempt.session_id)
                          .where(TeachingRun.user_id == uid)).scalar()

    v, ans = to_closing(v)
    if ans is None:
        check("lesson_attempt: the first lesson question is a fill-in", False, str((v.get("task") or {}).get("title")))
        return
    bodies = [ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"], action="submit",
                            instance_id=v["task"]["instance_id"], answer=ans) for _ in range(5)]
    res = run_threads([(lambda b: (lambda db: orch.act(db, uid, v["run_id"], b)))(b) for b in bodies])
    with Session() as db:
        first = attempts(db)
        m = db.execute(select(Mastery).where(Mastery.user_id == uid, Mastery.operation == "insertAtHead")).scalar_one()
        first_mastery = m.attempts
    kinds = [r[0] for r in res]
    check("lesson_attempt: 5 closing answers on one revision = one lands, one attempt, mastery once",
          kinds.count("ok") == 1 and kinds.count("conflict") == 4 and first == 1 and first_mastery == 1,
          f"kinds={[r if r[0] == 'error' else r[0] for r in res]} attempts={first} mastery.attempts={first_mastery}")

    view = next((r[1] for r in res if r[0] == "ok"), None)
    for _ in range(3):                                     # on to the next question (the same type kept)
        if view is None or view.get("screen") == "task":
            break
        with Session() as db:
            view = orch.act(db, uid, view["run_id"], ActionRequest(
                request_id=str(uuid.uuid4()), revision=view["revision"],
                action="stay" if "stay" in view["actions"] else "next"))
    v, ans = to_closing(view) if view is not None and view.get("screen") == "task" else (view, None)
    if ans is None:
        check("lesson_attempt: a second fill-in question to resend on", False,
              f"screen={(view or {}).get('screen')}")
        return
    body = ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"], action="submit",
                         instance_id=v["task"]["instance_id"], answer=ans)
    res = run_threads([lambda db: orch.act(db, uid, v["run_id"], body)] * 5)
    with Session() as db:
        second = attempts(db)
    kinds = [r[0] for r in res]
    check("lesson_attempt: one closing answer resent 5 times at once = 5 equal answers, one more attempt",
          kinds == ["ok"] * 5 and second == first + 1,
          f"kinds={[r if r[0] == 'error' else r[0] for r in res]} attempts={first}->{second}")


def lesson_decision_races(Session, new_user, run_threads, count, rounds: int = 8) -> None:
    """TA6.5 phase C: Group B's planner answers a wrong answer on a lesson question
    (contract v2) while the student answers again on the same revision."""
    from app.models.teaching import TeachingDecision, TeachingEvent, TeachingInstance, TeachingRun
    from app.services.teaching import decisions, grading, planner
    from app.services.teaching import orchestrator as orch
    from app.services.teaching.contracts import ActionRequest, CreateRun

    settings.tutor_agent_policy = "agent_memory"            # Group B; the planner is never called here
    settings.tutor_agent_model = "on"
    decisions.open_session = Session
    line = {"schema_version": "2", "action": "explain", "strategy": "consequence", "candidate_id": None,
            "target_kc": None, "hypotheses": [], "diagnosis": "unclear", "evidence_ids": [],
            "reason_code": "diagnose_hypothesis", "reason": "What the pick does.", "expected_observation": "",
            "delivery": {"title": "", "text": "Your pick leaves the list as it was on this board.", "question": None}}

    def pick(db, view, right):
        priv = db.get(TeachingInstance, view["task"]["instance_id"]).private_grading
        progress = db.get(TeachingRun, view["run_id"]).state["progress"]
        target = grading.open_target(priv, progress)
        slot = priv["slots"][target]
        oid = slot["answer"] if right else next(o for o in slot["labels"] if o != slot["answer"])
        return {"kind": "blank", "slot_id": target, "option_id": oid}

    outcomes, bad = [], []
    for i in range(rounds):
        uid = new_user()
        with Session() as db:
            v = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4()), intent="lesson",
                                                 focus={"operation": "insertAtHead"}))
        with Session() as db:                               # the first question asked ahead is not ready: the rule's
            v = orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="start"))
        if (v.get("task") or {}).get("kind") != "fill_blank":
            check("lesson_decision: the first lesson question is a fill-in", False, str((v.get("task") or {}).get("kind")))
            return
        iid = v["task"]["instance_id"]
        with Session() as db:
            v = orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="submit", instance_id=iid,
                                                             answer=pick(db, v, False)))
        rev = v["revision"]
        with Session() as db:
            did = db.get(TeachingRun, v["run_id"]).pending_decision_id
            right = pick(db, v, True)
            decisions._claim(db, did)                       # Mira's planner is writing
        late = (lambda fn, k: (lambda db: (time.sleep(0.05) if k % 2 else None, fn(db))[1]))
        res = run_threads([late(lambda db: decisions.finish(db, did, planner.Result(output=line, called=True)), i),
                           late(lambda db: orch.act(db, uid, v["run_id"], ActionRequest(
                               request_id=str(uuid.uuid4()), revision=rev, action="submit", instance_id=iid,
                               answer=right)), i + 1)])
        with Session() as db:
            run = db.get(TeachingRun, v["run_id"])
            row = db.get(TeachingDecision, did)
            ran = count(db, TeachingEvent, decision_id=did, kind="action_executed")
            ok = run.revision == rev + 1 and res[0][0] == "ok"
            if row.status == "executed":
                ok = (ok and res[1][0] == "conflict" and ran == 1 and row.executor == "agent"
                      and (run.state.get("turn") or {}).get("key") == "game_teach")
            elif row.status == "stale":
                ok = ok and res[1][0] == "ok" and ran == 0 and run.state["progress"]["solved"]
            else:
                ok = False
        outcomes.append(row.status)
        if not ok:
            bad.append((row.status, [r[0] if r[0] != "error" else r for r in res], run.revision - rev))
    check("lesson_decision: Mira's line or the student's next answer, never both (both orders seen)",
          not bad and {"executed", "stale"} <= set(outcomes),
          f"{ {s: outcomes.count(s) for s in set(outcomes)} } bad={bad}")


def agreed(Session, uid, body) -> dict:
    """What the page asks before work under way is closed: the fields that say the learner's yes."""
    from app.services.teaching import orchestrator as orch
    with Session() as db:
        try:
            orch.open_run(db, uid, body)
        except orch.Unfinished as e:
            return e.body["choices"]["go"]["send"]
    raise AssertionError("opened without asking")


def placement_races(Session, new_user, run_threads, count, rounds: int = 8) -> None:
    """TA6.6 phase B: a starting point found before a unit, and the unit chosen, raced."""
    from app.models import GameSession
    from app.models.teaching import TeachingEvent, TeachingInstance, TeachingRun
    from app.services.adaptive_lessons import TASKS
    from app.services.teaching import assessment, placement_first
    from app.services.teaching import orchestrator as orch
    from app.services.teaching.contracts import ActionRequest, CreateRun

    settings.tutor_agent_policy, settings.tutor_agent_placement = "rule", "first"

    def open_body(request_id=None):
        return CreateRun(request_id=request_id or str(uuid.uuid4()), intent="placement")

    def unit_body(request_id=None, **more):
        return CreateRun(request_id=request_id or str(uuid.uuid4()), intent="lesson",
                         focus={"operation": "insertAtHead"}, **more)

    def right(view):
        with Session() as db:
            priv = db.get(TeachingInstance, view["task"]["instance_id"]).private_grading
        own = TASKS[priv["task"]].answer if priv["source"] == "lab" else priv["answer"]
        return {"kind": "choice", "option_id": {v: k for k, v in (priv.get("ids") or {}).items()}.get(own, own)}

    def wrong(view):
        """A real wrong choice on one of the lab's questions."""
        with Session() as db:
            priv = db.get(TeachingInstance, view["task"]["instance_id"]).private_grading
        task = TASKS[priv["task"]]
        own = next(c["id"] for c in task.choices() if c["id"] not in (task.answer, "unsure"))
        return {"kind": "choice", "option_id": {v: k for k, v in (priv.get("ids") or {}).items()}.get(own, own)}

    def submit(view, answer):
        return ActionRequest(request_id=str(uuid.uuid4()), revision=view["revision"], action="submit",
                             instance_id=view["task"]["instance_id"], answer=answer)

    def at_question(uid, n):
        """A run whose question n is on screen."""
        with Session() as db:
            v = orch.open_run(db, uid, open_body())
        with Session() as db:
            v = orch.act(db, uid, v["run_id"], ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"],
                                                             action="start"))
        for _ in range(n - 1):
            body = submit(v, right(v))
            with Session() as db:
                v = orch.act(db, uid, v["run_id"], body)
        return v

    def story(uid):
        """What must hold after any race: one attempt, the state equal to its facts, nothing open."""
        with Session() as db:
            (at,) = placement_first.history(db, uid, "singly", "agent_practice")
            run = db.execute(select(TeachingRun).where(TeachingRun.user_id == uid)).scalar_one()
            open_items = db.execute(select(func.count()).select_from(TeachingInstance).where(
                TeachingInstance.user_id == uid, TeachingInstance.status.in_(("issued", "shown")))).scalar()
            return {"attempt": at, "run": run, "open": open_items, "lessons": count(db, GameSession, user_id=uid),
                    "ended": count(db, TeachingEvent, user_id=uid, kind="placement_ended"),
                    "chosen": count(db, TeachingEvent, user_id=uid, kind="unit_chosen"),
                    "answers": count(db, TeachingEvent, user_id=uid, kind="probe_answered")}

    def kinds_of(res):
        return [r if r[0] == "error" else r[0] for r in res]

    # opened from 6 tabs at once, 3 of them one request
    uid, same = new_user(), str(uuid.uuid4())
    res = run_threads([lambda db: orch.open_run(db, uid, open_body(same))] * 3
                      + [lambda db: orch.open_run(db, uid, open_body())] * 3)
    ids, now = {r[1]["run_id"] for r in res if r[0] == "ok"}, story(uid)
    check("placement: 6 opens at once = one run, one attempt, every tab on it",
          all(r[0] == "ok" for r in res) and len(ids) == 1 and now["attempt"]["id"] == now["run"].state["attempt"]["id"]
          and now["lessons"] == 0, f"kinds={kinds_of(res)} runs={len(ids)} course sessions={now['lessons']}")

    # one question, 5 answers on one revision
    uid = new_user()
    v = at_question(uid, 2)
    bodies = [submit(v, right(v)) for _ in range(5)]
    res = run_threads([(lambda b: (lambda db: orch.act(db, uid, v["run_id"], b)))(b) for b in bodies])
    now, kinds = story(uid), kinds_of(res)
    check("placement: 5 answers to one question on one revision = one lands, one answer in the log",
          kinds.count("ok") == 1 and kinds.count("conflict") == 4 and now["answers"] == 2
          and len(now["run"].state["attempt"]["log"]) == 2 and now["run"].state["attempt"]["log"] == now["attempt"]["log"],
          f"kinds={kinds} answers={now['answers']}")

    # a unit chosen from 6 tabs while a question is open, 3 of them one request
    uid, same = new_user(), str(uuid.uuid4())
    v = at_question(uid, 3)
    send = agreed(Session, uid, unit_body())
    res = run_threads([lambda db: orch.open_run(db, uid, unit_body(same, **send))] * 3
                      + [lambda db: orch.open_run(db, uid, unit_body(**send))] * 3)
    ids, now = {r[1]["run_id"] for r in res if r[0] == "ok"}, story(uid)
    check("placement: a unit chosen from 6 tabs = the same run, one outcome, one lesson",
          all(r[0] == "ok" for r in res) and ids == {v["run_id"]} and now["ended"] == now["chosen"] == now["lessons"] == 1
          and now["run"].objective == "lesson:front" and now["open"] == 0
          and now["attempt"]["outcome"]["exit"]["reason"] == "chose_unit",
          f"kinds={kinds_of(res)} outcomes={now['ended']} chosen={now['chosen']} course sessions={now['lessons']}")

    # an answer and a unit chosen at the same moment
    seen, bad = [], []
    for i in range(rounds):
        uid = new_user()
        v = at_question(uid, 2)
        body, send = submit(v, right(v)), agreed(Session, uid, unit_body())
        late = (lambda fn, k: (lambda db: (time.sleep(0.03) if k % 2 else None, fn(db))[1]))
        res = run_threads([late(lambda db: orch.act(db, uid, v["run_id"], body), i),
                           late(lambda db: orch.open_run(db, uid, unit_body(**send)), i + 1)])
        now = story(uid)
        landed = res[0][0] == "ok"
        out = now["attempt"]["outcome"]
        ok = (res[1][0] == "ok" and res[0][0] in ("ok", "conflict") and now["ended"] == now["chosen"] == 1
              and now["lessons"] == 1 and now["open"] == 0 and now["run"].state["attempt"]["status"] == "ended"
              and len(out["log"]) == now["answers"] == (2 if landed else 1)
              and out["left_open"] == ("lab:D2" if landed else "pb:P01"))
        seen.append("answer first" if landed else "unit first")
        if not ok:
            bad.append((kinds_of(res), now["ended"], now["chosen"], now["answers"], out["left_open"]))
    check("placement: an answer and a unit chosen at once = one outcome, whichever was first (both orders seen)",
          not bad and set(seen) == {"answer first", "unit first"}, f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")

    # the second miss (it ends the questions) and the correction of the first one at the same moment
    seen, bad = [], []
    for i in range(rounds):
        uid = new_user()
        v = at_question(uid, 1)
        first, body = v["task"]["instance_id"], submit(v, wrong(v))
        with Session() as db:
            v = orch.act(db, uid, v["run_id"], body)
        body = submit(v, wrong(v))
        res = run_threads([late(lambda db: orch.act(db, uid, v["run_id"], body), i),
                           late(lambda db: assessment.invalidate(db, [first], reason="race", by="check"), i + 1)])
        now = story(uid)
        with Session() as db:
            answered, corrected = (db.execute(select(func.max(TeachingEvent.seq)).where(
                TeachingEvent.user_id == uid, TeachingEvent.kind == kind)).scalar()
                for kind in ("probe_answered", "evidence_invalidated"))
            on = db.get(TeachingInstance, now["run"].state["instance"]) if now["run"].state.get("instance") else None
        ok = [r[0] for r in res] == ["ok", "ok"] and [e["withdrawn"] for e in now["attempt"]["log"]] == [True, False]
        if corrected < answered:                       # known when the route went on: one miss is no reason to stop
            ok = (ok and now["attempt"]["status"] == "running" and now["ended"] == 0 and on.item_key == "pb:P01"
                  and now["run"].state["attempt"]["log"] == now["attempt"]["log"])
        else:
            ok = (ok and now["attempt"]["status"] == "ended" and now["ended"] == 1 and on is None
                  and now["attempt"]["outcome"]["exit"]["reason"] == "missing_prerequisite")
        seen.append("correction first" if corrected < answered else "answer first")
        if not ok:
            bad.append((kinds_of(res), seen[-1], now["attempt"]["status"], now["ended"], on and on.item_key))
    check("withdrawn: the second miss and the correction of the first at once = what is on record first decides "
          "(both orders seen)", not bad and set(seen) == {"correction first", "answer first"},
          f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")
    settings.tutor_agent_placement = "off"


def path_races(Session, new_user, run_threads, count, rounds: int = 8) -> None:
    """TA6.6 phases E to G: Mira's next steps, raced: her suggestion followed, the question she
    chose against the learner's own next move, a check answered twice, a question withdrawn."""
    from types import SimpleNamespace

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "tests"))
    from path_walk import _own
    from test_teaching_events import answer                     # the right answer, from the server's own key

    from app.models.teaching import (LearnerProfile, LearningEvidence, TeachingDecision, TeachingEvent, TeachingInstance,
                                     TeachingRun)
    from app.services.teaching import assessment, decisions, next_step, pathway, planner, projection, sandbox, teacher_path
    from app.services.teaching import orchestrator as orch
    from app.services.teaching.contracts import ActionRequest, CreateRun, PathAsk

    settings.tutor_agent_placement, settings.tutor_agent_map, settings.tutor_agent_path = "first", "open", "on"
    settings.tutor_agent_policy, settings.tutor_agent_model = "rule", "on"
    decisions.open_session = Session

    def rid():
        return str(uuid.uuid4())

    def go(uid, v, action, **more):
        with Session() as db:
            return orch.act(db, uid, v["run_id"], ActionRequest(request_id=rid(), revision=v["revision"], action=action, **more))

    def pick(v, right=True):
        with Session() as db:
            s = SimpleNamespace(db=db, view=v)
            if db.get(TeachingInstance, v["task"]["instance_id"]).private_grading["source"] in ("ub", "pb"):
                return _own(s, right)
            return answer(s, right)

    def submit(uid, v, right=True):
        return go(uid, v, "submit", instance_id=v["task"]["instance_id"], answer=pick(v, right))

    def to_result(uid, v):
        while v["screen"] in ("task", "help"):
            v = submit(uid, v) if v["screen"] == "task" else go(uid, v, "continue")
        return v

    def lesson(uid, operation="insertAtHead"):
        with Session() as db:
            v = orch.open_run(db, uid, CreateRun(request_id=rid(), intent="lesson", focus={"operation": operation}))
        return go(uid, v, "start")

    def placed(uid):
        """A starting point found, one question about where to stop missed: she suggests an exercise."""
        with Session() as db:
            v = orch.open_run(db, uid, CreateRun(request_id=rid(), intent="placement"))
        v, n = go(uid, v, "start"), 0
        while v["screen"] == "task":
            n += 1
            v = submit(uid, v, right=n != 4)
        return v

    def after_a_miss(uid):
        """The first question missed once and put right: a check on the same skill comes next."""
        v = submit(uid, lesson(uid, "insertAtTail"), right=False)      # in Unit 1 the first line has no question that could check it
        return to_result(uid, v)

    def shown(db, uid):
        return db.execute(select(TeachingInstance).where(TeachingInstance.user_id == uid, TeachingInstance.issued_at.is_not(None))
                          .order_by(TeachingInstance.issued_at)).scalars().all()

    def whole(uid):
        """What must hold after any race: the facts are numbered without a gap, the profile and its
        evidence equal a replay, no question but the one on screen is open, nothing is waiting."""
        with Session() as db:
            seqs = db.execute(select(TeachingEvent.seq).where(TeachingEvent.user_id == uid).order_by(TeachingEvent.seq)).scalars().all()
            r = projection.check(db, db.execute(select(LearnerProfile).where(LearnerProfile.user_id == uid)).scalar_one())
            opened = [i.id for i in shown(db, uid) if i.status in ("issued", "shown")]
            on = [x.state.get("instance") for x in db.execute(select(TeachingRun).where(
                TeachingRun.user_id == uid, TeachingRun.active_slot == "1")).scalars() if x.state.get("screen") == "task"]
            named = [x["served"]["as_named"] for x in teacher_path.read(db, uid)["steps"] if x["served"]]
            bad = []
            if seqs != list(range(1, len(seqs) + 1)):
                bad.append("gap in the facts")
            if not r["state_equal"] or r["evidence_missing"] or r["evidence_extra"]:
                bad.append(f"replay {r}")
            if set(opened) - set(on):
                bad.append(f"left open {opened} on screen {on}")
            if False in named:
                bad.append("another question than the one named")
            return bad

    def late(fn, k):
        return lambda db: (time.sleep(0.02 * (1 + k // 2 % 4 * 4)) if k % 2 else None, fn(db))[1]

    def kinds(res):
        return [r[0] if r[0] != "error" else r for r in res]

    def at_seq(db, uid, kind, instance=None):
        q = select(func.max(TeachingEvent.seq)).where(TeachingEvent.user_id == uid, TeachingEvent.kind == kind)
        return db.execute(q if instance is None else q.where(TeachingEvent.instance_id == instance)).scalar() or 0

    # Group A, a result with two ways on: pressed in two tabs at the same moment
    bad, seen = [], []
    for i in range(rounds):
        uid = new_user()
        v = after_a_miss(uid)
        res = run_threads([late(lambda db, a=a: orch.act(db, uid, v["run_id"], ActionRequest(
            request_id=rid(), revision=v["revision"], action=a)), i + n) for n, a in enumerate(("next", "instead"))])
        with Session() as db:
            q = shown(db, uid)
            what = (q[-1].private_grading.get("path") or {}).get("for")
        seen.append(what)
        if sorted(kinds(res)) != ["conflict", "ok"] or len(q) != 2 or whole(uid):
            bad.append((kinds(res), len(q), whole(uid)))
    check("path: her suggestion and the other way pressed at the same moment = one of the two, one question "
          "(both seen)", not bad and {"check", "continue"} <= set(seen), f"{ {k: seen.count(k) for k in set(seen)} } bad={bad[:2]}")

    # the suggestion on the map from 6 tabs, 3 of them one request; on a busy machine some read the map
    # only after another one has opened the lesson
    bad, real_map = [], pathway.for_map

    def held_up(*a, **k):
        time.sleep(random.choice([0, 0, .03, .08]))
        out = real_map(*a, **k)
        time.sleep(random.choice([0, 0, .03]))
        return out
    for _ in range(rounds):
        uid = new_user()
        placed(uid)
        with Session() as db:
            page, before = orch.path(db, uid), len(shown(db, uid))
        step, same = page["mira"]["moves"][0], rid()

        def press(db, request_id=None):
            return orch.open_run(db, uid, CreateRun(request_id=request_id or rid(), intent="lesson", focus={"operation": step["operation"]},
                                                    receipt=page["receipt"], choice=step.get("choice"), card=step.get("card")))
        pathway.for_map = held_up
        try:
            res = run_threads([lambda db: press(db, same)] * 3 + [lambda db: press(db)] * 3)
        finally:
            pathway.for_map = real_map
        with Session() as db:
            q = shown(db, uid)
            runs = {r[1]["run_id"] for r in res if r[0] == "ok"}
            card = next_step.handle((q[-1].private_grading.get("path") or {}).get("id"))       # as a page names it
        if not all(r[0] == "ok" for r in res) or len(runs) != 1 or len(q) != before + 1 or card != step["card"] or whole(uid):
            bad.append(f"kinds={kinds(res)} questions={len(q) - before} card={card} named={step.get('card')} {whole(uid)}")
    check("path: her suggestion on the map pressed from 6 tabs, some of them held up = one lesson, one question, the one she named",
          not bad, f"{rounds} rounds bad={bad[:2]}")

    # a check answered wrong in five tabs: one answer, and no second try in any of them
    uid = new_user()
    v = go(uid, after_a_miss(uid), "next")                                        # the check she suggested
    iid = v["task"]["instance_id"]
    wrong = pick(v, right=False)
    res = run_threads([lambda db: orch.act(db, uid, v["run_id"], ActionRequest(
        request_id=rid(), revision=v["revision"], action="submit", instance_id=iid, answer=wrong))] * 5)
    with Session() as db:
        n = count(db, LearningEvidence, instance_id=iid, is_primary=True)
        closed = count(db, TeachingEvent, instance_id=iid, kind="item_closed")
    check("path: a check answered from 5 tabs = one answer, closed once", kinds(res).count("ok") == 1 and closed == 1 and n >= 1
          and not whole(uid), f"kinds={kinds(res)} evidence={n} closed={closed} {whole(uid)}")

    # the question behind a check is found faulty while the learner presses Next to that check
    bad, seen = [], []
    for i in range(rounds):
        uid = new_user()
        v = after_a_miss(uid)
        with Session() as db:
            first = shown(db, uid)[0].id

        def faulty(db):
            assessment.invalidate(db, [first], reason="the board was wrong", by="teacher")
            db.commit()
        res = run_threads([late(faulty, i), late(lambda db: orch.act(db, uid, v["run_id"], ActionRequest(
            request_id=rid(), revision=v["revision"], action="next")), i + 1)])
        with Session() as db:
            q = shown(db, uid)
            open_ = [x["id"] for x in teacher_path.read(db, uid)["skills"] if x["open"]]
            what = (q[-1].private_grading.get("path") or {}).get("for")
            corrected_first = at_seq(db, uid, "evidence_invalidated") < at_seq(db, uid, "item_issued", q[-1].id)
            fell = count(db, TeachingEvent, user_id=uid, kind="suggestion_dropped")
        seen.append(corrected_first)
        if kinds(res) != ["ok", "ok"] or len(q) != 2 or open_ or whole(uid) or (what == "check") == corrected_first or fell != corrected_first:
            bad.append((kinds(res), len(q), what, corrected_first, fell, open_, whole(uid)))
    check("path: a withdrawn question and the Next that rests on it at the same moment = both land; withdrawn first, the check is "
          "dropped once and another question comes; else the check was on screen already (both orders seen)",
          not bad and len(set(seen)) == 2, f"withdrawn first: {seen.count(True)} of {len(seen)} bad={bad[:2]}")

    # the same Next sent five times, and three more tabs on that page, after the question behind the check was withdrawn
    uid = new_user()
    v = after_a_miss(uid)
    with Session() as db:
        assessment.invalidate(db, [shown(db, uid)[0].id], reason="the board was wrong", by="teacher")
    same = rid()
    res = run_threads([lambda db: orch.act(db, uid, v["run_id"], ActionRequest(request_id=same, revision=v["revision"], action="next"))] * 5)
    tabs = run_threads([lambda db: orch.act(db, uid, v["run_id"], ActionRequest(request_id=rid(), revision=v["revision"], action="next"))] * 3)
    with Session() as db:
        q, fell = shown(db, uid), count(db, TeachingEvent, user_id=uid, kind="suggestion_dropped")
        what = (q[-1].private_grading.get("path") or {}).get("for")
    got = [r[1]["task"]["instance_id"] for r in res if r[0] == "ok" and r[1].get("task")]
    check("path: one Next sent 5 times and from 3 more tabs after a withdrawal = dropped once, one question, the same in every answer",
          kinds(res) == ["ok"] * 5 and kinds(tabs) == ["conflict"] * 3 and len(q) == 2 and fell == 1 and what != "check" and set(got) == {q[-1].id} and not whole(uid),
          f"kinds={kinds(res)} {kinds(tabs)} questions={len(q)} dropped={fell} for={what} {whole(uid)}")

    # the question that was prepared is itself found faulty while the learner presses Next to it
    bad, seen = [], []
    for i in range(rounds):
        uid = new_user()
        v = after_a_miss(uid)
        with Session() as db:
            ready = db.get(TeachingRun, v["run_id"]).state["prepared"]["instance"]
        res = run_threads([late(lambda db: assessment.invalidate(db, [ready], reason="two right answers", by="teacher"), i),
                           late(lambda db: orch.act(db, uid, v["run_id"], ActionRequest(request_id=rid(), revision=v["revision"], action="next")), i + 1)])
        with Session() as db:
            q, fell = shown(db, uid), count(db, TeachingEvent, user_id=uid, kind="suggestion_dropped")
            corrected_first = at_seq(db, uid, "evidence_invalidated") < at_seq(db, uid, "item_issued", q[-1].id)
        seen.append(corrected_first)
        if kinds(res) != ["ok", "ok"] or len(q) != 2 or (q[-1].id == ready) == corrected_first or fell != corrected_first or whole(uid):
            bad.append((kinds(res), len(q), q[-1].id == ready, corrected_first, fell, whole(uid)))
    check("path: the prepared question itself withdrawn and the Next to it at the same moment = never given after the withdrawal, "
          "another one comes (both orders seen)", not bad and len(set(seen)) == 2, f"withdrawn first: {seen.count(True)} of {len(seen)} bad={bad[:2]}")

    # Group B: what her planner chose lands while a question is found faulty: the one it rests on, then another one
    settings.tutor_agent_policy = "agent_memory"

    def she_was_asked(uid, *, other: bool):
        """Right after a hint, and her planner has the question what comes next: (the page, the question the hint was
        in or, with `other`, one of the starting point's, how many questions there were before, the decision, her
        answer: the check that rests on the hint). A text instead: it did not get that far."""
        if other:
            placed(uid)
        v = lesson(uid, "insertAtTail")
        with Session() as db:
            first = shown(db, uid)[0 if other else -1].id
            asked_before = len(shown(db, uid)) - 1
        v = go(uid, v, "help", instance_id=v["task"]["instance_id"])
        with Session() as db:                                                     # her line about it: the rule's, she is not asked here
            for row in db.execute(select(TeachingDecision).where(TeachingDecision.run_id == v["run_id"],
                                                                 TeachingDecision.status == "requested")).scalars().all():
                decisions._claim(db, row.id)
                decisions.finish(db, row.id, planner.Result(error="timeout", called=True))
        with Session() as db:
            v = orch.view(db, orch.owned_run(db, uid, v["run_id"]))
        v = to_result(uid, v)
        if "stay" in v["actions"]:
            v = go(uid, v, "stay")
        with Session() as db:
            did = db.execute(select(TeachingDecision.id).where(TeachingDecision.run_id == v["run_id"], TeachingDecision.kind == "between",
                                                               TeachingDecision.status == "requested")).scalars().first()
            if did is None:
                return f"nobody was asked: {v['screen']}"
            decisions._claim(db, did)
            sent = decisions.full_input(db.get(TeachingDecision, did))
        want = next((c for c in sent["candidates"] if c["for"] == "check" and "after_help" in c["reasons"]), None)
        if want is None:
            return f"no check to choose: {[(c['for'], c['reasons']) for c in sent['candidates']]}"
        said = dict(sandbox.next_choice(sent), decision="check", candidate_id=want["id"], target_kc=want.get("skill"),
                    reason_code="after_help", evidence_ids=[], expected_observation=want["expect"])
        return v, first, asked_before, did, said

    def found_faulty(iid):
        return lambda db: assessment.invalidate(db, [iid], reason="the board was wrong", by="teacher")

    bad, seen, bad_other, seen_other = [], [], [], []
    for i in range(2 * rounds):
        other = i >= rounds
        uid = new_user()
        got = she_was_asked(uid, other=other)
        if isinstance(got, str):
            (bad_other if other else bad).append(got)
            continue
        v, first, asked_before, did, said = got
        res = run_threads([late(lambda db: decisions.finish(db, did, planner.Result(output=said, called=True)), i), late(found_faulty(first), i + 1)])
        with Session() as db:
            row = db.get(TeachingDecision, did)
            status, kept, asked = row.status, bool(row.proposal), db.get(TeachingRun, v["run_id"]).revision
        (seen_other if other else seen).append(status)
        after, press = [None, None], rid()
        for n in range(2):                                                        # Next, and the same Next again
            with Session() as db:
                body = ActionRequest(request_id=press, revision=asked, action="next")
                after[n] = orch.act(db, uid, v["run_id"], body)["task"]["instance_id"]
        with Session() as db:
            q, fell = shown(db, uid), count(db, TeachingEvent, user_id=uid, kind="suggestion_dropped")
            on = q[-1].private_grading.get("path") or {}
            left = count(db, TeachingDecision, user_id=uid, status="requested") + count(db, TeachingDecision, user_id=uid, status="calling")
        if other:                                                                 # nothing it rests on changed: it is used, whichever landed first
            if (res[0][0], res[1][0]) != ("ok", "ok") or status != "executed" or fell or len(q) != asked_before + 2 \
                    or on.get("reasons", [None])[0] != "after_help" or after[0] != after[1] or left or whole(uid):
                bad_other.append((status, kinds(res), fell, len(q), on.get("reasons"), left, whole(uid)))
            continue
        if (res[0][0], res[1][0]) != ("ok", "ok") or status not in ("executed", "stale") or not kept or fell != 1 or len(q) != 2 \
                or "after_help" in on.get("reasons", []) or after[0] != after[1] or left or whole(uid):
            bad.append((status, kinds(res), kept, fell, len(q), on.get("reasons"), left, whole(uid)))
    check("path: Group B's choice and the withdrawal of what it rests on at the same moment = her answer is kept, the check never comes, "
          "dropped once (both orders seen)", not bad and set(seen) == {"executed", "stale"},
          f"{ {k: seen.count(k) for k in set(seen)} } bad={bad[:2]}")
    check("path: Group B's choice and the withdrawal of a question it does not rest on at the same moment = her choice is used",
          not bad_other and len(seen_other) == rounds, f"{len(seen_other)} rounds bad={bad_other[:2]}")

    # Group B: all three at once: her planner's answer, the withdrawal of what it rests on, and the learner's Next
    bad, seen = [], []
    for i in range(2 * rounds):
        uid = new_user()
        got = she_was_asked(uid, other=False)
        if isinstance(got, str):
            bad.append(got)
            continue
        v, first, _n, did, said = got
        with Session() as db:
            rev = db.get(TeachingRun, v["run_id"]).revision
        three = [lambda db: decisions.finish(db, did, planner.Result(output=said, called=True)), found_faulty(first),
                 lambda db: orch.act(db, uid, v["run_id"], ActionRequest(request_id=rid(), revision=rev, action="next"))]
        hold = random.Random(i).sample([0.0, 0.012, 0.024], 3)                    # another one is first each time
        res = run_threads([(lambda db, f=f, s=s: (time.sleep(s), f(db))[1]) for f, s in zip(three, hold)])
        with Session() as db:
            row, q = db.get(TeachingDecision, did), shown(db, uid)
            fell = count(db, TeachingEvent, user_id=uid, kind="suggestion_dropped")
            left = count(db, TeachingDecision, user_id=uid, status="requested") + count(db, TeachingDecision, user_id=uid, status="calling")
            at = {k: db.execute(select(func.max(TeachingEvent.seq)).where(TeachingEvent.user_id == uid, TeachingEvent.kind == k)).scalar()
                  for k in ("item_issued", "evidence_invalidated")}
            on = q[-1].private_grading.get("path") or {}
        rests = "after_help" in on.get("reasons", [])
        seen.append((row.status, "Next first" if at["item_issued"] < at["evidence_invalidated"] else "withdrawal first"))
        if [r[0] for r in res] != ["ok"] * 3 or len(q) != 2 or left or fell > 1 or not row.proposal or whole(uid) \
                or row.status not in ("executed", "stale", "superseded") or (rests and at["item_issued"] > at["evidence_invalidated"]):
            bad.append((row.status, kinds(res), len(q), left, fell, on.get("reasons"), at, whole(uid)))
    check("path: Group B's choice, the withdrawal of what it rests on and the learner's Next at the same moment = one question, nothing "
          "from the withdrawn one after the withdrawal, no decision left waiting (both orders seen)",
          not bad and len({x[1] for x in seen}) == 2, f"{ {k: seen.count(k) for k in sorted(set(seen))} } bad={bad[:2]}")

    # Group B: what her planner chose lands while the learner presses Next
    bad, seen = [], []
    for i in range(rounds):
        uid = new_user()
        v = lesson(uid)
        while v["screen"] == "task":                                              # right to the end: no line of hers to wait for
            v = submit(uid, v)
        if "stay" in v["actions"]:
            v = go(uid, v, "stay")
        with Session() as db:
            row = db.execute(select(TeachingDecision).where(TeachingDecision.run_id == v["run_id"], TeachingDecision.kind == "between",
                                                            TeachingDecision.status == "requested")).scalars().first()
            did = row.id if row is not None else None
            if did is None:
                bad.append(("nobody was asked", v["screen"]))
                continue
            decisions._claim(db, did)
            sent = decisions.full_input(db.get(TeachingDecision, did))
        cards = [c for c in sent["candidates"] if c["for"] in ("check", "practice", "continue")]
        want = cards[-1]
        said = dict(sandbox.next_choice(sent), decision=want["for"], candidate_id=want["id"], target_kc=want.get("skill"),
                    reason_code=want["reasons"][0], evidence_ids=[], expected_observation=want["expect"])
        with Session() as db:
            rev = db.get(TeachingRun, v["run_id"]).revision
        res = run_threads([late(lambda db: decisions.finish(db, did, planner.Result(output=said, called=True)), i),
                           late(lambda db: orch.act(db, uid, v["run_id"], ActionRequest(request_id=rid(), revision=rev, action="next")), i + 1)])
        with Session() as db:
            row, q = db.get(TeachingDecision, did), shown(db, uid)
            left = count(db, TeachingDecision, user_id=uid, status="requested")
            on = q[-1].private_grading.get("path") or {}
        seen.append(row.status)
        ok = res[0][0] == "ok" and res[1][0] != "error" and left <= 1 and not whole(uid)
        if row.status == "executed":                                              # hers first: it is ready, or already on screen
            ok = ok and (len(q) == 1 or on.get("id") == want["id"] or on.get("item") == want.get("item"))
        else:                                                                     # Next first: the rule's own, hers is not used
            ok = ok and row.status in ("superseded", "stale") and res[1][0] == "ok" and len(q) == 2
        if not ok:
            bad.append((row.status, kinds(res), len(q), left, whole(uid)))
    check("path: Group B's choice and the learner's Next at the same moment = one question, hers or the rule's, never both "
          "(both orders seen)", not bad and len(seen) == rounds and {"executed"} < set(seen), f"{ {k: seen.count(k) for k in set(seen)} } bad={bad[:2]}")

    # Group B: a learner from before the switch opens the map in 6 tabs: the planner is asked once
    settings.tutor_agent_path = "off"
    uid = new_user()
    placed(uid)
    settings.tutor_agent_path = "on"
    same = rid()
    with Session() as db:
        before = orch.path(db, uid)
    res = run_threads([lambda db: orch.ask_path(db, uid, PathAsk(request_id=same))] * 3
                      + [lambda db: orch.ask_path(db, uid, PathAsk(request_id=rid()))] * 3 + [lambda db: orch.path(db, uid)] * 3)
    with Session() as db:
        n = count(db, TeachingDecision, user_id=uid, kind="path")
    check("path: a returning learner's map in 6 tabs = the planner is asked once", (before.get("next") or {}).get("ask") is True
          and all(r[0] == "ok" for r in res) and n == 1, f"ask={(before.get('next') or {}).get('ask')} kinds={kinds(res)} asked={n}")
    settings.tutor_agent_policy, settings.tutor_agent_path = "rule", "off"


def map_races(Session, new_user, run_threads, count, rounds: int = 8) -> None:
    """TA6.6 phases C and D: units opened on the open map, work left for another unit, and the
    learning profile on screen beside them, raced."""
    from app.models import GameSession, QuestionAttempt
    from app.models.teaching import LearnerProfile, TeachingEvent, TeachingInstance, TeachingRun
    from app.services.adaptive_lessons import TASKS as LAB_TASKS
    from app.services.teaching import assessment, course, grading, placement_first, projection
    from app.services.teaching import orchestrator as orch
    from app.services.teaching.contracts import ActionRequest, CreateRun, ProfileShown, ShownRequest

    settings.tutor_agent_policy, settings.tutor_agent_placement, settings.tutor_agent_map = "rule", "first", "open"
    FRONT, WALK, SWEEP, TWO, COMPOSE = "insertAtHead", "insertAtTail", "deleteEntireList", "detectCycle", "sortList"

    def unit_body(operation, request_id=None, **more):
        return CreateRun(request_id=request_id or str(uuid.uuid4()), intent="lesson",
                         focus={"operation": operation}, **more)

    def go(uid, view, action, **more):
        with Session() as db:
            return orch.act(db, uid, view["run_id"], ActionRequest(
                request_id=str(uuid.uuid4()), revision=view["revision"], action=action, **more))

    def started(uid, operation):
        """A lesson with its first question on screen."""
        with Session() as db:
            v = orch.open_run(db, uid, unit_body(operation))
        return go(uid, v, "start")

    def next_answer(view):
        """The open step's right answer, and whether it closes the question."""
        with Session() as db:
            priv = db.get(TeachingInstance, view["task"]["instance_id"]).private_grading
            progress = db.get(TeachingRun, view["run_id"]).state["progress"]
        target = grading.open_target(priv, progress)
        last = [s for s in priv["order"] if s not in (progress.get("solved") or {})] == [target]
        return {"kind": "blank", "slot_id": target, "option_id": priv["slots"][target]["answer"]}, last

    def yes(uid, operation):
        return agreed(Session, uid, unit_body(operation))

    def story(uid):
        with Session() as db:
            runs = db.execute(select(TeachingRun).where(TeachingRun.user_id == uid)
                              .order_by(TeachingRun.started_at)).scalars().all()
            return {"runs": runs, "active": [r for r in runs if r.active_slot == "1"],
                    "sessions": count(db, GameSession, user_id=uid),
                    "ended": {r.id: count(db, TeachingEvent, run_id=r.id, kind="run_ended") for r in runs},
                    "chosen": count(db, TeachingEvent, user_id=uid, kind="unit_chosen"),
                    "placed": count(db, TeachingEvent, user_id=uid, kind="placement_ended"),
                    "open": db.execute(select(func.count()).select_from(TeachingInstance).where(
                        TeachingInstance.user_id == uid, TeachingInstance.status.in_(("issued", "shown")))).scalar(),
                    "attempts": db.execute(select(func.count()).select_from(QuestionAttempt)
                                           .join(GameSession, GameSession.id == QuestionAttempt.session_id)
                                           .where(GameSession.user_id == uid)).scalar()}

    def kinds_of(res):
        return [r if r[0] == "error" else r[0] for r in res]

    def late(fn, k):
        return lambda db: (time.sleep(0.03) if k % 2 else None, fn(db))[1]

    # a new account: Unit 5 from 6 tabs (3 of them one request), the map read from 4 more
    uid, same = new_user(), str(uuid.uuid4())
    res = run_threads([lambda db: orch.open_run(db, uid, unit_body(COMPOSE, same))] * 3
                      + [lambda db: orch.open_run(db, uid, unit_body(COMPOSE))] * 3 + [lambda db: orch.path(db, uid)] * 4)
    ids, now = {r[1]["run_id"] for r in res[:6] if r[0] == "ok"}, story(uid)
    check("map: a new account opens Unit 5 from 6 tabs while 4 read the map = one lesson, no error",
          all(r[0] == "ok" for r in res) and len(ids) == len(now["runs"]) == now["sessions"] == 1
          and now["runs"][0].objective == "lesson:compose" and course.access_of(now["runs"][0]) == course.OPEN,
          f"kinds={kinds_of(res)} lessons={len(ids)} course sessions={now['sessions']}")

    # a new account, two tabs, two different units at the same moment: the one that loses the race
    # reads again and opens what it asked for, never the other tab's unit
    seen, bad = [], []
    for i in range(rounds):
        uid = new_user()
        res = run_threads([late(lambda db: orch.open_run(db, uid, unit_body(FRONT)), i),
                           late(lambda db: orch.open_run(db, uid, unit_body(COMPOSE)), i + 1)])
        now = story(uid)
        got = [r[1]["lesson"]["unit"]["number"] if r[0] == "ok" else r for r in res]
        ok = (got == [1, 5] and len(now["runs"]) == 2 and len(now["active"]) == 1
              and all(now["ended"][r.id] == (r.status == "ended") for r in now["runs"]))
        seen.append(now["active"][0].objective if now["active"] else None)
        if not ok:
            bad.append((got, [(r.objective, r.status) for r in now["runs"]]))
    check("map: two different units from two tabs of a new account = each tab gets its own, one plan is active "
          "(both orders seen)", not bad and set(seen) == {"lesson:front", "lesson:compose"},
          f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")

    def in_the_questions(uid):
        """Two questions into finding a starting point, one of them answered."""
        with Session() as db:
            v = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4()), intent="placement"))
        v = go(uid, v, "start")
        v = go(uid, v, "skip", instance_id=v["task"]["instance_id"])
        return go(uid, v, "submit", instance_id=v["task"]["instance_id"], answer={
            "kind": "choice", "option_id": v["task"]["choices"][0]["id"]})

    # two units chosen at the same moment, in the middle of the questions
    seen, bad = [], []
    for i in range(rounds):
        uid = new_user()
        v = in_the_questions(uid)
        first, second = yes(uid, FRONT), yes(uid, TWO)
        res = run_threads([late(lambda db: orch.open_run(db, uid, unit_body(FRONT, **first)), i),
                           late(lambda db: orch.open_run(db, uid, unit_body(TWO, **second)), i + 1)])
        now = story(uid)
        bound = next(r for r in now["runs"] if r.id == v["run_id"])
        ok = (kinds_of(res) == ["ok", "ok"] and now["chosen"] == now["placed"] == 1 and len(now["runs"]) == 2
              and len(now["active"]) == 1 and now["active"][0].id != bound.id and now["ended"][bound.id] == 1
              and {r.objective for r in now["runs"]} == {"lesson:front", "lesson:two_pointers"}
              and now["sessions"] == 2 and now["open"] == 0)
        seen.append(bound.objective)
        if not ok:
            bad.append((kinds_of(res), now["chosen"], now["placed"], [(r.objective, r.status) for r in now["runs"]]))
    check("map: two units chosen at once in the middle of the questions = bound to one, once; the other has its own lesson "
          "(both orders seen)", not bad and set(seen) == {"lesson:front", "lesson:two_pointers"},
          f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")

    # the questions were cut off by a check; then two units from two tabs: the first one ends them, once
    seen, bad = [], []
    for i in range(rounds):
        uid = new_user()
        in_the_questions(uid)
        send = agreed(Session, uid, CreateRun(request_id=str(uuid.uuid4()), intent="challenge", goal="KC06"))
        with Session() as db:
            orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4()), intent="challenge", goal="KC06", **send))
            (at,) = placement_first.history(db, uid, "singly", "agent_practice")
        before = at["status"]
        res = run_threads([late(lambda db: orch.open_run(db, uid, unit_body(FRONT)), i),
                           late(lambda db: orch.open_run(db, uid, unit_body(TWO)), i + 1)])
        now = story(uid)
        with Session() as db:
            (at,) = placement_first.history(db, uid, "singly", "agent_practice")
            ended_in = db.execute(select(TeachingEvent.run_id).where(
                TeachingEvent.user_id == uid, TeachingEvent.kind == "placement_ended")).scalars().all()
        got = [r[1]["lesson"]["unit"]["number"] if r[0] == "ok" else r for r in res]
        ok = (before == placement_first.INTERRUPTED and got == [1, 4] and at["status"] == placement_first.ENDED
              and now["placed"] == 1 and len(now["active"]) == 1 and len(now["runs"]) == 4)
        seen += [r.objective for r in now["runs"] if r.id in ended_in]         # the lesson whose opening ended them
        if not ok:
            bad.append((before, got, at["status"], now["placed"], [(r.objective, r.status) for r in now["runs"]]))
    check("map: two units opened over questions that were cut off = the questions end once, for the unit that came first "
          "(both orders seen)", not bad and set(seen) == {"lesson:front", "lesson:two_pointers"},
          f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")

    # the same yes from 5 tabs
    uid = new_user()
    old = started(uid, FRONT)["run_id"]
    send = yes(uid, SWEEP)
    res = run_threads([lambda db: orch.open_run(db, uid, unit_body(SWEEP, **send))] * 5)
    ids, now = {r[1]["run_id"] for r in res if r[0] == "ok"}, story(uid)
    check("leave: one yes from 5 tabs = that lesson ends once, one new lesson, every tab on it",
          kinds_of(res) == ["ok"] * 5 and len(ids) == 1 and old not in ids and len(now["runs"]) == 2
          and now["ended"][old] == 1 and [r.id for r in now["active"]] == list(ids) and now["open"] == 0,
          f"kinds={kinds_of(res)} lessons={len(ids)} runs={len(now['runs'])} ended={now['ended'][old]}")

    # two different units said over the same lesson
    uid = new_user()
    old = started(uid, FRONT)["run_id"]
    first, second = yes(uid, SWEEP), yes(uid, WALK)
    res = run_threads([lambda db: orch.open_run(db, uid, unit_body(SWEEP, **first)),
                       lambda db: orch.open_run(db, uid, unit_body(WALK, **second))])
    now = story(uid)
    check("leave: two different units said at once = the lesson ends once, one plan is active",
          kinds_of(res) == ["ok", "ok"] and len(now["runs"]) == 3 and len(now["active"]) == 1
          and now["ended"][old] == 1 and all(now["ended"][r.id] == (r.status == "ended") for r in now["runs"]),
          f"kinds={kinds_of(res)} runs={[(r.objective, r.status) for r in now['runs']]}")

    # the answer that closes a question, and the yes, at the same moment
    seen, bad = [], []
    for i in range(rounds):
        uid = new_user()
        v = started(uid, FRONT)
        while True:
            answer, last = next_answer(v)
            if last:
                break
            v = go(uid, v, "submit", instance_id=v["task"]["instance_id"], answer=answer)
        send = yes(uid, SWEEP)
        body = ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"], action="submit",
                             instance_id=v["task"]["instance_id"], answer=answer)
        res = run_threads([late(lambda db: orch.act(db, uid, v["run_id"], body), i),
                           late(lambda db: orch.open_run(db, uid, unit_body(SWEEP, **send)), i + 1)])
        now = story(uid)
        landed = res[0][0] == "ok"
        ok = (res[1][0] == "ok" and res[0][0] in ("ok", "conflict") and now["attempts"] == (1 if landed else 0)
              and now["ended"][v["run_id"]] == 1 and len(now["runs"]) == 2 and now["open"] == 0
              and [r.objective for r in now["active"]] == ["lesson:sweep"])
        seen.append("answer first" if landed else "yes first")
        if not ok:
            bad.append((kinds_of(res), now["attempts"], [(r.objective, r.status) for r in now["runs"]], now["open"]))
    check("leave: the closing answer and the yes at once = the question counts once or not at all, by which was first "
          "(both orders seen)", not bad and set(seen) == {"answer first", "yes first"},
          f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")

    # the learning profile: what it explained goes on record, whatever another tab does meanwhile
    def read(uid):
        """The profile is read: the receipt of that page."""
        with Session() as db:
            return orch.placement_profile(db, uid)["receipt"]

    def placed(uid, v=None):
        """The questions are over: the receipt of their profile, and the run's view."""
        v = go(uid, v or in_the_questions(uid), "finish")
        return read(uid), v

    def on_screen(uid, receipt):
        return lambda db: orch.profile_shown(db, uid, ProfileShown(request_id=str(uuid.uuid4()), receipt=receipt))["recorded"]

    def facts(uid, *kinds):
        """Those kinds in their order, and whether the numbers have no gap and the stored profile is what a replay gives."""
        with Session() as db:
            rows = db.execute(select(TeachingEvent.seq, TeachingEvent.kind).where(TeachingEvent.user_id == uid)
                              .order_by(TeachingEvent.seq)).all()
            prof = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == uid)).scalar_one()
            replay = projection.check(db, prof)
            return [k for _, k in rows if k in kinds], (
                [n for n, _ in rows] == list(range(1, len(rows) + 1)) and prof.projected_seq == prof.last_seq
                and replay["state_equal"] and not (replay["evidence_missing"] or replay["evidence_extra"]))

    uid = new_user()
    placed(uid)
    res = run_threads([on_screen(uid, read(uid)) for _ in range(6)])
    with Session() as db:
        again = on_screen(uid, read(uid))(db)
    later = read(uid)
    with Session() as db:                               # the page on record was read an hour before the next one
        e = db.execute(select(TeachingEvent).where(TeachingEvent.user_id == uid, TeachingEvent.kind == "profile_shown")).scalar_one()
        e.payload = {**e.payload, "issued_at": (datetime.fromisoformat(e.payload["issued_at"]) - timedelta(minutes=61)).isoformat()}
        db.flush()                                      # the profile remembers when the page was read: made again from the changed fact
        prof = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == uid)).scalar_one()
        projection._save(prof, projection.rebuild(db, prof)[0])
        db.commit()
    res += run_threads([on_screen(uid, later)] * 6)     # one page, confirmed six times at once
    later = [r[1] for r in res[6:]].count(True) == 1
    said, whole = facts(uid, "profile_shown")
    check("profile: on screen in 6 tabs at once = on record once; opened again within the hour adds nothing, after it one more",
          kinds_of(res) == ["ok"] * 12 and [r[1] for r in res[:6]].count(True) == 1 and again is False and later is True
          and len(said) == 2 and whole, f"res={res} again={again} later={later} on record={len(said)} whole={whole}")

    # what the page said is on record as it was said, whatever becomes of it at that moment
    def missed(uid):
        """One question of the placement, missed: the run's view and the question's instance."""
        with Session() as db:
            v = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4()), intent="placement"))
        v = go(uid, v, "start")
        iid = v["task"]["instance_id"]
        with Session() as db:
            priv = db.get(TeachingInstance, iid).private_grading
        answer = LAB_TASKS[priv["task"]].answer
        right_id = {own: shown for shown, own in (priv.get("ids") or {}).items()}.get(answer, answer)
        wrong_id = next(c["id"] for c in v["task"]["choices"] if c["id"] not in (right_id, "unsure"))
        return go(uid, v, "submit", instance_id=iid, answer={"kind": "choice", "option_id": wrong_id}), iid

    def ends_the_check(uid, iid):
        send = yes(uid, FRONT) if waits(uid, FRONT) else {}
        return lambda db: orch.open_run(db, uid, unit_body(FRONT, **send))

    def finds_it_faulty(uid, iid):
        return lambda db: assessment.invalidate(db, [iid], reason="race", by="check")

    def waits(uid, op):
        with Session() as db:
            try:
                orch.open_run(db, uid, unit_body(op))
            except orch.Unfinished:
                return True
            finally:
                db.rollback()
        return False

    for name, during_check, kind, other in (("ends the check it was read in", True, "run_ended", ends_the_check),
                                            ("has its question found faulty", False, "evidence_invalidated", finds_it_faulty)):
        seen, bad = [], []
        for i in range(2 * rounds):
            uid = new_user()
            v, iid = missed(uid)
            go(uid, v, "finish")
            if during_check:
                with Session() as db:
                    c = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4()), intent="challenge", goal="KC06"))
                go(uid, c, "start")
            page, before = read(uid), len(facts(uid, kind)[0])
            pair = [on_screen(uid, page), other(uid, iid)]
            res = run_threads([late(fn, i + k) for k, fn in enumerate(pair)])
            order, whole = facts(uid, "profile_shown", kind)
            order = order[before:]
            with Session() as db:
                said = db.execute(select(TeachingEvent.payload).where(TeachingEvent.user_id == uid,
                                                                     TeachingEvent.kind == "profile_shown")).scalars().all()
            ok = (kinds_of(res) == ["ok", "ok"] and res[0][1] is True and len(said) == 1 and whole
                  and len(said[0]["explained"]) == (0 if during_check else 1) and sorted(order) == sorted(["profile_shown", kind]))
            seen.append(order[0] if order else None)
            if not ok:
                bad.append((kinds_of(res), order, whole, [p["explained"] for p in said]))
        check(f"profile: confirmed at the moment the other tab {name} = on record as it was read (both orders seen)",
              not bad and set(seen) == {"profile_shown", kind}, f"{ {s: seen.count(s) for s in set(seen)} } bad={bad[:3]}")

    # a unit is opened from a map at the moment the answer behind its suggestion is found faulty
    seen, bad = [], []
    for i in range(2 * rounds):
        uid = new_user()
        v, iid = missed(uid)
        go(uid, v, "finish")
        with Session() as db:
            plan = orch.path(db, uid)
        body = unit_body(FRONT, receipt=plan["receipt"])
        res = run_threads([late(lambda db: orch.open_run(db, uid, body), i), late(finds_it_faulty(uid, iid), i + 1)])
        with Session() as db:
            kept = db.execute(select(TeachingEvent.payload).where(TeachingEvent.user_id == uid,
                                                                 TeachingEvent.kind == "unit_chosen")).scalar_one()["map"]
        ok = (kinds_of(res) == ["ok", "ok"] and kept["receipt"] == "verified" and kept["shown"] in ("same", "other")
              and kept["suggested"]["unit"] == plan["suggestion"]["unit"] and facts(uid)[1]
              and kept["followed"] == (plan["suggestion"]["unit"] == course.curriculum.unit_of(FRONT).id))
        seen.append(kept["shown"])
        if not ok:
            bad.append((kinds_of(res), kept))
    check("map: a unit opened at the moment the answer behind its suggestion is found faulty = held against the page it was "
          "opened from", not bad, f"{ {s: seen.count(s) for s in set(seen)} } bad={bad[:3]}")

    def confirms(uid, v):
        body = ShownRequest(request_id=str(uuid.uuid4()), shown_id=v["task"]["instance_id"])
        return lambda db: orch.shown(db, uid, v["run_id"], body)

    def answers(uid, v):
        body = ActionRequest(request_id=str(uuid.uuid4()), revision=v["revision"], action="submit",
                             instance_id=v["task"]["instance_id"], answer=next_answer(v)[0])
        return lambda db: orch.act(db, uid, v["run_id"], body)

    def chooses(uid, v):
        return lambda db: orch.open_run(db, uid, unit_body(FRONT))

    for name, kind, other in (("says its question is on screen", "item_shown", confirms),
                              ("answers a question of the lesson", "answer_graded", answers),
                              ("chooses the unit", "unit_chosen", chooses)):
        seen, bad = [], []
        for i in range(2 * rounds):                     # half with one tab a moment ahead, half at once
            uid = new_user()
            receipt, v = placed(uid)
            if other is not chooses:                    # a lesson already, its first question sent
                with Session() as db:
                    v = orch.open_run(db, uid, unit_body(FRONT))
                v = go(uid, v, "start")
            before = len(facts(uid, kind)[0])           # the questions were confirmed too
            pair = [on_screen(uid, receipt), other(uid, v)]
            res = run_threads([late(fn, i + k) for k, fn in enumerate(pair)] if i < rounds else pair)
            now, (order, whole) = story(uid), facts(uid, "profile_shown", kind)
            order = order[before:]
            ok = (kinds_of(res) == ["ok", "ok"] and res[0][1] is True and sorted(order) == sorted(["profile_shown", kind])
                  and len(now["runs"]) == len(now["active"]) == now["chosen"] == now["placed"] == now["sessions"] == 1 and whole)
            seen.append(order[0] if order else None)
            if not ok:
                bad.append((kinds_of(res), order, whole, [(r.objective, r.status) for r in now["runs"]]))
        check(f"profile: on screen at the moment the other tab {name} = both land, on the same run (both orders seen)",
              not bad and set(seen) == {"profile_shown", kind}, f"{ {s: seen.count(s) for s in set(seen)} } bad={bad}")
    settings.tutor_agent_placement, settings.tutor_agent_map = "off", "ordered"


if __name__ == "__main__":
    sys.exit(main())

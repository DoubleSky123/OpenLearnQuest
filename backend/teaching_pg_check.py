"""Tutor Agent TA1-TA6.5 on real Postgres: the migration chain and the race guarantees
that SQLite (the pytest database) cannot show, because it has no row locks.

    cd backend
    d:/openLearnquest/venv/Scripts/python.exe teaching_pg_check.py

Uses a throwaway database, openlearnquest_teachingcheck, on the server in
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
Exit code 0 = all pass.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import uuid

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

    def opened(uid):
        with Session() as db:
            view = orch.open_run(db, uid, CreateRun(request_id=str(uuid.uuid4())))
        with Session() as db:
            return orch.act(db, uid, view["run_id"], ActionRequest(request_id=str(uuid.uuid4()),
                                                                     revision=view["revision"], action="start"))

    def count(db, model, **where):
        q = select(func.count()).select_from(model)
        for k, v in where.items():
            q = q.where(getattr(model, k) == v)
        return db.execute(q).scalar()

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

    decision_races(Session, new_user, run_threads, count)
    lesson_races(Session, new_user, run_threads, count)
    lesson_decision_races(Session, new_user, run_threads, count)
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


if __name__ == "__main__":
    sys.exit(main())

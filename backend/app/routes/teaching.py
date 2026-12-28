"""
/api/teaching — the Tutor Agent (services/teaching/, design:
docs/tutor-agent/engineering/tutor-agent-development-zh.md, local).

Closed (403) when TUTOR_AGENT_MODE=off, and always closed while the classroom
study or the lab pilot runs. In shadow mode it is open: the rule teaches and the
agent's proposals are only logged. Identity comes only from the token; a run that
is not the caller's answers 404, exactly like one that does not exist.

The client sends moves and WHICH slot / option / line / node / blocks it picked
(opaque ids, per instance). Everything that judges, counts or decides is the
server's; a body with any other field (passed, correct, helped, user_id,
misconception_id, ...) is refused with 422 before anything is read.

  GET  /status                  is the entry open, and is there a plan to resume (with a resume line)
  POST /runs                    resume the active plan, or start one (restart: a new one;
                                intent "challenge" + goal: check one skill now;
                                intent "placement": find a starting point before any unit, only
                                while TUTOR_AGENT_PLACEMENT=first; intent "lesson" then turns that
                                run into the chosen unit's lesson). While a part of the TA6.6 path is
                                on, a lesson, a placement or a check over unfinished work answers 409
                                with `code: "unfinished"` and the two choices; nothing has changed.
                                `choice` (TUTOR_AGENT_PATH=on): open the unit with the exercise Mira
                                suggested, or one check; 409 `code: "changed"` when it is gone
  GET  /runs/{run_id}           the current screen, read-only (no new decision, no new item)
  POST /runs/{run_id}/actions   one move; a resend of the same request_id gets the same answer.
                                202 = saved, the teacher is still deciding (`pending`): re-read
                                GET /runs/{run_id} after `pending.retry_after_ms`
  POST /runs/{run_id}/shown     the page confirms an item or a help is on screen
  POST /runs/{run_id}/questions a question typed to the teacher (classified, never stored)
  POST /runs/{run_id}/milestones/{event_id}/seen   the page showed a milestone card
  GET  /me/progress             the student's own checked skills and operations (read-only, TA4)
  GET  /me/path                 the learning map: the five units, Mira's message, the one suggestion
                                (read-only; only while TUTOR_AGENT_MAP=open or
                                TUTOR_AGENT_PLACEMENT=first)
  POST /me/path/ask             back on the map, and nobody was asked for the answers there are now:
                                Group B's planner is, once (only while TUTOR_AGENT_PATH=on)
  GET  /me/placement            "Your learning profile" of the last placement (read-only, same switches)
  POST /me/placement/shown      the page confirms that profile is on screen: what it explained goes on
                                record, at most once an hour while it says the same (same switches)

Admin only (also closed during the study or the lab pilot):
  GET  /admin/students/{user_id}/runs              a student's plans
  GET  /admin/runs/{run_id}/decisions?after_revision=N   every decision, in plain words
  GET  /admin/decisions/{decision_id}               one decision in detail: the goal then, what the
                                                    student did, evidence for and against, what was
                                                    missing, the guesses, the options, what came next
  GET  /admin/students/{user_id}/summary            the latest judgements, the content gaps, the
                                                    misconceptions, the episodes, the practice
  GET  /admin/students/{user_id}/path              the student's way so far (TA6.6 H): the starting
                                                    point, each skill, every next step, what is not known
  GET  /admin/sandbox                               the demo's scripted students and planners
  POST /admin/preview                               the demo: a script or moves replayed on a
                                                    throwaway database (nothing real read or written)

Never writes course data (attempts, mastery, XP, mistakes, misconception
evidence): the old game routes refuse a `ti_` question id.

After a response, the decisions that wait for the model's planner are resolved in
the background (their own session; never inside the request's transaction). With
TUTOR_AGENT_MEMORY_SUMMARY=model, a move that closed an item also schedules the
model retelling of the student's closed episodes.
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..dependencies import get_current_user
from ..models import User
from ..models.teaching import TeachingRun
from ..services.teaching import assessment, decisions, memory, runtime, sandbox, teacher, teacher_path
from ..services.teaching import orchestrator as orch
from ..services.teaching.contracts import (ActionRequest, AskRequest, CreateRun, PathAsk, PreviewRequest, ProfileShown,
                                           SeenRequest, ShownRequest, closed_reason)
from .admin import require_admin

router = APIRouter(prefix="/api/teaching", tags=["teaching"])


def _open() -> None:
    reason = closed_reason()
    if reason:
        raise HTTPException(403, reason)


def _call(fn, *args):
    try:
        return fn(*args)
    except orch.NotFound:
        raise HTTPException(404, "No such plan.") from None
    except orch.Asked:
        raise
    except orch.Conflict as e:
        raise HTTPException(409, str(e)) from None
    except orch.Invalid as e:
        raise HTTPException(422, str(e)) from None


def _schedule(background: BackgroundTasks, db: Session, run_id: str | None) -> None:
    """Every decision of this run that waits for the planner, after the response.
    The read ends here (the request's own transaction committed in the orchestrator):
    FastAPI closes a request's dependencies only after its background tasks have run,
    so an open read would keep a database connection for as long as the model thinks
    (teaching_load_test.py). Nothing may touch the session after this."""
    if run_id:
        for did in decisions.to_resolve(db, run_id):
            background.add_task(decisions.resolve, did)
    db.rollback()


def _respond(out: dict):
    return JSONResponse(out, status_code=202) if out.get("pending") else out


@router.get("/status")
def status(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if closed_reason():
        return {"open": False, "active_run": None}
    return {"open": True, **orch.status(db, current_user.id)}


@router.post("/runs")
def open_run(body: CreateRun, background: BackgroundTasks, db: Session = Depends(get_db),
             current_user: User = Depends(get_current_user)):
    _open()
    try:
        out = _call(orch.open_run, db, current_user.id, body)
    except orch.Asked as e:                           # something to choose: `detail`, `code` and the moves
        return JSONResponse(e.body, status_code=409)
    _schedule(background, db, out.get("run_id"))
    return out


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _open()
    return _call(lambda: orch.view(db, orch.owned_run(db, current_user.id, run_id)))


@router.post("/runs/{run_id}/actions")
def act(run_id: str, body: ActionRequest, background: BackgroundTasks, db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)):
    _open()
    user_id = current_user.id
    out = _call(orch.act, db, user_id, run_id, body)
    retell = (settings.tutor_agent_memory_summary == "model" and out.get("screen") in ("result", "summary", "ended")
              and _retold(db, out.get("run_id")))
    _schedule(background, db, out.get("run_id"))
    if retell:
        background.add_task(memory.summarize_in_background, user_id)
    return _respond(out)


def _retold(db: Session, run_id: str | None) -> bool:
    """Episodes are retold by the model only for a run whose planner reads them
    (agent_memory: structured memory). Group A never makes a model call (TA6.5)."""
    run = db.get(TeachingRun, run_id) if run_id else None
    return run is not None and decisions.memory_mode(run) == "structured"


@router.post("/runs/{run_id}/shown")
def shown(run_id: str, body: ShownRequest, db: Session = Depends(get_db),
          current_user: User = Depends(get_current_user)):
    _open()
    return _call(orch.shown, db, current_user.id, run_id, body)


@router.post("/runs/{run_id}/questions")
def ask(run_id: str, body: AskRequest, background: BackgroundTasks, db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)):
    _open()
    out = _call(orch.ask, db, current_user.id, run_id, body)
    _schedule(background, db, (out.get("view") or {}).get("run_id"))
    return out


@router.post("/runs/{run_id}/milestones/{event_id}/seen")
def milestone_seen(run_id: str, event_id: str, body: SeenRequest, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    _open()
    return _call(orch.seen_milestone, db, current_user.id, run_id, event_id, body)


@router.get("/me/progress")
def my_progress(tz: int = Query(0, ge=-840, le=840), db: Session = Depends(get_db),
                current_user: User = Depends(get_current_user)):
    """What is checked, from where, and what is still missing, for the caller only.
    Read-only: judging here records nothing (the next move does). `tz` is the page's
    Date.getTimezoneOffset(), so every day it names is the student's own."""
    _open()
    return assessment.progress(db, current_user.id, tz_offset_min=tz)


def _path_open() -> None:
    """The learning map and the profile belong to TA6.6: with both of its switches off the
    page is TA6.5's, and these two are closed."""
    _open()
    if not runtime.ta66():
        raise HTTPException(403, "The learning map is not open.")


@router.get("/me/path")
def my_path(tz: int = Query(0, ge=-840, le=840), asked: bool = False, db: Session = Depends(get_db),
            current_user: User = Depends(get_current_user)):
    """The learning map, for the caller only. Read-only: no plan, no exercise, no fact. `asked`: this
    page has already asked what comes next (POST /me/path/ask), whatever came of it."""
    _path_open()
    return orch.path(db, current_user.id, tz_offset_min=tz, asked=asked)


@router.post("/me/path/ask")
def my_path_ask(body: PathAsk, background: BackgroundTasks, db: Session = Depends(get_db),
                current_user: User = Depends(get_current_user)):
    """The caller is back on a map that says nobody was asked for the answers there are now
    (`next.ask`): Group B's planner is, once (TUTOR_AGENT_PATH=on). Then the map is read again."""
    _path_open()
    if not runtime.path_on():
        raise HTTPException(403, "Mira's suggestions are not open.")
    out = _call(orch.ask_path, db, current_user.id, body)
    _schedule(background, db, out.pop("run_id", None))
    return out


@router.get("/me/placement")
def my_placement(tz: int = Query(0, ge=-840, le=840), db: Session = Depends(get_db),
                 current_user: User = Depends(get_current_user)):
    """The caller's own learning profile, or why there is none. Read-only."""
    _path_open()
    return orch.placement_profile(db, current_user.id, tz_offset_min=tz)


@router.post("/me/placement/shown")
def my_placement_shown(body: ProfileShown, db: Session = Depends(get_db),
                       current_user: User = Depends(get_current_user)):
    """The profile is on the caller's screen. It explains missed questions, so that is on record."""
    _path_open()
    return _call(orch.profile_shown, db, current_user.id, body)


# ── the teacher's view (admin only) ────────────────────────────────────────────

def _admin_open(records: bool = False) -> None:
    """The teacher's views: closed while a study or the lab pilot runs (their data is
    theirs). With the entry switched off (TUTOR_AGENT_MODE=off) the record views stay
    readable (`records`): what students did is still there to look at; the demo is not."""
    if settings.study_enabled or settings.adaptive_lab_pilot:
        raise HTTPException(403, "Closed while a study or the lab pilot runs.")
    if settings.tutor_agent_mode == "off" and not records:
        raise HTTPException(403, "The tutor agent is not open.")


@router.get("/admin/status")
def admin_status(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    """The switches as the server runs them, and whether there are records to read."""
    records = not (settings.study_enabled or settings.adaptive_lab_pilot)
    return {"open": closed_reason() is None, "mode": settings.tutor_agent_mode, "model": settings.tutor_agent_model,
            "policy": settings.tutor_agent_policy, "records": records,
            "plans": db.execute(select(func.count()).select_from(TeachingRun)).scalar() if records else 0}


@router.get("/admin/students/{user_id}/runs")
def admin_runs(user_id: str, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    _admin_open(records=True)
    rows = db.execute(select(TeachingRun).where(TeachingRun.user_id == user_id)
                      .order_by(TeachingRun.started_at.desc()).limit(50)).scalars()
    return [{"run_id": r.id, "status": r.status, "screen": r.screen, "revision": r.revision,
             "policy": r.assigned_policy, "objective": r.objective, "plan": (r.state or {}).get("plan"),
             "done": orch.done_count(r.state or {}),
             "started_at": r.started_at.isoformat() if r.started_at else None,
             "ended_at": r.ended_at.isoformat() if r.ended_at else None} for r in rows]


@router.get("/admin/runs/{run_id}/decisions")
def admin_decisions(run_id: str, after_revision: int = Query(-1, ge=-1), db: Session = Depends(get_db),
                    _admin: User = Depends(require_admin)):
    _admin_open(records=True)
    run = db.get(TeachingRun, run_id) if len(run_id) <= 40 else None
    if run is None:
        raise HTTPException(404, "No such plan.")
    return {"run_id": run.id, "revision": run.revision, "status": run.status,
            "decisions": decisions.for_run(db, run.id, after_revision)}


@router.get("/admin/decisions/{decision_id}")
def admin_decision(decision_id: str, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    """One decision as a teacher reads it (doc 8.3): read-only, judged at the decision's
    own cut; `then` is None while the student has not answered since."""
    _admin_open(records=True)
    try:
        return teacher.decision_detail(db, decision_id)
    except LookupError:
        raise HTTPException(404, "No such decision.") from None


@router.get("/admin/students/{user_id}/summary")
def admin_student(user_id: str, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    """One student's latest judgements, gaps, misconceptions and episodes (read-only)."""
    _admin_open(records=True)
    if len(user_id) > 64 or db.get(User, user_id) is None:
        raise HTTPException(404, "No such student.")
    return teacher.student_summary(db, user_id)


@router.get("/admin/students/{user_id}/path")
def admin_student_path(user_id: str, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    """One student's way so far (TA6.6 Phase H): the starting point, what the answers say about
    each skill, every next step with what it rested on, what was proposed and what ran, what the
    student did and how it went, and what is not known. Read-only: no model, nothing written."""
    _admin_open(records=True)
    if len(user_id) > 64 or db.get(User, user_id) is None:
        raise HTTPException(404, "No such student.")
    return teacher_path.read(db, user_id)


@router.get("/admin/sandbox")
def admin_sandbox(_admin: User = Depends(require_admin)):
    _admin_open()
    return {"scripts": sandbox.scripts(), "planners": list(sandbox.PLANNERS), "limit": sandbox.LIMIT,
            "path": {"scripts": sandbox.scripts(path=True), "planners": list(sandbox.PATH_PLANNERS)}}


@router.post("/admin/preview")
def admin_preview(body: PreviewRequest, _admin: User = Depends(require_admin)):
    """The demo sandbox (doc 8.3): synthetic moves through the real code on a throwaway
    in-memory database; no account, no fact, no model call. Plain `def`: it runs in
    the thread pool, never on the event loop."""
    _admin_open()
    if not body.script and not body.moves:
        raise HTTPException(422, "Give a script or some moves.")
    try:
        return sandbox.preview([m.model_dump(exclude_none=True) for m in body.moves] if body.moves else None,
                               script=body.script, planner_kind=body.planner, path=body.path)
    except sandbox.SandboxError as e:
        raise HTTPException(422, str(e)) from None

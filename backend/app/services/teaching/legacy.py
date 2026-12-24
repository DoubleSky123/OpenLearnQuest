"""The course's own records, read-only, in the agent's vocabulary (doc 3.5, TA1 step 4).

How fine each source is, next to the agent's facts:

  question_attempts      one row per (session, question). /session/record and
                         /session/next both write it, once (a unique index); passed and
                         error_count are what the BOARD reported, judged in the browser;
                         question_type is clamped by the server, purpose server-accepted.
  mistakes               one row per wrong pick the board reported (its own text). Not
                         graded by the server; an early pick may have an empty answer.
  misconception_events   one per (question, misconception, kind), tagged by the server
                         from the item it served (only while MISCONCEPTION_MODE records).
  served_items           one per (student, question): what the server handed out,
                         including prefetched items the student may never have seen.
  teaching_events        one per accepted move, judged by the server, with the help that
                         came before it. Agent items (`ti_` ids) never reach the tables
                         above: the old write routes refuse them.

`course_facts` turns a student's course history into one `legacy_context` fact per
question: its attempt (if any), the picks the mistake book holds for it (one pick
reported twice counts once) and the misconceptions recorded for it, each keyed by
(source_table, source_pk) so an import can be repeated without duplicates. What the
course never recorded (help seen, the hint animation, the final hint) stays unknown:
nothing here turns a pass into independent success. Nothing here writes.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.game_session import GameSession
from ...models.misconception import MisconceptionEvent
from ...models.mistake import Mistake
from ...models.question_attempt import QuestionAttempt
from .contracts import is_agent_instance

IMPORT_VERSION = "legacy-1"


def course_facts(db: Session, user_id: str) -> list[dict]:
    attempts = db.execute(select(QuestionAttempt).join(GameSession, GameSession.id == QuestionAttempt.session_id)
                          .where(GameSession.user_id == user_id)).scalars().all()
    mistakes = db.execute(select(Mistake).where(Mistake.user_id == user_id)).scalars().all()
    mevents = db.execute(select(MisconceptionEvent).where(MisconceptionEvent.user_id == user_id)).scalars().all()

    picks: dict[str, list[dict]] = {}
    for m in sorted(mistakes, key=lambda r: (r.created_at, r.id)):
        if is_agent_instance(m.question_id):       # never stored (the route refuses it); never read either
            continue
        answer = [str(x) for x in (m.your_answer or [])]
        if not answer:
            continue                               # an early pick with no answer text says nothing
        seen = picks.setdefault(m.question_id, [])
        if all(p["answer"] != answer for p in seen):
            seen.append({"answer": answer, "source_pk": m.id, "at": m.created_at.isoformat() if m.created_at else None})
    tags: dict[str, list[dict]] = {}
    for e in mevents:
        if e.question_id:
            tags.setdefault(e.question_id, []).append({"misconception": e.misconception_id, "kind": e.kind,
                                                       "targeted": bool(e.targeted), "source_pk": e.id})

    out: list[dict] = []
    covered: set[str] = set()
    for a in attempts:
        if is_agent_instance(a.question_id):
            continue
        covered.add(a.question_id)
        out.append({
            "kind": "legacy_context", "import_version": IMPORT_VERSION,
            "source_table": "question_attempts", "source_pk": a.id,
            "question_id": a.question_id, "session_id": a.session_id, "operation": a.operation,
            "question_type": a.question_type, "purpose": a.purpose, "variant": a.variant,
            "intra_difficulty": a.intra_difficulty,
            "board_reported": {"passed": bool(a.passed), "error_count": a.error_count or 0},
            "picks": picks.get(a.question_id, []),
            "misconceptions": tags.get(a.question_id, []),
            "help_seen": "unknown",
            "at": a.completed_at.isoformat() if a.completed_at else None,
        })
    for qid, ps in picks.items():
        if qid in covered:
            continue
        out.append({                                # wrong picks on a question never finished
            "kind": "legacy_context", "import_version": IMPORT_VERSION,
            "source_table": "mistakes", "source_pk": ps[0]["source_pk"],
            "question_id": qid, "session_id": None, "operation": None, "question_type": None,
            "purpose": None, "variant": None, "intra_difficulty": None, "board_reported": None,
            "picks": ps, "misconceptions": tags.get(qid, []), "help_seen": "unknown", "at": ps[0]["at"],
        })
    out.sort(key=lambda f: (f["at"] or "", f["source_pk"]))
    return out

---
paths:
  - "backend/**/*.py"
---

# Python and persistence

- Entry point `backend/main.py`, FastAPI routers under `app/routes/`. Get the caller from `Depends(get_current_user)` and protect administrator operations with `Depends(require_admin)`. A target learner ID never identifies the caller.
- Review schema changes with a corresponding Alembic revision under `backend/alembic/versions/`. Inspect generated upgrades and downgrades for renames and data loss. Use a disposable database for migration tests. Do not alter deployed or study data as part of development.
- On the game side, construct `Mastery` with both `type_unlocked` and `active_type_level` from `curriculum.entry_level` and `best_perfect_type=0`. `consecutive_passes` counts perfect passes. The teaching assessment has its own evidence rules.
- Use `app/services/anthropic_client.py` for model ID, client profiles, costs, refusals and text extraction. Messages can start with thinking blocks. Use `text_of()` and test contract changes with `tests/test_model_contract.py`.
- A script that calls the paid model asks `anthropic_client.approved(most_calls, args.approve_calls)` before its first call. That number is also a hard cap on the requests it sends, SDK retries included. Only clients from `get_client` are counted, so a script never builds its own. Test it in `tests/test_paid_scripts.py`.
- The legacy tutor (`tutor_agent.py`, `routes/tutor.py`, `frontend/src/services/tutorOpener.js`) still serves Competitive mode, the classroom study and every mode while `TUTOR_AGENT_MODE` is off. Bump `TUTOR_VERSION` when its behavior changes. `python tutor_sim.py --show-context` prints what the model would read, for free. A full `tutor_sim.py` or `opener_matrix.py` run calls the paid model and stops without `--approve-calls`.
- Run from `backend/` with `../venv/Scripts/python.exe -m pytest -q tests/test_name.py` (substitute the relevant file). Test fixtures use isolated SQLite. For transactions, locking or migrations, inspect `teaching_pg_check.py` and run its disposable Postgres checks when the local test database is available. Report anything untested.

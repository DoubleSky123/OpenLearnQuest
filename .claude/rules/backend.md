---
paths:
  - "backend/**/*.py"
---

# Python

- FastAPI routes get caller identity from `get_current_user` and admin access from `require_admin`. Keep transactions and retries safe. Review schema changes with an Alembic migration on a disposable database.
- Game `Mastery` starts both levels at `curriculum.entry_level` and `best_perfect_type=0`. Only perfect passes increment `consecutive_passes`.
- Use `anthropic_client.get_client` and `text_of`. Billable scripts must call `approved(most_calls, args.approve_calls)` before sending and enforce the cap including SDK retries. Check `test_paid_scripts.py` when changing billing.
- Competitive, study and disabled Tutor Agent paths use the legacy tutor. Bump `TUTOR_VERSION` for its behavior changes. Only `tutor_sim.py --show-context` previews context offline.
- From `backend/` use `../venv/Scripts/python.exe -m pytest -q tests/test_file.py::test_case` with the affected test. Reserve disposable Postgres checks for database behavior that SQLite cannot verify.

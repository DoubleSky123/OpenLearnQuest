---
name: dev
description: Start or check the local OpenLearnQuest app for interactive development or browser QA. Skip for offline tests and document reviews.
---

Reuse healthy services on `http://localhost:8001/health` and `http://localhost:5173`. Leave unrelated processes alone. Start only what is missing.

- From `backend/` check the local Postgres database and Alembic revision. Use `../venv/Scripts/uvicorn.exe main:app --reload --port 8001`.
- From `frontend/` use `npm run dev` with `VITE_API_URL=http://localhost:8001`.

Verify the URLs. For Mira check the signed-in assignment and effective model setting. Automated work uses model off or [the isolated demo](../../../docs/tutor-agent/TA6.6-demo.md). Never assume a running Group B server is free. Preserve accounts, progress and local settings.

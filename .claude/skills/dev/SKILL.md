---
name: dev
description: Start or check the local OpenLearnQuest app for interactive development or browser QA. Skip for offline tests and document reviews.
---

Check `http://localhost:8001/health` and `http://localhost:5173` first. Reuse healthy project servers. If a port belongs to another process, identify it and avoid disrupting it. The backend uses port 8001.

1. In `backend/` check the project venv, local PostgreSQL and Alembic state if starting FastAPI. Compare `../venv/Scripts/alembic.exe current` and `heads`. Apply reviewed pending revisions only to the intended local development database within the requested scope. Never reset user data during startup.
2. Start the missing services as background processes from their respective directories.
   - `backend/` — `../venv/Scripts/uvicorn.exe main:app --reload --port 8001`
   - `frontend/` — `npm run dev` with `VITE_API_URL=http://localhost:8001`
3. Verify both URLs and report any failure with its cause. For Mira, check the authenticated teaching status and assigned policy. Starting the app does not authorize enabling paid calls or changing the group.

The local `backend/.env` runs the whole TA6.6 path on 5173 and 8001, and the account signed in decides the group (`teaching_tool.py assign`). Its `TUTOR_AGENT_MODEL` may be `on`: a Group B lesson then makes paid calls, so for an automated check start the backend with `TUTOR_AGENT_MODEL=off` in its environment. For scripted learners without a model, `backend/ta66_demo.py start` is optional. It has its own databases, learners and ports and calls no model. The guide is `docs/tutor-agent/TA6.6-demo.md`.

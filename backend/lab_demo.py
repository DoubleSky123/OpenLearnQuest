"""Loopback-only teacher demo. No account, study, real database, or model endpoints.

/preview            the starting-point lab's controller (lab_inspector.preview)
/teaching/sandbox   the Tutor Agent demo's scripted students and planners
/teaching/preview   the Tutor Agent demo: moves replayed on a throwaway in-memory
                    database through the real code (teaching/sandbox.py), no model
"""
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.services.lab_inspector import DemoReplay, preview
from app.services.teaching import sandbox
from app.services.teaching.contracts import PreviewRequest


def create_demo(dist: Path | None = None):
    dist = dist or Path(__file__).resolve().parents[1] / "frontend" / "dist-tutor-demo"
    app = FastAPI(openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/")
    def index():
        return FileResponse(dist / "tutor-demo.html", headers={"Cache-Control": "no-store"})

    @app.post("/preview")
    def simulate(body: DemoReplay):
        try:
            return preview(body)
        except ValueError as exc:
            raise HTTPException(422, "Invalid demo step.") from exc

    @app.get("/teaching/sandbox")
    def teaching_scripts():
        return {"scripts": sandbox.scripts(), "planners": list(sandbox.PLANNERS), "limit": sandbox.LIMIT,
                "path": {"scripts": sandbox.scripts(path=True), "planners": list(sandbox.PATH_PLANNERS)}}

    @app.post("/teaching/preview")
    def teaching_preview(body: PreviewRequest):
        if not body.script and not body.moves:
            raise HTTPException(422, "Give a script or some moves.")
        try:
            return sandbox.preview([m.model_dump(exclude_none=True) for m in body.moves] if body.moves else None,
                                   script=body.script, planner_kind=body.planner, path=body.path)
        except sandbox.SandboxError as exc:
            raise HTTPException(422, str(exc)) from exc

    app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False))
    return app


if __name__ == "__main__":
    uvicorn.run(create_demo(), host="127.0.0.1", port=8013)


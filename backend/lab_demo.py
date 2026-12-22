"""Loopback-only teacher demo. No account, study, database, or model endpoints."""
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.services.lab_inspector import DemoReplay, preview


def create_demo():
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist-tutor-demo"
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

    app.mount("/assets", StaticFiles(directory=dist / "assets"))
    return app


if __name__ == "__main__":
    uvicorn.run(create_demo(), host="127.0.0.1", port=8013)


from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.routes import auth, progress, tutor, emotion, admin, game_master, city, npc, study, adaptive, teaching
from app.services.adaptive_research import pilot_startup_check
from app.services.teaching.catalog import startup_check as teaching_startup_check

pilot_startup_check()     # ADAPTIVE_LAB_PILOT runs the frozen lab only; refuses to start otherwise
teaching_startup_check()  # TUTOR_AGENT_MODE on/shadow: the skill catalog must hold together

app = FastAPI(title="OpenLearnQuest API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(progress.router)
app.include_router(tutor.router)
app.include_router(emotion.router)
app.include_router(admin.router)
app.include_router(game_master.router)
app.include_router(city.router)
app.include_router(npc.router)
app.include_router(study.router)
app.include_router(adaptive.router)
app.include_router(teaching.router)


@app.get("/health")
def health():
    return {"status": "ok"}

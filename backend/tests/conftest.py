"""Shared fixtures. Run from backend/:  venv/Scripts/python.exe -m pytest tests/ -q

The `db` fixture is an in-memory SQLite database with the full schema — fast,
isolated per test, no Postgres needed. These tests cover the deterministic
core with offline model substitutes. See the teaching-evaluation workflow
for paired synthetic replays and separately authorized live checks.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))  # backend/ on path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base


@pytest.fixture(autouse=True)
def _tutor_agent_defaults(monkeypatch):
    """Every test starts from the Tutor Agent's documented defaults, whatever the local
    backend/.env says: with TUTOR_AGENT_MODEL=off there (a sensible local setting), 29
    planner tests failed because the fake model was never called. A test that needs
    another value sets it in its own fixture (autouse fixtures run first).

    One exception: the first lesson's warm-up (TUTOR_AGENT_PLACEMENT, on by default) is
    off here, so a lesson's tests begin at its first question, as the golden students
    and the lesson view fixtures do; test_teaching_placement.py turns it on."""
    from app.config import settings
    for name, value in (
        ("tutor_agent_mode", "off"), ("tutor_agent_policy", "rule"), ("tutor_agent_model", "on"),
        ("tutor_agent_episodes", True), ("tutor_agent_memory_summary", "off"), ("tutor_agent_placement", "off"),
        ("tutor_agent_map", "ordered"),
    ):
        monkeypatch.setattr(settings, name, value)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()

"""
Database setup for the Research Crew API.

Uses SQLite by default (zero-setup, file-based) via SQLAlchemy's ORM.
Swap DATABASE_URL to a Postgres/MySQL DSN for production deployments —
no other code needs to change.
"""

from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./research_crew.db")

# check_same_thread=False is required for SQLite when accessed from the
# background-task threadpool FastAPI/Starlette uses for sync endpoints.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: yields a request-scoped DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Called once at app startup."""
    from api import models  # noqa: F401  (ensures models are registered on Base)

    Base.metadata.create_all(bind=engine)

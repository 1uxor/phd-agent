"""SQLite database setup and helpers."""

from __future__ import annotations

from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "phd.db"


def get_engine(db_path: Path = DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{db_path}", echo=False)


def init_db(db_path: Path = DB_PATH):
    """Create all tables if they don't exist."""
    import core.models  # noqa: F401 — ensure all models are registered

    engine = get_engine(db_path)
    SQLModel.metadata.create_all(engine)
    return engine


def get_session(db_path: Path = DB_PATH) -> Session:
    engine = get_engine(db_path)
    return Session(engine)

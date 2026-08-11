"""Database configuration shared by the OpenBook API and management CLI."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from context_model import load_dotenv


ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


class Base(DeclarativeBase):
    pass


def database_url() -> str:
    configured = os.environ.get("OPENBOOK_DATABASE_URL", "").strip()
    if configured:
        return configured
    data_directory = ROOT / "data"
    data_directory.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(data_directory / 'openbook.db').as_posix()}"


def build_engine(url: str | None = None) -> Engine:
    resolved = url or database_url()
    options: dict = {"pool_pre_ping": True}
    if resolved.startswith("sqlite:"):
        options["connect_args"] = {"check_same_thread": False}
    engine = create_engine(resolved, **options)
    if resolved.startswith("sqlite:"):
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:  # type: ignore[no-untyped-def]
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


def initialize_database() -> None:
    """Create local-development tables; production deploys should use Alembic."""
    from models import Base as ModelsBase  # noqa: F401 - registers mapped classes

    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)

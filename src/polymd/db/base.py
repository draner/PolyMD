"""SQLAlchemy 2.x engine, declarative base, and Alembic migration helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Declarative base for all PolyMD ORM models."""


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return
    if not url.database or url.database == ":memory:":
        return
    if url.query.get("mode") == "memory":
        return
    db_path = Path(url.database).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str) -> Engine:
    """Create a portable SQLAlchemy 2.x Engine from ``database_url``.

    - For file-backed SQLite URLs, creates missing parent directories automatically.
    - Enables ``PRAGMA foreign_keys=ON`` and ``PRAGMA journal_mode=WAL`` on SQLite connections.
    - Enables ``pool_pre_ping=True`` for non-SQLite dialects (e.g., PostgreSQL).
    """
    _ensure_sqlite_parent_dir(database_url)
    url = make_url(database_url)
    is_sqlite = url.get_backend_name() == "sqlite"

    engine_kwargs: dict[str, Any] = {}
    if is_sqlite:
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_pre_ping"] = True

    engine = create_engine(database_url, **engine_kwargs)

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
            finally:
                cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a configured SQLAlchemy session factory bound to ``engine``."""
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def _build_alembic_config(database_url: str) -> Config:
    migrations_dir = Path(__file__).resolve().parent / "migrations"
    cfg = Config()
    cfg.set_main_option("script_location", str(migrations_dir).replace("%", "%%"))
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return cfg


def run_migrations(database_url: str, revision: str = "head") -> None:
    """Programmatically run Alembic ``upgrade`` to ``revision``.

    Resolves ``script_location`` relative to ``polymd.db`` so migrations work
    from any working directory and when installed as a wheel. Creates parent
    directories for file-backed SQLite URLs before running.
    """
    _ensure_sqlite_parent_dir(database_url)
    cfg = _build_alembic_config(database_url)
    command.upgrade(cfg, revision)


def downgrade_migrations(database_url: str, revision: str = "base") -> None:
    """Programmatically run Alembic ``downgrade`` to ``revision``."""
    cfg = _build_alembic_config(database_url)
    command.downgrade(cfg, revision)

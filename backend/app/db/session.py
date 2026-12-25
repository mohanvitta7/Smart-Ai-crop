"""Database engine, session factory, and initialization.

Uses PostgreSQL (+ PostGIS when available) when DATABASE_URL points to Postgres,
and falls back cleanly to local SQLite for zero-dependency development and tests.
"""
from collections.abc import Generator
import logging
import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app import config

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def _build_engine(url: str):
    is_sqlite = url.startswith("sqlite")
    if config.IS_RENDER and is_sqlite and not os.getenv("ALLOW_EPHEMERAL_SQLITE"):
        raise RuntimeError(
            "Refusing to use Render's temporary filesystem for SQLite in production. "
            "Set DATABASE_URL to your Neon PostgreSQL connection string."
        )
    kwargs: dict = {"pool_pre_ping": True}
    if is_sqlite:
        config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Tuned for Neon Serverless PostgreSQL + Render Free Web Service
        kwargs["pool_size"] = 3
        kwargs["max_overflow"] = 5
        kwargs["pool_recycle"] = 300
    engine = create_engine(url, **kwargs)
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()
    return engine


engine = _build_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def db_dialect() -> str:
    return engine.dialect.name


def init_db() -> None:
    """Create tables if missing; enable PostGIS extension when running on PostgreSQL."""
    from app.db import models  # noqa: F401 — register ORM metadata

    if engine.dialect.name == "postgresql":
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
        except Exception as exc:
            logger.warning("PostGIS extension activation skipped: %s", exc)
    Base.metadata.create_all(bind=engine)


def db_healthcheck() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            postgis_version = None
            if engine.dialect.name == "postgresql":
                try:
                    postgis_version = conn.execute(text("SELECT PostGIS_Version()")).scalar()
                except Exception:
                    postgis_version = None
        return {
            "connected": True,
            "dialect": engine.dialect.name,
            "postgis_version": postgis_version,
        }
    except Exception as exc:
        logger.error("Database healthcheck failed: %s", exc)
        return {"connected": False, "dialect": engine.dialect.name, "error": "Database unreachable"}

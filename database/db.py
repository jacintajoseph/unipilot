import contextlib
import contextvars
from pathlib import Path
from typing import Dict, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.orm import scoped_session, sessionmaker

from config import BASE_DIR, DATABASE_URL
from database.models import Base

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)

SessionFactory = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)
ScopedSession = scoped_session(SessionFactory)

_ACTIVE_WORKSPACE_DB: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "active_workspace_db", default=None
)
_WORKSPACE_FACTORIES: Dict[str, sessionmaker] = {}


def set_active_workspace_db(workspace_db_path: Optional[str]) -> None:
    """Bind the current execution context to a user's workspace SQLite path (or None for primary DB)."""
    _ACTIVE_WORKSPACE_DB.set((workspace_db_path or "").strip() or None)


def _apply_schema_and_migrations(target_engine) -> None:
    Base.metadata.create_all(bind=target_engine)
    migrations = {
        "courses": [
            ("course_code", "TEXT"),
            ("assessment_type", "TEXT DEFAULT 'Theory'"),
            ("assessment_config_json", "TEXT"),
            ("attendance_marks_override", "FLOAT"),
            ("portal_attendance_pct", "FLOAT"),
            ("attendance_sync_source", "TEXT DEFAULT 'manual'"),
            ("attendance_synced_at", "DATETIME"),
            ("syllabus_text", "TEXT"),
            ("syllabus_topics_json", "TEXT"),
        ],
        "mark_entries": [
            ("status", "TEXT DEFAULT 'not_entered'"),
        ],
        "settings": [
            ("default_subject_attendance_cutoff", "FLOAT DEFAULT 75.0"),
            ("attendance_unit", "TEXT DEFAULT 'hours'"),
            ("preferred_start_hour", "INTEGER DEFAULT 18"),
            ("preferred_end_hour", "INTEGER DEFAULT 22"),
            ("break_minutes", "INTEGER DEFAULT 15"),
            ("revision_reserve_days", "INTEGER DEFAULT 2"),
            ("excluded_courses_json", "TEXT DEFAULT '[]'"),
        ],
        "tasks": [
            ("start_time", "TEXT"),
            ("end_time", "TEXT"),
            ("completed_minutes", "INTEGER DEFAULT 0"),
            ("is_fixed", "BOOLEAN DEFAULT 0"),
            ("is_revision", "BOOLEAN DEFAULT 0"),
            ("priority_score", "FLOAT DEFAULT 0.0"),
            ("item_type", "TEXT DEFAULT 'study_session'"),
            ("description", "TEXT"),
            ("category", "TEXT"),
        ],
        "fixed_commitments": [
            ("description", "TEXT"),
            ("venue", "TEXT"),
            ("estimated_hours", "FLOAT"),
        ],
        "user_accounts": [
            ("is_legacy_owner", "BOOLEAN DEFAULT 0"),
            ("workspace_db_path", "TEXT"),
        ],
    }
    with target_engine.connect() as conn:
        for table_name, cols in migrations.items():
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()}
            for col_name, col_def in cols:
                if col_name not in existing:
                    try:
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        pass
        try:
            conn.execute(
                text(
                    "UPDATE mark_entries SET status = CASE WHEN is_confirmed = 1 THEN 'confirmed' ELSE 'expected' END "
                    "WHERE scored_marks IS NOT NULL AND (status IS NULL OR status = 'not_entered')"
                )
            )
            conn.commit()
        except Exception:
            pass


def init_db():
    """Initializes primary database schema and safely migrates new columns on existing SQLite tables."""
    _apply_schema_and_migrations(engine)


def _get_workspace_factory(rel_or_abs_path: str) -> sessionmaker:
    resolved = Path(rel_or_abs_path)
    if not resolved.is_absolute():
        resolved = BASE_DIR / resolved
    resolved.parent.mkdir(parents=True, exist_ok=True)
    key = str(resolved.resolve())
    if key not in _WORKSPACE_FACTORIES:
        ws_engine = create_engine(
            f"sqlite:///{key}",
            connect_args={"check_same_thread": False},
            echo=False,
        )
        _apply_schema_and_migrations(ws_engine)
        _WORKSPACE_FACTORIES[key] = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=ws_engine,
            expire_on_commit=False,
        )
    return _WORKSPACE_FACTORIES[key]


def get_db():
    """Yields a database session."""
    db = ScopedSession()
    try:
        yield db
    finally:
        db.close()


@contextlib.contextmanager
def get_auth_db_session():
    """Always yields a session on the central auth DB (user_accounts)."""
    db = ScopedSession()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextlib.contextmanager
def get_db_session():
    """Context manager for active workspace database operations."""
    ws_path = _ACTIVE_WORKSPACE_DB.get()
    if ws_path:
        factory = _get_workspace_factory(ws_path)
        db = factory()
    else:
        db = ScopedSession()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

import contextlib
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session
from config import DATABASE_URL
from database.models import Base

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False
)

SessionFactory = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False
)
ScopedSession = scoped_session(SessionFactory)

def init_db():
    """Initializes database schema and safely migrates new columns on existing SQLite tables."""
    Base.metadata.create_all(bind=engine)
    migrations = {
        "courses": [
            ("syllabus_text", "TEXT"),
            ("syllabus_topics_json", "TEXT"),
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
    }
    with engine.connect() as conn:
        from sqlalchemy import text
        for table_name, cols in migrations.items():
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()}
            for col_name, col_def in cols:
                if col_name not in existing:
                    try:
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        pass

def get_db():
    """Yields a database session."""
    db = ScopedSession()
    try:
        yield db
    finally:
        db.close()

@contextlib.contextmanager
def get_db_session():
    """Context manager for database operations."""
    db = ScopedSession()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


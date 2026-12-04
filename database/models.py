import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, Text, Date, DateTime, ForeignKey
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class Profile(Base):
    __tablename__ = "profile"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), default="")
    university = Column(String(150), default="")
    programme = Column(String(150), default="")
    semester = Column(String(50), default="")
    register_number = Column(String(50), default="")
    previous_cgpa = Column(Float, nullable=True)
    previous_credits = Column(Integer, nullable=True)


class Setting(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    overall_attendance_cutoff = Column(Float, default=85.0)
    default_subject_attendance_cutoff = Column(Float, default=75.0)
    attendance_unit = Column(String(20), default="hours")  # 'hours' or 'classes'
    cgpa_scale = Column(Float, default=5.0)
    grade_table_json = Column(Text, nullable=True)
    assessment_weights_json = Column(Text, nullable=True)
    weekday_study_hours = Column(Float, default=3.0)
    weekend_study_hours = Column(Float, default=5.0)
    days_off_json = Column(Text, default="[]")
    preferred_start_hour = Column(Integer, default=18)
    preferred_end_hour = Column(Integer, default=22)
    break_minutes = Column(Integer, default=15)
    revision_reserve_days = Column(Integer, default=2)
    excluded_courses_json = Column(Text, default="[]")


class Course(Base):
    __tablename__ = "courses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(150), nullable=False, unique=True)
    course_code = Column(String(40), nullable=True)
    credits = Column(Integer, default=4)
    assessment_type = Column(String(30), default="Theory")  # 'Theory', 'Hybrid / Lab', 'Practical'
    assessment_config_json = Column(Text, nullable=True)
    attendance_marks_override = Column(Float, nullable=True)
    portal_attendance_pct = Column(Float, nullable=True)
    attendance_sync_source = Column(String(30), default="manual")
    attendance_synced_at = Column(DateTime, nullable=True)
    total_classes_expected = Column(Integer, nullable=True)
    attended_classes = Column(Integer, default=0)
    held_classes = Column(Integer, default=0)
    cutoff_pct = Column(Float, nullable=True)
    exam_date = Column(Date, nullable=True)
    color = Column(String(20), default="#4F46E5")
    syllabus_text = Column(Text, nullable=True)
    syllabus_topics_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    tasks = relationship("Task", back_populates="course", cascade="all, delete-orphan")
    marks = relationship("MarkEntry", back_populates="course", cascade="all, delete-orphan")
    notes = relationship("Note", back_populates="course", cascade="all, delete-orphan")
    quizzes = relationship("QuizAttempt", back_populates="course", cascade="all, delete-orphan")
    aliases = relationship("CourseAlias", back_populates="course", cascade="all, delete-orphan")
    attendance_sessions = relationship("AttendanceSession", back_populates="course", cascade="all, delete-orphan")


class CourseAlias(Base):
    __tablename__ = "course_aliases"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    alias = Column(String(120), nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    course = relationship("Course", back_populates="aliases")


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), nullable=False)
    date = Column(Date, nullable=False)
    duration_hours = Column(Float, default=1.0)
    start_time = Column(String(10), nullable=True)
    end_time = Column(String(10), nullable=True)
    completed_minutes = Column(Integer, default=0)
    is_fixed = Column(Boolean, default=False)
    is_revision = Column(Boolean, default=False)
    priority_score = Column(Float, default=0.0)
    item_type = Column(String(30), default="study_session")  # 'study_task', 'study_session', 'fixed_event', 'assignment_deadline'
    description = Column(Text, nullable=True)
    category = Column(String(50), nullable=True)
    status = Column(String(20), default="todo")  # 'todo', 'done', 'skipped', 'missed'
    source = Column(String(20), default="manual")  # 'ai', 'manual', 'scheduler'
    topic_ref = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    course = relationship("Course", back_populates="tasks")


class FixedCommitment(Base):
    __tablename__ = "fixed_commitments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), nullable=False)
    commitment_type = Column(String(30), default="personal")  # 'class', 'personal', 'assignment', 'exam'
    date = Column(Date, nullable=True)
    start_time = Column(String(10), nullable=True)
    end_time = Column(String(10), nullable=True)
    weekday = Column(Integer, nullable=True)  # 0=Mon..6=Sun for recurring weekly commitments
    is_recurring = Column(Boolean, default=False)
    description = Column(Text, nullable=True)
    venue = Column(String(120), nullable=True)
    estimated_hours = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class MarkEntry(Base):
    __tablename__ = "mark_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    component = Column(String(100), nullable=False)
    max_marks = Column(Float, default=100.0)
    scored_marks = Column(Float, nullable=True)
    is_confirmed = Column(Boolean, default=False)
    status = Column(String(20), default="not_entered")  # 'not_entered', 'expected', 'confirmed'

    course = relationship("Course", back_populates="marks")


class SemesterRecord(Base):
    __tablename__ = "semester_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    semester_number = Column(Integer, nullable=False, default=1)
    course_name = Column(String(150), nullable=False)
    course_code = Column(String(40), nullable=True)
    credits = Column(Float, nullable=False, default=4.0)
    grade_letter = Column(String(10), nullable=False, default="A")
    grade_points = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class Note(Base):
    __tablename__ = "notes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), nullable=False)
    topic = Column(String(200), nullable=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    course = relationship("Course", back_populates="notes")


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    topic = Column(String(200), nullable=True)
    score = Column(Integer, default=0)
    total_questions = Column(Integer, default=5)
    questions_json = Column(Text, nullable=True)
    attempted_at = Column(DateTime, default=datetime.datetime.utcnow)

    course = relationship("Course", back_populates="quizzes")


class RescheduleLog(Base):
    __tablename__ = "reschedule_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)
    description = Column(String(200), default="")
    backup_data_json = Column(Text, nullable=False)


class DeletionHistory(Base):
    __tablename__ = "deletion_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    operation_id = Column(String(64), nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    approved_scope_json = Column(Text, nullable=False)
    snapshot_json = Column(Text, nullable=False)
    restored = Column(Boolean, default=False)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    role = Column(String(20), nullable=False)  # 'user' or 'assistant'
    content = Column(Text, nullable=False)
    actions_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class AttendanceActivity(Base):
    __tablename__ = "attendance_activities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(150), nullable=False, unique=True)
    category = Column(String(50), default="Extracurricular")  # 'Extracurricular', 'Other Course', 'Lab / Workshop'
    attended_classes = Column(Integer, default=0)
    held_classes = Column(Integer, default=0)
    total_classes_expected = Column(Integer, nullable=True)
    cutoff_pct = Column(Float, nullable=True)
    include_in_overall = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    attendance_sessions = relationship("AttendanceSession", back_populates="activity", cascade="all, delete-orphan")


class AttendanceSession(Base):
    __tablename__ = "attendance_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    activity_id = Column(Integer, ForeignKey("attendance_activities.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), default="Class Session")
    session_date = Column(Date, nullable=False)
    start_time = Column(String(10), nullable=True)
    end_time = Column(String(10), nullable=True)
    duration_hours = Column(Float, default=1.0)
    status = Column(String(20), default="scheduled")  # 'scheduled', 'attended', 'missed', 'cancelled'
    shared_group_id = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    course = relationship("Course", back_populates="attendance_sessions")
    activity = relationship("AttendanceActivity", back_populates="attendance_sessions")


class UserAccount(Base):
    __tablename__ = "user_accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(200), nullable=False, unique=True, index=True)
    full_name = Column(String(150), nullable=False)
    degree_semester = Column(String(150), nullable=True)
    password_hash = Column(String(128), nullable=False)
    password_salt = Column(String(64), nullable=False)
    auth_provider = Column(String(30), default="local")  # 'local' or 'google'
    is_legacy_owner = Column(Boolean, default=False)
    workspace_db_path = Column(String(300), nullable=True)
    remember_token_hash = Column(String(128), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)

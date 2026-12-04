import json
import datetime
import uuid
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from config import (
    DEFAULT_GRADE_SCALE_5PT,
    CHRIST_MCA_GRADE_SCALE_4PT,
    CHRIST_MCA_GRADE_SCALE_10PT,
    DEFAULT_ASSESSMENT_WEIGHTS,
    COURSE_COLORS,
)
from database.models import (
    Profile, Setting, Course, CourseAlias, Task, MarkEntry, Note, QuizAttempt, RescheduleLog,
    DeletionHistory, ChatMessage, AttendanceActivity, AttendanceSession, FixedCommitment,
    SemesterRecord,
)

# ----------------- PROFILE -----------------

def get_profile(db: Session) -> Profile:
    profile = db.query(Profile).first()
    if not profile:
        profile = Profile(
            name="",
            university="",
            programme="",
            semester="",
            register_number=""
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile

def update_profile(db: Session, **kwargs) -> Profile:
    profile = get_profile(db)
    for key, value in kwargs.items():
        if hasattr(profile, key):
            setattr(profile, key, value)
    db.commit()
    db.refresh(profile)
    return profile

# ----------------- SETTINGS -----------------

def get_settings(db: Session) -> Setting:
    settings = db.query(Setting).first()
    if not settings:
        settings = Setting(
            overall_attendance_cutoff=85.0,
            default_subject_attendance_cutoff=75.0,
            attendance_unit="hours",
            cgpa_scale=4.0,
            grade_table_json=json.dumps(CHRIST_MCA_GRADE_SCALE_4PT),
            assessment_weights_json=json.dumps(DEFAULT_ASSESSMENT_WEIGHTS),
            weekday_study_hours=3.0,
            weekend_study_hours=5.0,
            days_off_json="[]"
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    else:
        changed = False
        if getattr(settings, "default_subject_attendance_cutoff", None) is None:
            settings.default_subject_attendance_cutoff = 75.0
            changed = True
        if not getattr(settings, "attendance_unit", None):
            settings.attendance_unit = "hours"
            changed = True
        if changed:
            db.commit()
            db.refresh(settings)
    return settings

def update_settings(db: Session, **kwargs) -> Setting:
    settings = get_settings(db)
    for key, value in kwargs.items():
        if hasattr(settings, key):
            setattr(settings, key, value)
    db.commit()
    db.refresh(settings)
    return settings

# ----------------- COURSES -----------------

def get_courses(db: Session) -> List[Course]:
    return db.query(Course).order_by(Course.name).all()

def get_course_by_id(db: Session, course_id: int) -> Optional[Course]:
    return db.query(Course).filter(Course.id == course_id).first()

def get_course_by_name(db: Session, name: str) -> Optional[Course]:
    return db.query(Course).filter(Course.name.ilike(name.strip())).first()

def create_course(
    db: Session,
    name: str,
    credits: int = 4,
    total_classes_expected: Optional[int] = None,
    attended_classes: int = 0,
    held_classes: int = 0,
    cutoff_pct: Optional[float] = None,
    exam_date: Optional[datetime.date] = None,
    color: Optional[str] = None,
    course_code: Optional[str] = None,
    assessment_type: str = "Theory",
    assessment_config_json: Optional[str] = None,
) -> Course:
    from config import DEFAULT_ASSESSMENT_TEMPLATES
    existing_count = db.query(Course).count()
    assigned_color = color or COURSE_COLORS[existing_count % len(COURSE_COLORS)]
    norm_type = assessment_type if assessment_type in DEFAULT_ASSESSMENT_TEMPLATES else "Theory"
    cfg_json = assessment_config_json or json.dumps(DEFAULT_ASSESSMENT_TEMPLATES[norm_type])

    course = Course(
        name=name.strip(),
        course_code=course_code.strip() if isinstance(course_code, str) and course_code.strip() else None,
        credits=credits,
        assessment_type=norm_type,
        assessment_config_json=cfg_json,
        total_classes_expected=total_classes_expected,
        attended_classes=attended_classes,
        held_classes=held_classes,
        cutoff_pct=cutoff_pct,
        exam_date=exam_date,
        color=assigned_color
    )
    db.add(course)
    db.commit()
    db.refresh(course)

    # Initialize empty assessment components (excluding automatic Attendance component)
    for comp_cfg in json.loads(cfg_json):
        if comp_cfg.get("is_attendance"):
            continue
        mark_entry = MarkEntry(
            course_id=course.id,
            component=comp_cfg["name"],
            max_marks=float(comp_cfg.get("max_marks", 100.0)),
            scored_marks=None,
            is_confirmed=False,
            status="not_entered",
        )
        db.add(mark_entry)
    db.commit()

    return course

def update_course(db: Session, course_id: int, **kwargs) -> Optional[Course]:
    course = get_course_by_id(db, course_id)
    if not course:
        return None
    for key, value in kwargs.items():
        if hasattr(course, key):
            setattr(course, key, value)
    db.commit()
    db.refresh(course)
    return course


def change_course_assessment_type(db: Session, course_id: int, new_type: str) -> Optional[Course]:
    """Update a single course's assessment type independently and load its default component weights."""
    from core.grades import get_course_assessment_components, normalize_assessment_type

    course = get_course_by_id(db, course_id)
    if not course:
        return None
    norm_type = normalize_assessment_type(new_type)
    course.assessment_type = norm_type
    course.assessment_config_json = json.dumps(get_course_assessment_components(norm_type, None))
    if norm_type == "Practical":
        course.attendance_marks_override = None
        course.portal_attendance_pct = None
        course.attendance_sync_source = "disabled"
    elif getattr(course, "attendance_sync_source", None) == "disabled":
        course.attendance_sync_source = "manual"
    db.commit()
    db.refresh(course)
    return course

def delete_course(db: Session, course_id: int) -> bool:
    course = get_course_by_id(db, course_id)
    if not course:
        return False
    db.delete(course)
    db.commit()
    return True

# ----------------- TASKS -----------------

def get_tasks(
    db: Session,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    course_id: Optional[int] = None,
    status: Optional[str] = None
) -> List[Task]:
    query = db.query(Task)
    if start_date:
        query = query.filter(Task.date >= start_date)
    if end_date:
        query = query.filter(Task.date <= end_date)
    if course_id:
        query = query.filter(Task.course_id == course_id)
    if status:
        query = query.filter(Task.status == status)
    return query.order_by(Task.date.asc(), Task.id.asc()).all()

def get_task_by_id(db: Session, task_id: int) -> Optional[Task]:
    return db.query(Task).filter(Task.id == task_id).first()

def create_task(
    db: Session,
    title: str,
    date: datetime.date,
    course_id: Optional[int] = None,
    duration_hours: float = 1.0,
    status: str = "todo",
    source: str = "manual",
    topic_ref: Optional[str] = None,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    completed_minutes: int = 0,
    is_fixed: bool = False,
    is_revision: bool = False,
    priority_score: float = 0.0,
    item_type: str = "study_session",
    description: Optional[str] = None,
    category: Optional[str] = None
) -> Task:
    task = Task(
        course_id=course_id,
        title=title.strip(),
        date=date,
        duration_hours=duration_hours,
        status=status,
        source=source,
        topic_ref=topic_ref,
        start_time=start_time,
        end_time=end_time,
        completed_minutes=completed_minutes,
        is_fixed=is_fixed,
        is_revision=is_revision,
        priority_score=priority_score,
        item_type=item_type,
        description=description,
        category=category
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task

def update_task(db: Session, task_id: int, **kwargs) -> Optional[Task]:
    task = get_task_by_id(db, task_id)
    if not task:
        return None
    for key, value in kwargs.items():
        if hasattr(task, key):
            setattr(task, key, value)
    db.commit()
    db.refresh(task)
    return task

def delete_task(db: Session, task_id: int) -> bool:
    task = get_task_by_id(db, task_id)
    if not task:
        return False
    db.delete(task)
    db.commit()
    return True

def get_overdue_tasks(db: Session, today: datetime.date) -> List[Task]:
    return db.query(Task).filter(Task.date < today, Task.status == "todo").order_by(Task.date.asc()).all()

def _build_tasks_snapshot(db: Session) -> List[Dict[str, Any]]:
    tasks = db.query(Task).all()
    return [
        {
            "id": t.id,
            "course_id": t.course_id,
            "title": t.title,
            "date": t.date.isoformat(),
            "duration_hours": t.duration_hours,
            "status": t.status,
            "source": t.source,
            "topic_ref": t.topic_ref,
            "start_time": t.start_time,
            "end_time": t.end_time,
            "completed_minutes": t.completed_minutes or 0,
            "is_fixed": bool(t.is_fixed),
            "is_revision": bool(t.is_revision),
            "priority_score": float(t.priority_score or 0.0),
            "item_type": getattr(t, "item_type", "study_session") or "study_session",
            "description": getattr(t, "description", None),
            "category": getattr(t, "category", None),
        }
        for t in tasks
    ]

def backup_tasks_state(db: Session, description: str = "") -> int:
    """Saves a JSON snapshot of all current tasks for Undo support."""
    snapshot = _build_tasks_snapshot(db)
    log = RescheduleLog(
        description=description,
        backup_data_json=json.dumps(snapshot)
    )
    db.add(log)
    db.commit()
    return log.id

def restore_deletion_operation(db: Session, operation_id: Optional[str] = None) -> Tuple[bool, str]:
    """
    Restores deleted planner items across ALL affected tables (`tasks`, `fixed_commitments`, `course_exams`)
    from `DeletionHistory` atomically in a single SQLite transaction.
    """
    query = db.query(DeletionHistory).filter(DeletionHistory.restored == False)  # noqa: E712
    if operation_id:
        hist = query.filter(DeletionHistory.operation_id == operation_id).first()
    else:
        hist = query.order_by(DeletionHistory.id.desc()).first()
    if not hist:
        return False, "No un-restored deletion snapshot found."

    try:
        snapshot = json.loads(hist.snapshot_json or "[]")
        restored_counts = {"tasks": 0, "fixed_commitments": 0, "course_exams": 0}
        for entry in snapshot:
            table = entry.get("source_table")
            rec_id = entry.get("record_id")
            data = entry.get("record_data") or {}
            if table == "tasks":
                exists = db.query(Task).filter(Task.id == int(rec_id)).first()
                if not exists:
                    db.add(Task(
                        id=int(rec_id),
                        course_id=data.get("course_id"),
                        title=data["title"],
                        date=datetime.date.fromisoformat(data["date"]),
                        duration_hours=float(data.get("duration_hours", 1.0)),
                        status=data.get("status", "todo"),
                        source=data.get("source", "manual"),
                        topic_ref=data.get("topic_ref"),
                        start_time=data.get("start_time"),
                        end_time=data.get("end_time"),
                        completed_minutes=int(data.get("completed_minutes", 0)),
                        is_fixed=bool(data.get("is_fixed", False)),
                        is_revision=bool(data.get("is_revision", False)),
                        priority_score=float(data.get("priority_score", 0.0)),
                        item_type=data.get("item_type", "study_session"),
                        description=data.get("description"),
                        category=data.get("category"),
                    ))
                    restored_counts["tasks"] += 1
            elif table == "fixed_commitments":
                exists = db.query(FixedCommitment).filter(FixedCommitment.id == int(rec_id)).first()
                if not exists:
                    db.add(FixedCommitment(
                        id=int(rec_id),
                        course_id=data.get("course_id"),
                        title=data["title"],
                        commitment_type=data.get("commitment_type", "class"),
                        date=datetime.date.fromisoformat(data["date"]) if data.get("date") else None,
                        start_time=data.get("start_time"),
                        end_time=data.get("end_time"),
                        weekday=data.get("weekday"),
                        is_recurring=bool(data.get("is_recurring", False)),
                        description=data.get("description"),
                        venue=data.get("venue"),
                        estimated_hours=data.get("estimated_hours"),
                    ))
                    restored_counts["fixed_commitments"] += 1
            elif table == "course_exams":
                c_obj = db.query(Course).filter(Course.id == int(rec_id)).first()
                if c_obj and data.get("exam_date"):
                    c_obj.exam_date = datetime.date.fromisoformat(data["exam_date"])
                    restored_counts["course_exams"] += 1

        hist.restored = True
        db.commit()
        total = sum(restored_counts.values())
        return True, (
            f"Restored {total} planner record(s): "
            f"{restored_counts['tasks']} task(s), "
            f"{restored_counts['fixed_commitments']} fixed commitment(s), "
            f"{restored_counts['course_exams']} exam date(s)."
        )
    except Exception as ex:
        db.rollback()
        return False, f"Failed to restore deleted records: {ex}"


def undo_last_reschedule(db: Session) -> bool:
    """
    Restores the most recent planner modification across ALL affected tables
    (checking both `DeletionHistory` and `RescheduleLog`).
    """
    latest_del = (
        db.query(DeletionHistory)
        .filter(DeletionHistory.restored == False)  # noqa: E712
        .order_by(DeletionHistory.id.desc())
        .first()
    )
    latest_log = db.query(RescheduleLog).order_by(RescheduleLog.id.desc()).first()

    if latest_del and (not latest_log or latest_del.created_at >= latest_log.timestamp):
        ok, _ = restore_deletion_operation(db, operation_id=latest_del.operation_id)
        if ok and latest_log and abs((latest_del.created_at - latest_log.timestamp).total_seconds()) <= 2:
            # Remove paired RescheduleLog created by the same commit_schedule_proposal call
            try:
                db.delete(latest_log)
                db.commit()
            except Exception:
                db.rollback()
        return ok

    if not latest_log:
        return False

    try:
        snapshot = json.loads(latest_log.backup_data_json)
        db.query(Task).delete()
        for item in snapshot:
            task = Task(
                id=item["id"],
                course_id=item["course_id"],
                title=item["title"],
                date=datetime.date.fromisoformat(item["date"]),
                duration_hours=item["duration_hours"],
                status=item["status"],
                source=item["source"],
                topic_ref=item.get("topic_ref"),
                start_time=item.get("start_time"),
                end_time=item.get("end_time"),
                completed_minutes=item.get("completed_minutes", 0),
                is_fixed=bool(item.get("is_fixed", False)),
                is_revision=bool(item.get("is_revision", False)),
                priority_score=float(item.get("priority_score", 0.0)),
                item_type=item.get("item_type", "study_session"),
                description=item.get("description"),
                category=item.get("category")
            )
            db.add(task)
        db.delete(latest_log)
        db.commit()
        return True
    except Exception:
        db.rollback()
        return False


# ----------------- UNIFIED PLANNER QUERY & SAFE MULTI-TABLE DELETION -----------------

def query_planner_items(
    db: Session,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    item_types: Optional[List[str]] = None,
    status: Optional[str] = None,
    include_completed: bool = False,
    course_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Unified Planner Query Layer across `tasks`, `fixed_commitments`, and `courses.exam_date`.
    Always preserves `item_type`, `source_table`, and exact table primary-key `record_id`.
    """
    from core.planner_items import ALLOWED_PLANNER_ITEM_TYPES, classify_task_record

    allowed_set = set(item_types) if item_types is not None else set(ALLOWED_PLANNER_ITEM_TYPES)
    results: List[Dict[str, Any]] = []

    # 1. Query `tasks` table
    task_query = db.query(Task)
    if start_date:
        task_query = task_query.filter(Task.date >= start_date)
    if end_date:
        task_query = task_query.filter(Task.date <= end_date)
    if course_id is not None:
        task_query = task_query.filter(Task.course_id == course_id)
    for t in task_query.order_by(Task.date.asc(), Task.id.asc()).all():
        itype = classify_task_record(t).value
        if itype not in allowed_set:
            continue
        if status and status != "all" and t.status != status:
            continue
        if not include_completed and status != "done" and t.status == "done":
            continue
        results.append({
            "item_type": itype,
            "subtype": itype,
            "source_table": "tasks",
            "record_id": t.id,
            "title": t.title,
            "course_id": t.course_id,
            "start_date": t.date.isoformat(),
            "end_date": t.date.isoformat(),
            "start_time": t.start_time,
            "end_time": t.end_time,
            "status": t.status,
            "duration_hours": float(t.duration_hours or 1.0),
        })

    # 2. Query `fixed_commitments` table
    if "fixed_event" in allowed_set or "assignment_deadline" in allowed_set:
        fc_query = db.query(FixedCommitment)
        if course_id is not None:
            fc_query = fc_query.filter(FixedCommitment.course_id == course_id)
        for fc in fc_query.order_by(FixedCommitment.date.asc(), FixedCommitment.id.asc()).all():
            mapped_type = "assignment_deadline" if fc.commitment_type == "assignment" else "fixed_event"
            if mapped_type not in allowed_set:
                continue
            if status == "done":
                continue
            if fc.date:
                if start_date and fc.date < start_date:
                    continue
                if end_date and fc.date > end_date:
                    continue
                d_iso = fc.date.isoformat()
            else:
                # Recurring commitments have no single date; exclude from strict bounded date-range clears
                if start_date or end_date:
                    continue
                d_iso = None
            results.append({
                "item_type": mapped_type,
                "subtype": fc.commitment_type or "class",
                "source_table": "fixed_commitments",
                "record_id": fc.id,
                "title": fc.title,
                "course_id": fc.course_id,
                "start_date": d_iso,
                "end_date": d_iso,
                "start_time": fc.start_time,
                "end_time": fc.end_time,
                "status": "fixed",
                "duration_hours": float(fc.estimated_hours or 0.0),
            })

    # 3. Query `courses.exam_date` (ONLY clears exam_date field, never deletes Course or syllabus!)
    if "fixed_event" in allowed_set and status != "done":
        c_query = db.query(Course).filter(Course.exam_date.isnot(None))
        if course_id is not None:
            c_query = c_query.filter(Course.id == course_id)
        for c in c_query.order_by(Course.exam_date.asc(), Course.id.asc()).all():
            if start_date and c.exam_date < start_date:
                continue
            if end_date and c.exam_date > end_date:
                continue
            results.append({
                "item_type": "fixed_event",
                "subtype": "exam",
                "source_table": "course_exams",
                "record_id": c.id,
                "title": f"EXAM – {c.name}",
                "course_id": c.id,
                "start_date": c.exam_date.isoformat(),
                "end_date": c.exam_date.isoformat(),
                "start_time": None,
                "end_time": None,
                "status": "fixed",
                "duration_hours": 0.0,
            })

    return results


def _execute_typed_deletions(
    db: Session,
    items_to_delete: List[Dict[str, Any]],
    approved_scope: Dict[str, Any],
    commit_txn: bool = True,
) -> Dict[str, Any]:
    """
    Deletes exact `(source_table, record_id)` records inside a single transaction,
    capturing complete `DeletionHistory` snapshots before mutation.
    """
    from core.planner_items import ALLOWED_PLANNER_ITEM_TYPES, ALLOWED_SOURCE_TABLES, classify_task_record

    op_id = str(uuid.uuid4())
    include_completed = bool(approved_scope.get("include_completed", False))
    allowed_types = set(approved_scope.get("item_types") or ALLOWED_PLANNER_ITEM_TYPES)

    deleted_counts: Dict[str, int] = {t: 0 for t in ALLOWED_PLANNER_ITEM_TYPES}
    deleted_counts_by_table: Dict[str, int] = {tbl: 0 for tbl in ALLOWED_SOURCE_TABLES}
    snapshot_records: List[Dict[str, Any]] = []
    deleted_summaries: List[str] = []

    try:
        for ref in items_to_delete:
            tbl = ref.get("source_table")
            rec_id = ref.get("record_id")
            itype = ref.get("item_type")

            # Backward-compatible support when legacy caller passes only task_id for `tasks`
            if tbl is None and rec_id is None and ref.get("task_id") is not None:
                tbl = "tasks"
                rec_id = ref["task_id"]

            if tbl not in ALLOWED_SOURCE_TABLES:
                raise ValueError(f"Invalid or unsupported source_table '{tbl}' in deletion reference.")
            if rec_id is None:
                raise ValueError(f"Missing record_id for table '{tbl}'.")

            if tbl == "tasks":
                t = db.query(Task).filter(Task.id == int(rec_id)).first()
                if not t:
                    continue
                actual_type = classify_task_record(t).value
                if itype and itype != actual_type:
                    raise ValueError(f"Type mismatch on tasks#{rec_id}: expected {itype}, actual {actual_type}.")
                if actual_type not in allowed_types:
                    continue
                if t.status == "done" and not include_completed:
                    continue
                snapshot_records.append({
                    "source_table": "tasks",
                    "record_id": t.id,
                    "item_type": actual_type,
                    "record_data": {
                        "id": t.id,
                        "course_id": t.course_id,
                        "title": t.title,
                        "date": t.date.isoformat(),
                        "duration_hours": t.duration_hours,
                        "status": t.status,
                        "source": t.source,
                        "topic_ref": t.topic_ref,
                        "start_time": t.start_time,
                        "end_time": t.end_time,
                        "completed_minutes": t.completed_minutes or 0,
                        "is_fixed": bool(t.is_fixed),
                        "is_revision": bool(t.is_revision),
                        "priority_score": float(t.priority_score or 0.0),
                        "item_type": actual_type,
                        "description": getattr(t, "description", None),
                        "category": getattr(t, "category", None),
                    },
                })
                deleted_summaries.append(f"Removed [{actual_type} | tasks#{t.id}] '{t.title}' ({t.date.strftime('%b %d')})")
                db.delete(t)
                deleted_counts[actual_type] = deleted_counts.get(actual_type, 0) + 1
                deleted_counts_by_table["tasks"] += 1

            elif tbl == "fixed_commitments":
                fc = db.query(FixedCommitment).filter(FixedCommitment.id == int(rec_id)).first()
                if not fc:
                    continue
                actual_type = "assignment_deadline" if fc.commitment_type == "assignment" else "fixed_event"
                if actual_type not in allowed_types:
                    continue
                snapshot_records.append({
                    "source_table": "fixed_commitments",
                    "record_id": fc.id,
                    "item_type": actual_type,
                    "record_data": {
                        "id": fc.id,
                        "course_id": fc.course_id,
                        "title": fc.title,
                        "commitment_type": fc.commitment_type,
                        "date": fc.date.isoformat() if fc.date else None,
                        "start_time": fc.start_time,
                        "end_time": fc.end_time,
                        "weekday": fc.weekday,
                        "is_recurring": bool(fc.is_recurring),
                        "description": getattr(fc, "description", None),
                        "venue": getattr(fc, "venue", None),
                        "estimated_hours": getattr(fc, "estimated_hours", None),
                    },
                })
                d_lbl = fc.date.strftime("%b %d") if fc.date else "recurring"
                deleted_summaries.append(f"Removed [{fc.commitment_type} | fixed_commitments#{fc.id}] '{fc.title}' ({d_lbl})")
                db.delete(fc)
                deleted_counts[actual_type] = deleted_counts.get(actual_type, 0) + 1
                deleted_counts_by_table["fixed_commitments"] += 1

            elif tbl == "course_exams":
                c_obj = db.query(Course).filter(Course.id == int(rec_id)).first()
                if not c_obj or not c_obj.exam_date:
                    continue
                if "fixed_event" not in allowed_types:
                    continue
                old_ex = c_obj.exam_date.isoformat()
                snapshot_records.append({
                    "source_table": "course_exams",
                    "record_id": c_obj.id,
                    "item_type": "fixed_event",
                    "record_data": {
                        "course_id": c_obj.id,
                        "course_name": c_obj.name,
                        "exam_date": old_ex,
                    },
                })
                deleted_summaries.append(f"Cleared exam date [course_exams#{c_obj.id}] 'EXAM – {c_obj.name}' ({old_ex}; course & syllabus preserved)")
                c_obj.exam_date = None
                deleted_counts["fixed_event"] = deleted_counts.get("fixed_event", 0) + 1
                deleted_counts_by_table["course_exams"] += 1

        if snapshot_records:
            db.add(DeletionHistory(
                operation_id=op_id,
                approved_scope_json=json.dumps(approved_scope, default=str),
                snapshot_json=json.dumps(snapshot_records),
                restored=False,
            ))

        if commit_txn:
            db.commit()
        return {
            "success": True,
            "operation_id": op_id,
            "deleted_counts": deleted_counts,
            "deleted_counts_by_table": deleted_counts_by_table,
            "deleted_items": deleted_summaries,
            "error": None,
        }
    except Exception as ex:
        if commit_txn:
            db.rollback()
        raise RuntimeError(f"Typed deletion rolled back: {ex}") from ex


def delete_planner_items_by_scope(
    db: Session,
    scope: Dict[str, Any],
    explicit_items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Validates scope (`start_date`, `end_date`, `item_types`, `include_completed`, `course_id`),
    resolves exact typed records if `explicit_items` is omitted, and executes an atomic
    multi-table deletion with full `DeletionHistory` rollback/undo support.
    """
    from core.planner_items import validate_deletion_scope

    valid, err = validate_deletion_scope(scope)
    if not valid:
        return {
            "success": False,
            "operation_id": None,
            "deleted_counts": {},
            "deleted_counts_by_table": {},
            "deleted_items": [],
            "error": err,
        }

    s_raw = scope.get("start_date")
    e_raw = scope.get("end_date")
    s_date = (s_raw if isinstance(s_raw, datetime.date) else datetime.date.fromisoformat(str(s_raw)[:10])) if s_raw else None
    e_date = (e_raw if isinstance(e_raw, datetime.date) else datetime.date.fromisoformat(str(e_raw)[:10])) if e_raw else None

    target_items = explicit_items
    if target_items is None:
        target_items = query_planner_items(
            db=db,
            start_date=s_date,
            end_date=e_date,
            item_types=scope.get("item_types"),
            include_completed=bool(scope.get("include_completed", False)),
            course_id=scope.get("course_id"),
        )

    try:
        return _execute_typed_deletions(db, target_items, scope, commit_txn=True)
    except Exception as ex:
        db.rollback()
        return {
            "success": False,
            "operation_id": None,
            "deleted_counts": {},
            "deleted_counts_by_table": {},
            "deleted_items": [],
            "error": str(ex),
        }

# ----------------- FIXED COMMITMENTS & ATOMIC PROPOSALS -----------------

def get_fixed_commitments(db: Session) -> List[FixedCommitment]:
    return db.query(FixedCommitment).order_by(FixedCommitment.date.asc(), FixedCommitment.start_time.asc()).all()

def create_fixed_commitment(
    db: Session,
    title: str,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    date: Optional[datetime.date] = None,
    course_id: Optional[int] = None,
    commitment_type: str = "personal",
    weekday: Optional[int] = None,
    is_recurring: bool = False,
    description: Optional[str] = None,
    venue: Optional[str] = None,
    estimated_hours: Optional[float] = None
) -> FixedCommitment:
    fc = FixedCommitment(
        course_id=course_id,
        title=title.strip(),
        commitment_type=commitment_type,
        date=date,
        start_time=start_time,
        end_time=end_time,
        weekday=weekday,
        is_recurring=is_recurring,
        description=description,
        venue=venue,
        estimated_hours=estimated_hours
    )
    db.add(fc)
    db.commit()
    db.refresh(fc)
    return fc

def delete_fixed_commitment(db: Session, commitment_id: int) -> bool:
    fc = db.query(FixedCommitment).filter(FixedCommitment.id == commitment_id).first()
    if not fc:
        return False
    db.delete(fc)
    db.commit()
    return True

def commit_schedule_proposal(db: Session, proposal: Dict[str, Any]) -> Tuple[bool, List[str], Optional[str]]:
    """
    Atomically applies an approved ScheduleProposal inside a single SQLite transaction.
    Records a RescheduleLog snapshot before applying mutations.
    Returns (success, applied_messages, error_message).
    """
    applied_msgs: List[str] = []
    try:
        # 1. Snapshot current task state into RescheduleLog (no separate commit yet)
        snapshot = _build_tasks_snapshot(db)
        intent_lbl = proposal.get("intent", "schedule_update")
        log = RescheduleLog(
            description=f"Approved {intent_lbl}",
            backup_data_json=json.dumps(snapshot)
        )
        db.add(log)

        # 2. Insert proposed new sessions (with strict duplicate guard)
        existing_todo_keys = {
            (t.course_id, (t.topic_ref or t.title).strip().lower(), t.date)
            for t in db.query(Task).filter(Task.status == "todo").all()
        }
        for s in proposal.get("proposed_new", []):
            s_date = s["date"] if isinstance(s["date"], datetime.date) else datetime.date.fromisoformat(str(s["date"]))
            c_id = s.get("course_id")
            t_ref = s.get("topic_ref")
            key = (c_id, (t_ref or s["title"]).strip().lower(), s_date)
            if key in existing_todo_keys:
                continue
            new_t = Task(
                course_id=c_id,
                title=str(s["title"]).strip(),
                date=s_date,
                duration_hours=float(s.get("duration_hours", 1.0) or 1.0),
                start_time=s.get("start_time"),
                end_time=s.get("end_time"),
                completed_minutes=int(s.get("completed_minutes", 0)),
                is_fixed=bool(s.get("is_fixed", False)),
                is_revision=bool(s.get("is_revision", False)),
                priority_score=float(s.get("priority_score", 0.0)),
                item_type=s.get("item_type", "study_session"),
                description=s.get("description"),
                category=s.get("category"),
                status=s.get("status", "todo"),
                source=s.get("source", "scheduler"),
                topic_ref=t_ref
            )
            db.add(new_t)
            existing_todo_keys.add(key)
            applied_msgs.append(
                f"Added '{new_t.title}' on {s_date.strftime('%b %d')} ({new_t.start_time + ' ' if new_t.start_time else ''}{new_t.duration_hours:.1f}h)"
            )

        # 3. Apply proposed moves / reschedules
        for mv in proposal.get("proposed_moves", []):
            t = db.query(Task).filter(Task.id == int(mv["task_id"])).first()
            if not t:
                raise ValueError(f"Task #{mv['task_id']} not found during atomic commit.")
            new_d = mv["new_date"] if isinstance(mv["new_date"], datetime.date) else datetime.date.fromisoformat(str(mv["new_date"]))
            t.date = new_d
            if mv.get("new_start_time"):
                t.start_time = mv["new_start_time"]
            if mv.get("new_end_time"):
                t.end_time = mv["new_end_time"]
            if mv.get("new_duration_hours") is not None:
                t.duration_hours = float(mv["new_duration_hours"])
            if mv.get("completed_minutes") is not None:
                t.completed_minutes = int(mv["completed_minutes"])
            if mv.get("status"):
                t.status = mv["status"]
            if mv.get("priority_score") is not None:
                t.priority_score = float(mv["priority_score"])
            applied_msgs.append(
                f"Moved '{t.title}' to {new_d.strftime('%b %d')} ({t.duration_hours:.1f}h)"
            )

        # 4. Apply non-task / progress / metadata updates
        for upd in proposal.get("proposed_updates", []):
            u_type = upd.get("type")
            if u_type == "session_progress":
                t = db.query(Task).filter(Task.id == int(upd["task_id"])).first()
                if not t:
                    raise ValueError(f"Task #{upd['task_id']} not found.")
                t.completed_minutes = int(upd["completed_minutes"])
                if upd.get("status"):
                    t.status = upd["status"]
                if upd.get("remaining_hours") is not None:
                    t.duration_hours = float(upd["remaining_hours"])
                if upd.get("mark_topic_completed") and t.course_id and t.topic_ref:
                    c_obj = db.query(Course).filter(Course.id == t.course_id).first()
                    if c_obj and c_obj.syllabus_topics_json:
                        topics = json.loads(c_obj.syllabus_topics_json)
                        for top in topics:
                            if top.get("topic", "").strip().lower() == t.topic_ref.strip().lower():
                                top["completed"] = True
                        c_obj.syllabus_topics_json = json.dumps(topics)
                applied_msgs.append(upd.get("description", f"Updated progress on '{t.title}'"))

            elif u_type == "exam_date":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if not c_obj:
                    raise ValueError(f"Course #{upd['course_id']} not found.")
                new_ex = upd["exam_date"] if isinstance(upd["exam_date"], datetime.date) else datetime.date.fromisoformat(str(upd["exam_date"]))
                c_obj.exam_date = new_ex
                applied_msgs.append(f"Updated exam date for {c_obj.name} to {new_ex.strftime('%b %d, %Y')}")

            elif u_type == "subject_filters":
                sett = get_settings(db)
                sett.excluded_courses_json = json.dumps(upd.get("excluded_courses", []))
                applied_msgs.append(f"Updated excluded subjects: {', '.join(upd.get('excluded_courses', [])) or 'None'}")

            elif u_type == "save_syllabus":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if c_obj:
                    c_obj.syllabus_text = upd.get("syllabus_text", "")
                    c_obj.syllabus_topics_json = json.dumps(upd.get("topics", []))
                    applied_msgs.append(f"Saved syllabus ({len(upd.get('topics', []))} topics) to {c_obj.name}")

            elif u_type == "update_attendance":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if c_obj:
                    c_obj.attended_classes = int(upd["attended"])
                    c_obj.held_classes = int(upd["held"])
                    if upd.get("total_expected") is not None:
                        c_obj.total_classes_expected = int(upd["total_expected"])
                    applied_msgs.append(f"Updated attendance for {c_obj.name}: {c_obj.attended_classes}/{c_obj.held_classes}")

            elif u_type == "remove_task_timings":
                t = db.query(Task).filter(Task.id == int(upd["task_id"])).first()
                if not t:
                    raise ValueError(f"Task #{upd['task_id']} not found.")
                if bool(getattr(t, "is_fixed", False)) or getattr(t, "item_type", "") in ("fixed_event", "assignment_deadline"):
                    raise ValueError(f"Cannot remove timings from fixed/deadline item '{t.title}'.")
                t.start_time = None
                t.end_time = None
                applied_msgs.append(f"Removed timings from '{t.title}' (preserved on {t.date.strftime('%b %d')})")

            elif u_type == "update_study_session":
                t = db.query(Task).filter(Task.id == int(upd["task_id"])).first()
                if not t:
                    raise ValueError(f"Task #{upd['task_id']} not found.")
                if upd.get("title"):
                    t.title = str(upd["title"]).strip()
                if upd.get("date"):
                    t.date = upd["date"] if isinstance(upd["date"], datetime.date) else datetime.date.fromisoformat(str(upd["date"]))
                if upd.get("duration_hours") is not None:
                    t.duration_hours = float(upd["duration_hours"])
                if "start_time" in upd:
                    t.start_time = upd["start_time"]
                if "end_time" in upd:
                    t.end_time = upd["end_time"]
                applied_msgs.append(f"Updated '{t.title}'")

            elif u_type == "add_fixed_commitment":
                fc_date = None
                if upd.get("date"):
                    fc_date = upd["date"] if isinstance(upd["date"], datetime.date) else datetime.date.fromisoformat(str(upd["date"]))
                fc_title = str(upd["title"]).strip()
                fc_type = str(upd.get("commitment_type", "class"))
                fc_weekday = int(upd["weekday"]) if upd.get("weekday") is not None else None
                dup_fc = db.query(FixedCommitment).filter(
                    FixedCommitment.title.ilike(fc_title),
                    FixedCommitment.commitment_type == fc_type,
                    FixedCommitment.date == fc_date,
                    FixedCommitment.weekday == fc_weekday,
                ).first()
                if dup_fc:
                    continue
                fc_obj = FixedCommitment(
                    course_id=int(upd["course_id"]) if upd.get("course_id") else None,
                    title=fc_title,
                    commitment_type=fc_type,
                    date=fc_date,
                    weekday=fc_weekday,
                    is_recurring=bool(upd.get("is_recurring", False)),
                    start_time=upd.get("start_time"),
                    end_time=upd.get("end_time"),
                    description=upd.get("description"),
                    venue=upd.get("venue"),
                    estimated_hours=float(upd["estimated_hours"]) if upd.get("estimated_hours") is not None else None,
                )
                db.add(fc_obj)
                applied_msgs.append(f"Added fixed commitment '{fc_obj.title}' ({fc_obj.commitment_type})")

            elif u_type == "map_course_alias":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if not c_obj:
                    raise ValueError(f"Course #{upd['course_id']} not found.")
                alias_norm = str(upd["alias"]).strip().lower()
                existing_al = db.query(CourseAlias).filter(CourseAlias.alias == alias_norm).first()
                if existing_al:
                    existing_al.course_id = c_obj.id
                else:
                    db.add(CourseAlias(course_id=c_obj.id, alias=alias_norm))
                applied_msgs.append(f"Mapped alias '{upd['alias']}' -> {c_obj.name}")

            elif u_type == "add_course":
                c_name = str(upd["name"]).strip()
                existing_count = db.query(Course).count()
                c_obj = Course(
                    name=c_name,
                    credits=int(upd.get("credits", 4)),
                    color=COURSE_COLORS[existing_count % len(COURSE_COLORS)],
                    exam_date=datetime.date.fromisoformat(str(upd["exam_date"])) if upd.get("exam_date") else None,
                )
                db.add(c_obj)
                db.flush()
                for comp in ["CIA 1", "CIA 2", "CIA 3", "End-sem"]:
                    db.add(MarkEntry(course_id=c_obj.id, component=comp, max_marks=100.0, scored_marks=None, is_confirmed=False))
                applied_msgs.append(f"Added course '{c_obj.name}' ({c_obj.credits} credits)")

            elif u_type == "edit_course":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if not c_obj:
                    raise ValueError(f"Course #{upd['course_id']} not found.")
                if upd.get("new_name"):
                    c_obj.name = str(upd["new_name"]).strip()
                if upd.get("credits") is not None:
                    c_obj.credits = int(upd["credits"])
                if upd.get("exam_date"):
                    c_obj.exam_date = datetime.date.fromisoformat(str(upd["exam_date"]))
                applied_msgs.append(f"Updated course '{c_obj.name}'")

            elif u_type == "delete_course":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if not c_obj:
                    raise ValueError(f"Course #{upd['course_id']} not found.")
                c_name = c_obj.name
                db.delete(c_obj)
                applied_msgs.append(f"Deleted course '{c_name}'")

            elif u_type == "update_topic_status":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if c_obj and c_obj.syllabus_topics_json:
                    topics = json.loads(c_obj.syllabus_topics_json)
                    target_top = str(upd.get("topic", "")).strip().lower()
                    matched_any = False
                    for top in topics:
                        if target_top in str(top.get("topic", "")).strip().lower():
                            top["completed"] = bool(upd.get("completed", True))
                            matched_any = True
                    if matched_any:
                        c_obj.syllabus_topics_json = json.dumps(topics)
                        applied_msgs.append(f"Marked '{upd.get('topic')}' completed in {c_obj.name}")

            elif u_type == "update_marks":
                c_obj = db.query(Course).filter(Course.id == int(upd["course_id"])).first()
                if not c_obj:
                    raise ValueError(f"Course #{upd['course_id']} not found.")
                comp = str(upd.get("component", "CIA 1")).strip()
                entry = db.query(MarkEntry).filter(MarkEntry.course_id == c_obj.id, MarkEntry.component.ilike(comp)).first()
                max_m = float(upd.get("max_marks", entry.max_marks if entry else 100.0))
                scored_m = float(upd["scored_marks"]) if upd.get("scored_marks") is not None else None
                if entry:
                    entry.max_marks = max_m
                    entry.scored_marks = scored_m
                    entry.is_confirmed = bool(upd.get("is_confirmed", scored_m is not None))
                else:
                    db.add(MarkEntry(
                        course_id=c_obj.id,
                        component=comp,
                        max_marks=max_m,
                        scored_marks=scored_m,
                        is_confirmed=bool(upd.get("is_confirmed", scored_m is not None)),
                    ))
                applied_msgs.append(f"Saved marks for {c_obj.name} ({comp}: {scored_m}/{max_m})")

        # 5. Explicitly requested typed deletions only (multi-table safe, atomic, with DeletionHistory snapshot)
        proposed_deletes = proposal.get("proposed_deletes", [])
        if proposed_deletes:
            del_scope = proposal.get("deletion_scope") or {}
            del_res = _execute_typed_deletions(
                db=db,
                items_to_delete=proposed_deletes,
                approved_scope=del_scope,
                commit_txn=False,
            )
            applied_msgs.extend(del_res["deleted_items"])

        db.commit()
        return True, applied_msgs, None
    except Exception as ex:
        db.rollback()
        return False, [], f"Database transaction failed and was rolled back: {ex}"

# ----------------- MARKS -----------------

def get_marks_for_course(db: Session, course_id: int) -> List[MarkEntry]:
    return db.query(MarkEntry).filter(MarkEntry.course_id == course_id).all()

def save_mark_entry(
    db: Session,
    course_id: int,
    component: str,
    max_marks: float,
    scored_marks: Optional[float],
    is_confirmed: bool,
    status: Optional[str] = None,
) -> MarkEntry:
    max_m = float(max_marks)
    if max_m <= 0:
        raise ValueError(f"{component}: Maximum marks must be greater than 0.")
    if scored_marks is not None:
        sc_m = float(scored_marks)
        if sc_m < 0 or sc_m > max_m:
            raise ValueError(f"{component}: Scored marks ({sc_m}) must be between 0 and {max_m}.")
        derived_status = "confirmed" if is_confirmed else "expected"
        derived_conf = bool(is_confirmed)
    else:
        sc_m = None
        derived_status = "not_entered"
        derived_conf = False

    if status in ("not_entered", "expected", "confirmed"):
        derived_status = status
        if derived_status == "not_entered":
            sc_m = None
            derived_conf = False
        elif derived_status == "expected":
            derived_conf = False
        elif derived_status == "confirmed":
            derived_conf = True

    entry = db.query(MarkEntry).filter(
        MarkEntry.course_id == course_id,
        MarkEntry.component == component
    ).first()
    if not entry:
        entry = MarkEntry(
            course_id=course_id,
            component=component,
            max_marks=max_m,
            scored_marks=sc_m,
            is_confirmed=derived_conf,
            status=derived_status,
        )
        db.add(entry)
    else:
        entry.max_marks = max_m
        entry.scored_marks = sc_m
        entry.is_confirmed = derived_conf
        entry.status = derived_status
    db.commit()
    db.refresh(entry)
    return entry

# ----------------- NOTES -----------------

def get_notes(
    db: Session,
    course_id: Optional[int] = None,
    search_query: Optional[str] = None
) -> List[Note]:
    query = db.query(Note)
    if course_id:
        query = query.filter(Note.course_id == course_id)
    if search_query:
        pattern = f"%{search_query.strip()}%"
        query = query.filter((Note.title.ilike(pattern)) | (Note.content.ilike(pattern)))
    return query.order_by(Note.updated_at.desc()).all()

def create_note(
    db: Session,
    title: str,
    content: str,
    course_id: Optional[int] = None,
    topic: Optional[str] = None
) -> Note:
    note = Note(
        course_id=course_id,
        title=title.strip(),
        topic=topic.strip() if topic else None,
        content=content
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note

def update_note(db: Session, note_id: int, **kwargs) -> Optional[Note]:
    note = db.query(Note).filter(Note.id == note_id).first()
    if not note:
        return None
    for k, v in kwargs.items():
        if hasattr(note, k):
            setattr(note, k, v)
    note.updated_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(note)
    return note

def delete_note(db: Session, note_id: int) -> bool:
    note = db.query(Note).filter(Note.id == note_id).first()
    if not note:
        return False
    db.delete(note)
    db.commit()
    return True

# ----------------- QUIZZES -----------------

def get_quiz_attempts(db: Session, course_id: Optional[int] = None) -> List[QuizAttempt]:
    query = db.query(QuizAttempt)
    if course_id:
        query = query.filter(QuizAttempt.course_id == course_id)
    return query.order_by(QuizAttempt.attempted_at.desc()).all()

def record_quiz_attempt(
    db: Session,
    course_id: Optional[int],
    topic: Optional[str],
    score: int,
    total_questions: int,
    questions_json: str
) -> QuizAttempt:
    attempt = QuizAttempt(
        course_id=course_id,
        topic=topic,
        score=score,
        total_questions=total_questions,
        questions_json=questions_json
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt

# ----------------- RESET & EXPORT / IMPORT -----------------

def reset_all_data(db: Session):
    """Wipes all user data completely so app starts empty."""
    from database.models import Base
    from database.db import engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    get_profile(db)
    get_settings(db)

def export_all_data(db: Session) -> Dict[str, Any]:
    """Exports all database tables into a clean JSON dictionary."""
    profile = get_profile(db)
    settings = get_settings(db)
    courses = get_courses(db)
    tasks = db.query(Task).all()
    notes = db.query(Note).all()
    quizzes = db.query(QuizAttempt).all()

    return {
        "version": "2.5-simplified",
        "exported_at": datetime.datetime.utcnow().isoformat(),
        "profile": {
            "name": profile.name,
            "university": profile.university,
            "programme": profile.programme,
            "semester": profile.semester,
            "register_number": profile.register_number,
            "previous_cgpa": profile.previous_cgpa,
            "previous_credits": profile.previous_credits,
        },
        "settings": {
            "overall_attendance_cutoff": settings.overall_attendance_cutoff,
            "cgpa_scale": settings.cgpa_scale,
            "grade_table": json.loads(settings.grade_table_json or "[]"),
            "assessment_weights": json.loads(settings.assessment_weights_json or "{}"),
            "weekday_study_hours": settings.weekday_study_hours,
            "weekend_study_hours": settings.weekend_study_hours,
            "days_off": json.loads(settings.days_off_json or "[]"),
        },
        "courses": [
            {
                "id": c.id,
                "name": c.name,
                "credits": c.credits,
                "total_classes_expected": c.total_classes_expected,
                "attended_classes": c.attended_classes,
                "held_classes": c.held_classes,
                "cutoff_pct": c.cutoff_pct,
                "exam_date": c.exam_date.isoformat() if c.exam_date else None,
                "color": c.color,
                "marks": [
                    {
                        "component": m.component,
                        "max_marks": m.max_marks,
                        "scored_marks": m.scored_marks,
                        "is_confirmed": m.is_confirmed
                    }
                    for m in c.marks
                ]
            }
            for c in courses
        ],
        "tasks": [
            {
                "course_name": t.course.name if t.course else None,
                "title": t.title,
                "date": t.date.isoformat(),
                "duration_hours": t.duration_hours,
                "status": t.status,
                "source": t.source,
                "topic_ref": t.topic_ref
            }
            for t in tasks
        ],
        "notes": [
            {
                "course_name": n.course.name if n.course else None,
                "title": n.title,
                "topic": n.topic,
                "content": n.content,
                "created_at": n.created_at.isoformat()
            }
            for n in notes
        ],
        "quizzes": [
            {
                "course_name": q.course.name if q.course else None,
                "topic": q.topic,
                "score": q.score,
                "total_questions": q.total_questions,
                "questions_json": q.questions_json,
                "attempted_at": q.attempted_at.isoformat()
            }
            for q in quizzes
        ]
    }

def import_all_data(db: Session, data: Dict[str, Any]) -> bool:
    """Restores database from an exported JSON dictionary."""
    reset_all_data(db)

    # 1. Profile
    p_data = data.get("profile", {})
    update_profile(
        db,
        name=p_data.get("name", ""),
        university=p_data.get("university", ""),
        programme=p_data.get("programme", ""),
        semester=p_data.get("semester", ""),
        register_number=p_data.get("register_number", ""),
        previous_cgpa=p_data.get("previous_cgpa"),
        previous_credits=p_data.get("previous_credits")
    )

    # 2. Settings
    s_data = data.get("settings", {})
    update_settings(
        db,
        overall_attendance_cutoff=s_data.get("overall_attendance_cutoff", 85.0),
        cgpa_scale=s_data.get("cgpa_scale", 5.0),
        grade_table_json=json.dumps(s_data.get("grade_table", DEFAULT_GRADE_SCALE_5PT)),
        assessment_weights_json=json.dumps(s_data.get("assessment_weights", DEFAULT_ASSESSMENT_WEIGHTS)),
        weekday_study_hours=s_data.get("weekday_study_hours", 3.0),
        weekend_study_hours=s_data.get("weekend_study_hours", 5.0),
        days_off_json=json.dumps(s_data.get("days_off", []))
    )

    # 3. Courses
    course_name_to_id = {}
    for c_item in data.get("courses", []):
        c_obj = create_course(
            db,
            name=c_item["name"],
            credits=c_item.get("credits", 4),
            total_classes_expected=c_item.get("total_classes_expected"),
            attended_classes=c_item.get("attended_classes", 0),
            held_classes=c_item.get("held_classes", 0),
            cutoff_pct=c_item.get("cutoff_pct"),
            exam_date=datetime.date.fromisoformat(c_item["exam_date"]) if c_item.get("exam_date") else None,
            color=c_item.get("color")
        )
        course_name_to_id[c_item["name"]] = c_obj.id

        # Update marks
        for m_item in c_item.get("marks", []):
            save_mark_entry(
                db,
                course_id=c_obj.id,
                component=m_item["component"],
                max_marks=m_item.get("max_marks", 100.0),
                scored_marks=m_item.get("scored_marks"),
                is_confirmed=m_item.get("is_confirmed", False)
            )

    # 4. Tasks
    for t_item in data.get("tasks", []):
        c_id = course_name_to_id.get(t_item.get("course_name"))
        create_task(
            db,
            title=t_item["title"],
            date=datetime.date.fromisoformat(t_item["date"]),
            course_id=c_id,
            duration_hours=t_item.get("duration_hours", 1.0),
            status=t_item.get("status", "todo"),
            source=t_item.get("source", "manual"),
            topic_ref=t_item.get("topic_ref")
        )

    # 5. Notes
    for n_item in data.get("notes", []):
        c_id = course_name_to_id.get(n_item.get("course_name"))
        create_note(
            db,
            title=n_item["title"],
            content=n_item["content"],
            course_id=c_id,
            topic=n_item.get("topic")
        )

    # 6. Quizzes
    for q_item in data.get("quizzes", []):
        c_id = course_name_to_id.get(q_item.get("course_name"))
        record_quiz_attempt(
            db,
            course_id=c_id,
            topic=q_item.get("topic"),
            score=q_item.get("score", 0),
            total_questions=q_item.get("total_questions", 5),
            questions_json=q_item.get("questions_json", "[]")
        )

    return True

# ----------------- CHAT MESSAGES PERSISTENCE -----------------

def get_chat_history(db: Session, limit: int = 50) -> List[ChatMessage]:
    """Retrieves chronological chat messages for persistent AI Assistant memory."""
    return db.query(ChatMessage).order_by(ChatMessage.created_at.asc()).limit(limit).all()

def add_chat_message(
    db: Session,
    role: str,
    content: str,
    actions: Optional[List[Dict[str, Any]]] = None
) -> ChatMessage:
    """Stores a chat message in the SQLite database."""
    msg = ChatMessage(
        role=role,
        content=content,
        actions_json=json.dumps(actions) if actions else None
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg

def clear_chat_history(db: Session) -> bool:
    """Wipes chat history when user explicitly resets conversation."""
    db.query(ChatMessage).delete()
    db.commit()
    return True

# ----------------- ATTENDANCE-ONLY ACTIVITIES (EXTRACURRICULAR / OTHER COURSES) -----------------

def get_attendance_activities(db: Session) -> List[AttendanceActivity]:
    """Lists all extracurricular or attendance-only courses."""
    return db.query(AttendanceActivity).order_by(AttendanceActivity.name.asc()).all()

def create_attendance_activity(
    db: Session,
    name: str,
    category: str = "Extracurricular",
    attended_classes: int = 0,
    held_classes: int = 0,
    total_classes_expected: Optional[int] = None,
    cutoff_pct: Optional[float] = None,
    include_in_overall: bool = True
) -> AttendanceActivity:
    act = AttendanceActivity(
        name=name.strip(),
        category=category,
        attended_classes=attended_classes,
        held_classes=held_classes,
        total_classes_expected=total_classes_expected,
        cutoff_pct=cutoff_pct,
        include_in_overall=include_in_overall
    )
    db.add(act)
    db.commit()
    db.refresh(act)
    return act

def update_attendance_activity(db: Session, activity_id: int, **kwargs) -> Optional[AttendanceActivity]:
    act = db.query(AttendanceActivity).filter(AttendanceActivity.id == activity_id).first()
    if act:
        for k, v in kwargs.items():
            if hasattr(act, k):
                setattr(act, k, v)
        db.commit()
        db.refresh(act)
    return act

def delete_attendance_activity(db: Session, activity_id: int) -> bool:
    act = db.query(AttendanceActivity).filter(AttendanceActivity.id == activity_id).first()
    if act:
        db.delete(act)
        db.commit()
        return True
    return False


# ----------------- ATTENDANCE TIMETABLE SESSIONS (DURATIONS / CANCELLATIONS / SHARED) -----------------

def get_attendance_sessions(
    db: Session,
    course_id: Optional[int] = None,
    activity_id: Optional[int] = None,
    include_cancelled: bool = True,
) -> List[AttendanceSession]:
    """Retrieves class/activity timetable sessions for duration-accurate attendance planning."""
    query = db.query(AttendanceSession)
    if course_id is not None:
        query = query.filter(AttendanceSession.course_id == course_id)
    if activity_id is not None:
        query = query.filter(AttendanceSession.activity_id == activity_id)
    if not include_cancelled:
        query = query.filter(AttendanceSession.status != "cancelled")
    return query.order_by(AttendanceSession.session_date.asc(), AttendanceSession.start_time.asc(), AttendanceSession.id.asc()).all()


def create_attendance_session(
    db: Session,
    session_date: datetime.date,
    duration_hours: float = 1.0,
    status: str = "scheduled",
    course_id: Optional[int] = None,
    activity_id: Optional[int] = None,
    title: str = "Class Session",
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    shared_group_id: Optional[str] = None,
) -> AttendanceSession:
    """Creates an individual class/activity session with explicit duration and status."""
    sess = AttendanceSession(
        course_id=course_id,
        activity_id=activity_id,
        title=(title or "Class Session").strip(),
        session_date=session_date,
        start_time=start_time,
        end_time=end_time,
        duration_hours=max(0.25, float(duration_hours or 1.0)),
        status=(status or "scheduled").lower(),
        shared_group_id=shared_group_id.strip() if isinstance(shared_group_id, str) and shared_group_id.strip() else None,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess


def update_attendance_session(db: Session, session_id: int, **kwargs) -> Optional[AttendanceSession]:
    sess = db.query(AttendanceSession).filter(AttendanceSession.id == session_id).first()
    if not sess:
        return None
    for k, v in kwargs.items():
        if hasattr(sess, k):
            setattr(sess, k, v)
    db.commit()
    db.refresh(sess)
    return sess


def delete_attendance_session(db: Session, session_id: int) -> bool:
    sess = db.query(AttendanceSession).filter(AttendanceSession.id == session_id).first()
    if not sess:
        return False
    db.delete(sess)
    db.commit()
    return True


# ----------------- MULTI-SEMESTER CGPA RECORDS -----------------

def get_semester_records(db: Session) -> List[SemesterRecord]:
    """Lists all previous semester course records ordered by semester and name."""
    return db.query(SemesterRecord).order_by(SemesterRecord.semester_number.asc(), SemesterRecord.course_name.asc()).all()


def create_semester_record(
    db: Session,
    semester_number: int,
    course_name: str,
    credits: float,
    grade_letter: str,
    grade_points: float,
    course_code: Optional[str] = None,
) -> SemesterRecord:
    if float(credits) <= 0:
        raise ValueError("Credits must be greater than 0.")
    if float(grade_points) < 0:
        raise ValueError("Grade points cannot be negative.")
    rec = SemesterRecord(
        semester_number=int(semester_number),
        course_name=course_name.strip(),
        course_code=course_code.strip() if isinstance(course_code, str) and course_code.strip() else None,
        credits=float(credits),
        grade_letter=grade_letter.strip(),
        grade_points=float(grade_points),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def delete_semester_record(db: Session, record_id: int) -> bool:
    rec = db.query(SemesterRecord).filter(SemesterRecord.id == record_id).first()
    if not rec:
        return False
    db.delete(rec)
    db.commit()
    return True




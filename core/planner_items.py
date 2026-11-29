"""
Centralized Planner Item Model & Per-Type Validation

Clearly separates:
  1. study_task          - Academic work item (date-only unless explicit timing requested/set)
  2. study_session       - Scheduled study slot with explicit duration and study window rules
  3. fixed_event         - Non-movable exam, lecture, lab, or personal commitment
  4. assignment_deadline - Required submission deadline (never auto-moved or cleared as a study session)
"""
from __future__ import annotations

import datetime
import re
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field


class PlannerItemType(str, Enum):
    STUDY_TASK = "study_task"
    STUDY_SESSION = "study_session"
    FIXED_EVENT = "fixed_event"
    ASSIGNMENT_DEADLINE = "assignment_deadline"


ALLOWED_PLANNER_ITEM_TYPES = {e.value for e in PlannerItemType}
ALLOWED_SOURCE_TABLES = {"tasks", "fixed_commitments", "course_exams"}


def validate_deletion_scope(scope: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Validates start_date/end_date ordering and allowed item_types for safe planner clearing."""
    s_raw = scope.get("start_date")
    e_raw = scope.get("end_date")
    s_date = None
    e_date = None
    if s_raw:
        try:
            s_date = s_raw if isinstance(s_raw, datetime.date) else datetime.date.fromisoformat(str(s_raw)[:10])
        except ValueError:
            return False, f"Invalid start_date '{s_raw}'."
    if e_raw:
        try:
            e_date = e_raw if isinstance(e_raw, datetime.date) else datetime.date.fromisoformat(str(e_raw)[:10])
        except ValueError:
            return False, f"Invalid end_date '{e_raw}'."
    if s_date and e_date and s_date > e_date:
        return False, f"start_date ({s_date.isoformat()}) cannot be after end_date ({e_date.isoformat()})."

    item_types = scope.get("item_types")
    if item_types is not None:
        if not isinstance(item_types, list) or not item_types:
            return False, "item_types must be a non-empty list of valid planner item types."
        invalid = [x for x in item_types if x not in ALLOWED_PLANNER_ITEM_TYPES]
        if invalid:
            return False, f"Unsupported planner item_type(s): {', '.join(str(x) for x in invalid)}."
    return True, None


_HHMM_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")


def normalize_hhmm(val: Optional[str]) -> Optional[str]:
    if not val:
        return None
    s = str(val).strip()
    if not _HHMM_RE.match(s):
        return None
    h, m = map(int, s.split(":"))
    return f"{h:02d}:{m:02d}"


class StudyTaskItem(BaseModel):
    item_type: PlannerItemType = PlannerItemType.STUDY_TASK
    title: str
    course_name: Optional[str] = None
    course_id: Optional[int] = None
    unit_topic: Optional[str] = None
    date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    duration_hours: Optional[float] = None
    category: Optional[str] = None
    priority: Optional[str] = None
    completed: bool = False
    description: Optional[str] = None


class StudySessionItem(BaseModel):
    item_type: PlannerItemType = PlannerItemType.STUDY_SESSION
    title: str
    course_name: Optional[str] = None
    course_id: Optional[int] = None
    topic_ref: Optional[str] = None
    date: str
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    duration_hours: float = Field(gt=0.0, le=16.0)
    is_revision: bool = False
    priority_score: float = 0.0


class FixedEventItem(BaseModel):
    item_type: PlannerItemType = PlannerItemType.FIXED_EVENT
    title: str
    event_subtype: str = "class"  # 'class', 'exam', 'personal'
    course_name: Optional[str] = None
    course_id: Optional[int] = None
    date: Optional[str] = None
    weekday: Optional[int] = None
    is_recurring: bool = False
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    venue: Optional[str] = None
    description: Optional[str] = None


class AssignmentDeadlineItem(BaseModel):
    item_type: PlannerItemType = PlannerItemType.ASSIGNMENT_DEADLINE
    title: str
    course_name: Optional[str] = None
    course_id: Optional[int] = None
    deadline: str
    description: Optional[str] = None
    estimated_workload_hours: Optional[float] = None


def classify_task_record(task: Any) -> PlannerItemType:
    """Maps an existing SQLite Task row safely into one of the 4 planner item types."""
    raw = getattr(task, "item_type", None)
    if raw:
        try:
            return PlannerItemType(raw)
        except ValueError:
            pass
    if getattr(task, "is_fixed", False):
        return PlannerItemType.FIXED_EVENT
    src = (getattr(task, "source", "") or "").lower()
    if src == "scheduler":
        return PlannerItemType.STUDY_SESSION
    return PlannerItemType.STUDY_TASK


def is_clearable_study_session(task: Any, future_only: bool = False, today: Optional[datetime.date] = None) -> bool:
    """
    Returns True ONLY for active/scheduled study tasks or study sessions that may be cleared
    by `clear_study_sessions`. Preserves completed study history (`status == 'done'`),
    fixed events (`is_fixed == True`), exams, and assignment deadlines.
    """
    today = today or datetime.date.today()
    itype = classify_task_record(task)
    if itype in (PlannerItemType.FIXED_EVENT, PlannerItemType.ASSIGNMENT_DEADLINE):
        return False
    if getattr(task, "is_fixed", False):
        return False
    if getattr(task, "status", "todo") == "done":
        return False
    if future_only and getattr(task, "date", today) < today:
        return False
    return True


def is_timing_removable_task(task: Any) -> bool:
    """
    Returns True if `remove_task_timings` is allowed on this Task row.
    Excludes fixed academic events (exams/classes) and assignment deadlines.
    """
    itype = classify_task_record(task)
    if itype in (PlannerItemType.FIXED_EVENT, PlannerItemType.ASSIGNMENT_DEADLINE):
        return False
    if getattr(task, "is_fixed", False):
        return False
    return bool(getattr(task, "start_time", None) or getattr(task, "end_time", None))


def validate_planner_item_dict(item: Dict[str, Any], item_type: PlannerItemType) -> Tuple[bool, Optional[str]]:
    """Per-type validation ensuring no cross-type contamination or fabricated durations/timings."""
    title = str(item.get("title") or "").strip()
    if not title:
        return False, "Item title cannot be empty."

    if item_type == PlannerItemType.STUDY_SESSION:
        d_str = item.get("date")
        if not d_str:
            return False, f"Study session '{title}' requires a valid date."
        try:
            datetime.date.fromisoformat(str(d_str)[:10])
        except ValueError:
            return False, f"Study session '{title}' has invalid date '{d_str}'."
        dur = item.get("duration_hours")
        if dur is None or float(dur) <= 0 or float(dur) > 16:
            return False, f"Study session '{title}' requires duration between 0.25 and 16 hours."

    elif item_type == PlannerItemType.ASSIGNMENT_DEADLINE:
        dl = item.get("deadline") or item.get("date")
        if not dl:
            return False, f"Assignment '{title}' requires a deadline date."
        try:
            datetime.date.fromisoformat(str(dl)[:10])
        except ValueError:
            return False, f"Assignment '{title}' has invalid deadline '{dl}'."

    elif item_type == PlannerItemType.STUDY_TASK:
        if item.get("date"):
            try:
                datetime.date.fromisoformat(str(item["date"])[:10])
            except ValueError:
                return False, f"Study task '{title}' has invalid date '{item.get('date')}'."

    if item.get("start_time") and not normalize_hhmm(item.get("start_time")):
        return False, f"Invalid start time '{item.get('start_time')}' on '{title}'."
    if item.get("end_time") and not normalize_hhmm(item.get("end_time")):
        return False, f"Invalid end time '{item.get('end_time')}' on '{title}'."

    return True, None

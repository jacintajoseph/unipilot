"""
UniPilot Centralized Intent Registry & Conversation State Machine

Single source of truth for:
  1. All supported NLU action names, synonyms, categories, and destructive confirmation flags.
  2. Conversation state machine:
       IDLE -> AWAITING_CLARIFICATION -> AWAITING_CONFIRMATION -> EXECUTING -> COMPLETED / FAILED / CANCELLED
  3. Deterministic synonym normalization & offline intent parsing (fallback when Gemini is unavailable).
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple


class ConversationState(str, Enum):
    IDLE = "IDLE"
    AWAITING_CLARIFICATION = "AWAITING_CLARIFICATION"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


@dataclass
class IntentSpec:
    name: str
    category: str
    description: str
    requires_confirmation: bool = False
    is_destructive: bool = False
    aliases: Tuple[str, ...] = ()


# Canonical Action Registry (Single Source of Truth)
INTENT_REGISTRY: Dict[str, IntentSpec] = {
    # STUDY PLANNER
    "generate_study_plan": IntentSpec(
        "generate_study_plan", "STUDY_PLANNER",
        "Generate an adaptive or revision study plan from real syllabus topics and limits.",
        requires_confirmation=True,
        aliases=("generate_revision_plan", "create_study_plan", "build_study_plan"),
    ),
    "reschedule_study_plan": IntentSpec(
        "reschedule_study_plan", "STUDY_PLANNER",
        "Reschedule overdue or conflicting study plan sessions.",
        requires_confirmation=True,
        aliases=("reschedule_overdue", "rebalance_schedule"),
    ),
    "reschedule_missed_session": IntentSpec(
        "reschedule_missed_session", "STUDY_PLANNER",
        "Reschedule a missed session preserving already completed minutes.",
        requires_confirmation=True,
        aliases=("missed_session",),
    ),
    "move_study_session": IntentSpec(
        "move_study_session", "STUDY_PLANNER",
        "Move a specific study session to another date.",
        requires_confirmation=True,
        aliases=("move_task",),
    ),
    "update_study_session": IntentSpec(
        "update_study_session", "STUDY_PLANNER",
        "Edit title, date, timings, or duration of a study session.",
        requires_confirmation=True,
        aliases=("edit_study_session", "set_task_timings"),
    ),
    "update_session_progress": IntentSpec(
        "update_session_progress", "STUDY_PLANNER",
        "Log completed minutes or hours on an active session.",
        requires_confirmation=True,
        aliases=("log_progress",),
    ),
    "remove_task_timings": IntentSpec(
        "remove_task_timings", "STUDY_PLANNER",
        "Remove time-of-day timings from one, selected, or all eligible planner tasks while preserving dates and metadata.",
        requires_confirmation=True,
        aliases=("clear_task_timings", "make_tasks_all_day", "unschedule_timings"),
    ),
    "clear_study_sessions": IntentSpec(
        "clear_study_sessions", "STUDY_PLANNER",
        "Clear future or all scheduled non-completed study sessions while preserving courses, syllabi, exams, marks, attendance, assignments, and done history.",
        requires_confirmation=True,
        is_destructive=True,
        aliases=("clear_future_study_sessions", "clear_all_scheduled_study_sessions", "delete_study_sessions"),
    ),
    "clear_planner_items": IntentSpec(
        "clear_planner_items", "STUDY_PLANNER",
        "Clear explicitly typed planner items (study tasks, study sessions, fixed events/exams, assignment deadlines) within an optional date range.",
        requires_confirmation=True,
        is_destructive=True,
        aliases=("clear_everything", "delete_planner_items", "remove_planner_items"),
    ),
    "update_subject_filters": IntentSpec(
        "update_subject_filters", "STUDY_PLANNER",
        "Exclude or include courses in automated study scheduling.",
        requires_confirmation=True,
        aliases=("exclude_course", "include_course"),
    ),
    "get_pending_topics": IntentSpec(
        "get_pending_topics", "STUDY_PLANNER",
        "List unfinished syllabus topics from SQLite.",
    ),
    "get_study_schedule": IntentSpec(
        "get_study_schedule", "STUDY_PLANNER",
        "Show current scheduled study tasks and sessions.",
    ),

    # COURSES
    "add_course": IntentSpec("add_course", "COURSES", "Enroll a new course.", requires_confirmation=True),
    "edit_course": IntentSpec("edit_course", "COURSES", "Modify course name or credits.", requires_confirmation=True),
    "delete_course": IntentSpec("delete_course", "COURSES", "Delete a course.", requires_confirmation=True, is_destructive=True),
    "map_course_alias": IntentSpec("map_course_alias", "COURSES", "Map an abbreviation or alias to an enrolled course.", requires_confirmation=True),
    "upload_syllabus": IntentSpec(
        "upload_syllabus", "COURSES",
        "Save uploaded/pasted syllabus text & extracted topics for a course.",
        requires_confirmation=True,
        aliases=("save_syllabus",),
    ),
    "extract_syllabus_topics": IntentSpec(
        "extract_syllabus_topics", "COURSES",
        "Extract discrete units and topics from syllabus text/document.",
        requires_confirmation=True,
    ),
    "update_topic_status": IntentSpec(
        "update_topic_status", "COURSES",
        "Mark syllabus topics as completed or incomplete.",
        requires_confirmation=True,
    ),

    # ACADEMIC EVENTS
    "add_exam": IntentSpec("add_exam", "ACADEMIC_EVENTS", "Add an exam date for a course.", requires_confirmation=True, aliases=("set_exam_date",)),
    "update_exam": IntentSpec("update_exam", "ACADEMIC_EVENTS", "Update an existing exam date.", requires_confirmation=True, aliases=("update_exam_date",)),
    "add_class_event": IntentSpec("add_class_event", "ACADEMIC_EVENTS", "Add a fixed class, lab, or personal block.", requires_confirmation=True),
    "add_assignment_deadline": IntentSpec("add_assignment_deadline", "ACADEMIC_EVENTS", "Add an assignment or project deadline.", requires_confirmation=True),
    "extract_calendar_events": IntentSpec("extract_calendar_events", "ACADEMIC_EVENTS", "Extract academic calendar items from an uploaded image or text.", requires_confirmation=True),

    # ATTENDANCE
    "record_attendance": IntentSpec(
        "record_attendance", "ATTENDANCE",
        "Record attended or missed classes for a course.",
        requires_confirmation=True,
        aliases=("update_attendance",),
    ),
    "calculate_safe_absences": IntentSpec("calculate_safe_absences", "ATTENDANCE", "Calculate safe classes a student can still miss."),
    "calculate_attendance_recovery": IntentSpec("calculate_attendance_recovery", "ATTENDANCE", "Calculate consecutive classes needed to reach cutoff."),

    # MARKS
    "add_assessment": IntentSpec("add_assessment", "MARKS", "Add or configure an assessment mark component.", requires_confirmation=True),
    "update_marks": IntentSpec("update_marks", "MARKS", "Update scored marks for an assessment.", requires_confirmation=True),
    "calculate_target_grade": IntentSpec("calculate_target_grade", "MARKS", "Compute required end-sem marks for target grade."),

    # STUDY TOOLS
    "generate_notes": IntentSpec("generate_notes", "STUDY_TOOLS", "Generate structured study notes for a topic."),
    "generate_quiz": IntentSpec("generate_quiz", "STUDY_TOOLS", "Generate practice quiz questions for a topic."),
    "generate_flashcards": IntentSpec("generate_flashcards", "STUDY_TOOLS", "Generate concise Q&A flashcards for revision."),
    "explain_concept": IntentSpec("explain_concept", "STUDY_TOOLS", "Explain an academic topic or concept clearly."),

    # GENERAL
    "get_academic_summary": IntentSpec("get_academic_summary", "GENERAL", "Provide an overview of courses, tasks, attendance, and CGPA."),
    "get_upcoming_deadlines": IntentSpec("get_upcoming_deadlines", "GENERAL", "List upcoming exams and assignment deadlines."),
    "get_academic_status": IntentSpec(
        "get_academic_status", "GENERAL",
        "Answer status questions using verified SQLite state.",
        aliases=("explain_academic_status",),
    ),
    "generate_weekly_report": IntentSpec("generate_weekly_report", "GENERAL", "Summarize weekly study hours, attendance, and upcoming priorities."),

    # FLOW CONTROL
    "clarify": IntentSpec("clarify", "GENERAL", "Ask a single concise clarification question."),
}


AFFIRMATION_WORDS: Set[str] = {
    "yes", "y", "apply", "apply all", "approve", "confirm", "proceed",
    "sure", "ok", "okay", "go ahead", "do it", "yes please", "save",
}

REJECTION_WORDS: Set[str] = {
    "no", "n", "cancel", "reject", "discard", "nevermind", "never mind",
    "don't", "dont", "stop", "abort", "nope",
}


def canonicalize_intent_name(raw_name: Optional[str]) -> str:
    """Normalizes aliases/synonyms to canonical INTENT_REGISTRY key."""
    if not raw_name:
        return "get_academic_status"
    norm = raw_name.strip().lower()
    if norm in INTENT_REGISTRY:
        return norm
    for canonical, spec in INTENT_REGISTRY.items():
        if norm in spec.aliases:
            return canonical
    return "get_academic_status"


def is_affirmation(text: str) -> bool:
    clean = re.sub(r"[.!?,]+$", "", (text or "").strip().lower())
    return clean in AFFIRMATION_WORDS


def is_rejection(text: str) -> bool:
    clean = re.sub(r"[.!?,]+$", "", (text or "").strip().lower())
    return clean in REJECTION_WORDS


def all_canonical_intents() -> List[str]:
    return list(INTENT_REGISTRY.keys())


@dataclass
class ConversationSessionState:
    state: ConversationState = ConversationState.IDLE
    pending_intent: Optional[str] = None
    pending_params: Dict[str, Any] = field(default_factory=dict)
    last_clarification_question: Optional[str] = None
    pending_proposal: Optional[Dict[str, Any]] = None
    last_deletion_scope: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "state": self.state.value,
            "pending_intent": self.pending_intent,
            "pending_params": self.pending_params,
            "last_clarification_question": self.last_clarification_question,
            "pending_proposal": self.pending_proposal,
            "last_deletion_scope": self.last_deletion_scope,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "ConversationSessionState":
        if not data or not isinstance(data, dict):
            return cls()
        raw_state = data.get("state", ConversationState.IDLE.value)
        try:
            st_enum = ConversationState(raw_state)
        except ValueError:
            st_enum = ConversationState.IDLE
        return cls(
            state=st_enum,
            pending_intent=data.get("pending_intent"),
            pending_params=dict(data.get("pending_params") or {}),
            last_clarification_question=data.get("last_clarification_question"),
            pending_proposal=data.get("pending_proposal"),
            last_deletion_scope=data.get("last_deletion_scope"),
        )

    def reset_to_idle(self, clear_last_scope: bool = False) -> None:
        self.state = ConversationState.IDLE
        self.pending_intent = None
        self.pending_params = {}
        self.last_clarification_question = None
        self.pending_proposal = None
        if clear_last_scope:
            self.last_deletion_scope = None

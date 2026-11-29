"""
UniPilot Planner Controller — Unified Intent Dispatcher & Conversation State Machine

Strict 3-layer separation:
  1. Gemini AI (`core.ai_service.AIService`) handles NLU & visual extraction only.
  2. Centralized Intent Registry + State Machine (`core.intent_registry`) +
     Alias Resolver (`core.course_aliases`) + Python Engine (`core.scheduling_engine`)
     validate parameters, build typed items (`core.planner_items`), and compute proposals.
  3. SQLite Persistence (`database.repositories.commit_schedule_proposal`) commits
     approved proposals atomically with RescheduleLog undo snapshots.
"""
from __future__ import annotations

import calendar
import datetime
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from core.ai_service import AIService, PlannerIntentResponse
from core.attendance import (
    analyze_database_attendance,
    calculate_attendance_percentage,
    calculate_max_miss,
    calculate_must_attend,
    get_attendance_status,
)
from core.course_aliases import resolve_course_alias
from core.grades import calculate_course_percentage, solve_target_endsem_percentage
from core.intent_registry import (
    ConversationSessionState,
    ConversationState,
    canonicalize_intent_name,
    is_affirmation,
    is_rejection,
)
from core.planner_items import PlannerItemType, normalize_hhmm, validate_planner_item_dict
from core.scheduling_engine import AdaptiveScheduler
from database.models import Course, RescheduleLog, Setting, Task
from database.repositories import (
    commit_schedule_proposal,
    get_courses,
    get_fixed_commitments,
    get_marks_for_course,
    get_settings,
    get_tasks,
)


_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def resolve_course_name(
    query: Optional[str],
    courses: List[Course],
    db: Optional[Session] = None,
) -> Tuple[Optional[Course], List[Course]]:
    """Delegates to the centralized Course Alias Resolver."""
    return resolve_course_alias(query, courses, db=db)


def resolve_and_validate_date(
    date_iso: Optional[str],
    date_text: Optional[str],
    courses: List[Course],
    today: Optional[datetime.date] = None,
) -> Tuple[Optional[datetime.date], Optional[str]]:
    """
    Validates extracted date parameters strictly in Python and detects year ambiguity.
    Returns (resolved_date, clarification_question_or_error).
    """
    today = today or datetime.date.today()
    raw_text = (date_text or "").strip()
    lower = raw_text.lower()

    if lower == "today":
        return today, None
    if lower == "tomorrow":
        return today + datetime.timedelta(days=1), None
    if lower == "yesterday":
        return today - datetime.timedelta(days=1), None
    if lower == "next week":
        return today + datetime.timedelta(days=7), None

    has_explicit_year = bool(re.search(r"\b20\d{2}\b", raw_text))
    if date_iso and (has_explicit_year or not raw_text):
        try:
            return datetime.date.fromisoformat(date_iso.strip()[:10]), None
        except ValueError:
            return None, f"Could not understand the date '{date_iso}'. Please provide a valid date like YYYY-MM-DD."

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_text):
        try:
            return datetime.date.fromisoformat(raw_text), None
        except ValueError:
            return None, f"The date '{raw_text}' is not a valid calendar date."

    m1 = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(20\d{2}))?\b",
        lower,
    )
    m2 = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*,?\s*(20\d{2}))?\b",
        lower,
    )

    month: Optional[int] = None
    day: Optional[int] = None
    year: Optional[int] = None
    if m1:
        month = _MONTH_MAP[m1.group(1)]
        day = int(m1.group(2))
        if m1.group(3):
            year = int(m1.group(3))
    elif m2:
        day = int(m2.group(1))
        month = _MONTH_MAP[m2.group(2)]
        if m2.group(3):
            year = int(m2.group(3))

    if month is not None and day is not None:
        if year is not None:
            try:
                return datetime.date(year, month, day), None
            except ValueError:
                return None, f"'{raw_text}' is not a valid calendar date."

        try:
            candidate_this_year = datetime.date(today.year, month, day)
        except ValueError:
            return None, f"'{raw_text}' is not a valid calendar date."

        exam_years = sorted({c.exam_date.year for c in courses if getattr(c, "exam_date", None)})
        if candidate_this_year < today:
            next_year = today.year + 1
            return (
                None,
                f"'{raw_text}' has already passed in {today.year} (today is {today.isoformat()}). "
                f"Did you mean {candidate_this_year.strftime('%B %d')}, {next_year}?",
            )

        days_ahead = (candidate_this_year - today).days
        if len(exam_years) > 1 and any(y > today.year for y in exam_years):
            return (
                None,
                f"Your courses have exams across multiple years ({', '.join(str(y) for y in exam_years)}). "
                f"Please specify the year for '{raw_text}' (e.g., {candidate_this_year.strftime('%B %d')}, {today.year} or {today.year + 1}).",
            )
        if days_ahead > 270 and not any(
            getattr(c, "exam_date", None) and c.exam_date.year == today.year and abs((c.exam_date - candidate_this_year).days) <= 45
            for c in courses
        ):
            return (
                None,
                f"'{raw_text}' is {days_ahead} days away. Please confirm the year (e.g., {candidate_this_year.strftime('%B %d')}, {today.year}).",
            )

        return candidate_this_year, None

    if date_iso:
        try:
            return datetime.date.fromisoformat(date_iso.strip()[:10]), None
        except ValueError:
            pass

    if raw_text:
        return None, f"I could not parse the date '{raw_text}'. Please use a clear date such as '2026-12-08' or 'December 8, 2026'."
    return None, None


def resolve_date_range(
    start_iso: Optional[str],
    end_iso: Optional[str],
    range_text: Optional[str],
    today: Optional[datetime.date] = None,
) -> Tuple[Optional[datetime.date], Optional[datetime.date], Optional[str]]:
    """
    Resolves an explicit date range or month phrase (e.g. 'December' -> 2026-12-01..2026-12-31)
    strictly in Python without spilling into adjacent months.
    """
    today = today or datetime.date.today()
    if start_iso and end_iso:
        try:
            s_d = datetime.date.fromisoformat(start_iso.strip()[:10])
            e_d = datetime.date.fromisoformat(end_iso.strip()[:10])
            if s_d > e_d:
                return None, None, f"Start date ({s_d.isoformat()}) cannot be after end date ({e_d.isoformat()})."
            return s_d, e_d, None
        except ValueError:
            return None, None, f"Invalid date range '{start_iso}' to '{end_iso}'."

    if range_text:
        rt = range_text.strip().lower()
        year_m = re.search(r"\b(20\d{2})\b", rt)
        explicit_year = int(year_m.group(1)) if year_m else None
        for m_name, m_num in _MONTH_MAP.items():
            if re.search(r"\b" + re.escape(m_name) + r"\b", rt):
                yr = explicit_year if explicit_year else (today.year if m_num >= today.month else today.year + 1)
                last_day = calendar.monthrange(yr, m_num)[1]
                return datetime.date(yr, m_num, 1), datetime.date(yr, m_num, last_day), None
    return None, None, None


def _read_excluded_courses(setting: Optional[Setting]) -> List[str]:
    if not setting or not getattr(setting, "excluded_courses_json", None):
        return []
    try:
        data = json.loads(setting.excluded_courses_json or "[]")
        return [str(x) for x in data if str(x).strip()] if isinstance(data, list) else []
    except Exception:
        return []


def _strip_unrequested_timings(proposal: Dict[str, Any]) -> None:
    for item in proposal.get("proposed_new", []):
        item["start_time"] = None
        item["end_time"] = None
    for mv in proposal.get("proposed_moves", []):
        mv["new_start_time"] = None
        mv["new_end_time"] = None


def handle_conversation_turn(
    db: Session,
    ai_service: AIService,
    session_state: ConversationSessionState,
    history: List[Dict[str, str]],
    user_message: str,
    context: Dict[str, Any],
    today: Optional[datetime.date] = None,
) -> Tuple[str, Optional[Dict[str, Any]], ConversationSessionState]:
    """
    Centralized State Machine Turn Handler:
      IDLE -> AWAITING_CLARIFICATION -> AWAITING_CONFIRMATION -> EXECUTING -> COMPLETED / CANCELLED / FAILED
    """
    today = today or datetime.date.today()
    msg = (user_message or "").strip()

    # 1. Handle Confirmation Wait State
    if session_state.state == ConversationState.AWAITING_CONFIRMATION and session_state.pending_proposal:
        if is_rejection(msg):
            session_state.state = ConversationState.CANCELLED
            session_state.reset_to_idle()
            return "Operation cancelled. Proposed changes were rejected and 0 records were saved to your database.", None, session_state

        if is_affirmation(msg):
            session_state.state = ConversationState.EXECUTING
            ok, summaries, err_msg = commit_schedule_proposal(db, session_state.pending_proposal)
            if ok:
                session_state.state = ConversationState.COMPLETED
                session_state.reset_to_idle(clear_last_scope=False)
                saved_reply = (
                    f"**Saved {len(summaries)} change(s) to SQLite database:**\n\n"
                    + "\n".join(f"- {s}" for s in summaries[:12])
                )
                if len(summaries) > 12:
                    saved_reply += f"\n- ... and {len(summaries) - 12} more changes."
                return saved_reply, None, session_state
            else:
                session_state.state = ConversationState.FAILED
                session_state.reset_to_idle()
                return f"Database commit failed and was rolled back (0 changes saved): {err_msg}", None, session_state

        # Unrelated or refined command overrides unapproved proposal cleanly (preserving last_deletion_scope for refinements!)
        session_state.reset_to_idle(clear_last_scope=False)

    # 2. Handle Clarification Wait State (Fix F & Repeated Clarification)
    if session_state.state == ConversationState.AWAITING_CLARIFICATION:
        if is_rejection(msg):
            session_state.state = ConversationState.CANCELLED
            session_state.reset_to_idle()
            return "Operation cancelled. No changes were saved.", None, session_state

        reply_text, proposal, intent_dict = process_planner_command(
            db=db,
            ai_service=ai_service,
            history=history,
            user_message=msg,
            context=context,
            today=today,
            clarification_context={
                "pending_intent": session_state.pending_intent,
                "pending_params": session_state.pending_params,
                "last_question": session_state.last_clarification_question,
                "last_deletion_scope": session_state.last_deletion_scope,
            },
        )
        # Prevent repeating identical clarification question
        if not proposal and session_state.last_clarification_question and reply_text.strip() == session_state.last_clarification_question.strip():
            if session_state.pending_intent in ("clear_study_sessions", "clear_planner_items"):
                proposal = AdaptiveScheduler.propose_clear_planner_items(
                    db, item_types=["study_task", "study_session"]
                )
                reply_text = ai_service.explain_schedule_proposal(msg, proposal, context)

        if proposal:
            session_state.state = ConversationState.AWAITING_CONFIRMATION
            session_state.pending_proposal = proposal
            session_state.pending_intent = intent_dict.get("intent") if intent_dict else None
            if proposal.get("deletion_scope"):
                session_state.last_deletion_scope = proposal["deletion_scope"]
            session_state.last_clarification_question = None
        elif intent_dict and intent_dict.get("_asked_clarification"):
            session_state.state = ConversationState.AWAITING_CLARIFICATION
            session_state.last_clarification_question = reply_text
        else:
            session_state.reset_to_idle(clear_last_scope=False)
        return reply_text, proposal, session_state

    # 3. Normal IDLE Command Dispatch
    reply_text, proposal, intent_dict = process_planner_command(
        db=db,
        ai_service=ai_service,
        history=history,
        user_message=msg,
        context=context,
        today=today,
        clarification_context={"last_deletion_scope": session_state.last_deletion_scope} if session_state.last_deletion_scope else None,
    )
    if proposal and (
        proposal.get("proposed_new")
        or proposal.get("proposed_moves")
        or proposal.get("proposed_updates")
        or proposal.get("proposed_deletes")
    ):
        session_state.state = ConversationState.AWAITING_CONFIRMATION
        session_state.pending_proposal = proposal
        session_state.pending_intent = intent_dict.get("intent") if intent_dict else None
        if proposal.get("deletion_scope"):
            session_state.last_deletion_scope = proposal["deletion_scope"]
        session_state.last_clarification_question = None
    elif intent_dict and intent_dict.get("_asked_clarification"):
        session_state.state = ConversationState.AWAITING_CLARIFICATION
        session_state.pending_intent = intent_dict.get("intent")
        session_state.pending_params = dict(intent_dict)
        session_state.last_clarification_question = reply_text
    else:
        if intent_dict and intent_dict.get("intent") in ("clear_planner_items", "clear_study_sessions") and intent_dict.get("_resolved_scope"):
            session_state.last_deletion_scope = intent_dict["_resolved_scope"]
        session_state.reset_to_idle(clear_last_scope=False)
    return reply_text, proposal, session_state


def process_planner_command(
    db: Session,
    ai_service: AIService,
    history: List[Dict[str, str]],
    user_message: str,
    context: Dict[str, Any],
    today: Optional[datetime.date] = None,
    clarification_context: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Unified Action Dispatcher routing all intents from `INTENT_REGISTRY`.
    Never writes directly to SQLite; returns `(reply_text, schedule_proposal_or_none, intent_dict)`.
    """
    today = today or datetime.date.today()
    courses = get_courses(db)
    setting = get_settings(db)
    tasks = get_tasks(db)

    if is_rejection(user_message) and not clarification_context:
        return "Nothing is currently pending. Let me know what you would like to plan or check.", None, {"intent": "get_academic_status"}

    raw_intent, _ = ai_service.extract_planner_intent(history, user_message, context)
    try:
        intent_obj = PlannerIntentResponse.model_validate(raw_intent)
    except Exception:
        intent_obj = PlannerIntentResponse(intent="get_academic_status", reasoning="Fallback after validation")

    canon_intent = canonicalize_intent_name(intent_obj.intent)
    if raw_intent and raw_intent.get("intent") == "generate_revision_plan":
        intent_obj.is_revision = True

    if clarification_context:
        prev_intent = clarification_context.get("pending_intent")
        prev_params = clarification_context.get("pending_params") or {}
        if canon_intent in ("get_academic_status", "clarify") and prev_intent:
            canon_intent = canonicalize_intent_name(prev_intent)
            if not intent_obj.course_name and prev_params.get("course_name"):
                intent_obj.course_name = prev_params["course_name"]
            if not intent_obj.date_text and prev_params.get("date_text"):
                intent_obj.date_text = prev_params["date_text"]
            if intent_obj.daily_hours is None and prev_params.get("daily_hours") is not None:
                intent_obj.daily_hours = prev_params["daily_hours"]
            low_msg = user_message.strip().lower()
            if canon_intent == "clear_study_sessions" and not intent_obj.clear_scope:
                intent_obj.clear_scope = "future" if ("future" in low_msg or "upcoming" in low_msg) else "all_scheduled"
            elif canon_intent == "remove_task_timings" and not intent_obj.timing_scope:
                intent_obj.timing_scope = "all" if "all" in low_msg else "one"
            elif not intent_obj.course_name:
                mc, _ = resolve_course_name(user_message, courses, db=db)
                if mc:
                    intent_obj.course_name = mc.name
            elif not intent_obj.date_text:
                intent_obj.date_text = user_message.strip()

    intent_dict = intent_obj.model_dump()
    intent_dict["intent"] = canon_intent

    def _clarify(question: str) -> Tuple[str, None, Dict[str, Any]]:
        intent_dict["_asked_clarification"] = True
        return question, None, intent_dict

    if intent_obj.needs_clarification and intent_obj.clarification_question:
        return _clarify(intent_obj.clarification_question)
    if canon_intent == "clarify":
        return _clarify(intent_obj.clarification_question or "Could you clarify which course, date, or action you would like?")

    # ----------------- 1. REMOVE TASK TIMINGS (FIX D) -----------------
    if canon_intent == "remove_task_timings":
        scope = intent_obj.timing_scope or "all"
        if intent_obj.course_name or intent_obj.included_courses:
            c_target = intent_obj.course_name or intent_obj.included_courses[0]
            mc, amb = resolve_course_name(c_target, courses, db=db)
            if amb and not mc:
                return _clarify(f"Multiple courses match '{c_target}': {', '.join(c.name for c in amb)}. Which course?")
            resolved_c = mc.name if mc else c_target
            if scope == "one" and not intent_obj.task_identifier:
                scope = "selected"
        else:
            resolved_c = None
            if scope == "one" and not intent_obj.task_identifier:
                scope = "all"

        target_d, d_err = resolve_and_validate_date(intent_obj.target_date_iso, intent_obj.date_text, courses, today=today)
        if d_err:
            return _clarify(d_err)

        proposal = AdaptiveScheduler.propose_remove_task_timings(
            db=db,
            scope=scope,
            task_identifier=intent_obj.task_identifier,
            course_name=resolved_c,
            target_date=target_d,
        )
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal if proposal["proposed_updates"] else None, intent_dict

    # ----------------- 2. CLEAR STUDY SESSIONS & CLEAR PLANNER ITEMS (BUGS 1, 2, 3) -----------------
    if canon_intent in ("clear_study_sessions", "clear_planner_items"):
        resolved_c = None
        if intent_obj.course_name:
            mc, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
            if amb and not mc:
                return _clarify(f"Multiple courses match '{intent_obj.course_name}': {', '.join(c.name for c in amb)}.")
            resolved_c = mc.name if mc else intent_obj.course_name

        # Carry over date range from prior clear scope ONLY when escalating with phrases like "remove fixed ones also"
        prev_del_scope = (clarification_context or {}).get("last_deletion_scope") or {}
        low_u = user_message.lower()
        is_escalation = any(p in low_u for p in ["fixed ones also", "fixed also", "fixed events too", "also fixed", "exams also", "classes too"])

        if canon_intent == "clear_study_sessions":
            eff_start = today if (intent_obj.clear_scope == "future") else None
            eff_end = None
            eff_types = ["study_task", "study_session"]
            inc_done = False
            proposal = AdaptiveScheduler.propose_clear_planner_items(
                db=db,
                start_date=eff_start,
                end_date=eff_end,
                item_types=eff_types,
                include_completed=inc_done,
                course_name=resolved_c,
            )
            proposal["intent"] = "clear_study_sessions"
        else:
            s_d, e_d, r_err = resolve_date_range(
                intent_obj.start_date_iso, intent_obj.end_date_iso, intent_obj.date_range_text or intent_obj.date_text, today=today
            )
            if r_err:
                return _clarify(r_err)
            if s_d is None and e_d is None and is_escalation and prev_del_scope:
                if prev_del_scope.get("start_date"):
                    s_d = datetime.date.fromisoformat(str(prev_del_scope["start_date"])[:10])
                if prev_del_scope.get("end_date"):
                    e_d = datetime.date.fromisoformat(str(prev_del_scope["end_date"])[:10])
                if not resolved_c and prev_del_scope.get("course_name"):
                    resolved_c = prev_del_scope["course_name"]

            eff_types = list(intent_obj.item_types or [])
            if not eff_types:
                eff_types = ["study_task", "study_session", "fixed_event", "assignment_deadline"]
            if intent_obj.include_fixed or is_escalation:
                for ft in ("fixed_event", "assignment_deadline"):
                    if ft not in eff_types:
                        eff_types.append(ft)
                if is_escalation and prev_del_scope.get("item_types"):
                    for pt in prev_del_scope["item_types"]:
                        if pt not in eff_types:
                            eff_types.append(pt)

            proposal = AdaptiveScheduler.propose_clear_planner_items(
                db=db,
                start_date=s_d,
                end_date=e_d,
                item_types=eff_types,
                include_completed=bool(intent_obj.include_completed),
                course_name=resolved_c,
            )

        intent_dict["_resolved_scope"] = proposal.get("deletion_scope")
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal if proposal["proposed_deletes"] else None, intent_dict

    # ----------------- 3. GENERATE STUDY PLAN / REVISION PLAN -----------------
    if canon_intent == "generate_study_plan":
        is_revision = bool(intent_obj.is_revision)
        daily_hours = intent_obj.daily_hours
        if daily_hours is not None and (daily_hours <= 0 or daily_hours > 16):
            return _clarify(f"Daily study hours must be between 0.5 and 16 hours (received {daily_hours}h). Please specify a realistic daily limit.")

        deadline_date, date_err = resolve_and_validate_date(
            intent_obj.target_date_iso, intent_obj.date_text, courses, today=today
        )
        if date_err:
            return _clarify(date_err)

        saved_excluded = _read_excluded_courses(setting)
        explicit_excluded: List[str] = list(saved_excluded)
        unknown_courses: List[str] = []

        for exc_raw in intent_obj.excluded_courses:
            c_match, _ = resolve_course_name(exc_raw, courses, db=db)
            if c_match:
                if c_match.name not in explicit_excluded:
                    explicit_excluded.append(c_match.name)
            else:
                unknown_courses.append(exc_raw)

        included_names: List[str] = []
        for inc_raw in intent_obj.included_courses:
            c_match, amb = resolve_course_name(inc_raw, courses, db=db)
            if c_match:
                if c_match.name not in included_names:
                    included_names.append(c_match.name)
            elif amb:
                return _clarify(f"Multiple courses match '{inc_raw}': {', '.join(c.name for c in amb)}. Which one did you mean?")
            else:
                unknown_courses.append(inc_raw)

        if intent_obj.course_name and not included_names and intent_obj.course_name not in intent_obj.excluded_courses:
            c_match, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
            if c_match:
                included_names.append(c_match.name)
            elif amb:
                return _clarify(f"Multiple courses match '{intent_obj.course_name}': {', '.join(c.name for c in amb)}. Which course should I focus on?")

        if unknown_courses and not courses:
            return "You do not have any courses in your database yet. Please add your courses on the Courses page first.", None, intent_dict

        if deadline_date is None and not any(getattr(c, "exam_date", None) and c.exam_date >= today for c in courses):
            return _clarify(
                "No upcoming exam dates are set yet. Please specify a target deadline (e.g. 'December 8, 2026') or set exam dates first."
            )

        proposal = AdaptiveScheduler.propose_study_plan(
            db=db,
            start_date=today,
            deadline_date=deadline_date,
            daily_hours=daily_hours,
            excluded_courses=explicit_excluded,
            included_courses=included_names or None,
            is_revision_mode=is_revision,
        )
        if not intent_obj.include_timings:
            _strip_unrequested_timings(proposal)
        if unknown_courses:
            proposal["missing_data_warnings"].append(
                f"Ignored unknown course name(s) not found in database: {', '.join(unknown_courses)}."
            )
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        has_mutable = bool(proposal.get("proposed_new"))
        return reply, proposal if has_mutable else None, intent_dict

    # ----------------- 4. RESCHEDULE STUDY PLAN (OVERDUE) -----------------
    if canon_intent == "reschedule_study_plan":
        overdue = [t for t in tasks if t.status == "todo" and not getattr(t, "is_fixed", False) and t.date < today]
        if not overdue:
            return "You have no overdue study tasks to reschedule.", None, intent_dict
        all_moves: List[Dict[str, Any]] = []
        conflicts: List[str] = []
        for ot in overdue:
            sub = AdaptiveScheduler.propose_reschedule_missed_session(
                db=db, task_identifier=ot.title, source_date=ot.date, start_date=today
            )
            all_moves.extend(sub.get("proposed_moves", []))
            conflicts.extend(sub.get("conflicts", []))
        proposal = {
            "intent": "reschedule_study_plan",
            "summary": f"Proposed moving {len(all_moves)} overdue study session(s) into upcoming available slots.",
            "proposed_new": [],
            "proposed_moves": all_moves,
            "proposed_updates": [],
            "proposed_deletes": [],
            "conflicts": conflicts,
            "unscheduled_work": [],
            "shortfall_hours": 0.0,
            "missing_data_warnings": [],
            "feasible": len(conflicts) == 0,
            "estimated_completion_pct": 100.0,
        }
        if not intent_obj.include_timings:
            _strip_unrequested_timings(proposal)
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal if all_moves else None, intent_dict

    # ----------------- 5. UPDATE SUBJECT FILTERS (EXCLUDE COURSE) -----------------
    if canon_intent == "update_subject_filters":
        target_names = intent_obj.excluded_courses or ([intent_obj.course_name] if intent_obj.course_name else [])
        if not target_names:
            return _clarify("Which course should I exclude from your study plan?")

        resolved_excludes: List[str] = []
        for raw_c in target_names:
            c_match, amb = resolve_course_name(raw_c, courses, db=db)
            if c_match:
                resolved_excludes.append(c_match.name)
            elif amb:
                return _clarify(f"Multiple courses match '{raw_c}': {', '.join(c.name for c in amb)}. Please specify which course to exclude.")
            else:
                return f"Course '{raw_c}' was not found in your enrolled courses ({', '.join(c.name for c in courses) or 'none'}).", None, intent_dict

        existing_excluded = _read_excluded_courses(setting)
        merged_excluded = list(dict.fromkeys(existing_excluded + resolved_excludes))
        excluded_course_ids = {c.id for c in courses if c.name in resolved_excludes}
        from core.planner_items import classify_task_record
        proposed_deletes = [
            {
                "item_type": classify_task_record(t).value,
                "source_table": "tasks",
                "record_id": t.id,
                "title": t.title,
                "date": t.date.isoformat(),
                "course_id": t.course_id,
            }
            for t in tasks
            if t.status != "done"
            and not getattr(t, "is_fixed", False)
            and getattr(t, "item_type", "") not in ("fixed_event", "assignment_deadline")
            and (getattr(t, "completed_minutes", 0) or 0) == 0
            and t.date >= today
            and t.course_id in excluded_course_ids
        ]

        summary_msg = (
            f"Proposed exclusion of {', '.join(resolved_excludes)} from your study plan"
            + (f" and removal of {len(proposed_deletes)} upcoming unstarted session(s)." if proposed_deletes else ".")
        )
        proposal = {
            "intent": "update_subject_filters",
            "summary": summary_msg,
            "proposed_new": [],
            "proposed_moves": [],
            "proposed_updates": [
                {
                    "type": "subject_filters",
                    "excluded_courses": merged_excluded,
                    "description": f"Exclude {', '.join(resolved_excludes)} from future scheduling",
                }
            ],
            "proposed_deletes": proposed_deletes,
            "conflicts": [],
            "unscheduled_work": [],
            "shortfall_hours": 0.0,
            "missing_data_warnings": [],
            "feasible": True,
            "estimated_completion_pct": 100.0,
        }
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal, intent_dict

    # ----------------- 6. RESCHEDULE MISSED SESSION -----------------
    if canon_intent == "reschedule_missed_session":
        source_date, date_err = resolve_and_validate_date(
            intent_obj.source_date_iso, intent_obj.source_date_text, courses, today=today
        )
        if date_err:
            return _clarify(date_err)

        course_name = intent_obj.course_name
        if course_name:
            c_match, amb = resolve_course_name(course_name, courses, db=db)
            if c_match:
                course_name = c_match.name
            elif amb:
                return _clarify(f"Multiple courses match '{course_name}': {', '.join(c.name for c in amb)}. Which session did you miss?")

        if not course_name and not intent_obj.task_identifier:
            check_date = source_date or today
            candidates = [t for t in tasks if t.status == "todo" and not getattr(t, "is_fixed", False) and t.date == check_date]
            if len(candidates) > 1:
                listing = ", ".join(f"{t.title} ({t.duration_hours:.1f}h)" for t in candidates[:5])
                return _clarify(f"You have multiple pending sessions on {check_date.isoformat()}: {listing}. Which session did you miss?")

        proposal = AdaptiveScheduler.propose_reschedule_missed_session(
            db=db,
            task_identifier=intent_obj.task_identifier,
            course_name=course_name,
            source_date=source_date,
            start_date=today,
        )
        if not intent_obj.include_timings:
            _strip_unrequested_timings(proposal)
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal if proposal.get("proposed_moves") else None, intent_dict

    # ----------------- 7. MOVE STUDY SESSION -----------------
    if canon_intent == "move_study_session":
        new_date, date_err = resolve_and_validate_date(
            intent_obj.target_date_iso, intent_obj.date_text, courses, today=today
        )
        if date_err:
            return _clarify(date_err)
        if new_date is None:
            return _clarify("Which date would you like to move the session to (for example, 'tomorrow' or '2026-12-03')?")

        source_date, src_err = resolve_and_validate_date(
            intent_obj.source_date_iso, intent_obj.source_date_text, courses, today=today
        )
        if src_err:
            return _clarify(src_err)

        course_name = intent_obj.course_name
        if course_name:
            c_match, amb = resolve_course_name(course_name, courses, db=db)
            if c_match:
                course_name = c_match.name
            elif amb:
                return _clarify(f"Multiple courses match '{course_name}': {', '.join(c.name for c in amb)}. Which session should I move?")

        proposal = AdaptiveScheduler.propose_move_study_session(
            db=db,
            new_date=new_date,
            task_identifier=intent_obj.task_identifier,
            course_name=course_name,
            source_date=source_date,
        )
        if not intent_obj.include_timings:
            _strip_unrequested_timings(proposal)
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal if proposal.get("proposed_moves") else None, intent_dict

    # ----------------- 8. UPDATE STUDY SESSION -----------------
    if canon_intent == "update_study_session":
        target_t = AdaptiveScheduler._find_matching_task(
            db, task_identifier=intent_obj.task_identifier, course_name=intent_obj.course_name, status_filter=["todo"]
        )
        if not target_t:
            return _clarify("Which scheduled study session would you like to update?")
        upd: Dict[str, Any] = {"type": "update_study_session", "task_id": target_t.id, "description": f"Update '{target_t.title}'"}
        if intent_obj.daily_hours is not None:
            upd["duration_hours"] = float(intent_obj.daily_hours)
        if intent_obj.start_time and normalize_hhmm(intent_obj.start_time):
            upd["start_time"] = normalize_hhmm(intent_obj.start_time)
        if intent_obj.end_time and normalize_hhmm(intent_obj.end_time):
            upd["end_time"] = normalize_hhmm(intent_obj.end_time)
        new_d, d_err = resolve_and_validate_date(intent_obj.target_date_iso, intent_obj.date_text, courses, today=today)
        if d_err:
            return _clarify(d_err)
        if new_d:
            upd["date"] = new_d.isoformat()
        proposal = {
            "intent": "update_study_session",
            "summary": f"Proposed update to study session '{target_t.title}'.",
            "proposed_new": [], "proposed_moves": [], "proposed_updates": [upd], "proposed_deletes": [],
            "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0, "missing_data_warnings": [],
            "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    # ----------------- 9. UPDATE SESSION PROGRESS -----------------
    if canon_intent == "update_session_progress":
        minutes = intent_obj.completed_minutes
        if minutes is None and intent_obj.completed_hours is not None:
            minutes = int(round(float(intent_obj.completed_hours) * 60))
        if minutes is None or minutes <= 0:
            return _clarify("How many hours or minutes did you complete (for example, 'I completed 2 hours of DSA')?")

        course_name = intent_obj.course_name
        if course_name:
            c_match, amb = resolve_course_name(course_name, courses, db=db)
            if c_match:
                course_name = c_match.name
            elif amb:
                return _clarify(f"Multiple courses match '{course_name}': {', '.join(c.name for c in amb)}. Which course did you study?")

        proposal = AdaptiveScheduler.propose_update_session_progress(
            db=db, completed_minutes=minutes, task_identifier=intent_obj.task_identifier, course_name=course_name
        )
        reply = ai_service.explain_schedule_proposal(user_message, proposal, context)
        return reply, proposal, intent_dict

    # ----------------- 10. COURSES: ALIAS / CRUD / SYLLABUS / TOPIC STATUS -----------------
    if canon_intent == "map_course_alias":
        if not intent_obj.alias or not intent_obj.course_name:
            return _clarify("Specify both the alias and the enrolled course (e.g. 'Map PY to Python').")
        mc, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
        if not mc:
            return _clarify(f"Could not uniquely identify course '{intent_obj.course_name}' ({', '.join(c.name for c in amb) or 'not found'}).")
        proposal = {
            "intent": "map_course_alias",
            "summary": f"Proposed mapping alias '{intent_obj.alias}' -> '{mc.name}'.",
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{"type": "map_course_alias", "course_id": mc.id, "alias": intent_obj.alias, "description": f"Map alias '{intent_obj.alias}' to {mc.name}"}],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
            "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    if canon_intent == "add_course":
        if not intent_obj.course_name:
            return _clarify("What is the name of the course you want to add?")
        existing, _ = resolve_course_name(intent_obj.course_name, courses, db=db)
        if existing and existing.name.lower() == intent_obj.course_name.strip().lower():
            return f"Course '{existing.name}' is already enrolled.", None, intent_dict
        creds = int(intent_obj.credits or 4)
        proposal = {
            "intent": "add_course",
            "summary": f"Proposed adding course '{intent_obj.course_name}' ({creds} credits).",
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{"type": "add_course", "name": intent_obj.course_name.strip(), "credits": creds, "description": f"Enroll new course '{intent_obj.course_name.strip()}' ({creds} credits)"}],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
            "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    if canon_intent in ("edit_course", "delete_course", "update_topic_status"):
        if not intent_obj.course_name:
            return _clarify("Which enrolled course would you like to update?")
        mc, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
        if not mc:
            return _clarify(f"Could not match course '{intent_obj.course_name}' ({', '.join(c.name for c in amb) or 'not found'}).")
        if canon_intent == "delete_course":
            upd = {"type": "delete_course", "course_id": mc.id, "description": f"Delete course '{mc.name}'"}
        elif canon_intent == "edit_course":
            upd = {"type": "edit_course", "course_id": mc.id, "credits": intent_obj.credits, "description": f"Update course '{mc.name}'"}
        else:
            top = intent_obj.topic_title or intent_obj.task_identifier
            if not top:
                return _clarify(f"Which syllabus topic in {mc.name} should be updated?")
            upd = {"type": "update_topic_status", "course_id": mc.id, "topic": top, "completed": True, "description": f"Mark topic '{top}' completed in {mc.name}"}
        proposal = {
            "intent": canon_intent,
            "summary": upd["description"],
            "proposed_new": [], "proposed_moves": [], "proposed_updates": [upd], "proposed_deletes": [],
            "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0, "missing_data_warnings": [],
            "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    if canon_intent in ("upload_syllabus", "extract_syllabus_topics"):
        raw_syllabus = intent_obj.syllabus_raw_text or user_message
        if not intent_obj.course_name:
            return _clarify("Which course does this syllabus belong to?")
        c_match, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
        if not c_match:
            if amb:
                return _clarify(f"Multiple courses match '{intent_obj.course_name}': {', '.join(c.name for c in amb)}.")
            return f"Course '{intent_obj.course_name}' was not found in your enrolled courses.", None, intent_dict

        extracted_topics, err = ai_service.extract_syllabus_topics(raw_syllabus, course_name=c_match.name)
        if err and not extracted_topics:
            return f"Could not extract syllabus topics cleanly: {err}", None, intent_dict

        proposal = {
            "intent": canon_intent,
            "summary": f"Extracted {len(extracted_topics)} topic(s) for {c_match.name}. Approve to save to your syllabus.",
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{
                "type": "save_syllabus",
                "course_id": c_match.id,
                "course_name": c_match.name,
                "syllabus_text": raw_syllabus,
                "topics": extracted_topics,
                "description": f"Save {len(extracted_topics)} extracted topic(s) to {c_match.name}",
            }],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
            "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    # ----------------- 11. ACADEMIC EVENTS (EXAMS / CLASSES / ASSIGNMENTS) -----------------
    if canon_intent in ("add_exam", "update_exam"):
        if not intent_obj.course_name:
            return _clarify("Which course is this exam date for?")
        c_match, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
        if not c_match:
            if amb:
                return _clarify(f"Multiple courses match '{intent_obj.course_name}': {', '.join(c.name for c in amb)}.")
            return f"Course '{intent_obj.course_name}' not found in your enrolled courses.", None, intent_dict

        exam_date, date_err = resolve_and_validate_date(
            intent_obj.target_date_iso, intent_obj.date_text, courses, today=today
        )
        if date_err:
            return _clarify(date_err)
        if exam_date is None:
            return _clarify(f"Please specify the exam date for {c_match.name}.")

        proposal = {
            "intent": canon_intent,
            "summary": f"Proposed exam date for {c_match.name}: {exam_date.strftime('%b %d, %Y')}.",
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{
                "type": "exam_date",
                "course_id": c_match.id,
                "course_name": c_match.name,
                "exam_date": exam_date.isoformat(),
                "description": f"Set {c_match.name} exam date to {exam_date.strftime('%b %d, %Y')}",
            }],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
            "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    if canon_intent in ("add_class_event", "add_assignment_deadline"):
        is_assign = (canon_intent == "add_assignment_deadline")
        ev_date, d_err = resolve_and_validate_date(intent_obj.target_date_iso, intent_obj.date_text, courses, today=today)
        if d_err:
            return _clarify(d_err)
        if ev_date is None:
            return _clarify("Please specify the date/deadline for this event.")
        c_id = None
        c_lbl = "General"
        if intent_obj.course_name:
            mc, _ = resolve_course_name(intent_obj.course_name, courses, db=db)
            if mc:
                c_id = mc.id
                c_lbl = mc.name
        title = intent_obj.task_identifier or (f"{c_lbl} Assignment Deadline" if is_assign else f"{c_lbl} Fixed Class")
        s_time = normalize_hhmm(intent_obj.start_time) if intent_obj.include_timings else None
        e_time = normalize_hhmm(intent_obj.end_time) if intent_obj.include_timings else None
        upd = {
            "type": "add_fixed_commitment",
            "course_id": c_id,
            "title": title,
            "commitment_type": "assignment" if is_assign else "class",
            "date": ev_date.isoformat(),
            "start_time": s_time,
            "end_time": e_time,
            "description": f"Add {'assignment deadline' if is_assign else 'fixed event'} '{title}' on {ev_date.strftime('%b %d, %Y')}",
        }
        proposal = {
            "intent": canon_intent,
            "summary": upd["description"],
            "proposed_new": [], "proposed_moves": [], "proposed_updates": [upd], "proposed_deletes": [],
            "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0, "missing_data_warnings": [],
            "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    # ----------------- 12. ATTENDANCE -----------------
    if canon_intent in ("record_attendance", "calculate_safe_absences", "calculate_attendance_recovery"):
        if canon_intent in ("calculate_safe_absences", "calculate_attendance_recovery"):
            analysis = analyze_database_attendance(db)
            unit_lbl = "classes" if analysis["unit"] == "classes" else "hrs"
            target_course_name = None
            if intent_obj.course_name:
                mc, _ = resolve_course_name(intent_obj.course_name, courses, db=db)
                if mc:
                    target_course_name = mc.name

            header = (
                f"**Overall Aggregate:** **{analysis['overall_pct']:.1f}%** "
                f"({analysis['total_attended']:g}/{analysis['total_conducted']:g} {unit_lbl} vs {analysis['overall_cutoff_pct']:.0f}% cutoff) | "
                f"**Consecutive {unit_lbl} needed for aggregate:** **{analysis['hours_required_for_aggregate'] or 0}** | "
                f"**Overall safe {unit_lbl} to miss (shared buffer):** **{analysis['overall_safe_hours']:g}**"
            ) if analysis["overall_pct"] is not None else "**Attendance Calculation:** No conducted classes recorded yet."

            lines = []
            for s in analysis["subjects"]:
                if target_course_name and s["name"] != target_course_name:
                    continue
                if s["conducted"] <= 0:
                    lines.append(f"- **{s['name']}:** No conducted {unit_lbl} yet (cutoff {s['cutoff_pct']:.0f}%).")
                    continue
                safe_str = f"{s['actual_safe_absences']:g} {unit_lbl}" if s["actual_safe_absences"] is not None else "Incomplete (expected total unset)"
                lines.append(
                    f"- **{s['name']}** ({s['attended']:g}/{s['conducted']:g} = {s['current_pct']:.1f}% vs {s['cutoff_pct']:.0f}% | {s['status']}): "
                    f"Actual safe absences: **{safe_str}** — {s['recovery_message']}"
                )
            if not lines:
                return "No enrolled courses found.", None, intent_dict
            return f"**Attendance Intelligence Report:**\n\n{header}\n\n" + "\n".join(lines), None, intent_dict

        if not intent_obj.course_name:
            return _clarify("Which course should I update attendance for?")
        c_match, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
        if not c_match:
            if amb:
                return _clarify(f"Multiple courses match '{intent_obj.course_name}': {', '.join(c.name for c in amb)}.")
            return f"Course '{intent_obj.course_name}' was not found.", None, intent_dict

        cnt = max(1, int(intent_obj.attendance_count or 1))
        action = intent_obj.attendance_action or "attended"
        new_held = (c_match.held_classes or 0) + cnt
        new_attended = (c_match.attended_classes or 0) + (cnt if action == "attended" else 0)
        proposal = {
            "intent": "record_attendance",
            "summary": f"Proposed attendance update for {c_match.name}: {new_attended}/{new_held} classes.",
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{
                "type": "update_attendance",
                "course_id": c_match.id,
                "course_name": c_match.name,
                "attended": new_attended,
                "held": new_held,
                "description": f"Update {c_match.name} attendance from {c_match.attended_classes}/{c_match.held_classes} to {new_attended}/{new_held}",
            }],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
            "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    # ----------------- 13. MARKS & CGPA -----------------
    if canon_intent in ("add_assessment", "update_marks", "calculate_target_grade"):
        if not intent_obj.course_name:
            return _clarify("Which course are these marks for?")
        mc, amb = resolve_course_name(intent_obj.course_name, courses, db=db)
        if not mc:
            return _clarify(f"Could not uniquely match course '{intent_obj.course_name}'.")
        entries = get_marks_for_course(db, mc.id)
        weights = json.loads(setting.assessment_weights_json or "{}") if getattr(setting, "assessment_weights_json", None) else {"CIA 1": 20, "CIA 2": 20, "CIA 3": 20, "End-sem": 40}
        if canon_intent == "calculate_target_grade":
            entry_dicts = [
                {"component": e.component, "max_marks": e.max_marks, "scored_marks": e.scored_marks, "is_confirmed": e.is_confirmed}
                for e in entries
            ]
            conf_pct, exp_pct = calculate_course_percentage(entry_dicts, weights)
            cur_pct = exp_pct if exp_pct is not None else (conf_pct or 0.0)
            endsem_wt = float(weights.get("End-sem", 40.0))
            internal_earned = sum(
                (float(e.scored_marks) / float(e.max_marks)) * float(weights.get(e.component, 20.0))
                for e in entries
                if e.component != "End-sem" and e.scored_marks is not None and e.max_marks > 0
            )
            req, ok_target = solve_target_endsem_percentage(internal_earned, 100.0 - endsem_wt, endsem_wt, target_overall_pct=85.0)
            status_note = "achievable" if ok_target else "exceeds 100%"
            return f"**{mc.name}** current score: **{cur_pct:.1f}%**. Estimated End-Sem % needed for 85% overall: **{req if req is not None else 'N/A'}%** ({status_note}).", None, intent_dict

        comp = intent_obj.component or "CIA 1"
        if intent_obj.scored_marks is None:
            return _clarify(f"What score out of {intent_obj.max_marks or 100} did you get in {mc.name} ({comp})?")
        max_m = float(intent_obj.max_marks or 100.0)
        scored_m = float(intent_obj.scored_marks)
        proposal = {
            "intent": canon_intent,
            "summary": f"Proposed marks update for {mc.name} {comp}: {scored_m}/{max_m}.",
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{
                "type": "update_marks",
                "course_id": mc.id,
                "component": comp,
                "scored_marks": scored_m,
                "max_marks": max_m,
                "description": f"Save {mc.name} {comp} = {scored_m}/{max_m}",
            }],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
            "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
        }
        return ai_service.explain_schedule_proposal(user_message, proposal, context), proposal, intent_dict

    # ----------------- 14. STUDY TOOLS -----------------
    if canon_intent in ("generate_notes", "generate_quiz", "generate_flashcards", "explain_concept"):
        c_label = intent_obj.course_name or "General"
        topic = intent_obj.topic_title or intent_obj.task_identifier or user_message
        if canon_intent == "generate_notes":
            notes_md, err = ai_service.generate_notes(c_label, topic)
            return (notes_md or f"Could not generate notes: {err}"), None, intent_dict
        if canon_intent == "generate_quiz":
            qs, err = ai_service.generate_quiz(c_label, topic, num_questions=5)
            if qs:
                formatted = "\n\n".join(
                    f"**Q{i+1}. {q.get('question')}**\n" + "\n".join(f"- {o}" for o in q.get("options", [])) + f"\n*Answer:* {q.get('correct_answer')}"
                    for i, q in enumerate(qs)
                )
                return formatted, None, intent_dict
            return f"Could not generate quiz: {err}", None, intent_dict
        if canon_intent == "generate_flashcards":
            if ai_service.is_configured():
                txt, _ = ai_service.generate_text(f"Create 6 concise Q&A study flashcards for '{topic}' ({c_label}).")
                if txt:
                    return txt, None, intent_dict
            return f"Flashcard prompt ready for **{topic}** ({c_label}). Configure GEMINI_API_KEY to generate custom flashcards.", None, intent_dict
        if ai_service.is_configured():
            txt, _ = ai_service.generate_text(user_message, system_instruction="You are UniPilot's academic tutor. Explain clearly with examples.")
            if txt:
                return txt, None, intent_dict
        return f"Academic explanation for **{topic}**: Break the concept into definition, core mechanism, and one concrete worked example.", None, intent_dict

    # ----------------- 15. READ-ONLY QUERIES & GENERAL -----------------
    if canon_intent == "get_pending_topics":
        lines = []
        for c in courses:
            if intent_obj.course_name:
                mc, _ = resolve_course_name(intent_obj.course_name, courses, db=db)
                if mc and c.id != mc.id:
                    continue
            try:
                topics = json.loads(c.syllabus_topics_json or "[]") if c.syllabus_topics_json else []
            except Exception:
                topics = []
            pending = [t.get("topic") for t in topics if not t.get("completed", False) and not t.get("is_done", False)]
            if not topics:
                lines.append(f"- **{c.name}:** No syllabus topics uploaded yet.")
            elif not pending:
                lines.append(f"- **{c.name}:** All {len(topics)} topics completed.")
            else:
                preview = ", ".join(str(x) for x in pending[:8])
                extra = f" (+{len(pending) - 8} more)" if len(pending) > 8 else ""
                lines.append(f"- **{c.name} ({len(pending)} pending):** {preview}{extra}")
        return ("Here are your remaining syllabus topics from SQLite:\n\n" + "\n".join(lines)) if lines else "No enrolled courses found.", None, intent_dict

    if canon_intent == "get_study_schedule":
        c_map = {c.id: c.name for c in courses}
        active = [t for t in tasks if t.status == "todo"]
        if not active:
            return "You currently have 0 active study tasks scheduled.", None, intent_dict
        lines = [
            f"- **{t.date.isoformat()}**{f' ({t.start_time}-{t.end_time})' if t.start_time else ''}: {t.title} [{c_map.get(t.course_id, 'General')}, {t.duration_hours:.1f}h]"
            for t in active[:20]
        ]
        if len(active) > 20:
            lines.append(f"- ... and {len(active) - 20} more scheduled item(s).")
        return f"**Scheduled Study Tasks ({len(active)} active):**\n\n" + "\n".join(lines), None, intent_dict

    if canon_intent == "get_upcoming_deadlines":
        fixed = get_fixed_commitments(db)
        items = []
        for c in courses:
            if c.exam_date and c.exam_date >= today:
                items.append((c.exam_date, f"EXAM: {c.name} ({(c.exam_date - today).days}d left)"))
        for fc in fixed:
            if fc.date and fc.date >= today and fc.commitment_type in ("exam", "assignment"):
                items.append((fc.date, f"{fc.commitment_type.upper()}: {fc.title}"))
        items.sort(key=lambda x: x[0])
        if not items:
            return "No upcoming exams or assignment deadlines found.", None, intent_dict
        return "**Upcoming Deadlines & Exams:**\n\n" + "\n".join(f"- **{d.isoformat()}:** {lbl}" for d, lbl in items[:15]), None, intent_dict

    if canon_intent in ("get_academic_summary", "generate_weekly_report"):
        att_analysis = analyze_database_attendance(db)
        pct = att_analysis["overall_pct"] if att_analysis["overall_pct"] is not None else 100.0
        total_att = att_analysis["total_attended"]
        total_held = att_analysis["total_conducted"]
        done_cnt = sum(1 for t in tasks if t.status == "done")
        todo_cnt = sum(1 for t in tasks if t.status == "todo")
        return (
            f"**Academic Summary ({today.isoformat()}):**\n"
            f"- Enrolled Courses: **{len(courses)}**\n"
            f"- Overall Attendance: **{pct:.1f}%** ({total_att:g}/{total_held:g}) | Safe Buffer: **{att_analysis['overall_safe_hours']:g}**\n"
            f"- Active Study Tasks: **{todo_cnt}** | Completed Tasks: **{done_cnt}**\n"
            f"- Fixed Events / Assignments: **{len(get_fixed_commitments(db))}**"
        ), None, intent_dict

    recent_logs = db.query(RescheduleLog).order_by(RescheduleLog.id.desc()).limit(3).all()
    fixed_commitments = get_fixed_commitments(db)
    if ai_service.is_configured():
        sys_inst = (
            "You are UniPilot AI. Answer the student's academic question using ONLY the verified SQLite state provided. "
            "Never claim schedule changes were made unless already persisted in SQLite."
        )
        facts_prompt = (
            f"User question: {user_message}\n\n"
            f"Academic Context:\n{json.dumps(context, indent=2)}\n\n"
            f"Recent Change History:\n{json.dumps([{'description': l.description} for l in recent_logs], indent=2)}"
        )
        text, err = ai_service.generate_text(facts_prompt, system_instruction=sys_inst)
        if text and not err:
            return text, None, intent_dict

    summary_lines = [
        f"Current academic snapshot ({today.isoformat()}):",
        f"- Enrolled courses: {len(courses)}",
        f"- Active study tasks: {sum(1 for t in tasks if t.status != 'done')} | Completed tasks: {sum(1 for t in tasks if t.status == 'done')}",
        f"- Fixed commitments: {len(fixed_commitments)}",
    ]
    if recent_logs:
        summary_lines.append(f"- Latest schedule log: {recent_logs[0].description}")
    return "\n".join(summary_lines), None, intent_dict


def process_image_command(
    db: Session,
    ai_service: AIService,
    image_bytes: bytes,
    mime_type: str,
    user_message: str,
    context: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
    today: Optional[datetime.date] = None,
) -> Tuple[str, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Structured Image Extraction Pipeline (Part 4 + Failures B & C):
      - Honors the student's explicit extraction instruction (`requested_target`) first.
      - Resolves extracted courses via centralized Course Alias system (`resolve_course_alias`).
      - Separates Study Tasks, Exams, Fixed Events, and Assignments cleanly without cross-contamination.
      - Preserves date-only tasks without inventing clock timings or durations.
    """
    today = today or datetime.date.today()
    courses = get_courses(db)

    analysis, err = ai_service.analyze_image_with_prompt(
        image_bytes=image_bytes,
        mime_type=mime_type,
        user_prompt=user_message,
        context=context,
        history=history,
    )
    if err or not analysis:
        return err or "Could not analyze the uploaded image.", None, None

    if analysis.get("needs_clarification") and analysis.get("clarification_question"):
        return analysis["clarification_question"], None, analysis

    msg_lower = (user_message or "").lower()
    legacy_cat_map = {
        "exam_timetable": "exams",
        "class_schedule": "fixed_events",
        "syllabus": "syllabus",
        "attendance_portal": "attendance",
        "study_question": "explanation",
    }
    req_target = analysis.get("requested_target") or legacy_cat_map.get(analysis.get("category", ""), "all_entries")
    if any(p in msg_lower for p in ["study task", "study tasks", "tasks from this"]):
        req_target = "study_tasks"
    elif "exam" in msg_lower and "task" not in msg_lower:
        req_target = "exams"
    elif "assignment" in msg_lower or "deadline" in msg_lower:
        req_target = "assignments"
    elif "syllabus" in msg_lower:
        req_target = "syllabus"
    elif "attendance" in msg_lower:
        req_target = "attendance"

    if req_target == "explanation" or (
        analysis.get("document_type") == "study_question" and req_target not in ("study_tasks", "exams", "assignments", "syllabus")
    ):
        return (analysis.get("reply") or "Analyzed your uploaded study image."), None, analysis

    reply_intro = (analysis.get("reply") or "").strip()
    proposed_new: List[Dict[str, Any]] = []
    proposed_updates: List[Dict[str, Any]] = []
    warnings: List[str] = []
    conflicts: List[str] = []
    typed_preview: Dict[str, List[Dict[str, Any]]] = {
        "study_tasks": [],
        "exams": [],
        "fixed_events": [],
        "assignments": [],
        "syllabus": [],
        "attendance": [],
    }

    # 1. STUDY TASKS
    if req_target in ("study_tasks", "study_sessions", "all_entries"):
        raw_tasks = analysis.get("extracted_study_tasks") or []
        if not raw_tasks and req_target == "study_tasks" and analysis.get("extracted_fixed_events"):
            raw_tasks = [
                {
                    "title": fc.get("title"),
                    "course_name": fc.get("course_name"),
                    "date_iso": fc.get("date_iso"),
                    "date_text": fc.get("date_text"),
                    "start_time": fc.get("start_time"),
                    "end_time": fc.get("end_time"),
                    "category": fc.get("commitment_type", "study"),
                }
                for fc in analysis["extracted_fixed_events"]
            ]

        for st_item in raw_tasks:
            c_raw = st_item.get("course_name")
            c_id = None
            c_label = c_raw or "General"
            if c_raw:
                mc, amb = resolve_course_alias(c_raw, courses, db=db)
                if mc:
                    c_id = mc.id
                    c_label = mc.name
                elif amb:
                    warnings.append(f"Ambiguous course alias '{c_raw}' ({', '.join(c.name for c in amb)}) on task '{st_item.get('title')}'.")
                else:
                    warnings.append(f"Course '{c_raw}' not found in enrolled courses for task '{st_item.get('title')}'.")

            t_date, d_err = resolve_and_validate_date(
                st_item.get("date_iso"), st_item.get("date_text"), courses, today=today
            )
            if not t_date and not d_err:
                t_date = today
            if d_err or not t_date:
                conflicts.append(f"Task '{st_item.get('title')}': {d_err or 'Missing valid date'}")
                continue

            s_time = normalize_hhmm(st_item.get("start_time"))
            e_time = normalize_hhmm(st_item.get("end_time"))
            explicit_dur = st_item.get("duration_hours")
            title_str = str(st_item.get("title") or "Study Task").strip()
            item_dict = {
                "course_id": c_id,
                "course_name": c_label,
                "title": title_str,
                "topic_ref": st_item.get("unit_topic") or title_str,
                "date": t_date.isoformat(),
                "start_time": s_time,
                "end_time": e_time,
                "duration_hours": float(explicit_dur) if explicit_dur else 1.0,
                "has_explicit_duration": explicit_dur is not None,
                "item_type": PlannerItemType.STUDY_TASK.value,
                "category": st_item.get("category") or "study",
                "description": st_item.get("description"),
                "status": "done" if st_item.get("completed") else "todo",
                "source": "ai",
            }
            valid, v_err = validate_planner_item_dict(item_dict, PlannerItemType.STUDY_TASK)
            if not valid:
                conflicts.append(v_err or "Invalid task")
                continue
            proposed_new.append(item_dict)
            typed_preview["study_tasks"].append({
                "Title": title_str,
                "Course": c_label,
                "Unit/Topic": st_item.get("unit_topic") or "",
                "Date": t_date.isoformat(),
                "Timing": f"{s_time}-{e_time}" if (s_time and e_time) else "Date-only",
                "Duration": f"{explicit_dur:.1f}h" if explicit_dur else "Not specified",
                "Status": "Done" if st_item.get("completed") else "Todo",
            })

    # 2. EXAMS
    if req_target in ("exams", "all_entries"):
        for ex in (analysis.get("extracted_exams") or analysis.get("exam_dates") or []):
            c_raw = ex.get("course_name")
            mc, amb = resolve_course_alias(c_raw, courses, db=db)
            if not mc:
                if amb:
                    warnings.append(f"Ambiguous course alias '{c_raw}' ({', '.join(c.name for c in amb)}) for exam.")
                else:
                    warnings.append(f"Course '{c_raw}' from exam sheet not found in enrolled courses.")
                continue
            ex_date, d_err = resolve_and_validate_date(ex.get("date_iso"), ex.get("date_text"), courses, today=today)
            if d_err or not ex_date:
                conflicts.append(f"{mc.name} exam: {d_err or 'Invalid date'}")
                continue
            s_time = normalize_hhmm(ex.get("start_time"))
            e_time = normalize_hhmm(ex.get("end_time"))
            ex_type = ex.get("exam_type") or "Exam"
            proposed_updates.append({
                "type": "exam_date",
                "course_id": mc.id,
                "course_name": mc.name,
                "exam_date": ex_date.isoformat(),
                "description": f"Set {mc.name} ({ex_type}) exam date to {ex_date.strftime('%b %d, %Y')}",
            })
            typed_preview["exams"].append({
                "Course": mc.name,
                "Exam Type": ex_type,
                "Date": ex_date.isoformat(),
                "Timing": f"{s_time}-{e_time}" if (s_time and e_time) else "Date-only",
                "Venue": ex.get("venue") or "",
            })

    # 3. ASSIGNMENTS
    if req_target in ("assignments", "all_entries"):
        for asg in analysis.get("extracted_assignments") or []:
            c_id = None
            c_label = asg.get("course_name") or "General"
            if asg.get("course_name"):
                mc, _ = resolve_course_alias(asg.get("course_name"), courses, db=db)
                if mc:
                    c_id = mc.id
                    c_label = mc.name
            dl_date, d_err = resolve_and_validate_date(asg.get("deadline_iso"), asg.get("deadline_text"), courses, today=today)
            if d_err or not dl_date:
                conflicts.append(f"Assignment '{asg.get('title')}': {d_err or 'Invalid deadline'}")
                continue
            title_str = str(asg.get("title") or "Assignment Deadline").strip()
            proposed_updates.append({
                "type": "add_fixed_commitment",
                "course_id": c_id,
                "title": title_str,
                "commitment_type": "assignment",
                "date": dl_date.isoformat(),
                "description": asg.get("description") or f"Assignment deadline on {dl_date.strftime('%b %d, %Y')}",
                "estimated_hours": asg.get("estimated_workload_hours"),
            })
            typed_preview["assignments"].append({
                "Title": title_str,
                "Course": c_label,
                "Deadline": dl_date.isoformat(),
                "Workload": f"{asg['estimated_workload_hours']:.1f}h" if asg.get("estimated_workload_hours") else "Not specified",
            })

    # 4. FIXED EVENTS
    if req_target in ("fixed_events", "all_entries"):
        for fc in (analysis.get("extracted_fixed_events") or analysis.get("fixed_commitments") or []):
            c_id = None
            c_label = fc.get("course_name") or "General"
            if fc.get("course_name"):
                mc, _ = resolve_course_alias(fc.get("course_name"), courses, db=db)
                if mc:
                    c_id = mc.id
                    c_label = mc.name
            fc_date_iso = None
            if not fc.get("is_recurring") and (fc.get("date_iso") or fc.get("date_text")):
                res_d, d_err = resolve_and_validate_date(fc.get("date_iso"), fc.get("date_text"), courses, today=today)
                if d_err:
                    conflicts.append(f"{fc.get('title')}: {d_err}")
                    continue
                if res_d:
                    fc_date_iso = res_d.isoformat()
            s_time = normalize_hhmm(fc.get("start_time"))
            e_time = normalize_hhmm(fc.get("end_time"))
            title_str = str(fc.get("title") or "Fixed Event").strip()
            proposed_updates.append({
                "type": "add_fixed_commitment",
                "course_id": c_id,
                "title": title_str,
                "commitment_type": fc.get("commitment_type", "class"),
                "date": fc_date_iso,
                "weekday": fc.get("weekday"),
                "is_recurring": bool(fc.get("is_recurring", False)),
                "start_time": s_time,
                "end_time": e_time,
                "venue": fc.get("venue"),
                "description": f"Add fixed {fc.get('commitment_type', 'class')} '{title_str}'",
            })
            typed_preview["fixed_events"].append({
                "Title": title_str,
                "Course": c_label,
                "Date": fc_date_iso or "Recurring",
                "Timing": f"{s_time}-{e_time}" if (s_time and e_time) else "Date-only",
            })

    # 5. SYLLABUS
    if req_target == "syllabus" or (analysis.get("syllabus_topics") and not proposed_new and not proposed_updates):
        topics = analysis.get("syllabus_topics") or []
        c_raw = analysis.get("course_name")
        if topics:
            if not c_raw:
                return f"{reply_intro}\n\nWhich enrolled course should I save these {len(topics)} syllabus topic(s) to?", None, analysis
            mc, amb = resolve_course_alias(c_raw, courses, db=db)
            if not mc:
                if amb:
                    return f"Multiple courses match '{c_raw}': {', '.join(c.name for c in amb)}. Which course is this syllabus for?", None, analysis
                return f"Course '{c_raw}' was not found in your enrolled courses.", None, analysis
            proposed_updates.append({
                "type": "save_syllabus",
                "course_id": mc.id,
                "course_name": mc.name,
                "syllabus_text": analysis.get("syllabus_raw_text") or "Extracted from uploaded image",
                "topics": topics,
                "description": f"Save {len(topics)} syllabus topic(s) to {mc.name}",
            })
            typed_preview["syllabus"].append({"Course": mc.name, "Topics": len(topics)})

    # 6. ATTENDANCE
    if req_target == "attendance" or (analysis.get("attendance_records") and not proposed_new and not proposed_updates):
        for rec in analysis.get("attendance_records") or []:
            c_raw = rec.get("course_name")
            mc, amb = resolve_course_alias(c_raw, courses, db=db)
            if not mc:
                warnings.append(f"Course '{c_raw}' from attendance screenshot not found.")
                continue
            att = int(rec.get("attended", 0))
            held = int(rec.get("held", 0))
            if att < 0 or held < 0 or att > held:
                conflicts.append(f"{mc.name}: Invalid attendance counts ({att}/{held}).")
                continue
            upd = {
                "type": "update_attendance",
                "course_id": mc.id,
                "course_name": mc.name,
                "attended": att,
                "held": held,
                "description": f"Update {mc.name} attendance to {att}/{held}",
            }
            if rec.get("total_expected") is not None and int(rec["total_expected"]) >= held:
                upd["total_expected"] = int(rec["total_expected"])
            proposed_updates.append(upd)
            typed_preview["attendance"].append({"Course": mc.name, "Attended": att, "Held": held})

    if not proposed_new and not proposed_updates and not warnings and not conflicts:
        return reply_intro or "No actionable academic items matched your instruction in this image.", None, analysis

    proposal = {
        "intent": f"image_{req_target}",
        "summary": f"Extracted {len(proposed_new)} study task(s) and {len(proposed_updates)} academic update(s) from image for review.",
        "proposed_new": proposed_new,
        "proposed_moves": [],
        "proposed_updates": proposed_updates,
        "proposed_deletes": [],
        "conflicts": conflicts,
        "unscheduled_work": [],
        "shortfall_hours": 0.0,
        "missing_data_warnings": warnings,
        "feasible": len(conflicts) == 0,
        "estimated_completion_pct": 100.0,
        "typed_preview": typed_preview,
    }
    explanation = ai_service.explain_schedule_proposal(user_message or f"Extract {req_target} from image", proposal, context)
    full_reply = f"{reply_intro}\n\n{explanation}".strip() if reply_intro else explanation
    has_changes = bool(proposed_new or proposed_updates)
    return full_reply, proposal if has_changes else None, analysis

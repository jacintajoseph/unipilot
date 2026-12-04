import datetime
import json
from typing import List, Dict, Any, Optional, Tuple
import streamlit as st
import pandas as pd

from database.db import get_db_session
from database.repositories import (
    get_courses, get_tasks, get_task_by_id, create_task, update_task, delete_task,
    get_course_by_name, create_course, delete_course, update_course,
    backup_tasks_state, undo_last_reschedule, get_settings, update_settings, get_overdue_tasks,
    get_chat_history, add_chat_message, clear_chat_history,
    commit_schedule_proposal, get_fixed_commitments
)
from database.models import Course, DeletionHistory, Task, RescheduleLog
from core.ai_service import AIService
from core.course_aliases import get_course_aliases_summary
from core.intent_registry import ConversationSessionState, ConversationState
from core.planner_controller import handle_conversation_turn, process_image_command, process_planner_command
from core.attendance import (
    calculate_attendance_percentage,
    calculate_max_miss,
    calculate_must_attend,
    get_attendance_status
)
from core.scheduler import reschedule_overdue_tasks

def build_student_academic_context(db) -> Dict[str, Any]:
    """Compiles real-time, comprehensive academic context for the AI."""
    today = datetime.date.today()
    courses = get_courses(db)
    settings = get_settings(db)
    cutoff = float(settings.overall_attendance_cutoff or 85.0)

    courses_context = []
    upcoming_exams = []
    total_att = 0
    total_held = 0

    for c in courses:
        pct = calculate_attendance_percentage(c.attended_classes, c.held_classes)
        status, _ = get_attendance_status(pct, c.cutoff_pct or cutoff)
        safe_miss = calculate_max_miss(c.attended_classes, c.held_classes, c.total_classes_expected, c.cutoff_pct or cutoff)
        must_att = calculate_must_attend(c.attended_classes, c.held_classes, c.total_classes_expected, c.cutoff_pct or cutoff)

        total_att += c.attended_classes
        total_held += c.held_classes

        # Check syllabus availability
        syl_topics = []
        if c.syllabus_topics_json:
            try:
                raw_syl = json.loads(c.syllabus_topics_json)
                syl_topics = [
                    {
                        "unit": t.get("unit", "Unit 1"),
                        "topic": t.get("topic", "Topic"),
                        "hours": float(t.get("estimated_hours", 2.0))
                    }
                    for t in raw_syl
                ]
            except Exception:
                syl_topics = []

        c_info = {
            "course_id": c.id,
            "name": c.name,
            "credits": c.credits,
            "classes_held": c.held_classes,
            "classes_attended": c.attended_classes,
            "attendance_percentage": f"{pct:.1f}%",
            "attendance_status": status,
            "safe_absences_remaining": safe_miss,
            "classes_must_attend_if_below": must_att,
            "exam_date": c.exam_date.isoformat() if c.exam_date else None,
            "has_syllabus_uploaded": bool(syl_topics or c.syllabus_text),
            "syllabus_topics_count": len(syl_topics),
            "syllabus_topics": syl_topics,
            "syllabus_raw_preview": (c.syllabus_text[:250] if (not syl_topics and c.syllabus_text) else None)
        }
        courses_context.append(c_info)

        if c.exam_date and c.exam_date >= today:
            days_left = (c.exam_date - today).days
            upcoming_exams.append({
                "course": c.name,
                "exam_date": c.exam_date.isoformat(),
                "days_until_exam": days_left
            })

    upcoming_exams.sort(key=lambda x: x["exam_date"])

    # Scheduled calendar tasks: focus on active upcoming & overdue window (next 14 days)
    course_map = {c.id: c.name for c in courses}
    fourteen_days_later = today + datetime.timedelta(days=14)
    active_tasks = (
        db.query(Task)
        .filter(
            (Task.date <= fourteen_days_later) &
            ((Task.status == "todo") | (Task.date >= today - datetime.timedelta(days=2)))
        )
        .order_by(Task.date.asc())
        .limit(20)
        .all()
    )
    total_tasks_count = db.query(Task).count()

    tasks_context = [
        {
            "id": t.id,
            "course_name": course_map.get(t.course_id, "General"),
            "title": t.title,
            "date": t.date.isoformat(),
            "start_time": getattr(t, "start_time", None),
            "end_time": getattr(t, "end_time", None),
            "duration_hours": t.duration_hours,
            "completed_minutes": getattr(t, "completed_minutes", 0) or 0,
            "is_fixed": bool(getattr(t, "is_fixed", False)),
            "is_revision": bool(getattr(t, "is_revision", False)),
            "is_done": (t.status == "done"),
            "status": t.status
        }
        for t in active_tasks
    ]

    overall_att_pct = calculate_attendance_percentage(total_att, total_held)
    overall_status, _ = get_attendance_status(overall_att_pct, cutoff)

    try:
        excluded_courses = json.loads(getattr(settings, "excluded_courses_json", None) or "[]")
    except Exception:
        excluded_courses = []

    aliases_map = get_course_aliases_summary(courses, db=db)

    return {
        "today": today.isoformat(),
        "today_weekday": today.strftime("%A"),
        "course_aliases": aliases_map,
        "overall_attendance": {
            "percentage": f"{overall_att_pct:.1f}%",
            "status": overall_status,
            "cutoff_target": f"{cutoff:.0f}%"
        },
        "study_limits": {
            "weekday_limit_hours": settings.weekday_study_hours,
            "weekend_limit_hours": settings.weekend_study_hours
        },
        "settings": {
            "weekday_study_hours": settings.weekday_study_hours,
            "weekend_study_hours": settings.weekend_study_hours,
            "preferred_start_hour": getattr(settings, "preferred_start_hour", 9) or 9,
            "preferred_end_hour": getattr(settings, "preferred_end_hour", 21) or 21,
            "break_minutes": getattr(settings, "break_minutes", 15) or 15,
            "excluded_courses": excluded_courses,
        },
        "days_off": json.loads(settings.days_off_json or "[]"),
        "enrolled_courses": courses_context,
        "courses": courses_context,
        "upcoming_exams": upcoming_exams,
        "scheduled_tasks_count": total_tasks_count,
        "scheduled_calendar_tasks": tasks_context,
        "tasks": tasks_context,
        "next_14_days_tasks": tasks_context
    }

def safe_str(val: Any) -> str:
    """Safely converts any value to a trimmed string without raising AttributeError on None."""
    if val is None:
        return ""
    return str(val).strip()

def validate_action(action: Dict[str, Any], db) -> Tuple[bool, Optional[str]]:
    """Validates that a proposed action does not violate data invariants."""
    action_type = action.get("action_type")
    params = action.get("params") or {}
    courses = get_courses(db)
    course_map = {c.name.lower(): c for c in courses}

    if action_type == "shift_all_tasks":
        n = params.get("n_days", 1)
        if not isinstance(n, int) or n < -30 or n > 60:
            return False, "Shift days must be an integer between -30 and 60."
        return True, None

    elif action_type == "add_task":
        title = safe_str(params.get("title"))
        if not title:
            return False, "Task title cannot be empty."
        try:
            task_date = datetime.date.fromisoformat(safe_str(params.get("date")))
        except Exception:
            return False, f"Invalid date: {params.get('date')}."
        duration = float(params.get("duration_hours") or 1.0)
        if duration <= 0 or duration > 16:
            return False, "Duration must be between 0.5 and 16 hours."
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower()) if c_name else None
        if c and c.exam_date and task_date >= c.exam_date:
            return False, f"Cannot add task on/after exam date ({c.exam_date.isoformat()})."
        return True, None

    elif action_type == "delete_task":
        task_id = params.get("task_id")
        if task_id:
            try:
                task_id = int(task_id)
                if not get_task_by_id(db, task_id):
                    return False, f"Task #{task_id} not found."
                return True, None
            except (ValueError, TypeError):
                pass
        title = safe_str(params.get("title")).lower()
        if not title:
            return False, "Task ID or title must be specified to delete."
        return True, None

    elif action_type == "move_task":
        new_date_str = safe_str(params.get("new_date"))
        try:
            new_date = datetime.date.fromisoformat(new_date_str)
        except Exception:
            return False, f"Invalid new date: {new_date_str}."
        task_id = params.get("task_id")
        t = get_task_by_id(db, int(task_id)) if task_id else None
        if t and t.course and t.course.exam_date and new_date >= t.course.exam_date:
            return False, f"Cannot move '{t.title}' on/after exam date ({t.course.exam_date.isoformat()})."
        return True, None

    elif action_type == "set_exam_date":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        if not c:
            return False, f"Course '{c_name}' not found."
        try:
            datetime.date.fromisoformat(safe_str(params.get("exam_date")))
        except Exception:
            return False, f"Invalid exam date format: {params.get('exam_date')}."
        return True, None

    elif action_type == "update_attendance":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        if not c:
            return False, f"Course '{c_name}' not found."
        try:
            att = int(params.get("attended", 0))
            held = int(params.get("held", 0))
        except (ValueError, TypeError):
            return False, "Attendance counts must be integers."
        if att < 0 or held < 0 or att > held:
            return False, f"Attended ({att}) must be between 0 and held ({held})."
        return True, None

    elif action_type == "add_course":
        c_name = safe_str(params.get("course_name"))
        if not c_name:
            return False, "Course name cannot be empty."
        if c_name.lower() in course_map:
            return False, f"Course '{c_name}' already exists."
        return True, None

    elif action_type == "delete_course":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        if not c:
            return False, f"Course '{c_name}' not found."
        return True, None

    elif action_type == "save_syllabus":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        if not c:
            return False, f"Course '{c_name}' not found."
        topics = params.get("topics", [])
        if not topics or not isinstance(topics, list):
            return False, "Topics list cannot be empty."
        return True, None

    elif action_type in ("shift_all_tasks", "push_tasks_from_date", "mark_task_done", "set_day_off", "reschedule_overdue"):
        return True, None

    return True, None

def execute_action(action: Dict[str, Any], db) -> str:
    """Commits a single validated action to the SQLite database."""
    action_type = action.get("action_type")
    params = action.get("params") or {}
    today = datetime.date.today()
    courses = get_courses(db)
    course_map = {c.name.lower(): c for c in courses}

    if action_type == "add_task":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower()) if c_name else None
        title = safe_str(params.get("title")) or "Study Session"
        task_date = datetime.date.fromisoformat(safe_str(params.get("date")))
        duration = float(params.get("duration_hours") or 1.5)
        t = create_task(
            db=db,
            title=title,
            date=task_date,
            course_id=c.id if c else None,
            duration_hours=duration,
            source="ai"
        )
        return f"Added '{t.title}' on {task_date.strftime('%b %d')} ({duration:.1f}h)"

    elif action_type == "delete_task":
        task_id = params.get("task_id")
        if task_id:
            try:
                t = get_task_by_id(db, int(task_id))
                name = t.title if t else f"#{task_id}"
                delete_task(db, int(task_id))
                return f"Deleted task '{name}'"
            except (ValueError, TypeError):
                pass
        title = safe_str(params.get("title")).lower()
        if title:
            matched = db.query(Task).filter(Task.title.ilike(f"%{title}%")).first()
            if matched:
                name = matched.title
                delete_task(db, matched.id)
                return f"Deleted task '{name}'"
        return "Task not found."

    elif action_type == "move_task":
        new_d = datetime.date.fromisoformat(safe_str(params.get("new_date")))
        task_id = params.get("task_id")
        t = None
        if task_id:
            try:
                t = update_task(db, int(task_id), date=new_d)
            except (ValueError, TypeError):
                pass
        if not t:
            title = safe_str(params.get("title")).lower()
            if title:
                matched = db.query(Task).filter(Task.title.ilike(f"%{title}%")).first()
                if matched:
                    t = update_task(db, matched.id, date=new_d)
        return f"Moved '{t.title}' to {new_d.strftime('%b %d')}"if t else "Task moved."

    elif action_type == "set_exam_date":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        new_exam_d = datetime.date.fromisoformat(safe_str(params.get("exam_date")))
        update_course(db, c.id, exam_date=new_exam_d)
        return f"Set exam date for {c.name} to {new_exam_d.strftime('%b %d, %Y')}"

    elif action_type == "update_attendance":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        att = int(params.get("attended", c.attended_classes))
        held = int(params.get("held", c.held_classes))
        exp = params.get("total_expected")
        kwargs = {"attended_classes": att, "held_classes": held}
        if exp is not None:
            kwargs["total_classes_expected"] = int(exp)
        update_course(db, c.id, **kwargs)
        return f"Updated attendance for {c.name}: {att}/{held} classes"

    elif action_type == "add_course":
        c_name = safe_str(params.get("course_name"))
        creds = int(params.get("credits", 4))
        exp = params.get("total_classes_expected")
        exam_d = datetime.date.fromisoformat(safe_str(params.get("exam_date"))) if params.get("exam_date") else None
        c = create_course(db, name=c_name, credits=creds, total_classes_expected=int(exp) if exp else None, exam_date=exam_d)
        return f"Added course '{c.name}' ({c.credits} credits)"

    elif action_type == "delete_course":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        delete_course(db, c.id)
        return f"Deleted course '{c.name}'"

    elif action_type == "shift_all_tasks":
        n = int(params.get("n_days", 1))
        tasks = get_tasks(db, start_date=today, status="todo")
        for t in tasks:
            t.date += datetime.timedelta(days=n)
        db.commit()
        return f"Shifted {len(tasks)} upcoming tasks forward by {n} day(s)"

    elif action_type == "push_tasks_from_date":
        from_d = datetime.date.fromisoformat(params.get("from_date", today.isoformat()))
        p_days = int(params.get("push_days", 1))
        tasks = db.query(Task).filter(Task.date >= from_d, Task.status == "todo").all()
        for t in tasks:
            t.date += datetime.timedelta(days=p_days)
        db.commit()
        return f"Pushed {len(tasks)} tasks forward by {p_days} day(s)"

    elif action_type == "mark_task_done":
        task_id = params.get("task_id")
        t = None
        if task_id:
            t = update_task(db, task_id, status="done")
        else:
            title = safe_str(params.get("title")).lower()
            matched = db.query(Task).filter(Task.title.ilike(f"%{title}%")).first()
            if matched:
                t = update_task(db, matched.id, status="done")
        return f"Completed '{t.title}'"if t else "Task marked done."

    elif action_type == "reschedule_overdue":
        settings = get_settings(db)
        overdue = get_overdue_tasks(db, today)
        upcoming = get_tasks(db, start_date=today, status="todo")
        days_off = {datetime.date.fromisoformat(d) for d in json.loads(settings.days_off_json or "[]")}
        exam_map = {c.id: c.exam_date for c in courses if c.exam_date}
        changes, _ = reschedule_overdue_tasks(
            overdue_tasks=overdue,
            upcoming_tasks=upcoming,
            today=today,
            weekday_limit=settings.weekday_study_hours,
            weekend_limit=settings.weekend_study_hours,
            days_off=days_off,
            exam_dates_by_course=exam_map
        )
        for tid, _, new_d in changes:
            update_task(db, tid, date=new_d)
        return f"Rescheduled {len(changes)} overdue tasks starting from today"

    elif action_type == "set_day_off":
        off_date = datetime.date.fromisoformat(safe_str(params.get("date")))
        settings = get_settings(db)
        days_off = json.loads(settings.days_off_json or "[]")
        if off_date.isoformat() not in days_off:
            days_off.append(off_date.isoformat())
            update_settings(db, days_off_json=json.dumps(days_off))
        tasks_on_day = db.query(Task).filter(Task.date == off_date, Task.status == "todo").all()
        for t in tasks_on_day:
            t.date += datetime.timedelta(days=1)
        db.commit()
        return f"Marked {off_date.strftime('%b %d')} as day off and pushed tasks forward"

    elif action_type == "save_syllabus":
        c_name = safe_str(params.get("course_name"))
        c = course_map.get(c_name.lower())
        topics = params.get("topics", [])
        raw_text = params.get("syllabus_text", "")
        update_course(db, c.id, syllabus_text=raw_text, syllabus_topics_json=json.dumps(topics))
        return f"Saved syllabus with {len(topics)} topics to {c.name}"

    return "Action processed."

def render_ai_assistant():
    from database.repositories import get_profile
    from components.reusable_widgets import render_top_header

    ai_service = AIService()
    if "ai_conv_state" not in st.session_state:
        st.session_state["ai_conv_state"] = ConversationSessionState().to_dict()
    conv_state = ConversationSessionState.from_dict(st.session_state["ai_conv_state"])
    if conv_state.pending_proposal and not st.session_state.get("pending_schedule_proposal"):
        st.session_state["pending_schedule_proposal"] = conv_state.pending_proposal

    # Top Bar Controls: Undo, Clear Chat, State Indicator
    with get_db_session() as db:
        profile = get_profile(db)
        render_top_header(
            "AI ASSISTANT",
            "Your academic operating system co-pilot. Controls your calendar, courses, attendance, and study tasks.",
            profile=profile,
        )
        courses = get_courses(db)
        log_count = db.query(RescheduleLog).count() + db.query(DeletionHistory).filter(DeletionHistory.restored == False).count()  # noqa: E712
        with st.container(key="ai_top_pill_btns"):
            top_c1, top_c2, top_c3 = st.columns([3.5, 1.3, 1.2])

            with top_c1:
                if conv_state.state != ConversationState.IDLE:
                    st.caption(f"Assistant State: **{conv_state.state.value.replace('_', ' ')}**")

            with top_c2:
                if log_count > 0:
                    if st.button("Undo Last Change", use_container_width=True, help="Revert the most recent planner modifications"):
                        if undo_last_reschedule(db):
                            st.success("Successfully rolled back the last planner change.")
                            st.rerun()

            with top_c3:
                if st.button("Reset Chat", use_container_width=True, help="Clear AI Assistant conversation history"):
                    clear_chat_history(db)
                    st.session_state.pop("ai_messages", None)
                    st.session_state.pop("pending_ai_actions", None)
                    st.session_state.pop("pending_schedule_proposal", None)
                    st.session_state["ai_conv_state"] = ConversationSessionState().to_dict()
                    st.rerun()

        # Quick Syllabus Upload Expander for AI
        if courses:
            with st.expander("Course Syllabi & Knowledge Hub", expanded=False):
                st.caption("Attach a syllabus PDF or paste units/topics for each course. UniPilot AI accesses this live context to generate multi-day study tasks and meet deadlines.")

                # Show status badges for all enrolled courses
                cols = st.columns(min(len(courses), 4))
                for i, c in enumerate(courses):
                    col = cols[i % len(cols)]
                    with col:
                        if c.syllabus_topics_json:
                            t_cnt = len(json.loads(c.syllabus_topics_json or '[]'))
                            st.markdown(f"**{c.name}**\n\n<span style='background-color: #C8D9E6; color: #2F4156; padding: 2px 6px; border-radius: 4px; font-size: 12px; font-weight: 600;'> {t_cnt} topics</span>", unsafe_allow_html=True)
                        else:
                            st.markdown(f"**{c.name}**\n\n<span style='background-color: #FEF3C7; color: #B45309; padding: 2px 6px; border-radius: 4px; font-size: 12px;'> No syllabus</span>", unsafe_allow_html=True)

                st.markdown("<hr style='margin: 8px 0;'>", unsafe_allow_html=True)
                syl_col1, syl_col2 = st.columns([1, 2])
                with syl_col1:
                    syl_target_name = st.selectbox("Select Course to Upload / Update", options=[c.name for c in courses], key="chat_syl_course_sel")
                    target_c = next((c for c in courses if c.name == syl_target_name), None)
                with syl_col2:
                    chat_pdf = st.file_uploader(f"Upload PDF for {target_c.name if target_c else ''}", type=["pdf"], key="chat_syl_pdf")

                chat_txt = st.text_area(f"Or Paste Syllabus Outline / Topics for {target_c.name if target_c else ''}", height=90, placeholder="Unit 1: Fundamentals...\nUnit 2: Core Architecture...\nUnit 3: Advanced Optimization...", key="chat_syl_paste_txt")

                btn_h1, btn_h2 = st.columns([2, 1])
                with btn_h1:
                    if st.button("Extract & Save Syllabus for AI", type="primary", key="btn_chat_save_syl"):
                        raw_txt = ""
                        if chat_pdf:
                            from core.pdf_extractor import extract_text_from_pdf
                            raw_txt = extract_text_from_pdf(chat_pdf)
                        elif chat_txt.strip():
                            raw_txt = chat_txt.strip()

                        if not raw_txt:
                            st.error("Please upload a PDF or enter syllabus text.")
                        else:
                            with st.spinner(f"Extracting topics for {target_c.name} with AI..."):
                                extracted, _ = ai_service.extract_syllabus_topics(raw_txt, course_name=target_c.name)
                                update_course(db, target_c.id, syllabus_text=raw_txt, syllabus_topics_json=json.dumps(extracted))
                                st.success(f"Saved {len(extracted)} syllabus topics to {target_c.name}!")

                                unit_counts = {}
                                for top in extracted:
                                    u = top.get("unit", "Unit 1")
                                    unit_counts[u] = unit_counts.get(u, 0) + 1

                                breakdown_lines = [f"- **{u}**: {cnt} topic{'s' if cnt > 1 else ''}"for u, cnt in unit_counts.items()]
                                breakdown_str = "\n".join(breakdown_lines[:8])

                                syl_msg_text = (
                                    f"**Successfully parsed and saved the syllabus for {target_c.name}!**\n\n"
                                    f"Extracted **{len(extracted)} topics across {len(unit_counts)} units**:\n"
                                    f"{breakdown_str}\n\n"
                                    f"You can now ask me to schedule these units and topics, e.g.:\n"
                                    f"*'Create study tasks for {target_c.name} based on its syllabus to complete by Dec 8th with 2 hours/day'*!"
                                )
                                add_chat_message(db, role="assistant", content=syl_msg_text)
                                if "ai_messages"in st.session_state:
                                    st.session_state["ai_messages"].append({
                                        "role": "assistant",
                                        "content": syl_msg_text,
                                        "actions": []
                                    })
                                st.rerun()
                with btn_h2:
                    if target_c and target_c.syllabus_topics_json:
                        if st.button("Clear Syllabus", key="btn_chat_clr_syl"):
                            update_course(db, target_c.id, syllabus_text=None, syllabus_topics_json=None)
                            st.info(f"Cleared syllabus for {target_c.name}")
                            st.rerun()

                if target_c and target_c.syllabus_topics_json:
                    try:
                        curr_topics = json.loads(target_c.syllabus_topics_json)
                        unit_groups = {}
                        for t in curr_topics:
                            u = t.get("unit", "Unit 1")
                            unit_groups.setdefault(u, []).append(t)

                        st.markdown(f"**Current Saved Syllabus for {target_c.name} ({len(unit_groups)} Units, {len(curr_topics)} Topics):**")
                        for u_name, u_top_list in unit_groups.items():
                            with st.expander(f" {u_name} ({len(u_top_list)} topics)", expanded=False):
                                for top in u_top_list:
                                    st.markdown(f"- **{top.get('topic')}** *({top.get('estimated_hours', 2.0)}h - {top.get('difficulty', 'medium')})*")
                    except Exception:
                        pass

    # Initialize persistent chat history from SQLite database
    if "ai_messages"not in st.session_state:
        with get_db_session() as db:
            saved_messages = get_chat_history(db, limit=60)
            if saved_messages:
                st.session_state["ai_messages"] = [
                    {
                        "role": m.role,
                        "content": m.content,
                        "actions": json.loads(m.actions_json) if m.actions_json else []
                    }
                    for m in saved_messages
                ]
            else:
                initial_welcome = (
                    "**Hello! I'm your AI Assistant.**\n\n"
                    "I have live context of all your **enrolled courses, attendance, calendar tasks, and exam dates**.\n\n"
                    "**What you can command me to do:**\n"
                    "- **Schedule tasks:** *'Schedule 4 hours a day until Dec 8th across all courses except CPCG'*\n"
                    "- **Set exam dates:** *'Set my OS exam date to Dec 15th'*\n"
                    "- **Attendance updates:** *'Log 3 classes attended in Python'*\n"
                    "- **Rescheduling:** *'I was sick today, shift all my study tasks forward by 1 day'*\n"
                    "- **Concepts & Exam prep:** *'Explain Dynamic Programming with a Python example'*"
                )
                st.session_state["ai_messages"] = [
                    {
                        "role": "assistant",
                        "content": initial_welcome,
                        "actions": []
                    }
                ]
                add_chat_message(db, role="assistant", content=initial_welcome)

    # Show notification message if any action was recently committed
    if st.session_state.get("last_action_applied_msg"):
        st.success(f" {st.session_state['last_action_applied_msg']}")
        del st.session_state["last_action_applied_msg"]

    # Display Chat Conversation
    for idx_m, msg in enumerate(st.session_state["ai_messages"]):
        is_bot = (msg["role"] == "assistant")
        b_key = f"ai_bubble_bot_{idx_m}" if is_bot else f"ai_bubble_user_{idx_m}"
        with st.container(key=b_key):
            if is_bot:
                st.markdown(
                    "<div style='display:flex; align-items:center; gap:9px; margin-bottom:6px;'>"
                    "  <div style='width:28px; height:28px; border-radius:50%; background:#B8CDE2; border:1.5px solid #243447; display:flex; align-items:center; justify-content:center;'>"
                    "    <svg width='15' height='15' viewBox='0 0 24 24' fill='none' stroke='#111827' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M12 3l1.9 5.9L20 11l-6.1 2.1L12 19l-1.9-5.9L4 11l6.1-2.1z'/></svg>"
                    "  </div>"
                    "  <span style='font-size:12px; font-weight:700; color:#B8CDE2 !important; letter-spacing:0.4px; text-transform:uppercase;'>AI Assistant &middot; UniPilot</span>"
                    "</div>",
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    "<div style='font-size:11px; font-weight:700; color:#243447 !important; text-transform:uppercase; letter-spacing:0.4px; margin-bottom:4px;'>You</div>",
                    unsafe_allow_html=True,
                )
            if msg.get("image_bytes"):
                st.image(msg["image_bytes"], width=260)
            st.markdown(msg["content"])

    # Render Active Pending Schedule Proposal Box (STEP 2: Preview, Edit, Approve, Reject)
    if st.session_state.get("pending_schedule_proposal"):
        proposal = st.session_state["pending_schedule_proposal"]
        st.markdown("---")
        with st.container():
            st.markdown(f"### Proposed Schedule Review: {proposal.get('intent', 'study_plan').replace('_', ' ').title()}")
            st.caption("Nothing has been saved to SQLite yet. Review or edit the proposed changes below, then Approve & Save or Reject.")

            if proposal.get("summary"):
                st.info(proposal["summary"])

            proposed_new = proposal.get("proposed_new", [])
            proposed_moves = proposal.get("proposed_moves", [])
            proposed_updates = proposal.get("proposed_updates", [])
            proposed_deletes = proposal.get("proposed_deletes", [])
            total_hours = sum(float(s.get("duration_hours", 0.0) or 0.0) for s in proposed_new)
            shortfall = float(proposal.get("shortfall_hours", 0.0) or 0.0)
            est_pct = float(proposal.get("estimated_completion_pct", 100.0) or 0.0)

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("New Sessions", len(proposed_new))
            m2.metric("Moved / Updated", len(proposed_moves) + len(proposed_updates) + len(proposed_deletes))
            m3.metric("Scheduled Hours", f"{total_hours:.1f}h")
            m4.metric("Shortfall Hours", f"{shortfall:.1f}h")

            st.progress(min(max(est_pct / 100.0, 0.0), 1.0), text=f"Estimated Plan Coverage / Completion: {est_pct:.1f}%")

            for w in proposal.get("missing_data_warnings", []):
                st.warning(w)
            for c_err in proposal.get("conflicts", []):
                st.error(c_err)
            if shortfall > 0:
                unsched = proposal.get("unscheduled_work", [])
                st.warning(
                    f"Shortfall Detected: {shortfall:.1f}h across {len(unsched)} item(s) could not fit in the requested horizon."
                )
                if unsched:
                    with st.expander(f"Unscheduled Topics / Sessions ({len(unsched)})", expanded=False):
                        st.dataframe(pd.DataFrame(unsched), use_container_width=True, hide_index=True)

            typed_preview = proposal.get("typed_preview") or {}
            non_empty_types = [(k, v) for k, v in typed_preview.items() if v]
            if non_empty_types:
                st.markdown("**Extracted Items Separated by Type**")
                tab_labels = [f"{k.replace('_', ' ').title()} ({len(v)})" for k, v in non_empty_types]
                tabs = st.tabs(tab_labels)
                for tab_obj, (_, rows) in zip(tabs, non_empty_types):
                    with tab_obj:
                        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            # Editable New Sessions Preview
            edited_new_sessions = list(proposed_new)
            if proposed_new:
                st.markdown("**New Study Sessions (Editable Before Approval)**")
                df_new = pd.DataFrame([
                    {
                        "Course": s.get("course_name", "General"),
                        "Title": s.get("title", ""),
                        "Date": s.get("date", ""),
                        "Start": s.get("start_time") or "",
                        "End": s.get("end_time") or "",
                        "Hours": float(s.get("duration_hours", 1.0)),
                        "Priority": float(s.get("priority_score", 0.0)),
                        "Revision": bool(s.get("is_revision", False)),
                    }
                    for s in proposed_new
                ])
                edited_df = st.data_editor(
                    df_new,
                    use_container_width=True,
                    hide_index=True,
                    disabled=["Course", "Priority", "Revision"],
                    key="proposal_new_sessions_editor",
                )
                edited_new_sessions = []
                for idx, row in edited_df.iterrows():
                    orig = dict(proposed_new[idx])
                    orig["title"] = str(row["Title"]).strip() or orig["title"]
                    orig["date"] = str(row["Date"]).strip() or orig["date"]
                    start_val = str(row["Start"] or "").strip()
                    end_val = str(row["End"] or "").strip()
                    orig["start_time"] = start_val or None
                    orig["end_time"] = end_val or None
                    try:
                        orig["duration_hours"] = max(0.25, float(row["Hours"]))
                    except (TypeError, ValueError):
                        pass
                    edited_new_sessions.append(orig)

            # Moved Sessions Preview
            if proposed_moves:
                st.markdown("**Moved Sessions**")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Title": m.get("title"),
                            "From Date": m.get("old_date"),
                            "To Date": m.get("new_date"),
                            "New Slot": f"{m.get('new_start_time', '')}-{m.get('new_end_time', '')}".strip("-"),
                            "Hours": m.get("new_duration_hours"),
                        }
                        for m in proposed_moves
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )

            # Updates / Deletions Summaries
            for ut in proposed_updates:
                st.markdown(f"- {ut.get('description', ut.get('type', 'Update'))}")
            if proposed_deletes:
                counts_by_type = proposal.get("counts_by_type") or {}
                if counts_by_type:
                    c_bits = []
                    if counts_by_type.get("study_tasks"):
                        c_bits.append(f"{counts_by_type['study_tasks']} study task(s)")
                    if counts_by_type.get("study_sessions"):
                        c_bits.append(f"{counts_by_type['study_sessions']} study session(s)")
                    if counts_by_type.get("fixed_classes"):
                        c_bits.append(f"{counts_by_type['fixed_classes']} fixed class/event(s)")
                    if counts_by_type.get("examinations"):
                        c_bits.append(f"{counts_by_type['examinations']} examination(s)")
                    if counts_by_type.get("assignment_deadlines"):
                        c_bits.append(f"{counts_by_type['assignment_deadlines']} assignment deadline(s)")
                    if c_bits:
                        st.markdown(f"**Deletion Breakdown (Total {len(proposed_deletes)}):** " + ", ".join(c_bits))
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Type": dl.get("subtype") or dl.get("item_type", "study_session"),
                            "Table": dl.get("source_table", "tasks"),
                            "ID": dl.get("record_id", dl.get("task_id")),
                            "Title": dl.get("title", ""),
                            "Date": dl.get("date", ""),
                        }
                        for dl in proposed_deletes
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )

            edited_proposal = dict(proposal)
            edited_proposal["proposed_new"] = edited_new_sessions

            has_mutable_changes = bool(
                edited_new_sessions
                or proposed_moves
                or proposed_updates
                or proposed_deletes
            )

            btn_c1, btn_c2, _ = st.columns([2, 1.5, 3])
            with btn_c1:
                approve_btn = st.button(
                    "Approve & Save",
                    type="primary",
                    disabled=not has_mutable_changes,
                    use_container_width=True,
                    key="btn_approve_proposal",
                )
            with btn_c2:
                reject_btn = st.button("Reject", use_container_width=True, key="btn_reject_proposal")

            if approve_btn and has_mutable_changes:
                with get_db_session() as db:
                    success, summaries, err_msg = commit_schedule_proposal(db, edited_proposal)
                    if success:
                        st.session_state["pending_schedule_proposal"] = None
                        conv_state.state = ConversationState.COMPLETED
                        conv_state.reset_to_idle()
                        st.session_state["ai_conv_state"] = conv_state.to_dict()
                        st.session_state["last_action_applied_msg"] = f"Saved {len(summaries)} change(s) to SQLite."
                        confirm_reply = (
                            f"**Saved {len(summaries)} change(s) to your SQLite database:**\n\n"
                            + "\n".join(f"- {s}" for s in summaries[:10])
                        )
                        if len(summaries) > 10:
                            confirm_reply += f"\n- ... and {len(summaries) - 10} more changes."
                        add_chat_message(db, role="assistant", content=confirm_reply)
                        st.session_state["ai_messages"].append({
                            "role": "assistant",
                            "content": confirm_reply,
                            "actions": [],
                        })
                        st.rerun()
                    else:
                        conv_state.state = ConversationState.FAILED
                        conv_state.reset_to_idle()
                        st.session_state["ai_conv_state"] = conv_state.to_dict()
                        st.error(f"Database commit failed (0 changes saved): {err_msg}")

            if reject_btn:
                with get_db_session() as db:
                    st.session_state["pending_schedule_proposal"] = None
                    conv_state.state = ConversationState.CANCELLED
                    conv_state.reset_to_idle()
                    st.session_state["ai_conv_state"] = conv_state.to_dict()
                    discard_msg = "Operation cancelled. Proposed changes were rejected and 0 database records were modified."
                    add_chat_message(db, role="assistant", content=discard_msg)
                    st.session_state["ai_messages"].append({
                        "role": "assistant",
                        "content": discard_msg,
                        "actions": [],
                    })
                    st.rerun()

    # Chat Input Box (Supports Text + Image Upload)
    chat_submission = st.chat_input(
        "Command your academic OS or attach an image (syllabus, timetable, attendance, question)...",
        accept_file=True,
        file_type=["png", "jpg", "jpeg", "webp"],
    )
    if chat_submission:
        uploaded_files = list(getattr(chat_submission, "files", []) or [])
        user_query = (getattr(chat_submission, "text", None) if hasattr(chat_submission, "text") else str(chat_submission) or "").strip()

        if uploaded_files:
            img_file = uploaded_files[0]
            img_bytes = img_file.getvalue()
            mime_type = getattr(img_file, "type", None) or "image/png"
            img_name = getattr(img_file, "name", "uploaded_image.png")
            display_text = user_query or f"Analyze uploaded image: {img_name}"
            db_user_content = f"[Uploaded Image: {img_name}] {user_query}".strip()

            st.session_state["ai_messages"].append({
                "role": "user",
                "content": display_text,
                "image_bytes": img_bytes,
                "actions": [],
            })
            history_payload = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state["ai_messages"]
            ]

            with st.spinner("Analyzing uploaded image and validating extracted academic data..."):
                with get_db_session() as db:
                    add_chat_message(db, role="user", content=db_user_content)
                    context = build_student_academic_context(db)
                    reply_text, proposal, _ = process_image_command(
                        db=db,
                        ai_service=ai_service,
                        image_bytes=img_bytes,
                        mime_type=mime_type,
                        user_message=user_query,
                        context=context,
                        history=history_payload,
                    )
                    add_chat_message(db, role="assistant", content=reply_text)

            st.session_state["ai_messages"].append({
                "role": "assistant",
                "content": reply_text,
                "actions": [],
            })
            if proposal:
                conv_state.state = ConversationState.AWAITING_CONFIRMATION
                conv_state.pending_proposal = proposal
                conv_state.pending_intent = proposal.get("intent")
                st.session_state["pending_schedule_proposal"] = proposal
            else:
                conv_state.reset_to_idle()
                st.session_state.pop("pending_schedule_proposal", None)
            st.session_state["ai_conv_state"] = conv_state.to_dict()
            st.rerun()

        elif user_query:
            st.session_state["ai_messages"].append({"role": "user", "content": user_query, "actions": []})
            history_payload = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state["ai_messages"]
            ]

            # Sync edited proposal back into state machine before turn check if confirming
            if st.session_state.get("pending_schedule_proposal") and conv_state.state == ConversationState.AWAITING_CONFIRMATION:
                conv_state.pending_proposal = st.session_state["pending_schedule_proposal"]

            with st.spinner("Processing command through UniPilot state machine & deterministic engine..."):
                with get_db_session() as db:
                    add_chat_message(db, role="user", content=user_query)
                    context = build_student_academic_context(db)
                    reply_text, proposal, conv_state = handle_conversation_turn(
                        db=db,
                        ai_service=ai_service,
                        session_state=conv_state,
                        history=history_payload,
                        user_message=user_query,
                        context=context,
                    )
                    add_chat_message(db, role="assistant", content=reply_text)

            st.session_state["ai_messages"].append({
                "role": "assistant",
                "content": reply_text,
                "actions": [],
            })
            if proposal:
                st.session_state["pending_schedule_proposal"] = proposal
            else:
                st.session_state.pop("pending_schedule_proposal", None)
            st.session_state["ai_conv_state"] = conv_state.to_dict()
            st.rerun()

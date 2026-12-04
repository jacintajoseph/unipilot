import html
import streamlit as st
import datetime
import json
import pandas as pd
from typing import Dict, Any, List
from streamlit_calendar import calendar
from database.db import get_db_session
from database.repositories import (
    get_courses, get_tasks, create_task, update_task, delete_task, get_settings,
    get_overdue_tasks, backup_tasks_state, undo_last_reschedule, create_note,
    get_fixed_commitments, create_fixed_commitment, delete_fixed_commitment,
    get_profile
)
from database.models import DeletionHistory, RescheduleLog
from core.scheduler import reschedule_overdue_tasks, shift_all_tasks_by_days
from core.scheduling_engine import AdaptiveScheduler
from core.ai_service import AIService
from core.timezone_utils import format_ist, ist_today

_CALENDAR_PILL_PALETTE = [
    "#5B50C6",  # Indigo (e.g. Course 1)
    "#2B8AC6",  # Cerulean Blue
    "#2EA473",  # Sage Emerald
    "#DE9A2E",  # Warm Amber
    "#2F6E7E",  # Deep Teal
    "#D44E82",  # Rose Berry
    "#4A6FA5",  # Steel Blue
    "#6B5B95",  # Soft Plum
]


def render_planner():
    today = ist_today()

    with get_db_session() as db:
        profile = get_profile(db)
        student_name = profile.name.strip() if (profile and profile.name) else "Student"
        prog_label = profile.programme.strip() if (profile and getattr(profile, "programme", None)) else "student"
        initial_char = html.escape(student_name[0].upper()) if student_name else "S"

        st.markdown(
            f"<div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;'>"
            f"  <div>"
            f"    <div style='font-size:26px; font-weight:800; color:#243447; letter-spacing:-0.5px; line-height:1.1;'>STUDY PLANNER & CALENDAR</div>"
            f"    <div style='font-size:13px; color:#526B84; margin-top:3px; font-weight:500;'>Drag and drop tasks between days to rebalance your workload. Exam dates are fixed.</div>"
            f"  </div>"
            f"  <div style='display:flex; align-items:center; gap:10px;'>"
            f"    <div style='text-align:right; line-height:1.2;'>"
            f"      <div style='font-size:13px; font-weight:700; color:#243447;'>{html.escape(student_name)}</div>"
            f"      <div style='font-size:11.5px; color:#526B84;'>{html.escape(prog_label)}</div>"
            f"    </div>"
            f"    <div style='width:38px; height:38px; border-radius:50%; background:#2B3E54; color:#FFFFFF; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:15px;'>{initial_char}</div>"
            f"  </div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        courses = get_courses(db)
        settings = get_settings(db)
        tasks = get_tasks(db)
        overdue_tasks = get_overdue_tasks(db, today)
        latest_del = (
            db.query(DeletionHistory)
            .filter(DeletionHistory.restored == False)  # noqa: E712
            .order_by(DeletionHistory.id.desc())
            .first()
        )
        latest_log = db.query(RescheduleLog).order_by(RescheduleLog.id.desc()).first()
        has_undo = bool(latest_del or latest_log)

        # ----------------- 1. UNDO LAST CHANGE NOTIFICATION -----------------
        if has_undo:
            if latest_del and (not latest_log or latest_del.created_at >= latest_log.timestamp):
                desc = f"Multi-table deletion snapshot ({format_ist(latest_del.created_at, fmt='%I:%M %p IST')})"
            else:
                desc = f"{latest_log.description if latest_log else 'Last reschedule'} ({format_ist(latest_log.timestamp, fmt='%I:%M %p IST') if latest_log else ''})"
            with st.container(key="planner_history_pill"):
                u_col1, u_col2 = st.columns([4.2, 1.1])
                with u_col1:
                    st.markdown(
                        f"<div style='padding-top:6px; font-size:13.5px; font-weight:600; color:#243447;'>"
                        f"History available: {html.escape(desc)}</div>",
                        unsafe_allow_html=True,
                    )
                with u_col2:
                    if st.button("Undo Change", key="btn_undo_resched", use_container_width=True):
                        if undo_last_reschedule(db):
                            st.toast("Restored previous planner records across all affected tables!")
                            st.rerun()

        # ----------------- 2. OVERDUE RESCHEDULE BANNER -----------------
        if overdue_tasks and not st.session_state.get("dismiss_overdue_banner", False):
            st.warning(f"**You have {len(overdue_tasks)} overdue tasks.** Would you like to reschedule them?")
            
            b_c1, b_c2, b_c3, b_c4 = st.columns([2, 2, 2, 1])
            with b_c1:
                if st.button("Shift Everything Forward", key="btn_shift_forward", type="primary", use_container_width=True):
                    # Backup state
                    backup_tasks_state(db, f"Auto-rescheduled {len(overdue_tasks)} overdue tasks")

                    # Parse days off
                    days_off_raw = json.loads(settings.days_off_json or "[]")
                    days_off_set = {datetime.date.fromisoformat(d) for d in days_off_raw}

                    # Exam dates map
                    exam_dates = {c.id: c.exam_date for c in courses if c.exam_date}

                    upcoming = [t for t in tasks if t.date >= today]
                    changes, warnings = reschedule_overdue_tasks(
                        overdue_tasks=overdue_tasks,
                        upcoming_tasks=upcoming,
                        today=today,
                        weekday_limit=float(settings.weekday_study_hours),
                        weekend_limit=float(settings.weekend_study_hours),
                        days_off=days_off_set,
                        exam_dates_by_course=exam_dates
                    )

                    for t_id, old_d, new_d in changes:
                        if old_d != new_d:
                            update_task(db, task_id=t_id, date=new_d)

                    if warnings:
                        for w in warnings:
                            st.warning(w)

                    st.toast(f"Rescheduled {len(changes)} tasks starting from today!")
                    st.rerun()

            with b_c2:
                with st.popover("Shift All by N Days", use_container_width=True):
                    n_days = st.number_input("Days to shift forward:", min_value=1, max_value=30, value=1, step=1)
                    if st.button(f"Confirm Shift by {n_days} Days", type="primary"):
                        backup_tasks_state(db, f"Shifted all tasks by {n_days} days")
                        pending_tasks = [t for t in tasks if t.status == "todo"]
                        updates = shift_all_tasks_by_days(pending_tasks, n_days)
                        for t_id, new_d in updates:
                            update_task(db, task_id=t_id, date=new_d)
                        st.toast(f"Shifted all tasks forward by {n_days} days!")
                        st.rerun()

            with b_c3:
                show_manual_picker = st.checkbox("Pick Manually", key="cb_manual_pick")
            with b_c4:
                if st.button("Ignore", key="btn_ignore_overdue", use_container_width=True):
                    st.session_state["dismiss_overdue_banner"] = True
                    st.rerun()

            if st.session_state.get("cb_manual_pick", False):
                st.markdown("##### Manual Overdue Tasks Rescheduler:")
                for ot in overdue_tasks:
                    m_col1, m_col2, m_col3 = st.columns([4, 2, 1])
                    with m_col1:
                        st.write(f"• **{ot.title}** (was due {ot.date.strftime('%b %d')})")
                    with m_col2:
                        new_pick_d = st.date_input("New Date", value=today, key=f"manual_pick_d_{ot.id}")
                    with m_col3:
                        if st.button("Move", key=f"btn_move_manual_{ot.id}"):
                            update_task(db, task_id=ot.id, date=new_pick_d)
                            st.toast(f"Moved to {new_pick_d.strftime('%b %d')}")
                            st.rerun()

        # ----------------- 3. DAILY LOAD WARNINGS -----------------
        daily_hours: Dict[datetime.date, float] = {}
        for t in tasks:
            if t.status != "skipped":
                daily_hours[t.date] = daily_hours.get(t.date, 0.0) + float(t.duration_hours or 1.0)

        overloaded_days = []
        for d, hrs in sorted(daily_hours.items()):
            limit = settings.weekend_study_hours if d.weekday() >= 5 else settings.weekday_study_hours
            if hrs > limit and d >= today:
                overloaded_days.append((d, hrs, limit))

        if overloaded_days:
            overload_msg = " • ".join([f"**{d.strftime('%a, %b %d')}**: {hrs:.1f}h (limit {limit:.1f}h)"for d, hrs, limit in overloaded_days[:3]])
            st.warning(f"**Daily Workload Exceeded:** {overload_msg}")

        # ----------------- 4. ASSEMBLE CALENDAR EVENTS -----------------
        calendar_events: List[Dict[str, Any]] = []

        # Add Tasks (with vibrant pill colors per course)
        course_pill_map = {
            c.id: _CALENDAR_PILL_PALETTE[idx % len(_CALENDAR_PILL_PALETTE)]
            for idx, c in enumerate(sorted(courses, key=lambda x: x.id))
        }
        for t in tasks:
            course_name = t.course.name if t.course else "General"
            course_color = course_pill_map.get(t.course_id, "#2B3E54")
            is_done = (t.status == "done")
            is_overdue = (t.date < today and t.status == "todo")
            is_fixed = bool(getattr(t, "is_fixed", False))
            is_revision = bool(getattr(t, "is_revision", False))
            comp_min = int(getattr(t, "completed_minutes", 0) or 0)
            s_time = getattr(t, "start_time", None)
            e_time = getattr(t, "end_time", None)

            event_color = "#DC2626" if is_overdue else ("#8CA4B8" if is_done else course_color)
            prefix = "[REV] " if is_revision else ("[FIXED] " if is_fixed else "")
            time_tag = f" {s_time}-{e_time}" if (s_time and e_time) else ""
            start_iso = f"{t.date.isoformat()}T{s_time}:00" if (s_time and e_time) else t.date.isoformat()
            ev_dict: Dict[str, Any] = {
                "id": f"task_{t.id}",
                "title": f"{prefix}{t.title} ({t.duration_hours:.1f}h)",
                "start": start_iso,
                "allDay": not (s_time and e_time),
                "color": event_color,
                "textColor": "#FFFFFF",
                "editable": not is_fixed,
                "extendedProps": {
                    "type": "task",
                    "task_id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "duration": t.duration_hours,
                    "completed_minutes": comp_min,
                    "start_time": s_time,
                    "end_time": e_time,
                    "time_slot": time_tag.strip() or "All Day",
                    "is_fixed": is_fixed,
                    "is_revision": is_revision,
                    "course_name": course_name,
                    "course_id": t.course_id
                }
            }
            if s_time and e_time:
                ev_dict["end"] = f"{t.date.isoformat()}T{e_time}:00"
            calendar_events.append(ev_dict)

        # Add Fixed Commitments & Assignment Deadlines (Fixed / Non-draggable)
        fixed_commitments = get_fixed_commitments(db)
        course_by_id = {c.id: c.name for c in courses}
        for fc in fixed_commitments:
            fc_cname = course_by_id.get(fc.course_id, "Commitment") if fc.course_id else "Personal"
            is_assignment = (str(fc.commitment_type or "").lower() == "assignment")
            fc_dates: List[datetime.date] = []
            if fc.date:
                fc_dates.append(fc.date)
            elif fc.is_recurring and fc.weekday is not None:
                for offset in range(-7, 35):
                    cand = today + datetime.timedelta(days=offset)
                    if cand.weekday() == fc.weekday:
                        fc_dates.append(cand)
            for fc_d in fc_dates:
                has_range = bool(fc.start_time and fc.end_time and fc.start_time != fc.end_time)
                fc_start = f"{fc_d.isoformat()}T{fc.start_time}:00" if has_range else fc_d.isoformat()
                if is_assignment:
                    due_time_lbl = f" ({fc.start_time})" if fc.start_time else ""
                    pill_title = f"[DUE] {fc.title}{due_time_lbl}"
                    pill_color = "#DC2626" if fc_d < today else "#D97706"
                    slot_lbl = f"Due {fc.start_time}" if fc.start_time else "All Day"
                else:
                    pill_title = f"[{fc.commitment_type.upper()}] {fc.title}"
                    pill_color = "#475569"
                    slot_lbl = f"{fc.start_time}-{fc.end_time}" if has_range else "All Day"
                fc_ev: Dict[str, Any] = {
                    "id": f"fixed_{fc.id}_{fc_d.isoformat()}",
                    "title": pill_title,
                    "start": fc_start,
                    "allDay": not has_range,
                    "color": pill_color,
                    "textColor": "#FFFFFF",
                    "editable": False,
                    "extendedProps": {
                        "type": "fixed_commitment",
                        "commitment_id": fc.id,
                        "title": fc.title,
                        "commitment_type": fc.commitment_type,
                        "course_name": fc_cname,
                        "time_slot": slot_lbl,
                    }
                }
                if has_range:
                    fc_ev["end"] = f"{fc_d.isoformat()}T{fc.end_time}:00"
                calendar_events.append(fc_ev)

        # Add Exam Dates (Fixed / Non-draggable)
        for c in courses:
            if c.exam_date:
                calendar_events.append({
                    "id": f"exam_{c.id}",
                    "title": f"EXAM – {c.name}",
                    "start": c.exam_date.isoformat(),
                    "allDay": True,
                    "color": "#DC2626",
                    "textColor": "#FFFFFF",
                    "editable": False,  # Non-draggable
                    "extendedProps": {
                        "type": "exam",
                        "course_id": c.id,
                        "course_name": c.name
                    }
                })

        # FullCalendar Options
        calendar_options = {
            "headerToolbar": {
                "left": "prev,next today",
                "center": "title",
                "right": "dayGridMonth,timeGridWeek,listMonth"
            },
            "initialView": "dayGridMonth",
            "editable": True,
            "selectable": True,
            "navLinks": True,
            "eventDisplay": "block",
            "eventTimeFormat": {"hour": "numeric", "minute": "2-digit", "meridiem": "short"},
            "height": 620
        }

        custom_css = """
        .fc {
            font-family: 'Plus Jakarta Sans', 'Inter', sans-serif !important;
            background: transparent !important;
        }
        .fc .fc-toolbar {
            margin-bottom: 14px !important;
        }
        .fc .fc-toolbar-title {
            font-size: 20px !important;
            font-weight: 800 !important;
            color: #243447 !important;
            letter-spacing: -0.3px !important;
        }
        .fc .fc-button-primary {
            background-color: #2B3E54 !important;
            border-color: #2B3E54 !important;
            color: #FFFFFF !important;
            border-radius: 9px !important;
            font-weight: 600 !important;
            font-size: 12.5px !important;
            padding: 5px 12px !important;
            text-transform: lowercase !important;
            box-shadow: none !important;
        }
        .fc .fc-button-primary:hover,
        .fc .fc-button-primary:not(:disabled):active,
        .fc .fc-button-primary.fc-button-active {
            background-color: #1A2838 !important;
            border-color: #1A2838 !important;
            color: #FFFFFF !important;
        }
        .fc .fc-button-primary:disabled {
            background-color: #6B7E91 !important;
            border-color: #6B7E91 !important;
            opacity: 0.75 !important;
        }
        .fc-theme-standard .fc-scrollgrid {
            border: 1.5px solid #2B3E54 !important;
            border-radius: 14px !important;
            overflow: hidden !important;
            background: #FAF9F6 !important;
        }
        .fc-theme-standard td, .fc-theme-standard th {
            border-color: #C9D3DC !important;
        }
        .fc .fc-col-header-cell {
            background: #EFEFEB !important;
            padding: 7px 0 !important;
            border-bottom: 1.5px solid #2B3E54 !important;
        }
        .fc .fc-col-header-cell-cushion {
            color: #243447 !important;
            font-weight: 700 !important;
            font-size: 12.5px !important;
            text-decoration: none !important;
        }
        .fc .fc-daygrid-day-number {
            font-size: 12.5px !important;
            font-weight: 700 !important;
            color: #243447 !important;
            padding: 5px 7px !important;
            text-decoration: none !important;
        }
        .fc .fc-day-other .fc-daygrid-day-number {
            color: #9AA7B4 !important;
            font-weight: 500 !important;
        }
        .fc .fc-day-today {
            background-color: rgba(184, 205, 226, 0.22) !important;
        }
        .fc .fc-day-today .fc-daygrid-day-number {
            background: #B8CDE2 !important;
            border: 1.5px solid #243447 !important;
            color: #243447 !important;
            border-radius: 999px !important;
            min-width: 24px !important;
            height: 24px !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 3px 4px 2px 0 !important;
            padding: 0 6px !important;
        }
        .fc-event {
            border-radius: 999px !important;
            padding: 2px 8px !important;
            font-size: 11px !important;
            font-weight: 600 !important;
            border: none !important;
            margin: 1.5px 3px !important;
            box-shadow: 0 1px 2px rgba(36, 52, 71, 0.12) !important;
            cursor: pointer !important;
        }
        """

        # ----------------- 5. RENDER FULLCALENDAR -----------------
        cal_state = calendar(
            events=calendar_events,
            options=calendar_options,
            callbacks=["eventClick", "eventChange"],
            custom_css=custom_css,
            key="unipilot_fullcalendar"
        )

        # ----------------- 6. HANDLE DRAG-AND-DROP & CLICKS -----------------
        if cal_state:
            event_drop = cal_state.get("eventDrop") or cal_state.get("eventChange")
            if event_drop and "event" in event_drop:
                dropped_event = event_drop["event"]
                raw_id = dropped_event.get("id", "")
                if raw_id.startswith("task_"):
                    try:
                        task_id = int(raw_id.replace("task_", ""))
                        start_str = dropped_event.get("start", "")[:10]
                        new_date = datetime.date.fromisoformat(start_str)
                        ok, move_msg = AdaptiveScheduler.validate_and_apply_calendar_move(db, task_id=task_id, new_date=new_date)
                        if ok:
                            st.toast(move_msg)
                            st.rerun()
                        else:
                            st.error(move_msg)
                    except Exception as e:
                        st.error(f"Failed to reschedule task: {e}")

            event_click = cal_state.get("eventClick")
            if event_click and "event" in event_click:
                clicked_event = event_click["event"]
                props = clicked_event.get("extendedProps", {})
                click_sig = (
                    clicked_event.get("id"),
                    props.get("type"),
                    clicked_event.get("start"),
                )
                if click_sig != st.session_state.get("planner_dismissed_click_sig"):
                    prev_sel = st.session_state.get("planner_selected_event")
                    new_sel = {
                        "type": props.get("type"),
                        "task_id": props.get("task_id"),
                        "commitment_id": props.get("commitment_id"),
                        "course_id": props.get("course_id"),
                        "click_sig": click_sig,
                    }
                    if prev_sel != new_sel:
                        st.session_state["planner_edit_open"] = False
                    st.session_state["planner_selected_event"] = new_sel

        selected_ev = st.session_state.get("planner_selected_event")
        if selected_ev:
            ev_type = selected_ev.get("type")
            course_opts = [None] + [c.id for c in courses]
            course_label_map = {None: "General / No Course", **{c.id: c.name for c in courses}}

            def _clear_selection():
                st.session_state["planner_dismissed_click_sig"] = selected_ev.get("click_sig")
                st.session_state.pop("planner_selected_event", None)
                st.session_state["planner_edit_open"] = False

            if ev_type == "task":
                from database.repositories import get_task_by_id
                t_id = int(selected_ev.get("task_id") or 0)
                t_obj = get_task_by_id(db, t_id)
                if t_obj is None:
                    _clear_selection()
                else:
                    c_name = t_obj.course.name if t_obj.course else "General"
                    time_disp = f"{t_obj.start_time}-{t_obj.end_time}" if (t_obj.start_time and t_obj.end_time) else "All Day"
                    st.markdown("---")
                    with st.container(key=f"outlined_card_selected_task_{t_id}"):
                        hdr_c1, hdr_c2 = st.columns([4.2, 0.8])
                        with hdr_c1:
                            st.subheader(f"Task: {t_obj.title}")
                        with hdr_c2:
                            if st.button("Close", key=f"btn_close_task_{t_id}", use_container_width=True):
                                _clear_selection()
                                st.rerun()

                        col_info1, col_info2, col_info3, col_info4 = st.columns(4)
                        col_info1.write(f"**Course:** {c_name}")
                        col_info2.write(f"**Date:** {t_obj.date.strftime('%b %d, %Y')}")
                        col_info3.write(f"**Duration / Time:** {float(t_obj.duration_hours or 1.0):g}h • {time_disp}")
                        col_info4.write(f"**Status:** {str(t_obj.status or 'todo').title()} ({int(t_obj.completed_minutes or 0)}m logged)")

                        if getattr(t_obj, "description", None):
                            st.caption(f"Notes: {t_obj.description}")

                        btn_c1, btn_c2, btn_c3, btn_c4 = st.columns(4)
                        with btn_c1:
                            edit_label = "Hide Edit Form" if st.session_state.get("planner_edit_open") else "Edit Task"
                            if st.button(edit_label, key=f"btn_toggle_edit_task_{t_id}", type="primary", use_container_width=True):
                                st.session_state["planner_edit_open"] = not st.session_state.get("planner_edit_open", False)
                                st.rerun()
                        with btn_c2:
                            if st.button("Delete Task", key=f"btn_del_{t_id}", use_container_width=True):
                                backup_tasks_state(db, f"Deleted task: {t_obj.title}")
                                delete_task(db, task_id=t_id)
                                _clear_selection()
                                st.toast(f"Deleted task '{t_obj.title}'")
                                st.rerun()
                        with btn_c3:
                            if t_obj.status != "done":
                                if st.button("Mark Done", key=f"btn_done_{t_id}", use_container_width=True):
                                    update_task(db, task_id=t_id, status="done")
                                    st.rerun()
                            else:
                                if st.button("Mark Todo", key=f"btn_todo_{t_id}", use_container_width=True):
                                    update_task(db, task_id=t_id, status="todo")
                                    st.rerun()
                        with btn_c4:
                            if st.button("Skip Session", key=f"btn_skip_{t_id}", use_container_width=True):
                                update_task(db, task_id=t_id, status="skipped")
                                st.rerun()

                        if st.session_state.get("planner_edit_open"):
                            with st.form(f"edit_task_form_{t_id}"):
                                st.markdown("**Edit Task Details**")
                                ef1, ef2, ef3 = st.columns([2.0, 1.4, 1.2])
                                with ef1:
                                    e_title = st.text_input("Title *", value=t_obj.title, key=f"et_title_{t_id}")
                                with ef2:
                                    cur_cid = t_obj.course_id if t_obj.course_id in course_opts else None
                                    e_cid = st.selectbox(
                                        "Course",
                                        options=course_opts,
                                        index=course_opts.index(cur_cid),
                                        format_func=lambda x: course_label_map[x],
                                        key=f"et_course_{t_id}",
                                    )
                                with ef3:
                                    status_opts = ["todo", "done", "skipped"]
                                    cur_st = t_obj.status if t_obj.status in status_opts else "todo"
                                    e_status = st.selectbox("Status", status_opts, index=status_opts.index(cur_st), key=f"et_status_{t_id}")

                                ef4, ef5, ef6, ef7 = st.columns([1.2, 1.0, 1.0, 1.0])
                                with ef4:
                                    e_date = st.date_input("Date", value=t_obj.date, key=f"et_date_{t_id}")
                                with ef5:
                                    e_dur = st.number_input("Duration (h)", min_value=0.5, max_value=12.0, value=float(t_obj.duration_hours or 1.0), step=0.5, key=f"et_dur_{t_id}")
                                with ef6:
                                    e_start = st.text_input("Start (HH:MM)", value=t_obj.start_time or "", placeholder="e.g. 16:00", key=f"et_st_{t_id}")
                                with ef7:
                                    e_end = st.text_input("End (HH:MM)", value=t_obj.end_time or "", placeholder="e.g. 17:30", key=f"et_et_{t_id}")

                                e_desc = st.text_area("Notes / Description (optional)", value=getattr(t_obj, "description", None) or "", height=68, key=f"et_desc_{t_id}")

                                if st.form_submit_button("Save Task Changes", type="primary"):
                                    import re as _re
                                    st_val = e_start.strip()
                                    et_val = e_end.strip()
                                    hhmm = r"^(?:[01]?\d|2[0-3]):[0-5]\d$"
                                    if not e_title.strip():
                                        st.error("Task title cannot be empty.")
                                    elif (st_val or et_val) and not (_re.match(hhmm, st_val) and _re.match(hhmm, et_val)):
                                        st.error("Enter both Start and End times in 24h HH:MM format (or leave both blank).")
                                    else:
                                        norm_st = None
                                        norm_et = None
                                        if st_val and et_val:
                                            h1, m1 = map(int, st_val.split(":"))
                                            h2, m2 = map(int, et_val.split(":"))
                                            norm_st = f"{h1:02d}:{m1:02d}"
                                            norm_et = f"{h2:02d}:{m2:02d}"
                                        update_task(
                                            db,
                                            task_id=t_id,
                                            title=e_title.strip(),
                                            course_id=e_cid,
                                            date=e_date,
                                            duration_hours=float(e_dur),
                                            status=e_status,
                                            start_time=norm_st,
                                            end_time=norm_et,
                                            description=e_desc.strip() or None,
                                        )
                                        st.session_state["planner_edit_open"] = False
                                        st.toast("Saved task updates!")
                                        st.rerun()

                        with st.expander("Log Study Progress & AI Co-Pilot", expanded=False):
                            prog_c1, prog_c2 = st.columns([2, 1])
                            with prog_c1:
                                add_min = st.number_input("Log Completed Minutes", min_value=15, max_value=480, value=60, step=15, key=f"logmin_{t_id}")
                            with prog_c2:
                                st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                                if st.button("Log Study Progress", key=f"btn_logmin_{t_id}", use_container_width=True):
                                    from database.repositories import commit_schedule_proposal
                                    prop = AdaptiveScheduler.propose_update_session_progress(db, completed_minutes=int(add_min), task_identifier=t_obj.title)
                                    ok, _, err = commit_schedule_proposal(db, prop)
                                    if ok:
                                        st.toast(prop["summary"])
                                        st.rerun()
                                    else:
                                        st.error(err or "Failed to log progress.")

                            ai_c1, ai_c2, ai_c3 = st.columns(3)
                            ai_service = AIService()
                            with ai_c1:
                                if st.button("Get Study Strategy", key=f"ai_strat_{t_id}", use_container_width=True):
                                    strategy = ai_service.get_task_study_strategy(t_obj.title, c_name)
                                    st.session_state[f"strat_res_{t_id}"] = strategy
                            with ai_c2:
                                if st.button("Generate AI Notes", key=f"ai_notes_{t_id}", use_container_width=True):
                                    with st.spinner("Generating study notes with Gemini..."):
                                        notes_md, _ = ai_service.generate_notes(c_name, t_obj.title)
                                        if notes_md:
                                            create_note(
                                                db,
                                                title=f"{c_name}: {t_obj.title}",
                                                content=notes_md,
                                                course_id=t_obj.course_id,
                                                topic=t_obj.title
                                            )
                                            st.toast("Saved AI notes directly to your Notes Library!")
                            with ai_c3:
                                if st.button("Practice Quiz on Topic", key=f"ai_quiz_{t_id}", use_container_width=True):
                                    st.session_state["quiz_topic_inp"] = t_obj.title
                                    st.session_state["current_page"] = "Study Tools"
                                    st.rerun()

                            if st.session_state.get(f"strat_res_{t_id}"):
                                st.info(st.session_state[f"strat_res_{t_id}"])

            elif ev_type == "exam":
                from database.repositories import get_course_by_id, update_course
                c_id = int(selected_ev.get("course_id") or 0)
                c_obj = get_course_by_id(db, c_id)
                if c_obj is None or c_obj.exam_date is None:
                    _clear_selection()
                else:
                    st.markdown("---")
                    with st.container(key=f"outlined_card_selected_exam_{c_id}"):
                        hdr_c1, hdr_c2 = st.columns([4.2, 0.8])
                        with hdr_c1:
                            st.subheader(f"Exam: {c_obj.name}")
                        with hdr_c2:
                            if st.button("Close", key=f"btn_close_exam_{c_id}", use_container_width=True):
                                _clear_selection()
                                st.rerun()

                        st.caption(f"Scheduled Exam Date: **{c_obj.exam_date.strftime('%b %d, %Y')}**")
                        ex_b1, ex_b2, _ = st.columns([1.2, 1.2, 2.6])
                        with ex_b1:
                            ex_lbl = "Hide Edit Form" if st.session_state.get("planner_edit_open") else "Edit Exam Date"
                            if st.button(ex_lbl, key=f"btn_toggle_edit_exam_{c_id}", type="primary", use_container_width=True):
                                st.session_state["planner_edit_open"] = not st.session_state.get("planner_edit_open", False)
                                st.rerun()
                        with ex_b2:
                            if st.button("Delete Exam Date", key=f"btn_del_exam_{c_id}", use_container_width=True):
                                update_course(db, c_obj.id, exam_date=None)
                                _clear_selection()
                                st.toast(f"Removed exam date for {c_obj.name}")
                                st.rerun()

                        if st.session_state.get("planner_edit_open"):
                            with st.form(f"edit_exam_form_{c_id}"):
                                new_ex_date = st.date_input("New Exam Date", value=c_obj.exam_date, key=f"ed_ex_{c_id}")
                                if st.form_submit_button("Save Exam Date", type="primary"):
                                    update_course(db, c_obj.id, exam_date=new_ex_date)
                                    st.session_state["planner_edit_open"] = False
                                    st.toast(f"Updated exam date for {c_obj.name}!")
                                    st.rerun()

            elif ev_type == "fixed_commitment":
                from database.models import FixedCommitment
                fc_id = int(selected_ev.get("commitment_id") or 0)
                fc_row = db.query(FixedCommitment).filter(FixedCommitment.id == fc_id).first()
                if fc_row is None:
                    _clear_selection()
                else:
                    fc_cname = course_label_map.get(fc_row.course_id, "Personal")
                    fc_time = f"{fc_row.start_time}-{fc_row.end_time}" if (fc_row.start_time and fc_row.end_time) else "All Day"
                    st.markdown("---")
                    with st.container(key=f"outlined_card_selected_fc_{fc_id}"):
                        hdr_c1, hdr_c2 = st.columns([4.2, 0.8])
                        with hdr_c1:
                            st.subheader(f"Event: {fc_row.title} ({str(fc_row.commitment_type or 'personal').title()})")
                        with hdr_c2:
                            if st.button("Close", key=f"btn_close_fc_{fc_id}", use_container_width=True):
                                _clear_selection()
                                st.rerun()

                        st.caption(
                            f"Course: {fc_cname} | Timing: {fc_time}"
                            + (f" | Date: {fc_row.date.strftime('%b %d, %Y')}" if fc_row.date else " | Recurring Weekly")
                            + (f" | Venue: {fc_row.venue}" if fc_row.venue else "")
                        )
                        if fc_row.description:
                            st.caption(f"Notes: {fc_row.description}")

                        fc_b1, fc_b2, _ = st.columns([1.2, 1.2, 2.6])
                        with fc_b1:
                            fc_lbl = "Hide Edit Form" if st.session_state.get("planner_edit_open") else "Edit Event"
                            if st.button(fc_lbl, key=f"btn_toggle_edit_fc_{fc_id}", type="primary", use_container_width=True):
                                st.session_state["planner_edit_open"] = not st.session_state.get("planner_edit_open", False)
                                st.rerun()
                        with fc_b2:
                            if st.button("Delete Event", key=f"btn_fc_del_{fc_id}", use_container_width=True):
                                delete_fixed_commitment(db, int(fc_id))
                                _clear_selection()
                                st.toast(f"Deleted event '{fc_row.title}'")
                                st.rerun()

                        if st.session_state.get("planner_edit_open"):
                            with st.form(f"edit_fc_form_{fc_id}"):
                                st.markdown("**Edit Event Details**")
                                fe1, fe2, fe3 = st.columns([2.0, 1.2, 1.2])
                                with fe1:
                                    e_fc_title = st.text_input("Title *", value=fc_row.title, key=f"efc_title_{fc_id}")
                                with fe2:
                                    ctype_opts = ["assignment", "exam", "class", "personal"]
                                    cur_ct = fc_row.commitment_type if fc_row.commitment_type in ctype_opts else "personal"
                                    e_fc_type = st.selectbox("Type", ctype_opts, index=ctype_opts.index(cur_ct), key=f"efc_type_{fc_id}")
                                with fe3:
                                    cur_fc_cid = fc_row.course_id if fc_row.course_id in course_opts else None
                                    e_fc_cid = st.selectbox(
                                        "Course",
                                        options=course_opts,
                                        index=course_opts.index(cur_fc_cid),
                                        format_func=lambda x: course_label_map[x],
                                        key=f"efc_course_{fc_id}",
                                    )

                                fe4, fe5, fe6, fe7 = st.columns([1.2, 1.0, 1.0, 1.2])
                                with fe4:
                                    e_fc_date = st.date_input("Date", value=fc_row.date or today, key=f"efc_date_{fc_id}")
                                with fe5:
                                    e_fc_st = st.text_input("Start (HH:MM)", value=fc_row.start_time or "", placeholder="e.g. 09:00", key=f"efc_st_{fc_id}")
                                with fe6:
                                    e_fc_et = st.text_input("End (HH:MM)", value=fc_row.end_time or "", placeholder="e.g. 10:00", key=f"efc_et_{fc_id}")
                                with fe7:
                                    e_fc_venue = st.text_input("Venue (optional)", value=fc_row.venue or "", key=f"efc_venue_{fc_id}")

                                e_fc_desc = st.text_area("Notes / Description (optional)", value=fc_row.description or "", height=68, key=f"efc_desc_{fc_id}")

                                if st.form_submit_button("Save Event Changes", type="primary"):
                                    import re as _re
                                    st_val = e_fc_st.strip()
                                    et_val = e_fc_et.strip()
                                    hhmm = r"^(?:[01]?\d|2[0-3]):[0-5]\d$"
                                    if not e_fc_title.strip():
                                        st.error("Event title cannot be empty.")
                                    elif (st_val or et_val) and not (_re.match(hhmm, st_val) and _re.match(hhmm, et_val)):
                                        st.error("Enter both Start and End times in 24h HH:MM format (or leave both blank).")
                                    else:
                                        fc_row.title = e_fc_title.strip()
                                        fc_row.commitment_type = e_fc_type
                                        fc_row.course_id = e_fc_cid
                                        if not fc_row.is_recurring:
                                            fc_row.date = e_fc_date
                                        if st_val and et_val:
                                            h1, m1 = map(int, st_val.split(":"))
                                            h2, m2 = map(int, et_val.split(":"))
                                            fc_row.start_time = f"{h1:02d}:{m1:02d}"
                                            fc_row.end_time = f"{h2:02d}:{m2:02d}"
                                        else:
                                            fc_row.start_time = None
                                            fc_row.end_time = None
                                        fc_row.venue = e_fc_venue.strip() or None
                                        fc_row.description = e_fc_desc.strip() or None
                                        db.commit()
                                        st.session_state["planner_edit_open"] = False
                                        st.toast("Saved event updates!")
                                        st.rerun()

        # ----------------- 7. AI, MANUAL STUDY TASK & ASSIGNMENT DEADLINE CREATOR -----------------
        st.markdown("---")
        with st.expander("Add Study Tasks & Assignment Deadlines", expanded=False):
            tab_ai_task, tab_manual_task, tab_deadline = st.tabs([
                "AI Goal-to-Tasks Generator",
                "Add Single Task Manually",
                "Add Assignment Deadline",
            ])

            course_names = ["(No specific course)"] + [c.name for c in courses]

            with tab_ai_task:
                st.caption("Tell Gemini your study goal or unit, and it will automatically generate a multi-day study schedule.")
                ai_course = st.selectbox("Course", options=course_names, key="ai_task_course")
                ai_goal = st.text_input("Study Goal / Focus Area", placeholder="e.g. Master Binary Search Trees and AVL Trees before Mid-Sem", key="ai_task_goal")
                
                col_g1, col_g2 = st.columns(2)
                with col_g1:
                    ai_start_d = st.date_input("Start Date", value=today, key="ai_task_start_d")
                with col_g2:
                    ai_days_count = st.slider("Spread Across Days", min_value=2, max_value=10, value=4, key="ai_task_days_count")

                if st.button("Generate Tasks with Gemini", type="primary", key="btn_gen_ai_tasks"):
                    if not ai_goal.strip():
                        st.error("Please enter a goal or topic to generate tasks.")
                    else:
                        with st.spinner("Gemini is designing your structured study plan..."):
                            ai_service = AIService()
                            gen_tasks, err = ai_service.generate_study_tasks(
                                course_name=ai_course if ai_course != "(No specific course)"else "General",
                                goal_or_topic=ai_goal.strip(),
                                total_days=ai_days_count
                            )
                            if gen_tasks:
                                st.session_state["staged_ai_tasks"] = {
                                    "course_name": ai_course,
                                    "start_date": ai_start_d,
                                    "tasks": gen_tasks
                                }
                                st.rerun()
                            else:
                                st.error(f"Failed to generate tasks: {err}")

                if st.session_state.get("staged_ai_tasks"):
                    staged = st.session_state["staged_ai_tasks"]
                    st.markdown("##### Proposed Tasks by Gemini:")
                    staged_rows = []
                    for it in staged["tasks"]:
                        t_d = staged["start_date"] + datetime.timedelta(days=it.get("day_offset", 0))
                        staged_rows.append({
                            "Date": t_d.strftime("%a, %b %d"),
                            "Task Title": it.get("title"),
                            "Duration": f"{it.get('duration_hours', 1.5):.1f}h",
                            "Focus": it.get("focus_summary", "")
                        })
                    st.dataframe(pd.DataFrame(staged_rows), use_container_width=True, hide_index=True)

                    btn_com1, btn_com2, _ = st.columns([2, 1.5, 3])
                    with btn_com1:
                        if st.button("Commit All to Calendar", type="primary", key="btn_commit_staged_tasks"):
                            matched_c = next((c for c in courses if c.name == staged["course_name"]), None)
                            cid = matched_c.id if matched_c else None
                            backup_tasks_state(db, f"Added AI tasks for: {staged['course_name']}")
                            for it in staged["tasks"]:
                                t_d = staged["start_date"] + datetime.timedelta(days=it.get("day_offset", 0))
                                create_task(
                                    db=db,
                                    title=it.get("title"),
                                    date=t_d,
                                    course_id=cid,
                                    duration_hours=float(it.get("duration_hours", 1.5)),
                                    source="ai",
                                    topic_ref=it.get("focus_summary", "")
                                )
                            st.session_state["staged_ai_tasks"] = None
                            st.toast("Added all AI-generated tasks to your calendar!")
                            st.rerun()

                    with btn_com2:
                        if st.button("Discard", key="btn_discard_staged_tasks"):
                            st.session_state["staged_ai_tasks"] = None
                            st.rerun()

            with tab_manual_task:
                with st.form("manual_task_form"):
                    fc1, fc2 = st.columns(2)
                    with fc1:
                        t_title = st.text_input("Task Title *", placeholder="e.g. Unit 3 Revision & Practice Problems")
                        t_date = st.date_input("Date", value=today)
                    with fc2:
                        t_course = st.selectbox("Course", options=course_names, key="man_task_course")
                        t_dur = st.number_input("Duration (Hours)", min_value=0.5, max_value=8.0, value=1.5, step=0.5)

                    if st.form_submit_button("Add Task to Calendar", type="primary"):
                        if not t_title.strip():
                            st.error("Please enter a task title.")
                        else:
                            selected_c_id = None
                            if t_course != "(No specific course)":
                                match_c = next((c for c in courses if c.name == t_course), None)
                                if match_c:
                                    selected_c_id = match_c.id
                            create_task(
                                db,
                                title=t_title,
                                date=t_date,
                                course_id=selected_c_id,
                                duration_hours=t_dur,
                                source="manual"
                            )
                            st.success(f"Added task '{t_title}' on {t_date.strftime('%b %d')}")
                            st.rerun()

            with tab_deadline:
                st.caption("Add assignment or submission deadlines here to display them on the Planner calendar and Dashboard.")
                with st.form("add_assignment_deadline_form"):
                    dl1, dl2 = st.columns(2)
                    with dl1:
                        dl_title = st.text_input("Assignment Title *", placeholder="e.g. DBMS Normalization Report")
                        dl_date = st.date_input("Due Date *", value=today, key="dl_due_date")
                    with dl2:
                        dl_course = st.selectbox("Course", options=course_names, key="dl_course_sel")
                        dl_time = st.text_input("Due Time (Optional HH:MM)", value="", placeholder="e.g. 23:59", key="dl_due_time")
                    dl_notes = st.text_input("Notes / Submission Details (Optional)", placeholder="e.g. Submit PDF on Moodle", key="dl_notes")

                    if st.form_submit_button("Add Assignment Deadline", type="primary"):
                        import re as _re
                        due_t = dl_time.strip()
                        hhmm = r"^(?:[01]?\d|2[0-3]):[0-5]\d$"
                        if not dl_title.strip():
                            st.error("Please enter an assignment title.")
                        elif due_t and not _re.match(hhmm, due_t):
                            st.error("Enter a valid 24h time like 23:59 (or leave blank).")
                        else:
                            dl_cid = None
                            if dl_course != "(No specific course)":
                                mc = next((c for c in courses if c.name == dl_course), None)
                                dl_cid = mc.id if mc else None
                            norm_due_t = None
                            if due_t:
                                h1, m1 = map(int, due_t.split(":"))
                                norm_due_t = f"{h1:02d}:{m1:02d}"
                            create_fixed_commitment(
                                db=db,
                                title=dl_title.strip(),
                                commitment_type="assignment",
                                course_id=dl_cid,
                                date=dl_date,
                                is_recurring=False,
                                start_time=norm_due_t,
                                end_time=norm_due_t,
                                description=dl_notes.strip() or None,
                            )
                            st.success(f"Added assignment deadline '{dl_title.strip()}' for {dl_date.strftime('%b %d')}!")
                            st.rerun()

        # ----------------- 8. FIXED COMMITMENTS & ASSIGNMENT DEADLINES -----------------
        with st.expander("Fixed Commitments & Assignment Deadlines", expanded=False):
            st.caption("Lectures, labs, personal blocks, and assignment deadlines added here are never overwritten or overlapped by the adaptive study scheduler.")
            fc_list = get_fixed_commitments(db)
            if fc_list:
                for fc_item in fc_list:
                    fc_row1, fc_row2, fc_row3 = st.columns([3, 2, 1])
                    when_str = fc_item.date.isoformat() if fc_item.date else f"Every {['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][fc_item.weekday or 0]}"
                    slot_str = f"{fc_item.start_time}-{fc_item.end_time}" if (fc_item.start_time and fc_item.end_time) else "All Day"
                    fc_row1.write(f"**{fc_item.title}** ({fc_item.commitment_type})")
                    fc_row2.write(f"{when_str} | {slot_str}")
                    if fc_row3.button("Remove", key=f"del_fc_{fc_item.id}", use_container_width=True):
                        delete_fixed_commitment(db, fc_item.id)
                        st.rerun()

            with st.form("add_fixed_commitment_form"):
                fc_a, fc_b, fc_c = st.columns(3)
                with fc_a:
                    fc_title = st.text_input("Title *", placeholder="e.g. DSA Lab or DBMS Assignment Deadline")
                    fc_type = st.selectbox("Type", options=["class", "assignment", "personal", "exam"], key="fc_type_sel")
                with fc_b:
                    fc_date = st.date_input("Date (for one-off / deadline)", value=today, key="fc_date_inp")
                    fc_recurring = st.checkbox("Recurring Weekly?", value=False, key="fc_rec_chk")
                with fc_c:
                    fc_start = st.text_input("Start Time (Optional HH:MM)", value="", placeholder="e.g. 14:00", key="fc_start_inp")
                    fc_end = st.text_input("End Time (Optional HH:MM)", value="", placeholder="e.g. 16:00", key="fc_end_inp")
                fc_course_sel = st.selectbox("Related Course", options=course_names, key="fc_course_sel")

                if st.form_submit_button("Add Fixed Commitment", type="primary"):
                    if not fc_title.strip():
                        st.error("Please enter a commitment title.")
                    else:
                        fc_cid = None
                        if fc_course_sel != "(No specific course)":
                            mc = next((c for c in courses if c.name == fc_course_sel), None)
                            fc_cid = mc.id if mc else None
                        create_fixed_commitment(
                            db=db,
                            title=fc_title.strip(),
                            commitment_type=fc_type,
                            course_id=fc_cid,
                            date=None if fc_recurring else fc_date,
                            weekday=fc_date.weekday() if fc_recurring else None,
                            is_recurring=fc_recurring,
                            start_time=fc_start.strip() or None,
                            end_time=fc_end.strip() or None,
                        )
                        st.toast(f"Saved fixed commitment '{fc_title.strip()}'")
                        st.rerun()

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
    get_fixed_commitments, create_fixed_commitment, delete_fixed_commitment
)
from database.models import DeletionHistory, RescheduleLog
from core.scheduler import reschedule_overdue_tasks, shift_all_tasks_by_days
from core.scheduling_engine import AdaptiveScheduler
from core.ai_service import AIService

def render_planner():
    today = datetime.date.today()

    st.markdown("## Study Planner & Calendar")
    st.caption("Drag and drop tasks between days to rebalance your workload. Exam dates are fixed.")

    with get_db_session() as db:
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
                desc = f"Multi-table deletion snapshot ({latest_del.created_at.strftime('%I:%M %p')})"
            else:
                desc = f"{latest_log.description if latest_log else 'Last reschedule'} ({latest_log.timestamp.strftime('%I:%M %p')})"
            u_col1, u_col2 = st.columns([4, 1])
            with u_col1:
                st.info(f"History available: **{desc}**")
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

        # Add Tasks
        for t in tasks:
            course_name = t.course.name if t.course else "General"
            course_color = t.course.color if t.course else "#2F4156"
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
            fc_dates: List[datetime.date] = []
            if fc.date:
                fc_dates.append(fc.date)
            elif fc.is_recurring and fc.weekday is not None:
                for offset in range(-7, 35):
                    cand = today + datetime.timedelta(days=offset)
                    if cand.weekday() == fc.weekday:
                        fc_dates.append(cand)
            for fc_d in fc_dates:
                fc_start = f"{fc_d.isoformat()}T{fc.start_time}:00" if (fc.start_time and fc.end_time) else fc_d.isoformat()
                fc_ev: Dict[str, Any] = {
                    "id": f"fixed_{fc.id}_{fc_d.isoformat()}",
                    "title": f"[{fc.commitment_type.upper()}] {fc.title}",
                    "start": fc_start,
                    "allDay": not (fc.start_time and fc.end_time),
                    "color": "#475569",
                    "textColor": "#FFFFFF",
                    "editable": False,
                    "extendedProps": {
                        "type": "fixed_commitment",
                        "commitment_id": fc.id,
                        "title": fc.title,
                        "commitment_type": fc.commitment_type,
                        "course_name": fc_cname,
                        "time_slot": f"{fc.start_time}-{fc.end_time}" if (fc.start_time and fc.end_time) else "All Day",
                    }
                }
                if fc.start_time and fc.end_time:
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
        .fc-event {
            border-radius: 6px;
            padding: 2px 4px;
            font-size: 12px;
            font-weight: 500;
            border: none;
            box-shadow: 0 1px 2px rgba(0,0,0,0.08);
        }
        .fc-daygrid-day-number {
            font-size: 13px;
            font-weight: 600;
            color: #2F4156;
        }
        """

        # ----------------- 5. RENDER FULLCALENDAR -----------------
        cal_state = calendar(
            events=calendar_events,
            options=calendar_options,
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

            # Handle Event Click (Details & Actions Panel)
            event_click = cal_state.get("eventClick")
            if event_click and "event" in event_click:
                clicked_event = event_click["event"]
                props = clicked_event.get("extendedProps", {})
                
                st.markdown("---")
                if props.get("type") == "task":
                    t_id = props.get("task_id")
                    st.subheader(f"Task: {props.get('title')}")
                    col_info1, col_info2, col_info3, col_info4 = st.columns(4)
                    col_info1.write(f"**Course:** {props.get('course_name')}")
                    col_info2.write(f"**Remaining Duration:** {props.get('duration')}h")
                    col_info3.write(f"**Time Slot:** {props.get('time_slot', 'All Day')}")
                    col_info4.write(f"**Logged / Status:** {props.get('completed_minutes', 0)}m ({str(props.get('status', 'todo')).title()})")

                    btn_c1, btn_c2, btn_c3, btn_c4 = st.columns(4)
                    with btn_c1:
                        if props.get("status") != "done":
                            if st.button("Mark Done", key=f"btn_done_{t_id}", use_container_width=True):
                                update_task(db, task_id=t_id, status="done")
                                st.rerun()
                        else:
                            if st.button("Mark Todo", key=f"btn_todo_{t_id}", use_container_width=True):
                                update_task(db, task_id=t_id, status="todo")
                                st.rerun()
                    with btn_c2:
                        new_dur = st.number_input("Duration (h)", min_value=0.5, max_value=8.0, value=float(props.get("duration", 1.0)), step=0.5, key=f"dur_{t_id}")
                        if st.button("Save Duration", key=f"btn_dur_{t_id}", use_container_width=True):
                            update_task(db, task_id=t_id, duration_hours=new_dur)
                            st.rerun()
                    with btn_c3:
                        if st.button("Skip Session", key=f"btn_skip_{t_id}", use_container_width=True):
                            update_task(db, task_id=t_id, status="skipped")
                            st.rerun()
                    with btn_c4:
                        if st.button("Delete", key=f"btn_del_{t_id}", use_container_width=True):
                            delete_task(db, task_id=t_id)
                            st.rerun()

                    # Partial Progress Logging
                    prog_c1, prog_c2 = st.columns([2, 1])
                    with prog_c1:
                        add_min = st.number_input("Log Completed Minutes", min_value=15, max_value=480, value=60, step=15, key=f"logmin_{t_id}")
                    with prog_c2:
                        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                        if st.button("Log Study Progress", key=f"btn_logmin_{t_id}", use_container_width=True):
                            from database.repositories import commit_schedule_proposal
                            prop = AdaptiveScheduler.propose_update_session_progress(db, completed_minutes=int(add_min), task_identifier=props.get("title"))
                            ok, _, err = commit_schedule_proposal(db, prop)
                            if ok:
                                st.toast(prop["summary"])
                                st.rerun()
                            else:
                                st.error(err or "Failed to log progress.")

                    # Optional Task Timing (Add / Update / Clear on Click)
                    tm_c1, tm_c2, tm_c3, tm_c4 = st.columns([1.4, 1.4, 1.1, 1.1])
                    with tm_c1:
                        inp_start = st.text_input("Start Time (HH:MM)", value=props.get("start_time") or "", placeholder="e.g. 16:00", key=f"task_st_{t_id}")
                    with tm_c2:
                        inp_end = st.text_input("End Time (HH:MM)", value=props.get("end_time") or "", placeholder="e.g. 17:30", key=f"task_et_{t_id}")
                    with tm_c3:
                        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                        if st.button("Save Time", key=f"btn_savetm_{t_id}", use_container_width=True):
                            import re as _re
                            st_val = inp_start.strip()
                            et_val = inp_end.strip()
                            hhmm = r"^(?:[01]?\d|2[0-3]):[0-5]\d$"
                            if not (_re.match(hhmm, st_val) and _re.match(hhmm, et_val)):
                                st.error("Enter valid 24h times like 16:00 and 17:30.")
                            else:
                                h1, m1 = map(int, st_val.split(":"))
                                h2, m2 = map(int, et_val.split(":"))
                                update_task(db, task_id=t_id, start_time=f"{h1:02d}:{m1:02d}", end_time=f"{h2:02d}:{m2:02d}")
                                st.toast("Updated task timing.")
                                st.rerun()
                    with tm_c4:
                        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                        if st.button("Clear Time", key=f"btn_clrtm_{t_id}", use_container_width=True):
                            update_task(db, task_id=t_id, start_time=None, end_time=None)
                            st.toast("Cleared task timing.")
                            st.rerun()

                    # ----------------- AI TASK ASSISTANT -----------------
                    st.markdown("##### AI Task Co-Pilot")
                    ai_c1, ai_c2, ai_c3 = st.columns(3)
                    ai_service = AIService()

                    with ai_c1:
                        if st.button("Get Study Strategy", key=f"ai_strat_{t_id}", use_container_width=True):
                            strategy = ai_service.get_task_study_strategy(props.get('title'), props.get('course_name'))
                            st.session_state[f"strat_res_{t_id}"] = strategy

                    with ai_c2:
                        if st.button("Generate AI Notes", key=f"ai_notes_{t_id}", use_container_width=True):
                            with st.spinner("Generating study notes with Gemini..."):
                                notes_md, _ = ai_service.generate_notes(props.get('course_name'), props.get('title'))
                                if notes_md:
                                    create_note(
                                        db,
                                        title=f"{props.get('course_name')}: {props.get('title')}",
                                        content=notes_md,
                                        course_id=props.get('course_id'),
                                        topic=props.get('title')
                                    )
                                    st.toast("Saved AI notes directly to your Notes Library!")

                    with ai_c3:
                        if st.button("Practice Quiz on Topic", key=f"ai_quiz_{t_id}", use_container_width=True):
                            st.session_state["quiz_topic_inp"] = props.get('title')
                            st.session_state["current_page"] = "Study Tools"
                            st.rerun()

                    if st.session_state.get(f"strat_res_{t_id}"):
                        st.info(st.session_state[f"strat_res_{t_id}"])

                elif props.get("type") == "exam":
                    st.info(f"**End-Semester Examination for {props.get('course_name')}**\n\nExam dates are fixed and cannot be dragged. To edit an exam date, go to the **Courses** page.")
                elif props.get("type") == "fixed_commitment":
                    fc_id = props.get("commitment_id")
                    st.subheader(f"{props.get('title')} ({props.get('commitment_type', 'fixed').title()})")
                    st.caption(f"Course: {props.get('course_name')} | Current Timing: {props.get('time_slot', 'All Day')}")
                    fc_t1, fc_t2, fc_t3, fc_t4, fc_t5 = st.columns([1.3, 1.3, 1.0, 1.0, 1.0])
                    cur_slot = props.get("time_slot", "All Day")
                    cur_st, cur_et = cur_slot.split("-", 1) if "-" in cur_slot else ("", "")
                    with fc_t1:
                        fc_st_inp = st.text_input("Start Time (HH:MM)", value=cur_st, placeholder="e.g. 09:00", key=f"fc_st_{fc_id}")
                    with fc_t2:
                        fc_et_inp = st.text_input("End Time (HH:MM)", value=cur_et, placeholder="e.g. 10:00", key=f"fc_et_{fc_id}")
                    with fc_t3:
                        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                        if st.button("Save Time", key=f"btn_fc_savetm_{fc_id}", use_container_width=True):
                            import re as _re
                            from database.models import FixedCommitment
                            hhmm = r"^(?:[01]?\d|2[0-3]):[0-5]\d$"
                            if _re.match(hhmm, fc_st_inp.strip()) and _re.match(hhmm, fc_et_inp.strip()):
                                fc_row = db.query(FixedCommitment).filter(FixedCommitment.id == int(fc_id)).first()
                                if fc_row:
                                    h1, m1 = map(int, fc_st_inp.strip().split(":"))
                                    h2, m2 = map(int, fc_et_inp.strip().split(":"))
                                    fc_row.start_time = f"{h1:02d}:{m1:02d}"
                                    fc_row.end_time = f"{h2:02d}:{m2:02d}"
                                    db.commit()
                                    st.rerun()
                            else:
                                st.error("Enter valid 24h times (HH:MM).")
                    with fc_t4:
                        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                        if st.button("Clear Time", key=f"btn_fc_clrtm_{fc_id}", use_container_width=True):
                            from database.models import FixedCommitment
                            fc_row = db.query(FixedCommitment).filter(FixedCommitment.id == int(fc_id)).first()
                            if fc_row:
                                fc_row.start_time = None
                                fc_row.end_time = None
                                db.commit()
                                st.rerun()
                    with fc_t5:
                        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
                        if st.button("Delete", key=f"btn_fc_del_{fc_id}", use_container_width=True):
                            delete_fixed_commitment(db, int(fc_id))
                            st.rerun()

        # ----------------- 7. AI & MANUAL STUDY TASK CREATOR -----------------
        st.markdown("---")
        with st.expander("Add Study Tasks (AI Goal Generator or Manual)", expanded=False):
            tab_ai_task, tab_manual_task = st.tabs(["AI Goal-to-Tasks Generator", "Add Single Task Manually"])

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

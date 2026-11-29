import datetime
import json
import streamlit as st
import pandas as pd

from database.db import get_db_session
from database.repositories import (
    get_profile, get_settings, get_courses, get_tasks, update_task,
    get_marks_for_course, get_overdue_tasks, backup_tasks_state,
    get_attendance_activities
)
from database.models import Task
from core.attendance import (
    analyze_database_attendance,
    get_attendance_status,
)
from core.grades import (
    calculate_course_percentage,
    get_grade_and_points,
    calculate_gpa
)
from core.scheduler import reschedule_overdue_tasks
from components.charts import (
    create_attendance_overview_chart,
    create_grade_points_chart
)
from config import DEFAULT_ASSESSMENT_WEIGHTS, DEFAULT_GRADE_SCALE_5PT

def render_dashboard():
    today = datetime.date.today()

    with get_db_session() as db:
        profile = get_profile(db)
        settings = get_settings(db)
        courses = get_courses(db)
        activities = get_attendance_activities(db)
        overdue_tasks = get_overdue_tasks(db, today)
        today_tasks = get_tasks(db, start_date=today, end_date=today)

        # ----------------- 1. GREETING & NEXT EXAM COUNTDOWN -----------------
        student_name = profile.name.strip() if profile.name else "Student"
        st.markdown(f"## Welcome, {student_name}")

        # Upcoming exam calculation with topic coverage
        upcoming_exams = [c for c in courses if c.exam_date and c.exam_date >= today]
        upcoming_exams.sort(key=lambda x: x.exam_date)
        if upcoming_exams:
            nearest = upcoming_exams[0]
            days_left = (nearest.exam_date - today).days
            total_tasks_count = db.query(Task).filter(Task.course_id == nearest.id).count()
            done_tasks_count = db.query(Task).filter(Task.course_id == nearest.id, Task.status == "done").count()

            if total_tasks_count > 0:
                exam_banner = f"Next exam: **{nearest.name}** in **{days_left} days** ({nearest.exam_date.strftime('%a, %b %d')}) — **{done_tasks_count}/{total_tasks_count} topics covered**"
            else:
                exam_banner = f"Next exam: **{nearest.name}** in **{days_left} days** ({nearest.exam_date.strftime('%a, %b %d')})"

            st.info(exam_banner)

        # ----------------- 2. OVERDUE TASKS BANNER -----------------
        if overdue_tasks and not st.session_state.get("dismiss_dash_overdue", False):
            d_c1, d_c2, d_c3, d_c4 = st.columns([3, 1.5, 1.2, 0.8])
            with d_c1:
                st.warning(f"You have **{len(overdue_tasks)} overdue tasks**. Reschedule them?")
            with d_c2:
                if st.button("Shift Forward", key="dash_quick_shift", type="primary"):
                    backup_tasks_state(db, "Dashboard Quick Reschedule")
                    upcoming = get_tasks(db, start_date=today, status="todo")
                    days_off = {datetime.date.fromisoformat(d) for d in json.loads(settings.days_off_json or "[]")}
                    exam_map = {c.id: c.exam_date for c in courses if c.exam_date}
                    changes, _ = reschedule_overdue_tasks(
                        overdue_tasks=overdue_tasks,
                        upcoming_tasks=upcoming,
                        today=today,
                        weekday_limit=settings.weekday_study_hours,
                        weekend_limit=settings.weekend_study_hours,
                        days_off=days_off,
                        exam_dates_by_course=exam_map
                    )
                    for tid, _, new_d in changes:
                        update_task(db, tid, date=new_d)
                    st.success(f"Shifted {len(changes)} overdue tasks forward starting today.")
                    st.rerun()
            with d_c3:
                if st.button("Open Planner", key="dash_open_planner"):
                    st.session_state["current_page"] = "Planner"
                    st.rerun()
            with d_c4:
                if st.button("Dismiss", key="dash_dismiss_overdue"):
                    st.session_state["dismiss_dash_overdue"] = True
                    st.rerun()

        # ----------------- 3. EMPTY STATE -----------------
        if not courses:
            st.markdown("---")
            st.subheader("Getting Started with UniPilot")
            st.caption("Your academic operating system is ready. Set up your semester in 3 steps:")

            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown("#### 1. Add Courses")
                st.write("Add your semester subjects with credit values and exam dates.")
                if st.button("Go to Courses", key="btn_dash_courses"):
                    st.session_state["current_page"] = "Courses"
                    st.rerun()
            with c2:
                st.markdown("#### 2. Log Attendance")
                st.write("Enter attended and held classes to track cut-offs and safe absences.")
                if st.button("Go to Attendance", key="btn_dash_att"):
                    st.session_state["current_page"] = "Attendance"
                    st.rerun()
            with c3:
                st.markdown("#### 3. Track Marks & CGPA")
                st.write("Record CIA scores and calculate target end-sem marks for your goal CGPA.")
                if st.button("Go to Marks & CGPA", key="btn_dash_marks"):
                    st.session_state["current_page"] = "Marks & CGPA"
                    st.rerun()
            return

        # ----------------- 4. COMPUTE CORE METRICS -----------------
        overall_cutoff = float(settings.overall_attendance_cutoff or 85.0)
        weights = json.loads(settings.assessment_weights_json or json.dumps(DEFAULT_ASSESSMENT_WEIGHTS))
        grade_table = json.loads(settings.grade_table_json or json.dumps(DEFAULT_GRADE_SCALE_5PT))
        scale = float(settings.cgpa_scale or 5.0)

        att_analysis = analyze_database_attendance(db)
        u_short = "classes" if att_analysis["unit"] == "classes" else "hrs"
        subj_by_name = {s["name"]: s for s in att_analysis["subjects"] if s["kind"] == "course"}

        courses_at_risk = 0
        course_overview_rows = []
        needs_attention_items = []
        gpa_inputs = []
        chart_course_data = []

        for c in courses:
            s_info = subj_by_name.get(c.name, {})
            c_cut = float(s_info.get("cutoff_pct", getattr(settings, "default_subject_attendance_cutoff", 75.0) or 75.0))
            pct = float(s_info.get("current_pct") if s_info.get("current_pct") is not None else 100.0)
            status_text = s_info.get("status", "Safe")
            safe_val = s_info.get("actual_safe_absences")

            if s_info.get("conducted", 0) > 0 and not s_info.get("meeting_cutoff", True):
                courses_at_risk += 1
                needs_attention_items.append(s_info.get("recovery_message", f"**{c.name}** attendance is {pct:.1f}% — below {c_cut:.0f}%."))

            marks = get_marks_for_course(db, c.id)
            _, all_pct = calculate_course_percentage(marks, weights)
            grade_let, gp = get_grade_and_points(all_pct if all_pct is not None else 0.0, grade_table)

            if all_pct is not None:
                gpa_inputs.append({"credits": c.credits, "grade_points": gp})

            course_overview_rows.append({
                "Course Name": c.name,
                "Attendance": f"{pct:.1f}%" if s_info.get("current_pct") is not None else "No data",
                "Cut-off": f"{c_cut:.0f}%",
                "Status": status_text,
                "Safe Absences": f"{safe_val:g} {u_short}" if safe_val is not None else "Incomplete",
                "Predicted Grade": f"{grade_let} ({gp:.1f} pts)"if all_pct is not None else "No marks"
            })

            chart_course_data.append({
                "name": c.name,
                "percentage": pct,
                "color": c.color,
                "grade_points": gp if all_pct is not None else 0.0
            })

        overall_att_pct = att_analysis["overall_pct"] if att_analysis["overall_pct"] is not None else 100.0
        overall_status = "Safe" if att_analysis["overall_meeting_cutoff"] or att_analysis["total_conducted"] <= 0 else (
            "Warning" if overall_att_pct >= overall_cutoff - 5.0 else "Danger"
        )
        total_miss_overall = att_analysis["overall_safe_hours"] or 0
        pred_cgpa = calculate_gpa(gpa_inputs)

        for c in courses:
            if c.exam_date and 0 <= (c.exam_date - today).days <= 7:
                needs_attention_items.append(f"**{c.name}** exam is in **{(c.exam_date - today).days} days** ({c.exam_date.strftime('%b %d')}).")

        # ----------------- 5. SUMMARY METRIC CARDS -----------------
        st.markdown("")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Overall Attendance", f"{overall_att_pct:.1f}%", overall_status)
        m2.metric("Predicted CGPA", f"{pred_cgpa:.2f}"if pred_cgpa is not None else "N/A", f"Scale {scale:.1f}")
        m3.metric("Courses at Risk", f"{courses_at_risk}", "Below cut-off", delta_color="inverse"if courses_at_risk > 0 else "off")
        m4.metric("Can Still Miss", f"{total_miss_overall:g} {u_short}", "Shared safe buffer")

        # ----------------- 6. NEEDS ATTENTION LIST -----------------
        if needs_attention_items:
            st.markdown("---")
            st.markdown("### Needs Attention")
            for item in needs_attention_items[:3]:
                st.write(f"• {item}")

        # ----------------- 7. TODAY'S TASKS & AI BRIEFING -----------------
        st.markdown("---")
        t_col1, t_col2 = st.columns([3, 2])
        with t_col1:
            with st.container(key="today_sticky_note"):
                pending_today = sum(1 for t in today_tasks if t.status != "done")
                total_today = len(today_tasks)
                count_badge = (
                    f"<span style='font-size:12px; font-weight:600; color:#567C8D;'>{pending_today} of {total_today} remaining</span>"
                    if total_today > 0
                    else "<span style='font-size:12px; font-weight:600; color:#567C8D;'>Clear slate</span>"
                )
                st.markdown(
                    f"<div style='display:flex; align-items:baseline; justify-content:space-between; margin-bottom:10px; border-bottom:1px solid #E6EEF5; padding-bottom:8px;'>"
                    f"<span style='font-size:20px; font-weight:700; color:#2F4156; letter-spacing:-0.3px;'>Today's Tasks</span>"
                    f"{count_badge}"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                if not today_tasks:
                    st.caption("No study tasks scheduled for today. Add tasks or generate an AI syllabus plan in the Planner.")
                else:
                    for t in today_tasks:
                        is_done = (t.status == "done")
                        c_name = t.course.name if t.course else "General"
                        strike_title = f"~~{t.title}~~" if is_done else t.title
                        time_hint = f" · {t.start_time}-{t.end_time}" if (getattr(t, "start_time", None) and getattr(t, "end_time", None)) else ""
                        checked = st.checkbox(
                            f"**{strike_title}**  —  *{c_name}* ({t.duration_hours:.1f}h{time_hint})",
                            value=is_done,
                            key=f"today_task_{t.id}"
                        )
                        if checked != is_done:
                            update_task(db, t.id, status="done" if checked else "todo")
                            st.rerun()

        with t_col2:
            st.markdown("### Daily AI Briefing")
            from core.ai_service import AIService
            ai_srv = AIService()

            if "dash_ai_brief"not in st.session_state:
                exam_summary = f"{nearest.name} in {days_left}d"if upcoming_exams else None
                task_titles = [t.title for t in today_tasks]
                st.session_state["dash_ai_brief"] = ai_srv.get_daily_academic_brief(student_name, task_titles, exam_summary, overall_status)

            st.info(st.session_state["dash_ai_brief"])
            if st.button("Refresh AI Advice", key="btn_refresh_dash_brief"):
                exam_summary = f"{nearest.name} in {days_left}d"if upcoming_exams else None
                task_titles = [t.title for t in today_tasks]
                st.session_state["dash_ai_brief"] = ai_srv.get_daily_academic_brief(student_name, task_titles, exam_summary, overall_status)
                st.rerun()

        # ----------------- 8. COURSE OVERVIEW TABLE -----------------
        st.markdown("---")
        st.markdown("### Course Overview")
        df_overview = pd.DataFrame(course_overview_rows)
        st.dataframe(df_overview, use_container_width=True, hide_index=True)

        # ----------------- 9. CHARTS -----------------
        st.markdown("---")
        ch1, ch2 = st.columns(2)
        with ch1:
            fig_att = create_attendance_overview_chart(chart_course_data, target_cutoff=overall_cutoff)
            st.plotly_chart(fig_att, use_container_width=True, config={"displayModeBar": False})

        with ch2:
            fig_gp = create_grade_points_chart(chart_course_data, scale=scale)
            st.plotly_chart(fig_gp, use_container_width=True, config={"displayModeBar": False})

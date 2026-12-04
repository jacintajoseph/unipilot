import datetime
import html
import json
import streamlit as st
import pandas as pd

from database.db import get_db_session
from database.repositories import (
    get_profile, get_settings, get_courses, get_tasks, update_task,
    get_marks_for_course, get_overdue_tasks, backup_tasks_state,
    get_attendance_activities, get_semester_records, get_fixed_commitments,
    delete_fixed_commitment
)
from database.models import Task
from core.attendance import (
    analyze_database_attendance,
    get_attendance_status,
)
from core.grades import (
    evaluate_course_marks_and_performance,
    calculate_semester_summary,
    normalize_grade_table,
)
from core.scheduler import reschedule_overdue_tasks
from core.timezone_utils import ist_today
from components.charts import (
    create_attendance_overview_chart,
    create_grade_points_chart
)
from config import CHRIST_MCA_GRADE_SCALE_4PT

def render_dashboard():
    today = ist_today()

    with get_db_session() as db:
        profile = get_profile(db)
        settings = get_settings(db)
        courses = get_courses(db)
        activities = get_attendance_activities(db)
        overdue_tasks = get_overdue_tasks(db, today)
        today_tasks = get_tasks(db, start_date=today, end_date=today)

        # ----------------- 1. GREETING & PROFILE HEADER -----------------
        student_name = profile.name.strip() if profile.name else "Student"
        prog_label = profile.programme.strip() if getattr(profile, "programme", None) else "student"
        initial_char = html.escape(student_name[0].upper()) if student_name else "S"

        st.markdown(
            f"<div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;'>"
            f"  <div>"
            f"    <div style='font-size:28px; font-weight:800; color:#243447; letter-spacing:-0.6px; line-height:1.1;'>HELLO, {html.escape(student_name.upper())}.</div>"
            f"    <div style='font-size:13px; color:#526B84; margin-top:3px; font-weight:500;'>every day is a new opportunity</div>"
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
        grade_table = normalize_grade_table(
            json.loads(settings.grade_table_json or json.dumps(CHRIST_MCA_GRADE_SCALE_4PT))
        )
        scale = float(settings.cgpa_scale or 4.0)
        prev_records = get_semester_records(db)

        att_analysis = analyze_database_attendance(db)
        u_short = "classes" if att_analysis["unit"] == "classes" else "hrs"
        subj_by_name = {s["name"]: s for s in att_analysis["subjects"] if s["kind"] == "course"}

        courses_at_risk = 0
        course_overview_rows = []
        needs_attention_items = []
        course_evals = []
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
            ev = evaluate_course_marks_and_performance(
                course_name=c.name,
                credits=c.credits,
                assessment_type=getattr(c, "assessment_type", "Theory") or "Theory",
                assessment_config_json=getattr(c, "assessment_config_json", None),
                marks=marks,
                attendance_pct=getattr(c, "portal_attendance_pct", None),
                attendance_marks_override=getattr(c, "attendance_marks_override", None),
                attendance_sync_source=getattr(c, "attendance_sync_source", None) or "pending",
                attendance_synced_at=getattr(c, "attendance_synced_at", None),
                grade_table=grade_table,
                course_id=c.id,
                course_code=getattr(c, "course_code", None),
            )
            course_evals.append(ev)
            has_proj = ev["projected_completed_pct"] is not None
            grade_let = ev["projected_grade"] or "-"
            gp = float(ev["projected_points"] or 0.0)

            course_overview_rows.append({
                "Course Name": c.name,
                "color": c.color or "#2F4156",
                "pct_num": pct if s_info.get("current_pct") is not None else None,
                "Attendance": f"{pct:.1f}%" if s_info.get("current_pct") is not None else "No data",
                "Cut-off": f"{c_cut:.0f}%",
                "Status": "Below cutoff" if status_text == "Recovery required" else status_text,
                "Safe Absences": f"{safe_val:g} {u_short}" if safe_val is not None else "Incomplete",
                "Predicted Grade": f"{grade_let} ({gp:.1f} pts)" if has_proj else "No marks",
                "has_marks": has_proj,
                "safe_val": safe_val,
            })

            chart_course_data.append({
                "name": c.name,
                "percentage": pct,
                "color": c.color,
                "grade_points": gp if has_proj else 0.0
            })

        overall_att_pct = att_analysis["overall_pct"] if att_analysis["overall_pct"] is not None else 100.0
        overall_status = "Safe" if att_analysis["overall_meeting_cutoff"] or att_analysis["total_conducted"] <= 0 else (
            "Warning" if overall_att_pct >= overall_cutoff - 5.0 else "Danger"
        )
        total_miss_overall = att_analysis["overall_safe_hours"] or 0
        sem_summary = calculate_semester_summary(
            course_evals,
            previous_semester_records=prev_records,
            fallback_prev_cgpa=getattr(profile, "previous_cgpa", None),
            fallback_prev_credits=getattr(profile, "previous_credits", None),
        )
        pred_cgpa = sem_summary["overall_cgpa"] if sem_summary["overall_cgpa"] is not None else sem_summary["projected_sgpa"]

        for c in courses:
            if c.exam_date and 0 <= (c.exam_date - today).days <= 7:
                needs_attention_items.append(f"**{c.name}** exam is in **{(c.exam_date - today).days} days** ({c.exam_date.strftime('%b %d')}).")

        course_name_by_id = {c.id: c.name for c in courses}
        all_fixed_commitments = get_fixed_commitments(db)
        assignment_deadlines = [
            fc for fc in all_fixed_commitments
            if str(getattr(fc, "commitment_type", "") or "").lower() == "assignment" and fc.date is not None
        ]
        assignment_deadlines.sort(key=lambda x: (x.date, x.start_time or "23:59"))
        upcoming_deadlines = [fc for fc in assignment_deadlines if fc.date >= today]
        for dl in upcoming_deadlines:
            d_left = (dl.date - today).days
            if d_left <= 3:
                dl_cname = course_name_by_id.get(dl.course_id, "General") if dl.course_id else "General"
                when_txt = "today" if d_left == 0 else ("tomorrow" if d_left == 1 else f"in {d_left} days")
                needs_attention_items.append(
                    f"**{dl.title}** ({dl_cname}) deadline is due **{when_txt}** ({dl.date.strftime('%b %d')})."
                )

        # ----------------- 5. SUMMARY METRIC CARDS (OUTLINED WITH RINGS) -----------------
        def _ring_svg(pct_val: float) -> str:
            clamped = max(0.0, min(100.0, float(pct_val)))
            circ = 100.53
            offset = circ * (1.0 - clamped / 100.0)
            return (
                "<svg width='44' height='44' viewBox='0 0 40 40' style='flex-shrink:0;'>"
                "<circle cx='20' cy='20' r='16' fill='none' stroke='#DCE5EE' stroke-width='4.5'></circle>"
                f"<circle cx='20' cy='20' r='16' fill='none' stroke='#2B3E54' stroke-width='4.5' stroke-linecap='round' "
                f"stroke-dasharray='{circ:.2f}' stroke-dashoffset='{offset:.2f}' transform='rotate(-90 20 20)'></circle>"
                "</svg>"
            )

        att_ring = _ring_svg(overall_att_pct)
        gpa_pct = ((pred_cgpa / scale) * 100.0) if (pred_cgpa is not None and scale > 0) else 0.0
        gpa_ring = _ring_svg(gpa_pct)
        cgpa_disp = f"{pred_cgpa:.2f}" if pred_cgpa is not None else "N/A"
        card_box = "background:#FAF9F6; border:1.5px solid #2B3E54; border-radius:16px; padding:14px 16px; min-height:102px; display:flex; justify-content:space-between; align-items:center;"

        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.markdown(
                f"<div style='{card_box}'>"
                f"  <div>"
                f"    <div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.5px;'>Attendance</div>"
                f"    <div style='font-size:26px; font-weight:800; color:#243447; margin:2px 0;'>{overall_att_pct:.1f}%</div>"
                f"    <div style='font-size:11.5px; color:#526B84; font-weight:600;'>{html.escape(overall_status)}</div>"
                f"  </div>"
                f"  {att_ring}"
                f"</div>",
                unsafe_allow_html=True,
            )
        with m2:
            st.markdown(
                f"<div style='{card_box}'>"
                f"  <div>"
                f"    <div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.5px;'>Predicted CGPA</div>"
                f"    <div style='font-size:26px; font-weight:800; color:#243447; margin:2px 0;'>{cgpa_disp}</div>"
                f"    <div style='font-size:11.5px; color:#526B84; font-weight:600;'>Scale {scale:.1f}</div>"
                f"  </div>"
                f"  {gpa_ring}"
                f"</div>",
                unsafe_allow_html=True,
            )
        with m3:
            st.markdown(
                f"<div style='{card_box}'>"
                f"  <div>"
                f"    <div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.5px;'>Courses at Risk</div>"
                f"    <div style='font-size:26px; font-weight:800; color:#243447; margin:2px 0;'>{courses_at_risk}</div>"
                f"    <div style='font-size:11.5px; color:#526B84; font-weight:600;'>Below cut-off</div>"
                f"  </div>"
                f"</div>",
                unsafe_allow_html=True,
            )
        with m4:
            st.markdown(
                f"<div style='{card_box}'>"
                f"  <div>"
                f"    <div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.5px;'>Can Still Miss</div>"
                f"    <div style='font-size:26px; font-weight:800; color:#243447; margin:2px 0;'>{total_miss_overall:g} {u_short}</div>"
                f"    <div style='font-size:11.5px; color:#526B84; font-weight:600;'>Shared safe buffer</div>"
                f"  </div>"
                f"</div>",
                unsafe_allow_html=True,
            )

        # ----------------- 6. NEEDS ATTENTION LIST -----------------
        if needs_attention_items:
            st.markdown("")
            st.markdown("<div style='font-size:14px; font-weight:700; color:#243447; margin-top:6px;'>NEEDS ATTENTION</div>", unsafe_allow_html=True)
            for item in needs_attention_items[:3]:
                st.write(f"• {item}")

        # ----------------- 7. TODAY'S TASKS, AI BRIEFING & MINI-CALENDAR -----------------
        st.markdown("")
        t_col1, t_col2 = st.columns([3, 2])
        with t_col1:
            pending_today = sum(1 for t in today_tasks if t.status != "done")
            total_today = len(today_tasks)
            count_text = f"{pending_today} of {total_today} remaining" if total_today > 0 else "Clear slate"
            st.markdown(
                f"<div style='margin-bottom:10px;'>"
                f"  <div style='font-size:16px; font-weight:800; color:#243447; letter-spacing:0.2px;'>TODAY'S TASKS</div>"
                f"  <div style='font-size:12px; color:#526B84; font-weight:500;'>{count_text}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if not today_tasks:
                st.info("No study tasks scheduled for today. Add tasks or generate a plan in the Planner.")
            else:
                for idx, t in enumerate(today_tasks):
                    is_done = (t.status == "done")
                    is_navy = (idx % 2 == 1)
                    pill_key = f"dash_task_navy_{t.id}" if is_navy else f"dash_task_blue_{t.id}"
                    c_name = t.course.name if t.course else "General"
                    strike_title = f"~~{t.title}~~" if is_done else t.title
                    time_hint = f" · {t.start_time}-{t.end_time}" if (getattr(t, "start_time", None) and getattr(t, "end_time", None)) else ""
                    dur_fg = "#FFFFFF" if is_navy else "#243447"
                    dur_brd = "rgba(255,255,255,0.45)" if is_navy else "rgba(36,52,71,0.35)"

                    with st.container(key=pill_key):
                        p_col1, p_col2 = st.columns([5, 1.1])
                        with p_col1:
                            checked = st.checkbox(
                                f"**{strike_title}**  \n*{c_name}{time_hint}*",
                                value=is_done,
                                key=f"today_task_{t.id}",
                            )
                            if checked != is_done:
                                update_task(db, t.id, status="done" if checked else "todo")
                                st.rerun()
                        with p_col2:
                            st.markdown(
                                f"<div style='display:flex; justify-content:flex-end; align-items:center; height:100%; padding-top:4px;'>"
                                f"<span style='border:1px solid {dur_brd}; color:{dur_fg}; font-size:12px; font-weight:700; padding:3px 9px; border-radius:8px; white-space:nowrap;'>"
                                f"{t.duration_hours:.1f}h</span></div>",
                                unsafe_allow_html=True,
                            )

            # Assignment Deadlines Section
            st.markdown(
                "<div style='margin-top:18px; margin-bottom:8px; display:flex; justify-content:space-between; align-items:baseline;'>"
                "  <div>"
                "    <div style='font-size:16px; font-weight:800; color:#243447; letter-spacing:0.2px;'>UPCOMING DEADLINES</div>"
                f"    <div style='font-size:12px; color:#526B84; font-weight:500;'>{len(upcoming_deadlines)} assignment deadline{'s' if len(upcoming_deadlines) != 1 else ''}</div>"
                "  </div>"
                "</div>",
                unsafe_allow_html=True,
            )
            if not upcoming_deadlines:
                st.caption("No upcoming assignment deadlines. Add assignment deadlines in the Planner.")
            else:
                for dl in upcoming_deadlines[:6]:
                    d_left = (dl.date - today).days
                    dl_cname = course_name_by_id.get(dl.course_id, "General") if dl.course_id else "General"
                    due_badge = "Due Today" if d_left == 0 else ("Tomorrow" if d_left == 1 else f"In {d_left}d")
                    badge_bg = "#FEE2E2" if d_left == 0 else ("#FEF3C7" if d_left <= 3 else "#E9F1F7")
                    badge_fg = "#991B1B" if d_left == 0 else ("#92400E" if d_left <= 3 else "#243447")
                    due_t_txt = f" · {dl.start_time}" if dl.start_time else ""
                    notes_txt = f" — {dl.description}" if dl.description else ""
                    with st.container(key=f"outlined_card_dash_dl_{dl.id}"):
                        dlc1, dlc2, dlc3 = st.columns([3.8, 1.4, 0.9])
                        with dlc1:
                            st.markdown(
                                f"<div style='font-size:14px; font-weight:700; color:#243447;'>{html.escape(dl.title)}</div>"
                                f"<div style='font-size:12px; color:#526B84;'>{html.escape(dl_cname)} · {dl.date.strftime('%b %d, %Y')}{html.escape(due_t_txt)}{html.escape(notes_txt)}</div>",
                                unsafe_allow_html=True,
                            )
                        with dlc2:
                            st.markdown(
                                f"<div style='padding-top:4px; text-align:right;'>"
                                f"<span style='display:inline-block; background:{badge_bg}; color:{badge_fg}; font-size:11.5px; font-weight:700; padding:3px 9px; border-radius:999px;'>{due_badge}</span>"
                                f"</div>",
                                unsafe_allow_html=True,
                            )
                        with dlc3:
                            if st.button("Done", key=f"dash_done_dl_{dl.id}", use_container_width=True):
                                delete_fixed_commitment(db, dl.id)
                                st.toast(f"Completed deadline '{dl.title}'")
                                st.rerun()

        with t_col2:
            from core.ai_service import AIService
            ai_srv = AIService()
            if "dash_ai_brief" not in st.session_state:
                exam_summary = f"{nearest.name} in {days_left}d" if upcoming_exams else None
                task_titles = [t.title for t in today_tasks]
                st.session_state["dash_ai_brief"] = ai_srv.get_daily_academic_brief(student_name, task_titles, exam_summary, overall_status)

            with st.container(key="dash_ai_card"):
                brief_html = html.escape(str(st.session_state["dash_ai_brief"]))
                st.markdown(
                    f"<div style='font-size:12px; font-weight:800; color:#FFFFFF; text-transform:uppercase; letter-spacing:0.6px; margin-bottom:8px;'>DAILY AI BRIEFING</div>"
                    f"<div style='font-size:13px; color:#E7EFF6; line-height:1.5; margin-bottom:12px;'>{brief_html}</div>",
                    unsafe_allow_html=True,
                )
                if st.button("Refresh AI Advice", key="btn_refresh_dash_brief"):
                    exam_summary = f"{nearest.name} in {days_left}d" if upcoming_exams else None
                    task_titles = [t.title for t in today_tasks]
                    st.session_state["dash_ai_brief"] = ai_srv.get_daily_academic_brief(student_name, task_titles, exam_summary, overall_status)
                    st.rerun()

        # ----------------- 8. COURSE OVERVIEW TABLE -----------------
        st.markdown("---")
        st.markdown("### Course Overview")
        status_styles = {
            "Safe": ("#1E5F3E", "#DCEBE3", "#B5D6C3"),
            "Warning": ("#8A5300", "#F8EBD8", "#EAD1AE"),
            "Below cutoff": ("#991B1B", "#F8E5E7", "#EABEC3"),
            "Insufficient data": ("#4B4270", "#E9E3FA", "#D3C8F2"),
        }
        ov_rows_html = []
        for idx, row in enumerate(course_overview_rows):
            row_bg = "#FFFFFF" if idx % 2 == 0 else "#F7FAFD"
            st_lbl = row["Status"]
            st_fg, st_bg, st_brd = status_styles.get(st_lbl, ("#2F4156", "#E9F1F7", "#C8D9E6"))

            pct_num = row["pct_num"]
            bar_color = "#2F4156" if st_lbl == "Safe" else ("#D97706" if st_lbl == "Warning" else "#DC2626")
            bar_w = max(0.0, min(100.0, float(pct_num))) if pct_num is not None else 0.0
            bar_html = (
                f"<div style='background:#E5EFF6; height:5px; width:74px; border-radius:999px; margin-top:4px; overflow:hidden;'>"
                f"<div style='background:{bar_color}; width:{bar_w:.1f}%; height:100%; border-radius:999px;'></div>"
                f"</div>"
                if pct_num is not None else ""
            )

            grade_cell = (
                f"<span style='display:inline-block; background:#E9E3FA; color:#2F4156; border:1px solid #D3C8F2; "
                f"font-size:12px; font-weight:700; padding:2px 9px; border-radius:999px;'>{html.escape(row['Predicted Grade'])}</span>"
                if row["has_marks"]
                else f"<span style='color:#8FA9BA; font-size:12.5px;'>No marks</span>"
            )

            safe_val = row["safe_val"]
            safe_cell = (
                f"<span style='display:inline-block; background:#E9F1F7; color:#2F4156; border:1px solid #C8D9E6; "
                f"font-size:12px; font-weight:700; padding:2px 8px; border-radius:999px;'>{html.escape(row['Safe Absences'])}</span>"
                if (safe_val is not None and safe_val > 0)
                else f"<span style='color:#567C8D; font-weight:600;'>{html.escape(row['Safe Absences'])}</span>"
            )

            ov_rows_html.append(
                f"<tr style='background:{row_bg}; border-top:1px solid #E5EFF6;'>"
                f"<td style='padding:11px 14px; font-weight:700; color:#2F4156;'>"
                f"<span style='display:inline-block; width:9px; height:9px; border-radius:50%; background:{html.escape(row['color'])}; margin-right:8px;'></span>"
                f"{html.escape(row['Course Name'])}</td>"
                f"<td style='padding:11px 14px; font-weight:700; color:#2F4156;'>{html.escape(row['Attendance'])}{bar_html}</td>"
                f"<td style='padding:11px 14px; color:#567C8D; font-weight:600;'>{html.escape(row['Cut-off'])}</td>"
                f"<td style='padding:11px 14px;'>"
                f"<span style='display:inline-block; background:{st_bg}; color:{st_fg}; border:1px solid {st_brd}; "
                f"font-size:12px; font-weight:700; padding:3px 10px; border-radius:999px;'>{html.escape(st_lbl)}</span>"
                f"</td>"
                f"<td style='padding:11px 14px;'>{safe_cell}</td>"
                f"<td style='padding:11px 14px;'>{grade_cell}</td>"
                f"</tr>"
            )

        overview_table_html = (
            "<div style='background:#FFFFFF; border:1px solid #C8D9E6; border-radius:12px; overflow-x:auto; "
            "box-shadow:0 2px 8px rgba(47, 65, 86, 0.05);'>"
            "<table style='width:100%; border-collapse:collapse; font-size:13.5px;'>"
            "<thead>"
            "<tr style='background:#2F4156; color:#FFFFFF; font-size:11.5px; text-transform:uppercase; letter-spacing:0.5px;'>"
            "<th style='padding:11px 14px; text-align:left; font-weight:700;'>Course Name</th>"
            "<th style='padding:11px 14px; text-align:left; font-weight:700;'>Attendance</th>"
            "<th style='padding:11px 14px; text-align:left; font-weight:700;'>Cut-off</th>"
            "<th style='padding:11px 14px; text-align:left; font-weight:700;'>Status</th>"
            "<th style='padding:11px 14px; text-align:left; font-weight:700;'>Safe Absences</th>"
            "<th style='padding:11px 14px; text-align:left; font-weight:700;'>Predicted Grade</th>"
            "</tr>"
            "</thead>"
            f"<tbody>{''.join(ov_rows_html)}</tbody>"
            "</table>"
            "</div>"
        )
        st.markdown(overview_table_html, unsafe_allow_html=True)

        # ----------------- 9. CHARTS -----------------
        st.markdown("---")
        ch1, ch2 = st.columns(2)
        with ch1:
            fig_att = create_attendance_overview_chart(chart_course_data, target_cutoff=overall_cutoff)
            st.plotly_chart(fig_att, use_container_width=True, config={"displayModeBar": False})

        with ch2:
            fig_gp = create_grade_points_chart(chart_course_data, scale=scale)
            st.plotly_chart(fig_gp, use_container_width=True, config={"displayModeBar": False})

import datetime
import html
import streamlit as st
from database.db import get_db_session
from database.repositories import (
    get_courses,
    update_course,
    get_settings,
    get_attendance_activities,
    create_attendance_activity,
    update_attendance_activity,
    delete_attendance_activity,
    get_attendance_sessions,
    create_attendance_session,
    update_attendance_session,
    delete_attendance_session,
    get_profile,
)
from components.reusable_widgets import render_top_header
from core.attendance import (
    analyze_database_attendance,
    simulate_attendance_scenario,
)
from components.charts import create_subject_vs_cutoff_chart


def _fmt_u(val, unit_short: str) -> str:
    if val is None:
        return "Incomplete"
    v = float(val)
    num = f"{int(round(v))}" if abs(v - round(v)) < 1e-6 else f"{v:.1f}"
    return f"{num} {unit_short}"


def _compact_status(subj: dict) -> tuple:
    raw = subj.get("status", "Safe")
    label = "Below cutoff" if raw == "Recovery required" else raw
    palette = {
        "Safe": ("#1E5F3E", "#DCEBE3", "#B5D6C3"),
        "Warning": ("#8A5300", "#F8EBD8", "#EAD1AE"),
        "Below cutoff": ("#991B1B", "#F8E5E7", "#EABEC3"),
        "Insufficient data": ("#4B4270", "#E9E3FA", "#D3C8F2"),
    }
    fg, bg, border = palette.get(label, ("#2F4156", "#E5EFF6", "#C8D9E6"))
    return label, fg, bg, border


def _card_b_status_text(analysis: dict) -> str:
    status = str(analysis.get("agg_recovery_status", ""))
    if status.startswith("Already meeting"):
        return "Already meeting target"
    if status.startswith("Recovery impossible") or not analysis.get("agg_recovery_possible", True):
        return "Recovery impossible"
    return "Recovery required"


def _status_summary_message(analysis: dict, unit_singular: str, unit_plural: str) -> tuple:
    overall_cutoff = analysis["overall_cutoff_pct"]
    if analysis["total_conducted"] <= 0:
        return "Record attended and conducted sessions to compute your attendance standing.", "info"

    if analysis["overall_meeting_cutoff"]:
        safe_h = float(analysis["overall_safe_hours"] or 0.0)
        safe_lbl = _fmt_u(safe_h, unit_singular if abs(safe_h - 1.0) < 1e-6 else unit_plural)
        below_any = any(s["conducted"] > 0 and not s["meeting_cutoff"] for s in analysis["subjects"])
        if below_any:
            return (
                f"Aggregate meets {overall_cutoff:.0f}%, but one or more subjects remain below cutoff. "
                f"Overall shared buffer is {safe_lbl}, subject to subject-wise limits.",
                "warning",
            )
        if safe_h > 0:
            return (
                f"You are meeting both attendance requirements. You can safely miss {safe_lbl}, subject to the subject-wise limits.",
                "success",
            )
        return (
            f"You are meeting the {overall_cutoff:.0f}% target with zero shared absence margin remaining.",
            "warning",
        )

    req_h = analysis["hours_required_for_aggregate"]
    if req_h is None or not analysis["agg_recovery_possible"]:
        return (
            f"Current aggregate ({analysis['overall_pct']:.1f}%) cannot reach {overall_cutoff:.0f}% within known remaining {unit_plural}.",
            "danger",
        )
    req_word = unit_singular if req_h == 1 else unit_plural
    return (
        f"Attend the next {req_h} {req_word} without absence to reach your {overall_cutoff:.0f}% aggregate target.",
        "warning",
    )


def render_attendance():
    with get_db_session() as db:
        profile = get_profile(db)
        render_top_header("ATTENDANCE", profile=profile)
        settings = get_settings(db)
        courses = get_courses(db)
        activities = get_attendance_activities(db)
        sessions = get_attendance_sessions(db, include_cancelled=True)

        analysis = analyze_database_attendance(db)
        unit = analysis["unit"]
        u_short = "classes" if unit == "classes" else "hrs"
        u_singular = "class" if unit == "classes" else "hour"
        u_plural = "classes" if unit == "classes" else "hours"
        u_title = "Classes" if unit == "classes" else "Hours"
        overall_cutoff = analysis["overall_cutoff_pct"]
        default_subj_cutoff = analysis.get("default_subject_cutoff_pct", 75.0)

        if courses or activities:
            # -----------------------------------------------------------------
            # 1. TOP SUMMARY — ONLY 3 CARDS IN ONE ROW
            # -----------------------------------------------------------------
            agg_pct = analysis["overall_pct"]
            agg_val = f"{agg_pct:.1f}%" if agg_pct is not None else "No Data"
            agg_sub = (
                f"{analysis['total_attended']:g} / {analysis['total_conducted']:g} {u_short} &middot; Target {overall_cutoff:.0f}%"
                if agg_pct is not None
                else f"0 / 0 {u_short} &middot; Target {overall_cutoff:.0f}%"
            )

            req_h = analysis["hours_required_for_aggregate"]
            card2_status = _card_b_status_text(analysis)
            if analysis["total_conducted"] <= 0:
                card2_val = "0"
                card2_sub = "No conducted records"
            elif req_h is None:
                card2_val = "Impossible"
                card2_sub = card2_status
            else:
                card2_val = f"{req_h} {u_short}"
                card2_sub = card2_status

            safe_h = analysis["overall_safe_hours"]
            if analysis["total_conducted"] <= 0:
                card3_val = "0"
                card3_sub = "No conducted records"
            elif not analysis["overall_meeting_cutoff"]:
                card3_val = f"0 {u_short}"
                card3_sub = "Zero until aggregate recovers"
            else:
                card3_val = _fmt_u(safe_h, u_short)
                card3_sub = (
                    "Immediate cap (incomplete totals)"
                    if analysis["has_incomplete_timetable"]
                    else "Shared safe allowance"
                )

            c2_accent = "#1E5F3E" if analysis["overall_meeting_cutoff"] else ("#991B1B" if not analysis["agg_recovery_possible"] else "#8A5300")
            c2_bg = "#DCEBE3" if analysis["overall_meeting_cutoff"] else ("#F8E5E7" if not analysis["agg_recovery_possible"] else "#F8EBD8")
            c3_bg = "#E9E3FA" if (analysis["overall_meeting_cutoff"] and (safe_h or 0) > 0) else "#F8EBD8"

            c1, c2, c3 = st.columns(3)
            card_css = (
                "background:#FAF9F6; border:1.5px solid #2B3E54; border-radius:16px; "
                "padding:14px 16px; min-height:106px;"
            )
            ring_pct = float(agg_pct) if agg_pct is not None else 0.0
            circ = 100.53
            offset = circ * (1.0 - max(0.0, min(100.0, ring_pct)) / 100.0)
            att_ring_svg = (
                "<svg width='44' height='44' viewBox='0 0 40 40' style='flex-shrink:0;'>"
                "<circle cx='20' cy='20' r='16' fill='none' stroke='#DCE5EE' stroke-width='4.5'></circle>"
                f"<circle cx='20' cy='20' r='16' fill='none' stroke='#2B3E54' stroke-width='4.5' stroke-linecap='round' "
                f"stroke-dasharray='{circ:.2f}' stroke-dashoffset='{offset:.2f}' transform='rotate(-90 20 20)'></circle>"
                "</svg>"
            )
            with c1:
                st.markdown(
                    f"<div style='{card_css} display:flex; justify-content:space-between; align-items:center;'>"
                    f"  <div>"
                    f"    <div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.4px;'>Current Aggregate Attendance</div>"
                    f"    <div style='font-size:26px; font-weight:800; color:#243447; margin:4px 0 2px 0;'>{agg_val}</div>"
                    f"    <div style='font-size:12px; color:#526B84;'>{agg_sub}</div>"
                    f"  </div>"
                    f"  {att_ring_svg}"
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with c2:
                st.markdown(
                    f"<div style='{card_css}'>"
                    f"<div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.4px;'>{u_title} to Reach {overall_cutoff:.0f}%</div>"
                    f"<div style='font-size:26px; font-weight:800; color:#243447; margin:4px 0 4px 0;'>{card2_val}</div>"
                    f"<span style='display:inline-block; background:{c2_bg}; color:{c2_accent}; font-size:11.5px; font-weight:700; padding:2px 8px; border-radius:999px;'>{card2_status}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with c3:
                st.markdown(
                    f"<div style='{card_css}'>"
                    f"<div style='font-size:11px; font-weight:700; color:#526B84; text-transform:uppercase; letter-spacing:0.4px;'>Overall Safe {u_title} to Miss</div>"
                    f"<div style='font-size:26px; font-weight:800; color:#243447; margin:4px 0 4px 0;'>{card3_val}</div>"
                    f"<span style='display:inline-block; background:{c3_bg}; color:#243447; font-size:11.5px; font-weight:600; padding:2px 8px; border-radius:999px;'>{card3_sub}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

            if analysis["has_incomplete_timetable"] and analysis["included_subjects_count"] > 0:
                missing_str = html.escape(", ".join(analysis["incomplete_subjects"]))
                st.markdown(
                    f"<div style='margin-top:8px; padding:7px 12px; background:#F8EBD8; border:1px solid #EAD1AE; border-radius:8px; font-size:12px; color:#7A4900;'>"
                    f"<b>Incomplete timetable data:</b> Expected total {u_plural} unset for {missing_str}."
                    f"</div>",
                    unsafe_allow_html=True,
                )

            # -----------------------------------------------------------------
            # 2. COMPACT ATTENDANCE STATUS MESSAGE
            # -----------------------------------------------------------------
            msg_text, msg_kind = _status_summary_message(analysis, u_singular, u_plural)
            msg_palette = {
                "success": ("#DCEBE3", "#1E5F3E", "#B5D6C3"),
                "warning": ("#F8EBD8", "#7A4900", "#EAD1AE"),
                "danger": ("#F8E5E7", "#991B1B", "#EABEC3"),
                "info": ("#E9E3FA", "#2F4156", "#C8D9E6"),
            }
            mbg, mfg, mbrd = msg_palette[msg_kind]
            st.markdown(
                f"<div style='margin:8px 0 14px 0; padding:9px 14px; background:{mbg}; border:1px solid {mbrd}; border-radius:8px; font-size:13px; font-weight:600; color:{mfg};'>"
                f"{html.escape(msg_text)}"
                f"</div>",
                unsafe_allow_html=True,
            )

            # -----------------------------------------------------------------
            # 3. INDIVIDUAL SUBJECT ATTENDANCE BREAKDOWN (ONE CLEAN TABLE)
            # -----------------------------------------------------------------
            st.markdown(
                "<div style='font-size:15px; font-weight:700; color:#2F4156; margin:4px 0 6px 0;'>Subject Attendance Breakdown</div>",
                unsafe_allow_html=True,
            )

            rows_html = []
            for s in analysis["subjects"]:
                st_label, st_fg, st_bg, st_brd = _compact_status(s)
                pct_str = f"{s['current_pct']:.1f}%" if s["current_pct"] is not None else "No data"
                rem_str = _fmt_u(s["remaining_units"], u_short) if s["has_expected_data"] else "Unset"
                safe_str = _fmt_u(s["actual_safe_absences"], u_short) if s["actual_safe_absences"] is not None else "Incomplete"
                scope_note = "" if s["include_in_overall"] else " <span style='font-size:11px; color:#567C8D;'>(Standalone)</span>"

                rec_line = ""
                if s["conducted"] > 0 and not s["meeting_cutoff"]:
                    if s["has_expected_data"] and s["must_attend_remaining"] is not None:
                        rec_txt = f"Attend {s['must_attend_remaining']} of {s['remaining_units']:g} remaining {u_plural} to reach {s['cutoff_pct']:.0f}%."
                    elif s["has_expected_data"] and s["recovery_possible"] is False:
                        rec_txt = f"Cannot reach {s['cutoff_pct']:.0f}% within remaining {s['remaining_units']:g} {u_plural} (max {s['projected_attend_all_pct']:.1f}%)."
                    elif s["must_attend_consecutive_now"]:
                        rec_txt = f"Attend next {s['must_attend_consecutive_now']} consecutive {u_plural} to reach {s['cutoff_pct']:.0f}%."
                    else:
                        rec_txt = ""
                    if rec_txt:
                        rec_line = f"<div style='font-size:11.5px; color:#991B1B; margin-top:3px;'>{html.escape(rec_txt)}</div>"

                rows_html.append(
                    f"<tr style='border-top:1px solid #E5EFF6;'>"
                    f"<td style='padding:9px 10px; font-weight:600; color:#2F4156;'>{html.escape(s['name'])}{scope_note}{rec_line}</td>"
                    f"<td style='padding:9px 10px; text-align:right; color:#2F4156;'>{s['attended']:g} / {s['conducted']:g} {u_short}</td>"
                    f"<td style='padding:9px 10px; text-align:right; font-weight:700; color:#2F4156;'>{pct_str}</td>"
                    f"<td style='padding:9px 10px; text-align:right; color:#567C8D;'>{s['cutoff_pct']:.0f}%</td>"
                    f"<td style='padding:9px 10px; text-align:right; color:#567C8D;'>{rem_str}</td>"
                    f"<td style='padding:9px 10px; text-align:right; font-weight:600; color:#2F4156;'>{safe_str}</td>"
                    f"<td style='padding:9px 10px; text-align:center;'>"
                    f"<span style='display:inline-block; background:{st_bg}; color:{st_fg}; border:1px solid {st_brd}; font-size:11.5px; font-weight:700; padding:2px 9px; border-radius:999px; white-space:nowrap;'>{st_label}</span>"
                    f"</td>"
                    f"</tr>"
                )

            table_html = (
                "<div style='background:#FAF9F6; border:1.5px solid #2B3E54; border-radius:14px; overflow:hidden; margin-bottom:12px;'>"
                "<table style='width:100%; border-collapse:collapse; font-size:13px;'>"
                "<thead>"
                "<tr style='background:#EFEFEB; color:#243447; font-size:11.5px; text-transform:uppercase; letter-spacing:0.4px; border-bottom:1.5px solid #2B3E54;'>"
                "<th style='padding:9px 10px; text-align:left;'>Subject</th>"
                "<th style='padding:9px 10px; text-align:right;'>Attended / Conducted</th>"
                "<th style='padding:9px 10px; text-align:right;'>Current %</th>"
                "<th style='padding:9px 10px; text-align:right;'>Cutoff</th>"
                "<th style='padding:9px 10px; text-align:right;'>Remaining</th>"
                "<th style='padding:9px 10px; text-align:right;'>Actual Safe</th>"
                "<th style='padding:9px 10px; text-align:center;'>Status</th>"
                "</tr>"
                "</thead>"
                f"<tbody>{''.join(rows_html)}</tbody>"
                "</table>"
                "</div>"
            )
            st.markdown(table_html, unsafe_allow_html=True)
        else:
            st.info("No courses or attendance activities added yet. Use the manager below or add courses on the Courses page.")

        # Compact Editor Expander (preserves full existing edit & session capabilities)
        with st.expander("Edit Attendance Counters, Extracurriculars & Sessions", expanded=False):
            if courses:
                st.markdown("**Enrolled Courses**")
                for c in courses:
                    c_cutoff = float(c.cutoff_pct if c.cutoff_pct is not None else default_subj_cutoff)
                    col_name, col_att, col_held, col_exp, col_cut, col_save = st.columns([2.5, 1.4, 1.4, 1.5, 1.4, 1.1])
                    with col_name:
                        st.markdown(f"<span style='color:{c.color}; font-weight:700;'>{c.name}</span>", unsafe_allow_html=True)
                    with col_att:
                        att_val = st.number_input("Attended", min_value=0, max_value=500, value=int(c.attended_classes), key=f"att_{c.id}")
                    with col_held:
                        held_val = st.number_input("Held", min_value=0, max_value=500, value=int(c.held_classes), key=f"held_{c.id}")
                    with col_exp:
                        exp_val = st.number_input("Expected", min_value=0, max_value=500, value=int(c.total_classes_expected or 0), key=f"exp_{c.id}")
                    with col_cut:
                        cut_val = st.number_input("Cutoff %", min_value=50.0, max_value=100.0, value=c_cutoff, step=1.0, key=f"cut_{c.id}")
                    with col_save:
                        st.write("")
                        if st.button("Save", key=f"save_att_{c.id}"):
                            if att_val > held_val:
                                st.error(f"Attended ({att_val}) cannot exceed held ({held_val}).")
                            elif exp_val > 0 and held_val > exp_val:
                                st.error(f"Held ({held_val}) cannot exceed expected ({exp_val}).")
                            else:
                                update_course(
                                    db,
                                    course_id=c.id,
                                    attended_classes=att_val,
                                    held_classes=held_val,
                                    total_classes_expected=exp_val if exp_val > 0 else None,
                                    cutoff_pct=cut_val,
                                )
                                st.toast(f"Saved attendance for {c.name}")
                                st.rerun()

            if activities:
                st.markdown("**Other Courses & Extracurriculars**")
                for act in activities:
                    ac1, ac2, ac3, ac4, ac5, ac6 = st.columns([2.5, 1.4, 1.4, 1.5, 1.1, 1.1])
                    with ac1:
                        st.markdown(f"**{act.name}**")
                        st.caption(f"{act.category} | {'Overall' if act.include_in_overall else 'Standalone'}")
                    with ac2:
                        a_att = st.number_input("Attended", min_value=0, max_value=500, value=int(act.attended_classes), key=f"act_att_{act.id}")
                    with ac3:
                        a_held = st.number_input("Held", min_value=0, max_value=500, value=int(act.held_classes), key=f"act_held_{act.id}")
                    with ac4:
                        a_exp = st.number_input("Expected", min_value=0, max_value=500, value=int(act.total_classes_expected or 0), key=f"act_exp_{act.id}")
                    with ac5:
                        st.write("")
                        if st.button("Save", key=f"save_act_{act.id}"):
                            if a_att > a_held:
                                st.error("Attended cannot exceed held.")
                            elif a_exp > 0 and a_held > a_exp:
                                st.error("Held cannot exceed expected.")
                            else:
                                update_attendance_activity(
                                    db,
                                    activity_id=act.id,
                                    attended_classes=a_att,
                                    held_classes=a_held,
                                    total_classes_expected=a_exp if a_exp > 0 else None,
                                )
                                st.toast(f"Saved {act.name}")
                                st.rerun()
                    with ac6:
                        st.write("")
                        if st.button("Delete", key=f"del_act_{act.id}"):
                            delete_attendance_activity(db, act.id)
                            st.rerun()

            with st.form("add_attendance_activity_form", clear_on_submit=True):
                st.markdown("**Add Attendance-Only Activity**")
                ac1, ac2, ac3 = st.columns([2.5, 1.5, 1.2])
                with ac1:
                    act_name = st.text_input("Activity Name *", placeholder="e.g. NSS, Mentoring")
                with ac2:
                    act_cat = st.selectbox("Category", ["Extracurricular", "Other Course", "Lab / Workshop"])
                with ac3:
                    act_cutoff = st.number_input("Cut-off (%)", min_value=50.0, max_value=100.0, value=float(default_subj_cutoff), step=1.0)
                ac4, ac5, ac6, ac7 = st.columns([1.2, 1.2, 1.4, 2.2])
                with ac4:
                    act_att = st.number_input("Attended", min_value=0, max_value=500, value=0)
                with ac5:
                    act_held = st.number_input("Held", min_value=0, max_value=500, value=0)
                with ac6:
                    act_exp = st.number_input("Expected (0=unset)", min_value=0, max_value=500, value=0)
                with ac7:
                    st.write("")
                    act_inc = st.checkbox("Include in Overall Aggregate", value=True)
                if st.form_submit_button("Add Activity", type="primary"):
                    clean_name = act_name.strip()
                    if not clean_name:
                        st.error("Please enter a name.")
                    elif act_att > act_held:
                        st.error("Attended cannot exceed held.")
                    elif act_exp > 0 and act_held > act_exp:
                        st.error("Held cannot exceed expected.")
                    elif any(a.name.lower() == clean_name.lower() for a in activities) or any(c.name.lower() == clean_name.lower() for c in courses):
                        st.error(f"'{clean_name}' already exists.")
                    else:
                        create_attendance_activity(
                            db,
                            name=clean_name,
                            category=act_cat,
                            attended_classes=act_att,
                            held_classes=act_held,
                            total_classes_expected=act_exp if act_exp > 0 else None,
                            cutoff_pct=act_cutoff,
                            include_in_overall=act_inc,
                        )
                        st.rerun()

            if courses or activities:
                st.markdown("**Scheduled / Cancelled / Variable-Duration Sessions**")
                target_map = {f"{c.name} (Course)": ("course", c.id) for c in courses}
                for a in activities:
                    target_map[f"{a.name} ({a.category})"] = ("activity", a.id)
                with st.form("add_att_session_form", clear_on_submit=True):
                    sc1, sc2, sc3, sc4, sc5 = st.columns([2.2, 1.4, 1.0, 1.2, 1.4])
                    with sc1:
                        sess_target = st.selectbox("Subject", list(target_map.keys()))
                    with sc2:
                        sess_date = st.date_input("Date", value=datetime.date.today())
                    with sc3:
                        sess_dur = st.number_input("Hours", min_value=0.5, max_value=8.0, value=1.0, step=0.5)
                    with sc4:
                        sess_status = st.selectbox("Status", ["scheduled", "cancelled", "attended", "missed"])
                    with sc5:
                        sess_shared = st.text_input("Shared Group ID", placeholder="Optional")
                    if st.form_submit_button("Add Session"):
                        kind_s, obj_id = target_map[sess_target]
                        create_attendance_session(
                            db,
                            session_date=sess_date,
                            duration_hours=sess_dur,
                            status=sess_status,
                            course_id=obj_id if kind_s == "course" else None,
                            activity_id=obj_id if kind_s == "activity" else None,
                            shared_group_id=sess_shared,
                        )
                        st.rerun()
                for sess in sessions[:15]:
                    r1, r2, r3, r4 = st.columns([3, 1.5, 1.2, 1.2])
                    subj_lbl = sess.course.name if sess.course else (sess.activity.name if sess.activity else "General")
                    r1.write(f"{subj_lbl} — {sess.session_date} ({sess.duration_hours:g}h)" + (f" [{sess.shared_group_id}]" if sess.shared_group_id else ""))
                    r2.write(sess.status)
                    with r3:
                        if sess.status != "cancelled" and st.button("Cancel", key=f"cancel_sess_{sess.id}"):
                            update_attendance_session(db, sess.id, status="cancelled")
                            st.rerun()
                    with r4:
                        if st.button("Remove", key=f"del_sess_{sess.id}"):
                            delete_attendance_session(db, sess.id)
                            st.rerun()

        if not (courses or activities):
            return

        # ---------------------------------------------------------------------
        # 4. ONE WHAT-IF SIMULATOR
        # ---------------------------------------------------------------------
        st.markdown(
            "<div style='font-size:15px; font-weight:700; color:#2F4156; margin:14px 0 6px 0;'>What-If Simulator</div>",
            unsafe_allow_html=True,
        )

        sim_subjects_all = analysis["subjects"]
        all_names = [s["name"] for s in sim_subjects_all]
        default_sel = [all_names[0]] if all_names else []
        chosen_names = st.multiselect(
            f"Select subjects and enter future missed {u_plural} (leave empty to simulate attending all remaining):",
            options=all_names,
            default=default_sel,
            key="sim_multi_subjects",
        )

        proposed_misses = {}
        if chosen_names:
            sim_cols = st.columns(min(4, len(chosen_names)))
            for idx, sname in enumerate(chosen_names):
                s_obj = next(x for x in sim_subjects_all if x["name"] == sname)
                max_allowed = (
                    float(s_obj["remaining_units"])
                    if (s_obj["has_expected_data"] and s_obj["remaining_units"] is not None)
                    else 40.0
                )
                step_sz = (
                    0.5
                    if unit == "hours" and s_obj.get("remaining_sessions") and any(abs(d - round(d)) > 1e-4 for d in s_obj["remaining_sessions"])
                    else 1.0
                )
                with sim_cols[idx % len(sim_cols)]:
                    proposed_misses[s_obj["key"]] = st.number_input(
                        f"{sname} ({u_short})",
                        min_value=0.0,
                        max_value=max(0.0, max_allowed),
                        value=min(1.0, max_allowed),
                        step=step_sz,
                        key=f"sim_miss_{s_obj['key']}",
                    )

        sim_result = simulate_attendance_scenario(
            analysis,
            proposed_misses=proposed_misses,
            scenario_name="What-If",
        )

        sc1, sc2, sc3 = st.columns(3)
        proj_agg_val = f"{sim_result['projected_aggregate_pct']:.1f}%" if sim_result["projected_aggregate_pct"] is not None else "N/A"
        sc1.metric("Projected Aggregate", proj_agg_val, f"Target {sim_result['aggregate_cutoff_pct']:.0f}%")
        sc2.metric("Total Missed", f"{sim_result['total_missed']:g} {u_short}")
        sc3.metric(
            "Result",
            sim_result["overall_result"],
            "Satisfies all cutoffs" if sim_result["is_safe"] else f"{len(sim_result['violated_constraints'])} violated",
            delta_color="normal" if sim_result["is_safe"] else "inverse",
        )

        if sim_result["violated_constraints"]:
            st.error("Constraint violated: " + " | ".join(sim_result["violated_constraints"]))

        selected_rows = [
            {
                "Subject": sr["name"],
                f"Missed ({u_short})": f"{sr['proposed_miss']:g}",
                "Projected %": f"{sr['projected_pct']:.1f}%" if sr["projected_pct"] is not None else "N/A",
                "Cutoff": f"{sr['cutoff_pct']:.0f}%",
                "Status": "SAFE" if sr["cutoff_met"] else "BELOW CUTOFF",
            }
            for sr in sim_result["subjects"]
            if sr["name"] in chosen_names or not sr["cutoff_met"]
        ]
        if selected_rows:
            st.dataframe(selected_rows, use_container_width=True, hide_index=True)

        # -----------------------------------------------------------------
        # 5. ONE CHART — ATTENDANCE VS CUTOFF BY SUBJECT
        # -----------------------------------------------------------------
        st.plotly_chart(
            create_subject_vs_cutoff_chart(analysis["subjects"], overall_cutoff=overall_cutoff),
            use_container_width=True,
            config={"displayModeBar": False},
        )

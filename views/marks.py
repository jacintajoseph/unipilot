import json
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from components.reusable_widgets import render_top_header
from config import ASSESSMENT_TYPES, CHRIST_MCA_GRADE_SCALE_4PT
from core.grades import (
    calculate_semester_summary,
    evaluate_course_marks_and_performance,
    normalize_assessment_type,
    normalize_grade_table,
    solve_target_grade_requirements,
    validate_grade_table,
)
from core.portal_attendance_sync import PortalAttendanceSyncService
from core.timezone_utils import format_ist
from database.db import get_db_session
from database.repositories import (
    change_course_assessment_type,
    create_semester_record,
    delete_semester_record,
    get_courses,
    get_marks_for_course,
    get_profile,
    get_semester_records,
    get_settings,
    save_mark_entry,
)


STATUS_LABEL_TO_DB = {
    "Not Entered": "not_entered",
    "Expected": "expected",
    "Confirmed": "confirmed",
}
DB_TO_STATUS_LABEL = {v: k for k, v in STATUS_LABEL_TO_DB.items()}

SYNC_SOURCE_LABELS = {
    "portal_sync": "Portal Sync (Auto)",
    "csv_import": "Portal CSV Import",
    "local_counter": "Tracked Attendance Sync",
    "manual_override": "Manual Override",
    "disabled": "Disabled (Practical 0%)",
    "pending": "Pending Sync",
}


def _match_existing_mark(comp_cfg: Dict[str, Any], marks_by_comp: Dict[str, Any]):
    name = comp_cfg["name"]
    if name in marks_by_comp:
        return marks_by_comp[name]
    lowered = name.lower()
    for k, obj in marks_by_comp.items():
        if k.lower() == lowered:
            return obj
    for alias in comp_cfg.get("aliases", []):
        if alias in marks_by_comp:
            return marks_by_comp[alias]
        alias_l = alias.lower()
        for k, obj in marks_by_comp.items():
            if k.lower() == alias_l:
                return obj
    return None


def _fmt_dt(dt_val) -> str:
    return format_ist(dt_val, fmt="%d %b %Y, %I:%M %p IST", default="Never synced")


def render_marks():
    with get_db_session() as db:
        courses = get_courses(db)
        settings = get_settings(db)
        profile = get_profile(db)
        prev_records = get_semester_records(db)

        render_top_header(
            "MARKS & CGPA CALCULATOR",
            "Per-course assessment weighting, Confirmed vs Projected grades, portal attendance allocation, SGPA/CGPA, and Target Grade Solver.",
            profile=profile,
        )

        scale = float(getattr(settings, "cgpa_scale", 4.0) or 4.0)
        raw_table = json.loads(settings.grade_table_json or json.dumps(CHRIST_MCA_GRADE_SCALE_4PT))
        grade_table = normalize_grade_table(raw_table)
        gt_valid, gt_err = validate_grade_table(grade_table, scale=scale)
        if not gt_valid:
            st.warning(
                f"Grading configuration mismatch ({gt_err}). Open Profile & Settings -> Academic Settings "
                "to align the grading table with your CGPA scale."
            )

        if not courses:
            st.info("No courses enrolled yet. Add courses in the Courses page first.")
            return

        # ----------------- 1. ATTENDANCE SYNC & ALLOCATION -----------------
        st.markdown("### Attendance & Marks Allocation")
        sync_overview = PortalAttendanceSyncService.get_last_sync_status(courses)
        last_src_lbl = SYNC_SOURCE_LABELS.get(sync_overview["last_source"] or "pending", "Pending Sync")
        st.caption(
            f"Eligible subjects (Theory / Hybrid-Lab): {sync_overview['synced_count']}/{sync_overview['eligible_count']} synced "
            f"| Last sync: {_fmt_dt(sync_overview['last_synced_at'])} ({last_src_lbl}) "
            f"| Manual overrides: {sync_overview['overridden_count']}. "
            "Practical courses have 0% attendance weightage."
        )

        scol1, _ = st.columns([1.5, 2.5])
        with scol1:
            if st.button("Sync from Tracked Attendance", type="primary", use_container_width=True, key="btn_sync_local_att"):
                res = PortalAttendanceSyncService.sync_from_local_attendance_counters(db)
                st.session_state["last_sync_feedback"] = res
                if res["success"]:
                    st.rerun()

        feedback = st.session_state.get("last_sync_feedback")
        if feedback and feedback.get("status") == "not_configured":
            st.session_state.pop("last_sync_feedback", None)
            feedback = None
        if feedback:
            if feedback.get("success"):
                st.success(
                    f"Updated attendance for {feedback.get('updated', 0)} subject(s) via "
                    f"{SYNC_SOURCE_LABELS.get(feedback.get('source', ''), feedback.get('source', ''))}."
                )
            else:
                st.warning(feedback.get("error") or "Attendance sync did not update any subjects.")

        # Re-read courses in case sync updated them
        courses = get_courses(db)
        marks_by_course: Dict[int, List[Any]] = {}
        course_evals: List[Dict[str, Any]] = []

        for c in courses:
            c_marks = get_marks_for_course(db, c.id)
            marks_by_course[c.id] = c_marks
            ev = evaluate_course_marks_and_performance(
                course_name=c.name,
                credits=c.credits,
                assessment_type=getattr(c, "assessment_type", "Theory") or "Theory",
                assessment_config_json=getattr(c, "assessment_config_json", None),
                marks=c_marks,
                attendance_pct=getattr(c, "portal_attendance_pct", None),
                attendance_marks_override=getattr(c, "attendance_marks_override", None),
                attendance_sync_source=getattr(c, "attendance_sync_source", None) or "pending",
                attendance_synced_at=getattr(c, "attendance_synced_at", None),
                grade_table=grade_table,
                course_id=c.id,
                course_code=getattr(c, "course_code", None),
            )
            course_evals.append(ev)

        att_rows = []
        for ev in course_evals:
            att = ev["attendance"]
            if not att["enabled"]:
                continue
            marks_str = f"{att['marks_awarded']:g} / 5" if att["marks_awarded"] is not None else "Pending"
            pct_str = (
                f"{att['attendance_pct']:.1f}% (rounded {att['rounded_pct']}%)"
                if att["attendance_pct"] is not None
                else "Not synced"
            )
            att_rows.append({
                "Subject": ev["course_name"],
                "Code": ev["course_code"] or "Unset",
                "Type": ev["assessment_type"],
                "Attendance %": pct_str,
                "Band": att["band"],
                "Marks (/5)": marks_str,
                "Source": SYNC_SOURCE_LABELS.get(att["sync_source"], att["sync_source"]),
                "Last Synced": _fmt_dt(att["synced_at"]),
            })
        if att_rows:
            st.dataframe(pd.DataFrame(att_rows), use_container_width=True, hide_index=True)

        # ----------------- 2. COURSE ASSESSMENT MARKS ENTRY -----------------
        st.markdown("### Course Assessment Marks")
        st.caption(
            "Set each assessment as Not Entered, Expected, or Confirmed. "
            "Not Entered items are excluded from confirmed scores and are never treated as zero."
        )

        for c, ev in zip(courses, course_evals):
            ctype = ev["assessment_type"]
            code_tag = f" • {ev['course_code']}" if ev["course_code"] else ""
            header_label = f"{c.name} ({c.credits} Credits • {ctype}{code_tag})"

            with st.expander(header_label, expanded=False):
                tc_sel_col, tc_btn_col, _ = st.columns([1.8, 0.9, 2.3])
                with tc_sel_col:
                    chosen_inline_type = st.selectbox(
                        "Course Type",
                        ASSESSMENT_TYPES,
                        index=ASSESSMENT_TYPES.index(ctype) if ctype in ASSESSMENT_TYPES else 0,
                        key=f"marks_inline_type_{c.id}",
                        help="Change this subject between Theory, Hybrid / Lab, and Practical independently.",
                    )
                with tc_btn_col:
                    st.markdown("<div style='height: 26px;'></div>", unsafe_allow_html=True)
                    if st.button(
                        "Apply Type",
                        key=f"btn_apply_type_{c.id}",
                        disabled=(chosen_inline_type == ctype),
                        use_container_width=True,
                    ):
                        change_course_assessment_type(db, c.id, chosen_inline_type)
                        st.success(f"Updated {c.name} to {chosen_inline_type}.")
                        st.rerun()

                if not ev["config_valid"]:
                    st.error(
                        "Invalid assessment configuration: "
                        + "; ".join(ev["validation_errors"])
                        + ". Fix this in Profile & Settings -> Academic Settings before relying on final totals."
                    )

                existing_map = {m.component: m for m in marks_by_course.get(c.id, [])}
                editable_components = [comp for comp in ev["components"] if not comp.get("is_attendance")]

                with st.form(f"marks_form_{c.id}"):
                    inputs: Dict[str, Dict[str, Any]] = {}
                    # Render cleanly up to 4 columns per row so Hybrid/Lab (5 non-att comps) stays uncluttered
                    for row_start in range(0, len(editable_components), 4):
                        row_slice = editable_components[row_start:row_start + 4]
                        cols = st.columns(len(row_slice))
                        for idx, comp_cfg in enumerate(row_slice):
                            comp_name = comp_cfg["name"]
                            default_max = float(comp_cfg.get("max_marks", 100.0))
                            weight_pct = float(comp_cfg.get("weight", 0.0))
                            existing = _match_existing_mark(comp_cfg, existing_map)

                            if existing is not None:
                                cur_status = getattr(existing, "status", None) or (
                                    "confirmed"
                                    if existing.is_confirmed
                                    else ("expected" if existing.scored_marks is not None else "not_entered")
                                )
                                if cur_status not in DB_TO_STATUS_LABEL:
                                    cur_status = "expected" if existing.scored_marks is not None else "not_entered"
                                cur_scored = float(existing.scored_marks) if existing.scored_marks is not None else 0.0
                                cur_max = float(existing.max_marks or default_max)
                            else:
                                cur_status = "not_entered"
                                cur_scored = 0.0
                                cur_max = default_max

                            status_options = ["Not Entered", "Expected", "Confirmed"]
                            cur_status_lbl = DB_TO_STATUS_LABEL.get(cur_status, "Not Entered")

                            with cols[idx]:
                                st.markdown(f"**{comp_name}** ({weight_pct:g}%)")
                                st_lbl = st.selectbox(
                                    "Status",
                                    status_options,
                                    index=status_options.index(cur_status_lbl),
                                    key=f"status_{c.id}_{comp_name}",
                                )
                                max_val = st.number_input(
                                    "Max Marks",
                                    min_value=1.0,
                                    max_value=500.0,
                                    value=max(1.0, cur_max),
                                    step=5.0,
                                    key=f"max_{c.id}_{comp_name}",
                                )
                                scored_val = st.number_input(
                                    "Scored",
                                    min_value=0.0,
                                    max_value=500.0,
                                    value=min(cur_scored, max(500.0, max_val)),
                                    step=0.5,
                                    key=f"scored_{c.id}_{comp_name}",
                                )
                                comp_row_eval = next(
                                    (r for r in ev["components"] if r["name"] == comp_name),
                                    None,
                                )
                                if comp_row_eval and comp_row_eval["assessment_pct"] is not None:
                                    st.caption(
                                        f"{comp_row_eval['assessment_pct']:.1f}% -> "
                                        f"{comp_row_eval['weighted_contribution']:.2f}/{weight_pct:g}% weighted"
                                    )
                                else:
                                    st.caption("Excluded until Expected/Confirmed")

                                inputs[comp_name] = {
                                    "status": STATUS_LABEL_TO_DB[st_lbl],
                                    "scored": scored_val,
                                    "max": max_val,
                                }

                    if st.form_submit_button("Save Marks", type="primary"):
                        validation_err = None
                        for cname, vals in inputs.items():
                            if vals["status"] != "not_entered" and vals["scored"] > vals["max"]:
                                validation_err = (
                                    f"{cname}: Scored marks ({vals['scored']:g}) cannot exceed Max Marks ({vals['max']:g})."
                                )
                                break
                        if validation_err:
                            st.error(validation_err)
                        else:
                            for cname, vals in inputs.items():
                                st_code = vals["status"]
                                save_mark_entry(
                                    db,
                                    course_id=c.id,
                                    component=cname,
                                    max_marks=vals["max"],
                                    scored_marks=None if st_code == "not_entered" else vals["scored"],
                                    is_confirmed=(st_code == "confirmed"),
                                    status=st_code,
                                )
                            st.success(f"Saved marks for {c.name}!")
                            st.rerun()

                # Attendance display & Manual Override for Theory / Hybrid-Lab
                att_info = ev["attendance"]
                if att_info["enabled"]:
                    a_c1, a_c2, a_c3 = st.columns([2.2, 1.1, 1.0])
                    with a_c1:
                        src_name = SYNC_SOURCE_LABELS.get(att_info["sync_source"], att_info["sync_source"])
                        if att_info["marks_awarded"] is not None:
                            pct_txt = (
                                f"{att_info['attendance_pct']:.1f}% (band: {att_info['band']})"
                                if att_info["attendance_pct"] is not None
                                else "Manual marks override"
                            )
                            st.markdown(
                                f"**Attendance Component (5%):** {att_info['marks_awarded']:g} / 5 "
                                f"({pct_txt} • *{src_name}*)"
                            )
                        else:
                            st.markdown("**Attendance Component (5%):** Not synced yet (Pending)")
                    with a_c2:
                        cur_ovr = getattr(c, "attendance_marks_override", None)
                        ovr_val = st.number_input(
                            "Manual Override (/5)",
                            min_value=0.0,
                            max_value=5.0,
                            value=float(cur_ovr) if cur_ovr is not None else float(att_info["marks_awarded"] or 0.0),
                            step=1.0,
                            key=f"att_ovr_val_{c.id}",
                        )
                    with a_c3:
                        st.markdown("<div style='height: 26px;'></div>", unsafe_allow_html=True)
                        b_col1, b_col2 = st.columns(2)
                        with b_col1:
                            if st.button("Override", key=f"btn_set_ovr_{c.id}", use_container_width=True):
                                PortalAttendanceSyncService.set_manual_attendance_override(db, c.id, ovr_val)
                                st.rerun()
                        with b_col2:
                            if st.button("Auto", key=f"btn_clr_ovr_{c.id}", use_container_width=True, disabled=(cur_ovr is None)):
                                PortalAttendanceSyncService.set_manual_attendance_override(db, c.id, None)
                                st.rerun()
                else:
                    st.caption("Practical course: Attendance component disabled (0% weightage).")

                # Confirmed vs Projected Course Summary Footer
                res_c1, res_c2 = st.columns(2)
                with res_c1:
                    st.markdown("**Confirmed Performance**")
                    if ev["confirmed_completed_pct"] is not None:
                        status_note = (
                            "Final course score"
                            if ev["confirmed_is_complete"]
                            else f"Completed assessments only ({ev['confirmed_remaining_weight']:g}% remaining)"
                        )
                        st.markdown(
                            f"- Weighted Marks Earned: **{ev['confirmed_weighted_earned']:.2f} / {ev['confirmed_weight_covered']:g}%**\n"
                            f"- Completed Performance: **{ev['confirmed_completed_pct']:.2f}%** ({status_note})\n"
                            f"- Grade at Completed Rate: **{ev['confirmed_grade']} ({ev['confirmed_points']:.1f} pts)**"
                        )
                    else:
                        st.caption("No Confirmed assessments yet (Pending).")

                with res_c2:
                    st.markdown("**Projected Performance**")
                    if ev["projected_completed_pct"] is not None:
                        proj_label = "Complete (100%)" if ev["projected_is_complete"] else f"Partial ({ev['projected_weight_covered']:g}%/100% covered)"
                        st.markdown(
                            f"- Projected Percentage ({proj_label}): **{ev['projected_final_pct']:.2f}%**\n"
                            f"- Projected Grade: **{ev['projected_grade']} ({ev['projected_points']:.1f} pts)**"
                            + (f" — {ev['projected_description']}" if ev["projected_description"] else "")
                            + (f" ({ev['projected_classification']})" if ev.get("projected_classification") else "")
                            + f"\n- Possible Final Range: **{ev['projected_min_possible']:.1f}% – {ev['projected_max_possible']:.1f}%**"
                        )
                    else:
                        st.caption("No Confirmed, Expected, or Attendance marks available yet.")

        # ----------------- 3. SEMESTER SGPA & CUMULATIVE CGPA -----------------
        st.markdown("---")
        st.markdown("### Semester SGPA & Cumulative CGPA")

        invalid_courses = [ev["course_name"] for ev in course_evals if not ev["config_valid"]]
        if invalid_courses:
            st.error(
                f"Invalid assessment weightage configuration in: {', '.join(invalid_courses)}. "
                "Resolve in Profile & Settings -> Academic Settings."
            )

        summary = calculate_semester_summary(
            course_evals,
            previous_semester_records=prev_records,
            fallback_prev_cgpa=getattr(profile, "previous_cgpa", None),
            fallback_prev_credits=getattr(profile, "previous_credits", None),
        )

        k1, k2, k3, k4 = st.columns(4)
        k1.metric(
            "Confirmed SGPA",
            f"{summary['confirmed_sgpa']:.2f}" if summary["confirmed_sgpa"] is not None else "Pending",
            f"{summary['confirmed_credits_covered']:g}/{summary['total_semester_credits']:g} cr confirmed",
        )
        k2.metric(
            "Projected SGPA",
            f"{summary['projected_sgpa']:.2f}" if summary["projected_sgpa"] is not None else "Pending",
            f"Scale {scale:g}.0 • Credit-weighted",
        )
        k3.metric(
            "Cumulative CGPA",
            f"{summary['overall_cgpa']:.2f}" if summary["overall_cgpa"] is not None else "Pending",
            f"{summary['previous_credits']:g} prev + {summary['total_semester_credits']:g} curr cr",
        )
        k4.metric(
            "Total Credits",
            f"{summary['total_semester_credits']:g}",
            f"Completed {summary['completed_assessments']}/{summary['total_assessments']} items",
        )

        # Subject-wise grade points breakdown table
        sgpa_rows = []
        for ev in course_evals:
            att = ev["attendance"]
            sgpa_rows.append({
                "Subject": ev["course_name"],
                "Credits": ev["credits"],
                "Type": ev["assessment_type"],
                "Att (/5)": f"{att['marks_awarded']:g}/5" if att["enabled"] and att["marks_awarded"] is not None else ("0% (Practical)" if not att["enabled"] else "Pending"),
                "Confirmed %": f"{ev['confirmed_completed_pct']:.1f}% ({ev['confirmed_weight_covered']:g}% cov)" if ev["confirmed_completed_pct"] is not None else "Pending",
                "Projected %": f"{ev['projected_final_pct']:.1f}%" + ("" if ev["projected_is_complete"] else f" ({ev['projected_weight_covered']:g}% cov)") if ev["projected_completed_pct"] is not None else "Pending",
                "Grade": f"{ev['projected_grade']} ({ev['projected_points']:.1f} pts)" if ev["projected_grade"] else "Pending",
            })
        st.dataframe(pd.DataFrame(sgpa_rows), use_container_width=True, hide_index=True)

        # Previous Semester Records Manager
        with st.expander("Previous Semester Results & Multi-Semester CGPA History", expanded=False):
            st.caption(
                "Add completed semester subjects so cumulative CGPA uses exact credit-weighted grade points "
                "Sum(Credits * Grade Points) / Total Credits across all semesters."
            )
            if summary["semester_breakdown"]:
                st.markdown("**Semester History Breakdown**")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Semester": f"Semester {s['semester']}",
                            "Courses": s["courses_count"],
                            "Total Credits": s["credits"],
                            "Semester SGPA": f"{s['sgpa']:.2f}",
                        }
                        for s in summary["semester_breakdown"]
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )

            if prev_records:
                st.markdown("**Recorded Previous Semester Subjects**")
                for rec in prev_records:
                    rc1, rc2, rc3, rc4 = st.columns([2.5, 1.0, 1.2, 0.8])
                    with rc1:
                        code_disp = f" ({rec.course_code})" if rec.course_code else ""
                        st.markdown(f"Sem {rec.semester_number} — **{rec.course_name}**{code_disp}")
                    with rc2:
                        st.markdown(f"{rec.credits:g} cr")
                    with rc3:
                        st.markdown(f"Grade **{rec.grade_letter}** ({rec.grade_points:.1f} pts)")
                    with rc4:
                        if st.button("Remove", key=f"del_prev_rec_{rec.id}", use_container_width=True):
                            delete_semester_record(db, rec.id)
                            st.rerun()
            elif getattr(profile, "previous_credits", 0) and getattr(profile, "previous_cgpa", None):
                st.info(
                    f"Using baseline from Student Profile: {profile.previous_cgpa:.2f} CGPA across "
                    f"{profile.previous_credits} credits. Adding itemized semester courses below overrides the fallback."
                )

            with st.form("add_previous_semester_record"):
                st.markdown("**Add Previous Semester Course**")
                ar1, ar2, ar3, ar4, ar5 = st.columns([0.9, 1.0, 1.8, 0.9, 1.2])
                with ar1:
                    sem_num = st.number_input("Semester #", min_value=1, max_value=12, value=1, step=1)
                with ar2:
                    prev_code = st.text_input("Code", placeholder="e.g. MCA131")
                with ar3:
                    prev_name = st.text_input("Subject Name *", placeholder="e.g. Computer Networks")
                with ar4:
                    prev_cred = st.number_input("Credits", min_value=0.5, max_value=20.0, value=4.0, step=0.5)
                with ar5:
                    grade_choices = [f"{g['grade']} ({g['points']:g} pts)" for g in grade_table]
                    sel_grade_idx = st.selectbox("Grade Obtained", range(len(grade_choices)), format_func=lambda i: grade_choices[i])

                if st.form_submit_button("Add Semester Record", type="primary"):
                    if not prev_name.strip():
                        st.error("Subject Name is required.")
                    else:
                        chosen_g = grade_table[sel_grade_idx]
                        create_semester_record(
                            db,
                            semester_number=int(sem_num),
                            course_name=prev_name.strip(),
                            credits=float(prev_cred),
                            grade_letter=chosen_g["grade"],
                            grade_points=float(chosen_g["points"]),
                            course_code=prev_code.strip() or None,
                        )
                        st.success(f"Added Semester {sem_num} record for {prev_name.strip()}.")
                        st.rerun()

        # ----------------- 4. TARGET GRADE & END-SEM MARK SOLVER -----------------
        st.markdown("---")
        st.markdown("### Target Grade & End-Sem Mark Solver")
        st.caption(
            "Calculates what you need on the End-sem / remaining assessments using Confirmed, Expected, and eligible Attendance marks. "
            "Pending internals are NEVER treated as zero unless you explicitly check worst-case mode."
        )

        ev_by_name = {ev["course_name"]: ev for ev in course_evals}
        tc1, tc2, tc3 = st.columns([1.4, 1.0, 1.2])
        with tc1:
            t_course_name = st.selectbox("Select Course", list(ev_by_name.keys()), key="solver_course_select")
        with tc2:
            solver_mode = st.radio(
                "Target Metric",
                ["Grade", "Percentage (%)"],
                horizontal=True,
                key="solver_mode_radio",
            )
        with tc3:
            if solver_mode == "Grade":
                target_grade_choices = [
                    f"{g['grade']} ({g['points']:g} pts • min {g['min']:g}%)"
                    for g in grade_table
                    if float(g["points"]) > 0
                ] or [f"{g['grade']} ({g['points']:g} pts)" for g in grade_table]
                grade_rows_positive = [g for g in grade_table if float(g["points"]) > 0] or grade_table
                sel_tg_idx = st.selectbox(
                    "Target Grade",
                    range(len(grade_rows_positive)),
                    format_func=lambda i: target_grade_choices[i],
                    key="solver_grade_select",
                )
                chosen_g_row = grade_rows_positive[sel_tg_idx]
                target_grade_letter = chosen_g_row["grade"]
                target_pct_val = float(chosen_g_row["min"])
            else:
                target_grade_letter = None
                target_pct_val = st.number_input(
                    "Target Overall Percentage (%)",
                    min_value=0.0,
                    max_value=100.0,
                    value=70.0,
                    step=1.0,
                    key="solver_pct_input",
                )

        assume_zero = st.checkbox(
            "Assume 0 marks for other unentered internal/lab assessments (worst-case floor)",
            value=False,
            key="solver_assume_zero",
        )

        selected_ev = ev_by_name[t_course_name]
        if not selected_ev["config_valid"]:
            st.error(
                f"Cannot run solver for {t_course_name}: assessment weights do not sum to 100%. "
                "Update in Profile & Settings -> Academic Settings."
            )
        else:
            solver_res = solve_target_grade_requirements(
                selected_ev,
                target_pct=target_pct_val,
                target_grade=target_grade_letter,
                assume_zero_for_other_missing=assume_zero,
            )

            sc1, sc2, sc3, sc4 = st.columns(4)
            sc1.metric("Earned So Far", f"{solver_res['earned_so_far']:.2f}%", f"{solver_res['covered_weight']:g}% covered")
            sc2.metric("Pending Weightage", f"{solver_res['total_remaining_weight']:g}%", f"{len(solver_res['remaining_components'])} component(s)")
            sc3.metric("Max Possible Final %", f"{solver_res['max_possible_final_pct']:.2f}%", f"Target: {solver_res['target_pct']:g}%")
            req_pct = solver_res["required_endsem_pct"]
            req_marks = solver_res["required_endsem_marks"]
            endsem_max = solver_res["endsem_max_marks"]
            sc4.metric(
                f"Needed in {solver_res['endsem_name']}",
                f"{req_pct:.1f}%" if req_pct is not None else "N/A",
                f"{req_marks:.1f} / {endsem_max:g}" if req_marks is not None else "Not achievable",
            )

            if solver_res["achievable"]:
                st.success(solver_res["explanation"])
            else:
                st.error(solver_res["explanation"])

            if solver_res["suggested_targets"]:
                st.markdown("**Suggested Targets Across Pending Components**")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Pending Component": s["component"],
                            "Weight (%)": s["weight"],
                            "Suggested Score": f"{s['required_marks']:g} / {s['max_marks']:g}",
                            "Required %": f"{s['required_pct']:.1f}%",
                        }
                        for s in solver_res["suggested_targets"]
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )

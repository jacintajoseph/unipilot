import streamlit as st
import json
from database.db import get_db_session
from database.repositories import (
    get_courses, get_marks_for_course, save_mark_entry, get_settings, get_profile
)
from core.grades import (
    calculate_course_percentage,
    get_grade_and_points,
    calculate_gpa,
    calculate_cumulative_cgpa,
    solve_target_endsem_percentage
)
from config import DEFAULT_ASSESSMENT_WEIGHTS, DEFAULT_GRADE_SCALE_5PT

def render_marks():
    st.markdown("## Marks & CGPA Calculator")
    st.caption("Enter CIA and End-sem marks. Mark scores as Confirmed vs Expected to project your SGPA and overall CGPA.")

    with get_db_session() as db:
        settings = get_settings(db)
        profile = get_profile(db)
        courses = get_courses(db)

        if not courses:
            st.info("No courses found. Please add your courses in the **Courses** page first.")
            return

        weights = json.loads(settings.assessment_weights_json or json.dumps(DEFAULT_ASSESSMENT_WEIGHTS))
        grade_table = json.loads(settings.grade_table_json or json.dumps(DEFAULT_GRADE_SCALE_5PT))
        scale = float(settings.cgpa_scale or 5.0)

        # ----------------- 1. MARKS ENTRY PER COURSE -----------------
        st.subheader("Course Assessment Marks")
        st.caption("Check 'Confirmed' once you receive your official marks. Unchecked items are treated as your Expected targets.")

        course_grade_summary = []

        for c in courses:
            existing_marks = get_marks_for_course(db, c.id)
            marks_by_comp = {m.component: m for m in existing_marks}

            with st.expander(f" {c.name} ({c.credits} Credits)", expanded=True):
                components = ["CIA 1", "CIA 2", "CIA 3", "End-sem"]
                
                with st.form(f"marks_form_{c.id}"):
                    cols = st.columns(4)
                    for i, comp in enumerate(components):
                        m_obj = marks_by_comp.get(comp)
                        curr_scored = float(m_obj.scored_marks) if (m_obj and m_obj.scored_marks is not None) else None
                        curr_max = float(m_obj.max_marks) if m_obj else 100.0
                        curr_conf = bool(m_obj.is_confirmed) if m_obj else False

                        with cols[i]:
                            st.markdown(f"**{comp}** ({weights.get(comp, 25.0):.0f}%)")
                            scored_val = st.number_input(
                                "Scored",
                                min_value=0.0,
                                max_value=200.0,
                                value=curr_scored if curr_scored is not None else 0.0,
                                key=f"scored_{c.id}_{comp}"
                            )
                            has_score = st.checkbox("Entered?", value=(curr_scored is not None), key=f"has_{c.id}_{comp}")
                            max_val = st.number_input(
                                "Max",
                                min_value=1.0,
                                max_value=200.0,
                                value=curr_max,
                                key=f"max_{c.id}_{comp}"
                            )
                            is_conf = st.checkbox("Confirmed", value=curr_conf, key=f"conf_{c.id}_{comp}")

                    if st.form_submit_button("Save Marks", type="primary"):
                        for comp in components:
                            entered = st.session_state.get(f"has_{c.id}_{comp}", False)
                            sc = st.session_state.get(f"scored_{c.id}_{comp}", 0.0) if entered else None
                            mx = st.session_state.get(f"max_{c.id}_{comp}", 100.0)
                            cf = st.session_state.get(f"conf_{c.id}_{comp}", False)
                            save_mark_entry(db, c.id, comp, mx, sc, cf)
                        st.success(f"Saved marks for {c.name}")
                        st.rerun()

                # Display calculated course scores
                conf_pct, all_pct = calculate_course_percentage(existing_marks, weights)
                
                grade_conf, gp_conf = get_grade_and_points(conf_pct if conf_pct is not None else 0.0, grade_table)
                grade_all, gp_all = get_grade_and_points(all_pct if all_pct is not None else 0.0, grade_table)

                res_c1, res_c2 = st.columns(2)
                with res_c1:
                    if conf_pct is not None:
                        st.markdown(f"**Confirmed Marks:** {conf_pct:.1f}% → Grade **{grade_conf}** ({gp_conf:.1f} pts)")
                    else:
                        st.caption("No confirmed marks entered yet.")
                with res_c2:
                    if all_pct is not None:
                        st.markdown(f"*Including Expected:* *{all_pct:.1f}% (expected)* → Grade **{grade_all}** ({gp_all:.1f} pts)")
                    else:
                        st.caption("No marks entered yet.")

                course_grade_summary.append({
                    "name": c.name,
                    "credits": c.credits,
                    "conf_pct": conf_pct,
                    "all_pct": all_pct,
                    "gp_conf": gp_conf if conf_pct is not None else None,
                    "gp_all": gp_all if all_pct is not None else None,
                    "grade_all": grade_all if all_pct is not None else "N/A"
                })

        # ----------------- 2. PREDICTED SGPA & CGPA -----------------
        st.markdown("---")
        st.subheader("Predicted SGPA / CGPA")

        gpa_conf = calculate_gpa([{"credits": d["credits"], "grade_points": d["gp_conf"]} for d in course_grade_summary if d["gp_conf"] is not None])
        gpa_all = calculate_gpa([{"credits": d["credits"], "grade_points": d["gp_all"]} for d in course_grade_summary if d["gp_all"] is not None])

        sgpa_col1, sgpa_col2 = st.columns(2)
        with sgpa_col1:
            st.metric(
                label=f"Confirmed Only (on {scale:.1f} scale)",
                value=f"{gpa_conf:.2f}"if gpa_conf is not None else "No data"
            )
            st.caption("Calculated strictly using assessments marked as Confirmed.")
        with sgpa_col2:
            st.metric(
                label=f"Including Expected Marks (on {scale:.1f} scale)",
                value=f"{gpa_all:.2f}"if gpa_all is not None else "No data"
            )
            st.caption("Projects your final grade combining confirmed + expected targets.")

        # Previous semesters cumulative CGPA
        if profile.previous_cgpa is not None and profile.previous_credits is not None:
            total_curr_credits = sum(c.credits for c in courses)
            if gpa_all is not None:
                cum_cgpa = calculate_cumulative_cgpa(gpa_all, total_curr_credits, profile.previous_cgpa, profile.previous_credits)
                st.info(f"**Overall Cumulative CGPA:** **{cum_cgpa:.2f}** (incorporating previous CGPA of {profile.previous_cgpa:.2f} over {profile.previous_credits} credits)")

        # ----------------- 3. TARGET CGPA SOLVER -----------------
        st.markdown("---")
        st.subheader("Target Grade & End-sem Mark Solver")
        st.caption("Pick a target CGPA on the scale to find out what End-sem score you need.")

        t_col1, t_col2 = st.columns([2, 3])
        with t_col1:
            target_input = st.number_input("Target CGPA", min_value=1.0, max_value=scale, value=min(scale, 4.5), step=0.1)
        with t_col2:
            st.write("")
            st.write("")
            # Find the minimum overall percentage required on the grade table for this target
            matched_min_pct = 80.0
            for g_row in grade_table:
                if g_row["points"] >= target_input:
                    matched_min_pct = float(g_row["min"])

            st.write(f"To achieve a **{target_input:.1f}** CGPA, you need an average of at least **{matched_min_pct:.1f}%** overall.")

        endsem_w = float(weights.get("End-sem", 30.0))
        for c in courses:
            marks = get_marks_for_course(db, c.id)
            # Calculate internal score earned so far
            internal_earned = 0.0
            for m in marks:
                if m.component != "End-sem"and m.scored_marks is not None and m.max_marks > 0:
                    w = float(weights.get(m.component, 25.0))
                    internal_earned += (float(m.scored_marks) / m.max_marks) * w

            req_endsem, is_achieve = solve_target_endsem_percentage(
                current_internal_earned=internal_earned,
                internal_weight_total=100.0 - endsem_w,
                endsem_weight=endsem_w,
                target_overall_pct=matched_min_pct
            )

            if req_endsem is not None:
                if is_achieve:
                    st.write(f"• **{c.name}**: Need **{req_endsem:.1f}%** in End-sem exam to reach target.")
                else:
                    st.write(f"• **{c.name}**:  Mathematically not achievable (requires {req_endsem:.1f}% in End-sem).")

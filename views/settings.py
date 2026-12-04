import streamlit as st
import json
import pandas as pd
from database.db import get_db_session
from database.repositories import (
    get_profile, update_profile, get_settings, update_settings,
    get_courses, update_course,
    reset_all_data, export_all_data, import_all_data
)
from config import (
    ASSESSMENT_TYPES,
    CHRIST_MCA_GRADE_SCALE_4PT,
    CHRIST_MCA_GRADE_SCALE_10PT,
    DEFAULT_GRADE_SCALE_5PT,
    DEFAULT_ASSESSMENT_WEIGHTS,
)
from core.grades import (
    get_course_assessment_components,
    normalize_assessment_type,
    normalize_grade_table,
    validate_assessment_components,
    validate_grade_table,
)
from components.reusable_widgets import render_top_header

def render_settings():
    with get_db_session() as db:
        profile = get_profile(db)
        settings = get_settings(db)
        render_top_header(
            "PROFILE & SETTINGS",
            "Manage your student profile, course assessment structures, grading scale, and data backup.",
            profile=profile,
        )

        tab_profile, tab_academic, tab_backup = st.tabs(["Profile", "Academic Settings", "Backup & Reset"])

        # ----------------- TAB 1: PROFILE -----------------
        with tab_profile:
            with st.form("profile_form"):
                st.subheader("Student Profile")
                p1, p2 = st.columns(2)
                with p1:
                    name = st.text_input("Full Name *", value=profile.name, placeholder="e.g. Jacinta Joseph", help="Used for your personalized greeting.")
                    programme = st.text_input("Degree Programme", value=profile.programme, placeholder="e.g. MCA")
                    university = st.text_input("University / College", value=profile.university, placeholder="e.g. CHRIST (Deemed to be University)")
                with p2:
                    semester = st.text_input("Semester / Trimester", value=profile.semester, placeholder="e.g. Semester 3")
                    reg_no = st.text_input("Register / Roll Number", value=profile.register_number, placeholder="e.g. 2447101")

                with st.expander("Previous Semesters Cumulative CGPA (Optional)", expanded=False):
                    st.caption("Enter your previous cumulative CGPA and total credits to calculate your overall cumulative CGPA.")
                    prev_c1, prev_c2 = st.columns(2)
                    with prev_c1:
                        prev_cgpa = st.number_input("Previous CGPA", min_value=0.0, max_value=10.0, value=float(profile.previous_cgpa or 0.0), step=0.01)
                    with prev_c2:
                        prev_creds = st.number_input("Previous Total Credits", min_value=0, max_value=200, value=int(profile.previous_credits or 0))

                if st.form_submit_button("Save Profile", type="primary"):
                    update_profile(
                        db,
                        name=name.strip(),
                        programme=programme.strip(),
                        university=university.strip(),
                        semester=semester.strip(),
                        register_number=reg_no.strip(),
                        previous_cgpa=prev_cgpa if prev_cgpa > 0 else None,
                        previous_credits=prev_creds if prev_creds > 0 else None
                    )
                    st.success("Profile updated successfully!")
                    st.rerun()

        # ----------------- TAB 2: ACADEMIC SETTINGS -----------------
        with tab_academic:
            # 1. Attendance, Study Limits & Scale
            with st.form("academic_settings_form"):
                st.subheader("Attendance, Study Limits & Grading Scale")
                sc1, sc2, sc3 = st.columns(3)
                with sc1:
                    att_cutoff = st.number_input("Overall Aggregate Cutoff (%)", min_value=50.0, max_value=100.0, value=float(settings.overall_attendance_cutoff), step=1.0)
                    subj_cutoff = st.number_input("Default Subject Cutoff (%)", min_value=50.0, max_value=100.0, value=float(getattr(settings, "default_subject_attendance_cutoff", 75.0) or 75.0), step=1.0)
                with sc2:
                    wkday_hrs = st.number_input("Weekday Study Hours Limit", min_value=1.0, max_value=12.0, value=float(settings.weekday_study_hours), step=0.5)
                    cur_unit = getattr(settings, "attendance_unit", "hours") or "hours"
                    att_unit = st.selectbox("Attendance Tracking Unit", ["hours", "classes"], index=0 if cur_unit == "hours" else 1)
                with sc3:
                    wkend_hrs = st.number_input("Weekend Study Hours Limit", min_value=1.0, max_value=16.0, value=float(settings.weekend_study_hours), step=0.5)
                    scale_options = [4.0, 10.0, 5.0]
                    cur_scale = float(getattr(settings, "cgpa_scale", 4.0) or 4.0)
                    if cur_scale not in scale_options:
                        scale_options.append(cur_scale)
                    cgpa_scale_val = st.selectbox(
                        "University CGPA Scale",
                        scale_options,
                        index=scale_options.index(cur_scale),
                        help="Official Christ University MCA grade points are configured on a 4.0 or 10.0 scale.",
                    )

                if st.form_submit_button("Save Attendance & Scale Settings", type="primary"):
                    update_settings(
                        db,
                        overall_attendance_cutoff=att_cutoff,
                        default_subject_attendance_cutoff=subj_cutoff,
                        attendance_unit=att_unit,
                        weekday_study_hours=wkday_hrs,
                        weekend_study_hours=wkend_hrs,
                        cgpa_scale=cgpa_scale_val,
                    )
                    st.success("Academic attendance & scale settings saved!")
                    st.rerun()

            # 2. Course-Specific Assessment Configurations
            st.markdown("---")
            st.markdown("#### Course-Specific Assessment Configurations")
            st.caption(
                "Configure Theory, Hybrid / Lab, and Practical courses independently. "
                "Changing one subject does not affect others, and active component weightages must sum to exactly 100%."
            )

            all_courses = get_courses(db)
            if not all_courses:
                st.info("No courses enrolled yet. Add courses in the Courses page first.")
            else:
                overview_rows = []
                for crs in all_courses:
                    ctype = normalize_assessment_type(getattr(crs, "assessment_type", "Theory"))
                    comps = get_course_assessment_components(
                        assessment_type=ctype,
                        assessment_config_json=getattr(crs, "assessment_config_json", None),
                    )
                    total_w = round(sum(float(x.get("weight", 0.0)) for x in comps), 2)
                    has_att = any(bool(x.get("is_attendance")) and float(x.get("weight", 0.0)) > 0 for x in comps)
                    overview_rows.append({
                        "Course": crs.name,
                        "Code": getattr(crs, "course_code", None) or "Unset",
                        "Credits": crs.credits,
                        "Type": ctype,
                        "Attendance": "5%" if has_att else "0% (Disabled)",
                        "Weight Total": f"{total_w:g}%",
                    })
                st.dataframe(pd.DataFrame(overview_rows), use_container_width=True, hide_index=True)

                course_labels = {f"{c.name} ({c.credits} cr)": c for c in all_courses}
                selected_label = st.selectbox(
                    "Select Subject to Configure",
                    list(course_labels.keys()),
                    key="settings_assessment_course_select",
                )
                sel_course = course_labels[selected_label]
                saved_type = normalize_assessment_type(getattr(sel_course, "assessment_type", "Theory"))

                cfg_c1, cfg_c2, cfg_c3 = st.columns([1.4, 1.4, 1.2])
                with cfg_c1:
                    chosen_type = st.selectbox(
                        "Course Assessment Type",
                        ASSESSMENT_TYPES,
                        index=ASSESSMENT_TYPES.index(saved_type) if saved_type in ASSESSMENT_TYPES else 0,
                        key=f"cfg_type_{sel_course.id}",
                    )
                with cfg_c2:
                    course_code_val = st.text_input(
                        "Course Code (for Portal Sync)",
                        value=getattr(sel_course, "course_code", None) or "",
                        placeholder="e.g. MCA231T",
                        key=f"cfg_code_{sel_course.id}",
                    )
                with cfg_c3:
                    att_enabled_default = (chosen_type != "Practical")
                    st.markdown("<div style='height: 26px;'></div>", unsafe_allow_html=True)
                    load_template_clicked = st.button(
                        f"Load {chosen_type} Defaults",
                        key=f"load_tpl_{sel_course.id}",
                        use_container_width=True,
                    )

                state_draft_key = f"cfg_draft_{sel_course.id}_{chosen_type}"
                if load_template_clicked or state_draft_key not in st.session_state:
                    if load_template_clicked or chosen_type != saved_type:
                        base_comps = get_course_assessment_components(chosen_type, None)
                    else:
                        base_comps = get_course_assessment_components(
                            chosen_type, getattr(sel_course, "assessment_config_json", None)
                        )
                    st.session_state[state_draft_key] = base_comps
                    if load_template_clicked:
                        st.rerun()

                if chosen_type == "Practical":
                    att_enabled = False
                    st.caption("Practical course selected: Attendance weightage is locked at **0%** and excluded from portal fetching.")
                else:
                    att_has_row = any(bool(x.get("is_attendance")) for x in st.session_state[state_draft_key])
                    att_enabled = st.checkbox(
                        "Include Attendance Component (5% / 5 marks)",
                        value=att_has_row if att_enabled_default else False,
                        key=f"cfg_att_toggle_{sel_course.id}_{chosen_type}",
                    )

                raw_draft = list(st.session_state[state_draft_key])
                if not att_enabled:
                    raw_draft = [x for x in raw_draft if not x.get("is_attendance")]
                elif not any(x.get("is_attendance") for x in raw_draft):
                    raw_draft.append({
                        "name": "Attendance",
                        "weight": 5.0,
                        "max_marks": 5.0,
                        "is_attendance": True,
                        "aliases": [],
                    })

                editor_rows = [
                    {
                        "name": str(item.get("name", "")),
                        "max_marks": float(item.get("max_marks", 100.0)),
                        "weight": float(item.get("weight", 0.0)),
                        "is_attendance": bool(item.get("is_attendance", False)),
                    }
                    for item in raw_draft
                ]
                comp_df = pd.DataFrame(editor_rows)
                edited_comp_df = st.data_editor(
                    comp_df,
                    num_rows="dynamic",
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "name": st.column_config.TextColumn("Component Name", required=True),
                        "max_marks": st.column_config.NumberColumn("Max Marks", min_value=1.0, max_value=500.0, step=1.0),
                        "weight": st.column_config.NumberColumn("Weightage (%)", min_value=0.0, max_value=100.0, step=0.5),
                        "is_attendance": st.column_config.CheckboxColumn(
                            "Attendance?",
                            disabled=(chosen_type == "Practical"),
                        ),
                    },
                    key=f"comp_editor_{sel_course.id}_{chosen_type}",
                )

                cleaned_comps = []
                for _, row in edited_comp_df.iterrows():
                    cname = str(row.get("name") or "").strip()
                    if not cname:
                        continue
                    is_att_flag = bool(row.get("is_attendance", False))
                    if chosen_type == "Practical":
                        is_att_flag = False
                    cleaned_comps.append({
                        "name": cname,
                        "max_marks": float(row.get("max_marks") or 0.0),
                        "weight": float(row.get("weight") or 0.0),
                        "is_attendance": is_att_flag,
                    })

                is_cfg_valid, cfg_err = validate_assessment_components(cleaned_comps, assessment_type=chosen_type)
                total_comp_weight = round(sum(float(c["weight"]) for c in cleaned_comps), 2)
                if is_cfg_valid:
                    st.success(f"Total configured weightage for **{sel_course.name}**: **{total_comp_weight:g}%** (Valid 100%).")
                else:
                    st.error(f"Invalid configuration ({total_comp_weight:g}%): {cfg_err}")

                if st.button(
                    f"Save Assessment Config for {sel_course.name}",
                    type="primary",
                    key=f"save_cfg_{sel_course.id}",
                    disabled=not is_cfg_valid,
                ):
                    extra_fields = (
                        {"attendance_marks_override": None, "portal_attendance_pct": None, "attendance_sync_source": "disabled"}
                        if chosen_type == "Practical"
                        else ({"attendance_sync_source": "manual"} if getattr(sel_course, "attendance_sync_source", None) == "disabled" else {})
                    )
                    update_course(
                        db,
                        sel_course.id,
                        course_code=course_code_val.strip() or None,
                        assessment_type=chosen_type,
                        assessment_config_json=json.dumps(cleaned_comps),
                        **extra_fields,
                    )
                    st.session_state.pop(state_draft_key, None)
                    st.success(f"Saved {chosen_type} assessment configuration for {sel_course.name}!")
                    st.rerun()

            # 3. Editable Grade Table (Christ University MCA Official / Customizable)
            st.markdown("---")
            cur_scale_disp = float(getattr(settings, "cgpa_scale", 4.0) or 4.0)
            st.markdown(f"#### Grading Scale Configuration ({cur_scale_disp:g}.0 Scale)")
            st.caption(
                "Official Christ University grading scale uses a 40% minimum pass threshold per subject and aggregate "
                "(O: >=80% [4.0], A+: 70-79.99% [3.6], A: 60-69.99% [3.2], B+: 55-59.99% [2.8], "
                "B: 50-54.99% [2.4], C: 45-49.99% [2.0], P: 40-44.99% [1.6], F: <40% [0.0]). "
                "Displayed grades and grade points strictly read from this unified configuration."
            )

            pbtn1, pbtn2, pbtn3 = st.columns(3)
            with pbtn1:
                if st.button("Load Christ MCA 4.0 Scale", use_container_width=True):
                    update_settings(
                        db,
                        cgpa_scale=4.0,
                        grade_table_json=json.dumps(CHRIST_MCA_GRADE_SCALE_4PT),
                    )
                    st.success("Loaded official Christ University MCA 4.0 grading scale!")
                    st.rerun()
            with pbtn2:
                if st.button("Load Christ MCA 10.0 Scale", use_container_width=True):
                    update_settings(
                        db,
                        cgpa_scale=10.0,
                        grade_table_json=json.dumps(CHRIST_MCA_GRADE_SCALE_10PT),
                    )
                    st.success("Loaded official Christ University MCA 10.0 grading scale!")
                    st.rerun()
            with pbtn3:
                if st.button("Load 5.0 Custom Scale", use_container_width=True):
                    update_settings(
                        db,
                        cgpa_scale=5.0,
                        grade_table_json=json.dumps(DEFAULT_GRADE_SCALE_5PT),
                    )
                    st.success("Loaded 5.0 custom grading scale!")
                    st.rerun()

            current_table = normalize_grade_table(
                json.loads(settings.grade_table_json or json.dumps(CHRIST_MCA_GRADE_SCALE_4PT))
            )
            grade_df = pd.DataFrame(current_table)

            edited_grade_df = st.data_editor(
                grade_df,
                num_rows="dynamic",
                use_container_width=True,
                hide_index=True,
                column_config={
                    "min": st.column_config.NumberColumn("Min %", min_value=0.0, max_value=100.0, step=0.1),
                    "max": st.column_config.NumberColumn("Max %", min_value=0.0, max_value=100.0, step=0.1),
                    "grade": st.column_config.TextColumn("Grade Letter", required=True),
                    "points": st.column_config.NumberColumn("Grade Points", min_value=0.0, max_value=10.0, step=0.1),
                    "description": st.column_config.TextColumn("Description"),
                },
                key="grade_table_editor"
            )

            if st.button("Save Grade Table Changes", type="primary"):
                updated_table_data = edited_grade_df.to_dict(orient="records")
                ok_gt, gt_err = validate_grade_table(updated_table_data, scale=cur_scale_disp)
                if not ok_gt:
                    st.error(f"Invalid grade table: {gt_err}")
                else:
                    update_settings(db, grade_table_json=json.dumps(normalize_grade_table(updated_table_data)))
                    st.success("Grade table validated and saved!")
                    st.rerun()

        # ----------------- TAB 3: BACKUP & RESET -----------------
        with tab_backup:
            st.subheader("Data Export & Import Backup")
            st.caption("Keep a backup of your courses, attendance, marks, and study planner on your local machine.")

            # Export JSON
            backup_data = export_all_data(db)
            json_str = json.dumps(backup_data, indent=2)
            st.download_button(
                label="Download Complete Data Backup (JSON)",
                data=json_str,
                file_name="unipilot_academic_backup.json",
                mime="application/json",
                use_container_width=True
            )

            st.markdown("---")
            st.subheader("Restore from Backup")
            uploaded_file = st.file_uploader("Upload UniPilot JSON Backup File", type=["json"])
            if uploaded_file is not None:
                try:
                    loaded_json = json.load(uploaded_file)
                    if st.button("Confirm Restore from Backup", type="primary"):
                        import_all_data(db, loaded_json)
                        st.success("Data successfully restored from backup!")
                        st.rerun()
                except Exception as e:
                    st.error(f"Invalid backup file format: {e}")

            st.markdown("---")
            st.subheader("Danger Zone")
            st.warning("Reset all data will wipe all courses, attendance records, marks, and tasks. The app will return to a completely empty state.")
            
            confirm_reset = st.checkbox("I understand that this action is irreversible and deletes all my data.")
            if st.button("Reset All Data", type="secondary", disabled=not confirm_reset):
                reset_all_data(db)
                st.success("All data has been wiped. App is now completely empty.")
                st.rerun()

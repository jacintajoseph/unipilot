import streamlit as st
import json
import pandas as pd
from database.db import get_db_session
from database.repositories import (
    get_profile, update_profile, get_settings, update_settings,
    reset_all_data, export_all_data, import_all_data
)
from config import DEFAULT_GRADE_SCALE_5PT, DEFAULT_ASSESSMENT_WEIGHTS

def render_settings():
    st.markdown("## Profile & Settings")
    st.caption("Manage your student profile, attendance thresholds, 5.0 grade table, and data backup.")

    with get_db_session() as db:
        profile = get_profile(db)
        settings = get_settings(db)

        tab_profile, tab_academic, tab_ai, tab_backup = st.tabs(["Profile", "Academic Settings", "Gemini AI Setup", "Backup & Reset"])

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
            # 1. Attendance & Hours
            with st.form("academic_settings_form"):
                st.subheader("Attendance & Study Limits")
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
                    cgpa_scale_val = st.number_input("CGPA Scale", min_value=4.0, max_value=10.0, value=float(settings.cgpa_scale), step=1.0)

                # 2. Assessment Weights
                st.markdown("#### Assessment Component Weightages (%)")
                st.caption("Must sum to exactly 100%. Shows a warning if the total is different.")
                weights_dict = json.loads(settings.assessment_weights_json or json.dumps(DEFAULT_ASSESSMENT_WEIGHTS))
                
                wc1, wc2, wc3, wc4 = st.columns(4)
                with wc1:
                    w_cia1 = st.number_input("CIA 1 (%)", min_value=0.0, max_value=100.0, value=float(weights_dict.get("CIA 1", 20.0)), step=5.0)
                with wc2:
                    w_cia2 = st.number_input("CIA 2 (Mid-sem) (%)", min_value=0.0, max_value=100.0, value=float(weights_dict.get("CIA 2", 25.0)), step=5.0)
                with wc3:
                    w_cia3 = st.number_input("CIA 3 (%)", min_value=0.0, max_value=100.0, value=float(weights_dict.get("CIA 3", 25.0)), step=5.0)
                with wc4:
                    w_endsem = st.number_input("End-sem (%)", min_value=0.0, max_value=100.0, value=float(weights_dict.get("End-sem", 30.0)), step=5.0)

                total_weight = w_cia1 + w_cia2 + w_cia3 + w_endsem
                if total_weight != 100.0:
                    st.warning(f"Assessment weightages currently sum to **{total_weight:.1f}%** (should be 100%).")
                else:
                    st.success(f"Assessment weightages sum to 100%.")

                if st.form_submit_button("Save Academic Settings", type="primary"):
                    new_weights = {
                        "CIA 1": w_cia1,
                        "CIA 2": w_cia2,
                        "CIA 3": w_cia3,
                        "End-sem": w_endsem
                    }
                    update_settings(
                        db,
                        overall_attendance_cutoff=att_cutoff,
                        default_subject_attendance_cutoff=subj_cutoff,
                        attendance_unit=att_unit,
                        weekday_study_hours=wkday_hrs,
                        weekend_study_hours=wkend_hrs,
                        cgpa_scale=cgpa_scale_val,
                        assessment_weights_json=json.dumps(new_weights)
                    )
                    st.success("Academic settings saved!")
                    st.rerun()

            # 3. Editable Grade Table
            st.markdown("---")
            st.markdown("#### Editable Grade Table (5.0 Scale)")
            st.caption("Configure percentage boundaries, letter grades, and corresponding grade points. Edit directly in the table below.")

            current_table = json.loads(settings.grade_table_json or json.dumps(DEFAULT_GRADE_SCALE_5PT))
            grade_df = pd.DataFrame(current_table)
            
            edited_grade_df = st.data_editor(
                grade_df,
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "min": st.column_config.NumberColumn("Min %", min_value=0.0, max_value=100.0, step=0.1),
                    "max": st.column_config.NumberColumn("Max %", min_value=0.0, max_value=100.0, step=0.1),
                    "grade": st.column_config.TextColumn("Grade Letter"),
                    "points": st.column_config.NumberColumn("Grade Points", min_value=0.0, max_value=10.0, step=0.1),
                },
                key="grade_table_editor"
            )

            if st.button("Save Grade Table Changes"):
                updated_table_data = edited_grade_df.to_dict(orient="records")
                update_settings(db, grade_table_json=json.dumps(updated_table_data))
                st.success("Grade table updated successfully!")
                st.rerun()

        # ----------------- TAB 3: GEMINI AI SETUP -----------------
        with tab_ai:
            st.subheader("Google Gemini API Integration")
            st.caption("Powers syllabus topic extraction, smart schedule adjustments, study notes, and quizzes.")

            from core.ai_service import AIService, get_gemini_api_key
            current_key = get_gemini_api_key()
            service = AIService()

            if service.is_configured():
                st.success(" **Gemini API is active and connected!** Using model `gemini-2.5-flash` via official `google-genai` SDK.")
            else:
                st.info(" **Gemini API key is currently not configured.** UniPilot is running in offline heuristic fallback mode.")

            st.markdown("#### How to get a free Gemini API Key:")
            st.markdown(
                """
                1. Go to [Google AI Studio](https://aistudio.google.com/app/apikey).
                2. Sign in with your Google account and click **Create API Key**.
                3. Copy your key and save it using any of the methods below.
                """
            )

            st.markdown("---")
            st.markdown("#### Method 1: Enter Key Directly in App")
            input_key = st.text_input("Gemini API Key", value=current_key, type="password", placeholder="AIzaSy...", help="Your key is kept safe and never displayed in plain text.")
            
            c_k1, c_k2, _ = st.columns([1.5, 1.5, 3])
            with c_k1:
                if st.button("Save API Key", type="primary", key="save_gemini_key_btn"):
                    if input_key.strip():
                        st.session_state["GEMINI_API_KEY"] = input_key.strip()
                        try:
                            import os
                            secrets_path = os.path.join(os.getcwd(), ".streamlit", "secrets.toml")
                            with open(secrets_path, "w") as f:
                                f.write(f'GEMINI_API_KEY = "{input_key.strip()}"\n')
                        except Exception:
                            pass
                        st.success("API Key saved! Gemini features are now active.")
                        st.rerun()
                    else:
                        st.error("Please enter a non-empty API key.")
            with c_k2:
                if st.button("Test Connection", key="test_gemini_key_btn"):
                    with st.spinner("Testing connection to Gemini..."):
                        test_service = AIService(api_key=input_key.strip() or current_key)
                        res, err = test_service.generate_text("Reply with 'Gemini connection verified!' only.")
                        if res:
                            st.success(f"Success: {res.strip()}")
                        else:
                            st.error(f"Connection failed: {err}")

            st.markdown("---")
            st.markdown("#### Method 2: Configure via Files (Local or Production)")
            st.markdown(
                """
                - **Option A (`.streamlit/secrets.toml`)**:
                  ```toml
                  GEMINI_API_KEY = "AIzaSyYourActualKeyHere"
                 ```
                - **Option B (`.env` file)**:
                  ```bash
                  GEMINI_API_KEY="AIzaSyYourActualKeyHere"
                 ```
                - **Option C (Environment Variable)**:
                  ```bash
                  export GEMINI_API_KEY="AIzaSyYourActualKeyHere"
                 streamlit run app.py
                  ```
                """
            )

        # ----------------- TAB 4: BACKUP & RESET -----------------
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

import html
import streamlit as st
import datetime
import pandas as pd
import json
from config import ASSESSMENT_TYPES
from core.grades import normalize_assessment_type
from database.db import get_db_session
from database.repositories import (
    get_courses, get_course_by_id, create_course, update_course, delete_course,
    change_course_assessment_type, get_settings, create_task, get_tasks, get_profile
)
from core.ai_service import AIService
from core.scheduler import distribute_topics_into_tasks
from core.pdf_extractor import extract_text_from_pdf
from components.reusable_widgets import render_top_header

def render_courses():
    with get_db_session() as db:
        profile = get_profile(db)
        render_top_header(
            "COURSES & SYLLABUS",
            "Manage courses, upload syllabi (PDF or text), edit topics, and auto-schedule study plans.",
            profile=profile,
        )
        settings = get_settings(db)
        courses = get_courses(db)

        tab_list, tab_add, tab_syllabus = st.tabs([
            "Course List & Syllabus",
            "Add New Course",
            "Syllabus to Study Plan"
        ])

        # ----------------- TAB 1: COURSE LIST & SYLLABUS -----------------
        with tab_list:
            dot_palette = ["#2EA473", "#DE9A2E", "#5B50C6", "#2B8AC6", "#2F6E7E", "#D44E82"]
            if not courses:
                st.info("No courses added yet. Click **Add New Course** to get started.")
            else:
                for idx_c, c in enumerate(courses):
                    dot_color = dot_palette[idx_c % len(dot_palette)]
                    with st.container(key=f"outlined_card_course_{c.id}"):
                        col_c1, col_c2, col_c3, col_c4, col_c5 = st.columns([3, 1.2, 2, 2, 1.2])
                        with col_c1:
                            st.markdown(f"<span style='color:{dot_color}; font-size:14px;'>●</span> <span style='color:#243447; font-weight:800; font-size:15.5px;'>{c.name}</span>", unsafe_allow_html=True)
                        with col_c2:
                            st.markdown(f"<div style='padding-top:2px; font-size:13.5px; color:#243447;'><b>{c.credits}</b> credits</div>", unsafe_allow_html=True)
                        with col_c3:
                            exp_txt = f"{c.total_classes_expected} classes" if c.total_classes_expected else "Not set"
                            st.markdown(f"<div style='padding-top:2px; font-size:13.5px; color:#243447;'>Expected: <b>{exp_txt}</b></div>", unsafe_allow_html=True)
                        with col_c4:
                            exam_txt = c.exam_date.strftime("%b %d, %Y") if c.exam_date else "Not set"
                            st.markdown(f"<div style='padding-top:2px; font-size:13.5px; color:#243447;'>Exam: <b>{exam_txt}</b></div>", unsafe_allow_html=True)
                        with col_c5:
                            if st.button("Delete", key=f"del_course_{c.id}", help=f"Delete course {c.name}"):
                                delete_course(db, c.id)
                                st.toast(f"Deleted course {c.name}")
                                st.rerun()

                        # Syllabus & Assessment Type Badges
                        cur_atype = normalize_assessment_type(getattr(c, "assessment_type", "Theory"))
                        code_str = getattr(c, "course_code", None)
                        type_badge_txt = f"{cur_atype}" + (f" • {html.escape(code_str)}" if code_str else "")
                        type_badge_html = (
                            f"<span style='display:inline-block; background:#E9EFF5; color:#243447; "
                            f"border:1px solid #C5D4E4; padding:3px 10px; border-radius:999px; "
                            f"font-size:12px; font-weight:700; margin-right:6px; margin-bottom:8px;'>"
                            f"{html.escape(type_badge_txt)}</span>"
                        )
                        if c.syllabus_topics_json:
                            try:
                                s_topics = json.loads(c.syllabus_topics_json)
                                st.markdown(f"{type_badge_html}<span style='display:inline-block; background:#D9E6F2; color:#243447; border:1px solid #B5CBE0; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:700; margin-bottom:8px;'>Syllabus: {len(s_topics)} topics saved</span>", unsafe_allow_html=True)
                            except Exception:
                                st.markdown(f"{type_badge_html}<span style='display:inline-block; background:#D9E6F2; color:#243447; border:1px solid #B5CBE0; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:700; margin-bottom:8px;'>Syllabus: Uploaded</span>", unsafe_allow_html=True)
                        else:
                            st.markdown(f"{type_badge_html}<span style='display:inline-block; background:#F8EBD8; color:#8A5300; border:1px solid #EAD1AE; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; margin-bottom:8px;'>Syllabus: None uploaded (AI will use standard curriculum)</span>", unsafe_allow_html=True)

                        # Syllabus Management Expander
                        with st.expander(f"Upload or View Syllabus for {c.name}", expanded=False):
                            st.caption(f"Upload a syllabus PDF or paste topics for **{c.name}**. UniPilot AI uses this to create targeted study tasks.")
                            syl_up1, syl_up2 = st.columns([1, 1])
                            with syl_up1:
                                uploaded_pdf = st.file_uploader(f"Upload PDF for {c.name}", type=["pdf"], key=f"syl_pdf_{c.id}")
                            with syl_up2:
                                pasted_txt = st.text_area(f"Or Paste Syllabus Text for {c.name}", value=c.syllabus_text or "", height=100, key=f"syl_txt_{c.id}", placeholder="Unit 1: Fundamentals...\nUnit 2: Core Concepts...\nUnit 3: Applications...")

                            b1, b2, _ = st.columns([2, 1.5, 2])
                            with b1:
                                if st.button(f"Extract & Save Syllabus", key=f"btn_save_syl_{c.id}", type="primary"):
                                    raw_text = ""
                                    if uploaded_pdf:
                                        raw_text = extract_text_from_pdf(uploaded_pdf)
                                    elif pasted_txt.strip():
                                        raw_text = pasted_txt.strip()

                                    if not raw_text:
                                        st.error("Please upload a PDF or enter text.")
                                    else:
                                        with st.spinner(f"Extracting topics for {c.name} with AI..."):
                                            ai = AIService()
                                            extracted, _ = ai.extract_syllabus_topics(raw_text, course_name=c.name)
                                            update_course(db, c.id, syllabus_text=raw_text, syllabus_topics_json=json.dumps(extracted))
                                            st.success(f"Extracted and saved {len(extracted)} topics for {c.name}!")
                                            st.rerun()
                            with b2:
                                if c.syllabus_topics_json:
                                    if st.button(f"Clear Syllabus", key=f"btn_clr_syl_{c.id}"):
                                        update_course(db, c.id, syllabus_text=None, syllabus_topics_json=None)
                                        st.info(f"Cleared syllabus for {c.name}")
                                        st.rerun()

                            # Show saved topics breakdown by Unit
                            if c.syllabus_topics_json:
                                try:
                                    preview_topics = json.loads(c.syllabus_topics_json)
                                    unit_groups = {}
                                    for t in preview_topics:
                                        u = t.get("unit", "Unit 1")
                                        unit_groups.setdefault(u, []).append(t)

                                    st.markdown(f"**Extracted Syllabus Structure ({len(unit_groups)} Units, {len(preview_topics)} Topics):**")
                                    for u_name, u_top_list in unit_groups.items():
                                        tot_u_hours = sum(t.get("estimated_hours", 2.0) for t in u_top_list)
                                        with st.expander(f" {u_name} — {len(u_top_list)} topics ({tot_u_hours:.1f}h total)", expanded=False):
                                            for top in u_top_list:
                                                diff_color = "#10B981"if top.get("difficulty") == "easy"else ("#F59E0B"if top.get("difficulty") == "medium"else "#EF4444")
                                                st.markdown(
                                                    f"- **{top.get('topic')}** "
                                                    f"<span style='color: #567C8D; font-size: 13px;'>({top.get('estimated_hours', 1.5)}h)</span> "
                                                    f"<span style='color: {diff_color}; font-size: 12px; font-weight: 600;'>[{top.get('difficulty', 'medium').upper()}]</span>",
                                                    unsafe_allow_html=True
                                                )
                                except Exception:
                                    pass

                        # Inline expander for editing course parameters
                        with st.expander(f"Edit Course Details ({c.name})", expanded=False):
                            with st.form(f"edit_course_form_{c.id}"):
                                prev_atype = normalize_assessment_type(getattr(c, "assessment_type", "Theory"))
                                ec1, ec2 = st.columns(2)
                                with ec1:
                                    edit_name = st.text_input("Course Name", value=c.name)
                                    edit_code = st.text_input("Course Code (for Portal Sync)", value=getattr(c, "course_code", None) or "", placeholder="e.g. MCA231T")
                                    edit_credits = st.number_input("Credits", min_value=1, max_value=10, value=int(c.credits))
                                    edit_cutoff = st.number_input(
                                        "Attendance Cutoff (%)",
                                        min_value=50.0,
                                        max_value=100.0,
                                        value=float(c.cutoff_pct or getattr(settings, "default_subject_attendance_cutoff", 75.0) or 75.0),
                                        step=1.0,
                                        help="Leave as default or set a course-specific cutoff."
                                    )
                                with ec2:
                                    edit_assessment_type = st.selectbox(
                                        "Course Assessment Type",
                                        ASSESSMENT_TYPES,
                                        index=ASSESSMENT_TYPES.index(prev_atype) if prev_atype in ASSESSMENT_TYPES else 0,
                                        key=f"edit_atype_{c.id}",
                                        help="Switching type loads its default component weightages without affecting other subjects.",
                                    )
                                    edit_expected = st.number_input(
                                        "Total Classes Expected in Semester",
                                        min_value=0,
                                        max_value=200,
                                        value=int(c.total_classes_expected or 0),
                                        help="Used to compute how many classes you can still miss."
                                    )
                                    has_exam = st.checkbox("Set Exam Date", value=(c.exam_date is not None), key=f"has_ex_{c.id}")
                                    edit_exam_date = None
                                    if has_exam:
                                        edit_exam_date = st.date_input("Exam Date", value=c.exam_date or datetime.date.today(), key=f"ex_d_{c.id}")

                                if st.form_submit_button("Save Course Details", type="primary"):
                                    update_course(
                                        db,
                                        course_id=c.id,
                                        name=edit_name.strip(),
                                        course_code=edit_code.strip() or None,
                                        credits=edit_credits,
                                        total_classes_expected=edit_expected if edit_expected > 0 else None,
                                        cutoff_pct=edit_cutoff,
                                        exam_date=edit_exam_date
                                    )
                                    if edit_assessment_type != prev_atype:
                                        change_course_assessment_type(db, c.id, edit_assessment_type)
                                    st.success(f"Updated {edit_name} ({edit_assessment_type})")
                                    st.rerun()

        # ----------------- TAB 2: ADD COURSE -----------------
        with tab_add:
            with st.form("add_course_form"):
                st.subheader("Add a Course")
                c1, c2 = st.columns(2)
                with c1:
                    new_name = st.text_input("Course Name *", placeholder="e.g. Python Programming")
                    new_code = st.text_input("Course Code (optional)", placeholder="e.g. MCA231T")
                    new_credits = st.number_input("Credits *", min_value=1, max_value=10, value=4, help="Course credit weightage used for SGPA/CGPA calculation.")
                    new_cutoff = st.number_input(
                        "Attendance Cutoff % (optional)",
                        min_value=50.0,
                        max_value=100.0,
                        value=float(getattr(settings, "default_subject_attendance_cutoff", 75.0) or 75.0),
                        step=1.0,
                        help="Defaults to your subject cutoff in Settings (75%)."
                    )
                with c2:
                    new_assessment_type = st.selectbox(
                        "Assessment Type *",
                        ASSESSMENT_TYPES,
                        index=0,
                        help="Theory (10/25/10/50/5%), Hybrid / Lab (12.5/25/12.5/25/20/5%), or Practical (custom, 0% attendance).",
                    )
                    new_expected = st.number_input(
                        "Total Classes Expected in Semester",
                        min_value=0,
                        max_value=200,
                        value=45,
                        help="Needed to calculate how many classes you can still miss."
                    )
                    add_has_exam = st.checkbox("Has Scheduled Exam Date?", value=False)
                    new_exam_date = None
                    if add_has_exam:
                        new_exam_date = st.date_input("Exam Date", value=datetime.date.today() + datetime.timedelta(days=60))

                new_syl_text = st.text_area("Initial Syllabus Outline / Topics (optional)", placeholder="Unit 1: Intro\nUnit 2: Core Algorithms...", height=70)

                submitted = st.form_submit_button("Add Course", type="primary")
                if submitted:
                    if not new_name.strip():
                        st.error("Please enter a course name.")
                    else:
                        topics_json = None
                        if new_syl_text.strip():
                            ai = AIService()
                            ext_topics, _ = ai.extract_syllabus_topics(new_syl_text.strip(), course_name=new_name.strip())
                            topics_json = json.dumps(ext_topics)

                        new_c = create_course(
                            db,
                            name=new_name.strip(),
                            credits=new_credits,
                            course_code=new_code.strip() or None,
                            assessment_type=new_assessment_type,
                            total_classes_expected=new_expected if new_expected > 0 else None,
                            cutoff_pct=new_cutoff,
                            exam_date=new_exam_date
                        )
                        if new_syl_text.strip():
                            update_course(db, new_c.id, syllabus_text=new_syl_text.strip(), syllabus_topics_json=topics_json)

                        st.success(f"Added course '{new_name}' successfully!")
                        st.rerun()

        # ----------------- TAB 3: SYLLABUS TO STUDY PLAN -----------------
        with tab_syllabus:
            st.subheader("Extract Syllabus to Generate Study Plan")
            st.caption("Upload a syllabus PDF or paste topics. The AI structures them into units and topics, then our deterministic scheduler automatically schedules them before your exam.")

            if not courses:
                st.info("Please add at least one course before extracting syllabus.")
                return

            sel_c_name = st.selectbox("Select Target Course", options=[c.name for c in courses], key="syl_course_sel")
            target_course = next((c for c in courses if c.name == sel_c_name), None)

            # Pre-load stored syllabus when switching course
            current_loaded = st.session_state.get("active_syl_course_id")
            if target_course and current_loaded != target_course.id:
                st.session_state["active_syl_course_id"] = target_course.id
                if target_course.syllabus_topics_json:
                    try:
                        st.session_state["extracted_topics"] = json.loads(target_course.syllabus_topics_json)
                    except Exception:
                        st.session_state["extracted_topics"] = []
                else:
                    st.session_state["extracted_topics"] = []

            if target_course and target_course.syllabus_topics_json:
                st.info(f"**Active Stored Syllabus:** {target_course.name} has {len(st.session_state.get('extracted_topics', []))} topics saved in the database.")

            input_mode = st.radio("Input Source", ["Upload PDF", "Paste Syllabus Text"], horizontal=True)
            raw_syllabus_text = target_course.syllabus_text if (target_course and target_course.syllabus_text and input_mode == "Paste Syllabus Text") else ""

            if input_mode == "Upload PDF":
                uploaded_pdf = st.file_uploader("Upload Course Syllabus PDF", type=["pdf"], key="syl_pdf_uploader")
                if uploaded_pdf:
                    raw_syllabus_text = extract_text_from_pdf(uploaded_pdf)
                    st.success(f"Extracted {len(raw_syllabus_text)} characters from '{uploaded_pdf.name}'")
            else:
                raw_syllabus_text = st.text_area(
                    "Paste Syllabus or Topic Outline",
                    value=raw_syllabus_text,
                    height=180,
                    placeholder="Unit 1: Python Basics - Variables, loops, functions\nUnit 2: OOP & Decorators - Classes, closures, generators\nUnit 3: Database & Async - SQLite, asyncio pipelines...",
                    key="syl_text_paste"
                )

            # AI Extraction trigger
            if st.button("Extract & Structure Topics", type="primary", disabled=not bool(raw_syllabus_text.strip())):
                with st.spinner("Analyzing syllabus and extracting topics with AI..."):
                    ai = AIService()
                    topics, err = ai.extract_syllabus_topics(raw_syllabus_text, course_name=target_course.name)
                    if err and not topics:
                        st.error(err)
                    else:
                        st.session_state["extracted_topics"] = topics
                        # Persist to database Course model!
                        update_course(
                            db,
                            target_course.id,
                            syllabus_text=raw_syllabus_text,
                            syllabus_topics_json=json.dumps(topics)
                        )
                        st.success(f"Structured {len(topics)} topics successfully and saved syllabus to {target_course.name}!")

            # Editable Table (st.data_editor)
            if "extracted_topics"in st.session_state and st.session_state["extracted_topics"]:
                st.markdown("---")
                st.markdown("#### Review & Edit Extracted Topics")
                st.caption("You can add, edit, change estimated hours, or adjust difficulty before generating the study plan.")

                df_topics = pd.DataFrame(st.session_state["extracted_topics"])
                edited_df = st.data_editor(
                    df_topics,
                    num_rows="dynamic",
                    use_container_width=True,
                    column_config={
                        "unit": st.column_config.TextColumn("Unit / Module"),
                        "topic": st.column_config.TextColumn("Topic Name"),
                        "estimated_hours": st.column_config.NumberColumn("Hours", min_value=0.5, max_value=8.0, step=0.5),
                        "difficulty": st.column_config.SelectboxColumn("Difficulty", options=["easy", "medium", "hard"])
                    },
                    key="topics_editor"
                )

                if st.button("Save Edited Topics to Course", key="btn_save_edited_topics"):
                    topics_list = edited_df.to_dict(orient="records")
                    st.session_state["extracted_topics"] = topics_list
                    update_course(db, target_course.id, syllabus_topics_json=json.dumps(topics_list))
                    st.success(f"Saved {len(topics_list)} topics to {target_course.name}!")
                    st.rerun()

                # Scheduling Settings Section
                st.markdown("---")
                st.markdown("#### ⏱ Step 2: Generate Study Plan")
                st.caption("Our deterministic scheduling engine distributes topics across available days before the exam, scheduling hard topics first and reserving the final days for revision.")

                sched_col1, sched_col2, sched_col3 = st.columns(3)
                with sched_col1:
                    plan_start = st.date_input("Start Date", value=datetime.date.today(), key="plan_start_d")
                with sched_col2:
                    default_exam = target_course.exam_date if target_course.exam_date else (datetime.date.today() + datetime.timedelta(days=30))
                    plan_exam = st.date_input("Exam Date (Deadline)", value=default_exam, key="plan_exam_d")
                with sched_col3:
                    plan_wkday_h = st.number_input("Weekday Study Limit (h)", min_value=1.0, max_value=12.0, value=float(settings.weekday_study_hours), step=0.5)

                if st.button("Generate Plan Preview", type="secondary"):
                    # Parse days off
                    days_off_raw = json.loads(settings.days_off_json or "[]")
                    days_off_set = {datetime.date.fromisoformat(d) for d in days_off_raw}

                    # Fetch existing workload
                    existing_tasks = get_tasks(db)
                    existing_daily = {}
                    for t in existing_tasks:
                        existing_daily[t.date] = existing_daily.get(t.date, 0.0) + float(t.duration_hours or 1.0)

                    topics_list = edited_df.to_dict(orient="records")
                    sched_tasks, unscheduled, warn_msg = distribute_topics_into_tasks(
                        topics=topics_list,
                        start_date=plan_start,
                        course_id=target_course.id,
                        course_name=target_course.name,
                        exam_date=plan_exam,
                        weekday_limit=plan_wkday_h,
                        weekend_limit=float(settings.weekend_study_hours),
                        days_off=days_off_set,
                        existing_daily_hours=existing_daily
                    )

                    st.session_state["generated_plan_tasks"] = sched_tasks
                    if warn_msg:
                        st.warning(warn_msg)
                    else:
                        st.success(f"Generated {len(sched_tasks)} study tasks spanning through {(sched_tasks[-1]['date'] - plan_start).days} days.")

                # Plan Preview & Acceptance
                if "generated_plan_tasks"in st.session_state and st.session_state["generated_plan_tasks"]:
                    plan_tasks = st.session_state["generated_plan_tasks"]
                    st.markdown("##### Planned Task Schedule Preview:")
                    preview_df = pd.DataFrame([
                        {
                            "Date": t["date"].strftime("%a, %b %d, %Y"),
                            "Task Title": t["title"],
                            "Hours": f"{t['duration_hours']}h"
                        }
                        for t in plan_tasks
                    ])
                    st.table(preview_df)

                    if st.button(f"Accept & Save {len(plan_tasks)} Tasks to Planner", type="primary"):
                        for t_data in plan_tasks:
                            create_task(
                                db,
                                title=t_data["title"],
                                date=t_data["date"],
                                course_id=t_data["course_id"],
                                duration_hours=t_data["duration_hours"],
                                status="todo",
                                source="ai",
                                topic_ref=t_data.get("topic_ref")
                            )
                        st.session_state.pop("generated_plan_tasks", None)
                        st.session_state.pop("extracted_topics", None)
                        st.success("Study plan successfully committed to your Planner Calendar!")
                        st.toast("Tasks added to calendar!")
                        st.rerun()

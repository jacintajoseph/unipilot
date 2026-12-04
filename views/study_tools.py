import json
import datetime
from typing import List, Dict, Any, Optional
import streamlit as st
import pandas as pd

from database.db import get_db_session
from database.repositories import (
    get_courses, get_notes, create_note, update_note, delete_note,
    get_quiz_attempts, record_quiz_attempt, get_course_by_id, get_profile
)
from database.models import Course, Note, QuizAttempt
from core.ai_service import AIService
from core.timezone_utils import format_ist
from components.reusable_widgets import render_top_header

def render_study_tools():
    ai_service = AIService()

    with get_db_session() as db:
        profile = get_profile(db)
        render_top_header(
            "STUDY TOOLS",
            "AI-powered revision notes generator and interactive practice quizzes.",
            profile=profile,
        )
        if not ai_service.is_configured():
            st.warning(" **Gemini API key is not configured.** Study Tools is operating with high-yield academic offline templates. Add `GEMINI_API_KEY` in Profile & Settings or `.env` for generative AI customization.")
        courses = get_courses(db)
        if not courses:
            st.info("You don't have any courses added yet. Please head to **Courses** to add your subjects before generating notes or quizzes.")
            return

        tab_notes, tab_quizzes = st.tabs(["Study Notes", "Practice Quizzes"])

        # =========================================================================
        # TAB 1: STUDY NOTES (GENERATE, EDIT, SAVE, SEARCH, DOWNLOAD, DELETE)
        # =========================================================================
        with tab_notes:
            course_options = {c.name: c for c in courses}
            with st.container(key="outlined_card_gen_notes"):
                st.markdown(
                    "<div style='font-size:15.5px; font-weight:800; color:#243447; letter-spacing:0.2px; margin-bottom:8px;'>GENERATE NEW STUDY NOTES</div>",
                    unsafe_allow_html=True,
                )
                col1, col2, col3 = st.columns([2, 3, 2])

                with col1:
                    selected_course_name = st.selectbox("Select Course", list(course_options.keys()), key="note_course_select")
                    selected_course = course_options[selected_course_name]

                with col2:
                    topic_input = st.text_input(
                        "Topic / Chapter",
                        placeholder="e.g. Memory Management, Dynamic Programming...",
                        key="note_topic_input"
                    )

                with col3:
                    style_option = st.selectbox(
                        "Notes Format",
                        ["Comprehensive University Notes", "Quick Revision Summary", "Exam Formula & Cheatsheet"],
                        key="note_style_select"
                    )

                if st.button("Generate Study Notes", type="primary", key="gen_notes_btn"):
                    if not topic_input.strip():
                        st.error("Please enter a topic to generate study notes.")
                    else:
                        with st.spinner(f"Generating academic study notes for '{topic_input}' in {selected_course_name}..."):
                            notes_md, err = ai_service.generate_notes(
                                course_name=selected_course_name,
                                topic=topic_input.strip(),
                                style=style_option
                            )
                            if notes_md:
                                st.session_state["draft_note"] = {
                                    "course_id": selected_course.id,
                                    "course_name": selected_course_name,
                                    "topic": topic_input.strip(),
                                    "title": f"{selected_course_name}: {topic_input.strip()}",
                                    "content": notes_md
                                }
                                st.rerun()
                            else:
                                st.error(f"Failed to generate notes: {err}")

            # Active Draft Editor & Preview
            if st.session_state.get("draft_note"):
                draft = st.session_state["draft_note"]
                st.markdown("---")
                st.markdown(f"#### Review & Edit Draft: *{draft['title']}*")

                edit_title = st.text_input("Note Title", value=draft["title"], key="draft_edit_title")
                edit_content = st.text_area(
                    "Markdown Content (Fully Editable)",
                    value=draft["content"],
                    height=280,
                    key="draft_edit_content"
                )

                with st.expander("Rendered Markdown Preview", expanded=True):
                    st.markdown(edit_content)

                col_save, col_discard, _ = st.columns([1.5, 1.5, 4])
                with col_save:
                    if st.button("Save to Library", type="primary", key="save_draft_btn"):
                        create_note(
                            db=db,
                            title=edit_title.strip() or draft["title"],
                            content=edit_content,
                            course_id=draft["course_id"],
                            topic=draft["topic"]
                        )
                        st.session_state["draft_note"] = None
                        st.success("Note saved successfully to your library!")
                        st.rerun()

                with col_discard:
                    if st.button("Discard Draft", key="discard_draft_btn"):
                        st.session_state["draft_note"] = None
                        st.rerun()

            # Saved Notes Library
            st.markdown(
                "<div style='font-size:15.5px; font-weight:800; color:#243447; letter-spacing:0.2px; margin:12px 0 6px 0;'>SAVED NOTES LIBRARY</div>",
                unsafe_allow_html=True,
            )

            f_c1, f_c2 = st.columns([1.5, 2.5])
            with f_c1:
                filter_course = st.selectbox(
                    "Filter by Course",
                    ["All Courses"] + list(course_options.keys()),
                    key="filter_notes_course"
                )
            with f_c2:
                search_query = st.text_input(
                    "Search Notes",
                    placeholder="Search by title or text content...",
                    key="search_notes_input"
                )

            filter_course_id = course_options[filter_course].id if filter_course != "All Courses"else None
            saved_notes = get_notes(db, course_id=filter_course_id, search_query=search_query)

            if not saved_notes:
                st.info("No saved notes found matching your filter criteria. Generate one above!")
            else:
                for note in saved_notes:
                    course_label = note.course.name if note.course else "General"
                    time_str = format_ist(note.updated_at, fmt="%b %d, %Y, %I:%M %p IST") if note.updated_at else ""
                    expander_label = f" {note.title}  •  {course_label}  ({time_str})"

                    with st.expander(expander_label, expanded=False):
                        # Inline Editor Check
                        edit_key = f"is_editing_note_{note.id}"
                        if st.session_state.get(edit_key):
                            up_title = st.text_input("Title", value=note.title, key=f"up_title_{note.id}")
                            up_content = st.text_area("Content", value=note.content, height=250, key=f"up_content_{note.id}")
                            
                            c_up1, c_up2 = st.columns([1, 1])
                            with c_up1:
                                if st.button("Save Updates", key=f"save_up_{note.id}", type="primary"):
                                    update_note(db, note.id, title=up_title, content=up_content)
                                    st.session_state[edit_key] = False
                                    st.success("Note updated!")
                                    st.rerun()
                            with c_up2:
                                if st.button("Cancel", key=f"cancel_up_{note.id}"):
                                    st.session_state[edit_key] = False
                                    st.rerun()
                        else:
                            st.markdown(note.content)

                            btn_c1, btn_c2, btn_c3, _ = st.columns([1.5, 1, 1, 3.5])
                            with btn_c1:
                                file_safe_title = "".join(c for c in note.title if c.isalnum() or c in (' ', '_', '-')).strip()
                                st.download_button(
                                    label="Download .md",
                                    data=note.content,
                                    file_name=f"{file_safe_title}.md",
                                    mime="text/markdown",
                                    key=f"dl_note_{note.id}"
                                )
                            with btn_c2:
                                if st.button("Edit", key=f"edit_btn_{note.id}"):
                                    st.session_state[edit_key] = True
                                    st.rerun()
                            with btn_c3:
                                if st.button("Delete", key=f"del_note_btn_{note.id}"):
                                    delete_note(db, note.id)
                                    st.success("Note deleted.")
                                    st.rerun()

        # =========================================================================
        # TAB 2: PRACTICE QUIZZES (SETUP, RUNNER, EVALUATION, RETRY MISSED)
        # =========================================================================
        with tab_quizzes:
            st.markdown("### Interactive Practice Quizzes")

            # Check if active quiz is running
            active_quiz = st.session_state.get("active_quiz")

            if not active_quiz:
                st.caption("Test your conceptual mastery with rapid multiple choice practice questions.")
                col_q1, col_q2 = st.columns([2, 3])
                with col_q1:
                    quiz_course_name = st.selectbox("Select Subject", list(course_options.keys()), key="quiz_course_sel")
                    quiz_course = course_options[quiz_course_name]
                with col_q2:
                    quiz_topic = st.text_input("Topic / Concept", placeholder="e.g. Sorting Algorithms, Relational Algebra...", key="quiz_topic_inp")

                col_q3, col_q4, _ = st.columns([1.5, 1.5, 3])
                with col_q3:
                    num_questions = st.selectbox("Number of Questions", [3, 5, 10], index=1, key="quiz_num_sel")
                with col_q4:
                    difficulty = st.selectbox("Difficulty", ["easy", "medium", "hard"], index=1, key="quiz_diff_sel")

                if st.button("Start Practice Quiz", type="primary", key="start_quiz_btn"):
                    if not quiz_topic.strip():
                        st.error("Please enter a topic to generate a quiz.")
                    else:
                        with st.spinner(f"Preparing {num_questions} {difficulty} questions for '{quiz_topic}'..."):
                            questions, err = ai_service.generate_quiz(
                                course_name=quiz_course_name,
                                topic=quiz_topic.strip(),
                                num_questions=num_questions,
                                difficulty=difficulty
                            )
                            if questions:
                                st.session_state["active_quiz"] = {
                                    "course_id": quiz_course.id,
                                    "course_name": quiz_course_name,
                                    "topic": quiz_topic.strip(),
                                    "questions": questions
                                }
                                st.session_state["quiz_answers"] = {}
                                st.session_state["quiz_submitted"] = False
                                st.session_state["quiz_score"] = None
                                st.session_state["missed_questions"] = []
                                st.rerun()
                            else:
                                st.error(f"Failed to generate quiz: {err}")

            else:
                # Active Quiz Session Screen
                q_course_name = active_quiz["course_name"]
                q_topic = active_quiz["topic"]
                questions = active_quiz["questions"]
                is_submitted = st.session_state.get("quiz_submitted", False)

                top_col, exit_col = st.columns([5, 1.5])
                with top_col:
                    st.markdown(f"#### Quiz: **{q_course_name}** – *{q_topic}* ({len(questions)} Questions)")
                with exit_col:
                    if st.button("Exit Quiz", key="exit_quiz_btn"):
                        st.session_state["active_quiz"] = None
                        st.session_state["quiz_submitted"] = False
                        st.rerun()

                if not is_submitted:
                    # Render Question Form
                    user_answers = {}
                    for idx, q in enumerate(questions):
                        st.markdown(f"**Q{idx + 1}. {q['question']}**")
                        user_answers[idx] = st.radio(
                            label=f"Options for Q{idx + 1}",
                            options=q["options"],
                            index=None,
                            key=f"active_q_{idx}",
                            label_visibility="collapsed"
                        )
                        st.write("")

                    if st.button("Submit Answers", type="primary", key="submit_answers_btn"):
                        # Grade Answers
                        score = 0
                        missed = []
                        for idx, q in enumerate(questions):
                            ans = user_answers.get(idx)
                            is_correct = (ans == q["correct_answer"]) if ans else False
                            if is_correct:
                                score += 1
                            else:
                                missed.append(q)

                        # Record in database
                        record_quiz_attempt(
                            db=db,
                            course_id=active_quiz["course_id"],
                            topic=q_topic,
                            score=score,
                            total_questions=len(questions),
                            questions_json=json.dumps(questions)
                        )

                        st.session_state["quiz_answers"] = user_answers
                        st.session_state["quiz_submitted"] = True
                        st.session_state["quiz_score"] = (score, len(questions))
                        st.session_state["missed_questions"] = missed
                        st.rerun()

                else:
                    # Quiz Results Screen
                    score, total = st.session_state["quiz_score"]
                    pct = (score / total) * 100.0 if total > 0 else 0.0

                    if pct >= 80:
                        st.success(f"**Outstanding!** You scored **{score} / {total}** ({pct:.1f}%)")
                    elif pct >= 60:
                        st.info(f"**Good job!** You scored **{score} / {total}** ({pct:.1f}%)")
                    else:
                        st.warning(f"**Needs Revision!** You scored **{score} / {total}** ({pct:.1f}%)")

                    # Detailed Question Review
                    saved_answers = st.session_state.get("quiz_answers", {})
                    st.markdown("##### Detailed Review & Explanations:")

                    for idx, q in enumerate(questions):
                        selected = saved_answers.get(idx)
                        correct = q["correct_answer"]
                        is_correct = (selected == correct)

                        with st.container():
                            if is_correct:
                                st.markdown(f"Correct — **Q{idx + 1}. {q['question']}**")
                                st.caption(f"Your answer: `{selected}` (Correct)")
                            else:
                                st.markdown(f"Incorrect — **Q{idx + 1}. {q['question']}**")
                                st.markdown(f"- Your answer: ~~{selected or 'Unanswered'}~~")
                                st.markdown(f"- **Correct answer:** `{correct}`")
                            
                            st.info(f"**Explanation:** {q.get('explanation', '')}")
                            st.write("")

                    # Action buttons
                    missed_questions = st.session_state.get("missed_questions", [])
                    c_act1, c_act2, _ = st.columns([2, 2, 3])

                    with c_act1:
                        if missed_questions:
                            if st.button(f"Retry Missed ({len(missed_questions)})", type="primary", key="retry_missed_btn"):
                                st.session_state["active_quiz"]["questions"] = missed_questions
                                st.session_state["quiz_answers"] = {}
                                st.session_state["quiz_submitted"] = False
                                st.session_state["quiz_score"] = None
                                st.session_state["missed_questions"] = []
                                st.rerun()

                    with c_act2:
                        if st.button("Start Another Quiz", key="new_quiz_btn"):
                            st.session_state["active_quiz"] = None
                            st.session_state["quiz_submitted"] = False
                            st.session_state["quiz_score"] = None
                            st.session_state["missed_questions"] = []
                            st.rerun()

            # Past Performance History
            st.markdown("---")
            st.markdown("### Quiz Attempt History")

            attempts = get_quiz_attempts(db)
            if not attempts:
                st.caption("No quiz attempts recorded yet. Completed quizzes will appear here.")
            else:
                history_data = []
                for att in attempts:
                    c_name = att.course.name if att.course else "General"
                    pct = (att.score / att.total_questions * 100.0) if att.total_questions > 0 else 0.0
                    history_data.append({
                        "Subject": c_name,
                        "Topic": att.topic or "Quiz",
                        "Score": f"{att.score} / {att.total_questions}",
                        "Accuracy (%)": f"{pct:.1f}%",
                        "Date": format_ist(att.attempted_at, fmt="%b %d, %Y %I:%M %p IST") if att.attempted_at else ""
                    })

                df_history = pd.DataFrame(history_data)
                st.dataframe(df_history, use_container_width=True, hide_index=True)

import streamlit as st
from database.db import init_db, get_db_session
from database.repositories import get_profile, get_settings
from components.reusable_widgets import inject_custom_styles
from components.sidebar import render_sidebar

# Import the 8 modular view renderers
from views.dashboard import render_dashboard
from views.planner import render_planner
from views.attendance import render_attendance
from views.marks import render_marks
from views.study_tools import render_study_tools
from views.ai_assistant import render_ai_assistant
from views.courses import render_courses
from views.settings import render_settings

st.set_page_config(
    page_title="UniPilot – Academic Operating System",
    page_icon="",
    layout="wide",
    initial_sidebar_state="expanded"
)

def main():
    inject_custom_styles()
    init_db()

    with get_db_session() as db:
        profile = get_profile(db)
        # Snapshot profile fields to decouple from ORM session
        profile_snapshot = type("ProfileSnapshot", (), {
            "name": profile.name,
            "programme": profile.programme,
            "university": profile.university,
            "semester": profile.semester
        })()

    current_page = render_sidebar(profile_snapshot)

    # Route Page
    if current_page == "Dashboard":
        render_dashboard()
    elif current_page == "Planner":
        render_planner()
    elif current_page == "Attendance":
        render_attendance()
    elif current_page == "Marks & CGPA":
        render_marks()
    elif current_page == "Study Tools":
        render_study_tools()
    elif current_page == "AI Assistant":
        render_ai_assistant()
    elif current_page == "Courses":
        render_courses()
    elif current_page == "Profile & Settings":
        render_settings()
    else:
        render_dashboard()

if __name__ == "__main__":
    main()

import re
import streamlit as st
from database.db import get_auth_db_session, get_db_session, init_db, set_active_workspace_db
from database.repositories import get_profile
from core.auth import authenticate_by_remember_token
from components.reusable_widgets import inject_custom_styles
from components.sidebar import render_sidebar

# Import the 8 modular view renderers + Auth screen
from views.auth import render_auth_page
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
    initial_sidebar_state="expanded",
)


@st.cache_resource
def _ensure_db_once() -> bool:
    init_db()
    return True


def main():
    _ensure_db_once()
    inject_custom_styles()

    if not st.session_state.get("authenticated"):
        restored_user = None
        try:
            raw_tok = st.query_params.get("auth")
        except Exception:
            raw_tok = None
        if raw_tok:
            with get_auth_db_session() as db:
                restored_user = authenticate_by_remember_token(db, raw_tok)

        if restored_user is not None:
            st.session_state["authenticated"] = True
            st.session_state["auth_user"] = {
                "id": restored_user.id,
                "email": restored_user.email,
                "full_name": restored_user.full_name,
                "degree_semester": restored_user.degree_semester,
                "auth_provider": restored_user.auth_provider,
                "is_legacy_owner": bool(getattr(restored_user, "is_legacy_owner", False)),
                "workspace_db_path": getattr(restored_user, "workspace_db_path", None),
            }
        else:
            render_auth_page()
            return

    auth_user = st.session_state.get("auth_user") or {}
    set_active_workspace_db(auth_user.get("workspace_db_path"))
    try:
        with get_db_session() as db:
            profile = get_profile(db)
            profile_snapshot = type("ProfileSnapshot", (), {
                "name": profile.name,
                "programme": profile.programme,
                "university": profile.university,
                "semester": profile.semester,
            })()

        current_page = render_sidebar(profile_snapshot)
        page_slug = re.sub(r"[^a-z0-9]+", "_", str(current_page).lower()).strip("_") or "dashboard"

        with st.container(key=f"unipilot_page_{page_slug}"):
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
    finally:
        set_active_workspace_db(None)


if __name__ == "__main__":
    main()

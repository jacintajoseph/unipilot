import html
import streamlit as st
from core.auth import clear_workspace_session_state, logout_user
from database.db import get_auth_db_session


NAV_OPTIONS = [
    "Dashboard",
    "Planner",
    "Attendance",
    "Marks & CGPA",
    "Study Tools",
    "AI Assistant",
    "Courses",
    "Profile & Settings",
]


def _on_nav_change():
    st.session_state["current_page"] = st.session_state.get("_sidebar_nav_radio", "Dashboard")


def render_sidebar(profile) -> str:
    """
    Renders the Powder Blue (#B8CDE2) & Crisp White active pill UniPilot sidebar navigation.
    """
    if "current_page" not in st.session_state or st.session_state["current_page"] not in NAV_OPTIONS:
        st.session_state["current_page"] = "Dashboard"

    # Keep widget state aligned if another page changed st.session_state["current_page"] programmatically
    if st.session_state.get("_sidebar_nav_radio") != st.session_state["current_page"]:
        st.session_state["_sidebar_nav_radio"] = st.session_state["current_page"]

    with st.sidebar:
        st.markdown(
            """
            <div style="padding: 6px 6px 4px 6px; margin-bottom: 20px;">
                <div style="font-weight: 800; font-size: 22px; color: #111827; letter-spacing: -0.5px; line-height: 1.15;">
                    UniPilot
                </div>
                <div style="font-size: 11.5px; color: #2F3E4E; font-weight: 500; margin-top: 2px;">
                    Academic Operating System
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        selected = st.radio(
            "Navigation",
            options=NAV_OPTIONS,
            key="_sidebar_nav_radio",
            on_change=_on_nav_change,
            label_visibility="collapsed",
        )
        st.session_state["current_page"] = selected

        auth_user = st.session_state.get("auth_user") or {}
        if st.session_state.get("authenticated") and auth_user:
            disp_name = (auth_user.get("full_name") or (profile.name if profile else "Student")).strip()
            disp_email = (auth_user.get("email") or "").strip()
            st.markdown("<div style='height: 22px;'></div>", unsafe_allow_html=True)
            st.markdown(
                f"<div style='padding: 8px 10px 6px 10px; border-top: 1px solid rgba(36, 52, 71, 0.16);'>"
                f"  <div style='font-size:12.5px; font-weight:700; color:#111827;'>{html.escape(disp_name)}</div>"
                f"  <div style='font-size:11px; color:#2F3E4E; overflow:hidden; text-overflow:ellipsis;'>{html.escape(disp_email)}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if st.button("Sign Out", key="btn_sidebar_signout", use_container_width=True):
                with get_auth_db_session() as db:
                    logout_user(db, auth_user.get("id"))
                clear_workspace_session_state(st.session_state, keep_auth=False)
                st.session_state["auth_mode"] = "signin"
                try:
                    if "auth" in st.query_params:
                        del st.query_params["auth"]
                except Exception:
                    pass
                st.rerun()

    return st.session_state["current_page"]

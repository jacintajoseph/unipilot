import streamlit as st

def render_sidebar(profile) -> str:
    """
    Renders the Navy (#2F4156) & Sky Blue (#C8D9E6) UniPilot sidebar navigation.
    """
    with st.sidebar:
        # App Branding Header
        st.markdown(
            """
            <div style="padding: 10px 0 16px 0; border-bottom: 1px solid rgba(200, 217, 230, 0.28); margin-bottom: 16px;">
                <div style="font-weight: 800; font-size: 19px; color: #FFFFFF; letter-spacing: -0.4px;">
                    UniPilot
                </div>
                <div style="font-size: 12px; color: #C8D9E6; font-weight: 500;">
                    Academic Operating System
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        # Student Quick Profile Pill (if name configured)
        if profile and profile.name:
            st.markdown(
                f"""
                <div style="background: rgba(200, 217, 230, 0.14); border: 1px solid rgba(200, 217, 230, 0.3); border-radius: 8px; padding: 10px 12px; margin-bottom: 16px;">
                    <div style="font-size: 13px; font-weight: 700; color: #FFFFFF;">{profile.name}</div>
                    <div style="font-size: 11px; color: #C8D9E6;">{profile.programme or 'Student'}</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        # Clean 8-Page Navigation
        nav_options = [
            "Dashboard",
            "Planner",
            "Attendance",
            "Marks & CGPA",
            "Study Tools",
            "AI Assistant",
            "Courses",
            "Profile & Settings"
        ]

        if "current_page" not in st.session_state:
            st.session_state["current_page"] = "Dashboard"

        current_idx = 0
        if st.session_state["current_page"] in nav_options:
            current_idx = nav_options.index(st.session_state["current_page"])

        selected = st.radio(
            "Navigation",
            options=nav_options,
            index=current_idx,
            label_visibility="collapsed"
        )
        st.session_state["current_page"] = selected

    return st.session_state["current_page"]

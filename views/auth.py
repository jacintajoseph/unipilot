import html
import textwrap
import streamlit as st

from core.auth import (
    authenticate_user,
    clear_workspace_session_state,
    get_legacy_workspace_summary,
    register_user,
    reset_local_password,
)
from database.db import get_auth_db_session


def _complete_login(user, raw_remember_token=None):
    clear_workspace_session_state(st.session_state, keep_auth=False)
    st.session_state["authenticated"] = True
    st.session_state["auth_user"] = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "degree_semester": user.degree_semester,
        "auth_provider": user.auth_provider,
        "is_legacy_owner": bool(getattr(user, "is_legacy_owner", False)),
        "workspace_db_path": getattr(user, "workspace_db_path", None),
    }
    st.session_state["current_page"] = "Dashboard"
    if raw_remember_token:
        try:
            st.query_params["auth"] = raw_remember_token
        except Exception:
            pass
    else:
        try:
            if "auth" in st.query_params:
                del st.query_params["auth"]
        except Exception:
            pass
    st.rerun()


def _ring_preview_svg(pct: float) -> str:
    pct_clamped = max(0.0, min(100.0, float(pct)))
    r = 16
    c = 2 * 3.14159265 * r
    dash = (pct_clamped / 100.0) * c
    return (
        f"<svg width='40' height='40' viewBox='0 0 40 40' style='flex-shrink:0;'>"
        f"<circle cx='20' cy='20' r='{r}' fill='none' stroke='#DCE4EC' stroke-width='4'/>"
        f"<circle cx='20' cy='20' r='{r}' fill='none' stroke='#2B3E54' stroke-width='4' "
        f"stroke-dasharray='{dash:.1f} {c:.1f}' stroke-linecap='round' transform='rotate(-90 20 20)'/>"
        f"</svg>"
    )


def _inject_auth_styles():
    css = textwrap.dedent("""
<style>
/* Full-screen split auth view: hide sidebar cleanly */
[data-testid="stSidebar"],
[data-testid="collapsedControl"] {
    display: none !important;
}

[data-testid="stHeader"] {
    background: transparent !important;
    height: 1rem !important;
}

.block-container {
    padding-top: 2rem !important;
    padding-bottom: 2rem !important;
    max-width: 1120px !important;
}

[class*="st-key-auth_shell"] {
    background: #F5F4F1 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 22px !important;
    overflow: hidden !important;
    box-shadow: 0 12px 32px rgba(36, 52, 71, 0.07) !important;
}

[class*="st-key-auth_shell"] > div[data-testid="stHorizontalBlock"] {
    gap: 0 !important;
    align-items: stretch !important;
}

[class*="st-key-auth_left_panel"] {
    background: #B8CDE2 !important;
    padding: 36px 32px !important;
    min-height: 590px !important;
    height: 100% !important;
    border-right: 1px solid #A4BDD5 !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: center !important;
}

[class*="st-key-auth_right_panel"] {
    background: #F5F4F1 !important;
    padding: 36px 42px !important;
    min-height: 590px !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: center !important;
}

[class*="st-key-auth_form_card"] {
    background: #FAF9F6 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 20px !important;
    padding: 28px 30px !important;
    max-width: 440px !important;
    margin: 0 auto !important;
    width: 100% !important;
}

/* Soft powder-blue tinted inputs inside Create Account card */
[class*="st-key-auth_signup_card"] div[data-baseweb="input"] {
    background-color: #DCE7F2 !important;
    border: 1px solid #A9C2DA !important;
    border-radius: 10px !important;
}

[class*="st-key-auth_signin_card"] div[data-baseweb="input"] {
    background-color: #FFFFFF !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 10px !important;
}

[class*="st-key-auth_link_btn"] button {
    background: transparent !important;
    border: none !important;
    padding: 0 4px !important;
    min-height: 0 !important;
    height: auto !important;
    color: #243447 !important;
    font-weight: 700 !important;
    text-decoration: underline !important;
    box-shadow: none !important;
}

[class*="st-key-auth_link_btn"] button:hover {
    background: transparent !important;
    color: #3B5470 !important;
}
</style>
    """)
    st.markdown(css, unsafe_allow_html=True)


def _render_left_signin():
    att_ring = _ring_preview_svg(85.1)
    gpa_ring = _ring_preview_svg(93.2)
    st.markdown(
        f"""
        <div style="margin-bottom: 34px;">
            <div style="font-size: 20px; font-weight: 800; color: #1A2838; letter-spacing: -0.4px; line-height: 1.1;">UniPilot</div>
            <div style="font-size: 11.5px; color: #364B61; font-weight: 500; margin-top: 2px;">Academic Operating System</div>
        </div>
        <div style="position: relative; background: #243447; border-radius: 18px; padding: 28px 24px; color: #FFFFFF; overflow: hidden; box-shadow: 0 10px 26px rgba(26, 40, 56, 0.16);">
            <svg width="100%" height="100%" viewBox="0 0 340 240" style="position:absolute; inset:0; opacity:0.18; pointer-events:none;">
                <ellipse cx="170" cy="120" rx="155" ry="62" fill="none" stroke="#B8CDE2" stroke-width="1.4" transform="rotate(-24 170 120)"/>
                <path d="M292 48 L304 42 L298 55 L295 50 Z" fill="#B8CDE2"/>
            </svg>
            <div style="position: relative; z-index: 1;">
                <div style="font-size: 26px; font-weight: 800; line-height: 1.15; letter-spacing: -0.5px; color: #FFFFFF;">
                    Your semester,<br><span style="color: #93B8DF;">orchestrated.</span>
                </div>
                <div style="font-size: 13px; color: #D4E1EE; margin-top: 10px; line-height: 1.45;">
                    Manage your academic journey in one place.
                </div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 20px;">
                    <div style="background: #FAF9F6; border: 1.5px solid #2B3E54; border-radius: 12px; padding: 10px 12px; display: flex; justify-content: space-between; align-items: center;">
                        <div>
                            <div style="font-size: 9px; font-weight: 700; color: #526B84; letter-spacing: 0.4px;">ATTENDANCE</div>
                            <div style="font-size: 18px; font-weight: 800; color: #243447; margin-top: 1px;">85.1%</div>
                        </div>
                        {att_ring}
                    </div>
                    <div style="background: #FAF9F6; border: 1.5px solid #2B3E54; border-radius: 12px; padding: 10px 12px; display: flex; justify-content: space-between; align-items: center;">
                        <div>
                            <div style="font-size: 9px; font-weight: 700; color: #526B84; letter-spacing: 0.4px;">PREDICTED CGPA</div>
                            <div style="font-size: 18px; font-weight: 800; color: #243447; margin-top: 1px;">3.73</div>
                        </div>
                        {gpa_ring}
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_left_signup():
    pills = [
        (
            "Smart Attendance Margin",
            True,
            "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2'><rect x='3' y='4' width='18' height='18' rx='2'/><path d='M16 2v4M8 2v4M3 10h18M9 16l2 2 4-4'/></svg>",
        ),
        (
            "AI Study Planner & Notes",
            False,
            "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2'><path d='M4 19.5A2.5 2.5 0 0 1 6.5 17H20'/><path d='M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z'/></svg>",
        ),
        (
            "Grade Projections",
            True,
            "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2'><path d='M3 3v18h18'/><path d='M7 16v-4M12 16V8M17 16v-6'/></svg>",
        ),
        (
            "AI Assistant",
            False,
            "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2'><path d='M3 18v-6a9 9 0 0 1 18 0v6'/><path d='M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z'/></svg>",
        ),
    ]
    pill_html = ""
    for title, is_light, svg_icon in pills:
        bg = "#FAF9F6" if is_light else "#243447"
        fg = "#243447" if is_light else "#FFFFFF"
        bd = "1.5px solid #2B3E54" if is_light else "1.5px solid #243447"
        pill_html += (
            f"<div style='background:{bg}; color:{fg}; border:{bd}; border-radius:12px; padding:11px 16px; "
            f"margin-bottom:12px; display:flex; align-items:center; gap:12px; font-weight:700; font-size:14px;'>"
            f"{svg_icon}<span>{html.escape(title)}</span></div>"
        )

    st.markdown(
        f"""
        <div style="text-align: center; margin-bottom: 32px;">
            <div style="font-size: 28px; font-weight: 800; color: #1A2838; letter-spacing: -0.5px; line-height: 1.1;">UniPilot</div>
            <div style="font-size: 13px; color: #2F4156; font-weight: 500; margin-top: 4px;">Academic Operating System</div>
        </div>
        <div style="max-width: 300px; margin: 0 auto; width: 100%;">
            {pill_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_auth_page():
    _inject_auth_styles()

    if "auth_mode" not in st.session_state:
        st.session_state["auth_mode"] = "signin"
    mode = st.session_state["auth_mode"]

    with st.container(key="auth_shell"):
        left_col, right_col = st.columns([0.92, 1.18], gap="small")

        with left_col:
            with st.container(key="auth_left_panel"):
                if mode == "signup":
                    _render_left_signup()
                else:
                    _render_left_signin()

        with right_col:
            with st.container(key="auth_right_panel"):
                card_key = "auth_form_card_signup" if mode == "signup" else "auth_form_card_signin"
                outer_key = "auth_signup_card" if mode == "signup" else "auth_signin_card"
                with st.container(key=outer_key):
                    with st.container(key=card_key):
                        if mode == "signup":
                            _render_signup_card()
                        elif mode == "forgot":
                            _render_forgot_card()
                        else:
                            _render_signin_card()


def _render_signin_card():
    st.markdown(
        "<div style='font-size:26px; font-weight:800; color:#1A2838; letter-spacing:-0.5px;'>WELCOME BACK.</div>"
        "<div style='font-size:13px; color:#526B84; margin-bottom:18px;'>Sign in to your UniPilot workspace</div>",
        unsafe_allow_html=True,
    )

    email = st.text_input("University Email", placeholder="student@university.edu", key="signin_email")
    password = st.text_input("Password", type="password", placeholder="Password", key="signin_password")

    rm_col, fp_col = st.columns([1.2, 1.0])
    with rm_col:
        remember_me = st.checkbox("Remember me", value=True, key="signin_remember")
    with fp_col:
        with st.container(key="auth_link_btn_forgot"):
            if st.button("Forgot password?", key="btn_goto_forgot"):
                st.session_state["auth_mode"] = "forgot"
                st.rerun()

    if st.button("Sign In", type="primary", use_container_width=True, key="btn_submit_signin"):
        with get_auth_db_session() as db:
            ok, user, raw_token, err = authenticate_user(db, email=email, password=password, remember_me=remember_me)
            if not ok or user is None:
                st.error(err or "Invalid university email or password.")
            else:
                _complete_login(user, raw_remember_token=raw_token)

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    ft_c1, ft_c2 = st.columns([1.55, 0.75])
    with ft_c1:
        st.markdown("<div style='text-align:right; font-size:13px; color:#526B84; padding-top:2px;'>Don't have an account?</div>", unsafe_allow_html=True)
    with ft_c2:
        with st.container(key="auth_link_btn_to_signup"):
            if st.button("Sign up", key="btn_switch_signup"):
                st.session_state["auth_mode"] = "signup"
                st.rerun()


def _render_signup_card():
    with get_auth_db_session() as db:
        legacy_info = get_legacy_workspace_summary(db)

    st.markdown(
        "<div style='text-align:center;'>"
        "  <div style='font-size:26px; font-weight:800; color:#1A2838; letter-spacing:-0.5px;'>CREATE ACCOUNT.</div>"
        "  <div style='font-size:13px; color:#526B84; margin-bottom:16px;'>Start organizing your semester in minutes</div>"
        "</div>",
        unsafe_allow_html=True,
    )

    claim_legacy = True
    default_name = ""
    if legacy_info["has_legacy_data"] and not legacy_info["already_claimed"]:
        default_name = legacy_info["profile_name"] if legacy_info["profile_name"] != "Student" else ""
        st.info(
            f"Existing UniPilot data found for **{legacy_info['profile_name']}** "
            f"({legacy_info['courses']} courses, {legacy_info['tasks']} tasks, {legacy_info['marks']} marks)."
        )
        claim_legacy = st.checkbox(
            "Link my existing UniPilot data to this account",
            value=True,
            key="signup_claim_legacy",
        )

    r1_c1, r1_c2 = st.columns(2)
    with r1_c1:
        full_name = st.text_input("Full Name", value=default_name, placeholder="Full Name", key="signup_name", label_visibility="collapsed")
    with r1_c2:
        degree_sem = st.text_input("Degree / Semester", placeholder="Degree / Semester", key="signup_degree", label_visibility="collapsed")

    email = st.text_input("University Email", placeholder="University Email", key="signup_email", label_visibility="collapsed")

    r2_c1, r2_c2 = st.columns(2)
    with r2_c1:
        password = st.text_input("Password", type="password", placeholder="Password", key="signup_pw", label_visibility="collapsed")
    with r2_c2:
        confirm_pw = st.text_input("Confirm Password", type="password", placeholder="Confirm Password", key="signup_pw_confirm", label_visibility="collapsed")

    if st.button("Create Account", type="primary", use_container_width=True, key="btn_submit_signup"):
        if password != confirm_pw:
            st.error("Passwords do not match.")
        else:
            with get_auth_db_session() as db:
                ok, user, raw_token, err = register_user(
                    db,
                    full_name=full_name,
                    email=email,
                    password=password,
                    degree_semester=degree_sem,
                    remember_me=True,
                    claim_legacy_data=claim_legacy,
                )
                if not ok or user is None:
                    st.error(err or "Could not create account.")
                else:
                    _complete_login(user, raw_remember_token=raw_token)

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    ft_c1, ft_c2 = st.columns([1.55, 0.75])
    with ft_c1:
        st.markdown("<div style='text-align:right; font-size:13px; color:#526B84; padding-top:2px;'>Already have an account?</div>", unsafe_allow_html=True)
    with ft_c2:
        with st.container(key="auth_link_btn_to_signin"):
            if st.button("Sign in", key="btn_switch_signin"):
                st.session_state["auth_mode"] = "signin"
                st.rerun()


def _render_forgot_card():
    st.markdown(
        "<div style='font-size:24px; font-weight:800; color:#1A2838; letter-spacing:-0.5px;'>RESET PASSWORD.</div>"
        "<div style='font-size:13px; color:#526B84; margin-bottom:16px;'>Verify your registered details to set a new password</div>",
        unsafe_allow_html=True,
    )
    email = st.text_input("University Email", placeholder="student@university.edu", key="forgot_email")
    full_name = st.text_input("Account Full Name", placeholder="Your registered full name", key="forgot_name")
    new_pw = st.text_input("New Password", type="password", placeholder="Minimum 6 characters", key="forgot_new_pw")
    conf_pw = st.text_input("Confirm New Password", type="password", placeholder="Confirm password", key="forgot_conf_pw")

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Reset Password", type="primary", use_container_width=True, key="btn_reset_pw"):
            if new_pw != conf_pw:
                st.error("New passwords do not match.")
            else:
                with get_auth_db_session() as db:
                    ok, err = reset_local_password(db, email=email, full_name=full_name, new_password=new_pw)
                    if not ok:
                        st.error(err or "Password reset failed.")
                    else:
                        st.success("Password updated! Please sign in.")
                        st.session_state["auth_mode"] = "signin"
                        st.rerun()
    with b2:
        if st.button("Back to Sign in", use_container_width=True, key="btn_back_signin"):
            st.session_state["auth_mode"] = "signin"
            st.rerun()

import streamlit as st
import textwrap

def inject_custom_styles():
    """Injects the Warm Alabaster (#F5F4F1), Powder Sky Blue (#B8CDE2), and Deep Navy (#2B3E54) theme CSS."""
    css = textwrap.dedent("""
<style>
/* Prevent Streamlit rerun opacity-dim flash and transition jitter on page switch */
[data-stale="true"],
.element-container[data-stale="true"],
[data-testid="stAppViewBlockContainer"] [data-stale="true"] {
    opacity: 1 !important;
    transition: none !important;
}

/* Global Font & Warm Off-White Canvas */
html, body, .stApp, .stMarkdown, .stText, button, input, select, textarea {
    font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    color: #243447;
}

.stApp {
    background-color: #F5F4F1;
}

[data-testid="stHeader"] {
    background-color: #F5F4F1 !important;
    height: 3.2rem !important;
}

.block-container {
    padding-top: 4.2rem !important;
    padding-bottom: 3rem !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    max-width: 1320px;
}

/* Powder Sky Blue Sidebar Styling (#B8CDE2) */
[data-testid="stSidebar"] {
    background-color: #B8CDE2 !important;
    border-right: 1px solid #A4BDD5 !important;
}

[data-testid="stSidebar"] .block-container {
    padding-top: 1.2rem !important;
    padding-left: 1.05rem !important;
    padding-right: 1.05rem !important;
}

[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] svg {
    color: #243447 !important;
    fill: #243447 !important;
}

/* Sidebar Navigation Pills (Streamlit 1.67 Radio DOM: [data-testid="stRadioGroup"] > div > label[data-testid="stRadioOption"]) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] {
    gap: 4px !important;
    width: 100% !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div {
    width: 100% !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"] {
    background: transparent !important;
    border-radius: 14px !important;
    padding: 10px 14px !important;
    margin: 1px 0 !important;
    transition: none !important;
    cursor: pointer !important;
    border: 1px solid transparent !important;
    width: 100% !important;
    box-sizing: border-box !important;
}

/* Hide default circular radio indicator dot inside inner flex container */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"] > div > div:first-child {
    display: none !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"] > div {
    display: flex !important;
    align-items: center !important;
    gap: 12px !important;
    width: 100% !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"] p {
    font-size: 14px !important;
    font-weight: 500 !important;
    color: #111827 !important;
    margin: 0 !important;
    letter-spacing: -0.1px !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"]:hover {
    background: rgba(255, 255, 255, 0.48) !important;
}

/* Active Sidebar Item: Crisp Pure White Rounded Pill */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"][data-selected="true"],
[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"]:has(input:checked) {
    background: #FFFFFF !important;
    border-radius: 14px !important;
    box-shadow: 0 2px 8px rgba(17, 24, 39, 0.06) !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"][data-selected="true"] p,
[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"]:has(input:checked) p {
    color: #111827 !important;
    font-weight: 600 !important;
}

[data-testid="stSidebar"] [data-testid="stRadioGroup"] [data-testid="stRadioOption"] > div::before {
    content: "";
    width: 18px;
    height: 18px;
    flex-shrink: 0;
    background-repeat: no-repeat;
    background-position: center;
    background-size: 18px 18px;
}

/* 1. Dashboard (2x2 Rounded Grid) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(1) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><rect x='3' y='3' width='7' height='7' rx='1.5'/><rect x='14' y='3' width='7' height='7' rx='1.5'/><rect x='3' y='14' width='7' height='7' rx='1.5'/><rect x='14' y='14' width='7' height='7' rx='1.5'/></svg>");
}
/* 2. Planner (Calendar) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(2) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><rect x='3' y='4' width='18' height='17' rx='2.5'/><line x1='16' y1='2' x2='16' y2='6'/><line x1='8' y1='2' x2='8' y2='6'/><line x1='3' y1='10' x2='21' y2='10'/></svg>");
}
/* 3. Attendance (Circle Check) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(3) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><circle cx='12' cy='12' r='9'/><polyline points='8.5 12.2 10.8 14.5 15.8 9.5'/></svg>");
}
/* 4. Marks & CGPA (Bar Chart) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(4) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><line x1='12' y1='20' x2='12' y2='9'/><line x1='17.5' y1='20' x2='17.5' y2='4'/><line x1='6.5' y1='20' x2='6.5' y2='14'/><line x1='3' y1='20' x2='21' y2='20'/></svg>");
}
/* 5. Study Tools (Clean Rounded Square) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(5) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><rect x='4' y='4' width='16' height='16' rx='3.2'/></svg>");
}
/* 6. AI Assistant (4-point Sparkle) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(6) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><path d='M12 3l1.9 5.9L20 11l-6.1 2.1L12 19l-1.9-5.9L4 11l6.1-2.1z'/></svg>");
}
/* 7. Courses (Graduation Cap) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(7) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><path d='M22 10L12 5 2 10l10 5 10-5z'/><path d='M6 12v5c3 2.5 9 2.5 12 0v-5'/></svg>");
}
/* 8. Profile & Settings (Gear Cog) */
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(8) [data-testid="stRadioOption"] > div::before {
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23111827' stroke-width='1.85' stroke-linecap='round' stroke-linejoin='round'><circle cx='12' cy='12' r='3'/><path d='M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.604.852.997 1.51 1H21a2 2 0 0 1 0 4h-.09c-.658.003-1.25.396-1.51 1z'/></svg>");
}

/* Outlined Editorial Metrics Cards */
[data-testid="stMetric"] {
    background: #FAF9F6 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 15px !important;
    padding: 14px 16px !important;
    box-shadow: none !important;
}

[data-testid="stMetricLabel"] p {
    color: #526B84 !important;
    font-weight: 700 !important;
    font-size: 11.5px !important;
    text-transform: uppercase;
    letter-spacing: 0.4px;
}

[data-testid="stMetricValue"] {
    color: #243447 !important;
}

/* Primary & Secondary Button Styling */
.stButton>button, .stDownloadButton>button {
    border-radius: 11px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
    padding: 8px 18px !important;
    transition: background-color 0.12s ease, border-color 0.12s ease !important;
    border: 1.5px solid #2B3E54 !important;
    background: #FAF9F6 !important;
    color: #243447 !important;
    box-shadow: none !important;
}

.stButton>button:hover, .stDownloadButton>button:hover {
    border-color: #2B3E54 !important;
    color: #243447 !important;
    background: #B8CDE2 !important;
}

.stButton>button[kind="primary"],
.stFormSubmitButton>button[kind="primary"] {
    background: #2B3E54 !important;
    color: #FFFFFF !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 11px !important;
    box-shadow: 0 2px 6px rgba(36, 52, 71, 0.18) !important;
}

.stButton>button[kind="primary"]:hover,
.stFormSubmitButton>button[kind="primary"]:hover {
    background: #3B5470 !important;
    border-color: #3B5470 !important;
    color: #FFFFFF !important;
}

/* Tabs: Deep Navy Active Pill matching mockup */
.stTabs [data-baseweb="tab-list"] {
    gap: 8px !important;
    border-bottom: 1.5px solid #D5DEE6 !important;
    padding-bottom: 8px !important;
}

.stTabs [data-baseweb="tab-highlight"] {
    display: none !important;
}

.stTabs [data-baseweb="tab"] {
    border-radius: 999px !important;
    padding: 7px 18px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
    color: #243447 !important;
    background: rgba(184, 205, 226, 0.25) !important;
    border: 1px solid transparent !important;
    transition: all 0.15s ease !important;
}

.stTabs [data-baseweb="tab"]:hover {
    background: rgba(184, 205, 226, 0.55) !important;
}

.stTabs [aria-selected="true"] {
    background-color: #2B3E54 !important;
    color: #FFFFFF !important;
    border-color: #2B3E54 !important;
    font-weight: 700 !important;
}

/* Progress Bars */
div[data-testid="stProgress"] > div > div > div > div {
    background-color: #2B3E54 !important;
}
div[data-testid="stProgress"] > div > div > div {
    background-color: #DCE5EE !important;
}

/* Card Container helper */
.uni-card {
    background: #FAF9F6;
    border: 1.5px solid #2B3E54;
    border-radius: 16px;
    padding: 20px;
    margin-bottom: 16px;
    transition: all 0.2s ease;
}

/* Outlined Expander with Powder Blue Header Bar */
div[data-testid="stExpander"] {
    border: 1.5px solid #2B3E54 !important;
    border-radius: 15px !important;
    background: #FAF9F6 !important;
    box-shadow: none !important;
    overflow: hidden !important;
}
div[data-testid="stExpander"] details > summary {
    background: #B8CDE2 !important;
    color: #243447 !important;
    font-weight: 700 !important;
    padding: 10px 14px !important;
    border-bottom: 1px solid #96B2CE !important;
}
div[data-testid="stExpander"] details:not([open]) > summary {
    background: #FAF9F6 !important;
    border-bottom: none !important;
}

/* Form & Outlined Section Cards */
[data-testid="stForm"],
[class*="st-key-outlined_card"] {
    background: #FAF9F6 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 16px !important;
    padding: 18px 20px !important;
    margin-bottom: 12px !important;
}

/* Powder Blue Pill Inputs */
[data-testid="stNumberInput"] > div > div,
[data-testid="stTextInput"] > div > div,
[data-testid="stDateInput"] > div > div,
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background-color: #B8CDE2 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 10px !important;
    color: #243447 !important;
}
[data-testid="stNumberInput"] input,
[data-testid="stTextInput"] input,
[data-testid="stDateInput"] input {
    color: #243447 !important;
    font-weight: 600 !important;
}
[data-testid="stNumberInput"] button {
    background: transparent !important;
    color: #243447 !important;
    border: none !important;
}

/* Scrollbars */
::-webkit-scrollbar {
    width: 6px;
    height: 6px;
}
::-webkit-scrollbar-track {
    background: #ECEAE4;
}
::-webkit-scrollbar-thumb {
    background: #9DB5C8;
    border-radius: 999px;
}
::-webkit-scrollbar-thumb:hover {
    background: #2B3E54;
}

/* Dashboard Today's Task Pills (Powder Blue & Deep Navy alternating) */
[class*="st-key-dash_task_blue"] {
    background: #B8CDE2 !important;
    border: 1px solid #A4BDD5 !important;
    border-radius: 14px !important;
    padding: 10px 14px !important;
    margin-bottom: 8px !important;
}
[class*="st-key-dash_task_blue"] [data-testid="stCheckbox"] label p {
    color: #243447 !important;
    font-size: 13.5px !important;
    font-weight: 600 !important;
}

[class*="st-key-dash_task_navy"] {
    background: #2B3E54 !important;
    border: 1px solid #243447 !important;
    border-radius: 14px !important;
    padding: 10px 14px !important;
    margin-bottom: 8px !important;
}
[class*="st-key-dash_task_navy"] [data-testid="stCheckbox"] label p {
    color: #FFFFFF !important;
    font-size: 13.5px !important;
    font-weight: 600 !important;
}

/* Daily AI Briefing Deep Navy Card */
[class*="st-key-dash_ai_card"] {
    background: #2B3E54 !important;
    border: 1.5px solid #243447 !important;
    border-radius: 16px !important;
    padding: 18px 20px 16px 20px !important;
    margin-bottom: 12px !important;
}
[class*="st-key-dash_ai_card"] .stButton>button {
    background: #B8CDE2 !important;
    color: #243447 !important;
    border: none !important;
    border-radius: 10px !important;
    font-weight: 700 !important;
}
[class*="st-key-dash_ai_card"] .stButton>button:hover {
    background: #DCE8F5 !important;
    color: #243447 !important;
}

/* Planner History Undo Pill Banner */
[class*="st-key-planner_history_pill"] {
    background: #B8CDE2 !important;
    border: 1.5px solid #96B2CE !important;
    border-radius: 16px !important;
    padding: 8px 16px !important;
    margin-bottom: 14px !important;
}
[class*="st-key-planner_history_pill"] .stButton>button {
    border-radius: 999px !important;
    border: 1.5px solid #243447 !important;
    background: #B8CDE2 !important;
    color: #243447 !important;
    font-weight: 700 !important;
    padding: 6px 18px !important;
}
[class*="st-key-planner_history_pill"] .stButton>button:hover {
    background: #FFFFFF !important;
    color: #243447 !important;
}

/* AI Assistant Top Pill Buttons, Deep Navy Bot Bubbles & Powder Blue Chat Input */
[class*="st-key-ai_top_pill_btns"] .stButton>button {
    border-radius: 999px !important;
    border: 1.5px solid #2B3E54 !important;
    background: #FAF9F6 !important;
    color: #243447 !important;
    font-weight: 600 !important;
}
[class*="st-key-ai_top_pill_btns"] .stButton>button:hover {
    background: #B8CDE2 !important;
}

[class*="st-key-ai_bubble_bot"] {
    background: #2B3E54 !important;
    border: 1.5px solid #243447 !important;
    border-radius: 16px !important;
    padding: 16px 20px !important;
    margin-bottom: 12px !important;
}
[class*="st-key-ai_bubble_bot"] p,
[class*="st-key-ai_bubble_bot"] li,
[class*="st-key-ai_bubble_bot"] strong,
[class*="st-key-ai_bubble_bot"] em,
[class*="st-key-ai_bubble_bot"] h1,
[class*="st-key-ai_bubble_bot"] h2,
[class*="st-key-ai_bubble_bot"] h3,
[class*="st-key-ai_bubble_bot"] h4,
[class*="st-key-ai_bubble_bot"] span {
    color: #F4F7FA !important;
}
[class*="st-key-ai_bubble_bot"] code {
    background: rgba(184, 205, 226, 0.22) !important;
    color: #FFFFFF !important;
}

[class*="st-key-ai_bubble_user"] {
    background: #B8CDE2 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 16px !important;
    padding: 13px 18px !important;
    margin-bottom: 12px !important;
}
[class*="st-key-ai_bubble_user"] p,
[class*="st-key-ai_bubble_user"] strong,
[class*="st-key-ai_bubble_user"] span {
    color: #111827 !important;
}

[data-testid="stBottom"],
[data-testid="stBottomBlockContainer"] {
    background: #F5F4F1 !important;
}
[data-testid="stChatInput"] > div {
    background-color: #B8CDE2 !important;
    border: 1.5px solid #2B3E54 !important;
    border-radius: 14px !important;
}
[data-testid="stChatInput"] textarea {
    color: #111827 !important;
    font-weight: 500 !important;
}
[data-testid="stChatInput"] button {
    color: #243447 !important;
}
</style>
""").strip()

    st.markdown(css, unsafe_allow_html=True)

def safe_html(html_str: str) -> str:
    """Removes all newlines and indentation so Markdown never parses HTML as code blocks."""
    return " ".join([line.strip() for line in html_str.splitlines() if line.strip()])

def render_html(html: str):
    """Renders HTML safely without markdown code block indentation issues."""
    st.markdown(safe_html(html), unsafe_allow_html=True)

def render_top_header(title: str, subtitle: str = "", profile=None):
    """Renders the unified bold uppercase header + top-right student profile avatar."""
    import html as _html
    name_str = profile.name.strip() if (profile and getattr(profile, "name", None)) else "Student"
    prog_str = profile.programme.strip() if (profile and getattr(profile, "programme", None)) else "student"
    init_char = _html.escape(name_str[0].upper()) if name_str else "S"
    sub_html = (
        f"<div style='font-size:13px; color:#526B84; margin-top:3px; font-weight:500;'>{_html.escape(subtitle)}</div>"
        if subtitle
        else ""
    )
    render_html(
        f"""
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
          <div>
            <div style="font-size:26px; font-weight:800; color:#243447; letter-spacing:-0.5px; line-height:1.1; text-transform:uppercase;">{_html.escape(title)}</div>
            {sub_html}
          </div>
          <div style="display:flex; align-items:center; gap:10px;">
            <div style="text-align:right; line-height:1.2;">
              <div style="font-size:13px; font-weight:700; color:#243447;">{_html.escape(name_str)}</div>
              <div style="font-size:11.5px; color:#526B84;">{_html.escape(prog_str)}</div>
            </div>
            <div style="width:38px; height:38px; border-radius:50%; background:#2B3E54; color:#FFFFFF; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:15px;">{init_char}</div>
          </div>
        </div>
        """
    )


def render_page_header(title: str, subtitle: str = "", badge: str = ""):
    """Renders a clean, uniform modern page header in Navy & Sky Blue."""
    badge_html = f'<span style="background: #C8D9E6; color: #2F4156; font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 6px; border: 1px solid #B4CBDC; margin-left: 10px;">{badge}</span>' if badge else ""
    header_html = f"""
<div style="margin-bottom: 22px;">
<div style="font-size: 26px; font-weight: 800; color: #2F4156; letter-spacing: -0.6px; display: flex; align-items: center;">
{title} {badge_html}
</div>
<div style="font-size: 13.5px; color: #567C8D; margin-top: 4px; line-height: 1.4;">
{subtitle}
</div>
</div>
"""
    render_html(header_html)

def render_empty_state(title: str, message: str, icon: str = "", action_label: str = "", on_action=None):
    """Renders a polished empty state placeholder in Navy & Sky Blue."""
    content = textwrap.dedent(f"""
<div style="text-align: center; padding: 40px 20px; background: #FFFFFF; border: 1.5px dashed #C8D9E6; border-radius: 14px; margin: 15px 0;">
<div style="font-size: 38px; margin-bottom: 12px;">{icon}</div>
<div style="font-size: 16px; font-weight: 700; color: #2F4156; margin-bottom: 6px;">{title}</div>
<div style="font-size: 13.5px; color: #567C8D; max-width: 440px; margin: 0 auto 16px auto; line-height: 1.5;">{message}</div>
</div>
""").strip()
    st.markdown(content, unsafe_allow_html=True)
    if action_label and on_action:
        col1, col2, col3 = st.columns([1, 1, 1])
        with col2:
            if st.button(action_label, key=f"btn_{title}", use_container_width=True):
                on_action()

def render_status_badge(status: str) -> str:
    """Returns styled HTML badge for statuses."""
    color_map = {
        "Completed": ("#ECFDF5", "#059669"),
        "In Progress": ("#C8D9E6", "#2F4156"),
        "Not Started": ("#E9F1F7", "#567C8D"),
        "Needs Revision": ("#FFFBEB", "#D97706"),
        "Scheduled": ("#C8D9E6", "#2F4156"),
        "Missed": ("#FEF2F2", "#DC2626"),
        "Rescheduled": ("#FFF7ED", "#C2410C"),
        "Overdue": ("#FEF2F2", "#DC2626"),
        "Safe": ("#ECFDF5", "#059669"),
        "Warning": ("#FFFBEB", "#D97706"),
        "Critical Risk": ("#FEF2F2", "#DC2626"),
        "High": ("#FEF2F2", "#DC2626"),
        "Medium": ("#FFFBEB", "#D97706"),
        "Low": ("#E9F1F7", "#2F4156"),
    }
    bg, fg = color_map.get(status, ("#E9F1F7", "#2F4156"))
    return f'<span style="background: {bg}; color: {fg}; font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 6px; display: inline-block; border: 1px solid {bg}; letter-spacing: 0.2px;">{status}</span>'

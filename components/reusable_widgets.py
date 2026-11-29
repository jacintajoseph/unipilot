import streamlit as st
import textwrap

def inject_custom_styles():
    """Injects the Navy (#2F4156) & Sky Blue (#C8D9E6) website theme CSS into Streamlit."""
    css = textwrap.dedent("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Inter:wght@400;500;600;700&display=swap');

/* Global Font & Canvas */
html, body, [class*="css"], .stMarkdown, .stText {
    font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    color: #2F4156;
}

.stApp {
    background-color: #F4F7FA;
}

.block-container {
    padding-top: 1.5rem !important;
    padding-bottom: 3.5rem !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    max-width: 1300px;
}

/* Navy Sidebar Styling (#2F4156) */
[data-testid="stSidebar"] {
    background-color: #2F4156 !important;
    border-right: 1px solid #243344 !important;
}

[data-testid="stSidebar"] .block-container {
    padding-top: 1.2rem !important;
    padding-left: 1.1rem !important;
    padding-right: 1.1rem !important;
}

[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] svg {
    color: #C8D9E6 !important;
    fill: #C8D9E6 !important;
}

/* Sidebar Navigation Pills */
[data-testid="stSidebar"] div[role="radiogroup"] {
    gap: 3px !important;
}

[data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child {
    display: none !important;
}

[data-testid="stSidebar"] div[role="radiogroup"] label {
    background: transparent;
    border-radius: 9px !important;
    padding: 8px 14px !important;
    margin: 1px 0 !important;
    transition: all 0.18s cubic-bezier(0.16, 1, 0.3, 1) !important;
    cursor: pointer !important;
    border: 1px solid transparent !important;
    width: 100% !important;
}

[data-testid="stSidebar"] div[role="radiogroup"] label p {
    font-size: 13.5px !important;
    font-weight: 500 !important;
    color: #C8D9E6 !important;
    margin: 0 !important;
    letter-spacing: -0.1px !important;
}

[data-testid="stSidebar"] div[role="radiogroup"] label:hover {
    background: rgba(200, 217, 230, 0.14) !important;
    transform: translateX(2px);
}

[data-testid="stSidebar"] div[role="radiogroup"] label:hover p {
    color: #FFFFFF !important;
}

/* Active Sidebar Item: Sky Blue (#C8D9E6) Pill with Navy (#2F4156) Text */
[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked),
[data-testid="stSidebar"] div[role="radiogroup"] label[data-checked="true"] {
    background: #C8D9E6 !important;
    border: 1px solid #C8D9E6 !important;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.15);
}

[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) p,
[data-testid="stSidebar"] div[role="radiogroup"] label[data-checked="true"] p {
    color: #2F4156 !important;
    font-weight: 700 !important;
}

/* Metrics Cards */
[data-testid="stMetric"] {
    background: #FFFFFF !important;
    border: 1px solid #C8D9E6 !important;
    border-radius: 12px !important;
    padding: 14px 16px !important;
    box-shadow: 0 2px 6px rgba(47, 65, 86, 0.04) !important;
}

[data-testid="stMetricLabel"] p {
    color: #567C8D !important;
    font-weight: 600 !important;
}

[data-testid="stMetricValue"] {
    color: #2F4156 !important;
}

/* Primary & Secondary Button Styling */
.stButton>button, .stDownloadButton>button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
    padding: 8px 18px !important;
    transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
    border: 1px solid #C8D9E6 !important;
    background: #FFFFFF !important;
    color: #2F4156 !important;
    box-shadow: 0 1px 2px rgba(47, 65, 86, 0.05) !important;
}

.stButton>button:hover, .stDownloadButton>button:hover {
    border-color: #2F4156 !important;
    color: #2F4156 !important;
    background: #E9F1F7 !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 4px 10px rgba(47, 65, 86, 0.1) !important;
}

.stButton>button[kind="primary"],
.stFormSubmitButton>button[kind="primary"] {
    background: #2F4156 !important;
    color: #FFFFFF !important;
    border: 1px solid #2F4156 !important;
    border-radius: 10px !important;
    box-shadow: 0 2px 6px rgba(47, 65, 86, 0.25) !important;
}

.stButton>button[kind="primary"]:hover,
.stFormSubmitButton>button[kind="primary"]:hover {
    background: #567C8D !important;
    border-color: #567C8D !important;
    color: #FFFFFF !important;
    box-shadow: 0 6px 14px rgba(47, 65, 86, 0.28) !important;
    transform: translateY(-1px) !important;
}

/* Tabs: Sky Blue Active Pill with Navy Text */
.stTabs [data-baseweb="tab-list"] {
    gap: 8px !important;
    border-bottom: 1px solid #C8D9E6 !important;
    padding-bottom: 6px !important;
}

.stTabs [data-baseweb="tab"] {
    border-radius: 8px !important;
    padding: 7px 16px !important;
    font-weight: 600 !important;
    font-size: 13.5px !important;
    color: #567C8D !important;
    border: 1px solid transparent !important;
    transition: all 0.15s ease !important;
}

.stTabs [aria-selected="true"] {
    background-color: #C8D9E6 !important;
    color: #2F4156 !important;
    border-color: #B4CBDC !important;
}

/* Progress Bars */
div[data-testid="stProgress"] > div > div > div > div {
    background-color: #2F4156 !important;
}
div[data-testid="stProgress"] > div > div > div {
    background-color: #DCE7F0 !important;
}

/* Card Container helper */
.uni-card {
    background: #FFFFFF;
    border: 1px solid #C8D9E6;
    border-radius: 14px;
    padding: 22px;
    margin-bottom: 18px;
    box-shadow: 0 2px 8px rgba(47, 65, 86, 0.04);
    transition: all 0.2s ease;
}

.uni-card:hover {
    box-shadow: 0 6px 18px -4px rgba(47, 65, 86, 0.1);
}

/* Expander Styling */
div[data-testid="stExpander"] {
    border: 1px solid #C8D9E6 !important;
    border-radius: 12px !important;
    background: #FFFFFF !important;
    box-shadow: 0 1px 3px rgba(47, 65, 86, 0.04) !important;
}

/* Scrollbars */
::-webkit-scrollbar {
    width: 6px;
    height: 6px;
}
::-webkit-scrollbar-track {
    background: #EDF2F7;
}
::-webkit-scrollbar-thumb {
    background: #9DB5C8;
    border-radius: 999px;
}
::-webkit-scrollbar-thumb:hover {
    background: #567C8D;
}

/* Sticky Note Card for Today's Tasks */
.st-key-today_sticky_note {
    background-color: #FFFFFF !important;
    background-image:
        linear-gradient(180deg, #D3E1EC 0%, #C8D9E6 100%),
        radial-gradient(circle at 22px 24px, #D7E3ED 5.5px, transparent 6px) !important;
    background-size: 100% 34px, 44px 48px !important;
    background-repeat: no-repeat, repeat-y !important;
    background-position: top left, 0 36px !important;
    border: 1px solid #E3EAF1 !important;
    border-radius: 3px !important;
    box-shadow: 0 10px 24px rgba(47, 65, 86, 0.10), 0 2px 6px rgba(47, 65, 86, 0.06) !important;
    padding: 46px 26px 24px 48px !important;
    min-height: 280px !important;
}

.st-key-today_sticky_note [data-testid="stCheckbox"] {
    border-bottom: 1px solid #EFF4F8;
    padding: 5px 0 7px 0;
}

.st-key-today_sticky_note [data-testid="stCheckbox"] label p {
    color: #2F4156 !important;
    font-size: 14px !important;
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

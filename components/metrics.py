import streamlit as st
from components.reusable_widgets import render_html

def render_metric_card(
    title: str,
    value: str,
    subtitle: str = "",
    badge_text: str = "",
    badge_color: str = "primary",  # primary, success, warning, danger
    icon: str = "",
    progress_pct: float = None,
    border_color: str = "#C8D9E6"
):
    """
    Renders a Navy (#2F4156) & Sky Blue (#C8D9E6) KPI metric card.
    """
    badge_bg = {
        "primary": "#C8D9E6",
        "success": "#ECFDF5",
        "warning": "#FFFBEB",
        "danger": "#FEF2F2"
    }.get(badge_color, "#E9F1F7")

    badge_fg = {
        "primary": "#2F4156",
        "success": "#059669",
        "warning": "#D97706",
        "danger": "#DC2626"
    }.get(badge_color, "#2F4156")

    icon_bg = {
        "primary": "#C8D9E6",
        "success": "#ECFDF5",
        "warning": "#FFFBEB",
        "danger": "#FEF2F2"
    }.get(badge_color, "#E9F1F7")

    badge_html = f'<span style="background: {badge_bg}; color: {badge_fg}; font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 9999px; letter-spacing: 0.3px; border: 1px solid {badge_bg};">{badge_text}</span>' if badge_text else ""

    progress_html = ""
    if progress_pct is not None:
        clamped = max(0.0, min(100.0, float(progress_pct)))
        bar_color = badge_fg
        progress_html = f'<div style="background: #E9F1F7; border-radius: 999px; height: 6px; width: 100%; margin-top: 10px; overflow: hidden;"><div style="background: {bar_color}; width: {clamped}%; height: 100%; border-radius: 999px;"></div></div>'

    html_content = f'''
<div style="background: #FFFFFF; border: 1px solid {border_color}; border-radius: 14px; padding: 20px; box-shadow: 0 2px 6px rgba(47, 65, 86, 0.05); margin-bottom: 12px; height: 100%;">
<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
<div style="display: flex; align-items: center; gap: 8px;">
<div style="width: 32px; height: 32px; border-radius: 8px; background: {icon_bg}; display: flex; align-items: center; justify-content: center; font-size: 16px;">{icon}</div>
<span style="font-size: 12px; font-weight: 700; color: #567C8D; text-transform: uppercase; letter-spacing: 0.6px;">{title}</span>
</div>
{badge_html}
</div>
<div style="font-size: 30px; font-weight: 800; color: #2F4156; letter-spacing: -0.8px; line-height: 1.15; margin: 4px 0 6px 0;">{value}</div>
<div style="font-size: 12.5px; color: #567C8D; line-height: 1.4; font-weight: 500;">{subtitle}</div>
{progress_html}
</div>
'''

    render_html(html_content)

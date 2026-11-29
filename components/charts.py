from typing import List, Dict, Any
import plotly.graph_objects as go

def create_attendance_overview_chart(
    courses_data: List[Dict[str, Any]],
    target_cutoff: float = 85.0
) -> go.Figure:
    """
    Creates an attendance bar chart in the Navy (#2F4156) & Sky Blue (#C8D9E6) theme.
    """
    names = [c.get("name", "") for c in courses_data]
    pcts = [float(c.get("percentage", 0.0)) for c in courses_data]
    colors = [
        "#2F4156" if p >= target_cutoff else "#567C8D"
        for p in pcts
    ]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=names,
        y=pcts,
        marker=dict(color=colors, cornerradius=6),
        text=[f"{p:.1f}%" for p in pcts],
        textposition="outside",
        cliponaxis=False,
        textfont=dict(size=11, family="Inter, sans-serif", color="#2F4156")
    ))

    fig.add_hline(
        y=target_cutoff,
        line_dash="dash",
        line_color="#DC2626",
        line_width=1.5,
        annotation_text=f"Cut-off ({target_cutoff:.0f}%)",
        annotation_position="top right",
        annotation_font=dict(size=11, color="#DC2626", family="Inter, sans-serif")
    )

    max_val = max(pcts) if pcts else 100.0
    y_upper = max(115.0, max_val + 15.0)

    fig.update_layout(
        title=dict(text="<b>Attendance vs Cut-off</b>", font=dict(size=14, color="#2F4156", family="Inter, sans-serif")),
        yaxis=dict(range=[0, y_upper], showgrid=True, gridcolor="#E5EFF6", ticksuffix="%"),
        xaxis=dict(showgrid=False),
        margin=dict(l=10, r=20, t=35, b=25),
        height=280,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D")
    )
    return fig


def create_grade_points_chart(
    courses_data: List[Dict[str, Any]],
    scale: float = 5.0
) -> go.Figure:
    """
    Creates a bar chart of predicted grade points per course in Navy & Sky Blue.
    """
    names = [c.get("name", "") for c in courses_data]
    gp_vals = [float(c.get("grade_points", 0.0)) for c in courses_data]
    bar_colors = ["#2F4156" if v > 0 else "#C8D9E6" for v in gp_vals]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=names,
        y=gp_vals,
        marker=dict(color=bar_colors, cornerradius=6),
        text=[f"{v:.1f}" for v in gp_vals],
        textposition="outside",
        cliponaxis=False,
        textfont=dict(size=11, family="Inter, sans-serif", color="#2F4156")
    ))

    fig.update_layout(
        title=dict(text="<b>Predicted Grade Points per Course</b>", font=dict(size=14, color="#2F4156", family="Inter, sans-serif")),
        yaxis=dict(range=[0, scale + 0.8], showgrid=True, gridcolor="#E5EFF6", ticksuffix=" pts"),
        xaxis=dict(showgrid=False),
        margin=dict(l=10, r=20, t=35, b=25),
        height=280,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D")
    )
    return fig


def create_subject_vs_cutoff_chart(
    subjects: List[Dict[str, Any]],
    overall_cutoff: float = 85.0,
) -> go.Figure:
    """Subject attendance % vs individual subject cutoff and overall aggregate cutoff."""
    names = [s["name"] for s in subjects]
    pcts = [float(s["current_pct"]) if s.get("current_pct") is not None else 0.0 for s in subjects]
    cutoffs = [float(s.get("cutoff_pct", 75.0)) for s in subjects]
    bar_colors = [
        "#2F4156" if (s.get("conducted", 0) > 0 and s.get("meeting_cutoff")) else ("#94A3B8" if s.get("conducted", 0) <= 0 else "#DC2626")
        for s in subjects
    ]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Current %",
        x=names,
        y=pcts,
        marker=dict(color=bar_colors, cornerradius=6),
        text=[f"{s['current_pct']:.1f}%" if s.get("current_pct") is not None else "No data" for s in subjects],
        textposition="outside",
        cliponaxis=False,
        textfont=dict(size=11, family="Inter, sans-serif", color="#2F4156"),
    ))
    fig.add_trace(go.Scatter(
        name="Subject Cutoff",
        x=names,
        y=cutoffs,
        mode="markers+lines",
        marker=dict(color="#D97706", size=9, symbol="diamond"),
        line=dict(color="#D97706", width=1.5, dash="dot"),
    ))
    fig.add_hline(
        y=overall_cutoff,
        line_dash="dash",
        line_color="#567C8D",
        line_width=1.8,
        annotation_text=f"Overall Target ({overall_cutoff:.0f}%)",
        annotation_position="top right",
        annotation_font=dict(size=11, color="#567C8D"),
    )
    fig.update_layout(
        title=dict(text="<b>Subject Attendance vs Individual Cutoffs</b>", font=dict(size=14, color="#2F4156", family="Inter, sans-serif")),
        yaxis=dict(range=[0, 118], showgrid=True, gridcolor="#E5EFF6", ticksuffix="%"),
        xaxis=dict(showgrid=False, tickangle=-18 if len(names) > 4 else 0),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=10, r=20, t=55, b=45),
        height=340,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D"),
    )
    return fig


def create_aggregate_indicator_chart(analysis: Dict[str, Any]) -> go.Figure:
    """Overall aggregate attendance gauge indicator against target cutoff."""
    curr = float(analysis["overall_pct"]) if analysis.get("overall_pct") is not None else 0.0
    cutoff = float(analysis.get("overall_cutoff_pct", 85.0))
    proj_all = analysis.get("projected_final_attend_all_pct") or analysis.get("partial_projected_attend_all_pct")

    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=curr,
        number={"suffix": "%", "font": {"size": 30, "color": "#2F4156", "family": "Inter, sans-serif"}},
        delta={"reference": cutoff, "valueformat": ".2f", "suffix": " pp", "increasing": {"color": "#10B981"}, "decreasing": {"color": "#DC2626"}},
        title={"text": f"<b>Overall Aggregate vs {cutoff:.0f}% Target</b>", "font": {"size": 14, "color": "#2F4156", "family": "Inter, sans-serif"}},
        gauge={
            "axis": {"range": [0, 100], "ticksuffix": "%", "tickcolor": "#567C8D"},
            "bar": {"color": "#2F4156" if curr >= cutoff else "#DC2626", "thickness": 0.55},
            "bgcolor": "#F5EFE8",
            "borderwidth": 1,
            "bordercolor": "#C8D9E6",
            "steps": [
                {"range": [0, cutoff], "color": "#F8E5E7"},
                {"range": [cutoff, 100], "color": "#DCEBE3"},
            ],
            "threshold": {
                "line": {"color": "#2F4156", "width": 3},
                "thickness": 0.8,
                "value": cutoff,
            },
        },
    ))
    if proj_all is not None:
        fig.add_annotation(
            x=0.5, y=0.04, xref="paper", yref="paper", showarrow=False,
            text=f"Projected (Attend All Remaining): <b>{float(proj_all):.1f}%</b>",
            font=dict(size=12, color="#567C8D"),
        )
    fig.update_layout(
        margin=dict(l=20, r=20, t=50, b=20),
        height=300,
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D"),
    )
    return fig


def create_projected_final_attendance_chart(subjects: List[Dict[str, Any]]) -> go.Figure:
    """Grouped chart: Current % vs Projected Semester-End % (if all remaining attended)."""
    eligible = [s for s in subjects if s.get("projected_attend_all_pct") is not None]
    names = [s["name"] for s in eligible]
    curr_vals = [float(s["current_pct"]) if s.get("current_pct") is not None else 100.0 for s in eligible]
    proj_vals = [float(s["projected_attend_all_pct"]) for s in eligible]
    cut_vals = [float(s["cutoff_pct"]) for s in eligible]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Current %",
        x=names,
        y=curr_vals,
        marker=dict(color="#C8D9E6", cornerradius=5),
        text=[f"{v:.1f}%" for v in curr_vals],
        textposition="outside",
    ))
    fig.add_trace(go.Bar(
        name="Projected Final (Attend All)",
        x=names,
        y=proj_vals,
        marker=dict(color="#2F4156", cornerradius=5),
        text=[f"{v:.1f}%" for v in proj_vals],
        textposition="outside",
    ))
    if names:
        fig.add_trace(go.Scatter(
            name="Subject Cutoff",
            x=names,
            y=cut_vals,
            mode="markers",
            marker=dict(color="#D97706", size=10, symbol="line-ew-open", line=dict(width=3, color="#D97706")),
        ))
    fig.update_layout(
        title=dict(text="<b>Current vs Projected Semester-End Attendance</b>", font=dict(size=14, color="#2F4156", family="Inter, sans-serif")),
        barmode="group",
        yaxis=dict(range=[0, 118], showgrid=True, gridcolor="#E5EFF6", ticksuffix="%"),
        xaxis=dict(showgrid=False, tickangle=-18 if len(names) > 4 else 0),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=10, r=20, t=55, b=45),
        height=340,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D"),
    )
    return fig


def create_safe_absence_comparison_chart(subjects: List[Dict[str, Any]], unit: str = "hours") -> go.Figure:
    """Compares Individual Max Absences vs Actual Safe Absences (constrained by overall aggregate)."""
    eligible = [s for s in subjects if s.get("indiv_max_absences") is not None]
    names = [s["name"] for s in eligible]
    indiv_vals = [float(s["indiv_max_absences"]) for s in eligible]
    actual_vals = [float(s["actual_safe_absences"] or 0.0) for s in eligible]
    u_lbl = "classes" if unit == "classes" else "hrs"

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Individual Subject Max (Ignoring Aggregate)",
        x=names,
        y=indiv_vals,
        marker=dict(color="#C8D9E6", cornerradius=5),
        text=[f"{v:g}" for v in indiv_vals],
        textposition="outside",
    ))
    fig.add_trace(go.Bar(
        name="Actual Safe (Considering Overall Aggregate)",
        x=names,
        y=actual_vals,
        marker=dict(color="#2F4156", cornerradius=5),
        text=[f"{v:g}" for v in actual_vals],
        textposition="outside",
    ))
    max_y = max([1.0] + indiv_vals + actual_vals)
    fig.update_layout(
        title=dict(text=f"<b>Subject Safe Absence Comparison ({u_lbl})</b>", font=dict(size=14, color="#2F4156", family="Inter, sans-serif")),
        barmode="group",
        yaxis=dict(range=[0, max_y * 1.25 + 1], showgrid=True, gridcolor="#E5EFF6", title=u_lbl),
        xaxis=dict(showgrid=False, tickangle=-18 if len(names) > 4 else 0),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=10, r=20, t=55, b=45),
        height=340,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D"),
    )
    return fig


def create_recovery_progress_chart(analysis: Dict[str, Any]) -> go.Figure:
    """Visualizes aggregate recovery progress or remaining buffer against timetable horizon."""
    rp = analysis.get("insights", {}).get("recovery_progress", {})
    unit = analysis.get("unit", "hours")
    u_lbl = "classes" if unit == "classes" else "hrs"
    needed = analysis.get("hours_required_for_aggregate")
    known_rem = float(analysis.get("known_remaining", 0.0))
    progress_pct = float(rp.get("progress_pct", 100.0))

    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=progress_pct,
        number={"suffix": "%", "font": {"size": 28, "color": "#2F4156", "family": "Inter, sans-serif"}},
        title={"text": "<b>Aggregate Target Attainment Progress</b>", "font": {"size": 14, "color": "#2F4156", "family": "Inter, sans-serif"}},
        gauge={
            "shape": "bullet",
            "axis": {"range": [0, 100], "ticksuffix": "%"},
            "bar": {"color": "#10B981" if analysis.get("overall_meeting_cutoff") else "#2F4156"},
            "bgcolor": "#E5EFF6",
            "steps": [
                {"range": [0, 85], "color": "#F8E5E7"},
                {"range": [85, 100], "color": "#DCEBE3"},
            ],
            "threshold": {"line": {"color": "#2F4156", "width": 3}, "thickness": 0.9, "value": 100},
        },
    ))
    sub = (
        f"Target met ({analysis.get('overall_safe_hours', 0):g} {u_lbl} shared safe buffer)"
        if analysis.get("overall_meeting_cutoff")
        else (
            f"Need {needed} consecutive {u_lbl} of {known_rem:g} known remaining {u_lbl}"
            if needed is not None
            else f"Recovery not achievable within {known_rem:g} remaining {u_lbl}"
        )
    )
    fig.add_annotation(
        x=0.5, y=0.05, xref="paper", yref="paper", showarrow=False,
        text=sub, font=dict(size=12, color="#567C8D"),
    )
    fig.update_layout(
        margin=dict(l=25, r=25, t=45, b=35),
        height=180,
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, sans-serif", color="#567C8D"),
    )
    return fig


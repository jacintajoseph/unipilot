import datetime
from typing import List, Dict, Any
from core.attendance_calculator import AttendanceCalculator
from core.grade_calculator import GradeCalculator

class RecommendationEngine:
    """
    Transparent, Explainable Academic Risk Indicator and Recommendation Engine.
    Synthesizes attendance records, syllabus coverage, internal assessment marks,
    assignment deadlines, and examination schedules into actionable academic guidance.
    """

    @classmethod
    def evaluate_academic_health(
        cls,
        subjects: List[Dict[str, Any]],
        attendance_summaries: Dict[int, Dict[str, Any]],
        syllabus_progress: Dict[int, Dict[str, Any]],
        assignments: List[Dict[str, Any]],
        recent_study_hours: float,
        target_study_hours: float,
        min_attendance_threshold: float = 85.0
    ) -> Dict[str, Any]:
        """
        Calculates an explainable Academic Health Index (0 - 100).
        Evaluates 4 transparent pillars (25 points each):
        1. Attendance Health (25 pts)
        2. Syllabus Progress & Examination Horizon (25 pts)
        3. Internal Marks & Assessment Performance (25 pts)
        4. Study Consistency & Assignment Completion (25 pts)
        """
        today = datetime.date.today()
        recommendations = []
        action_items = []

        # --- 1. Attendance Health (25 pts max) ---
        attendance_pts = 25.0
        attendance_risks = []
        for s in subjects:
            s_id = s.get("id")
            s_name = s.get("name", "Subject")
            att = attendance_summaries.get(s_id, {})
            pct = att.get("percentage", 100.0)
            req_consec = att.get("required_consecutive", 0)

            if pct < min_attendance_threshold:
                shortfall = min_attendance_threshold - pct
                deduction = min(8.0, shortfall * 0.8)
                attendance_pts = max(0.0, attendance_pts - deduction)
                attendance_risks.append({
                    "subject": s_name,
                    "percentage": pct,
                    "required_consecutive": req_consec,
                    "severity": "danger" if pct < (min_attendance_threshold - 5) else "warning"
                })
                recommendations.append(
                    f"⚠️ **Attendance Shortage in {s_name}**: Current attendance is {pct:.1f}% (below CHRIST University {min_attendance_threshold:.0f}% threshold). You must attend the next {req_consec} consecutive classes to recover eligibility."
                )
                action_items.append(f"Attend next {req_consec} consecutive {s_name} classes")

        # --- 2. Syllabus Progress & Exam Horizon (25 pts max) ---
        syllabus_pts = 25.0
        syllabus_risks = []
        for s in subjects:
            s_id = s.get("id")
            s_name = s.get("name", "Subject")
            prog = syllabus_progress.get(s_id, {})
            pct_complete = prog.get("completion_percentage", 0.0)
            exam_date = s.get("exam_date")

            days_to_exam = (exam_date - today).days if exam_date else 999

            if days_to_exam <= 30 and pct_complete < 60.0:
                deficit = 60.0 - pct_complete
                deduction = min(7.0, (deficit / 60.0) * 7.0)
                syllabus_pts = max(0.0, syllabus_pts - deduction)
                syllabus_risks.append({
                    "subject": s_name,
                    "completion": pct_complete,
                    "days_to_exam": days_to_exam
                })
                recommendations.append(
                    f"📚 **Syllabus Urgency for {s_name}**: Only {pct_complete:.1f}% completed with the End Semester Exam in {days_to_exam} days. Prioritize high-weightage Unit 3 & Unit 4 topics immediately."
                )
                action_items.append(f"Schedule daily study blocks for {s_name} syllabus")
            elif prog.get("needs_revision_count", 0) > 0:
                rev_count = prog.get("needs_revision_count")
                recommendations.append(
                    f"🔄 **Revision Required for {s_name}**: {rev_count} topic{'s' if rev_count > 1 else ''} marked as 'Needs Revision'. Schedule dedicated revision sessions before test week."
                )

        # --- 3. Internal Marks & Assessment Health (25 pts max) ---
        assessment_pts = 25.0
        for s in subjects:
            scored = s.get("current_score_pct")
            if scored is not None and scored < 70.0:
                assessment_pts = max(10.0, assessment_pts - 4.0)
                recommendations.append(
                    f"📊 **Low Internal Marks in {s.get('name')}**: Your current weighted average is {scored:.1f}%. Aim for higher scores in upcoming CIA 3 and ESE to secure your target grade."
                )

        # --- 4. Study Consistency & Assignments (25 pts max) ---
        study_pts = 25.0
        pending_assignments = [a for a in assignments if a.get("status") in ["Not Started", "In Progress", "Overdue"]]
        overdue_assignments = [a for a in assignments if a.get("status") == "Overdue" or (a.get("deadline") and a.get("deadline").date() < today and a.get("status") != "Completed")]

        if overdue_assignments:
            study_pts = max(10.0, study_pts - (len(overdue_assignments) * 4.0))
            recommendations.append(
                f"🚨 **Overdue Assignments Detected**: You have {len(overdue_assignments)} overdue assignment(s). Submit these immediately to preserve internal evaluation marks."
            )
            for oa in overdue_assignments:
                action_items.append(f"Complete overdue assignment: {oa.get('title')}")

        # Check study hours ratio
        if target_study_hours > 0:
            ratio = recent_study_hours / target_study_hours
            if ratio < 0.6:
                study_pts = max(5.0, study_pts - 5.0)
                recommendations.append(
                    f"⏱️ **Study Habit Alert**: Completed {recent_study_hours:.1f} hrs against your weekly goal of {target_study_hours:.1f} hrs. Ramp up your daily focus sessions."
                )

        total_health_score = round(attendance_pts + syllabus_pts + assessment_pts + study_pts, 1)

        if total_health_score >= 85.0:
            risk_level = "Low Risk (Excellent Standing)"
            risk_badge = "success"
        elif total_health_score >= 65.0:
            risk_level = "Moderate Risk (Needs Targeted Focus)"
            risk_badge = "warning"
        else:
            risk_level = "High Academic Risk (Immediate Action Required)"
            risk_badge = "danger"

        return {
            "overall_score": total_health_score,
            "risk_level": risk_level,
            "risk_badge": risk_badge,
            "pillar_breakdown": {
                "attendance": round(attendance_pts, 1),
                "syllabus": round(syllabus_pts, 1),
                "assessments": round(assessment_pts, 1),
                "study_habits": round(study_pts, 1),
            },
            "attendance_risks": attendance_risks,
            "syllabus_risks": syllabus_risks,
            "recommendations": recommendations,
            "action_items": action_items
        }

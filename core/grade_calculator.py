from typing import List, Dict, Any, Optional
from config import CHRIST_GRADE_SCALE
from core.grades import (
    get_grade_details,
    calculate_gpa,
    calculate_cumulative_cgpa,
)


class GradeCalculator:
    """
    Compatibility wrapper delegating grade, SGPA, CGPA, and target-exam math
    to the unified engine in `core/grades.py`.
    """

    def __init__(self, grade_scale: Optional[List[Dict[str, Any]]] = None):
        self.grade_scale = grade_scale or CHRIST_GRADE_SCALE

    def marks_to_grade_points(self, percentage: float) -> Dict[str, Any]:
        return get_grade_details(percentage, grade_table=self.grade_scale)

    def grade_points_to_min_percentage(self, target_grade: str) -> float:
        for item in self.grade_scale:
            if str(item.get("grade", "")).upper() == target_grade.upper():
                return float(item.get("min", item.get("min_marks", 75.0)))
        return 75.0

    @staticmethod
    def calculate_subject_weighted_score(assessments: List[Dict[str, Any]]) -> Dict[str, Any]:
        completed_weight = 0.0
        earned_weighted_score = 0.0
        total_planned_weight = 0.0

        for a in assessments:
            weight = float(a.get("weightage_pct", 0.0))
            total_planned_weight += weight
            scored = a.get("scored_marks")
            max_m = float(a.get("max_marks", 100.0))

            if scored is not None and max_m > 0:
                completed_weight += weight
                earned_weighted_score += (float(scored) / max_m) * weight

        current_pct = (earned_weighted_score / completed_weight * 100.0) if completed_weight > 0 else 0.0

        return {
            "completed_weight": round(completed_weight, 2),
            "remaining_weight": round(max(0.0, 100.0 - completed_weight), 2),
            "earned_weighted_score": round(earned_weighted_score, 2),
            "current_percentage": round(current_pct, 2),
            "total_planned_weight": round(total_planned_weight, 2),
        }

    def calculate_target_exam_marks_required(
        self,
        current_earned_weighted_points: float,
        remaining_exam_weightage: float,
        exam_max_marks: float = 100.0,
        target_grade: str = "A",
    ) -> Dict[str, Any]:
        target_min_score = self.grade_points_to_min_percentage(target_grade)
        points_needed = target_min_score - current_earned_weighted_points

        if points_needed <= 0:
            return {
                "target_grade": target_grade,
                "target_min_total_score": target_min_score,
                "points_already_secured": current_earned_weighted_points,
                "marks_needed": 0.0,
                "exam_max_marks": exam_max_marks,
                "achievable": True,
                "message": f"Target grade {target_grade} is already secured with current internal marks!",
            }

        if remaining_exam_weightage <= 0:
            return {
                "target_grade": target_grade,
                "target_min_total_score": target_min_score,
                "points_already_secured": current_earned_weighted_points,
                "marks_needed": 0.0,
                "exam_max_marks": exam_max_marks,
                "achievable": False,
                "message": "No remaining assessments or examination weightage available.",
            }

        marks_needed = (points_needed * exam_max_marks) / remaining_exam_weightage
        if marks_needed > exam_max_marks:
            return {
                "target_grade": target_grade,
                "target_min_total_score": target_min_score,
                "points_already_secured": current_earned_weighted_points,
                "marks_needed": round(marks_needed, 1),
                "exam_max_marks": exam_max_marks,
                "achievable": False,
                "message": f"Requires {marks_needed:.1f}/{exam_max_marks:.0f} marks, which exceeds maximum marks. Consider aiming for a lower grade.",
            }

        return {
            "target_grade": target_grade,
            "target_min_total_score": target_min_score,
            "points_already_secured": current_earned_weighted_points,
            "marks_needed": round(marks_needed, 1),
            "exam_max_marks": exam_max_marks,
            "achievable": True,
            "message": f"You need {marks_needed:.1f} out of {exam_max_marks:.0f} ({marks_needed / exam_max_marks * 100:.1f}%) in ESE to secure grade {target_grade}.",
        }

    @staticmethod
    def calculate_sgpa(subject_results: List[Dict[str, Any]]) -> float:
        res = calculate_gpa([{"credits": r.get("credits", 4), "grade_points": r.get("points")} for r in subject_results])
        return res if res is not None else 0.0

    @staticmethod
    def calculate_cgpa(semesters: List[Dict[str, Any]]) -> float:
        res = calculate_gpa([{"credits": s.get("credits", 20.0), "grade_points": s.get("sgpa")} for s in semesters])
        return res if res is not None else 0.0

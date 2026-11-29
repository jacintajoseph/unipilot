from typing import List, Dict, Any, Optional
from config import CHRIST_GRADE_SCALE

class GradeCalculator:
    """
    Academic Performance and Grade Point Calculator.
    Supports CHRIST University standard 10-point relative/absolute grading,
    weighted assessments, SGPA, CGPA, and target examination projections.
    """

    def __init__(self, grade_scale: Optional[List[Dict[str, Any]]] = None):
        self.grade_scale = grade_scale or CHRIST_GRADE_SCALE

    def marks_to_grade_points(self, percentage: float) -> Dict[str, Any]:
        """Maps percentage (0-100) to letter grade and grade points."""
        percentage = max(0.0, min(100.0, percentage))
        for item in self.grade_scale:
            if item["min_marks"] <= percentage <= item["max_marks"]:
                return {
                    "grade": item["grade"],
                    "points": item["points"],
                    "description": item["description"],
                    "percentage": percentage
                }
        # Fallback
        return {"grade": "F", "points": 0.0, "description": "Fail", "percentage": percentage}

    def grade_points_to_min_percentage(self, target_grade: str) -> float:
        """Finds minimum marks required for a target letter grade."""
        for item in self.grade_scale:
            if item["grade"].upper() == target_grade.upper():
                return item["min_marks"]
        return 75.0  # Default fallback

    @staticmethod
    def calculate_subject_weighted_score(assessments: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Calculates current cumulative weighted score from completed assessments.
        
        Each assessment has:
        - scored_marks (float or None)
        - max_marks (float)
        - weightage_pct (float)
        """
        completed_weight = 0.0
        earned_weighted_score = 0.0
        total_planned_weight = 0.0

        for a in assessments:
            weight = a.get("weightage_pct", 0.0)
            total_planned_weight += weight
            scored = a.get("scored_marks")
            max_m = a.get("max_marks", 100.0)

            if scored is not None and max_m > 0:
                completed_weight += weight
                earned_weighted_score += (scored / max_m) * weight

        current_pct = (earned_weighted_score / completed_weight * 100.0) if completed_weight > 0 else 0.0
        projected_overall = earned_weighted_score  # current points banked out of 100

        return {
            "completed_weight": round(completed_weight, 2),
            "remaining_weight": round(max(0.0, 100.0 - completed_weight), 2),
            "earned_weighted_score": round(earned_weighted_score, 2),
            "current_percentage": round(current_pct, 2),
            "total_planned_weight": round(total_planned_weight, 2)
        }

    def calculate_target_exam_marks_required(
        self,
        current_earned_weighted_points: float,
        remaining_exam_weightage: float,
        exam_max_marks: float = 100.0,
        target_grade: str = "A"
    ) -> Dict[str, Any]:
        """
        Calculates the marks needed in the upcoming ESE to achieve target_grade.
        
        Formula:
        current_earned + (exam_scored / exam_max * remaining_weight) >= target_min_score
        (exam_scored / exam_max * remaining_weight) >= target_min_score - current_earned
        exam_scored >= (target_min_score - current_earned) * exam_max / remaining_weight
        """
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
                "message": f"Target grade {target_grade} is already secured with current internal marks!"
            }

        if remaining_exam_weightage <= 0:
            return {
                "target_grade": target_grade,
                "target_min_total_score": target_min_score,
                "points_already_secured": current_earned_weighted_points,
                "marks_needed": 0.0,
                "exam_max_marks": exam_max_marks,
                "achievable": False,
                "message": "No remaining assessments or examination weightage available."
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
                "message": f"Requires {marks_needed:.1f}/{exam_max_marks:.0f} marks, which exceeds maximum marks. Consider aiming for a lower grade."
            }

        return {
            "target_grade": target_grade,
            "target_min_total_score": target_min_score,
            "points_already_secured": current_earned_weighted_points,
            "marks_needed": round(marks_needed, 1),
            "exam_max_marks": exam_max_marks,
            "achievable": True,
            "message": f"You need {marks_needed:.1f} out of {exam_max_marks:.0f} ({marks_needed / exam_max_marks * 100:.1f}%) in ESE to secure grade {target_grade}."
        }

    @staticmethod
    def calculate_sgpa(subject_results: List[Dict[str, Any]]) -> float:
        """
        Calculates Semester Grade Point Average (SGPA).
        SGPA = Sum(Grade Points * Credits) / Sum(Credits)
        """
        total_credit_points = 0.0
        total_credits = 0.0

        for res in subject_results:
            credits = float(res.get("credits", 4))
            grade_points = float(res.get("points", 0.0))
            total_credit_points += grade_points * credits
            total_credits += credits

        if total_credits <= 0:
            return 0.0

        return round(total_credit_points / total_credits, 2)

    @staticmethod
    def calculate_cgpa(semesters: List[Dict[str, Any]]) -> float:
        """
        Calculates Cumulative Grade Point Average (CGPA).
        CGPA = Sum(SGPA_i * Credits_i) / Sum(Credits_i)
        """
        total_points = 0.0
        total_credits = 0.0

        for sem in semesters:
            sgpa = float(sem.get("sgpa", 0.0))
            credits = float(sem.get("credits", 20.0))
            total_points += sgpa * credits
            total_credits += credits

        if total_credits <= 0:
            return 0.0

        return round(total_points / total_credits, 2)


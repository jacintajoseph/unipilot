import unittest
from core.grades import (
    get_grade_and_points,
    calculate_course_percentage,
    calculate_gpa,
    solve_target_endsem_percentage
)

class TestGradesAndCGPA(unittest.TestCase):

    def test_grade_points_5pt_scale(self):
        grade, points = get_grade_and_points(92.0)
        self.assertEqual(grade, "O")
        self.assertEqual(points, 5.0)

        grade, points = get_grade_and_points(82.5)
        self.assertEqual(grade, "A+")
        self.assertEqual(points, 4.5)

        grade, points = get_grade_and_points(74.0)
        self.assertEqual(grade, "A")
        self.assertEqual(points, 4.0)

        grade, points = get_grade_and_points(35.0)
        self.assertEqual(grade, "F")
        self.assertEqual(points, 0.0)

    def test_course_percentage_confirmed_vs_expected(self):
        weights = {"CIA 1": 20.0, "CIA 2": 25.0, "CIA 3": 25.0, "End-sem": 30.0}
        marks = [
            {"component": "CIA 1", "max_marks": 100.0, "scored_marks": 90.0, "is_confirmed": True},
            {"component": "CIA 2", "max_marks": 100.0, "scored_marks": 80.0, "is_confirmed": True},
            {"component": "CIA 3", "max_marks": 100.0, "scored_marks": 70.0, "is_confirmed": False},
        ]
        conf_pct, all_pct = calculate_course_percentage(marks, weights)
        # Confirmed: (90*20 + 80*25) / (20 + 25) = (1800 + 2000) / 45 = 3800 / 45 = 84.44%
        self.assertEqual(conf_pct, 84.44)
        # All: (1800 + 2000 + 70*25) / 70 = (3800 + 1750) / 70 = 5550 / 70 = 79.29%
        self.assertEqual(all_pct, 79.29)

    def test_gpa_calculation(self):
        # Course 1: 4 credits, grade points 4.5 (A+)
        # Course 2: 3 credits, grade points 4.0 (A)
        courses = [
            {"credits": 4, "grade_points": 4.5},
            {"credits": 3, "grade_points": 4.0}
        ]
        # (4*4.5 + 3*4.0) / 7 = (18.0 + 12.0) / 7 = 30.0 / 7 = 4.29
        self.assertEqual(calculate_gpa(courses), 4.29)

    def test_target_endsem_solver(self):
        # Need 80% total. Internals earned: 50% weighted out of 70% weight.
        # Endsem weight is 30%.
        # needed = 80 - 50 = 30. Required = (30 / 30) * 100 = 100% (Achievable)
        score, achievable = solve_target_endsem_percentage(
            current_internal_earned=50.0,
            internal_weight_total=70.0,
            endsem_weight=30.0,
            target_overall_pct=80.0
        )
        self.assertEqual(score, 100.0)
        self.assertTrue(achievable)

        # Unachievable scenario:
        score_unachievable, achievable = solve_target_endsem_percentage(
            current_internal_earned=30.0,
            internal_weight_total=70.0,
            endsem_weight=30.0,
            target_overall_pct=80.0
        )
        self.assertFalse(achievable)

if __name__ == "__main__":
    unittest.main()

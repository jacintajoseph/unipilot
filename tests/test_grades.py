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


import json
import unittest.mock as mock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from config import CHRIST_MCA_GRADE_SCALE_4PT, CHRIST_MCA_GRADE_SCALE_10PT
from core.grades import (
    calculate_attendance_marks,
    calculate_semester_summary,
    evaluate_course_marks_and_performance,
    get_grade_details,
    get_result_classification,
    solve_target_grade_requirements,
    validate_assessment_components,
    validate_grade_table,
)
from core.portal_attendance_sync import PortalAttendanceSyncService
from database.models import Base, MarkEntry
from database.repositories import (
    change_course_assessment_type,
    create_course,
    create_semester_record,
    get_courses,
    get_marks_for_course,
    get_semester_records,
    save_mark_entry,
    update_course,
)


def _make_memory_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()


class TestChristUniversityCalculationEngine(unittest.TestCase):
    def test_1_theory_course_weighted_calculation(self):
        # Theory: CIA1 10%, CIA2 25%, CIA3 10%, End-sem 50%, Attendance 5%
        marks = [
            {"component": "CIA 1", "max_marks": 20.0, "scored_marks": 16.0, "status": "confirmed"},         # 80% -> 8.0
            {"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 35.0, "status": "confirmed"},  # 70% -> 17.5
            {"component": "CIA 3", "max_marks": 20.0, "scored_marks": 18.0, "status": "confirmed"},         # 90% -> 9.0
            {"component": "End-sem Examination", "max_marks": 100.0, "scored_marks": 76.0, "status": "confirmed"},  # 76% -> 38.0
        ]
        ev = evaluate_course_marks_and_performance(
            course_name="DSA",
            credits=4,
            assessment_type="Theory",
            marks=marks,
            attendance_pct=96.0,  # 5/5 -> 100% -> 5.0
            attendance_sync_source="portal_sync",
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        # Weighted total: 8 + 17.5 + 9 + 38 + 5 = 77.5%
        self.assertTrue(ev["config_valid"])
        self.assertAlmostEqual(ev["confirmed_weighted_earned"], 72.5, places=2)
        self.assertAlmostEqual(ev["projected_final_pct"], 77.5, places=2)
        self.assertEqual(ev["projected_grade"], "A+")
        self.assertAlmostEqual(ev["projected_points"], 3.6, places=2)

    def test_2_hybrid_lab_weighted_calculation(self):
        # Hybrid/Lab: 12.5, 25, 12.5, 25, 20, 5
        marks = [
            {"component": "CIA 1 (C1 Lab Test)", "max_marks": 50.0, "scored_marks": 40.0, "status": "confirmed"},  # 80% -> 10.0
            {"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 40.0, "status": "confirmed"},      # 80% -> 20.0
            {"component": "CIA 3 (C3 Assignment/Case Study)", "max_marks": 25.0, "scored_marks": 20.0, "status": "confirmed"},  # 80% -> 10.0
            {"component": "End-sem (C5)", "max_marks": 100.0, "scored_marks": 80.0, "status": "confirmed"},        # 80% -> 20.0
            {"component": "Regular Labs", "max_marks": 20.0, "scored_marks": 18.0, "status": "confirmed"},         # 90% -> 18.0
        ]
        ev = evaluate_course_marks_and_performance(
            course_name="Python",
            credits=4,
            assessment_type="Hybrid / Lab",
            marks=marks,
            attendance_pct=92.0,  # 4/5 -> 80% -> 4.0
            attendance_sync_source="portal_sync",
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        # Total: 10 + 20 + 10 + 20 + 18 + 4 = 82.0% -> O (4.0)
        self.assertTrue(ev["config_valid"])
        self.assertAlmostEqual(ev["projected_final_pct"], 82.0, places=2)
        self.assertEqual(ev["projected_grade"], "O")
        self.assertAlmostEqual(ev["projected_points"], 4.0, places=2)

    def test_3_practical_course_zero_attendance_and_validation(self):
        invalid_practical = [
            {"name": "Practicals", "weight": 95.0, "max_marks": 100.0, "is_attendance": False},
            {"name": "Attendance", "weight": 5.0, "max_marks": 5.0, "is_attendance": True},
        ]
        ok, err = validate_assessment_components(invalid_practical, assessment_type="Practical")
        self.assertFalse(ok)
        self.assertIn("Practical", err)

        bad_sum = [
            {"name": "Lab Work", "weight": 40.0, "max_marks": 50.0, "is_attendance": False},
            {"name": "End-sem Practical", "weight": 40.0, "max_marks": 50.0, "is_attendance": False},
        ]
        ok2, _ = validate_assessment_components(bad_sum, assessment_type="Practical")
        self.assertFalse(ok2)

        valid_practical = json.dumps([
            {"name": "Lab Records & Viva", "weight": 40.0, "max_marks": 40.0, "is_attendance": False},
            {"name": "Practical End-sem", "weight": 60.0, "max_marks": 60.0, "is_attendance": False},
        ])
        ev = evaluate_course_marks_and_performance(
            course_name="Minor Project Lab",
            credits=2,
            assessment_type="Practical",
            assessment_config_json=valid_practical,
            marks=[
                {"component": "Lab Records & Viva", "max_marks": 40.0, "scored_marks": 36.0, "status": "confirmed"},
                {"component": "Practical End-sem", "max_marks": 60.0, "scored_marks": 48.0, "status": "confirmed"},
            ],
            attendance_pct=50.0,           # Must be completely ignored for Practical
            attendance_marks_override=5.0, # Must be completely ignored for Practical
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        self.assertFalse(ev["attendance"]["enabled"])
        self.assertEqual(ev["attendance"]["marks_awarded"], 0.0)
        # 36/40 * 40 + 48/60 * 60 = 36 + 48 = 84%
        self.assertAlmostEqual(ev["confirmed_completed_pct"], 84.0, places=2)
        self.assertEqual(ev["confirmed_grade"], "O")

    def test_4_independent_per_course_config_in_db(self):
        db = _make_memory_session()
        c1 = create_course(db, name="Theory Subject", credits=3, course_code="MCA301", assessment_type="Theory")
        c2 = create_course(db, name="Hybrid Subject", credits=4, course_code="MCA302L", assessment_type="Hybrid / Lab")
        c3 = create_course(db, name="Practical Subject", credits=2, course_code="MCA303P", assessment_type="Practical")

        update_course(
            db,
            c3.id,
            assessment_type="Practical",
            assessment_config_json=json.dumps([
                {"name": "Viva", "weight": 30.0, "max_marks": 30.0, "is_attendance": False},
                {"name": "Final Practical", "weight": 70.0, "max_marks": 70.0, "is_attendance": False},
            ]),
        )
        db.expire_all()
        courses = {c.name: c for c in get_courses(db)}
        self.assertEqual(courses["Theory Subject"].assessment_type, "Theory")
        self.assertEqual(courses["Hybrid Subject"].assessment_type, "Hybrid / Lab")
        self.assertEqual(courses["Practical Subject"].assessment_type, "Practical")
        self.assertIn("Viva", courses["Practical Subject"].assessment_config_json)
        self.assertNotIn("Viva", courses["Theory Subject"].assessment_config_json)

        # Switching an existing Theory course to Hybrid / Lab and Practical via change_course_assessment_type
        change_course_assessment_type(db, c1.id, "Hybrid / Lab")
        db.expire_all()
        c1_reloaded = {c.id: c for c in get_courses(db)}[c1.id]
        self.assertEqual(c1_reloaded.assessment_type, "Hybrid / Lab")
        self.assertIn("Regular Labs", c1_reloaded.assessment_config_json)
        # Other courses remain untouched
        c3_reloaded = {c.id: c for c in get_courses(db)}[c3.id]
        self.assertEqual(c3_reloaded.assessment_type, "Practical")

        change_course_assessment_type(db, c1.id, "Practical")
        db.expire_all()
        c1_pract = {c.id: c for c in get_courses(db)}[c1.id]
        self.assertEqual(c1_pract.assessment_type, "Practical")
        self.assertEqual(c1_pract.attendance_sync_source, "disabled")

    def test_5_single_confirmed_mark_never_treats_missing_as_zero(self):
        ev = evaluate_course_marks_and_performance(
            course_name="OS",
            credits=3,
            assessment_type="Theory",
            marks=[{"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 35.0, "status": "confirmed"}],
            attendance_pct=None,
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        # Confirmed completed = 70.0% across 25% covered weightage; 75% remaining!
        self.assertAlmostEqual(ev["confirmed_weighted_earned"], 17.5, places=2)
        self.assertAlmostEqual(ev["confirmed_weight_covered"], 25.0, places=2)
        self.assertAlmostEqual(ev["confirmed_remaining_weight"], 75.0, places=2)
        self.assertAlmostEqual(ev["confirmed_completed_pct"], 70.0, places=2)
        self.assertFalse(ev["confirmed_is_complete"])

    def test_6_confirmed_vs_expected_separation(self):
        ev = evaluate_course_marks_and_performance(
            course_name="SE",
            credits=2,
            assessment_type="Theory",
            marks=[
                {"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 40.0, "status": "confirmed"},   # 80% -> 20
                {"component": "End-sem Examination", "max_marks": 100.0, "scored_marks": 60.0, "status": "expected"}, # 60% -> 30
            ],
            attendance_pct=90.0,  # 4/5 -> 4.0 (projected only)
            attendance_sync_source="portal_sync",
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        # Confirmed only sees CIA 2 (80%)
        self.assertAlmostEqual(ev["confirmed_completed_pct"], 80.0, places=2)
        self.assertAlmostEqual(ev["confirmed_weight_covered"], 25.0, places=2)
        # Projected sees CIA 2 (20) + End-sem (30) + Attendance (4) = 54 across 80% weight -> 67.5%
        self.assertAlmostEqual(ev["projected_weight_covered"], 80.0, places=2)
        self.assertAlmostEqual(ev["projected_completed_pct"], 67.5, places=2)

    def test_7_varied_max_marks_weighted_not_averaged(self):
        # 18/20 (90% on 10% weight = 9) and 25/50 (50% on 25% weight = 12.5) -> weighted = 21.5 / 35 = 61.43% (NOT naive average 70%)
        ev = evaluate_course_marks_and_performance(
            course_name="Stat",
            credits=2,
            assessment_type="Theory",
            marks=[
                {"component": "CIA 1", "max_marks": 20.0, "scored_marks": 18.0, "status": "confirmed"},
                {"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 25.0, "status": "confirmed"},
            ],
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        self.assertAlmostEqual(ev["confirmed_completed_pct"], 61.43, places=2)

    def test_8_attendance_conversion_exact_boundaries(self):
        expected = [
            (100.0, 5.0),
            (95.0, 5.0),
            (94.5, 5.0),  # half-up -> 95
            (94.4, 4.0),  # half-up -> 94
            (90.0, 4.0),
            (89.0, 3.0),
            (85.0, 3.0),
            (84.0, 2.0),
            (80.0, 2.0),
            (79.0, 1.0),
            (76.0, 1.0),
            (75.5, 1.0),  # half-up -> 76
            (75.4, 0.0),  # half-up -> 75
            (75.0, 0.0),
            (60.0, 0.0),
        ]
        for pct, exp_marks in expected:
            res = calculate_attendance_marks(pct)
            self.assertEqual(res["marks"], exp_marks, msg=f"Failed boundary for {pct}%")

    def test_9_portal_api_and_csv_sync_skips_practical_and_updates_db(self):
        db = _make_memory_session()
        th = create_course(db, name="Algorithms", credits=4, course_code="MCA201", assessment_type="Theory")
        pr = create_course(db, name="Algorithms Lab", credits=2, course_code="MCA201P", assessment_type="Practical")

        mock_payload = json.dumps({
            "subjects": [
                {"course_code": "MCA201", "course_name": "Wrong Name Ignored", "attendance_pct": 91.2},
                {"course_code": "MCA201P", "course_name": "Algorithms Lab", "attendance_pct": 98.0},
            ]
        }).encode("utf-8")

        fake_resp = mock.MagicMock()
        fake_resp.status = 200
        fake_resp.read.return_value = mock_payload
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=fake_resp):
            res = PortalAttendanceSyncService.sync_from_authorized_api(
                db, api_url="https://kp.example.edu/api/attendance", bearer_token="tok"
            )
        self.assertTrue(res["success"])
        self.assertEqual(res["updated"], 1)
        self.assertIn("Algorithms Lab", res["skipped_practical"])

        db.refresh(th)
        db.refresh(pr)
        self.assertAlmostEqual(th.portal_attendance_pct, 91.2, places=2)
        self.assertEqual(th.attendance_sync_source, "portal_sync")
        self.assertIsNotNone(th.attendance_synced_at)
        self.assertIsNone(pr.portal_attendance_pct)

        # CSV fallback updates via attended/conducted too
        csv_data = "course_code,course_name,attended,conducted\nMCA201,Algorithms,48,50\nMCA201P,Algorithms Lab,20,20\n"
        csv_res = PortalAttendanceSyncService.import_attendance_from_csv(db, csv_data)
        self.assertTrue(csv_res["success"])
        db.refresh(th)
        self.assertAlmostEqual(th.portal_attendance_pct, 96.0, places=2)
        self.assertEqual(th.attendance_sync_source, "csv_import")

    def test_10_sync_failure_preserves_previous_valid_attendance(self):
        db = _make_memory_session()
        th = create_course(db, name="OS", credits=3, course_code="MCA202", assessment_type="Theory")
        update_course(db, th.id, portal_attendance_pct=88.5, attendance_sync_source="portal_sync")

        import urllib.error
        http_err = urllib.error.HTTPError(
            url="https://kp.example.edu/api/attendance",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=None,
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            res = PortalAttendanceSyncService.sync_from_authorized_api(
                db, api_url="https://kp.example.edu/api/attendance"
            )
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "auth_expired")
        self.assertTrue(res["preserved_previous"])
        db.refresh(th)
        self.assertAlmostEqual(th.portal_attendance_pct, 88.5, places=2)

    def test_11_manual_attendance_override_distinguished_and_clearable(self):
        db = _make_memory_session()
        th = create_course(db, name="Python", credits=4, course_code="MCA203", assessment_type="Hybrid / Lab")
        update_course(db, th.id, portal_attendance_pct=96.0, attendance_sync_source="portal_sync")

        PortalAttendanceSyncService.set_manual_attendance_override(db, th.id, 2.0)
        db.refresh(th)
        ev_ovr = evaluate_course_marks_and_performance(
            course_name=th.name,
            credits=th.credits,
            assessment_type=th.assessment_type,
            attendance_pct=th.portal_attendance_pct,
            attendance_marks_override=th.attendance_marks_override,
            attendance_sync_source=th.attendance_sync_source,
        )
        self.assertTrue(ev_ovr["attendance"]["is_override"])
        self.assertEqual(ev_ovr["attendance"]["sync_source"], "manual_override")
        self.assertEqual(ev_ovr["attendance"]["marks_awarded"], 2.0)

        PortalAttendanceSyncService.set_manual_attendance_override(db, th.id, None)
        db.refresh(th)
        ev_auto = evaluate_course_marks_and_performance(
            course_name=th.name,
            credits=th.credits,
            assessment_type=th.assessment_type,
            attendance_pct=th.portal_attendance_pct,
            attendance_marks_override=th.attendance_marks_override,
            attendance_sync_source=th.attendance_sync_source,
        )
        self.assertFalse(ev_auto["attendance"]["is_override"])
        self.assertEqual(ev_auto["attendance"]["sync_source"], "portal_sync")
        self.assertEqual(ev_auto["attendance"]["marks_awarded"], 5.0)

    def test_12_target_grade_solver_achievable_and_impossible(self):
        # Regression check: CIA 2 = 35/50 confirmed + Attendance 5/5 -> missing CIA1, CIA3, End-sem must NOT yield 210%
        ev = evaluate_course_marks_and_performance(
            course_name="DSA",
            credits=4,
            assessment_type="Theory",
            marks=[{"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 35.0, "status": "confirmed"}],
            attendance_pct=96.0,
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        res_default = solve_target_grade_requirements(
            ev, target_pct=70.0, target_grade="A+", assume_zero_for_other_missing=False
        )
        self.assertTrue(res_default["achievable"])
        self.assertLessEqual(res_default["required_endsem_pct"], 100.0)
        # Missing CIA1+CIA3+Endsem sum = 70%; earned = 17.5 + 5 = 22.5; needed across 70% = 47.5 -> ~67.86%
        self.assertAlmostEqual(res_default["required_endsem_pct"], 67.86, places=1)

        # Now impossible target: all internals very low (0/20, 10/50, 0/20, Att 0/5 -> earned 5% out of 50%) -> max possible 55%, target O (80%) impossible
        ev_low = evaluate_course_marks_and_performance(
            course_name="DSA",
            credits=4,
            assessment_type="Theory",
            marks=[
                {"component": "CIA 1", "max_marks": 20.0, "scored_marks": 0.0, "status": "confirmed"},
                {"component": "CIA 2 (Mid-sem)", "max_marks": 50.0, "scored_marks": 10.0, "status": "confirmed"},
                {"component": "CIA 3", "max_marks": 20.0, "scored_marks": 0.0, "status": "confirmed"},
            ],
            attendance_pct=70.0,  # 0/5
            grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
        )
        res_imp = solve_target_grade_requirements(ev_low, target_pct=80.0, target_grade="O")
        self.assertFalse(res_imp["achievable"])
        self.assertAlmostEqual(res_imp["max_possible_final_pct"], 55.0, places=2)
        self.assertIsNone(res_imp["required_endsem_marks"])

    def test_13_official_christ_mca_grading_scale_and_validation(self):
        ok_4, _ = validate_grade_table(CHRIST_MCA_GRADE_SCALE_4PT, scale=4.0)
        ok_10, _ = validate_grade_table(CHRIST_MCA_GRADE_SCALE_10PT, scale=10.0)
        self.assertTrue(ok_4)
        self.assertTrue(ok_10)

        # Detect scale mismatch: 4.5 points on a 4.0 scale!
        bad_table = [{"min": 90.0, "max": 100.0, "grade": "O", "points": 4.5}]
        ok_bad, err_bad = validate_grade_table(bad_table, scale=4.0)
        self.assertFalse(ok_bad)
        self.assertIn("exceed", err_bad)

        # Boundaries: >=80 O (4.0), 70-79.99 A+ (3.6), 60-69.99 A (3.2), 55-59.99 B+ (2.8),
        # 50-54.99 B (2.4), 45-49.99 C (2.0), 40-44.99 P (1.6), <40 F (0.0)
        self.assertEqual(get_grade_details(80.0, CHRIST_MCA_GRADE_SCALE_4PT)["grade"], "O")
        self.assertEqual(get_grade_details(79.99, CHRIST_MCA_GRADE_SCALE_4PT)["points"], 3.6)
        self.assertEqual(get_grade_details(50.0, CHRIST_MCA_GRADE_SCALE_4PT)["grade"], "B")
        self.assertEqual(get_grade_details(47.5, CHRIST_MCA_GRADE_SCALE_4PT)["grade"], "C")
        self.assertEqual(get_grade_details(47.5, CHRIST_MCA_GRADE_SCALE_4PT)["points"], 2.0)
        self.assertEqual(get_grade_details(40.0, CHRIST_MCA_GRADE_SCALE_4PT)["grade"], "P")
        self.assertEqual(get_grade_details(40.0, CHRIST_MCA_GRADE_SCALE_4PT)["points"], 1.6)
        self.assertEqual(get_grade_details(39.99, CHRIST_MCA_GRADE_SCALE_4PT)["grade"], "F")
        self.assertEqual(get_grade_details(39.99, CHRIST_MCA_GRADE_SCALE_4PT)["points"], 0.0)
        self.assertEqual(get_result_classification(75.0), "First Class with Distinction")
        self.assertEqual(get_result_classification(74.99), "First Class")
        self.assertEqual(get_result_classification(55.0), "Second Class")
        self.assertEqual(get_result_classification(42.0), "Pass Class")
        self.assertEqual(get_result_classification(39.0), "Fail")

    def test_14_credit_weighted_17_credit_sgpa_across_7_subjects(self):
        # CPCG 1, DSA 4, OS 3, Python 4, Research Methodology 1, SE 2, Statistics 2 (Total = 17)
        specs = [
            ("CPCG", 1, 85.0),                  # O = 4.0 -> 4.0
            ("DSA", 4, 82.0),                   # O = 4.0 -> 16.0
            ("OS", 3, 52.0),                    # B = 2.4 -> 7.2
            ("Python", 4, 74.0),                # A+ = 3.6 -> 14.4
            ("Research Methodology", 1, 56.0),  # B+ = 2.8 -> 2.8
            ("Software Engineering", 2, 65.0),  # A = 3.2 -> 6.4
            ("Statistics", 2, 35.0),            # F = 0.0 -> 0.0
        ]
        evals = []
        for name, cr, pct in specs:
            evals.append(
                evaluate_course_marks_and_performance(
                    course_name=name,
                    credits=cr,
                    assessment_type="Theory",
                    marks=[{"component": "End-sem Examination", "max_marks": 100.0, "scored_marks": pct, "status": "confirmed"}],
                    grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
                )
            )
        summary = calculate_semester_summary(evals)
        self.assertEqual(summary["total_semester_credits"], 17.0)
        # Sum GP*Cr = 4.0 + 16.0 + 7.2 + 14.4 + 2.8 + 6.4 + 0.0 = 50.8; SGPA = 50.8 / 17 = 2.9882 -> 2.99
        self.assertAlmostEqual(summary["confirmed_sgpa"], round(50.8 / 17.0, 2), places=2)
        # Ensure it's NOT equal to naive average of points (4+4+2.4+3.6+2.8+3.2+0)/7 = 2.86
        self.assertNotAlmostEqual(summary["confirmed_sgpa"], 2.86, places=2)

    def test_15_multi_semester_cumulative_cgpa_unequal_credits(self):
        db = _make_memory_session()
        # Semester 1: 20 credits all at 4.0 (O) -> 80 quality points
        create_semester_record(db, 1, "Sem 1 Core A", 10.0, "O", 4.0)
        create_semester_record(db, 1, "Sem 1 Core B", 10.0, "O", 4.0)
        # Current Semester: 5 credits total -> one course at 2.4 (B) = 12 quality points
        curr_evals = [
            evaluate_course_marks_and_performance(
                course_name="Curr",
                credits=5,
                assessment_type="Theory",
                marks=[{"component": "End-sem Examination", "max_marks": 100.0, "scored_marks": 52.0, "status": "confirmed"}],
                grade_table=CHRIST_MCA_GRADE_SCALE_4PT,
            )
        ]
        records = get_semester_records(db)
        summary = calculate_semester_summary(curr_evals, previous_semester_records=records)
        # True credit-weighted CGPA = (80 + 12) / (20 + 5) = 92 / 25 = 3.68 (NOT simple average (4.0 + 2.4)/2 = 3.20)
        self.assertEqual(summary["previous_credits"], 20.0)
        self.assertAlmostEqual(summary["overall_cgpa"], 3.68, places=2)


if __name__ == "__main__":
    unittest.main()

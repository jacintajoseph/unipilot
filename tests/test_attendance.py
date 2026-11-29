import unittest
from core.attendance import (
    calculate_attendance_percentage,
    calculate_max_miss,
    calculate_safe_miss_now,
    calculate_must_attend,
    calculate_must_attend_now,
    calculate_projected_percentage,
    get_attendance_status
)

class TestAttendanceFormulas(unittest.TestCase):

    def test_percentage_normal(self):
        self.assertEqual(calculate_attendance_percentage(36, 40), 90.0)
        self.assertEqual(calculate_attendance_percentage(34, 40), 85.0)

    def test_percentage_held_zero(self):
        # Edge case: held = 0
        self.assertEqual(calculate_attendance_percentage(0, 0), 100.0)

    def test_max_miss_safe(self):
        # 40 attended out of 40 held, 60 total expected. Cutoff = 85%.
        # remaining = 20. Target needed = 0.85 * 60 = 51.
        # max_miss = floor(40 + 20 - 51) = floor(9) = 9.
        self.assertEqual(calculate_max_miss(40, 40, 60, 85.0), 9)

    def test_max_miss_below_cutoff(self):
        # 30 attended out of 40 held, 50 total expected. Cutoff = 85%.
        # remaining = 10. Target needed = 0.85 * 50 = 42.5.
        # raw_miss = floor(30 + 10 - 42.5) = floor(-2.5) = -3 -> clamped to 0.
        self.assertEqual(calculate_max_miss(30, 40, 50, 85.0), 0)

    def test_max_miss_edge_remaining_zero(self):
        # held = total_expected
        self.assertEqual(calculate_max_miss(45, 50, 50, 85.0), 0)

    def test_must_attend_already_safe(self):
        # 36/40 = 90% >= 85% -> returns 0
        self.assertEqual(calculate_must_attend(36, 40, 60, 85.0), 0)

    def test_must_attend_achievable_recovery(self):
        # 30 attended out of 40 held (75% < 85%). total expected = 60.
        # Target needed = 0.85 * 60 = 51. Attended = 30 -> needed = 21.
        # remaining = 20. But needed 21 > 20 remaining! -> None (not possible)
        self.assertIsNone(calculate_must_attend(30, 40, 60, 85.0))

        # 32 attended out of 40 held (80% < 85%). total expected = 60.
        # Target needed = 51. Attended = 32 -> needed = 19 <= 20 remaining -> 19
        self.assertEqual(calculate_must_attend(32, 40, 60, 85.0), 19)

    def test_projected_miss_simulator(self):
        # 34 attended out of 40 held = 85%. Miss 2 more -> 34 / 42 = 80.95%
        self.assertEqual(calculate_projected_percentage(34, 40, 2), 80.95)

    def test_status_badges(self):
        status, color = get_attendance_status(88.0, 85.0)
        self.assertEqual(status, "Safe")
        status, color = get_attendance_status(82.0, 85.0)
        self.assertEqual(status, "Warning")
        status, color = get_attendance_status(74.0, 85.0)
        self.assertEqual(status, "Danger")

    def test_below_cutoff_cannot_miss_now(self):
        # 43/60 = 71.67% < 75% cutoff (75 expected): right now can still miss must be 0
        self.assertEqual(calculate_max_miss(43, 60, 75, 75.0), 0)
        self.assertEqual(calculate_must_attend(43, 60, 75, 75.0), 14)

    def test_float_precision_max_miss(self):
        # (14 / 100.0) * 50 is 7.000000000000001 in IEEE 754 float -> must give exact 43
        self.assertEqual(calculate_max_miss(7, 7, 50, 14.0), 43)

    def test_safe_miss_and_must_attend_without_expected(self):
        # 18/18 at 75% cutoff -> can miss 6 consecutively right now (18/24 = 75%)
        self.assertEqual(calculate_safe_miss_now(18, 18, 75.0), 6)
        self.assertEqual(calculate_must_attend_now(18, 18, 75.0), 0)
        # 14/20 (70%) at 75% cutoff -> need (75*20 - 100*14)/(100-75) = 100/25 = 4 consecutive classes
        self.assertEqual(calculate_safe_miss_now(14, 20, 75.0), 0)
        self.assertEqual(calculate_must_attend_now(14, 20, 75.0), 4)

    def test_attendance_activity_crud(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from database.models import Base
        from database.repositories import (
            create_attendance_activity, get_attendance_activities,
            update_attendance_activity, delete_attendance_activity
        )
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            act = create_attendance_activity(
                db, name="NSS", category="Extracurricular",
                attended_classes=18, held_classes=20, cutoff_pct=75.0, include_in_overall=True
            )
            self.assertEqual(act.name, "NSS")
            self.assertEqual(len(get_attendance_activities(db)), 1)
            update_attendance_activity(db, act.id, attended_classes=19, held_classes=21)
            self.assertEqual(get_attendance_activities(db)[0].attended_classes, 19)
            self.assertTrue(delete_attendance_activity(db, act.id))
            self.assertEqual(len(get_attendance_activities(db)), 0)
        finally:
            db.close()


class TestAttendanceIntelligenceSystem(unittest.TestCase):
    """Covers all 17 required scenarios for the unified Attendance Engine."""

    def test_01_current_aggregate_above_85(self):
        from core.attendance import evaluate_attendance_system
        res = evaluate_attendance_system([
            {"name": "Python", "attended": 46, "conducted": 50, "expected_total": 60, "cutoff_pct": 75.0},
            {"name": "DSA", "attended": 44, "conducted": 50, "expected_total": 60, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertEqual(res["overall_pct"], 90.0)
        self.assertTrue(res["overall_meeting_cutoff"])
        self.assertEqual(res["hours_required_for_aggregate"], 0)
        self.assertEqual(res["agg_recovery_status"], "Already meeting target")
        self.assertGreater(res["overall_safe_hours"], 0)

    def test_02_current_aggregate_below_85_and_card_b_formula(self):
        from core.attendance import evaluate_attendance_system
        # A=218, C=261, T=0.85 -> ceil((221.85-218)/0.15) = ceil(25.67) = 26
        res = evaluate_attendance_system([
            {"name": "Python", "attended": 110, "conducted": 130, "expected_total": 160, "cutoff_pct": 75.0},
            {"name": "DSA", "attended": 108, "conducted": 131, "expected_total": 160, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertAlmostEqual(res["overall_pct"], 83.52, places=2)
        self.assertFalse(res["overall_meeting_cutoff"])
        self.assertEqual(res["hours_required_for_aggregate"], 26)
        self.assertTrue(res["agg_recovery_possible"])
        self.assertEqual(res["overall_safe_hours"], 0.0)
        self.assertFalse(res["can_afford_absence_now"])

    def test_03_individual_subject_below_75(self):
        from core.attendance import evaluate_attendance_system
        # Aggregate is >= 85% overall, but DSA is 43/60 (71.67%) < 75% with 15 remaining (needs 14 of 15)
        res = evaluate_attendance_system([
            {"name": "Python", "attended": 98, "conducted": 100, "expected_total": 110, "cutoff_pct": 75.0},
            {"name": "DSA", "attended": 43, "conducted": 60, "expected_total": 75, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertTrue(res["overall_meeting_cutoff"])
        dsa = next(s for s in res["subjects"] if s["name"] == "DSA")
        self.assertFalse(dsa["meeting_cutoff"])
        self.assertEqual(dsa["status"], "Recovery required")
        self.assertEqual(dsa["must_attend_remaining"], 14)
        self.assertEqual(dsa["actual_safe_absences"], 0.0)
        self.assertIn("14", dsa["recovery_message"])

    def test_04_subject_above_75_but_aggregate_below_85(self):
        from core.attendance import evaluate_attendance_system
        # Both subjects >= 75% (80% each), but overall is 80% < 85%!
        res = evaluate_attendance_system([
            {"name": "OS", "attended": 40, "conducted": 50, "expected_total": 70, "cutoff_pct": 75.0},
            {"name": "SE", "attended": 40, "conducted": 50, "expected_total": 70, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertFalse(res["overall_meeting_cutoff"])
        self.assertEqual(res["overall_safe_hours"], 0.0)
        for s in res["subjects"]:
            self.assertTrue(s["meeting_cutoff"])
            self.assertEqual(s["actual_safe_absences"], 0.0)
            self.assertGreater(s["indiv_max_absences"], 0)

    def test_05_both_requirements_satisfied(self):
        from core.attendance import evaluate_attendance_system
        res = evaluate_attendance_system([
            {"name": "OS", "attended": 36, "conducted": 40, "expected_total": 50, "cutoff_pct": 75.0},
            {"name": "SE", "attended": 36, "conducted": 40, "expected_total": 50, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertTrue(res["overall_meeting_cutoff"])
        self.assertTrue(res["can_afford_absence_now"])
        for s in res["subjects"]:
            self.assertTrue(s["meeting_cutoff"])
            self.assertEqual(s["status"], "Safe")

    def test_06_recovery_possible(self):
        from core.attendance import evaluate_attendance_system
        # 32/40=80%, exp=60 => need 0.85*60=51 => 19 more of 20 remaining -> possible
        res = evaluate_attendance_system([
            {"name": "DSA", "attended": 32, "conducted": 40, "expected_total": 60, "cutoff_pct": 85.0},
        ], overall_cutoff_pct=85.0)
        self.assertTrue(res["agg_recovery_possible"])
        self.assertEqual(res["hours_required_for_aggregate"], 14)  # ceil((0.85*40-32)/0.15)=ceil(2/0.15)=14
        # Verify exact projection: (32+14)/(40+14) = 46/54 = 85.19%
        self.assertGreaterEqual(res["projected_after_recovery_pct"], 85.0)
        dsa = res["subjects"][0]
        self.assertEqual(dsa["must_attend_remaining"], 19)
        self.assertTrue(dsa["recovery_possible"])

    def test_07_recovery_impossible(self):
        from core.attendance import evaluate_attendance_system
        # 30/40=75%, exp=50 => only 10 remaining, max final = 40/50 = 80% < 85%
        res = evaluate_attendance_system([
            {"name": "DSA", "attended": 30, "conducted": 40, "expected_total": 50, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertFalse(res["agg_recovery_possible"])
        self.assertEqual(res["agg_recovery_status"], "Recovery impossible with remaining timetable")

        # Individual impossibility: 25/40 (62.5%), exp=50 (only 10 left -> max 35/50=70% < 75%)
        res2 = evaluate_attendance_system([
            {"name": "DSA", "attended": 25, "conducted": 40, "expected_total": 50, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertFalse(res2["subjects"][0]["recovery_possible"])
        self.assertEqual(res2["subjects"][0]["status"], "Below cutoff")

    def test_08_zero_safe_absences(self):
        from core.attendance import evaluate_attendance_system
        # Exact 85% at semester end already if remaining=10 and attending all:
        # A=41, C=50, R=10 => (41+10)/60 = 51/60 = 85.00% -> 0 safe buffer
        res = evaluate_attendance_system([
            {"name": "OS", "attended": 43, "conducted": 50, "expected_total": 60, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertTrue(res["overall_meeting_cutoff"])  # 43/50 = 86% >= 85%
        # Wait: (43+10)/60 = 53/60 = 88.33% -> 2 safe! Let's make 42.5? Use 34/40=85%, exp=40 -> 0 remaining -> 0 safe
        res0 = evaluate_attendance_system([
            {"name": "OS", "attended": 34, "conducted": 40, "expected_total": 40, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertTrue(res0["overall_meeting_cutoff"])
        self.assertEqual(res0["overall_safe_hours"], 0.0)
        self.assertFalse(res0["can_afford_absence_now"])

    def test_09_shared_aggregate_buffer_consumed_by_one_subject(self):
        from core.attendance import evaluate_attendance_system
        # Both 40/40 (100%), exp=60 (R=20 each). Total end = 120.
        # Individual cutoff 75%: each can miss 15 alone -> naive sum = 30.
        # Overall aggregate cutoff 90%: total must attend >= 108/120 -> shared aggregate budget = 12!
        res = evaluate_attendance_system([
            {"name": "Math", "attended": 40, "conducted": 40, "expected_total": 60, "cutoff_pct": 75.0},
            {"name": "Physics", "attended": 40, "conducted": 40, "expected_total": 60, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=90.0)
        self.assertEqual(res["overall_safe_hours"], 12.0)  # NOT 30, NOT 24!
        for s in res["subjects"]:
            self.assertEqual(s["indiv_max_absences"], 15.0)
            self.assertEqual(s["actual_safe_absences"], 12.0)  # Constrained by shared aggregate 12!

    def test_10_multiple_absences_across_subjects_simulator(self):
        from core.attendance import evaluate_attendance_system, simulate_attendance_scenario
        res = evaluate_attendance_system([
            {"key": "a", "name": "Math", "attended": 40, "conducted": 40, "expected_total": 60, "cutoff_pct": 75.0},
            {"key": "b", "name": "Physics", "attended": 40, "conducted": 40, "expected_total": 60, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=90.0)
        # Missing 6 in Math and 6 in Physics = 12 total -> SAFE with 0 remaining shared budget
        safe_sim = simulate_attendance_scenario(res, {"a": 6, "b": 6})
        self.assertEqual(safe_sim["overall_result"], "SAFE")
        self.assertEqual(safe_sim["projected_aggregate_pct"], 90.0)
        self.assertEqual(safe_sim["remaining_shared_budget"], 0.0)

        # Missing 7 in Math and 6 in Physics = 13 total -> NOT SAFE (drops aggregate below 90%)
        bad_sim = simulate_attendance_scenario(res, {"a": 7, "b": 6})
        self.assertEqual(bad_sim["overall_result"], "NOT SAFE")
        self.assertFalse(bad_sim["aggregate_cutoff_met"])

    def test_11_different_class_durations_indivisible_sessions(self):
        from core.attendance import evaluate_attendance_system, simulate_attendance_scenario
        # Remaining sessions are indivisible: Math has two 2.0h labs ([2.0, 2.0] = 4h),
        # Bio has [1.5, 1.5] = 3h.
        # Math: A=20, C=20, R=4 => end denom=24; 75% of 24 = 18 => max 6h, only subset <=4h -> {0, 2, 4}.
        # Bio: A=15, C=15, R=3 => end denom=18; 75% of 18 = 13.5 => max 4.5h -> {0, 1.5, 3}.
        # Overall agg = 88%: end total denom = 42, A+R = 42. 0.88 * 42 = 36.96 => max miss <= 5.04h.
        # Optimal subset sum across {0,2,4} + {0,1.5,3} <= 5.04 is 2.0 + 3.0 = 5.0 (4+1.5=5.5 exceeds 5.04)!
        res = evaluate_attendance_system([
            {"key": "m", "name": "Math Lab", "attended": 20, "conducted": 20, "remaining_sessions": [2.0, 2.0], "cutoff_pct": 75.0},
            {"key": "b", "name": "Bio Sem", "attended": 15, "conducted": 15, "remaining_sessions": [1.5, 1.5], "cutoff_pct": 75.0},
        ], overall_cutoff_pct=88.0, unit="hours")
        self.assertEqual(res["overall_safe_hours"], 5.0)
        m_sub = next(s for s in res["subjects"] if s["key"] == "m")
        self.assertEqual(m_sub["actual_safe_absences"], 4.0)  # indivisible 2h+2h <= 5.04h

        # Cannot propose 1.0h absence when labs are 2h blocks, wait - validator checks <= remaining
        sim_exact = simulate_attendance_scenario(res, {"m": 2.0, "b": 3.0})
        self.assertTrue(sim_exact["is_safe"])
        self.assertEqual(sim_exact["remaining_shared_budget"], 0.0)

    def test_12_exact_cutoff_boundary_no_float_drift(self):
        from core.attendance import evaluate_attendance_system, is_meeting_cutoff
        # 29/100 in float is 28.999999999999996; Decimal exact check must treat as >= 29%
        self.assertTrue(is_meeting_cutoff(29, 100, 29.0))
        res = evaluate_attendance_system([
            {"name": "Boundary", "attended": 51, "conducted": 60, "expected_total": 60, "cutoff_pct": 85.0},
        ], overall_cutoff_pct=85.0)
        self.assertEqual(res["overall_pct"], 85.0)
        self.assertTrue(res["overall_meeting_cutoff"])
        self.assertEqual(res["hours_required_for_aggregate"], 0)

    def test_13_missing_expected_timetable_data_never_assumes_zero(self):
        from core.attendance import evaluate_attendance_system
        res = evaluate_attendance_system([
            {"name": "CPCG", "attended": 18, "conducted": 18, "expected_total": None, "cutoff_pct": 75.0},
            {"name": "DSA", "attended": 40, "conducted": 50, "expected_total": 60, "cutoff_pct": 75.0},
        ], overall_cutoff_pct=85.0)
        self.assertTrue(res["has_incomplete_timetable"])
        self.assertIn("CPCG", res["incomplete_subjects"])
        self.assertIsNone(res["projected_final_attend_all_pct"])
        cpcg = next(s for s in res["subjects"] if s["name"] == "CPCG")
        self.assertIsNone(cpcg["remaining_units"])
        self.assertIsNone(cpcg["projected_attend_all_pct"])

    def test_14_cancelled_classes_excluded_in_db_and_engine(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from database.models import Base
        from database.repositories import create_course, create_attendance_session
        from core.attendance import analyze_database_attendance

        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            c = create_course(db, name="OS", attended_classes=0, held_classes=0, cutoff_pct=75.0)
            import datetime as _dt
            create_attendance_session(db, _dt.date(2026, 11, 20), duration_hours=1.0, status="attended", course_id=c.id)
            create_attendance_session(db, _dt.date(2026, 11, 21), duration_hours=1.0, status="attended", course_id=c.id)
            create_attendance_session(db, _dt.date(2026, 12, 1), duration_hours=1.0, status="scheduled", course_id=c.id)
            create_attendance_session(db, _dt.date(2026, 12, 2), duration_hours=2.0, status="cancelled", course_id=c.id)

            res = analyze_database_attendance(db)
            os_sub = res["subjects"][0]
            self.assertEqual(os_sub["attended"], 2.0)
            self.assertEqual(os_sub["conducted"], 2.0)
            self.assertEqual(os_sub["remaining_units"], 1.0)  # 2h cancelled class excluded!
            self.assertEqual(os_sub["cancelled_units"], 2.0)
        finally:
            db.close()

    def test_15_no_remaining_classes(self):
        from core.attendance import evaluate_attendance_system
        # Conducted == expected (remaining=0), below cutoff -> impossible
        res = evaluate_attendance_system([
            {"name": "DSA", "attended": 40, "conducted": 50, "expected_total": 50, "cutoff_pct": 85.0},
        ], overall_cutoff_pct=85.0)
        self.assertEqual(res["known_remaining"], 0.0)
        self.assertFalse(res["agg_recovery_possible"])
        self.assertEqual(res["overall_safe_hours"], 0.0)
        self.assertEqual(res["projected_final_attend_all_pct"], 80.0)

    def test_16_changes_to_cutoff_settings_and_shared_lectures(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from database.models import Base
        from database.repositories import create_course, create_attendance_session, update_settings
        from core.attendance import analyze_database_attendance
        import datetime as _dt

        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            c1 = create_course(db, name="A", attended_classes=0, held_classes=0, cutoff_pct=None)
            c2 = create_course(db, name="B", attended_classes=0, held_classes=0, cutoff_pct=None)
            # Shared 2h attended lecture counted once in aggregate (2/2, not 4/4!)
            create_attendance_session(db, _dt.date(2026, 11, 20), 2.0, "attended", course_id=c1.id, shared_group_id="SHARED1")
            create_attendance_session(db, _dt.date(2026, 11, 20), 2.0, "attended", course_id=c2.id, shared_group_id="SHARED1")
            create_attendance_session(db, _dt.date(2026, 11, 21), 2.0, "missed", course_id=c1.id)
            create_attendance_session(db, _dt.date(2026, 12, 1), 2.0, "scheduled", course_id=c1.id)
            create_attendance_session(db, _dt.date(2026, 12, 1), 2.0, "scheduled", course_id=c2.id)

            res1 = analyze_database_attendance(db)
            # Without double-count: A has 2/4, B has 2/2; unique physical conducted = 2(shared) + 2(missed c1) = 4, attended = 2 => 50%!
            self.assertEqual(res1["total_attended"], 2.0)
            self.assertEqual(res1["total_conducted"], 4.0)
            self.assertEqual(res1["subjects"][0]["cutoff_pct"], 75.0)  # Uses default subject cutoff 75!

            update_settings(db, overall_attendance_cutoff=80.0, default_subject_attendance_cutoff=70.0)
            res2 = analyze_database_attendance(db)
            self.assertEqual(res2["overall_cutoff_pct"], 80.0)
            self.assertEqual(res2["subjects"][0]["cutoff_pct"], 70.0)
        finally:
            db.close()

    def test_17_simulator_matches_dashboard_calculations(self):
        from core.attendance import evaluate_attendance_system, simulate_attendance_scenario
        subjects = [
            {"key": "py", "name": "Python", "attended": 49, "conducted": 58, "expected_total": 75, "cutoff_pct": 75.0},
            {"key": "st", "name": "Statistics", "attended": 17, "conducted": 20, "expected_total": 30, "cutoff_pct": 75.0},
            {"key": "os", "name": "OS", "attended": 38, "conducted": 41, "expected_total": 45, "cutoff_pct": 75.0},
        ]
        dash = evaluate_attendance_system(subjects, overall_cutoff_pct=85.0, unit="hours")
        # Attend all remaining (0 misses)
        sim_all = simulate_attendance_scenario(dash, {"py": 0, "st": 0, "os": 0})
        self.assertEqual(sim_all["projected_aggregate_pct"], dash["projected_final_attend_all_pct"])

        # Missing exact optimal witness allocation across subjects matches Card D miss-safe projection!
        witness = {s["key"]: s["optimal_witness_miss"] for s in dash["subjects"]}
        sim_max_safe = simulate_attendance_scenario(dash, witness)
        self.assertEqual(sim_max_safe["total_missed"], dash["overall_safe_hours"])
        self.assertEqual(sim_max_safe["projected_aggregate_pct"], dash["projected_final_miss_safe_pct"])
        self.assertTrue(sim_max_safe["is_safe"])
        self.assertEqual(sim_max_safe["remaining_shared_budget"], 0.0)


if __name__ == "__main__":
    unittest.main()

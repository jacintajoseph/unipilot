import datetime
import json
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, Course, FixedCommitment, RescheduleLog, Setting, Task
from database.repositories import (
    commit_schedule_proposal,
    create_course,
    create_fixed_commitment,
    create_task,
    get_settings,
    get_tasks,
    undo_last_reschedule,
)
from core.scheduling_engine import AdaptiveScheduler
from core.ai_service import AIService
from core.planner_controller import process_image_command, process_planner_command, resolve_and_validate_date


def make_in_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def _to_min(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


class TestAdaptiveScheduler(unittest.TestCase):
    def setUp(self):
        self.db = make_in_memory_db()
        self.today = datetime.date(2026, 11, 29)
        self.settings = Setting(
            weekday_study_hours=4.0,
            weekend_study_hours=4.0,
            preferred_start_hour=9,
            preferred_end_hour=21,
            break_minutes=15,
            revision_reserve_days=2,
            overall_attendance_cutoff=85.0,
        )
        self.db.add(self.settings)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _create_course_with_syllabus(self, name: str, credits: int, exam_date: datetime.date, topics: list):
        c = create_course(self.db, name=name, credits=credits, exam_date=exam_date)
        c.syllabus_topics_json = json.dumps(topics)
        self.db.commit()
        self.db.refresh(c)
        return c

    def _add_sample_courses(self):
        dsa = self._create_course_with_syllabus(
            name="DSA",
            credits=4,
            exam_date=datetime.date(2026, 12, 12),
            topics=[
                {"unit": "Unit 1", "topic": "Arrays and Linked Lists", "estimated_hours": 1.5, "difficulty": "easy", "importance": "high", "completed": False},
                {"unit": "Unit 2", "topic": "Dynamic Programming", "estimated_hours": 3.5, "difficulty": "hard", "importance": "high", "completed": False},
                {"unit": "Unit 3", "topic": "Completed Stacks Topic", "estimated_hours": 1.5, "difficulty": "easy", "importance": "medium", "completed": True},
            ],
        )
        py = self._create_course_with_syllabus(
            name="Python Programming",
            credits=4,
            exam_date=datetime.date(2026, 12, 15),
            topics=[
                {"unit": "Unit 1", "topic": "Decorators and Generators", "estimated_hours": 2.0, "difficulty": "medium", "importance": "high", "completed": False},
                {"unit": "Unit 2", "topic": "AsyncIO Concurrency", "estimated_hours": 2.0, "difficulty": "hard", "importance": "medium", "completed": False},
            ],
        )
        cpcg = self._create_course_with_syllabus(
            name="CPCG",
            credits=3,
            exam_date=datetime.date(2026, 12, 18),
            topics=[
                {"unit": "Unit 1", "topic": "Bresenham Line Algorithm", "estimated_hours": 2.0, "difficulty": "medium", "importance": "medium", "completed": False},
            ],
        )
        return dsa, py, cpcg

    def test_01_normal_schedule_generation_and_topic_splitting(self):
        self._add_sample_courses()
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=4.0,
        )
        self.assertTrue(proposal["feasible"])
        self.assertEqual(proposal["shortfall_hours"], 0.0)
        titles = [s["title"] for s in proposal["proposed_new"]]
        # 3.5h Dynamic Programming must be split into Part 1/2
        self.assertTrue(any("Dynamic Programming (Part 1/2)" in t for t in titles))
        self.assertTrue(any("Dynamic Programming (Part 2/2)" in t for t in titles))
        # Completed topic must NOT be scheduled as new study
        self.assertFalse(any("Completed Stacks Topic" in t for t in titles))
        # Every session must have valid priority_score (0-100) and start/end times
        for s in proposal["proposed_new"]:
            self.assertGreaterEqual(s["priority_score"], 0.0)
            self.assertLessEqual(s["priority_score"], 100.0)
            self.assertLessEqual(s["duration_hours"], 2.0)
            self.assertRegex(s["start_time"], r"^\d{2}:\d{2}$")
            self.assertRegex(s["end_time"], r"^\d{2}:\d{2}$")

    def test_02_excluded_subjects_never_scheduled(self):
        self._add_sample_courses()
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=4.0,
            excluded_courses=["CPCG"],
        )
        courses_scheduled = {s["course_name"] for s in proposal["proposed_new"]}
        self.assertNotIn("CPCG", courses_scheduled)
        self.assertIn("DSA", courses_scheduled)
        self.assertIn("Python Programming", courses_scheduled)

    def test_03_daily_study_limits_and_days_off(self):
        self._add_sample_courses()
        self.settings.days_off_json = json.dumps(["2026-11-30"])
        self.db.commit()

        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=2.0,
        )
        by_day = {}
        for s in proposal["proposed_new"]:
            by_day[s["date"]] = by_day.get(s["date"], 0.0) + s["duration_hours"]
        self.assertNotIn("2026-11-30", by_day)
        for day, total_h in by_day.items():
            self.assertLessEqual(total_h, 2.01, f"Exceeded 2.0h limit on {day}: {total_h}")

    def test_04_fixed_commitments_never_overlapped(self):
        dsa, _, _ = self._add_sample_courses()
        # Morning block 09:00-13:00 fixed class on 2026-11-29
        create_fixed_commitment(
            self.db,
            title="Morning Lecture & Lab",
            commitment_type="class",
            course_id=dsa.id,
            date=self.today,
            start_time="09:00",
            end_time="13:00",
        )
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=4.0,
            included_courses=["DSA"],
        )
        today_sessions = [s for s in proposal["proposed_new"] if s["date"] == self.today.isoformat()]
        for s in today_sessions:
            s_m = _to_min(s["start_time"])
            e_m = _to_min(s["end_time"])
            # Must not overlap [09:00, 13:00) + break (780+15=795)
            self.assertTrue(e_m <= 9 * 60 or s_m >= 13 * 60, f"Overlapped fixed commitment: {s}")

    def test_05_exam_deadlines_hard_boundary(self):
        dsa, _, _ = self._add_sample_courses()
        dsa.exam_date = datetime.date(2026, 12, 2)
        self.db.commit()

        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 10),
            daily_hours=3.0,
            included_courses=["DSA"],
        )
        for s in proposal["proposed_new"]:
            self.assertLess(datetime.date.fromisoformat(s["date"]), dsa.exam_date)

    def test_06_insufficient_available_time_reports_shortfall(self):
        dsa = self._create_course_with_syllabus(
            name="Heavy Course",
            credits=4,
            exam_date=datetime.date(2026, 12, 1),
            topics=[
                {"unit": "U1", "topic": f"Topic {i}", "estimated_hours": 2.0, "difficulty": "hard", "completed": False}
                for i in range(6)
            ],
        )
        # Only 2 days (Nov 29 & Nov 30) * 2h/day = 4h capacity for 12h syllabus -> 8h shortfall
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 5),
            daily_hours=2.0,
            included_courses=[dsa.name],
        )
        self.assertFalse(proposal["feasible"])
        self.assertGreater(proposal["shortfall_hours"], 0.0)
        self.assertGreater(len(proposal["unscheduled_work"]), 0)
        self.assertTrue(any("shortfall" in c.lower() for c in proposal["conflicts"]))

    def test_07_no_overlapping_sessions_and_breaks_enforced(self):
        self._add_sample_courses()
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=4.0,
        )
        by_day = {}
        for s in proposal["proposed_new"]:
            by_day.setdefault(s["date"], []).append((_to_min(s["start_time"]), _to_min(s["end_time"])))
        for day, intervals in by_day.items():
            intervals.sort()
            for i in range(len(intervals) - 1):
                end_prev = intervals[i][1]
                start_next = intervals[i + 1][0]
                self.assertGreaterEqual(
                    start_next - end_prev,
                    15,
                    f"Missing 15-min break or overlapping session on {day}: {intervals[i]} vs {intervals[i + 1]}",
                )

    def test_08_missed_session_rescheduling_preserves_remaining_work(self):
        dsa, _, _ = self._add_sample_courses()
        t = create_task(
            self.db,
            title="DSA: Dynamic Programming",
            date=self.today,
            course_id=dsa.id,
            duration_hours=2.0,
            start_time="09:00",
            end_time="11:00",
            completed_minutes=30,
        )
        proposal = AdaptiveScheduler.propose_reschedule_missed_session(
            self.db,
            course_name="DSA",
            source_date=self.today,
            start_date=self.today,
        )
        self.assertEqual(len(proposal["proposed_moves"]), 1)
        mv = proposal["proposed_moves"][0]
        self.assertEqual(mv["task_id"], t.id)
        # Remaining duration = 120 - 30 = 90m = 1.5h
        self.assertAlmostEqual(mv["new_duration_hours"], 1.5, places=2)
        self.assertGreaterEqual(datetime.date.fromisoformat(mv["new_date"]), self.today + datetime.timedelta(days=1))

    def test_09_partial_completion_logs_minutes_without_losing_remaining(self):
        dsa, _, _ = self._add_sample_courses()
        t = create_task(
            self.db,
            title="DSA – Arrays and Linked Lists",
            date=self.today,
            course_id=dsa.id,
            duration_hours=2.0,
            start_time="09:00",
            end_time="11:00",
            topic_ref="Arrays and Linked Lists",
        )
        # Complete 1 hour (60 min) of 2h session
        p1 = AdaptiveScheduler.propose_update_session_progress(self.db, completed_minutes=60, course_name="DSA")
        ok, _, err = commit_schedule_proposal(self.db, p1)
        self.assertTrue(ok, err)
        self.db.refresh(t)
        self.assertEqual(t.completed_minutes, 60)
        self.assertEqual(t.status, "todo")
        self.assertAlmostEqual(t.duration_hours, 1.0, places=2)

        # Complete remaining 60 min -> marks task + topic done
        p2 = AdaptiveScheduler.propose_update_session_progress(self.db, completed_minutes=60, course_name="DSA")
        ok2, _, err2 = commit_schedule_proposal(self.db, p2)
        self.assertTrue(ok2, err2)
        self.db.refresh(t)
        self.assertEqual(t.status, "done")
        self.db.refresh(dsa)
        topics = json.loads(dsa.syllabus_topics_json)
        arr = next(x for x in topics if x["topic"] == "Arrays and Linked Lists")
        self.assertTrue(arr.get("completed"))

    def test_10_completed_topics_skipped_for_new_study_and_used_in_revision(self):
        dsa, _, _ = self._add_sample_courses()
        # Only "Completed Stacks Topic" is completed; in revision mode it SHOULD be scheduled with is_revision=True
        rev_prop = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=3.0,
            included_courses=["DSA"],
            is_revision_mode=True,
        )
        rev_titles = [s["title"] for s in rev_prop["proposed_new"]]
        self.assertTrue(any("Completed Stacks Topic" in t and s["is_revision"] for s, t in zip(rev_prop["proposed_new"], rev_titles)))

    def test_11_duplicate_prevention_on_proposal_and_commit(self):
        dsa, _, _ = self._add_sample_courses()
        create_task(
            self.db,
            title="DSA – Arrays and Linked Lists",
            date=self.today,
            course_id=dsa.id,
            duration_hours=1.5,
            start_time="09:00",
            end_time="10:30",
            topic_ref="Arrays and Linked Lists",
        )
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=3.0,
            included_courses=["DSA"],
        )
        # Should skip "Arrays and Linked Lists" since an active todo session already exists
        self.assertFalse(any(s.get("topic_ref") == "Arrays and Linked Lists" for s in proposal["proposed_new"]))

        # Double commit same proposal -> duplicate guard avoids creating duplicate tasks
        ok1, _, _ = commit_schedule_proposal(self.db, proposal)
        self.assertTrue(ok1)
        count_after_1 = len(get_tasks(self.db))
        ok2, _, _ = commit_schedule_proposal(self.db, proposal)
        self.assertTrue(ok2)
        count_after_2 = len(get_tasks(self.db))
        self.assertEqual(count_after_1, count_after_2)

    def test_12_calendar_move_validation_rejects_fixed_and_post_exam_dates(self):
        dsa, _, _ = self._add_sample_courses()
        fixed_t = create_task(
            self.db, title="Fixed Lab", date=self.today, course_id=dsa.id, duration_hours=1.0, is_fixed=True
        )
        ok_fixed, msg_fixed = AdaptiveScheduler.validate_and_apply_calendar_move(
            self.db, fixed_t.id, self.today + datetime.timedelta(days=1)
        )
        self.assertFalse(ok_fixed)
        self.assertIn("fixed", msg_fixed.lower())

        flex_t = create_task(
            self.db, title="Flexible Session", date=self.today, course_id=dsa.id, duration_hours=1.5, is_fixed=False
        )
        ok_exam, msg_exam = AdaptiveScheduler.validate_and_apply_calendar_move(
            self.db, flex_t.id, dsa.exam_date
        )
        self.assertFalse(ok_exam)
        self.assertIn("exam", msg_exam.lower())

        ok_valid, _ = AdaptiveScheduler.validate_and_apply_calendar_move(
            self.db, flex_t.id, self.today + datetime.timedelta(days=2)
        )
        self.assertTrue(ok_valid)

    def test_13_two_step_approval_and_rejection_without_premature_mutation(self):
        self._add_sample_courses()
        ai = AIService(api_key="")  # offline deterministic NLU
        context = {
            "today": self.today.isoformat(),
            "enrolled_courses": [{"name": "DSA"}, {"name": "Python Programming"}, {"name": "CPCG"}],
            "tasks": [],
            "settings": {},
        }
        reply, proposal, intent_dict = process_planner_command(
            db=self.db,
            ai_service=ai,
            history=[],
            user_message="Schedule four hours daily until December 8 except CPCG.",
            context=context,
            today=self.today,
        )
        self.assertEqual(intent_dict["intent"], "generate_study_plan")
        self.assertIsNotNone(proposal)
        self.assertGreater(len(proposal["proposed_new"]), 0)
        # Crucial guarantee: DB has ZERO tasks prior to approval!
        self.assertEqual(len(get_tasks(self.db)), 0)

        # Simulate Rejection: nothing committed
        # Simulate Approval: commit succeeds and saves tasks + RescheduleLog
        ok, msgs, err = commit_schedule_proposal(self.db, proposal)
        self.assertTrue(ok, err)
        self.assertGreater(len(msgs), 0)
        self.assertEqual(len(get_tasks(self.db)), len(proposal["proposed_new"]))
        self.assertEqual(self.db.query(RescheduleLog).count(), 1)

    def test_14_undo_reverts_last_committed_schedule_change(self):
        self._add_sample_courses()
        proposal = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=4.0,
        )
        ok, _, _ = commit_schedule_proposal(self.db, proposal)
        self.assertTrue(ok)
        self.assertGreater(len(get_tasks(self.db)), 0)

        undone = undo_last_reschedule(self.db)
        self.assertTrue(undone)
        self.assertEqual(len(get_tasks(self.db)), 0)

    def test_15_atomic_rollback_on_commit_error_and_missing_syllabus_no_fabrication(self):
        # 1. Missing syllabus course -> engine refuses to invent fake topics
        no_syl = create_course(self.db, name="Quantum Mechanics", credits=3, exam_date=datetime.date(2026, 12, 10))
        prop = AdaptiveScheduler.propose_study_plan(
            self.db,
            start_date=self.today,
            deadline_date=datetime.date(2026, 12, 8),
            daily_hours=3.0,
            included_courses=[no_syl.name],
        )
        self.assertEqual(len(prop["proposed_new"]), 0)
        self.assertTrue(any("Quantum Mechanics" in w for w in prop["missing_data_warnings"]))

        # 2. Atomic rollback: proposal contains a valid new session AND an invalid move task_id=999999
        bad_prop = {
            "intent": "atomic_test",
            "summary": "Atomic rollback test",
            "proposed_new": [
                {
                    "course_id": no_syl.id,
                    "title": "Should Rollback",
                    "date": self.today.isoformat(),
                    "duration_hours": 1.0,
                }
            ],
            "proposed_moves": [
                {"task_id": 999999, "new_date": self.today.isoformat()}
            ],
            "proposed_updates": [],
            "proposed_deletes": [],
        }
        ok, msgs, err = commit_schedule_proposal(self.db, bad_prop)
        self.assertFalse(ok)
        self.assertIn("rolled back", err.lower())
        # Neither the new task nor RescheduleLog should persist
        self.assertEqual(len(get_tasks(self.db)), 0)
        self.assertEqual(self.db.query(RescheduleLog).count(), 0)

    def test_16_nlu_commands_ambiguity_and_mocked_gemini_intent(self):
        self._add_sample_courses()
        ai = AIService(api_key="")
        context = {
            "today": self.today.isoformat(),
            "enrolled_courses": [{"name": "DSA"}, {"name": "Python Programming"}, {"name": "CPCG"}],
            "tasks": [],
            "settings": {},
        }

        # Exclude CPCG command
        _, prop_excl, int_excl = process_planner_command(
            self.db, ai, [], "Exclude CPCG from my study plan.", context, today=self.today
        )
        self.assertEqual(int_excl["intent"], "update_subject_filters")
        self.assertIsNotNone(prop_excl)
        ok, _, _ = commit_schedule_proposal(self.db, prop_excl)
        self.assertTrue(ok)
        sett = get_settings(self.db)
        self.assertIn("CPCG", json.loads(sett.excluded_courses_json))

        # Ambiguous past-month date without year asks clarification
        d, q = resolve_and_validate_date(None, "January 15", [], today=self.today)
        self.assertIsNone(d)
        self.assertIsNotNone(q)
        self.assertIn("2027", q)

        # Mocked Gemini JSON extraction path still delegates math strictly to Python
        ai_mock = AIService(api_key="fake-key")
        with patch.object(
            ai_mock,
            "generate_json",
            return_value=(
                {
                    "intent": "move_study_session",
                    "course_name": "Python Programming",
                    "date_text": "tomorrow",
                    "needs_clarification": False,
                },
                None,
            ),
        ):
            create_task(
                self.db,
                title="Python Programming – Decorators and Generators",
                date=self.today,
                course_id=2,
                duration_hours=1.5,
                start_time="09:00",
                end_time="10:30",
            )
            _, prop_mv, int_mv = process_planner_command(
                self.db, ai_mock, [], "Move my Python session to tomorrow.", context, today=self.today
            )
            self.assertEqual(int_mv["intent"], "move_study_session")
            self.assertEqual(len(prop_mv["proposed_moves"]), 1)
            self.assertEqual(prop_mv["proposed_moves"][0]["new_date"], (self.today + datetime.timedelta(days=1)).isoformat())

    def test_17_image_analysis_proposals_and_study_qa(self):
        dsa, py, _ = self._add_sample_courses()
        context = {
            "today": self.today.isoformat(),
            "enrolled_courses": [{"name": "DSA"}, {"name": "Python Programming"}, {"name": "CPCG"}],
        }

        # 1. Offline mode without API key fails cleanly without touching DB
        ai_offline = AIService(api_key="")
        reply_off, prop_off, _ = process_image_command(
            self.db, ai_offline, b"\x89PNG\r\n", "image/png", "Extract exam dates", context, today=self.today
        )
        self.assertIsNone(prop_off)
        self.assertIn("GEMINI_API_KEY", reply_off)

        # 2. Exam timetable image -> proposes exam_date updates -> commits atomically on approval
        ai_mock = AIService(api_key="fake-key")
        with patch.object(
            ai_mock,
            "analyze_image_with_prompt",
            return_value=(
                {
                    "category": "exam_timetable",
                    "reply": "Found 1 exam date in timetable image.",
                    "exam_dates": [
                        {"course_name": "DSA", "date_iso": "2026-12-20", "date_text": "December 20, 2026"}
                    ],
                },
                None,
            ),
        ):
            _, prop_ex, _ = process_image_command(
                self.db, ai_mock, b"fakeimg", "image/png", "Update exam dates from this sheet", context, today=self.today
            )
            self.assertIsNotNone(prop_ex)
            self.assertEqual(len(prop_ex["proposed_updates"]), 1)
            # Before approval, exam_date is still original Dec 12
            self.db.refresh(dsa)
            self.assertEqual(dsa.exam_date, datetime.date(2026, 12, 12))
            ok, _, err = commit_schedule_proposal(self.db, prop_ex)
            self.assertTrue(ok, err)
            self.db.refresh(dsa)
            self.assertEqual(dsa.exam_date, datetime.date(2026, 12, 20))

        # 3. Class schedule image -> proposes FixedCommitment -> saves on approval
        with patch.object(
            ai_mock,
            "analyze_image_with_prompt",
            return_value=(
                {
                    "category": "class_schedule",
                    "reply": "Found Python Lab recurring on Mondays 14:00-16:00.",
                    "fixed_commitments": [
                        {
                            "title": "Python Lab",
                            "commitment_type": "class",
                            "course_name": "Python Programming",
                            "weekday": 0,
                            "is_recurring": True,
                            "start_time": "14:00",
                            "end_time": "16:00",
                        }
                    ],
                },
                None,
            ),
        ):
            _, prop_fc, _ = process_image_command(
                self.db, ai_mock, b"fakeimg", "image/png", "Add my lab schedule", context, today=self.today
            )
            ok_fc, _, err_fc = commit_schedule_proposal(self.db, prop_fc)
            self.assertTrue(ok_fc, err_fc)
            saved_fcs = self.db.query(FixedCommitment).all()
            self.assertEqual(len(saved_fcs), 1)
            self.assertEqual(saved_fcs[0].title, "Python Lab")

        # 4. Study question image -> pure explanation, no DB proposal
        with patch.object(
            ai_mock,
            "analyze_image_with_prompt",
            return_value=(
                {
                    "category": "study_question",
                    "reply": "QuickSort has O(n log n) average time complexity using divide-and-conquer.",
                },
                None,
            ),
        ):
            reply_qa, prop_qa, _ = process_image_command(
                self.db, ai_mock, b"fakeimg", "image/png", "Explain this diagram", context, today=self.today
            )
            self.assertIsNone(prop_qa)
            self.assertIn("QuickSort", reply_qa)

    def test_18_unrequested_timings_omitted_unless_requested(self):
        self._add_sample_courses()
        ai = AIService(api_key="")
        context = {
            "today": self.today.isoformat(),
            "enrolled_courses": [{"name": "DSA"}, {"name": "Python Programming"}, {"name": "CPCG"}],
            "tasks": [],
            "settings": {},
        }

        # 1. Default command without asking for timings -> start_time / end_time remain None
        _, prop_no_time, int_no_time = process_planner_command(
            self.db, ai, [], "Schedule 4 hours daily until December 8 except CPCG.", context, today=self.today
        )
        self.assertFalse(int_no_time["include_timings"])
        self.assertGreater(len(prop_no_time["proposed_new"]), 0)
        for s in prop_no_time["proposed_new"]:
            self.assertIsNone(s["start_time"])
            self.assertIsNone(s["end_time"])

        # 2. Explicit timing request -> clock timings are kept
        _, prop_with_time, int_with_time = process_planner_command(
            self.db, ai, [], "Schedule 4 hours daily until December 8 except CPCG with timings.", context, today=self.today
        )
        self.assertTrue(int_with_time["include_timings"])
        for s in prop_with_time["proposed_new"]:
            self.assertRegex(s["start_time"], r"^\d{2}:\d{2}$")
            self.assertRegex(s["end_time"], r"^\d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()

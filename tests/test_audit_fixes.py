import datetime
import json
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.ai_service import AIService
from core.course_aliases import add_course_alias, resolve_course_alias
from core.intent_registry import (
    INTENT_REGISTRY,
    ConversationSessionState,
    ConversationState,
    canonicalize_intent_name,
)
from core.planner_controller import (
    handle_conversation_turn,
    process_image_command,
    process_planner_command,
)
from core.planner_items import PlannerItemType
from core.scheduling_engine import AdaptiveScheduler
from database.models import Base, Course, FixedCommitment, MarkEntry, RescheduleLog, Setting, Task
from database.repositories import (
    commit_schedule_proposal,
    create_course,
    create_fixed_commitment,
    create_task,
    get_courses,
    get_tasks,
    save_mark_entry,
)


def make_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


class TestAuditFixes(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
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

        # Enrolled courses matching real aliases (PY, DSA, OS, SE, STAT)
        self.py = self._add_course("Python", exam=datetime.date(2026, 12, 9), topics=[
            {"unit": "U1", "topic": "Generators and Decorators", "estimated_hours": 1.5, "difficulty": "medium"},
            {"unit": "U2", "topic": "NumPy Vectorization", "estimated_hours": 1.5, "difficulty": "easy"},
        ])
        self.dsa = self._add_course("DSA", exam=datetime.date(2026, 12, 9), topics=[
            {"unit": "U1", "topic": "Dynamic Programming", "estimated_hours": 2.0, "difficulty": "hard"},
            {"unit": "U2", "topic": "Graph Traversals", "estimated_hours": 1.5, "difficulty": "medium"},
        ])
        self.os = self._add_course("OS", exam=datetime.date(2026, 12, 14), topics=[
            {"unit": "U1", "topic": "Deadlock Avoidance", "estimated_hours": 1.5, "difficulty": "medium"},
        ])
        self.se = self._add_course("Software Engineering", exam=datetime.date(2026, 12, 14), topics=[
            {"unit": "U1", "topic": "Agile Process Models", "estimated_hours": 1.0, "difficulty": "easy"},
        ])
        self.stat = self._add_course("Statistics", exam=datetime.date(2026, 12, 14), topics=[
            {"unit": "U1", "topic": "Hypothesis Testing", "estimated_hours": 1.5, "difficulty": "medium"},
        ])
        self.context = {
            "today": self.today.isoformat(),
            "enrolled_courses": [
                {"name": c.name} for c in [self.py, self.dsa, self.os, self.se, self.stat]
            ],
            "tasks": [],
            "settings": {},
        }

    def tearDown(self):
        self.db.close()

    def _add_course(self, name: str, exam: datetime.date, topics: list):
        c = create_course(self.db, name=name, credits=4, exam_date=exam)
        c.syllabus_topics_json = json.dumps(topics)
        self.db.commit()
        self.db.refresh(c)
        return c

    # 1 & 2. Generate study plan across all enrolled courses without false success wording
    def test_01_02_generate_study_plan_all_courses_no_false_success(self):
        ai = AIService(api_key="")
        state = ConversationSessionState()
        reply, prop, state = handle_conversation_turn(
            self.db, ai, state, [], "Schedule 4 hours a day until Dec 8 for all my courses.", self.context, today=self.today
        )
        self.assertEqual(state.state, ConversationState.AWAITING_CONFIRMATION)
        self.assertIsNotNone(prop)
        self.assertIn("Awaiting", reply)
        self.assertIn("0 changes saved", reply)
        self.assertNotIn("I've scheduled", reply)
        # All 5 enrolled courses scheduled
        scheduled_courses = {s["course_name"] for s in prop["proposed_new"]}
        self.assertEqual(scheduled_courses, {"Python", "DSA", "OS", "Software Engineering", "Statistics"})
        # Nothing committed before approval
        self.assertEqual(len(get_tasks(self.db)), 0)

    # 3. Exclude selected course
    def test_03_exclude_selected_course(self):
        ai = AIService(api_key="")
        _, prop, _ = process_planner_command(
            self.db, ai, [], "Schedule 4h daily until Dec 8 except OS.", self.context, today=self.today
        )
        scheduled_courses = {s["course_name"] for s in prop["proposed_new"]}
        self.assertNotIn("OS", scheduled_courses)
        self.assertIn("Python", scheduled_courses)

    # 4. Map course abbreviations & aliases
    def test_04_course_alias_resolution_and_custom_mapping(self):
        courses = get_courses(self.db)
        cases = {
            "PY": "Python",
            "Python Programming": "Python",
            "Data Structures and Algorithms": "DSA",
            "Operating System": "OS",
            "Operating Systems": "OS",
            "SE": "Software Engineering",
            "STAT": "Statistics",
        }
        for alias_txt, expected_name in cases.items():
            matched, amb = resolve_course_alias(alias_txt, courses, db=self.db)
            self.assertIsNotNone(matched, f"Failed resolving alias '{alias_txt}' (amb={amb})")
            self.assertEqual(matched.name, expected_name)

        # Custom DB alias via CourseAlias
        add_course_alias(self.db, self.dsa.id, "CS201")
        m_custom, _ = resolve_course_alias("cs201", courses, db=self.db)
        self.assertIsNotNone(m_custom)
        self.assertEqual(m_custom.name, "DSA")

    # 5, 6, 7, 8. Image extraction: study tasks vs exams, distinguish types, preserve date-only
    def test_05_06_07_08_image_extraction_prioritizes_user_intent_and_date_only(self):
        ai_mock = AIService(api_key="fake-key")

        # Test 5 & 8: User says "Study tasks from this." -> MUST produce study_tasks, NOT exams, date-only preserved
        with patch.object(
            ai_mock,
            "analyze_image_with_prompt",
            return_value=(
                {
                    "document_type": "academic_calendar",
                    "requested_target": "study_tasks",
                    "reply": "Extracted 2 study tasks from image.",
                    "extracted_study_tasks": [
                        {
                            "title": "PY U3, U4 Practice",
                            "course_name": "PY",
                            "unit_topic": "U3, U4",
                            "date_text": "2026-11-30",
                            "start_time": None,
                            "end_time": None,
                            "duration_hours": None,
                        },
                        {
                            "title": "DSA U5 Revision",
                            "course_name": "Data Structures and Algorithms",
                            "unit_topic": "U5",
                            "date_text": "2026-12-01",
                            "start_time": None,
                            "end_time": None,
                            "category": "revision",
                        },
                    ],
                    # Even if Gemini mentions an exam array, Python enforces requested_target == "study_tasks"
                    "extracted_exams": [
                        {"course_name": "OS", "exam_type": "CIA", "date_text": "2026-12-02"}
                    ],
                },
                None,
            ),
        ):
            _, prop_tasks, _ = process_image_command(
                self.db, ai_mock, b"img", "image/png", "Study tasks from this.", self.context, today=self.today
            )
            self.assertEqual(len(prop_tasks["proposed_new"]), 2)
            # Exams MUST NOT be added when user asked for study tasks!
            self.assertEqual(len(prop_tasks["proposed_updates"]), 0)
            for item in prop_tasks["proposed_new"]:
                self.assertEqual(item["item_type"], PlannerItemType.STUDY_TASK.value)
                self.assertIsNone(item["start_time"])
                self.assertIsNone(item["end_time"])
            self.assertEqual(prop_tasks["proposed_new"][0]["course_name"], "Python")
            self.assertEqual(prop_tasks["proposed_new"][1]["course_name"], "DSA")

        # Test 6 & 7: Exam timetable image explicitly requested -> creates exam updates, not study tasks
        with patch.object(
            ai_mock,
            "analyze_image_with_prompt",
            return_value=(
                {
                    "document_type": "exam_timetable",
                    "requested_target": "exams",
                    "reply": "Extracted OS CIA exam.",
                    "extracted_exams": [
                        {"course_name": "Operating System", "exam_type": "CIA", "date_iso": "2026-12-16", "date_text": "2026-12-16"}
                    ],
                },
                None,
            ),
        ):
            _, prop_exams, _ = process_image_command(
                self.db, ai_mock, b"img", "image/png", "Extract exam dates from this.", self.context, today=self.today
            )
            self.assertEqual(len(prop_exams["proposed_updates"]), 1)
            self.assertEqual(prop_exams["proposed_updates"][0]["type"], "exam_date")
            self.assertEqual(prop_exams["proposed_updates"][0]["course_name"], "OS")

    # 9 & 18. Remove timings for all eligible tasks while preserving dates & fixed exams/deadlines
    def test_09_18_remove_task_timings_preserves_dates_and_fixed_exams(self):
        t1 = create_task(
            self.db, title="Python Practice", date=self.today, course_id=self.py.id,
            duration_hours=1.5, start_time="08:00", end_time="09:30", item_type="study_task"
        )
        t2 = create_task(
            self.db, title="DSA Session", date=self.today + datetime.timedelta(days=1), course_id=self.dsa.id,
            duration_hours=2.0, start_time="10:45", end_time="12:45", item_type="study_session"
        )
        t_fixed = create_task(
            self.db, title="OS CIA Exam", date=datetime.date(2026, 12, 14), course_id=self.os.id,
            duration_hours=2.0, start_time="09:00", end_time="11:00", is_fixed=True, item_type="fixed_event"
        )
        t_assign = create_task(
            self.db, title="SE Report Deadline", date=datetime.date(2026, 12, 5), course_id=self.se.id,
            duration_hours=1.0, start_time="17:00", end_time="18:00", item_type="assignment_deadline"
        )

        ai = AIService(api_key="")
        state = ConversationSessionState()
        reply, prop, state = handle_conversation_turn(
            self.db, ai, state, [], "Remove timings for all tasks.", self.context, today=self.today
        )
        self.assertEqual(state.state, ConversationState.AWAITING_CONFIRMATION)
        self.assertEqual(prop["intent"], "remove_task_timings")
        # Only t1 & t2 eligible; t_fixed and t_assign untouched!
        self.assertEqual(len(prop["proposed_updates"]), 2)

        # Confirm -> applies atomically
        reply2, _, state = handle_conversation_turn(self.db, ai, state, [], "Yes", self.context, today=self.today)
        self.assertEqual(state.state, ConversationState.IDLE)
        self.assertIn("Saved 2", reply2)

        self.db.refresh(t1)
        self.db.refresh(t2)
        self.db.refresh(t_fixed)
        self.db.refresh(t_assign)
        self.assertIsNone(t1.start_time)
        self.assertIsNone(t1.end_time)
        self.assertEqual(t1.date, self.today)
        self.assertIsNone(t2.start_time)
        self.assertEqual(t2.title, "DSA Session")
        # Fixed exam and assignment kept their timings untouched
        self.assertEqual(t_fixed.start_time, "09:00")
        self.assertEqual(t_assign.start_time, "17:00")

    # 10, 11, 15. Clear all scheduled study sessions while preserving done history & academic DB
    def test_10_11_15_clear_study_sessions_preserves_completed_and_db(self):
        t_todo1 = create_task(self.db, title="Active Study 1", date=self.today, course_id=self.py.id, duration_hours=1.5, source="scheduler")
        t_todo2 = create_task(self.db, title="Active Study 2", date=self.today + datetime.timedelta(days=1), course_id=self.dsa.id, duration_hours=2.0, source="ai")
        t_done = create_task(self.db, title="Finished Session", date=self.today - datetime.timedelta(days=1), course_id=self.py.id, duration_hours=1.0, status="done")
        t_assign = create_task(self.db, title="Assignment Due", date=self.today + datetime.timedelta(days=3), course_id=self.se.id, duration_hours=1.0, item_type="assignment_deadline")
        save_mark_entry(self.db, self.py.id, "CIA 1", 20.0, 18.0, True)
        create_fixed_commitment(self.db, title="DSA Lab", commitment_type="class", course_id=self.dsa.id, date=self.today)

        ai = AIService(api_key="")
        state = ConversationSessionState()
        reply, prop, state = handle_conversation_turn(
            self.db, ai, state, [], "Clear all currently scheduled study sessions from my planner.", self.context, today=self.today
        )
        self.assertEqual(state.state, ConversationState.AWAITING_CONFIRMATION)
        self.assertEqual(len(prop["proposed_deletes"]), 2)

        reply2, _, state = handle_conversation_turn(self.db, ai, state, [], "yes", self.context, today=self.today)
        self.assertEqual(state.state, ConversationState.IDLE)

        remaining_tasks = get_tasks(self.db)
        remaining_ids = {t.id for t in remaining_tasks}
        self.assertNotIn(t_todo1.id, remaining_ids)
        self.assertNotIn(t_todo2.id, remaining_ids)
        self.assertIn(t_done.id, remaining_ids)
        self.assertIn(t_assign.id, remaining_ids)
        # Academic data strictly preserved
        self.assertEqual(len(get_courses(self.db)), 5)
        self.assertEqual(self.db.query(FixedCommitment).count(), 1)
        self.assertEqual(self.db.query(MarkEntry).filter(MarkEntry.scored_marks == 18.0).count(), 1)

    # 12, 13, 14. State machine confirmation, cancellation on "no", and repeated clarification
    def test_12_13_14_state_machine_confirmation_cancellation_and_clarification(self):
        create_task(self.db, title="Todo Task", date=self.today, course_id=self.py.id, duration_hours=1.0)
        ai = AIService(api_key="")

        # Test 13: "no" during AWAITING_CONFIRMATION cancels and returns to IDLE cleanly
        state = ConversationSessionState()
        _, prop, state = handle_conversation_turn(
            self.db, ai, state, [], "Clear all currently scheduled study sessions from my planner.", self.context, today=self.today
        )
        self.assertEqual(state.state, ConversationState.AWAITING_CONFIRMATION)
        reply_no, prop_no, state = handle_conversation_turn(
            self.db, ai, state, [], "no", self.context, today=self.today
        )
        self.assertEqual(state.state, ConversationState.IDLE)
        self.assertIsNone(prop_no)
        self.assertIn("cancelled", reply_no.lower())
        self.assertEqual(len(get_tasks(self.db)), 1)

        # Test 13b: "no" during AWAITING_CLARIFICATION cancels cleanly (Failure F)
        state2 = ConversationSessionState(
            state=ConversationState.AWAITING_CLARIFICATION,
            pending_intent="clear_study_sessions",
            last_clarification_question="Do you want to clear your study sessions?",
        )
        reply_clar_no, _, state2 = handle_conversation_turn(
            self.db, ai, state2, [], "No.", self.context, today=self.today
        )
        self.assertEqual(state2.state, ConversationState.IDLE)
        self.assertIn("cancelled", reply_clar_no.lower())

        # Test 14: Repeated clarification resolves cleanly instead of looping
        state3 = ConversationSessionState(
            state=ConversationState.AWAITING_CLARIFICATION,
            pending_intent="clear_study_sessions",
            last_clarification_question="Do you want to clear your study sessions?",
        )
        reply_rep, prop_rep, state3 = handle_conversation_turn(
            self.db, ai, state3, [], "Clear all currently scheduled study sessions from my planner.", self.context, today=self.today
        )
        self.assertEqual(state3.state, ConversationState.AWAITING_CONFIRMATION)
        self.assertIsNotNone(prop_rep)
        self.assertEqual(len(prop_rep["proposed_deletes"]), 1)

    # 16. Duplicate calendar entries (both Tasks and FixedCommitments)
    def test_16_duplicate_prevention_tasks_and_commitments(self):
        prop = {
            "intent": "dup_test",
            "summary": "Dup guard check",
            "proposed_new": [
                {"course_id": self.py.id, "title": "Study Decorators", "date": self.today.isoformat(), "duration_hours": 1.5, "item_type": "study_task"}
            ],
            "proposed_moves": [],
            "proposed_updates": [
                {"type": "add_fixed_commitment", "course_id": self.py.id, "title": "Python Lab", "commitment_type": "class", "date": self.today.isoformat()}
            ],
            "proposed_deletes": [],
        }
        ok1, _, _ = commit_schedule_proposal(self.db, prop)
        ok2, _, _ = commit_schedule_proposal(self.db, prop)
        self.assertTrue(ok1 and ok2)
        self.assertEqual(len(get_tasks(self.db)), 1)
        self.assertEqual(self.db.query(FixedCommitment).count(), 1)

    # 17. Insufficient scheduling capacity accurate metrics
    def test_17_workload_metrics_accuracy(self):
        # Set 1h/day over 2 days before exam (Nov 29-30) with 3.5h of DSA topics
        self.dsa.exam_date = datetime.date(2026, 12, 1)
        self.db.commit()
        prop = AdaptiveScheduler.propose_study_plan(
            self.db, start_date=self.today, deadline_date=datetime.date(2026, 12, 1), daily_hours=1.0, included_courses=["DSA"]
        )
        wm = prop["workload_metrics"]
        self.assertEqual(wm["remaining_topic_hours"], 3.5)
        self.assertEqual(wm["available_window_capacity_hours"], 3.0)
        self.assertLessEqual(wm["scheduled_hours"], 2.0)
        self.assertAlmostEqual(wm["shortfall_hours"], round(wm["remaining_topic_hours"] - wm["scheduled_hours"], 2), places=2)

    # 19 & 20. Gemini API error handling + failed DB transaction rollback
    def test_19_20_gemini_error_and_failed_db_transaction(self):
        # 19. Mock Gemini throwing API runtime error -> graceful fallback works without crashing
        ai_err = AIService(api_key="fake-key")
        with patch.object(ai_err, "generate_json", side_effect=RuntimeError("503 Service Unavailable")):
            reply, prop, _ = process_planner_command(
                self.db, ai_err, [], "Remove timings for all tasks.", self.context, today=self.today
            )
            self.assertIn("no eligible", reply.lower())
            self.assertIsNone(prop)

        # 20. Failed DB commit inside state machine transitions to IDLE/FAILED and reports rollback
        state = ConversationSessionState(
            state=ConversationState.AWAITING_CONFIRMATION,
            pending_proposal={
                "intent": "fail_test",
                "summary": "Will fail",
                "proposed_new": [{"course_id": self.py.id, "title": "Should Rollback", "date": self.today.isoformat(), "duration_hours": 1.0}],
                "proposed_moves": [{"task_id": 999999, "new_date": self.today.isoformat()}],
                "proposed_updates": [],
                "proposed_deletes": [],
            },
        )
        reply_fail, _, state = handle_conversation_turn(
            self.db, ai_err, state, [], "yes", self.context, today=self.today
        )
        self.assertEqual(state.state, ConversationState.IDLE)
        self.assertIn("rolled back", reply_fail.lower())
        self.assertEqual(len(get_tasks(self.db)), 0)
        self.assertEqual(self.db.query(RescheduleLog).count(), 0)

    def test_intent_registry_completeness(self):
        expected = {
            "generate_study_plan", "reschedule_study_plan", "reschedule_missed_session",
            "move_study_session", "update_study_session", "update_session_progress",
            "remove_task_timings", "clear_study_sessions", "get_pending_topics", "get_study_schedule",
            "add_course", "edit_course", "delete_course", "map_course_alias",
            "upload_syllabus", "extract_syllabus_topics", "update_topic_status",
            "add_exam", "update_exam", "add_class_event", "add_assignment_deadline", "extract_calendar_events",
            "record_attendance", "calculate_safe_absences", "calculate_attendance_recovery",
            "add_assessment", "update_marks", "calculate_target_grade",
            "generate_notes", "generate_quiz", "generate_flashcards", "explain_concept",
            "get_academic_summary", "get_upcoming_deadlines", "get_academic_status", "generate_weekly_report",
        }
        self.assertTrue(expected.issubset(set(INTENT_REGISTRY.keys())))
        self.assertEqual(canonicalize_intent_name("save_syllabus"), "upload_syllabus")
        self.assertEqual(canonicalize_intent_name("update_attendance"), "record_attendance")


if __name__ == "__main__":
    unittest.main()

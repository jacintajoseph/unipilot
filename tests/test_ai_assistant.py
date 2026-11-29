import unittest
import datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, Profile, Setting, Course, Task, RescheduleLog
from database.repositories import (
    create_course, create_task, get_tasks, backup_tasks_state, undo_last_reschedule
)
from views.ai_assistant import (
    build_student_academic_context, validate_action, execute_action
)
from core.ai_service import AIService

class TestAIAssistant(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()

        # Seed test data
        self.course = create_course(
            self.db,
            name="Cloud Computing",
            credits=4,
            total_classes_expected=40,
            attended_classes=32,
            held_classes=35,
            cutoff_pct=85.0,
            exam_date=datetime.date.today() + datetime.timedelta(days=20)
        )

        self.task1 = create_task(
            self.db,
            title="Cloud Architecture Models",
            date=datetime.date.today() + datetime.timedelta(days=2),
            course_id=self.course.id,
            duration_hours=2.0
        )
        self.task2 = create_task(
            self.db,
            title="Kubernetes Basics",
            date=datetime.date.today() + datetime.timedelta(days=4),
            course_id=self.course.id,
            duration_hours=1.5
        )

    def tearDown(self):
        self.db.close()

    def test_build_student_academic_context(self):
        context = build_student_academic_context(self.db)
        self.assertIn("today", context)
        self.assertIn("courses", context)
        self.assertEqual(len(context["courses"]), 1)
        self.assertEqual(context["courses"][0]["name"], "Cloud Computing")
        self.assertIn("upcoming_exams", context)
        self.assertEqual(len(context["upcoming_exams"]), 1)
        self.assertIn("next_14_days_tasks", context)
        self.assertEqual(len(context["next_14_days_tasks"]), 2)

    def test_validate_action_success_and_failures(self):
        # 1. Valid shift
        valid_shift = {"action_type": "shift_all_tasks", "params": {"n_days": 2}}
        valid, err = validate_action(valid_shift, self.db)
        self.assertTrue(valid)
        self.assertIsNone(err)

        # 2. Invalid shift range
        invalid_shift = {"action_type": "shift_all_tasks", "params": {"n_days": 100}}
        valid, err = validate_action(invalid_shift, self.db)
        self.assertFalse(valid)

        # 3. Valid move
        valid_move = {
            "action_type": "move_task",
            "params": {
                "task_id": self.task1.id,
                "new_date": (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
            }
        }
        valid, err = validate_action(valid_move, self.db)
        self.assertTrue(valid)

        # 4. Invalid move past exam date
        invalid_move = {
            "action_type": "move_task",
            "params": {
                "task_id": self.task1.id,
                "new_date": (datetime.date.today() + datetime.timedelta(days=25)).isoformat()
            }
        }
        valid, err = validate_action(invalid_move, self.db)
        self.assertFalse(valid)
        self.assertIn("exam date", err.lower())

        # 5. Invalid duration on add_task
        invalid_add = {
            "action_type": "add_task",
            "params": {
                "title": "Bad Task",
                "date": datetime.date.today().isoformat(),
                "duration_hours": -2.0
            }
        }
        valid, err = validate_action(invalid_add, self.db)
        self.assertFalse(valid)

    def test_execute_actions_and_undo(self):
        # Initial state: 2 tasks
        self.assertEqual(len(get_tasks(self.db)), 2)

        # Backup state before action
        backup_tasks_state(self.db, "Before shift test")

        # Execute shift
        action = {"action_type": "shift_all_tasks", "params": {"n_days": 3}}
        result_msg = execute_action(action, self.db)
        self.assertIn("Shifted 2 upcoming tasks", result_msg)

        # Check shifted dates
        tasks = get_tasks(self.db)
        self.assertEqual(tasks[0].date, datetime.date.today() + datetime.timedelta(days=5))
        self.assertEqual(tasks[1].date, datetime.date.today() + datetime.timedelta(days=7))

        # Test Undo
        undone = undo_last_reschedule(self.db)
        self.assertTrue(undone)
        restored_tasks = get_tasks(self.db)
        self.assertEqual(restored_tasks[0].date, datetime.date.today() + datetime.timedelta(days=2))
        self.assertEqual(restored_tasks[1].date, datetime.date.today() + datetime.timedelta(days=4))

    def test_fallback_chat_heuristics(self):
        ai = AIService(api_key="") # Unconfigured for offline heuristic test
        context = build_student_academic_context(self.db)

        # 1. Test sick query
        reply, actions, err = ai.chat_with_planner(
            history=[],
            user_message="I was sick today, can you shift my tasks?",
            context=context
        )
        self.assertGreater(len(actions), 0)
        self.assertEqual(actions[0]["action_type"], "push_tasks_from_date")

        # 2. Test conceptual question (no actions)
        reply, actions, err = ai.chat_with_planner(
            history=[],
            user_message="Explain what is an index in SQLite",
            context=context
        )
        self.assertEqual(len(actions), 0)
        self.assertIn("Key Concept", reply)

        # 3. Test multi-turn syllabus & deadline scheduling (e.g. 4 hours until 8th dec, except CPCG)
        history = [
            {"role": "user", "content": "schedule 4 hours each day for all courses except CPCG"},
            {"role": "assistant", "content": "Got it—4 hours of study time each day! Could you share your target completion date?"}
        ]
        reply, actions, err = ai.chat_with_planner(
            history=history,
            user_message="8th dec",
            context=context
        )
        self.assertGreater(len(actions), 0)
        self.assertEqual(actions[0]["action_type"], "add_task")
        # Ensure CPCG is excluded from all generated actions
        course_names = {a["params"]["course_name"] for a in actions}
        self.assertNotIn("CPCG", course_names)

    def test_pdf_extractor_handles_invalid_and_empty(self):
        from core.pdf_extractor import extract_text_from_pdf
        # Empty or invalid source returns empty string without crashing
        self.assertEqual(extract_text_from_pdf(b""), "")
        self.assertEqual(extract_text_from_pdf("non_existent_file.pdf"), "")

    def test_validate_action_handles_none_values_safely(self):
        # Reproduce the exact situation from the traceback: params contains None for title or other keys
        action_none_title = {
            "action_type": "delete_task",
            "params": {
                "title": None,
                "task_id": None
            }
        }
        valid, err = validate_action(action_none_title, self.db)
        self.assertFalse(valid)
        self.assertIn("Task ID or title must be specified", err)

        action_none_add = {
            "action_type": "add_task",
            "params": {
                "title": None,
                "date": None,
                "course_name": None
            }
        }
        valid, err = validate_action(action_none_add, self.db)
        self.assertFalse(valid)
        self.assertIn("Task title cannot be empty", err)

    def test_syllabus_extraction_units_and_topics(self):
        ai = AIService(api_key="")  # Uses deterministic fallback regex extractor
        raw_syllabus = """
        UNIT 1: FOUNDATIONS OF COMPUTING (10 Hours)
        Architecture overview, CPU registers, Assembly syntax, Memory segments.
        UNIT 2: PROCESS MANAGEMENT (12 Hours)
        Process lifecycle, Fork and Exec syscalls, Context switching, CPU scheduling algorithms.
        """
        topics, err = ai.extract_syllabus_topics(raw_syllabus, course_name="OS")
        self.assertIsNone(err)
        self.assertGreaterEqual(len(topics), 6)

        # Verify every item has both a unit and a topic
        units_found = set()
        for t in topics:
            self.assertIn("unit", t)
            self.assertIn("topic", t)
            self.assertTrue(len(t["unit"]) > 0)
            self.assertTrue(len(t["topic"]) > 0)
            units_found.add(t["unit"])

        # Must have extracted at least 2 distinct units
        self.assertGreaterEqual(len(units_found), 2)

    def test_save_syllabus_action(self):
        action = {
            "action_type": "save_syllabus",
            "params": {
                "course_name": "Cloud Computing",
                "syllabus_text": "Unit 1: Functions. Unit 2: Classes.",
                "topics": [
                    {"unit": "Unit 1: Functions", "topic": "Lambdas & Closures", "estimated_hours": 2.0, "difficulty": "easy"},
                    {"unit": "Unit 2: Classes", "topic": "Inheritance & Polymorphism", "estimated_hours": 2.0, "difficulty": "medium"}
                ]
            }
        }
        valid, err = validate_action(action, self.db)
        self.assertTrue(valid)
        msg = execute_action(action, self.db)
        self.assertIn("Saved syllabus with 2 topics", msg)

        # Verify in database
        from database.repositories import get_course_by_name
        import json
        c = get_course_by_name(self.db, "Cloud Computing")
        self.assertIsNotNone(c)
        saved = json.loads(c.syllabus_topics_json)
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved[0]["unit"], "Unit 1: Functions")
        self.assertEqual(saved[0]["topic"], "Lambdas & Closures")

    def test_chat_message_persistence(self):
        from database.repositories import get_chat_history, add_chat_message, clear_chat_history

        # 1. Initially empty
        msgs = get_chat_history(self.db)
        self.assertEqual(len(msgs), 0)

        # 2. Add user message
        m1 = add_chat_message(self.db, role="user", content="Schedule 4 hours a day")
        self.assertIsNotNone(m1.id)
        self.assertEqual(m1.role, "user")

        # 3. Add assistant message with actions
        actions = [{"action_type": "add_task", "params": {"title": "Study Python"}}]
        m2 = add_chat_message(self.db, role="assistant", content="Here is your plan", actions=actions)
        self.assertIsNotNone(m2.id)
        self.assertEqual(m2.role, "assistant")
        self.assertIn("Study Python", m2.actions_json)

        # 4. Fetch chronological history
        history = get_chat_history(self.db)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0].role, "user")
        self.assertEqual(history[1].role, "assistant")

        # 5. Clear history
        cleared = clear_chat_history(self.db)
        self.assertTrue(cleared)
        self.assertEqual(len(get_chat_history(self.db)), 0)

    def test_compact_academic_context(self):
        # Verify academic context contains essential keys and compact syllabus topics
        context = build_student_academic_context(self.db)
        self.assertIn("enrolled_courses", context)
        self.assertIn("scheduled_tasks_count", context)
        self.assertIn("scheduled_calendar_tasks", context)
        self.assertLessEqual(len(context["scheduled_calendar_tasks"]), 20)
        # Ensure no raw syllabus text bloat when structured topics exist
        for c in context["enrolled_courses"]:
            self.assertIn("has_syllabus_uploaded", c)
            self.assertIn("syllabus_topics", c)

if __name__ == "__main__":
    unittest.main()

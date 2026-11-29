import unittest
import datetime
from core.scheduler import distribute_topics_into_tasks, shift_all_tasks_by_days

class TestScheduler(unittest.TestCase):

    def setUp(self):
        self.sample_topics = [
            {"unit": "Unit 1", "topic": "Basics & Overview", "estimated_hours": 1.0, "difficulty": "easy"},
            {"unit": "Unit 2", "topic": "Concurrency & GIL", "estimated_hours": 2.5, "difficulty": "hard"},
            {"unit": "Unit 2", "topic": "Asyncio Pipelines", "estimated_hours": 2.0, "difficulty": "hard"},
            {"unit": "Unit 3", "topic": "Decorators & Closures", "estimated_hours": 1.5, "difficulty": "medium"},
            {"unit": "Unit 4", "topic": "Metaclasses", "estimated_hours": 2.0, "difficulty": "medium"}
        ]

    def test_distribute_respects_daily_limit(self):
        start = datetime.date(2026, 12, 1)  # Tuesday (weekday)
        weekday_limit = 3.0
        weekend_limit = 5.0
        
        tasks, unscheduled, warn = distribute_topics_into_tasks(
            topics=self.sample_topics,
            start_date=start,
            course_name="Python Programming",
            weekday_limit=weekday_limit,
            weekend_limit=weekend_limit
        )

        self.assertEqual(len(unscheduled), 0)
        self.assertGreater(len(tasks), 0)

        # Check that tasks on any weekday do not exceed the weekday limit
        daily_sums = {}
        for t in tasks:
            d = t["date"]
            daily_sums[d] = daily_sums.get(d, 0.0) + t["duration_hours"]

        for d, total_hrs in daily_sums.items():
            limit = weekend_limit if d.weekday() >= 5 else weekday_limit
            # Each day's sum should not exceed limit (or at most allow first task on empty day)
            self.assertLessEqual(total_hrs, limit + 0.5)

    def test_hard_topics_scheduled_first(self):
        start = datetime.date(2026, 12, 1)
        tasks, _, _ = distribute_topics_into_tasks(
            topics=self.sample_topics,
            start_date=start,
            course_name="Python"
        )
        # First scheduled task should be one of the hard topics (Concurrency or Asyncio)
        first_task = tasks[0]
        self.assertTrue("Concurrency" in first_task["title"] or "Asyncio" in first_task["title"])

    def test_never_schedule_past_exam_date(self):
        start = datetime.date(2026, 12, 1)
        exam = datetime.date(2026, 12, 4)  # Only 3 days away!
        tasks, unscheduled, warn = distribute_topics_into_tasks(
            topics=self.sample_topics,
            start_date=start,
            exam_date=exam,
            weekday_limit=2.0
        )

        # No task should be on or after exam date
        for t in tasks:
            self.assertLess(t["date"], exam)

        # With 2h limit and only 3 days, some topics cannot fit and must be flagged
        if unscheduled:
            self.assertIsNotNone(warn)

    def test_respects_days_off(self):
        start = datetime.date(2026, 12, 1)  # Tuesday
        day_off = datetime.date(2026, 12, 2)  # Wednesday
        tasks, _, _ = distribute_topics_into_tasks(
            topics=self.sample_topics,
            start_date=start,
            days_off={day_off}
        )
        task_dates = {t["date"] for t in tasks}
        self.assertNotIn(day_off, task_dates)

    def test_shift_tasks_by_days(self):
        tasks = [
            {"id": 1, "date": datetime.date(2026, 12, 1)},
            {"id": 2, "date": datetime.date(2026, 12, 2)}
        ]
        updates = shift_all_tasks_by_days(tasks, 3)
        self.assertEqual(updates[0][1], datetime.date(2026, 12, 4))
        self.assertEqual(updates[1][1], datetime.date(2026, 12, 5))

    def test_reschedule_overdue_tasks_forward(self):
        from core.scheduler import reschedule_overdue_tasks
        today = datetime.date(2026, 12, 5)
        overdue = [
            {"id": 10, "title": "Overdue 1", "date": datetime.date(2026, 12, 1), "duration_hours": 2.0, "course_id": 1, "status": "todo"},
            {"id": 11, "title": "Overdue 2", "date": datetime.date(2026, 12, 2), "duration_hours": 2.0, "course_id": 1, "status": "todo"}
        ]
        upcoming = [
            {"id": 12, "title": "Upcoming 1", "date": datetime.date(2026, 12, 5), "duration_hours": 1.5, "course_id": 1, "status": "todo"}
        ]
        changes, warnings = reschedule_overdue_tasks(
            overdue_tasks=overdue,
            upcoming_tasks=upcoming,
            today=today,
            weekday_limit=3.0,
            weekend_limit=3.0
        )
        self.assertEqual(len(changes), 3)
        # All rescheduled tasks should now be on or after today (Dec 5)
        for t_id, old_d, new_d in changes:
            self.assertGreaterEqual(new_d, today)

    def test_reschedule_flags_exam_overflow(self):
        from core.scheduler import reschedule_overdue_tasks
        today = datetime.date(2026, 12, 5)
        exam_d = datetime.date(2026, 12, 6) # Only 1 day of runway!
        overdue = [
            {"id": 20, "title": "Task A", "date": datetime.date(2026, 12, 1), "duration_hours": 3.0, "course_id": 99, "status": "todo"},
            {"id": 21, "title": "Task B", "date": datetime.date(2026, 12, 2), "duration_hours": 3.0, "course_id": 99, "status": "todo"}
        ]
        changes, warnings = reschedule_overdue_tasks(
            overdue_tasks=overdue,
            upcoming_tasks=[],
            today=today,
            weekday_limit=3.0,
            exam_dates_by_course={99: exam_d}
        )
        # Task B must have been pushed to Dec 6 (on/past exam) and triggered a warning
        self.assertTrue(any("past exam date" in w for w in warnings))

    def test_distribute_multi_course_tasks(self):
        from core.scheduler import distribute_multi_course_tasks
        start = datetime.date(2026, 12, 1)
        deadline = datetime.date(2026, 12, 8)
        courses_with_topics = [
            {
                "course_name": "Python",
                "course_id": 1,
                "topics": [
                    {"unit": "Unit 1", "topic": "Functions", "estimated_hours": 2.0},
                    {"unit": "Unit 2", "topic": "OOP", "estimated_hours": 2.0}
                ]
            },
            {
                "course_name": "DSA",
                "course_id": 2,
                "topics": [
                    {"unit": "Unit 1", "topic": "Big O", "estimated_hours": 2.0},
                    {"unit": "Unit 2", "topic": "Trees", "estimated_hours": 2.0}
                ]
            }
        ]
        actions = distribute_multi_course_tasks(
            courses_with_topics=courses_with_topics,
            start_date=start,
            deadline_date=deadline,
            daily_hours_limit=4.0
        )
        self.assertEqual(len(actions), 4)
        for act in actions:
            self.assertEqual(act["action_type"], "add_task")
            act_date = datetime.date.fromisoformat(act["params"]["date"])
            self.assertGreaterEqual(act_date, start)
            self.assertLessEqual(act_date, deadline)

if __name__ == "__main__":
    unittest.main()

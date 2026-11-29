import datetime
import json
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.ai_service import AIService
from core.intent_registry import ConversationSessionState, ConversationState
from core.planner_controller import handle_conversation_turn
from core.scheduling_engine import AdaptiveScheduler
from database.models import (
    AttendanceActivity,
    Base,
    Course,
    DeletionHistory,
    FixedCommitment,
    MarkEntry,
    Setting,
    Task,
)
from database.repositories import (
    commit_schedule_proposal,
    create_course,
    create_fixed_commitment,
    create_task,
    delete_planner_items_by_scope,
    get_courses,
    get_fixed_commitments,
    get_tasks,
    query_planner_items,
    restore_deletion_operation,
    save_mark_entry,
    undo_last_reschedule,
)


def make_isolated_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


class TestSafeDeletionIntegrity(unittest.TestCase):
    def setUp(self):
        self.db = make_isolated_db()
        self.today = datetime.date(2026, 11, 29)
        self.settings = Setting(
            weekday_study_hours=4.0,
            weekend_study_hours=5.0,
            overall_attendance_cutoff=85.0,
        )
        self.db.add(self.settings)
        self.db.commit()

        self.syllabus_py = [
            {"unit": "Unit 4: Data Exploration", "topic": "Basic functions of Matplotlib", "estimated_hours": 1.5},
            {"unit": "Unit 4: Data Exploration", "topic": "Simple Line Plot, Scatter Plot, Bar Plot", "estimated_hours": 2.0},
            {"unit": "Unit 5: Database Programming", "topic": "Basic Database Operations and SQL", "estimated_hours": 2.0},
        ]
        self.py = create_course(
            self.db, name="Python", credits=4, attended_classes=18, held_classes=20,
            exam_date=datetime.date(2026, 12, 9),
        )
        self.py.syllabus_topics_json = json.dumps(self.syllabus_py)
        self.dsa = create_course(
            self.db, name="DSA", credits=4, attended_classes=16, held_classes=20,
            exam_date=datetime.date(2026, 12, 14),
        )
        self.dsa.syllabus_topics_json = json.dumps([
            {"unit": "U1", "topic": "Dynamic Programming", "estimated_hours": 2.0}
        ])
        self.db.commit()

        # Marks & AttendanceActivity to preserve
        save_mark_entry(self.db, self.py.id, "CIA 1", 20.0, 19.0, True)
        self.db.add(AttendanceActivity(name="Python Workshop", attended_classes=5, held_classes=5))
        self.db.commit()

        # NOVEMBER 29 & 30 RECORDS (MUST BE PRESERVED ON DECEMBER CLEAR)
        self.nov29_task = create_task(
            self.db, title="Nov 29 Session", date=datetime.date(2026, 11, 29),
            course_id=self.py.id, duration_hours=1.5, item_type="study_session", source="scheduler",
        )
        self.nov30_fc = create_fixed_commitment(
            self.db, title="Nov 30 DSA Viva", commitment_type="exam",
            course_id=self.dsa.id, date=datetime.date(2026, 11, 30),
        )

        # DECEMBER 1-31 RECORDS (MIX OF ALL TYPES & TABLES)
        self.dec_session = create_task(
            self.db, title="Dec Study Session", date=datetime.date(2026, 12, 2),
            course_id=self.py.id, duration_hours=2.0, item_type="study_session", source="scheduler",
        )
        self.dec_task = create_task(
            self.db, title="Dec Study Task", date=datetime.date(2026, 12, 3),
            course_id=self.dsa.id, duration_hours=1.0, item_type="study_task", source="ai",
        )
        self.dec_done_session = create_task(
            self.db, title="Dec Done Session", date=datetime.date(2026, 12, 1),
            course_id=self.py.id, duration_hours=1.0, item_type="study_session", status="done",
        )
        self.dec_fixed_class = create_fixed_commitment(
            self.db, title="Dec OS Class", commitment_type="class",
            course_id=self.dsa.id, date=datetime.date(2026, 12, 4),
        )
        self.dec_fixed_exam = create_fixed_commitment(
            self.db, title="Dec Python Viva", commitment_type="exam",
            course_id=self.py.id, date=datetime.date(2026, 12, 5),
        )
        self.dec_assign = create_fixed_commitment(
            self.db, title="Dec DSA Assignment", commitment_type="assignment",
            course_id=self.dsa.id, date=datetime.date(2026, 12, 6),
        )

        # JANUARY RECORDS (MUST BE PRESERVED ON DECEMBER CLEAR)
        self.jan_task = create_task(
            self.db, title="Jan Task", date=datetime.date(2027, 1, 5),
            course_id=self.py.id, duration_hours=1.0, item_type="study_session",
        )
        self.jan_fc = create_fixed_commitment(
            self.db, title="Jan Seminar", commitment_type="class",
            course_id=self.dsa.id, date=datetime.date(2027, 1, 6),
        )

    def tearDown(self):
        self.db.close()

    def _assert_unrelated_preserved(self):
        courses = get_courses(self.db)
        self.assertEqual(len(courses), 2)
        py = next(c for c in courses if c.name == "Python")
        self.assertEqual(json.loads(py.syllabus_topics_json), self.syllabus_py)
        self.assertEqual(py.attended_classes, 18)
        self.assertEqual(py.held_classes, 20)
        self.assertEqual(self.db.query(MarkEntry).filter(MarkEntry.scored_marks == 19.0).count(), 1)
        self.assertEqual(self.db.query(AttendanceActivity).count(), 1)
        sett = self.db.query(Setting).first()
        self.assertEqual(sett.weekday_study_hours, 4.0)
        self.assertEqual(sett.overall_attendance_cutoff, 85.0)
        # Nov 29/30 and Jan untouched
        t_ids = {t.id for t in get_tasks(self.db)}
        fc_ids = {fc.id for fc in get_fixed_commitments(self.db)}
        self.assertIn(self.nov29_task.id, t_ids)
        self.assertIn(self.jan_task.id, t_ids)
        self.assertIn(self.nov30_fc.id, fc_ids)
        self.assertIn(self.jan_fc.id, fc_ids)

    # 1. Delete December study sessions only
    def test_01_delete_december_study_sessions_only(self):
        res = delete_planner_items_by_scope(self.db, {
            "start_date": "2026-12-01", "end_date": "2026-12-31",
            "item_types": ["study_session"], "include_completed": False,
        })
        self.assertTrue(res["success"])
        self.assertEqual(res["deleted_counts"]["study_session"], 1)
        self.assertEqual(res["deleted_counts"]["study_task"], 0)
        self.assertEqual(res["deleted_counts"]["fixed_event"], 0)
        t_ids = {t.id for t in get_tasks(self.db)}
        self.assertNotIn(self.dec_session.id, t_ids)
        self.assertIn(self.dec_task.id, t_ids)
        self.assertIn(self.dec_done_session.id, t_ids)
        self._assert_unrelated_preserved()

    # 2. Delete December study tasks only
    def test_02_delete_december_study_tasks_only(self):
        res = delete_planner_items_by_scope(self.db, {
            "start_date": "2026-12-01", "end_date": "2026-12-31",
            "item_types": ["study_task"], "include_completed": False,
        })
        self.assertTrue(res["success"])
        self.assertEqual(res["deleted_counts"]["study_task"], 1)
        self.assertEqual(res["deleted_counts"]["study_session"], 0)
        t_ids = {t.id for t in get_tasks(self.db)}
        self.assertNotIn(self.dec_task.id, t_ids)
        self.assertIn(self.dec_session.id, t_ids)
        self._assert_unrelated_preserved()

    # 3. Delete December fixed events only
    def test_03_delete_december_fixed_events_only(self):
        res = delete_planner_items_by_scope(self.db, {
            "start_date": "2026-12-01", "end_date": "2026-12-31",
            "item_types": ["fixed_event"], "include_completed": False,
        })
        self.assertTrue(res["success"])
        # Includes Dec OS Class + Dec Python Viva (fixed_commitments) + Python Dec 9 & DSA Dec 14 exams (course_exams)
        self.assertEqual(res["deleted_counts_by_table"]["fixed_commitments"], 2)
        self.assertEqual(res["deleted_counts_by_table"]["course_exams"], 2)
        self.assertEqual(res["deleted_counts_by_table"]["tasks"], 0)
        fc_ids = {fc.id for fc in get_fixed_commitments(self.db)}
        self.assertIn(self.dec_assign.id, fc_ids)  # assignment preserved when only fixed_event deleted
        t_ids = {t.id for t in get_tasks(self.db)}
        self.assertIn(self.dec_session.id, t_ids)
        self.assertIn(self.dec_task.id, t_ids)
        self._assert_unrelated_preserved()

    # 4, 5, 6, 7, 8, 9, 10, 11. Delete ALL December planner item types via AI commands + escalation
    def test_04_to_11_delete_all_december_items_and_preserve_everything_else(self):
        ai = AIService(api_key="")
        state = ConversationSessionState()

        # User runs: "I MEANT FOR DECEMBER REMOVE EVERYTHING"
        reply, prop, state = handle_conversation_turn(
            self.db, ai, state, [], "I MEANT FOR DECEMBER REMOVE EVERYTHING",
            {"today": self.today.isoformat(), "enrolled_courses": [{"name": "Python"}, {"name": "DSA"}], "tasks": [], "settings": {}},
            today=self.today,
        )
        self.assertEqual(state.state, ConversationState.AWAITING_CONFIRMATION)
        self.assertEqual(prop["intent"], "clear_planner_items")
        self.assertEqual(prop["deletion_scope"]["start_date"], "2026-12-01")
        self.assertEqual(prop["deletion_scope"]["end_date"], "2026-12-31")
        # 1 study_task + 1 study_session + 2 fixed_commitments(fixed) + 1 assignment + 2 course_exams = 7
        self.assertEqual(len(prop["proposed_deletes"]), 7)
        self.assertEqual(prop["counts_by_type"]["study_tasks"], 1)
        self.assertEqual(prop["counts_by_type"]["study_sessions"], 1)
        self.assertEqual(prop["counts_by_type"]["fixed_classes"], 1)
        self.assertEqual(prop["counts_by_type"]["examinations"], 3)  # Dec Python Viva + Py Dec 9 + DSA Dec 14
        self.assertEqual(prop["counts_by_type"]["assignment_deadlines"], 1)

        # User confirms: "Yes"
        reply_yes, _, state = handle_conversation_turn(
            self.db, ai, state, [], "Yes",
            {"today": self.today.isoformat(), "enrolled_courses": [], "tasks": [], "settings": {}},
            today=self.today,
        )
        self.assertEqual(state.state, ConversationState.IDLE)
        self.assertIn("Saved 7", reply_yes)

        # Verify ALL December non-done planner items are gone, while done session, Nov, Jan, courses, syllabi, marks, attendance, settings remain!
        t_ids = {t.id for t in get_tasks(self.db)}
        self.assertNotIn(self.dec_session.id, t_ids)
        self.assertNotIn(self.dec_task.id, t_ids)
        self.assertIn(self.dec_done_session.id, t_ids)
        fc_ids = {fc.id for fc in get_fixed_commitments(self.db)}
        self.assertNotIn(self.dec_fixed_class.id, fc_ids)
        self.assertNotIn(self.dec_fixed_exam.id, fc_ids)
        self.assertNotIn(self.dec_assign.id, fc_ids)
        self._assert_unrelated_preserved()

    # Escalation test: clear_study_sessions in Dec (if filtered) followed by "REMOVE FIXED ONES ALSO"
    def test_04b_remove_fixed_ones_also_preserves_december_scope(self):
        ai = AIService(api_key="")
        state = ConversationSessionState(
            last_deletion_scope={
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "item_types": ["study_task", "study_session"],
                "include_completed": False,
            }
        )
        _, prop, state = handle_conversation_turn(
            self.db, ai, state, [], "REMOVE FIXED ONES ALSO",
            {"today": self.today.isoformat(), "enrolled_courses": [], "tasks": [], "settings": {}},
            today=self.today,
        )
        self.assertEqual(state.state, ConversationState.AWAITING_CONFIRMATION)
        self.assertEqual(prop["deletion_scope"]["start_date"], "2026-12-01")
        self.assertEqual(prop["deletion_scope"]["end_date"], "2026-12-31")
        self.assertIn("fixed_event", prop["deletion_scope"]["item_types"])
        # Must NOT touch Nov 30 DSA Viva or Jan records
        tables_and_ids = {(d["source_table"], d["record_id"]) for d in prop["proposed_deletes"]}
        self.assertNotIn(("fixed_commitments", self.nov30_fc.id), tables_and_ids)
        self.assertNotIn(("fixed_commitments", self.jan_fc.id), tables_and_ids)
        self.assertIn(("fixed_commitments", self.dec_fixed_exam.id), tables_and_ids)

    # 12. Clearing syllabus topics does not delete study sessions
    def test_12_clearing_syllabus_does_not_delete_study_sessions(self):
        self.py.syllabus_topics_json = None
        self.db.commit()
        t_ids = {t.id for t in get_tasks(self.db)}
        self.assertIn(self.dec_session.id, t_ids)
        self.assertIn(self.dec_task.id, t_ids)

    # 13 & 14. Preview IDs match committed IDs & counts by database table
    def test_13_14_preview_ids_match_committed_ids_and_table_counts(self):
        prop = AdaptiveScheduler.propose_clear_planner_items(
            self.db, start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 31),
            item_types=["study_task", "study_session", "fixed_event", "assignment_deadline"],
        )
        preview_refs = {(d["source_table"], d["record_id"]) for d in prop["proposed_deletes"]}
        res = delete_planner_items_by_scope(self.db, prop["deletion_scope"], explicit_items=prop["proposed_deletes"])
        self.assertTrue(res["success"])
        self.assertEqual(res["deleted_counts_by_table"], {"tasks": 2, "fixed_commitments": 3, "course_exams": 2})

        hist = self.db.query(DeletionHistory).order_by(DeletionHistory.id.desc()).first()
        snap_refs = {(item["source_table"], item["record_id"]) for item in json.loads(hist.snapshot_json)}
        self.assertEqual(preview_refs, snap_refs)

    # 15. Atomic rollback after simulated database failure
    def test_15_atomic_rollback_on_simulated_failure(self):
        prop = AdaptiveScheduler.propose_clear_planner_items(
            self.db, start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 31),
            item_types=["study_task", "study_session", "fixed_event", "assignment_deadline"],
        )
        # Inject an invalid reference at the end to force mid-transaction failure after earlier db.delete calls
        corrupted_items = list(prop["proposed_deletes"]) + [
            {"item_type": "fixed_event", "source_table": "nonexistent_table", "record_id": 1, "title": "Boom"}
        ]
        res = delete_planner_items_by_scope(self.db, prop["deletion_scope"], explicit_items=corrupted_items)
        self.assertFalse(res["success"])
        # Verify ALL December records are completely intact!
        t_ids = {t.id for t in get_tasks(self.db)}
        fc_ids = {fc.id for fc in get_fixed_commitments(self.db)}
        self.assertIn(self.dec_session.id, t_ids)
        self.assertIn(self.dec_task.id, t_ids)
        self.assertIn(self.dec_fixed_class.id, fc_ids)
        self.assertIn(self.dec_fixed_exam.id, fc_ids)
        self.assertIn(self.dec_assign.id, fc_ids)
        self.db.refresh(self.py)
        self.assertEqual(self.py.exam_date, datetime.date(2026, 12, 9))
        self.assertEqual(self.db.query(DeletionHistory).count(), 0)

    # 16. Undo restores exact deleted records across tasks, fixed_commitments, and course_exams
    def test_16_undo_restores_all_deleted_tables(self):
        prop = AdaptiveScheduler.propose_clear_planner_items(
            self.db, start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 31),
            item_types=["study_task", "study_session", "fixed_event", "assignment_deadline"],
        )
        ok_commit, _, err = commit_schedule_proposal(self.db, prop)
        self.assertTrue(ok_commit, err)

        # Confirm everything in Dec (except done session) was cleared
        self.assertNotIn(self.dec_session.id, {t.id for t in get_tasks(self.db)})
        self.assertNotIn(self.dec_fixed_exam.id, {fc.id for fc in get_fixed_commitments(self.db)})
        self.db.refresh(self.py)
        self.assertIsNone(self.py.exam_date)

        # Undo via unified undo_last_reschedule -> restores ALL 3 tables!
        undone = undo_last_reschedule(self.db)
        self.assertTrue(undone)

        t_ids = {t.id for t in get_tasks(self.db)}
        fc_ids = {fc.id for fc in get_fixed_commitments(self.db)}
        self.assertIn(self.dec_session.id, t_ids)
        self.assertIn(self.dec_task.id, t_ids)
        self.assertIn(self.dec_fixed_class.id, fc_ids)
        self.assertIn(self.dec_fixed_exam.id, fc_ids)
        self.assertIn(self.dec_assign.id, fc_ids)
        self.db.refresh(self.py)
        self.db.refresh(self.dsa)
        self.assertEqual(self.py.exam_date, datetime.date(2026, 12, 9))
        self.assertEqual(self.dsa.exam_date, datetime.date(2026, 12, 14))


if __name__ == "__main__":
    unittest.main()

import unittest
import json
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base
from database.repositories import (
    create_course, create_note, get_notes, update_note, delete_note,
    record_quiz_attempt, get_quiz_attempts
)
from core.ai_service import AIService

class TestStudyTools(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()

        self.course = create_course(
            self.db,
            name="Data Structures & Algorithms",
            credits=4
        )

    def tearDown(self):
        self.db.close()

    def test_notes_crud_and_search(self):
        # 1. Create notes
        note1 = create_note(
            self.db,
            title="Binary Search Trees",
            content="# BST\nInvariants: left < node < right.",
            course_id=self.course.id,
            topic="BST"
        )
        note2 = create_note(
            self.db,
            title="Dynamic Programming",
            content="# DP\nOverlapping subproblems and optimal substructure.",
            course_id=self.course.id,
            topic="DP"
        )

        all_notes = get_notes(self.db)
        self.assertEqual(len(all_notes), 2)

        # 2. Search notes
        search_res = get_notes(self.db, search_query="substructure")
        self.assertEqual(len(search_res), 1)
        self.assertEqual(search_res[0].id, note2.id)

        # 3. Update note
        updated = update_note(self.db, note1.id, title="BST & AVL Trees")
        self.assertEqual(updated.title, "BST & AVL Trees")

        # 4. Delete note
        deleted = delete_note(self.db, note2.id)
        self.assertTrue(deleted)
        self.assertEqual(len(get_notes(self.db)), 1)

    def test_quiz_attempt_recording(self):
        questions = [
            {"question": "Q1", "options": ["A", "B", "C", "D"], "correct_answer": "A", "explanation": "Why A"},
            {"question": "Q2", "options": ["A", "B", "C", "D"], "correct_answer": "B", "explanation": "Why B"}
        ]
        attempt = record_quiz_attempt(
            self.db,
            course_id=self.course.id,
            topic="Algorithms",
            score=2,
            total_questions=2,
            questions_json=json.dumps(questions)
        )
        self.assertIsNotNone(attempt.id)
        self.assertEqual(attempt.score, 2)

        history = get_quiz_attempts(self.db, course_id=self.course.id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].topic, "Algorithms")

    def test_ai_service_notes_and_quiz_generation(self):
        ai = AIService(api_key="") # Unconfigured test verifies offline fallback safety
        
        # Notes generation
        notes_md, err = ai.generate_notes("Data Structures", "Hash Tables", "Detailed")
        self.assertIsNotNone(notes_md)
        self.assertIn("Hash Tables", notes_md)
        self.assertIn("Complexity", notes_md)

        # Quiz generation for counts 3, 5, 10
        for count in [3, 5, 10]:
            questions, err = ai.generate_quiz("Data Structures", "Heaps", num_questions=count)
            self.assertIsNotNone(questions)
            self.assertEqual(len(questions), count)
            for q in questions:
                self.assertIn("question", q)
                self.assertEqual(len(q["options"]), 4)
                self.assertIn("correct_answer", q)
                self.assertIn("explanation", q)

if __name__ == "__main__":
    unittest.main()

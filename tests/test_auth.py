import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.auth import (
    authenticate_by_remember_token,
    authenticate_user,
    get_legacy_workspace_summary,
    logout_user,
    register_user,
    reset_local_password,
    verify_password,
)
from database.models import Base, Course, Profile


def _make_memory_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    db.add(Profile(name="Student"))
    db.commit()
    return db


class TestUniPilotAuth(unittest.TestCase):
    def test_register_and_salted_hash(self):
        db = _make_memory_session()
        ok, user, token, err = register_user(
            db,
            full_name="Jacinta Joseph",
            email="Jacinta@ChristUniversity.in",
            password="strongpassword123",
            degree_semester="MCA / Semester 3",
            remember_me=True,
        )
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertIsNotNone(user)
        self.assertIsNotNone(token)
        self.assertEqual(user.email, "jacinta@christuniversity.in")
        self.assertNotEqual(user.password_hash, "strongpassword123")
        self.assertTrue(verify_password("strongpassword123", user.password_hash, user.password_salt))

        # Duplicate email blocked
        ok_dup, _, _, err_dup = register_user(
            db,
            full_name="Other",
            email="jacinta@christuniversity.in",
            password="anotherpassword",
        )
        self.assertFalse(ok_dup)
        self.assertIn("already exists", err_dup)

    def test_authenticate_and_remember_token_logout(self):
        db = _make_memory_session()
        register_user(db, "Jacinta", "jacinta@uni.edu", "secret99", remember_me=False)

        ok_bad, _, _, err_bad = authenticate_user(db, "jacinta@uni.edu", "wrongpw", remember_me=True)
        self.assertFalse(ok_bad)
        self.assertIn("Invalid", err_bad)

        ok, user, raw_tok, err = authenticate_user(db, "jacinta@uni.edu", "secret99", remember_me=True)
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertIsNotNone(raw_tok)

        restored = authenticate_by_remember_token(db, raw_tok)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.id, user.id)

        logout_user(db, user.id)
        self.assertIsNone(authenticate_by_remember_token(db, raw_tok))

    def test_reset_password_verification(self):
        db = _make_memory_session()
        register_user(db, "Jacinta Joseph", "jacinta@uni.edu", "oldpass123")

        ok_wrong, err_wrong = reset_local_password(db, "jacinta@uni.edu", "Wrong Person", "newpass456")
        self.assertFalse(ok_wrong)
        self.assertIn("No matching account", err_wrong)

        ok_reset, err_reset = reset_local_password(db, "jacinta@uni.edu", "jacinta joseph", "newpass456")
        self.assertTrue(ok_reset)
        self.assertIsNone(err_reset)

        ok_old, _, _, _ = authenticate_user(db, "jacinta@uni.edu", "oldpass123")
        self.assertFalse(ok_old)
        ok_new, _, _, _ = authenticate_user(db, "jacinta@uni.edu", "newpass456")
        self.assertTrue(ok_new)

    def test_ist_timezone_formatting(self):
        import datetime
        from core.timezone_utils import format_ist
        utc_dt = datetime.datetime(2026, 12, 3, 19, 25, 0)
        self.assertEqual(format_ist(utc_dt, fmt="%d %b %Y, %I:%M %p IST"), "04 Dec 2026, 12:55 AM IST")

    def test_legacy_workspace_claiming_and_multi_user_isolation(self):
        db = _make_memory_session()
        db.add(Course(name="DSA", credits=4))
        db.commit()

        summary_before = get_legacy_workspace_summary(db)
        self.assertTrue(summary_before["has_legacy_data"])
        self.assertFalse(summary_before["already_claimed"])
        self.assertEqual(summary_before["courses"], 1)

        ok1, u1, _, _ = register_user(db, "Jacinta", "jacinta@christ.in", "pass1234", claim_legacy_data=True, allocate_isolated_db=False)
        self.assertTrue(ok1)
        self.assertTrue(u1.is_legacy_owner)
        self.assertIsNone(u1.workspace_db_path)

        summary_after = get_legacy_workspace_summary(db)
        self.assertTrue(summary_after["already_claimed"])
        self.assertEqual(summary_after["owner_email"], "jacinta@christ.in")

        ok2, u2, _, _ = register_user(db, "Another Student", "other@christ.in", "pass5678", claim_legacy_data=True, allocate_isolated_db=False)
        self.assertTrue(ok2)
        self.assertFalse(u2.is_legacy_owner)

    def test_per_student_isolated_sqlite_workspaces_and_session_clear(self):
        import os
        import tempfile
        from core.auth import _seed_isolated_workspace, clear_workspace_session_state
        from database.db import get_db_session, set_active_workspace_db
        from database.repositories import create_course, get_courses, get_profile

        with tempfile.TemporaryDirectory() as tmpdir:
            ws_a = os.path.join(tmpdir, "student_a.db")
            ws_b = os.path.join(tmpdir, "student_b.db")
            _seed_isolated_workspace(ws_a, "Student Alpha", "MCA / Sem 1")
            _seed_isolated_workspace(ws_b, "Student Beta", "BTech / Sem 3")

            try:
                set_active_workspace_db(ws_a)
                with get_db_session() as db_a:
                    create_course(db_a, name="Alpha Cryptography", credits=4)
                    self.assertEqual([c.name for c in get_courses(db_a)], ["Alpha Cryptography"])
                    self.assertEqual(get_profile(db_a).name, "Student Alpha")

                set_active_workspace_db(ws_b)
                with get_db_session() as db_b:
                    self.assertEqual(get_courses(db_b), [])
                    self.assertEqual(get_profile(db_b).name, "Student Beta")
                    create_course(db_b, name="Beta Fluid Mechanics", credits=3)
                    self.assertEqual([c.name for c in get_courses(db_b)], ["Beta Fluid Mechanics"])

                # Switch back to Student A -> Beta's course must not appear
                set_active_workspace_db(ws_a)
                with get_db_session() as db_a2:
                    self.assertEqual([c.name for c in get_courses(db_a2)], ["Alpha Cryptography"])
            finally:
                set_active_workspace_db(None)

        fake_sess = {"authenticated": True, "auth_user": {"id": 1}, "dash_ai_brief": "Secret", "planner_selected_event": {"id": 9}}
        clear_workspace_session_state(fake_sess, keep_auth=False)
        self.assertEqual(fake_sess, {})


if __name__ == "__main__":
    unittest.main()

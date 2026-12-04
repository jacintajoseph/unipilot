import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

from config import CHRIST_MCA_GRADE_SCALE_4PT, DEFAULT_ASSESSMENT_WEIGHTS
from database.db import _get_workspace_factory
from database.models import Course, MarkEntry, Note, Profile, Setting, Task, UserAccount


_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_PBKDF2_ITERATIONS = 200_000


def normalize_email(email: str) -> str:
    return str(email or "").strip().lower()


def validate_email(email: str) -> Tuple[bool, Optional[str]]:
    norm = normalize_email(email)
    if not norm or not _EMAIL_RE.match(norm):
        return False, "Please enter a valid university email address."
    return True, None


def validate_password_strength(password: str) -> Tuple[bool, Optional[str]]:
    pw = str(password or "")
    if len(pw) < 6:
        return False, "Password must be at least 6 characters long."
    return True, None


def hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    salt_bytes = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, _PBKDF2_ITERATIONS)
    return digest.hex(), salt_bytes.hex()


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    if not password or not expected_hash or not salt_hex:
        return False
    computed_hash, _ = hash_password(password, salt_hex=salt_hex)
    return hmac.compare_digest(computed_hash, expected_hash)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _parse_degree_semester(degree_semester: Optional[str]) -> Tuple[str, str]:
    if not degree_semester or not degree_semester.strip():
        return "", ""
    parts = [p.strip() for p in re.split(r"[/,|•\-]+", degree_semester.strip(), maxsplit=1) if p.strip()]
    prog = parts[0] if parts else ""
    sem = parts[1] if len(parts) > 1 else ""
    return prog, sem


def _sync_profile_fields(profile: Profile, full_name: str, degree_semester: Optional[str] = None) -> None:
    if not profile.name or profile.name.strip().lower() in ("", "student"):
        profile.name = full_name.strip()
    prog, sem = _parse_degree_semester(degree_semester)
    if prog and not (profile.programme or "").strip():
        profile.programme = prog
    if sem and not (profile.semester or "").strip():
        profile.semester = sem


def _seed_isolated_workspace(workspace_db_path: str, full_name: str, degree_semester: Optional[str] = None) -> None:
    factory = _get_workspace_factory(workspace_db_path)
    ws_db = factory()
    try:
        if ws_db.query(Profile).first() is None:
            prog, sem = _parse_degree_semester(degree_semester)
            ws_db.add(Profile(name=full_name.strip(), programme=prog, semester=sem))
        if ws_db.query(Setting).first() is None:
            ws_db.add(
                Setting(
                    cgpa_scale=4.0,
                    grade_table_json=json.dumps(CHRIST_MCA_GRADE_SCALE_4PT),
                    assessment_weights_json=json.dumps(DEFAULT_ASSESSMENT_WEIGHTS),
                )
            )
        ws_db.commit()
    finally:
        ws_db.close()


def get_legacy_workspace_summary(db: Session) -> Dict[str, Any]:
    """Inspect existing pre-login workspace data and whether an account already owns it."""
    owner = db.query(UserAccount).filter(UserAccount.is_legacy_owner == True).first()  # noqa: E712
    profile = db.query(Profile).first()
    course_cnt = db.query(Course).count()
    task_cnt = db.query(Task).count()
    mark_cnt = db.query(MarkEntry).count()
    note_cnt = db.query(Note).count()
    has_data = bool(course_cnt or task_cnt or mark_cnt or note_cnt)
    return {
        "has_legacy_data": has_data,
        "already_claimed": owner is not None,
        "owner_email": owner.email if owner else None,
        "profile_name": profile.name if (profile and profile.name) else "Student",
        "courses": course_cnt,
        "tasks": task_cnt,
        "marks": mark_cnt,
        "notes": note_cnt,
    }


def register_user(
    db: Session,
    full_name: str,
    email: str,
    password: str,
    degree_semester: Optional[str] = None,
    remember_me: bool = True,
    claim_legacy_data: bool = True,
    allocate_isolated_db: bool = True,
) -> Tuple[bool, Optional[UserAccount], Optional[str], Optional[str]]:
    """
    Create a new local UniPilot user with salted PBKDF2-HMAC-SHA256 credentials.
    If legacy workspace data is unclaimed and `claim_legacy_data=True`, matches the existing data
    in the primary DB to this account; otherwise provisions a clean per-user SQLite workspace.
    Returns (ok, user, raw_remember_token, error_message).
    """
    clean_name = str(full_name or "").strip()
    if not clean_name:
        return False, None, None, "Full Name is required."

    ok_em, em_err = validate_email(email)
    if not ok_em:
        return False, None, None, em_err

    ok_pw, pw_err = validate_password_strength(password)
    if not ok_pw:
        return False, None, None, pw_err

    norm_email = normalize_email(email)
    existing = db.query(UserAccount).filter(UserAccount.email == norm_email).first()
    if existing is not None:
        return False, None, None, "An account with this email already exists. Please sign in."

    legacy_owner_exists = db.query(UserAccount).filter(UserAccount.is_legacy_owner == True).first() is not None  # noqa: E712
    claim_primary = bool(claim_legacy_data and not legacy_owner_exists)

    pw_hash, pw_salt = hash_password(password)
    raw_token = secrets.token_urlsafe(32) if remember_me else None
    token_hash = hash_token(raw_token) if raw_token else None

    user = UserAccount(
        email=norm_email,
        full_name=clean_name,
        degree_semester=(degree_semester or "").strip() or None,
        password_hash=pw_hash,
        password_salt=pw_salt,
        auth_provider="local",
        is_legacy_owner=claim_primary,
        workspace_db_path=None,
        remember_token_hash=token_hash,
        last_login_at=datetime.datetime.utcnow(),
    )
    db.add(user)
    db.flush()

    if claim_primary:
        profile = db.query(Profile).first()
        if profile is not None:
            _sync_profile_fields(profile, clean_name, degree_semester)
    elif allocate_isolated_db:
        ws_rel_path = f"data/workspaces/user_{user.id}.db"
        user.workspace_db_path = ws_rel_path
        _seed_isolated_workspace(ws_rel_path, clean_name, degree_semester)

    db.commit()
    db.refresh(user)
    return True, user, raw_token, None


def authenticate_user(
    db: Session,
    email: str,
    password: str,
    remember_me: bool = False,
) -> Tuple[bool, Optional[UserAccount], Optional[str], Optional[str]]:
    """
    Verify email + password against SQLite UserAccount store.
    Returns (ok, user, raw_remember_token, error_message).
    """
    norm_email = normalize_email(email)
    if not norm_email or not password:
        return False, None, None, "Please enter both your email and password."

    user = db.query(UserAccount).filter(UserAccount.email == norm_email).first()
    if user is None or not verify_password(password, user.password_hash, user.password_salt):
        return False, None, None, "Invalid university email or password."

    raw_token = secrets.token_urlsafe(32) if remember_me else None
    user.remember_token_hash = hash_token(raw_token) if raw_token else None
    user.last_login_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(user)
    return True, user, raw_token, None


def authenticate_by_remember_token(db: Session, raw_token: str) -> Optional[UserAccount]:
    if not raw_token or not str(raw_token).strip():
        return None
    t_hash = hash_token(str(raw_token).strip())
    return db.query(UserAccount).filter(UserAccount.remember_token_hash == t_hash).first()


def reset_local_password(
    db: Session,
    email: str,
    full_name: str,
    new_password: str,
) -> Tuple[bool, Optional[str]]:
    """
    Reset password for a local account after matching both registered email and full name.
    """
    norm_email = normalize_email(email)
    clean_name = " ".join(str(full_name or "").strip().lower().split())
    user = db.query(UserAccount).filter(UserAccount.email == norm_email).first()
    if user is None or " ".join(user.full_name.strip().lower().split()) != clean_name:
        return False, "No matching account found for that email and full name."

    ok_pw, pw_err = validate_password_strength(new_password)
    if not ok_pw:
        return False, pw_err

    pw_hash, pw_salt = hash_password(new_password)
    user.password_hash = pw_hash
    user.password_salt = pw_salt
    user.remember_token_hash = None
    db.commit()
    return True, None


def logout_user(db: Session, user_id: Optional[int]) -> None:
    if user_id is None:
        return
    user = db.query(UserAccount).filter(UserAccount.id == int(user_id)).first()
    if user is not None:
        user.remember_token_hash = None
        db.commit()


def clear_workspace_session_state(session_state: Any, keep_auth: bool = False) -> None:
    """Clear workspace UI caches so switching student accounts never leaks data across sessions."""
    preserved = {"authenticated", "auth_user"} if keep_auth else set()
    for key in list(session_state.keys()):
        if key not in preserved:
            del session_state[key]

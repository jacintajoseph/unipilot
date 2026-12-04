import csv
import datetime
import io
import json
import math
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple, Union

from sqlalchemy.orm import Session

from core.grades import normalize_assessment_type
from database.models import Course, CourseAlias


def _norm(value: Optional[str]) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip().rstrip("%").strip()
    if not s:
        return None
    try:
        num = float(s)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return num


class PortalAttendanceSyncService:
    """
    Authorized attendance synchronization for Christ University MCA subjects.

    Note on portal architecture:
    Christ University's Knowledge Pro (KP) portal (`kp.christuniversity.in`) does not expose a
    public developer REST API with token-based OAuth out of the box. Therefore, UniPilot supports:
      1. Authorized JSON/REST endpoint sync (`UNIPILOT_PORTAL_ATTENDANCE_URL` + optional runtime
         Bearer token or session cookie — never storing plaintext university passwords).
      2. Authorized CSV import fallback exported from the university portal or grade sheet.
      3. Syncing from UniPilot's local tracked `attended_classes / held_classes` counters for
         eligible Theory & Hybrid / Lab courses.
      4. Explicit manual `/5` override stored separately from portal-synced data.

    Practical courses always have 0% attendance weightage and are excluded from fetching and marks
    allocation. Failed sync requests always preserve the last valid attendance values.
    """

    @staticmethod
    def _build_course_lookup(db: Session) -> Dict[str, Any]:
        courses: List[Course] = db.query(Course).order_by(Course.id.asc()).all()
        aliases: List[CourseAlias] = db.query(CourseAlias).all()

        by_code: Dict[str, Course] = {}
        by_name: Dict[str, Course] = {}
        for c in courses:
            code_norm = _norm(getattr(c, "course_code", None))
            if code_norm:
                by_code[code_norm] = c
            name_norm = _norm(c.name)
            if name_norm:
                by_name[name_norm] = c

        by_alias: Dict[str, Course] = {}
        course_by_id = {c.id: c for c in courses}
        for al in aliases:
            al_norm = _norm(al.alias)
            if al_norm and al.course_id in course_by_id:
                by_alias[al_norm] = course_by_id[al.course_id]

        return {
            "courses": courses,
            "by_code": by_code,
            "by_name": by_name,
            "by_alias": by_alias,
        }

    @staticmethod
    def _match_course(
        lookup: Dict[str, Any],
        course_code: Optional[str] = None,
        course_name: Optional[str] = None,
    ) -> Optional[Course]:
        # Priority 1: unique course code / identifier
        code_norm = _norm(course_code)
        if code_norm and code_norm in lookup["by_code"]:
            return lookup["by_code"][code_norm]

        # Priority 2: exact subject name
        name_norm = _norm(course_name)
        if name_norm and name_norm in lookup["by_name"]:
            return lookup["by_name"][name_norm]

        # Priority 3: registered alias (either code or name)
        if code_norm and code_norm in lookup["by_alias"]:
            return lookup["by_alias"][code_norm]
        if name_norm and name_norm in lookup["by_alias"]:
            return lookup["by_alias"][name_norm]

        return None

    @staticmethod
    def _extract_pct_from_record(record: Dict[str, Any]) -> Tuple[Optional[float], Optional[str]]:
        for key in ("attendance_pct", "attendance_percentage", "percentage", "attendance", "pct"):
            if key in record and record[key] is not None and str(record[key]).strip() != "":
                val = _parse_float(record[key])
                if val is None or val < 0.0 or val > 100.0:
                    return None, f"Invalid attendance percentage '{record[key]}' (must be 0-100)."
                return round(val, 2), None

        attended = None
        conducted = None
        for key in ("attended", "classes_attended", "present"):
            if key in record and record[key] is not None and str(record[key]).strip() != "":
                attended = _parse_float(record[key])
                break
        for key in ("conducted", "held", "total", "classes_conducted", "classes_held"):
            if key in record and record[key] is not None and str(record[key]).strip() != "":
                conducted = _parse_float(record[key])
                break

        if attended is not None and conducted is not None:
            if conducted <= 0 or attended < 0 or attended > conducted:
                return None, f"Invalid attended/conducted counts ({attended}/{conducted})."
            return round((attended / conducted) * 100.0, 2), None

        return None, "Missing attendance_pct or attended/conducted fields."

    @classmethod
    def _apply_records(
        cls,
        db: Session,
        records: List[Dict[str, Any]],
        source_label: str,
    ) -> Dict[str, Any]:
        lookup = cls._build_course_lookup(db)
        now = datetime.datetime.utcnow()

        validated_updates: List[Tuple[Course, float]] = []
        skipped_practical: List[str] = []
        unmatched: List[str] = []
        errors: List[str] = []

        for idx, rec in enumerate(records, start=1):
            code = (
                rec.get("course_code")
                or rec.get("subject_code")
                or rec.get("code")
                or rec.get("id")
            )
            name = (
                rec.get("course_name")
                or rec.get("subject_name")
                or rec.get("subject")
                or rec.get("course")
                or rec.get("name")
            )
            course = cls._match_course(lookup, course_code=code, course_name=name)
            label = f"{code or ''} {name or ''}".strip() or f"Row {idx}"
            if course is None:
                unmatched.append(label)
                continue

            atype = normalize_assessment_type(getattr(course, "assessment_type", "Theory"))
            if atype == "Practical":
                skipped_practical.append(course.name)
                continue

            pct, err = cls._extract_pct_from_record(rec)
            if err is not None or pct is None:
                errors.append(f"{course.name}: {err}")
                continue

            validated_updates.append((course, pct))

        if not validated_updates:
            return {
                "success": False,
                "status": "no_updates",
                "error": (
                    errors[0]
                    if errors
                    else "No eligible Theory or Hybrid / Lab courses matched the provided attendance records."
                ),
                "updated": 0,
                "skipped_practical": skipped_practical,
                "unmatched": unmatched,
                "errors": errors,
                "synced_at": None,
                "preserved_previous": True,
            }

        try:
            updated_courses: List[str] = []
            for course, pct in validated_updates:
                course.portal_attendance_pct = float(pct)
                course.attendance_sync_source = source_label
                course.attendance_synced_at = now
                updated_courses.append(course.name)
            db.commit()
            return {
                "success": True,
                "status": "ok",
                "error": None,
                "updated": len(updated_courses),
                "updated_courses": updated_courses,
                "skipped_practical": skipped_practical,
                "unmatched": unmatched,
                "errors": errors,
                "synced_at": now,
                "source": source_label,
                "preserved_previous": False,
            }
        except Exception as exc:
            db.rollback()
            return {
                "success": False,
                "status": "db_error",
                "error": f"Failed saving synced attendance: {exc}. Preserved last valid data.",
                "updated": 0,
                "skipped_practical": skipped_practical,
                "unmatched": unmatched,
                "errors": errors,
                "synced_at": None,
                "preserved_previous": True,
            }

    @classmethod
    def sync_from_authorized_api(
        cls,
        db: Session,
        api_url: Optional[str] = None,
        bearer_token: Optional[str] = None,
        session_cookie: Optional[str] = None,
        timeout: int = 10,
    ) -> Dict[str, Any]:
        """
        Fetch subject-wise attendance from an authorized KP / portal attendance endpoint.
        Never reads or stores plaintext university passwords.
        Preserves previous valid attendance values on auth expiry, network failure, or invalid data.
        """
        url = (api_url or os.environ.get("UNIPILOT_PORTAL_ATTENDANCE_URL", "")).strip()
        if not url:
            return {
                "success": False,
                "status": "not_configured",
                "error": (
                    "No authorized portal attendance endpoint is configured "
                    "(UNIPILOT_PORTAL_ATTENDANCE_URL). Use Sync from Tracked Attendance or Manual Override instead."
                ),
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        if not (url.startswith("https://") or url.startswith("http://localhost") or url.startswith("http://127.0.0.1")):
            return {
                "success": False,
                "status": "invalid_url",
                "error": "Portal attendance URL must use https:// (or localhost for local authorized proxy).",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        headers = {"Accept": "application/json", "User-Agent": "UniPilot-Academic-OS/1.0"}
        token = (bearer_token or os.environ.get("UNIPILOT_PORTAL_TOKEN", "")).strip()
        cookie = (session_cookie or os.environ.get("UNIPILOT_PORTAL_COOKIE", "")).strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if cookie:
            headers["Cookie"] = cookie

        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status_code = getattr(resp, "status", 200)
                if status_code >= 400:
                    return {
                        "success": False,
                        "status": f"http_{status_code}",
                        "error": f"Portal returned HTTP {status_code}. Preserved last valid attendance data.",
                        "updated": 0,
                        "skipped_practical": [],
                        "unmatched": [],
                        "errors": [],
                        "synced_at": None,
                        "preserved_previous": True,
                    }
                raw_body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status = "auth_expired" if exc.code in (401, 403) else f"http_{exc.code}"
            msg = (
                f"Portal session expired or unauthorized (HTTP {exc.code}). Re-authenticate and retry; previous attendance preserved."
                if exc.code in (401, 403)
                else f"Portal request failed with HTTP {exc.code}. Previous attendance preserved."
            )
            return {
                "success": False,
                "status": status,
                "error": msg,
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return {
                "success": False,
                "status": "network_error",
                "error": f"Unable to reach portal attendance endpoint ({exc}). Preserved last valid attendance data.",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            return {
                "success": False,
                "status": "invalid_payload",
                "error": "Portal returned non-JSON response (possible session redirect/expiry). Preserved last valid attendance data.",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        records: Optional[List[Dict[str, Any]]] = None
        if isinstance(payload, list):
            records = [r for r in payload if isinstance(r, dict)]
        elif isinstance(payload, dict):
            for key in ("subjects", "courses", "attendance", "data", "records"):
                if isinstance(payload.get(key), list):
                    records = [r for r in payload[key] if isinstance(r, dict)]
                    break

        if records is None:
            return {
                "success": False,
                "status": "invalid_payload",
                "error": "Unexpected portal JSON structure. Preserved last valid attendance data.",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        return cls._apply_records(db, records, source_label="portal_sync")

    @classmethod
    def import_attendance_from_csv(cls, db: Session, csv_content: Union[str, bytes]) -> Dict[str, Any]:
        """
        Parse CSV exported from portal or user spreadsheet and sync attendance for eligible courses.
        """
        if isinstance(csv_content, bytes):
            text = csv_content.decode("utf-8-sig", errors="replace")
        else:
            text = str(csv_content or "").lstrip("\ufeff")

        if not text.strip():
            return {
                "success": False,
                "status": "empty_csv",
                "error": "CSV input is empty. Preserved existing attendance data.",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            return {
                "success": False,
                "status": "invalid_csv",
                "error": "CSV file has no header row.",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        records: List[Dict[str, Any]] = []
        for row in reader:
            normalized_row = {_norm(k).replace(" ", "_"): v for k, v in row.items() if k is not None}
            records.append(normalized_row)

        if not records:
            return {
                "success": False,
                "status": "empty_csv",
                "error": "CSV file contains zero data rows.",
                "updated": 0,
                "skipped_practical": [],
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

        return cls._apply_records(db, records, source_label="csv_import")

    @classmethod
    def sync_from_local_attendance_counters(cls, db: Session) -> Dict[str, Any]:
        """
        Sync attendance % into marks calculation from tracked `Course.attended_classes / held_classes`
        ONLY for eligible Theory and Hybrid / Lab courses (`held_classes > 0`).
        """
        courses: List[Course] = db.query(Course).order_by(Course.id.asc()).all()
        now = datetime.datetime.utcnow()
        updated_courses: List[str] = []
        skipped_practical: List[str] = []
        no_data: List[str] = []

        try:
            for c in courses:
                atype = normalize_assessment_type(getattr(c, "assessment_type", "Theory"))
                if atype == "Practical":
                    skipped_practical.append(c.name)
                    continue
                held = int(getattr(c, "held_classes", 0) or 0)
                attended = int(getattr(c, "attended_classes", 0) or 0)
                if held <= 0:
                    no_data.append(c.name)
                    continue
                pct = round(max(0.0, min(100.0, (attended / held) * 100.0)), 2)
                c.portal_attendance_pct = pct
                c.attendance_sync_source = "local_counter"
                c.attendance_synced_at = now
                updated_courses.append(c.name)
            if not updated_courses:
                db.rollback()
                return {
                    "success": False,
                    "status": "no_data",
                    "error": "No eligible Theory or Hybrid / Lab courses have tracked held classes (> 0).",
                    "updated": 0,
                    "skipped_practical": skipped_practical,
                    "unmatched": no_data,
                    "errors": [],
                    "synced_at": None,
                    "preserved_previous": True,
                }
            db.commit()
            return {
                "success": True,
                "status": "ok",
                "error": None,
                "updated": len(updated_courses),
                "updated_courses": updated_courses,
                "skipped_practical": skipped_practical,
                "unmatched": no_data,
                "errors": [],
                "synced_at": now,
                "source": "local_counter",
                "preserved_previous": False,
            }
        except Exception as exc:
            db.rollback()
            return {
                "success": False,
                "status": "db_error",
                "error": f"Failed syncing local attendance counters: {exc}",
                "updated": 0,
                "skipped_practical": skipped_practical,
                "unmatched": [],
                "errors": [],
                "synced_at": None,
                "preserved_previous": True,
            }

    @staticmethod
    def set_manual_attendance_override(
        db: Session,
        course_id: int,
        marks_out_of_5: Optional[float],
    ) -> Optional[Course]:
        course = db.query(Course).filter(Course.id == course_id).first()
        if not course:
            return None
        if normalize_assessment_type(getattr(course, "assessment_type", "Theory")) == "Practical":
            course.attendance_marks_override = None
            db.commit()
            db.refresh(course)
            return course

        if marks_out_of_5 is None:
            course.attendance_marks_override = None
        else:
            val = float(marks_out_of_5)
            if val < 0.0 or val > 5.0:
                raise ValueError("Manual attendance marks override must be between 0 and 5.")
            course.attendance_marks_override = round(val, 2)
        db.commit()
        db.refresh(course)
        return course

    @staticmethod
    def get_last_sync_status(courses: List[Course]) -> Dict[str, Any]:
        eligible = [
            c for c in courses
            if normalize_assessment_type(getattr(c, "assessment_type", "Theory")) != "Practical"
        ]
        synced = [c for c in eligible if getattr(c, "portal_attendance_pct", None) is not None]
        overridden = [c for c in eligible if getattr(c, "attendance_marks_override", None) is not None]
        timestamps = [c.attendance_synced_at for c in synced if getattr(c, "attendance_synced_at", None) is not None]
        last_synced_at = max(timestamps) if timestamps else None
        last_source = None
        if last_synced_at is not None:
            latest_course = max(
                (c for c in synced if c.attendance_synced_at is not None),
                key=lambda x: x.attendance_synced_at,
                default=None,
            )
            if latest_course is not None:
                last_source = latest_course.attendance_sync_source
        return {
            "eligible_count": len(eligible),
            "synced_count": len(synced),
            "overridden_count": len(overridden),
            "last_synced_at": last_synced_at,
            "last_source": last_source,
        }

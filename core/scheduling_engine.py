import datetime
import json
import math
from typing import List, Dict, Any, Optional, Tuple, Set

from database.repositories import (
    get_courses, get_tasks, get_settings, get_marks_for_course,
    get_fixed_commitments, backup_tasks_state, update_task
)
from core.attendance import calculate_attendance_percentage
from core.grades import calculate_course_percentage
from config import DEFAULT_ASSESSMENT_WEIGHTS


# Configurable weights matching Section 3 formula (sum = 1.00)
DEFAULT_PRIORITY_WEIGHTS: Dict[str, float] = {
    "exam_urgency": 0.30,
    "topic_importance": 0.25,
    "difficulty": 0.15,
    "incompletion_overdue": 0.15,
    "revision_urgency": 0.10,
    "academic_risk": 0.05,
}


def _hhmm_to_min(hhmm: Optional[str]) -> Optional[int]:
    if not hhmm or ":" not in str(hhmm):
        return None
    try:
        parts = str(hhmm).strip().split(":")
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return None


def _min_to_hhmm(minutes: int) -> str:
    minutes = max(0, min(23 * 60 + 59, int(minutes)))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


class AdaptiveScheduler:
    """
    Pure deterministic Python scheduling and adaptive rescheduling engine.
    Gemini AI is strictly prohibited from generating timetables or mutating SQLite;
    it only extracts structured intent parameters which this engine processes.
    """

    @staticmethod
    def compute_topic_priority(
        topic: Dict[str, Any],
        course_exam_date: Optional[datetime.date] = None,
        assignment_deadline: Optional[datetime.date] = None,
        reference_date: Optional[datetime.date] = None,
        is_overdue: bool = False,
        is_revision_mode: bool = False,
        academic_risk_score: float = 25.0,
        weights: Optional[Dict[str, float]] = None
    ) -> Tuple[float, Dict[str, float]]:
        """
        Calculates deterministic 0-100 Topic Priority Score:

            Priority =
                0.30 * Exam Urgency
              + 0.25 * Topic Importance
              + 0.15 * Difficulty
              + 0.15 * Incompletion / Overdue Score
              + 0.10 * Revision Urgency
              + 0.05 * Academic Risk

        All 6 factors are normalized to [0.0, 100.0].
        Returns (priority_score, breakdown_dict).
        """
        if reference_date is None:
            reference_date = datetime.date.today()
        w = weights or DEFAULT_PRIORITY_WEIGHTS

        # 1. Exam / Deadline Urgency (0 - 100)
        nearest_deadline = course_exam_date
        if assignment_deadline and (nearest_deadline is None or assignment_deadline < nearest_deadline):
            nearest_deadline = assignment_deadline

        if nearest_deadline:
            days_left = (nearest_deadline - reference_date).days
            if days_left <= 1:
                exam_urgency = 100.0
            elif days_left <= 3:
                exam_urgency = 94.0
            elif days_left <= 7:
                exam_urgency = 84.0
            elif days_left <= 14:
                exam_urgency = 68.0
            elif days_left <= 30:
                exam_urgency = 45.0
            else:
                exam_urgency = max(15.0, 100.0 - (days_left * 1.4))
        else:
            exam_urgency = 25.0

        # 2. Topic Importance (0 - 100)
        raw_imp = topic.get("importance")
        if isinstance(raw_imp, (int, float)):
            importance_score = max(0.0, min(100.0, float(raw_imp)))
        else:
            imp_map = {"high": 92.0, "critical": 100.0, "medium": 60.0, "low": 30.0}
            imp_key = str(raw_imp or topic.get("priority", "medium")).strip().lower()
            importance_score = imp_map.get(imp_key, 60.0)
        if topic.get("is_exam_important"):
            importance_score = min(100.0, importance_score + 15.0)

        # 3. Difficulty (0 - 100)
        diff_map = {"hard": 90.0, "medium": 60.0, "easy": 30.0}
        diff_key = str(topic.get("difficulty", "medium")).strip().lower()
        difficulty_score = diff_map.get(diff_key, 60.0)

        # 4. Incompletion / Overdue Score (0 - 100)
        is_completed = bool(topic.get("completed", False))
        has_partial = float(topic.get("completed_minutes", 0) or 0) > 0
        if is_completed:
            incompletion_score = 0.0
        elif is_overdue:
            incompletion_score = 100.0
        elif has_partial:
            incompletion_score = 88.0
        else:
            incompletion_score = 70.0

        # 5. Revision Urgency (0 - 100)
        needs_rev = bool(topic.get("needs_revision", False))
        if is_revision_mode:
            revision_urgency = 95.0 if (needs_rev or is_completed) else 75.0
        elif needs_rev:
            revision_urgency = 90.0
        elif course_exam_date and (course_exam_date - reference_date).days <= 5:
            revision_urgency = 75.0
        else:
            revision_urgency = 20.0

        # 6. Academic Risk (0 - 100)
        risk_score = max(0.0, min(100.0, float(academic_risk_score)))

        total = (
            w["exam_urgency"] * exam_urgency
            + w["topic_importance"] * importance_score
            + w["difficulty"] * difficulty_score
            + w["incompletion_overdue"] * incompletion_score
            + w["revision_urgency"] * revision_urgency
            + w["academic_risk"] * risk_score
        )
        breakdown = {
            "exam_urgency": round(exam_urgency, 1),
            "topic_importance": round(importance_score, 1),
            "difficulty": round(difficulty_score, 1),
            "incompletion_overdue": round(incompletion_score, 1),
            "revision_urgency": round(revision_urgency, 1),
            "academic_risk": round(risk_score, 1),
        }
        return round(total, 2), breakdown

    @staticmethod
    def _compute_course_academic_risk(db, course, overall_cutoff: float, weights: Dict[str, float]) -> float:
        """Computes 0-100 academic risk from real attendance and marks data in SQLite."""
        risk = 20.0
        c_cut = float(course.cutoff_pct or overall_cutoff)
        att_pct = calculate_attendance_percentage(course.attended_classes, course.held_classes)
        if att_pct < c_cut:
            risk += 45.0
        elif att_pct < c_cut + 5.0:
            risk += 20.0

        marks = get_marks_for_course(db, course.id)
        _, all_pct = calculate_course_percentage(marks, weights)
        if all_pct is not None:
            if all_pct < 50.0:
                risk += 35.0
            elif all_pct < 65.0:
                risk += 20.0
        return min(100.0, risk)

    @staticmethod
    def _load_busy_and_capacity(
        db,
        start_date: datetime.date,
        end_date: datetime.date,
        exclude_task_ids: Optional[Set[int]] = None,
        daily_hours_override: Optional[float] = None
    ) -> Tuple[Dict[datetime.date, List[Tuple[int, int]]], Dict[datetime.date, int], Dict[datetime.date, int], Dict[str, Any]]:
        """
        Builds per-date busy time intervals, used minutes, daily limits, and preference settings
        from real SQLite Task, FixedCommitment, and Setting records.
        """
        settings = get_settings(db)
        tasks = get_tasks(db)
        commitments = get_fixed_commitments(db)
        excluded_ids = exclude_task_ids or set()

        pref_start_h = int(getattr(settings, "preferred_start_hour", None) or 18)
        pref_end_h = int(getattr(settings, "preferred_end_hour", None) or 22)
        break_min = int(getattr(settings, "break_minutes", None) or 15)
        wkday_limit_h = float(daily_hours_override if daily_hours_override is not None else settings.weekday_study_hours)
        wkend_limit_h = float(daily_hours_override if daily_hours_override is not None else settings.weekend_study_hours)
        days_off_set = {
            datetime.date.fromisoformat(d)
            for d in json.loads(settings.days_off_json or "[]")
            if isinstance(d, str)
        }

        busy_intervals: Dict[datetime.date, List[Tuple[int, int]]] = {}
        used_minutes: Dict[datetime.date, int] = {}
        daily_limit_minutes: Dict[datetime.date, int] = {}
        assignment_deadlines_by_course: Dict[int, datetime.date] = {}

        # Populate date horizon limits
        total_days = max(1, (end_date - start_date).days + 1)
        for off in range(total_days):
            d = start_date + datetime.timedelta(days=off)
            if d in days_off_set:
                daily_limit_minutes[d] = 0
            else:
                cap_h = wkend_limit_h if d.weekday() >= 5 else wkday_limit_h
                daily_limit_minutes[d] = int(round(cap_h * 60))

        # 1. Existing planned/completed/fixed study tasks
        for t in tasks:
            if t.id in excluded_ids:
                continue
            if t.status in ("skipped", "missed"):
                continue
            dur_min = int(round(float(t.duration_hours or 1.0) * 60))
            if t.status in ("todo", "done"):
                used_minutes[t.date] = used_minutes.get(t.date, 0) + dur_min
            st_m = _hhmm_to_min(getattr(t, "start_time", None))
            en_m = _hhmm_to_min(getattr(t, "end_time", None))
            if st_m is not None and en_m is not None and en_m > st_m:
                busy_intervals.setdefault(t.date, []).append((st_m, en_m))
            elif t.status == "todo":
                # Reserve synthetic non-overlapping window from preferred_start_hour for legacy time-less tasks
                cur = pref_start_h * 60
                for existing_s, existing_e in sorted(busy_intervals.get(t.date, [])):
                    if _intervals_overlap(cur, cur + dur_min, existing_s, existing_e):
                        cur = existing_e + break_min
                busy_intervals.setdefault(t.date, []).append((cur, min(23 * 60 + 55, cur + dur_min)))

        # 2. Fixed commitments & assignment deadlines
        for fc in commitments:
            if fc.commitment_type == "assignment" and fc.course_id and fc.date:
                prev_dl = assignment_deadlines_by_course.get(fc.course_id)
                if prev_dl is None or fc.date < prev_dl:
                    assignment_deadlines_by_course[fc.course_id] = fc.date

            st_m = _hhmm_to_min(fc.start_time) or (9 * 60)
            en_m = _hhmm_to_min(fc.end_time) or (st_m + 60)
            if fc.is_recurring and fc.weekday is not None:
                for off in range(total_days):
                    d = start_date + datetime.timedelta(days=off)
                    if d.weekday() == fc.weekday:
                        busy_intervals.setdefault(d, []).append((st_m, en_m))
            elif fc.date:
                busy_intervals.setdefault(fc.date, []).append((st_m, en_m))

        prefs = {
            "settings": settings,
            "pref_start_min": pref_start_h * 60,
            "pref_end_min": max(pref_end_h * 60, (pref_start_h + 4) * 60),
            "break_minutes": break_min,
            "revision_reserve_days": int(getattr(settings, "revision_reserve_days", None) or 2),
            "days_off": days_off_set,
            "assignment_deadlines": assignment_deadlines_by_course,
            "persisted_excluded": {
                str(x).strip().lower()
                for x in json.loads(getattr(settings, "excluded_courses_json", None) or "[]")
            }
        }
        return busy_intervals, used_minutes, daily_limit_minutes, prefs

    @staticmethod
    def _allocate_slot_on_date(
        target_date: datetime.date,
        duration_min: int,
        busy_intervals: Dict[datetime.date, List[Tuple[int, int]]],
        used_minutes: Dict[datetime.date, int],
        daily_limit_minutes: Dict[datetime.date, int],
        pref_start_min: int,
        break_minutes: int,
        enforce_daily_limit: bool = True
    ) -> Optional[Tuple[str, str]]:
        """
        Finds a conflict-free [start_time, end_time] interval on target_date respecting:
        - Daily study limit (if enforce_daily_limit)
        - Fixed commitments & existing sessions + break_minutes buffer
        - Fits within waking day [06:00, 23:45]
        """
        limit = daily_limit_minutes.get(target_date, 0)
        used = used_minutes.get(target_date, 0)
        if enforce_daily_limit and (used + duration_min > limit):
            return None

        day_busy = sorted(busy_intervals.get(target_date, []))

        # Try starting from preferred_start_min up to 23:45, then fall back to morning 07:00 if needed for high daily_hours
        search_windows = [(pref_start_min, 23 * 60 + 45)]
        if pref_start_min > 8 * 60:
            search_windows.append((8 * 60, pref_start_min))

        for win_start, win_end in search_windows:
            cand_start = win_start
            while cand_start + duration_min <= win_end:
                cand_end = cand_start + duration_min
                conflict_end = None
                for b_s, b_e in day_busy:
                    # Include break buffer only after/before other blocks
                    if _intervals_overlap(cand_start, cand_end, b_s, b_e):
                        conflict_end = b_e + break_minutes
                        break
                if conflict_end is None:
                    # Also ensure break gap after previous session
                    for b_s, b_e in day_busy:
                        if 0 < (cand_start - b_e) < break_minutes:
                            cand_start = b_e + break_minutes
                            continue
                    if cand_start + duration_min <= win_end and not any(
                        _intervals_overlap(cand_start, cand_start + duration_min, b_s, b_e)
                        for b_s, b_e in day_busy
                    ):
                        busy_intervals.setdefault(target_date, []).append((cand_start, cand_start + duration_min))
                        used_minutes[target_date] = used + duration_min
                        return _min_to_hhmm(cand_start), _min_to_hhmm(cand_start + duration_min)
                else:
                    cand_start = max(cand_start + 15, conflict_end)
                    continue
                cand_start += 15

        return None

    @classmethod
    def propose_study_plan(
        cls,
        db,
        start_date: Optional[datetime.date] = None,
        deadline_date: Optional[datetime.date] = None,
        daily_hours: Optional[float] = None,
        excluded_courses: Optional[List[str]] = None,
        included_courses: Optional[List[str]] = None,
        is_revision_mode: bool = False
    ) -> Dict[str, Any]:
        """
        Deterministic Study Plan & Revision Plan Proposal Builder.
        Reads real courses, syllabus topics, exam dates, fixed commitments, and existing sessions.
        Never mutates SQLite; returns a complete ScheduleProposal with feasibility & shortfall analysis.
        """
        today = start_date or datetime.date.today()
        if deadline_date is None:
            deadline_date = today + datetime.timedelta(days=13)
        if deadline_date < today:
            return {
                "intent": "generate_revision_plan" if is_revision_mode else "generate_study_plan",
                "summary": f"Target deadline ({deadline_date.isoformat()}) is in the past.",
                "proposed_new": [],
                "proposed_moves": [],
                "proposed_updates": [],
                "proposed_deletes": [],
                "conflicts": [f"Deadline {deadline_date.isoformat()} precedes today ({today.isoformat()})."],
                "unscheduled_work": [],
                "shortfall_hours": 0.0,
                "missing_data_warnings": [],
                "feasible": False,
                "estimated_completion_pct": 0.0,
            }

        courses = get_courses(db)
        tasks = get_tasks(db)
        busy_intervals, used_minutes, daily_limit_minutes, prefs = cls._load_busy_and_capacity(
            db, today, deadline_date, daily_hours_override=daily_hours
        )
        settings = prefs["settings"]
        overall_cutoff = float(settings.overall_attendance_cutoff or 85.0)
        weights = json.loads(settings.assessment_weights_json or json.dumps(DEFAULT_ASSESSMENT_WEIGHTS))
        rev_reserve_days = prefs["revision_reserve_days"]
        break_min = prefs["break_minutes"]
        pref_start_min = prefs["pref_start_min"]

        # Track initial available window capacity before placing new sessions
        initial_available_min = 0
        span_days = (deadline_date - today).days + 1
        for off in range(span_days):
            d = today + datetime.timedelta(days=off)
            cap = daily_limit_minutes.get(d, 0)
            used_already = used_minutes.get(d, 0)
            if cap > used_already:
                initial_available_min += (cap - used_already)

        # Combine persisted excluded courses + explicit command exclusions (alias-aware)
        from core.course_aliases import resolve_course_alias
        excl_ids: set[int] = set()
        excl_names: set[str] = set()
        for ex_name in list(prefs["persisted_excluded"]) + list(excluded_courses or []):
            ex_c, _ = resolve_course_alias(ex_name, courses, db=db)
            if ex_c:
                excl_ids.add(ex_c.id)
            else:
                excl_names.add(ex_name.strip().lower())

        incl_ids: set[int] = set()
        for inc_name in (included_courses or []):
            if not inc_name.strip():
                continue
            inc_c, _ = resolve_course_alias(inc_name, courses, db=db)
            if inc_c:
                incl_ids.add(inc_c.id)

        eligible_courses = []
        for c in courses:
            c_low = c.name.lower()
            if c.id in excl_ids or c_low in excl_names or any(ex in c_low for ex in excl_names):
                continue
            if included_courses and incl_ids and c.id not in incl_ids:
                continue
            eligible_courses.append(c)

        # Track existing active & completed topics to prevent duplicates
        active_topic_keys = {
            (t.course_id, (t.topic_ref or "").strip().lower())
            for t in tasks
            if t.status == "todo" and t.topic_ref
        }
        completed_topic_keys = {
            (t.course_id, (t.topic_ref or "").strip().lower())
            for t in tasks
            if t.status == "done" and t.topic_ref
        }

        missing_data_warnings: List[str] = []
        conflicts: List[str] = []
        per_course_queues: Dict[int, List[Dict[str, Any]]] = {}
        already_completed_min = 0

        for c in eligible_courses:
            topics_raw = []
            if c.syllabus_topics_json:
                try:
                    topics_raw = json.loads(c.syllabus_topics_json)
                except Exception:
                    topics_raw = []

            if not topics_raw:
                missing_data_warnings.append(
                    f"'{c.name}' has no uploaded syllabus topics in the database. Upload its syllabus in Courses to schedule exact topics."
                )
                continue

            course_total_est_h = sum(float(t.get("estimated_hours", 1.5) or 1.5) for t in topics_raw)
            if len(topics_raw) > 30 and course_total_est_h > 60.0:
                missing_data_warnings.append(
                    f"'{c.name}' has {len(topics_raw)} granular topics totaling {course_total_est_h:.1f}h "
                    f"(avg {course_total_est_h / len(topics_raw):.1f}h/topic); consider condensing topic durations in Courses for realistic pacing."
                )

            risk_score = cls._compute_course_academic_risk(db, c, overall_cutoff, weights)
            assign_dl = prefs["assignment_deadlines"].get(c.id)
            c_queue = []

            for top in topics_raw:
                t_name = str(top.get("topic", "")).strip()
                if not t_name:
                    continue
                is_comp = bool(top.get("completed", False)) or ((c.id, t_name.lower()) in completed_topic_keys)
                needs_rev = bool(top.get("needs_revision", False))
                est_h = float(top.get("estimated_hours", 1.5) or 1.5)
                est_min = max(30, int(round(est_h * 60)))

                if is_comp:
                    already_completed_min += est_min

                if is_revision_mode:
                    # Revision mode targets upcoming exam topics (prioritizing incomplete revision / mastered topics)
                    if not (is_comp or needs_rev or c.exam_date):
                        continue
                else:
                    # Normal study mode skips already completed topics and already scheduled active topics
                    if is_comp:
                        continue
                    if (c.id, t_name.lower()) in active_topic_keys:
                        continue

                score, _ = cls.compute_topic_priority(
                    topic=top,
                    course_exam_date=c.exam_date,
                    assignment_deadline=assign_dl,
                    reference_date=today,
                    is_revision_mode=is_revision_mode,
                    academic_risk_score=risk_score
                )

                # Split large topics (> 120 min) into manageable chunks (<= 120 min)
                max_chunk = 120
                if est_min > max_chunk and not is_revision_mode:
                    num_parts = math.ceil(est_min / max_chunk)
                    part_min = math.ceil(est_min / num_parts)
                    for part_idx in range(1, num_parts + 1):
                        this_min = min(part_min, est_min - (part_idx - 1) * part_min)
                        if this_min < 30:
                            this_min = 30
                        c_queue.append({
                            "course": c,
                            "topic": top,
                            "title": f"{c.name} – {t_name} (Part {part_idx}/{num_parts})",
                            "topic_ref": t_name,
                            "duration_min": this_min,
                            "priority_score": score,
                            "exam_date": c.exam_date,
                            "assign_deadline": assign_dl,
                        })
                else:
                    label_prefix = f"Revision: {c.name} – " if is_revision_mode else f"{c.name} – "
                    c_queue.append({
                        "course": c,
                        "topic": top,
                        "title": f"{label_prefix}{t_name}",
                        "topic_ref": t_name,
                        "duration_min": min(120, est_min) if is_revision_mode else est_min,
                        "priority_score": score,
                        "exam_date": c.exam_date,
                        "assign_deadline": assign_dl,
                    })

            if c_queue:
                c_queue.sort(key=lambda x: x["priority_score"], reverse=True)
                per_course_queues[c.id] = c_queue

        # Build subject-fair priority queue (round-robin picking highest-priority remaining course without monopolizing)
        fair_queue: List[Dict[str, Any]] = []
        while any(per_course_queues.values()):
            # Sort courses by their head topic's priority score descending
            active_cids = [cid for cid, q in per_course_queues.items() if q]
            active_cids.sort(key=lambda cid: per_course_queues[cid][0]["priority_score"], reverse=True)
            for cid in active_cids:
                fair_queue.append(per_course_queues[cid].pop(0))

        total_required_min = sum(item["duration_min"] for item in fair_queue)
        proposed_new: List[Dict[str, Any]] = []
        unscheduled_work: List[Dict[str, Any]] = []

        horizon_days = (deadline_date - today).days + 1
        for item in fair_queue:
            c = item["course"]
            ex_d = item["exam_date"]
            dl_d = item["assign_deadline"]

            # Determine hard stop date for this item
            hard_end = deadline_date
            if ex_d:
                if is_revision_mode:
                    # Revision can run right up to the day before exam
                    max_allowed = ex_d - datetime.timedelta(days=1)
                else:
                    # Leave revision reserve window before exam if horizon allows
                    reserve_cutoff = ex_d - datetime.timedelta(days=rev_reserve_days + 1)
                    max_allowed = reserve_cutoff if reserve_cutoff >= today else (ex_d - datetime.timedelta(days=1))
                if max_allowed < hard_end:
                    hard_end = max_allowed
            if dl_d and dl_d < hard_end:
                hard_end = dl_d

            if hard_end < today:
                unscheduled_work.append({
                    "course": c.name,
                    "title": item["title"],
                    "duration_hours": round(item["duration_min"] / 60.0, 2),
                    "reason": f"Deadline/Exam already passed or too close ({ex_d or dl_d})"
                })
                continue

            placed = False
            span = (hard_end - today).days + 1
            for off in range(span):
                cand_d = today + datetime.timedelta(days=off)
                slot = cls._allocate_slot_on_date(
                    target_date=cand_d,
                    duration_min=item["duration_min"],
                    busy_intervals=busy_intervals,
                    used_minutes=used_minutes,
                    daily_limit_minutes=daily_limit_minutes,
                    pref_start_min=pref_start_min,
                    break_minutes=break_min,
                    enforce_daily_limit=True
                )
                if slot is not None:
                    st_str, en_str = slot
                    proposed_new.append({
                        "course_id": c.id,
                        "course_name": c.name,
                        "title": item["title"],
                        "topic_ref": item["topic_ref"],
                        "date": cand_d.isoformat(),
                        "start_time": st_str,
                        "end_time": en_str,
                        "duration_hours": round(item["duration_min"] / 60.0, 2),
                        "priority_score": item["priority_score"],
                        "is_revision": is_revision_mode,
                        "status": "todo",
                        "source": "scheduler",
                    })
                    placed = True
                    break

            if not placed:
                unscheduled_work.append({
                    "course": c.name,
                    "title": item["title"],
                    "duration_hours": round(item["duration_min"] / 60.0, 2),
                    "reason": f"Insufficient capacity before {hard_end.isoformat()}"
                })

        scheduled_min = sum(int(round(s["duration_hours"] * 60)) for s in proposed_new)
        shortfall_min = max(0, total_required_min - scheduled_min)
        shortfall_hours = round(shortfall_min / 60.0, 2)
        feasible = (len(unscheduled_work) == 0)

        total_scope_min = already_completed_min + total_required_min
        est_completion_pct = (
            round(((already_completed_min + scheduled_min) / total_scope_min * 100.0), 1)
            if total_scope_min > 0
            else 100.0
        )
        window_utilization_pct = (
            round(min(100.0, scheduled_min / initial_available_min * 100.0), 1)
            if initial_available_min > 0
            else 0.0
        )
        workload_metrics = {
            "already_completed_hours": round(already_completed_min / 60.0, 2),
            "remaining_topic_hours": round(total_required_min / 60.0, 2),
            "available_window_capacity_hours": round(initial_available_min / 60.0, 2),
            "scheduled_hours": round(scheduled_min / 60.0, 2),
            "shortfall_hours": shortfall_hours,
            "window_utilization_pct": window_utilization_pct,
            "syllabus_completion_pct": est_completion_pct,
        }

        if shortfall_hours > 0:
            conflicts.append(
                f"Capacity shortfall of {shortfall_hours:.1f}h ({len(unscheduled_work)} session(s) exceed the "
                f"{workload_metrics['available_window_capacity_hours']:.1f}h available before deadline/exam limits; "
                f"remaining syllabus load is {workload_metrics['remaining_topic_hours']:.1f}h)."
            )

        intent_name = "generate_revision_plan" if is_revision_mode else "generate_study_plan"
        if not fair_queue and missing_data_warnings:
            summary = "No uploaded syllabus topics were found for the selected courses."
        elif feasible:
            summary = (
                f"Proposed {len(proposed_new)} study session(s) ({scheduled_min / 60.0:.1f}h total) "
                f"through {deadline_date.strftime('%b %d, %Y')}. All eligible topics fit within daily limits."
            )
        else:
            summary = (
                f"Proposed {len(proposed_new)} session(s) ({scheduled_min / 60.0:.1f}h of "
                f"{workload_metrics['available_window_capacity_hours']:.1f}h window capacity = {window_utilization_pct:.1f}% window used). "
                f"Shortfall: {shortfall_hours:.1f}h ({len(unscheduled_work)} session(s) exceed deadline/exam capacity out of "
                f"{workload_metrics['remaining_topic_hours']:.1f}h remaining syllabus workload)."
            )

        return {
            "intent": intent_name,
            "summary": summary,
            "proposed_new": proposed_new,
            "proposed_moves": [],
            "proposed_updates": [],
            "proposed_deletes": [],
            "conflicts": conflicts,
            "unscheduled_work": unscheduled_work,
            "shortfall_hours": shortfall_hours,
            "missing_data_warnings": missing_data_warnings,
            "feasible": feasible,
            "estimated_completion_pct": est_completion_pct,
            "workload_metrics": workload_metrics,
        }

    @classmethod
    def _find_matching_task(
        cls,
        db,
        task_identifier: Optional[str] = None,
        course_name: Optional[str] = None,
        source_date: Optional[datetime.date] = None,
        status_filter: Optional[List[str]] = None
    ) -> Optional[Any]:
        tasks = get_tasks(db)
        courses = {c.id: c for c in get_courses(db)}
        candidates = [
            t for t in tasks
            if (not status_filter or t.status in status_filter)
        ]

        if source_date:
            by_date = [t for t in candidates if t.date == source_date]
            if by_date:
                candidates = by_date

        if course_name:
            c_low = course_name.strip().lower()
            by_course = [
                t for t in candidates
                if t.course_id and c_low in courses[t.course_id].name.lower()
            ]
            if by_course:
                candidates = by_course

        if task_identifier:
            q_low = task_identifier.strip().lower()
            exact = [t for t in candidates if q_low in t.title.lower() or (t.topic_ref and q_low in t.topic_ref.lower())]
            if exact:
                return exact[0]

        # Prefer most recent overdue / today todo task
        candidates.sort(key=lambda t: (t.date, t.id))
        return candidates[0] if candidates else None

    @classmethod
    def propose_reschedule_missed_session(
        cls,
        db,
        task_identifier: Optional[str] = None,
        course_name: Optional[str] = None,
        source_date: Optional[datetime.date] = None,
        start_date: Optional[datetime.date] = None
    ) -> Dict[str, Any]:
        """
        Adaptive Rescheduling for a missed or partially completed session:
        1. Identifies only the targeted missed session (never touches unrelated subjects).
        2. Calculates actual completed_minutes and remaining duration.
        3. Recalculates priority with overdue boost.
        4. Finds earliest conflict-free slot before exam deadline.
        """
        today = start_date or datetime.date.today()
        target_task = cls._find_matching_task(
            db,
            task_identifier=task_identifier,
            course_name=course_name,
            source_date=source_date or today,
            status_filter=["todo", "missed"]
        )
        if not target_task and not source_date:
            target_task = cls._find_matching_task(
                db, task_identifier=task_identifier, course_name=course_name, status_filter=["todo", "missed"]
            )

        if not target_task:
            return {
                "intent": "reschedule_missed_session",
                "summary": "Could not identify a matching pending or missed session to reschedule.",
                "proposed_new": [],
                "proposed_moves": [],
                "proposed_updates": [],
                "proposed_deletes": [],
                "conflicts": ["No matching pending session found in SQLite."],
                "unscheduled_work": [],
                "shortfall_hours": 0.0,
                "missing_data_warnings": [],
                "feasible": False,
                "estimated_completion_pct": 0.0,
            }

        planned_min = int(round(float(target_task.duration_hours or 1.0) * 60))
        completed_min = int(getattr(target_task, "completed_minutes", 0) or 0)
        remaining_min = max(0, planned_min - completed_min)

        if remaining_min == 0:
            return {
                "intent": "reschedule_missed_session",
                "summary": f"Session '{target_task.title}' already has {completed_min}m completed.",
                "proposed_new": [],
                "proposed_moves": [],
                "proposed_updates": [{
                    "type": "session_progress",
                    "task_id": target_task.id,
                    "completed_minutes": completed_min,
                    "status": "done",
                    "mark_topic_completed": True,
                    "description": f"Mark '{target_task.title}' completed"
                }],
                "proposed_deletes": [],
                "conflicts": [],
                "unscheduled_work": [],
                "shortfall_hours": 0.0,
                "missing_data_warnings": [],
                "feasible": True,
                "estimated_completion_pct": 100.0,
            }

        courses_map = {c.id: c for c in get_courses(db)}
        course = courses_map.get(target_task.course_id)
        exam_date = course.exam_date if course else None
        search_start = max(today, (target_task.date + datetime.timedelta(days=1)) if target_task.date >= today else today)
        horizon_end = (exam_date - datetime.timedelta(days=1)) if exam_date else (search_start + datetime.timedelta(days=30))

        if horizon_end < search_start:
            return {
                "intent": "reschedule_missed_session",
                "summary": f"Cannot reschedule '{target_task.title}': no days left before exam ({exam_date}).",
                "proposed_new": [],
                "proposed_moves": [],
                "proposed_updates": [],
                "proposed_deletes": [],
                "conflicts": [f"Exam date ({exam_date}) leaves zero valid slots after {search_start}."],
                "unscheduled_work": [{"course": course.name if course else "General", "title": target_task.title, "duration_hours": round(remaining_min / 60.0, 2), "reason": "No capacity before exam"}],
                "shortfall_hours": round(remaining_min / 60.0, 2),
                "missing_data_warnings": [],
                "feasible": False,
                "estimated_completion_pct": 0.0,
            }

        busy_intervals, used_minutes, daily_limit_minutes, prefs = cls._load_busy_and_capacity(
            db, search_start, horizon_end, exclude_task_ids={target_task.id}
        )

        # Recalculate priority with overdue=True
        new_priority, _ = cls.compute_topic_priority(
            topic={"topic": target_task.topic_ref or target_task.title, "completed_minutes": completed_min},
            course_exam_date=exam_date,
            assignment_deadline=prefs["assignment_deadlines"].get(target_task.course_id),
            reference_date=today,
            is_overdue=True
        )

        chosen_date = None
        chosen_slot = None
        span = (horizon_end - search_start).days + 1
        for off in range(span):
            cand_d = search_start + datetime.timedelta(days=off)
            slot = cls._allocate_slot_on_date(
                target_date=cand_d,
                duration_min=remaining_min,
                busy_intervals=busy_intervals,
                used_minutes=used_minutes,
                daily_limit_minutes=daily_limit_minutes,
                pref_start_min=prefs["pref_start_min"],
                break_minutes=prefs["break_minutes"],
                enforce_daily_limit=True
            )
            if slot is not None:
                chosen_date = cand_d
                chosen_slot = slot
                break

        if not chosen_date:
            return {
                "intent": "reschedule_missed_session",
                "summary": f"No free slot within daily limits before {horizon_end.strftime('%b %d')} for remaining {remaining_min / 60.0:.1f}h of '{target_task.title}'.",
                "proposed_new": [],
                "proposed_moves": [],
                "proposed_updates": [],
                "proposed_deletes": [],
                "conflicts": [f"Daily study limits are full through {horizon_end.isoformat()}."],
                "unscheduled_work": [{"course": course.name if course else "General", "title": target_task.title, "duration_hours": round(remaining_min / 60.0, 2), "reason": "Daily limits full"}],
                "shortfall_hours": round(remaining_min / 60.0, 2),
                "missing_data_warnings": [],
                "feasible": False,
                "estimated_completion_pct": round((completed_min / planned_min) * 100.0, 1),
            }

        partial_note = f" (remaining {remaining_min / 60.0:.1f}h after {completed_min}m completed)" if completed_min > 0 else ""
        return {
            "intent": "reschedule_missed_session",
            "summary": f"Proposed moving '{target_task.title}'{partial_note} from {target_task.date.strftime('%b %d')} to {chosen_date.strftime('%b %d')} ({chosen_slot[0]}–{chosen_slot[1]}).",
            "proposed_new": [],
            "proposed_moves": [{
                "task_id": target_task.id,
                "title": target_task.title,
                "course_name": course.name if course else "General",
                "old_date": target_task.date.isoformat(),
                "old_start_time": target_task.start_time,
                "new_date": chosen_date.isoformat(),
                "new_start_time": chosen_slot[0],
                "new_end_time": chosen_slot[1],
                "new_duration_hours": round(remaining_min / 60.0, 2),
                "completed_minutes": completed_min,
                "status": "todo",
                "priority_score": new_priority,
            }],
            "proposed_updates": [],
            "proposed_deletes": [],
            "conflicts": [],
            "unscheduled_work": [],
            "shortfall_hours": 0.0,
            "missing_data_warnings": [],
            "feasible": True,
            "estimated_completion_pct": 100.0,
        }

    @classmethod
    def propose_move_study_session(
        cls,
        db,
        new_date: datetime.date,
        task_identifier: Optional[str] = None,
        course_name: Optional[str] = None,
        source_date: Optional[datetime.date] = None
    ) -> Dict[str, Any]:
        """Moves a specific study session to target new_date after validating constraints & slots."""
        target_task = cls._find_matching_task(
            db, task_identifier=task_identifier, course_name=course_name, source_date=source_date, status_filter=["todo"]
        )
        if not target_task:
            return {
                "intent": "move_study_session",
                "summary": "Could not find a matching pending session to move.",
                "proposed_new": [], "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                "conflicts": ["No matching pending session found."],
                "unscheduled_work": [], "shortfall_hours": 0.0, "missing_data_warnings": [],
                "feasible": False, "estimated_completion_pct": 0.0,
            }

        courses_map = {c.id: c for c in get_courses(db)}
        course = courses_map.get(target_task.course_id)
        conflicts: List[str] = []

        if getattr(target_task, "is_fixed", False):
            conflicts.append(f"'{target_task.title}' is marked as a fixed commitment and cannot be moved.")

        if course and course.exam_date and new_date >= course.exam_date:
            conflicts.append(f"Cannot move '{target_task.title}' on or after exam date ({course.exam_date.isoformat()}).")

        dur_min = int(round(float(target_task.duration_hours or 1.0) * 60))
        busy_intervals, used_minutes, daily_limit_minutes, prefs = cls._load_busy_and_capacity(
            db, new_date, new_date, exclude_task_ids={target_task.id}
        )
        if new_date in prefs["days_off"]:
            conflicts.append(f"{new_date.strftime('%b %d')} is marked as a day off.")

        if conflicts:
            return {
                "intent": "move_study_session",
                "summary": conflicts[0],
                "proposed_new": [], "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                "conflicts": conflicts, "unscheduled_work": [], "shortfall_hours": 0.0,
                "missing_data_warnings": [], "feasible": False, "estimated_completion_pct": 0.0,
            }

        slot = cls._allocate_slot_on_date(
            target_date=new_date,
            duration_min=dur_min,
            busy_intervals=busy_intervals,
            used_minutes=used_minutes,
            daily_limit_minutes=daily_limit_minutes,
            pref_start_min=prefs["pref_start_min"],
            break_minutes=prefs["break_minutes"],
            enforce_daily_limit=True
        )
        slot_warnings = []
        if slot is None:
            # Check if placing without enforcing daily limit works, and raise explicit overload warning
            slot = cls._allocate_slot_on_date(
                target_date=new_date,
                duration_min=dur_min,
                busy_intervals=busy_intervals,
                used_minutes=used_minutes,
                daily_limit_minutes=daily_limit_minutes,
                pref_start_min=prefs["pref_start_min"],
                break_minutes=prefs["break_minutes"],
                enforce_daily_limit=False
            )
            if slot is None:
                return {
                    "intent": "move_study_session",
                    "summary": f"No non-overlapping time window available on {new_date.strftime('%b %d')}.",
                    "proposed_new": [], "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                    "conflicts": [f"All time slots conflict with existing commitments on {new_date.isoformat()}."],
                    "unscheduled_work": [], "shortfall_hours": round(dur_min / 60.0, 2),
                    "missing_data_warnings": [], "feasible": False, "estimated_completion_pct": 0.0,
                }
            limit_h = daily_limit_minutes.get(new_date, 0) / 60.0
            new_tot_h = used_minutes.get(new_date, 0) / 60.0
            slot_warnings.append(f"Moving to {new_date.strftime('%b %d')} brings daily workload to {new_tot_h:.1f}h (limit {limit_h:.1f}h).")

        return {
            "intent": "move_study_session",
            "summary": f"Proposed moving '{target_task.title}' to {new_date.strftime('%b %d')} ({slot[0]}–{slot[1]}).",
            "proposed_new": [],
            "proposed_moves": [{
                "task_id": target_task.id,
                "title": target_task.title,
                "course_name": course.name if course else "General",
                "old_date": target_task.date.isoformat(),
                "old_start_time": target_task.start_time,
                "new_date": new_date.isoformat(),
                "new_start_time": slot[0],
                "new_end_time": slot[1],
                "new_duration_hours": float(target_task.duration_hours or 1.0),
            }],
            "proposed_updates": [],
            "proposed_deletes": [],
            "conflicts": slot_warnings,
            "unscheduled_work": [],
            "shortfall_hours": 0.0,
            "missing_data_warnings": [],
            "feasible": True,
            "estimated_completion_pct": 100.0,
        }

    @classmethod
    def propose_update_session_progress(
        cls,
        db,
        completed_minutes: int,
        task_identifier: Optional[str] = None,
        course_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Records actual completed minutes on a study session.
        If partially completed, preserves completed minutes and computes remaining work cleanly.
        """
        today = datetime.date.today()
        target_task = cls._find_matching_task(
            db, task_identifier=task_identifier, course_name=course_name, status_filter=["todo"]
        )
        if not target_task:
            # Log as a newly completed focus session if a valid course was named
            courses = get_courses(db)
            matched_c = next((c for c in courses if course_name and course_name.lower() in c.name.lower()), None)
            if not matched_c:
                return {
                    "intent": "update_session_progress",
                    "summary": "No matching pending study session or course found to log progress.",
                    "proposed_new": [], "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                    "conflicts": ["Specify an active course or session name."],
                    "unscheduled_work": [], "shortfall_hours": 0.0, "missing_data_warnings": [],
                    "feasible": False, "estimated_completion_pct": 0.0,
                }
            hrs = round(completed_minutes / 60.0, 2)
            return {
                "intent": "update_session_progress",
                "summary": f"Log {hrs:.1f}h ({completed_minutes}m) completed study session for {matched_c.name} today.",
                "proposed_new": [{
                    "course_id": matched_c.id,
                    "course_name": matched_c.name,
                    "title": f"{matched_c.name} – Study Progress Log",
                    "date": today.isoformat(),
                    "start_time": "18:00",
                    "end_time": _min_to_hhmm(18 * 60 + completed_minutes),
                    "duration_hours": hrs,
                    "completed_minutes": completed_minutes,
                    "status": "done",
                    "source": "scheduler",
                }],
                "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
                "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
            }

        planned_min = int(round(float(target_task.duration_hours or 1.0) * 60))
        prev_done = int(getattr(target_task, "completed_minutes", 0) or 0)
        total_done = prev_done + max(0, completed_minutes)
        remaining_min = max(0, planned_min - total_done)

        if remaining_min == 0:
            desc = f"Mark '{target_task.title}' completed ({total_done}/{planned_min} min)"
            return {
                "intent": "update_session_progress",
                "summary": desc,
                "proposed_new": [], "proposed_moves": [],
                "proposed_updates": [{
                    "type": "session_progress",
                    "task_id": target_task.id,
                    "completed_minutes": total_done,
                    "status": "done",
                    "mark_topic_completed": True,
                    "description": desc
                }],
                "proposed_deletes": [], "conflicts": [], "unscheduled_work": [],
                "shortfall_hours": 0.0, "missing_data_warnings": [],
                "feasible": True, "estimated_completion_pct": 100.0,
            }

        rem_hours = round(remaining_min / 60.0, 2)
        desc = f"Log {completed_minutes}m on '{target_task.title}' ({rem_hours:.1f}h remaining)"
        return {
            "intent": "update_session_progress",
            "summary": desc,
            "proposed_new": [], "proposed_moves": [],
            "proposed_updates": [{
                "type": "session_progress",
                "task_id": target_task.id,
                "completed_minutes": total_done,
                "remaining_hours": rem_hours,
                "status": "todo",
                "mark_topic_completed": False,
                "description": desc
            }],
            "proposed_deletes": [], "conflicts": [], "unscheduled_work": [],
            "shortfall_hours": 0.0, "missing_data_warnings": [],
            "feasible": True, "estimated_completion_pct": round((total_done / planned_min) * 100.0, 1),
        }

    @classmethod
    def validate_and_apply_calendar_move(
        cls,
        db,
        task_id: int,
        new_date: datetime.date
    ) -> Tuple[bool, str]:
        """
        Validates and commits a manual drag-and-drop move on the Study Planner calendar.
        - Respects fixed exam dates and fixed commitments.
        - Assigns a non-overlapping slot on new_date.
        - Records RescheduleLog for Undo and persists atomically.
        """
        task = next((t for t in get_tasks(db) if t.id == task_id), None)
        if not task:
            return False, f"Task #{task_id} not found."
        if getattr(task, "is_fixed", False):
            return False, f"'{task.title}' is a fixed commitment and cannot be dragged."

        courses_map = {c.id: c for c in get_courses(db)}
        course = courses_map.get(task.course_id)
        if course and course.exam_date and new_date >= course.exam_date:
            return False, f"Cannot move '{task.title}' on or after exam date ({course.exam_date.strftime('%b %d, %Y')})."

        dur_min = int(round(float(task.duration_hours or 1.0) * 60))
        busy_intervals, used_minutes, daily_limit_minutes, prefs = cls._load_busy_and_capacity(
            db, new_date, new_date, exclude_task_ids={task.id}
        )
        slot = cls._allocate_slot_on_date(
            target_date=new_date,
            duration_min=dur_min,
            busy_intervals=busy_intervals,
            used_minutes=used_minutes,
            daily_limit_minutes=daily_limit_minutes,
            pref_start_min=prefs["pref_start_min"],
            break_minutes=prefs["break_minutes"],
            enforce_daily_limit=False
        )
        if slot is None:
            return False, f"No non-overlapping slot available on {new_date.strftime('%b %d')}."

        backup_tasks_state(db, f"Calendar drag-move '{task.title}' to {new_date.strftime('%b %d')}")
        had_timing = bool(getattr(task, "start_time", None) and getattr(task, "end_time", None))
        update_task(
            db,
            task_id=task.id,
            date=new_date,
            start_time=slot[0] if had_timing else None,
            end_time=slot[1] if had_timing else None
        )
        limit_h = daily_limit_minutes.get(new_date, 0) / 60.0
        tot_h = used_minutes.get(new_date, 0) / 60.0
        slot_txt = f" ({slot[0]}–{slot[1]})" if had_timing else ""
        if tot_h > limit_h and limit_h > 0:
            return True, f"Moved '{task.title}' to {new_date.strftime('%a, %b %d')}{slot_txt}. Note: day workload is {tot_h:.1f}h (limit {limit_h:.1f}h)."
        return True, f"Moved '{task.title}' to {new_date.strftime('%a, %b %d')}{slot_txt}."

    @classmethod
    def propose_remove_task_timings(
        cls,
        db,
        scope: str = "all",
        task_identifier: Optional[str] = None,
        course_name: Optional[str] = None,
        target_date: Optional[datetime.date] = None,
    ) -> Dict[str, Any]:
        """
        Proposes removing time-of-day timings (`start_time`, `end_time`) from eligible planner tasks
        while preserving title, subject, description, date, completion status, and academic relationships.
        Never modifies fixed exam events or assignment deadlines.
        """
        from core.planner_items import is_timing_removable_task
        from core.course_aliases import resolve_course_alias

        tasks = get_tasks(db)
        courses = get_courses(db)

        target_course_id = None
        if course_name:
            mc, _ = resolve_course_alias(course_name, courses, db=db)
            target_course_id = mc.id if mc else -1

        eligible = [t for t in tasks if is_timing_removable_task(t)]
        if target_course_id is not None:
            eligible = [t for t in eligible if t.course_id == target_course_id]
        if target_date is not None:
            eligible = [t for t in eligible if t.date == target_date]
        if scope == "one" and task_identifier:
            q_low = task_identifier.strip().lower()
            matched = [t for t in eligible if q_low in t.title.lower() or (t.topic_ref and q_low in t.topic_ref.lower())]
            eligible = matched[:1] if matched else []
        elif task_identifier:
            q_low = task_identifier.strip().lower()
            eligible = [t for t in eligible if q_low in t.title.lower() or (t.topic_ref and q_low in t.topic_ref.lower())]

        if not eligible:
            return {
                "intent": "remove_task_timings",
                "summary": "No eligible study tasks with clock timings were found to convert to date-only.",
                "proposed_new": [],
                "proposed_moves": [],
                "proposed_updates": [],
                "proposed_deletes": [],
                "conflicts": [],
                "unscheduled_work": [],
                "shortfall_hours": 0.0,
                "missing_data_warnings": [],
                "feasible": True,
                "estimated_completion_pct": 100.0,
            }

        proposed_updates = [
            {
                "type": "remove_task_timings",
                "task_id": t.id,
                "title": t.title,
                "old_timing": f"{t.start_time or ''}-{t.end_time or ''}".strip("-"),
                "date": t.date.isoformat(),
                "description": f"Remove timing ({t.start_time or ''}–{t.end_time or ''}) from '{t.title}' on {t.date.strftime('%b %d')} (keep date-only)",
            }
            for t in eligible
        ]
        return {
            "intent": "remove_task_timings",
            "summary": f"Prepared timing removal for {len(proposed_updates)} eligible task(s) (dates, status, and fixed exams preserved).",
            "proposed_new": [],
            "proposed_moves": [],
            "proposed_updates": proposed_updates,
            "proposed_deletes": [],
            "conflicts": [],
            "unscheduled_work": [],
            "shortfall_hours": 0.0,
            "missing_data_warnings": [],
            "feasible": True,
            "estimated_completion_pct": 100.0,
        }

    @classmethod
    def propose_clear_planner_items(
        cls,
        db,
        start_date: Optional[datetime.date] = None,
        end_date: Optional[datetime.date] = None,
        item_types: Optional[List[str]] = None,
        include_completed: bool = False,
        course_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safe Multi-Table Deletion Proposal Builder (Part B & D).
        Queries exact records across `tasks`, `fixed_commitments`, and `course_exams` via
        `query_planner_items` and builds typed record references `{item_type, source_table, record_id, title}`.
        Never touches courses or syllabus_topics_json.
        """
        from database.repositories import query_planner_items
        from core.planner_items import ALLOWED_PLANNER_ITEM_TYPES, validate_deletion_scope
        from core.course_aliases import resolve_course_alias

        selected_types = list(item_types) if item_types else list(ALLOWED_PLANNER_ITEM_TYPES)
        scope = {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "item_types": selected_types,
            "include_completed": bool(include_completed),
            "course_name": course_name,
        }
        valid, err = validate_deletion_scope(scope)
        if not valid:
            return {
                "intent": "clear_planner_items",
                "summary": err or "Invalid deletion scope.",
                "proposed_new": [], "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                "conflicts": [err or "Invalid scope"], "unscheduled_work": [], "shortfall_hours": 0.0,
                "missing_data_warnings": [], "feasible": False, "estimated_completion_pct": 0.0,
                "deletion_scope": scope, "counts_by_type": {},
            }

        target_course_id = None
        if course_name:
            courses = get_courses(db)
            mc, _ = resolve_course_alias(course_name, courses, db=db)
            target_course_id = mc.id if mc else -1
            scope["course_id"] = target_course_id

        records = query_planner_items(
            db=db,
            start_date=start_date,
            end_date=end_date,
            item_types=selected_types,
            include_completed=bool(include_completed),
            course_id=target_course_id,
        )

        counts_by_type = {
            "study_tasks": 0,
            "study_sessions": 0,
            "fixed_classes": 0,
            "examinations": 0,
            "assignment_deadlines": 0,
            "total": len(records),
        }
        proposed_deletes: List[Dict[str, Any]] = []
        for r in records:
            itype = r["item_type"]
            sub = r.get("subtype", itype)
            if itype == "study_task":
                counts_by_type["study_tasks"] += 1
            elif itype == "study_session":
                counts_by_type["study_sessions"] += 1
            elif itype == "assignment_deadline":
                counts_by_type["assignment_deadlines"] += 1
            elif itype == "fixed_event":
                if sub == "exam":
                    counts_by_type["examinations"] += 1
                else:
                    counts_by_type["fixed_classes"] += 1

            proposed_deletes.append({
                "item_type": itype,
                "subtype": sub,
                "source_table": r["source_table"],
                "record_id": r["record_id"],
                "title": r["title"],
                "date": r["start_date"],
                "course_id": r.get("course_id"),
            })

        window_lbl = (
            f"{start_date.strftime('%b %d')}–{end_date.strftime('%b %d, %Y')}"
            if (start_date and end_date)
            else (f"from {start_date.strftime('%b %d, %Y')}" if start_date else "across entire planner")
        )
        if not proposed_deletes:
            return {
                "intent": "clear_planner_items",
                "summary": f"No eligible planner items matched ({window_lbl}) for types {', '.join(selected_types)}.",
                "proposed_new": [], "proposed_moves": [], "proposed_updates": [], "proposed_deletes": [],
                "conflicts": [], "unscheduled_work": [], "shortfall_hours": 0.0,
                "missing_data_warnings": [], "feasible": True, "estimated_completion_pct": 100.0,
                "deletion_scope": scope, "counts_by_type": counts_by_type,
            }

        parts = []
        if counts_by_type["study_tasks"]:
            parts.append(f"{counts_by_type['study_tasks']} study task(s)")
        if counts_by_type["study_sessions"]:
            parts.append(f"{counts_by_type['study_sessions']} study session(s)")
        if counts_by_type["fixed_classes"]:
            parts.append(f"{counts_by_type['fixed_classes']} fixed class/event(s)")
        if counts_by_type["examinations"]:
            parts.append(f"{counts_by_type['examinations']} examination(s)")
        if counts_by_type["assignment_deadlines"]:
            parts.append(f"{counts_by_type['assignment_deadlines']} assignment deadline(s)")

        summary = (
            f"Proposed deletion ({window_lbl}) — Total: {len(proposed_deletes)} entry(s): "
            + ", ".join(parts)
            + ". Courses, syllabus topics, marks, and attendance remain untouched."
        )
        return {
            "intent": "clear_planner_items",
            "summary": summary,
            "proposed_new": [],
            "proposed_moves": [],
            "proposed_updates": [],
            "proposed_deletes": proposed_deletes,
            "conflicts": [],
            "unscheduled_work": [],
            "shortfall_hours": 0.0,
            "missing_data_warnings": [],
            "feasible": True,
            "estimated_completion_pct": 100.0,
            "deletion_scope": scope,
            "counts_by_type": counts_by_type,
        }

    @classmethod
    def propose_clear_study_sessions(
        cls,
        db,
        scope: str = "all_scheduled",
        course_name: Optional[str] = None,
        start_date: Optional[datetime.date] = None,
    ) -> Dict[str, Any]:
        """
        Proposes clearing active/scheduled study sessions (`future` or `all_scheduled`).
        Strictly preserves: courses, syllabus topics, exam dates, attendance, marks,
        preferences, assignment deadlines, fixed events, and completed study history (`status == 'done'`).
        """
        eff_start = (start_date or datetime.date.today()) if scope == "future" else None
        prop = cls.propose_clear_planner_items(
            db=db,
            start_date=eff_start,
            end_date=None,
            item_types=["study_task", "study_session"],
            include_completed=False,
            course_name=course_name,
        )
        prop["intent"] = "clear_study_sessions"
        return prop

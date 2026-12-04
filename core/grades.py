from __future__ import annotations

import copy
import json
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from config import (
    CHRIST_MCA_GRADE_SCALE_4PT,
    CHRIST_MCA_GRADE_SCALE_10PT,
    DEFAULT_ASSESSMENT_TEMPLATES,
    DEFAULT_ASSESSMENT_WEIGHTS,
    DEFAULT_GRADE_SCALE_5PT,
)


ATTENDANCE_BANDS: List[Tuple[int, int, float, str]] = [
    (95, 100, 5.0, "95% to 100%"),
    (90, 94, 4.0, "90% to 94%"),
    (85, 89, 3.0, "85% to 89%"),
    (80, 84, 2.0, "80% to 84%"),
    (76, 79, 1.0, "76% to 79%"),
    (0, 75, 0.0, "75% and below"),
]


def _round_half_up_pct(pct: float) -> int:
    return int(Decimal(str(max(0.0, min(100.0, float(pct))))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def calculate_attendance_marks(attendance_pct: Optional[float]) -> Dict[str, Any]:
    """
    Converts subject attendance percentage into marks out of 5 using the exact rubric:
      95% to 100%  -> 5/5
      90% to 94%   -> 4/5
      85% to 89%   -> 3/5
      80% to 84%   -> 2/5
      76% to 79%   -> 1/5
      75% & below  -> 0/5
    Handles decimal values cleanly by rounding half-up to the nearest displayed integer percentage.
    """
    if attendance_pct is None:
        return {"attendance_pct": None, "rounded_pct": None, "marks": None, "max_marks": 5.0, "band": "Not Available"}
    raw = float(attendance_pct)
    if raw < 0.0 or raw > 100.0:
        raise ValueError(f"Attendance percentage must be between 0 and 100 (got {raw}).")
    rounded = _round_half_up_pct(raw)
    for lo, hi, pts, label in ATTENDANCE_BANDS:
        if lo <= rounded <= hi:
            return {
                "attendance_pct": round(raw, 2),
                "rounded_pct": rounded,
                "marks": pts,
                "max_marks": 5.0,
                "band": label,
            }
    return {"attendance_pct": round(raw, 2), "rounded_pct": rounded, "marks": 0.0, "max_marks": 5.0, "band": "75% and below"}


# ----------------- GRADING SCALE -----------------

def normalize_grade_table(grade_table: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    raw = grade_table or DEFAULT_GRADE_SCALE_5PT
    cleaned = []
    for row in raw:
        min_v = float(row.get("min", row.get("min_marks", 0.0)))
        max_v = float(row.get("max", row.get("max_marks", 100.0)))
        cleaned.append({
            "min": min_v,
            "max": max_v,
            "grade": str(row.get("grade", "F")).strip(),
            "points": float(row.get("points", 0.0)),
            "description": str(row.get("description", "")).strip() or _default_grade_desc(str(row.get("grade", "F"))),
        })
    cleaned.sort(key=lambda r: r["min"], reverse=True)
    return cleaned


def _default_grade_desc(grade: str) -> str:
    return {
        "O": "Outstanding",
        "A+": "Excellent",
        "A": "Very Good",
        "B+": "Good",
        "B": "Above Average",
        "C": "Average",
        "P": "Pass",
        "F": "Fail",
    }.get(grade.upper(), "")


def validate_grade_table(grade_table: List[Dict[str, Any]], scale: float) -> Tuple[bool, Optional[str]]:
    if not grade_table:
        return False, "Grade table cannot be empty."
    if scale <= 0:
        return False, "CGPA scale must be positive."
    seen_grades = set()
    for row in grade_table:
        min_v = float(row.get("min", row.get("min_marks", 0.0)))
        max_v = float(row.get("max", row.get("max_marks", 100.0)))
        pts = float(row.get("points", 0.0))
        g = str(row.get("grade", "")).strip()
        if not g:
            return False, "Each grade row must have a grade letter."
        if g in seen_grades:
            return False, f"Duplicate grade letter '{g}' in grade table."
        seen_grades.add(g)
        if min_v < 0 or max_v > 100 or min_v > max_v:
            return False, f"Invalid percentage bounds ({min_v}–{max_v}) for grade {g}."
        if pts < 0 or pts > scale + 1e-6:
            return False, f"Grade points for {g} ({pts}) exceed configured scale ({scale})."
    return True, None


def get_grade_details(
    score_pct: float,
    grade_table: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Looks up grade letter, points, and description strictly from one grading table."""
    pct = max(0.0, min(100.0, float(score_pct)))
    table = normalize_grade_table(grade_table)
    for entry in table:
        if pct >= entry["min"] - 1e-9:
            return {
                "grade": entry["grade"],
                "points": float(entry["points"]),
                "description": entry["description"],
                "percentage": round(pct, 2),
            }
    return {"grade": "F", "points": 0.0, "description": "Fail", "percentage": round(pct, 2)}


def get_result_classification(score_pct: Optional[float]) -> Optional[str]:
    """
    Official Christ University Result Classification:
    >=75: First Class with Distinction, 60-74.99: First Class,
    50-59.99: Second Class, 40-49.99: Pass Class, <40: Fail.
    """
    if score_pct is None:
        return None
    pct = float(score_pct)
    if pct >= 75.0 - 1e-9:
        return "First Class with Distinction"
    if pct >= 60.0 - 1e-9:
        return "First Class"
    if pct >= 50.0 - 1e-9:
        return "Second Class"
    if pct >= 40.0 - 1e-9:
        return "Pass Class"
    return "Fail"


def get_grade_and_points(
    score_pct: float,
    grade_table: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, float]:
    """Backwards-compatible wrapper returning (grade_letter, grade_points)."""
    details = get_grade_details(score_pct, grade_table=grade_table)
    return details["grade"], float(details["points"])


# ----------------- COURSE ASSESSMENT CONFIG -----------------

def normalize_assessment_type(assessment_type: Optional[str]) -> str:
    raw = str(assessment_type or "").strip()
    if raw in DEFAULT_ASSESSMENT_TEMPLATES:
        return raw
    low = raw.lower()
    if "practical" in low:
        return "Practical"
    if "hybrid" in low or "lab" in low:
        return "Hybrid / Lab"
    return "Theory"


def get_course_assessment_components(
    assessment_type: str = "Theory",
    assessment_config_json: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Returns component config list for a course, defaulting to its assessment_type template."""
    norm_type = normalize_assessment_type(assessment_type)
    if assessment_config_json:
        try:
            loaded = json.loads(assessment_config_json)
            if isinstance(loaded, list) and loaded:
                result = []
                for c in loaded:
                    is_att = bool(c.get("is_attendance", str(c.get("name", "")).strip().lower() == "attendance"))
                    if norm_type == "Practical" and is_att:
                        # Practical courses never carry attendance marks
                        continue
                    result.append({
                        "name": str(c.get("name", "Component")).strip(),
                        "weight": float(c.get("weight", 0.0)),
                        "max_marks": float(c.get("max_marks", 100.0)),
                        "role": str(c.get("role", "attendance" if is_att else "internal")),
                        "is_attendance": is_att,
                        "aliases": list(c.get("aliases") or [str(c.get("name", "")).strip()]),
                    })
                if result:
                    return result
        except Exception:
            pass
    return copy.deepcopy(DEFAULT_ASSESSMENT_TEMPLATES[norm_type])


def validate_assessment_components(
    components: List[Dict[str, Any]],
    assessment_type: str = "Theory",
) -> Tuple[bool, Optional[str]]:
    if not components:
        return False, "At least one assessment component is required."
    seen_names = set()
    total_w = 0.0
    for c in components:
        name = str(c.get("name", "")).strip()
        w = float(c.get("weight", 0.0))
        mx = float(c.get("max_marks", 0.0))
        is_att = bool(c.get("is_attendance", False)) or name.lower() == "attendance"
        if not name:
            return False, "Assessment component name cannot be empty."
        if name.lower() in seen_names:
            return False, f"Duplicate assessment component '{name}'."
        seen_names.add(name.lower())
        if w < 0 or w > 100:
            return False, f"{name}: Weightage ({w}%) must be between 0% and 100%."
        if mx <= 0:
            return False, f"{name}: Maximum marks ({mx}) must be greater than 0."
        if assessment_type == "Practical" and is_att and w > 0:
            return False, "Practical courses cannot include Attendance marks (must be 0%)."
        total_w += w
    if abs(total_w - 100.0) > 0.05:
        return False, f"Total weightage must equal 100.0% (currently {total_w:.2f}%)."
    return True, None


# ----------------- WEIGHTED MARKS EVALUATION -----------------

def _match_mark_entry(comp_cfg: Dict[str, Any], marks: List[Any]) -> Optional[Any]:
    cand_names = [comp_cfg["name"].strip().lower()] + [a.strip().lower() for a in comp_cfg.get("aliases", [])]
    # Also add prefix fallback for standard names ('CIA 1' -> 'CIA 1 (C1 Lab Test)')
    for m in marks:
        m_name = (m.get("component") if isinstance(m, dict) else m.component).strip().lower()
        if m_name in cand_names:
            return m
    role = comp_cfg.get("role", "")
    comp_l = comp_cfg["name"].strip().lower()
    for m in marks:
        m_name = (m.get("component") if isinstance(m, dict) else m.component).strip().lower()
        if comp_l.startswith(m_name) or m_name.startswith(comp_l):
            return m
        if role == "endsem" and ("end-sem" in m_name or "endsem" in m_name):
            return m
    return None


def evaluate_course_marks_and_performance(
    course_name: str,
    credits: float,
    assessment_type: str = "Theory",
    assessment_config_json: Optional[str] = None,
    marks: Optional[List[Any]] = None,
    attendance_pct: Optional[float] = None,
    attendance_marks_override: Optional[float] = None,
    attendance_sync_source: str = "manual",
    attendance_synced_at: Optional[Any] = None,
    grade_table: Optional[List[Dict[str, Any]]] = None,
    course_id: Optional[int] = None,
    course_code: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Authoritative single-source-of-truth evaluator for one subject:
      - Enforces per-course assessment type (Theory / Hybrid-Lab / Practical)
      - Distinguishes Not Entered / Expected / Confirmed / Auto-Fetched / Manual Override
      - Calculates weighted contributions cleanly using each component's actual max_marks & weightage
      - Computes separate Confirmed Performance vs Projected Performance
      - Maps grade letter & grade points strictly from `grade_table`
    """
    norm_type = assessment_type if assessment_type in DEFAULT_ASSESSMENT_TEMPLATES else "Theory"
    components = get_course_assessment_components(norm_type, assessment_config_json)
    cfg_valid, cfg_err = validate_assessment_components(components, norm_type)
    marks_list = list(marks or [])

    confirmed_earned = 0.0
    confirmed_weight = 0.0
    projected_earned = 0.0
    projected_weight = 0.0

    component_rows: List[Dict[str, Any]] = []
    validation_errors: List[str] = []
    if not cfg_valid and cfg_err:
        validation_errors.append(cfg_err)

    att_info = calculate_attendance_marks(attendance_pct) if (norm_type != "Practical" and attendance_pct is not None) else {
        "attendance_pct": None, "rounded_pct": None, "marks": None, "max_marks": 5.0, "band": "Not Applicable" if norm_type == "Practical" else "Not Available"
    }

    for cfg in components:
        c_name = cfg["name"]
        weight = float(cfg["weight"])
        cfg_max = float(cfg["max_marks"])
        is_att = bool(cfg.get("is_attendance", False)) or c_name.lower() == "attendance"

        if is_att:
            if norm_type == "Practical" or weight <= 0:
                continue
            max_m = 5.0
            if attendance_marks_override is not None:
                scored = float(attendance_marks_override)
                if scored < 0 or scored > max_m:
                    validation_errors.append(f"Attendance override ({scored}) must be between 0 and {max_m}.")
                    scored = max(0.0, min(max_m, scored))
                state = "Manual Override"
                source_lbl = "Manual Override"
            elif att_info["marks"] is not None:
                scored = float(att_info["marks"])
                state = "Automatically Fetched" if attendance_sync_source in ("portal_sync", "csv_import") else "Expected"
                source_lbl = (
                    "Portal Sync" if attendance_sync_source == "portal_sync"
                    else ("CSV Import" if attendance_sync_source == "csv_import" else "Tracked Counter")
                )
            else:
                scored = None
                state = "Not Entered"
                source_lbl = "Unavailable"

            comp_pct = round((scored / max_m) * 100.0, 2) if scored is not None else None
            contrib = round((comp_pct * weight) / 100.0, 2) if comp_pct is not None else None
            if contrib is not None:
                projected_earned += contrib
                projected_weight += weight

            component_rows.append({
                "name": c_name,
                "role": "attendance",
                "is_attendance": True,
                "weight": weight,
                "max_marks": max_m,
                "scored_marks": scored,
                "status": state,
                "source_label": source_lbl,
                "attendance_pct": att_info["attendance_pct"],
                "attendance_band": att_info["band"],
                "assessment_pct": comp_pct,
                "weighted_contribution": contrib,
            })
            continue

        matched = _match_mark_entry(cfg, marks_list)
        if matched is not None:
            scored_raw = matched.get("scored_marks") if isinstance(matched, dict) else matched.scored_marks
            max_m = float(matched.get("max_marks", cfg_max) if isinstance(matched, dict) else (matched.max_marks or cfg_max))
            is_conf = bool(matched.get("is_confirmed", False) if isinstance(matched, dict) else matched.is_confirmed)
            raw_status = (matched.get("status") if isinstance(matched, dict) else getattr(matched, "status", None))
        else:
            scored_raw = None
            max_m = cfg_max
            is_conf = False
            raw_status = None

        if max_m <= 0:
            validation_errors.append(f"{c_name}: Maximum marks must be positive.")
            max_m = cfg_max if cfg_max > 0 else 100.0

        if scored_raw is None or (raw_status == "not_entered" and not is_conf and scored_raw is None):
            scored = None
            state = "Not Entered"
        else:
            scored = float(scored_raw)
            if scored < 0 or scored > max_m:
                validation_errors.append(f"{c_name}: Scored ({scored}) exceeds maximum ({max_m}).")
            state = "Confirmed" if (is_conf or raw_status == "confirmed") else "Expected"

        comp_pct = round((scored / max_m) * 100.0, 2) if scored is not None else None
        contrib = round((comp_pct * weight) / 100.0, 2) if comp_pct is not None else None

        if contrib is not None:
            projected_earned += contrib
            projected_weight += weight
            if state == "Confirmed":
                confirmed_earned += contrib
                confirmed_weight += weight

        component_rows.append({
            "name": c_name,
            "role": cfg.get("role", "internal"),
            "is_attendance": False,
            "weight": weight,
            "max_marks": max_m,
            "scored_marks": scored,
            "status": state,
            "source_label": state,
            "assessment_pct": comp_pct,
            "weighted_contribution": contrib,
        })

    confirmed_earned = round(confirmed_earned, 2)
    confirmed_weight = round(confirmed_weight, 2)
    confirmed_remaining = round(max(0.0, 100.0 - confirmed_weight), 2)
    confirmed_completed_pct = round((confirmed_earned / confirmed_weight) * 100.0, 2) if confirmed_weight > 0 else None
    confirmed_is_complete = cfg_valid and (abs(confirmed_weight - 100.0) <= 0.05)

    projected_earned = round(projected_earned, 2)
    projected_weight = round(projected_weight, 2)
    projected_remaining = round(max(0.0, 100.0 - projected_weight), 2)
    projected_completed_pct = round((projected_earned / projected_weight) * 100.0, 2) if projected_weight > 0 else None
    projected_is_complete = cfg_valid and (abs(projected_weight - 100.0) <= 0.05)

    if confirmed_completed_pct is not None:
        conf_grade_info = get_grade_details(confirmed_earned if confirmed_is_complete else confirmed_completed_pct, grade_table)
    else:
        conf_grade_info = None

    if projected_completed_pct is not None:
        proj_score_for_grade = projected_earned if projected_is_complete else projected_completed_pct
        proj_grade_info = get_grade_details(proj_score_for_grade, grade_table)
    else:
        proj_grade_info = None

    return {
        "course_id": course_id,
        "course_code": course_code,
        "course_name": course_name,
        "credits": float(credits or 0),
        "assessment_type": norm_type,
        "config_valid": cfg_valid,
        "validation_errors": validation_errors,
        "components": component_rows,
        "attendance": {
            "enabled": norm_type != "Practical",
            "attendance_pct": att_info["attendance_pct"],
            "rounded_pct": att_info["rounded_pct"],
            "marks_awarded": (float(attendance_marks_override) if attendance_marks_override is not None else att_info["marks"]) if norm_type != "Practical" else 0.0,
            "max_marks": 5.0 if norm_type != "Practical" else 0.0,
            "band": att_info["band"],
            "is_override": attendance_marks_override is not None,
            "sync_source": "disabled" if norm_type == "Practical" else ("manual_override" if attendance_marks_override is not None else attendance_sync_source),
            "synced_at": attendance_synced_at,
        },
        # Confirmed performance (Section 6A)
        "confirmed_weighted_earned": confirmed_earned,
        "confirmed_weight_covered": confirmed_weight,
        "confirmed_remaining_weight": confirmed_remaining,
        "confirmed_completed_pct": confirmed_completed_pct,
        "confirmed_is_complete": confirmed_is_complete,
        "confirmed_grade": conf_grade_info["grade"] if conf_grade_info else None,
        "confirmed_points": conf_grade_info["points"] if conf_grade_info else None,
        "confirmed_description": conf_grade_info["description"] if conf_grade_info else None,
        # Projected performance (Section 6B)
        "projected_weighted_earned": projected_earned,
        "projected_weight_covered": projected_weight,
        "projected_remaining_weight": projected_remaining,
        "projected_completed_pct": projected_completed_pct,
        "projected_final_pct": projected_earned if projected_is_complete else projected_completed_pct,
        "projected_is_complete": projected_is_complete,
        "projected_grade": proj_grade_info["grade"] if proj_grade_info else None,
        "projected_points": proj_grade_info["points"] if proj_grade_info else None,
        "projected_description": proj_grade_info["description"] if proj_grade_info else None,
        "projected_classification": get_result_classification(projected_earned if projected_is_complete else projected_completed_pct),
        "projected_min_possible": projected_earned,
        "projected_max_possible": round(min(100.0, projected_earned + projected_remaining), 2),
    }


def calculate_course_percentage(
    marks: List[Any],
    weights: Dict[str, float],
) -> Tuple[Optional[float], Optional[float]]:
    """
    Backwards-compatible weighted course percentage:
    Returns (confirmed_completed_pct, projected_completed_pct).
    Never treats unentered assessments as zero.
    """
    total_confirmed_weight = 0.0
    confirmed_score_weighted = 0.0
    total_all_weight = 0.0
    all_score_weighted = 0.0

    for m in marks:
        comp = m.get("component") if isinstance(m, dict) else m.component
        max_m = float(m.get("max_marks", 100.0) if isinstance(m, dict) else m.max_marks)
        scored = m.get("scored_marks") if isinstance(m, dict) else m.scored_marks
        is_conf = bool(m.get("is_confirmed", False) if isinstance(m, dict) else m.is_confirmed)

        if scored is None or max_m <= 0:
            continue

        weight = float(weights.get(comp, 25.0))
        comp_pct = (float(scored) / max_m) * 100.0

        total_all_weight += weight
        all_score_weighted += comp_pct * weight

        if is_conf:
            total_confirmed_weight += weight
            confirmed_score_weighted += comp_pct * weight

    confirmed_pct = (confirmed_score_weighted / total_confirmed_weight) if total_confirmed_weight > 0 else None
    including_expected_pct = (all_score_weighted / total_all_weight) if total_all_weight > 0 else None

    return (
        round(confirmed_pct, 2) if confirmed_pct is not None else None,
        round(including_expected_pct, 2) if including_expected_pct is not None else None,
    )


# ----------------- SGPA & MULTI-SEMESTER CGPA -----------------

def calculate_gpa(course_grade_data: List[Dict[str, Any]]) -> Optional[float]:
    """Computes credit-weighted SGPA = sum(credits * grade_points) / sum(credits)."""
    total_credits = 0.0
    weighted_points = 0.0

    for item in course_grade_data:
        credits = float(item.get("credits", 0) or 0)
        gp = item.get("grade_points")
        if gp is not None and credits > 0:
            total_credits += credits
            weighted_points += credits * float(gp)

    if total_credits <= 0:
        return None
    return round(weighted_points / total_credits, 2)


def calculate_semester_summary(
    course_evaluations: List[Dict[str, Any]],
    previous_semester_records: Optional[List[Any]] = None,
    fallback_prev_cgpa: Optional[float] = None,
    fallback_prev_credits: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Computes semester-level Confirmed SGPA, Projected SGPA, credit totals,
    assessment completion coverage, and multi-semester cumulative CGPA.
    """
    total_semester_credits = round(sum(ev["credits"] for ev in course_evaluations if ev["credits"] > 0), 2)

    conf_items = [
        {"credits": ev["credits"], "grade_points": ev["confirmed_points"]}
        for ev in course_evaluations
        if ev["confirmed_points"] is not None and ev["credits"] > 0
    ]
    proj_items = [
        {"credits": ev["credits"], "grade_points": ev["projected_points"]}
        for ev in course_evaluations
        if ev["projected_points"] is not None and ev["credits"] > 0
    ]

    confirmed_sgpa = calculate_gpa(conf_items)
    projected_sgpa = calculate_gpa(proj_items)

    confirmed_credits_covered = round(sum(i["credits"] for i in conf_items), 2)
    projected_credits_covered = round(sum(i["credits"] for i in proj_items), 2)

    completed_assessments = sum(1 for ev in course_evaluations for c in ev["components"] if c["status"] == "Confirmed")
    pending_assessments = sum(1 for ev in course_evaluations for c in ev["components"] if c["status"] == "Not Entered")
    expected_assessments = sum(1 for ev in course_evaluations for c in ev["components"] if c["status"] == "Expected")
    total_assessments = sum(len(ev["components"]) for ev in course_evaluations)

    avg_confirmed_weight = round(
        sum(ev["confirmed_weight_covered"] * ev["credits"] for ev in course_evaluations) / total_semester_credits, 1
    ) if total_semester_credits > 0 else 0.0

    # Multi-semester cumulative CGPA
    prev_recs = list(previous_semester_records or [])
    semester_breakdown: List[Dict[str, Any]] = []
    prev_total_credits = 0.0
    prev_total_weighted_gp = 0.0

    if prev_recs:
        by_sem: Dict[int, List[Any]] = {}
        for r in prev_recs:
            s_num = int(r.get("semester_number") if isinstance(r, dict) else r.semester_number)
            by_sem.setdefault(s_num, []).append(r)

        for s_num in sorted(by_sem.keys()):
            rows = by_sem[s_num]
            sem_creds = 0.0
            sem_wgp = 0.0
            for r in rows:
                rc = float(r.get("credits") if isinstance(r, dict) else r.credits)
                rgp = float(r.get("grade_points") if isinstance(r, dict) else r.grade_points)
                if rc > 0:
                    sem_creds += rc
                    sem_wgp += rc * rgp
            sem_sgpa = round(sem_wgp / sem_creds, 2) if sem_creds > 0 else None
            prev_total_credits += sem_creds
            prev_total_weighted_gp += sem_wgp
            semester_breakdown.append({
                "semester": s_num,
                "courses_count": len(rows),
                "credits": round(sem_creds, 2),
                "sgpa": sem_sgpa,
            })
    elif fallback_prev_cgpa is not None and fallback_prev_credits is not None and float(fallback_prev_credits) > 0:
        prev_total_credits = float(fallback_prev_credits)
        prev_total_weighted_gp = float(fallback_prev_cgpa) * prev_total_credits

    # Combine with current projected SGPA (or confirmed if projected unavailable)
    curr_sgpa_used = projected_sgpa if projected_sgpa is not None else confirmed_sgpa
    curr_creds_used = projected_credits_covered if projected_sgpa is not None else confirmed_credits_covered

    if curr_sgpa_used is not None and curr_creds_used > 0:
        tot_c = prev_total_credits + curr_creds_used
        tot_w = prev_total_weighted_gp + (curr_sgpa_used * curr_creds_used)
        overall_cgpa = round(tot_w / tot_c, 2) if tot_c > 0 else None
    elif prev_total_credits > 0:
        overall_cgpa = round(prev_total_weighted_gp / prev_total_credits, 2)
    else:
        overall_cgpa = None

    return {
        "confirmed_sgpa": confirmed_sgpa,
        "projected_sgpa": projected_sgpa,
        "overall_cgpa": overall_cgpa,
        "total_semester_credits": total_semester_credits,
        "confirmed_credits_covered": confirmed_credits_covered,
        "projected_credits_covered": projected_credits_covered,
        "completed_coverage_pct": avg_confirmed_weight,
        "completed_assessments": completed_assessments,
        "expected_assessments": expected_assessments,
        "pending_assessments": pending_assessments,
        "total_assessments": total_assessments,
        "previous_credits": round(prev_total_credits, 2),
        "previous_cgpa": round(prev_total_weighted_gp / prev_total_credits, 2) if prev_total_credits > 0 else None,
        "semester_breakdown": semester_breakdown,
    }


def calculate_cumulative_cgpa(
    current_cgpa: float,
    current_credits: float,
    prev_cgpa: Optional[float],
    prev_credits: Optional[float],
) -> float:
    """Combines previous semesters' credit-weighted CGPA with current semester SGPA."""
    if prev_cgpa is None or prev_credits is None or float(prev_credits) <= 0:
        return round(float(current_cgpa), 2)
    total_credits = float(current_credits) + float(prev_credits)
    if total_credits <= 0:
        return round(float(current_cgpa), 2)
    combined = (float(current_cgpa) * float(current_credits)) + (float(prev_cgpa) * float(prev_credits))
    return round(combined / total_credits, 2)


# ----------------- TARGET GRADE & END-SEM SOLVER -----------------

def solve_target_endsem_percentage(
    current_internal_earned: float,
    internal_weight_total: float,
    endsem_weight: float,
    target_overall_pct: float,
) -> Tuple[Optional[float], bool]:
    """
    Backwards-compatible percentage solver when all non-endsem weight is accounted for.
    """
    if endsem_weight <= 0:
        return None, False
    needed_weight_score = target_overall_pct - current_internal_earned
    required_endsem_pct = (needed_weight_score / endsem_weight) * 100.0
    if required_endsem_pct <= 0:
        return 0.0, True
    elif required_endsem_pct <= 100.0:
        return round(required_endsem_pct, 1), True
    else:
        return round(required_endsem_pct, 1), False


def solve_target_grade_requirements(
    course_eval: Dict[str, Any],
    target_pct: float,
    target_grade: Optional[str] = None,
    assume_zero_for_other_missing: bool = False,
) -> Dict[str, Any]:
    """
    Accurate Target Grade & End-Sem Mark Solver (Section 10):
      - Never assumes unentered internal/lab assessments are 0 unless `assume_zero_for_other_missing=True`.
      - Accounts for confirmed marks, user-entered expected marks, and attendance marks.
      - Handles all course types (Theory / Hybrid / Practical) and arbitrary component max_marks.
    """
    earned_so_far = float(course_eval["projected_weighted_earned"])
    components = course_eval["components"]
    pending = [c for c in components if c["scored_marks"] is None and c["weight"] > 0]
    total_rem_weight = round(sum(c["weight"] for c in pending), 2)
    max_possible = round(min(100.0, earned_so_far + total_rem_weight), 2)

    needed_total = max(0.0, float(target_pct) - earned_so_far)
    achievable = (float(target_pct) <= max_possible + 1e-6)

    # Identify End-sem component (prefer role == 'endsem', else last pending, else endsem config component)
    endsem_comp = next((c for c in pending if c.get("role") == "endsem"), None)
    if not endsem_comp:
        endsem_comp = next((c for c in components if c.get("role") == "endsem"), None)
    if not endsem_comp and pending:
        endsem_comp = pending[-1]

    if total_rem_weight <= 0:
        # All components entered!
        already_met = earned_so_far >= float(target_pct) - 1e-6
        return {
            "course_name": course_eval["course_name"],
            "assessment_type": course_eval["assessment_type"],
            "target_grade": target_grade,
            "target_pct": round(float(target_pct), 2),
            "earned_so_far": earned_so_far,
            "covered_weight": course_eval["projected_weight_covered"],
            "total_remaining_weight": 0.0,
            "remaining_components": [],
            "max_possible_final_pct": earned_so_far,
            "achievable": already_met,
            "required_endsem_marks": 0.0 if already_met else None,
            "required_endsem_pct": 0.0 if already_met else None,
            "endsem_max_marks": float(endsem_comp["max_marks"]) if endsem_comp else 100.0,
            "endsem_name": endsem_comp["name"] if endsem_comp else "End-sem",
            "suggested_targets": [],
            "explanation": (
                f"All assessments are entered ({earned_so_far:.1f}%): target {float(target_pct):.1f}% is already achieved."
                if already_met
                else f"All assessments are entered ({earned_so_far:.1f}%), below {float(target_pct):.1f}% with no remaining weightage."
            ),
        }

    # Overall average % needed across ALL pending components
    if needed_total <= 0:
        uniform_pct = 0.0
    else:
        uniform_pct = (needed_total / total_rem_weight) * 100.0

    other_pending = [c for c in pending if (not endsem_comp or c["name"] != endsem_comp["name"])]
    endsem_pending = (endsem_comp in pending) if endsem_comp else False

    if assume_zero_for_other_missing and endsem_pending and endsem_comp["weight"] > 0:
        # Explicit zero-missing scenario requested by student
        req_endsem_pct = (needed_total / float(endsem_comp["weight"])) * 100.0 if needed_total > 0 else 0.0
        endsem_achievable_here = (req_endsem_pct <= 100.0 + 1e-6)
        achievable_out = endsem_achievable_here
        suggested_targets = [
            {
                "component": c["name"],
                "weight": c["weight"],
                "max_marks": c["max_marks"],
                "required_pct": 0.0 if (endsem_comp and c["name"] != endsem_comp["name"]) else round(min(100.0, req_endsem_pct), 1),
                "required_marks": 0.0 if (endsem_comp and c["name"] != endsem_comp["name"]) else round(min(c["max_marks"], (req_endsem_pct / 100.0) * c["max_marks"]), 1),
            }
            for c in pending
        ]
    else:
        achievable_out = achievable
        # Distribute required percentage across all remaining unentered assessments (including internals/labs/end-sem)
        req_endsem_pct = uniform_pct if endsem_pending else (0.0 if needed_total <= 0 else None)
        suggested_targets = (
            [
                {
                    "component": c["name"],
                    "weight": c["weight"],
                    "max_marks": c["max_marks"],
                    "required_pct": round(min(100.0, max(0.0, uniform_pct)), 1),
                    "required_marks": round(min(c["max_marks"], max(0.0, (uniform_pct / 100.0) * c["max_marks"])), 1),
                }
                for c in pending
            ]
            if achievable_out
            else []
        )

    endsem_max = float(endsem_comp["max_marks"]) if endsem_comp else 100.0
    endsem_name = endsem_comp["name"] if endsem_comp else "End-sem"
    raw_endsem_pct = round(req_endsem_pct, 1) if req_endsem_pct is not None else None
    raw_endsem_marks = round((req_endsem_pct / 100.0) * endsem_max, 1) if req_endsem_pct is not None else None
    req_endsem_marks = raw_endsem_marks if achievable_out else None
    req_endsem_pct_r = raw_endsem_pct if achievable_out else None

    if not achievable_out:
        suggested_targets = []
        if not achievable:
            explanation = (
                f"Mathematically impossible: already earned {earned_so_far:.1f}% + max remaining {total_rem_weight:.1f}% "
                f"= max possible {max_possible:.1f}% (< {float(target_pct):.1f}% target)."
            )
        else:
            explanation = (
                f"Impossible if missing internals ({sum(c['weight'] for c in other_pending):.1f}%) score 0: "
                f"would need {raw_endsem_pct:.1f}% ({raw_endsem_marks:.1f}/{endsem_max:.0f}) in {endsem_name}. "
                f"Achievable up to {max_possible:.1f}% if remaining internals also contribute (~{min(100.0, uniform_pct):.1f}% average across all {total_rem_weight:.1f}% pending)."
            )
    elif needed_total <= 0:
        explanation = f"Target {float(target_pct):.1f}% is already secured with {earned_so_far:.1f}% earned!"
    else:
        if other_pending and not assume_zero_for_other_missing:
            explanation = (
                f"Need {uniform_pct:.1f}% average across {len(pending)} pending components ({total_rem_weight:.1f}% weight): "
                f"e.g., {req_endsem_marks:.1f}/{endsem_max:.0f} ({req_endsem_pct_r:.1f}%) in {endsem_name} alongside matching scores in pending internals."
            )
        else:
            explanation = (
                f"Need {req_endsem_marks:.1f}/{endsem_max:.0f} ({req_endsem_pct_r:.1f}%) in {endsem_name} to reach {float(target_pct):.1f}%."
            )

    return {
        "course_name": course_eval["course_name"],
        "assessment_type": course_eval["assessment_type"],
        "target_grade": target_grade,
        "target_pct": round(float(target_pct), 2),
        "earned_so_far": earned_so_far,
        "covered_weight": course_eval["projected_weight_covered"],
        "total_remaining_weight": total_rem_weight,
        "remaining_components": [c["name"] for c in pending],
        "max_possible_final_pct": max_possible,
        "achievable": achievable_out,
        "required_endsem_marks": req_endsem_marks,
        "required_endsem_pct": req_endsem_pct_r,
        "endsem_max_marks": endsem_max,
        "endsem_name": endsem_name,
        "suggested_targets": suggested_targets,
        "explanation": explanation,
    }

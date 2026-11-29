from typing import List, Dict, Any, Tuple, Optional
from config import DEFAULT_GRADE_SCALE_5PT, DEFAULT_ASSESSMENT_WEIGHTS

def get_grade_and_points(
    score_pct: float,
    grade_table: Optional[List[Dict[str, Any]]] = None
) -> Tuple[str, float]:
    """
    Looks up letter grade and grade points from the grade table.
    Defaults to 5.0 scale if no table provided.
    """
    table = grade_table or DEFAULT_GRADE_SCALE_5PT
    for entry in table:
        if entry["min"] <= score_pct <= entry["max"]:
            return entry["grade"], float(entry["points"])
    # If below minimum threshold
    return "F", 0.0

def calculate_course_percentage(
    marks: List[Any],
    weights: Dict[str, float]
) -> Tuple[Optional[float], Optional[float]]:
    """
    Computes weighted score percentage for a course:
    Returns (confirmed_pct, including_expected_pct).
    
    If components don't cover 100%, calculates weighted average of entered components.
    """
    total_confirmed_weight = 0.0
    confirmed_score_weighted = 0.0
    
    total_all_weight = 0.0
    all_score_weighted = 0.0
    
    for m in marks:
        # Support dict or MarkEntry object
        comp = m.get("component") if isinstance(m, dict) else m.component
        max_m = float(m.get("max_marks", 100.0) if isinstance(m, dict) else m.max_marks)
        scored = m.get("scored_marks") if isinstance(m, dict) else m.scored_marks
        is_conf = bool(m.get("is_confirmed", False) if isinstance(m, dict) else m.is_confirmed)
        
        if scored is None or max_m <= 0:
            continue
            
        weight = float(weights.get(comp, 25.0))
        comp_pct = (float(scored) / max_m) * 100.0
        
        total_all_weight += weight
        all_score_weighted += (comp_pct * weight)
        
        if is_conf:
            total_confirmed_weight += weight
            confirmed_score_weighted += (comp_pct * weight)
            
    confirmed_pct = (confirmed_score_weighted / total_confirmed_weight) if total_confirmed_weight > 0 else None
    including_expected_pct = (all_score_weighted / total_all_weight) if total_all_weight > 0 else None
    
    return (
        round(confirmed_pct, 2) if confirmed_pct is not None else None,
        round(including_expected_pct, 2) if including_expected_pct is not None else None
    )

def calculate_gpa(course_grade_data: List[Dict[str, Any]]) -> Optional[float]:
    """
    Computes weighted GPA = sum(credits * grade_points) / sum(credits).
    Each dict should have 'credits' and 'grade_points'.
    """
    total_credits = 0
    weighted_points = 0.0
    
    for item in course_grade_data:
        credits = item.get("credits", 0)
        gp = item.get("grade_points")
        if gp is not None and credits > 0:
            total_credits += credits
            weighted_points += (credits * gp)
            
    if total_credits == 0:
        return None
    return round(weighted_points / total_credits, 2)

def calculate_cumulative_cgpa(
    current_cgpa: float,
    current_credits: int,
    prev_cgpa: Optional[float],
    prev_credits: Optional[int]
) -> float:
    """Combines previous semesters' CGPA with current semester."""
    if prev_cgpa is None or prev_credits is None or prev_credits <= 0:
        return current_cgpa
    total_credits = current_credits + prev_credits
    if total_credits <= 0:
        return current_cgpa
    combined = (current_cgpa * current_credits) + (prev_cgpa * prev_credits)
    return round(combined / total_credits, 2)

def solve_target_endsem_percentage(
    current_internal_earned: float,
    internal_weight_total: float,
    endsem_weight: float,
    target_overall_pct: float
) -> Tuple[Optional[float], bool]:
    """
    Calculates the minimum End-sem percentage needed to hit target_overall_pct.
    Formula:
        target_overall_pct = (current_internal_earned) + (endsem_pct * endsem_weight / 100)
    Returns:
        (required_endsem_pct, is_achievable)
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

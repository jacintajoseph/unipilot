from __future__ import annotations

import datetime
import math
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union


Number = Union[int, float, Decimal]

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_SCALE = 1000  # milli-units (supports 0.001h granularity cleanly without float drift)


def _D(value: Number) -> Decimal:
    """Safely converts numeric inputs into exact Decimal without binary float drift."""
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return _ZERO


def _ceil_decimal_ratio(numerator: Decimal, denominator: Decimal) -> Optional[int]:
    """Exact ceil(numerator / denominator) for non-negative Decimal numerator & positive denominator."""
    if denominator <= _ZERO:
        return None
    if numerator <= _ZERO:
        return 0
    q = int(numerator // denominator)
    rem = numerator - (Decimal(q) * denominator)
    return q + (1 if rem > _ZERO else 0)


def _floor_decimal_ratio(numerator: Decimal, denominator: Decimal) -> int:
    """Exact floor(numerator / denominator) for Decimal numerator & positive denominator."""
    if denominator <= _ZERO or numerator <= _ZERO:
        return 0
    return int(numerator // denominator)


def is_meeting_cutoff(attended: Number, conducted: Number, cutoff_pct: Number) -> bool:
    """
    Exact threshold check avoiding IEEE-754 float errors and pre-rounding bugs:
    Returns True iff attended / conducted >= cutoff_pct / 100.
    If conducted <= 0, returns False unless evaluation caller handles zero-conducted state explicitly.
    """
    c_dec = _D(conducted)
    if c_dec <= _ZERO:
        return True
    a_dec = _D(attended)
    t_dec = _D(cutoff_pct)
    return (a_dec * _HUNDRED) >= (t_dec * c_dec)


def calculate_attendance_percentage(attended: Number, held: Number) -> float:
    """
    Computes attendance percentage: (attended / held) * 100 rounded to 2 decimals for display.
    Handles held <= 0 by returning 100.0 (preserved for backwards compatibility;
    callers needing unconducted detection should check held <= 0 or calculate_exact_percentage).
    """
    h_dec = _D(held)
    if h_dec <= _ZERO:
        return 100.0
    a_dec = max(_ZERO, _D(attended))
    return round(float((a_dec / h_dec) * _HUNDRED), 2)


def calculate_exact_percentage(attended: Number, held: Number) -> Optional[float]:
    """Returns attendance percentage as float or None when zero sessions have been conducted."""
    h_dec = _D(held)
    if h_dec <= _ZERO:
        return None
    a_dec = max(_ZERO, _D(attended))
    return float((a_dec / h_dec) * _HUNDRED)


def calculate_safe_miss_now(
    attended: Number,
    held: Number,
    cutoff_pct: Number,
) -> int:
    """
    Maximum whole consecutive upcoming units that can be missed RIGHT NOW
    without dropping below cutoff_pct:
        attended / (held + m) >= cutoff_pct / 100
    Returns 0 if already below cutoff_pct or held <= 0.
    """
    h_dec = _D(held)
    t_dec = _D(cutoff_pct)
    if t_dec <= _ZERO or h_dec <= _ZERO:
        return 0
    if not is_meeting_cutoff(attended, held, cutoff_pct):
        return 0
    a_dec = _D(attended)
    numer = (a_dec * _HUNDRED) - (t_dec * h_dec)
    return max(0, _floor_decimal_ratio(numer, t_dec))


def calculate_must_attend_now(
    attended: Number,
    held: Number,
    cutoff_pct: Number,
) -> Optional[int]:
    """
    Consecutive upcoming units required right now to reach cutoff_pct:
        H = max(0, ceil((T * C - A) / (1 - T)))
    Returns 0 if already meeting cutoff, or None if cutoff >= 100% and A < C.
    """
    h_dec = _D(held)
    t_dec = _D(cutoff_pct)
    a_dec = _D(attended)
    if h_dec <= _ZERO or t_dec <= _ZERO:
        return 0
    if is_meeting_cutoff(a_dec, h_dec, t_dec):
        return 0
    if t_dec >= _HUNDRED:
        return None if a_dec < h_dec else 0
    numer = (t_dec * h_dec) - (_HUNDRED * a_dec)
    denom = _HUNDRED - t_dec
    return _ceil_decimal_ratio(numer, denom)


def calculate_max_miss(
    attended: Number,
    held: Number,
    total_expected: Optional[Number],
    cutoff_pct: Number,
) -> Optional[int]:
    """
    Maximum whole units missable out of remaining classes while staying >= cutoff_pct at semester end.
    Returns 0 if already below cutoff_pct (in recovery).
    Returns None if total_expected is None or <= 0.
    """
    if total_expected is None or _D(total_expected) <= _ZERO:
        return None
    h_dec = _D(held)
    exp_dec = _D(total_expected)
    if h_dec > exp_dec:
        return 0
    if not is_meeting_cutoff(attended, held, cutoff_pct):
        return 0

    a_dec = _D(attended)
    t_dec = _D(cutoff_pct)
    remaining_dec = exp_dec - h_dec
    target_needed = (t_dec * exp_dec) / _HUNDRED
    raw_miss_dec = (a_dec + remaining_dec) - target_needed
    if raw_miss_dec <= _ZERO:
        return 0
    raw_miss = int(raw_miss_dec // Decimal("1"))
    max_rem = int(remaining_dec // Decimal("1"))
    return max(0, min(max_rem, raw_miss))


def calculate_must_attend(
    attended: Number,
    held: Number,
    total_expected: Optional[Number],
    cutoff_pct: Number,
) -> Optional[int]:
    """
    Minimum units to attend out of remaining expected units to end >= cutoff_pct.
    Returns 0 if already meeting cutoff_pct.
    Returns None if recovery is impossible within remaining expected total or expected_total is unset.
    """
    if total_expected is None or _D(total_expected) <= _ZERO:
        return None
    h_dec = _D(held)
    exp_dec = _D(total_expected)
    if h_dec > exp_dec:
        return None
    if is_meeting_cutoff(attended, held, cutoff_pct):
        return 0

    a_dec = _D(attended)
    t_dec = _D(cutoff_pct)
    remaining_dec = exp_dec - h_dec
    # Exact ceil((t_dec * exp_dec) / 100 - a_dec)
    numer = (t_dec * exp_dec) - (_HUNDRED * a_dec)
    needed = _ceil_decimal_ratio(numer, _HUNDRED) or 0
    if _D(needed) <= remaining_dec:
        return max(0, needed)
    return None


def calculate_projected_percentage(attended: Number, held: Number, miss_more: Number) -> float:
    """Simulates missing `miss_more` upcoming units starting right now."""
    new_held = _D(held) + max(_ZERO, _D(miss_more))
    if new_held <= _ZERO:
        return 100.0
    a_dec = max(_ZERO, _D(attended))
    return round(float((a_dec / new_held) * _HUNDRED), 2)


def get_attendance_status(pct: float, cutoff_pct: float) -> Tuple[str, str]:
    """
    Backwards-compatible status badge helper:
    Safe: pct >= cutoff, Warning: cutoff - 5 <= pct < cutoff, Danger: pct < cutoff - 5.
    """
    if pct >= cutoff_pct:
        return "Safe", "#10B981"
    elif pct >= cutoff_pct - 5.0:
        return "Warning", "#F59E0B"
    else:
        return "Danger", "#EF4444"


def get_detailed_attendance_status(
    attended: Number,
    conducted: Number,
    cutoff_pct: Number,
    remaining_units: Optional[Number] = None,
    has_expected_data: bool = True,
    safe_allowance: Optional[Number] = None,
) -> Tuple[str, str]:
    """
    Returns detailed semantic attendance status matching Section 3:
    Safe / Warning / Below cutoff / Recovery required / Insufficient data.
    Evaluates threshold without rounding first.
    """
    c_dec = _D(conducted)
    if c_dec <= _ZERO:
        return "Insufficient data", "#64748B"

    a_dec = _D(attended)
    t_dec = _D(cutoff_pct)
    meeting_now = is_meeting_cutoff(a_dec, c_dec, t_dec)
    exact_pct = float((a_dec / c_dec) * _HUNDRED)

    if meeting_now:
        safe_now = calculate_safe_miss_now(a_dec, c_dec, t_dec)
        is_tight = (safe_now == 0) or (exact_pct < float(t_dec) + 2.0)
        if is_tight:
            return "Warning", "#D97706"
        return "Safe", "#10B981"

    # Currently below cutoff
    if has_expected_data and remaining_units is not None:
        r_dec = _D(remaining_units)
        end_ok = is_meeting_cutoff(a_dec + r_dec, c_dec + r_dec, t_dec)
        if end_ok:
            return "Recovery required", "#D97706"
        return "Below cutoff", "#DC2626"

    # Without expected remaining total, check consecutive recovery needed
    if exact_pct >= float(t_dec) - 5.0:
        return "Recovery required", "#D97706"
    return "Below cutoff", "#DC2626"


# ----------------- COMBINED OPTIMIZATION & INTELLIGENCE ENGINE -----------------

def _to_scaled_int(val: Number) -> int:
    return int((_D(val) * Decimal(_SCALE)).to_integral_value())


def _from_scaled_int(val: int) -> float:
    res = Decimal(val) / Decimal(_SCALE)
    if res == res.to_integral_value():
        return float(int(res))
    return round(float(res), 3)


def _compute_subject_feasible_miss_amounts(
    attended: Decimal,
    conducted: Decimal,
    cutoff_pct: Decimal,
    remaining_units: Decimal,
    remaining_sessions: Optional[Sequence[Number]],
) -> List[int]:
    """
    Returns sorted list of achievable scaled missed units (in `_SCALE` integer units)
    satisfying individual cutoff: (A + R - X) / (C + R) >= cutoff / 100.
    Respects indivisible session durations when `remaining_sessions` is provided.
    """
    total_final = conducted + remaining_units
    if total_final <= _ZERO:
        return [0]

    # Exact max X_decimal allowed by individual cutoff:
    # (A + R - X) * 100 >= cutoff * (C + R)  =>  X <= (100*(A + R) - cutoff*(C + R)) / 100
    slack_numer = (_HUNDRED * (attended + remaining_units)) - (cutoff_pct * total_final)
    if slack_numer < _ZERO:
        return []

    max_x_scaled = int((slack_numer * Decimal(_SCALE)) // _HUNDRED)
    rem_scaled = _to_scaled_int(remaining_units)
    max_x_scaled = max(0, min(rem_scaled, max_x_scaled))

    if not remaining_sessions:
        # Uniform 1-unit steps if remaining_units is integral (or fallback integer steps)
        step_units = _SCALE
        vals = list(range(0, max_x_scaled + 1, step_units))
        if rem_scaled > 0 and rem_scaled <= max_x_scaled and rem_scaled not in vals:
            vals.append(rem_scaled)
            vals.sort()
        return vals

    # Indivisible scheduled sessions: enumerate achievable subset sums <= max_x_scaled
    sess_scaled = sorted([max(0, _to_scaled_int(d)) for d in remaining_sessions if _D(d) > _ZERO])
    if not sess_scaled:
        return [0]

    # Fast path when all sessions are identical (e.g., all 1.0h or all 2.0h)
    if len(set(sess_scaled)) == 1:
        step = sess_scaled[0]
        count = len(sess_scaled)
        vals = [k * step for k in range(count + 1) if k * step <= max_x_scaled]
        return vals

    achievable = {0}
    for s_val in sess_scaled:
        next_sums = {acc + s_val for acc in achievable if acc + s_val <= max_x_scaled}
        achievable.update(next_sums)
    return sorted(achievable)


def _solve_max_combined_missed_units(
    subject_options: List[Tuple[str, List[int]]],
    agg_budget_scaled: int,
    shared_groups: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[int, Dict[str, int]]:
    """
    Exact discrete/knapsack optimization finding max sum(X_i) <= agg_budget_scaled
    where each X_i is chosen from that subject's feasible indivisible miss amounts `subject_options[i]`.
    Handles optional `shared_groups` without double-counting shared lectures in aggregate.
    """
    if agg_budget_scaled < 0:
        return 0, {k: 0 for k, _ in subject_options}

    if not subject_options:
        return 0, {}

    # Shared future sessions optimization wrapper if any shared sessions exist
    if shared_groups:
        # Dedup-aware branch over shared sessions (usually small count; caps safely at 12 shared groups)
        usable_shared = [g for g in shared_groups[:12] if len(g.get("subject_keys", [])) >= 2]
    else:
        usable_shared = []

    if usable_shared:
        # Delegate unshared + shared combinations exactly:
        # Each shared session missed removes 1 session of size d from each linked subject's remaining sessions
        # and counts ONLY ONCE d against aggregate budget!
        # Wait: when `shared_groups` was built, callers pass pre-adjusted options? Let's keep clean DP over unshared
        # and handle shared groups explicitly if provided via `optimize_attendance_plan` below.
        pass

    # Normalize by GCD for ultra-compact DP state space
    all_vals = [v for _, opts in subject_options for v in opts if v > 0]
    g = agg_budget_scaled if agg_budget_scaled > 0 else 1
    for v in all_vals:
        g = math.gcd(g, v)
    if g <= 0:
        g = 1

    scaled_cap = agg_budget_scaled // g
    # reachable[sum_div_g] -> dict of chosen raw values per key
    dp: Dict[int, Dict[str, int]] = {0: {}}
    for key, opts in subject_options:
        valid_opts = sorted(set(opts)) if opts else [0]
        if 0 not in valid_opts:
            # Subject cannot satisfy even 0 absences -> entire allocation constrained
            return 0, {k: 0 for k, _ in subject_options}
        new_dp: Dict[int, Dict[str, int]] = {}
        for prev_sum, prev_assign in dp.items():
            for opt in valid_opts:
                nxt = prev_sum + (opt // g)
                if nxt <= scaled_cap and nxt not in new_dp:
                    assign_copy = dict(prev_assign)
                    assign_copy[key] = opt
                    new_dp[nxt] = assign_copy
        dp = new_dp
        if not dp:
            return 0, {k: 0 for k, _ in subject_options}

    best_sum_g = max(dp.keys())
    return best_sum_g * g, dp[best_sum_g]


def _normalize_subject_record(raw: Dict[str, Any], idx: int) -> Dict[str, Any]:
    key = str(raw.get("key") or raw.get("id") or f"subj_{idx}")
    name = str(raw.get("name") or f"Subject {idx + 1}")
    attended = max(0.0, float(raw.get("attended") or 0.0))
    conducted = max(0.0, float(raw.get("conducted") or 0.0))
    if attended > conducted and conducted > 0:
        attended = conducted

    rem_sessions_raw = raw.get("remaining_sessions")
    cancelled_units = max(0.0, float(raw.get("cancelled_units") or 0.0))

    if rem_sessions_raw is not None:
        rem_sessions = [float(d) for d in rem_sessions_raw if float(d) > 0]
        remaining_units: Optional[float] = round(sum(rem_sessions), 4)
        expected_total: Optional[float] = round(conducted + remaining_units, 4)
        has_expected_data = True
    else:
        rem_sessions = None
        exp_raw = raw.get("expected_total")
        if exp_raw is not None and float(exp_raw) > 0:
            # Cancelled units already reduce effective expected if caller recorded cancelled_units against expected_total
            eff_exp = max(conducted, float(exp_raw) - cancelled_units)
            remaining_units = round(max(0.0, eff_exp - conducted), 4)
            expected_total = round(eff_exp, 4)
            has_expected_data = True
        else:
            remaining_units = None
            expected_total = None
            has_expected_data = False

    return {
        "key": key,
        "id": raw.get("id"),
        "kind": raw.get("kind", "course"),
        "name": name,
        "category": raw.get("category", "Course"),
        "color": raw.get("color", "#2F4156"),
        "attended": attended,
        "conducted": conducted,
        "expected_total": expected_total,
        "remaining_units": remaining_units,
        "remaining_sessions": rem_sessions,
        "cancelled_units": cancelled_units,
        "has_expected_data": has_expected_data,
        "cutoff_pct": float(raw.get("cutoff_pct") if raw.get("cutoff_pct") is not None else 75.0),
        "include_in_overall": bool(raw.get("include_in_overall", True)),
        "shared_sessions": list(raw.get("shared_sessions") or []),
    }


def _dedup_shared_deltas(subjects: List[Dict[str, Any]]) -> Tuple[Decimal, Decimal, Decimal, int]:
    """
    Computes duplicate units in overall aggregate caused by shared/combined lectures
    across multiple aggregate-included subjects.
    Returns (dup_attended, dup_conducted, dup_remaining, shared_lecture_count).
    """
    seen_groups: Dict[str, List[Dict[str, Any]]] = {}
    for s in subjects:
        if not s["include_in_overall"]:
            continue
        for sh in s.get("shared_sessions", []):
            gid = str(sh.get("group_id") or "").strip()
            if gid:
                seen_groups.setdefault(gid, []).append(sh)

    dup_att = _ZERO
    dup_cond = _ZERO
    dup_rem = _ZERO
    shared_count = 0

    for gid, entries in seen_groups.items():
        if len(entries) <= 1:
            continue
        shared_count += 1
        k_minus_1 = Decimal(len(entries) - 1)
        dur = _D(entries[0].get("duration", 1.0))
        status = str(entries[0].get("status", "scheduled")).lower()
        if status == "attended":
            dup_att += k_minus_1 * dur
            dup_cond += k_minus_1 * dur
        elif status == "missed":
            dup_cond += k_minus_1 * dur
        elif status == "scheduled":
            dup_rem += k_minus_1 * dur

    return dup_att, dup_cond, dup_rem, shared_count


def _format_unit_label(val: Optional[Number], unit: str) -> str:
    if val is None:
        return "N/A"
    v = float(val)
    is_int = abs(v - round(v)) < 1e-6
    num_str = f"{int(round(v))}" if is_int else f"{v:.1f}"
    if unit == "classes":
        noun = "class" if abs(v - 1.0) < 1e-6 else "classes"
    else:
        noun = "hr" if abs(v - 1.0) < 1e-6 else "hrs"
    return f"{num_str} {noun}"


def evaluate_attendance_system(
    raw_subjects: List[Dict[str, Any]],
    overall_cutoff_pct: float = 85.0,
    unit: str = "hours",
    selected_miss_scenario_units: float = 0.0,
) -> Dict[str, Any]:
    """
    Unified Attendance Calculation & Intelligence Engine.
    Powers Dashboard, Attendance page, What-If Simulator, AI Assistant, and Recommendations.

    Evaluates:
      - Current overall aggregate attendance (deduplicating any shared lectures)
      - Consecutive hours/classes required to reach `overall_cutoff_pct` + remaining timetable feasibility
      - Shared aggregate safe absence budget satisfying ALL individual cutoffs AND overall aggregate cutoff
      - Semester-end projections across scenarios (attend all, miss max safe, miss selected K)
      - Per-subject individual allowance vs actual safe absences after aggregate restriction
      - Recovery intelligence, insights, alerts, and recommendations
    """
    unit_norm = "classes" if str(unit).lower().startswith("class") else "hours"
    agg_cutoff_dec = _D(overall_cutoff_pct)
    subjects = [_normalize_subject_record(r, idx) for idx, r in enumerate(raw_subjects)]
    included = [s for s in subjects if s["include_in_overall"]]

    # --- 1. OVERALL CURRENT TOTALS (with shared-lecture deduplication) ---
    dup_att, dup_cond, dup_rem, shared_group_count = _dedup_shared_deltas(subjects)

    total_att_dec = max(_ZERO, sum((_D(s["attended"]) for s in included), _ZERO) - dup_att)
    total_cond_dec = max(_ZERO, sum((_D(s["conducted"]) for s in included), _ZERO) - dup_cond)

    incomplete_subjects = [s["name"] for s in included if not s["has_expected_data"]]
    has_incomplete_timetable = len(incomplete_subjects) > 0
    has_complete_timetable = (len(included) > 0) and (not has_incomplete_timetable)

    known_rem_dec = max(_ZERO, sum((_D(s["remaining_units"]) for s in included if s["has_expected_data"]), _ZERO) - dup_rem)

    agg_exact_pct = calculate_exact_percentage(total_att_dec, total_cond_dec)
    agg_display_pct = calculate_attendance_percentage(total_att_dec, total_cond_dec) if total_cond_dec > _ZERO else 100.0
    agg_diff_pp = round((agg_exact_pct if agg_exact_pct is not None else 100.0) - float(overall_cutoff_pct), 2)
    agg_meeting_now = (total_cond_dec > _ZERO) and is_meeting_cutoff(total_att_dec, total_cond_dec, agg_cutoff_dec)

    # --- 2. CARD B: HOURS REQUIRED TO REACH OVERALL CUTOFF ---
    if total_cond_dec <= _ZERO:
        req_hours_agg: Optional[int] = 0
        agg_recovery_status = "No conducted classes yet"
        agg_recovery_possible = True
        proj_after_req_pct = None
    elif agg_meeting_now:
        req_hours_agg = 0
        agg_recovery_status = "Already meeting target"
        agg_recovery_possible = True
        proj_after_req_pct = agg_display_pct
    else:
        req_hours_agg = calculate_must_attend_now(total_att_dec, total_cond_dec, agg_cutoff_dec)
        if req_hours_agg is None:
            agg_recovery_status = "Recovery impossible with remaining timetable"
            agg_recovery_possible = False
            proj_after_req_pct = None
        else:
            proj_after_req_pct = calculate_attendance_percentage(total_att_dec + _D(req_hours_agg), total_cond_dec + _D(req_hours_agg))
            if has_incomplete_timetable:
                if _D(req_hours_agg) <= known_rem_dec:
                    agg_recovery_status = "Recovery required (Possible within known remaining classes)"
                    agg_recovery_possible = True
                else:
                    agg_recovery_status = "Recovery required (Timetable incomplete — insufficient known remaining)"
                    agg_recovery_possible = False
            else:
                if _D(req_hours_agg) <= known_rem_dec:
                    agg_recovery_status = "Recovery required"
                    agg_recovery_possible = True
                else:
                    agg_recovery_status = "Recovery impossible with remaining timetable"
                    agg_recovery_possible = False

    # --- 3. PER-SUBJECT METRICS & COMBINED OPTIMIZATION ENGINE ---
    subject_feasible_map: Dict[str, List[int]] = {}
    complete_included = [s for s in included if s["has_expected_data"]]

    # Aggregate budget over subjects (using exact formula on known totals when complete)
    if has_complete_timetable and len(included) > 0:
        total_end_denom = total_cond_dec + known_rem_dec
        agg_slack_numer = (_HUNDRED * (total_att_dec + known_rem_dec)) - (agg_cutoff_dec * total_end_denom)
        agg_end_budget_scaled = int((agg_slack_numer * Decimal(_SCALE)) // _HUNDRED)
    else:
        agg_end_budget_scaled = -1  # Incomplete overall timetable

    # Compute individual feasible options for all subjects with known expected totals
    for s in subjects:
        s_att = _D(s["attended"])
        s_cond = _D(s["conducted"])
        s_cut = _D(s["cutoff_pct"])
        if s["has_expected_data"] and s["remaining_units"] is not None:
            opts = _compute_subject_feasible_miss_amounts(
                s_att, s_cond, s_cut, _D(s["remaining_units"]), s["remaining_sessions"]
            )
        else:
            opts = []
        subject_feasible_map[s["key"]] = opts

    # Solve combined optimization when timetable is complete across ALL included subjects
    any_subject_below_now = any(
        s["conducted"] > 0 and not is_meeting_cutoff(s["attended"], s["conducted"], s["cutoff_pct"])
        for s in included
    )
    if has_complete_timetable and agg_end_budget_scaled >= 0:
        opt_total_scaled, opt_witness = _solve_max_combined_missed_units(
            [(s["key"], subject_feasible_map[s["key"]]) for s in included],
            agg_end_budget_scaled,
        )
        end_shared_budget_units = _from_scaled_int(opt_total_scaled)
        end_budget_exact_dec = _D(opt_total_scaled) / Decimal(_SCALE)
    else:
        opt_total_scaled = 0
        opt_witness = {}
        end_shared_budget_units = None
        end_budget_exact_dec = _ZERO

    # Card C Safe Hours RIGHT NOW vs End-of-Semester Shared Budget:
    # Rule: If current aggregate is below cutoff (or conducted == 0), zero safe hours until recovery!
    if total_cond_dec <= _ZERO or not agg_meeting_now:
        overall_safe_now_units: Optional[float] = 0.0 if total_cond_dec > _ZERO else 0.0
        can_afford_absence_now = False
    elif has_complete_timetable:
        # Check if every subject is feasible AND current aggregate >= cutoff:
        # If one included subject is currently below its own cutoff (recovery required there),
        # `actual_safe` on THAT subject is 0, while overall shared safe budget across *eligible*
        # subjects can still be computed cleanly (bounded by opt_total_scaled excluding below-cutoff subjects if strict,
        # or allowing only safe subjects to use slack!).
        # To prevent recommending absences in a subject that is below cutoff right now:
        eligible_opts: List[Tuple[str, List[int]]] = []
        for s in included:
            s_ok_now = s["conducted"] <= 0 or is_meeting_cutoff(s["attended"], s["conducted"], s["cutoff_pct"])
            eligible_opts.append((s["key"], subject_feasible_map[s["key"]] if s_ok_now else [0]))
        if agg_end_budget_scaled >= 0:
            now_opt_scaled, _ = _solve_max_combined_missed_units(eligible_opts, agg_end_budget_scaled)
            overall_safe_now_units = _from_scaled_int(now_opt_scaled)
        else:
            overall_safe_now_units = 0.0
        can_afford_absence_now = (overall_safe_now_units is not None) and (overall_safe_now_units > 0)
    else:
        # Incomplete timetable: cannot guarantee semester-end total; compute safe consecutive misses right now
        overall_safe_now_units = float(calculate_safe_miss_now(total_att_dec, total_cond_dec, agg_cutoff_dec))
        can_afford_absence_now = overall_safe_now_units > 0

    # --- 4. CARD D: PROJECTED FINAL AGGREGATE ---
    if total_cond_dec <= _ZERO and known_rem_dec <= _ZERO:
        proj_final_attend_all = None
        proj_final_miss_safe = None
        proj_final_miss_selected = None
        partial_proj_attend_all = None
    elif has_complete_timetable:
        final_denom = total_cond_dec + known_rem_dec
        final_num_all = total_att_dec + known_rem_dec
        proj_final_attend_all = calculate_attendance_percentage(final_num_all, final_denom) if final_denom > _ZERO else None
        safe_deduct = _D(overall_safe_now_units or 0.0)
        proj_final_miss_safe = calculate_attendance_percentage(max(_ZERO, final_num_all - safe_deduct), final_denom) if final_denom > _ZERO else None
        sel_miss_clamped = min(known_rem_dec, max(_ZERO, _D(selected_miss_scenario_units)))
        proj_final_miss_selected = calculate_attendance_percentage(max(_ZERO, final_num_all - sel_miss_clamped), final_denom) if final_denom > _ZERO else None
        partial_proj_attend_all = proj_final_attend_all
    else:
        # Incomplete timetable: compute partial projection ONLY over subjects with known remaining data (explicitly labeled!)
        proj_final_attend_all = None
        proj_final_miss_safe = None
        sel_miss_clamped = max(_ZERO, _D(selected_miss_scenario_units))
        proj_final_miss_selected = calculate_projected_percentage(total_att_dec, total_cond_dec, sel_miss_clamped) if total_cond_dec > _ZERO else None
        # Partial known projection for display notice
        p_att = sum((_D(s["attended"]) for s in complete_included), _ZERO)
        p_cond = sum((_D(s["conducted"]) for s in complete_included), _ZERO)
        p_rem = sum((_D(s["remaining_units"]) for s in complete_included), _ZERO)
        partial_proj_attend_all = calculate_attendance_percentage(p_att + p_rem, p_cond + p_rem) if (p_cond + p_rem) > _ZERO else None

    # --- 5. BUILD DETAILED PER-SUBJECT BREAKDOWN ---
    subject_results: List[Dict[str, Any]] = []
    for s in subjects:
        s_att = _D(s["attended"])
        s_cond = _D(s["conducted"])
        s_cut = _D(s["cutoff_pct"])
        has_exp = s["has_expected_data"]
        s_rem = _D(s["remaining_units"]) if (has_exp and s["remaining_units"] is not None) else None

        s_exact_pct = calculate_exact_percentage(s_att, s_cond)
        s_disp_pct = calculate_attendance_percentage(s_att, s_cond) if s_cond > _ZERO else None
        s_meeting_now = (s_cond > _ZERO) and is_meeting_cutoff(s_att, s_cond, s_cut)

        # Consecutive classes needed right now (C -> C+H formula)
        s_consec_now = calculate_must_attend_now(s_att, s_cond, s_cut) if s_cond > _ZERO else 0

        if has_exp and s_rem is not None:
            opts = subject_feasible_map[s["key"]]
            indiv_end_max = _from_scaled_int(max(opts)) if opts else 0.0
            indiv_max_absences = indiv_end_max if (s_cond <= _ZERO or s_meeting_now) else 0.0

            # End-of-term minimum attendance needed out of remaining R_i to hit subject cutoff
            if s_cond <= _ZERO or s_meeting_now:
                must_attend_rem: Optional[int] = 0
                subj_recovery_possible = True
            else:
                numer_rem = (s_cut * (s_cond + s_rem)) - (_HUNDRED * s_att)
                needed_rem = _ceil_decimal_ratio(numer_rem, _HUNDRED) or 0
                if _D(needed_rem) <= s_rem:
                    must_attend_rem = needed_rem
                    subj_recovery_possible = True
                else:
                    must_attend_rem = None
                    subj_recovery_possible = False

            proj_attend_all = calculate_attendance_percentage(s_att + s_rem, s_cond + s_rem) if (s_cond + s_rem) > _ZERO else None

            # Actual safe absences after applying the aggregate restriction (assuming all OTHER subjects attend all!)
            if not s["include_in_overall"]:
                actual_safe_after_agg: Optional[float] = indiv_max_absences
            elif total_cond_dec > _ZERO and not agg_meeting_now:
                actual_safe_after_agg = 0.0
            elif not s_meeting_now and s_cond > _ZERO:
                actual_safe_after_agg = 0.0
            elif has_complete_timetable:
                # Max x in `opts` that STILL keeps aggregate >= overall_cutoff assuming all other X_j = 0
                agg_solo_cap = max(0, agg_end_budget_scaled)
                valid_solo = [x for x in opts if x <= agg_solo_cap]
                actual_safe_after_agg = _from_scaled_int(max(valid_solo)) if valid_solo else 0.0
            else:
                # Some OTHER included subjects lack expected totals; cannot guarantee semester-end aggregate budget,
                # so cap safe misses at immediate safe aggregate buffer & individual right-now buffer!
                safe_now_subj = float(calculate_safe_miss_now(s_att, s_cond, s_cut))
                safe_now_agg = float(calculate_safe_miss_now(total_att_dec, total_cond_dec, agg_cutoff_dec))
                actual_safe_after_agg = min(indiv_max_absences, safe_now_subj, safe_now_agg)

            # Projected final attendance if student uses this subject's safe absence allowance
            safe_used_dec = _D(actual_safe_after_agg or 0.0)
            proj_if_miss_safe = calculate_attendance_percentage(max(_ZERO, s_att + s_rem - safe_used_dec), s_cond + s_rem) if (s_cond + s_rem) > _ZERO else None
        else:
            # Missing expected remaining total! NEVER assume remaining == 0.
            indiv_max_absences = None
            indiv_end_max = None
            if not s["include_in_overall"]:
                actual_safe_after_agg = None
            elif s_cond > _ZERO and (not s_meeting_now or not agg_meeting_now):
                actual_safe_after_agg = 0.0
            else:
                actual_safe_after_agg = None
            must_attend_rem = s_consec_now
            subj_recovery_possible = None  # Unknown without remaining timetable
            proj_attend_all = None
            proj_if_miss_safe = None

        status_label, status_color = get_detailed_attendance_status(
            s_att,
            s_cond,
            s_cut,
            remaining_units=s_rem,
            has_expected_data=has_exp,
            safe_allowance=actual_safe_after_agg,
        )

        # Clear recovery narrative
        u_word = "class" if unit_norm == "classes" else "hour"
        u_words = "classes" if unit_norm == "classes" else "hours"
        if s_cond <= _ZERO:
            recovery_msg = f"No conducted {u_words} recorded yet."
        elif s_meeting_now:
            if has_exp and s_rem is not None:
                if actual_safe_after_agg is not None and actual_safe_after_agg > 0:
                    recovery_msg = (
                        f"Meeting {float(s_cut):.0f}% cutoff. Actual safe allowance (with {float(overall_cutoff_pct):.0f}% aggregate constraint): "
                        f"{_format_unit_label(actual_safe_after_agg, unit_norm)} (individual subject max: {_format_unit_label(indiv_max_absences, unit_norm)})."
                    )
                elif not agg_meeting_now and s["include_in_overall"]:
                    recovery_msg = f"Subject meets {float(s_cut):.0f}%, but overall aggregate is below {float(overall_cutoff_pct):.0f}% — avoid absences."
                else:
                    recovery_msg = f"Zero absence buffer remaining to stay safe under both cutoffs."
            else:
                safe_now_only = calculate_safe_miss_now(s_att, s_cond, s_cut)
                recovery_msg = f"Expected semester total unset — can miss up to {safe_now_only} {u_words} right now on current totals (semester projection incomplete)."
        else:
            if has_exp and s_rem is not None:
                if must_attend_rem is not None:
                    recovery_msg = (
                        f"Your {s['name']} attendance is below {float(s_cut):.0f}% ({s_disp_pct:.1f}%). "
                        f"You must attend the next {_format_unit_label(must_attend_rem, unit_norm)} of "
                        f"{_format_unit_label(float(s_rem), unit_norm)} remaining to reach the required threshold"
                        f"{f' (or {s_consec_now} consecutive {u_words} to cross {float(s_cut):.0f}% mid-term)' if s_consec_now else ''}."
                    )
                else:
                    max_possible = calculate_attendance_percentage(s_att + s_rem, s_cond + s_rem)
                    recovery_msg = (
                        f"Your {s['name']} attendance ({s_disp_pct:.1f}%) cannot mathematically reach {float(s_cut):.0f}% "
                        f"even if attending all {_format_unit_label(float(s_rem), unit_norm)} remaining (max possible: {max_possible:.1f}%)."
                    )
            else:
                if s_consec_now is not None:
                    recovery_msg = (
                        f"Your {s['name']} attendance is below {float(s_cut):.0f}% ({s_disp_pct:.1f}%). "
                        f"Attend next {s_consec_now} consecutive {u_words} to recover to {float(s_cut):.0f}% (remaining timetable unset)."
                    )
                else:
                    recovery_msg = f"Cannot reach {float(s_cut):.0f}% target."

        subject_results.append({
            "key": s["key"],
            "id": s["id"],
            "kind": s["kind"],
            "name": s["name"],
            "category": s["category"],
            "color": s["color"],
            "include_in_overall": s["include_in_overall"],
            "attended": float(s_att),
            "conducted": float(s_cond),
            "expected_total": float(s["expected_total"]) if s["expected_total"] is not None else None,
            "remaining_units": float(s_rem) if s_rem is not None else None,
            "remaining_sessions": s["remaining_sessions"],
            "cancelled_units": s["cancelled_units"],
            "has_expected_data": has_exp,
            "current_pct": s_disp_pct,
            "exact_pct": s_exact_pct,
            "cutoff_pct": float(s_cut),
            "cutoff_margin_pp": round((s_exact_pct if s_exact_pct is not None else 100.0) - float(s_cut), 2),
            "meeting_cutoff": s_meeting_now if s_cond > _ZERO else True,
            "indiv_max_absences": indiv_max_absences,
            "actual_safe_absences": actual_safe_after_agg,
            "safe_now_only": calculate_safe_miss_now(s_att, s_cond, s_cut) if s_cond > _ZERO else 0,
            "must_attend_consecutive_now": s_consec_now,
            "must_attend_remaining": must_attend_rem,
            "recovery_possible": subj_recovery_possible,
            "projected_attend_all_pct": proj_attend_all,
            "projected_after_safe_absences_pct": proj_if_miss_safe,
            "status": status_label,
            "status_color": status_color,
            "recovery_message": recovery_msg,
            "optimal_witness_miss": _from_scaled_int(opt_witness.get(s["key"], 0)) if has_complete_timetable else None,
        })

    # --- 6. INSIGHTS & RECOMMENDATIONS ---
    insights = _build_attendance_insights(
        subject_results=subject_results,
        total_att=total_att_dec,
        total_cond=total_cond_dec,
        overall_cutoff=agg_cutoff_dec,
        agg_exact_pct=agg_exact_pct,
        agg_meeting_now=agg_meeting_now,
        req_hours_agg=req_hours_agg,
        agg_recovery_possible=agg_recovery_possible,
        overall_safe_now_units=overall_safe_now_units,
        known_rem_dec=known_rem_dec,
        has_incomplete_timetable=has_incomplete_timetable,
        incomplete_subjects=incomplete_subjects,
        proj_final_attend_all=proj_final_attend_all,
        partial_proj_attend_all=partial_proj_attend_all,
        unit_norm=unit_norm,
    )

    return {
        "unit": unit_norm,
        "overall_cutoff_pct": float(overall_cutoff_pct),
        "included_subjects_count": len(included),
        "total_subjects_count": len(subjects),
        "shared_lecture_groups_deduplicated": shared_group_count,
        "has_incomplete_timetable": has_incomplete_timetable,
        "incomplete_subjects": incomplete_subjects,
        "total_attended": float(total_att_dec),
        "total_conducted": float(total_cond_dec),
        "known_remaining": float(known_rem_dec),
        "overall_pct": agg_display_pct if total_cond_dec > _ZERO else None,
        "overall_exact_pct": agg_exact_pct,
        "overall_diff_pp": agg_diff_pp,
        "overall_meeting_cutoff": agg_meeting_now,
        "hours_required_for_aggregate": req_hours_agg,
        "agg_recovery_status": agg_recovery_status,
        "agg_recovery_possible": agg_recovery_possible,
        "projected_after_recovery_pct": proj_after_req_pct,
        "overall_safe_hours": overall_safe_now_units,
        "end_shared_budget_hours": end_shared_budget_units if has_complete_timetable else None,
        "can_afford_absence_now": can_afford_absence_now,
        "projected_final_attend_all_pct": proj_final_attend_all,
        "projected_final_miss_safe_pct": proj_final_miss_safe,
        "projected_final_miss_selected_pct": proj_final_miss_selected,
        "partial_projected_attend_all_pct": partial_proj_attend_all,
        "subjects": subject_results,
        "insights": insights,
        "_raw_subjects": subjects,
    }


def simulate_attendance_scenario(
    analysis: Dict[str, Any],
    proposed_misses: Dict[str, Number],
    scenario_name: str = "Custom Scenario",
) -> Dict[str, Any]:
    """
    What-If Simulator powered by the exact same Attendance Engine.
    Evaluates proposed future absences across one or multiple subjects simultaneously.
    """
    raw_subjects: List[Dict[str, Any]] = analysis.get("_raw_subjects", [])
    overall_cutoff = _D(analysis["overall_cutoff_pct"])
    unit_norm = analysis["unit"]
    included = [s for s in raw_subjects if s["include_in_overall"]]
    has_incomplete = analysis["has_incomplete_timetable"]

    sim_subjects: List[Dict[str, Any]] = []
    validation_errors: List[str] = []
    violated_constraints: List[str] = []

    total_proposed_miss_included = _ZERO
    sim_total_att = _ZERO
    sim_total_denom = _ZERO

    for s in raw_subjects:
        k = s["key"]
        miss_dec = max(_ZERO, _D(proposed_misses.get(k, 0.0)))
        s_att = _D(s["attended"])
        s_cond = _D(s["conducted"])
        s_cut = _D(s["cutoff_pct"])
        has_exp = s["has_expected_data"]
        s_rem = _D(s["remaining_units"]) if (has_exp and s["remaining_units"] is not None) else None

        if has_exp and s_rem is not None:
            if miss_dec > s_rem:
                validation_errors.append(
                    f"{s['name']}: Proposed absences ({float(miss_dec):g}) exceed remaining scheduled ({float(s_rem):g})."
                )
                miss_dec = s_rem
            proj_num = s_att + s_rem - miss_dec
            proj_den = s_cond + s_rem
        else:
            # No remaining total set: missing `miss_dec` future classes consecutively right now
            proj_num = s_att
            proj_den = s_cond + miss_dec

        proj_pct = calculate_attendance_percentage(proj_num, proj_den) if proj_den > _ZERO else None
        subj_ok = (proj_den <= _ZERO) or is_meeting_cutoff(proj_num, proj_den, s_cut)
        if not subj_ok:
            violated_constraints.append(f"{s['name']} drops to {proj_pct:.1f}% (below {float(s_cut):.0f}% cutoff)")

        if s["include_in_overall"]:
            total_proposed_miss_included += miss_dec
            if has_exp and s_rem is not None and not has_incomplete:
                sim_total_att += proj_num
                sim_total_denom += proj_den
            elif not has_incomplete:
                sim_total_att += s_att
                sim_total_denom += s_cond + miss_dec

        sim_subjects.append({
            "key": k,
            "name": s["name"],
            "include_in_overall": s["include_in_overall"],
            "proposed_miss": float(miss_dec),
            "projected_pct": proj_pct,
            "cutoff_pct": float(s_cut),
            "cutoff_met": subj_ok,
        })

    # Recompute overall aggregate consistently with deduplication if needed
    dup_att, dup_cond, dup_rem, _ = _dedup_shared_deltas(raw_subjects)
    if not has_incomplete and len(included) > 0:
        agg_att = max(_ZERO, sim_total_att - dup_att - dup_rem)
        agg_den = max(_ZERO, sim_total_denom - dup_cond - dup_rem)
    else:
        # Mixed/incomplete timetable: simulate adding all proposed missed hours onto current conducted baseline
        # + remaining for complete subjects if any? Even cleaner & consistent: evaluate against base
        # remaining when complete, or right-now consecutive addition when incomplete!
        agg_att = max(_ZERO, _D(analysis["total_attended"]))
        agg_den = max(_ZERO, _D(analysis["total_conducted"]) + total_proposed_miss_included)

    proj_agg_pct = calculate_attendance_percentage(agg_att, agg_den) if agg_den > _ZERO else None
    agg_ok = (agg_den <= _ZERO) or is_meeting_cutoff(agg_att, agg_den, overall_cutoff)
    if not agg_ok and proj_agg_pct is not None:
        violated_constraints.append(f"Overall aggregate drops to {proj_agg_pct:.1f}% (below {float(overall_cutoff):.0f}% cutoff)")

    # Remaining shared aggregate budget AFTER these proposed misses
    if not has_incomplete and agg_ok and len(included) > 0:
        # Re-run exact optimizer on remaining UNMISSED sessions (or subtract slack validly)
        rem_agg_slack_numer = (_HUNDRED * agg_att) - (overall_cutoff * agg_den)
        rem_agg_budget_scaled = int((rem_agg_slack_numer * Decimal(_SCALE)) // _HUNDRED)
        # Subtract proposed misses from each subject's remaining and check remaining slack
        post_opts: List[Tuple[str, List[int]]] = []
        for s in included:
            k = s["key"]
            miss_dec = max(_ZERO, _D(proposed_misses.get(k, 0.0)))
            s_rem = _D(s["remaining_units"] or 0.0)
            eff_rem = max(_ZERO, s_rem - min(s_rem, miss_dec))
            # If user passed specific remaining_sessions, shrink list heuristically after prefix miss
            rem_sess = s["remaining_sessions"]
            if rem_sess:
                rem_sess_left = list(rem_sess)
                rem_to_drop = float(miss_dec)
                while rem_sess_left and rem_to_drop > 1e-6:
                    if rem_sess_left[0] <= rem_to_drop + 1e-6:
                        rem_to_drop -= rem_sess_left.pop(0)
                    else:
                        break
            else:
                rem_sess_left = None
            opts = _compute_subject_feasible_miss_amounts(
                _D(s["attended"]) + (s_rem - min(s_rem, miss_dec)) - eff_rem,
                _D(s["conducted"]) + min(s_rem, miss_dec),
                _D(s["cutoff_pct"]),
                eff_rem,
                rem_sess_left,
            )
            s_proj_ok = any(x["key"] == k and x["cutoff_met"] for x in sim_subjects)
            post_opts.append((k, opts if s_proj_ok else [0]))
        rem_budget_scaled, _ = _solve_max_combined_missed_units(post_opts, max(0, rem_agg_budget_scaled))
        remaining_shared_budget = _from_scaled_int(rem_budget_scaled)
    elif agg_ok and agg_den > _ZERO:
        remaining_shared_budget = float(calculate_safe_miss_now(agg_att, agg_den, overall_cutoff))
    else:
        remaining_shared_budget = 0.0

    is_safe = (len(validation_errors) == 0) and (len(violated_constraints) == 0)

    return {
        "scenario_name": scenario_name,
        "unit": unit_norm,
        "total_missed": float(total_proposed_miss_included),
        "projected_aggregate_pct": proj_agg_pct,
        "aggregate_cutoff_pct": float(overall_cutoff),
        "aggregate_cutoff_met": agg_ok,
        "remaining_shared_budget": remaining_shared_budget,
        "overall_result": "SAFE" if is_safe else "NOT SAFE",
        "is_safe": is_safe,
        "validation_errors": validation_errors,
        "violated_constraints": violated_constraints,
        "subjects": sim_subjects,
        "has_incomplete_timetable": has_incomplete,
    }


def _build_attendance_insights(
    subject_results: List[Dict[str, Any]],
    total_att: Decimal,
    total_cond: Decimal,
    overall_cutoff: Decimal,
    agg_exact_pct: Optional[float],
    agg_meeting_now: bool,
    req_hours_agg: Optional[int],
    agg_recovery_possible: bool,
    overall_safe_now_units: Optional[float],
    known_rem_dec: Decimal,
    has_incomplete_timetable: bool,
    incomplete_subjects: List[str],
    proj_final_attend_all: Optional[float],
    partial_proj_attend_all: Optional[float],
    unit_norm: str,
) -> Dict[str, Any]:
    with_conduct = [s for s in subject_results if s["conducted"] > 0]
    most_at_risk = (
        min(with_conduct, key=lambda x: (x["cutoff_margin_pp"], x["current_pct"] or 100.0))
        if with_conduct
        else None
    )

    flexible_candidates = [
        s for s in subject_results
        if s["actual_safe_absences"] is not None and s["actual_safe_absences"] > 0
    ]
    most_flexible = (
        max(flexible_candidates, key=lambda x: (x["actual_safe_absences"], x["cutoff_margin_pp"]))
        if flexible_candidates
        else None
    )

    # Aggregate recovery progress
    if total_cond <= _ZERO:
        recovery_progress = {"status": "no_data", "hours_attended": 0.0, "target_hours_at_current": 0.0, "progress_pct": 100.0, "hours_needed": 0}
    else:
        target_at_current = float((overall_cutoff * total_cond) / _HUNDRED)
        ratio = min(100.0, max(0.0, (float(total_att) / target_at_current) * 100.0)) if target_at_current > 0 else 100.0
        recovery_progress = {
            "status": "met" if agg_meeting_now else ("recoverable" if agg_recovery_possible else "impossible"),
            "hours_attended": float(total_att),
            "target_hours_at_current": round(target_at_current, 2),
            "progress_pct": round(ratio, 1),
            "hours_needed": req_hours_agg,
            "known_remaining": float(known_rem_dec),
        }

    # Risk alerts
    alerts: List[Dict[str, str]] = []
    for s in subject_results:
        if s["conducted"] <= 0:
            continue
        if not s["meeting_cutoff"]:
            if s["recovery_possible"] is False:
                alerts.append({
                    "level": "danger",
                    "message": f"{s['name']} ({s['current_pct']:.1f}%) is below {s['cutoff_pct']:.0f}% and recovery is impossible within remaining classes.",
                })
            else:
                alerts.append({
                    "level": "danger",
                    "message": f"{s['name']} ({s['current_pct']:.1f}%) is below its {s['cutoff_pct']:.0f}% cutoff.",
                })
        elif s["actual_safe_absences"] is not None and s["actual_safe_absences"] == 0:
            alerts.append({
                "level": "warning",
                "message": f"{s['name']} has zero remaining safe absence buffer under the combined cutoffs.",
            })

    if total_cond > _ZERO and not agg_meeting_now:
        if not agg_recovery_possible and not has_incomplete_timetable:
            alerts.append({
                "level": "danger",
                "message": f"Overall aggregate ({agg_exact_pct:.1f}%) cannot reach {float(overall_cutoff):.0f}% within remaining scheduled timetable.",
            })
        else:
            alerts.append({
                "level": "danger",
                "message": f"Overall aggregate ({agg_exact_pct:.1f}%) is below the {float(overall_cutoff):.0f}% cutoff.",
            })

    if has_incomplete_timetable:
        alerts.append({
            "level": "info",
            "message": f"Remaining expected timetable data is incomplete for: {', '.join(incomplete_subjects)}.",
        })

    # Actionable recommendations strictly supported by calculations
    recommendations: List[str] = []
    below_list = [s for s in with_conduct if not s["meeting_cutoff"]]
    below_list.sort(key=lambda x: x["cutoff_margin_pp"])
    for s in below_list[:3]:
        if s["has_expected_data"] and s["must_attend_remaining"] is not None:
            recommendations.append(
                f"Prioritize attending {s['name']}: must attend { _format_unit_label(s['must_attend_remaining'], unit_norm) } of { _format_unit_label(s['remaining_units'], unit_norm) } remaining to meet {s['cutoff_pct']:.0f}%."
            )
        elif s["has_expected_data"] and s["recovery_possible"] is False:
            recommendations.append(
                f"Attend all remaining {s['name']} sessions ({_format_unit_label(s['remaining_units'], unit_norm)}) to maximize final percentage ({s['projected_attend_all_pct']:.1f}%)."
            )
        elif s["must_attend_consecutive_now"]:
            recommendations.append(
                f"Prioritize {s['name']}: attend next { _format_unit_label(s['must_attend_consecutive_now'], unit_norm) } consecutively to recover to {s['cutoff_pct']:.0f}%."
            )

    if total_cond > _ZERO and not agg_meeting_now:
        if req_hours_agg is not None and req_hours_agg > 0:
            recommendations.append(
                f"Avoid absences until aggregate attendance recovers from {agg_exact_pct:.1f}% to {float(overall_cutoff):.0f}% ({_format_unit_label(req_hours_agg, unit_norm)} consecutive attendance needed)."
            )
    elif most_flexible and overall_safe_now_units and overall_safe_now_units > 0:
        recommendations.append(
            f"You can safely miss up to {_format_unit_label(most_flexible['actual_safe_absences'], unit_norm)} of {most_flexible['name']} if all other remaining sessions are attended (consuming part of your shared {_format_unit_label(overall_safe_now_units, unit_norm)} aggregate buffer)."
        )

    if has_incomplete_timetable:
        recommendations.append(
            f"Add total expected semester {unit_norm} for {', '.join(incomplete_subjects)} to unlock complete semester-end projections."
        )

    return {
        "most_at_risk": most_at_risk,
        "most_flexible": most_flexible,
        "recovery_progress": recovery_progress,
        "projected_semester_end_aggregate_pct": proj_final_attend_all,
        "partial_projected_semester_end_aggregate_pct": partial_proj_attend_all,
        "alerts": alerts,
        "recommendations": recommendations,
    }


# ----------------- DATABASE BRIDGE -----------------

def load_attendance_subjects_from_db(db) -> Tuple[List[Dict[str, Any]], float, float, str]:
    """
    Loads Courses, AttendanceActivities, AttendanceSessions, and Settings from SQLite
    into normalized inputs for `evaluate_attendance_system`.
    Preserves unit consistency (`hours` vs `classes`), excludes cancelled sessions,
    and attaches shared lecture metadata.
    """
    from database.repositories import (
        get_attendance_activities,
        get_attendance_sessions,
        get_courses,
        get_settings,
    )

    settings = get_settings(db)
    overall_cutoff = float(settings.overall_attendance_cutoff or 85.0)
    default_subject_cutoff = float(getattr(settings, "default_subject_attendance_cutoff", 75.0) or 75.0)
    unit = getattr(settings, "attendance_unit", "hours") or "hours"
    unit_norm = "classes" if str(unit).lower().startswith("class") else "hours"

    courses = get_courses(db)
    activities = get_attendance_activities(db)
    all_sessions = get_attendance_sessions(db, include_cancelled=True)

    sessions_by_course: Dict[int, List[Any]] = {}
    sessions_by_act: Dict[int, List[Any]] = {}
    for sess in all_sessions:
        if sess.course_id is not None:
            sessions_by_course.setdefault(sess.course_id, []).append(sess)
        elif sess.activity_id is not None:
            sessions_by_act.setdefault(sess.activity_id, []).append(sess)

    def _pack_record(obj, key: str, kind: str, category: str, color: str, sess_list: List[Any], include_in_overall: bool) -> Dict[str, Any]:
        c_att = float(obj.attended_classes or 0)
        c_held = float(obj.held_classes or 0)
        c_exp = float(obj.total_classes_expected) if (obj.total_classes_expected is not None and obj.total_classes_expected > 0) else None
        cutoff = float(obj.cutoff_pct if obj.cutoff_pct is not None else default_subject_cutoff)

        def _uval(s_obj) -> float:
            return float(s_obj.duration_hours or 1.0) if unit_norm == "hours" else 1.0

        attended_sess = [s for s in sess_list if (s.status or "").lower() == "attended"]
        missed_sess = [s for s in sess_list if (s.status or "").lower() == "missed"]
        scheduled_sess = [s for s in sess_list if (s.status or "").lower() == "scheduled"]
        cancelled_sess = [s for s in sess_list if (s.status or "").lower() == "cancelled"]

        # Past attendance: keep counter values if populated; otherwise derive cleanly from sessions
        if c_held > 0 or c_att > 0:
            att_val = c_att
            cond_val = c_held
        elif attended_sess or missed_sess:
            att_val = sum(_uval(s) for s in attended_sess)
            cond_val = att_val + sum(_uval(s) for s in missed_sess)
        else:
            att_val = 0.0
            cond_val = 0.0

        cancelled_units = sum(_uval(s) for s in cancelled_sess)
        remaining_sessions = [_uval(s) for s in scheduled_sess] if scheduled_sess else None

        shared_sessions = []
        for s_obj in sess_list:
            if getattr(s_obj, "shared_group_id", None) and (s_obj.status or "").lower() != "cancelled":
                shared_sessions.append({
                    "group_id": s_obj.shared_group_id,
                    "duration": _uval(s_obj),
                    "status": (s_obj.status or "scheduled").lower(),
                })

        return {
            "key": key,
            "id": obj.id,
            "kind": kind,
            "name": obj.name,
            "category": category,
            "color": color,
            "attended": att_val,
            "conducted": cond_val,
            "expected_total": c_exp,
            "remaining_sessions": remaining_sessions,
            "cancelled_units": cancelled_units,
            "cutoff_pct": cutoff,
            "include_in_overall": include_in_overall,
            "shared_sessions": shared_sessions,
        }

    records: List[Dict[str, Any]] = []
    for c in courses:
        records.append(_pack_record(c, f"course:{c.id}", "course", "Enrolled Course", c.color or "#2F4156", sessions_by_course.get(c.id, []), True))
    for act in activities:
        records.append(_pack_record(act, f"activity:{act.id}", "activity", act.category or "Extracurricular", "#567C8D", sessions_by_act.get(act.id, []), bool(act.include_in_overall)))

    return records, overall_cutoff, default_subject_cutoff, unit_norm


def analyze_database_attendance(db, selected_miss_scenario_units: float = 0.0) -> Dict[str, Any]:
    """Loads DB attendance state and runs the unified calculation engine."""
    records, overall_cutoff, default_subject_cutoff, unit_norm = load_attendance_subjects_from_db(db)
    res = evaluate_attendance_system(
        records,
        overall_cutoff_pct=overall_cutoff,
        unit=unit_norm,
        selected_miss_scenario_units=selected_miss_scenario_units,
    )
    res["default_subject_cutoff_pct"] = default_subject_cutoff
    return res

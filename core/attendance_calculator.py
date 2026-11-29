from typing import Dict, Any
from core.attendance import (
    calculate_attendance_percentage,
    calculate_must_attend_now,
    calculate_safe_miss_now,
    calculate_projected_percentage,
    get_detailed_attendance_status,
)


class AttendanceCalculator:
    """
    Compatibility wrapper delegating all mathematical attendance formulas
    to the unified exact-Decimal engine in `core/attendance.py`.
    """

    @staticmethod
    def calculate_current_percentage(attended: float, total: float) -> float:
        if total <= 0:
            return 100.0
        attended = max(0, min(attended, total))
        return calculate_attendance_percentage(attended, total)

    @staticmethod
    def calculate_max_missable_classes(attended: float, total: float, target_pct: float = 85.0) -> int:
        return calculate_safe_miss_now(attended, total, target_pct)

    @staticmethod
    def calculate_required_consecutive_classes(attended: float, total: float, target_pct: float = 85.0) -> int:
        res = calculate_must_attend_now(attended, total, target_pct)
        return -1 if res is None else res

    @staticmethod
    def project_future_impact(
        attended: float,
        total: float,
        additional_attended: float = 0,
        additional_missed: float = 0,
    ) -> float:
        new_attended = max(0.0, float(attended) + float(additional_attended))
        new_total = max(0.0, float(total) + float(additional_attended) + float(additional_missed))
        if new_total <= 0:
            return 100.0
        return calculate_attendance_percentage(new_attended, new_total)

    @classmethod
    def get_subject_attendance_summary(cls, attended: float, total: float, target_pct: float = 85.0) -> Dict[str, Any]:
        pct = cls.calculate_current_percentage(attended, total)
        missable = cls.calculate_max_missable_classes(attended, total, target_pct)
        required_consecutive = cls.calculate_required_consecutive_classes(attended, total, target_pct)
        missed = max(0.0, float(total) - float(attended))

        status, _ = get_detailed_attendance_status(attended, total, target_pct, has_expected_data=False)
        if total <= 0:
            badge = "info"
            message = "No classes conducted yet."
        elif status == "Safe":
            badge = "success"
            message = f"You can safely miss up to {missable} class{'es' if missable != 1 else ''} while staying above {target_pct:.1f}%."
        elif status == "Warning":
            badge = "warning"
            message = f"On or near the threshold ({pct:.1f}%). Avoid unnecessary absences."
        else:
            badge = "danger"
            message = f"Below {target_pct:.1f}% requirement ({pct:.1f}%). Requires {required_consecutive} consecutive attendances to recover."

        return {
            "attended": attended,
            "missed": missed,
            "total": total,
            "percentage": pct,
            "target_pct": target_pct,
            "max_missable": missable,
            "required_consecutive": required_consecutive,
            "status": status,
            "badge": badge,
            "message": message,
            "can_miss_now": missable > 0,
            "must_recover": required_consecutive > 0,
        }

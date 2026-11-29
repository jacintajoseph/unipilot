import re
from typing import Tuple

class Validators:
    """Input sanitization and validation utilities for UniPilot."""

    @staticmethod
    def validate_email(email: str) -> bool:
        if not email:
            return True
        pattern = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
        return bool(re.match(pattern, email))

    @staticmethod
    def validate_marks(scored: float, max_marks: float) -> Tuple[bool, str]:
        if scored < 0:
            return False, "Scored marks cannot be negative."
        if max_marks <= 0:
            return False, "Maximum marks must be greater than zero."
        if scored > max_marks:
            return False, f"Scored marks ({scored}) cannot exceed maximum marks ({max_marks})."
        return True, ""

    @staticmethod
    def validate_percentage(pct: float) -> bool:
        return 0.0 <= pct <= 100.0

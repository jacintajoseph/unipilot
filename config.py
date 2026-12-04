import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = os.getenv("UNIPILOT_DB_PATH", str(DATA_DIR / "unipilot.db"))
DATABASE_URL = f"sqlite:///{DB_PATH}"

# Default 5.0 Grade Scale (kept for legacy compatibility)
DEFAULT_GRADE_SCALE_5PT = [
    {"min": 90.0, "max": 100.0, "grade": "O", "points": 5.0, "description": "Outstanding"},
    {"min": 80.0, "max": 89.99, "grade": "A+", "points": 4.5, "description": "Excellent"},
    {"min": 70.0, "max": 79.99, "grade": "A", "points": 4.0, "description": "Very Good"},
    {"min": 60.0, "max": 69.99, "grade": "B+", "points": 3.5, "description": "Good"},
    {"min": 50.0, "max": 59.99, "grade": "B", "points": 3.0, "description": "Above Average"},
    {"min": 40.0, "max": 49.99, "grade": "C", "points": 2.0, "description": "Average"},
    {"min": 0.0, "max": 39.99, "grade": "F", "points": 0.0, "description": "Fail"},
]

# Official Christ University MCA Grading Scales (minimum 40% per subject & aggregate pass rule)
CHRIST_MCA_GRADE_SCALE_4PT = [
    {"min": 80.0, "max": 100.0, "grade": "O", "points": 4.0, "description": "Outstanding"},
    {"min": 70.0, "max": 79.99, "grade": "A+", "points": 3.6, "description": "Excellent"},
    {"min": 60.0, "max": 69.99, "grade": "A", "points": 3.2, "description": "Very Good"},
    {"min": 55.0, "max": 59.99, "grade": "B+", "points": 2.8, "description": "Good"},
    {"min": 50.0, "max": 54.99, "grade": "B", "points": 2.4, "description": "Above Average"},
    {"min": 45.0, "max": 49.99, "grade": "C", "points": 2.0, "description": "Average"},
    {"min": 40.0, "max": 44.99, "grade": "P", "points": 1.6, "description": "Pass"},
    {"min": 0.0, "max": 39.99, "grade": "F", "points": 0.0, "description": "Fail"},
]

CHRIST_MCA_GRADE_SCALE_10PT = [
    {"min": 80.0, "max": 100.0, "grade": "O", "points": 10.0, "description": "Outstanding"},
    {"min": 70.0, "max": 79.99, "grade": "A+", "points": 9.0, "description": "Excellent"},
    {"min": 60.0, "max": 69.99, "grade": "A", "points": 8.0, "description": "Very Good"},
    {"min": 55.0, "max": 59.99, "grade": "B+", "points": 7.0, "description": "Good"},
    {"min": 50.0, "max": 54.99, "grade": "B", "points": 6.0, "description": "Above Average"},
    {"min": 45.0, "max": 49.99, "grade": "C", "points": 5.0, "description": "Average"},
    {"min": 40.0, "max": 44.99, "grade": "P", "points": 4.0, "description": "Pass"},
    {"min": 0.0, "max": 39.99, "grade": "F", "points": 0.0, "description": "Fail"},
]

CHRIST_GRADE_SCALE = [
    {"min_marks": row["min"], "max_marks": row["max"], "grade": row["grade"], "points": row["points"], "description": row["description"]}
    for row in CHRIST_MCA_GRADE_SCALE_10PT
]

# Default Assessment Component Templates per Course Type (sum = 100.0%)
DEFAULT_ASSESSMENT_TEMPLATES = {
    "Theory": [
        {"name": "CIA 1", "weight": 10.0, "max_marks": 20.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 1"]},
        {"name": "CIA 2 (Mid-sem)", "weight": 25.0, "max_marks": 50.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 2", "CIA 2 (Mid-sem)"]},
        {"name": "CIA 3", "weight": 10.0, "max_marks": 20.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 3"]},
        {"name": "End-sem Examination", "weight": 50.0, "max_marks": 100.0, "role": "endsem", "is_attendance": False, "aliases": ["End-sem", "End-sem Examination"]},
        {"name": "Attendance", "weight": 5.0, "max_marks": 5.0, "role": "attendance", "is_attendance": True, "aliases": ["Attendance"]},
    ],
    "Hybrid / Lab": [
        {"name": "CIA 1 (C1 Lab Test)", "weight": 12.5, "max_marks": 25.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 1", "CIA 1 (C1 Lab Test)", "C1"]},
        {"name": "CIA 2 (Mid-sem)", "weight": 25.0, "max_marks": 50.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 2", "CIA 2 (Mid-sem)"]},
        {"name": "CIA 3 (C3 Assignment/Case Study)", "weight": 12.5, "max_marks": 25.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 3", "CIA 3 (C3 Assignment/Case Study)", "C3"]},
        {"name": "End-sem (C5)", "weight": 25.0, "max_marks": 100.0, "role": "endsem", "is_attendance": False, "aliases": ["End-sem", "End-sem (C5)", "C5"]},
        {"name": "Regular Labs", "weight": 20.0, "max_marks": 20.0, "role": "lab", "is_attendance": False, "aliases": ["Regular Labs"]},
        {"name": "Attendance", "weight": 5.0, "max_marks": 5.0, "role": "attendance", "is_attendance": True, "aliases": ["Attendance"]},
    ],
    "Practical": [
        {"name": "Continuous Lab Evaluation", "weight": 50.0, "max_marks": 50.0, "role": "practical", "is_attendance": False, "aliases": ["Continuous Lab Evaluation", "CIA 1"]},
        {"name": "Practical End-sem", "weight": 50.0, "max_marks": 50.0, "role": "endsem", "is_attendance": False, "aliases": ["Practical End-sem", "End-sem"]},
    ],
}

ASSESSMENT_TYPES = ["Theory", "Hybrid / Lab", "Practical"]

# Official Christ University MCA Grading Scales (minimum 40% per subject & aggregate pass rule)
CHRIST_MCA_GRADE_SCALE_4PT = [
    {"min": 80.0, "max": 100.0, "grade": "O", "points": 4.0, "description": "Outstanding"},
    {"min": 70.0, "max": 79.99, "grade": "A+", "points": 3.6, "description": "Excellent"},
    {"min": 60.0, "max": 69.99, "grade": "A", "points": 3.2, "description": "Very Good"},
    {"min": 55.0, "max": 59.99, "grade": "B+", "points": 2.8, "description": "Good"},
    {"min": 50.0, "max": 54.99, "grade": "B", "points": 2.4, "description": "Above Average"},
    {"min": 45.0, "max": 49.99, "grade": "C", "points": 2.0, "description": "Average"},
    {"min": 40.0, "max": 44.99, "grade": "P", "points": 1.6, "description": "Pass"},
    {"min": 0.0, "max": 39.99, "grade": "F", "points": 0.0, "description": "Fail"},
]

CHRIST_MCA_GRADE_SCALE_10PT = [
    {"min": 80.0, "max": 100.0, "grade": "O", "points": 10.0, "description": "Outstanding"},
    {"min": 70.0, "max": 79.99, "grade": "A+", "points": 9.0, "description": "Excellent"},
    {"min": 60.0, "max": 69.99, "grade": "A", "points": 8.0, "description": "Very Good"},
    {"min": 55.0, "max": 59.99, "grade": "B+", "points": 7.0, "description": "Good"},
    {"min": 50.0, "max": 54.99, "grade": "B", "points": 6.0, "description": "Above Average"},
    {"min": 45.0, "max": 49.99, "grade": "C", "points": 5.0, "description": "Average"},
    {"min": 40.0, "max": 44.99, "grade": "P", "points": 4.0, "description": "Pass"},
    {"min": 0.0, "max": 39.99, "grade": "F", "points": 0.0, "description": "Fail"},
]

CHRIST_GRADE_SCALE = [
    {"min_marks": row["min"], "max_marks": row["max"], "grade": row["grade"], "points": row["points"], "description": row["description"]}
    for row in CHRIST_MCA_GRADE_SCALE_10PT
]

# Default Assessment Component Templates per Course Type (sum = 100.0%)
DEFAULT_ASSESSMENT_TEMPLATES = {
    "Theory": [
        {"name": "CIA 1", "weight": 10.0, "max_marks": 20.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 1"]},
        {"name": "CIA 2 (Mid-sem)", "weight": 25.0, "max_marks": 50.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 2", "CIA 2 (Mid-sem)"]},
        {"name": "CIA 3", "weight": 10.0, "max_marks": 20.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 3"]},
        {"name": "End-sem Examination", "weight": 50.0, "max_marks": 100.0, "role": "endsem", "is_attendance": False, "aliases": ["End-sem", "End-sem Examination"]},
        {"name": "Attendance", "weight": 5.0, "max_marks": 5.0, "role": "attendance", "is_attendance": True, "aliases": ["Attendance"]},
    ],
    "Hybrid / Lab": [
        {"name": "CIA 1 (C1 Lab Test)", "weight": 12.5, "max_marks": 25.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 1", "CIA 1 (C1 Lab Test)", "C1"]},
        {"name": "CIA 2 (Mid-sem)", "weight": 25.0, "max_marks": 50.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 2", "CIA 2 (Mid-sem)"]},
        {"name": "CIA 3 (C3 Assignment/Case Study)", "weight": 12.5, "max_marks": 25.0, "role": "internal", "is_attendance": False, "aliases": ["CIA 3", "CIA 3 (C3 Assignment/Case Study)", "C3"]},
        {"name": "End-sem (C5)", "weight": 25.0, "max_marks": 100.0, "role": "endsem", "is_attendance": False, "aliases": ["End-sem", "End-sem (C5)", "C5"]},
        {"name": "Regular Labs", "weight": 20.0, "max_marks": 20.0, "role": "lab", "is_attendance": False, "aliases": ["Regular Labs"]},
        {"name": "Attendance", "weight": 5.0, "max_marks": 5.0, "role": "attendance", "is_attendance": True, "aliases": ["Attendance"]},
    ],
    "Practical": [
        {"name": "Continuous Lab Evaluation", "weight": 50.0, "max_marks": 50.0, "role": "practical", "is_attendance": False, "aliases": ["Continuous Lab Evaluation", "CIA 1"]},
        {"name": "Practical End-sem", "weight": 50.0, "max_marks": 50.0, "role": "endsem", "is_attendance": False, "aliases": ["Practical End-sem", "End-sem"]},
    ],
}

ASSESSMENT_TYPES = ["Theory", "Hybrid / Lab", "Practical"]

# Default Assessment Components & Weightages (%)
DEFAULT_ASSESSMENT_WEIGHTS = {
    "CIA 1": 10.0,
    "CIA 2": 25.0,
    "CIA 3": 10.0,
    "End-sem": 50.0,
    "Attendance": 5.0,
}

# Auto-assigned palette for courses (Navy, Slate, Sky Blue harmony)
COURSE_COLORS = [
    "#2F4156",  # Navy
    "#567C8D",  # Slate Teal
    "#4A7C9B",  # Steel Sky
    "#3B5B7A",  # Deep Azure
    "#6B8BA4",  # Dusty Sky
    "#254E70",  # Maritime Blue
    "#5B7A8C",  # Slate Blue
    "#85A5BE",  # Soft Sky
]

# Navy & Sky Blue Theme Colors
COLORS = {
    "primary": "#2F4156",        # Navy
    "primary_hover": "#567C8D",  # Slate Teal hover
    "secondary": "#2F4156",
    "sky_blue": "#C8D9E6",       # Sky Blue
    "sky_tint": "#E9F1F7",       # Light Sky tint
    "accent": "#567C8D",
    "success": "#10B981",
    "warning": "#F59E0B",
    "danger": "#EF4444",
    "background_light": "#F4F7FA",
    "card_light": "#FFFFFF",
    "border_light": "#C8D9E6",
    "text_main": "#2F4156",
    "text_muted": "#567C8D",
}

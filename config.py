import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = os.getenv("UNIPILOT_DB_PATH", str(DATA_DIR / "unipilot.db"))
DATABASE_URL = f"sqlite:///{DB_PATH}"

# Default 5.0 Grade Scale
DEFAULT_GRADE_SCALE_5PT = [
    {"min": 90.0, "max": 100.0, "grade": "O", "points": 5.0},
    {"min": 80.0, "max": 89.99, "grade": "A+", "points": 4.5},
    {"min": 70.0, "max": 79.99, "grade": "A", "points": 4.0},
    {"min": 60.0, "max": 69.99, "grade": "B+", "points": 3.5},
    {"min": 50.0, "max": 59.99, "grade": "B", "points": 3.0},
    {"min": 40.0, "max": 49.99, "grade": "C", "points": 2.0},
    {"min": 0.0, "max": 39.99, "grade": "F", "points": 0.0},
]

# Default Assessment Components & Weightages (%)
DEFAULT_ASSESSMENT_WEIGHTS = {
    "CIA 1": 20.0,
    "CIA 2": 25.0,
    "CIA 3": 25.0,
    "End-sem": 30.0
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

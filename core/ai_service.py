import os
import json
import re
import datetime
from typing import List, Dict, Any, Optional, Tuple, Literal
from pydantic import BaseModel, Field

# Try importing dotenv
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Try importing streamlit for secrets
try:
    import streamlit as st
except ImportError:
    st = None

def get_gemini_api_key() -> str:
    """Reads Gemini API key from st.session_state, st.secrets, or environment variable."""
    key = ""
    if st is not None:
        try:
            # Check session_state only if active
            if hasattr(st, "session_state") and st.session_state.is_attached:
                if "GEMINI_API_KEY" in st.session_state and st.session_state["GEMINI_API_KEY"]:
                    return st.session_state["GEMINI_API_KEY"].strip()
        except Exception:
            pass
        try:
            key = st.secrets.get("GEMINI_API_KEY", "")
        except Exception:
            key = ""
    if not key:
        key = os.getenv("GEMINI_API_KEY", "")
    return key.strip()

# ----------------- PYDANTIC SCHEMAS -----------------

class ExtractedTopic(BaseModel):
    unit: str = Field(description="Unit or Module title, e.g. 'Unit 1: Fundamentals'")
    topic: str = Field(description="Specific topic or chapter name")
    estimated_hours: float = Field(default=1.5, description="Estimated study duration in hours (e.g. 1.0, 1.5, 2.0)")
    difficulty: str = Field(default="medium", description="Difficulty level: 'easy', 'medium', or 'hard'")

class SyllabusExtractionResponse(BaseModel):
    topics: List[ExtractedTopic]

class PlannerAction(BaseModel):
    action_type: str = Field(description="One of: 'shift_all_tasks', 'move_task', 'move_course_tasks', 'push_tasks_from_date', 'add_task', 'delete_task', 'mark_task_done', 'set_day_off'")
    description: str = Field(description="Human-readable explanation of this action")
    params: Dict[str, Any] = Field(default_factory=dict, description="Action-specific parameters")

class AIChatResponse(BaseModel):
    reply: str = Field(description="Conversational answer to the student")
    actions: List[PlannerAction] = Field(default_factory=list, description="List of proposed actions to apply to the planner")

class PlannerIntentResponse(BaseModel):
    """Structured NLU intent extracted by Gemini; Python controller + engine handle all logic & SQLite writes."""
    intent: str = Field(description="Canonical intent name from UniPilot INTENT_REGISTRY")
    course_name: Optional[str] = Field(default=None, description="Target course code, alias, or name if applicable")
    included_courses: List[str] = Field(default_factory=list, description="Explicitly included course codes/names")
    excluded_courses: List[str] = Field(default_factory=list, description="Explicitly excluded course codes/names")
    target_date_iso: Optional[str] = Field(default=None, description="Resolved YYYY-MM-DD deadline or target date if explicit year is known")
    date_text: Optional[str] = Field(default=None, description="Raw date text from user command (e.g. 'December 8', 'tomorrow') for Python ambiguity resolution")
    source_date_iso: Optional[str] = Field(default=None, description="Original session YYYY-MM-DD date if rescheduling/moving")
    source_date_text: Optional[str] = Field(default=None, description="Raw source date phrase (e.g. 'today', 'yesterday')")
    daily_hours: Optional[float] = Field(default=None, description="Requested daily study hours limit")
    completed_hours: Optional[float] = Field(default=None, description="Completed study hours reported by user")
    completed_minutes: Optional[int] = Field(default=None, description="Completed study minutes reported by user")
    task_identifier: Optional[str] = Field(default=None, description="Specific session/topic title or keyword")
    timing_scope: Optional[Literal["one", "selected", "all"]] = Field(default=None, description="Scope for remove_task_timings")
    clear_scope: Optional[Literal["future", "all_scheduled"]] = Field(default=None, description="Scope for clear_study_sessions")
    start_date_iso: Optional[str] = Field(default=None, description="Optional YYYY-MM-DD start of range for clear_planner_items")
    end_date_iso: Optional[str] = Field(default=None, description="Optional YYYY-MM-DD end of range for clear_planner_items")
    date_range_text: Optional[str] = Field(default=None, description="Raw month/range phrase (e.g. 'December', 'Dec 1-31') for clear_planner_items")
    item_types: List[str] = Field(default_factory=list, description="Explicit planner item types: 'study_task', 'study_session', 'fixed_event', 'assignment_deadline'")
    include_fixed: bool = Field(default=False, description="True if user explicitly asked to remove fixed classes/exams/events too")
    include_completed: bool = Field(default=False, description="True only if user explicitly asked to delete completed history")
    start_time: Optional[str] = Field(default=None, description="Optional HH:MM start time ONLY if explicitly requested")
    end_time: Optional[str] = Field(default=None, description="Optional HH:MM end time ONLY if explicitly requested")
    alias: Optional[str] = Field(default=None, description="Alias string for map_course_alias")
    credits: Optional[int] = Field(default=None, description="Course credits for add_course/edit_course")
    topic_title: Optional[str] = Field(default=None, description="Topic name for study tools or update_topic_status")
    component: Optional[str] = Field(default=None, description="Assessment name (e.g. CIA 1, End-sem) for marks intents")
    max_marks: Optional[float] = Field(default=None, description="Max marks for assessment")
    scored_marks: Optional[float] = Field(default=None, description="Scored marks for update_marks")
    target_grade: Optional[str] = Field(default=None, description="Target grade letter for calculate_target_grade")
    commitment_type: Optional[Literal["class", "assignment", "personal", "exam"]] = Field(default=None)
    venue: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    is_revision: bool = Field(default=False, description="True if revision plan or revision task requested")
    attendance_action: Optional[Literal["attended", "missed"]] = Field(default=None, description="For record_attendance intent")
    attendance_count: int = Field(default=1, description="Number of classes attended or missed")
    syllabus_raw_text: Optional[str] = Field(default=None, description="Raw syllabus text for upload_syllabus/extract_syllabus_topics")
    include_timings: bool = Field(default=False, description="True ONLY if the user explicitly requests specific clock timings or time slots (e.g. 'at 4pm', 'with timings')")
    clarification_question: Optional[str] = Field(default=None, description="Question to ask the student if intent/parameters are ambiguous")
    needs_clarification: bool = Field(default=False, description="True if required parameters are missing or ambiguous")
    reasoning: str = Field(default="", description="Brief internal NLU note explaining extracted intent")

class GeneratedTaskItem(BaseModel):
    title: str = Field(description="Actionable study task title, e.g. 'Binary Trees Traversal & Problem Sets'")
    duration_hours: float = Field(default=1.5, description="Estimated study time in hours (0.5 to 3.0)")
    day_offset: int = Field(default=0, description="Day offset from start date (0 = today/start, 1 = tomorrow, etc.)")
    focus_summary: str = Field(default="", description="1-sentence description of what to focus on")

class GeneratedTasksResponse(BaseModel):
    tasks: List[GeneratedTaskItem]

class QuizQuestion(BaseModel):
    question: str
    options: List[str] = Field(description="4 distinct multiple choice options")
    correct_answer: str = Field(description="The exact text of the correct option")
    explanation: str = Field(description="Short explanation of why this answer is correct")

class QuizResponse(BaseModel):
    questions: List[QuizQuestion]

class ExtractedStudyTaskItem(BaseModel):
    title: str = Field(description="Study task title from image")
    course_name: Optional[str] = Field(default=None, description="Course name or alias (e.g. PY, DSA, OS, SE, STAT)")
    unit_topic: Optional[str] = Field(default=None, description="Unit or topic reference if shown (e.g. U3, U4)")
    date_iso: Optional[str] = Field(default=None, description="YYYY-MM-DD only if year explicitly shown")
    date_text: Optional[str] = Field(default=None, description="Raw date text read from image (e.g. '29 Nov')")
    start_time: Optional[str] = Field(default=None, description="HH:MM ONLY if explicitly visible in image")
    end_time: Optional[str] = Field(default=None, description="HH:MM ONLY if explicitly visible in image")
    duration_hours: Optional[float] = Field(default=None, description="Duration ONLY if explicitly stated; never invent")
    category: Optional[str] = Field(default=None, description="e.g. study, revision, practice, lab_prep")
    priority: Optional[str] = Field(default=None, description="high, medium, low if indicated")
    completed: bool = Field(default=False, description="True if visually checked off / crossed out")
    description: Optional[str] = Field(default=None)

class ExtractedExamItem(BaseModel):
    course_name: str = Field(description="Course name or alias read from image")
    exam_type: str = Field(default="Exam", description="Exam type (e.g. CIA, Mid-Sem, End-Sem, Viva, Practical)")
    date_iso: Optional[str] = Field(default=None, description="YYYY-MM-DD if year is explicitly shown in image")
    date_text: str = Field(description="Raw exam date text read from image (e.g. '15 Dec' or '2026-12-15')")
    start_time: Optional[str] = Field(default=None, description="HH:MM ONLY if visibly printed")
    end_time: Optional[str] = Field(default=None, description="HH:MM ONLY if visibly printed")
    venue: Optional[str] = Field(default=None, description="Room/Hall if visibly printed")

class ExtractedAssignmentItem(BaseModel):
    title: str = Field(description="Assignment or project deliverable title")
    course_name: Optional[str] = Field(default=None)
    deadline_iso: Optional[str] = Field(default=None)
    deadline_text: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    estimated_workload_hours: Optional[float] = Field(default=None)

class ExtractedAttendanceRecord(BaseModel):
    course_name: str = Field(description="Course name or code read from the attendance screenshot")
    attended: int = Field(description="Classes attended count")
    held: int = Field(description="Total classes held count")
    total_expected: Optional[int] = Field(default=None, description="Optional expected total classes if shown")

class ExtractedCommitment(BaseModel):
    title: str = Field(description="Title of fixed class, lab, or personal commitment")
    commitment_type: Literal["class", "assignment", "personal", "exam"] = Field(default="class")
    course_name: Optional[str] = Field(default=None, description="Associated course if visible")
    date_iso: Optional[str] = Field(default=None, description="YYYY-MM-DD for one-off date")
    date_text: Optional[str] = Field(default=None, description="Raw date text if year omitted")
    weekday: Optional[int] = Field(default=None, description="0=Mon..6=Sun if recurring weekly")
    is_recurring: bool = Field(default=False)
    start_time: Optional[str] = Field(default=None, description="HH:MM ONLY if explicitly printed")
    end_time: Optional[str] = Field(default=None, description="HH:MM ONLY if explicitly printed")
    venue: Optional[str] = Field(default=None)

class ImageAnalysisResponse(BaseModel):
    """Structured multimodal extraction produced by Gemini; Python validates & creates typed items."""
    document_type: Literal[
        "academic_calendar", "exam_timetable", "class_schedule",
        "syllabus", "attendance_portal", "handwritten_plan",
        "assignment_list", "study_question", "other"
    ] = Field(default="other", description="Detected document layout/type")
    requested_target: Literal[
        "study_tasks", "study_sessions", "exams", "fixed_events",
        "assignments", "syllabus", "attendance", "all_entries", "explanation"
    ] = Field(description="Extraction target prioritized from user instruction")
    reply: str = Field(description="Clear summary of extracted items or answer (NEVER claim database was saved)")
    course_name: Optional[str] = Field(default=None, description="Target course if image focuses on a single course")
    syllabus_raw_text: Optional[str] = Field(default=None)
    syllabus_topics: List[ExtractedTopic] = Field(default_factory=list)
    extracted_study_tasks: List[ExtractedStudyTaskItem] = Field(default_factory=list)
    extracted_exams: List[ExtractedExamItem] = Field(default_factory=list)
    extracted_fixed_events: List[ExtractedCommitment] = Field(default_factory=list)
    extracted_assignments: List[ExtractedAssignmentItem] = Field(default_factory=list)
    attendance_records: List[ExtractedAttendanceRecord] = Field(default_factory=list)
    follow_up_schedule_prompt: Optional[str] = Field(default=None)
    needs_clarification: bool = Field(default=False)
    clarification_question: Optional[str] = Field(default=None)

# ----------------- STANDARD CURRICULUM TOPICS & PARSERS -----------------

STANDARD_COURSE_CURRICULUM: Dict[str, List[Dict[str, Any]]] = {
    "python": [
        {"unit": "Unit 1: Fundamentals", "topic": "Functions, Lambdas & Scope", "estimated_hours": 2.0, "difficulty": "easy"},
        {"unit": "Unit 2: OOP", "topic": "Classes, Inheritance & Polymorphism", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Advanced", "topic": "Decorators, Generators & Context Managers", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 4: Systems", "topic": "File I/O, Serialization & SQLite DB", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 5: Async", "topic": "Asyncio, Threading & Concurrency", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 6: Revision", "topic": "Model Question Papers & Problem Sets", "estimated_hours": 2.0, "difficulty": "medium"}
    ],
    "dsa": [
        {"unit": "Unit 1: Foundations", "topic": "Asymptotic Analysis & Big O Complexity", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 2: Linear Structures", "topic": "Linked Lists, Stacks & Queue Applications", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Trees", "topic": "Binary Search Trees, AVL Trees & Heaps", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 4: Graphs", "topic": "BFS, DFS, Dijkstra & Minimum Spanning Trees", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 5: Algorithms", "topic": "Dynamic Programming & Greedy Strategies", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 6: Revision", "topic": "LeetCode Mediums & Exam Prep", "estimated_hours": 2.0, "difficulty": "medium"}
    ],
    "os": [
        {"unit": "Unit 1: Architecture", "topic": "OS Kernel Architecture & System Calls", "estimated_hours": 2.0, "difficulty": "easy"},
        {"unit": "Unit 2: Processes", "topic": "Process Lifecycle & CPU Scheduling Algorithms", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Concurrency", "topic": "Thread Synchronization, Semaphores & Mutex", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 4: Deadlocks", "topic": "Deadlock Detection, Prevention & Banker's Algo", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 5: Memory", "topic": "Paging, Segmentation & Virtual Memory Replacement", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 6: Storage", "topic": "File System Structure & Disk Scheduling", "estimated_hours": 2.0, "difficulty": "medium"}
    ],
    "statistics": [
        {"unit": "Unit 1: Descriptive", "topic": "Measures of Central Tendency & Dispersion", "estimated_hours": 2.0, "difficulty": "easy"},
        {"unit": "Unit 2: Probability", "topic": "Probability Rules & Bayes Theorem", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Distributions", "topic": "Binomial, Poisson & Normal Distributions", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 4: Inference", "topic": "Hypothesis Testing (Z-tests & t-tests)", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 5: Multivariate", "topic": "ANOVA, Chi-Square Tests & Linear Regression", "estimated_hours": 2.0, "difficulty": "hard"}
    ],
    "software engineering": [
        {"unit": "Unit 1: Process", "topic": "SDLC Models: Agile, Scrum & Waterfall", "estimated_hours": 2.0, "difficulty": "easy"},
        {"unit": "Unit 2: Requirements", "topic": "Requirements Engineering & SRS Specifications", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Design", "topic": "Architectural Design & Gang of Four Design Patterns", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 4: Quality", "topic": "Testing Levels, CI/CD Pipelines & Code Reviews", "estimated_hours": 2.0, "difficulty": "medium"}
    ],
    "research methodolgy": [
        {"unit": "Unit 1: Formulation", "topic": "Problem Identification & Literature Review", "estimated_hours": 2.0, "difficulty": "easy"},
        {"unit": "Unit 2: Design", "topic": "Research Design: Exploratory, Descriptive, Causal", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Sampling", "topic": "Sampling Techniques & Data Collection Tools", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 4: Reporting", "topic": "Data Interpretation, Referencing & Research Ethics", "estimated_hours": 2.0, "difficulty": "medium"}
    ],
    "cpcg": [
        {"unit": "Unit 1: Rasterization", "topic": "Bresenham's Line & Circle Generation Algorithms", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 2: Transformations", "topic": "2D & 3D Affine Transformations & Matrices", "estimated_hours": 2.0, "difficulty": "medium"},
        {"unit": "Unit 3: Clipping", "topic": "Cohen-Sutherland & Liang-Barsky Line Clipping", "estimated_hours": 2.0, "difficulty": "hard"},
        {"unit": "Unit 4: Shading", "topic": "Illumination Models: Phong, Gouraud & Ray Tracing", "estimated_hours": 2.0, "difficulty": "hard"}
    ]
}

def parse_target_date(text: str, today: datetime.date) -> Optional[datetime.date]:
    """Extracts a target calendar deadline from natural language."""
    text = text.lower()
    m_iso = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', text)
    if m_iso:
        try:
            return datetime.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            pass

    months = {
        'jan': 1, 'january': 1, 'feb': 2, 'february': 2, 'mar': 3, 'march': 3,
        'apr': 4, 'april': 4, 'may': 5, 'jun': 6, 'june': 6, 'jul': 7, 'july': 7,
        'aug': 8, 'august': 8, 'sep': 9, 'september': 9, 'oct': 10, 'october': 10,
        'nov': 11, 'november': 11, 'dec': 12, 'december': 12
    }
    m1 = re.search(r'(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*', text)
    if m1:
        d = int(m1.group(1))
        m = months.get(m1.group(2)[:3], 12)
        yr = today.year
        target = datetime.date(yr, m, d)
        if target < today:
            target = datetime.date(yr + 1, m, d)
        return target

    m2 = re.search(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?', text)
    if m2:
        m = months.get(m2.group(1)[:3], 12)
        d = int(m2.group(2))
        yr = today.year
        target = datetime.date(yr, m, d)
        if target < today:
            target = datetime.date(yr + 1, m, d)
        return target

    return None

def parse_study_hours(text: str) -> Optional[float]:
    """Extracts study duration in hours per day from natural language."""
    text = text.lower()
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b', text)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return None

def infer_schedule_from_conversation(
    user_message: str,
    history: List[Dict[str, str]],
    context: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], str]:
    today_str = context.get("today", datetime.date.today().isoformat())
    today = datetime.date.fromisoformat(today_str)

    recent_texts = [m.get("content", "") for m in history[-14:]] + [user_message]
    full_text = " ".join(recent_texts).lower()

    # Look for deadline
    deadline = parse_target_date(user_message, today)
    if not deadline:
        for t in reversed(recent_texts):
            d = parse_target_date(t, today)
            if d:
                deadline = d
                break

    # Look for daily hours
    hours = parse_study_hours(user_message)
    if not hours:
        for t in reversed(recent_texts):
            h = parse_study_hours(t)
            if h:
                hours = h
                break

    if not hours:
        hours = float(context.get("study_limits", {}).get("weekday_limit_hours", 4.0))

    if any(w in user_message.lower() for w in ["explain", "what is", "how do", "tell me about", "why does"]):
        return [], ""

    sched_intent = any(kw in full_text for kw in ["schedule", "syllabus", "plan", "hours", "task", "deadline", "dec", "jan", "exam"])
    if not deadline and not sched_intent:
        return [], ""

    if not deadline:
        deadline = today + datetime.timedelta(days=10)

    enrolled = context.get("enrolled_courses", [])
    if not enrolled:
        return [], ""

    # Check for exclusions (e.g. "except CPCG", "excluding CPCG")
    excluded_names = set()
    m_exc = re.findall(r'(?:except|excluding)\s+([a-zA-Z0-9_\s]+)', full_text)
    for exc_match in m_exc:
        for word in exc_match.split():
            clean_word = word.strip().strip(",.").lower()
            for c in enrolled:
                if clean_word in c["name"].lower():
                    excluded_names.add(c["name"].lower())

    # Check if specific courses were mentioned (without being excluded)
    mentioned_courses = []
    for c in enrolled:
        c_low = c["name"].lower()
        if (c_low in user_message.lower() or any(c_low in t.lower() for t in recent_texts[-3:])) and c_low not in excluded_names:
            mentioned_courses.append(c)

    target_courses = mentioned_courses if mentioned_courses else [
        c for c in enrolled if c["name"].lower() not in excluded_names
    ]

    if not target_courses:
        target_courses = [c for c in enrolled if c["name"].lower() not in excluded_names]

    from core.scheduler import distribute_multi_course_tasks

    courses_with_topics = []
    used_standard_hint = False

    for c in target_courses:
        c_name = c["name"]
        topics = c.get("syllabus_topics", [])
        if not topics or not isinstance(topics, list) or len(topics) == 0:
            std = STANDARD_COURSE_CURRICULUM.get(c_name.lower())
            if not std:
                std = [
                    {"unit": "Unit 1", "topic": f"{c_name} Core Concepts & Foundations", "estimated_hours": 2.0, "difficulty": "easy"},
                    {"unit": "Unit 2", "topic": f"{c_name} Architectural Patterns & Design", "estimated_hours": 2.0, "difficulty": "medium"},
                    {"unit": "Unit 3", "topic": f"{c_name} Advanced Techniques & Problem Sets", "estimated_hours": 2.0, "difficulty": "hard"},
                    {"unit": "Unit 4", "topic": f"{c_name} Comprehensive Exam Revision", "estimated_hours": 2.0, "difficulty": "medium"}
                ]
            topics = std
            used_standard_hint = True

        courses_with_topics.append({
            "course_name": c_name,
            "course_id": c.get("course_id"),
            "topics": topics
        })

    days_off_raw = context.get("days_off", [])
    days_off_set = {datetime.date.fromisoformat(d) for d in days_off_raw if isinstance(d, str)}

    existing_daily = {}
    for t in context.get("scheduled_calendar_tasks", []):
        try:
            d = datetime.date.fromisoformat(t["date"])
            existing_daily[d] = existing_daily.get(d, 0.0) + float(t.get("duration_hours", 1.0))
        except Exception:
            pass

    actions = distribute_multi_course_tasks(
        courses_with_topics=courses_with_topics,
        start_date=today,
        deadline_date=deadline,
        daily_hours_limit=hours,
        days_off=days_off_set,
        existing_daily_hours=existing_daily
    )

    c_names_str = ", ".join([c["course_name"] for c in courses_with_topics])
    msg = (
        f"**I have structured {len(actions)} study tasks** for **{c_names_str}** "
        f"distributed at **{hours:.1f} hours/day** leading up to **{deadline.strftime('%b %d, %Y')}**.\n\n"
    )
    if used_standard_hint:
        msg += "*(For courses without custom syllabus uploads, I used standard university curriculum topics. You can upload custom syllabi anytime above or in the Courses tab).* \n\n"
    msg += "**Review the proposed tasks in the box below and click `[Apply All Changes]` to add them directly to your calendar.**"

    return actions, msg

# ----------------- AI SERVICE CLIENT -----------------

class AIService:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key if api_key is not None else get_gemini_api_key()
        self.client = None
        if self.api_key:
            try:
                from google import genai
                self.client = genai.Client(api_key=self.api_key)
            except Exception:
                self.client = None

    def is_configured(self) -> bool:
        return bool(self.client and self.api_key)

    def generate_text(self, prompt: str, system_instruction: str = "") -> Tuple[Optional[str], Optional[str]]:
        """Generates freeform text using Gemini."""
        if not self.is_configured():
            return None, "Gemini API key is not configured. Add your GEMINI_API_KEY in Settings or secrets."

        models_to_try = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash"]
        last_err = None

        for model_name in models_to_try:
            try:
                from google.genai import types
                config = types.GenerateContentConfig()
                if system_instruction:
                    config.system_instruction = system_instruction

                response = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config
                )
                if response and response.text:
                    return response.text, None
            except Exception as e:
                last_err = str(e)
                continue

        return None, f"AI generation error: {last_err}"

    def generate_json(self, prompt: str, system_instruction: str = "", schema: Optional[Any] = None) -> Tuple[Optional[Any], Optional[str]]:
        """Generates structured JSON with schema validation and one retry on decode errors."""
        if not self.is_configured():
            return None, "Gemini API key is not configured. Add your GEMINI_API_KEY in Settings or secrets."

        models_to_try = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash"]

        for model_name in models_to_try:
            for attempt in range(2):
                try:
                    from google.genai import types
                    config_kwargs: Dict[str, Any] = {"response_mime_type": "application/json"}
                    if schema is not None and attempt == 0:
                        config_kwargs["response_schema"] = schema
                    if system_instruction:
                        config_kwargs["system_instruction"] = system_instruction

                    config = types.GenerateContentConfig(**config_kwargs)

                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=config
                    )
                    raw_text = (response.text or "").strip()
                    if raw_text.startswith("```json"):
                        raw_text = raw_text[7:]
                    if raw_text.startswith("```"):
                        raw_text = raw_text[3:]
                    if raw_text.endswith("```"):
                        raw_text = raw_text[:-3]
                    raw_text = raw_text.strip()

                    parsed = json.loads(raw_text)
                    if schema is not None and hasattr(schema, "model_validate"):
                        validated = schema.model_validate(parsed)
                        return validated.model_dump(), None
                    return parsed, None
                except json.JSONDecodeError as jde:
                    if attempt == 1:
                        return None, f"Failed to parse AI response as valid JSON: {jde}"
                except Exception:
                    if attempt == 0 and schema is not None:
                        # Retry without response_schema in case the model endpoint rejects Pydantic schema constraints
                        continue
                    break

        return None, "Unable to generate JSON response."

    # ----------------- 1. SYLLABUS EXTRACTION -----------------

    def extract_syllabus_topics(self, raw_text: str, course_name: str = "") -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Extracts structured units and topics from syllabus text.
        Guarantees that every Unit and individual Topic is parsed into discrete, actionable items.
        """
        if not raw_text.strip():
            return [], "Syllabus text is empty."

        if self.is_configured():
            prompt = f"""
You are an expert university curriculum parser.
Extract ALL units and ALL specific topics from this syllabus text for the course '{course_name}'.

CRITICAL EXTRACTION REQUIREMENTS:
1. Extract EVERY unit and EVERY individual topic mentioned in the text. Do not summarize or skip any units!
2. The 'unit' field must contain the full unit header (e.g. 'Unit 1: Introduction to Data Structures' or 'Module 2: Advanced OOP').
3. Break down lists and compound sentences into individual, discrete study topics (e.g. 'Dynamic arrays', 'Amortized analysis', 'Sparse matrices').
4. Each item must have:
   - 'unit': Full unit or module title
   - 'topic': Specific topic or subtopic name (clean, without trailing punctuation)
   - 'estimated_hours': Float between 1.0 and 3.0
   - 'difficulty': 'easy', 'medium', or 'hard'

Respond strictly in valid JSON matching:
{{
  "topics": [
    {{
      "unit": "Unit 1: ...",
      "topic": "...",
      "estimated_hours": 2.0,
      "difficulty": "medium"
    }}
  ]
}}

Syllabus Content:
\"\"\"
{raw_text[:12000]}
\"\"\"
"""
            parsed, err = self.generate_json(prompt, schema=SyllabusExtractionResponse)
            topics_candidate = []
            if parsed and isinstance(parsed, dict) and "topics" in parsed and parsed["topics"]:
                topics_candidate = parsed["topics"]
            elif isinstance(parsed, list) and parsed:
                topics_candidate = parsed

            if topics_candidate:
                cleaned = []
                for t in topics_candidate:
                    if isinstance(t, dict):
                        u = str(t.get("unit", "Unit 1")).strip()
                        top = str(t.get("topic", "")).strip().rstrip(".,;: ")
                        if top:
                            hrs = float(t.get("estimated_hours", 2.0))
                            diff = str(t.get("difficulty", "medium")).lower()
                            if diff not in ["easy", "medium", "hard"]:
                                diff = "medium"
                            cleaned.append({
                                "unit": u,
                                "topic": top,
                                "estimated_hours": max(0.5, min(hrs, 4.0)),
                                "difficulty": diff
                            })
                if cleaned:
                    return cleaned, None

        return self._fallback_extract_topics(raw_text)

    def _fallback_extract_topics(self, raw_text: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        topics = []
        current_unit = "Unit 1: Overview & Foundations"

        unit_regex = re.compile(
            r'^(?:UNIT|MODULE|CHAPTER|PART)\s*[-:]?\s*([0-9IVXLCDM]+)[\s:.\-–—]*(.*)$',
            re.IGNORECASE
        )

        for line in lines:
            m_unit = unit_regex.match(line)
            if m_unit:
                num = m_unit.group(1).strip()
                title = m_unit.group(2).strip()
                # Clean out trailing hours like "(10 Hours)"
                title = re.sub(r'\(?\d+\s*(?:hrs?|hours?)\)?', '', title, flags=re.IGNORECASE).strip(" :-–—")
                current_unit = f"Unit {num}: {title}" if title else f"Unit {num}"
                continue

            # Strip leading numbers or bullets (e.g. "1.1", "a)", "-", "*")
            cleaned_line = re.sub(r'^(?:[0-9]+(?:\.[0-9]+)*|\([a-z0-9]+\)|[•\-\*\>])\s*', '', line)

            # Split by commas or semicolons or periods followed by capital letter
            chunks = re.split(r'[,;]|\.\s+(?=[A-Z])', cleaned_line)
            for chunk in chunks:
                chunk = chunk.strip().strip("-–* ")
                # Strip duration indicators
                chunk = re.sub(r'\(?\d+\s*(?:hrs?|hours?)\)?', '', chunk, flags=re.IGNORECASE).strip(" :-–—").rstrip(".,;: ")
                if len(chunk) > 3 and not chunk.lower().startswith("hours"):
                    lower = chunk.lower()
                    if any(w in lower for w in ["intro", "basic", "overview", "definition", "history", "syntax"]):
                        diff = "easy"
                        hrs = 1.5
                    elif any(w in lower for w in ["advanced", "internal", "deep", "complex", "optimization", "proof", "concurrency", "distributed"]):
                        diff = "hard"
                        hrs = 2.5
                    else:
                        diff = "medium"
                        hrs = 2.0

                    topics.append({
                        "unit": current_unit,
                        "topic": chunk,
                        "estimated_hours": hrs,
                        "difficulty": diff
                    })

        if not topics:
            topics.append({
                "unit": "Unit 1: Core Concepts",
                "topic": "Fundamentals & Course Overview",
                "estimated_hours": 2.0,
                "difficulty": "medium"
            })
        elif len(topics) > 25:
            # Calibrate micro-topic estimates so large bulleted syllabi stay realistic (~25-45h total)
            scale = 0.5 if len(topics) <= 45 else 0.35
            for item in topics:
                item["estimated_hours"] = max(0.5, round(item["estimated_hours"] * scale * 2) / 2.0)

        return topics, None

    # ----------------- 2. STRUCTURED NLU INTENT & EXPLANATION -----------------

    @staticmethod
    def _match_course_mentions(text: str, enrolled_courses: List[Dict[str, Any]]) -> List[str]:
        """Deterministically matches course names, abbreviations, and aliases mentioned in text."""
        text_lower = text.lower()
        matches: List[str] = []
        builtin_map = {
            "py": ["python", "python programming"],
            "python programming": ["python"],
            "dsa": ["data structures", "data structures and algorithms", "data structures & algorithms"],
            "os": ["operating system", "operating systems"],
            "operating system": ["os", "operating systems"],
            "se": ["software engineering", "software engg", "swe"],
            "stat": ["statistics", "stats"],
            "stats": ["statistics", "stat"],
            "rm": ["research methodology", "research methodolgy"],
            "cpcg": ["computer graphics", "c programming"],
        }
        for c in enrolled_courses:
            cname = str(c.get("name", "")).strip()
            if not cname:
                continue
            cname_lower = cname.lower()
            words = [w for w in re.split(r'[\s\-_/]+', cname_lower) if len(w) >= 2]
            acronym = "".join(w[0] for w in cname.split() if w and w[0].isalnum()).lower()
            candidate_terms = {cname_lower}
            candidate_terms.update(str(a).lower() for a in c.get("aliases", []) if a)
            if cname_lower in builtin_map:
                candidate_terms.update(builtin_map[cname_lower])
            for k, vals in builtin_map.items():
                if cname_lower in vals or any(v == cname_lower for v in vals):
                    candidate_terms.add(k)
                    candidate_terms.update(vals)
            if (
                any(re.search(r'\b' + re.escape(term) + r'\b', text_lower) for term in candidate_terms)
                or any(len(w) >= 3 and re.search(r'\b' + re.escape(w) + r'\b', text_lower) for w in words)
                or (len(acronym) >= 2 and re.search(r'\b' + re.escape(acronym) + r'\b', text_lower))
            ):
                if cname not in matches:
                    matches.append(cname)
        return matches

    @staticmethod
    def _parse_number_words(text: str) -> str:
        """Converts small English number words to digits for deterministic NLU parsing."""
        word_map = {
            "half": "0.5",
            "one": "1",
            "two": "2",
            "three": "3",
            "four": "4",
            "five": "5",
            "six": "6",
            "seven": "7",
            "eight": "8",
            "nine": "9",
            "ten": "10",
            "twelve": "12",
        }
        out = text
        for word, digit in word_map.items():
            out = re.sub(r'\b' + word + r'\b', digit, out, flags=re.IGNORECASE)
        return out

    def extract_planner_intent(
        self,
        history: List[Dict[str, str]],
        user_message: str,
        context: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], Optional[str]]:
        """
        Pure NLU layer: extracts structured PlannerIntentResponse from natural language.
        Gemini NEVER generates calendar dates/slots or mutates the timetable directly.
        """
        today_str = context.get("today", datetime.date.today().isoformat())
        course_summaries = [
            {
                "name": c.get("name"),
                "exam_date": c.get("exam_date"),
                "has_syllabus": c.get("has_syllabus_uploaded"),
                "pending_topics_count": len(c.get("pending_topics", [])),
            }
            for c in context.get("enrolled_courses", context.get("courses", []))
        ]
        recent_tasks = [
            {
                "id": t.get("id"),
                "title": t.get("title"),
                "course_name": t.get("course_name"),
                "date": t.get("date"),
                "start_time": t.get("start_time"),
                "end_time": t.get("end_time"),
                "duration_hours": t.get("duration_hours"),
                "completed_minutes": t.get("completed_minutes", 0),
                "is_done": t.get("is_done", False),
            }
            for t in context.get("tasks", [])[:40]
        ]

        if self.is_configured():
            system_instruction = f"""
You are the Natural Language Understanding (NLU) parser for UniPilot.
Current Date: {today_str}

IMPORTANT ARCHITECTURAL RULES:
- DO NOT create a study schedule, DO NOT invent task times/dates, and DO NOT claim any action has been saved or completed.
- Your ONLY job is to classify the student's intent and extract explicit structured parameters from the user's message and recent conversation.
- The deterministic Python scheduling engine will compute all dates, slots, priorities, and conflicts afterward.
- If the user mentions a date without an explicit year (e.g. 'December 8' or 'Dec 15'), put the exact phrase in `date_text` (e.g. 'December 8') and leave `target_date_iso` null so the Python validator checks year ambiguity safely.
- Leave `include_timings` false unless the user explicitly asks to add specific clock times/time slots to their calendar tasks.

ENROLLED COURSES:
{json.dumps(course_summaries, indent=2)}

RECENT SCHEDULED SESSIONS:
{json.dumps(recent_tasks, indent=2)}

PREFERENCES:
{json.dumps(context.get("settings", {}), indent=2)}

Choose `intent` strictly from UniPilot's Centralized Action Registry:
STUDY PLANNER:
- 'generate_study_plan': create/update study plan or revision plan (`is_revision=true`) across courses.
- 'reschedule_study_plan': rebalance or reschedule overdue planner sessions.
- 'reschedule_missed_session': missed a specific session and want remaining work moved forward.
- 'move_study_session': move a specific task/session to another date.
- 'update_study_session': edit title, duration, date, or timings of a study session.
- 'update_session_progress': log completed minutes or hours on a task.
- 'remove_task_timings': remove time-of-day timings from one (`timing_scope='one'`), selected (`timing_scope='selected'`), or all eligible tasks (`timing_scope='all'`).
- 'clear_study_sessions': clear upcoming (`clear_scope='future'`) or all scheduled non-completed study sessions (`clear_scope='all_scheduled'`). Never touches fixed events/exams.
- 'clear_planner_items': clear typed planner items (`item_types`: subset of `'study_task'`, `'study_session'`, `'fixed_event'`, `'assignment_deadline'`) in an optional date window (`start_date_iso`/`end_date_iso` or `date_range_text` like `'December'`). Use this for "delete everything in planner", "remove everything in December", or "remove fixed ones also" (`include_fixed=true`).
- 'update_subject_filters': exclude or include courses from automated study scheduling.
- 'get_pending_topics': show remaining unfinished syllabus topics.
- 'get_study_schedule': show scheduled sessions/tasks.

COURSES:
- 'add_course', 'edit_course', 'delete_course', 'map_course_alias', 'upload_syllabus', 'extract_syllabus_topics', 'update_topic_status'

ACADEMIC EVENTS:
- 'add_exam', 'update_exam', 'add_class_event', 'add_assignment_deadline', 'extract_calendar_events'

ATTENDANCE:
- 'record_attendance', 'calculate_safe_absences', 'calculate_attendance_recovery'

MARKS:
- 'add_assessment', 'update_marks', 'calculate_target_grade'

STUDY TOOLS:
- 'generate_notes', 'generate_quiz', 'generate_flashcards', 'explain_concept'

GENERAL:
- 'get_academic_summary', 'get_upcoming_deadlines', 'get_academic_status', 'generate_weekly_report', 'clarify'
"""
            history_text = "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in history[-12:]])
            prompt = f"Conversation history:\n{history_text}\n\nLatest user message:\n{user_message}\n\nExtract the structured PlannerIntentResponse JSON."
            try:
                parsed, err = self.generate_json(prompt, system_instruction=system_instruction, schema=PlannerIntentResponse)
                if parsed and isinstance(parsed, dict) and parsed.get("intent"):
                    from core.intent_registry import canonicalize_intent_name
                    if parsed["intent"] == "generate_revision_plan":
                        parsed["is_revision"] = True
                    parsed["intent"] = canonicalize_intent_name(parsed["intent"])
                    return parsed, None
            except Exception:
                pass

        return self._fallback_extract_intent(user_message, context, history=history), None

    def _fallback_extract_intent(
        self,
        user_message: str,
        context: Dict[str, Any],
        history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """Deterministic offline NLU extractor supporting every action in INTENT_REGISTRY."""
        from core.intent_registry import is_affirmation, is_rejection

        raw = user_message.strip()
        norm = self._parse_number_words(raw)
        lower = norm.lower()
        courses = context.get("enrolled_courses", context.get("courses", []))
        matched_courses = self._match_course_mentions(raw, courses)
        primary_course = matched_courses[0] if matched_courses else None

        has_explicit_timings = bool(
            re.search(r'\b(with\s+timings?|add\s+timings?|time\s*slots?|schedule\s+times?|at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)|from\s+\d{1,2}(?::\d{2})?\s*(?:am|pm))\b', lower)
        )
        base: Dict[str, Any] = {
            "intent": "get_academic_status",
            "course_name": primary_course,
            "included_courses": [],
            "excluded_courses": [],
            "target_date_iso": None,
            "date_text": None,
            "source_date_iso": None,
            "source_date_text": None,
            "daily_hours": None,
            "completed_hours": None,
            "completed_minutes": None,
            "task_identifier": None,
            "timing_scope": None,
            "clear_scope": None,
            "start_date_iso": None,
            "end_date_iso": None,
            "date_range_text": None,
            "item_types": [],
            "include_fixed": False,
            "include_completed": False,
            "start_time": None,
            "end_time": None,
            "alias": None,
            "credits": None,
            "topic_title": None,
            "component": None,
            "max_marks": None,
            "scored_marks": None,
            "target_grade": None,
            "commitment_type": None,
            "venue": None,
            "description": None,
            "is_revision": False,
            "attendance_action": None,
            "attendance_count": 1,
            "syllabus_raw_text": None,
            "include_timings": has_explicit_timings,
            "clarification_question": None,
            "needs_clarification": False,
            "reasoning": "Deterministic NLU fallback",
        }

        # 0. Explicit Timing Removal (MUST be checked BEFORE move/delete/clear!)
        if re.search(r'\b(remove|clear|strip|drop)\b.*\b(timings?|times?|time\s*slots?)\b', lower) or (
            ("date-only" in lower or "all-day" in lower or "all day" in lower) and "task" in lower
        ):
            base["intent"] = "remove_task_timings"
            if "all" in lower or "every" in lower:
                base["timing_scope"] = "all"
            elif matched_courses:
                base["timing_scope"] = "selected"
                base["included_courses"] = matched_courses
            else:
                base["timing_scope"] = "one"
            return base

        # 1. Clear planner items vs study sessions (Bugs 1, 2, 3)
        month_rx = r'\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b'
        m_month = re.search(month_rx, lower)
        range_m = re.search(r'(\d{4}-\d{2}-\d{2})\s*(?:to|through|-|until)\s*(\d{4}-\d{2}-\d{2})', lower)
        has_clear_verb = bool(re.search(r'\b(clear|delete|remove|wipe|empty)\b', lower)) or ("meant for" in lower and ("everything" in lower or "all" in lower))
        asks_everything = ("everything" in lower or "all entries" in lower or "all items" in lower or "all planner" in lower)
        asks_fixed = any(w in lower for w in ["fixed", "exam", "exams", "viva", "cia", "class", "classes"])
        asks_done = any(w in lower for w in ["including completed", "include completed", "completed ones too", "even completed"])

        if (has_clear_verb and (asks_everything or asks_fixed or m_month or range_m or "planner" in lower or "session" in lower or "task" in lower or "assignment" in lower)):
            # Specific check: "Clear all currently scheduled study sessions from my planner." -> study sessions only
            if ("study session" in lower or "scheduled session" in lower or "scheduled study" in lower) and not asks_everything and not asks_fixed and not m_month and not range_m:
                base["intent"] = "clear_study_sessions"
                base["clear_scope"] = "future" if ("future" in lower or "upcoming" in lower) else "all_scheduled"
                base["item_types"] = ["study_task", "study_session"]
                return base

            base["intent"] = "clear_planner_items"
            base["include_completed"] = asks_done
            if range_m:
                base["start_date_iso"] = range_m.group(1)
                base["end_date_iso"] = range_m.group(2)
            elif m_month:
                base["date_range_text"] = m_month.group(1)

            if asks_everything:
                base["item_types"] = ["study_task", "study_session", "fixed_event", "assignment_deadline"]
                base["include_fixed"] = True
            else:
                sel_types: List[str] = []
                if "study task" in lower or "tasks" in lower:
                    sel_types.append("study_task")
                if "study session" in lower or "sessions" in lower:
                    sel_types.append("study_session")
                if asks_fixed:
                    sel_types.append("fixed_event")
                    base["include_fixed"] = True
                if "assignment" in lower or "deadline" in lower:
                    sel_types.append("assignment_deadline")
                if not sel_types:
                    sel_types = ["study_task", "study_session", "fixed_event", "assignment_deadline"]
                base["item_types"] = sel_types
            return base

        # 2. Course Alias Mapping
        alias_m = re.search(r'\b(?:map|alias)\s+["\']?([a-zA-Z0-9\s\-&]+?)["\']?\s+(?:to|as|for)\s+([a-zA-Z0-9\s\-&]+)', raw, flags=re.IGNORECASE)
        if alias_m and ("alias" in lower or "map" in lower):
            base["intent"] = "map_course_alias"
            base["alias"] = alias_m.group(1).strip()
            base["course_name"] = alias_m.group(2).strip()
            return base

        # 3. Syllabus paste
        if ("unit " in lower or "module " in lower) and len(raw) > 80:
            base["intent"] = "upload_syllabus"
            base["syllabus_raw_text"] = raw
            return base

        # 4. Exclude subject command
        excl_match = re.search(r'(?:exclude|skip|drop)\s+([a-zA-Z0-9\s,&+\-]+?)(?:\s+from\s+(?:my\s+)?(?:study\s+)?plan|$)', raw, flags=re.IGNORECASE)
        if excl_match and ("study plan" in lower or "schedule" in lower or "exclude" in lower):
            seg = excl_match.group(1)
            excl_courses = self._match_course_mentions(seg, courses)
            if not excl_courses:
                tokens = [t.strip() for t in re.split(r'[,&]|\band\b', seg) if t.strip()]
                excl_courses = tokens
            base["intent"] = "update_subject_filters"
            base["excluded_courses"] = excl_courses
            return base

        # 5. Mark syllabus topic completed
        if ("mark" in lower or "completed" in lower) and "topic" in lower and primary_course:
            base["intent"] = "update_topic_status"
            m_top = re.search(r'(?:mark|set)\s+(.+?)\s+(?:as\s+)?(?:done|completed)', raw, flags=re.IGNORECASE)
            if m_top:
                base["topic_title"] = m_top.group(1).strip()
            return base

        # 6. Missed session / overdue reschedule
        if "missed" in lower and ("session" in lower or primary_course or "today" in lower):
            base["intent"] = "reschedule_missed_session"
            if "today" in lower:
                base["source_date_text"] = "today"
            elif "yesterday" in lower:
                base["source_date_text"] = "yesterday"
            return base
        if "reschedule" in lower and ("overdue" in lower or "study plan" in lower or "schedule" in lower or "all" in lower):
            base["intent"] = "reschedule_study_plan"
            return base
        if "reschedule" in lower:
            base["intent"] = "reschedule_missed_session"
            if "today" in lower:
                base["source_date_text"] = "today"
            return base

        # 7. Move session command
        if "move" in lower and ("session" in lower or "task" in lower or primary_course):
            base["intent"] = "move_study_session"
            if "tomorrow" in lower:
                base["date_text"] = "tomorrow"
            elif "next week" in lower:
                base["date_text"] = "next week"
            else:
                dm = re.search(r'\bto\s+([a-zA-Z0-9,\s\-]+)$', raw, flags=re.IGNORECASE)
                if dm:
                    base["date_text"] = dm.group(1).strip()
            return base

        # 8. Completed hours / progress update
        prog_match = re.search(r'(?:completed|finished|did|studied)\s+(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h|minutes?|mins?|m)\b', lower)
        if prog_match:
            val = float(prog_match.group(1))
            unit_str = prog_match.group(0)
            base["intent"] = "update_session_progress"
            if "min" in unit_str or unit_str.endswith("m"):
                base["completed_minutes"] = int(round(val))
            else:
                base["completed_hours"] = val
            return base

        # 9. Add assignment deadline / class event
        if "assignment" in lower or "project deadline" in lower or "submission" in lower:
            if any(w in lower for w in ["add", "set", "create", "due", "deadline"]):
                base["intent"] = "add_assignment_deadline"
                base["commitment_type"] = "assignment"
                date_m = re.search(r'(?:on|due|by|before|for)\s+([a-zA-Z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+[a-zA-Z]+(?:\s+\d{4})?|\d{4}-\d{2}-\d{2}|tomorrow)', norm, flags=re.IGNORECASE)
                if date_m:
                    base["date_text"] = date_m.group(1).strip()
                return base

        if any(w in lower for w in ["add class", "add lecture", "add lab", "fixed event", "class every"]):
            base["intent"] = "add_class_event"
            base["commitment_type"] = "class"
            return base

        # 10. Exam date add/update
        if "exam" in lower and any(w in lower for w in ["set", "add", "update", "schedule", "on", "is"]):
            base["intent"] = "add_exam" if "add" in lower else "update_exam"
            date_m = re.search(r'(?:on|for|is|by)\s+([a-zA-Z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+[a-zA-Z]+(?:\s+\d{4})?|\d{4}-\d{2}-\d{2})', norm, flags=re.IGNORECASE)
            if date_m:
                base["date_text"] = date_m.group(1).strip()
            return base

        # 11. Courses CRUD
        if re.search(r'\badd\s+course\b', lower):
            base["intent"] = "add_course"
            cm = re.search(r'add\s+course\s+(.+?)(?:\s+\(\d+\s*credits?\)|\s+with\s+\d+\s*credits?)?$', raw, flags=re.IGNORECASE)
            if cm:
                base["course_name"] = cm.group(1).strip()
            cr_m = re.search(r'(\d+)\s*credits?', lower)
            if cr_m:
                base["credits"] = int(cr_m.group(1))
            return base

        # 12. Attendance calculation & recording
        if any(w in lower for w in ["can i miss", "safe absence", "safe to miss", "bunk"]):
            base["intent"] = "calculate_safe_absences"
            return base
        if any(w in lower for w in ["recover attendance", "must attend", "reach 85", "reach cutoff", "classes needed"]):
            base["intent"] = "calculate_attendance_recovery"
            return base
        if "attendance" in lower or "attended" in lower or "missed class" in lower:
            base["intent"] = "record_attendance"
            base["attendance_action"] = "missed" if ("missed" in lower or "absent" in lower) else "attended"
            cnt_m = re.search(r'\b(\d+)\s*(?:more\s+)?(?:classes?|lectures?)', lower)
            if cnt_m:
                base["attendance_count"] = int(cnt_m.group(1))
            return base

        # 13. Marks / CGPA
        if "target grade" in lower or "need in end" in lower or "marks needed" in lower:
            base["intent"] = "calculate_target_grade"
            return base
        if any(w in lower for w in ["update marks", "scored", "cia 1", "cia 2", "cia 3", "end-sem"]):
            base["intent"] = "update_marks"
            m_sc = re.search(r'(\d+(?:\.\d+)?)\s*(?:/|out of)\s*(\d+(?:\.\d+)?)', lower)
            if m_sc:
                base["scored_marks"] = float(m_sc.group(1))
                base["max_marks"] = float(m_sc.group(2))
            for comp_pat in ["CIA 1", "CIA 2", "CIA 3", "End-sem"]:
                if comp_pat.lower() in lower:
                    base["component"] = comp_pat
                    break
            return base

        # 14. Study tools
        if "flashcard" in lower:
            base["intent"] = "generate_flashcards"
            return base
        if "quiz" in lower:
            base["intent"] = "generate_quiz"
            return base
        if "notes" in lower and any(w in lower for w in ["generate", "create", "make", "give", "write"]):
            base["intent"] = "generate_notes"
            return base
        if lower.startswith(("explain ", "what is ", "how does ", "why does ", "define ")):
            base["intent"] = "explain_concept"
            return base

        # 15. General queries
        if any(w in lower for w in ["pending topic", "remaining topic", "unfinished topic", "topics left", "what topics"]):
            base["intent"] = "get_pending_topics"
            return base
        if any(w in lower for w in ["my schedule", "study schedule", "what is scheduled", "show schedule", "show tasks"]):
            base["intent"] = "get_study_schedule"
            return base
        if any(w in lower for w in ["upcoming deadline", "upcoming exam", "deadlines"]):
            base["intent"] = "get_upcoming_deadlines"
            return base
        if "weekly report" in lower:
            base["intent"] = "generate_weekly_report"
            return base
        if any(w in lower for w in ["summary", "overview", "academic summary"]):
            base["intent"] = "get_academic_summary"
            return base

        # 16. Revision & Study plan generation
        if "revision" in lower and any(w in lower for w in ["plan", "schedule", "generate", "exam", "create", "make"]):
            base["intent"] = "generate_study_plan"
            base["is_revision"] = True
            hours = parse_study_hours(norm)
            if hours:
                base["daily_hours"] = hours
            date_m = re.search(r'(?:until|by|before|for|on)\s+([a-zA-Z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+[a-zA-Z]+(?:\s+\d{4})?|\d{4}-\d{2}-\d{2}|tomorrow)', norm, flags=re.IGNORECASE)
            if date_m:
                base["date_text"] = date_m.group(1).strip()
            return base

        hours = parse_study_hours(norm)
        date_m = re.search(r'(?:until|till|by|before|up to|to)\s+([a-zA-Z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+[a-zA-Z]+(?:\s+\d{4})?|\d{4}-\d{2}-\d{2}|tomorrow)', norm, flags=re.IGNORECASE)
        if any(w in lower for w in ["schedule", "study plan", "plan", "hours daily", "every day", "per day"]) or (hours is not None) or date_m:
            base["intent"] = "generate_study_plan"
            base["daily_hours"] = hours
            if date_m:
                base["date_text"] = date_m.group(1).strip()
            if "except" in lower or "exclude" in lower:
                after_exc = re.split(r'\b(?:except|excluding|exclude|without)\b', raw, flags=re.IGNORECASE)[-1]
                base["excluded_courses"] = self._match_course_mentions(after_exc, courses)
                base["included_courses"] = [c for c in matched_courses if c not in base["excluded_courses"]]
            elif matched_courses:
                base["included_courses"] = matched_courses
            return base

        # Multi-turn follow-up ONLY when NOT yes/no
        if history and len(norm.split()) <= 5 and not is_rejection(raw) and not is_affirmation(raw):
            last_assistant = next((m["content"].lower() for m in reversed(history) if m["role"] == "assistant"), "")
            if any(w in last_assistant for w in ["year", "date", "hours", "deadline", "schedule"]):
                base["intent"] = "generate_study_plan"
                base["daily_hours"] = hours
                if not date_m:
                    base["date_text"] = raw
                return base

        return base

    def explain_schedule_proposal(
        self,
        user_message: str,
        proposal: Dict[str, Any],
        context: Dict[str, Any],
    ) -> str:
        """
        Turns the Python engine's computed ScheduleProposal into a transparent explanation.
        STRICT RULE (Failure A Fix): Never report changes as already saved before DB commit.
        """
        proposed_new = proposal.get("proposed_new", [])
        proposed_moves = proposal.get("proposed_moves", [])
        proposed_updates = proposal.get("proposed_updates", [])
        proposed_deletes = proposal.get("proposed_deletes", [])
        new_count = len(proposed_new)
        moved_count = len(proposed_moves)
        updated_count = len(proposed_updates)
        deleted_count = len(proposed_deletes)
        total_hours = round(sum(float(s.get("duration_hours", 0.0) or 0.0) for s in proposed_new), 2)
        shortfall = float(proposal.get("shortfall_hours", 0.0) or 0.0)
        conflicts = proposal.get("conflicts", [])
        missing = proposal.get("missing_data_warnings", [])
        unscheduled = proposal.get("unscheduled_work", [])
        summary = proposal.get("summary", "")
        metrics = proposal.get("workload_metrics") or {}

        has_changes = bool(new_count or moved_count or updated_count or deleted_count)
        lines: List[str] = []
        if has_changes:
            lines.append("**Proposal Ready (Awaiting Your Approval — 0 changes saved to database yet)**")
        if summary:
            lines.append(summary)
        if metrics:
            lines.append(
                f"- **Workload Breakdown:** Scheduled **{metrics.get('scheduled_hours', total_hours):.1f}h** "
                f"out of **{metrics.get('available_window_capacity_hours', 0):.1f}h** window capacity "
                f"({metrics.get('window_utilization_pct', 0):.1f}% capacity used); "
                f"remaining syllabus load is **{metrics.get('remaining_topic_hours', 0):.1f}h** "
                f"(already completed: {metrics.get('already_completed_hours', 0):.1f}h)."
            )
        if shortfall > 0:
            lines.append(
                f"- **Capacity Shortfall:** {shortfall:.1f}h ({len(unscheduled)} item(s) did not fit within the requested window)."
            )
        if missing:
            lines.append(f"- **Notes / Missing Syllabi:** {' '.join(missing)}")
        if conflicts:
            lines.append(f"- **Schedule Alerts:** {'; '.join(conflicts[:3])}")
        if has_changes:
            lines.append("Click **Approve & Save** below (or reply `yes`) to save, or **Reject** / reply `no` to cancel.")
        return "\n".join(lines) if lines else "No scheduling changes were proposed."

    def analyze_image_with_prompt(
        self,
        image_bytes: bytes,
        mime_type: str,
        user_prompt: str,
        context: Dict[str, Any],
        history: Optional[List[Dict[str, str]]] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Multimodal Gemini vision analyzer: inspects an uploaded image + user instruction and returns
        validated `ImageAnalysisResponse` JSON without touching SQLite or inventing schedules/timings.
        """
        if not image_bytes:
            return None, "Uploaded image appears empty."
        if not self.is_configured():
            return None, "Gemini API key is required to visually analyze uploaded images. Add your GEMINI_API_KEY in Profile & Settings or secrets."

        today_str = context.get("today", datetime.date.today().isoformat())
        course_names = [c.get("name") for c in context.get("enrolled_courses", context.get("courses", [])) if c.get("name")]
        course_aliases = context.get("course_aliases", {})
        history_text = "\n".join([f"{m['role'].capitalize()}: {m['content']}" for m in (history or [])[-8:]])

        system_instruction = f"""
You are UniPilot AI's multimodal academic extractor.
Current Date: {today_str}
Enrolled Courses: {json.dumps(course_names)}
Course Aliases: {json.dumps(course_aliases)}

CRITICAL RULES (MUST OBEY ALL):
1. PRIORITIZE THE USER'S EXPLICIT INSTRUCTION FIRST!
   - If the user says "Study tasks from this" or asks for study tasks -> set `requested_target = "study_tasks"` and put items into `extracted_study_tasks`. Do NOT convert them into exams!
   - If the user asks for exams / date sheet -> set `requested_target = "exams"` and put items into `extracted_exams`.
   - If the user asks for assignments / deadlines -> set `requested_target = "assignments"` and put items into `extracted_assignments`.
   - If the user asks for class timetable / fixed events -> set `requested_target = "fixed_events"` and put items into `extracted_fixed_events`.
   - If the user asks for syllabus / topics -> set `requested_target = "syllabus"` and put units/topics into `syllabus_topics`.
   - If the user asks for attendance -> set `requested_target = "attendance"` and fill `attendance_records`.
   - If the user asks for "all calendar entries" or uploads without specifying -> separate tasks, exams, fixed events, and assignments into their OWN respective lists without mixing them (`requested_target = "all_entries"` if mixed, or the clearest specific target).
   - If the image is a homework/theory question or diagram -> set `requested_target = "explanation"`.
2. NEVER confuse revision tasks (e.g. "DSA U3, U4 REV", "PY Revision", "Study OS U5") with examinations! Only actual CIA/Mid-Sem/End-Sem/Viva/Quiz/Exam entries are exams.
3. NEVER invent missing clock timings (`start_time` / `end_time`) or durations! Leave `start_time`, `end_time`, and `duration_hours` null when not explicitly written in the image.
4. Map course abbreviations/aliases (PY=Python, DSA=DSA/Data Structures, OS=Operating Systems, SE=Software Engineering, STAT=Statistics) to their visible course name/alias cleanly.
5. NEVER claim database records have already been saved.
"""
        text_part = (
            f"Recent conversation:\n{history_text}\n\n"
            f"User instruction with image: {user_prompt or 'Analyze this image and extract only the relevant typed items.'}\n\n"
            f"Respond strictly in valid JSON matching ImageAnalysisResponse."
        )

        models_to_try = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash"]
        for model_name in models_to_try:
            for attempt in range(2):
                try:
                    from google.genai import types
                    img_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type or "image/png")
                    config_kwargs: Dict[str, Any] = {
                        "response_mime_type": "application/json",
                        "system_instruction": system_instruction,
                    }
                    if attempt == 0:
                        config_kwargs["response_schema"] = ImageAnalysisResponse
                    config = types.GenerateContentConfig(**config_kwargs)

                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=[img_part, text_part],
                        config=config,
                    )
                    raw_text = (response.text or "").strip()
                    if raw_text.startswith("```json"):
                        raw_text = raw_text[7:]
                    if raw_text.startswith("```"):
                        raw_text = raw_text[3:]
                    if raw_text.endswith("```"):
                        raw_text = raw_text[:-3]
                    parsed = json.loads(raw_text.strip())
                    validated = ImageAnalysisResponse.model_validate(parsed)
                    return validated.model_dump(), None
                except json.JSONDecodeError as jde:
                    if attempt == 1:
                        return None, f"Failed to parse AI image analysis JSON: {jde}"
                except Exception:
                    if attempt == 0:
                        continue
                    break

        return None, "Unable to analyze uploaded image with Gemini."

    # ----------------- 2b. LEGACY CHAT WRAPPER (BACKWARD COMPATIBLE) -----------------

    def chat_with_planner(
        self,
        history: List[Dict[str, str]],
        user_message: str,
        context: Dict[str, Any]
    ) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        """
        Processes a chat message with academic context and extracts proposed planner actions.
        Returns:
            (reply_text, list_of_actions, error_message)
        """
        today_str = context.get("today", datetime.date.today().isoformat())

        if self.is_configured():
            system_instruction = f"""
You are UniPilot AI, the student's central academic co-pilot and planner manager.
Current Date: {today_str}

LIVE ACADEMIC CONTEXT:
{json.dumps(context, indent=2)}

CRITICAL INSTRUCTIONS:
1. You have COMPLETE, real-time access to the student's enrolled courses, attendance records, exam dates, and scheduled tasks in the context above.
2. NEVER ask the student to list or re-type their courses or topics! You ALREADY have all their enrolled courses and syllabus topics in the LIVE ACADEMIC CONTEXT above. Use them directly to synthesize concrete study sessions!
3. SYLLABUS & TOPIC-BASED TASK SCHEDULING:
   - Each course in 'enrolled_courses' has 'has_syllabus_uploaded' and 'syllabus_topics'.
   - When the student asks to create tasks based on their syllabus (e.g. 'schedule tasks based on syllabus for Python to complete by Dec 8', or 'assign days and hours to complete my syllabus by the deadline'):
     a) Read the actual topics from 'syllabus_topics' for the requested course(s). If no syllabus was uploaded yet for a course, infer standard university topics for that course name.
     b) Evenly distribute the topics across the calendar days between today and the target deadline date.
     c) Assign appropriate study durations (e.g. 1.0h to 2.5h) per task according to the student's study hour limits.
     d) Immediately EMIT 'add_task' actions for EVERY topic so the student can add them to their calendar!
4. If the user asks to schedule study time across courses (e.g. '4 hours each day until 8th dec for all courses except CPCG'):
   YOU MUST PROPOSE THE CONCRETE ACTIONS IMMEDIATELY in the 'actions' list!
   Do NOT ask the user what courses or topics to cover—distribute the study topics from their courses up to the target date!
   Break down the study hours across the available days between today and the target date, distributing among the eligible courses.
5. If the user asks to set an exam date (e.g. 'set exam for OS on Dec 15'), emit a 'set_exam_date' action!
6. If the user asks to update attendance (e.g. 'I attended 3 more classes in Python'), emit an 'update_attendance' action!
7. If the user asks to remove a task or course, emit 'delete_task' or 'delete_course'!
8. If the user asks to reschedule overdue tasks or shift the calendar, emit 'reschedule_overdue' or 'shift_all_tasks'!
9. If the user pastes or provides syllabus content in the chat (e.g. 'here is syllabus for OS: Unit 1...', or 'extract syllabus for Python...'):
   Extract ALL units and discrete topics and immediately emit a 'save_syllabus' action with:
   params: {{"course_name": "...", "syllabus_text": "...", "topics": [{{"unit": "Unit 1: ...", "topic": "...", "estimated_hours": 2.0, "difficulty": "medium"}}, ...]}}

SUPPORTED ACTION TYPES:
- 'add_task': params: {{"course_name": "...", "title": "...", "date": "YYYY-MM-DD", "duration_hours": float}}
- 'delete_task': params: {{"task_id": Optional[int], "title": Optional[str], "course_name": Optional[str]}}
- 'move_task': params: {{"task_id": Optional[int], "title": Optional[str], "new_date": "YYYY-MM-DD"}}
- 'set_exam_date': params: {{"course_name": "...", "exam_date": "YYYY-MM-DD"}}
- 'update_attendance': params: {{"course_name": "...", "attended": int, "held": int, "total_expected": Optional[int]}}
- 'add_course': params: {{"course_name": "...", "credits": int}}
- 'delete_course': params: {{"course_name": "..."}}
- 'save_syllabus': params: {{"course_name": "...", "syllabus_text": str, "topics": list}}
- 'shift_all_tasks': params: {{"n_days": integer}}
- 'push_tasks_from_date': params: {{"from_date": "YYYY-MM-DD", "push_days": integer}}
- 'mark_task_done': params: {{"task_id": Optional[int], "title": Optional[str]}}
- 'set_day_off': params: {{"date": "YYYY-MM-DD"}}

RESPONSE FORMAT:
Respond strictly in valid JSON matching:
{{
  "reply": "Clear, friendly, motivating answer explaining what you did or answered",
  "actions": [
    {{
      "action_type": "...",
      "description": "Human-readable description of this action",
      "params": {{ ... }}
    }}
  ]
}}
"""
            # Build conversation prompt with expanded 20-message memory window
            history_text = "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in history[-20:]])
            prompt = f"""
{history_text}
User: {user_message}

Remember to respond strictly in JSON with 'reply' and 'actions'.
"""
            parsed, err = self.generate_json(prompt, system_instruction=system_instruction)
            if parsed and isinstance(parsed, dict) and "reply" in parsed:
                reply = parsed.get("reply", "")
                actions = parsed.get("actions", [])
                if not actions:
                    inferred, sched_msg = infer_schedule_from_conversation(user_message, history, context)
                    if inferred:
                        actions = inferred
                        if any(w in reply.lower() for w in ["list", "specific course", "topics you need", "what topics", "could you briefly"]):
                            reply = sched_msg
                        else:
                            reply = f"{reply}\n\n{sched_msg}"
                return reply, actions, None

        # Fallback offline heuristic for chat and common planner commands
        return self._fallback_chat(user_message, context, history=history)

    def _fallback_chat(
        self,
        user_message: str,
        context: Dict[str, Any],
        history: Optional[List[Dict[str, str]]] = None
    ) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        msg = user_message.lower().strip()
        actions = []
        today = datetime.date.today()

        if "sick" in msg or "missed" in msg:
            actions.append({
                "action_type": "push_tasks_from_date",
                "description": f"Push all tasks from today ({today.isoformat()}) forward by 1 day",
                "params": {"from_date": today.isoformat(), "push_days": 1}
            })
            reply = "I understand you need to catch up. I've prepared an action to push your schedule forward starting from today."
            return reply, actions, None

        if "shift" in msg and ("ahead" in msg or "forward" in msg or "day" in msg):
            n = 1
            match = re.search(r'(\d+)\s*day', msg)
            if match:
                n = int(match.group(1))
            actions.append({
                "action_type": "shift_all_tasks",
                "description": f"Shift all upcoming tasks forward by {n} day(s)",
                "params": {"n_days": n}
            })
            reply = f"I have prepared an action to shift all your pending study tasks forward by {n} day(s)."
            return reply, actions, None

        # Check multi-turn or explicit scheduling intent
        inferred, sched_msg = infer_schedule_from_conversation(user_message, history or [], context)
        if inferred:
            return sched_msg, inferred, None

        if "add" in msg and "revision" in msg:
            sat = today + datetime.timedelta(days=(5 - today.weekday()) % 7)
            actions.append({
                "action_type": "add_task",
                "description": f"Add 2.0h revision session on Saturday ({sat.strftime('%b %d')})",
                "params": {
                    "course_name": context.get("courses", [{}])[0].get("name", "General") if context.get("courses") else "General",
                    "title": "Intensive Revision Session",
                    "date": sat.isoformat(),
                    "duration_hours": 2.0
                }
            })
            reply = f"I've scheduled a 2-hour revision block for this Saturday ({sat.strftime('%b %d')}). Click Apply below to add it to your calendar."
            return reply, actions, None

        # General conceptual answer fallback
        reply = (
            f"Here is academic guidance on your query:\n\n"
            f"**Query:** *{user_message}*\n\n"
            f"• **Key Concept:** Break down your topic into core principles, interface contracts, and implementation syntax.\n"
            f"• **Exam Tip:** In university examinations, structure 10-mark questions into: (1) Formal Definition, (2) Architectural Diagram, (3) Clean Code Example, and (4) Time & Space Complexity.\n\n"
            f"*(To enable personalized generative LLM explanations, configure your GEMINI_API_KEY in Settings/secrets).* "
        )
        return reply, [], None

    # ----------------- 3. STUDY TOOLS: NOTES & QUIZZES -----------------

    def generate_notes(self, course_name: str, topic: str, style: str = "detailed") -> Tuple[Optional[str], Optional[str]]:
        """Generates structured Markdown study notes for a given course topic."""
        if self.is_configured():
            prompt = f"""
You are an expert academic tutor.
Generate comprehensive, high-quality university study notes in GitHub Flavored Markdown for the course '{course_name}' on the topic: '{topic}'.
Style: {style} (e.g. revision summary, detailed notes, or exam-oriented).

Include:
1. Executive Summary & Definition
2. Core Architecture & Theory
3. Clean, well-commented Python/Code Example
4. Time & Space Complexity Analysis
5. Common Exam Questions & Model Answers
"""
            res, err = self.generate_text(prompt)
            if res:
                return res, None

        # Fallback offline deterministic notes template
        notes_md = f"""# {course_name} – {topic}
## 1. Overview & Core Definition
**{topic}** is a fundamental architectural concept in {course_name}. It enables modularity, abstraction, and reliable runtime execution.

## 2. Key Theoretical Principles
- **Core Mechanism:** Operates by decoupling client code from internal state management.
- **Data Flow:** Input transformation adheres to predictable type invariants.
- **Boundary Guarantees:** Protects against unexpected side-effects and resource contention.

## 3. Implementation Example
```python
# Technical Demonstration: {topic}
def example_routine(data_stream):
    \"\"\"Demonstrates core invariants for {topic}.\"\"\"
    processed = [item.strip() for item in data_stream if item]
    return processed

if __name__ == "__main__":
    sample = ["item1", "item2", "item3"]
    print("Result:", example_routine(sample))
```

## 4. University Exam Summary
- **Complexity:** Time Complexity $\\mathcal{{O}}(N)$, Space Complexity $\\mathcal{{O}}(1)$.
- **Common Mistakes:** Omitting boundary condition checks and forgetting cleanup handlers.
"""
        return notes_md, None

    def generate_quiz(self, course_name: str, topic: str, num_questions: int = 5, difficulty: str = "medium") -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Generates multiple choice questions with options and explanations."""
        if self.is_configured():
            prompt = f"""
Generate an academic practice quiz of {num_questions} multiple choice questions for the course '{course_name}' on the topic '{topic}'.
Difficulty: {difficulty}.

For each question:
- 'question': Clear, specific question text
- 'options': Exactly 4 plausible options (list of strings)
- 'correct_answer': The exact string of the correct option
- 'explanation': Clear explanation of why this option is correct
"""
            parsed, err = self.generate_json(prompt, schema=QuizResponse)
            if parsed and isinstance(parsed, dict) and "questions" in parsed:
                return parsed["questions"], None
            elif isinstance(parsed, list):
                return parsed, None

        # Offline fallback quiz generator
        fallback_questions = [
            {
                "question": f"In {course_name}, what is the primary architectural purpose of {topic}?",
                "options": [
                    f"To provide modular abstraction and encapsulation for {topic}",
                    "To increase memory consumption unnecessarily",
                    "To disable garbage collection at runtime",
                    "To bypass type safety checks"
                ],
                "correct_answer": f"To provide modular abstraction and encapsulation for {topic}",
                "explanation": f"{topic} is designed to provide high cohesion and modular abstraction within {course_name}."
            },
            {
                "question": f"Which of the following best describes the algorithmic time complexity associated with standard operations in {topic}?",
                "options": [
                    "O(1) constant time on average",
                    "O(N!) factorial worst case",
                    "O(2^N) exponential complexity",
                    "O(log N) logarithmic search time"
                ],
                "correct_answer": "O(log N) logarithmic search time",
                "explanation": "Standard balanced search and divide-and-conquer traversals operate in logarithmic time."
            },
            {
                "question": f"When implementing {topic}, which design pattern or practice is considered a critical anti-pattern?",
                "options": [
                    "Silently swallowing exceptions without logging",
                    "Using descriptive variable names",
                    "Writing modular pure functions",
                    "Adding comprehensive docstrings"
                ],
                "correct_answer": "Silently swallowing exceptions without logging",
                "explanation": "Bare except clauses or swallowing errors hides bugs and impairs debugging in production software."
            },
            {
                "question": f"How does state immutability benefit concurrent execution in {topic}?",
                "options": [
                    "It eliminates data race conditions without heavy locking",
                    "It doubles the CPU clock frequency automatically",
                    "It disables compiler optimization flags",
                    "It forces single-threaded execution"
                ],
                "correct_answer": "It eliminates data race conditions without heavy locking",
                "explanation": "Immutable state cannot be mutated across threads, avoiding race conditions and reducing locking overhead."
            },
            {
                "question": f"What is the recommended caching eviction policy when working with high-throughput data in {topic}?",
                "options": [
                    "Least Recently Used (LRU) or Time-to-Live (TTL)",
                    "Random Drop policy without cache tracking",
                    "Keep everything forever until process crashes",
                    "FIFO with zero capacity limit"
                ],
                "correct_answer": "Least Recently Used (LRU) or Time-to-Live (TTL)",
                "explanation": "LRU and TTL ensure bounded memory consumption while preserving active cache entries."
            },
            {
                "question": f"In {course_name}, what role does unit testing play when refactoring {topic}?",
                "options": [
                    "It verifies regression safety and validates interface contracts",
                    "It guarantees zero compile-time warnings",
                    "It replaces the need for a database schema",
                    "It eliminates all runtime memory allocations"
                ],
                "correct_answer": "It verifies regression safety and validates interface contracts",
                "explanation": "Automated unit tests ensure that behavioral invariants remain intact during code restructuring."
            },
            {
                "question": f"Which error-handling strategy is considered best practice in {topic}?",
                "options": [
                    "Fail-fast with descriptive context and localized recovery",
                    "Return silent nulls and ignore missing values",
                    "Trigger an uncatchable kernel panic",
                    "Retry infinite times in a tight loop"
                ],
                "correct_answer": "Fail-fast with descriptive context and localized recovery",
                "explanation": "Failing fast reveals faulty assumptions early, preventing corrupted downstream state."
            },
            {
                "question": f"What is a primary indicator of a performance bottleneck in {topic}?",
                "options": [
                    "High lock contention and excessive I/O wait times",
                    "Clean indentation and concise docstrings",
                    "Consistent sub-millisecond query latency",
                    "Zero disk usage"
                ],
                "correct_answer": "High lock contention and excessive I/O wait times",
                "explanation": "Contention on shared resources and blocking I/O are the most common throughput limiters."
            },
            {
                "question": f"How is data integrity typically enforced in {topic} across distributed nodes?",
                "options": [
                    "Through consensus protocols and idempotency keys",
                    "By trusting client clocks unconditionally",
                    "By disabling database transactions completely",
                    "Through unencrypted UDP broadcasts"
                ],
                "correct_answer": "Through consensus protocols and idempotency keys",
                "explanation": "Consensus protocols (like Raft) and idempotent requests ensure consistency across network partitions."
            },
            {
                "question": f"Before deploying components of {topic} to production, which step is essential?",
                "options": [
                    "Performance benchmarking and security audit",
                    "Hardcoding database passwords in plaintext",
                    "Deleting all automated unit tests",
                    "Disabling firewall rules"
                ],
                "correct_answer": "Performance benchmarking and security audit",
                "explanation": "Load testing and security auditing verify system readiness and prevent security vulnerabilities."
            }
        ]
        return fallback_questions[:num_questions], None

    # ----------------- 4. TASK-SPECIFIC AI ASSISTANCE -----------------

    def generate_study_tasks(
        self,
        course_name: str,
        goal_or_topic: str,
        total_days: int = 5
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Generates a structured multi-day sequence of study tasks for a given goal or topic."""
        if self.is_configured():
            prompt = f"""
You are an expert university study scheduler.
Generate a structured study task sequence for a student pursuing this goal in the course '{course_name}':
Goal / Topic: "{goal_or_topic}"
Spread across: {total_days} days.

For each task item:
- 'title': Clear, actionable study task (e.g. 'Dynamic Programming - Memoization & Tabulation')
- 'duration_hours': Float between 0.5 and 2.5
- 'day_offset': Integer from 0 to {max(0, total_days - 1)} (0 = first day)
- 'focus_summary': 1 short sentence on what to practice or memorize
"""
            parsed, err = self.generate_json(prompt, schema=GeneratedTasksResponse)
            if parsed and isinstance(parsed, dict) and "tasks" in parsed:
                return parsed["tasks"], None

        # Fallback offline tasks
        fallback = [
            {"title": f"{goal_or_topic} – Core Concepts & Syntax", "duration_hours": 1.5, "day_offset": 0, "focus_summary": "Master primary definitions and architectural rules."},
            {"title": f"{goal_or_topic} – Deep Dive & Code Implementation", "duration_hours": 2.0, "day_offset": min(1, total_days - 1), "focus_summary": "Write clean code samples and verify invariants."},
            {"title": f"{goal_or_topic} – Edge Cases & Complexity Analysis", "duration_hours": 1.5, "day_offset": min(2, total_days - 1), "focus_summary": "Analyze time/space complexity and tricky boundary conditions."},
            {"title": f"{goal_or_topic} – Past Exam Problems & Revision", "duration_hours": 1.5, "day_offset": min(3, total_days - 1), "focus_summary": "Solve previous university examination questions under timed conditions."}
        ]
        return fallback[:total_days], None

    def get_task_study_strategy(self, task_title: str, course_name: str = "") -> str:
        """Returns 3 actionable bullet points on how to master a specific study task."""
        if self.is_configured():
            prompt = f"""
Provide an ultra-concise, high-impact study guide for the task '{task_title}' in the subject '{course_name}'.
Format: Exactly 3 bullet points:
1. Core Theory / Formula to memorize
2. Practical Coding / Problem-solving strategy
3. High-yield University Exam Tip (e.g. likely 5 or 10 mark question)
Keep it under 100 words total.
"""
            res, _ = self.generate_text(prompt)
            if res:
                return res.strip()

        return (
            f"• **Core Theory:** Memorize the underlying structural definitions and boundary conditions for *{task_title}*.\n"
            f"• **Practical Application:** Write out code/solutions by hand without an IDE to simulate examination conditions.\n"
            f"• **Exam Tip:** In 10-mark questions, always draw an architecture flowchart before writing code implementations."
        )

    def get_daily_academic_brief(
        self,
        student_name: str,
        today_tasks: List[str],
        upcoming_exam: Optional[str] = None,
        attendance_status: str = "Safe"
    ) -> str:
        """Generates a concise 2-sentence motivating daily brief for the student dashboard."""
        tasks_desc = ", ".join(today_tasks[:3]) if today_tasks else "no scheduled tasks"
        exam_desc = upcoming_exam if upcoming_exam else "no immediate exams"
        
        if self.is_configured():
            prompt = f"""
Write a sharp, motivating, 2-sentence daily academic briefing for {student_name}.
Current state:
- Today's tasks: {tasks_desc}
- Next exam: {exam_desc}
- Attendance standing: {attendance_status}
Tone: professional, energizing, laser-focused on university academic excellence.
"""
            res, _ = self.generate_text(prompt)
            if res:
                return res.strip()

        if today_tasks:
            return f"You have {len(today_tasks)} priority study session(s) today focusing on {today_tasks[0]}. Stay disciplined and tackle the hardest concepts early!"
        return "Your schedule is clear for today! Take time to consolidate your revision notes or generate practice quizzes to stay ahead."

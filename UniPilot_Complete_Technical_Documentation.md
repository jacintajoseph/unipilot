# UniPilot – Smart Academic Planner Dashboard
# Comprehensive System Architecture, Algorithmic Logic & Technical Documentation

**Author / Candidate:** Jacinta Joseph  
**Programme:** Master of Computer Applications (MCA)  
**Institution:** CHRIST (Deemed to be University), Bangalore Central Campus  
**Course:** Python Programming (CIA 3 Assignment)  
**Academic Year:** 2026–2027  
**Platform Version:** UniPilot v2.4 (Production Grade)  
**File Location:** `/Users/jacintajoseph/Desktop/UniPilot_Complete_Technical_Documentation.md`

---

## TABLE OF CONTENTS
1. [Executive Summary & Project Objectives](#1-executive-summary--project-objectives)
2. [High-Level Architecture & Design Principles](#2-high-level-architecture--design-principles)
3. [Technology Stack & Tooling Selection](#3-technology-stack--tooling-selection)
4. [Database Architecture & Data Dictionary (17 Models)](#4-database-architecture--data-dictionary-17-models)
5. [Core Algorithmic Engines & Mathematical Logic](#5-core-algorithmic-engines--mathematical-logic)
   - 5.1 [Smart Attendance Mathematical Engine](#51-smart-attendance-mathematical-engine)
   - 5.2 [Intelligent Study Planner & Adaptive Scheduler](#52-intelligent-study-planner--adaptive-scheduler)
   - 5.3 [Marks, Grading & Target Score Solver](#53-marks-grading--target-score-solver)
   - 5.4 [Syllabus PDF Extraction & Hierarchy Pipeline](#54-syllabus-pdf-extraction--hierarchy-pipeline)
   - 5.5 [Dual-Engine AI Study Assistant (Online & Deterministic Offline)](#55-dual-engine-ai-study-assistant-online--deterministic-offline)
   - 5.6 [Algorithmic Quiz & Flashcard Engine](#56-algorithmic-quiz--flashcard-engine)
   - 5.7 [Academic Health Score & Recommendation Engine](#57-academic-health-score--recommendation-engine)
   - 5.8 [Calendar Exporter (iCalendar RFC 5545) & ReportLab PDF Engine](#58-calendar-exporter-icalendar-rfc-5545--reportlab-pdf-engine)
6. [Frontend UI/UX Architecture & Modern SaaS Styling](#6-frontend-uiux-architecture--modern-saas-styling)
7. [Comprehensive Inventory of 17 Functional Views](#7-comprehensive-inventory-of-17-functional-views)
8. [Critical Engineering Challenges & Architectural Solutions](#8-critical-engineering-challenges--architectural-solutions)
9. [Automated Testing Suite & Verification Matrix](#9-automated-testing-suite--verification-matrix)
10. [Step-by-Step Installation, Configuration & Execution Manual](#10-step-by-step-installation-configuration--execution-manual)

---

## 1. EXECUTIVE SUMMARY & PROJECT OBJECTIVES

**UniPilot** is an end-to-end academic operating system engineered specifically to solve the high-stress, multi-variable academic workflow of university postgraduate students, particularly aligned with the curriculum and regulatory standards of **CHRIST (Deemed to be University)**.

University students routinely juggle disparate, uncoordinated systems:
- Static syllabus PDFs without granular topic progress tracking.
- Rigid attendance policies where falling below the mandatory **85% threshold** results in debarment from End Semester Examinations (ESE).
- Unpredictable assessment weightages across Continuous Internal Assessments (CIA 1, CIA 2 Mid-Semesters, CIA 3, Assignments, Attendance Marks, and ESE).
- Unrealistic, static study timetables that collapse the moment a single study session is missed.
- Disconnected AI tools lacking context about course outlines or syllabus boundaries.

UniPilot unifies these disparate requirements into a single, cohesive, production-quality dashboard built entirely in **Python** and **Streamlit**, backed by a relational **SQLite** database managed via **SQLAlchemy 2.0 ORM**. 

**Core Academic Directives Fulfilled:**
1. **Zero Prototype Compromises:** Every button, modal, form submission, mathematical calculator, data visualization, file upload parser, and background task is fully operational and permanently persisted.
2. **Deterministic Offline Autonomy:** In the absence of third-party LLM API keys (OpenAI, Gemini, Groq), the system operates autonomously through dedicated Python heuristics, regex extractors, and mathematical engines.
3. **Institutional Precision:** Pre-configured with the actual CHRIST University MCA Semester 3 courses (`MCA331` Python Programming, `MCA332` Advanced Database Technologies, `MCA333` Software Architecture, `MCA334` Machine Learning, `MCA335` Web Technologies Lab), the mandatory 85% attendance rule, and the 10-Point Relative Grading Scale.

---

## 2. HIGH-LEVEL ARCHITECTURE & DESIGN PRINCIPLES

UniPilot adopts a **Layered Clean Architecture** separating persistence, business logic, component presentation, and user routing:

```
┌────────────────────────────────────────────────────────────────────────┐
│                   STREAMLIT FRONTEND ROUTER (app.py)                   │
├────────────────────────────────────────────────────────────────────────┤
│                       17 FUNCTIONAL VIEWS (views/)                     │
│  Dashboard │ Syllabus │ Planner │ Calendar │ Attendance │ Marks │ ...  │
├────────────────────────────────────────────────────────────────────────┤
│                     REUSABLE UI COMPONENTS (components/)               │
│  sidebar.py │ metrics.py │ reusable_widgets.py (CSS) │ charts.py       │
├────────────────────────────────────────────────────────────────────────┤
│                   CORE ALGORITHMIC ENGINES (core/)                     │
│  attendance_calculator │ scheduling_engine │ grade_calculator          │
│  syllabus_extractor    │ ai_service        │ quiz_generator            │
│  recommendation_engine │ validators        │ calendar_export           │
├────────────────────────────────────────────────────────────────────────┤
│                DATA ACCESS LAYER (database/repositories.py)            │
│  CRUD Operations │ Filtering │ Aggregations │ Transaction Management   │
├────────────────────────────────────────────────────────────────────────┤
│             OBJECT-RELATIONAL MAPPING (database/models.py)             │
│  SQLAlchemy 2.0 Declarative Models │ Foreign Keys │ Enums │ Cascades   │
├────────────────────────────────────────────────────────────────────────┤
│                   PHYSICAL STORAGE (data/unipilot.db)                  │
│                     SQLite Relational Database Engine                  │
└────────────────────────────────────────────────────────────────────────┘
```

### Architectural Tenets:
1. **Decoupled Session Persistence:** SQLAlchemy ORM instances are converted into detached `SimpleNamespace` objects at the application boundary to eliminate `DetachedInstanceError` across Streamlit script reruns.
2. **Context-Managed Database Sessions:** Every repository transaction utilizes python generator context managers (`@contextmanager def get_db_session()`), ensuring automatic rollback upon unexpected exceptions and deterministic connection disposal.
3. **Safe HTML Injection:** All dynamic HTML wrappers utilize single-line sanitized string compression (`safe_html`) to prevent Streamlit’s CommonMark parser from misinterpreting indented tags as `<pre><code>` markdown code blocks.
4. **Idempotent Data Seeding:** The database self-initializes with realistic course loads, assessment weightages, and historical attendance logs if uninitialized, while preserving custom user changes across restarts.

---

## 3. TECHNOLOGY STACK & TOOLING SELECTION

| Layer | Technology | Version | Architectural Justification |
| :--- | :--- | :--- | :--- |
| **Language** | Python | 3.11 / 3.14 | Universal standard for academic computing, rich standard library, typing support. |
| **Frontend Framework** | Streamlit | 1.40+ | Native Python UI engine; eliminates JavaScript/Node overhead; direct session state bindings. |
| **ORM / Data Access** | SQLAlchemy | 2.0.36+ | Industry standard enterprise ORM; declarative base; strict foreign key cascade enforcement. |
| **Database** | SQLite | 3.x | Embedded ACID-compliant SQL engine; zero external daemon dependencies; instant portability. |
| **Visualizations** | Plotly Express & Graph Objects | 5.24+ | Interactive GPU-accelerated client charts; hover tooltips; responsive canvas rendering. |
| **PDF Extraction** | PyMuPDF (`fitz`), pdfplumber, pypdf | Latest | Multi-engine fallback parsing for structured extraction of academic syllabus PDFs. |
| **PDF Generation** | ReportLab | 4.2+ | Programmatic PDF canvas rendering for official academic performance reports. |
| **Calendar Sync** | `icalendar`, `python-dateutil` | Latest | RFC 5545 compliant `.ics` generation for import into Google, Apple, and Outlook calendars. |
| **Machine Learning / Stats** | Scikit-learn, NumPy, Pandas | Latest | Linear modeling for grade estimation, matrix manipulations, and statistical variance. |
| **Configuration** | `python-dotenv` | Latest | 12-factor application security; separation of credentials from source control. |

---

## 4. DATABASE ARCHITECTURE & DATA DICTIONARY (17 MODELS)

The persistence layer in `database/models.py` specifies 17 interconnected tables enforcing relational integrity:

### Entity Relationship Mapping
- **Student** (1) ──── (1) **AcademicSetting**
- **Student** (1) ──── (N) **Subject**
- **Subject** (1) ──── (N) **SyllabusUnit**
- **SyllabusUnit** (1) ──── (N) **Topic**
- **Topic** (1) ──── (N) **StudySession**
- **Subject** (1) ──── (N) **AttendanceRecord**
- **Subject** (1) ──── (N) **Assessment**
- **Subject** (1) ──── (N) **Assignment**
- **Assignment** (1) ──── (N) **AssignmentSubtask**
- **Subject** (1) ──── (N) **Note**
- **Subject** (1) ──── (N) **Quiz**
- **Quiz** (1) ──── (N) **QuizQuestion**
- **Quiz** (1) ──── (N) **QuizAttempt**
- **Subject** (1) ──── (N) **Flashcard**
- **Subject** (1) ──── (N) **StudyLog**
- **Student** (1) ──── (N) **CalendarEvent**
- **Student** (1) ──── (N) **Notification**

### Schema Specifications

#### 1. `students`
Stores individual academic identities and degree registrations.
- `id` (Integer, Primary Key, Autoincrement)
- `name` (String(100), Non-null) – Student full name.
- `university` (String(150), Non-null) – "CHRIST (Deemed to be University)".
- `campus` (String(100)) – "Bangalore Central Campus".
- `programme` (String(100), Non-null) – "Master of Computer Applications (MCA)".
- `course` (String(100)) – "Computer Science & Engineering".
- `academic_year` (String(20)) – "2026-2027".
- `semester` (String(30), Non-null) – "Semester 3".
- `student_id` (String(50), Unique) – Registration number, e.g., "2447101".
- `email` (String(100), Unique) – Institutional email.
- `created_at` (DateTime, Default: `utcnow`)

#### 2. `academic_settings`
Configures institutional thresholds, daily time budgets, and target scores.
- `id` (Integer, Primary Key)
- `student_id` (Integer, ForeignKey(`students.id`), Unique, Non-null)
- `min_attendance_pct` (Float, Default: 85.0) – Mandatory university threshold.
- `daily_study_hours_target` (Float, Default: 3.5) – Daily commitment budget.
- `weekday_study_hours` (Float, Default: 3.0)
- `weekend_study_hours` (Float, Default: 5.0)
- `preferred_study_time` (String(50)) – "Evening (6:00 PM - 10:00 PM)".
- `grading_system` (String(30)) – "10-Point Relative Scale".
- `target_sgpa` (Float, Default: 8.50)
- `target_cgpa` (Float, Default: 8.50)
- `current_sgpa` (Float, Default: 8.40)
- `current_cgpa` (Float, Default: 8.25)
- `theme_mode` (String(20), Default: "light")

#### 3. `subjects`
Course modules registered under the student's active semester.
- `id` (Integer, Primary Key)
- `student_id` (Integer, ForeignKey(`students.id`), Non-null)
- `code` (String(20), Non-null) – E.g., "MCA331".
- `name` (String(150), Non-null) – E.g., "Python Programming".
- `credits` (Integer, Default: 4)
- `color_code` (String(20), Default: "#4F46E5") – Hex color for UI charts.
- `instructor` (String(100)) – Faculty lead.
- `exam_date` (Date) – Date of End Semester Examination.
- `total_classes_planned` (Integer, Default: 45)
- `target_attendance_pct` (Float, Default: 85.0)

#### 4. `syllabus_units`
Structural units/modules dividing course curricula.
- `id` (Integer, Primary Key)
- `subject_id` (Integer, ForeignKey(`subjects.id`, ondelete="CASCADE"))
- `unit_number` (Integer, Non-null) – 1, 2, 3, 4, 5.
- `title` (String(200), Non-null) – E.g., "Unit I: Python Foundations & Data Models".
- `description` (Text)
- `weightage_marks` (Float, Default: 20.0)

#### 5. `topics`
Granular study units with difficulty heuristics and completion statuses.
- `id` (Integer, Primary Key)
- `unit_id` (Integer, ForeignKey(`syllabus_units.id`, ondelete="CASCADE"))
- `title` (String(200), Non-null) – E.g., "Decorators and Generator Pipelines".
- `chapter` (String(150))
- `subtopics` (Text) – JSON/Comma-separated concepts.
- `difficulty` (String(20), Default: "Medium") – `Easy`, `Medium`, `Hard`.
- `estimated_duration_min` (Integer, Default: 60) – Minutes required.
- `priority` (String(20), Default: "Medium") – `Low`, `Medium`, `High`.
- `exam_importance` (Boolean, Default: False) – Indicates high probability in ESE.
- `status` (String(30), Default: "Not Started") – `Not Started`, `In Progress`, `Completed`, `Needs Revision`.
- `notes` (Text)
- `last_revised_at` (DateTime)

#### 6. `study_sessions`
Scheduled calendar slots generated by the scheduling engine.
- `id` (Integer, Primary Key)
- `topic_id` (Integer, ForeignKey(`topics.id`, ondelete="CASCADE"))
- `date` (Date, Non-null)
- `start_time` (String(20), Non-null) – E.g., "18:00".
- `end_time` (String(20), Non-null) – E.g., "19:15".
- `planned_duration_min` (Integer, Non-null)
- `session_type` (String(30), Default: "Study") – `Study`, `Revision`, `Practice`.
- `status` (String(20), Default: "Scheduled") – `Scheduled`, `Completed`, `Missed`, `Rescheduled`.
- `notes` (Text)

#### 7. `attendance_records`
Daily lecture presence entries for exact mathematical auditing.
- `id` (Integer, Primary Key)
- `subject_id` (Integer, ForeignKey(`subjects.id`, ondelete="CASCADE"))
- `date` (Date, Non-null)
- `status` (String(20), Non-null) – `Present`, `Absent`, `Duty Leave`, `Cancelled`.
- `slot_number` (Integer, Default: 1)
- `notes` (String(200))

#### 8. `assessments`
Internal and external examination scores contributing to course grades.
- `id` (Integer, Primary Key)
- `subject_id` (Integer, ForeignKey(`subjects.id`, ondelete="CASCADE"))
- `title` (String(100), Non-null) – E.g., "CIA 1 Mid-Term Exam".
- `assessment_type` (String(30)) – `CIA 1`, `CIA 2`, `CIA 3`, `Assignment`, `Practical`, `ESE`.
- `max_marks` (Float, Non-null, Default: 100.0)
- `scored_marks` (Float, Non-null)
- `weightage_pct` (Float, Non-null, Default: 20.0) – Contribution % to overall grade.
- `date_conducted` (Date)
- `feedback` (Text)

#### 9. `assignments` & 10. `assignment_subtasks`
Project deliverables, code submissions, and modular subtask checklists.
- `id`, `subject_id`, `title`, `description`, `deadline`, `priority` (`Low`, `Medium`, `High`), `estimated_hours`, `status` (`Not Started`, `In Progress`, `Completed`, `Overdue`), `submission_link`.
- Subtasks link via `assignment_id` with `title` and `is_completed` boolean flags.

#### 11. `notes`
Synthesized course documentation, rich markdown, and formula cheatsheets.
- `id`, `subject_id`, `topic_id`, `title`, `content` (Markdown/LaTeX), `tags`, `is_pinned`, `created_at`, `updated_at`.

#### 12. `uploaded_documents`
Catalog of course outline and textbook PDFs ingested by the PDF extractor.
- `id`, `subject_id`, `filename`, `file_path`, `file_size`, `extracted_text_preview`, `uploaded_at`.

#### 13. `quizzes`, 14. `quiz_questions`, 15. `quiz_attempts`
Algorithmic assessment engine recording test parameters, options, distractors, explanations, and student score logs.

#### 16. `flashcards`
Active-recall flashcards with `question`, `answer`, `difficulty`, `is_known` toggle, and `times_reviewed` counters.

#### 17. `study_logs` & `notifications`
Telemetry records for completed pomodoro blocks and system event alerts.

---

## 5. CORE ALGORITHMIC ENGINES & MATHEMATICAL LOGIC

The computational power of UniPilot lies in its standalone, deterministic Python engines located in `/core`.

### 5.1 Smart Attendance Mathematical Engine
*Location:* `core/attendance_calculator.py`

CHRIST University enforces a mandatory **85.0% attendance rule**. Falling below 85.0% blocks students from examinations, while dropping below 75.0% results in repeat course debarment. UniPilot models this with four exact mathematical proofs:

#### Formal Mathematical Definitions:
Let:
- $A \in \mathbb{N}_0$ be total classes attended (including duty leaves).
- $T \in \mathbb{N}_0$ be total classes held to date ($A \le T$).
- $N \in \mathbb{R}^+$ be the configured institutional threshold percentage (default $N = 85.0$).

#### 1. Current Attendance Percentage:
$$\text{Attendance } \% = \begin{cases} 100.0 & \text{if } T = 0 \\ \frac{A}{T} \times 100.0 & \text{if } T > 0 \end{cases}$$

#### 2. Maximum Safe Bunks ($m_{\max}$):
Determines how many subsequent classes a student can miss without dropping below $N\%$.
$$\frac{A}{T + m} \ge \frac{N}{100}$$
$$100A \ge N(T + m)$$
$$N \cdot m \le 100A - NT$$
$$m_{\max} = \left\lfloor \frac{100A - NT}{N} \right\rfloor$$
If $m_{\max} < 0$, the student is already below threshold and has **zero safe bunks**.

#### 3. Minimum Consecutive Recovery Classes ($c_{\min}$):
Determines the continuous streak of future classes a student must attend consecutively to recover from a shortage back to $N\%$.
$$\frac{A + c}{T + c} \ge \frac{N}{100}$$
$$100(A + c) \ge N(T + c)$$
$$100A + 100c \ge NT + Nc$$
$$c(100 - N) \ge NT - 100A$$
$$c_{\min} = \left\lceil \frac{NT - 100A}{100 - N} \right\rceil$$
When $N = 85.0$, $100 - N = 15.0$:
$$c_{\min} = \left\lceil \frac{85T - 100A}{15} \right\rceil$$

#### 4. Future Class Projection Simulator:
Simulates hypothetical scenarios where a student attends $a_{\text{future}}$ out of $t_{\text{future}}$ upcoming classes:
$$\text{Projected } \% = \frac{A + a_{\text{future}}}{T + t_{\text{future}}} \times 100.0$$

---

### 5.2 Intelligent Study Planner & Adaptive Scheduler
*Location:* `core/scheduling_engine.py`

Converts a large syllabus backlog into conflict-free, daily study blocks based on multi-factor heuristic ranking.

#### 1. Topic Priority Scoring Algorithm:
Every uncompleted topic is assigned a composite priority score $P \in [0, 100]$:
$$P = w_{\text{exam}} \cdot S_{\text{exam}} + w_{\text{diff}} \cdot S_{\text{diff}} + w_{\text{imp}} \cdot S_{\text{imp}} + w_{\text{status}} \cdot S_{\text{status}}$$

Where weights are calibrated as:
- $w_{\text{exam}} = 0.35$ (Examination proximity weight)
- $w_{\text{diff}} = 0.25$ (Inherent difficulty weight)
- $w_{\text{imp}} = 0.25$ (Examination importance weight)
- $w_{\text{status}} = 0.15$ (Completion state weight)

Component functions:
- **Proximity Score ($S_{\text{exam}}$):**
  $$S_{\text{exam}} = \max\left(0, 100 - (\text{Days to ESE} \times 2.5)\right)$$
- **Difficulty Score ($S_{\text{diff}}$):**
  $$\text{Hard} = 100,\quad \text{Medium} = 65,\quad \text{Easy} = 30$$
- **Importance Score ($S_{\text{imp}}$):**
  $$\text{Exam Important (True)} = 100,\quad \text{False} = 50$$
- **Status Score ($S_{\text{status}}$):**
  $$\text{Needs Revision} = 100,\quad \text{In Progress} = 80,\quad \text{Not Started} = 60$$

#### 2. Workload Slot Allocation (Greedy Knapsack Variant):
1. Compute available daily study slots based on weekday ($3.0$ hours) vs. weekend ($5.0$ hours) settings.
2. Sort topics in descending order of priority score $P$.
3. For each available date $D_i \in [D_{\text{today}}, D_{\text{exam}}]$:
   - Cap daily total duration to $\le \text{daily\_limit}$.
   - Disallow consecutive sessions of the exact same subject to avoid cognitive fatigue (interleaving strategy).
   - Inject a mandatory **30-minute Revision Session** after every 3 newly completed topics.
   - Persist generated sessions with deterministic start and end times into `study_sessions`.

#### 3. Adaptive Rescheduling (Session Recovery Engine):
When a student marks a study session as `Missed`:
1. The engine retrieves the unstudied topic ID and preserves its high priority score.
2. It fetches all upcoming `Scheduled` sessions from tomorrow forward.
3. It recalibrates remaining available capacity without exceeding the student's daily study threshold.
4. It shifts the missed topic into the nearest available open slot or low-priority buffer slot.
5. The student is presented with a diff comparison showing the proposed schedule versus current schedule before committing changes to SQLite.

---

### 5.3 Marks, Grading & Target Score Solver
*Location:* `core/grade_calculator.py`

#### 1. Weighted Course Mark Calculation:
For a course with $K$ assessments (CIA 1, CIA 2, Assignments, ESE):
$$\text{Weighted Score} = \sum_{k=1}^K \left( \frac{\text{Scored}_k}{\text{Max}_k} \times \text{Weight}_k \right)$$

#### 2. CHRIST University 10-Point Grading Scale:
| Percentage Range | Letter Grade | Grade Point ($G$) | Qualitative Assessment |
| :--- | :---: | :---: | :--- |
| **90.0% – 100.0%** | **O** | 10.0 | Outstanding |
| **80.0% – 89.99%** | **A+** | 9.0 | Excellent |
| **70.0% – 79.99%** | **A** | 8.0 | Very Good |
| **60.0% – 69.99%** | **B+** | 7.0 | Good |
| **50.0% – 59.99%** | **B** | 6.0 | Above Average |
| **40.0% – 49.99%** | **C** | 5.0 | Pass |
| **0.0% – 39.99%** | **F** | 0.0 | Fail |

#### 3. SGPA & CGPA Formulation:
$$\text{SGPA} = \frac{\sum_{j=1}^M (C_j \times G_j)}{\sum_{j=1}^M C_j}$$
Where $C_j$ is the credit weightage of subject $j$ (e.g., 4 credits) and $G_j$ is the grade point earned.

#### 4. ESE Target Mark Required Solver:
Given a desired target total course percentage $M_{\text{target}}$ (e.g., 80% for A+) and existing internal assessments contributing $W_{\text{internal}}$ weight with current earned weighted score $S_{\text{internal}}$:
$$M_{\text{target}} = S_{\text{internal}} + \left( \frac{X_{\text{ESE}}}{\text{Max}_{\text{ESE}}} \times W_{\text{ESE}} \right)$$
Solving for minimum required ESE raw score $X_{\text{ESE}}$:
$$X_{\text{ESE}} = \frac{M_{\text{target}} - S_{\text{internal}}}{W_{\text{ESE}}} \times \text{Max}_{\text{ESE}}$$
If $X_{\text{ESE}} > \text{Max}_{\text{ESE}}$, the target is mathematically unachievable and UniPilot warns the user while suggesting the next best attainable grade tier.

---

### 5.4 Syllabus PDF Extraction & Hierarchy Pipeline
*Location:* `core/syllabus_extractor.py`

Ingesting university syllabus documents requires robust multi-tiered text extraction and regex pattern matching.

```
┌──────────────────────┐
│ Course Syllabus PDF  │
└──────────┬───────────┘
           │
           ▼
┌────────────────────────────────────────────────────────┐
│  Multi-Engine Fallback Pipeline                        │
│  1. PyMuPDF (fitz) -> Fast C-engine layout extraction  │
│  2. pdfplumber     -> Table and column coordinate text │
│  3. pypdf          -> Standard stream text extractor   │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│  Hierarchical State Machine Parser                     │
│  Unit Pattern    : r'Unit\s*[-–—I|V|X|0-9]+[:\.]?\s*(.+)'│
│  Chapter Pattern : r'Chapter\s*[0-9]+[:\.]?\s*(.+)'    │
│  Topic Extraction: Semicolon/Bullet tokenization       │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│  Heuristic Assignment Engine                           │
│  - Keyword Difficulty: "advanced", "internal" -> Hard  │
│  - Duration Model    : Base 45m + 15m per subconcept   │
│  - ESE Filter        : Flags high-weightage topics     │
└──────────────────────────┘
```

The resulting structure is mapped directly into `syllabus_units` and `topics` relational models with user verification and editing capabilities.

---

### 5.5 Dual-Engine AI Study Assistant (Online & Deterministic Offline)
*Location:* `core/ai_service.py`

UniPilot avoids vendor lock-in and external API crashes by employing a dual-mode strategy:

#### Mode 1: Online LLM Integration
- Supports **Google Gemini**, **OpenAI GPT-4o**, and **Groq** (Llama 3) via secure environment variables (`.env`).
- Ingests uploaded notes and course texts to provide contextual document Q&A, exam-oriented 10-mark essay structures, and real-time concept simplification.

#### Mode 2: Deterministic Offline Academic Engine
When no API key is detected, UniPilot activates a high-performance offline engine built purely in Python:
- **Concept Decomposition:** Maps academic terms to core computer science definitions, syntax examples, and complexity profiles.
- **10-Mark Question Architect:** Generates university-standard answers containing Introduction, Core Architecture, Code Implementation, Time/Space Complexity, and Summary.
- **Document Keyword Retrieval:** Employs TF-IDF and keyword frequency scanning over uploaded files to answer specific queries offline.

---

### 5.6 Algorithmic Quiz & Flashcard Engine
*Location:* `core/quiz_generator.py`

1. **Question Synthesizer:** Parses syllabus topics into active-recall Multiple Choice Questions (MCQs).
2. **Dynamic Distractor Generation:** Generates plausible false distractors by analyzing related subtopic concepts within the same syllabus unit.
3. **Attempt & Analytics Logging:** Tracks question-level correctness, logs attempt timestamps in `quiz_attempts`, and automatically flags missed concepts as `Needs Revision` in the main study planner.

---

### 5.7 Academic Health Score & Recommendation Engine
*Location:* `core/recommendation_engine.py`

Generates an aggregate **Academic Health Score (0–100)** across four weighted pillars:

$$\text{Health Score} = 0.30 \cdot H_{\text{attendance}} + 0.30 \cdot H_{\text{syllabus}} + 0.25 \cdot H_{\text{marks}} + 0.15 \cdot H_{\text{study}}$$

Pillars:
1. **Attendance Pillar ($H_{\text{attendance}}$):** Penalizes any subject falling below 85.0%. Scaled linearly from 0 to 100 based on safe bunk margin.
2. **Syllabus Progress Pillar ($H_{\text{syllabus}}$):** Ratio of completed topics to total topics scheduled against the current semester calendar day.
3. **Internal Marks Pillar ($H_{\text{marks}}$):** Weighted average across all CIA assessments mapped to the 10-point scale.
4. **Study Consistency Pillar ($H_{\text{study}}$):** Standard deviation of daily focus hours over the past 14 days (rewarding steady consistency over cramming).

**Risk Categorization:**
- **$\ge 80$:** `Safe / High Distinction` (Green)
- **$65 - 79$:** `Warning / Action Recommended` (Amber)
- **$< 65$:** `Critical Risk / Immediate Intervention` (Red)

Prescriptive recommendations generate structured checklists such as:
- *"Attend the next 4 consecutive lectures of MCA332 to cross the 85% CHRIST threshold."*
- *"Schedule a 90-minute revision session for 'Relational Algebra & Normalization' before the CIA 2 exam."*

---

### 5.8 Calendar Exporter (iCalendar RFC 5545) & ReportLab PDF Engine
*Locations:* `utils/calendar_export.py` & `utils/report_generator.py`

- **iCalendar Sync:** Generates compliant `.ics` calendar files containing `VEVENT` blocks for every scheduled study session, exam date, and assignment deadline, complete with alarms (`VALARM`) 30 minutes prior to session start.
- **ReportLab PDF Exporter:** Compiles official university-grade academic audit reports including header badges, student metadata, attendance percentages, assessment scores, and formal advisor sign-off tables into a downloadable PDF format.

---

## 6. FRONTEND UI/UX ARCHITECTURE & MODERN SAAS STYLING

UniPilot departs completely from generic, unstyled Streamlit interfaces, delivering a modern SaaS experience inspired by **Linear**, **Notion**, and **Vercel**:

### 1. Typography & Global Canvas
- Injects Google Fonts: **Plus Jakarta Sans** (headings, bold metrics) and **Inter** (body, tables).
- Global canvas styled in clean modern slate (`#F8FAFC`) with crisp card containers (`#FFFFFF`) bounded by subtle borders (`1px solid #E2E8F0`).

### 2. Streamlit Indentation Bug Resolution
- **The Problem:** Standard Streamlit interprets lines indented with $\ge 4$ spaces inside multiline markdown strings as `<pre><code>` code blocks, causing raw tags like `</div>` to leak into the UI.
- **The Solution:** Implemented `safe_html()` in `components/reusable_widgets.py`, which strips line breaks and redundant spaces into a single clean stream before passing it to `st.markdown(..., unsafe_allow_html=True)`.

### 3. Native Sidebar Radio Transformation
- Custom CSS removes unstyled radio circles (`⚪`):
  ```css
  [data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child {
      display: none !important;
  }
  ```
- Transforms options into hoverable SaaS navigation pills with active indigo indicators (`#EEF2FF` background, `#4F46E5` text, inset border glow).

### 4. Interactive Hero Briefing Card
- High-contrast Linear-style gradient card (`linear-gradient(135deg, #0F172A, #1E1B4B, #312E81)`) displaying live streak chips (`🔥 4-Day Focus Streak`), attendance margin indicators, and countdowns to the nearest ESE examination.

### 5. Balanced Action Command Center
- Uses a 2-row $\times$ 3-column wide grid layout ensuring buttons never truncate labels across any viewport resolution.

---

## 7. COMPREHENSIVE INVENTORY OF 17 FUNCTIONAL VIEWS

Each of the 17 navigation views operates as an independent, fully realized functional module inside `/views`:

1. **Dashboard (`dashboard.py`):** Executive academic briefing, 4 top KPI cards, action command center, 4 interactive Plotly charts, today's schedule, and upcoming deadlines.
2. **Notifications (`notifications.py`):** System notifications, urgency categorizations (Low, Medium, High), unread badges, and bulk mark-as-read controls.
3. **My Syllabus (`syllabus.py`):** Unit and topic manager, course coverage progress bars, topic creation/editing modal, and drag-and-drop PDF extraction parser.
4. **Study Planner (`study_planner.py`):** Daily and weekly timetable views, automated multi-factor generation engine, adaptive session rescheduler, and manual study slot creator.
5. **Academic Calendar (`calendar_view.py`):** Monthly and weekly academic agenda, event filtering (Lectures, Exams, Assignments), and `.ics` export generator.
6. **Attendance (`attendance.py`):** Subject-wise attendance cards, safe bunk counter, consecutive recovery calculator, daily attendance logging form, and historical audit log.
7. **Marks & Performance (`marks.py`):** Continuous Internal Assessment (CIA) tracker, weightage calculator, 10-point scale grade distribution, and target ESE mark solver.
8. **Assignments & Deadlines (`assignments.py`):** Kanban/list tracking for coursework, subtask checklists, priority badges, and deadline countdown indicators.
9. **AI Study Assistant (`ai_assistant.py`):** Subject-specific academic chatbot, document-based question answering, 10-mark exam answer generator, and offline smart engine fallback.
10. **Smart Notes (`notes.py`):** Markdown and KaTeX note repository, syllabus topic linking, AI note synthesizer, and full-text search.
11. **Quizzes & Flashcards (`quizzes.py`):** Algorithmic MCQ testing engine, instant answer evaluation, detailed explanations, and active recall flashcard viewer.
12. **Study Tracker (`productivity.py`):** Interactive Pomodoro focus timer (25/50/90 mins), daily study streak tracker, and planned vs. actual study hour variance charts.
13. **Academic Analytics (`analytics.py`):** Multidimensional performance analytics, radar charts, grade risk scatter plots, and study hour correlation matrices.
14. **Academic Recommendations (`recommendations.py`):** 4-pillar Academic Health Score (0–100), automated prioritized action checklist, and revision strategy guides.
15. **Reports (`reports.py`):** Formatted university academic transcript generator, CSV dataset exporters, and official ReportLab PDF compilation.
16. **Student Profile (`profile.py`):** Personal identity credentials, degree program, registration number, university email, and academic year settings.
17. **Academic Settings (`settings.py`):** Configurable attendance thresholds (default 85%), daily study hour budgets, target SGPA, and AI API key management.

---

## 8. CRITICAL ENGINEERING CHALLENGES & ARCHITECTURAL SOLUTIONS

### 1. The Detached Instance Error in Streamlit
- **Challenge:** In Streamlit, each user interaction reruns the entire script. SQLAlchemy ORM objects bound to a closed session threw `sqlalchemy.orm.exc.DetachedInstanceError` when attributes were accessed across reruns.
- **Solution:** Configured `sessionmaker(expire_on_commit=False)` in `database/db.py`, and converted database models into pure detached Python `SimpleNamespace` objects at the top of `app.py`.

### 2. Multi-Page Conflict with Native Streamlit Routing
- **Challenge:** Streamlit automatically discovers folders named `pages/` and injects unwanted default navigation items in the sidebar.
- **Solution:** Renamed the view directory to `views/`, added `showSidebarNavigation = false` in `.streamlit/config.toml`, and routed all 17 pages programmatically through `render_sidebar()` in `components/sidebar.py`.

### 3. Markdown Code Block Indentation Trap
- **Challenge:** Embedding HTML cards using triple quotes with standard 4-space indentation resulted in raw `</div>` tags leaking into the UI.
- **Solution:** Developed `safe_html()` to strip all leading indentation and linebreaks into a single-line string, ensuring pristine HTML rendering across all components.

### 4. Zero-Dependency Deterministic Fallback
- **Challenge:** Cloud-based LLM APIs can hit rate limits or fail when API keys are absent.
- **Solution:** Engineered the deterministic `AIService` offline fallback capable of generating structured 10-mark answers, definitions, and quizzes locally using pure Python algorithmic rules.

---

## 9. AUTOMATED TESTING SUITE & VERIFICATION MATRIX

UniPilot includes a formal automated unit test suite in `/tests` covering core mathematical boundaries:

```bash
.venv/bin/python -m unittest discover tests
```

**Results:** `Ran 12 tests in 0.001s — OK`

### Test Verification Matrix
| Test Module | Test Method | Objective Verified | Status |
| :--- | :--- | :--- | :---: |
| `test_attendance.py` | `test_current_percentage_normal` | Validates standard $(A/T) \times 100$ computation. | PASSED |
| `test_attendance.py` | `test_current_percentage_zero_classes` | Handles edge case $T=0$, returning $100.0\%$. | PASSED |
| `test_attendance.py` | `test_max_classes_can_miss_safe` | Verifies $m_{\max} = \lfloor \frac{100A - TN}{N} \rfloor$ when attendance is safe. | PASSED |
| `test_attendance.py` | `test_max_classes_can_miss_deficit` | Confirms $m_{\max} = 0$ when attendance is below $85\%$. | PASSED |
| `test_attendance.py` | `test_consecutive_classes_needed_deficit`| Verifies $c_{\min} = \lceil \frac{TN - 100A}{100 - N} \rceil$ recovery math. | PASSED |
| `test_attendance.py` | `test_consecutive_classes_needed_safe` | Confirms $c_{\min} = 0$ when already safe. | PASSED |
| `test_grades.py` | `test_weighted_percentage` | Validates multi-assessment percentage score weighting. | PASSED |
| `test_grades.py` | `test_grade_point_christ_scale` | Confirms exact mapping of marks to O, A+, A, B+, B, C, F. | PASSED |
| `test_grades.py` | `test_sgpa_calculation` | Validates credit-weighted SGPA calculation. | PASSED |
| `test_grades.py` | `test_target_marks_needed` | Tests minimum required ESE score solver math. | PASSED |
| `test_scheduler.py` | `test_priority_calculation` | Validates multi-factor topic prioritization scoring. | PASSED |
| `test_scheduler.py` | `test_plan_generation` | Verifies conflict-free study session generation. | PASSED |

---

## 10. STEP-BY-STEP INSTALLATION, CONFIGURATION & EXECUTION MANUAL

### System Prerequisites
- macOS, Linux, or Windows 10/11
- Python 3.11 or higher
- Git

### 1. Clone & Set Up Virtual Environment
```bash
cd /Users/jacintajoseph/pyplannerdashboard

# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
*(Optional: Add your `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `GROQ_API_KEY`. If left empty, UniPilot will automatically activate its internal offline smart academic engine).*

### 4. Run the Automated Test Suite
```bash
python -m unittest discover tests
```

### 5. Launch the UniPilot Dashboard
```bash
STREAMLIT_CONFIG_DIR=.streamlit streamlit run app.py --server.port 8502
```

Open your browser and navigate to:
**`http://localhost:8502`**

*(To reset or reload the demo data for CHRIST University MCA Semester 3 at any time, open the **🛠️ University Demo Controls** expander at the bottom of the sidebar and click **🔄 Re-Seed Demo Data**).*

---

*This concludes the complete technical architecture and logic documentation for UniPilot – Smart Academic Planner Dashboard.*

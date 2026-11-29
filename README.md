# UniPilot — Smart Academic Planner & Student Operating System

**MCA CIA 3 Submission** | Built with **Python • Streamlit • SQLite • SQLAlchemy • Plotly • Google Gemini API**

Repository: [https://github.com/jacintajoseph/unipilot](https://github.com/jacintajoseph/unipilot)

---

## 1. Project Overview & Objectives

**UniPilot** is a unified, single-student academic operating system built to consolidate attendance risk intelligence, adaptive study planning, syllabus extraction, internal assessment / CGPA forecasting, and AI-assisted schedule control into one responsive web application.

### Core Objectives
- Replace fragmented spreadsheets and manual attendance calculators with an exact, dual-cutoff attendance optimization engine.
- Separate natural-language understanding (Google Gemini AI) from deterministic scheduling and database persistence (`confirm-before-apply` safety gate + snapshot rollback).
- Provide transparent academic projections using real SQLite persistence with zero hardcoded or fabricated student records.

---

## 2. Clean 8-Page Architecture (`app.py`)

| Page | Module | Key Capabilities |
|---|---|---|
| **Dashboard** | `views/dashboard.py` | Summary KPIs (Overall Attendance, Predicted CGPA, Courses at Risk, Shared Safe Buffer), Next Exam countdown, Today's Tasks sticky checklist, Needs Attention alerts, Course Overview table, and Plotly charts. |
| **Planner** | `views/planner.py` | Interactive FullCalendar (`month`/`week`/`list`), drag-and-drop task rescheduling, course color coding, fixed commitments/exams/assignments, overdue task alerts with 1-click undo, and manual session creation. |
| **Attendance** | `views/attendance.py` | Dual-cutoff intelligence (75% subject default + 85% overall aggregate configurable in Settings), 3 top KPI cards, consecutive recovery calculation ($H$), shared aggregate safe absence optimizer across subjects, multi-subject What-If Simulator, extracurricular tracking, and Attendance vs Cutoff chart. |
| **Marks & CGPA** | `views/marks.py` | CIA 1, CIA 2, CIA 3, and End-Sem score entry, Confirmed vs Predicted toggles, 5.0 CGPA calculation, and Target Mark Solver for desired grades. |
| **Study Tools** | `views/study_tools.py` | Structured Markdown Study Notes generator/library + export (`.md`) and interactive multi-difficulty MCQ Practice Quizzes with scoring and missed-question retry. |
| **AI Assistant** | `views/ai_assistant.py` | Natural-language and image/document timetable & calendar assistant backed by course alias resolution, strict proposal previews before DB commit, and undo history. |
| **Courses** | `views/courses.py` | Enrolled course CRUD, custom cutoff & expected total configuration, and PDF/text Syllabus-to-Study-Plan pipeline (`pypdf` + AI structuring + deterministic scheduler). |
| **Profile & Settings** | `views/settings.py` | Student profile, dual attendance cutoffs, tracking unit (`hours`/`classes`), study hour limits, editable 5.0 grading table, assessment weightages, Gemini API status, JSON export/import, and database reset. |

---

## 3. Technology Stack

- **Frontend / UI Framework:** Streamlit (`streamlit>=1.40.0`), Custom Navy (`#2F4156`) & Sky Blue (`#C8D9E6`) theme (`.streamlit/config.toml`)
- **Calendar & Charts:** `streamlit-calendar` (FullCalendar), `plotly`
- **Database & ORM:** SQLite + SQLAlchemy (`sqlalchemy>=2.0.0`)
- **AI & Document Parsing:** `google-genai`, `pydantic`, `pypdf`, `pillow`
- **Core Computation:** Python `decimal.Decimal` exact cutoff evaluator, bounded DP safe-absence optimizer (`core/attendance.py`), deterministic adaptive study scheduler (`core/scheduling_engine.py`)
- **Testing:** `unittest` / `pytest` + Streamlit `AppTest`

---

## 4. Local Installation & Execution

### Prerequisites
- Python 3.10+ (verified on Python 3.14)

### Steps
```bash
git clone https://github.com/jacintajoseph/unipilot.git
cd unipilot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Environment / Secrets Setup (Optional for AI Features)
Copy the example environment or secrets template and set your `GEMINI_API_KEY`:
```bash
cp .env.example .env
# or for Streamlit secrets:
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```
*(If `GEMINI_API_KEY` is omitted, core planning, attendance, marks, and heuristic templates remain functional.)*

### Run the Application
```bash
streamlit run app.py
```

### Run Automated Tests
```bash
python -m unittest discover -s tests -v
```

---

## 5. Streamlit Community Cloud Deployment

1. Push repository changes to `https://github.com/jacintajoseph/unipilot` (`main` branch).
2. Open [https://share.streamlit.io](https://share.streamlit.io) and click **Create app**.
3. Configure deployment settings:
   - **Repository:** `jacintajoseph/unipilot`
   - **Branch:** `main`
   - **Main file path:** `app.py`
4. Open **Advanced settings -> Secrets** and add:
   ```toml
   GEMINI_API_KEY = "your-gemini-api-key"
   ```
5. Click **Deploy**.

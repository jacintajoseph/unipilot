import re
import io
from typing import List, Dict, Any, Optional

class SyllabusExtractor:
    """
    Robust Academic Syllabus Parser & Topic Extractor for UniPilot.
    Supports PyMuPDF (fitz), pdfplumber, and plain text extraction.
    Heuristically parses Course Codes, Unit Headers, Chapters, Topics, and Subtopics.
    """

    @staticmethod
    def extract_text_from_pdf(file_bytes: bytes) -> str:
        """Extracts text from PDF bytes using PyMuPDF, falling back to pdfplumber or pypdf."""
        extracted_text = ""
        # 1. Try PyMuPDF (fitz)
        try:
            import fitz
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            for page in doc:
                extracted_text += page.get_text() + "\n"
            if extracted_text.strip():
                return extracted_text
        except Exception:
            pass

        # 2. Try pypdf
        try:
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(file_bytes))
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    extracted_text += text + "\n"
            if extracted_text.strip():
                return extracted_text
        except Exception:
            pass

        # 3. Try pdfplumber
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        extracted_text += text + "\n"
            if extracted_text.strip():
                return extracted_text
        except Exception:
            pass

        return extracted_text

    @classmethod
    def parse_syllabus_text(cls, raw_text: str, default_subject_name: str = "Extracted Subject") -> Dict[str, Any]:
        """
        Parses raw syllabus text into structured units and topics.
        Handles common university syllabus formats (e.g. CHRIST, VTU, Bangalore Univ).
        """
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]

        subject_info = {
            "name": default_subject_name,
            "code": "SUB101",
            "credits": 4,
            "units": []
        }

        # Look for subject code or title in header lines
        code_match = re.search(r'\b([A-Z]{2,4}\s*\d{3,4})\b', raw_text[:500])
        if code_match:
            subject_info["code"] = code_match.group(1).replace(" ", "")

        unit_regex = re.compile(
            r'^(?:UNIT|MODULE|CHAPTER)\s*[-:]?\s*([0-9IVXLCDM]+)[\s:.\-–—]*(.*)$',
            re.IGNORECASE
        )

        current_unit = None
        current_topics = []

        for line in lines:
            unit_match = unit_regex.match(line)
            if unit_match:
                # Save previous unit
                if current_unit:
                    current_unit["topics"] = current_topics
                    subject_info["units"].append(current_unit)
                    current_topics = []

                unit_num_str = unit_match.group(1).strip()
                unit_title = unit_match.group(2).strip() or f"Unit {unit_num_str}"
                
                # Convert Roman numerals if present
                roman_map = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
                try:
                    unit_num = int(unit_num_str)
                except ValueError:
                    unit_num = roman_map.get(unit_num_str.upper(), len(subject_info["units"]) + 1)

                current_unit = {
                    "unit_number": unit_num,
                    "title": f"Unit {unit_num}: {unit_title}",
                    "planned_hours": 10.0,
                    "topics": []
                }
            elif current_unit:
                # We are inside a unit, identify topics
                # Check if line contains hours, e.g. "(10 Hours)"
                hours_match = re.search(r'\(?(\d+)\s*(?:hrs?|hours?)\)?', line, re.IGNORECASE)
                if hours_match and not current_topics:
                    current_unit["planned_hours"] = float(hours_match.group(1))
                    continue

                # Split sentences or punctuation into individual topics
                # Look for bullets or numbers: 1.1, a), •, -
                cleaned_line = re.sub(r'^(?:[0-9]+(?:\.[0-9]+)*|\([a-z0-9]+\)|[•\-\*\>])\s*', '', line)
                
                # Split by commas or semicolons if multiple topics in one line
                chunks = re.split(r'[,;]\s*(?=[A-Z0-9])', cleaned_line)
                for chunk in chunks:
                    chunk = chunk.strip()
                    if len(chunk) > 3 and not chunk.lower().startswith("hours"):
                        # Heuristic difficulty based on keywords
                        diff = "Medium"
                        imp = False
                        lower_c = chunk.lower()
                        if any(k in lower_c for k in ["advanced", "proof", "architecture", "backpropagation", "security", "optimization"]):
                            diff = "Hard"
                            imp = True
                        elif any(k in lower_c for k in ["intro", "overview", "basics", "definition"]):
                            diff = "Easy"

                        current_topics.append({
                            "title": chunk,
                            "chapter": current_unit["title"].split(":")[0],
                            "subtopics": chunk,
                            "difficulty": diff,
                            "priority": "High" if imp else "Medium",
                            "is_exam_important": imp,
                            "estimated_minutes": 90 if diff == "Hard" else 60,
                            "status": "Not Started"
                        })

        # Append last unit
        if current_unit:
            current_unit["topics"] = current_topics
            subject_info["units"].append(current_unit)

        # Fallback if no explicit "Unit" keywords found in text
        if not subject_info["units"]:
            # Auto-group every 5 lines into a unit
            chunks = [lines[i:i + 4] for i in range(0, min(len(lines), 20), 4)]
            for idx, c in enumerate(chunks, 1):
                u = {
                    "unit_number": idx,
                    "title": f"Unit {idx}: {c[0][:40] if c else 'Module'}",
                    "planned_hours": 10.0,
                    "topics": [
                        {
                            "title": item[:80],
                            "chapter": f"Unit {idx}",
                            "subtopics": item,
                            "difficulty": "Medium",
                            "priority": "Medium",
                            "is_exam_important": False,
                            "estimated_minutes": 60,
                            "status": "Not Started"
                        }
                        for item in c[1:]
                    ]
                }
                subject_info["units"].append(u)

        return subject_info


import io
import datetime
import pandas as pd
from typing import List, Dict, Any
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

class ReportGenerator:
    """
    Academic Report Generator for UniPilot.
    Supports PDF reports (using ReportLab) and CSV exports.
    """

    @staticmethod
    def generate_pdf_report(
        student_info: Dict[str, Any],
        subjects_data: List[Dict[str, Any]],
        overall_attendance_pct: float,
        overall_syllabus_pct: float,
        current_sgpa: float,
        recommendations: List[str]
    ) -> bytes:
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=36,
            leftMargin=36,
            topMargin=36,
            bottomMargin=36
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Heading1"],
            fontSize=22,
            leading=26,
            textColor=colors.HexColor("#1E293B"),
            spaceAfter=6
        )
        subtitle_style = ParagraphStyle(
            "ReportSubtitle",
            parent=styles["Normal"],
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#64748B"),
            spaceAfter=15
        )
        section_style = ParagraphStyle(
            "SectionHeader",
            parent=styles["Heading2"],
            fontSize=14,
            leading=18,
            textColor=colors.HexColor("#4F46E5"),
            spaceBefore=12,
            spaceAfter=8
        )
        body_style = ParagraphStyle(
            "BodyTextCustom",
            parent=styles["Normal"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#1E293B")
        )

        elements = []

        # Header
        elements.append(Paragraph("<b>UniPilot</b> — Academic Performance & Progress Report", title_style))
        gen_time = datetime.datetime.now().strftime("%B %d, %Y at %I:%M %p")
        elements.append(Paragraph(f"Institution: {student_info.get('university', 'CHRIST University')} | Generated: {gen_time}", subtitle_style))
        elements.append(Spacer(1, 10))

        # Student Profile Card Table
        student_table_data = [
            [
                Paragraph("<b>Student Name:</b>", body_style),
                Paragraph(student_info.get("name", "N/A"), body_style),
                Paragraph("<b>Registration ID:</b>", body_style),
                Paragraph(student_info.get("student_id", "N/A"), body_style)
            ],
            [
                Paragraph("<b>Programme:</b>", body_style),
                Paragraph(student_info.get("programme", "N/A"), body_style),
                Paragraph("<b>Semester:</b>", body_style),
                Paragraph(student_info.get("semester", "N/A"), body_style)
            ],
            [
                Paragraph("<b>Overall Attendance:</b>", body_style),
                Paragraph(f"<b>{overall_attendance_pct:.1f}%</b>", body_style),
                Paragraph("<b>Syllabus Progress:</b>", body_style),
                Paragraph(f"<b>{overall_syllabus_pct:.1f}%</b>", body_style)
            ]
        ]
        st_table = Table(student_table_data, colWidths=[120, 150, 120, 150])
        st_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#F8FAFC")),
            ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#E2E8F0")),
            ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
            ('TOPPADDING', (0,0), (-1,-1), 5),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(st_table)
        elements.append(Spacer(1, 15))

        # Course Performance & Attendance Table
        elements.append(Paragraph("Subject-Wise Performance & Attendance Overview", section_style))
        
        headers = ["Code", "Subject Name", "Credits", "Attendance %", "Syllabus %", "Exam Date", "Status"]
        table_rows = [[Paragraph(f"<b>{h}</b>", body_style) for h in headers]]

        for s in subjects_data:
            att_val = s.get("attendance_pct", 100.0)
            status_text = "Safe" if att_val >= 85.0 else "Attendance Risk"
            table_rows.append([
                Paragraph(s.get("code", ""), body_style),
                Paragraph(s.get("name", "")[:32], body_style),
                Paragraph(str(s.get("credits", 4)), body_style),
                Paragraph(f"{att_val:.1f}%", body_style),
                Paragraph(f"{s.get('syllabus_pct', 0.0):.1f}%", body_style),
                Paragraph(str(s.get("exam_date", "TBD")), body_style),
                Paragraph(status_text, body_style)
            ])

        subj_table = Table(table_rows, colWidths=[55, 175, 45, 75, 65, 65, 60])
        subj_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#EEF2F6")),
            ('BOTTOMPADDING', (0,0), (-1,0), 6),
            ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#CBD5E1")),
            ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        elements.append(subj_table)
        elements.append(Spacer(1, 15))

        # Key Recommendations
        if recommendations:
            elements.append(Paragraph("Actionable Academic Recommendations", section_style))
            for rec in recommendations[:5]:
                clean_rec = rec.replace("⚠️", "[Alert]").replace("📚", "[Study]").replace("🔄", "[Revision]").replace("🚨", "[Urgent]").replace("**", "")
                elements.append(Paragraph(f"• {clean_rec}", body_style))
                elements.append(Spacer(1, 3))

        doc.build(elements)
        buffer.seek(0)
        return buffer.getvalue()

    @staticmethod
    def export_to_csv(data: List[Dict[str, Any]]) -> str:
        """Converts dictionary rows to CSV string."""
        if not data:
            return ""
        df = pd.DataFrame(data)
        return df.to_csv(index=False)

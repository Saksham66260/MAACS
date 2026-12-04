from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from backend.app.services.exports.common import (
    CLINICIAN_STATUS,
    SEVERITY_LABELS,
    STATUS_LABELS,
    annotated_image,
    fmt_measurement,
    fmt_number,
    fmt_probability,
    gradcam_composite,
)

ACCENT = RGBColor(0x0F, 0x76, 0x6E)
MUTED = RGBColor(0x47, 0x55, 0x69)


def _shade(cell, hex_color):
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), hex_color)
    properties.append(shading)


def _table(document, rows, header=True, widths=None):
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.text = ""
            run = cell.paragraphs[0].add_run(str(value))
            run.font.size = Pt(8.5)
            if header and r == 0:
                run.bold = True
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                _shade(cell, "0F766E")
            if widths:
                cell.width = widths[c]
    return table


def _heading(document, text):
    paragraph = document.add_paragraph()
    run = paragraph.add_run(text)
    run.bold = True
    run.font.size = Pt(12)
    run.font.color.rgb = ACCENT
    paragraph.paragraph_format.space_before = Pt(10)
    paragraph.paragraph_format.space_after = Pt(4)


def render_docx(report, reviewer_name, output_path):
    content = report.content
    patient = content["patient"]
    study = content["study"]
    document = Document()
    section = document.sections[0]
    section.left_margin = section.right_margin = Cm(1.8)
    section.top_margin = section.bottom_margin = Cm(1.6)
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(9.5)

    header = section.header.paragraphs[0]
    header.text = f"MAACS | Report #{report.id} v{report.version} | {STATUS_LABELS.get(report.status, report.status)}"
    header.runs[0].font.size = Pt(8)
    header.runs[0].font.color.rgb = MUTED
    footer = section.footer.paragraphs[0]
    footer.text = "Clinical decision support output. Not a diagnosis without clinician approval."
    footer.runs[0].font.size = Pt(7.5)
    footer.runs[0].font.color.rgb = MUTED

    title = document.add_paragraph()
    run = title.add_run("Fetal Ultrasound Analysis Report")
    run.bold = True
    run.font.size = Pt(18)
    subtitle = document.add_paragraph()
    run = subtitle.add_run(f"Generated {content['generated_at'][:19].replace('T', ' ')} UTC | Pipeline {content.get('pipeline_version', '-')} | Status: {STATUS_LABELS.get(report.status, report.status)}")
    run.font.size = Pt(8.5)
    run.font.color.rgb = MUTED
    if report.status != "approved":
        banner = document.add_paragraph()
        banner.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = banner.add_run("DRAFT - NOT FOR CLINICAL USE UNTIL APPROVED BY A CLINICIAN")
        run.bold = True
        run.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)

    _table(
        document,
        [
            ["Patient MRN", patient["mrn"], "Study date", study["study_date"]],
            ["Name", patient.get("full_name") or "-", "Gestational age", study.get("gestational_age_label") or "Not recorded"],
            ["Maternal age", str(patient.get("age_years") or "-"), "Referring clinician", study.get("referring_clinician") or "-"],
            ["Gravida / Para", f"G{patient.get('gravida') if patient.get('gravida') is not None else '-'} P{patient.get('para') if patient.get('para') is not None else '-'}", "Indication", study.get("indication") or "-"],
        ],
        header=False,
    )
    summary = content.get("risk_summary", {})
    if summary.get("biometric_ga_label"):
        text = f"Biometric GA estimate from HC: {summary['biometric_ga_label']}"
        if summary.get("ga_discrepancy_weeks") is not None:
            text += f" (difference vs recorded GA: {summary['ga_discrepancy_weeks']:+.1f} weeks)"
        document.add_paragraph(text)

    _heading(document, "AI risk assessment")
    rows = [["Condition", "Measurement", "Value", "z / centile", "Probability", "Risk", "Severity"]]
    for finding in content.get("findings", []):
        if finding.get("assessable"):
            zc = f"{finding['z_score']:+.2f} / {finding['centile']:.1f}%" if finding.get("z_score") is not None else "-"
            rows.append([finding["label"], finding["measurement"], fmt_number(finding.get("measured_mm"), 1, " mm"), zc, fmt_probability(finding.get("probability")), finding["risk_tier"].upper(), SEVERITY_LABELS.get(finding["severity"], finding["severity"])])
        else:
            rows.append([finding["label"], finding["measurement"], finding.get("reason", "-"), "-", "-", "N/A", "Not assessable"])
    _table(document, rows)

    _heading(document, "Biometry")
    rows = [["Measurement", "Value", "Method", "Quality", "z-score", "Centile", "Expected"]]
    for item in content.get("measurements", []):
        rows.append([item["label"], fmt_measurement(item), item.get("method", "-"), item.get("quality_tier", "-"), fmt_number(item.get("z_score"), 2), fmt_number(item.get("centile"), 1, "%"), fmt_number(item.get("expected_mm"), 1, " mm")])
    if len(rows) == 1:
        rows.append(["No measurements available", "", "", "", "", "", ""])
    _table(document, rows)

    if report.reviewed_at:
        _heading(document, "Clinician review")
        review = [
            ["Decision", (report.review_decision or "-").replace("_", " ").title()],
            ["Reviewed by", f"{reviewer_name or '-'} on {report.reviewed_at.strftime('%Y-%m-%d %H:%M')} UTC"],
            ["Impression", report.clinician_impression or "-"],
            ["Notes", report.clinician_notes or "-"],
        ]
        if report.measurement_overrides:
            review.append(["Manual measurements", ", ".join(f"{k}: {v:.1f} mm" for k, v in report.measurement_overrides.items())])
        _table(document, review, header=False)
        if report.clinician_findings:
            document.add_paragraph()
            rows = [["Condition", "Clinician conclusion", "Note"]]
            for item in report.clinician_findings:
                rows.append([item["condition"].upper() if item["condition"] == "iugr" else item["condition"].title(), CLINICIAN_STATUS.get(item["status"], item["status"]), item.get("note") or "-"])
            _table(document, rows)

    flags = content.get("flags", [])
    if flags:
        _heading(document, "Quality, uncertainty and processing flags")
        rows = [["Scan", "Severity", "Message"]] + [[f"#{f.get('scan_id')}", f.get("severity", "-").title(), f.get("message", "")] for f in flags]
        _table(document, rows)

    for scan in content.get("scans", []):
        _heading(document, f"Scan #{scan['scan_id']}: {scan['filename']}")
        lines = [f"Plane: {scan.get('plane_display') or '-'} ({fmt_probability(scan.get('plane_confidence'))}, MC std {fmt_number(scan.get('plane_uncertainty_std'), 3)})"]
        if scan.get("subplane_display"):
            lines.append(f"Brain subplane: {scan['subplane_display']} ({fmt_probability(scan.get('subplane_confidence'))})")
        lines.append(f"Image quality: {fmt_number(scan.get('quality_score'), 0)}/100 | Pixel spacing: {fmt_number(scan.get('pixel_spacing_mm'), 4, ' mm/px') if scan.get('pixel_spacing_mm') else 'not calibrated'}")
        if scan.get("routing_reason"):
            lines.append(f"Routing: {scan['routing_reason']}")
        for line in lines:
            document.add_paragraph(line)
        annotated = annotated_image(scan)
        cam = gradcam_composite(scan)
        if annotated or cam:
            table = document.add_table(rows=1, cols=2 if (annotated and cam) else 1)
            index = 0
            for path in (annotated, cam):
                if path:
                    paragraph = table.cell(0, index).paragraphs[0]
                    paragraph.add_run().add_picture(str(path), width=Cm(8.2 if (annotated and cam) else 15))
                    index += 1

    _heading(document, "Models and provenance")
    document.add_paragraph(", ".join(f"{m['name']} v{m['version']}" for m in content.get("models", [])) or "-")
    disclaimer = document.add_paragraph(content.get("disclaimer", ""))
    disclaimer.runs[0].font.size = Pt(8)
    disclaimer.runs[0].font.color.rgb = MUTED
    document.add_paragraph()
    document.add_paragraph(f"Reviewing clinician: {reviewer_name or '____________________'}        Signature: ____________________        Date: {report.reviewed_at.strftime('%Y-%m-%d') if report.reviewed_at else '__________'}")
    document.save(str(output_path))
    return output_path

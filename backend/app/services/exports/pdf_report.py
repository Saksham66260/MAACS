from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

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

INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#475569")
ACCENT = colors.HexColor("#0f766e")
LINE = colors.HexColor("#cbd5e1")
SOFT = colors.HexColor("#f1f5f9")
TIER_COLORS = {"high": colors.HexColor("#b91c1c"), "moderate": colors.HexColor("#b45309"), "low": colors.HexColor("#15803d")}


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=17, textColor=INK, alignment=TA_LEFT, spaceAfter=2),
        "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], fontSize=9, textColor=MUTED, spaceAfter=8),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=ACCENT, spaceBefore=10, spaceAfter=5),
        "body": ParagraphStyle("body", parent=base["Normal"], fontSize=9, leading=12, textColor=INK),
        "small": ParagraphStyle("small", parent=base["Normal"], fontSize=7.5, leading=10, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=8, leading=10, textColor=INK),
        "cellb": ParagraphStyle("cellb", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=INK),
    }


def _table(rows, widths, header=True, zebra=True):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), ACCENT), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    if zebra:
        for i in range(1 if header else 0, len(rows)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), SOFT))
    table.setStyle(TableStyle(style))
    return table


def _image(path, max_width, max_height):
    reader = ImageReader(str(path))
    width, height = reader.getSize()
    scale = min(max_width / width, max_height / height)
    return Image(str(path), width=width * scale, height=height * scale)


def _decorate(status, version, report_id):
    def draw(canvas, doc):
        canvas.saveState()
        width, height = A4
        canvas.setFillColor(ACCENT)
        canvas.rect(0, height - 8 * mm, width, 8 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(15 * mm, height - 5.3 * mm, "MAACS  |  Maternal Assistive AI Care System")
        canvas.drawRightString(width - 15 * mm, height - 5.3 * mm, f"Report #{report_id}  v{version}  |  {STATUS_LABELS.get(status, status.upper())}")
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(15 * mm, 8 * mm, "Clinical decision support output. Not a diagnosis without clinician approval.")
        canvas.drawRightString(width - 15 * mm, 8 * mm, f"Page {doc.page}")
        if status != "approved":
            canvas.translate(width / 2, height / 2)
            canvas.rotate(35)
            canvas.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.08))
            canvas.setFont("Helvetica-Bold", 58)
            canvas.drawCentredString(0, 0, "DRAFT" if status == "draft" else STATUS_LABELS.get(status, status).split(" ")[0])
        canvas.restoreState()

    return draw


def render_pdf(report, reviewer_name, output_path):
    content = report.content
    s = _styles()
    doc = SimpleDocTemplate(str(output_path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm, title=f"MAACS Report {report.id}", author="MAACS")
    width = A4[0] - 30 * mm
    story = []
    patient = content["patient"]
    study = content["study"]
    story.append(Paragraph("Fetal Ultrasound Analysis Report", s["title"]))
    story.append(Paragraph(f"Generated {content['generated_at'][:19].replace('T', ' ')} UTC  |  Pipeline {content.get('pipeline_version', '-')}  |  Status: <b>{STATUS_LABELS.get(report.status, report.status)}</b>", s["subtitle"]))

    info = [
        [Paragraph("<b>Patient MRN</b>", s["cell"]), Paragraph(patient["mrn"], s["cell"]), Paragraph("<b>Study date</b>", s["cell"]), Paragraph(study["study_date"], s["cell"])],
        [Paragraph("<b>Name</b>", s["cell"]), Paragraph(patient.get("full_name") or "-", s["cell"]), Paragraph("<b>Gestational age</b>", s["cell"]), Paragraph(study.get("gestational_age_label") or "Not recorded", s["cell"])],
        [Paragraph("<b>Maternal age</b>", s["cell"]), Paragraph(str(patient.get("age_years") or "-"), s["cell"]), Paragraph("<b>Referring clinician</b>", s["cell"]), Paragraph(study.get("referring_clinician") or "-", s["cell"])],
        [Paragraph("<b>Gravida / Para</b>", s["cell"]), Paragraph(f"G{patient.get('gravida') if patient.get('gravida') is not None else '-'} P{patient.get('para') if patient.get('para') is not None else '-'}", s["cell"]), Paragraph("<b>Indication</b>", s["cell"]), Paragraph(study.get("indication") or "-", s["cell"])],
    ]
    story.append(_table(info, [28 * mm, width / 2 - 28 * mm, 32 * mm, width / 2 - 32 * mm], header=False, zebra=False))

    summary = content.get("risk_summary", {})
    if summary.get("biometric_ga_label"):
        story.append(Spacer(1, 4))
        text = f"Biometric GA estimate from HC: <b>{summary['biometric_ga_label']}</b>"
        if summary.get("ga_discrepancy_weeks") is not None:
            text += f" (difference vs recorded GA: {summary['ga_discrepancy_weeks']:+.1f} weeks)"
        story.append(Paragraph(text, s["body"]))

    story.append(Paragraph("AI risk assessment (rule engine on INTERGROWTH-21st / ISUOG criteria)", s["h2"]))
    rows = [["Condition", "Metric", "Value", "z / centile", "Probability", "Risk", "Severity"]]
    tier_styles = []
    for i, finding in enumerate(content.get("findings", []), start=1):
        if finding.get("assessable"):
            zc = f"{finding['z_score']:+.2f} / {finding['centile']:.1f}%" if finding.get("z_score") is not None else "-"
            value = fmt_number(finding.get("measured_mm"), 1, " mm")
            if finding.get("measurement_sd_mm"):
                value += f" ±{finding['measurement_sd_mm']:.1f}"
            rows.append([Paragraph(finding["label"], s["cell"]), finding["measurement"], value, zc, fmt_probability(finding.get("probability")), finding["risk_tier"].upper(), Paragraph(SEVERITY_LABELS.get(finding["severity"], finding["severity"]), s["cell"])])
            tier_styles.append(("TEXTCOLOR", (5, i), (5, i), TIER_COLORS.get(finding["risk_tier"], INK)))
            tier_styles.append(("FONTNAME", (5, i), (5, i), "Helvetica-Bold"))
        else:
            rows.append([Paragraph(finding["label"], s["cell"]), finding["measurement"], Paragraph(finding.get("reason", "-"), s["small"]), "-", "-", "N/A", "Not assessable"])
    table = _table(rows, [40 * mm, 15 * mm, 36 * mm, 26 * mm, 20 * mm, 18 * mm, width - 155 * mm])
    table.setStyle(TableStyle(tier_styles))
    story.append(table)
    learned = content.get("learned_findings")
    if learned:
        story.append(Spacer(1, 4))
        parts = [f"{k}: {fmt_probability(v['probability'])} (MC std {v['mc_std']:.2f})" for k, v in learned.items()]
        story.append(Paragraph("Learned fusion model: " + "; ".join(parts), s["small"]))

    story.append(Paragraph("Biometry", s["h2"]))
    rows = [["Measurement", "Value", "Method", "Quality", "z-score", "Centile", "Expected", "Scan"]]
    for item in content.get("measurements", []):
        rows.append([
            Paragraph(item["label"], s["cell"]),
            fmt_measurement(item),
            item.get("method", "-"),
            item.get("quality_tier", "-"),
            fmt_number(item.get("z_score"), 2),
            fmt_number(item.get("centile"), 1, "%"),
            fmt_number(item.get("expected_mm"), 1, " mm"),
            f"#{item.get('scan_id')}",
        ])
    if len(rows) == 1:
        rows.append(["No measurements available", "", "", "", "", "", "", ""])
    story.append(_table(rows, [42 * mm, 34 * mm, 20 * mm, 16 * mm, 16 * mm, 16 * mm, 20 * mm, width - 164 * mm]))

    if report.reviewed_at:
        story.append(Paragraph("Clinician review", s["h2"]))
        review_rows = [
            [Paragraph("<b>Decision</b>", s["cell"]), Paragraph((report.review_decision or "-").replace("_", " ").title(), s["cell"])],
            [Paragraph("<b>Reviewed by</b>", s["cell"]), Paragraph(f"{reviewer_name or '-'} on {report.reviewed_at.strftime('%Y-%m-%d %H:%M')} UTC", s["cell"])],
            [Paragraph("<b>Impression</b>", s["cell"]), Paragraph((report.clinician_impression or "-").replace("\n", "<br/>"), s["cell"])],
            [Paragraph("<b>Notes</b>", s["cell"]), Paragraph((report.clinician_notes or "-").replace("\n", "<br/>"), s["cell"])],
        ]
        if report.measurement_overrides:
            review_rows.append([Paragraph("<b>Manual measurements</b>", s["cell"]), Paragraph(", ".join(f"{k}: {v:.1f} mm" for k, v in report.measurement_overrides.items()), s["cell"])])
        story.append(_table(review_rows, [35 * mm, width - 35 * mm], header=False, zebra=False))
        if report.clinician_findings:
            story.append(Spacer(1, 4))
            rows = [["Condition", "Clinician conclusion", "Note"]]
            for item in report.clinician_findings:
                rows.append([item["condition"].upper() if item["condition"] == "iugr" else item["condition"].title(), CLINICIAN_STATUS.get(item["status"], item["status"]), Paragraph(item.get("note") or "-", s["cell"])])
            story.append(_table(rows, [35 * mm, 35 * mm, width - 70 * mm]))
        adjusted = content.get("adjusted_findings")
        if adjusted and report.measurement_overrides:
            story.append(Spacer(1, 4))
            parts = [f"{f['label']}: {fmt_probability(f.get('probability'))} ({f.get('risk_tier')})" for f in adjusted if f.get("assessable")]
            if parts:
                story.append(Paragraph("Risk re-evaluated with clinician measurements: " + "; ".join(parts), s["small"]))

    flags = content.get("flags", [])
    if flags:
        story.append(Paragraph("Quality, uncertainty and processing flags", s["h2"]))
        rows = [["Scan", "Severity", "Message"]]
        for flag in flags:
            rows.append([f"#{flag.get('scan_id')}", flag.get("severity", "-").title(), Paragraph(flag.get("message", ""), s["cell"])])
        story.append(_table(rows, [16 * mm, 20 * mm, width - 36 * mm]))

    for scan in content.get("scans", []):
        block = [Paragraph(f"Scan #{scan['scan_id']}: {scan['filename']}", s["h2"])]
        details = [
            f"<b>Plane:</b> {scan.get('plane_display') or '-'} ({fmt_probability(scan.get('plane_confidence'))}, MC std {fmt_number(scan.get('plane_uncertainty_std'), 3)})" + (" <font color='#b45309'>[clinician override]</font>" if scan.get("plane_overridden") else ""),
        ]
        if scan.get("subplane_display"):
            details.append(f"<b>Brain subplane:</b> {scan['subplane_display']} ({fmt_probability(scan.get('subplane_confidence'))}, MC std {fmt_number(scan.get('subplane_uncertainty_std'), 3)})")
        details.append(f"<b>Image quality:</b> {fmt_number(scan.get('quality_score'), 0)}/100  |  <b>Pixel spacing:</b> {fmt_number(scan.get('pixel_spacing_mm'), 4, ' mm/px') if scan.get('pixel_spacing_mm') else 'not calibrated'}")
        if scan.get("routing_reason"):
            details.append(f"<b>Routing:</b> {scan['routing_reason']}")
        block.append(Paragraph("<br/>".join(details), s["body"]))
        block.append(Spacer(1, 4))
        annotated = annotated_image(scan)
        cam = gradcam_composite(scan)
        images = []
        if annotated:
            images.append(_image(annotated, width / 2 - 3 * mm if cam else width, 75 * mm))
        if cam:
            images.append(_image(cam, width / 2 - 3 * mm, 75 * mm))
        if images:
            grid = Table([images], colWidths=[width / len(images)] * len(images))
            grid.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            block.append(grid)
            captions = ["Segmentation and measurements"] + (["Grad-CAM++ explanation"] if cam else [])
            caption = Table([[Paragraph(c, s["small"]) for c in captions]], colWidths=[width / len(captions)] * len(captions))
            block.append(caption)
        story.append(KeepTogether(block))

    story.append(Paragraph("Models and provenance", s["h2"]))
    story.append(Paragraph(", ".join(f"{m['name']} v{m['version']}" for m in content.get("models", [])) or "-", s["small"]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(content.get("disclaimer", ""), s["small"]))
    story.append(Spacer(1, 18))
    signature = [["Reviewing clinician", "Signature", "Date"], [reviewer_name or "", "", report.reviewed_at.strftime("%Y-%m-%d") if report.reviewed_at else ""]]
    sig = Table(signature, colWidths=[width / 3] * 3, rowHeights=[12, 26])
    sig.setStyle(TableStyle([("LINEBELOW", (0, 1), (-1, 1), 0.6, INK), ("FONTSIZE", (0, 0), (-1, -1), 8), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED), ("VALIGN", (0, 1), (-1, 1), "BOTTOM")]))
    story.append(sig)
    decorate = _decorate(report.status, report.version, report.id)
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return output_path


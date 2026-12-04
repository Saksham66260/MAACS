from pathlib import Path

from PIL import Image

STATUS_LABELS = {
    "draft": "DRAFT - PENDING CLINICIAN REVIEW",
    "approved": "APPROVED",
    "rejected": "REJECTED",
    "rescan_requested": "RESCAN REQUESTED",
}

SEVERITY_LABELS = {
    "within_reference": "Within reference",
    "suspected": "Suspected",
    "severe": "Severe",
    "mild_moderate": "Mild-moderate",
    "above_reference": "Above reference",
    "not_assessable": "Not assessable",
}

CLINICIAN_STATUS = {
    "confirmed": "Confirmed",
    "ruled_out": "Ruled out",
    "uncertain": "Uncertain",
    "not_assessed": "Not assessed",
}


def fmt_number(value, digits=1, suffix=""):
    if value is None:
        return "-"
    return f"{value:.{digits}f}{suffix}"


def fmt_measurement(item):
    if item.get("value_mm") is not None:
        text = f"{item['value_mm']:.1f} mm"
        if item.get("sd_mm"):
            text += f" (±{item['sd_mm']:.1f})"
        return text
    if item.get("value_px") is not None:
        return f"{item['value_px']:.0f} px (uncalibrated)"
    return "-"


def fmt_probability(value):
    if value is None:
        return "-"
    return f"{value * 100:.1f}%"


def gradcam_composite(scan, max_side=900):
    directory = Path(scan.get("artifact_dir") or "")
    cam_name = scan.get("gradcam_artifact")
    display = directory.parent.parent / "display.png"
    if not cam_name or not (directory / cam_name).exists() or not display.exists():
        return None
    base = Image.open(display).convert("RGBA")
    cam = Image.open(directory / cam_name).convert("RGBA").resize(base.size)
    merged = Image.alpha_composite(base, cam).convert("RGB")
    merged.thumbnail((max_side, max_side))
    target = directory / "report_gradcam.jpg"
    merged.save(target, "JPEG", quality=88)
    return target


def annotated_image(scan, max_side=1100):
    directory = Path(scan.get("artifact_dir") or "")
    name = scan.get("annotated_artifact")
    if not name or not (directory / name).exists():
        return None
    image = Image.open(directory / name).convert("RGB")
    image.thumbnail((max_side, max_side))
    target = directory / "report_annotated.jpg"
    image.save(target, "JPEG", quality=90)
    return target

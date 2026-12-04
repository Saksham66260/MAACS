import cv2
import numpy as np


def _content_mask(gray):
    blurred = cv2.GaussianBlur(gray, (0, 0), 3)
    mask = (blurred > 10).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    return mask.astype(bool)


def color_fraction(rgb):
    if rgb.ndim != 3:
        return 0.0
    rgb16 = rgb.astype(np.int16)
    spread = rgb16.max(axis=2) - rgb16.min(axis=2)
    return float((spread > 40).mean())


def assess_quality(gray, rgb=None):
    h, w = gray.shape
    issues = []
    scale = 512.0 / max(h, w)
    small = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1 else gray
    mask = _content_mask(small)
    coverage = float(mask.mean())
    region = small[mask] if mask.any() else small.ravel()
    brightness = float(region.mean())
    contrast = float(region.std())
    lap = cv2.Laplacian(small.astype(np.float32), cv2.CV_32F)
    sharpness = float(lap[mask].var()) if mask.any() else float(lap.var())
    saturated = float((region >= 250).mean())
    colour = color_fraction(rgb) if rgb is not None else 0.0

    score = 100.0
    if min(h, w) < 128:
        issues.append("Image resolution is below 128 pixels on the short side")
        score -= 35
    elif min(h, w) < 224:
        issues.append("Low image resolution")
        score -= 10
    if coverage < 0.2:
        issues.append("Very little ultrasound content detected")
        score -= 30
    if brightness < 25:
        issues.append("Image is very dark")
        score -= 20
    elif brightness > 200:
        issues.append("Image is overexposed")
        score -= 20
    if contrast < 18:
        issues.append("Low contrast")
        score -= 20
    if sharpness < 25:
        issues.append("Image appears blurred")
        score -= 20
    if saturated > 0.15:
        issues.append("Large saturated regions")
        score -= 10
    if colour > 0.08:
        issues.append("Colour overlay detected (Doppler or annotations)")
        score -= 10
    score = float(max(0.0, min(100.0, score)))
    return {
        "score": round(score, 1),
        "acceptable": score >= 50 and min(h, w) >= 128,
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "sharpness": round(sharpness, 2),
        "content_coverage": round(coverage, 3),
        "saturated_fraction": round(saturated, 4),
        "colour_fraction": round(colour, 4),
        "issues": issues,
    }

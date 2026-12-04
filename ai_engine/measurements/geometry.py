import math

import cv2
import numpy as np


def ramanujan_perimeter(semi_a, semi_b):
    a, b = max(semi_a, semi_b), min(semi_a, semi_b)
    if a <= 0:
        return 0.0
    h = ((a - b) ** 2) / ((a + b) ** 2)
    return math.pi * (a + b) * (1 + (3 * h) / (10 + math.sqrt(4 - 3 * h)))


def ellipse_dict(ellipse):
    (cx, cy), (w, h), angle = ellipse
    major, minor = (w, h) if w >= h else (h, w)
    major_angle = angle if w >= h else angle + 90.0
    return {
        "cx": float(cx),
        "cy": float(cy),
        "major_axis": float(major),
        "minor_axis": float(minor),
        "angle": float(major_angle % 180.0),
        "cv_size": [float(w), float(h)],
        "cv_angle": float(angle),
    }


def ellipse_from_dict(data):
    return (data["cx"], data["cy"]), tuple(data["cv_size"]), data["cv_angle"]


def ellipse_measurements(ellipse_data):
    major = ellipse_data["major_axis"]
    minor = ellipse_data["minor_axis"]
    perimeter = ramanujan_perimeter(major / 2.0, minor / 2.0)
    return {
        "circumference_px": perimeter,
        "major_axis_px": major,
        "minor_axis_px": minor,
        "area_px": math.pi * major * minor / 4.0,
        "eccentricity": math.sqrt(max(0.0, 1 - (minor / major) ** 2)) if major > 0 else 0.0,
    }


def largest_component(mask):
    mask = mask.astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count <= 1:
        return np.zeros_like(mask, dtype=bool)
    index = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return labels == index


def fill_holes(mask):
    mask = mask.astype(np.uint8)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    return filled.astype(bool)


def fit_ellipse_to_mask(mask):
    region = fill_holes(largest_component(mask))
    if region.sum() < 50:
        return None, region
    contours, _ = cv2.findContours(region.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    contour = max(contours, key=cv2.contourArea)
    if len(contour) < 5:
        return None, region
    ellipse = cv2.fitEllipse(contour)
    return ellipse, region


def ellipse_fit_quality(region, ellipse):
    canvas = np.zeros(region.shape, dtype=np.uint8)
    cv2.ellipse(canvas, ellipse, 1, thickness=cv2.FILLED)
    fitted = canvas.astype(bool)
    union = np.logical_or(fitted, region).sum()
    if union == 0:
        return 0.0
    return float(np.logical_and(fitted, region).sum() / union)


def principal_width(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) < 10:
        return None
    points = np.stack([xs, ys], axis=1).astype(np.float64)
    center = points.mean(axis=0)
    centered = points - center
    cov = np.cov(centered.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    major_dir = eigvecs[:, int(np.argmax(eigvals))]
    minor_dir = np.array([-major_dir[1], major_dir[0]])
    along = centered @ major_dir
    across = centered @ minor_dir
    length = float(along.max() - along.min())
    bins = max(8, int(length / 2))
    edges = np.linspace(along.min(), along.max(), bins + 1)
    best_width = 0.0
    best_position = 0.0
    best_extent = (0.0, 0.0)
    for i in range(bins):
        sel = (along >= edges[i]) & (along <= edges[i + 1])
        if sel.sum() < 2:
            continue
        lo, hi = float(across[sel].min()), float(across[sel].max())
        width = hi - lo + 1.0
        if width > best_width:
            best_width = width
            best_position = float((edges[i] + edges[i + 1]) / 2)
            best_extent = (lo, hi)
    p1 = center + major_dir * best_position + minor_dir * best_extent[0]
    p2 = center + major_dir * best_position + minor_dir * best_extent[1]
    distance = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    inscribed = float(distance.max() * 2.0)
    return {
        "width_px": best_width,
        "inscribed_diameter_px": inscribed,
        "length_px": length,
        "caliper": [[float(p1[0]), float(p1[1])], [float(p2[0]), float(p2[1])]],
        "axis_angle": float(math.degrees(math.atan2(major_dir[1], major_dir[0])) % 180.0),
    }

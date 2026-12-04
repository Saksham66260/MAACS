import cv2
import numpy as np
from scipy.ndimage import map_coordinates, maximum_filter1d

WORKING_SIZE = 384


def _prepare(gray):
    height, width = gray.shape
    scale = WORKING_SIZE / max(height, width)
    small = cv2.resize(gray, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    small = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(small)
    valid = cv2.GaussianBlur(small, (0, 0), 3) > 12
    valid = cv2.erode(valid.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return small, valid, scale


def response_map(image, mode):
    size = min(image.shape)
    if mode == "ridge":
        kernel = max(5, int(size * 0.06)) | 1
        element = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel, kernel))
        tophat = cv2.morphologyEx(image, cv2.MORPH_TOPHAT, element)
        response = cv2.GaussianBlur(tophat.astype(np.float32), (0, 0), size * 0.008)
    else:
        blurred = cv2.GaussianBlur(image.astype(np.float32), (0, 0), size * 0.012)
        gx = cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3)
        response = np.hypot(gx, gy)
    response = response / (np.percentile(response, 99.5) + 1e-6)
    return np.clip(response, 0, 1.5)


def ellipse_points(ellipse, count=360):
    (cx, cy), (w, h), angle = ellipse
    theta = np.linspace(0, 2 * np.pi, count, endpoint=False)
    rad = np.deg2rad(angle)
    x = w / 2 * np.cos(theta)
    y = h / 2 * np.sin(theta)
    return cx + x * np.cos(rad) - y * np.sin(rad), cy + x * np.sin(rad) + y * np.cos(rad)


def _normalized_radius(ellipse, px, py):
    (cx, cy), (w, h), angle = ellipse
    rad = np.deg2rad(angle)
    dx, dy = px - cx, py - cy
    u = dx * np.cos(rad) + dy * np.sin(rad)
    v = -dx * np.sin(rad) + dy * np.cos(rad)
    return np.sqrt((u / (w / 2 + 1e-6)) ** 2 + (v / (h / 2 + 1e-6)) ** 2)


def _cast_rays(response, valid, cx, cy, rmin, rmax, rays=96, outer=0.7):
    theta = np.linspace(0, 2 * np.pi, rays, endpoint=False)
    radii = np.linspace(rmin, rmax, 64)
    xs = cx + np.outer(np.cos(theta), radii)
    ys = cy + np.outer(np.sin(theta), radii)
    values = map_coordinates(response, [ys.ravel(), xs.ravel()], order=1, mode="constant").reshape(xs.shape)
    inside = map_coordinates(valid.astype(np.float32), [ys.ravel(), xs.ravel()], order=0, mode="constant").reshape(xs.shape)
    values = values * inside
    peak = values.max(axis=1, keepdims=True)
    peaks = (values >= maximum_filter1d(values, 5, axis=1)) & (values >= outer * peak) & (values > 0.15)
    outermost = peaks.shape[1] - 1 - np.argmax(peaks[:, ::-1], axis=1)
    index = np.where(peaks.any(axis=1), outermost, values.argmax(axis=1))
    rows = np.arange(rays)
    best = values[rows, index]
    keep = best > 0.15
    return xs[rows, index][keep], ys[rows, index][keep], float(best.mean())


def _ransac(px, py, response, valid, rng, min_ratio, iterations=150):
    if len(px) < 8:
        return None, -1.0
    size = min(response.shape)
    points = np.stack([px, py], axis=1).astype(np.float32)
    best_inliers = None
    best_fraction = -1.0
    for _ in range(iterations):
        sample = rng.choice(len(px), 6, replace=False)
        try:
            candidate = cv2.fitEllipse(points[sample])
        except cv2.error:
            continue
        w, h = candidate[1]
        if min(w, h) < size * 0.15 or max(w, h) > size * 1.8 or min(w, h) / max(w, h) < min_ratio:
            continue
        inliers = np.abs(_normalized_radius(candidate, px, py) - 1) < 0.06
        if inliers.sum() < 6:
            continue
        fraction = float(inliers.mean())
        if fraction > best_fraction:
            best_fraction = fraction
            best_inliers = inliers
    if best_inliers is None:
        return None, -1.0
    ellipse = cv2.fitEllipse(points[best_inliers])
    w, h = ellipse[1]
    if min(w, h) < 1:
        return None, -1.0
    ex, ey = ellipse_points(ellipse)
    along = map_coordinates(response, [ey, ex], order=1, mode="constant")
    inside = map_coordinates(valid.astype(np.float32), [ey, ex], order=0, mode="constant")
    support = float((along * inside).sum() / (inside.sum() + 1e-6))
    coverage = float(inside.mean())
    hits = float(((along > 0.3) * inside).sum() / (inside.sum() + 1e-6))
    score = support * np.sqrt(coverage) * (0.4 + 0.6 * hits) * (0.5 + 0.5 * best_fraction) * (min(w, h) / max(w, h)) ** 0.5
    return ellipse, float(score)


def _prior_weight(ellipse, prior):
    if prior is None:
        return 1.0
    canvas = np.zeros(prior.shape, dtype=np.uint8)
    cv2.ellipse(canvas, ellipse, 1, thickness=cv2.FILLED)
    inside = canvas.astype(bool)
    if not inside.any():
        return 0.5
    ratio = float(prior[inside].mean() / (prior.max() + 1e-6))
    return 0.5 + 0.5 * min(1.0, ratio / 0.5)


def detect_ellipse(gray, mode="ridge", min_ratio=0.55, seed=0, prior=None):
    image, valid, scale = _prepare(gray)
    response = response_map(image, mode)
    size = min(image.shape)
    rng = np.random.default_rng(seed)
    if prior is not None:
        prior = cv2.resize(prior.astype(np.float32), (image.shape[1], image.shape[0]), interpolation=cv2.INTER_LINEAR)
    seeds = []
    for fy in np.linspace(0.25, 0.75, 7):
        for fx in np.linspace(0.2, 0.8, 9):
            cx, cy = fx * image.shape[1], fy * image.shape[0]
            if not valid[int(cy), int(cx)]:
                continue
            _, _, strength = _cast_rays(response, valid, cx, cy, size * 0.12, size * 0.6)
            seeds.append((strength, cx, cy))
    seeds.sort(reverse=True)
    seeds = seeds[:8]
    if prior is not None and prior.max() > 0:
        ys, xs = np.nonzero(prior >= 0.7 * prior.max())
        if len(xs):
            seeds.append((1.0, float(xs.mean()), float(ys.mean())))
    results = []
    for strength, sx, sy in seeds:
        for outer in (1.01, 0.7):
            cx, cy = sx, sy
            ellipse = None
            score = -1.0
            for _ in range(3):
                px, py, _ = _cast_rays(response, valid, cx, cy, size * 0.10, size * 0.8, outer=outer)
                candidate, candidate_score = _ransac(px, py, response, valid, rng, min_ratio)
                if candidate is None:
                    break
                ellipse, score = candidate, candidate_score
                cx, cy = ellipse[0]
            if ellipse is not None:
                results.append((score * _prior_weight(ellipse, prior), score, ellipse))
    if not results:
        return None
    results.sort(key=lambda item: -item[0])
    rank, score, ellipse = results[0]
    (cx, cy), (w, h), angle = ellipse
    full = ((cx / scale, cy / scale), (w / scale, h / scale), angle)
    alternatives = []
    for alt_rank, _, alt in results[1:12]:
        if alt_rank >= rank * 0.9:
            (ax, ay), (aw, ah), aa = alt
            if np.hypot(ax - cx, ay - cy) < 0.15 * max(w, h):
                alternatives.append(((ax / scale, ay / scale), (aw / scale, ah / scale), aa))
    return {"ellipse": full, "score": float(score), "alternatives": alternatives}


def ellipse_mask(shape, ellipse):
    canvas = np.zeros(shape, dtype=np.uint8)
    cv2.ellipse(canvas, ellipse, 1, thickness=cv2.FILLED)
    return canvas.astype(bool)


def detect_ventricle(gray, head_ellipse):
    height, width = gray.shape
    scale = min(1.0, 512.0 / max(height, width))
    small = cv2.resize(gray, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    (cx, cy), (w, h), angle = head_ellipse
    inner = ((cx * scale, cy * scale), (w * scale * 0.86, h * scale * 0.86), angle)
    interior = ellipse_mask(small.shape, inner)
    if interior.sum() < 200:
        return None
    smooth = cv2.medianBlur(small, 5)
    smooth = cv2.GaussianBlur(smooth, (0, 0), 1.5)
    values = smooth[interior]
    threshold = float(np.percentile(values, 14))
    dark = (smooth <= threshold) & interior
    dark = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(dark, 8)
    head_area = float(interior.sum())
    semi = max(w, h) * scale / 2.0
    best = None
    for index in range(1, count):
        area = stats[index, cv2.CC_STAT_AREA]
        if area < 0.002 * head_area or area > 0.08 * head_area:
            continue
        component = labels == index
        ys, xs = np.nonzero(component)
        points = np.stack([xs, ys], axis=1).astype(np.float64)
        cov = np.cov((points - points.mean(axis=0)).T)
        eig = np.sort(np.linalg.eigvalsh(cov))
        if eig[0] <= 0:
            continue
        elongation = float(np.sqrt(eig[1] / eig[0]))
        if elongation < 1.6:
            continue
        distance = float(np.hypot(centroids[index][0] - cx * scale, centroids[index][1] - cy * scale) / semi)
        if distance < 0.15 or distance > 0.85:
            continue
        ring = cv2.dilate(component.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & ~component & interior
        if ring.sum() < 10:
            continue
        contrast = float((smooth[ring].mean() - smooth[component].mean()) / (values.std() + 1e-6))
        score = contrast * min(elongation, 4.0) / 4.0 * min(1.0, area / (0.01 * head_area))
        if best is None or score > best[0]:
            best = (score, component)
    if best is None:
        return None
    mask_small = best[1].astype(np.uint8)
    mask = cv2.resize(mask_small, (width, height), interpolation=cv2.INTER_NEAREST).astype(bool)
    return {"mask": mask, "score": float(np.clip(best[0] / 3.0, 0.0, 1.0))}

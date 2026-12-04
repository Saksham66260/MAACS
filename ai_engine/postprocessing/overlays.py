import cv2
import numpy as np

from ai_engine.measurements.geometry import ellipse_from_dict

COLORS = {
    "head": (45, 212, 191),
    "abdomen": (250, 204, 21),
    "ventricle": (244, 114, 182),
}


def _thickness(shape):
    return max(2, int(round(max(shape[:2]) / 400)))


def rgba_mask_overlay(mask, color, fill_alpha=70, edge_alpha=255):
    height, width = mask.shape
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[mask, :3] = color
    rgba[mask, 3] = fill_alpha
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    edge = np.zeros((height, width), dtype=np.uint8)
    cv2.drawContours(edge, contours, -1, 255, _thickness(mask.shape))
    rgba[edge > 0, :3] = color
    rgba[edge > 0, 3] = edge_alpha
    return rgba


def rgba_ellipse_overlay(shape, ellipse_data, color, mask=None):
    height, width = shape[:2]
    rgba = rgba_mask_overlay(mask, color, fill_alpha=45, edge_alpha=0) if mask is not None else np.zeros((height, width, 4), dtype=np.uint8)
    layer = np.zeros((height, width), dtype=np.uint8)
    cv2.ellipse(layer, ellipse_from_dict(ellipse_data), 255, _thickness(shape), lineType=cv2.LINE_AA)
    rgba[layer > 0, :3] = color
    rgba[layer > 0, 3] = layer[layer > 0]
    cx, cy = ellipse_data["cx"], ellipse_data["cy"]
    angle = np.deg2rad(ellipse_data["angle"])
    major, minor = ellipse_data["major_axis"] / 2, ellipse_data["minor_axis"] / 2
    axis_layer = np.zeros((height, width), dtype=np.uint8)
    for length, theta in ((major, angle), (minor, angle + np.pi / 2)):
        dx, dy = length * np.cos(theta), length * np.sin(theta)
        p1 = (int(round(cx - dx)), int(round(cy - dy)))
        p2 = (int(round(cx + dx)), int(round(cy + dy)))
        cv2.line(axis_layer, p1, p2, 200, max(1, _thickness(shape) - 1), lineType=cv2.LINE_AA)
    sel = (axis_layer > 0) & (layer == 0)
    rgba[sel, :3] = (255, 255, 255)
    rgba[sel, 3] = 160
    return rgba


def rgba_caliper_overlay(shape, caliper, color, mask=None):
    height, width = shape[:2]
    rgba = rgba_mask_overlay(mask, color, fill_alpha=80) if mask is not None else np.zeros((height, width, 4), dtype=np.uint8)
    layer = np.zeros((height, width), dtype=np.uint8)
    p1 = tuple(int(round(v)) for v in caliper[0])
    p2 = tuple(int(round(v)) for v in caliper[1])
    cv2.line(layer, p1, p2, 255, _thickness(shape), lineType=cv2.LINE_AA)
    radius = _thickness(shape) * 3
    for point in (p1, p2):
        cv2.line(layer, (point[0] - radius, point[1]), (point[0] + radius, point[1]), 255, _thickness(shape))
        cv2.line(layer, (point[0], point[1] - radius), (point[0], point[1] + radius), 255, _thickness(shape))
    rgba[layer > 0, :3] = (255, 255, 255)
    rgba[layer > 0, 3] = 255
    return rgba


def rgba_heatmap(cam, shape, max_alpha=170):
    height, width = shape[:2]
    resized = cv2.resize(cam.astype(np.float32), (width, height), interpolation=cv2.INTER_LINEAR)
    resized = np.clip(resized, 0, 1)
    colored = cv2.applyColorMap((resized * 255).astype(np.uint8), cv2.COLORMAP_JET)
    colored = cv2.cvtColor(colored, cv2.COLOR_BGR2RGB)
    alpha = (np.clip((resized - 0.15) / 0.85, 0, 1) ** 0.8 * max_alpha).astype(np.uint8)
    return np.dstack([colored, alpha])


def composite(base_rgb, layers):
    result = base_rgb.astype(np.float32)
    for layer in layers:
        if layer is None:
            continue
        alpha = layer[..., 3:4].astype(np.float32) / 255.0
        result = result * (1 - alpha) + layer[..., :3].astype(np.float32) * alpha
    return np.clip(result, 0, 255).astype(np.uint8)


def annotate_text(rgb, lines):
    image = rgb.copy()
    scale = max(0.32, max(image.shape[:2]) / 1500)
    thickness = max(1, int(round(scale * 2)))
    y = int(30 * scale) + 10
    for text in lines:
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
        cv2.rectangle(image, (8, y - th - 8), (16 + tw, y + 6), (15, 23, 42), cv2.FILLED)
        cv2.putText(image, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), thickness, cv2.LINE_AA)
        y += th + int(18 * scale)
    return image


def save_png(array, path):
    if array.ndim == 3 and array.shape[2] == 4:
        cv2.imwrite(str(path), cv2.cvtColor(array, cv2.COLOR_RGBA2BGRA))
    elif array.ndim == 3:
        cv2.imwrite(str(path), cv2.cvtColor(array, cv2.COLOR_RGB2BGR))
    else:
        cv2.imwrite(str(path), array)

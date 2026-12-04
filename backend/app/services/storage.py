import hashlib
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from backend.app.core.config import get_settings

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name):
    name = Path(name or "upload").name
    cleaned = SAFE_NAME.sub("_", name).strip("._") or "upload"
    return cleaned[:120]


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def scan_dir(scan_id):
    path = get_settings().scans_dir / str(scan_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def result_dir(scan_id, job_id):
    path = scan_dir(scan_id) / "results" / job_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def original_path(scan):
    return scan_dir(scan.id) / scan.stored_filename


def display_path(scan_id):
    return scan_dir(scan_id) / "display.png"


def thumbnail_path(scan_id):
    return scan_dir(scan_id) / "thumbnail.jpg"


def write_original(scan_id, extension, data):
    path = scan_dir(scan_id) / f"original.{extension}"
    path.write_bytes(data)
    return path.name


def write_display(scan_id, rgb):
    image = Image.fromarray(np.asarray(rgb))
    image.save(display_path(scan_id), format="PNG", optimize=True)
    thumb = image.copy()
    thumb.thumbnail((360, 360))
    thumb.convert("RGB").save(thumbnail_path(scan_id), format="JPEG", quality=85)


def remove_scan_files(scan_id):
    path = get_settings().scans_dir / str(scan_id)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


def is_within(base, target):
    try:
        Path(target).resolve().relative_to(Path(base).resolve())
        return True
    except ValueError:
        return False

import io
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageOps

SUPPORTED_RASTER = {"PNG": "png", "JPEG": "jpeg", "BMP": "bmp", "TIFF": "tiff"}
MAX_PIXELS = 40_000_000


class IngestionError(ValueError):
    pass


@dataclass
class LoadedImage:
    gray: np.ndarray
    rgb: np.ndarray
    file_format: str
    width: int
    height: int
    pixel_spacing_mm: float | None = None
    spacing_source: str | None = None
    metadata: dict = field(default_factory=dict)


def _is_dicom(data):
    return len(data) > 132 and data[128:132] == b"DICM"


def _normalize_to_uint8(array):
    array = array.astype(np.float32)
    lo, hi = np.percentile(array, 0.5), np.percentile(array, 99.5)
    if hi <= lo:
        hi = lo + 1.0
    return np.clip((array - lo) / (hi - lo) * 255.0, 0, 255).astype(np.uint8)


def _dicom_spacing(ds):
    regions = getattr(ds, "SequenceOfUltrasoundRegions", None)
    if regions:
        for region in regions:
            dx = getattr(region, "PhysicalDeltaX", None)
            dy = getattr(region, "PhysicalDeltaY", None)
            unit_x = getattr(region, "PhysicalUnitsXDirection", None)
            if dx and unit_x == 3:
                value = abs(float(dx)) * 10.0
                if dy:
                    value = (abs(float(dx)) + abs(float(dy))) * 5.0
                return value, "dicom_ultrasound_region"
    for tag in ("PixelSpacing", "ImagerPixelSpacing"):
        spacing = getattr(ds, tag, None)
        if spacing is not None and len(spacing) >= 2:
            return (float(spacing[0]) + float(spacing[1])) / 2.0, f"dicom_{tag}"
    return None, None


def _load_dicom(data):
    import pydicom

    try:
        ds = pydicom.dcmread(io.BytesIO(data), force=True)
        pixels = ds.pixel_array
    except Exception as exc:
        raise IngestionError(f"Unreadable DICOM file: {exc}") from exc
    if pixels.ndim == 4:
        pixels = pixels[0]
    photometric = str(getattr(ds, "PhotometricInterpretation", "MONOCHROME2")).upper()
    if pixels.ndim == 3 and pixels.shape[-1] in (3, 4):
        if photometric.startswith("YBR"):
            from pydicom.pixels import convert_color_space

            pixels = convert_color_space(pixels, photometric, "RGB")
        rgb = _normalize_to_uint8(pixels[..., :3])
        gray = np.asarray(Image.fromarray(rgb).convert("L"))
    else:
        if pixels.ndim == 3:
            pixels = pixels[0]
        gray = _normalize_to_uint8(pixels)
        if photometric == "MONOCHROME1":
            gray = 255 - gray
        rgb = np.stack([gray] * 3, axis=-1)
    spacing, source = _dicom_spacing(ds)
    metadata = {
        "modality": str(getattr(ds, "Modality", "")),
        "manufacturer": str(getattr(ds, "Manufacturer", "")),
        "study_date": str(getattr(ds, "StudyDate", "")),
        "photometric": photometric,
    }
    return LoadedImage(
        gray=gray,
        rgb=rgb,
        file_format="dicom",
        width=int(gray.shape[1]),
        height=int(gray.shape[0]),
        pixel_spacing_mm=spacing,
        spacing_source=source,
        metadata=metadata,
    )


def _load_raster(data):
    try:
        image = Image.open(io.BytesIO(data))
        image.verify()
        image = Image.open(io.BytesIO(data))
    except Exception as exc:
        raise IngestionError(f"Unreadable image file: {exc}") from exc
    fmt = SUPPORTED_RASTER.get((image.format or "").upper())
    if fmt is None:
        raise IngestionError(f"Unsupported image format: {image.format}")
    if image.width * image.height > MAX_PIXELS:
        raise IngestionError("Image exceeds the maximum supported resolution")
    if getattr(image, "n_frames", 1) > 1:
        image.seek(0)
    image = ImageOps.exif_transpose(image)
    rgb_image = image.convert("RGB")
    rgb = np.asarray(rgb_image)
    gray = np.asarray(rgb_image.convert("L"))
    spacing = None
    source = None
    dpi = image.info.get("dpi")
    metadata = {"mode": image.mode}
    if dpi:
        metadata["dpi"] = [float(v) for v in dpi]
    return LoadedImage(
        gray=gray,
        rgb=rgb,
        file_format=fmt,
        width=int(gray.shape[1]),
        height=int(gray.shape[0]),
        pixel_spacing_mm=spacing,
        spacing_source=source,
        metadata=metadata,
    )


def load_image_bytes(data):
    if not data:
        raise IngestionError("Empty file")
    if _is_dicom(data):
        return _load_dicom(data)
    try:
        return _load_raster(data)
    except IngestionError:
        try:
            return _load_dicom(data)
        except IngestionError:
            raise IngestionError("File is neither a supported image nor a readable DICOM object")


def load_image_path(path):
    with open(path, "rb") as handle:
        return load_image_bytes(handle.read())

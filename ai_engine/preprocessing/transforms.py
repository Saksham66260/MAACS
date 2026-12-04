import cv2
import numpy as np
import torch
from PIL import Image


def classification_tensor(gray, spec):
    height, width = spec["input_size"]
    resized = np.asarray(Image.fromarray(gray).resize((width, height), Image.BILINEAR))
    array = resized.astype(np.float32) / 255.0
    if spec.get("grayscale_to_rgb", True):
        array = np.stack([array] * 3, axis=0)
    else:
        array = array[None]
    mean = np.asarray(spec["mean"], dtype=np.float32).reshape(-1, 1, 1)
    std = np.asarray(spec["std"], dtype=np.float32).reshape(-1, 1, 1)
    array = (array - mean) / std
    return torch.from_numpy(array).unsqueeze(0)


def segmentation_tensor(gray, spec):
    height, width = spec["input_size"]
    resized = cv2.resize(gray, (width, height), interpolation=cv2.INTER_LINEAR)
    array = np.stack([resized.astype(np.float32) / 255.0] * 3, axis=0)
    mean = np.asarray(spec["mean"], dtype=np.float32).reshape(-1, 1, 1)
    std = np.asarray(spec["std"], dtype=np.float32).reshape(-1, 1, 1)
    return torch.from_numpy((array - mean) / std).unsqueeze(0)


def enhance(gray, clip=2.0, tiles=8):
    clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(tiles, tiles))
    return clahe.apply(gray)


def denoise(gray, strength=7):
    return cv2.fastNlMeansDenoising(gray, None, h=strength, templateWindowSize=7, searchWindowSize=21)

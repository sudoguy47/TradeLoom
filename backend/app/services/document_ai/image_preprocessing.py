"""OpenCV preprocessing operations for scanned pages: deskewing, contrast enhancement, coordinate mapping."""
from typing import Tuple

import cv2
import numpy as np
from PIL import Image


def pil_to_cv2(image: Image.Image) -> np.ndarray:
    """Convert PIL Image to OpenCV BGR numpy array."""
    rgb = np.array(image.convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def cv2_to_pil(cv_img: np.ndarray) -> Image.Image:
    """Convert OpenCV BGR array back to PIL Image."""
    rgb = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def compute_skew_angle(cv_img: np.ndarray) -> float:
    """
    Compute skew angle of document image using Otsu thresholding and minAreaRect.
    Returns angle in degrees. If absolute angle < 0.5 deg, returns 0.0 (no deskew needed).
    """
    gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
    # Invert binary image so text pixels are white
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Extract coordinates of all non-zero pixels
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 100:
        return 0.0

    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle

    # Clamp small jitter
    if abs(angle) < 0.5 or abs(angle) > 45.0:
        return 0.0
    return float(angle)


def deskew_image(cv_img: np.ndarray) -> Tuple[np.ndarray, float]:
    """
    Rotate image to correct skew angle.
    Returns (deskewed_image, angle_degrees).
    """
    angle = compute_skew_angle(cv_img)
    if abs(angle) < 0.1:
        return cv_img, 0.0

    (h, w) = cv_img.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        cv_img,
        M,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, angle


def enhance_contrast(cv_img: np.ndarray) -> np.ndarray:
    """
    Enhance readability using CLAHE on luminance channel without destroying
    fine decimal points or light lines.
    """
    lab = cv2.cvtColor(cv_img, cv2.COLOR_BGR2LAB)
    l_channel, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    cl = clahe.apply(l_channel)
    limg = cv2.merge((cl, a, b))
    return cv2.cvtColor(limg, cv2.COLOR_LAB2BGR)


def preprocess_for_ocr(image: Image.Image) -> Tuple[Image.Image, float]:
    """
    Complete preprocessing pipeline for scanned images:
    1. Check and correct skew.
    2. Enhance contrast gently.
    Returns (processed_pil_image, applied_skew_angle).
    """
    cv_img = pil_to_cv2(image)
    deskewed, angle = deskew_image(cv_img)
    enhanced = enhance_contrast(deskewed)
    return cv2_to_pil(enhanced), angle

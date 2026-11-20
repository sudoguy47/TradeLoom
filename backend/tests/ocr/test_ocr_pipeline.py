"""Unit tests for OCR abstraction and RapidOCR-ONNXRuntime engine."""
import pytest
from PIL import Image, ImageDraw, ImageFont
from app.services.document_ai.ocr_engine import RapidOCREngine, get_ocr_engine
from app.services.document_ai.image_preprocessing import deskew_image, pil_to_cv2


def create_synthetic_scanned_image(text: str = "COMMERCIAL INVOICE # INV-9900") -> Image.Image:
    """Generate a clean synthetic document image with text rendered as pixels."""
    img = Image.new("RGB", (600, 200), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Draw dark black text
    draw.text((40, 80), text, fill=(0, 0, 0))
    return img


def test_rapidocr_engine_initialization():
    engine = get_ocr_engine("rapidocr")
    assert engine.name == "rapidocr_onnx"
    assert engine.version == "1.2.3"


def test_rapidocr_extracts_text_from_pixels():
    engine = get_ocr_engine("rapidocr")
    test_text = "LETTER OF CREDIT LC-998877"
    img = create_synthetic_scanned_image(test_text)

    boxes = engine.process_image(img, page_number=1)
    assert len(boxes) >= 1
    found_text = " ".join(b.text for b in boxes)
    assert "LETTER" in found_text or "CREDIT" in found_text or "998877" in found_text

    # Verify bounding boxes and confidence retention
    box = boxes[0]
    assert len(box.bbox) == 4
    assert box.bbox[0] < box.bbox[2]  # x0 < x1
    assert box.bbox[1] < box.bbox[3]  # y0 < y1
    assert 0.0 <= box.confidence <= 1.0
    assert box.engine_name == "rapidocr_onnx"


def test_deskew_preserves_straight_image():
    img = create_synthetic_scanned_image("STRAIGHT TEXT")
    cv_img = pil_to_cv2(img)
    deskewed, angle = deskew_image(cv_img)
    assert abs(angle) < 1.0

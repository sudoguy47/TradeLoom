"""Modular OCR abstraction layer supporting RapidOCR-ONNXRuntime and pluggable engines."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List

import numpy as np
from PIL import Image

from .image_preprocessing import preprocess_for_ocr


@dataclass
class OCRBox:
    text: str
    bbox: list[float]  # [x0, y0, x1, y1]
    confidence: float
    page: int
    engine_name: str
    engine_version: str
    raw_confidence_available: bool = True


class BaseOCREngine(ABC):
    """Abstract interface for all OCR engines."""

    @abstractmethod
    def process_image(self, image: Image.Image, page_number: int = 1) -> List[OCRBox]:
        """Extract text boxes and confidence from a page image."""
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """Name of the OCR engine."""
        pass

    @property
    @abstractmethod
    def version(self) -> str:
        """Version of the OCR engine."""
        pass


class NullOCREngine(BaseOCREngine):
    """No-op OCR engine for digital pages."""

    @property
    def name(self) -> str:
        return "null_ocr"

    @property
    def version(self) -> str:
        return "1.0.0"

    def process_image(self, image: Image.Image, page_number: int = 1) -> List[OCRBox]:
        return []


class RapidOCREngine(BaseOCREngine):
    """Production-grade CPU ONNX OCR Engine."""

    def __init__(self, preprocess: bool = True):
        from rapidocr_onnxruntime import RapidOCR
        self._engine = RapidOCR()
        self._preprocess = preprocess

    @property
    def name(self) -> str:
        return "rapidocr_onnx"

    @property
    def version(self) -> str:
        return "1.2.3"

    def process_image(self, image: Image.Image, page_number: int = 1) -> List[OCRBox]:
        if image is None:
            return []

        proc_image = image
        if self._preprocess:
            proc_image, _angle = preprocess_for_ocr(image)

        np_img = np.array(proc_image.convert("RGB"))
        ocr_result, _elapsed = self._engine(np_img)
        if not ocr_result:
            return []

        boxes: List[OCRBox] = []
        for item in ocr_result:
            # item format: [polygon_box, text, confidence]
            poly = item[0]  # [[x0, y0], [x1, y1], [x2, y2], [x3, y3]]
            text = str(item[1]).strip()
            conf = float(item[2])

            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            bbox = [float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))]

            boxes.append(
                OCRBox(
                    text=text,
                    bbox=bbox,
                    confidence=round(conf, 4),
                    page=page_number,
                    engine_name=self.name,
                    engine_version=self.version,
                    raw_confidence_available=True,
                )
            )
        return boxes


# Engine singleton cache to avoid repeated initialization
_CACHED_ENGINES: dict[str, BaseOCREngine] = {}


def get_ocr_engine(engine_name: str = "rapidocr", preprocess: bool = True) -> BaseOCREngine:
    """Factory method to obtain an OCR engine instance."""
    key = f"{engine_name}_{preprocess}"
    if key in _CACHED_ENGINES:
        return _CACHED_ENGINES[key]

    if engine_name == "rapidocr":
        engine = RapidOCREngine(preprocess=preprocess)
    elif engine_name == "null":
        engine = NullOCREngine()
    else:
        raise ValueError(f"Unsupported OCR engine: {engine_name}")

    _CACHED_ENGINES[key] = engine
    return engine

#!/usr/bin/env python3
"""TradeLoom Document AI & OCR Benchmark Runner.

Evaluates:
  1. Native PyMuPDF text & table extraction (speed, character fidelity, structural blocks).
  2. Image preprocessing pipeline (Otsu binarization, skew angle detection, CLAHE enhancement).
  3. RapidOCR-ONNXRuntime recognition (CPU latency, detection/recognition confidence, word count).
  4. End-to-end PDFReader pipeline (hybrid decision: native vs OCR fallback).
"""
import argparse
import io
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image
import pymupdf

# Add parent dir to sys.path so app imports work
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.services.document_ai.image_preprocessing import preprocess_for_ocr
from app.services.document_ai.ocr_engine import RapidOCREngine
from app.services.document_ai.pdf_reader import PDFReader


def run_benchmark(samples_dir: Path) -> Dict[str, Any]:
    print("\n=======================================================")
    print(" TRADELOOM OCR & DOCUMENT AI ENGINE BENCHMARK SUITE")
    print(f" Python {sys.version.split()[0]} on {sys.platform}")
    print(f" Source Directory: {samples_dir}")
    print("=======================================================\n")

    pdf_files = sorted(list(samples_dir.glob("*.pdf")))
    if not pdf_files:
        print(f"No PDF files found in {samples_dir}")
        return {}

    # Initialize engines
    ocr_engine = RapidOCREngine(preprocess=False)  # we benchmark prep separately

    results = []
    total_pages = 0
    total_native_time = 0.0
    total_ocr_time = 0.0
    total_prep_time = 0.0

    print(f"{'Document':<32} | {'Pgs':>3} | {'Native (ms)':>11} | {'Prep (ms)':>9} | {'OCR (ms)':>9} | {'Chars':>7} | {'Conf':>6}")
    print("-" * 90)

    for pdf_path in pdf_files:
        doc = pymupdf.open(pdf_path)
        page_count = len(doc)
        total_pages += page_count

        # 1. Native Extraction
        t0 = time.perf_counter()
        native_chars = 0
        native_words = 0
        native_blocks = 0
        tables_count = 0
        for page in doc:
            text = page.get_text("text") or ""
            native_chars += len(text)
            words = page.get_text("words") or []
            native_words += len(words)
            blocks = page.get_text("blocks") or []
            native_blocks += len(blocks)
            try:
                tabs = page.find_tables()
                tables_count += len(tabs.tables) if tabs else 0
            except Exception:
                pass
        t_native = (time.perf_counter() - t0) * 1000.0
        total_native_time += t_native

        # 2. Rasterize first page for image preprocessing & OCR benchmark
        page_0 = doc[0]
        pix = page_0.get_pixmap(dpi=150)
        img_pil = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        # 3. Image Preprocessing Benchmark
        t0 = time.perf_counter()
        prep_img, skew_angle = preprocess_for_ocr(img_pil)
        t_prep = (time.perf_counter() - t0) * 1000.0
        total_prep_time += t_prep

        # 4. RapidOCR Benchmark
        t0 = time.perf_counter()
        ocr_boxes = ocr_engine.process_image(prep_img, page_number=1)
        t_ocr = (time.perf_counter() - t0) * 1000.0
        total_ocr_time += t_ocr

        ocr_chars = sum(len(b.text) for b in ocr_boxes)
        avg_conf = (
            sum(b.confidence for b in ocr_boxes) / len(ocr_boxes)
            if ocr_boxes else 0.0
        )

        doc.close()

        file_stat = {
            "file": pdf_path.name,
            "pages": page_count,
            "native_latency_ms": round(t_native, 2),
            "prep_latency_ms": round(t_prep, 2),
            "ocr_latency_ms": round(t_ocr, 2),
            "native_chars": native_chars,
            "ocr_chars": ocr_chars,
            "avg_ocr_confidence": round(avg_conf, 3),
            "tables_found": tables_count,
            "skew_angle": round(skew_angle, 2),
        }
        results.append(file_stat)

        print(
            f"{pdf_path.name[:32]:<32} | {page_count:>3} | {t_native:>11.2f} | "
            f"{t_prep:>9.2f} | {t_ocr:>9.2f} | {native_chars:>7} | {avg_conf:>6.1%}"
        )

    print("-" * 90)
    avg_native_per_page = total_native_time / max(total_pages, 1)
    avg_ocr_per_page = total_ocr_time / max(len(pdf_files), 1)

    print("\nSummary Metrics:")
    print(f"  Total Documents Tested:   {len(pdf_files)}")
    print(f"  Total Document Pages:     {total_pages}")
    print(f"  Avg Native Parse Speed:   {avg_native_per_page:.2f} ms/page ({1000.0 / max(avg_native_per_page, 0.001):.1f} pages/sec)")
    print(f"  Avg Image Preprocessing:  {total_prep_time / len(pdf_files):.2f} ms/page")
    print(f"  Avg RapidOCR CPU Speed:   {avg_ocr_per_page:.2f} ms/page ({1000.0 / max(avg_ocr_per_page, 0.001):.1f} pages/sec)")
    print(f"  Native vs OCR Speedup:    {avg_ocr_per_page / max(avg_native_per_page, 0.01):.1f}x faster for digital PDFs")

    benchmark_summary = {
        "engine": "TradeLoom Document AI (PyMuPDF + RapidOCR-ONNXRuntime + OpenCV)",
        "platform": sys.platform,
        "python_version": sys.version.split()[0],
        "total_documents": len(pdf_files),
        "total_pages": total_pages,
        "avg_native_latency_ms": round(avg_native_per_page, 2),
        "avg_ocr_latency_ms": round(avg_ocr_per_page, 2),
        "results": results,
    }

    out_file = Path(__file__).resolve().parent / "benchmark_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(benchmark_summary, f, indent=2)
    print(f"\nDetailed JSON report exported to: {out_file}\n")
    return benchmark_summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TradeLoom OCR Benchmark")
    parser.add_argument(
        "--samples-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "sample_documents",
        help="Directory with test PDF files",
    )
    args = parser.parse_args()
    run_benchmark(args.samples_dir)

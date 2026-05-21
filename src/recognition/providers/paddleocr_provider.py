from __future__ import annotations

import importlib.util
import logging
import os
import statistics
import threading
import time
from typing import Any

from .base import OCRLine, OCRProviderResult

logger = logging.getLogger("apollo.recognition.paddleocr")


class PaddleOCRProvider:
    name = "paddleocr"
    tier = "standard"

    def __init__(self):
        self._ocr = None
        self._lock = threading.Lock()
        self.version = None
        self.last_init_duration = None
        self.last_ocr_duration = None
        self.last_error = None
        self.last_line_count = None

    @property
    def initialized(self) -> bool:
        return self._ocr is not None

    def _get_ocr(self):
        if self._ocr is None:
            with self._lock:
                if self._ocr is None:
                    init_started = time.perf_counter()
                    logger.info("PaddleOCR provider initialization started")
                    try:
                        import paddleocr
                        from paddleocr import PaddleOCR
                    except ImportError as exc:
                        self.last_error = "PaddleOCR is not installed"
                        logger.exception("PaddleOCR import failed")
                        raise RuntimeError(self.last_error) from exc

                    self.version = getattr(paddleocr, "__version__", None)
                    init_attempts = [
                        {
                            "lang": "en",
                            "use_textline_orientation": True,
                            "use_doc_orientation_classify": False,
                            "use_doc_unwarping": False,
                        },
                        {"lang": "en", "use_textline_orientation": True},
                        {"lang": "en", "use_angle_cls": True},
                        {"lang": "en"},
                    ]
                    errors = []
                    for kwargs in init_attempts:
                        try:
                            attempt_started = time.perf_counter()
                            logger.info("PaddleOCR initialization attempt started kwargs=%s", kwargs)
                            self._ocr = PaddleOCR(**kwargs)
                            attempt_duration = time.perf_counter() - attempt_started
                            logger.info("PaddleOCR initialization attempt succeeded kwargs=%s duration=%.3fs", kwargs, attempt_duration)
                            break
                        except Exception as exc:
                            logger.exception("PaddleOCR initialization attempt failed kwargs=%s", kwargs)
                            errors.append(f"{kwargs}: {exc}")
                    if self._ocr is None:
                        self.last_error = "Unable to initialize PaddleOCR. Attempts: " + " | ".join(errors)
                        self.last_init_duration = time.perf_counter() - init_started
                        raise RuntimeError(self.last_error)
                    self.last_init_duration = time.perf_counter() - init_started
                    self.last_error = None
                    logger.info(
                        "PaddleOCR provider ready version=%s duration=%.3fs",
                        self.version,
                        self.last_init_duration,
                    )
        return self._ocr

    def recognize(self, image_path: str, *, mode: str, options: dict[str, Any]) -> OCRProviderResult:
        ocr = self._get_ocr()
        ocr_started = time.perf_counter()
        logger.info("PaddleOCR OCR started image_path=%s mode=%s options=%s", image_path, mode, options)
        try:
            from PIL import Image, ImageOps
            import numpy as np

            with Image.open(image_path) as img:
                img_rgb = ImageOps.exif_transpose(img).convert("RGB")
                img_array = np.array(img_rgb)

            # =====================================================================
            # 强效 Hack：等比例缩放图片，大图降采样，直接绕过 C++ 后处理死锁
            # =====================================================================
            max_side = int(os.environ.get("OCR_IMAGE_RESIZE_MAX", 1560))
            h, w = img_array.shape[:2]
            if max(h, w) > max_side:
                scale = max_side / max(h, w)
                new_w = int(w * scale)
                new_h = int(h * scale)
                import cv2
                img_array = cv2.resize(img_array, (new_w, new_h), interpolation=cv2.INTER_AREA)
                logger.info("Image resized to %s for OCR (max_side=%d)", img_array.shape, max_side)

            if hasattr(ocr, "predict"):
                result = ocr.predict(img_array)
            else:
                result = ocr.ocr(img_array, cls=True)
            lines = parse_paddle_lines(result)
        except Exception as exc:
            self.last_error = str(exc)
            self.last_ocr_duration = time.perf_counter() - ocr_started
            logger.exception("PaddleOCR OCR failed image_path=%s duration=%.3fs", image_path, self.last_ocr_duration)
            raise
        self.last_ocr_duration = time.perf_counter() - ocr_started
        self.last_line_count = len(lines)
        self.last_error = None
        logger.info("PaddleOCR OCR finished image_path=%s duration=%.3fs line_count=%s", image_path, self.last_ocr_duration, len(lines))
        raw_text = "\n".join(line.text for line in lines)
        confidences = [line.confidence for line in lines if line.confidence is not None]
        confidence = statistics.mean(confidences) if confidences else None
        return OCRProviderResult(
            provider=self.name,
            tier=self.tier,
            profile="original",
            raw_text=raw_text,
            lines=lines,
            confidence=confidence,
        )

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "tier": self.tier,
            "installed": importlib.util.find_spec("paddleocr") is not None,
            "initialized": self.initialized,
            "version": self.version,
            "last_init_duration": self.last_init_duration,
            "last_ocr_duration": self.last_ocr_duration,
            "last_line_count": self.last_line_count,
            "last_error": self.last_error,
        }


def parse_paddle_lines(result: Any) -> list[OCRLine]:
    lines: list[OCRLine] = []
    pages = result if isinstance(result, list) else [result]
    for page in pages:
        if not page:
            continue
        if isinstance(page, dict):
            texts = page.get("rec_texts") or page.get("texts") or []
            scores = page.get("rec_scores") or page.get("scores") or []
            for index, text in enumerate(texts):
                if str(text).strip():
                    confidence = scores[index] if index < len(scores) else None
                    lines.append(OCRLine(text=str(text).strip(), confidence=to_float(confidence)))
            continue
        if hasattr(page, "json"):
            try:
                page_json = page.json
                if callable(page_json):
                    page_json = page_json()
                lines.extend(parse_paddle_lines(page_json))
                continue
            except Exception:
                pass
        for item in page:
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("rec_text") or "").strip()
                confidence = item.get("confidence") or item.get("score") or item.get("rec_score")
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                rec = item[1]
                if isinstance(rec, (list, tuple)) and rec:
                    text = str(rec[0]).strip()
                    confidence = rec[1] if len(rec) > 1 else None
                else:
                    text = str(rec).strip()
                    confidence = None
            else:
                text = str(item).strip()
                confidence = None
            if text:
                lines.append(OCRLine(text=text, confidence=to_float(confidence)))
    return lines


def to_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None

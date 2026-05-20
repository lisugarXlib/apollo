from __future__ import annotations

import statistics
from typing import Any

from .base import OCRLine, OCRProviderResult


class PaddleOCRProvider:
    name = "paddleocr"
    tier = "standard"

    def __init__(self):
        self._ocr = None
        self.version = None

    def _get_ocr(self):
        if self._ocr is None:
            try:
                import paddleocr
                from paddleocr import PaddleOCR
            except ImportError as exc:
                raise RuntimeError("PaddleOCR is not installed") from exc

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
                    self._ocr = PaddleOCR(**kwargs)
                    break
                except Exception as exc:
                    errors.append(f"{kwargs}: {exc}")
            if self._ocr is None:
                raise RuntimeError("Unable to initialize PaddleOCR. Attempts: " + " | ".join(errors))
        return self._ocr

    def recognize(self, image_path: str, *, mode: str, options: dict[str, Any]) -> OCRProviderResult:
        ocr = self._get_ocr()
        if hasattr(ocr, "predict"):
            result = ocr.predict(image_path)
        else:
            result = ocr.ocr(image_path, cls=True)
        lines = parse_paddle_lines(result)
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

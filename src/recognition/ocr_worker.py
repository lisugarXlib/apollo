from __future__ import annotations

import logging
import time

from .providers.registry import get_provider, get_provider_status as registry_get_provider_status
from .underside_pipeline import ExtractedEvidence, build_evidence

logger = logging.getLogger("apollo.recognition.worker")


def get_status(*, tier: str = "standard", provider: str | None = None) -> dict:
    ocr_provider = get_provider(tier=tier, provider=provider)
    if hasattr(ocr_provider, "status"):
        return ocr_provider.status()
    return registry_get_provider_status(tier=tier, provider=provider)


def run_underside_recognition(image_path: str, *, tier: str = "standard", provider: str | None = None, debug: bool = False) -> ExtractedEvidence:
    started = time.perf_counter()
    logger.info("Recognition worker started image_path=%s tier=%s provider=%s debug=%s", image_path, tier, provider, debug)
    ocr_provider = get_provider(tier=tier, provider=provider)
    logger.info(
        "Recognition worker provider resolved provider=%s initialized=%s",
        getattr(ocr_provider, "name", provider or tier),
        getattr(ocr_provider, "initialized", None),
    )
    result = ocr_provider.recognize(image_path, mode="underside", options={"debug": debug})
    logger.info("Recognition worker OCR provider returned line_count=%s", len(result.lines))
    result.tier = tier
    evidence = build_evidence(result)
    logger.info(
        "Recognition worker evidence built duration=%.3fs model_candidates=%s product_code=%s country=%s copyright_year=%s",
        time.perf_counter() - started,
        len(evidence.model_candidates),
        evidence.product_code,
        evidence.country,
        evidence.copyright_year,
    )
    return evidence

from __future__ import annotations

from .providers.registry import get_provider
from .underside_pipeline import ExtractedEvidence, build_evidence


def run_underside_recognition(image_path: str, *, tier: str = "standard", provider: str | None = None, debug: bool = False) -> ExtractedEvidence:
    ocr_provider = get_provider(tier=tier, provider=provider)
    result = ocr_provider.recognize(image_path, mode="underside", options={"debug": debug})
    result.tier = tier
    return build_evidence(result)

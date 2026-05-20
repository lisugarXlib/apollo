from __future__ import annotations

from .paddleocr_provider import PaddleOCRProvider

_PROVIDERS = {
    "debug": PaddleOCRProvider,
    "standard": PaddleOCRProvider,
    "paddleocr": PaddleOCRProvider,
}
_INSTANCES = {}


def get_provider(*, tier: str = "standard", provider: str | None = None):
    key = provider or tier or "standard"
    provider_cls = _PROVIDERS.get(key)
    if provider_cls is None:
        raise ValueError(f"Unsupported OCR provider or tier: {key}")
    if key not in _INSTANCES:
        _INSTANCES[key] = provider_cls()
    return _INSTANCES[key]


def register_provider(key: str, provider_cls):
    _PROVIDERS[key] = provider_cls
    _INSTANCES.pop(key, None)

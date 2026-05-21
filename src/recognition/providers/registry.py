from __future__ import annotations

import importlib.util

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


def get_provider_status(*, tier: str = "standard", provider: str | None = None):
    key = provider or tier or "standard"
    provider_cls = _PROVIDERS.get(key)
    if provider_cls is None:
        raise ValueError(f"Unsupported OCR provider or tier: {key}")
    instance = _INSTANCES.get(key)
    if instance is not None and hasattr(instance, "status"):
        return instance.status()
    return {
        "provider": getattr(provider_cls, "name", key),
        "tier": getattr(provider_cls, "tier", tier),
        "installed": importlib.util.find_spec("paddleocr") is not None,
        "initialized": False,
        "version": None,
        "last_init_duration": None,
        "last_ocr_duration": None,
        "last_line_count": None,
        "last_error": None,
    }


def register_provider(key: str, provider_cls):
    _PROVIDERS[key] = provider_cls
    _INSTANCES.pop(key, None)

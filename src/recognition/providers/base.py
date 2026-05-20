from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class OCRLine:
    text: str
    confidence: float | None = None


@dataclass
class OCRProviderResult:
    provider: str
    tier: str
    profile: str
    raw_text: str
    lines: list[OCRLine] = field(default_factory=list)
    confidence: float | None = None
    debug: dict[str, Any] = field(default_factory=dict)


class OCRProvider(Protocol):
    name: str
    tier: str
    version: str | None

    def recognize(self, image_path: str, *, mode: str, options: dict[str, Any]) -> OCRProviderResult:
        ...

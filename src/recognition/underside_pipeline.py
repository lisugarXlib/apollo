from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .providers.base import OCRProviderResult

COUNTRY_ALIASES = {
    "china": "China",
    "hong kong": "Hong Kong",
    "india": "India",
    "indonesia": "Indonesia",
    "malaysia": "Malaysia",
    "mexico": "Mexico",
    "thailand": "Thailand",
    "usa": "USA",
    "u.s.a": "USA",
    "u.s.a.": "USA",
    "vietnam": "Vietnam",
}
NOISE_WORDS = {
    "mattel", "inc", "made", "in", "copyright", "all", "rights", "reserved",
    "hot", "wheels", "china", "hong", "kong", "india", "indonesia",
    "malaysia", "mexico", "thailand", "usa", "vietnam",
}
MODEL_HINT_WORDS = {
    "bel", "benz", "bone", "chevy", "dodge", "ford", "honda", "mercedes",
    "porsche", "shaker", "tractor", "truck", "unimog",
}
LEGAL_CODE_RE = re.compile(r"^(?:\d{3,4}|MJ|MI|NL|NI|NO|NO\.?|1|I|L|\.|,|\s)+$", re.IGNORECASE)
SKU_RE = re.compile(r"\b(?:[A-Z0-9]{5}-[A-Z0-9]{4,6}|[A-Z]{3}\d{2})\b")
BASE_CODE_RE = re.compile(r"\b[A-Z]{1,2}\d{1,2}[A-Z]?\b")
YEAR_RE = re.compile(r"\b(19[6-9]\d|20[0-4]\d)\b")


@dataclass
class ModelCandidate:
    text: str
    score: float
    source_lines: list[str]
    reasons: list[str] = field(default_factory=list)


@dataclass
class ExtractedEvidence:
    provider: str
    tier: str
    profile: str
    raw_text: str
    confidence: float | None
    model_candidates: list[ModelCandidate]
    product_code: str | None
    base_code: str | None
    country: str | None
    copyright_year: str | None
    raw_tokens: list[str]
    debug: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["model_candidates"] = [asdict(candidate) for candidate in self.model_candidates]
        return data


def build_evidence(provider_result: OCRProviderResult) -> ExtractedEvidence:
    normalized = normalize_ocr_text(provider_result.raw_text)
    tokens = tokenize(normalized)
    lowered = normalized.lower()

    country = None
    for needle, canonical in COUNTRY_ALIASES.items():
        if re.search(rf"\b{re.escape(needle)}\b", lowered):
            country = canonical
            break

    year_match = YEAR_RE.search(normalized)
    product_match = SKU_RE.search(normalized.upper())
    base_code = None
    for match in BASE_CODE_RE.finditer(normalized.upper()):
        candidate = match.group(0)
        if candidate not in {"NO1", "O1"} and not candidate.startswith(("19", "20")):
            base_code = candidate
            break

    return ExtractedEvidence(
        provider=provider_result.provider,
        tier=provider_result.tier,
        profile=provider_result.profile,
        raw_text=normalized,
        confidence=provider_result.confidence,
        model_candidates=extract_model_candidates(normalized),
        product_code=product_match.group(0) if product_match else None,
        base_code=base_code,
        country=country,
        copyright_year=year_match.group(1) if year_match else None,
        raw_tokens=tokens,
        debug=provider_result.debug,
    )


def normalize_for_match(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def normalize_ocr_text(text: str) -> str:
    lines = []
    for line in text.splitlines():
        clean = re.sub(r"[^\w\s&'./#()-]+", " ", line, flags=re.UNICODE)
        clean = re.sub(r"\s+", " ", clean).strip()
        if clean:
            lines.append(clean)
    return "\n".join(lines)


def tokenize(text: str) -> list[str]:
    return [token.upper() for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9'/-]*", text)]


def extract_model_candidates(text: str, limit: int = 5) -> list[ModelCandidate]:
    normalized = normalize_ocr_text(text)
    merge_lines = [line for line in normalized.splitlines() if is_model_candidate_line(line) or is_model_number_suffix_line(line)]
    candidate_map: dict[str, ModelCandidate] = {}
    for index, line in enumerate(merge_lines):
        if not is_model_candidate_line(line):
            continue
        add_model_candidate(candidate_map, [line])
        for window_size in (2, 3, 4):
            if index + window_size <= len(merge_lines):
                source_lines = merge_lines[index:index + window_size]
                if any(is_model_candidate_line(source_line) for source_line in source_lines):
                    add_model_candidate(candidate_map, source_lines)
    return sorted(candidate_map.values(), key=lambda candidate: candidate.score, reverse=True)[:limit]


def add_model_candidate(candidate_map: dict[str, ModelCandidate], source_lines: list[str]) -> None:
    text = join_model_lines(source_lines)
    if not text:
        return
    score, reasons = score_model_candidate(text, source_lines)
    if score <= 0:
        return
    key = normalize_for_match(text)
    existing = candidate_map.get(key)
    if existing is None or score > existing.score:
        candidate_map[key] = ModelCandidate(text=text, score=round(score, 3), source_lines=source_lines, reasons=reasons)


def join_model_lines(lines: list[str]) -> str:
    text = ""
    for raw_line in lines:
        line = clean_model_line(raw_line)
        if not line:
            continue
        if text.endswith("-"):
            text += line
        elif text:
            text += " " + line
        else:
            text = line
    return re.sub(r"\s+", " ", text).strip(" -_/")


def clean_model_line(line: str) -> str:
    line = re.sub(r"\b(?:option|hot\s*wheels|howheels|horwheels|horwheers|showhon)\b", " ", line, flags=re.IGNORECASE)
    line = SKU_RE.sub(" ", line.upper() if line.isupper() else line)
    return re.sub(r"\s+", " ", line).strip()


def is_model_candidate_line(line: str) -> bool:
    cleaned = clean_model_line(line)
    if not cleaned or is_noise_line(cleaned):
        return False
    tokens = tokenize(cleaned)
    normalized_tokens = [normalize_for_match(token) for token in tokens]
    if not tokens or not any(re.search(r"[A-Za-z]", token) for token in tokens):
        return False
    if all(token in NOISE_WORDS for token in normalized_tokens):
        return False
    if len(tokens) == 1:
        token = normalized_tokens[0]
        raw_token = tokens[0]
        if len(token) <= 2 or token in NOISE_WORDS:
            return False
        if raw_token.isupper() and not re.search(r"[\d-]", raw_token) and token not in MODEL_HINT_WORDS:
            return False
    if re.search(r"\b(?:made|mada|mado)\s*(?:in)?\b", cleaned.lower()):
        return False
    return True


def is_model_number_suffix_line(line: str) -> bool:
    cleaned = clean_model_line(line)
    return bool(cleaned and not YEAR_RE.fullmatch(cleaned) and re.fullmatch(r"\d{2,4}", cleaned))


def is_noise_line(line: str) -> bool:
    lowered = line.lower()
    normalized = normalize_for_match(line)
    upper = line.upper()
    if any(country in lowered for country in COUNTRY_ALIASES):
        return True
    if re.search(r"\b(?:made|mada|mado)\s*(?:in)?\b", lowered):
        return True
    if "mattel" in normalized:
        return True
    if re.search(r"\b(?:1186|hot\s*wheels|howheels|horwheels|horwheers|showhon|rights|reserved)\b", lowered):
        return True
    if YEAR_RE.search(line) and re.search(r"\b(?:mattel|copyright|©|16)\b", lowered):
        return True
    if SKU_RE.fullmatch(upper.strip()):
        return True
    if BASE_CODE_RE.fullmatch(upper.strip()) and not re.search(r"[a-z]", line):
        return True
    if LEGAL_CODE_RE.fullmatch(upper.strip()):
        return True
    return normalized in {"option", "inc", "mattelinc", "pos", "uicn"}


def score_model_candidate(text: str, source_lines: list[str]) -> tuple[float, list[str]]:
    tokens = tokenize(text)
    normalized_tokens = [normalize_for_match(token) for token in tokens]
    alpha_tokens = [token for token in tokens if re.search(r"[A-Za-z]", token)]
    digit_tokens = [token for token in tokens if re.search(r"\d", token)]
    reasons: list[str] = []
    score = 0.0
    if not alpha_tokens:
        return 0.0, ["no_alpha_tokens"]
    score += len(alpha_tokens) * 2.0
    reasons.append("alpha_tokens")
    if digit_tokens:
        score += min(len(digit_tokens), 2) * 0.7
        reasons.append("allows_model_numbers")
    if 2 <= len(tokens) <= 4:
        score += 4.0
        reasons.append("compact_model_phrase")
    elif len(tokens) == 1:
        score += 0.5
        reasons.append("single_word_candidate")
    else:
        score -= 1.5
        reasons.append("long_phrase_penalty")
    if any(token in MODEL_HINT_WORDS for token in normalized_tokens):
        score += 3.0
        reasons.append("known_model_word")
    if any(line.rstrip().endswith("-") for line in source_lines):
        score += 1.0
        reasons.append("hyphenated_line_merge")
    if re.search(r"\b\d{2}\s+[A-Za-z]", text):
        score += 1.0
        reasons.append("numbered_model_pattern")
    if is_noise_line(text):
        score -= 10.0
        reasons.append("noise_penalty")
    if re.search(r"\b(?:MJ|MI|NL|NI|MNL|MONL)\b", text, re.IGNORECASE):
        score -= 4.0
        reasons.append("legal_code_penalty")
    if SKU_RE.search(text.upper()):
        score -= 3.0
        reasons.append("sku_penalty")
    return score, reasons

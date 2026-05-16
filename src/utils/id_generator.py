import uuid
import re
from urllib.parse import unquote, urlsplit, urlunsplit


def normalize_id_component(value) -> str:
    if value is None:
        return ""
    normalized = re.sub(r"\s+", " ", str(value).strip())
    return normalized.lower()


def normalize_page_url(page_url: str) -> str:
    if not page_url:
        return ""
    raw = str(page_url).strip()
    parts = urlsplit(raw)
    if not parts.scheme or not parts.netloc:
        return normalize_id_component(unquote(raw.rstrip("/")))
    path = unquote(parts.path).rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, "", ""))

def generate_car_id(model_id: str, toy_number: str, year: str, color: str, tampo: str, series: str) -> str:
    """Generate a deterministic UUID v5 based on the car's unique constraints."""
    key_parts = [
        normalize_id_component(model_id),
        normalize_id_component(toy_number),
        normalize_id_component(year),
        normalize_id_component(color),
        normalize_id_component(tampo),
        normalize_id_component(series),
    ]
    unique_string = "_".join(key_parts)
    return str(uuid.uuid5(uuid.NAMESPACE_OID, unique_string))

def generate_model_id(page_url: str) -> str:
    """Generate a deterministic UUID v5 based on the model's page URL."""
    normalized_url = normalize_page_url(page_url)
    if not normalized_url:
        return ""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, normalized_url))

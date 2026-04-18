import uuid

def generate_car_id(model_id: str, toy_number: str, year: str, color: str, tampo: str, series: str) -> str:
    """Generate a deterministic UUID v5 based on the car's unique constraints."""
    # Clean dimensions falling back to empty string to ensure concatenation safety
    key_parts = [
        str(model_id or ""),
        str(toy_number or ""),
        str(year or ""),
        str(color or ""),
        str(tampo or ""),
        str(series or "")
    ]
    unique_string = "_".join(key_parts).lower()
    return str(uuid.uuid5(uuid.NAMESPACE_OID, unique_string))

def generate_model_id(page_url: str) -> str:
    """Generate a deterministic UUID v5 based on the model's page URL."""
    if not page_url:
        return ""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, page_url))

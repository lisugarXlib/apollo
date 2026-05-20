from __future__ import annotations

from fastapi import HTTPException, status


def resolve_recognition_tier(requested_tier: str | None, user, provider_override: str | None = None) -> tuple[str, str | None]:
    tier = requested_tier or "standard"
    if tier not in {"standard", "premium", "debug"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported recognition tier: {tier}")

    # Placeholder until subscription data exists. Admins may exercise premium/debug paths.
    if tier in {"premium", "debug"} and getattr(user, "role", None) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Recognition tier '{tier}' requires an upgraded subscription")

    if provider_override and getattr(user, "role", None) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider override is restricted to admins")

    if tier == "premium":
        # No premium provider exists yet; keep the contract explicit and deterministic.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Premium recognition provider is not configured")

    return tier, provider_override

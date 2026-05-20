from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy.orm import joinedload
from sqlalchemy.orm import Session

from .. import models
from .underside_pipeline import ExtractedEvidence, normalize_for_match


@dataclass
class CandidateMatch:
    car_id: str
    model_id: str | None
    name: str
    year: str | None
    toy_number: str | None
    score: float
    evidence: dict[str, Any]


def match_candidates(db: Session, evidence: ExtractedEvidence, limit: int = 5) -> list[CandidateMatch]:
    cars = db.query(models.HotWheelsCar).options(joinedload(models.HotWheelsCar.model)).filter(
        models.HotWheelsCar.is_deprecated == False,
        models.HotWheelsCar.is_archived == False,
    ).all()
    matches: list[CandidateMatch] = []
    for car in cars:
        match = score_car(car, evidence)
        if match.score > 0.2:
            matches.append(match)
    return sorted(matches, key=lambda item: item.score, reverse=True)[:limit]


def score_car(car: models.HotWheelsCar, evidence: ExtractedEvidence) -> CandidateMatch:
    best_model_score = 0.0
    best_model_candidate = None
    for rank, candidate in enumerate(evidence.model_candidates):
        candidate_score = similarity(candidate.text, car.name)
        rank_bonus = max(0.0, 0.05 - (rank * 0.01))
        combined = min(1.0, candidate_score + rank_bonus)
        if combined > best_model_score:
            best_model_score = combined
            best_model_candidate = candidate.text

    product_score = similarity(evidence.product_code, car.toy_number)
    base_score = similarity(evidence.base_code, car.base_num)
    country_match = bool(evidence.country and car.country and normalize_for_match(evidence.country) == normalize_for_match(car.country))
    model_first_year = car.model.first_year if car.model else None
    model_first_year_match = bool(
        evidence.copyright_year
        and model_first_year
        and normalize_for_match(evidence.copyright_year) == normalize_for_match(model_first_year)
    )

    score = (
        best_model_score * 0.58
        + product_score * 0.25
        + base_score * 0.08
        + (0.05 if country_match else 0.0)
        + (0.04 if model_first_year_match else 0.0)
    )
    return CandidateMatch(
        car_id=car.id,
        model_id=car.model_id,
        name=car.name,
        year=car.year,
        toy_number=car.toy_number,
        score=round(min(score, 1.0), 4),
        evidence={
            "model_name_fuzzy": round(best_model_score, 4),
            "matched_model_candidate": best_model_candidate,
            "product_code_fuzzy": round(product_score, 4),
            "base_code_fuzzy": round(base_score, 4),
            "country_match": country_match,
            "copyright_year": evidence.copyright_year,
            "matched_model_first_year": model_first_year,
            "model_first_year_match": model_first_year_match,
            "release_year_used": False,
        },
    )


def similarity(left: str | None, right: str | None) -> float:
    left_norm = normalize_for_match(left)
    right_norm = normalize_for_match(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    return SequenceMatcher(None, left_norm, right_norm).ratio()

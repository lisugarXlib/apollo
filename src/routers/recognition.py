from __future__ import annotations

import json
import logging
import os
import time
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from .. import auth, models, schemas, storage
from ..database import get_db
from ..recognition import ocr_worker
from ..recognition.candidate_matcher import match_candidates
from ..recognition.tier_policy import resolve_recognition_tier

router = APIRouter(prefix="/recognition", tags=["recognition"])
logger = logging.getLogger("apollo.recognition.api")

MAX_IMAGE_SIZE = 8 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


@router.get("/health")
def recognition_health(tier: str = "standard", provider: Optional[str] = None):
    status_data = ocr_worker.get_status(tier=tier, provider=provider)
    logger.info("Recognition health requested tier=%s provider=%s status=%s", tier, provider, status_data)
    return status_data


@router.post("/underside", response_model=schemas.RecognitionJobResult, status_code=status.HTTP_201_CREATED)
def recognize_underside(
    file: UploadFile = File(...),
    tier: str = Form("standard"),
    provider: Optional[str] = Form(None),
    debug: bool = Form(False),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    request_started = time.perf_counter()
    logger.info(
        "Recognition request received user_id=%s tier=%s provider=%s debug=%s content_type=%s size=%s",
        current_user.id,
        tier,
        provider,
        debug,
        file.content_type,
        file.size,
    )
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid image type")
    if file.size is not None and file.size > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File too large")

    resolved_tier, resolved_provider = resolve_recognition_tier(tier, current_user, provider)
    backend = storage.get_storage_backend()
    rel_path = backend.save_file(file, sub_dir=f"recognition/{current_user.id}")
    logger.info("Recognition image saved user_id=%s rel_path=%s", current_user.id, rel_path)

    job = models.RecognitionJob(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        mode="underside",
        requested_tier=tier,
        resolved_tier=resolved_tier,
        provider=resolved_provider or "paddleocr",
        status="running",
        image_path=rel_path,
        started_at=datetime.utcnow(),
    )
    db.add(job)
    db.flush()
    logger.info("Recognition job created job_id=%s user_id=%s resolved_tier=%s provider=%s", job.id, current_user.id, resolved_tier, resolved_provider or "paddleocr")

    try:
        abs_path = resolve_storage_path(backend, rel_path)
        logger.info("Recognition OCR starting job_id=%s abs_path=%s", job.id, abs_path)
        evidence = ocr_worker.run_underside_recognition(
            abs_path,
            tier=resolved_tier,
            provider=resolved_provider,
            debug=debug,
        )
        logger.info("Recognition OCR finished job_id=%s provider=%s raw_text_length=%s", job.id, evidence.provider, len(evidence.raw_text or ""))
        provider_version = getattr(ocr_worker.get_provider(tier=resolved_tier, provider=resolved_provider), "version", None)
        job.provider = evidence.provider
        job.resolved_tier = evidence.tier
        job.provider_version = provider_version
        job.status = "succeeded"
        job.finished_at = datetime.utcnow()

        fields = evidence.to_dict()
        result = models.RecognitionResult(
            id=str(uuid.uuid4()),
            job_id=job.id,
            provider=evidence.provider,
            tier=evidence.tier,
            profile=evidence.profile,
            raw_text=evidence.raw_text,
            fields_json=json.dumps(fields, ensure_ascii=False),
            model_candidates_json=json.dumps(fields["model_candidates"], ensure_ascii=False),
            debug_json=json.dumps(evidence.debug, ensure_ascii=False),
        )
        db.add(result)

        match_started = time.perf_counter()
        matches = match_candidates(db, evidence)
        logger.info("Recognition candidate matching finished job_id=%s duration=%.3fs candidate_count=%s", job.id, time.perf_counter() - match_started, len(matches))
        for rank, match in enumerate(matches, start=1):
            db.add(models.RecognitionCandidate(
                id=str(uuid.uuid4()),
                job_id=job.id,
                car_id=match.car_id,
                rank=rank,
                score=match.score,
                evidence_json=json.dumps(match.evidence, ensure_ascii=False),
            ))

        db.commit()
        logger.info("Recognition job succeeded job_id=%s total_duration=%.3fs", job.id, time.perf_counter() - request_started)
        return build_job_response(db, job.id)
    except Exception as exc:
        logger.exception("Recognition job failed job_id=%s", job.id)
        job.status = "failed"
        job.error_message = str(exc)
        job.finished_at = datetime.utcnow()
        db.commit()
        logger.info("Recognition failed response committed job_id=%s total_duration=%.3fs", job.id, time.perf_counter() - request_started)
        return build_job_response(db, job.id)


@router.get("/jobs/{job_id}", response_model=schemas.RecognitionJobResult)
def get_recognition_job(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    job = get_job_or_404(db, job_id)
    ensure_job_access(job, current_user)
    return build_job_response(db, job.id)


@router.post("/jobs/{job_id}/confirm", response_model=schemas.RecognitionJobResult)
def confirm_recognition_job(
    job_id: str,
    payload: schemas.RecognitionConfirmRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    job = get_job_or_404(db, job_id)
    ensure_job_access(job, current_user)
    car = db.query(models.HotWheelsCar).filter(
        models.HotWheelsCar.id == payload.car_id,
        models.HotWheelsCar.is_archived == False,
        models.HotWheelsCar.is_deprecated == False,
    ).first()
    if not car:
        raise HTTPException(status_code=404, detail="Car not found")
    action = payload.action or "confirm_only"
    if action not in {"confirm_only", "add_to_garage"}:
        raise HTTPException(status_code=400, detail="Unsupported confirmation action")

    db.add(models.RecognitionFeedback(
        id=str(uuid.uuid4()),
        job_id=job.id,
        user_id=current_user.id,
        selected_car_id=car.id,
        action=action,
    ))

    if action == "add_to_garage":
        garage_payload = payload.garage_payload or {}
        db.add(models.UserGarage(
            id=str(uuid.uuid4()),
            user_id=current_user.id,
            car_id=car.id,
            quantity=int(garage_payload.get("quantity", 1)),
            condition=garage_payload.get("condition"),
            notes=garage_payload.get("notes"),
        ))

    db.commit()
    return build_job_response(db, job.id)


def resolve_storage_path(backend, rel_path: str) -> str:
    base_path = getattr(backend, "base_path", None)
    if base_path:
        return os.path.join(base_path, rel_path)
    return rel_path


def get_job_or_404(db: Session, job_id: str) -> models.RecognitionJob:
    job = db.query(models.RecognitionJob).filter(models.RecognitionJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Recognition job not found")
    return job


def ensure_job_access(job: models.RecognitionJob, user: models.User) -> None:
    if job.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to access this recognition job")


def build_job_response(db: Session, job_id: str) -> schemas.RecognitionJobResult:
    job = get_job_or_404(db, job_id)
    result = db.query(models.RecognitionResult).filter(models.RecognitionResult.job_id == job.id).first()
    candidates = db.query(models.RecognitionCandidate).filter(
        models.RecognitionCandidate.job_id == job.id
    ).order_by(models.RecognitionCandidate.rank.asc()).all()

    ocr = None
    if result and result.fields_json:
        fields = json.loads(result.fields_json)
        ocr = schemas.RecognitionOCRResult(
            provider=result.provider,
            tier=result.tier,
            profile=result.profile,
            raw_text=result.raw_text,
            confidence=fields.get("confidence"),
            model_candidates=fields.get("model_candidates", []),
            product_code=fields.get("product_code"),
            base_code=fields.get("base_code"),
            country=fields.get("country"),
            copyright_year=fields.get("copyright_year"),
            raw_tokens=fields.get("raw_tokens", []),
        )

    candidate_results = []
    for candidate in candidates:
        car = candidate.car
        candidate_results.append(schemas.RecognitionCandidateResult(
            car_id=candidate.car_id,
            model_id=car.model_id if car else None,
            name=car.name if car else "",
            series=car.series if car else None,
            year=car.year if car else None,
            toy_number=car.toy_number if car else None,
            color=car.color if car else None,
            tampo=car.tampo if car else None,
            base_num=car.base_num if car else None,
            image_url=schemas.HotWheelsCar.model_validate(car).image_url if car else None,
            score=candidate.score,
            evidence=json.loads(candidate.evidence_json or "{}"),
        ))

    return schemas.RecognitionJobResult(
        job_id=job.id,
        status=job.status,
        mode=job.mode,
        requested_tier=job.requested_tier,
        resolved_tier=job.resolved_tier,
        provider=job.provider,
        provider_version=job.provider_version,
        ocr=ocr,
        candidates=candidate_results,
        error_message=job.error_message,
    )

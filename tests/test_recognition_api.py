import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src import auth, models
from src.database import Base, get_db
from src.main import app
from src.recognition.underside_pipeline import ExtractedEvidence, ModelCandidate
from src.routers import recognition as recognition_router


SQLALCHEMY_DATABASE_URL = "sqlite:///./test_recognition.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_db(monkeypatch):
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(recognition_router.ocr_worker, "run_underside_recognition", fake_recognition)
    monkeypatch.setattr(recognition_router.ocr_worker, "get_provider", lambda **_: FakeProvider())
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


class FakeProvider:
    version = "test-provider"
    name = "paddleocr"
    tier = "standard"

    def status(self):
        return {
            "provider": self.name,
            "tier": self.tier,
            "installed": True,
            "initialized": True,
            "version": self.version,
            "last_init_duration": 1.2,
            "last_ocr_duration": 0.4,
            "last_line_count": 7,
            "last_error": None,
        }


def fake_recognition(image_path, *, tier="standard", provider=None, debug=False):
    return ExtractedEvidence(
        provider=provider or "paddleocr",
        tier=tier,
        profile="original",
        raw_text="Mercedes-\nBenz\nFVB55\nmade in Malaysia\nUnimog\n1300\n2018 Mattel",
        confidence=0.93,
        model_candidates=[
            ModelCandidate(
                text="Mercedes-Benz Unimog 1300",
                score=12.7,
                source_lines=["Mercedes-", "Benz", "Unimog", "1300"],
                reasons=["hyphenated_line_merge", "known_model_word"],
            )
        ],
        product_code="FVB55",
        base_code=None,
        country="Malaysia",
        copyright_year="2018",
        raw_tokens=["MERCEDES-", "BENZ", "FVB55", "MALAYSIA", "UNIMOG", "1300", "2018"],
    )


def fake_32_ford_recognition(image_path, *, tier="standard", provider=None, debug=False):
    return ExtractedEvidence(
        provider=provider or "paddleocr",
        tier=tier,
        profile="original",
        raw_text="'32 Ford\n1997 Mattel\nmade in Malaysia",
        confidence=0.91,
        model_candidates=[
            ModelCandidate(
                text="'32 Ford",
                score=9.2,
                source_lines=["'32 Ford"],
                reasons=["known_model_word"],
            )
        ],
        product_code=None,
        base_code=None,
        country="Malaysia",
        copyright_year="1997",
        raw_tokens=["32", "FORD", "1997", "MALAYSIA"],
    )


def create_test_user(email, role="user"):
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email=email, role=role, is_active=True, is_email_verified=True)
    db.add(user)
    db.commit()
    db.close()
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id


def seed_catalog():
    db = TestingSessionLocal()
    model = models.HotWheelsModel(id="model-unimog", name="Mercedes-Benz Unimog 1300")
    target = models.HotWheelsCar(
        id="car-unimog",
        model_id=model.id,
        name="Mercedes-Benz Unimog 1300",
        toy_number="FYB55",
        year="2018",
        series="HW Metro",
        color="Red",
        tampo="Fire rescue graphics",
        base_num="P08",
        country="Malaysia",
        image_url="catalog/unimog.jpg",
    )
    other = models.HotWheelsCar(id="car-other", name="Bone Shaker", toy_number="HKG50", year="2022")
    db.add(model)
    db.add(target)
    db.add(other)
    db.commit()
    db.close()


def seed_year_semantics_catalog():
    db = TestingSessionLocal()
    first_year_model = models.HotWheelsModel(id="model-32-ford-original", name="'32 Ford", first_year="1997")
    later_model = models.HotWheelsModel(id="model-32-ford-later", name="'32 Ford", first_year="2010")
    first_year_match = models.HotWheelsCar(
        id="car-first-year-match",
        model_id=first_year_model.id,
        name="'32 Ford",
        year="2020",
        country="Malaysia",
    )
    misleading_release_year = models.HotWheelsCar(
        id="car-release-year-only",
        model_id=later_model.id,
        name="'32 Ford",
        year="1997",
        country="Malaysia",
    )
    db.add_all([first_year_model, later_model, first_year_match, misleading_release_year])
    db.commit()
    db.close()


def image_file():
    return {"file": ("bottom.jpg", b"fake image bytes", "image/jpeg")}


def test_recognize_underside_returns_ocr_evidence_and_candidates():
    token, _ = create_test_user("recognition@example.com")
    seed_catalog()

    resp = client.post(
        "/recognition/underside",
        files=image_file(),
        data={"tier": "standard"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "succeeded"
    assert data["provider"] == "paddleocr"
    assert data["requested_tier"] == "standard"
    assert data["ocr"]["model_candidates"][0]["text"] == "Mercedes-Benz Unimog 1300"
    assert data["ocr"]["product_code"] == "FVB55"
    assert data["candidates"][0]["car_id"] == "car-unimog"
    assert data["candidates"][0]["series"] == "HW Metro"
    assert data["candidates"][0]["color"] == "Red"
    assert data["candidates"][0]["tampo"] == "Fire rescue graphics"
    assert data["candidates"][0]["base_num"] == "P08"
    assert data["candidates"][0]["image_url"]
    assert data["candidates"][0]["evidence"]["product_code_fuzzy"] > 0.7


def test_recognition_health_reports_provider_status():
    resp = client.get("/recognition/health")

    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "paddleocr"
    assert data["tier"] == "standard"
    assert data["installed"] is True
    assert data["initialized"] is True
    assert data["version"] == "test-provider"
    assert data["last_line_count"] == 7


def test_get_recognition_job_enforces_ownership():
    token, _ = create_test_user("owner@example.com")
    other_token, _ = create_test_user("other@example.com")
    seed_catalog()
    create_resp = client.post(
        "/recognition/underside",
        files=image_file(),
        headers={"Authorization": f"Bearer {token}"},
    )
    job_id = create_resp.json()["job_id"]

    own_resp = client.get(f"/recognition/jobs/{job_id}", headers={"Authorization": f"Bearer {token}"})
    other_resp = client.get(f"/recognition/jobs/{job_id}", headers={"Authorization": f"Bearer {other_token}"})

    assert own_resp.status_code == 200
    assert other_resp.status_code == 403


def test_premium_tier_requires_upgrade_for_normal_user():
    token, _ = create_test_user("premium@example.com")

    resp = client.post(
        "/recognition/underside",
        files=image_file(),
        data={"tier": "premium"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 403


def test_admin_can_request_debug_tier():
    token, _ = create_test_user("debug@example.com", role="admin")
    seed_catalog()

    resp = client.post(
        "/recognition/underside",
        files=image_file(),
        data={"tier": "debug", "debug": "true"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "succeeded"
    assert data["resolved_tier"] == "debug"
    assert data["ocr"]["tier"] == "debug"


def test_copyright_year_matches_model_first_year_not_release_year(monkeypatch):
    token, _ = create_test_user("year-semantics@example.com")
    seed_year_semantics_catalog()
    monkeypatch.setattr(recognition_router.ocr_worker, "run_underside_recognition", fake_32_ford_recognition)

    resp = client.post(
        "/recognition/underside",
        files=image_file(),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["ocr"]["copyright_year"] == "1997"
    assert data["candidates"][0]["car_id"] == "car-first-year-match"
    evidence = data["candidates"][0]["evidence"]
    assert evidence["model_first_year_match"] is True
    assert evidence["matched_model_first_year"] == "1997"
    assert evidence["release_year_used"] is False
    assert "year_evidence" not in evidence


def test_confirm_recognition_feedback_and_add_to_garage():
    token, user_id = create_test_user("confirm@example.com")
    seed_catalog()
    create_resp = client.post(
        "/recognition/underside",
        files=image_file(),
        headers={"Authorization": f"Bearer {token}"},
    )
    job_id = create_resp.json()["job_id"]

    resp = client.post(
        f"/recognition/jobs/{job_id}/confirm",
        json={"car_id": "car-unimog", "action": "add_to_garage", "garage_payload": {"quantity": 1, "condition": "loose"}},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    db = TestingSessionLocal()
    try:
        assert db.query(models.RecognitionFeedback).filter_by(job_id=job_id, selected_car_id="car-unimog").count() == 1
        assert db.query(models.UserGarage).filter_by(user_id=user_id, car_id="car-unimog").count() == 1
    finally:
        db.close()

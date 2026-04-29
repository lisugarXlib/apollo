"""
[H-13] Integration tests for GET /garage/model-completion

Scenarios:
1. Partial ownership: owned_count and percentage are correctly calculated,
   each car has the correct `owned` flag.
2. Full ownership: percentage == 100.0, all cars have owned == True.
3. Zero ownership: owned_count == 0, percentage == 0.0.
4. Invalid model_id: 404 is returned.
5. Unauthenticated request: 401 is returned.
"""

import pytest
import uuid
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.database import Base, get_db
from src import models, auth

# ---------------------------------------------------------------------------
# Test DB setup (SQLite in-memory)
# ---------------------------------------------------------------------------
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_model_completion.db"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_user(email: str, role: str = "user"):
    """Insert a verified user and return (token, user_id)."""
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(
        id=user_id,
        email=email,
        role=role,
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    db.commit()
    db.close()
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id


def _make_model(name: str = "Deora III") -> str:
    """Insert a HotWheelsModel and return its id."""
    db = TestingSessionLocal()
    model_id = str(uuid.uuid4())
    hw_model = models.HotWheelsModel(id=model_id, name=name)
    db.add(hw_model)
    db.commit()
    db.close()
    return model_id


def _make_car(model_id: str, name: str, year: str = "2020",
              color: str = "Red", series: str = "HW Turbos") -> str:
    """Insert a HotWheelsCar linked to a model and return its id."""
    db = TestingSessionLocal()
    car_id = str(uuid.uuid4())
    car = models.HotWheelsCar(
        id=car_id,
        model_id=model_id,
        name=name,
        year=year,
        color=color,
        series=series,
    )
    db.add(car)
    db.commit()
    db.close()
    return car_id


def _add_to_garage(token: str, car_id: str):
    resp = client.post(
        "/garage/",
        json={"car_id": car_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, f"Failed to add to garage: {resp.json()}"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_model_completion_partial_ownership():
    """Scenario 1: user owns 1 out of 3 variants."""
    token, _ = _make_user("partial@example.com")
    model_id = _make_model("Deora III")

    car_ids = [
        _make_car(model_id, "Deora III", year="2020", color="Red"),
        _make_car(model_id, "Deora III", year="2021", color="Blue"),
        _make_car(model_id, "Deora III", year="2022", color="Green"),
    ]

    # User owns only the first car
    _add_to_garage(token, car_ids[0])

    resp = client.get(
        "/garage/model-completion",
        params={"model_id": model_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["model_id"] == model_id
    assert data["model_name"] == "Deora III"
    assert data["total_in_model"] == 3
    assert data["owned_count"] == 1
    assert data["percentage"] == pytest.approx(33.33, abs=0.1)
    assert len(data["cars"]) == 3

    owned_flags = {c["id"]: c["owned"] for c in data["cars"]}
    assert owned_flags[car_ids[0]] is True
    assert owned_flags[car_ids[1]] is False
    assert owned_flags[car_ids[2]] is False


def test_model_completion_full_ownership():
    """Scenario 2: user owns all variants → 100%."""
    token, _ = _make_user("full@example.com")
    model_id = _make_model("Bone Shaker")

    car_ids = [
        _make_car(model_id, "Bone Shaker", year="2019", color="Black"),
        _make_car(model_id, "Bone Shaker", year="2020", color="Gold"),
    ]

    for cid in car_ids:
        _add_to_garage(token, cid)

    resp = client.get(
        "/garage/model-completion",
        params={"model_id": model_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["owned_count"] == 2
    assert data["total_in_model"] == 2
    assert data["percentage"] == 100.0
    assert all(c["owned"] is True for c in data["cars"])


def test_model_completion_zero_ownership():
    """Scenario 3: user owns none → 0%."""
    token, _ = _make_user("zero@example.com")
    model_id = _make_model("Twin Mill")

    _make_car(model_id, "Twin Mill", year="2021", color="Orange")
    _make_car(model_id, "Twin Mill", year="2022", color="Purple")

    resp = client.get(
        "/garage/model-completion",
        params={"model_id": model_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["owned_count"] == 0
    assert data["total_in_model"] == 2
    assert data["percentage"] == 0.0
    assert all(c["owned"] is False for c in data["cars"])


def test_model_completion_invalid_model_id():
    """Scenario 4: non-existent model_id → 404."""
    token, _ = _make_user("invalid@example.com")

    resp = client.get(
        "/garage/model-completion",
        params={"model_id": "does-not-exist"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404
    assert "Model not found" in resp.json()["detail"]


def test_model_completion_unauthenticated():
    """Scenario 5: no token → 401."""
    model_id = _make_model("Hot Bird")

    resp = client.get(
        "/garage/model-completion",
        params={"model_id": model_id},
    )
    assert resp.status_code == 401

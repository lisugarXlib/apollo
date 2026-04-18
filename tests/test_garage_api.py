import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_garage.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

# app.dependency_overrides[get_db] = override_get_db # Moved to fixture
client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()

def create_test_user(email, role="user"):
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email=email, role=role, is_active=True, is_email_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()
    
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id

def create_test_car(car_id="car1"):
    db = TestingSessionLocal()
    car = models.HotWheelsCar(id=car_id, name="Test Car", year="2023")
    db.add(car)
    db.commit()
    db.close()
    return car_id

def test_add_to_garage_success():
    """Test adding a car to garage."""
    token, user_id = create_test_user("garage@example.com")
    car_id = create_test_car()
    
    resp = client.post(
        "/garage/",
        json={"car_id": car_id, "quantity": 2, "condition": "Mint"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 201
    assert resp.json()["car_id"] == car_id
    assert resp.json()["quantity"] == 2
    assert resp.json()["user_id"] == user_id

def test_add_to_garage_invalid_car():
    """Test adding a non-existent car fails."""
    token, _ = create_test_user("badcar@example.com")
    resp = client.post(
        "/garage/",
        json={"car_id": "nonexistent", "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 404
    assert "Car not found" in resp.json()["detail"]

def test_read_garage_me():
    """Test fetching all garage items for current user."""
    token, user_id = create_test_user("list@example.com")
    car_id = create_test_car()
    
    # Add one item
    client.post(
        "/garage/",
        json={"car_id": car_id, "quantity": 3},
        headers={"Authorization": f"Bearer {token}"}
    )
    
    resp = client.get("/garage/", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["car_id"] == car_id
    assert resp.json()[0]["quantity"] == 3

def test_update_garage_item_self():
    """Test user can update their own garage item."""
    token, user_id = create_test_user("update_g@example.com")
    car_id = create_test_car()
    
    add_resp = client.post(
        "/garage/",
        json={"car_id": car_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )
    item_id = add_resp.json()["id"]
    
    resp = client.put(
        f"/garage/{item_id}",
        json={"quantity": 5, "notes": "Upgraded version"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["quantity"] == 5
    assert resp.json()["notes"] == "Upgraded version"

def test_access_garage_item_permissions():
    """Test multi-user permission boundaries for garage items."""
    token1, _ = create_test_user("user1_g@example.com")
    token2, _ = create_test_user("user2_g@example.com")
    admin_token, _ = create_test_user("admin_g@example.com", role="admin")
    car_id = create_test_car()
    
    # User 1 adds item
    add_resp = client.post(
        "/garage/",
        json={"car_id": car_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token1}"}
    )
    item_id = add_resp.json()["id"]
    
    # 1. User 2 tries to read it -> 403
    resp = client.get(f"/garage/{item_id}", headers={"Authorization": f"Bearer {token2}"})
    assert resp.status_code == 403
    
    # 2. Admin tries to read it -> 200
    resp = client.get(f"/garage/{item_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 200
    
    # 3. User 2 tries to delete it -> 403
    resp = client.delete(f"/garage/{item_id}", headers={"Authorization": f"Bearer {token2}"})
    assert resp.status_code == 403
    
    # 4. Admin tries to delete it -> 204
    resp = client.delete(f"/garage/{item_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 204

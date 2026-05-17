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

def create_test_car(car_id="car1", name="Test Car", year="2023", series="HW Turbos"):
    db = TestingSessionLocal()
    car = models.HotWheelsCar(id=car_id, name=name, year=year, series=series)
    db.add(car)
    db.commit()
    db.close()
    return car_id

def test_add_to_garage_success():
    """Test adding a car to garage with storage_location."""
    token, user_id = create_test_user("garage@example.com")
    car_id = create_test_car()
    
    resp = client.post(
        "/garage",
        json={"car_id": car_id, "quantity": 2, "condition": "Mint", "storage_location": "Box 1"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 201
    assert resp.json()["car_id"] == car_id
    assert resp.json()["quantity"] == 2
    assert resp.json()["storage_location"] == "Box 1"
    assert resp.json()["user_id"] == user_id

def test_garage_summary_and_completion():
    """Test the summary and series completion statistics."""
    token, user_id = create_test_user("stats@example.com")
    
    # Create 3 cars in 2 series
    c1 = create_test_car("c1", "Car 1", "2020", "HW Turbos")
    c2 = create_test_car("c2", "Car 2", "2021", "HW Turbos")
    c3 = create_test_car("c3", "Car 3", "2020", "J-Imports")
    
    # User owns 2/2 of HW Turbos and 0/1 of J-Imports
    client.post("/garage", json={"car_id": c1, "quantity": 1}, headers={"Authorization": f"Bearer {token}"})
    client.post("/garage", json={"car_id": c2, "quantity": 5}, headers={"Authorization": f"Bearer {token}"})
    
    # 1. Test Summary
    summary_resp = client.get("/garage/summary", headers={"Authorization": f"Bearer {token}"})
    assert summary_resp.status_code == 200
    data = summary_resp.json()
    assert data["total_cars"] == 6 # 1 + 5
    assert data["unique_casts"] == 2
    assert data["top_year"] in ["2020", "2021"] # Both appear once as unique casts, but 2021 has more total quantity
    
    # 2. Test Completion
    comp_resp = client.get("/garage/series-completion", headers={"Authorization": f"Bearer {token}"})
    assert comp_resp.status_code == 200
    comp_data = comp_resp.json()
    
    # Should see HW Turbos
    turbos = next(x for x in comp_data if x["series"] == "HW Turbos")
    assert turbos["owned_count"] == 2
    assert turbos["total_in_series"] == 2
    assert turbos["percentage"] == 100.0
    
    # Should NOT see J-Imports (not owned at all) or should see with 0% depending on implementation
    # Current implementation only returns series where the user owns at least one car
    assert not any(x for x in comp_data if x["series"] == "J-Imports")

def test_add_to_garage_invalid_car():
    """Test adding a non-existent car fails."""
    token, _ = create_test_user("badcar@example.com")
    resp = client.post(
        "/garage",
        json={"car_id": "nonexistent", "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 404
    assert "Car not found" in resp.json()["detail"]

def test_add_to_garage_rejects_archived_car_but_existing_reference_reads():
    token, user_id = create_test_user("archived_garage@example.com")
    db = TestingSessionLocal()
    db.add(models.HotWheelsCar(id="archived-car", name="Archived Car", is_archived=True))
    db.add(models.UserGarage(id="existing-garage", user_id=user_id, car_id="archived-car", quantity=1))
    db.commit()
    db.close()

    add_resp = client.post(
        "/garage",
        json={"car_id": "archived-car", "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert add_resp.status_code == 404

    list_resp = client.get("/garage", headers={"Authorization": f"Bearer {token}"})
    assert list_resp.status_code == 200
    assert list_resp.json()[0]["car_id"] == "archived-car"

def test_read_garage_me():
    """Test fetching all garage items for current user."""
    token, user_id = create_test_user("list@example.com")
    car_id = create_test_car()
    
    # Add one item
    client.post(
        "/garage",
        json={"car_id": car_id, "quantity": 3},
        headers={"Authorization": f"Bearer {token}"}
    )
    
    resp = client.get("/garage", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["car_id"] == car_id
    assert resp.json()[0]["quantity"] == 3

def test_update_garage_item_self():
    """Test user can update their own garage item."""
    token, user_id = create_test_user("update_g@example.com")
    car_id = create_test_car()
    
    add_resp = client.post(
        "/garage",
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
        "/garage",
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

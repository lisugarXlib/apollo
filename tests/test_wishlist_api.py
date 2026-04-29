import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_wishlist_filter.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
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

def create_test_car(car_id, name, year, series, color):
    db = TestingSessionLocal()
    car = models.HotWheelsCar(id=car_id, name=name, year=year, series=series, color=color)
    db.add(car)
    db.commit()
    db.close()
    return car_id

def test_wishlist_filtering():
    token, user_id = create_test_user("wishlist_filter@example.com")
    
    # Create cars
    c1 = create_test_car("c1", "Mustang", "1967", "Muscle Cars", "Red")
    c2 = create_test_car("c2", "Camaro", "1969", "Muscle Cars", "Blue")
    c3 = create_test_car("c3", "Civic", "2020", "J-Imports", "White")
    
    # Add to wishlist
    client.post("/wishlist/", json={"car_id": c1}, headers={"Authorization": f"Bearer {token}"})
    client.post("/wishlist/", json={"car_id": c2}, headers={"Authorization": f"Bearer {token}"})
    client.post("/wishlist/", json={"car_id": c3}, headers={"Authorization": f"Bearer {token}"})
    
    # 1. Test filtering by name
    resp = client.get("/wishlist/?name=Mustang", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["car"]["name"] == "Mustang"
    
    # 2. Test filtering by year
    resp = client.get("/wishlist/?year=1969", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["car"]["year"] == "1969"
    
    # 3. Test filtering by series
    resp = client.get("/wishlist/?series=Muscle Cars", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    
    # 4. Test filtering by color
    resp = client.get("/wishlist/?color=White", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["car"]["color"] == "White"

    # 5. Test multiple filters
    resp = client.get("/wishlist/?series=Muscle Cars&color=Red", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["car"]["name"] == "Mustang"

    # 6. Test sorting by name
    resp = client.get("/wishlist/?sort_by=name&order=asc", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["car"]["name"] == "Camaro"
    assert data[1]["car"]["name"] == "Civic"
    assert data[2]["car"]["name"] == "Mustang"

    # 7. Test sorting by year
    resp = client.get("/wishlist/?sort_by=year&order=desc", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["car"]["year"] == "2020"
    assert data[1]["car"]["year"] == "1969"
    assert data[2]["car"]["year"] == "1967"

    # 8. Test filter options
    resp = client.get("/wishlist/filter-options", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert "Mustang" in data["names"]
    assert "1967" in data["years"]
    assert "Muscle Cars" in data["series"]
    assert "Red" in data["colors"]
    assert len(data["names"]) == 3

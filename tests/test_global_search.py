import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

# Test Database setup
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_search.db"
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

def create_test_user(email="searcher@example.com"):
    user_id = str(uuid.uuid4())
    db = TestingSessionLocal()
    user = models.User(id=user_id, email=email, is_active=True, is_email_verified=True)
    db.add(user)
    db.commit()
    db.close()
    token = auth.create_access_token({"sub": user_id, "role": "user"})
    return token

def seed_cars():
    db = TestingSessionLocal()
    cars = [
        models.HotWheelsCar(id="c1", name="Custom Camaro", year="1968", series="Original 16", toy_number="1234"),
        models.HotWheelsCar(id="c2", name="Twin Mill", year="1969", series="Original 16", toy_number="1235"),
        models.HotWheelsCar(id="c3", name="Bone Shaker", year="2006", series="First Editions", toy_number="J25"),
        models.HotWheelsCar(id="c4", name="Rodger Dodger", year="1974", series="Flying Colors", toy_number="7640"),
        models.HotWheelsCar(id="c5", name="Deora II", year="2000", series="First Editions", toy_number="2000-1"),
    ]
    db.add_all(cars)
    db.commit()
    db.close()

def test_search_by_name():
    token = create_test_user()
    seed_cars()
    
    resp = client.get("/cars/search?q=Camaro", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 1
    assert results[0]["name"] == "Custom Camaro"

def test_search_by_series():
    token = create_test_user()
    seed_cars()
    
    resp = client.get("/cars/search?q=Original", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 2 # Camaro and Twin Mill
    assert any(c["name"] == "Twin Mill" for c in results)

def test_search_empty_query():
    """Test that empty query returns all cars ordered by year desc."""
    token = create_test_user()
    seed_cars()
    
    resp = client.get("/cars/search", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 5
    # Should be ordered by year desc: 2006, 2000, 1974, 1969, 1968
    assert results[0]["year"] == "2006"
    assert results[-1]["year"] == "1968"

def test_search_pagination():
    token = create_test_user()
    seed_cars()
    
    # Get first 2
    resp = client.get("/cars/search?limit=2", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 2
    
    # Get next 2
    resp2 = client.get("/cars/search?limit=2&skip=2", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    results2 = resp2.json()
    assert len(results2) == 2
    assert results2[0]["id"] != results[0]["id"]

def test_search_unauthorized():
    resp = client.get("/cars/search?q=Camaro")
    assert resp.status_code == 401

def test_search_hides_archived_but_detail_remains_accessible():
    token = create_test_user()
    db = TestingSessionLocal()
    db.add(models.HotWheelsCar(id="active", name="Visible Car", year="2024"))
    db.add(models.HotWheelsCar(id="archived", name="Archived Car", year="2024", is_archived=True))
    db.commit()
    db.close()

    search_resp = client.get("/cars/search?q=Car", headers={"Authorization": f"Bearer {token}"})
    assert search_resp.status_code == 200
    assert [car["id"] for car in search_resp.json()] == ["active"]

    detail_resp = client.get("/cars/archived", headers={"Authorization": f"Bearer {token}"})
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == "archived"

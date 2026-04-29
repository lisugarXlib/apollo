import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

from src.main import app
from src.database import Base, get_db
from src import models, auth

# Use in-memory SQLite for tests
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_updates_20260429.db"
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
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db

    db = TestingSessionLocal()
    # Seed Models
    test_models = [
        models.HotWheelsModel(id="m1", name="Alpha", category="Sports", designer="Designer A", first_year="2020"),
        models.HotWheelsModel(id="m2", name="Beta", category="Truck", designer="Designer B", first_year="2021"),
        models.HotWheelsModel(id="m3", name="Gamma", category="Sports", designer="Designer A", first_year="2022"),
    ]
    db.add_all(test_models)
    
    # Seed Cars
    test_cars = [
        models.HotWheelsCar(id="c1", model_id="m1", name="Car 1", series="Series X", year="2020", color="Red"),
        models.HotWheelsCar(id="c2", model_id="m1", name="Car 2", series="Series Y", year="2021", color="Blue"),
        models.HotWheelsCar(id="c3", model_id="m2", name="Car 3", series="Series X", year="2022", color="Green"),
    ]
    db.add_all(test_cars)
    
    # Create Admin User
    admin_id = str(uuid.uuid4())
    admin_user = models.User(id=admin_id, email="admin@test.com", role="admin", is_active=True, is_email_verified=True)
    db.add(admin_user)
    
    db.commit()
    db.close()

    yield

    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()

def get_admin_token():
    db = TestingSessionLocal()
    admin = db.query(models.User).filter(models.User.email == "admin@test.com").first()
    token = auth.create_access_token({"sub": admin.id, "role": "admin"})
    db.close()
    return token

def test_admin_filter_options_cars():
    token = get_admin_token()
    response = client.get("/admin/filter-options?type=cars", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "names" in data
    assert "years" in data
    assert "series" in data
    assert "colors" in data
    assert "designers" in data
    assert data["designers"] == [] # Should be default empty list in schema
    assert len(data["names"]) == 3
    assert "Car 1" in data["names"]

def test_admin_filter_options_models():
    token = get_admin_token()
    response = client.get("/admin/filter-options?type=models", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "designers" in data
    assert "categories" in data
    assert "first_years" in data
    assert "names" in data
    assert data["names"] == []
    assert len(data["designers"]) == 2
    assert "Designer A" in data["designers"]
    assert "Designer B" in data["designers"]

def test_admin_filter_options_all():
    token = get_admin_token()
    response = client.get("/admin/filter-options?type=all", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert len(data["names"]) == 3
    assert len(data["designers"]) == 2

def test_models_sorting_name_asc():
    token = get_admin_token()
    response = client.get("/models/?sort_by=name&order=asc", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert data[0]["name"] == "Alpha"
    assert data[1]["name"] == "Beta"
    assert data[2]["name"] == "Gamma"

def test_models_sorting_name_desc():
    token = get_admin_token()
    response = client.get("/models/?sort_by=name&order=desc", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert data[0]["name"] == "Gamma"
    assert data[1]["name"] == "Beta"
    assert data[2]["name"] == "Alpha"

def test_models_sorting_year_desc():
    token = get_admin_token()
    response = client.get("/models/?sort_by=first_year&order=desc", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert data[0]["first_year"] == "2022"
    assert data[1]["first_year"] == "2021"
    assert data[2]["first_year"] == "2020"

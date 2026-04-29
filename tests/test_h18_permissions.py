import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

from src.main import app
from src.database import Base, get_db
from src import models, auth

# Use file-based SQLite for tests
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_permissions.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

client = TestClient(app)

@pytest.fixture(scope="module", autouse=True)
def setup_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    
    # Create test data
    db = TestingSessionLocal()
    
    # Admin User
    admin_email = "admin@example.com"
    admin_pass = "adminpass"
    admin_id = str(uuid.uuid4())
    admin = models.User(id=admin_id, email=admin_email, role="admin", is_email_verified=True, first_name="Admin")
    db.add(admin)
    db.flush()
    auth_admin = models.UserAuthProvider(id=str(uuid.uuid4()), user_id=admin.id, provider="local", provider_user_id=admin_email, hashed_password=auth.hash_password(admin_pass))
    db.add(auth_admin)
    
    # Regular User
    user_email = "user@example.com"
    user_pass = "userpass"
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email=user_email, role="user", is_email_verified=True, first_name="User")
    db.add(user)
    db.flush()
    auth_user = models.UserAuthProvider(id=str(uuid.uuid4()), user_id=user.id, provider="local", provider_user_id=user_email, hashed_password=auth.hash_password(user_pass))
    db.add(auth_user)
    
    # Test Model and Car
    model_id = "test-model-1"
    model = models.HotWheelsModel(id=model_id, name="Test Model", designer="Test Designer")
    db.add(model)
    
    car_id = "test-car-1"
    car = models.HotWheelsCar(id=car_id, name="Test Car", model_id=model_id, year="2023", series="Test Series")
    db.add(car)
    
    db.commit()
    db.close()
    
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()
    import os
    if os.path.exists("./test_permissions.db"):
        os.remove("./test_permissions.db")

def get_token(email, password):
    response = client.post("/auth/login", data={"username": email, "password": password})
    return response.json()["access_token"]

def test_admin_stats_permissions():
    """Verify admin stats visibility based on roles."""
    admin_token = get_token("admin@example.com", "adminpass")
    user_token = get_token("user@example.com", "userpass")
    
    # Admin call
    response = client.get("/admin/stats", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    data = response.json()
    assert data["total_registered_users"] >= 2
    
    # Regular user call
    response = client.get("/admin/stats", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 200
    data = response.json()
    assert data["total_registered_users"] == 0
    assert data["total_models"] >= 1

def test_global_filter_options_permissions():
    """Verify regular user can call global filter options."""
    user_token = get_token("user@example.com", "userpass")
    response = client.get("/admin/filter-options", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 200
    data = response.json()
    assert "names" in data
    assert "Test Car" in data["names"]

def test_list_official_images_permissions():
    """Verify regular user can call list official images."""
    user_token = get_token("user@example.com", "userpass")
    response = client.get("/admin/cars/test-car-1/images", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 200
    assert isinstance(response.json(), list)

def test_read_models_require_auth():
    """Verify read_models and read_model require authentication."""
    # No token
    response = client.get("/models/")
    assert response.status_code == 401
    
    # With token
    user_token = get_token("user@example.com", "userpass")
    response = client.get("/models/", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 200
    
    response = client.get("/models/test-model-1", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 200

def test_admin_write_forbidden_for_user():
    """Verify regular users cannot perform write operations in admin routes."""
    user_token = get_token("user@example.com", "userpass")
    
    # Import data pack
    response = client.post("/admin/import-data-pack", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 403
    
    # Upload official image
    response = client.post("/admin/cars/test-car-1/image", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 403
    
    # Set default image
    response = client.put("/admin/cars/test-car-1/images/some-id/default", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 403
    
    # Delete image
    response = client.delete("/admin/cars/test-car-1/images/some-id", headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 403

def test_main_write_forbidden_for_user():
    """Verify regular users cannot perform write operations in main routes (models/cars)."""
    user_token = get_token("user@example.com", "userpass")
    
    # Create model
    response = client.post("/models/", json={"id": "new-model", "name": "New"}, headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 403
    
    # Create car
    response = client.post("/cars/", json={"name": "New Car"}, headers={"Authorization": f"Bearer {user_token}"})
    assert response.status_code == 403

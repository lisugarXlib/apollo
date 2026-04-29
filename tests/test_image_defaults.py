import pytest
import io
import uuid
import os
import shutil
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.database import Base, get_db
from src import models, auth

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_image_defaults.db"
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
    test_upload_dir = "test_uploads_defaults"
    if os.path.exists(test_upload_dir):
        shutil.rmtree(test_upload_dir)
    os.makedirs(test_upload_dir)
    
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("UPLOAD_DIR", test_upload_dir)
        yield
    
    Base.metadata.drop_all(bind=engine)
    if os.path.exists(test_upload_dir):
        shutil.rmtree(test_upload_dir)
    app.dependency_overrides.clear()

def create_test_user(email, role="user"):
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email=email, role=role, is_active=True, is_email_verified=True)
    db.add(user)
    db.commit()
    db.close()
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id

def create_test_garage_item(user_id):
    db = TestingSessionLocal()
    car_id = str(uuid.uuid4())
    car = models.HotWheelsCar(id=car_id, name="Test Car", year="2023")
    db.add(car)
    item_id = str(uuid.uuid4())
    item = models.UserGarage(id=item_id, user_id=user_id, car_id=car_id)
    db.add(item)
    db.commit()
    db.close()
    return item_id, car_id

def test_garage_image_defaults():
    """Test that garage images are not default by default and can be unset."""
    token, user_id = create_test_user("garage_owner@example.com")
    item_id, car_id = create_test_garage_item(user_id)
    
    # 1. Upload first image - should NOT be default now
    file1 = io.BytesIO(b"image1")
    resp = client.post(
        f"/garage/{item_id}/image",
        files={"file": ("img1.jpg", file1, "image/jpeg")},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    img1_data = resp.json()
    assert img1_data["is_default"] is False
    img1_id = img1_data["id"]
    
    # 2. Set as default
    resp = client.put(
        f"/garage/{item_id}/images/{img1_id}/default",
        params={"is_default": True},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    
    # 3. Unset as default
    resp = client.put(
        f"/garage/{item_id}/images/{img1_id}/default",
        params={"is_default": False},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is False

def test_official_image_defaults():
    """Test that official images are not default by default and can be unset."""
    admin_token, _ = create_test_user("admin@example.com", role="admin")
    _, user_id = create_test_user("user@example.com", role="user")
    item_id, car_id = create_test_garage_item(user_id)
    
    # 1. Upload official image - should NOT be default now
    file1 = io.BytesIO(b"official1")
    resp = client.post(
        f"/admin/cars/{car_id}/image",
        files={"file": ("off1.jpg", file1, "image/jpeg")},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    img1_data = resp.json()
    assert img1_data["is_default"] is False
    img1_id = img1_data["id"]
    
    # 2. Set as default
    resp = client.put(
        f"/admin/cars/{car_id}/images/{img1_id}/default",
        params={"is_default": True},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    
    # 3. Unset as default
    resp = client.put(
        f"/admin/cars/{car_id}/images/{img1_id}/default",
        params={"is_default": False},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is False

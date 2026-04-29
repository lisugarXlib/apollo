import pytest
import os
import io
import uuid
import shutil
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.database import Base, get_db
from src import models, auth

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_upload.db"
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
    # Setup
    Base.metadata.create_all(bind=engine)
    # Ensure a clean test uploads directory
    test_upload_dir = "test_uploads"
    if os.path.exists(test_upload_dir):
        shutil.rmtree(test_upload_dir)
    os.makedirs(test_upload_dir)
    
    # Override environment variable for storage backend
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("UPLOAD_DIR", test_upload_dir)
        yield
    
    # Teardown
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
    return item_id

def test_upload_image_success():
    """Test successful image upload for a garage item."""
    token, user_id = create_test_user("uploader@example.com")
    item_id = create_test_garage_item(user_id)
    
    # Create fake image content
    file_content = b"fake-image-binary-data"
    file = io.BytesIO(file_content)
    
    # Perform upload
    resp = client.post(
        f"/garage/{item_id}/image",
        files={"file": ("mycars.jpg", file, "image/jpeg")},
        headers={"Authorization": f"Bearer {token}"}
    )
    
    assert resp.status_code == 200
    data = resp.json()
    assert "image_path" in data
    assert data["image_url"].endswith(".jpg")
    assert data["is_default"] is False
    
    # Verify file existence in the test uploads directory
    rel_path = data["image_path"]
    abs_path = os.path.join("test_uploads", rel_path)
    assert os.path.exists(abs_path)
    with open(abs_path, "rb") as f:
        assert f.read() == file_content

def test_upload_image_unauthorized():
    """Test that a user cannot upload an image to someone else's garage item."""
    token1, user_id1 = create_test_user("user1@example.com")
    token2, user_id2 = create_test_user("user2@example.com")
    item_id1 = create_test_garage_item(user_id1)
    
    file = io.BytesIO(b"data")
    resp = client.post(
        f"/garage/{item_id1}/image",
        files={"file": ("test.png", file, "image/png")},
        headers={"Authorization": f"Bearer {token2}"}
    )
    assert resp.status_code == 403

def test_upload_image_invalid_type():
    """Test that non-image files are rejected."""
    token, user_id = create_test_user("typechecker@example.com")
    item_id = create_test_garage_item(user_id)
    
    file = io.BytesIO(b"<?php phpinfo(); ?>")
    resp = client.post(
        f"/garage/{item_id}/image",
        files={"file": ("malicious.php", file, "application/x-php")},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 400
    assert "Invalid image type" in resp.json()["detail"]

def test_upload_image_too_large():
    """Test that files larger than 5MB are rejected."""
    token, user_id = create_test_user("bigfile@example.com")
    item_id = create_test_garage_item(user_id)
    
    # Create a "large" file by seeking
    # We don't actually need to fill it with 5MB of data in memory if we use a mock-like approach,
    # but TestClient will send it. 5MB is small enough to actually create.
    large_content = b"0" * (5 * 1024 * 1024 + 1)
    file = io.BytesIO(large_content)
    
    resp = client.post(
        f"/garage/{item_id}/image",
        files={"file": ("too_big.jpg", file, "image/jpeg")},
        headers={"Authorization": f"Bearer {token}"}
    )
    
    assert resp.status_code == 413
    assert "File too large" in resp.json()["detail"]

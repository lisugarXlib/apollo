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
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_image_mgmt.db"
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
    test_upload_dir = "test_uploads_mgmt"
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

def test_garage_image_workflow():
    """Test full workflow for garage images: upload, list, set default, delete."""
    token, user_id = create_test_user("garage_owner@example.com")
    item_id, car_id = create_test_garage_item(user_id)
    
    # 1. Upload first image (should NOT be default automatically anymore)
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
    assert f"cars/{car_id}/garage/{user_id}/" in img1_data["image_path"]

    # Manually set as default to proceed with test logic
    resp = client.put(
        f"/garage/{item_id}/images/{img1_id}/default",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    
    # 2. Upload second image (should not be default)
    file2 = io.BytesIO(b"image2")
    resp = client.post(
        f"/garage/{item_id}/image",
        files={"file": ("img2.png", file2, "image/png")},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    img2_data = resp.json()
    assert img2_data["is_default"] is False
    img2_id = img2_data["id"]
    
    # 3. List images
    resp = client.get(
        f"/garage/{item_id}/images",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    images = resp.json()
    assert len(images) == 2
    
    # 4. Set second image as default
    resp = client.put(
        f"/garage/{item_id}/images/{img2_id}/default",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    
    # Verify first image is no longer default
    resp = client.get(
        f"/garage/{item_id}/images",
        headers={"Authorization": f"Bearer {token}"}
    )
    images = resp.json()
    img1 = next(img for img in images if img["id"] == img1_id)
    assert img1["is_default"] is False
    
    # 5. Delete an image
    resp = client.delete(
        f"/garage/{item_id}/images/{img1_id}",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 204
    
    # Verify deletion from DB and storage
    resp = client.get(
        f"/garage/{item_id}/images",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert len(resp.json()) == 1
    abs_path1 = os.path.join("test_uploads_mgmt", img1_data["image_path"])
    assert not os.path.exists(abs_path1)
    
    # Verify second image still exists
    abs_path2 = os.path.join("test_uploads_mgmt", img2_data["image_path"])
    assert os.path.exists(abs_path2)

def test_garage_image_comment():
    """Test updating the comment/label of a garage image."""
    token, user_id = create_test_user("commenter@example.com")
    item_id, _ = create_test_garage_item(user_id)
    
    # 1. Upload image
    resp = client.post(
        f"/garage/{item_id}/image",
        files={"file": ("test.jpg", io.BytesIO(b"data"), "image/jpeg")},
        headers={"Authorization": f"Bearer {token}"}
    )
    img_id = resp.json()["id"]
    
    # 2. Update comment
    comment_text = "Front 3/4 View"
    resp = client.put(
        f"/garage/{item_id}/images/{img_id}/comment",
        params={"comment": comment_text},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["comment"] == comment_text
    
    # 3. Verify in list
    resp = client.get(f"/garage/{item_id}/images", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()[0]["comment"] == comment_text

def test_admin_car_image_workflow():
    """Test full workflow for official car images: upload, list, set default, delete."""
    admin_token, _ = create_test_user("admin@example.com", role="admin")
    _, user_id = create_test_user("user@example.com", role="user")
    item_id, car_id = create_test_garage_item(user_id)
    
    # 1. Upload official image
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
    assert f"cars/{car_id}/official/" in img1_data["image_path"]

    # Manually set as default to proceed with test logic
    resp = client.put(
        f"/admin/cars/{car_id}/images/{img1_id}/default",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    
    # 2. Upload second official image
    file2 = io.BytesIO(b"official2")
    resp = client.post(
        f"/admin/cars/{car_id}/image",
        files={"file": ("off2.png", file2, "image/png")},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    img2_id = resp.json()["id"]
    
    # 3. List official images
    resp = client.get(
        f"/admin/cars/{car_id}/images",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    assert len(resp.json()) == 2
    
    # 4. Non-admin should not be able to upload
    user_token = auth.create_access_token({"sub": user_id, "role": "user"})
    resp = client.post(
        f"/admin/cars/{car_id}/image",
        files={"file": ("off3.jpg", io.BytesIO(b"data"), "image/jpeg")},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp.status_code == 403
    
    # 5. Set default
    resp = client.put(
        f"/admin/cars/{car_id}/images/{img2_id}/default",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    
    # 6. Delete
    resp = client.delete(
        f"/admin/cars/{car_id}/images/{img1_id}",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 204
    
    # Verify deletion
    resp = client.get(
        f"/admin/cars/{car_id}/images",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert len(resp.json()) == 1
    abs_path1 = os.path.join("test_uploads_mgmt", img1_data["image_path"])
    assert not os.path.exists(abs_path1)

def test_admin_car_image_too_large():
    """Test that official car images larger than 5MB are rejected."""
    admin_token, _ = create_test_user("admin_big@example.com", role="admin")
    _, user_id = create_test_user("user_big@example.com", role="user")
    _, car_id = create_test_garage_item(user_id)
    
    large_content = b"0" * (5 * 1024 * 1024 + 1)
    file = io.BytesIO(large_content)
    
    resp = client.post(
        f"/admin/cars/{car_id}/image",
        files={"file": ("too_big_admin.jpg", file, "image/jpeg")},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    
    assert resp.status_code == 413
    assert "File too large" in resp.json()["detail"]

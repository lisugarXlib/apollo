import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid
from fastapi import status

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_user_mgmt.db"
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
    """Sets up the test database and FastAPI dependency overrides."""
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()

def create_test_user(email, role="user"):
    """Helper to create a user and generate a JWT."""
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(
        id=user_id, 
        email=email, 
        role=role, 
        is_active=True, 
        is_email_verified=True,
        must_change_password=False
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()
    
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id

def test_user_self_upgrade_failure():
    """
    [U-15] Test that a regular user cannot upgrade themselves through /me.
    Pydantic's UserUpdate schema should ignore the 'role' field.
    """
    token, user_id = create_test_user("user@example.com", role="user")
    
    # Try to upgrade to admin while updating age
    resp = client.put(
        "/users/me",
        json={"role": "admin", "age": 99}, 
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "user" # Role MUST remain user
    assert resp.json()["age"] == 99      # Other allowed fields should update
    
    # Verify in DB
    db = TestingSessionLocal()
    user = db.query(models.User).filter_by(id=user_id).first()
    assert user.role == "user"
    db.close()

def test_admin_upgrade_user_success():
    """
    [U-14] Test that an admin can upgrade another user via the new PUT /users/{id}.
    """
    admin_token, _ = create_test_user("admin@example.com", role="admin")
    _, user_id = create_test_user("target@example.com", role="user")
    
    resp = client.put(
        f"/users/{user_id}",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "admin"
    
    # Verify change persistence
    db = TestingSessionLocal()
    user = db.query(models.User).filter_by(id=user_id).first()
    assert user.role == "admin"
    db.close()

def test_admin_self_demote_failure():
    """
    Test protection preventing an admin from demoting themselves to 'user'.
    """
    admin_token, admin_id = create_test_user("admin_self@example.com", role="admin")
    
    resp = client.put(
        f"/users/{admin_id}",
        json={"role": "user"},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 400
    assert "cannot demote themselves" in resp.json()["detail"]

def test_admin_self_deactivate_failure():
    """
    Test protection preventing an admin from deactivating themselves.
    """
    admin_token, admin_id = create_test_user("admin_deact@example.com", role="admin")
    
    resp = client.put(
        f"/users/{admin_id}",
        json={"is_active": False},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 400
    assert "cannot deactivate their own" in resp.json()["detail"]

def test_admin_self_delete_failure():
    """
    Test protection preventing an admin from deleting themselves.
    """
    admin_token, admin_id = create_test_user("admin_del@example.com", role="admin")
    
    resp = client.delete(
        f"/users/{admin_id}",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 400
    assert "cannot delete their own" in resp.json()["detail"]

def test_regular_user_cannot_access_admin_put():
    """
    Test RBAC: regular user cannot call PUT /users/{id}.
    """
    token, _ = create_test_user("user_no_admin@example.com", role="user")
    _, target_id = create_test_user("victim@example.com", role="user")
    
    resp = client.put(
        f"/users/{target_id}",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 403

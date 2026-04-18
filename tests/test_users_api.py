import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_users.db"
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

def test_read_user_me():
    """Test fetching current user profile."""
    token, user_id = create_test_user("me@example.com")
    resp = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["id"] == user_id
    assert resp.json()["email"] == "me@example.com"

def test_update_user_me():
    """Test self-updating profile."""
    token, user_id = create_test_user("update@example.com")
    resp = client.put(
        "/users/me",
        json={"first_name": "UpdatedName", "age": 30},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json()["first_name"] == "UpdatedName"
    assert resp.json()["age"] == 30

def test_admin_list_users():
    """Test admin list users success."""
    admin_token, _ = create_test_user("admin@example.com", role="admin")
    create_test_user("user1@example.com")
    
    resp = client.get("/users/", headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 200
    assert len(resp.json()) >= 2

def test_nonadmin_list_users_failure():
    """Test user cannot list all users."""
    token, _ = create_test_user("user@example.com", role="user")
    resp = client.get("/users/", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403

def test_delete_user_admin():
    """Test admin can delete a user."""
    admin_token, _ = create_test_user("admin_del@example.com", role="admin")
    _, target_user_id = create_test_user("target@example.com")
    
    resp = client.delete(f"/users/{target_user_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 204
    
    # Verify deleted
    db = TestingSessionLocal()
    # Using Session.get() as per SQLAlchemy 2.0 recommendation
    user = db.query(models.User).filter_by(id=target_user_id).first()
    assert user is None
    db.close()

def test_read_specific_user_self_or_admin():
    """Test fetching a specific user profile (self or admin)."""
    user_token, user_id = create_test_user("user_info@example.com")
    admin_token, _ = create_test_user("admin_info@example.com", role="admin")
    _, other_user_id = create_test_user("other@example.com")
    
    # 1. Self access -> success
    resp = client.get(f"/users/{user_id}", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 200
    
    # 2. Admin access -> success
    resp = client.get(f"/users/{user_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert resp.status_code == 200
    
    # 3. Other user access -> 403
    resp = client.get(f"/users/{other_user_id}", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 403

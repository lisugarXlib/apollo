import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_rbac.db"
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

def create_test_user(email, role="user", is_active=True):
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email=email, role=role, is_active=is_active, is_email_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()
    
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id

def test_get_current_user_valid_token():
    """Test get_current_user dependency with a valid JWT."""
    token, user_id = create_test_user("valid@example.com")
    
    from src.auth import get_current_user
    db = TestingSessionLocal()
    user = get_current_user(token=token, db=db)
    assert user.id == user_id
    assert user.email == "valid@example.com"
    db.close()

def test_require_admin_success():
    """Test require_admin dependency with an admin user."""
    token, user_id = create_test_user("admin@example.com", role="admin")
    
    from src.auth import get_current_user, require_admin
    db = TestingSessionLocal()
    user = get_current_user(token=token, db=db)
    admin_user = require_admin(current_user=user)
    assert admin_user.id == user_id
    assert admin_user.role == "admin"
    db.close()

def test_require_admin_failure():
    """Test require_admin dependency with a non-admin user."""
    token, user_id = create_test_user("nonadmin@example.com", role="user")
    
    from src.auth import get_current_user, require_admin
    from fastapi import HTTPException
    
    db = TestingSessionLocal()
    user = get_current_user(token=token, db=db)
    with pytest.raises(HTTPException) as excinfo:
        require_admin(current_user=user)
    assert excinfo.value.status_code == 403
    assert "enough privileges" in excinfo.value.detail
    db.close()

def test_inactive_user_token():
    """Test that tokens for inactive users are rejected."""
    token, user_id = create_test_user("inactive@example.com", is_active=False)
    
    from src.auth import get_current_user
    from fastapi import HTTPException
    db = TestingSessionLocal()
    with pytest.raises(HTTPException) as excinfo:
        get_current_user(token=token, db=db)
    assert excinfo.value.status_code == 400
    assert "Inactive user" in excinfo.value.detail
    db.close()

def test_invalid_token():
    """Test that malformed or invalid tokens are rejected."""
    from src.auth import get_current_user
    from fastapi import HTTPException
    db = TestingSessionLocal()
    with pytest.raises(HTTPException) as excinfo:
        get_current_user(token="invalid-token", db=db)
    assert excinfo.value.status_code == 401
    db.close()

def test_create_model_protection_api():
    """Test that POST /models/ endpoint correctly enforces RBAC via API."""
    # 1. No token -> 401
    resp = client.post("/models/", json={"name": "Test Model"})
    assert resp.status_code == 401
    
    # 2. Regular user token -> 403
    token, _ = create_test_user("user_reg@example.com", role="user")
    resp = client.post(
        "/models/",
        json={"name": "Test Model"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 403
    
    # 3. Admin user token -> 201
    admin_token, _ = create_test_user("admin_rbac@example.com", role="admin")
    # Need model_id for schemas.HotWheelsModelCreate if not auto-generated
    # Actually, in main.py, create_model uses schemas.HotWheelsModelCreate
    resp = client.post(
        "/models/",
        json={"id": "model123", "name": "Test Model", "category": "Mainline", "designer": "Simon"},
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 201

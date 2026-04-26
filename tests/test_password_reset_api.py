import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_reset.db"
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

def test_password_reset_flow():
    """Test full forgot-password -> reset-password flow."""
    email_addr = "reset@example.com"
    old_pw = "oldpassword"
    new_pw = "newpassword"
    
    # 1. Register and Verify
    client.post("/auth/register", json={"email": email_addr, "password": old_pw})
    db = TestingSessionLocal()
    user = db.query(models.User).filter_by(email=email_addr).first()
    user.is_email_verified = True
    db.commit()
    user_id = user.id
    db.close()
    
    # 2. Forgot Password
    with patch("src.mailer.ConsoleEmailBackend.send_email") as mock_email:
        resp = client.post("/auth/forgot-password", json={"email": email_addr})
        assert resp.status_code == 200
        assert mock_email.called
    
    # 3. Reset Password
    token = auth.generate_timed_token({"user_id": user_id, "purpose": "password_reset"})
    resp = client.post("/auth/reset-password", json={"token": token, "new_password": new_pw})
    assert resp.status_code == 200
    assert resp.json()["message"] == "Password reset successfully"
    
    # 4. Verify new password works
    login_resp = client.post("/auth/login", data={"username": email_addr, "password": new_pw})
    assert login_resp.status_code == 200

def test_reset_password_invalid_token():
    """Test reset fails with bad token."""
    resp = client.post("/auth/reset-password", json={"token": "bad", "new_password": "new"})
    assert resp.status_code == 400
    assert "Invalid or expired" in resp.json()["detail"]

def test_must_change_password_cleared():
    """Test that must_change_password flag is cleared after reset."""
    email_addr = "mustchange@example.com"
    client.post("/auth/register", json={"email": email_addr, "password": "pass"})
    
    db = TestingSessionLocal()
    user = db.query(models.User).filter_by(email=email_addr).first()
    user.is_email_verified = True
    user.must_change_password = True
    db.commit()
    user_id = user.id
    db.close()
    
    token = auth.generate_timed_token({"user_id": user_id, "purpose": "password_reset"})
    client.post("/auth/reset-password", json={"token": token, "new_password": "newpassword"})
    
    db = TestingSessionLocal()
    user = db.query(models.User).get(user_id)
    assert user.must_change_password is False
    db.close()

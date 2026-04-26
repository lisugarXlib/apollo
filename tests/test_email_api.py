import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_email.db"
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

def test_verification_flow():
    """Test full registration -> verification flow."""
    # Patch the email backend to avoid actual sending
    with patch("src.mailer.ConsoleEmailBackend.send_email") as mock_console:
        
        # 1. Register
        reg_resp = client.post(
            "/auth/register",
            json={"email": "verify@example.com", "password": "pass"}
        )
        assert reg_resp.status_code == 201
        user_id = reg_resp.json()["id"]
        
        # 2. Check if email 'sent'
        assert mock_console.called
        
        # 3. Use the token generation logic to simulate what was sent
        # In a real test we could extract the URL from the mock call if needed
        token = auth.generate_timed_token({"user_id": user_id, "email": "verify@example.com"})
        
        # 4. Verify email
        ver_resp = client.get(f"/auth/verify-email?token={token}")
        assert ver_resp.status_code == 200
        assert ver_resp.json()["message"] == "Email verified successfully"
        
        # 5. Check DB state
        db = TestingSessionLocal()
        user = db.query(models.User).filter_by(id=user_id).first()
        assert user.is_email_verified is True
        db.close()

def test_invalid_verification_token():
    """Test verification fails with bad token."""
    response = client.get("/auth/verify-email?token=badtoken")
    assert response.status_code == 400
    assert "Invalid or expired" in response.json()["detail"]

def test_resend_verification():
    """Test resending verification email."""
    with patch("src.mailer.ConsoleEmailBackend.send_email") as mock_console:
        # Register
        client.post("/auth/register", json={"email": "resend@example.com", "password": "pass"})
        assert mock_console.call_count == 1
        mock_console.reset_mock()
        
        # Resend
        response = client.post("/auth/resend-verification", json={"email": "resend@example.com"})
        assert response.status_code == 200
        assert "Verification email sent" in response.json()["message"]
        assert mock_console.call_count == 1

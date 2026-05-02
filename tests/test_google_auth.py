import pytest
from unittest.mock import patch
from fastapi import status
from fastapi.testclient import TestClient
from src.main import app
from src import models, auth
from src.database import get_db

client = TestClient(app)

def test_google_login_new_user(db):
    def override_get_db():
        try: yield db
        finally: pass
    app.dependency_overrides[get_db] = override_get_db
    google_payload = {
        "sub": "google-uid-123",
        "email": "new_google_user@example.com",
        "email_verified": True,
        "given_name": "Google",
        "family_name": "User"
    }
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=google_payload):
        response = client.post("/auth/google", json={"id_token": "valid-token"})
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "new_google_user@example.com"

def test_google_login_invalid_token(db):
    def override_get_db():
        try: yield db
        finally: pass
    app.dependency_overrides[get_db] = override_get_db
    with patch("google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError("Invalid")):
        response = client.post("/auth/google", json={"id_token": "bad-token"})
    app.dependency_overrides.clear()
    assert response.status_code == 400

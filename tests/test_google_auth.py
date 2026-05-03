import pytest
import uuid
import os
from unittest.mock import patch, MagicMock
from fastapi import status
from fastapi.testclient import TestClient
from src.main import app
from src import models, auth
from src.database import get_db

client = TestClient(app)

def test_google_login_multi_client_success(db):
    """Test that login succeeds with any of the multiple allowed Client IDs."""
    allowed_ids = "web-client-id,ios-client-id"
    
    # 模拟环境变量
    with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": allowed_ids}):
        def override_get_db():
            try: yield db
            finally: pass
        app.dependency_overrides[get_db] = override_get_db
        
        # 1. 模拟 Web Token (aud 匹配 web-client-id)
        web_payload = {
            "sub": "google-uid-web",
            "email": "web_user@example.com",
            "email_verified": True,
            "aud": "web-client-id"
        }
        with patch("google.oauth2.id_token.verify_oauth2_token", return_value=web_payload):
            response = client.post("/auth/google", json={"id_token": "web-token"})
            assert response.status_code == 200
            assert response.json()["user"]["email"] == "web_user@example.com"

        # 2. 模拟 iOS Token (aud 匹配 ios-client-id)
        ios_payload = {
            "sub": "google-uid-ios",
            "email": "ios_user@example.com",
            "email_verified": True,
            "aud": "ios-client-id"
        }
        with patch("google.oauth2.id_token.verify_oauth2_token", return_value=ios_payload):
            response = client.post("/auth/google", json={"id_token": "ios-token"})
            assert response.status_code == 200
            assert response.json()["user"]["email"] == "ios_user@example.com"
            
        app.dependency_overrides.clear()

def test_google_login_unauthorized_client(db):
    """Test that login fails if the Token's audience is not in our allowed list."""
    allowed_ids = "web-client-id"
    
    with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": allowed_ids}):
        def override_get_db():
            try: yield db
            finally: pass
        app.dependency_overrides[get_db] = override_get_db
        
        # 模拟来自其他应用的合法 Token (aud 不在 web-client-id 中)
        # 注意：google-auth 库在校验时如果 aud 不匹配会抛出 ValueError
        with patch("google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError("Token has wrong audience")):
            response = client.post("/auth/google", json={"id_token": "stranger-token"})
            assert response.status_code == 400
            # 确保不暴露具体的校验细节
            assert "Invalid Google ID Token" in response.json()["detail"]
            
        app.dependency_overrides.clear()

def test_google_login_id_link_prevention(db):
    """Test that a Google ID cannot be linked to more than one local user."""
    allowed_ids = "web-id"
    with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": allowed_ids}):
        def override_get_db():
            try: yield db
            finally: pass
        app.dependency_overrides[get_db] = override_get_db
        
        # 1. 创建用户 A 并绑定 Google ID 'gid-123'
        user_a_id = str(uuid.uuid4())
        db.add(models.User(id=user_a_id, email="a@example.com", role="user", is_active=True))
        db.add(models.UserAuthProvider(id=str(uuid.uuid4()), user_id=user_a_id, provider="google", provider_user_id="gid-123"))
        db.commit()
        
        # 2. 尝试用同一个 Google ID 'gid-123' 登录，但 Google 返回的 Email 是 'b@example.com' (新用户)
        payload = {
            "sub": "gid-123",
            "email": "b@example.com",
            "email_verified": True
        }
        with patch("google.oauth2.id_token.verify_oauth2_token", return_value=payload):
            response = client.post("/auth/google", json={"id_token": "valid-token"})
            # 应该报错 400，防止同一个 Google 账号关联到多个本地账号
            assert response.status_code == 400
            assert "already linked" in response.json()["detail"]
            
        app.dependency_overrides.clear()

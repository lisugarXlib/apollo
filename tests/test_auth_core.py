import pytest
from datetime import timedelta
from src import auth
import time

def test_password_hashing():
    """Verify password hashing and verification."""
    password = "secret_password"
    hashed = auth.hash_password(password)
    
    assert hashed != password
    assert auth.verify_password(password, hashed) is True
    assert auth.verify_password("wrong_password", hashed) is False

def test_jwt_token_generation_and_decoding():
    """Verify JWT token can be generated and correctly decoded."""
    data = {"user_id": "123", "role": "admin"}
    token = auth.create_access_token(data)
    
    decoded = auth.decode_token(token)
    assert decoded["user_id"] == "123"
    assert decoded["role"] == "admin"
    assert "exp" in decoded

def test_jwt_token_expiration():
    """Verify expired JWT token returns None when decoded."""
    data = {"user_id": "123"}
    # Token that expires in the past
    token = auth.create_access_token(data, expires_delta=timedelta(seconds=-1))
    
    decoded = auth.decode_token(token)
    assert decoded is None

def test_timed_token_generation_and_verification():
    """Verify itsdangerous timed tokens."""
    data = "verify-email-data"
    token = auth.generate_timed_token(data)
    
    # Successful verification
    verified_data = auth.verify_timed_token(token, max_age=60)
    assert verified_data == data

    # Wrong token
    assert auth.verify_timed_token("wrong-token") is None

def test_timed_token_expiration():
    """Verify itsdangerous timed token expiration."""
    data = "expired-token-data"
    token = auth.generate_timed_token(data)
    
    # Wait for token to 'expire' in terms of verification age
    # Instead of sleep, we'll just test with max_age=0 if implementation was different,
    # but verify_timed_token uses internal timestamp.
    # To test expiration without sleeping, we verify with a very small max_age after a tiny delay
    time.sleep(2.1)
    assert auth.verify_timed_token(token, max_age=1) is None

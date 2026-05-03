import os
from datetime import datetime, timedelta
from typing import Optional, Any
from jose import jwt
from passlib.context import CryptContext
from itsdangerous import URLSafeTimedSerializer
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from .database import get_db
from . import models

# Password hashing configuration
# ... (rest of auth.py)

# Password hashing configuration
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT configuration
# In production, these should be from environment variables
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-this-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24

# For email verification and password reset tokens
serializer = URLSafeTimedSerializer(SECRET_KEY)

def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against the hashed version."""
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def decode_token(token: str) -> Optional[dict]:
    """Decode and verify a JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except Exception:
        return None

def generate_timed_token(data: Any) -> str:
    """Generate a signed token for email/reset links."""
    return serializer.dumps(data)

def verify_timed_token(token: str, max_age: int = 86400) -> Optional[Any]:
    """Verify a signed token with expiration (in seconds). Default 24h."""
    try:
        return serializer.loads(token, max_age=max_age)
    except Exception:
        return None

# OAuth2 scheme for token extraction
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")
# Optional version that doesn't raise 401 automatically
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> models.User:
    """Dependency to get the current authenticated user from JWT."""
    return get_user_from_token(token, db)

def get_user_from_token(token: str, db: Session) -> models.User:
    """Helper to get user from a raw token string."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token(token)
    if payload is None:
        raise credentials_exception
    
    user_id: str = payload.get("sub")
    if user_id is None:
        raise credentials_exception
        
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise credentials_exception
    
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Inactive user")
        
    return user

def get_current_user_optional_token(
    token_header: Optional[str] = Depends(oauth2_scheme_optional), 
    token: Optional[str] = None,
    db: Session = Depends(get_db)
) -> models.User:
    """
    Dependency that accepts token from Authorization header OR 'token' query parameter.
    Useful for <img> tags which cannot easily send headers.
    """
    # If token_header is present, use it; otherwise use the 'token' query param
    final_token = token_header if token_header else token
    
    if not final_token:
        # Debug trace (only log in dev)
        print("DEBUG: Image Auth Failed - No token provided in header or query param")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required via header or ?token= parameter",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return get_user_from_token(final_token, db)

def require_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    """Dependency to ensure the current user has admin role."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The user doesn't have enough privileges"
        )
    return current_user

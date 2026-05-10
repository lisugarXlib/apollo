import os
import uuid
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from google.oauth2 import id_token
from google.auth.transport import requests
from ..database import get_db
from .. import models, schemas, auth, mailer

router = APIRouter(prefix="/auth", tags=["auth"])

def get_allowed_google_client_ids():
    """Helper to get a list of allowed Google Client IDs from environment."""
    ids_str = os.getenv("GOOGLE_CLIENT_ID", "")
    return [cid.strip() for cid in ids_str.split(",") if cid.strip()]

@router.post("/register", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
def register_user(user_in: schemas.UserCreate, db: Session = Depends(get_db)):
    """Register a new user with email and password."""
    db_user = db.query(models.User).filter(models.User.email == user_in.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    user_id = str(uuid.uuid4())
    new_user = models.User(
        id=user_id, email=user_in.email, first_name=user_in.first_name,
        last_name=user_in.last_name, age=user_in.age, role="user",
        is_active=True, is_email_verified=False, must_change_password=False
    )
    db.add(new_user)
    
    hashed_pw = auth.hash_password(user_in.password)
    new_auth = models.UserAuthProvider(
        id=str(uuid.uuid4()), user_id=user_id, provider="local", hashed_password=hashed_pw
    )
    db.add(new_auth)
    
    try:
        db.commit()
        db.refresh(new_user)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Internal server error during registration")
    
    token = auth.generate_timed_token({"user_id": user_id, "email": new_user.email})
    mailer.send_verification_email(new_user.email, token)
    return new_user

@router.post("/resend-verification")
def resend_verification(data: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Resend verification email if user is not yet verified."""
    user = db.query(models.User).filter(models.User.email == data.email).first()
    if not user:
        # Security: return 200 even if user doesn't exist
        return {"message": "Verification email sent if account exists and not verified"}
    
    if user.is_email_verified:
        return {"message": "Email already verified"}
    
    token = auth.generate_timed_token({"user_id": user.id, "email": user.email})
    mailer.send_verification_email(user.email, token)
    return {"message": "Verification email sent"}

@router.get("/verify-email")
def verify_email(token: str = Query(...), db: Session = Depends(get_db)):
    """Verify user's email using the token."""
    data = auth.verify_timed_token(token, max_age=86400)
    if not data or "user_id" not in data:
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    
    user = db.query(models.User).filter(models.User.id == data["user_id"]).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    user.is_email_verified = True
    db.commit()
    return {"message": "Email verified successfully"}

from fastapi.security import OAuth2PasswordRequestForm

@router.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Standard credentials login."""
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    
    auth_p = db.query(models.UserAuthProvider).filter(
        models.UserAuthProvider.user_id == user.id, models.UserAuthProvider.provider == "local"
    ).first()
    
    if not auth_p or not auth_p.hashed_password or not auth.verify_password(form_data.password, auth_p.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    
    if not user.is_email_verified:
        raise HTTPException(status_code=403, detail="Email not verified")
    
    token_data = {"sub": user.id, "email": user.email, "role": user.role, "must_change_password": user.must_change_password}
    return {"access_token": auth.create_access_token(token_data), "token_type": "bearer", "user": user}

@router.post("/google", response_model=schemas.Token)
def google_login(request: schemas.GoogleLoginRequest, db: Session = Depends(get_db)):
    """Authenticate via Google ID Token with multi-platform support."""
    allowed_ids = get_allowed_google_client_ids()
    
    # Security: If no Client IDs are configured, refuse to authenticate to prevent bypass
    if not allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, 
            detail="Google authentication is not configured on the server"
        )
    
    try:
        idinfo = id_token.verify_oauth2_token(
            request.id_token, requests.Request(), 
            audience=allowed_ids
        )
        email = idinfo['email']
        google_id = idinfo['sub']
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Google ID Token")

    try:
        user = db.query(models.User).filter(models.User.email == email).first()
        if not user:
            user = models.User(
                id=str(uuid.uuid4()), email=email, 
                first_name=idinfo.get('given_name'), last_name=idinfo.get('family_name'),
                role="user", is_active=True, is_email_verified=True, must_change_password=False
            )
            db.add(user)
            db.flush()
        else:
            user.is_email_verified = True
        
        # Check link
        auth_p = db.query(models.UserAuthProvider).filter(
            models.UserAuthProvider.user_id == user.id, models.UserAuthProvider.provider == "google"
        ).first()

        if not auth_p:
            existing_link = db.query(models.UserAuthProvider).filter(
                models.UserAuthProvider.provider == "google",
                models.UserAuthProvider.provider_user_id == google_id
            ).first()
            if existing_link:
                raise HTTPException(status_code=400, detail="Google account already linked to another user")

            db.add(models.UserAuthProvider(
                id=str(uuid.uuid4()), user_id=user.id, 
                provider="google", provider_user_id=google_id
            ))
            
        db.commit()
        db.refresh(user)
        
        token_data = {"sub": user.id, "email": user.email, "role": user.role, "must_change_password": user.must_change_password}
        return {"access_token": auth.create_access_token(token_data), "token_type": "bearer", "user": user}
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        # Security: Hide internal error details
        raise HTTPException(status_code=500, detail="Internal server error during authentication")

@router.post("/forgot-password")
def forgot_password(data: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Send reset link."""
    user = db.query(models.User).filter(models.User.email == data.email).first()
    if not user: return {"message": "Reset link sent if email exists"}
    
    auth_p = db.query(models.UserAuthProvider).filter(
        models.UserAuthProvider.user_id == user.id, models.UserAuthProvider.provider == "local"
    ).first()
    if not auth_p: return {"message": "Reset link sent if email exists"}
    
    token = auth.generate_timed_token({"user_id": user.id, "purpose": "password_reset"})
    mailer.send_password_reset_email(user.email, token)
    return {"message": "Reset link sent"}

@router.post("/reset-password")
def reset_password(data: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    """Reset password."""
    decoded = auth.verify_timed_token(data.token, max_age=3600)
    if not decoded or decoded.get("purpose") != "password_reset":
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    
    auth_p = db.query(models.UserAuthProvider).filter(
        models.UserAuthProvider.user_id == decoded["user_id"], models.UserAuthProvider.provider == "local"
    ).first()
    if not auth_p: raise HTTPException(status_code=404, detail="User not found")
    
    auth_p.hashed_password = auth.hash_password(data.new_password)
    user = db.query(models.User).filter(models.User.id == decoded["user_id"]).first()
    if user: user.must_change_password = False
    db.commit()
    return {"message": "Password reset successfully"}

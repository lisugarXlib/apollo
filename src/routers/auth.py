from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
import uuid
from google.oauth2 import id_token
from google.auth.transport import requests
from ..database import get_db
from .. import models, schemas, auth, mailer

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
def register_user(user_in: schemas.UserCreate, db: Session = Depends(get_db)):
    """
    Register a new user with email and password.
    Creates records and sends a verification email.
    """
    # 1. Check if user already exists
    db_user = db.query(models.User).filter(models.User.email == user_in.email).first()
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # 2. Create User record
    user_id = str(uuid.uuid4())
    new_user = models.User(
        id=user_id,
        email=user_in.email,
        first_name=user_in.first_name,
        last_name=user_in.last_name,
        age=user_in.age,
        role="user",
        is_active=True,
        is_email_verified=False,
        must_change_password=False
    )
    db.add(new_user)
    
    # 3. Create Auth Provider record
    hashed_pw = auth.hash_password(user_in.password)
    new_auth = models.UserAuthProvider(
        id=str(uuid.uuid4()),
        user_id=user_id,
        provider="local",
        hashed_password=hashed_pw
    )
    db.add(new_auth)
    
    try:
        db.commit()
        db.refresh(new_user)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    
    # 4. Generate token and send verification email
    token = auth.generate_timed_token({"user_id": user_id, "email": new_user.email})
    mailer.send_verification_email(new_user.email, token)
    
    return new_user

@router.get("/verify-email")
def verify_email(token: str = Query(...), db: Session = Depends(get_db)):
    """Verify user's email using the token from the email link."""
    data = auth.verify_timed_token(token, max_age=86400) # 24 hours
    if not data or "user_id" not in data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token"
        )
    
    user = db.query(models.User).filter(models.User.id == data["user_id"]).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    if user.is_email_verified:
        return {"message": "Email already verified"}
    
    user.is_email_verified = True
    db.commit()
    return {"message": "Email verified successfully"}

@router.post("/resend-verification")
def resend_verification(email_data: schemas.UserBase, db: Session = Depends(get_db)):
    """Resend the verification email to the user."""
    user = db.query(models.User).filter(models.User.email == email_data.email).first()
    if not user:
        # Don't reveal if user exists for security
        return {"message": "If this email is registered, a verification link has been sent"}
    
    if user.is_email_verified:
        return {"message": "Email already verified"}
    
    token = auth.generate_timed_token({"user_id": user.id, "email": user.email})
    mailer.send_verification_email(user.email, token)
    
    return {"message": "Verification email sent"}

from fastapi.security import OAuth2PasswordRequestForm

@router.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """ 
    Authenticate user and return a JWT token. 
    Compatible with OAuth2 standard (used by Swagger UI Authorize button).
    """
    # 1. Fetch user (OAuth2 uses 'username' field, which we map to email)
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if not user:
        # Avoid user enumeration by using generic error
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    
    # 2. Check local auth provider
    auth_provider = db.query(models.UserAuthProvider).filter(
        models.UserAuthProvider.user_id == user.id,
        models.UserAuthProvider.provider == "local"
    ).first()
    
    if not auth_provider or not auth_provider.hashed_password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
        
    if not auth.verify_password(form_data.password, auth_provider.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    
    # 3. Security/Status checks
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    
    if not user.is_email_verified:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email not verified")
    
    # 4. Create token
    token_data = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "must_change_password": user.must_change_password
    }
    access_token = auth.create_access_token(token_data)
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }

@router.post("/google", response_model=schemas.Token)
def google_login(request: schemas.GoogleLoginRequest, db: Session = Depends(get_db)):
    """
    Authenticate user via Google ID Token.
    Handles new user registration or existing user binding.
    """
    try:
        # 1. Verify Google ID Token
        # Note: In production, you should pass GOOGLE_CLIENT_ID here
        idinfo = id_token.verify_oauth2_token(request.id_token, requests.Request())
        
        # 2. Extract info
        email = idinfo['email']
        google_id = idinfo['sub']
        first_name = idinfo.get('given_name')
        last_name = idinfo.get('family_name')
        
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Google ID Token"
        )

    # 3. Check if user exists
    user = db.query(models.User).filter(models.User.email == email).first()
    
    if not user:
        # 4. Create new user
        user_id = str(uuid.uuid4())
        user = models.User(
            id=user_id,
            email=email,
            first_name=first_name,
            last_name=last_name,
            role="user",
            is_active=True,
            is_email_verified=True, # Trusted from Google
            must_change_password=False
        )
        db.add(user)
        
        # 5. Link Google Provider
        auth_provider = models.UserAuthProvider(
            id=str(uuid.uuid4()),
            user_id=user_id,
            provider="google",
            provider_user_id=google_id
        )
        db.add(auth_provider)
    else:
        # 6. User exists, check if google provider is linked
        auth_provider = db.query(models.UserAuthProvider).filter(
            models.UserAuthProvider.user_id == user.id,
            models.UserAuthProvider.provider == "google"
        ).first()
        
        if not auth_provider:
            # Bind Google to existing account
            auth_provider = models.UserAuthProvider(
                id=str(uuid.uuid4()),
                user_id=user.id,
                provider="google",
                provider_user_id=google_id
            )
            db.add(auth_provider)
            # Auto-verify email if it wasn't
            user.is_email_verified = True
            
    db.commit()
    db.refresh(user)
    
    # 7. Issue JWT
    token_data = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "must_change_password": user.must_change_password
    }
    access_token = auth.create_access_token(token_data)
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }

@router.post("/forgot-password")
def forgot_password(data: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Send a password reset email if the user exists and has a local provider."""
    user = db.query(models.User).filter(models.User.email == data.email).first()
    if not user:
        # Avoid user enumeration
        return {"message": "If this email is registered, a reset link has been sent"}
    
    # Check if user has a local auth provider
    auth_provider = db.query(models.UserAuthProvider).filter(
        models.UserAuthProvider.user_id == user.id,
        models.UserAuthProvider.provider == "local"
    ).first()
    
    if not auth_provider:
        # OAuth only users cannot reset password via internal link
        return {"message": "If this email is registered, a reset link has been sent"}
    
    token = auth.generate_timed_token({"user_id": user.id, "purpose": "password_reset"})
    mailer.send_password_reset_email(user.email, token)
    return {"message": "If this email is registered, a reset link has been sent"}

@router.post("/reset-password")
def reset_password(data: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    """Reset password using a valid token."""
    decoded = auth.verify_timed_token(data.token, max_age=3600)  # 1 hour
    if not decoded or decoded.get("purpose") != "password_reset":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token"
        )
    
    user_id = decoded["user_id"]
    auth_provider = db.query(models.UserAuthProvider).filter(
        models.UserAuthProvider.user_id == user_id,
        models.UserAuthProvider.provider == "local"
    ).first()
    
    if not auth_provider:
        raise HTTPException(status_code=404, detail="User auth record not found")
    
    # Update password
    auth_provider.hashed_password = auth.hash_password(data.new_password)
    
    # Clear must_change_password flag on user
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user:
        user.must_change_password = False
        
    db.commit()
    return {"message": "Password reset successfully"}

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from ..database import get_db
from .. import models, schemas, auth

router = APIRouter(prefix="/users", tags=["users"])

@router.get("/me", response_model=schemas.User)
def read_user_me(current_user: models.User = Depends(auth.get_current_user)):
    """Fetch current user profile data."""
    return current_user

@router.put("/me", response_model=schemas.User)
def update_user_me(
    user_update: schemas.UserUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Update current user profile data."""
    update_data = user_update.model_dump(exclude_unset=True)
    
    # Handle password update separately if provided
    if "password" in update_data:
        new_password = update_data.pop("password")
        # Update or create local auth provider
        auth_provider = db.query(models.UserAuthProvider).filter(
            models.UserAuthProvider.user_id == current_user.id,
            models.UserAuthProvider.provider == "local"
        ).first()
        if auth_provider:
            auth_provider.hashed_password = auth.hash_password(new_password)
        else:
            import uuid
            new_auth = models.UserAuthProvider(
                id=str(uuid.uuid4()),
                user_id=current_user.id,
                provider="local",
                hashed_password=auth.hash_password(new_password)
            )
            db.add(new_auth)
            
    # Update other fields
    for key, value in update_data.items():
        setattr(current_user, key, value)
    
    try:
        db.commit()
        db.refresh(current_user)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
        
    return current_user

@router.get("/", response_model=List[schemas.User])
def read_users(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    admin_user: models.User = Depends(auth.require_admin)
):
    """Admin only: list all users."""
    users = db.query(models.User).offset(skip).limit(limit).all()
    return users

@router.get("/{user_id}", response_model=schemas.User)
def read_user(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Fetch profile for a specific user. Allowed for admin or the user themselves."""
    if current_user.id != user_id and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Not authorized to access this user's data"
        )
        
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

@router.put("/{user_id}", response_model=schemas.User)
def update_user(
    user_id: str,
    user_update: schemas.UserAdminUpdate,
    db: Session = Depends(get_db),
    admin_user: models.User = Depends(auth.require_admin)
):
    """
    Admin only: Update any user's profile data, including roles and status.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Pre-check for self-protection
    is_self = (user.id == admin_user.id)
    
    update_data = user_update.model_dump(exclude_unset=True)
    
    # 1. Protection: Admin cannot demote themselves to 'user'
    if is_self and update_data.get("role") == "user":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot demote themselves to 'user' role."
        )
        
    # 2. Protection: Admin cannot deactivate themselves
    if is_self and update_data.get("is_active") is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate their own accounts."
        )

    # Handle password update
    if "password" in update_data:
        new_password = update_data.pop("password")
        auth_provider = db.query(models.UserAuthProvider).filter(
            models.UserAuthProvider.user_id == user.id,
            models.UserAuthProvider.provider == "local"
        ).first()
        if auth_provider:
            auth_provider.hashed_password = auth.hash_password(new_password)
        else:
            import uuid
            new_auth = models.UserAuthProvider(
                id=str(uuid.uuid4()),
                user_id=user.id,
                provider="local",
                hashed_password=auth.hash_password(new_password)
            )
            db.add(new_auth)
            
    # Update other fields
    for key, value in update_data.items():
        setattr(user, key, value)
    
    try:
        db.commit()
        db.refresh(user)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
        
    return user

@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    admin_user: models.User = Depends(auth.require_admin)
):
    """Admin only: delete a user."""
    if admin_user.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot delete their own accounts."
        )

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db.delete(user)
    db.commit()
    return None

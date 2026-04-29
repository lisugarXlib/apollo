from fastapi import APIRouter, Depends, HTTPException, status, File, UploadFile
from sqlalchemy.orm import Session
from typing import List
import uuid
from ..database import get_db
from .. import models, schemas, auth, storage

router = APIRouter(prefix="/admin/cars", tags=["admin-cars"])

@router.post("/{car_id}/image", response_model=schemas.CarImage)
def upload_official_image(
    car_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin_user: models.User = Depends(auth.require_admin)
):
    """Upload an official image for a car. Supported: JPEG, PNG, WEBP."""
    # 1. Verify car exists
    car = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == car_id).first()
    if not car:
        raise HTTPException(status_code=404, detail="Car not found")
    
    # 2. Validate file size (max 5MB)
    MAX_FILE_SIZE = 5 * 1024 * 1024
    if file.size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File too large. Maximum size is {MAX_FILE_SIZE // (1024 * 1024)}MB."
        )

    # 3. Validate file type
    allowed_types = ["image/jpeg", "image/png", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Invalid image type. Supported: " + ", ".join(allowed_types)
        )
    
    # 3. Save to storage
    backend = storage.get_storage_backend()
    
    # Path: cars/{car_id}/official/{filename}
    rel_path = backend.save_file(file, sub_dir=f"cars/{car_id}/official")
    
    # 4. Set as non-default by default (admin can set it later)
    is_default = False

    # 5. Create CarImage entry
    new_image = models.CarImage(
        id=str(uuid.uuid4()),
        car_id=car_id,
        image_path=rel_path,
        is_default=is_default,
        source="admin_upload"
    )
    
    db.add(new_image)
    db.commit()
    db.refresh(new_image)
    return new_image

@router.get("/{car_id}/images", response_model=List[schemas.CarImage])
def list_official_images(
    car_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """List all official images for a car."""
    # Verify car exists
    car = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == car_id).first()
    if not car:
        raise HTTPException(status_code=404, detail="Car not found")
    
    return db.query(models.CarImage).filter(models.CarImage.car_id == car_id).all()

@router.put("/{car_id}/images/{image_id}/default", response_model=schemas.CarImage)
def set_default_official_image(
    car_id: str,
    image_id: str,
    is_default: bool = True,
    db: Session = Depends(get_db),
    admin_user: models.User = Depends(auth.require_admin)
):
    """Set or unset an official image as default for a car."""
    # Verify the image exists and belongs to this car
    image = db.query(models.CarImage).filter(
        models.CarImage.id == image_id,
        models.CarImage.car_id == car_id
    ).first()
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")
    
    # If setting as default, unset other defaults for this car
    if is_default:
        db.query(models.CarImage).filter(
            models.CarImage.car_id == car_id,
            models.CarImage.id != image_id
        ).update({"is_default": False})
    
    # Set/unset this one as default
    image.is_default = is_default
    db.commit()
    db.refresh(image)
    return image

@router.delete("/{car_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_official_image(
    car_id: str,
    image_id: str,
    db: Session = Depends(get_db),
    admin_user: models.User = Depends(auth.require_admin)
):
    """Delete an official image."""
    # Verify image exists
    image = db.query(models.CarImage).filter(
        models.CarImage.id == image_id,
        models.CarImage.car_id == car_id
    ).first()
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")
    
    # Delete from storage if it has a path
    if image.image_path:
        backend = storage.get_storage_backend()
        backend.delete_file(image.image_path)
    
    # Delete from DB
    db.delete(image)
    db.commit()
    return None

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
import os
from typing import Optional
from .. import models, auth

router = APIRouter(prefix="/images", tags=["images"])

@router.get("/cars/{car_id}/official/{filename}")
def get_official_car_image(car_id: str, filename: str):
    """
    Serve official car images (Public).
    Path: /images/cars/{car_id}/official/{filename}
    """
    upload_dir = os.getenv("UPLOAD_DIR", "uploads")
    # Sanitize filename to prevent directory traversal
    safe_filename = os.path.basename(filename)
    rel_path = os.path.join("cars", car_id, "official", safe_filename)
    abs_path = os.path.normpath(os.path.join(upload_dir, rel_path))
    
    # Safety check: ensure the path is within upload_dir
    if not abs_path.startswith(os.path.normpath(upload_dir)):
        raise HTTPException(status_code=400, detail="Invalid path")

    if not os.path.exists(abs_path):
        raise HTTPException(status_code=404, detail="Official image not found")
    
    return FileResponse(abs_path)

@router.get("/cars/{car_id}/garage/{user_id}/{filename}")
def get_garage_car_image(
    car_id: str, 
    user_id: str, 
    filename: str, 
    current_user: models.User = Depends(auth.get_current_user_optional_token)
):
    """
    Serve garage images (Private - verify user identity).
    Path: /images/cars/{car_id}/garage/{user_id}/{filename}?token=...
    """
    # Authorization: Only owner or admin can access
    if current_user.id != user_id and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Not authorized to access this garage image"
        )
    
    upload_dir = os.getenv("UPLOAD_DIR", "uploads")
    safe_filename = os.path.basename(filename)
    
    # Check requested path structure: cars/{car_id}/garage/{user_id}/{filename}
    rel_path = os.path.join("cars", car_id, "garage", user_id, safe_filename)
    abs_path = os.path.normpath(os.path.join(upload_dir, rel_path))
    
    # Safety check
    if not abs_path.startswith(os.path.normpath(upload_dir)):
        raise HTTPException(status_code=400, detail="Invalid path")

    if os.path.exists(abs_path):
        return FileResponse(abs_path)
    
    # Fallback to current storage location pattern: garage/{user_id}/{filename}
    fallback_rel_path = os.path.join("garage", user_id, safe_filename)
    fallback_abs_path = os.path.normpath(os.path.join(upload_dir, fallback_rel_path))
    
    if os.path.exists(fallback_abs_path):
        return FileResponse(fallback_abs_path)
        
    raise HTTPException(status_code=404, detail="Garage image not found")

@router.get("/{path:path}")
def serve_any_image(path: str):
    """
    Fallback for any other images in the uploads directory.
    Matches paths like /images/some/path/image.jpg
    """
    upload_dir = os.getenv("UPLOAD_DIR", "uploads")
    # Sanitize path
    clean_path = os.path.normpath(path).lstrip(os.sep)
    abs_path = os.path.normpath(os.path.join(upload_dir, clean_path))
    
    # Safety check
    if not abs_path.startswith(os.path.normpath(upload_dir)):
        raise HTTPException(status_code=400, detail="Invalid path")
    
    if not os.path.exists(abs_path):
        raise HTTPException(status_code=404, detail="Image not found")
    
    # Basic privacy check for fallback: if path contains 'garage', it's probably sensitive
    # but we don't have current_user here without making it mandatory for all images.
    # Since specific garage routes are defined above, they will be matched first.
    if "garage" in clean_path.split(os.sep):
         # If it reached here, it means it didn't match the specific garage route
         # We might want to deny it just in case.
         raise HTTPException(status_code=403, detail="Direct access to garage images is restricted")

    return FileResponse(abs_path)

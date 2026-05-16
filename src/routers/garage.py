from fastapi import APIRouter, Depends, HTTPException, status, File, UploadFile
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from typing import List, Optional
import uuid
import os
from ..database import get_db
from .. import models, schemas, auth, storage

router = APIRouter(prefix="/garage", tags=["garage"])

@router.get("/summary", response_model=schemas.GarageSummary)
def get_garage_summary(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Get a statistical summary of the user's garage."""
    # Total cars (sum of quantities)
    total_cars = db.query(func.sum(models.UserGarage.quantity))\
        .filter(models.UserGarage.user_id == current_user.id).scalar() or 0
    
    # Unique casts (count of distinct car_id)
    unique_casts = db.query(func.count(models.UserGarage.car_id.distinct()))\
        .filter(models.UserGarage.user_id == current_user.id).scalar() or 0
        
    # Top year (year with most cars)
    top_year_row = db.query(models.HotWheelsCar.year, func.count(models.HotWheelsCar.id))\
        .join(models.UserGarage, models.UserGarage.car_id == models.HotWheelsCar.id)\
        .filter(models.UserGarage.user_id == current_user.id)\
        .group_by(models.HotWheelsCar.year)\
        .order_by(func.count(models.HotWheelsCar.id).desc())\
        .first()
    
    top_year = top_year_row[0] if top_year_row else None
    
    return {
        "total_cars": int(total_cars),
        "unique_casts": unique_casts,
        "top_year": top_year
    }

@router.get("/series-completion", response_model=List[schemas.SeriesCompletionItem])
def get_series_completion(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Calculate collection progress per series."""
    # 1. Get user's car counts per series
    user_series_counts = db.query(models.HotWheelsCar.series, func.count(models.HotWheelsCar.id))\
        .join(models.UserGarage, models.UserGarage.car_id == models.HotWheelsCar.id)\
        .filter(models.UserGarage.user_id == current_user.id)\
        .group_by(models.HotWheelsCar.series).all()
        
    # 2. Get global car counts per series
    global_series_counts = db.query(models.HotWheelsCar.series, func.count(models.HotWheelsCar.id))\
        .group_by(models.HotWheelsCar.series).all()
    
    global_map = {series: count for series, count in global_series_counts if series}
    
    results = []
    for series, owned_count in user_series_counts:
        if not series: continue
        total_in_series = global_map.get(series, 0)
        results.append({
            "series": series,
            "owned_count": owned_count,
            "total_in_series": total_in_series,
            "percentage": round((owned_count / total_in_series * 100), 2) if total_in_series > 0 else 0
        })
        
    return sorted(results, key=lambda x: x["percentage"], reverse=True)

@router.get("/series-detail", response_model=schemas.SeriesDetailResult)
def get_series_detail(
    series: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Get all cars in a series with per-car owned status for the current user."""
    all_cars = db.query(models.HotWheelsCar)\
        .filter(models.HotWheelsCar.series == series)\
        .order_by(models.HotWheelsCar.year, models.HotWheelsCar.toy_number)\
        .all()

    if not all_cars:
        raise HTTPException(status_code=404, detail="Series not found")

    owned_car_ids = {
        row.car_id
        for row in db.query(models.UserGarage.car_id)\
            .join(models.HotWheelsCar, models.HotWheelsCar.id == models.UserGarage.car_id)\
            .filter(
                models.UserGarage.user_id == current_user.id,
                models.HotWheelsCar.series == series
            ).all()
    }

    total = len(all_cars)
    owned = len(owned_car_ids)

    cars_out = [
        {
            "id": car.id,
            "name": car.name,
            "year": car.year,
            "color": car.color,
            "toy_number": car.toy_number,
            "image_url": car.image_url,
            "owned": car.id in owned_car_ids,
        }
        for car in all_cars
    ]

    return {
        "series": series,
        "total_in_series": total,
        "owned_count": owned,
        "percentage": round((owned / total * 100), 2) if total > 0 else 0.0,
        "cars": cars_out,
    }

@router.get("/model-completion", response_model=schemas.ModelCompletionResult)
def get_model_completion(
    model_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Get collection completion status for a specific model (cast).

    Returns all cars belonging to the model and which ones the user has collected.
    """
    # Verify model exists
    model = db.query(models.HotWheelsModel)\
        .filter(models.HotWheelsModel.id == model_id).first()
    if not model:
        raise HTTPException(status_code=404, detail="Model not found")

    # All cars for this model, ordered for display
    all_cars = db.query(models.HotWheelsCar)\
        .filter(models.HotWheelsCar.model_id == model_id)\
        .order_by(models.HotWheelsCar.year, models.HotWheelsCar.toy_number)\
        .all()

    # Car IDs the user owns within this model
    owned_car_ids = {
        row.car_id
        for row in db.query(models.UserGarage.car_id)\
            .join(models.HotWheelsCar, models.HotWheelsCar.id == models.UserGarage.car_id)\
            .filter(
                models.UserGarage.user_id == current_user.id,
                models.HotWheelsCar.model_id == model_id
            ).all()
    }

    total = len(all_cars)
    owned = len(owned_car_ids)

    cars_out = [
        {
            "id": car.id,
            "name": car.name,
            "year": car.year,
            "series": car.series,
            "color": car.color,
            "toy_number": car.toy_number,
            "image_url": car.image_url,
            "owned": car.id in owned_car_ids,
        }
        for car in all_cars
    ]

    return {
        "model_id": model_id,
        "model_name": model.name,
        "total_in_model": total,
        "owned_count": owned,
        "percentage": round((owned / total * 100), 2) if total > 0 else 0.0,
        "cars": cars_out,
    }

@router.get("/filter-options", response_model=schemas.GarageFilterOptions)
def get_garage_filter_options(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Dynamically extract unique filter options based on user's garage data."""
    # 1. Years and Series from joined HotWheelsCar
    base_query = db.query(models.HotWheelsCar)\
        .join(models.UserGarage, models.UserGarage.car_id == models.HotWheelsCar.id)\
        .filter(models.UserGarage.user_id == current_user.id)
    
    years = [r[0] for r in base_query.with_entities(models.HotWheelsCar.year).distinct().all() if r[0]]
    series = [r[0] for r in base_query.with_entities(models.HotWheelsCar.series).distinct().all() if r[0]]
    colors = [r[0] for r in base_query.with_entities(models.HotWheelsCar.color).distinct().all() if r[0]]
    names = [r[0] for r in base_query.with_entities(models.HotWheelsCar.name).distinct().all() if r[0]]
    
    # 2. Conditions from UserGarage
    conditions = [r[0] for r in db.query(models.UserGarage.condition)\
        .filter(models.UserGarage.user_id == current_user.id).distinct().all() if r[0]]
    
    return {
        "names": sorted(names),
        "years": sorted(years, reverse=True),
        "series": sorted(series),
        "colors": sorted(colors),
        "conditions": sorted(conditions)
    }

@router.get("", response_model=List[schemas.UserGarage])
def read_garage_me(
    name: Optional[str] = None,
    year: Optional[str] = None,
    series: Optional[str] = None,
    color: Optional[str] = None,
    toy_number: Optional[str] = None,
    base_num: Optional[str] = None,
    condition: Optional[str] = None,
    storage_location: Optional[str] = None,
    sort_by: str = "created_at",
    order: str = "desc",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Fetch the current authenticated user's entire garage with optional filters."""
    # Use joinedload to eager load car metadata (like image_url)
    query = db.query(models.UserGarage)\
        .options(joinedload(models.UserGarage.car))\
        .filter(models.UserGarage.user_id == current_user.id)
    
    # Apply filters that require join with HotWheelsCar
    # Note: We always join if we sort by car-specific fields
    needs_car_join = any([name, year, series, color, toy_number, base_num]) or sort_by in ["year", "name"]
    
    if needs_car_join:
        query = query.join(models.HotWheelsCar)
        if name:
            query = query.filter(models.HotWheelsCar.name.ilike(f"%{name}%"))
        if year:
            query = query.filter(models.HotWheelsCar.year == year)
        if series:
            query = query.filter(models.HotWheelsCar.series.ilike(f"%{series}%"))
        if color:
            query = query.filter(models.HotWheelsCar.color.ilike(f"%{color}%"))
        if toy_number:
            query = query.filter(models.HotWheelsCar.toy_number == toy_number)
        if base_num:
            query = query.filter(models.HotWheelsCar.base_num.ilike(f"%{base_num}%"))
            
    # Apply direct UserGarage filters
    if condition:
        query = query.filter(models.UserGarage.condition == condition)
    if storage_location:
        query = query.filter(models.UserGarage.storage_location.ilike(f"%{storage_location}%"))
        
    # Dynamic Sorting
    if sort_by == "year":
        sort_col = models.HotWheelsCar.year
    elif sort_by == "name":
        sort_col = models.HotWheelsCar.name
    else:
        # Default to UserGarage.created_at
        sort_col = models.UserGarage.created_at
        
    if order.lower() == "asc":
        query = query.order_by(sort_col.asc())
    else:
        query = query.order_by(sort_col.desc())

    return query.all()

@router.post("", response_model=schemas.UserGarage, status_code=status.HTTP_201_CREATED)
def add_to_garage(
    item_in: schemas.UserGarageCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Add a car to the user's garage."""
    # Check if the referenced car actually exists
    car = db.query(models.HotWheelsCar).filter(
        models.HotWheelsCar.id == item_in.car_id,
        models.HotWheelsCar.is_deprecated == False,
        models.HotWheelsCar.is_archived == False,
    ).first()
    if not car:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Car not found")
    
    new_item = models.UserGarage(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        car_id=item_in.car_id,
        quantity=item_in.quantity,
        condition=item_in.condition,
        storage_location=item_in.storage_location,
        notes=item_in.notes
    )
    
    db.add(new_item)
    try:
        db.commit()
        # Re-fetch with joinedload to ensure the returned object has car metadata for the UI
        res = db.query(models.UserGarage)\
            .options(joinedload(models.UserGarage.car))\
            .filter(models.UserGarage.id == new_item.id).first()
        return res
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
        
    return new_item

@router.get("/{item_id}", response_model=schemas.UserGarage)
def read_garage_item(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Fetch details of a specific item in the garage."""
    item = db.query(models.UserGarage)\
        .options(joinedload(models.UserGarage.car))\
        .filter(models.UserGarage.id == item_id).first()
        
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
        
    # Only the owner or an admin can access
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Not authorized to access this collection item"
        )
        
    return item

@router.put("/{item_id}", response_model=schemas.UserGarage)
def update_garage_item(
    item_id: str,
    item_update: schemas.UserGarageUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Update quantity, condition, or notes for a garage item."""
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
        
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")
        
    update_data = item_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(item, key, value)
        
    db.commit()
    
    # Re-fetch with joinedload to ensure the returned object has car metadata for the UI
    updated_item = db.query(models.UserGarage)\
        .options(joinedload(models.UserGarage.car))\
        .filter(models.UserGarage.id == item_id).first()
        
    return updated_item

@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_garage_item(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Remove an item from the garage."""
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
        
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")
        
    # Optional: delete image on delete
    if item.image_path:
        backend = storage.get_storage_backend()
        backend.delete_file(item.image_path)
        
    db.delete(item)
    db.commit()
    return None

@router.post("/{item_id}/image", response_model=schemas.GarageImage)
def upload_garage_image(
    item_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Upload an image for a garage item. Supported: JPEG, PNG, WEBP."""
    # 1. Fetch item and authorize
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    if item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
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
    
    # Path: cars/{car_id}/garage/{user_id}/{filename}
    rel_path = backend.save_file(file, sub_dir=f"cars/{item.car_id}/garage/{current_user.id}")
    
    # 4. Set as non-default by default (user can set it later)
    is_default = False

    # 5. Create GarageImage entry
    new_image = models.GarageImage(
        id=str(uuid.uuid4()),
        garage_item_id=item_id,
        car_id=item.car_id,
        user_id=current_user.id,
        image_path=rel_path,
        is_default=is_default
    )
    
    db.add(new_image)
    db.commit()
    db.refresh(new_image)
    return new_image

@router.get("/{item_id}/images", response_model=List[schemas.GarageImage])
def list_garage_images(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """List all images for a specific garage item."""
    # Verify ownership
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")
    
    return db.query(models.GarageImage).filter(models.GarageImage.garage_item_id == item_id).all()

@router.put("/{item_id}/images/{image_id}/default", response_model=schemas.GarageImage)
def set_default_garage_image(
    item_id: str,
    image_id: str,
    is_default: bool = True,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Set or unset a specific image as default for a garage item."""
    # Verify ownership of the item
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Verify the image exists and belongs to this item
    image = db.query(models.GarageImage).filter(
        models.GarageImage.id == image_id,
        models.GarageImage.garage_item_id == item_id
    ).first()
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")
    
    # If setting as default, unset other defaults for this item
    if is_default:
        db.query(models.GarageImage).filter(
            models.GarageImage.garage_item_id == item_id,
            models.GarageImage.id != image_id
        ).update({"is_default": False})
    
    # Set/unset this one as default
    image.is_default = is_default
    db.commit()
    db.refresh(image)
    return image

@router.put("/{item_id}/images/{image_id}/comment", response_model=schemas.GarageImage)
def update_garage_image_comment(
    item_id: str,
    image_id: str,
    comment: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Update the user-provided comment/label for a specific image."""
    # Verify ownership of the item
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Verify the image exists and belongs to this item
    image = db.query(models.GarageImage).filter(
        models.GarageImage.id == image_id,
        models.GarageImage.garage_item_id == item_id
    ).first()
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    # Update comment
    image.comment = comment
    db.commit()
    db.refresh(image)
    return image

@router.delete("/{item_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_garage_image(
    item_id: str,
    image_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Delete an image from a garage item."""
    # Verify ownership
    item = db.query(models.UserGarage).filter(models.UserGarage.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Verify image exists
    image = db.query(models.GarageImage).filter(
        models.GarageImage.id == image_id,
        models.GarageImage.garage_item_id == item_id
    ).first()
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")
    
    # Delete from storage
    backend = storage.get_storage_backend()
    backend.delete_file(image.image_path)
    
    # Delete from DB
    db.delete(image)
    db.commit()
    return None

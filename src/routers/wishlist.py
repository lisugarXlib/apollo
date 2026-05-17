from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional

from .. import models, schemas
from ..database import get_db
from .. import auth
import uuid

router = APIRouter(prefix="/wishlist", tags=["wishlist"])

@router.get("/filter-options", response_model=schemas.WishlistFilterOptions)
def get_wishlist_filter_options(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Dynamically extract unique filter options based on user's wishlist data."""
    base_query = db.query(models.HotWheelsCar)\
        .join(models.UserWishlist, models.UserWishlist.car_id == models.HotWheelsCar.id)\
        .filter(models.UserWishlist.user_id == current_user.id)
    
    years = [r[0] for r in base_query.with_entities(models.HotWheelsCar.year).distinct().all() if r[0]]
    series = [r[0] for r in base_query.with_entities(models.HotWheelsCar.series).distinct().all() if r[0]]
    colors = [r[0] for r in base_query.with_entities(models.HotWheelsCar.color).distinct().all() if r[0]]
    names = [r[0] for r in base_query.with_entities(models.HotWheelsCar.name).distinct().all() if r[0]]
    
    return {
        "names": sorted(names),
        "years": sorted(years, reverse=True),
        "series": sorted(series),
        "colors": sorted(colors)
    }

@router.get("/", response_model=List[schemas.UserWishlist])
def get_wishlist_items(
    name: Optional[str] = None,
    year: Optional[str] = None,
    series: Optional[str] = None,
    color: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    sort_by: str = "created_at",
    order: str = "desc",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Get all cars in the user's wishlist with optional filters."""
    query = db.query(models.UserWishlist)\
        .options(joinedload(models.UserWishlist.car))\
        .filter(models.UserWishlist.user_id == current_user.id)
        
    # Apply filters that require join with HotWheelsCar
    if any([name, year, series, color]) or sort_by in ["year", "name"]:
        # Use the relationship for joining to ensure consistency with joinedload
        query = query.join(models.UserWishlist.car)
        
        if name:
            query = query.filter(models.HotWheelsCar.name.ilike(f"%{name}%"))
        if year:
            query = query.filter(models.HotWheelsCar.year == year)
        if series:
            query = query.filter(models.HotWheelsCar.series.ilike(f"%{series}%"))
        if color:
            query = query.filter(models.HotWheelsCar.color.ilike(f"%{color}%"))

    # Dynamic Sorting
    if sort_by == "year":
        sort_col = models.HotWheelsCar.year
    elif sort_by == "name":
        sort_col = models.HotWheelsCar.name
    else:
        # Default to UserWishlist.created_at
        sort_col = getattr(models.UserWishlist, sort_by, models.UserWishlist.created_at)
        
    if order.lower() == "asc":
        query = query.order_by(sort_col.asc())
    else:
        query = query.order_by(sort_col.desc())
        
    items = query.offset(skip).limit(limit).all()
    return items

@router.get("/{item_id}", response_model=schemas.UserWishlist)
def get_wishlist_item(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Get a specific wishlist item by ID."""
    item = db.query(models.UserWishlist)\
        .options(joinedload(models.UserWishlist.car))\
        .filter(models.UserWishlist.id == item_id).first()
        
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wishlist item not found")
        
    if item.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this item")
        
    return item

@router.post("/", response_model=schemas.UserWishlist, status_code=status.HTTP_201_CREATED)
def add_to_wishlist(
    item_in: schemas.UserWishlistCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Add a car to the user's wishlist."""
    # Check if the referenced car actually exists
    car = db.query(models.HotWheelsCar).filter(
        models.HotWheelsCar.id == item_in.car_id,
        models.HotWheelsCar.is_deprecated == False,
        models.HotWheelsCar.is_archived == False,
    ).first()
    if not car:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Referenced car does not exist")
        
    # Check if already in wishlist
    existing = db.query(models.UserWishlist).filter(
        models.UserWishlist.user_id == current_user.id,
        models.UserWishlist.car_id == item_in.car_id
    ).first()
    if existing:
        return existing

    new_item = models.UserWishlist(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        car_id=item_in.car_id,
        notes=item_in.notes
    )
    
    db.add(new_item)
    db.commit()
    
    # Re-fetch with joinedload
    res = db.query(models.UserWishlist)\
        .options(joinedload(models.UserWishlist.car))\
        .filter(models.UserWishlist.id == new_item.id).first()
        
    return res

@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_wishlist(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Remove an item from the wishlist."""
    item = db.query(models.UserWishlist).filter(models.UserWishlist.id == item_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wishlist item not found")
        
    if item.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this item")
        
    db.delete(item)
    db.commit()

@router.post("/{item_id}/convert", response_model=schemas.UserGarage)
def convert_to_garage(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Convert a wishlist item to a garage item."""
    item = db.query(models.UserWishlist).filter(models.UserWishlist.id == item_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wishlist item not found")
        
    if item.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to convert this item")
        
    # Check if user already has it in garage
    existing_garage = db.query(models.UserGarage).filter(
        models.UserGarage.user_id == current_user.id,
        models.UserGarage.car_id == item.car_id
    ).first()
    
    if existing_garage:
        # User already has it, just delete from wishlist
        db.delete(item)
        db.commit()
        
        # Return the existing garage item
        res = db.query(models.UserGarage)\
            .options(joinedload(models.UserGarage.car))\
            .filter(models.UserGarage.id == existing_garage.id).first()
        return res
        
    # Create new garage item
    new_garage_item = models.UserGarage(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        car_id=item.car_id,
        quantity=1,
        condition="Near Mint (NM)",
        notes=item.notes  # Transfer notes if any
    )
    
    db.add(new_garage_item)
    db.delete(item)
    db.commit()
    
    # Re-fetch
    res = db.query(models.UserGarage)\
        .options(joinedload(models.UserGarage.car))\
        .filter(models.UserGarage.id == new_garage_item.id).first()
        
    return res

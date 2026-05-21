import os

# Force calculation engines to single-threaded at the absolute startup of the process.
# This prevents pre-initialized algebra libraries (OpenMP/MKL/OpenBLAS) from launching
# parallel thread pools inside sub-threads, completely resolving UNIX fork deadlocks during inference.
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import logging
import sys

# Configure apollo namespace logger to prevent silence or duplication under uvicorn
apollo_logger = logging.getLogger("apollo")
apollo_logger.setLevel(logging.INFO)

if not apollo_logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    handler.setFormatter(formatter)
    apollo_logger.addHandler(handler)
    apollo_logger.propagate = False

apollo_logger.info("Apollo logging system initialized and configured")

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
import os
from typing import List, Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

from . import models, schemas
from .database import engine, get_db, is_test_environment
from .routers import auth as auth_router, users, garage, admin, wishlist, images, admin_cars, recognition
from .auth import require_admin, get_current_user

def initialize_database():
    models.Base.metadata.create_all(bind=engine)


# Create tables at app import time for normal runtime only. Tests own schema
# setup through fixtures after dependency overrides are installed.
if not is_test_environment():
    initialize_database()

app = FastAPI(title="Argus Hot Wheels API", version="1.0.0")

# Configure CORS
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

# Add origins from environment variable (comma separated)
env_origins = os.getenv("CORS_ORIGINS", "")
if env_origins:
    origins.extend([origin.strip() for origin in env_origins.split(",") if origin.strip()])

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth_router.router)
app.include_router(users.router)
app.include_router(garage.router)
app.include_router(admin.router)
app.include_router(wishlist.router)
app.include_router(images.router)
app.include_router(admin_cars.router)
app.include_router(recognition.router)

# Routers handle static file serving securely via /images prefix
# Direct /uploads mount is removed for security
# app.mount("/uploads", StaticFiles(directory=upload_dir), name="uploads")

@app.get("/")
def read_root():
    return {"message": "Welcome to Argus Hot Wheels API Server"}

# ========================================
# Cars endpoints (hotwheels_cars)
# ========================================

@app.get("/cars/search", response_model=List[schemas.HotWheelsCar])
def search_cars(
    q: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Search for cars in the global database by name, series, or toy number.
    """
    query = db.query(models.HotWheelsCar)
    query = query.filter(
        models.HotWheelsCar.is_deprecated == False,
        models.HotWheelsCar.is_archived == False,
    )
    
    if q:
        search_filter = models.HotWheelsCar.name.ilike(f"%{q}%") | \
                        models.HotWheelsCar.series.ilike(f"%{q}%") | \
                        models.HotWheelsCar.toy_number.ilike(f"%{q}%")
        query = query.filter(search_filter)
    
    # Order by year desc, then name
    query = query.order_by(models.HotWheelsCar.year.desc(), models.HotWheelsCar.name.asc())
    
    return query.offset(skip).limit(limit).all()

# ========================================
# Models endpoints (hotwheels_models)
# ========================================

@app.get("/models/", response_model=List[schemas.HotWheelsModel])
def read_models(
    skip: int = 0,
    limit: int = 100,
    name: Optional[str] = None,
    category: Optional[str] = None,
    designer: Optional[str] = None,
    first_year: Optional[str] = None,
    sort_by: str = "name",
    order: str = "asc",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Fetch models with optional filters. All filters are AND-combined. Supports sorting."""
    query = db.query(models.HotWheelsModel)
    query = query.filter(
        models.HotWheelsModel.is_deprecated == False,
        models.HotWheelsModel.is_archived == False,
    )
    if name:
        query = query.filter(models.HotWheelsModel.name.ilike(f"%{name}%"))
    if category:
        query = query.filter(models.HotWheelsModel.category.ilike(f"%{category}%"))
    if designer:
        query = query.filter(models.HotWheelsModel.designer.ilike(f"%{designer}%"))
    if first_year:
        query = query.filter(models.HotWheelsModel.first_year == first_year)
    
    # Dynamic Sorting
    if hasattr(models.HotWheelsModel, sort_by):
        sort_col = getattr(models.HotWheelsModel, sort_by)
        if order.lower() == "desc":
            query = query.order_by(sort_col.desc())
        else:
            query = query.order_by(sort_col.asc())
    else:
        # Default sort
        query = query.order_by(models.HotWheelsModel.name.asc())

    models_db = query.offset(skip).limit(limit).all()
    return models_db

@app.get("/models/{model_id}", response_model=schemas.HotWheelsModelWithCars)
def read_model(
    model_id: str, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Fetch a single Hot Wheels model by ID, including its associated cars."""
    model_db = db.query(models.HotWheelsModel).filter(models.HotWheelsModel.id == model_id).first()
    if not model_db:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return model_db

@app.get("/models/{model_id}/cars", response_model=List[schemas.HotWheelsCar])
def read_model_cars(
    model_id: str, 
    sort_by: str = "year", 
    order: str = "asc", 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Fetch all cars belonging to a specific model. Supports sorting, defaults to year ascending."""
    model_db = db.query(models.HotWheelsModel).filter(models.HotWheelsModel.id == model_id).first()
    if not model_db:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    
    query = db.query(models.HotWheelsCar).filter(
        models.HotWheelsCar.model_id == model_id,
        models.HotWheelsCar.is_deprecated == False,
        models.HotWheelsCar.is_archived == False,
    )
    
    if hasattr(models.HotWheelsCar, sort_by):
        column = getattr(models.HotWheelsCar, sort_by)
        if order.lower() == "desc":
            query = query.order_by(column.desc())
        else:
            query = query.order_by(column.asc())
            
    cars_db = query.all()
    return cars_db

@app.post("/models/", response_model=schemas.HotWheelsModel, status_code=status.HTTP_201_CREATED)
def create_model(model: schemas.HotWheelsModelCreate, db: Session = Depends(get_db), admin_user: models.User = Depends(require_admin)):
    """Create a new model record."""
    db_model = models.HotWheelsModel(**model.model_dump())
    db.add(db_model)
    db.commit()
    db.refresh(db_model)
    return db_model

@app.put("/models/{model_id}", response_model=schemas.HotWheelsModel)
def update_model(model_id: str, model_update: schemas.HotWheelsModelUpdate, db: Session = Depends(get_db), admin_user: models.User = Depends(require_admin)):
    """Update an existing model record."""
    db_model = db.query(models.HotWheelsModel).filter(models.HotWheelsModel.id == model_id).first()
    if not db_model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    
    update_data = model_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_model, key, value)
    
    db.commit()
    db.refresh(db_model)
    return db_model

@app.delete("/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(model_id: str, db: Session = Depends(get_db), admin_user: models.User = Depends(require_admin)):
    """Delete a model and all its associated cars (cascade)."""
    db_model = db.query(models.HotWheelsModel).filter(models.HotWheelsModel.id == model_id).first()
    if not db_model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    db.delete(db_model)
    db.commit()


# ========================================
# Cars endpoints (hotwheels_cars)
# ========================================

@app.get("/cars/", response_model=List[schemas.HotWheelsCar])
def read_cars(
    skip: int = 0,
    limit: int = 100,
    name: Optional[str] = None,
    year: Optional[str] = None,
    color: Optional[str] = None,
    series: Optional[str] = None,
    toy_number: Optional[str] = None,
    country: Optional[str] = None,
    model_id: Optional[str] = None,
    base_num: Optional[str] = None,
    sort_by: str = "created_at",
    order: str = "desc",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Fetch cars with optional filters. All filters are AND-combined."""
    query = db.query(models.HotWheelsCar)
    query = query.filter(
        models.HotWheelsCar.is_deprecated == False,
        models.HotWheelsCar.is_archived == False,
    )
    if name:
        query = query.filter(models.HotWheelsCar.name.ilike(f"%{name}%"))
    if year:
        query = query.filter(models.HotWheelsCar.year == year)
    if color:
        query = query.filter(models.HotWheelsCar.color.ilike(f"%{color}%"))
    if series:
        query = query.filter(models.HotWheelsCar.series.ilike(f"%{series}%"))
    if toy_number:
        query = query.filter(models.HotWheelsCar.toy_number == toy_number)
    if country:
        query = query.filter(models.HotWheelsCar.country.ilike(f"%{country}%"))
    if base_num:
        query = query.filter(models.HotWheelsCar.base_num.ilike(f"%{base_num}%"))
    if model_id is not None:
        query = query.filter(models.HotWheelsCar.model_id == model_id)
    
    # Dynamic Sorting
    sort_col = getattr(models.HotWheelsCar, sort_by, models.HotWheelsCar.created_at)
    if order.lower() == "asc":
        query = query.order_by(sort_col.asc())
    else:
        query = query.order_by(sort_col.desc())

    cars_db = query.offset(skip).limit(limit).all()
    return cars_db

@app.get("/cars/{car_id}", response_model=schemas.HotWheelsCar)
def read_car(
    car_id: str, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Fetch a single Hot Wheels car record by ID."""
    car_db = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == car_id).first()
    if not car_db:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Car not found")
    return car_db

@app.post("/cars/", response_model=schemas.HotWheelsCar, status_code=status.HTTP_201_CREATED)
def create_car(car: schemas.HotWheelsCarCreate, db: Session = Depends(get_db), admin_user: models.User = Depends(require_admin)):
    """Create a new car record."""
    if car.model_id:
        db_model = db.query(models.HotWheelsModel).filter(models.HotWheelsModel.id == car.model_id).first()
        if not db_model:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provided model_id does not exist")
            
    car_dict = car.model_dump()
    from .utils import id_generator
    if not car_dict.get('id'):
        car_dict["id"] = id_generator.generate_car_id(
            model_id=car_dict.get("model_id"),
            toy_number=car_dict.get("toy_number"),
            year=car_dict.get("year"),
            color=car_dict.get("color"),
            tampo=car_dict.get("tampo"),
            series=car_dict.get("series")
        )
            
    db_car = models.HotWheelsCar(**car_dict)
    db.add(db_car)
    try:
        db.commit()
        db.refresh(db_car)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return db_car

@app.put("/cars/{car_id}", response_model=schemas.HotWheelsCar)
def update_car(car_id: str, car_update: schemas.HotWheelsCarUpdate, db: Session = Depends(get_db), admin_user: models.User = Depends(require_admin)):
    """Update an existing car record."""
    db_car = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == car_id).first()
    if not db_car:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Car not found")
        
    update_data = car_update.model_dump(exclude_unset=True)
    if update_data.get("model_id"):
        db_model = db.query(models.HotWheelsModel).filter(models.HotWheelsModel.id == update_data["model_id"]).first()
        if not db_model:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provided model_id does not exist")
            
    for key, value in update_data.items():
        setattr(db_car, key, value)
        
    try:
        db.commit()
        db.refresh(db_car)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        
    return db_car

@app.delete("/cars/{car_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_car(car_id: str, db: Session = Depends(get_db), admin_user: models.User = Depends(require_admin)):
    """Delete a car record."""
    db_car = db.query(models.HotWheelsCar).filter(models.HotWheelsCar.id == car_id).first()
    if not db_car:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Car not found")
    db.delete(db_car)
    db.commit()

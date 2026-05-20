from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, Boolean, UniqueConstraint, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
try:
    from .database import Base
except ImportError:
    from database import Base

class HotWheelsModel(Base):
    __tablename__ = "hotwheels_models"

    id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    page_url = Column(String, unique=True, index=True, nullable=True)
    image_url = Column(String, nullable=True)
    first_year = Column(String, nullable=True)
    designer = Column(String, nullable=True)
    category = Column(String, nullable=True)
    is_deprecated = Column(Boolean, default=False, nullable=False)
    is_archived = Column(Boolean, default=False, nullable=False)
    status_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    # One-to-many relationship with hotwheels_cars
    cars = relationship("HotWheelsCar", back_populates="model", cascade="all, delete-orphan")


class HotWheelsCar(Base):
    __tablename__ = "hotwheels_cars"

    id = Column(String, primary_key=True, index=True)
    model_id = Column(String, ForeignKey("hotwheels_models.id"), nullable=True)
    name = Column(String, nullable=False, index=True)
    series = Column(String, nullable=True)
    year = Column(String, nullable=True, index=True)
    toy_number = Column(String, nullable=True)
    color = Column(String, nullable=True)
    tampo = Column(String, nullable=True)
    base_color = Column(String, nullable=True)
    base_num = Column(String, nullable=True)
    country = Column(String, nullable=True)
    designer = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    page_url = Column(String, nullable=True)
    is_deprecated = Column(Boolean, default=False, nullable=False)
    is_archived = Column(Boolean, default=False, nullable=False)
    status_reason = Column(Text, nullable=True)
    image_vector = Column(Vector(512), nullable=True)  # Added for image similarity support
    created_at = Column(DateTime, server_default=func.now())

    # Many-to-one relationship with hotwheels_models
    model = relationship("HotWheelsModel", back_populates="cars")
    images = relationship("CarImage", back_populates="car", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    first_name = Column(String, nullable=True)
    last_name = Column(String, nullable=True)
    age = Column(Integer, nullable=True)
    role = Column(String, default="user")
    is_active = Column(Boolean, default=True)
    is_email_verified = Column(Boolean, default=False)
    must_change_password = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    auth_providers = relationship("UserAuthProvider", back_populates="user", cascade="all, delete-orphan")
    garage_items = relationship("UserGarage", back_populates="user", cascade="all, delete-orphan")
    wishlist_items = relationship("UserWishlist", back_populates="user", cascade="all, delete-orphan")


class UserAuthProvider(Base):
    __tablename__ = "user_auth_providers"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String, nullable=False)  # 'local', 'google', etc.
    provider_user_id = Column(String, nullable=True)  # local mode is NULL
    hashed_password = Column(String, nullable=True)  # local mode is NOT NULL
    created_at = Column(DateTime, server_default=func.now())

    # Relationships
    user = relationship("User", back_populates="auth_providers")

    __table_args__ = (UniqueConstraint('user_id', 'provider', name='uix_user_provider'),)


class UserGarage(Base):
    __tablename__ = "user_garage"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    car_id = Column(String, ForeignKey("hotwheels_cars.id"), nullable=False)
    quantity = Column(Integer, default=0)
    condition = Column(String, nullable=True)  # mint, loose, custom, etc.
    storage_location = Column(String, nullable=True)  # Physical storage location
    notes = Column(Text, nullable=True)
    image_path = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="garage_items")
    car = relationship("HotWheelsCar")
    images = relationship("GarageImage", back_populates="garage_item", cascade="all, delete-orphan")


class UserWishlist(Base):
    __tablename__ = "user_wishlist"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    car_id = Column(String, ForeignKey("hotwheels_cars.id"), nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    # Relationships
    user = relationship("User", back_populates="wishlist_items")
    car = relationship("HotWheelsCar")


class ImportHistory(Base):
    __tablename__ = "import_history"

    id = Column(Integer, primary_key=True, index=True)
    version = Column(String, unique=True, index=True, nullable=False)
    description = Column(Text, nullable=True)
    imported_at = Column(DateTime, server_default=func.now())
    
    # Delta statistics
    models_added = Column(Integer, default=0)
    models_updated = Column(Integer, default=0)
    cars_added = Column(Integer, default=0)
    cars_updated = Column(Integer, default=0)
    
    # Status/Metadata
    status = Column(String, default="success")  # success, failed
    error_message = Column(Text, nullable=True)
    schema_version = Column(String, nullable=True)
    producer = Column(String, nullable=True)
    generator_version = Column(String, nullable=True)
    generated_at = Column(String, nullable=True)
    model_count = Column(Integer, nullable=True)
    car_count = Column(Integer, nullable=True)
    models_checksum = Column(String, nullable=True)
    cars_checksum = Column(String, nullable=True)
    manifest_checksum = Column(String, nullable=True)

class DataSyncAuditLog(Base):
    __tablename__ = "data_sync_audit_logs"

    id = Column(String, primary_key=True, index=True)
    action = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    actor = Column(String, nullable=True)
    data_pack_version = Column(String, nullable=True, index=True)
    schema_version = Column(String, nullable=True)
    models_affected = Column(Integer, default=0)
    cars_affected = Column(Integer, default=0)
    garage_rows_affected = Column(Integer, default=0)
    wishlist_rows_affected = Column(Integer, default=0)
    car_images_affected = Column(Integer, default=0)
    garage_images_affected = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    rollback_hint = Column(Text, nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

class CarIdentityAlias(Base):
    __tablename__ = "car_identity_aliases"

    id = Column(String, primary_key=True, index=True)
    old_car_id = Column(String, ForeignKey("hotwheels_cars.id"), nullable=False, index=True)
    canonical_car_id = Column(String, ForeignKey("hotwheels_cars.id"), nullable=False, index=True)
    reason = Column(Text, nullable=False)
    created_by = Column(String, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    garage_rows_migrated = Column(Integer, default=0)
    wishlist_rows_migrated = Column(Integer, default=0)
    car_images_migrated = Column(Integer, default=0)
    garage_images_migrated = Column(Integer, default=0)

class CarImage(Base):
    __tablename__ = "car_images"

    id = Column(String, primary_key=True, index=True)
    car_id = Column(String, ForeignKey("hotwheels_cars.id", ondelete="CASCADE"), nullable=False, index=True)
    image_path = Column(String, nullable=True)
    external_url = Column(String, nullable=True)
    is_default = Column(Boolean, default=False)
    source = Column(String, nullable=True)  # e.g., 'admin_upload', 'crawler'
    created_at = Column(DateTime, server_default=func.now())

    # Relationships
    car = relationship("HotWheelsCar", back_populates="images")


class GarageImage(Base):
    __tablename__ = "garage_images"

    id = Column(String, primary_key=True, index=True)
    garage_item_id = Column(String, ForeignKey("user_garage.id", ondelete="CASCADE"), nullable=False, index=True)
    car_id = Column(String, ForeignKey("hotwheels_cars.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    image_path = Column(String, nullable=False)
    comment = Column(String, nullable=True) # User-provided label for the image
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())

    # Relationships
    garage_item = relationship("UserGarage", back_populates="images")
    car = relationship("HotWheelsCar")
    user = relationship("User")


class RecognitionJob(Base):
    __tablename__ = "recognition_jobs"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mode = Column(String, nullable=False, default="underside")
    requested_tier = Column(String, nullable=False, default="standard")
    resolved_tier = Column(String, nullable=False, default="standard")
    provider = Column(String, nullable=False, default="paddleocr")
    provider_version = Column(String, nullable=True)
    status = Column(String, nullable=False, default="queued", index=True)
    image_path = Column(String, nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    user = relationship("User")
    result = relationship("RecognitionResult", back_populates="job", cascade="all, delete-orphan", uselist=False)
    candidates = relationship("RecognitionCandidate", back_populates="job", cascade="all, delete-orphan")
    feedback = relationship("RecognitionFeedback", back_populates="job", cascade="all, delete-orphan")


class RecognitionResult(Base):
    __tablename__ = "recognition_results"

    id = Column(String, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("recognition_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String, nullable=False)
    tier = Column(String, nullable=False)
    profile = Column(String, nullable=True)
    raw_text = Column(Text, nullable=True)
    fields_json = Column(Text, nullable=True)
    model_candidates_json = Column(Text, nullable=True)
    debug_json = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    job = relationship("RecognitionJob", back_populates="result")


class RecognitionCandidate(Base):
    __tablename__ = "recognition_candidates"

    id = Column(String, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("recognition_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    car_id = Column(String, ForeignKey("hotwheels_cars.id", ondelete="CASCADE"), nullable=False, index=True)
    rank = Column(Integer, nullable=False)
    score = Column(Float, nullable=False)
    evidence_json = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    job = relationship("RecognitionJob", back_populates="candidates")
    car = relationship("HotWheelsCar")


class RecognitionFeedback(Base):
    __tablename__ = "recognition_feedback"

    id = Column(String, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("recognition_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    selected_car_id = Column(String, ForeignKey("hotwheels_cars.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String, nullable=False, default="confirm_only")
    created_at = Column(DateTime, server_default=func.now())

    job = relationship("RecognitionJob", back_populates="feedback")
    user = relationship("User")
    selected_car = relationship("HotWheelsCar")

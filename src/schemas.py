from pydantic import BaseModel, computed_field, Field
from typing import Optional, List
from datetime import datetime
from .storage import get_storage_backend

# ========================================
# HotWheelsCar Schemas
# ========================================

class HotWheelsCarBase(BaseModel):
    name: str
    series: Optional[str] = None
    year: Optional[str] = None
    toy_number: Optional[str] = None
    color: Optional[str] = None
    tampo: Optional[str] = None
    base_color: Optional[str] = None
    base_num: Optional[str] = None
    country: Optional[str] = None
    designer: Optional[str] = None
    raw_image_url: Optional[str] = Field(default=None, alias="image_url")
    description: Optional[str] = None
    page_url: Optional[str] = None
    is_deprecated: bool = False
    is_archived: bool = False
    status_reason: Optional[str] = None

class HotWheelsCarCreate(HotWheelsCarBase):
    id: Optional[str] = None
    model_id: Optional[str] = None

class HotWheelsCarUpdate(HotWheelsCarBase):
    name: Optional[str] = None

class HotWheelsCar(HotWheelsCarBase):
    id: str
    model_id: Optional[str] = None
    created_at: Optional[datetime] = None
    images: List['CarImage'] = []

    @computed_field
    @property
    def image_url(self) -> Optional[str]:
        # 1. Try to find a default image in the 'images' list
        default_img = next((img for img in self.images if img.is_default), None)
        if default_img:
            return default_img.image_url
        
        # 2. Fallback to the original image_url from the DB
        url = self.raw_image_url
        if url and not url.startswith(("http://", "https://")):
            # If it's a relative path, use storage backend to get full URL
            return get_storage_backend().get_file_url(url)
        return url

    class Config:
        from_attributes = True

# ========================================
# Image Schemas
# ========================================

class CarImageBase(BaseModel):
    car_id: str
    is_default: bool = False
    source: Optional[str] = None

class CarImageCreate(CarImageBase):
    pass

class CarImage(CarImageBase):
    id: str
    image_path: Optional[str] = None
    external_url: Optional[str] = None
    created_at: datetime

    @computed_field
    def image_url(self) -> Optional[str]:
        if self.external_url:
            return self.external_url
        if self.image_path:
            # For admin/official images, is_private=False
            return get_storage_backend().get_file_url(self.image_path, is_private=False)
        return None

    class Config:
        from_attributes = True

class GarageImageBase(BaseModel):
    garage_item_id: str
    car_id: str
    is_default: bool = False
    comment: Optional[str] = None

class GarageImageCreate(GarageImageBase):
    pass

class GarageImage(GarageImageBase):
    id: str
    user_id: str
    image_path: str
    created_at: datetime

    @computed_field
    def image_url(self) -> str:
        # Garage images are private
        return get_storage_backend().get_file_url(self.image_path, is_private=True)

    class Config:
        from_attributes = True

# ========================================
# HotWheelsModel Schemas
# ========================================

class HotWheelsModelBase(BaseModel):
    name: str
    description: Optional[str] = None
    page_url: Optional[str] = None
    image_url: Optional[str] = None
    first_year: Optional[str] = None
    designer: Optional[str] = None
    category: Optional[str] = None
    is_deprecated: bool = False
    is_archived: bool = False
    status_reason: Optional[str] = None

class HotWheelsModelCreate(HotWheelsModelBase):
    id: Optional[str] = None

class HotWheelsModelUpdate(HotWheelsModelBase):
    name: Optional[str] = None

class HotWheelsModel(HotWheelsModelBase):
    id: str
    created_at: Optional[datetime] = None
    # Note: excluding cars back-population by default to avoid huge payloads.
    # We can create a HotWheelsModelWithCars schema if needed.

    class Config:
        from_attributes = True

class HotWheelsModelWithCars(HotWheelsModel):
    cars: List[HotWheelsCar] = []


# ========================================
# User Schemas
# ========================================

class UserBase(BaseModel):
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    age: Optional[int] = None

class UserCreate(UserBase):
    password: str

class UserUpdate(UserBase):
    email: Optional[str] = None
    password: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    age: Optional[int] = None

class UserAdminUpdate(UserUpdate):
    role: Optional[str] = None
    is_active: Optional[bool] = None
    is_email_verified: Optional[bool] = None
    must_change_password: Optional[bool] = None

class User(UserBase):
    id: str
    role: str
    is_active: bool
    is_email_verified: bool
    must_change_password: bool
    created_at: datetime
    updated_at: datetime
    garage_items: List['UserGarage'] = []

    class Config:
        from_attributes = True


# ========================================
# UserGarage Schemas
# ========================================

class UserGarageBase(BaseModel):
    car_id: str
    quantity: int = 1
    condition: Optional[str] = None
    storage_location: Optional[str] = None
    notes: Optional[str] = None
    raw_image_url: Optional[str] = Field(default=None, alias="image_url")

class UserGarageCreate(UserGarageBase):
    pass

class UserGarageUpdate(BaseModel):
    quantity: Optional[int] = None
    condition: Optional[str] = None
    storage_location: Optional[str] = None
    notes: Optional[str] = None

class UserGarage(UserGarageBase):
    id: str
    user_id: str
    image_path: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    car: Optional['HotWheelsCar'] = None
    images: List[GarageImage] = []

    @computed_field
    @property
    def image_url(self) -> Optional[str]:
        # 1. Try to find a default image in the 'images' list (user-uploaded)
        default_img = next((img for img in self.images if img.is_default), None)
        if default_img:
            return default_img.image_url
        
        # 2. Fallback to the original image_url from the DB (manual override/legacy)
        if self.raw_image_url:
            url = self.raw_image_url
            if url and not url.startswith(("http://", "https://")):
                # Garage images are private
                return get_storage_backend().get_file_url(url, is_private=True)
            return url
            
        # 3. Fallback to the car's official image_url
        if self.car:
            return self.car.image_url
            
        return None

    class Config:
        from_attributes = True

# ========================================
# UserWishlist Schemas
# ========================================

class UserWishlistBase(BaseModel):
    car_id: str
    notes: Optional[str] = None

class UserWishlistCreate(UserWishlistBase):
    pass

class UserWishlist(UserWishlistBase):
    id: str
    user_id: str
    created_at: datetime
    car: Optional['HotWheelsCar'] = None

    class Config:
        from_attributes = True

# Statistics / Summary Schemas
class GarageSummary(BaseModel):
    total_cars: int
    unique_casts: int
    top_year: Optional[str] = None

class AdminStats(BaseModel):
    total_models: int
    total_registered_users: int
    total_cars: int
    total_series: int

class SeriesCompletionItem(BaseModel):

    series: str
    owned_count: int
    total_in_series: int
    percentage: float

class SeriesDetailCar(BaseModel):
    id: str
    name: str
    year: Optional[str] = None
    color: Optional[str] = None
    toy_number: Optional[str] = None
    image_url: Optional[str] = None
    owned: bool

class SeriesDetailResult(BaseModel):
    series: str
    total_in_series: int
    owned_count: int
    percentage: float
    cars: List[SeriesDetailCar] = []

class ModelCompletionCar(BaseModel):
    id: str
    name: str
    year: Optional[str] = None
    series: Optional[str] = None
    color: Optional[str] = None
    toy_number: Optional[str] = None
    image_url: Optional[str] = None
    owned: bool

class ModelCompletionResult(BaseModel):
    model_id: str
    model_name: str
    total_in_model: int
    owned_count: int
    percentage: float
    cars: List[ModelCompletionCar] = []

class GarageFilterOptions(BaseModel):
    names: List[str]
    years: List[str]
    series: List[str]
    colors: List[str]
    conditions: List[str]

class WishlistFilterOptions(BaseModel):
    names: List[str]
    years: List[str]
    series: List[str]
    colors: List[str]

class GlobalFilterOptions(BaseModel):
    # Car-level suggestions
    names: List[str] = []
    years: List[str] = []
    series: List[str] = []
    colors: List[str] = []
    
    # Model-level suggestions
    designers: List[str] = []
    categories: List[str] = []
    first_years: List[str] = []


# Update User forward ref
User.model_rebuild()
HotWheelsCar.model_rebuild()
UserGarage.model_rebuild()


# ========================================
# Auth Schemas
# ========================================

class LoginRequest(BaseModel):
    email: str
    password: str

class GoogleLoginRequest(BaseModel):
    id_token: str

class Token(BaseModel):
    access_token: str
    token_type: str
    user: User

class ForgotPasswordRequest(BaseModel):
    email: str

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


# ========================================
# Recognition Schemas
# ========================================

class RecognitionModelCandidate(BaseModel):
    text: str
    score: float
    source_lines: List[str] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)


class RecognitionOCRResult(BaseModel):
    provider: str
    tier: str
    profile: Optional[str] = None
    raw_text: Optional[str] = None
    confidence: Optional[float] = None
    model_candidates: List[RecognitionModelCandidate] = Field(default_factory=list)
    product_code: Optional[str] = None
    base_code: Optional[str] = None
    country: Optional[str] = None
    copyright_year: Optional[str] = None
    raw_tokens: List[str] = Field(default_factory=list)


class RecognitionCandidateResult(BaseModel):
    car_id: str
    model_id: Optional[str] = None
    name: str
    series: Optional[str] = None
    year: Optional[str] = None
    toy_number: Optional[str] = None
    color: Optional[str] = None
    tampo: Optional[str] = None
    base_num: Optional[str] = None
    image_url: Optional[str] = None
    score: float
    evidence: dict = Field(default_factory=dict)


class RecognitionJobResult(BaseModel):
    job_id: str
    status: str
    mode: str
    requested_tier: str
    resolved_tier: str
    provider: str
    provider_version: Optional[str] = None
    ocr: Optional[RecognitionOCRResult] = None
    candidates: List[RecognitionCandidateResult] = Field(default_factory=list)
    error_message: Optional[str] = None


class RecognitionConfirmRequest(BaseModel):
    car_id: str
    action: str = "confirm_only"
    garage_payload: Optional[dict] = None


# ========================================
# Admin & Import Schemas
# ========================================

class ImportHistoryBase(BaseModel):
    version: str
    description: Optional[str] = None
    schema_version: Optional[str] = None
    producer: Optional[str] = None
    generator_version: Optional[str] = None
    generated_at: Optional[str] = None
    model_count: Optional[int] = None
    car_count: Optional[int] = None
    models_checksum: Optional[str] = None
    cars_checksum: Optional[str] = None
    manifest_checksum: Optional[str] = None
    models_added: int = 0
    models_updated: int = 0
    cars_added: int = 0
    cars_updated: int = 0
    status: str = "success"
    error_message: Optional[str] = None

class ImportHistory(ImportHistoryBase):
    id: int
    imported_at: datetime

    class Config:
        from_attributes = True

class ImportSummary(BaseModel):
    version: str
    description: Optional[str] = None
    schema_version: Optional[str] = None
    models_added: int
    models_updated: int
    cars_added: int
    cars_updated: int
    total_models: int
    total_cars: int
    message: str

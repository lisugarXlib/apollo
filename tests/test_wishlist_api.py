import pytest
from fastapi.testclient import TestClient
from src.main import app
from src.database import Base, get_db
from src import models, auth
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid

# Boilerplate for test DB
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_wishlist.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()

def create_test_user(email="test@example.com", role="user"):
    db = TestingSessionLocal()
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email=email, role=role, is_active=True, is_email_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()
    
    token = auth.create_access_token({"sub": user_id, "role": role})
    return token, user_id

def create_test_car(car_id="car1", name="Test Car", year="2023", series="HW Wishlist"):
    db = TestingSessionLocal()
    car = models.HotWheelsCar(id=car_id, name=name, year=year, series=series)
    db.add(car)
    db.commit()
    db.close()
    return car_id

def test_add_to_wishlist():
    token, user_id = create_test_user()
    car_id = create_test_car()

    headers = {"Authorization": f"Bearer {token}"}
    response = client.post("/wishlist/", json={"car_id": car_id, "notes": "Really want this"}, headers=headers)
    assert response.status_code == 201
    data = response.json()
    assert data["car_id"] == car_id
    assert data["notes"] == "Really want this"
    
    # Check it exists in DB
    db = TestingSessionLocal()
    wl_item = db.query(models.UserWishlist).filter(models.UserWishlist.id == data["id"]).first()
    assert wl_item is not None
    db.close()

def test_add_nonexistent_car_to_wishlist():
    token, user_id = create_test_user()
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post("/wishlist/", json={"car_id": "nonexistent"}, headers=headers)
    assert response.status_code == 400

def test_get_wishlist():
    token, user_id = create_test_user()
    car_id = create_test_car("car2")
    
    db = TestingSessionLocal()
    wl_item = models.UserWishlist(id="wl-1", user_id=user_id, car_id=car_id, notes="My wish")
    db.add(wl_item)
    db.commit()
    db.close()

    headers = {"Authorization": f"Bearer {token}"}
    response = client.get("/wishlist/", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1
    assert any(d["car_id"] == car_id for d in data)

def test_delete_wishlist_item():
    token, user_id = create_test_user()
    car_id = create_test_car("car3")
    
    db = TestingSessionLocal()
    wl_item = models.UserWishlist(id="wl-delete-1", user_id=user_id, car_id=car_id)
    db.add(wl_item)
    db.commit()
    db.close()

    headers = {"Authorization": f"Bearer {token}"}
    response = client.delete("/wishlist/wl-delete-1", headers=headers)
    assert response.status_code == 204
    
    db = TestingSessionLocal()
    deleted = db.query(models.UserWishlist).filter(models.UserWishlist.id == "wl-delete-1").first()
    assert deleted is None
    db.close()

def test_convert_to_garage():
    token, user_id = create_test_user()
    car_id = create_test_car("car4")
    
    db = TestingSessionLocal()
    wl_item = models.UserWishlist(id="wl-convert-1", user_id=user_id, car_id=car_id, notes="Got it")
    db.add(wl_item)
    db.commit()
    db.close()

    headers = {"Authorization": f"Bearer {token}"}
    response = client.post("/wishlist/wl-convert-1/convert", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["car_id"] == car_id
    assert data["notes"] == "Got it"
    assert data["quantity"] == 1
    
    db = TestingSessionLocal()
    # Check wishlist deleted
    deleted = db.query(models.UserWishlist).filter(models.UserWishlist.id == "wl-convert-1").first()
    assert deleted is None
    
    # Check garage item created
    garage_item = db.query(models.UserGarage).filter(models.UserGarage.car_id == car_id, models.UserGarage.user_id == user_id).first()
    assert garage_item is not None
    db.close()

def test_get_single_wishlist_item():
    token, user_id = create_test_user()
    car_id = create_test_car("car-get-1")
    
    db = TestingSessionLocal()
    wl_item = models.UserWishlist(id="wl-get-1", user_id=user_id, car_id=car_id, notes="Need this")
    db.add(wl_item)
    db.commit()
    db.close()

    headers = {"Authorization": f"Bearer {token}"}
    res_get = client.get("/wishlist/wl-get-1", headers=headers)
    assert res_get.status_code == 200
    assert res_get.json()["id"] == "wl-get-1"
    assert res_get.json()["car_id"] == car_id

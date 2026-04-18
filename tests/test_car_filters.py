"""
Tests for Car API filter functionality.
Tests the GET /cars/ endpoint with various filter combinations.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.database import Base, get_db
from src import models

# Use in-memory SQLite for tests
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_temp.db"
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
    """Create tables and seed test data before each test, drop after."""
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    
    db = TestingSessionLocal()
    # Seed a model
    model = models.HotWheelsModel(id="test-model-id", name="Test Model", page_url="http://test/model1", category="Truck", designer="Jun Imai")
    db.add(model)
    db.commit()
    
    from src.utils import id_generator
    cars = [
        models.HotWheelsCar(model_id="test-model-id", name="Mustang GT", year="2026", color="Blue", series="HW Euro", toy_number="JJJ01", country="Malaysia"),
        models.HotWheelsCar(model_id="test-model-id", name="Mustang GT", year="2026", color="Red", series="HW Euro", toy_number="JJJ02", country="Malaysia"),
        models.HotWheelsCar(model_id="test-model-id", name="Mustang GT", year="2025", color="Blue", series="Factory Fresh", toy_number="HYW01", country="Thailand"),
        models.HotWheelsCar(model_id="test-model-id", name="Camaro SS", year="2026", color="Black", series="HW Speed", toy_number="JJJ03", country="Malaysia"),
        models.HotWheelsCar(model_id="test-model-id", name="Civic Type R", year="2026", color="Blue", series="HW Euro", toy_number="JJJ04", country="Vietnam"),
    ]
    for car in cars:
        car.id = id_generator.generate_car_id(car.model_id, car.toy_number, car.year, car.color, None, car.series)
        
    db.add_all(cars)
    db.commit()
    db.close()
    
    yield
    
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


class TestCarFilters:
    """Test GET /cars/ with various filter parameters."""

    def test_no_filter(self):
        """Without filters, should return all 5 cars."""
        response = client.get("/cars/")
        assert response.status_code == 200
        assert len(response.json()) == 5

    def test_filter_by_year(self):
        """Filter by year=2026 should return 4 cars."""
        response = client.get("/cars/?year=2026")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 4
        assert all(car["year"] == "2026" for car in data)

    def test_filter_by_color(self):
        """Filter by color=Blue (fuzzy) should return 3 cars."""
        response = client.get("/cars/?color=Blue")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3
        assert all("blue" in car["color"].lower() for car in data)

    def test_filter_by_name(self):
        """Filter by name=Mustang (fuzzy) should return 3 Mustang cars."""
        response = client.get("/cars/?name=Mustang")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3
        assert all("Mustang" in car["name"] for car in data)

    def test_filter_by_series(self):
        """Filter by series=Euro (fuzzy) should return 3 HW Euro cars."""
        response = client.get("/cars/?series=Euro")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3
        assert all("Euro" in car["series"] for car in data)

    def test_filter_by_toy_number(self):
        """Filter by exact toy_number should return 1 car."""
        response = client.get("/cars/?toy_number=JJJ03")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Camaro SS"

    def test_filter_by_country(self):
        """Filter by country=Malaysia (fuzzy) should return 3 cars."""
        response = client.get("/cars/?country=Malaysia")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3

    def test_filter_by_model_id(self):
        """Filter by model_id=1 should return all 5 cars (all belong to model 1)."""
        response = client.get("/cars/?model_id=test-model-id")
        assert response.status_code == 200
        assert len(response.json()) == 5

    def test_combined_year_and_color(self):
        """Combine year=2026 + color=Blue should return 2 cars."""
        response = client.get("/cars/?year=2026&color=Blue")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        assert all(car["year"] == "2026" and "blue" in car["color"].lower() for car in data)

    def test_combined_name_year_color(self):
        """Combine name=Mustang + year=2026 + color=Red should return 1 car."""
        response = client.get("/cars/?name=Mustang&year=2026&color=Red")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["color"] == "Red"
        assert data[0]["toy_number"] == "JJJ02"

    def test_no_results(self):
        """Filter with impossible combination should return empty list."""
        response = client.get("/cars/?year=1900")
        assert response.status_code == 200
        assert len(response.json()) == 0

    def test_pagination_with_filter(self):
        """Pagination should work with filters."""
        response = client.get("/cars/?year=2026&limit=2&skip=0")
        assert response.status_code == 200
        assert len(response.json()) == 2

        response2 = client.get("/cars/?year=2026&limit=2&skip=2")
        assert response2.status_code == 200
        assert len(response2.json()) == 2

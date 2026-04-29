"""
Tests for Model API filter functionality.
Tests the GET /models/ endpoint with various filter combinations.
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
    # Seed a user for authentication
    user = models.User(id="test-user", email="test@example.com", role="user", is_active=True)
    db.add(user)
    
    test_models = [
        models.HotWheelsModel(id="test-1", name="Morgan Super 3", page_url="http://test/m1", category="Sports Car", designer="Jun Imai", first_year="2025"),
        models.HotWheelsModel(id="test-2", name="Mustang GT", page_url="http://test/m2", category="Muscle Car", designer="Brendon Vetuskey", first_year="2020"),
        models.HotWheelsModel(id="test-3", name="Civic Type R", page_url="http://test/m3", category="Sports Car", designer="Jun Imai", first_year="2018"),
        models.HotWheelsModel(id="test-4", name="Ford F-150", page_url="http://test/m4", category="Truck", designer="Ryu Asada", first_year="2025"),
        models.HotWheelsModel(id="test-5", name="Porsche 911 GT3", page_url="http://test/m5", category="Sports Car", designer="Brendon Vetuskey", first_year="2022"),
    ]
    db.add_all(test_models)
    db.commit()
    db.close()

    yield

    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


class TestModelFilters:
    """Test GET /models/ with various filter parameters."""

    @pytest.fixture(autouse=True)
    def setup_token(self):
        from src import auth
        self.token = auth.create_access_token({"sub": "test-user", "role": "user"})

    def test_no_filter(self):
        """Without filters, should return all 5 models."""
        response = client.get("/models/", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        assert len(response.json()) == 5

    def test_filter_by_name(self):
        """Filter by name=Morgan (fuzzy) should return 1 model."""
        response = client.get("/models/?name=Morgan", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Morgan Super 3"

    def test_filter_by_name_partial(self):
        """Filter by partial name should work (fuzzy match)."""
        response = client.get("/models/?name=GT", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        # Mustang GT, Porsche 911 GT3
        assert len(data) == 2

    def test_filter_by_category(self):
        """Filter by category=Sports Car should return 3 models."""
        response = client.get("/models/?category=Sports Car", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3

    def test_filter_by_category_partial(self):
        """Partial category match should work."""
        response = client.get("/models/?category=Truck", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Ford F-150"

    def test_filter_by_designer(self):
        """Filter by designer=Jun should return 2 models (fuzzy)."""
        response = client.get("/models/?designer=Jun", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    def test_filter_by_first_year(self):
        """Filter by first_year=2025 (exact) should return 2 models."""
        response = client.get("/models/?first_year=2025", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    def test_combined_category_and_designer(self):
        """Combine category=Sports Car + designer=Jun should return 2."""
        response = client.get("/models/?category=Sports Car&designer=Jun", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    def test_combined_category_and_first_year(self):
        """Combine category=Sports Car + first_year=2025 should return 1."""
        response = client.get("/models/?category=Sports Car&first_year=2025", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Morgan Super 3"

    def test_combined_all_filters(self):
        """Use all 4 filters together."""
        response = client.get("/models/?name=Morgan&category=Sports&designer=Jun&first_year=2025", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Morgan Super 3"

    def test_no_results(self):
        """Impossible filter combination returns empty list."""
        response = client.get("/models/?name=Ferrari", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        assert len(response.json()) == 0

    def test_pagination_with_filter(self):
        """Pagination should work with filters."""
        response = client.get("/models/?category=Sports Car&limit=2&skip=0", headers={"Authorization": f"Bearer {self.token}"})
        assert response.status_code == 200
        assert len(response.json()) == 2

        response2 = client.get("/models/?category=Sports Car&limit=2&skip=2", headers={"Authorization": f"Bearer {self.token}"})
        assert response2.status_code == 200
        assert len(response2.json()) == 1

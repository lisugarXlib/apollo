import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.database import Base, get_db
from src import models

# Use file-based SQLite for tests to ensure tables persist across connections
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_api.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

# app.dependency_overrides[get_db] = override_get_db # Moved to fixture
client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()

def test_register_user_success():
    """Test successful user registration."""
    response = client.post(
        "/auth/register",
        json={
            "email": "newuser@example.com",
            "password": "strongpassword",
            "first_name": "New",
            "last_name": "User",
            "age": 25
        }
    )
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "newuser@example.com"
    assert data["first_name"] == "New"
    assert "id" in data
    assert "password" not in data # Should not return password
    
    # Verify in DB
    db = TestingSessionLocal()
    user = db.query(models.User).filter_by(email="newuser@example.com").first()
    assert user is not None
    assert user.first_name == "New"
    assert len(user.auth_providers) == 1
    assert user.auth_providers[0].provider == "local"
    db.close()

def test_register_user_duplicate_email():
    """Test registration with existing email fails."""
    # Register first user
    client.post(
        "/auth/register",
        json={"email": "dup@example.com", "password": "pass"}
    )
    
    # Register second user with same email
    response = client.post(
        "/auth/register",
        json={"email": "dup@example.com", "password": "pass2"}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Email already registered"

def test_login_success():
    """Test successful login after verification."""
    email = "login_success@example.com"
    password = "secretpassword"
    
    # 1. Register
    client.post("/auth/register", json={"email": email, "password": password})
    
    # 2. Verify email (needed for login)
    db = TestingSessionLocal()
    user = db.query(models.User).filter_by(email=email).first()
    user.is_email_verified = True
    db.commit()
    db.close()
    
    # 3. Login
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == email

def test_login_unverified_email():
    """Test login fails if email not verified."""
    email = "unverified@example.com"
    password = "pass"
    client.post("/auth/register", json={"email": email, "password": password})
    
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 403
    assert "Email not verified" in response.json()["detail"]

def test_login_wrong_password():
    """Test login fails with wrong password."""
    email = "wrong_pw@example.com"
    password = "pass"
    client.post("/auth/register", json={"email": email, "password": password})
    
    response = client.post("/auth/login", data={"username": email, "password": "wrongpassword"})
    assert response.status_code == 401
    assert "Incorrect email or password" in response.json()["detail"]

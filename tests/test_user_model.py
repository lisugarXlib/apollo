import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from src.database import Base
from src import models
from datetime import datetime
import uuid

# Use in-memory SQLite for testing models
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)

def test_user_creation(db):
    """Test creating a user and verifying fields."""
    user_id = str(uuid.uuid4())
    user = models.User(
        id=user_id,
        email="test@example.com",
        first_name="Test",
        last_name="User",
        age=30,
        role="user",
        is_active=True,
        is_email_verified=False,
        must_change_password=False
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    assert user.id == user_id
    assert user.email == "test@example.com"
    assert user.first_name == "Test"
    assert user.last_name == "User"
    assert user.age == 30
    assert user.role == "user"
    assert user.is_active is True
    assert user.is_email_verified is False
    assert user.must_change_password is False
    assert isinstance(user.created_at, datetime)
    assert isinstance(user.updated_at, datetime)

def test_user_unique_email(db):
    """Test that email must be unique."""
    user1 = models.User(
        id=str(uuid.uuid4()),
        email="duplicate@example.com",
        first_name="User1"
    )
    db.add(user1)
    db.commit()

    user2 = models.User(
        id=str(uuid.uuid4()),
        email="duplicate@example.com",
        first_name="User2"
    )
    db.add(user2)
    
    with pytest.raises(Exception): # SQLAlchemy IntegrityError
        db.commit()

def test_user_nullable_fields(db):
    """Test creating user with only required fields."""
    user_id = str(uuid.uuid4())
    user = models.User(
        id=user_id,
        email="minimal@example.com"
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    assert user.id == user_id
    assert user.first_name is None
    assert user.role == "user" # Check default
    assert user.is_active is True # Check default

def test_user_auth_provider_relationship(db):
    """Test relationship between User and UserAuthProvider."""
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email="auth@example.com")
    db.add(user)
    db.commit()

    auth_id = str(uuid.uuid4())
    auth = models.UserAuthProvider(
        id=auth_id,
        user_id=user_id,
        provider="local",
        hashed_password="hashed_content"
    )
    db.add(auth)
    db.commit()
    db.refresh(user)

    assert len(user.auth_providers) == 1
    assert user.auth_providers[0].provider == "local"
    assert user.auth_providers[0].hashed_password == "hashed_content"
    assert user.auth_providers[0].user == user

def test_auth_provider_unique_constraint(db):
    """Test that a user cannot have duplicate providers."""
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email="unique_provider@example.com")
    db.add(user)
    db.commit()

    auth1 = models.UserAuthProvider(
        id=str(uuid.uuid4()),
        user_id=user_id,
        provider="local",
        hashed_password="pw1"
    )
    db.add(auth1)
    db.commit()

    auth2 = models.UserAuthProvider(
        id=str(uuid.uuid4()),
        user_id=user_id,
        provider="local",
        hashed_password="pw2"
    )
    db.add(auth2)
    
    with pytest.raises(Exception): # IntegrityError
        db.commit()

def test_user_cascade_delete(db):
    """Test that deleting a user deletes their auth providers."""
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email="cascade@example.com")
    db.add(user)
    
    auth = models.UserAuthProvider(
        id=str(uuid.uuid4()),
        user_id=user_id,
        provider="local",
        hashed_password="pw"
    )
    db.add(auth)
    db.commit()

    db.delete(user)
    db.commit()

    remaining_auths = db.query(models.UserAuthProvider).filter_by(user_id=user_id).all()
    assert len(remaining_auths) == 0

def test_user_garage_relationship(db):
    """Test relationship between User and UserGarage."""
    # Create user
    user_id = str(uuid.uuid4())
    user = models.User(id=user_id, email="garage@example.com")
    db.add(user)
    
    # Create car (needed for FK)
    car_id = "car-123"
    car = models.HotWheelsCar(id=car_id, name="Test Car")
    db.add(car)
    db.commit()

    # Add to garage
    garage_id = str(uuid.uuid4())
    item = models.UserGarage(
        id=garage_id,
        user_id=user_id,
        car_id=car_id,
        quantity=5,
        condition="mint",
        notes="First one"
    )
    db.add(item)
    db.commit()
    db.refresh(user)

    assert len(user.garage_items) == 1
    assert user.garage_items[0].car_id == car_id
    assert user.garage_items[0].quantity == 5
    assert user.garage_items[0].car == car
    assert user.garage_items[0].user == user

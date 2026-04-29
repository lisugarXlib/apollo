import os
import sys
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from src.database import Base

# Add the 'src' directory to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

# Testing database configuration
# If TEST_DATABASE_URL is set (e.g., to a Postgres URL), use it. 
# Otherwise, fall back to an in-memory SQLite database.
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")

@pytest.fixture(scope="session")
def engine():
    connect_args = {}
    if TEST_DATABASE_URL.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    
    engine = create_engine(TEST_DATABASE_URL, connect_args=connect_args)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)

@pytest.fixture
def db(engine):
    """Provides a transactional database session for a test."""
    connection = engine.connect()
    transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()

    yield session

    session.close()
    transaction.rollback()
    connection.close()

@pytest.fixture
def test_user_token():
    """Provides a valid JWT token for a test user without requiring DB persistence in the fixture itself."""
    from src import auth
    import uuid
    user_id = str(uuid.uuid4())
    return auth.create_access_token({"sub": user_id, "role": "user"})

@pytest.fixture
def test_admin_token():
    """Provides a valid JWT token for an admin user."""
    from src import auth
    import uuid
    user_id = str(uuid.uuid4())
    return auth.create_access_token({"sub": user_id, "role": "admin"})

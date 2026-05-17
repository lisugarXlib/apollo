import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

# Find the project root dir (one level up from src/) 
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Load environment variables from .env
load_dotenv(os.path.join(BASE_DIR, ".env"))

def is_test_environment() -> bool:
    return os.getenv("APP_ENV") == "test" or "PYTEST_CURRENT_TEST" in os.environ

# Database URL configuration
# In tests, never let .env DATABASE_URL point collection at local Postgres.
if is_test_environment():
    SQLALCHEMY_DATABASE_URL = os.getenv(
        "TEST_DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'test_verify.db')}",
    )
else:
    # Priority: Environment variable (DATABASE_URL) > Default SQLite path
    SQLALCHEMY_DATABASE_URL = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'hotwheels.db')}"
    )

# Create engine with appropriate settings based on DB type
if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL, connect_args=connect_args
    )
else:
    # Postgres or other high-concurrency databases benefit from explicit pooling
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        pool_recycle=1800,
    )
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependency for FastAPI endpoints
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

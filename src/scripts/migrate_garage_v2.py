import sys
import os
from sqlalchemy import text
from dotenv import load_dotenv

# Add the project root to sys.path to import internal modules
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

# Load .env file
load_dotenv(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env")))

from src.database import engine

def migrate():
    print("🚀 Starting database migration for UserGarage (v2)...")
    try:
        with engine.connect() as connection:
            # Check if column exists first (PostgreSQL specific check)
            check_query = text("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name='user_garage' AND column_name='storage_location';
            """)
            result = connection.execute(check_query).fetchone()
            
            if not result:
                print("➕ Adding 'storage_location' column to 'user_garage' table...")
                connection.execute(text("ALTER TABLE user_garage ADD COLUMN storage_location VARCHAR;"))
                connection.commit()
                print("✅ Migration successful!")
            else:
                print("ℹ️ Column 'storage_location' already exists. Skipping.")
                
    except Exception as e:
        print(f"❌ Migration failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    migrate()

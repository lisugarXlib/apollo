import os
import sys
import sqlite3
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models import Base, User, UserAuthProvider, UserGarage, HotWheelsModel, HotWheelsCar
from database import SQLALCHEMY_DATABASE_URL, engine

def migrate():
    print(f"🚀 Starting migration to {SQLALCHEMY_DATABASE_URL}")
    
    if "sqlite" in SQLALCHEMY_DATABASE_URL:
        print("❌ Error: DATABASE_URL is still pointing to SQLite. Please set DATABASE_URL to a PostgreSQL connection string.")
        return

    # 1. Create tables in Postgres
    print("🛠️ Creating tables in PostgreSQL...")
    Base.metadata.create_all(bind=engine)
    
    # 2. Connect to SQLite
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sqlite_db_path = os.path.join(os.path.dirname(BASE_DIR), "hotwheels.db")
    
    if not os.path.exists(sqlite_db_path):
        # Check if it's in the apollo root instead
        sqlite_db_path = os.path.join(BASE_DIR, "hotwheels.db")
        
    if not os.path.exists(sqlite_db_path):
        print(f"⚠️ Source SQLite database not found at {sqlite_db_path}")
        return

    print(f"📂 Reading from SQLite: {sqlite_db_path}")
    sqlite_conn = sqlite3.connect(sqlite_db_path)
    sqlite_conn.row_factory = sqlite3.Row
    
    # 3. Migration Session
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    
    try:
        # Migration order matters due to Foreign Keys
        tables = [
            ("hotwheels_models", HotWheelsModel),
            ("hotwheels_cars", HotWheelsCar),
            ("users", User),
            ("user_auth_providers", UserAuthProvider),
            ("user_garage", UserGarage),
        ]
        
        for table_name, ModelClass in tables:
            print(f"📦 Migrating table: {table_name}...")
            cursor = sqlite_conn.execute(f"SELECT * FROM {table_name}")
            rows = cursor.fetchall()
            
            count = 0
            for row in rows:
                data = dict(row)
                # Postgres is stricter about types, but SQLAlchemy covers most of it
                obj = ModelClass(**data)
                db.merge(obj)  # Use merge to handle potential existing data
                count += 1
                if count % 100 == 0:
                    db.commit()
            
            db.commit()
            print(f"✅ Migrated {count} rows for {table_name}")
            
        print("\n🎉 Migration completed successfully!")
        
    except Exception as e:
        print(f"💥 Migration failed: {e}")
        db.rollback()
    finally:
        db.close()
        sqlite_conn.close()

if __name__ == "__main__":
    migrate()

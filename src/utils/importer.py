import sqlite3
import os
from datetime import datetime
from sqlalchemy.orm import Session
from src.models import HotWheelsModel, HotWheelsCar
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy import insert as sqla_insert

class DataPackImporter:
    def __init__(self, db_session: Session):
        self.db = db_session

    def import_from_sqlite(self, sqlite_path: str):
        """Import data from an Argus-generated SQLite release pack."""
        if not os.path.exists(sqlite_path):
            raise FileNotFoundError(f"Data pack not found at {sqlite_path}")

        print(f"📥 Importing data from {sqlite_path}...")
        conn = sqlite3.connect(sqlite_path)
        conn.row_factory = sqlite3.Row
        
        try:
            # 1. Import Models
            self._import_models(conn)
            
            # 2. Import Cars
            self._import_cars(conn)
            
            self.db.commit()
            print("🎉 Data pack import successful!")
            
        except Exception as e:
            self.db.rollback()
            print(f"💥 Import failed: {e}")
            raise
        finally:
            conn.close()

    def _parse_date(self, date_str):
        if not date_str:
            return None
        if isinstance(date_str, datetime):
            return date_str
        try:
            # Try SQLite default format
            return datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
        except ValueError:
            try:
                # Try ISO format
                return datetime.fromisoformat(date_str)
            except ValueError:
                return None

    def _import_models(self, conn: sqlite3.Connection):
        cursor = conn.execute("SELECT * FROM hotwheels_models")
        rows = cursor.fetchall()
        print(f"  📦 Processing {len(rows)} models...")
        
        count = 0
        for row in rows:
            data = dict(row)
            # Convert dates
            if 'created_at' in data:
                data['created_at'] = self._parse_date(data['created_at'])
            
            # Use merge for idempotency across different DB backends
            model = HotWheelsModel(**data)
            self.db.merge(model)
            count += 1
            if count % 100 == 0:
                self.db.flush()
        
        self.db.flush()
        print(f"  ✅ {count} models upserted.")

    def _import_cars(self, conn: sqlite3.Connection):
        cursor = conn.execute("SELECT * FROM hotwheels_cars")
        rows = cursor.fetchall()
        print(f"  📦 Processing {len(rows)} cars...")
        
        count = 0
        for row in rows:
            data = dict(row)
            # Convert dates
            if 'created_at' in data:
                data['created_at'] = self._parse_date(data['created_at'])
            
            car = HotWheelsCar(**data)
            self.db.merge(car)
            count += 1
            if count % 100 == 0:
                self.db.flush()
                
        self.db.flush()
        print(f"  ✅ {count} cars upserted.")

def run_import(sqlite_path: str):
    """Utility function to run import from a script or CLI."""
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        importer = DataPackImporter(db)
        importer.import_from_sqlite(sqlite_path)
    finally:
        db.close()

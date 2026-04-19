import sqlite3
import os
from datetime import datetime
from sqlalchemy.orm import Session
from src.models import HotWheelsModel, HotWheelsCar, ImportHistory
from sqlalchemy import select, func

class DataPackImporter:
    def __init__(self, db_session: Session):
        self.db = db_session

    def get_pack_metadata(self, sqlite_path: str):
        """Extract metadata from the SQLite data pack."""
        if not os.path.exists(sqlite_path):
            raise FileNotFoundError(f"Data pack not found at {sqlite_path}")

        conn = sqlite3.connect(sqlite_path)
        conn.row_factory = sqlite3.Row
        try:
            cursor = conn.execute("SELECT * FROM pack_metadata LIMIT 1")
            row = cursor.fetchone()
            if row:
                return dict(row)
            return None
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def import_from_sqlite(self, sqlite_path: str):
        """
        Import data from an Argus-generated SQLite release pack.
        Returns a dictionary with import statistics and metadata.
        """
        if not os.path.exists(sqlite_path):
            raise FileNotFoundError(f"Data pack not found at {sqlite_path}")

        # 1. Get Pack Metadata
        metadata = self.get_pack_metadata(sqlite_path)
        version = metadata['version'] if metadata else f"legacy_{datetime.now().strftime('%Y%m%d')}"
        description = metadata['description'] if metadata else "Legacy data pack (no metadata)"

        print(f"📥 Importing data pack version: {version}")
        conn = sqlite3.connect(sqlite_path)
        conn.row_factory = sqlite3.Row
        
        try:
            # 2. Track existing IDs for delta calculation
            existing_model_ids = {id for id, in self.db.query(HotWheelsModel.id).all()}
            existing_car_ids = {id for id, in self.db.query(HotWheelsCar.id).all()}

            # 3. Import Models
            model_stats = self._import_models(conn, existing_model_ids)
            
            # 4. Import Cars
            car_stats = self._import_cars(conn, existing_car_ids)
            
            # 5. Record History
            history = ImportHistory(
                version=version,
                description=description,
                models_added=model_stats['added'],
                models_updated=model_stats['updated'],
                cars_added=car_stats['added'],
                cars_updated=car_stats['updated'],
                status="success"
            )
            self.db.add(history)
            self.db.commit()

            # 6. Final counts
            total_models = self.db.query(func.count(HotWheelsModel.id)).scalar()
            total_cars = self.db.query(func.count(HotWheelsCar.id)).scalar()

            print(f"🎉 Import successful! Added {model_stats['added']} models, {car_stats['added']} cars.")

            return {
                "version": version,
                "description": description,
                "models_added": model_stats['added'],
                "models_updated": model_stats['updated'],
                "cars_added": car_stats['added'],
                "cars_updated": car_stats['updated'],
                "total_models": total_models,
                "total_cars": total_cars,
                "message": "Data pack imported successfully."
            }
            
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
            return datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
        except ValueError:
            try:
                return datetime.fromisoformat(date_str)
            except ValueError:
                return None

    def _import_models(self, conn: sqlite3.Connection, existing_ids: set):
        cursor = conn.execute("SELECT * FROM hotwheels_models")
        rows = cursor.fetchall()
        
        added = 0
        updated = 0
        
        for row in rows:
            data = dict(row)
            if 'created_at' in data:
                data['created_at'] = self._parse_date(data['created_at'])
            
            model_id = str(data['id'])
            if model_id in existing_ids:
                updated += 1
            else:
                added += 1
                
            model = HotWheelsModel(**data)
            self.db.merge(model)
            if (added + updated) % 100 == 0:
                self.db.flush()
        
        self.db.flush()
        return {"added": added, "updated": updated}

    def _import_cars(self, conn: sqlite3.Connection, existing_ids: set):
        cursor = conn.execute("SELECT * FROM hotwheels_cars")
        rows = cursor.fetchall()
        
        added = 0
        updated = 0
        
        for row in rows:
            data = dict(row)
            if 'created_at' in data:
                data['created_at'] = self._parse_date(data['created_at'])
            
            car_id = str(data['id'])
            if car_id in existing_ids:
                updated += 1
            else:
                added += 1
                
            car = HotWheelsCar(**data)
            self.db.merge(car)
            if (added + updated) % 100 == 0:
                self.db.flush()
                
        self.db.flush()
        return {"added": added, "updated": updated}

def run_import(sqlite_path: str):
    """Utility function to run import from a script or CLI."""
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        importer = DataPackImporter(db)
        return importer.import_from_sqlite(sqlite_path)
    finally:
        db.close()

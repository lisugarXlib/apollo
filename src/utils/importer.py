import sqlite3
import os
from datetime import datetime
from sqlalchemy.orm import Session
from src import models
from src.models import HotWheelsModel, HotWheelsCar, ImportHistory
from sqlalchemy import select, func

class DataPackImporter:
    SUPPORTED_SCHEMA_VERSIONS = {"1.0"}
    LEGACY_SCHEMA_VERSION = "legacy"
    REQUIRED_TABLES = {"pack_metadata", "hotwheels_models", "hotwheels_cars"}
    REQUIRED_COLUMNS = {
        "pack_metadata": {"version", "schema_version"},
        "hotwheels_models": {"id", "name"},
        "hotwheels_cars": {"id", "name"},
    }
    MODEL_COLUMNS = {
        column.name for column in HotWheelsModel.__table__.columns
        if column.name != "image_vector"
    }
    CAR_COLUMNS = {
        column.name for column in HotWheelsCar.__table__.columns
        if column.name != "image_vector"
    }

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

    def validate_pack_structure(self, sqlite_path: str, allow_legacy_schema=False):
        conn = sqlite3.connect(sqlite_path)
        try:
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            missing_tables = sorted(self.REQUIRED_TABLES - tables)
            if missing_tables:
                raise ValueError(f"Data pack is missing required tables: {', '.join(missing_tables)}")

            for table_name, required_columns in self.REQUIRED_COLUMNS.items():
                columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
                effective_required = set(required_columns)
                if allow_legacy_schema and table_name == "pack_metadata":
                    effective_required.discard("schema_version")
                missing_columns = sorted(effective_required - columns)
                if missing_columns:
                    raise ValueError(
                        f"Data pack table '{table_name}' is missing required columns: "
                        f"{', '.join(missing_columns)}"
                    )
        finally:
            conn.close()

    def validate_schema_version(self, metadata, allow_legacy_schema=False):
        """Validate data pack schema compatibility before importing rows."""
        schema_version = metadata.get("schema_version") if metadata else None

        if not schema_version:
            if allow_legacy_schema:
                return {
                    "schema_version": self.LEGACY_SCHEMA_VERSION,
                    "legacy_schema": True,
                }
            raise ValueError(
                "Data pack is missing required schema_version. "
                "Regenerate the pack with Argus schema_version support or pass "
                "allow_legacy_schema=True for an explicit legacy import."
            )

        schema_version = str(schema_version)
        if schema_version not in self.SUPPORTED_SCHEMA_VERSIONS:
            supported = ", ".join(sorted(self.SUPPORTED_SCHEMA_VERSIONS))
            raise ValueError(
                f"Unsupported data pack schema_version '{schema_version}'. "
                f"Supported schema versions: {supported}."
            )

        return {
            "schema_version": schema_version,
            "legacy_schema": False,
        }

    def _ensure_version_not_imported(self, version: str):
        existing = self.db.execute(
            select(ImportHistory).where(ImportHistory.version == version)
        ).scalar_one_or_none()
        if existing:
            raise ValueError(f"Data pack version '{version}' has already been imported.")

    def import_from_sqlite(self, sqlite_path: str, allow_legacy_schema=False):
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
        schema_info = self.validate_schema_version(metadata, allow_legacy_schema=allow_legacy_schema)
        self._ensure_version_not_imported(version)
        self.validate_pack_structure(sqlite_path, allow_legacy_schema=allow_legacy_schema)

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
                "schema_version": schema_info["schema_version"],
                "legacy_schema": schema_info["legacy_schema"],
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
            data = {key: value for key, value in data.items() if key in self.MODEL_COLUMNS}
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
            data = {key: value for key, value in data.items() if key in self.CAR_COLUMNS}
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

    def preview_missing_records(self, sqlite_path: str):
        """Report existing base records that are absent from a candidate data pack."""
        if not os.path.exists(sqlite_path):
            raise FileNotFoundError(f"Data pack not found at {sqlite_path}")
        self.validate_pack_structure(sqlite_path, allow_legacy_schema=True)

        conn = sqlite3.connect(sqlite_path)
        try:
            pack_model_ids = {str(row[0]) for row in conn.execute("SELECT id FROM hotwheels_models").fetchall()}
            pack_car_ids = {str(row[0]) for row in conn.execute("SELECT id FROM hotwheels_cars").fetchall()}
        finally:
            conn.close()

        existing_model_ids = {id for id, in self.db.query(HotWheelsModel.id).all()}
        existing_car_ids = {id for id, in self.db.query(HotWheelsCar.id).all()}
        missing_model_ids = sorted(existing_model_ids - pack_model_ids)
        missing_car_ids = sorted(existing_car_ids - pack_car_ids)

        garage_refs = self.db.query(func.count(models.UserGarage.id)).filter(
            models.UserGarage.car_id.in_(missing_car_ids)
        ).scalar() if missing_car_ids else 0
        wishlist_refs = self.db.query(func.count(models.UserWishlist.id)).filter(
            models.UserWishlist.car_id.in_(missing_car_ids)
        ).scalar() if missing_car_ids else 0
        car_image_refs = self.db.query(func.count(models.CarImage.id)).filter(
            models.CarImage.car_id.in_(missing_car_ids)
        ).scalar() if missing_car_ids else 0
        garage_image_refs = self.db.query(func.count(models.GarageImage.id)).filter(
            models.GarageImage.car_id.in_(missing_car_ids)
        ).scalar() if missing_car_ids else 0

        return {
            "missing_model_ids": missing_model_ids,
            "missing_car_ids": missing_car_ids,
            "missing_models": len(missing_model_ids),
            "missing_cars": len(missing_car_ids),
            "references": {
                "user_garage": garage_refs,
                "user_wishlist": wishlist_refs,
                "car_images": car_image_refs,
                "garage_images": garage_image_refs,
            },
        }

def run_import(sqlite_path: str):
    """Utility function to run import from a script or CLI."""
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        importer = DataPackImporter(db)
        return importer.import_from_sqlite(sqlite_path)
    finally:
        db.close()

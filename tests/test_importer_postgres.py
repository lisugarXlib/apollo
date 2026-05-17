import pytest
import sqlite3
import os
from datetime import datetime
from src.models import HotWheelsModel, HotWheelsCar, UserGarage, UserWishlist
from src.utils.importer import DataPackImporter

def create_mock_sqlite(path, version='v1', schema_version='1.0', include_schema_version=True):
    """Creates a temporary SQLite file with known data for testing."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE hotwheels_models (id TEXT PRIMARY KEY, name TEXT, first_year TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE hotwheels_cars (id TEXT PRIMARY KEY, model_id TEXT, name TEXT, year TEXT, color TEXT, created_at TEXT)")
    if include_schema_version:
        conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT, schema_version TEXT)")
    else:
        conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT)")
    
    # Insert initial data
    conn.execute("INSERT INTO hotwheels_models VALUES ('m1', 'Original Model Name', '2020', '2026-01-01 10:00:00')")
    conn.execute("INSERT INTO hotwheels_cars VALUES ('c1', 'm1', 'Original Car Name', '2020', 'Blue', '2026-01-01 10:00:00')")
    if include_schema_version:
        conn.execute("INSERT INTO pack_metadata VALUES (?, 'Test pack', ?)", (version, schema_version))
    else:
        conn.execute("INSERT INTO pack_metadata VALUES (?, 'Test pack')", (version,))
    
    conn.commit()
    conn.close()

def update_mock_sqlite(path, version='v2'):
    """Updates the mock SQLite to test UPSERT (overwrite)."""
    conn = sqlite3.connect(path)
    # Change name of m1 and c1
    conn.execute("UPDATE hotwheels_models SET name = 'Updated Model Name' WHERE id = 'm1'")
    conn.execute("UPDATE hotwheels_cars SET name = 'Updated Car Name', color = 'Red' WHERE id = 'c1'")
    # Add a new car
    conn.execute("INSERT INTO hotwheels_cars VALUES ('c2', 'm1', 'New Car', '2021', 'Yellow', '2026-01-02 12:00:00')")
    # Update version
    conn.execute("UPDATE pack_metadata SET version = ?", (version,))
    
    conn.commit()
    conn.close()

def test_importer_upsert_logic(db, tmp_path):
    """Verify that importer overwrites existing data if ID matches (UPSERT)."""
    sqlite_path = str(tmp_path / "test_pack.db")
    create_mock_sqlite(sqlite_path)
    
    importer = DataPackImporter(db)
    
    # 1. Initial Import
    result = importer.import_from_sqlite(sqlite_path)
    assert result["schema_version"] == "1.0"
    assert result["legacy_schema"] is False
    
    model = db.query(HotWheelsModel).filter_by(id='m1').first()
    car = db.query(HotWheelsCar).filter_by(id='c1').first()
    
    assert model.name == 'Original Model Name'
    assert car.name == 'Original Car Name'
    assert car.color == 'Blue'
    
    # 2. Update SQLite and Re-import
    update_mock_sqlite(sqlite_path)
    importer.import_from_sqlite(sqlite_path)
    
    # Refresh objects from DB
    db.expire_all()
    model_updated = db.query(HotWheelsModel).filter_by(id='m1').first()
    car_updated = db.query(HotWheelsCar).filter_by(id='c1').first()
    car_new = db.query(HotWheelsCar).filter_by(id='c2').first()
    
    # Verify Overwrite (UPSERT)
    assert model_updated.name == 'Updated Model Name'
    assert car_updated.name == 'Updated Car Name'
    assert car_updated.color == 'Red'
    assert car_new.name == 'New Car'

def test_importer_accepts_supported_schema_version(db, tmp_path):
    """Verify that supported schema versions import normally."""
    sqlite_path = str(tmp_path / "supported_schema.db")
    create_mock_sqlite(sqlite_path, schema_version="1.0")

    importer = DataPackImporter(db)
    result = importer.import_from_sqlite(sqlite_path)

    assert result["schema_version"] == "1.0"
    assert result["legacy_schema"] is False
    assert db.query(HotWheelsModel).filter_by(id="m1").count() == 1

def test_importer_rejects_unknown_schema_version_without_writes(db, tmp_path):
    """Verify that unknown schema versions are rejected before data changes."""
    sqlite_path = str(tmp_path / "unknown_schema.db")
    create_mock_sqlite(sqlite_path, schema_version="9.9")

    importer = DataPackImporter(db)

    with pytest.raises(ValueError, match="Unsupported data pack schema_version '9.9'"):
        importer.import_from_sqlite(sqlite_path)

    assert db.query(HotWheelsModel).count() == 0
    assert db.query(HotWheelsCar).count() == 0

def test_importer_rejects_missing_schema_version_by_default(db, tmp_path):
    """Verify that legacy data packs must be explicitly allowed."""
    sqlite_path = str(tmp_path / "missing_schema.db")
    create_mock_sqlite(sqlite_path, include_schema_version=False)

    importer = DataPackImporter(db)

    with pytest.raises(ValueError, match="missing required schema_version"):
        importer.import_from_sqlite(sqlite_path)

    assert db.query(HotWheelsModel).count() == 0
    assert db.query(HotWheelsCar).count() == 0

def test_importer_allows_missing_schema_version_with_explicit_legacy_override(db, tmp_path):
    """Verify that old packs can only import through an explicit legacy override."""
    sqlite_path = str(tmp_path / "legacy_schema.db")
    create_mock_sqlite(sqlite_path, include_schema_version=False)

    importer = DataPackImporter(db)
    result = importer.import_from_sqlite(sqlite_path, allow_legacy_schema=True)

    assert result["schema_version"] == "legacy"
    assert result["legacy_schema"] is True
    assert db.query(HotWheelsModel).filter_by(id="m1").count() == 1

def test_importer_rejects_duplicate_data_version_before_writes(db, tmp_path):
    """Verify that duplicate pack versions are rejected before changing data."""
    sqlite_path = str(tmp_path / "duplicate_version.db")
    create_mock_sqlite(sqlite_path, version="duplicate-version")

    importer = DataPackImporter(db)
    first_result = importer.import_from_sqlite(sqlite_path)
    update_mock_sqlite(sqlite_path, version="duplicate-version")

    with pytest.raises(ValueError, match="Data pack version 'duplicate-version' has already been imported"):
        importer.import_from_sqlite(sqlite_path)

    assert first_result["version"] == "duplicate-version"
    assert db.query(HotWheelsCar).filter_by(id="c1").one().color == "Blue"
    assert db.query(HotWheelsCar).filter_by(id="c2").count() == 0

def test_importer_date_parsing(db, tmp_path):
    """Verify that importer handles different date formats gracefully."""
    sqlite_path = str(tmp_path / "date_test.db")
    conn = sqlite3.connect(sqlite_path)
    conn.execute("CREATE TABLE hotwheels_models (id TEXT PRIMARY KEY, name TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE hotwheels_cars (id TEXT PRIMARY KEY, name TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT, schema_version TEXT)")
    
    # Insert various date formats
    conn.execute("INSERT INTO hotwheels_models VALUES ('m1', 'Format 1', '2026-04-18 10:00:00')")
    conn.execute("INSERT INTO hotwheels_models VALUES ('m2', 'Format 2 (ISO)', '2026-04-18T10:00:00.000Z')")
    conn.execute("INSERT INTO hotwheels_models VALUES ('m3', 'Format 3 (None)', NULL)")
    conn.execute("INSERT INTO pack_metadata VALUES ('date-test', 'Date test pack', '1.0')")
    
    conn.commit()
    conn.close()
    
    importer = DataPackImporter(db)
    importer.import_from_sqlite(sqlite_path)
    
    m1 = db.query(HotWheelsModel).filter_by(id='m1').first()
    m2 = db.query(HotWheelsModel).filter_by(id='m2').first()
    m3 = db.query(HotWheelsModel).filter_by(id='m3').first()
    
    assert isinstance(m1.created_at, datetime)
    assert m1.created_at.year == 2026
    assert isinstance(m2.created_at, datetime)
    assert isinstance(m3.created_at, datetime)  # Falls back to server_default

def test_importer_rejects_missing_required_table(db, tmp_path):
    sqlite_path = str(tmp_path / "missing_table.db")
    conn = sqlite3.connect(sqlite_path)
    conn.execute("CREATE TABLE hotwheels_models (id TEXT PRIMARY KEY, name TEXT)")
    conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT, schema_version TEXT)")
    conn.execute("INSERT INTO pack_metadata VALUES ('bad-pack', 'Bad pack', '1.0')")
    conn.commit()
    conn.close()

    importer = DataPackImporter(db)
    with pytest.raises(ValueError, match="missing required tables: hotwheels_cars"):
        importer.import_from_sqlite(sqlite_path)

def test_importer_rejects_missing_required_column(db, tmp_path):
    sqlite_path = str(tmp_path / "missing_column.db")
    conn = sqlite3.connect(sqlite_path)
    conn.execute("CREATE TABLE hotwheels_models (id TEXT PRIMARY KEY, name TEXT)")
    conn.execute("CREATE TABLE hotwheels_cars (id TEXT PRIMARY KEY)")
    conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT, schema_version TEXT)")
    conn.execute("INSERT INTO pack_metadata VALUES ('bad-column-pack', 'Bad pack', '1.0')")
    conn.commit()
    conn.close()

    importer = DataPackImporter(db)
    with pytest.raises(ValueError, match="hotwheels_cars.*name"):
        importer.import_from_sqlite(sqlite_path)

def test_importer_ignores_extra_pack_fields(db, tmp_path):
    sqlite_path = str(tmp_path / "extra_fields.db")
    conn = sqlite3.connect(sqlite_path)
    conn.execute("CREATE TABLE hotwheels_models (id TEXT PRIMARY KEY, name TEXT, future_field TEXT)")
    conn.execute("CREATE TABLE hotwheels_cars (id TEXT PRIMARY KEY, name TEXT, future_field TEXT)")
    conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT, schema_version TEXT)")
    conn.execute("INSERT INTO hotwheels_models VALUES ('m-extra', 'Extra Model', 'ignored')")
    conn.execute("INSERT INTO hotwheels_cars VALUES ('c-extra', 'Extra Car', 'ignored')")
    conn.execute("INSERT INTO pack_metadata VALUES ('extra-pack', 'Extra field pack', '1.0')")
    conn.commit()
    conn.close()

    importer = DataPackImporter(db)
    result = importer.import_from_sqlite(sqlite_path)

    assert result["models_added"] == 1
    assert result["cars_added"] == 1
    assert db.query(HotWheelsCar).filter_by(id="c-extra").one().name == "Extra Car"

def test_preview_missing_records_reports_user_references(db, tmp_path):
    sqlite_path = str(tmp_path / "preview_pack.db")
    create_mock_sqlite(sqlite_path, version="preview-pack")

    db.add(HotWheelsModel(id="m-old", name="Old Model"))
    db.add(HotWheelsCar(id="c-old", name="Old Car"))
    db.add(UserGarage(id="g1", user_id="u1", car_id="c-old", quantity=1))
    db.add(UserWishlist(id="w1", user_id="u1", car_id="c-old"))
    db.commit()

    importer = DataPackImporter(db)
    result = importer.preview_missing_records(sqlite_path)

    assert result["missing_model_ids"] == ["m-old"]
    assert result["missing_car_ids"] == ["c-old"]
    assert result["references"]["user_garage"] == 1
    assert result["references"]["user_wishlist"] == 1

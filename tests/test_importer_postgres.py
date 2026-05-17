import pytest
import sqlite3
import os
from datetime import datetime
from sqlalchemy.orm import sessionmaker
from src.models import (
    DataSyncAuditLog,
    HotWheelsModel,
    HotWheelsCar,
    ImportHistory,
    UserGarage,
    UserWishlist,
)
from src.utils.importer import DataPackImporter

PACK_METADATA_COLUMNS = """
    version TEXT,
    description TEXT,
    schema_version TEXT,
    producer TEXT,
    generator_version TEXT,
    generated_at TEXT,
    model_count INTEGER,
    car_count INTEGER,
    models_checksum TEXT,
    cars_checksum TEXT,
    manifest_checksum TEXT
"""


def refresh_pack_manifest(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    metadata = dict(conn.execute("SELECT * FROM pack_metadata LIMIT 1").fetchone())
    model_count = conn.execute("SELECT COUNT(*) FROM hotwheels_models").fetchone()[0]
    car_count = conn.execute("SELECT COUNT(*) FROM hotwheels_cars").fetchone()[0]
    models_checksum = DataPackImporter._table_checksum(conn, "hotwheels_models")
    cars_checksum = DataPackImporter._table_checksum(conn, "hotwheels_cars")
    manifest = {
        "version": metadata["version"],
        "schema_version": metadata["schema_version"],
        "description": metadata["description"],
        "producer": metadata.get("producer") or "argus",
        "generator_version": metadata.get("generator_version") or "argus.data_pack.v1",
        "generated_at": metadata.get("generated_at") or "2026-05-16T00:00:00+00:00",
        "model_count": model_count,
        "car_count": car_count,
        "models_checksum": models_checksum,
        "cars_checksum": cars_checksum,
    }
    manifest_checksum = DataPackImporter.calculate_manifest_checksum(manifest)
    conn.execute("""
        UPDATE pack_metadata
        SET producer = ?, generator_version = ?, generated_at = ?,
            model_count = ?, car_count = ?, models_checksum = ?,
            cars_checksum = ?, manifest_checksum = ?
    """, (
        manifest["producer"],
        manifest["generator_version"],
        manifest["generated_at"],
        manifest["model_count"],
        manifest["car_count"],
        manifest["models_checksum"],
        manifest["cars_checksum"],
        manifest_checksum,
    ))
    conn.commit()
    conn.close()

def create_mock_sqlite(path, version='v1', schema_version='1.0', include_schema_version=True):
    """Creates a temporary SQLite file with known data for testing."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE hotwheels_models (id TEXT PRIMARY KEY, name TEXT, first_year TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE hotwheels_cars (id TEXT PRIMARY KEY, model_id TEXT, name TEXT, year TEXT, color TEXT, created_at TEXT)")
    if include_schema_version:
        conn.execute(f"CREATE TABLE pack_metadata ({PACK_METADATA_COLUMNS})")
    else:
        conn.execute("CREATE TABLE pack_metadata (version TEXT, description TEXT)")
    
    # Insert initial data
    conn.execute("INSERT INTO hotwheels_models VALUES ('m1', 'Original Model Name', '2020', '2026-01-01 10:00:00')")
    conn.execute("INSERT INTO hotwheels_cars VALUES ('c1', 'm1', 'Original Car Name', '2020', 'Blue', '2026-01-01 10:00:00')")
    if include_schema_version:
        conn.execute("""
            INSERT INTO pack_metadata
            (version, description, schema_version)
            VALUES (?, 'Test pack', ?)
        """, (version, schema_version))
    else:
        conn.execute("INSERT INTO pack_metadata VALUES (?, 'Test pack')", (version,))
    
    conn.commit()
    conn.close()
    if include_schema_version:
        refresh_pack_manifest(path)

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
    refresh_pack_manifest(path)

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
    history = db.query(ImportHistory).filter_by(version="v1").one()
    assert history.schema_version == "1.0"
    assert history.producer == "argus"
    assert history.model_count == 1
    assert history.car_count == 1
    assert history.models_checksum
    assert history.cars_checksum
    assert history.manifest_checksum
    audit = db.query(DataSyncAuditLog).filter_by(action="import", status="success").one()
    assert audit.data_pack_version == "v1"
    assert audit.models_affected == 1
    assert audit.cars_affected == 1

def test_importer_rejects_manifest_row_count_mismatch_with_audit(db, tmp_path):
    sqlite_path = str(tmp_path / "bad_count.db")
    create_mock_sqlite(sqlite_path, version="bad-count")
    conn = sqlite3.connect(sqlite_path)
    conn.execute("UPDATE pack_metadata SET car_count = 99")
    conn.commit()
    conn.close()

    importer = DataPackImporter(db)
    with pytest.raises(ValueError, match="car_count mismatch"):
        importer.import_from_sqlite(sqlite_path, actor="tester")

    assert db.query(HotWheelsModel).count() == 0
    audit = db.query(DataSyncAuditLog).filter_by(action="import", status="failed").one()
    assert audit.actor == "tester"
    assert "car_count mismatch" in audit.error_message

def test_importer_rejects_manifest_checksum_mismatch(db, tmp_path):
    sqlite_path = str(tmp_path / "bad_checksum.db")
    create_mock_sqlite(sqlite_path, version="bad-checksum")
    conn = sqlite3.connect(sqlite_path)
    conn.execute("UPDATE pack_metadata SET cars_checksum = 'bad'")
    conn.commit()
    conn.close()

    importer = DataPackImporter(db)
    with pytest.raises(ValueError, match="cars_checksum mismatch"):
        importer.import_from_sqlite(sqlite_path)

    assert db.query(HotWheelsCar).count() == 0

def test_dry_run_import_reports_delta_and_references_without_base_writes(db, tmp_path):
    sqlite_path = str(tmp_path / "dry_run.db")
    create_mock_sqlite(sqlite_path, version="dry-run-pack")

    db.add(HotWheelsModel(id="m-old", name="Old Model"))
    db.add(HotWheelsCar(id="c-old", name="Old Car"))
    db.add(UserGarage(id="g1", user_id="u1", car_id="c-old", quantity=1))
    db.add(UserWishlist(id="w1", user_id="u1", car_id="c-old"))
    db.commit()

    importer = DataPackImporter(db)
    result = importer.dry_run_import(sqlite_path, actor="planner")

    assert result["version"] == "dry-run-pack"
    assert result["manifest"]["manifest_valid"] is True
    assert result["models_added"] == 1
    assert result["cars_added"] == 1
    assert result["missing_model_ids"] == ["m-old"]
    assert result["missing_car_ids"] == ["c-old"]
    assert result["references"]["user_garage"] == 1
    assert result["references"]["user_wishlist"] == 1
    assert db.query(HotWheelsModel).filter_by(id="m1").count() == 0
    assert db.query(ImportHistory).count() == 0
    audit = db.query(DataSyncAuditLog).filter_by(action="import_dry_run", status="success").one()
    assert audit.actor == "planner"

def test_dry_run_import_does_not_commit_existing_pending_changes(engine, tmp_path):
    sqlite_path = str(tmp_path / "dirty_session.db")
    create_mock_sqlite(sqlite_path, version="dirty-session-pack")

    connection = engine.connect()
    transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    db = Session()
    try:
        db.add(HotWheelsModel(id="pending-model", name="Pending Model"))

        importer = DataPackImporter(db)
        importer.dry_run_import(sqlite_path, actor="planner")

        db.rollback()
    finally:
        db.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()

    verify_session = sessionmaker(bind=engine)()
    try:
        assert verify_session.query(HotWheelsModel).filter_by(id="pending-model").count() == 0
        assert verify_session.query(DataSyncAuditLog).filter_by(action="import_dry_run").count() == 0
    finally:
        verify_session.close()

def test_table_checksum_uses_explicit_column_order():
    first = sqlite3.connect(":memory:")
    second = sqlite3.connect(":memory:")
    try:
        first.execute('''
            CREATE TABLE hotwheels_cars (
                id TEXT PRIMARY KEY,
                model_id TEXT,
                name TEXT,
                series TEXT,
                created_at TEXT
            )
        ''')
        second.execute('''
            CREATE TABLE hotwheels_cars (
                series TEXT,
                created_at TEXT,
                name TEXT,
                model_id TEXT,
                id TEXT PRIMARY KEY
            )
        ''')
        first.execute('''
            INSERT INTO hotwheels_cars (id, model_id, name, series, created_at)
            VALUES (?, ?, ?, ?, ?)
        ''', ("car-1", "model-1", "Twin Mill", "Mainline", "2026-05-17T00:00:00Z"))
        second.execute('''
            INSERT INTO hotwheels_cars (series, created_at, name, model_id, id)
            VALUES (?, ?, ?, ?, ?)
        ''', ("Mainline", "2026-05-17T00:00:00Z", "Twin Mill", "model-1", "car-1"))

        first_checksum = DataPackImporter._table_checksum(first, "hotwheels_cars")
        second_checksum = DataPackImporter._table_checksum(second, "hotwheels_cars")

        assert first_checksum == second_checksum
    finally:
        first.close()
        second.close()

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
    conn.execute(f"CREATE TABLE pack_metadata ({PACK_METADATA_COLUMNS})")
    
    # Insert various date formats
    conn.execute("INSERT INTO hotwheels_models VALUES ('m1', 'Format 1', '2026-04-18 10:00:00')")
    conn.execute("INSERT INTO hotwheels_models VALUES ('m2', 'Format 2 (ISO)', '2026-04-18T10:00:00.000Z')")
    conn.execute("INSERT INTO hotwheels_models VALUES ('m3', 'Format 3 (None)', NULL)")
    conn.execute("INSERT INTO pack_metadata (version, description, schema_version) VALUES ('date-test', 'Date test pack', '1.0')")
    
    conn.commit()
    conn.close()
    refresh_pack_manifest(sqlite_path)
    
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
    conn.execute(f"CREATE TABLE pack_metadata ({PACK_METADATA_COLUMNS})")
    conn.execute("INSERT INTO hotwheels_models VALUES ('m-extra', 'Extra Model', 'ignored')")
    conn.execute("INSERT INTO hotwheels_cars VALUES ('c-extra', 'Extra Car', 'ignored')")
    conn.execute("INSERT INTO pack_metadata (version, description, schema_version) VALUES ('extra-pack', 'Extra field pack', '1.0')")
    conn.commit()
    conn.close()
    refresh_pack_manifest(sqlite_path)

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

import os
import sys

from sqlalchemy import inspect, text

sys.path.append(os.getcwd())

from src.database import engine


def add_column_if_missing(connection, table_name: str, column_name: str, definition: str):
    inspector = inspect(connection)
    existing = {column["name"] for column in inspector.get_columns(table_name)}
    if column_name not in existing:
        connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"))


def migrate():
    with engine.begin() as connection:
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        if "import_history" in tables:
            add_column_if_missing(connection, "import_history", "schema_version", "VARCHAR")
            add_column_if_missing(connection, "import_history", "producer", "VARCHAR")
            add_column_if_missing(connection, "import_history", "generator_version", "VARCHAR")
            add_column_if_missing(connection, "import_history", "generated_at", "VARCHAR")
            add_column_if_missing(connection, "import_history", "model_count", "INTEGER")
            add_column_if_missing(connection, "import_history", "car_count", "INTEGER")
            add_column_if_missing(connection, "import_history", "models_checksum", "VARCHAR")
            add_column_if_missing(connection, "import_history", "cars_checksum", "VARCHAR")
            add_column_if_missing(connection, "import_history", "manifest_checksum", "VARCHAR")

        if "data_sync_audit_logs" not in tables:
            connection.execute(text("""
                CREATE TABLE data_sync_audit_logs (
                    id VARCHAR PRIMARY KEY,
                    action VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    actor VARCHAR,
                    data_pack_version VARCHAR,
                    schema_version VARCHAR,
                    models_affected INTEGER DEFAULT 0,
                    cars_affected INTEGER DEFAULT 0,
                    garage_rows_affected INTEGER DEFAULT 0,
                    wishlist_rows_affected INTEGER DEFAULT 0,
                    car_images_affected INTEGER DEFAULT 0,
                    garage_images_affected INTEGER DEFAULT 0,
                    error_message TEXT,
                    rollback_hint TEXT,
                    details TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))


if __name__ == "__main__":
    migrate()
    print("Data sync audit columns and tables are ready.")

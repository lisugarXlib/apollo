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
        for table_name in ("hotwheels_cars", "hotwheels_models"):
            add_column_if_missing(connection, table_name, "is_deprecated", "BOOLEAN NOT NULL DEFAULT FALSE")
            add_column_if_missing(connection, table_name, "is_archived", "BOOLEAN NOT NULL DEFAULT FALSE")
            add_column_if_missing(connection, table_name, "status_reason", "TEXT")


if __name__ == "__main__":
    migrate()
    print("Base data status columns are ready.")

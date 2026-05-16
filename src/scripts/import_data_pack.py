import argparse
import os
import sys

from dotenv import load_dotenv

sys.path.append(os.getcwd())

from src.database import SessionLocal
from src.utils.importer import DataPackImporter


def import_data_pack(sqlite_path: str, allow_legacy_schema: bool = False, preview_missing: bool = False):
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"Data pack not found at {sqlite_path}")

    db = SessionLocal()
    try:
        importer = DataPackImporter(db)
        if preview_missing:
            return importer.preview_missing_records(sqlite_path)
        return importer.import_from_sqlite(sqlite_path, allow_legacy_schema=allow_legacy_schema)
    finally:
        db.close()


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser(description="Safely upsert an Argus SQLite data pack into Apollo.")
    parser.add_argument("--path", required=True, help="Path to the SQLite data pack")
    parser.add_argument("--allow-legacy-schema", action="store_true", help="Explicitly allow a pack without schema_version")
    parser.add_argument("--preview-missing", action="store_true", help="Report records absent from the pack without importing")
    args = parser.parse_args()

    result = import_data_pack(
        args.path,
        allow_legacy_schema=args.allow_legacy_schema,
        preview_missing=args.preview_missing,
    )
    print(result)

import os
import sys
import argparse
from sqlalchemy import text
from dotenv import load_dotenv

# Ensure we can import from src
sys.path.append(os.getcwd())

from src.database import SessionLocal, engine
from src.utils.importer import DataPackImporter

def flush_and_import(sqlite_path: str):
    if not os.path.exists(sqlite_path):
        print(f"❌ Error: Data pack not found at {sqlite_path}")
        return

    print(f"🔥 STARTING FULL DATABASE REFRESH...")
    print(f"📦 Source Pack: {sqlite_path}")

    db = SessionLocal()
    try:
        # 1. Start a transaction and truncate tables
        # We use TRUNCATE with CASCADE to clean up models and cars. 
        # UserGarage references cars, so it will be preserved but might point to non-existent rows 
        # temporarily until they are re-inserted with the same IDs.
        print("🗑️  Truncating existing global tables...")
        db.execute(text("TRUNCATE TABLE hotwheels_models, hotwheels_cars CASCADE;"))
        db.commit()
        print("✅ Tables truncated successfully.")

        # 2. Re-import using the standard importer
        print("📥 Importing fresh data...")
        importer = DataPackImporter(db)
        result = importer.import_from_sqlite(sqlite_path)
        
        print("\n✨ REFRESH COMPLETED SUCCESSFULLY!")
        print(f"📊 Models: {result['total_models']}")
        print(f"📊 Cars:   {result['total_cars']}")
        print(f"📝 Version: {result['version']}")

    except Exception as e:
        db.rollback()
        print(f"💥 ERROR during refresh: {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    load_dotenv()
    
    # Automatically find the latest release if no path provided
    import glob
    releases = glob.glob("../argus/releases/hotwheels_data_*.db")
    latest_release = max(releases) if releases else None

    parser = argparse.ArgumentParser(description="Flush global tables and import fresh data from Argus.")
    parser.add_argument("--path", type=str, default=latest_release, help="Path to the SQLite data pack")
    args = parser.parse_args()

    if not args.path:
        print("❌ Error: No data pack found in ../argus/releases/ and no path provided.")
        sys.exit(1)

    flush_and_import(args.path)

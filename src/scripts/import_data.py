import argparse
import sys
import os
from src.utils.importer import run_import

def main():
    parser = argparse.ArgumentParser(description="Import an Argus SQLite data pack into the Apollo database.")
    parser.add_argument("file", help="Path to the .db release pack file")
    
    args = parser.parse_args()
    
    if not os.path.exists(args.file):
        print(f"❌ Error: File not found: {args.file}")
        sys.exit(1)
        
    try:
        run_import(args.file)
    except Exception as e:
        print(f"❌ Import failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()

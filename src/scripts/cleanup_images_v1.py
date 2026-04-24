import sys
import os
import re
from sqlalchemy import text
from dotenv import load_dotenv

# Add the project root to sys.path to import internal modules
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

# Load .env file
load_dotenv(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env")))

from src.database import engine

def sanitize_url(url):
    if not url:
        return url
    
    # Remove Fandom thumbnail parameters
    # e.g., https://.../image.jpg/revision/latest/scale-to-width-down/75?cb=123
    clean_url = re.sub(r'/revision/latest/scale-to-width-down/\d+.*$', '', url)
    clean_url = re.sub(r'/revision/latest\?cb=.*$', '', clean_url)
    
    return clean_url

def cleanup():
    print("🚀 Starting image URL cleanup for HotWheelsCar...")
    try:
        with engine.connect() as connection:
            # 1. Fetch all cars with image URLs
            query = text("SELECT id, image_url FROM hotwheels_cars WHERE image_url IS NOT NULL")
            cars = connection.execute(query).fetchall()
            
            print(f"📊 Found {len(cars)} cars to process.")
            
            count = 0
            for car_id, image_url in cars:
                new_url = sanitize_url(image_url)
                if new_url != image_url:
                    # Update the record
                    update_query = text("UPDATE hotwheels_cars SET image_url = :new_url WHERE id = :car_id")
                    connection.execute(update_query, {"new_url": new_url, "car_id": car_id})
                    count += 1
            
            connection.commit()
            print(f"✅ Successfully cleaned up {count} image URLs!")
            
    except Exception as e:
        print(f"❌ Cleanup failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    cleanup()

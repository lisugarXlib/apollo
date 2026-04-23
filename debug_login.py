import requests
import os
from dotenv import load_dotenv

load_dotenv()

def debug_login():
    url = "http://localhost:8000/auth/login"
    email = os.getenv("MATTEL_EMAIL", "lisugar@gmail.com")
    password = os.getenv("MATTEL_PASSWORD", "Embe1mpls!")
    
    print(f"Testing login for {email}...")
    
    # Matching OAuth2PasswordRequestForm
    payload = {
        "username": email,
        "password": password
    }
    
    try:
        response = requests.post(url, data=payload)
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.text}")
    except Exception as e:
        print(f"Connection error: {e}")

if __name__ == "__main__":
    debug_login()

"""Manual localhost smoke script. Not part of the automated pytest suite."""

import requests
resp = requests.post("http://localhost:8000/auth/login", data={"username": "admin@example.com", "password": "password123"})
if resp.status_code == 200:
    token = resp.json().get("access_token")
    headers = {"Authorization": f"Bearer {token}"}
    # Create item
    data = {"car_id": "c0bb13ec-4785-5a41-b844-bd06c3a3b04c"}
    res = requests.post("http://localhost:8000/wishlist/", json=data, headers=headers)
    print("Post wishlist:", res.status_code)
    if res.status_code == 201:
        wid = res.json()["id"]
        res2 = requests.delete(f"http://localhost:8000/wishlist/{wid}", headers=headers)
        print("Delete wishlist:", res2.status_code)

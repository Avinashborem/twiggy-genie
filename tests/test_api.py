from fastapi.testclient import TestClient

from app.main import app


def test_signup_order_flow(open_all_day):
    client = TestClient(app)
    account = {"email": "a@example.com", "password": "password123"}
    signup = client.post("/api/auth/signup", json={**account, "profile": {"city": "Pune", "diet": "veg"}})
    assert signup.status_code == 200, signup.text
    assert client.post("/api/auth/login", json={**account, "password": "wrong-password"}).status_code == 401
    token = client.post("/api/auth/login", json=account).json()["token"]
    h = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/cart").status_code == 401
    dish = client.get("/api/search", headers=h).json()["restaurants"][0]["dishes"][0]
    assert client.post("/api/cart", headers=h, json={"dish_id": dish["dish_id"]}).status_code == 200
    preview = client.post("/api/orders/preview", headers=h).json()
    placed = client.post("/api/orders", headers=h, json={"confirmation_id": preview["confirmation_id"]})
    assert placed.status_code == 200, placed.text
    assert client.get("/api/orders", headers=h).json()[0]["status"] == "PLACED"


def test_demo_login_exists():
    response = TestClient(app).post("/api/auth/login",
                                    json={"email": "demo@twiggy.test", "password": "TwiggyDemo2026"})
    assert response.status_code == 200, response.text

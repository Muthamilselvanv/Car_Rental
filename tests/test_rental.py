from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import os
import tempfile
from pathlib import Path

import pytest

test_database_dir = tempfile.TemporaryDirectory(prefix="apex-tests-")
test_url = os.environ.get("APEX_TEST_DATABASE_URL")
if test_url and not test_url.endswith("_test"):
    raise RuntimeError("Integration tests require a dedicated database ending in _test")
os.environ["DATABASE_URL"] = test_url or f"sqlite:///{Path(test_database_dir.name).as_posix()}/test.sqlite3"

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete
from rental.db import Booking, Car, Category, Inquiry, Reset, Session, User, engine
from rental.main import app
from rental.seed import seed


@pytest.fixture(scope="session", autouse=True)
def schema():
    command.upgrade(Config("alembic.ini"), "head")
    yield
    engine.dispose()
    test_database_dir.cleanup()


@pytest.fixture(autouse=True)
def seeded_database(schema):
    with Session.begin() as db:
        for table in (Booking, Reset, Inquiry, Car, Category, User):
            db.execute(delete(table))
    seed()


def client():
    return TestClient(app, headers={"X-Rental-Request": "1"})


def sign_in(http, role):
    passwords = {"admin": "DemoAdmin!2026", "customer": "DemoDrive!2026"}
    response = http.post("/api/v1/auth/login", json={"email": f"{role}@example.com", "password": passwords[role]})
    assert response.status_code == 200


def selection(http):
    car = http.get("/api/v1/cars").json()["items"][0]
    start = date.today() + timedelta(days=3)
    return {"car_id": car["id"], "pickup_date": start.isoformat(), "return_date": (start + timedelta(days=2)).isoformat()}


def test_registration_profile_and_access_control():
    http = client()
    assert http.get("/api/v1/me").status_code == 401
    assert http.post("/api/v1/auth/register", json={"email": "bad", "name": "X", "password": "short"}).status_code == 422
    result = http.post("/api/v1/auth/register", json={
        "email": "renter@example.com", "name": "Test Renter", "password": "A long test password!",
    })
    assert result.status_code == 201
    assert "password" not in result.text
    assert "httponly" in result.headers["set-cookie"].lower()
    assert http.patch("/api/v1/me", json={"name": "Updated Renter", "phone": "+919900000000"}).json()["name"] == "Updated Renter"
    assert http.get("/api/v1/admin/dashboard").status_code == 403
    assert http.post("/api/v1/auth/logout").status_code == 204
    assert http.get("/api/v1/me").status_code == 401


def test_catalog_quote_booking_and_cancellation():
    http = client()
    assert http.get("/api/v1/cars", params={"location": "Chennai", "fuel": "Hybrid"}).json()["total"] == 1
    assert http.get("/api/v1/cars", params={"limit": 2}).json()["total"] == 6
    assert len(http.get("/api/v1/cars", params={"limit": 2}).json()["items"]) == 2
    data = selection(http)
    dates = {key: data[key] for key in ("pickup_date", "return_date")}
    sign_in(http, "customer")
    quote = http.post(f"/api/v1/cars/{data['car_id']}/quote", json=dates)
    assert quote.json() == {"days": 2, "total": "8400.00", "available": True}
    response = http.post("/api/v1/bookings", json=data)
    assert response.status_code == 201
    booked = response.json()
    assert booked["total"] == quote.json()["total"]
    assert booked["status"] == "pending"
    assert [row["id"] for row in http.get("/api/v1/bookings?view=upcoming").json()] == [booked["id"]]
    assert http.get("/api/v1/bookings?view=active").json() == []
    assert http.get("/api/v1/cars", params=dates).json()["total"] == 5
    assert http.post("/api/v1/bookings", json=data).status_code == 409
    stranger = client()
    stranger.post("/api/v1/auth/register", json={"email": "other@example.com", "name": "Other", "password": "Another safe password"})
    assert stranger.post(f"/api/v1/bookings/{booked['id']}/cancel").status_code == 404
    assert http.post(f"/api/v1/bookings/{booked['id']}/cancel").json()["status"] == "cancelled"
    assert http.get("/api/v1/bookings?view=upcoming").json() == []
    assert [row["id"] for row in http.get("/api/v1/bookings?view=cancelled").json()] == [booked["id"]]
    assert http.get("/api/v1/cars", params=dates).json()["total"] == 6


def test_simultaneous_booking():
    first, second = client(), client()
    sign_in(first, "customer")
    sign_in(second, "customer")
    data = selection(first)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = executor.map(lambda http: http.post("/api/v1/bookings", json=data).status_code, [first, second])
        assert sorted(results) == [201, 409]


def test_staff_inventory_and_status():
    http = client()
    data = selection(http)
    sign_in(http, "customer")
    booking = http.post("/api/v1/bookings", json=data).json()
    sign_in(http, "admin")
    assert http.get("/api/v1/admin/dashboard").json()["cars"] == 6
    category = http.post("/api/v1/admin/categories", json={"name": "Electric"}).json()
    vehicle = {"name": "Demo EV", "category_id": category["id"], "location": "Chennai",
               "transmission": "Automatic", "fuel": "Electric", "seats": 5, "rate": "1200",
               "image": "/assets/audi.webp"}
    car = http.post("/api/v1/admin/cars", json=vehicle).json()
    assert http.put(f"/api/v1/admin/cars/{car['id']}", json={**vehicle, "active": False}).status_code == 200
    assert http.get(f"/api/v1/cars/{car['id']}").status_code == 404
    assert http.patch(f"/api/v1/admin/bookings/{booking['id']}", json={"status": "confirmed"}).json()["status"] == "confirmed"
    assert http.patch(f"/api/v1/admin/bookings/{booking['id']}", json={"status": "completed"}).status_code == 409
    customer = http.get("/api/v1/admin/customers").json()[0]
    assert http.patch(f"/api/v1/admin/customers/{customer['id']}", json={"active": False}).status_code == 200
    assert http.post("/api/v1/auth/login", json={"email": "customer@example.com", "password": "DemoDrive!2026"}).status_code == 401


def test_reset_lifecycle_with_mock_email(monkeypatch):
    from rental import auth
    from rental.db import settings
    http = client()
    sign_in(http, "customer")
    monkeypatch.setattr(settings, "smtp_host", "mailer.example.com")
    monkeypatch.setattr(settings, "mail_from", "rental@example.com")
    deliveries = []
    monkeypatch.setattr(auth, "send_reset", lambda email, token: deliveries.append((email, token)))
    assert http.post("/api/v1/auth/reset-request", json={"email": "customer@example.com"}).status_code == 202
    token = deliveries[0][1]
    reset = {"token": token, "password": "A new safe password!"}
    assert http.post("/api/v1/auth/reset-confirm", json=reset).status_code == 204
    assert http.get("/api/v1/me").status_code == 401
    assert http.post("/api/v1/auth/reset-confirm", json=reset).status_code == 400
    assert http.post("/api/v1/auth/login", json={"email": "customer@example.com", "password": reset["password"]}).status_code == 200


def test_public_pages_contact_and_browser_origin():
    http = client()
    for path in ["/", "/cars", "/login", "/register", "/bookings", "/admin", "/docs", "/redoc", "/health"]:
        assert http.get(path).status_code == 200
    data = {"name": "A renter", "email": "renter@example.com", "message": "Availability question"}
    assert http.post("/api/v1/contact", headers={"Origin": "https://example.com"}, json=data).status_code == 403
    assert http.post("/api/v1/contact", json=data).status_code == 201
    sign_in(http, "admin")
    assert http.get("/api/v1/admin/inquiries").json()[0]["message"] == data["message"]
    details = {**data, "subject": "Booking", "phone": "+91 90000 00000"}
    assert http.post("/api/v1/contact", json=details).status_code == 201
    stored = http.get("/api/v1/admin/inquiries").json()[0]
    assert stored["phone"] == details["phone"]
    assert stored["subject"] == details["subject"]

"""Seed a dedicated development database. Run after Alembic upgrade."""
from decimal import Decimal

from sqlalchemy import select

from .auth import hasher
from .db import Car, Category, Session, User, settings

FLEET = [
    ("Audi Q3", "SUV", "Chennai", "Automatic", "Petrol", 5, 4200, "audi"),
    ("Jeep Meridian", "SUV", "Bengaluru", "Automatic", "Diesel", 7, 5100, "jeep"),
    ("Volvo S90", "Sedan", "Chennai", "Automatic", "Hybrid", 5, 5800, "volvo"),
    ("BMW M4", "Sports", "Bengaluru", "Automatic", "Petrol", 4, 8900, "bmw"),
    ("Toyota Urban Cruiser", "Crossover", "Coimbatore", "Manual", "Petrol", 5, 2900, "toyota"),
    ("Mahindra Thar", "SUV", "Coimbatore", "Manual", "Diesel", 4, 3700, "thar"),
]


def seed():
    if settings.environment != "development":
        raise RuntimeError("Development seeding is only available in development")
    with Session.begin() as db:
        for name, group, city, gear, fuel, seats, rate, image in FLEET:
            category = db.scalar(select(Category).where(Category.name == group))
            if category is None:
                category = Category(name=group)
                db.add(category)
                db.flush()
            if db.scalar(select(Car).where(Car.name == name)) is None:
                db.add(Car(name=name, category_id=category.id, location=city, transmission=gear,
                           fuel=fuel, seats=seats, rate=Decimal(rate), image=f"/assets/{image}.webp",
                           description=f"{seats}-seat {group.lower()} with pickup in {city}."))
        for role, password in [("admin", "DemoAdmin!2026"), ("customer", "DemoDrive!2026")]:
            email = f"{role}@example.com"
            if db.scalar(select(User).where(User.email == email)) is None:
                db.add(User(name=role.title(), email=email, password_hash=hasher.hash(password), role=role))


if __name__ == "__main__":
    seed()

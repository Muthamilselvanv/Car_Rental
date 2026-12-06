from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import Booking, Car
from .schemas import Dates

BLOCKING = ("pending", "confirmed", "completed")


def overlapping(car_id, dates: Dates):
    return select(Booking.id).where(
        Booking.car_id == car_id,
        Booking.status.in_(BLOCKING),
        Booking.pickup_date < dates.return_date,
        Booking.return_date > dates.pickup_date,
    )


def quote(car: Car, dates: Dates) -> tuple[int, Decimal]:
    if dates.pickup_date < date.today():
        raise HTTPException(422, "Pickup cannot be in the past")
    days = (dates.return_date - dates.pickup_date).days
    return days, car.rate * days


def reserve(db: Session, user_id: int, car_id: int, dates: Dates) -> Booking:
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    car = db.scalar(select(Car).where(Car.id == car_id).with_for_update())
    if not car or not car.active:
        raise HTTPException(404, "Vehicle unavailable")
    _, total = quote(car, dates)
    if db.scalar(overlapping(car_id, dates).limit(1)):
        raise HTTPException(409, "This vehicle is already booked for those dates")
    booking = Booking(
        user_id=user_id, car_id=car_id, pickup_date=dates.pickup_date,
        return_date=dates.return_date, daily_rate=car.rate, total=total,
    )
    db.add(booking)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23P01":
            raise HTTPException(409, "This vehicle is already booked for those dates") from exc
        raise
    return booking

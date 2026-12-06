from typing import Literal
import hashlib
import secrets
from datetime import date, timedelta
from urllib.parse import urlencode
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import APIKeyCookie
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session as OrmSession

from . import auth, schemas as s
from .bookings import overlapping, quote, reserve
from .db import Booking, Car, Category, Inquiry, Reset, Session, User, settings, utcnow

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="MXDrive Rental API", version="1.0.0")
app.mount("/assets", StaticFiles(directory=ROOT / "rental/ui"), name="assets")
app.mount("/fleet", StaticFiles(directory=ROOT / "static/uploads"), name="fleet")
templates = Jinja2Templates(directory=ROOT / "rental/ui")
api = APIRouter(prefix="/api/v1")


@app.middleware("http")
async def browser_security(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        same_origin = request.headers.get("sec-fetch-site") == "same-origin"
        configured = origin == settings.public_origin.rstrip("/")
        if (origin and not (same_origin or configured)) or (
            request.cookies.get(auth.cookie) and request.headers.get("x-rental-request") != "1"
        ):
            return JSONResponse({"error": {"message": "Cross-site request blocked"}}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if auth.secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.path not in {"/docs", "/redoc"}:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
    return response


@app.exception_handler(HTTPException)
async def http_error(_request, exc):
    return JSONResponse({"error": {"message": exc.detail}}, exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc):
    details = [{"field": ".".join(map(str, row["loc"][1:])), "message": row["msg"]} for row in exc.errors()]
    return JSONResponse({"error": {"message": "Check the highlighted inputs", "fields": details}}, 422)


def database():
    with Session() as db:
        yield db


Db = Annotated[OrmSession, Depends(database)]


session_cookie = APIKeyCookie(name=auth.cookie, auto_error=False)


def current_user(token: Annotated[str | None, Depends(session_cookie)], db: Db) -> User:
    payload = auth.claims(token)
    user = db.get(User, int(payload["sub"])) if payload else None
    if not user or not user.active or payload["ver"] != auth.fingerprint(user.password_hash):
        raise HTTPException(401, "Sign in to continue")
    return user


Customer = Annotated[User, Depends(current_user)]


def staff_user(user: Customer) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user


Staff = Annotated[User, Depends(staff_user)]


def commit(db: Db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This change conflicts with an existing record") from exc


@app.get("/health")
def health():
    try:
        with Session() as db:
            db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse({"status": "unavailable"}, 503)
    return {"status": "ok"}


@api.post("/auth/register", status_code=201, response_model=s.UserOut)
def register(data: s.Registration, response: Response, db: Db):
    user = User(name=data.name, email=data.email.lower(), phone=data.phone,
                password_hash=auth.hasher.hash(data.password))
    db.add(user)
    commit(db)
    auth.sign_in(response, user)
    return user


@api.post("/auth/login", response_model=s.UserOut)
def login(data: s.Login, response: Response, db: Db):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    valid = auth.verify(user.password_hash if user else auth.dummy_hash, data.password)
    if not valid or not user or not user.active:
        raise HTTPException(401, "Invalid email or password")
    auth.sign_in(response, user)
    return user


@api.post("/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(auth.cookie, secure=auth.secure, httponly=True, samesite="lax")


@api.post("/auth/reset-request", status_code=202)
def request_reset(data: s.ResetRequest, tasks: BackgroundTasks, db: Db):
    if not settings.smtp_host or not settings.mail_from:
        raise HTTPException(503, "Password reset email is unavailable. Contact support.")
    user = db.scalar(select(User).where(User.email == data.email.lower(), User.active.is_(True)))
    if user:
        token = secrets.token_urlsafe(32)
        db.add(Reset(user_id=user.id, digest=hashlib.sha256(token.encode()).hexdigest(),
                     expires_at=utcnow() + timedelta(minutes=30)))
        commit(db)
        tasks.add_task(auth.send_reset, user.email, token)
    return {"message": "If the address belongs to an account, a reset link will be sent."}


@api.post("/auth/reset-confirm", status_code=204)
def confirm_reset(data: s.ResetConfirm, db: Db):
    digest = hashlib.sha256(data.token.encode()).hexdigest()
    claim = db.execute(
        update(Reset).where(Reset.digest == digest, Reset.used.is_(False), Reset.expires_at > utcnow())
        .values(used=True).returning(Reset.user_id)
    ).scalar_one_or_none()
    if not claim:
        raise HTTPException(400, "This reset link is invalid or expired")
    db.get(User, claim).password_hash = auth.hasher.hash(data.password)
    db.execute(update(Reset).where(Reset.user_id == claim).values(used=True))
    commit(db)


@api.get("/me", response_model=s.UserOut)
def profile(user: Customer):
    return user


@api.patch("/me", response_model=s.UserOut)
def update_profile(data: s.Profile, user: Customer, db: Db):
    user.name, user.phone = data.name, data.phone
    commit(db)
    return user


@api.get("/categories", response_model=list[s.CategoryOut])
def categories(db: Db):
    return db.scalars(select(Category).order_by(Category.name)).all()


@api.get("/cars", response_model=s.VehiclePage)
def cars(db: Db, q: str = Query("", max_length=80), location: str = Query("", max_length=100),
         category: int | None = None, transmission: str | None = None, fuel: str | None = None,
         min_price: float | None = Query(None, ge=0), max_price: float | None = Query(None, ge=0),
         pickup_date: date | None = None, return_date: date | None = None,
         page: int = Query(1, ge=1), limit: int = Query(9, ge=1, le=50),
         sort: str = Query("featured", pattern="^(featured|price_asc|price_desc)$")):
    query = select(Car).where(Car.active.is_(True))
    for field, value in [(Car.name, q), (Car.location, location)]:
        if value:
            query = query.where(field.icontains(value, autoescape=True))
    for field, value in [(Car.category_id, category), (Car.transmission, transmission), (Car.fuel, fuel)]:
        if value:
            query = query.where(field == value)
    if min_price is not None:
        query = query.where(Car.rate >= min_price)
    if max_price is not None:
        query = query.where(Car.rate <= max_price)
    if pickup_date or return_date:
        if not pickup_date or not return_date or return_date <= pickup_date or pickup_date < date.today():
            raise HTTPException(422, "Enter a valid pickup and return date")
        interval = s.Dates(pickup_date=pickup_date, return_date=return_date) if (return_date - pickup_date).days <= 90 else None
        if interval is None:
            raise HTTPException(422, "Rentals are limited to 90 days")
        query = query.where(~overlapping(Car.id, interval).exists())
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    order = {"featured": Car.id, "price_asc": Car.rate.asc(), "price_desc": Car.rate.desc()}[sort]
    rows = db.scalars(query.order_by(order, Car.id).offset((page - 1) * limit).limit(limit))
    return {"items": [s.VehicleOut.model_validate(car) for car in rows], "total": count, "page": page, "limit": limit}


def find_car(db: Db, car_id: int):
    car = db.get(Car, car_id)
    if not car or not car.active:
        raise HTTPException(404, "Vehicle unavailable")
    return car


@api.get("/cars/{car_id}", response_model=s.VehicleOut)
def car_detail(car_id: int, db: Db):
    return find_car(db, car_id)


@api.post("/cars/{car_id}/quote", response_model=s.QuoteOut)
def car_quote(car_id: int, dates: s.Dates, db: Db):
    car = find_car(db, car_id)
    days, total = quote(car, dates)
    return {"days": days, "total": str(total), "available": not db.scalar(overlapping(car_id, dates).limit(1))}


def booking_data(booking, car_name):
    return {
        "id": booking.id, "user_id": booking.user_id, "car_id": booking.car_id,
        "car_name": car_name, "pickup_date": booking.pickup_date, "return_date": booking.return_date,
        "daily_rate": str(booking.daily_rate), "total": str(booking.total), "status": booking.status,
    }


@api.post("/bookings", status_code=201, response_model=s.BookingOut)
def create_booking(data: s.BookingInput, user: Customer, db: Db):
    user_id = user.id
    db.rollback()
    booking = reserve(db, user_id, data.car_id, data)
    return booking_data(booking, db.get(Car, booking.car_id).name)


def booking_list(db: Db, user_id=None, page=1, view="all"):
    query = select(Booking, Car.name).join(Car, Car.id == Booking.car_id)
    if user_id is not None:
        query = query.where(Booking.user_id == user_id)
    today = date.today()
    if view == "upcoming":
        query = query.where(
            (Booking.status == "pending") & (Booking.pickup_date >= today)
            | (Booking.status == "confirmed") & (Booking.pickup_date > today)
        )
    elif view == "active":
        query = query.where(Booking.status == "confirmed", Booking.pickup_date <= today, Booking.return_date > today)
    elif view in {"completed", "cancelled"}:
        query = query.where(Booking.status == view)
    rows = db.execute(query.order_by(Booking.id.desc()).limit(25).offset((page - 1) * 25))
    return [booking_data(booking, name) for booking, name in rows]


@api.get("/bookings", response_model=list[s.BookingOut])
def my_bookings(user: Customer, db: Db, page: int = Query(1, ge=1),
                view: Literal["all", "upcoming", "active", "completed", "cancelled"] = "all"):
    return booking_list(db, user.id, page, view)


@api.get("/bookings/{booking_id}/payment")
def payment_instructions(booking_id: int, user: Customer, db: Db):
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user.id))
    if not booking:
        raise HTTPException(404, "Booking unavailable")
    if booking.status != "confirmed" or not settings.upi_id:
        return {"upi_url": None}
    parameters = urlencode({"pa": settings.upi_id, "pn": settings.upi_name, "am": str(booking.total),
                            "cu": "INR", "tn": f"MXDrive booking {booking.id}"})
    return {"upi_url": f"upi://pay?{parameters}"}


@api.post("/bookings/{booking_id}/cancel", response_model=s.BookingOut)
def cancel_booking(booking_id: int, user: Customer, db: Db):
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user.id))
    if not booking:
        raise HTTPException(404, "Booking unavailable")
    cancelled = db.execute(update(Booking).where(
        Booking.id == booking_id, Booking.status.in_(("pending", "confirmed")),
        Booking.pickup_date > date.today(),
    ).values(status="cancelled")).rowcount
    if not cancelled and booking.status != "cancelled":
        raise HTTPException(409, "Bookings can be cancelled before the pickup date")
    commit(db)
    return booking_data(booking, db.get(Car, booking.car_id).name)


@api.post("/contact", status_code=201)
def contact(data: s.InquiryInput, db: Db):
    db.add(Inquiry(**data.model_dump()))
    commit(db)
    return {"message": "Your message was received."}


@api.get("/admin/dashboard")
def stats(_staff: Staff, db: Db):
    def count(model):
        return db.scalar(select(func.count()).select_from(model))

    revenue = db.scalar(select(func.coalesce(func.sum(Booking.total), 0)).where(Booking.status == "completed"))
    return {"cars": count(Car), "customers": db.scalar(select(func.count()).where(User.role == "customer")),
            "bookings": count(Booking), "completed_booking_value": str(revenue)}


@api.get("/admin/cars", response_model=list[s.VehicleOut])
def staff_cars(_staff: Staff, db: Db, page: int = Query(1, ge=1)):
    return db.scalars(select(Car).order_by(Car.id).offset((page - 1)*25).limit(25)).all()


def save_car(data, db, car):
    if not db.get(Category, data.category_id):
        raise HTTPException(422, "Choose an existing category")
    for name, value in data.model_dump().items():
        setattr(car, name, value)
    db.add(car)
    commit(db)
    return car


@api.post("/admin/cars", status_code=201, response_model=s.VehicleOut)
def create_car(data: s.CarInput, _staff: Staff, db: Db):
    return save_car(data, db, Car())


@api.put("/admin/cars/{car_id}", response_model=s.VehicleOut)
def update_car(car_id: int, data: s.CarInput, _staff: Staff, db: Db):
    car = db.get(Car, car_id)
    if not car:
        raise HTTPException(404, "Vehicle unavailable")
    return save_car(data, db, car)


@api.post("/admin/categories", status_code=201, response_model=s.CategoryOut)
def create_category(data: s.CategoryInput, _staff: Staff, db: Db):
    category = Category(name=data.name)
    db.add(category)
    commit(db)
    return category


@api.put("/admin/categories/{category_id}", response_model=s.CategoryOut)
def update_category(category_id: int, data: s.CategoryInput, _staff: Staff, db: Db):
    category = db.get(Category, category_id)
    if not category:
        raise HTTPException(404, "Category unavailable")
    category.name = data.name
    commit(db)
    return category


@api.get("/admin/customers", response_model=list[s.UserOut])
def customers(_staff: Staff, db: Db, page: int = Query(1, ge=1)):
    return db.scalars(select(User).where(User.role == "customer").order_by(User.id).offset((page - 1)*25).limit(25)).all()


@api.patch("/admin/customers/{user_id}", response_model=s.UserOut)
def update_customer(user_id: int, data: s.CustomerStatus, _staff: Staff, db: Db):
    user = db.get(User, user_id)
    if not user or user.role != "customer":
        raise HTTPException(404, "Customer unavailable")
    user.active = data.active
    commit(db)
    return user


@api.get("/admin/bookings", response_model=list[s.BookingOut])
def staff_bookings(_staff: Staff, db: Db, page: int = Query(1, ge=1)):
    return booking_list(db, page=page)


@api.patch("/admin/bookings/{booking_id}", response_model=s.BookingOut)
def staff_booking_status(booking_id: int, data: s.BookingStatus, tasks: BackgroundTasks, _staff: Staff, db: Db):
    booking = db.get(Booking, booking_id)
    if not booking:
        raise HTTPException(404, "Booking unavailable")
    allowed = {"pending": {"confirmed", "cancelled"}, "confirmed": {"completed", "cancelled"}}
    if data.status != booking.status:
        if data.status not in allowed.get(booking.status, set()):
            raise HTTPException(409, "This booking cannot move to that status")
        if data.status == "completed" and booking.return_date > date.today():
            raise HTTPException(409, "Complete the booking on or after the return date")
        updated = db.execute(update(Booking).where(Booking.id == booking_id, Booking.status == booking.status)
                             .values(status=data.status)).rowcount
        if not updated:
            raise HTTPException(409, "The booking changed. Refresh and try again.")
        commit(db)
        if settings.smtp_host and settings.mail_from:
            email = db.get(User, booking.user_id).email
            tasks.add_task(auth.send_email, email, "MXDrive booking update",
                           f"Booking #{booking.id} is now {booking.status}. View it in your rental account.")
    return booking_data(booking, db.get(Car, booking.car_id).name)


@api.get("/admin/inquiries")
def staff_inquiries(_staff: Staff, db: Db, page: int = Query(1, ge=1)):
    rows = db.scalars(select(Inquiry).order_by(Inquiry.id.desc()).offset((page - 1)*25).limit(25))
    return [{"id": row.id, "name": row.name, "email": row.email, "phone": row.phone, "subject": row.subject, "message": row.message} for row in rows]


app.include_router(api)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/{page}", response_class=HTMLResponse, include_in_schema=False)
@app.get("/cars/{car_id:int}", response_class=HTMLResponse, include_in_schema=False)
def frontend(request: Request, page: str = "home", car_id: int | None = None):
    if car_id is None and page not in {"home", "cars", "login", "register", "bookings", "admin", "contact",
                                       "forgot-password", "reset-password", "about"}:
        return templates.TemplateResponse(request, "index.html", {"page": "missing"}, status_code=404)
    return templates.TemplateResponse(request, "index.html", {"page": "detail" if car_id else page})

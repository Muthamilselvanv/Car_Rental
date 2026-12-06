from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Login(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Registration(Login):
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=12, max_length=128)
    phone: str = Field(default="", pattern=r"^(?:\+?[0-9]{7,15})?$")


class Profile(Input):
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(default="", pattern=r"^(?:\+?[0-9]{7,15})?$")


class Dates(Input):
    pickup_date: date
    return_date: date

    @model_validator(mode="after")
    def validate_interval(self):
        if self.return_date <= self.pickup_date:
            raise ValueError("Return must be after pickup")
        if (self.return_date - self.pickup_date).days > 90:
            raise ValueError("Rentals are limited to 90 days")
        return self


class BookingInput(Dates):
    car_id: int = Field(gt=0)


class CarInput(Input):
    name: str = Field(min_length=2, max_length=120)
    category_id: int = Field(gt=0)
    location: str = Field(min_length=2, max_length=100)
    transmission: Literal["Automatic", "Manual"]
    fuel: Literal["Petrol", "Diesel", "Hybrid", "Electric"]
    seats: int = Field(ge=1, le=20)
    rate: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    image: str = Field(pattern=r"^/(?:fleet|assets)/[a-zA-Z0-9_./-]+$", max_length=250)
    description: str = Field(default="", max_length=2000)
    active: bool = True


class CategoryInput(Input):
    name: str = Field(min_length=2, max_length=60)


class BookingStatus(Input):
    status: Literal["pending", "confirmed", "cancelled", "completed"]


class CustomerStatus(Input):
    active: bool


class InquiryInput(Input):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str | None = Field(None, pattern=r"^\+?[0-9][0-9 ()-]{5,21}[0-9]$")
    subject: Literal["Booking", "Fleet and availability", "Payments", "Other"] | None = None
    message: str = Field(min_length=5, max_length=3000)


class ResetRequest(Input):
    email: EmailStr


class ResetConfirm(Input):
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=12, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr
    name: str
    phone: str
    role: str
    active: bool


class CarOut(CarInput):
    model_config = ConfigDict(from_attributes=True)


class VehicleOut(CarOut):
    id: int


class CategoryOut(CategoryInput):
    model_config = ConfigDict(from_attributes=True)
    id: int


class VehiclePage(BaseModel):
    items: list[VehicleOut]
    total: int
    page: int
    limit: int


class BookingOut(BaseModel):
    id: int
    user_id: int
    car_id: int
    car_name: str
    pickup_date: date
    return_date: date
    daily_rate: Decimal
    total: Decimal
    status: Literal["pending", "confirmed", "cancelled", "completed"]


class QuoteOut(BaseModel):
    days: int
    total: Decimal
    available: bool

"""Provision a single staff account in the database selected by configuration."""
from getpass import getpass

from sqlalchemy import select
from pydantic import ValidationError

from .auth import hasher
from .db import Session, User
from .schemas import Registration


def main():
    try:
        data = Registration(name=input("Staff name: "), email=input("Staff email: "),
                            password=getpass("Password (12 or more characters): "))
    except ValidationError as error:
        raise SystemExit("Enter a valid staff name, email and password.") from error
    if data.password != getpass("Confirm password: "):
        raise SystemExit("Passwords did not match.")
    with Session.begin() as db:
        email = data.email.lower()
        if db.scalar(select(User.id).where(User.email == email)):
            raise SystemExit("An account with this email already exists.")
        db.add(User(name=data.name, email=email, password_hash=hasher.hash(data.password), role="admin"))


if __name__ == "__main__":
    main()

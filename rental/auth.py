import hashlib
import logging
import secrets
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Response

from .db import settings, utcnow

logger = logging.getLogger(__name__)
hasher = PasswordHasher()
key = settings.secret_key or secrets.token_urlsafe(48)
dummy_hash = hasher.hash(secrets.token_urlsafe())
cookie = "rental_session"
secure = settings.environment == "production"


def verify(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerificationError:
        return False


def fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode()).hexdigest()


def sign_in(response: Response, user) -> None:
    token = jwt.encode(
        {"sub": str(user.id), "ver": fingerprint(user.password_hash),
         "exp": utcnow() + timedelta(hours=4), "aud": "rental"},
        key, algorithm="HS256",
    )
    response.set_cookie(cookie, token, max_age=14400, httponly=True, secure=secure, samesite="lax")


def claims(token: str | None):
    if token:
        try:
            return jwt.decode(token, key, algorithms=["HS256"], audience="rental")
        except jwt.InvalidTokenError:
            return None
    return None


def send_email(email: str, subject: str, body: str) -> None:
    if not settings.smtp_host or not settings.mail_from:
        return
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = email
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as connection:
            connection.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                connection.login(settings.smtp_username, settings.smtp_password)
            connection.send_message(message)
    except (OSError, smtplib.SMTPException):
        logger.warning("Transactional email delivery failed")


def send_reset(email: str, token: str) -> None:
    link = f"{settings.public_origin.rstrip('/')}/reset-password#token={token}"
    send_email(email, "Reset your Apex Drive password", f"Reset your password within 30 minutes: {link}")

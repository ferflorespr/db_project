from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from psycopg2 import errors as pg_errors

from dao.auth import AuthDao


# Argon2id; the returned encoded string includes its salt and parameters.
_hasher = PasswordHasher(type=Type.ID)
# Unknown accounts still perform password verification.
_dummy_hash = _hasher.hash(secrets.token_urlsafe(32))
TOKEN_SECONDS = 30 * 60
TOKEN_ISSUER = "car-tracking-api"
TOKEN_AUDIENCE = "car-tracking-web"


def _secret() -> str:
    value = os.environ.get("AUTH_SECRET_KEY", "")
    if len(value.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Authentication is not configured")
    return value


def _unauthorized(detail: str = "Invalid email or password") -> HTTPException:
    return HTTPException(
        status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


def _credentials(body: dict[str, Any], *, signup: bool) -> tuple[str, str]:
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Invalid payload shape")
    email = body.get("email")
    password = body.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        raise HTTPException(status_code=422, detail="email and password must be strings")
    # Application policy: case-insensitive email identifiers for both operations.
    email = email.strip().lower()
    try:
        email = validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise HTTPException(status_code=422, detail="Invalid email address") from exc
    # Do not strip or lowercase passwords.
    minimum = 15 if signup else 1
    if not minimum <= len(password) <= 128:
        raise HTTPException(
            status_code=422,
            detail=f"password must contain between {minimum} and 128 characters",
        )
    return email, password


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    created_at = user["created_at"]
    return {
        "user_id": user["user_id"],
        "email": user["email"],
        "created_at": created_at.isoformat() if created_at is not None else None,
    }


class AuthHandler:
    def signup(self, body: dict[str, Any]):
        _secret()  # Fail before creating an account if login cannot issue tokens.
        email, password = _credentials(body, signup=True)
        password_hash = _hasher.hash(password)
        dao = AuthDao()
        try:
            try:
                user = dao.create_user(email, password_hash)
            except pg_errors.UniqueViolation as exc:
                raise HTTPException(status_code=409, detail="Email already registered") from exc
        finally:
            dao.close()
        return _public_user(user)

    def login(self, body: dict[str, Any]):
        secret = _secret()
        email, password = _credentials(body, signup=False)
        dao = AuthDao()
        try:
            user = dao.get_user_by_email(email)
        finally:
            dao.close()

        encoded_hash = user["password_hash"] if user is not None else _dummy_hash
        try:
            _hasher.verify(encoded_hash, password)
        except (VerificationError, InvalidHashError) as exc:
            raise _unauthorized() from exc
        if user is None:
            raise _unauthorized()

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=TOKEN_SECONDS)
        token = jwt.encode(
            {
                "sub": str(user["user_id"]),
                "iat": now,
                "exp": expires_at,
                "iss": TOKEN_ISSUER,
                "aud": TOKEN_AUDIENCE,
            },
            secret,
            algorithm="HS256",
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": TOKEN_SECONDS,
            "user": _public_user(user),
        }

    def get_current_user(self, token: str):
        secret = _secret()
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                issuer=TOKEN_ISSUER,
                audience=TOKEN_AUDIENCE,
                options={"require": ["sub", "iat", "exp", "iss", "aud"]},
            )
            subject = payload["sub"]
            if not isinstance(subject, str) or not subject.isascii() or not subject.isdigit():
                raise ValueError("Invalid subject")
            user_id = int(subject)
            if not 1 <= user_id <= 2147483647:
                raise ValueError("Invalid user ID")
        except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
            raise _unauthorized("Invalid or expired session") from exc

        dao = AuthDao()
        try:
            user = dao.get_user_by_id(user_id)
        finally:
            dao.close()
        if user is None:
            raise _unauthorized("Invalid or expired session")
        return _public_user(user)

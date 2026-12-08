import os
import secrets
import time
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from pydantic import BaseModel

from core.config import LOGIN_HOURS, LOGIN_LOCK_S, LOGIN_MAX_FAILS
from core.database import add_session, close_session, find_user, session_is_open, write_audit_log

COOKIE_NAME = "access_token"

password_hash = PasswordHash.recommended()
# Checked when the username doesn't exist, so a wrong username takes as long as a wrong password
DUMMY_HASH = password_hash.hash("not-a-real-password")

# (username, client IP) -> recent failures. A separate IP bucket limits username spraying.
failed_logins: dict[tuple[str, str], list[float]] = {}


def _login_keys(username: str, client_host: str | None) -> tuple[tuple[str, str], ...]:
    host = client_host or "unknown"
    return ((username, host), ("__ip__", host))


class LoginForm(BaseModel):
    username: str
    password: str


def check_not_locked(username: str, client_host: str | None) -> None:
    now = time.monotonic()
    for key in _login_keys(username, client_host):
        recent = [moment for moment in failed_logins.get(key, []) if now - moment < LOGIN_LOCK_S]
        failed_logins[key] = recent
        if len(recent) >= LOGIN_MAX_FAILS:
            minutes = LOGIN_LOCK_S // 60
            raise HTTPException(status_code=429, detail=f"Too many wrong tries, wait {minutes} minutes")


def log_in(form: LoginForm, response: Response, client_host: str | None = None) -> dict:
    check_not_locked(form.username, client_host)

    user = find_user(form.username)
    stored_hash = user["password_hash"] if user else DUMMY_HASH
    password_ok = password_hash.verify(form.password, stored_hash)
    if user is None or not password_ok:
        now = time.monotonic()
        for key in _login_keys(form.username, client_host):
            failed_logins.setdefault(key, []).append(now)
        write_audit_log(form.username[:64], "dashboard", f"failed log in from {client_host or 'unknown'}", "Refused")
        raise HTTPException(status_code=401, detail="Wrong username or password")

    failed_logins.pop((form.username, client_host or "unknown"), None)
    secret = os.environ.get("JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 bytes; generate a random secret")
    jti = secrets.token_urlsafe(16)
    expires = datetime.now(timezone.utc) + timedelta(hours=LOGIN_HOURS)
    add_session(jti, user["username"], expires.isoformat(timespec="seconds"))
    write_audit_log(user["username"], "dashboard", f"log in from {client_host or 'unknown'}", "OK")
    token = jwt.encode(
        {
            "sub": user["username"],
            "role": user["role"],
            "jti": jti,
            "iat": datetime.now(timezone.utc),
            "iss": "green-factory",
            "aud": "green-factory-dashboard",
            "exp": expires,
        },
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=LOGIN_HOURS * 3600,
    )
    return {"username": user["username"], "role": user["role"]}


def read_token(token: str) -> dict:
    secret = os.environ.get("JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise jwt.InvalidTokenError("JWT secret is not configured securely")
    return jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer="green-factory",
        audience="green-factory-dashboard",
        options={"require": ["exp", "iat", "sub", "role", "iss", "aud", "jti"]},
    )


def log_out(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token is not None:
        try:
            payload = read_token(token)
        except jwt.InvalidTokenError:
            payload = None
        if payload is not None and session_is_open(payload["jti"]):
            close_session(payload["jti"])
            client_host = request.client.host if request.client else "unknown"
            write_audit_log(payload["sub"], "dashboard", f"log out from {client_host}", "OK")
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=True, samesite="strict")


def current_user(request: Request) -> dict:
    token = request.cookies.get(COOKIE_NAME)
    if token is None:
        raise HTTPException(status_code=401, detail="Please log in")
    try:
        payload = read_token(token)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Please log in again")
    if not session_is_open(payload["jti"]):
        raise HTTPException(status_code=401, detail="Please log in again")
    account = find_user(payload["sub"])
    if account is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    return {"username": payload["sub"], "role": account["role"]}


def manager_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "manager":
        raise HTTPException(status_code=403, detail="Only a manager can do this")
    return user

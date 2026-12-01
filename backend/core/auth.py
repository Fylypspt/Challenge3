import os
import time
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from pydantic import BaseModel

from core.config import LOGIN_HOURS, LOGIN_LOCK_S, LOGIN_MAX_FAILS
from core.database import find_user

COOKIE_NAME = "access_token"

password_hash = PasswordHash.recommended()
# Checked when the username doesn't exist, so a wrong username takes as long as a wrong password
DUMMY_HASH = password_hash.hash("not-a-real-password")

# username -> times of recent wrong passwords
failed_logins: dict[str, list[float]] = {}


class LoginForm(BaseModel):
    username: str
    password: str


def check_not_locked(username: str) -> None:
    now = time.monotonic()
    recent = [moment for moment in failed_logins.get(username, []) if now - moment < LOGIN_LOCK_S]
    failed_logins[username] = recent
    if len(recent) >= LOGIN_MAX_FAILS:
        minutes = LOGIN_LOCK_S // 60
        raise HTTPException(status_code=429, detail=f"Too many wrong tries, wait {minutes} minutes")


def log_in(form: LoginForm, response: Response) -> dict:
    check_not_locked(form.username)

    user = find_user(form.username)
    stored_hash = user["password_hash"] if user else DUMMY_HASH
    password_ok = password_hash.verify(form.password, stored_hash)
    if user is None or not password_ok:
        failed_logins.setdefault(form.username, []).append(time.monotonic())
        raise HTTPException(status_code=401, detail="Wrong username or password")

    failed_logins.pop(form.username, None)
    token = jwt.encode(
        {
            "sub": user["username"],
            "role": user["role"],
            "exp": datetime.now(timezone.utc) + timedelta(hours=LOGIN_HOURS),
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


def log_out(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=True, samesite="strict")

def current_user(request: Request) -> dict:
    token = request.cookies.get(COOKIE_NAME)
    if token is None:
        raise HTTPException(status_code=401, detail="Please log in")
    try:
        payload = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Please log in again")
    return {"username": payload["sub"], "role": payload["role"]}


def manager_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "manager":
        raise HTTPException(status_code=403, detail="Only a manager can do this")
    return user

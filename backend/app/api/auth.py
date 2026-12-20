from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import db
from ..config import settings
from ..security import api_error, bearer, check_password, create_session, current_user, end_session, get_conn, hash_password

router = APIRouter(prefix="/auth", tags=["auth"])


class Register(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    email: str = Field(max_length=120)
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: str
    password: str


@router.post("/register", status_code=201)
def register(body: Register, conn: sqlite3.Connection = Depends(get_conn)):
    if not settings.allow_registration:
        raise api_error(403, "registration_closed", "Registration is disabled on this server.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", body.email):
        raise api_error(422, "invalid_email", "Enter a valid email address.")
    if db.row(conn, "SELECT id FROM users WHERE email = ? OR username = ?", (body.email.lower(), body.username)):
        raise api_error(409, "account_exists", "That username or email is already registered.")
    user_id = conn.execute("INSERT INTO users(username, email, password_hash) VALUES (?, ?, ?)",
                           (body.username, body.email.lower(), hash_password(body.password))).lastrowid
    db.audit(conn, user_id, None, "auth.register")
    return {"token": create_session(conn, user_id),
            "user": {"id": user_id, "username": body.username, "email": body.email.lower(), "role": "user"}}


@router.post("/login")
def login(body: Login, conn: sqlite3.Connection = Depends(get_conn)):
    user = db.row(conn, "SELECT * FROM users WHERE email = ?", (body.email.strip().lower(),))
    if not user or not check_password(body.password, user["password_hash"]):
        raise api_error(401, "invalid_credentials", "Email or password is incorrect.")
    db.audit(conn, user["id"], None, "auth.login")
    return {"token": create_session(conn, user["id"]),
            "user": {k: user[k] for k in ("id", "username", "email", "role")}}


@router.post("/logout")
def logout(token: str = Depends(bearer), conn: sqlite3.Connection = Depends(get_conn)):
    end_session(conn, token)
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return user


@router.get("/demo")
def demo_account():
    """Expose the demo login only when it is the documented default demo account."""
    return {"email": settings.demo_email, "password": settings.demo_password} if settings.demo_email.endswith("@example.com") else {}

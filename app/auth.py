import asyncio
import hashlib
import hmac
import os
import secrets
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from app.db import pool
from app.profile import COLUMNS, EvalProfile, Profile, ProfileUpdate, create_user, update_user

router = APIRouter(prefix="/api")

COOKIE = "session"
TOKEN_DAYS = 30
DAY = 86400


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + "$" + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5).hex()


def password_matches(password: str, stored: str) -> bool:
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split("$")[0])), stored)


# Checked when the email is unknown, so timing does not reveal which emails exist.
_NOBODY = hash_password(secrets.token_hex())


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def issue_token(conn, user_id: int) -> str:
    token = "twg_" + secrets.token_urlsafe(32)
    await conn.execute(
        "insert into tokens (hash, user_id, expires_at) values (%s, %s, now() + make_interval(days => %s))",
        (token_hash(token), user_id, TOKEN_DAYS),
    )
    return token


async def user_for_token(token: str) -> dict | None:
    async with pool.connection() as conn:
        cur = await conn.execute(
            f"select id, email, guest, {COLUMNS} from tokens join users on id = user_id "
            "where hash = %s and expires_at > now()",
            (token_hash(token),),
        )
        return await cur.fetchone()


def request_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else request.cookies.get(COOKIE, "")


async def current_user(request: Request) -> dict:
    user = await user_for_token(request_token(request))
    if not user:
        raise HTTPException(401, "Sign in first", {"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[dict, Depends(current_user)]


async def count_try(key: str, limit: int, seconds: int = 60, refusal: str = "") -> None:
    # shortcut: old rows are never deleted; add a cleanup if this table grows large.
    async with pool.connection() as conn:
        cur = await conn.execute(
            "insert into rate_limits as r (key) values (%s) on conflict (key) do update set "
            "count = case when r.window_start < now() - make_interval(secs => %s) then 1 else r.count + 1 end, "
            "window_start = case when r.window_start < now() - make_interval(secs => %s) then now() else r.window_start end "
            "returning count",
            (key, seconds, seconds),
        )
        count = (await cur.fetchone())["count"]
    if count > limit:
        raise HTTPException(429, refusal or f"Too many requests, try again {'in a minute' if seconds == 60 else 'tomorrow'}")


def address(request: Request) -> str:
    # Vercel sets x-real-ip itself, so callers cannot fake it there.
    return request.headers.get("x-real-ip") or request.client.host


def rate_limit(name: str, limit: int, seconds: int = 60):
    async def check(request: Request):
        await count_try(f"{name}:{address(request)}", limit, seconds)

    return Depends(check)


NEW_USERS = rate_limit("new-users", 1000, DAY)  # so nobody can fill the database


class Login(BaseModel):
    email: Annotated[
        str,
        StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    ]
    password: str = Field(min_length=8, max_length=128)


class SignUp(Login, Profile):
    pass


def start_session(response: Response, token: str) -> dict:
    response.set_cookie(
        COOKIE, token, max_age=TOKEN_DAYS * 86400, httponly=True, samesite="lax", secure="VERCEL" in os.environ
    )
    return {"token": token}


@router.post("/signup", status_code=201, dependencies=[rate_limit("signup", 20), NEW_USERS])
async def signup(body: SignUp, response: Response):
    password_hash = await asyncio.to_thread(hash_password, body.password)
    try:
        async with pool.connection() as conn:
            token = await issue_token(conn, await create_user(conn, body, body.email, password_hash))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That email already has an account") from None
    return start_session(response, token)


@router.post("/guest", status_code=201, dependencies=[rate_limit("guest", 30), NEW_USERS])
async def guest(body: Profile, response: Response):
    """Start without an email or password. Lasts as long as the cookie does."""
    async with pool.connection() as conn:
        token = await issue_token(conn, await create_user(conn, body, guest=True))
    return start_session(response, token)


@router.post("/login", dependencies=[rate_limit("login", 20)])
async def login(body: Login, response: Response):
    # By account as well as by address, so guesses from many addresses do not add up.
    await count_try(f"account:{token_hash(body.email)}", 10)
    async with pool.connection() as conn:
        user = await (
            await conn.execute("select id, password_hash from users where email = %s", (body.email,))
        ).fetchone()
    ok = await asyncio.to_thread(password_matches, body.password, user["password_hash"] if user else _NOBODY)
    if not (user and ok):
        raise HTTPException(401, "Wrong email or password")
    async with pool.connection() as conn:
        return start_session(response, await issue_token(conn, user["id"]))


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response):
    async with pool.connection() as conn:
        await conn.execute("delete from tokens where hash = %s", (token_hash(request_token(request)),))
    response.delete_cookie(COOKIE)


@router.get("/profile")
async def get_profile(user: CurrentUser):
    return user


@router.put("/profile")
async def put_profile(body: ProfileUpdate, user: CurrentUser):
    async with pool.connection() as conn:
        return await update_user(conn, user["id"], body)


@router.post("/eval/token", dependencies=[rate_limit("eval", 120), NEW_USERS])
async def eval_token(body: EvalProfile):
    """Create a fresh user with this profile. The token works for the API and as the MCP bearer token."""
    async with pool.connection() as conn:
        return {"token": await issue_token(conn, await create_user(conn, body))}

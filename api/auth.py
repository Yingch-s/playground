"""Email/password authentication with revocable, opaque sessions."""
import hashlib
import os
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from services import ORIGINS, connect

COOKIE = "pg_session"
LIFETIME = 7 * 24 * 60 * 60
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
PUBLIC_USER = "id, email, display_name, role"
INVITE = os.environ.get("PLAYGROUND_INVITE", "")
if ORIGINS[0].startswith("https://") and not re.fullmatch(r"[a-zA-Z0-9_-]{20,80}", INVITE):
    raise RuntimeError("Public demo requires a strong registration invite")


def protect_mutations(request: Request):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if (request.headers.get("origin") not in ORIGINS
            or request.headers.get("x-playground-request") != "1"):
        raise HTTPException(403, "请从 Playground 页面重新提交。")


router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    password: SecretStr

    def address(self):
        try:
            result = validate_email(self.email.strip(), check_deliverability=False,
                                    allow_smtputf8=False)
        except EmailNotValidError:
            raise HTTPException(422, "请输入有效的邮箱地址。") from None
        return result.ascii_email.lower()


class Registration(Credentials):
    invite: SecretStr | None = None


def session_hash(request: Request):
    token = request.cookies.get(COOKIE, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return hashlib.sha256(token.encode()).digest()


def current_user(request: Request):
    key = session_hash(request)
    if not key:
        return None
    with connect() as db:
        return db.execute("""
            SELECT u.id, u.email, u.display_name, u.role
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE token_hash = %s AND expires_at > now()
        """, (key,)).fetchone()


def require_user(user=Depends(current_user)):
    if not user:
        raise HTTPException(401, "请先登录。")
    return user


def require_maintainer(user=Depends(require_user)):
    if user["role"] != "maintainer":
        raise HTTPException(403, "仅平台维护者可以访问。")
    return user


def limit_attempts(request, address):
    # The local proxy is a shared client. Cap both aggregate work and per-account attempts.
    host = request.client.host if request.client else "unknown"
    with connect() as db:
        db.execute("DELETE FROM auth_attempts WHERE expires_at <= now()")
        for label, limit in (("client:" + host, 120), ("email:" + address, 10)):
            key = hashlib.sha256(label.encode()).digest()
            count = db.execute("""
                INSERT INTO auth_attempts VALUES (%s, 1, now() + interval '1 minute')
                ON CONFLICT (bucket) DO UPDATE SET attempts = auth_attempts.attempts + 1
                RETURNING attempts
            """, (key,)).fetchone()["attempts"]
            if count > limit:
                raise HTTPException(429, "操作过于频繁，请稍后再试。", headers={"Retry-After": "60"})


def start_session(db, user, request, response):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE token_hash = %s OR expires_at <= now()",
               (session_hash(request),))
    db.execute("""
        INSERT INTO sessions(token_hash, user_id, expires_at)
        VALUES (%s, %s, now() + %s * interval '1 second')
    """, (hashlib.sha256(token.encode()).digest(), user["id"], LIFETIME))
    response.set_cookie(COOKIE, token, max_age=LIFETIME, path="/", httponly=True,
                        samesite="lax", secure=request.headers["origin"].startswith("https://"))
    return {"user": user}


@router.post("/auth/register", status_code=201)
def register(payload: Registration, request: Request, response: Response):
    if INVITE and not secrets.compare_digest(
            payload.invite.get_secret_value().strip().encode() if payload.invite else b"", INVITE.encode()):
        raise HTTPException(403, "演示站仅限受邀注册，请检查邀请码。")
    address = payload.address()
    password = payload.password.get_secret_value()
    if not 8 <= len(password) <= 128 or not password.strip():
        raise HTTPException(422, "密码需为 8 至 128 个字符，不能全为空格。")
    limit_attempts(request, address)
    encoded = PASSWORDS.hash(password)
    with connect() as db:
        user = db.execute(f"""
            INSERT INTO users(email, password_hash, display_name) VALUES (%s, %s, %s)
            ON CONFLICT (email) DO NOTHING RETURNING {PUBLIC_USER}
        """, (address, encoded, "玩家" + secrets.token_hex(3))).fetchone()
        if not user:
            raise HTTPException(409, "该邮箱已注册，请切换到登录。")
        return start_session(db, user, request, response)


@router.post("/auth/login")
def login(payload: Credentials, request: Request, response: Response):
    address = payload.address()
    password = payload.password.get_secret_value()
    if not 1 <= len(password) <= 128:
        raise HTTPException(422, "请输入 1 至 128 个字符的密码。")
    limit_attempts(request, address)
    with connect() as db:
        user = db.execute(f"SELECT {PUBLIC_USER}, password_hash FROM users WHERE email = %s",
                          (address,)).fetchone()
    encoded = user.pop("password_hash") if user else DUMMY_HASH
    try:
        PASSWORDS.verify(encoded, password)
    except VerifyMismatchError:
        raise HTTPException(401, "邮箱或密码错误，请重新输入。") from None
    if not user:
        raise HTTPException(401, "邮箱或密码错误，请重新输入。")
    with connect() as db:
        if PASSWORDS.check_needs_rehash(encoded):
            db.execute("UPDATE users SET password_hash=%s WHERE id=%s AND password_hash=%s",
                       (PASSWORDS.hash(password), user["id"], encoded))
        return start_session(db, user, request, response)


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"user": user}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = %s", (session_hash(request),))
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax",
                           secure=request.headers["origin"].startswith("https://"))

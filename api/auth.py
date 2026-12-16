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

from services import ADMIN_ORIGIN, ORIGINS, connect

COOKIE = "pg_session"
LIFETIME = 7 * 24 * 60 * 60
ADMIN_COOKIE = "__Host-pg_admin" if (ADMIN_ORIGIN or "").startswith("https://") else "pg_admin_session"
ADMIN_LIFETIME = 8 * 60 * 60
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
PUBLIC_USER = "id, email, display_name, role, avatar, portfolio_enabled, portfolio_id"
INVITE = os.environ.get("PLAYGROUND_INVITE", "")


def check_registration_config():
    if ORIGINS[0].startswith("https://") and not re.fullmatch(r"[a-zA-Z0-9_-]{20,80}", INVITE):
        raise RuntimeError("Public registration requires a strong invite")


def protect_mutations(request: Request):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if (request.headers.get("origin") not in ORIGINS
            or request.headers.get("x-playground-request") != "1"):
        raise HTTPException(403, "请从 Playground 页面重新提交。")


def protect_admin_mutations(request: Request):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if (not ADMIN_ORIGIN or request.headers.get("origin") != ADMIN_ORIGIN
            or request.headers.get("x-playground-request") != "1"):
        raise HTTPException(403, "请从管理后台重新提交。")


router = APIRouter(prefix="/api", dependencies=[Depends(protect_mutations)])
admin_router = APIRouter(prefix="/api/admin/auth", dependencies=[Depends(protect_admin_mutations)])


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
    nickname: str | None = Field(default=None, max_length=24)
    invite: SecretStr | None = None


def session_hash(request: Request, *, admin=False):
    token = request.cookies.get(ADMIN_COOKIE if admin else COOKIE, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return hashlib.sha256(token.encode()).digest()


def session_user(request, *, admin):
    key = session_hash(request, admin=admin)
    if not key:
        return None
    with connect() as db:
        user = db.execute("""
            SELECT u.id, u.email, u.display_name, u.role, u.avatar, u.portfolio_enabled, u.portfolio_id
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE token_hash = %s AND expires_at > now() AND s.scope=%s AND u.role=%s
        """, (key, "admin" if admin else "player", "maintainer" if admin else "creator")).fetchone()
    # A different tab may have replaced the cookie since the form was opened.
    expected = request.headers.get("x-playground-account")
    if expected and user and expected != str(user["id"]):
        raise HTTPException(401, "账号已切换，请刷新后继续。")
    return user


def current_user(request: Request):
    return session_user(request, admin=False)


def current_admin(request: Request):
    return session_user(request, admin=True)


def require_user(user=Depends(current_user)):
    if not user:
        raise HTTPException(401, "请先登录。")
    return user


def require_maintainer(user=Depends(current_admin)):
    if not user:
        raise HTTPException(401, "请登录管理后台。")
    return user


def limit_attempts(request, address, *, admin=False, group="", per_address=10, per_client=120):
    # The local proxy is a shared client. Cap both aggregate work and per-account attempts.
    host = request.client.host if request.client else "unknown"
    scope = ("admin:" if admin else "") + group
    with connect() as db:
        db.execute("DELETE FROM auth_attempts WHERE expires_at <= now()")
        for label, limit in (("client:" + host, per_client), ("email:" + address, per_address)):
            key = hashlib.sha256((scope+label).encode()).digest()
            count = db.execute("""
                INSERT INTO auth_attempts VALUES (%s, 1, now() + interval '1 minute')
                ON CONFLICT (bucket) DO UPDATE SET attempts = auth_attempts.attempts + 1
                RETURNING attempts
            """, (key,)).fetchone()["attempts"]
            if count > limit:
                raise HTTPException(429, "操作过于频繁，请稍后再试。", headers={"Retry-After": "60"})


def start_session(db, user, request, response, *, admin=False):
    cookie, lifetime, scope = ((ADMIN_COOKIE, ADMIN_LIFETIME, "admin") if admin
                               else (COOKIE, LIFETIME, "player"))
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE (token_hash = %s AND scope=%s) OR expires_at <= now()",
               (session_hash(request,admin=admin),scope))
    db.execute("""
        INSERT INTO sessions(token_hash, user_id, expires_at, scope)
        VALUES (%s, %s, now() + %s * interval '1 second', %s)
    """, (hashlib.sha256(token.encode()).digest(), user["id"], lifetime,scope))
    response.set_cookie(cookie, token, max_age=lifetime, path="/", httponly=True,
                        samesite="strict" if admin else "lax", secure=request.headers["origin"].startswith("https://"))
    return {"user": user}


def checked_password(value, confirmation=None):
    password = value.get_secret_value()
    if not 8 <= len(password) <= 128 or not password.strip():
        raise HTTPException(422, "密码需为 8 至 128 个字符，不能全为空格。")
    if confirmation is not None and password != confirmation.get_secret_value():
        raise HTTPException(422, "两次输入的新密码不一致。")
    return password


@router.post("/auth/register", status_code=201)
def register(payload: Registration, request: Request, response: Response):
    if INVITE and not secrets.compare_digest(
            payload.invite.get_secret_value().strip().encode() if payload.invite else b"", INVITE.encode()):
        raise HTTPException(403, "邀请码无效，请检查后重试。")
    address = payload.address()
    password = checked_password(payload.password)
    nickname = (payload.nickname or "").strip()
    if nickname:
        from reviews import validate_name
        validate_name(nickname)
    limit_attempts(request, address)
    encoded = PASSWORDS.hash(password)
    with connect() as db:
        user = db.execute(f"""
            INSERT INTO users(email, password_hash, display_name, nickname_confirmed) VALUES (%s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING RETURNING {PUBLIC_USER}
        """, (address, encoded, nickname or ("玩家" + secrets.token_hex(3)), bool(nickname))).fetchone()
        if not user:
            raise HTTPException(409, "该邮箱已注册，请切换到登录。")
        return start_session(db, user, request, response)


def authenticate(payload, request, response, *, admin):
    role = "maintainer" if admin else "creator"
    failure = "管理员邮箱或密码错误。" if admin else "邮箱或密码错误，请重新输入。"
    address = payload.address()
    password = payload.password.get_secret_value()
    if not 1 <= len(password) <= 128:
        raise HTTPException(422, "请输入 1 至 128 个字符的密码。")
    limit_attempts(request, address,admin=admin)
    with connect() as db:
        user = db.execute(f"SELECT {PUBLIC_USER}, password_hash FROM users WHERE email=%s AND role=%s",
                          (address,role)).fetchone()
    encoded = user.pop("password_hash") if user else DUMMY_HASH
    try:
        PASSWORDS.verify(encoded, password)
    except VerifyMismatchError:
        raise HTTPException(401, failure) from None
    if not user:
        raise HTTPException(401, failure)
    with connect() as db:
        # A role change revokes every session. Serialize the final issue step with it.
        user = db.execute(f"""SELECT {PUBLIC_USER} FROM users WHERE id=%s AND role=%s AND password_hash=%s AND email=%s
                             FOR UPDATE""",(user["id"],role,encoded,address)).fetchone()
        if not user:
            raise HTTPException(401, failure)
        if PASSWORDS.check_needs_rehash(encoded):
            db.execute("UPDATE users SET password_hash=%s WHERE id=%s AND password_hash=%s",
                       (PASSWORDS.hash(password), user["id"], encoded))
        return start_session(db, user, request, response,admin=admin)


@router.post("/auth/login")
def login(payload: Credentials, request: Request, response: Response):
    return authenticate(payload, request, response,admin=False)


@admin_router.post("/login")
def admin_login(payload: Credentials, request: Request, response: Response):
    return authenticate(payload, request, response,admin=True)


@admin_router.get("/me")
def admin_me(user=Depends(current_admin)):
    return {"user": user}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"user": user}


class CurrentPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr


class PasswordChange(CurrentPassword):
    new_password: SecretStr
    confirm_password: SecretStr


def lock_account(db, request, user, current, *, admin=False):
    # Serialize credential changes with login, role changes and token redemption.
    account = db.execute(f"""SELECT {PUBLIC_USER}, password_hash FROM users
        WHERE id=%s AND role=%s FOR UPDATE""", (user["id"], "maintainer" if admin else "creator")).fetchone()
    if not account or not db.execute("""SELECT 1 FROM sessions
        WHERE user_id=%s AND scope=%s AND token_hash=%s AND expires_at>now() FOR UPDATE""",
        (user["id"], "admin" if admin else "player", session_hash(request,admin=admin))).fetchone():
        raise HTTPException(401, "登录已过期，请重新登录。")
    password = current.get_secret_value()
    encoded = account.pop("password_hash")
    try:
        if not 1 <= len(password) <= 128:
            raise VerifyMismatchError()
        PASSWORDS.verify(encoded, password)
    except VerifyMismatchError:
        raise HTTPException(403, "当前密码不正确，请重新输入。") from None
    return account


def invalidate_access(db, owner):
    db.execute("DELETE FROM sessions WHERE user_id=%s", (owner,))


def update_access(payload, request, response, user, *, admin=False):
    limit_attempts(request, str(user["id"]), admin=admin, group="security:", per_address=6)
    with connect() as db:
        account = lock_account(db, request, user, payload.current_password, admin=admin)
        if isinstance(payload, PasswordChange):
            password = checked_password(payload.new_password, payload.confirm_password)
            if password == payload.current_password.get_secret_value():
                raise HTTPException(422, "新密码需与当前密码不同。")
            db.execute("UPDATE users SET password_hash=%s WHERE id=%s",
                       (PASSWORDS.hash(password), user["id"]))
        invalidate_access(db, user["id"])
        return start_session(db, account, request, response, admin=admin)


@router.post("/auth/password")
def change_password(payload: PasswordChange, request: Request, response: Response, user=Depends(require_user)):
    return update_access(payload, request, response, user)


@router.post("/auth/logout-others")
def logout_others(payload: CurrentPassword, request: Request, response: Response, user=Depends(require_user)):
    return update_access(payload, request, response, user)


@admin_router.post("/password")
def admin_password(payload: PasswordChange, request: Request, response: Response, user=Depends(require_maintainer)):
    return update_access(payload, request, response, user, admin=True)


@admin_router.post("/logout-others")
def admin_logout_others(payload: CurrentPassword, request: Request, response: Response, user=Depends(require_maintainer)):
    return update_access(payload, request, response, user, admin=True)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, user=Depends(current_user)):
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = %s AND scope='player'", (session_hash(request),))
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax",
                           secure=request.headers["origin"].startswith("https://"))


@admin_router.post("/logout", status_code=204)
def admin_logout(request: Request, response: Response, user=Depends(current_admin)):
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=%s AND scope='admin'",
                   (session_hash(request,admin=True),))
    response.delete_cookie(ADMIN_COOKIE, path="/", httponly=True, samesite="strict",
                           secure=request.headers["origin"].startswith("https://"))

import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from fastapi import Depends, Header
from .db import SessionLocal, SessionToken, User
from .domain import fail, dt


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), 240_000
    ).hex()
    return salt + ":" + digest


def verify(password, hashed):
    return hmac.compare_digest(hash_password(password, hashed.split(":")[0]), hashed)


def database():
    with SessionLocal() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


def current_user(authorization: str = Header(default=""), db=Depends(database)):
    raw = authorization.removeprefix("Bearer ")
    token = db.get(SessionToken, hashlib.sha256(raw.encode()).hexdigest())
    if not token or dt(token.expires) <= datetime.now(timezone.utc):
        fail("请登录，或登录已过期", 401)
    user = db.get(User, token.user_id)
    if not user or not user.active:
        fail("账号已停用", 401)
    return user


def allow(*roles):
    def permission(user=Depends(current_user)):
        if user.role not in roles:
            fail("当前账号无此操作权限", 403)
        return user

    return permission


operation = allow("admin", "operator")
finance = allow("admin", "finance")
admin = allow("admin")

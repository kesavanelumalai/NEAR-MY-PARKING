import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import User

ALGO = "HS256"
TOKEN_HOURS = 12


def _load_secret() -> str:
    s = os.getenv("JWT_SECRET")
    if s:
        return s
    # local dev: create a random secret once and keep it in a file next to this one
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".jwt_secret")
    if os.path.exists(path):
        return open(path).read().strip()
    s = secrets.token_hex(32)
    with open(path, "w") as f:
        f.write(s)
    return s


SECRET = _load_secret()


def make_token(user: User) -> str:
    payload = {"sub": str(user.user_id), "role": user.role,
               "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)}
    return jwt.encode(payload, SECRET, algorithm=ALGO)


def current_user(authorization: Optional[str] = Header(None),
                 db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Login required")
    try:
        data = jwt.decode(authorization[7:].strip(), SECRET, algorithms=[ALGO])
        uid = int(data["sub"])
    except Exception:
        raise HTTPException(401, "Session expired. Please login again")
    user = db.get(User, uid)
    if not user:
        raise HTTPException(401, "Account not found")
    if user.blocked:
        raise HTTPException(403, "Your account is blocked. Please contact the admin")
    return user


def require_roles(*roles):
    """Dependency: the logged-in user must have one of these roles (role is read from the DB)."""
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "You are not allowed to do this")
        return user
    return check

"""Passwords, JWT tokens, and TOTP two-factor — all server-side."""
import datetime as dt

import pyotp
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import User

settings = get_settings()
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2 = OAuth2PasswordBearer(tokenUrl="auth/login")


def hash_password(raw: str) -> str:
    return pwd.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    return pwd.verify(raw, hashed)


def create_token(subject: str, version: int = 0) -> str:
    """Sign a session token. `version` is the account's token_version: raising it on the
    account makes every token signed before that moment stop working."""
    expire = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": subject, "exp": expire, "ver": version}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="Mr Beast by Pluto")


def totp_valid(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    cred_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        sub = payload.get("sub")
        if not sub:
            raise cred_error
    except JWTError:
        raise cred_error
    user = None
    # Tokens carry the user id (new scheme); fall back to email for any old token.
    if str(sub).isdigit():
        user = db.get(User, int(sub))
    if user is None:
        user = db.query(User).filter(User.email == sub).first()
    if not user or not user.active:
        raise cred_error
    # Tokens issued before the last password change are no longer accepted.
    if int(payload.get("ver", 0)) != (user.token_version or 0):
        raise cred_error
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admins only.")
    return user

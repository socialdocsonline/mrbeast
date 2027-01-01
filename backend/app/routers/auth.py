"""Registration, login (with optional 2FA), and TOTP setup."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import ratelimit
from ..database import get_db
from ..models import User
from ..schemas import RegisterIn, LoginIn, TokenOut, TwoFASetupOut, TwoFAVerifyIn, TwoFADisableIn, ChangePasswordIn
from ..security import (
    hash_password, verify_password, create_token, current_user,
    new_totp_secret, totp_uri, totp_valid,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    # The very first account to register becomes the platform admin/owner.
    # After that, only the admin can create accounts (see the admin router).
    if db.query(User).count() > 0:
        raise HTTPException(status_code=403, detail="Registration is closed. Ask your admin for an account.")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    user = User(
        email=body.email.lower(),
        username="admin",
        role="admin",
        active=True,
        hashed_password=hash_password(body.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_token(str(user.id), user.token_version or 0))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    ident = body.login.strip().lower()
    if ratelimit.blocked(ident):
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed sign-ins. Try again in about {ratelimit.WINDOW_SECONDS // 60} minutes.",
        )
    user = (
        db.query(User)
        .filter((User.username == ident) | (User.email == ident))
        .first()
    )
    if not user or not verify_password(body.password, user.hashed_password):
        ratelimit.record_failure(ident)
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    if not user.active:
        raise HTTPException(status_code=403, detail="This account has been disabled.")
    if user.totp_enabled:
        if not body.totp_code:
            # Signal the UI to ask for the 6-digit code.
            return TokenOut(access_token="", totp_required=True)
        if not totp_valid(user.totp_secret or "", body.totp_code):
            # A wrong code counts like a wrong password: both are things someone guesses.
            ratelimit.record_failure(ident)
            raise HTTPException(status_code=401, detail="Invalid 2FA code.")
    ratelimit.clear(ident)
    return TokenOut(access_token=create_token(str(user.id), user.token_version or 0))


@router.post("/2fa/setup", response_model=TwoFASetupOut)
def setup_2fa(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.totp_enabled:
        raise HTTPException(
            status_code=400,
            detail="2FA is already on. Turn it off first to enrol a new device.",
        )
    secret = new_totp_secret()
    user.totp_secret = secret
    db.commit()
    return TwoFASetupOut(secret=secret, otpauth_url=totp_uri(secret, user.email or user.username or "user"))


@router.post("/2fa/enable")
def enable_2fa(body: TwoFAVerifyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.totp_secret or not totp_valid(user.totp_secret, body.code):
        raise HTTPException(status_code=400, detail="Code did not match. Scan the QR and try again.")
    user.totp_enabled = True
    db.commit()
    return {"enabled": True}


@router.post("/2fa/disable")
def disable_2fa(body: TwoFADisableIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Needs the password and a current code, so a stolen session token alone
    cannot switch 2FA off."""
    # Guessing the code here counts towards the same throttle as sign-in attempts.
    key = user.username or user.email or str(user.id)
    if ratelimit.blocked(key):
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed attempts. Try again in about {ratelimit.WINDOW_SECONDS // 60} minutes.",
        )
    if not verify_password(body.password, user.hashed_password):
        ratelimit.record_failure(key)
        raise HTTPException(status_code=400, detail="Password is wrong.")
    if not totp_valid(user.totp_secret or "", body.code):
        ratelimit.record_failure(key)
        raise HTTPException(status_code=400, detail="2FA code did not match.")
    user.totp_enabled = False
    user.totp_secret = None
    db.commit()
    ratelimit.clear(key)
    return {"enabled": False}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "username": user.username,
        "role": user.role,
        "is_admin": user.role == "admin",
        "totp_enabled": user.totp_enabled,
    }


@router.post("/password")
def change_password(body: ChangePasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is wrong.")
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters.")
    user.hashed_password = hash_password(body.new_password)
    user.token_version = (user.token_version or 0) + 1  # signs out every other session
    db.commit()
    # ...and hands this session a fresh token, so the person changing the password stays signed in.
    return {"ok": True, "access_token": create_token(str(user.id), user.token_version or 0)}

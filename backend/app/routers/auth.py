"""Registration, login (with optional 2FA), and TOTP setup."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import RegisterIn, LoginIn, TokenOut, TwoFASetupOut, TwoFAVerifyIn, ChangePasswordIn
from ..security import (
    hash_password, verify_password, create_token, current_user,
    new_totp_secret, totp_uri, totp_valid,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    # Phase 1: single-owner. First account is you; further sign-ups are blocked.
    if db.query(User).count() > 0:
        raise HTTPException(status_code=403, detail="Registration is closed. One owner account exists.")
    user = User(email=body.email.lower(), hashed_password=hash_password(body.password))
    db.add(user)
    db.commit()
    return TokenOut(access_token=create_token(user.email))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Wrong email or password.")
    if user.totp_enabled:
        if not body.totp_code:
            # Signal the UI to ask for the 6-digit code.
            return TokenOut(access_token="", totp_required=True)
        if not totp_valid(user.totp_secret or "", body.totp_code):
            raise HTTPException(status_code=401, detail="Invalid 2FA code.")
    return TokenOut(access_token=create_token(user.email))


@router.post("/2fa/setup", response_model=TwoFASetupOut)
def setup_2fa(user: User = Depends(current_user), db: Session = Depends(get_db)):
    secret = new_totp_secret()
    user.totp_secret = secret
    db.commit()
    return TwoFASetupOut(secret=secret, otpauth_url=totp_uri(secret, user.email))


@router.post("/2fa/enable")
def enable_2fa(body: TwoFAVerifyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.totp_secret or not totp_valid(user.totp_secret, body.code):
        raise HTTPException(status_code=400, detail="Code did not match. Scan the QR and try again.")
    user.totp_enabled = True
    db.commit()
    return {"enabled": True}


@router.post("/2fa/disable")
def disable_2fa(user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.totp_enabled = False
    user.totp_secret = None
    db.commit()
    return {"enabled": False}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"email": user.email, "totp_enabled": user.totp_enabled}


@router.post("/password")
def change_password(body: ChangePasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is wrong.")
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters.")
    user.hashed_password = hash_password(body.new_password)
    db.commit()
    return {"ok": True}

"""Admin panel API — only the owner/admin can reach these. Create users (username +
password), enable/disable them, reset passwords, and see platform-wide stats. Every
user the admin creates gets their own fully isolated dashboard (own SMTP, own AI, own
campaigns and lists), so many users send at once without ever clashing."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, Campaign
from ..schemas import (
    AdminUserIn, AdminUserPatch, AdminUserOut, AdminResetPwIn, AdminOverviewOut,
)
from ..security import current_user, require_admin, hash_password

router = APIRouter(prefix="/admin", tags=["admin"])


def _stats(db: Session):
    """campaign count + emails sent, grouped by user_id, in two small queries."""
    camp = dict(
        db.query(Campaign.user_id, func.count(Campaign.id)).group_by(Campaign.user_id).all()
    )
    sent = dict(
        db.query(Campaign.user_id, func.coalesce(func.sum(Campaign.sent), 0)).group_by(Campaign.user_id).all()
    )
    return camp, sent


def _to_out(u: User, camp: dict, sent: dict) -> AdminUserOut:
    return AdminUserOut(
        id=u.id, username=u.username, email=u.email, role=u.role, active=bool(u.active),
        campaigns=int(camp.get(u.id, 0)), sent=int(sent.get(u.id, 0)), created_at=u.created_at,
    )


@router.get("/users", response_model=list[AdminUserOut])
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    camp, sent = _stats(db)
    users = db.query(User).order_by(User.id).all()
    return [_to_out(u, camp, sent) for u in users]


@router.post("/users", response_model=AdminUserOut)
def create_user(body: AdminUserIn, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    if not username:
        raise HTTPException(status_code=400, detail="Username is required.")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="That username is already taken.")
    email = (body.email or "").strip().lower() or None
    if email and db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="That email is already in use.")
    user = User(
        username=username,
        email=email,
        role="admin" if body.role == "admin" else "user",
        active=True,
        hashed_password=hash_password(body.password),
    )
    db.add(user); db.commit(); db.refresh(user)
    return _to_out(user, {}, {})


@router.patch("/users/{uid}", response_model=AdminUserOut)
def update_user(uid: int, body: AdminUserPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, uid)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id and body.active is False:
        raise HTTPException(status_code=400, detail="You can't disable your own admin account.")
    if body.active is not None:
        user.active = body.active
    if body.role is not None:
        user.role = "admin" if body.role == "admin" else "user"
    db.commit()
    camp, sent = _stats(db)
    return _to_out(user, camp, sent)


@router.post("/users/{uid}/password")
def reset_password(uid: int, body: AdminResetPwIn, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, uid)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    user.hashed_password = hash_password(body.new_password)
    # Signs the user out everywhere, including anyone holding a stolen session token.
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    return {"ok": True}


@router.delete("/users/{uid}")
def delete_user(uid: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, uid)
    if user is None:
        return {"deleted": True}
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You can't delete your own admin account.")
    db.delete(user); db.commit()  # cascades to their campaigns, templates, suppressions, settings
    return {"deleted": True}


@router.get("/overview", response_model=AdminOverviewOut)
def overview(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(func.count(User.id)).scalar() or 0
    active = db.query(func.count(User.id)).filter(User.active == True).scalar() or 0  # noqa: E712
    campaigns = db.query(func.count(Campaign.id)).scalar() or 0
    sent = db.query(func.coalesce(func.sum(Campaign.sent), 0)).scalar() or 0
    opens = db.query(func.coalesce(func.sum(Campaign.opens), 0)).scalar() or 0
    clicks = db.query(func.coalesce(func.sum(Campaign.clicks), 0)).scalar() or 0
    return AdminOverviewOut(
        users=int(users), active_users=int(active), campaigns=int(campaigns),
        emails_sent=int(sent), opens=int(opens), clicks=int(clicks),
    )

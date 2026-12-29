"""Deliverability cockpit endpoints."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, Suppression
from ..schemas import DnsCheckIn, SpamCheckIn, ListCheckIn
from ..security import current_user
from ..deliverability import check_dns, spam_score, list_health

router = APIRouter(prefix="/deliverability", tags=["deliverability"])


@router.post("/dns")
def dns(body: DnsCheckIn, _: User = Depends(current_user)):
    return check_dns(body.domain, body.dkim_selector)


@router.post("/spam")
def spam(body: SpamCheckIn, _: User = Depends(current_user)):
    return spam_score(body.subject, body.html_body)


@router.post("/list")
def listcheck(body: ListCheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    suppressed = {s.email for s in db.query(Suppression.email).filter(Suppression.user_id == user.id).all()}
    return list_health(body.emails, suppressed)

"""Do-not-send list + the public one-click unsubscribe endpoint."""
from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Suppression, User
from ..schemas import SuppressionIn, SuppressionOut
from ..security import current_user
from ..tokens import unsub_valid

router = APIRouter(tags=["suppressions"])


def _page(msg: str) -> str:
    return (
        "<html><body style='font-family:system-ui,sans-serif;background:#07080f;color:#eaf0ff;"
        "text-align:center;padding:90px 20px'><h2 style='font-weight:600'>" + msg + "</h2>"
        "<p style='color:#8b96c4'>Mr Beast by Pluto</p></body></html>"
    )


@router.get("/suppressions", response_model=list[SuppressionOut])
def list_suppressions(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.query(Suppression).order_by(Suppression.id.desc()).all()


@router.post("/suppressions", response_model=SuppressionOut)
def add_suppression(body: SuppressionIn, _: User = Depends(current_user), db: Session = Depends(get_db)):
    email = body.email.lower()
    existing = db.query(Suppression).filter(Suppression.email == email).first()
    if existing:
        return existing
    s = Suppression(email=email, reason=body.reason)
    db.add(s); db.commit(); db.refresh(s)
    return s


@router.delete("/suppressions/{sid}")
def delete_suppression(sid: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(Suppression, sid)
    if s:
        db.delete(s); db.commit()
    return {"deleted": True}


@router.get("/unsubscribe", response_class=HTMLResponse)
def unsubscribe(e: str, t: str, db: Session = Depends(get_db)):
    """Public — reached from the unsubscribe link in emails. No auth."""
    email = (e or "").lower()
    if not unsub_valid(email, t):
        return HTMLResponse(_page("This unsubscribe link is invalid."), status_code=400)
    if not db.query(Suppression).filter(Suppression.email == email).first():
        db.add(Suppression(email=email, reason="unsubscribe")); db.commit()
    return HTMLResponse(_page("You're unsubscribed. You won't receive more of these emails."))


@router.post("/unsubscribe")
def unsubscribe_oneclick(e: str = "", t: str = "", db: Session = Depends(get_db)):
    """RFC 8058 one-click: mailbox providers POST here from the List-Unsubscribe header."""
    email = (e or "").lower()
    if unsub_valid(email, t) and not db.query(Suppression).filter(Suppression.email == email).first():
        db.add(Suppression(email=email, reason="unsubscribe")); db.commit()
    return {"ok": True}

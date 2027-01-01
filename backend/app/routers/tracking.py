"""Public open-pixel and click-redirect endpoints. No auth — guarded by a per-recipient token."""
import base64

from fastapi import APIRouter, Depends, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Campaign, Recipient, TrackEvent
from ..tokens import track_valid

router = APIRouter(tags=["tracking"])

_PIXEL = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")


def _record(db: Session, cid: int, email: str, kind: str, url: str | None):
    db.add(TrackEvent(campaign_id=cid, email=email.lower(), kind=kind, url=url))
    c = db.get(Campaign, cid)
    if c:
        if kind == "open":
            r = db.query(Recipient).filter(Recipient.campaign_id == cid, Recipient.email == email.lower()).first()
            if r and not r.opened:
                r.opened = True
                c.opens += 1
        elif kind == "click":
            c.clicks += 1
    db.commit()


@router.get("/t/o/{cid}/{email}/{token}")
def open_pixel(cid: int, email: str, token: str, db: Session = Depends(get_db)):
    if track_valid(cid, email, token):
        try: _record(db, cid, email, "open", None)
        except Exception: pass  # noqa: BLE001 — never fail a pixel
    return Response(content=_PIXEL, media_type="image/gif", headers={"Cache-Control": "no-store"})


@router.get("/t/c/{cid}/{email}/{token}")
def click(cid: int, email: str, token: str, u: str = "", db: Session = Depends(get_db)):
    valid = track_valid(cid, email, token)
    if valid:
        try: _record(db, cid, email, "click", u)
        except Exception: pass  # noqa: BLE001
    # Only a correctly signed link may choose the destination, and only for a web
    # address. Otherwise this endpoint would let anyone use the sending domain to
    # redirect visitors to any site they like.
    if valid and u.startswith(("http://", "https://")):
        return RedirectResponse(u, status_code=302)
    return RedirectResponse("/", status_code=302)

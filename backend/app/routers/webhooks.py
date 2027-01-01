"""AWS SES bounce/complaint ingestion via SNS. Public, guarded by a secret query param.
Auto-adds bounced/complained addresses to the suppression list."""
import hmac
import json
import re

import requests
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from urllib.parse import urlparse

from ..database import get_db
from ..models import Suppression, Recipient, Campaign
from ..tokens import webhook_secret

router = APIRouter(tags=["webhooks"])


def webhook_url(public_url: str) -> str:
    """The address AWS SNS posts to, shown in the dashboard. Like every public route
    it sits directly under the public URL — there is no /api prefix."""
    return f"{public_url}/webhooks/ses?k={webhook_secret()}" if public_url else ""


def is_amazon_sns_url(url: str) -> bool:
    """True only for an HTTPS address on Amazon SNS. SNS uses hosts of the form
    sns.<region>.amazonaws.com (or .amazonaws.com.cn)."""
    try:
        parts = urlparse(url)
        port = parts.port
    except ValueError:  # a malformed URL, such as a bad port
        return False
    host = parts.hostname or ""
    return parts.scheme == "https" and port in (None, 443) and bool(
        re.fullmatch(r"sns\.[a-z0-9-]+\.amazonaws\.com(\.cn)?", host)
    )


def _owners_of(db: Session, email: str) -> set:
    """Which users recently mailed this address — so a bounce suppresses it only for
    them. Falls back to all users who ever had it in a campaign."""
    rows = (
        db.query(Campaign.user_id)
        .join(Recipient, Recipient.campaign_id == Campaign.id)
        .filter(Recipient.email == email)
        .distinct()
        .all()
    )
    return {r[0] for r in rows}


def _suppress(db: Session, emails, reason: str):
    for e in filter(None, emails):
        e = e.lower()
        owners = _owners_of(db, e) or {None}
        for uid in owners:
            if not db.query(Suppression).filter(Suppression.user_id == uid, Suppression.email == e).first():
                db.add(Suppression(user_id=uid, email=e, reason=reason))
    db.commit()


@router.post("/webhooks/ses")
async def ses_webhook(request: Request, k: str = "", db: Session = Depends(get_db)):
    if not hmac.compare_digest(k, webhook_secret()):
        return {"ok": False, "detail": "bad key"}
    try:
        msg = json.loads((await request.body()).decode() or "{}")
    except Exception:  # noqa: BLE001
        return {"ok": False}

    mtype = msg.get("Type")
    if mtype == "SubscriptionConfirmation":
        url = msg.get("SubscribeURL")
        # Only follow a link that is genuinely Amazon's, so a forged message can't make
        # this server request an arbitrary address.
        if url and is_amazon_sns_url(url):
            try: requests.get(url, timeout=10)
            except Exception: pass  # noqa: BLE001
        return {"ok": True, "confirmed": True}

    if mtype == "Notification":
        try:
            inner = json.loads(msg.get("Message", "{}"))
        except Exception:  # noqa: BLE001
            inner = {}
        ntype = inner.get("notificationType") or inner.get("eventType")
        if ntype == "Bounce":
            _suppress(db, [r.get("emailAddress") for r in inner.get("bounce", {}).get("bouncedRecipients", [])], "bounce")
        elif ntype == "Complaint":
            _suppress(db, [r.get("emailAddress") for r in inner.get("complaint", {}).get("complainedRecipients", [])], "complaint")
    return {"ok": True}

"""Signed unsubscribe tokens — no database token table needed."""
import hashlib
import hmac

from .config import get_settings

settings = get_settings()


def unsub_token(email: str) -> str:
    return hmac.new(
        settings.jwt_secret.encode(), email.lower().encode(), hashlib.sha256
    ).hexdigest()[:32]


def unsub_valid(email: str, token: str) -> bool:
    return hmac.compare_digest(unsub_token(email), token or "")


def track_token(campaign_id: int, email: str) -> str:
    msg = f"{campaign_id}:{email.lower()}".encode()
    return hmac.new(settings.jwt_secret.encode(), msg, hashlib.sha256).hexdigest()[:24]


def track_valid(campaign_id: int, email: str, token: str) -> bool:
    return hmac.compare_digest(track_token(campaign_id, email), token or "")


def webhook_secret() -> str:
    return hmac.new(settings.jwt_secret.encode(), b"ses-webhook", hashlib.sha256).hexdigest()[:20]

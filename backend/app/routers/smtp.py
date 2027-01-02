"""SMTP settings + connection test, all driven from the dashboard. The password is
stored encrypted and never sent back to the browser."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, SmtpAccount
from ..crypto import encrypt
from ..ai_providers import SUPPORTED_PROVIDERS, default_model, key_for_selection
from ..homoglyphs import to_homoglyphs
from ..schemas import (
    SmtpTestOut, SmtpSettingsIn, SmtpSettingsOut, TestSendIn, SmtpAccountIn, SmtpAccountOut,
)
from ..routers.webhooks import webhook_url as public_webhook_url
from ..security import current_user
from ..smtp_client import test_connection, resolve_smtp, get_or_create_settings, Sender, _account_cfg

router = APIRouter(prefix="/smtp", tags=["smtp"])


def _acct_out(a: SmtpAccount) -> SmtpAccountOut:
    return SmtpAccountOut(
        id=a.id, label=a.label, host=a.host, port=a.port, username=a.username,
        use_ssl=a.use_ssl, from_email=a.from_email, from_name=a.from_name,
        daily_limit=a.daily_limit, active=a.active, sent_today=a.sent_today,
        has_password=bool(a.password_enc),
    )


def _to_out(row) -> SmtpSettingsOut:
    return SmtpSettingsOut(
        smtp_host=row.smtp_host,
        smtp_port=row.smtp_port,
        smtp_user=row.smtp_user,
        smtp_use_ssl=row.smtp_use_ssl,
        from_email=row.from_email,
        from_name=row.from_name,
        throttle_per_second=row.throttle_per_second,
        batch_size=row.batch_size,
        pause_seconds=row.pause_seconds,
        has_password=bool(row.smtp_password_enc),
        ai_enabled=row.ai_enabled,
        ai_provider=getattr(row, "ai_provider", "horde") or "horde",
        ai_model=row.ai_model,
        ai_concurrency=row.ai_concurrency or 10,
        has_ai_key=bool(row.ai_api_key_enc),
        append_unsubscribe=row.append_unsubscribe,
        footer_text=row.footer_text,
        public_url=row.public_url,
        track_default=row.track_default,
        webhook_url=public_webhook_url(row.public_url),
        reply_to=row.reply_to,
        bcc=row.bcc,
        list_unsubscribe=row.list_unsubscribe,
    )


@router.get("/settings", response_model=SmtpSettingsOut)
def get_settings_route(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _to_out(get_or_create_settings(db, user.id))


@router.put("/settings", response_model=SmtpSettingsOut)
def save_settings(body: SmtpSettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.ai_provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=422, detail="Unsupported AI provider.")
    row = get_or_create_settings(db, user.id)
    previous_provider = getattr(row, "ai_provider", "horde") or "horde"
    row.smtp_host = body.smtp_host.strip()
    row.smtp_port = body.smtp_port
    row.smtp_user = body.smtp_user.strip()
    row.smtp_use_ssl = body.smtp_use_ssl
    row.from_email = body.from_email.strip()
    row.from_name = body.from_name.strip() or "Pluto"
    row.throttle_per_second = max(1, body.throttle_per_second)
    row.batch_size = max(1, body.batch_size)
    row.pause_seconds = max(0, body.pause_seconds)
    row.ai_enabled = body.ai_enabled
    row.ai_provider = body.ai_provider
    row.ai_model = body.ai_model.strip() or default_model(body.ai_provider)
    row.ai_concurrency = max(1, min(body.ai_concurrency, 32))
    row.append_unsubscribe = body.append_unsubscribe
    row.footer_text = body.footer_text
    row.public_url = body.public_url.strip().rstrip("/")
    row.track_default = body.track_default
    row.reply_to = body.reply_to.strip()
    row.bcc = body.bcc.strip()
    row.list_unsubscribe = body.list_unsubscribe
    # Keep existing SMTP secret unless a replacement is supplied.
    if body.smtp_password:
        row.smtp_password_enc = encrypt(body.smtp_password)
    if body.ai_clear_key:
        row.ai_api_key_enc = None  # explicit request to forget the saved key
    else:
        row.ai_api_key_enc = key_for_selection(
            previous_provider, row.ai_api_key_enc, body.ai_provider, body.ai_api_key, encrypt,
        )
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.post("/test", response_model=SmtpTestOut)
def smtp_test(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ok, detail = test_connection(resolve_smtp(db, user.id))
    return SmtpTestOut(ok=ok, detail=detail)


# ---- Extra SMTP accounts (rotation) ----
def _owned_account(db, aid, user) -> SmtpAccount:
    a = db.get(SmtpAccount, aid)
    if a is None or a.user_id != user.id:
        raise HTTPException(status_code=404, detail="Account not found.")
    return a


@router.get("/accounts", response_model=list[SmtpAccountOut])
def list_accounts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(SmtpAccount).filter(SmtpAccount.user_id == user.id).order_by(SmtpAccount.id).all()
    return [_acct_out(a) for a in rows]


@router.post("/accounts", response_model=SmtpAccountOut)
def add_account(body: SmtpAccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = SmtpAccount(
        user_id=user.id, label=body.label.strip(), host=body.host.strip(), port=body.port,
        username=body.username.strip(), use_ssl=body.use_ssl, from_email=body.from_email.strip(),
        from_name=body.from_name.strip(), daily_limit=max(0, body.daily_limit), active=body.active,
        password_enc=encrypt(body.password) if body.password else "",
    )
    db.add(a); db.commit(); db.refresh(a)
    return _acct_out(a)


@router.put("/accounts/{aid}", response_model=SmtpAccountOut)
def update_account(aid: int, body: SmtpAccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _owned_account(db, aid, user)
    a.label = body.label.strip(); a.host = body.host.strip(); a.port = body.port
    a.username = body.username.strip(); a.use_ssl = body.use_ssl
    a.from_email = body.from_email.strip(); a.from_name = body.from_name.strip()
    a.daily_limit = max(0, body.daily_limit); a.active = body.active
    if body.password:
        a.password_enc = encrypt(body.password)
    db.commit(); db.refresh(a)
    return _acct_out(a)


@router.delete("/accounts/{aid}")
def delete_account(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _owned_account(db, aid, user)
    db.delete(a); db.commit()
    return {"deleted": True}


@router.post("/accounts/{aid}/test", response_model=SmtpTestOut)
def test_account(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _owned_account(db, aid, user)
    cfg = _account_cfg(a, resolve_smtp(db, user.id))
    ok, detail = test_connection(cfg)
    return SmtpTestOut(ok=ok, detail=detail)


def subject_for_test(body: TestSendIn) -> str:
    """The subject of a test email, written with homoglyphs when the dashboard asks for it."""
    return to_homoglyphs(body.subject) if body.homoglyph_subject else body.subject


@router.post("/test-send", response_model=SmtpTestOut)
def test_send(body: TestSendIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = resolve_smtp(db, user.id)
    if not cfg.host:
        return SmtpTestOut(ok=False, detail="No SMTP host set. Save your SMTP settings first.")
    sender = Sender(cfg)
    try:
        sender.send(body.to, None, subject_for_test(body), body.html_body)
        return SmtpTestOut(ok=True, detail=f"Test email sent to {body.to}.")
    except Exception as exc:  # noqa: BLE001
        return SmtpTestOut(ok=False, detail=f"{type(exc).__name__}: {exc}")
    finally:
        sender.close()

"""Provider-agnostic SMTP sending. Works with any valid credentials — AWS SES,
Gmail, Mailgun, your own server — and the credentials are managed entirely from the
dashboard (stored in the database), so you never touch the VPS after it's running.

provider_of() groups the big shared mailbox providers (Gmail, Outlook, Yahoo,
Comcast, iCloud, AOL...) under one lane each, and gives every other domain its own
lane. The worker then paces each lane separately, so no provider — big or small —
ever gets a burst."""
import datetime as dt
import html as htmllib
import re
import smtplib
import time
from dataclasses import dataclass
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import get_settings
from .crypto import encrypt, decrypt
from .models import Setting, SmtpAccount

env = get_settings()

# Known consumer providers that host many addresses behind one mail system.
# Anything not listed paces on its own domain lane (so comcast.net, a company
# domain, or any other address is handled — never lumped into one bucket).
_GROUPS = {
    "gmail.com": "gmail", "googlemail.com": "gmail",
    "outlook.com": "outlook", "hotmail.com": "outlook", "hotmail.co.uk": "outlook",
    "live.com": "outlook", "msn.com": "outlook",
    "yahoo.com": "yahoo", "ymail.com": "yahoo", "yahoo.co.uk": "yahoo",
    "comcast.net": "comcast", "xfinity.com": "comcast",
    "icloud.com": "icloud", "me.com": "icloud", "mac.com": "icloud",
    "aol.com": "aol",
    "proton.me": "proton", "protonmail.com": "proton",
    "gmx.com": "gmx", "gmx.net": "gmx",
    "zoho.com": "zoho",
}


def provider_of(email: str) -> str:
    domain = email.rsplit("@", 1)[-1].lower().strip()
    return _GROUPS.get(domain, domain)


@dataclass
class SmtpConfig:
    host: str
    port: int
    user: str
    password: str
    use_ssl: bool
    from_email: str
    from_name: str
    throttle_per_second: int
    batch_size: int
    pause_seconds: int
    reply_to: str = ""
    bcc: str = ""
    list_unsubscribe: bool = True


def get_or_create_settings(db: Session, user_id: int | None = None) -> Setting:
    """Each user has their own settings row (own SMTP, own AI key, own from-address).
    The very first row on a fresh install is seeded from the environment so the owner's
    existing credentials keep working; every later user starts blank and configures
    their own from the dashboard."""
    row = db.query(Setting).filter(Setting.user_id == user_id).first()
    if row is None:
        first_ever = db.query(Setting).count() == 0
        if first_ever:
            row = Setting(
                user_id=user_id,
                smtp_host=env.smtp_host,
                smtp_port=env.smtp_port,
                smtp_user=env.smtp_user,
                smtp_password_enc=encrypt(env.smtp_password),
                smtp_use_ssl=env.smtp_use_ssl,
                from_email=env.from_email,
                from_name=env.from_name,
                throttle_per_second=env.throttle_per_second,
                batch_size=env.batch_size,
                pause_seconds=env.pause_seconds,
            )
        else:
            row = Setting(
                user_id=user_id,
                throttle_per_second=env.throttle_per_second,
                batch_size=env.batch_size,
                pause_seconds=env.pause_seconds,
            )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def resolve_smtp(db: Session, user_id: int | None = None) -> SmtpConfig:
    row = get_or_create_settings(db, user_id)
    return SmtpConfig(
        host=row.smtp_host,
        port=row.smtp_port,
        user=row.smtp_user,
        password=decrypt(row.smtp_password_enc),
        use_ssl=row.smtp_use_ssl,
        from_email=row.from_email,
        from_name=row.from_name,
        throttle_per_second=row.throttle_per_second,
        batch_size=row.batch_size,
        pause_seconds=row.pause_seconds,
        reply_to=row.reply_to,
        bcc=row.bcc,
        list_unsubscribe=row.list_unsubscribe,
    )


def _account_cfg(acct: SmtpAccount, base: SmtpConfig) -> SmtpConfig:
    """An extra account inherits pacing + reply-to/bcc/list-unsub from the primary."""
    return SmtpConfig(
        host=acct.host, port=acct.port, user=acct.username,
        password=decrypt(acct.password_enc), use_ssl=acct.use_ssl,
        from_email=acct.from_email or base.from_email,
        from_name=acct.from_name or base.from_name,
        throttle_per_second=base.throttle_per_second, batch_size=base.batch_size,
        pause_seconds=base.pause_seconds, reply_to=base.reply_to, bcc=base.bcc,
        list_unsubscribe=base.list_unsubscribe,
    )


def resolve_pool(db: Session, user_id: int | None = None):
    """Return the list of sending entries to rotate across: the primary SMTP (from
    Setting) plus every active extra account. Each entry: {cfg, account, limit}."""
    base = resolve_smtp(db, user_id)
    pool = []
    if base.host:
        pool.append({"cfg": base, "account": None, "limit": 0})
    today = dt.date.today().isoformat()
    changed = False
    accts = (
        db.query(SmtpAccount)
        .filter(SmtpAccount.user_id == user_id, SmtpAccount.active == True)  # noqa: E712
        .order_by(SmtpAccount.id).all()
    )
    for a in accts:
        if not a.host:
            continue
        if a.sent_date != today:  # new day → reset the daily counter
            a.sent_today = 0; a.sent_date = today; changed = True
        pool.append({"cfg": _account_cfg(a, base), "account": a, "limit": a.daily_limit or 0})
    if changed:
        db.commit()
    return base, pool


def _connect(cfg: SmtpConfig) -> smtplib.SMTP:
    if cfg.use_ssl or cfg.port == 465:
        server = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=20)
    else:
        server = smtplib.SMTP(cfg.host, cfg.port, timeout=20)
        server.starttls()
    if cfg.user:
        server.login(cfg.user, cfg.password)
    return server


def test_connection(cfg: SmtpConfig) -> tuple[bool, str]:
    """Powers the dashboard's 'Test connection' button."""
    if not cfg.host:
        return False, "No SMTP host set. Fill in your SMTP details and save first."
    try:
        server = _connect(cfg)
        server.noop()
        server.quit()
        return True, f"Connected to {cfg.host} as {cfg.user or '(no user)'} — looking good."
    except Exception as exc:  # noqa: BLE001 — report any failure plainly to the UI
        return False, f"{type(exc).__name__}: {exc}"


def html_to_text(html: str) -> str:
    """A readable plain-text version of an HTML email. Shipping both parts
    (multipart/alternative) is a real inbox-placement booster — HTML-only mail
    looks more like spam."""
    t = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", html or "")
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)</(p|div|tr|h[1-6]|li)>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = htmllib.unescape(t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n[ \t]+", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip() or "Please view this email in an HTML-capable email client."


def build_message(cfg: SmtpConfig, to_email: str, to_name: str | None, subject: str,
                  html: str, list_unsub: str | None = None, text: str | None = None,
                  attachments: list | None = None) -> MIMEMultipart:
    # text + html alternatives always go together (deliverability); if there are
    # attachments, wrap that in a mixed container alongside the files.
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text or html_to_text(html), "plain", "utf-8"))
    alt.attach(MIMEText(html, "html", "utf-8"))

    if attachments:
        msg = MIMEMultipart("mixed")
        msg.attach(alt)
        for fname, ctype, data in attachments:
            maintype, _, subtype = (ctype or "application/octet-stream").partition("/")
            part = MIMEBase(maintype or "application", subtype or "octet-stream")
            part.set_payload(data)
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=fname or "attachment")
            msg.attach(part)
    else:
        msg = alt

    msg["Subject"] = subject
    msg["From"] = formataddr((cfg.from_name, cfg.from_email))
    msg["To"] = formataddr((to_name or "", to_email))
    if cfg.reply_to:
        msg["Reply-To"] = cfg.reply_to
    if cfg.list_unsubscribe and list_unsub:
        msg["List-Unsubscribe"] = f"<{list_unsub}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    return msg


class Sender:
    """One live SMTP connection reused across a batch, then closed cleanly."""

    def __init__(self, cfg: SmtpConfig):
        self.cfg = cfg
        self.server: smtplib.SMTP | None = None

    def open(self):
        self.server = _connect(self.cfg)

    def send(self, to_email: str, to_name: str | None, subject: str, html: str,
             list_unsub: str | None = None, text: str | None = None, attachments: list | None = None):
        if self.server is None:
            self.open()
        msg = build_message(self.cfg, to_email, to_name, subject, html, list_unsub, text, attachments)
        recipients = [to_email] + ([self.cfg.bcc] if self.cfg.bcc else [])
        self.server.sendmail(self.cfg.from_email, recipients, msg.as_string())

    def close(self):
        if self.server is not None:
            try:
                self.server.quit()
            except Exception:  # noqa: BLE001
                pass
            self.server = None


class SenderPool:
    """Rotates sends round-robin across one or more SMTP accounts, each honouring its
    own daily cap. Drop-in for Sender: same send()/close(). A failing account is cooled
    down briefly and skipped, so one bad account never stalls the whole send."""

    def __init__(self, entries: list):
        # entries: [{cfg, account, limit}]  (account is an SmtpAccount or None for primary)
        self.entries = entries
        self.senders = [Sender(e["cfg"]) for e in entries]
        self.counts = [(e["account"].sent_today if e["account"] else 0) for e in entries]
        # Each account's count as last saved to the database, so only the sends made
        # since then are added on the next save.
        self.saved = {e["account"].id: cnt for e, cnt in zip(entries, self.counts) if e["account"] is not None}
        self.counted_on = dt.date.today().isoformat()
        self.cooldown = [0.0] * len(entries)
        self.rr = 0

    def _eligible(self, i: int) -> bool:
        if time.monotonic() < self.cooldown[i]:
            return False
        limit = self.entries[i]["limit"]
        return not (limit and self.counts[i] >= limit)

    def _pick(self):
        n = len(self.entries)
        for k in range(n):
            i = (self.rr + k) % n
            if self._eligible(i):
                self.rr = (i + 1) % n
                return i
        return None

    def send(self, to_email, to_name, subject, html, list_unsub=None, text=None, attachments=None):
        i = self._pick()
        if i is None:
            raise RuntimeError("All sending accounts have hit their daily limit.")
        try:
            self.senders[i].send(to_email, to_name, subject, html, list_unsub, text, attachments)
            self.counts[i] += 1
        except Exception:
            self.senders[i].close()
            self.cooldown[i] = time.monotonic() + 5.0
            raise

    def persist(self, db):
        """Add each account's sends since the last save to its daily count in the
        database. The sends are added to the stored count, not written as a total, so
        two campaigns sending through the same accounts at once do not overwrite each
        other's counts."""
        today = dt.date.today().isoformat()
        for e, cnt in zip(self.entries, self.counts):
            a = e["account"]
            if a is None:
                continue
            made = cnt - self.saved[a.id]
            if made <= 0:
                continue
            if today != self.counted_on:
                # The day changed while sending: what was stored belongs to yesterday.
                db.execute(text(
                    "UPDATE smtp_accounts SET sent_today = :made, sent_date = :day WHERE id = :id"
                ), {"made": made, "day": today, "id": a.id})
                self.counted_on = today
            else:
                db.execute(text(
                    "UPDATE smtp_accounts SET sent_today = sent_today + :made, sent_date = :day WHERE id = :id"
                ), {"made": made, "day": today, "id": a.id})
            self.saved[a.id] = cnt
        db.commit()

    def close(self):
        for s in self.senders:
            s.close()

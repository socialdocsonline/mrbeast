"""Data model for Phase 1. Kept deliberately small and solid.

Idempotency note: a Recipient row is the unit of truth for one send. A row moves
pending -> sending -> sent (or failed/skipped). The worker only ever picks rows
that are still 'pending', so a crash or restart never re-sends anyone already done.
"""
import datetime as dt

from sqlalchemy import String, Integer, Text, DateTime, ForeignKey, Boolean, UniqueConstraint, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True, nullable=True)
    username: Mapped[str | None] = mapped_column(String(80), unique=True, index=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # admin | user
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Raised whenever the password changes, which invalidates every session token
    # issued before then. Existing databases get this column from ensure_schema().
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(500))
    html_body: Mapped[str] = mapped_column(Text)
    preheader: Mapped[str] = mapped_column(String(300), default="")
    attachment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attachment_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    attachment_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    mode: Mapped[str] = mapped_column(String(20), default="stable")  # stable | rotate (rotate = Phase 4)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|queued|sending|paused|done|stopped
    # Which job is sending this campaign right now. A job that finds this value changed
    # knows another job has taken over (after a stop and a new send) and steps aside.
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    # When on, the subject is sent written with look-alike letters (homoglyphs.py).
    homoglyph_subject: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    throttle_per_second: Mapped[int] = mapped_column(Integer, default=10)
    batch_size: Mapped[int] = mapped_column(Integer, default=150)
    pause_seconds: Mapped[int] = mapped_column(Integer, default=2)

    total: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)

    # Tracking
    track: Mapped[bool] = mapped_column(Boolean, default=False)
    opens: Mapped[int] = mapped_column(Integer, default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)

    # A/B subject testing
    subject_b: Mapped[str] = mapped_column(String(500), default="")
    ab_test: Mapped[bool] = mapped_column(Boolean, default=False)
    ab_percent: Mapped[int] = mapped_column(Integer, default=20)
    ab_window_min: Mapped[int] = mapped_column(Integer, default=60)
    ab_phase: Mapped[str] = mapped_column(String(20), default="none")  # none|testing|sent
    winner: Mapped[str] = mapped_column(String(1), default="")  # a|b

    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    recipients: Mapped[list["Recipient"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan"
    )


class Recipient(Base):
    __tablename__ = "recipients"
    __table_args__ = (UniqueConstraint("campaign_id", "email", name="uq_campaign_email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(80), nullable=True)  # provider group or domain lane
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    variant: Mapped[str | None] = mapped_column(String(1), nullable=True)  # a|b for A/B test slice
    opened: Mapped[bool] = mapped_column(Boolean, default=False)

    campaign: Mapped["Campaign"] = relationship(back_populates="recipients")


class Setting(Base):
    """Single-row settings, all editable from the dashboard. The SMTP password is
    stored encrypted at rest — never returned to the browser in the clear."""
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, unique=True, nullable=True)
    smtp_host: Mapped[str] = mapped_column(String(255), default="")
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_user: Mapped[str] = mapped_column(String(255), default="")
    smtp_password_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    smtp_use_ssl: Mapped[bool] = mapped_column(Boolean, default=False)
    from_email: Mapped[str] = mapped_column(String(320), default="")
    from_name: Mapped[str] = mapped_column(String(200), default="Pluto")

    throttle_per_second: Mapped[int] = mapped_column(Integer, default=10)
    batch_size: Mapped[int] = mapped_column(Integer, default=150)
    pause_seconds: Mapped[int] = mapped_column(Integer, default=2)

    # AI (Rotate mode) — also dashboard-managed, key encrypted at rest
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_concurrency: Mapped[int] = mapped_column(Integer, default=10)
    # New settings start on the free provider, which needs no key; the registry is in ai_providers.py.
    ai_provider: Mapped[str] = mapped_column(String(20), default="horde")
    ai_model: Mapped[str] = mapped_column(String(80), default="koboldcpp/Qwen3.5-35B-A3B-heretic-v2")
    ai_api_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Compliance / footer
    append_unsubscribe: Mapped[bool] = mapped_column(Boolean, default=True)
    footer_text: Mapped[str] = mapped_column(Text, default="")
    public_url: Mapped[str] = mapped_column(String(255), default="")  # e.g. https://plutomail.site, for unsubscribe links
    track_default: Mapped[bool] = mapped_column(Boolean, default=False)
    reply_to: Mapped[str] = mapped_column(String(320), default="")
    bcc: Mapped[str] = mapped_column(String(320), default="")
    list_unsubscribe: Mapped[bool] = mapped_column(Boolean, default=True)


class SmtpAccount(Base):
    """Extra SMTP accounts a user can add beyond their primary (in Setting). The send
    engine rotates across the primary + all active accounts, each with its own optional
    daily cap — spreading volume for throughput and sender reputation."""
    __tablename__ = "smtp_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    host: Mapped[str] = mapped_column(String(255), default="")
    port: Mapped[int] = mapped_column(Integer, default=587)
    username: Mapped[str] = mapped_column(String(255), default="")
    password_enc: Mapped[str] = mapped_column(Text, default="")
    use_ssl: Mapped[bool] = mapped_column(Boolean, default=False)
    from_email: Mapped[str] = mapped_column(String(320), default="")
    from_name: Mapped[str] = mapped_column(String(200), default="")
    daily_limit: Mapped[int] = mapped_column(Integer, default=0)  # 0 = unlimited
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sent_today: Mapped[int] = mapped_column(Integer, default=0)
    sent_date: Mapped[str] = mapped_column(String(10), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Template(Base):
    """A saved letter you can reuse."""
    __tablename__ = "templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(500), default="")
    html_body: Mapped[str] = mapped_column(Text, default="")
    mode: Mapped[str] = mapped_column(String(20), default="stable")
    subject_b: Mapped[str] = mapped_column(String(500), default="")
    ab_test: Mapped[bool] = mapped_column(Boolean, default=False)
    ab_percent: Mapped[int] = mapped_column(Integer, default=20)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Suppression(Base):
    """Permanent do-not-send list: unsubscribes and hard bounces land here."""
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("user_id", "email", name="uq_user_suppression"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    reason: Mapped[str] = mapped_column(String(40), default="unsubscribe")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TrackEvent(Base):
    """One open or click event."""
    __tablename__ = "track_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # open|click
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

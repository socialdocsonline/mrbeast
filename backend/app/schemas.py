"""Request/response shapes."""
import datetime as dt

from pydantic import BaseModel, EmailStr


class RegisterIn(BaseModel):
    email: EmailStr
    password: str


class LoginIn(BaseModel):
    login: str  # username or email
    password: str
    totp_code: str | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    totp_required: bool = False


class TwoFASetupOut(BaseModel):
    secret: str
    otpauth_url: str


class TwoFAVerifyIn(BaseModel):
    code: str


class TwoFADisableIn(BaseModel):
    """Turning 2FA off proves it is really the account holder, not just a stolen session."""
    password: str
    code: str


class SmtpTestOut(BaseModel):
    ok: bool
    detail: str


class SmtpSettingsIn(BaseModel):
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str | None = None  # blank/omitted = keep the stored one
    smtp_use_ssl: bool = False
    from_email: str = ""
    from_name: str = "Pluto"
    throttle_per_second: int = 10
    batch_size: int = 150
    pause_seconds: int = 2
    ai_enabled: bool = False
    ai_provider: str = "horde"  # the free provider; validated against ai_providers.SUPPORTED_PROVIDERS
    ai_model: str = ""  # blank = selected provider default
    ai_concurrency: int = 10
    ai_api_key: str | None = None  # blank = keep only if provider is unchanged
    ai_clear_key: bool = False  # true = forget the stored AI key for this provider
    append_unsubscribe: bool = True
    footer_text: str = ""
    public_url: str = ""
    track_default: bool = False
    reply_to: str = ""
    bcc: str = ""
    list_unsubscribe: bool = True


class SmtpSettingsOut(BaseModel):
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_use_ssl: bool
    from_email: str
    from_name: str
    throttle_per_second: int
    batch_size: int
    pause_seconds: int
    has_password: bool
    ai_enabled: bool
    ai_provider: str = "horde"
    ai_model: str
    ai_concurrency: int = 10
    has_ai_key: bool
    append_unsubscribe: bool
    footer_text: str
    public_url: str
    track_default: bool
    webhook_url: str
    reply_to: str
    bcc: str
    list_unsubscribe: bool


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


# ---- Extra SMTP accounts (rotation) ----
class SmtpAccountIn(BaseModel):
    label: str = ""
    host: str
    port: int = 587
    username: str = ""
    password: str = ""   # plaintext in; blank on edit keeps the stored one
    use_ssl: bool = False
    from_email: str = ""
    from_name: str = ""
    daily_limit: int = 0
    active: bool = True


class SmtpAccountOut(BaseModel):
    id: int
    label: str = ""
    host: str = ""
    port: int = 587
    username: str = ""
    use_ssl: bool = False
    from_email: str = ""
    from_name: str = ""
    daily_limit: int = 0
    active: bool = True
    sent_today: int = 0
    has_password: bool = False


# ---- AI assist (subjects + polish) ----
class AiContentIn(BaseModel):
    subject: str = ""
    html_body: str = ""


class SubjectsOut(BaseModel):
    ok: bool
    subjects: list[str] = []
    detail: str = ""


class PolishOut(BaseModel):
    ok: bool
    score: int = 0
    issues: list[dict] = []
    better_subject: str = ""
    spam_words: list[str] = []
    tips: list[str] = []
    detail: str = ""


# ---- Admin / multi-user ----
class AdminUserIn(BaseModel):
    username: str
    password: str
    email: str | None = None
    role: str = "user"  # user | admin


class AdminUserPatch(BaseModel):
    active: bool | None = None
    role: str | None = None


class AdminResetPwIn(BaseModel):
    new_password: str


class AdminUserOut(BaseModel):
    id: int
    username: str | None = None
    email: str | None = None
    role: str = "user"
    active: bool = True
    campaigns: int = 0
    sent: int = 0
    created_at: dt.datetime | None = None


class AdminOverviewOut(BaseModel):
    users: int
    active_users: int
    campaigns: int
    emails_sent: int
    opens: int
    clicks: int


class TemplateIn(BaseModel):
    name: str
    subject: str = ""
    html_body: str = ""
    mode: str = "stable"
    subject_b: str = ""
    ab_test: bool = False
    ab_percent: int = 20


class TemplateOut(BaseModel):
    id: int
    name: str
    subject: str
    html_body: str
    mode: str = "stable"
    subject_b: str = ""
    ab_test: bool = False
    ab_percent: int = 20

    class Config:
        from_attributes = True


class TestSendIn(BaseModel):
    to: EmailStr
    subject: str = "Mr Beast by Pluto — test"
    homoglyph_subject: bool = False
    html_body: str = "<p>This is a test send from <b>Mr Beast by Pluto</b>. If you got this, your SMTP works. 🚀</p>"


class SuppressionIn(BaseModel):
    email: EmailStr
    reason: str = "manual"


class SuppressionOut(BaseModel):
    id: int
    email: str
    reason: str

    class Config:
        from_attributes = True


class PreviewItem(BaseModel):
    email: str
    name: str | None = None
    subject: str
    html: str
    ai: bool  # True if the AI wrote it, False if it fell back to Stable


class PreviewOut(BaseModel):
    items: list[PreviewItem]
    note: str | None = None


class EstimateOut(BaseModel):
    recipients: int
    est_usd: float
    per_email_usd: float
    note: str


class RecipientIn(BaseModel):
    email: EmailStr
    name: str | None = None


class CampaignIn(BaseModel):
    name: str
    subject: str
    html_body: str
    preheader: str = ""
    recipients: list[RecipientIn]
    mode: str = "stable"  # stable | rotate
    dry_run: bool = False
    schedule_at: dt.datetime | None = None  # ISO datetime; omit to send now
    track: bool | None = None  # None = use the dashboard default
    subject_b: str = ""
    ab_test: bool = False
    homoglyph_subject: bool = False
    ab_percent: int = 20
    ab_window_min: int = 60
    throttle_per_second: int | None = None
    batch_size: int | None = None
    pause_seconds: int | None = None


class DnsCheckIn(BaseModel):
    domain: str
    dkim_selector: str = ""


class SpamCheckIn(BaseModel):
    subject: str = ""
    html_body: str = ""


class SubjectCheckOut(BaseModel):
    ok: bool  # True when the subject has no spam signs
    issues: list[dict] = []


class ListCheckIn(BaseModel):
    emails: list[str]


class CommandIn(BaseModel):
    instruction: str


class CommandOut(BaseModel):
    ok: bool
    detail: str | None = None
    name: str = ""
    subject: str = ""
    html_body: str = ""
    mode: str = "stable"
    schedule_at: str | None = None
    audience_note: str | None = None


class AdhocPreviewIn(BaseModel):
    subject: str
    html_body: str
    recipients: list[RecipientIn]
    mode: str = "rotate"
    homoglyph_subject: bool = False


class CampaignOut(BaseModel):
    id: int
    name: str
    subject: str
    mode: str
    status: str
    dry_run: bool
    total: int
    sent: int
    failed: int
    skipped: int
    track: bool = False
    opens: int = 0
    clicks: int = 0
    ab_test: bool = False
    homoglyph_subject: bool = False
    ab_phase: str = "none"
    winner: str = ""
    preheader: str = ""
    attachment_name: str | None = None

    class Config:
        from_attributes = True

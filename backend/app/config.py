"""Central configuration. Every secret comes from the environment — never hard-coded,
never sent to the browser. Copy .env.example to .env and fill it in on your VPS."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core infra
    database_url: str = "postgresql+psycopg2://beast:beast@db:5432/beast"
    redis_url: str = "redis://redis:6379/0"

    # Auth
    jwt_secret: str = "change-me-to-a-long-random-string"  # the app refuses to start on this default
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 43200  # 30 days — don't log the user out daily

    # SMTP — works with ANY provider: AWS SES, Gmail/Workspace, Mailgun, Postmark,
    # SendGrid, your own mail server... Just supply valid SMTP credentials.
    smtp_host: str = ""
    smtp_port: int = 587            # 587 = STARTTLS, 465 = SSL
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_ssl: bool = False      # set true for port 465
    from_email: str = ""
    from_name: str = "Pluto"

    # Sending guardrails (also editable from the dashboard). At these defaults the engine
    # sends at the throttle for 150 emails, rests 2 seconds, and repeats.
    throttle_per_second: int = 10
    batch_size: int = 150
    pause_seconds: int = 2

    # Dashboard origin for CORS
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()

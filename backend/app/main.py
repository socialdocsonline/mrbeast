"""Mr Beast by Pluto — API entrypoint."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import Base, engine, ensure_schema, ensure_data
from .routers import health, auth, admin, smtp, campaigns, templates, suppressions, ai, deliverability, tracking, webhooks

settings = get_settings()

app = FastAPI(title="Mr Beast by Pluto", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_real_secret() -> None:
    """Fail fast on the shipped default JWT_SECRET. That value is public, so with it
    anyone could forge a login token; it also derives the key that encrypts the SMTP
    passwords and AI keys at rest."""
    if settings.jwt_secret == "change-me-to-a-long-random-string":
        raise RuntimeError(
            "JWT_SECRET is still the default. Set it to a long random string in "
            "backend/.env (make one with: openssl rand -hex 32) and start again."
        )


@app.on_event("startup")
def on_startup():
    require_real_secret()
    Base.metadata.create_all(bind=engine)
    ensure_schema()  # add any columns added to existing tables since last deploy
    ensure_data()    # promote first user to admin + give old rows an owner (multi-tenant)


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(smtp.router)
app.include_router(campaigns.router)
app.include_router(templates.router)
app.include_router(suppressions.router)
app.include_router(ai.router)
app.include_router(deliverability.router)
app.include_router(tracking.router)
app.include_router(webhooks.router)

"""Database engine and session. One place, reused by API and worker alike."""
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from .config import get_settings

settings = get_settings()

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def ensure_schema():
    """Lightweight auto-migration: add any model columns missing from existing tables.
    create_all() makes new tables but never alters old ones, so this keeps the schema
    in step as the app grows — no data loss, no manual migrations."""
    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        existing = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing:
                continue
            coltype = col.type.compile(dialect=engine.dialect)
            default = ""
            d = getattr(col.default, "arg", None) if col.default is not None else None
            if isinstance(d, bool):
                default = f" DEFAULT {'true' if d else 'false'}"
            elif isinstance(d, (int, float)):
                default = f" DEFAULT {d}"
            elif isinstance(d, str):
                safe = d.replace("'", "''")
                default = f" DEFAULT '{safe}'"
            with engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN IF NOT EXISTS {col.name} {coltype}{default}'))

    _ensure_constraints(insp)


def _ensure_constraints(insp):
    """One-off structural fixes that ADD COLUMN can't express: relaxing the old
    single-tenant uniqueness so many users can coexist. All guarded + idempotent."""
    stmts = []
    if insp.has_table("suppressions"):
        # old single-tenant global unique on email -> now unique per (user_id, email)
        stmts.append("ALTER TABLE suppressions DROP CONSTRAINT IF EXISTS suppressions_email_key")
        stmts.append(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='uq_user_suppression') "
            "THEN ALTER TABLE suppressions ADD CONSTRAINT uq_user_suppression UNIQUE (user_id, email); END IF; END $$"
        )
    if insp.has_table("users"):
        # email no longer required (admin-created users may log in by username only)
        stmts.append("ALTER TABLE users ALTER COLUMN email DROP NOT NULL")
    if insp.has_table("settings"):
        # settings used to be a single row (id=1); now one row per user -> let id auto-advance
        stmts.append(
            "SELECT setval(pg_get_serial_sequence('settings','id'), "
            "GREATEST((SELECT COALESCE(MAX(id),1) FROM settings), 1))"
        )
        stmts.append(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='uq_settings_user') "
            "THEN ALTER TABLE settings ADD CONSTRAINT uq_settings_user UNIQUE (user_id); END IF; END $$"
        )
    for sql in stmts:
        try:
            with engine.begin() as conn:
                conn.execute(text(sql))
        except Exception as exc:  # pragma: no cover - best-effort migration
            print(f"[ensure_constraints] skipped: {exc}")


def ensure_data():
    """Promote the first-ever account to admin and give existing rows an owner.
    Runs every startup but only acts while anything is still unassigned, so it is safe."""
    from . import models  # local import avoids circular import at module load

    with SessionLocal() as db:
        admin = db.query(models.User).order_by(models.User.id).first()
        if admin is None:
            return  # no users yet; first registrant becomes admin in the auth router
        changed = False
        if not db.query(models.User).filter(models.User.role == "admin").first():
            admin.role = "admin"
            changed = True
        if not admin.username:
            admin.username = "admin"
            changed = True
        if admin.active is None:
            admin.active = True
            changed = True
        # Backfill ownership of anything created before multi-tenancy existed.
        for model in (models.Campaign, models.Template, models.Suppression, models.Setting):
            rows = db.query(model).filter(model.user_id.is_(None)).update(
                {model.user_id: admin.id}, synchronize_session=False
            )
            if rows:
                changed = True
        if changed:
            db.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

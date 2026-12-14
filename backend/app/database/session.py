import importlib.util
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.pool import NullPool
from app.core.config import settings


def resolve_sqlalchemy_database_url(raw_url: str) -> str:
    """Normalize Neon/Render postgres:// or postgresql:// URLs to psycopg v3 when psycopg2 is absent."""
    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and importlib.util.find_spec("psycopg2") is None:
        if importlib.util.find_spec("psycopg") is not None:
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


RESOLVED_DATABASE_URL = resolve_sqlalchemy_database_url(settings.DATABASE_URL)

connect_args = {}
engine_kwargs = {"pool_pre_ping": True}

if RESOLVED_DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
else:
    connect_args["connect_timeout"] = max(2, int(settings.DB_CONNECT_TIMEOUT_SECONDS or 5))
    if settings.DB_SSL_MODE:
        connect_args["sslmode"] = settings.DB_SSL_MODE
    elif "neon.tech" in RESOLVED_DATABASE_URL and "sslmode=" not in RESOLVED_DATABASE_URL:
        # Neon requires TLS/SSL connections cleanly
        connect_args["sslmode"] = "require"

    pool_mode = (settings.DB_POOL_MODE or "standard").strip().lower()
    # When using Neon's `-pooler` endpoint or serverless NullPool mode, avoid redundant client pooling
    if pool_mode == "serverless_nullpool" or (
        "-pooler." in RESOLVED_DATABASE_URL and pool_mode == "standard"
    ):
        engine_kwargs["poolclass"] = NullPool
    elif pool_mode in {"cloud_run_small", "render_small", "free_small"}:
        engine_kwargs["pool_size"] = min(int(settings.DB_POOL_SIZE or 4), 5)
        engine_kwargs["max_overflow"] = min(int(settings.DB_MAX_OVERFLOW or 5), 5)
        engine_kwargs["pool_recycle"] = int(settings.DB_POOL_RECYCLE_SECONDS or 300)
        engine_kwargs["pool_timeout"] = 15
    else:
        engine_kwargs["pool_size"] = int(settings.DB_POOL_SIZE or 10)
        engine_kwargs["max_overflow"] = int(settings.DB_MAX_OVERFLOW or 20)
        engine_kwargs["pool_recycle"] = int(settings.DB_POOL_RECYCLE_SECONDS or 1800)

engine = create_engine(
    RESOLVED_DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """Dependency for obtaining database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

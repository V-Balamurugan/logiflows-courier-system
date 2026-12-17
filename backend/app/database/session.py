import importlib.util
from typing import Any, Dict, Generator, Tuple
from urllib.parse import urlparse
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.pool import NullPool
from app.core.config import settings


def resolve_sqlalchemy_database_url(raw_url: str) -> str:
    """
    Deterministically resolve database URLs and select an installed PostgreSQL DBAPI driver.

    - Preserves valid SQLite URLs (``sqlite://`` / ``sqlite+pysqlite://``).
    - Normalizes legacy ``postgres://`` schemes to ``postgresql://``.
    - Preserves explicitly selected PostgreSQL dialects (e.g. ``postgresql+psycopg://``,
      ``postgresql+psycopg2://``, ``postgresql+asyncpg://``) without silently switching drivers.
    - For generic ``postgresql://`` / ``postgres://`` URLs, deterministically selects ``psycopg`` (v3)
      when installed (regardless of whether ``psycopg2`` is also present), falling back to
      ``psycopg2`` only when ``psycopg`` is absent.
    - Raises ``ValueError`` for empty or unsupported URL schemes and ``RuntimeError`` when
      no supported PostgreSQL driver is installed.
    """
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("Database URL must not be empty.")

    if "://" not in url:
        raise ValueError("Unsupported database URL format: missing scheme separator '://'.")

    scheme = url.split("://", 1)[0].strip().lower()
    if scheme in {"sqlite", "sqlite+pysqlite"}:
        return url

    if scheme == "postgres":
        url = "postgresql://" + url[len("postgres://") :]
        scheme = "postgresql"

    if scheme.startswith("postgresql+"):
        driver = scheme.split("+", 1)[1].strip()
        if not driver:
            raise ValueError("Invalid SQLAlchemy PostgreSQL driver dialect in database URL.")
        return url

    if scheme == "postgresql":
        parsed = urlparse(url)
        if not parsed.hostname:
            raise ValueError("Invalid PostgreSQL database URL: missing hostname.")
        if importlib.util.find_spec("psycopg") is not None:
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        if importlib.util.find_spec("psycopg2") is not None:
            return "postgresql+psycopg2://" + url[len("postgresql://") :]
        raise RuntimeError("No supported PostgreSQL DBAPI driver installed (expected 'psycopg' or 'psycopg2').")

    raise ValueError(f"Unsupported database URL scheme: {scheme}")


def build_engine_config(resolved_url: str, runtime_settings: Any = settings) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Build SQLAlchemy `connect_args` and engine pool kwargs for SQLite, standard PG, or Neon endpoints."""
    args: Dict[str, Any] = {}
    kwargs: Dict[str, Any] = {"pool_pre_ping": True}

    if resolved_url.startswith("sqlite"):
        args = {"check_same_thread": False}
        return args, kwargs

    args["connect_timeout"] = max(2, int(runtime_settings.DB_CONNECT_TIMEOUT_SECONDS or 5))
    if int(runtime_settings.DB_QUERY_TIMEOUT_MS or 0) > 0 and "-pooler." not in resolved_url:
        args["options"] = f"-c statement_timeout={int(runtime_settings.DB_QUERY_TIMEOUT_MS)}"
    if runtime_settings.DB_SSL_MODE:
        args["sslmode"] = runtime_settings.DB_SSL_MODE
    elif "neon.tech" in resolved_url and "sslmode=" not in resolved_url:
        # Neon requires TLS/SSL connections cleanly
        args["sslmode"] = "require"

    pool_mode = (runtime_settings.DB_POOL_MODE or "standard").strip().lower()
    # When using Neon's `-pooler` endpoint or serverless NullPool mode, avoid redundant client pooling
    if pool_mode == "serverless_nullpool" or (
        "-pooler." in resolved_url and pool_mode == "standard"
    ):
        kwargs["poolclass"] = NullPool
    elif pool_mode in {"cloud_run_small", "render_small", "free_small"}:
        kwargs["pool_size"] = min(int(runtime_settings.DB_POOL_SIZE or 4), 5)
        kwargs["max_overflow"] = min(int(runtime_settings.DB_MAX_OVERFLOW or 5), 5)
        kwargs["pool_recycle"] = int(runtime_settings.DB_POOL_RECYCLE_SECONDS or 300)
        kwargs["pool_timeout"] = 15
    else:
        kwargs["pool_size"] = int(runtime_settings.DB_POOL_SIZE or 10)
        kwargs["max_overflow"] = int(runtime_settings.DB_MAX_OVERFLOW or 20)
        kwargs["pool_recycle"] = int(runtime_settings.DB_POOL_RECYCLE_SECONDS or 1800)

    return args, kwargs


RESOLVED_DATABASE_URL = resolve_sqlalchemy_database_url(settings.DATABASE_URL)
connect_args, engine_kwargs = build_engine_config(RESOLVED_DATABASE_URL, settings)

engine = create_engine(
    RESOLVED_DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

if (
    not RESOLVED_DATABASE_URL.startswith("sqlite")
    and "-pooler." in RESOLVED_DATABASE_URL
    and int(settings.DB_QUERY_TIMEOUT_MS or 0) > 0
):
    _stmt_timeout_ms = int(settings.DB_QUERY_TIMEOUT_MS)

    @event.listens_for(engine, "connect")
    def _apply_neon_pooler_statement_timeout(dbapi_connection, _connection_record):
        cur = dbapi_connection.cursor()
        try:
            cur.execute(f"SET statement_timeout = {_stmt_timeout_ms}")
        finally:
            cur.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """Dependency for obtaining database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

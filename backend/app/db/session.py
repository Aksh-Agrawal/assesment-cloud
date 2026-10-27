"""SQLAlchemy engine and session construction."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def create_database_engine(database_url: str, *, pool_size: int = 5, max_overflow: int = 5) -> Engine:
    """Create an engine usable with SQLite now and PostgreSQL later."""
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    if database_url.startswith("sqlite"):
        options = {"check_same_thread": False}
    elif database_url.startswith("postgresql"):
        # Bound initial connection failure below the device client's read timeout.
        options = {"connect_timeout": 5}
    else:
        options = {}
    pool_options = {}
    if database_url.startswith("postgresql"):
        pool_options = {"pool_size": pool_size, "max_overflow": max_overflow,
                        "pool_timeout": 10, "pool_recycle": 1800}
    return create_engine(database_url, connect_args=options, pool_pre_ping=True,
                         hide_parameters=True, **pool_options)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)

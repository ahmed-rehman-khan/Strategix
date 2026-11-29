import os
from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

URL = os.getenv("DATABASE_URL", "sqlite://")
_options: dict[str, Any] = (
    {"connect_args": {"check_same_thread": False}, "poolclass": StaticPool}
    if URL.startswith("sqlite")
    else {"pool_pre_ping": True}
)
engine = create_engine(URL, **_options)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    """Create tables that do not exist yet. Alembic migrations replace this once the schema settles."""
    from app.infrastructure import models  # noqa: F401  (registers the tables)

    Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session

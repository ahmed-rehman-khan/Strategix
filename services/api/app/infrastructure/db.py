import os
from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

URL = os.getenv("DATABASE_URL", "sqlite://")
# One shared connection only for the in-memory test database (each new connection would be an empty database).
# A file database (local QA) gets a normal pool, so concurrent requests do not interleave on one connection.
_options: dict[str, Any]
if URL in ("sqlite://", "sqlite:///:memory:"):
    _options = {"connect_args": {"check_same_thread": False}, "poolclass": StaticPool}
elif URL.startswith("sqlite"):
    _options = {"connect_args": {"check_same_thread": False, "timeout": 15}}
else:
    _options = {"pool_pre_ping": True}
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

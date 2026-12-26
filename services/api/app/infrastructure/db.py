import os
from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, inspect, text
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
    add_missing_columns(engine)


def add_missing_columns(bind: Engine) -> list[str]:
    """create_all makes new tables but never changes existing ones. Add any new nullable column to an existing
    table, so a deploy that adds a column needs no manual step. Returns the columns added."""
    insp, added = inspect(bind), []
    with bind.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                if not col.nullable:
                    raise RuntimeError(f"New column {table.name}.{col.name} is NOT NULL; add it with a migration.")
                conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(bind.dialect)}"))
                added.append(f"{table.name}.{col.name}")
    return added


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session

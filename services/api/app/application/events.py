"""Records AI events for the admin health page. Recording must never break the request it describes."""
import logging
from typing import Any

from app.infrastructure.db import SessionLocal
from app.infrastructure.models import Event

log = logging.getLogger("strategix.events")


def record(kind: str, data: dict[str, Any]) -> None:
    try:
        with SessionLocal() as db:
            db.add(Event(kind=kind, data=data))
            db.commit()
    except Exception:  # a full disk or a locked table must not turn a coach answer into an error
        log.exception("could not record a %s event", kind)

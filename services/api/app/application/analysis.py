"""Post-game analyses are computed once and cached in the `analyses` table. This module is the only place that
creates them, so a background job and a user request racing on the same game cannot both insert a row."""
import logging
import os
import threading
from collections.abc import Iterable
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.analysis.review import review
from app.infrastructure.db import SessionLocal
from app.infrastructure.models import Analysis, Game

log = logging.getLogger(__name__)
_inflight: set[str] = set()  # games being analysed by a background job in this process
_lock = threading.Lock()


def ensure_analysis(db: Session, g: Game) -> dict[str, Any]:
    cached = db.get(Analysis, g.id)
    if cached:
        return cached.data
    data = {"game": g.game, "game_id": g.id, "result": g.result, **review(g.game, [(m.by, m.cell) for m in g.moves])}
    db.add(Analysis(game_id=g.id, data=data))
    try:
        db.commit()
    except IntegrityError:  # someone else stored it first: use theirs
        db.rollback()
        stored = db.get(Analysis, g.id)
        if stored is None:
            raise
        return stored.data
    return data


def analyse_on_save_enabled() -> bool:
    return os.getenv("ANALYSE_ON_SAVE", "1") != "0"


def analyse_later(game_ids: str | Iterable[str]) -> None:
    """Background job: analyse games (one by one) so the profile and analysis pages find them ready.
    A game already being analysed by another job is skipped, so repeated page loads do not repeat the work."""
    ids = [game_ids] if isinstance(game_ids, str) else list(game_ids)
    with _lock:
        mine = [i for i in ids if i not in _inflight]
        _inflight.update(mine)
    try:
        with SessionLocal() as db:
            for game_id in mine:
                try:
                    g = db.get(Game, game_id)
                    if g is not None:
                        ensure_analysis(db, g)
                except Exception:  # a failed background analysis is retried on demand; never crash the worker
                    db.rollback()
                    log.exception("background analysis failed for game %s", game_id)
    finally:
        with _lock:
            _inflight.difference_update(mine)


def in_flight(game_ids: Iterable[str]) -> int:
    with _lock:
        return sum(i in _inflight for i in game_ids)

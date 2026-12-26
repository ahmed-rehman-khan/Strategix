"""Post-game analyses are computed once and cached in the `analyses` table. This module is the only place that
creates them, so a background job and a user request racing on the same game cannot both insert a row."""
import logging
import multiprocessing
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.analysis.chess_review import review_chess, search_position
from app.domain.analysis.review import review
from app.infrastructure.db import SessionLocal
from app.infrastructure.models import Analysis, Game

log = logging.getLogger(__name__)
_pool: ProcessPoolExecutor | None = None


def _search_elsewhere(moves: list[int], time_ms: int) -> tuple[int, int, list[str]]:
    """Run one chess review search in the worker process. Python threads share one interpreter lock, so a review
    in a thread would slow every other request; a process does not. Set CHESS_REVIEW_PROCESS=0 to run in-process."""
    global _pool
    if os.getenv("CHESS_REVIEW_PROCESS", "1") == "0":
        return search_position(moves, time_ms)
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))  # not fork: the server has threads
    return _pool.submit(search_position, moves, time_ms).result()
_inflight: set[str] = set()  # games being analysed by a background job in this process
_lock = threading.Lock()
_progress: dict[str, tuple[int, int]] = {}  # chess reviews in progress: game id -> (positions done, total)


def ensure_analysis(db: Session, g: Game, progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    cached = db.get(Analysis, g.id)
    if cached:
        return cached.data
    moves = [(m.by, m.cell) for m in g.moves]
    body = review_chess(moves, progress, search=_search_elsewhere) if g.game == "chess" else review(g.game, moves)
    data = {"game": g.game, "game_id": g.id, "result": g.result, **body}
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
                        ensure_analysis(db, g, lambda done, total, i=game_id: _progress.__setitem__(i, (done, total)))
                except Exception:  # a failed background analysis is retried on demand; never crash the worker
                    db.rollback()
                    log.exception("background analysis failed for game %s", game_id)
    finally:
        with _lock:
            _inflight.difference_update(mine)
            for i in mine:
                _progress.pop(i, None)


def progress_of(game_id: str) -> tuple[int, int] | None:
    """(positions reviewed, total) while a background review of this game runs, else None."""
    with _lock:
        if game_id not in _inflight:
            return None
    return _progress.get(game_id, (0, 0))


def is_cached(db: Session, game_id: str) -> bool:
    return db.get(Analysis, game_id) is not None


def in_flight(game_ids: Iterable[str]) -> int:
    with _lock:
        return sum(i in _inflight for i in game_ids)

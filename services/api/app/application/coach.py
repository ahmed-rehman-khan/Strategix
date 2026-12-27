"""Wires the language-model coach to the provider chain, with a cache and a per-client rate limit."""
import logging
import threading
import time
from collections import OrderedDict, deque
from typing import Any

from sqlalchemy.orm import Session

from app.application.analysis import ensure_analysis
from app.application.events import record
from app.domain.coach.chess_llm_coach import explain_chess
from app.domain.coach.game_report import VERSION, ReportKind, write_report
from app.domain.coach.llm_coach import explain
from app.domain.coach.tools import GameKind
from app.infrastructure import llm
from app.infrastructure.models import Analysis, Game

CACHE_SIZE = 512
log = logging.getLogger("strategix.coach")
PER_MINUTE = 6  # AI explanations per client per minute

_cache: OrderedDict[tuple[str, tuple[int, ...], bool], dict[str, Any]] = OrderedDict()  # (game, moves, human first)
_recent: dict[str, deque[float]] = {}
_lock = threading.Lock()


def _allow(client: str) -> bool:
    now = time.monotonic()
    with _lock:
        q = _recent.setdefault(client, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= PER_MINUTE:
            return False
        q.append(now)
        if len(_recent) > 5000:  # forget idle clients
            for key in [k for k, v in _recent.items() if not v]:
                del _recent[key]
        return True


def _chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
    return llm.chat(messages, tools)


def coach_explanation(kind: GameKind, moves: list[int], human_first: bool, client: str) -> dict[str, Any]:
    key = (kind, tuple(moves), human_first)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return {**_cache[key], "cached": True}
    if not llm.configured():
        result = explain(kind, moves, human_first, _unavailable("No language model is configured on this server."))
    elif not _allow(client):
        result = explain(kind, moves, human_first, _unavailable("You asked for several explanations in a minute; wait a moment."))
    else:
        result = explain(kind, moves, human_first, _chat)
    if result["source"] == "template":
        log.warning("coach fallback: %s %s", result["note"], "; ".join(result["problems"]))
    record("coach", {"game": kind, "source": result["source"], "provider": result["provider"], "ms": result["ms"],
                     "problems": result["problems"], "note": result["note"]})
    if result["source"] == "llm":
        with _lock:
            _cache[key] = result
            if len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    return {**result, "cached": False}


def chess_coach_explanation(moves: list[int], client: str) -> dict[str, Any]:
    """The language-model coach for a chess position, with the same cache, rate limit and fallback as the others."""
    key = ("chess", tuple(moves), True)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return {**_cache[key], "cached": True}
    if not llm.configured():
        result = explain_chess(moves, _unavailable("No language model is configured on this server."))
    elif not _allow(client):
        result = explain_chess(moves, _unavailable("You asked for several explanations in a minute; wait a moment."))
    else:
        result = explain_chess(moves, _chat)
    if result["source"] == "template":
        log.warning("coach fallback: %s %s", result["note"], "; ".join(result["problems"]))
    record("coach", {"game": "chess", "source": result["source"], "provider": result["provider"], "ms": result["ms"],
                     "problems": result["problems"], "note": result["note"]})
    if result["source"] == "llm":
        with _lock:
            _cache[key] = result
            if len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    return {**result, "cached": False}


def game_report(db: Session, g: Game, client: str) -> dict[str, Any]:
    """The written report for one finished game. A model-written report is stored with the game's analysis, so each
    game costs at most one successful model call; the template report is never stored, so a later request can retry."""
    analysis = ensure_analysis(db, g)
    stored = current_report(analysis)
    if stored:
        return {**stored, "cached": True}
    kind: ReportKind = g.game if g.game in ("tictactoe", "connect4", "chess") else "connect4"  # type: ignore[assignment]
    if not llm.configured():
        chat = _unavailable("No language model is configured on this server.")
    elif not _allow(client):
        chat = _unavailable("You asked for several AI texts in a minute; wait a moment.")
    else:
        chat = _chat
    result = write_report(kind, analysis, g.label, chat)
    record("report", {"game": kind, "source": result["source"], "provider": result["provider"], "ms": result["ms"],
                      "attempts": result["attempts"], "rejected": result["rejected"], "note": result["note"]})
    if result["source"] == "template":
        log.warning("report fallback: %s %s", result["note"], "; ".join(result["problems"]))
    else:
        row = db.get(Analysis, g.id)
        if row is not None:
            row.data = {**row.data, "report": result}  # a new dict, so SQLAlchemy sees the JSON change
            db.commit()
    return {**result, "cached": False}


def current_report(analysis: dict[str, Any]) -> dict[str, Any] | None:
    """The stored report, unless it was written under older facts or checks."""
    report = analysis.get("report")
    return report if report and report.get("version") == VERSION else None


def _unavailable(reason: str) -> Any:
    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        raise llm.LLMUnavailable(reason)
    return chat

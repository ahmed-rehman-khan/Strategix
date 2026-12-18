"""Wires the language-model coach to the provider chain, with a cache and a per-client rate limit."""
import logging
import threading
import time
from collections import OrderedDict, deque
from typing import Any

from app.domain.coach.llm_coach import explain
from app.domain.coach.tools import GameKind
from app.infrastructure import llm

CACHE_SIZE = 512
log = logging.getLogger("strategix.coach")
PER_MINUTE = 6  # AI explanations per client per minute

_cache: OrderedDict[tuple[str, tuple[int, ...], bool], dict[str, Any]] = OrderedDict()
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
    if result["source"] == "llm":
        with _lock:
            _cache[key] = result
            if len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    return {**result, "cached": False}


def _unavailable(reason: str) -> Any:
    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        raise llm.LLMUnavailable(reason)
    return chat

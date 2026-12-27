"""System health for the admin page: is every part of Strategix up, and is it answering correctly?

Each check returns a status ("ok", "warn" or "down"), a one-line summary and its details. The checks are cheap and run
on request: the engines and coaches each answer a fixed position and must return a legal move, the database answers a
query, and the language models are judged from the calls the site has really made, so a health check never spends
the free quota. Only the explicit "test now" action makes a model call.
"""
import json
import platform
import random
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import __version__
from app.domain.agents.chess_rookie import Rookie
from app.domain.agents.chess_search import ChessAgent
from app.domain.arena.agents import roster
from app.domain.coach.chess_coach import advise_chess
from app.domain.coach.rule_coach import advise
from app.domain.coach.tools import Position
from app.domain.games.chess import Position as ChessPosition
from app.infrastructure import llm
from app.infrastructure.models import Analysis, Event, Experiment, Game, Player
from app.training.history import FILES, LABELS, MODELS, load, summarise

Status = Literal["ok", "warn", "down"]
STARTED = time.time()
RANK = {"ok": 0, "warn": 1, "down": 2}
SLOW_MS = 1500  # an engine slower than this on the test position is flagged
TEST_POSITIONS: dict[str, list[int]] = {"tictactoe": [4, 0, 8], "connect4": [3, 3, 2, 4]}
CHESS_TEST = [12 * 64 + 28, 52 * 64 + 36, 6 * 64 + 21]  # 1.e4 e5 2.Nf3


def check(name: str, status: Status, summary: str, **details: Any) -> dict[str, Any]:
    return {"name": name, "status": status, "summary": summary, **details}


def _api() -> dict[str, Any]:
    up = int(time.time() - STARTED)
    return check("API", "ok", f"Version {__version__}, up {up // 3600}h {up % 3600 // 60}m", version=__version__,
                 uptime_s=up, python=platform.python_version())


def _database(db: Session) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        counts = {name: db.scalar(select(func.count()).select_from(model)) or 0
                  for name, model in (("players", Player), ("games", Game), ("analyses", Analysis), ("events", Event), ("experiments", Experiment))}
    except Exception as exc:  # the page must still load and say what is wrong
        return check("Database", "down", f"Not answering: {type(exc).__name__}")
    ms = round((time.perf_counter() - t0) * 1000, 1)
    return check("Database", "ok" if ms < 500 else "warn", f"Answered in {ms} ms · {counts['games']:,} games stored", ms=ms, counts=counts)


def _language_models() -> dict[str, Any]:
    h = llm.health()
    rows = []
    for p in h["providers"]:
        state: str
        if not p["configured"]:
            state, why = "off", "no key set (optional fallback)"
        elif p["resting_s"]:
            state, why = "warn", f"resting {p['resting_s']} s after a rate limit"
        elif p.get("error_at") and p.get("error_at", "") > p.get("ok_at", ""):
            state, why = "warn", f"last call failed ({p['error']})"
        elif p.get("ok_at"):
            state, why = "ok", f"last answer {p['ok_at']} in {p['ok_ms']} ms"
        else:
            state, why = "ok", "configured; no calls since the server started"
        rows.append({**p, "status": state, "why": why})
    configured = [r for r in rows if r["configured"]]
    if not configured:
        return check("Language models", "warn", "No provider configured: AI text falls back to templates", providers=rows, **_budget(h))
    worst: Status = "ok" if any(r["status"] == "ok" for r in configured) else "warn"
    if h["used_today"] >= h["daily_limit"]:
        worst = "warn"
    up = sum(r["status"] == "ok" for r in configured)
    return check("Language models", worst, f"{up} of {len(configured)} configured providers answering · {h['used_today']} of {h['daily_limit']} calls today",
                 providers=rows, **_budget(h))


def _budget(h: dict[str, Any]) -> dict[str, Any]:
    return {"used_today": h["used_today"], "daily_limit": h["daily_limit"]}


def _engines() -> dict[str, Any]:
    rows = []
    for game, moves in TEST_POSITIONS.items():
        pos = Position.build(game, moves)  # type: ignore[arg-type]
        for spec in roster(game):
            if spec.slow:
                continue
            t0 = time.perf_counter()
            try:
                move = spec.build(random.Random(0)).choose_move(pos.game, pos.state)
                ms = round((time.perf_counter() - t0) * 1000, 1)
                legal = move in pos.legal()
                state: Status = "down" if not legal else "warn" if ms > SLOW_MS else "ok"
                rows.append({"game": game, "agent": spec.label, "status": state, "move": move, "legal": legal, "ms": ms})
            except Exception as exc:
                rows.append({"game": game, "agent": spec.label, "status": "down", "error": type(exc).__name__})
    chess = ChessPosition.from_moves(CHESS_TEST)
    for label, pick in (("Chess engine (depth 2)", lambda p: ChessAgent(depth=2).best(p)),
                        ("Rookie (sample piece values)", lambda p: Rookie([1, 3, 3, 5, 9]).choose(p).move)):
        t0 = time.perf_counter()
        try:
            move = pick(chess.copy())
            ms = round((time.perf_counter() - t0) * 1000, 1)
            legal = move in chess.legal_moves()
            rows.append({"game": "chess", "agent": label, "status": "down" if not legal else "warn" if ms > SLOW_MS else "ok", "move": move, "legal": legal, "ms": ms})
        except Exception as exc:
            rows.append({"game": "chess", "agent": label, "status": "down", "error": type(exc).__name__})
    worst = max((r["status"] for r in rows), key=RANK.__getitem__)
    good = sum(r["status"] == "ok" for r in rows)
    return check("Engines", worst, f"{good} of {len(rows)} answered the test position with a legal move", agents=rows)


def _coaches(db: Session) -> dict[str, Any]:
    rows = []
    for game, moves in TEST_POSITIONS.items():
        t0 = time.perf_counter()
        try:
            hint = advise(game, moves, len(moves) % 2 == 0)["hint"]  # type: ignore[arg-type]  # the player is to move
            legal = hint in Position.build(game, moves).legal()  # type: ignore[arg-type]
            rows.append({"game": game, "status": "ok" if legal else "down", "hint": hint, "legal": legal, "ms": round((time.perf_counter() - t0) * 1000, 1)})
        except Exception as exc:
            rows.append({"game": game, "status": "down", "error": type(exc).__name__})
    t0 = time.perf_counter()
    try:
        hint = advise_chess(CHESS_TEST)["hint"]
        legal = hint in ChessPosition.from_moves(CHESS_TEST).legal_moves()
        rows.append({"game": "chess", "status": "ok" if legal else "down", "hint": hint, "legal": legal, "ms": round((time.perf_counter() - t0) * 1000, 1)})
    except Exception as exc:
        rows.append({"game": "chess", "status": "down", "error": type(exc).__name__})
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    events = list(db.scalars(select(Event).where(Event.kind.in_(("coach", "report")), Event.at >= since.replace(tzinfo=None))))
    recent = {kind: _outcomes([e.data for e in events if e.kind == kind]) for kind in ("coach", "report")}
    worst = max((r["status"] for r in rows), key=RANK.__getitem__)
    summary = "Rule coach answers all three games" if worst == "ok" else "The rule coach failed a test position"
    return check("Coaches", worst, summary, rule_coach=rows, last_24h=recent)


def _outcomes(items: list[dict[str, Any]]) -> dict[str, Any]:
    reasons: Counter[str] = Counter()
    for d in items:
        for p in d.get("problems") or [p for draft in d.get("rejected") or [] for p in draft]:
            reasons[p.split(" (")[0].split(":")[0]] += 1
        if d.get("source") == "template" and not d.get("problems") and not d.get("rejected") and d.get("note"):
            reasons[d["note"].split(":")[0]] += 1
    return {
        "total": len(items),
        "llm": sum(d.get("source") == "llm" for d in items),
        "rewritten": sum(d.get("attempts", 1) > 1 and d.get("source") == "llm" for d in items),
        "template": sum(d.get("source") == "template" for d in items),
        "avg_ms": round(sum(d.get("ms", 0) for d in items) / len(items)) if items else 0,
        "reasons": reasons.most_common(5),
    }


def _models() -> dict[str, Any]:
    rows, log = [], load()
    for model, name in FILES.items():
        path = MODELS / name
        try:
            info = summarise(model, json.loads(path.read_text(encoding="utf-8")))
            runs = [e for e in log if e["model"] == model]
            trained = info.get("trained_at") or (runs[-1]["trained_at"] if runs else None)  # older files do not store it
            rows.append({"model": model, "label": LABELS[model], "status": "ok", "trained_at": trained,
                         "kb": path.stat().st_size // 1024, "runs_recorded": len(runs)})
        except Exception as exc:
            rows.append({"model": model, "label": LABELS[model], "status": "down", "error": type(exc).__name__})
    worst = max((r["status"] for r in rows), key=RANK.__getitem__)
    return check("ML models", worst, f"{sum(r['status'] == 'ok' for r in rows)} of {len(rows)} loaded · {len(log)} training runs recorded", models=rows)


def system_health(db: Session) -> dict[str, Any]:
    t0 = time.perf_counter()
    checks = [_api(), _database(db), _language_models(), _engines(), _coaches(db), _models()]
    overall = max((c["status"] for c in checks), key=RANK.__getitem__)
    return {"status": overall, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ms": round((time.perf_counter() - t0) * 1000), "checks": checks}


def test_language_model() -> dict[str, Any]:
    """One real model call, on request: the only part of the health page that spends quota."""
    t0 = time.perf_counter()
    try:
        reply = llm.chat([{"role": "user", "content": "Reply with the single word OK."}], None, max_tokens=200)
    except llm.LLMUnavailable as exc:
        return {"ok": False, "error": str(exc), "ms": round((time.perf_counter() - t0) * 1000)}
    return {"ok": True, "provider": reply["provider"], "model": reply["model"], "reply": (reply.get("content") or "")[:60],
            "ms": round((time.perf_counter() - t0) * 1000)}

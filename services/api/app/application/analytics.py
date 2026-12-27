"""Admin analytics: who plays, what they play, how the engines fare at each level, how the AI features are used, and
how the models changed across training runs. Read-only summaries of the database and the training log."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models import Event, Game, Match, Player, RookieModel
from app.training.history import LABELS, load

DAYS = 14
GAMES = ("tictactoe", "connect4", "chess")
# The one number that best describes each model's quality, and which way is better.
HEADLINE = {
    "tictactoe-qlearning": ("win_vs_random", "Wins against a random player", True),
    "connect4-eval": ("test_sign_accuracy", "Test positions judged correctly", True),
    "connect4-ml": ("best_test_accuracy", "Best classifier's test accuracy", True),
    "chess-eval": ("learned_test_mse", "Test error, learned weights (lower is better)", False),
}


def _day(d: datetime) -> str:
    return d.date().isoformat()


def _days(now: datetime) -> list[str]:
    return [(now - timedelta(days=DAYS - 1 - i)).date().isoformat() for i in range(DAYS)]


def analytics(db: Session) -> dict[str, Any]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    since = now - timedelta(days=DAYS)
    days = _days(now)

    players = list(db.execute(select(Player.email, Player.created_at)))
    new: dict[str, Counter[str]] = defaultdict(Counter)
    for email, at in players:
        if at >= since:
            new[_day(at)]["accounts" if email else "guests"] += 1

    games = list(db.execute(select(Game.game, Game.agent, Game.label, Game.result, Game.created_at)))
    per_day: dict[str, Counter[str]] = defaultdict(Counter)
    levels: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for game, agent, label, result, at in games:
        if at >= since:
            per_day[_day(at)][game] += 1
        if agent != "online":
            levels[(game, label)][result] += 1

    matches = list(db.execute(select(Match.game, Match.status, Match.reason, Match.rated)))
    over = [m for m in matches if m.status == "over"]

    events = list(db.execute(select(Event.kind, Event.at, Event.data).where(Event.at >= since)))
    ai_day: dict[str, Counter[str]] = defaultdict(Counter)
    sources: dict[str, Counter[str]] = defaultdict(Counter)
    for kind, at, data in events:
        ai_day[_day(at)][kind] += 1
        if kind in ("coach", "report"):
            sources[kind][data.get("source") or "unknown"] += 1
            if data.get("source") == "llm" and data.get("attempts", 1) > 1:
                sources[kind]["rewritten"] += 1

    log = load()
    training = []
    for model, label in LABELS.items():
        runs = [e for e in log if e["model"] == model]
        head = HEADLINE.get(model)
        training.append({
            "model": model, "label": label, "runs": len(runs),
            "metric": head[1] if head else None, "higher_is_better": head[2] if head else None,
            "points": [{"at": e["recorded_at"], "value": e.get(head[0])} for e in runs if head and e.get(head[0]) is not None],
            "last": runs[-1]["recorded_at"] if runs else None,
        })
    qlearn = next((e for e in reversed(log) if e["model"] == "tictactoe-qlearning" and e.get("versions")), None)

    return {
        "days": days,
        "players": {"accounts": sum(1 for e, _ in players if e), "guests": sum(1 for e, _ in players if not e),
                    "new": [{"day": d, "accounts": new[d]["accounts"], "guests": new[d]["guests"]} for d in days]},
        "games": {"total": len(games), "by_game": dict(Counter(g for g, *_ in games)),
                  "per_day": [{"day": d, **{g: per_day[d][g] for g in GAMES}} for d in days]},
        "levels": sorted(({"game": g, "label": lb, "games": sum(c.values()), "human": c["win"], "draw": c["draw"], "ai": c["loss"]}
                          for (g, lb), c in levels.items()), key=lambda r: (GAMES.index(r["game"]) if r["game"] in GAMES else 9, -r["games"])),
        "online": {"finished": len(over), "rated": sum(1 for m in over if m.rated), "by_game": dict(Counter(m.game for m in over)),
                   "by_reason": dict(Counter(m.reason for m in over)), "waiting_or_playing": sum(1 for m in matches if m.status in ("waiting", "playing"))},
        "ai": {"per_day": [{"day": d, "coach": ai_day[d]["coach"], "report": ai_day[d]["report"], "rookie": ai_day[d]["rookie"]} for d in days],
               "coach": dict(sources["coach"]), "report": dict(sources["report"]),
               "rookies_trained": db.query(RookieModel).count()},
        "training": training,
        "qlearning_versions": qlearn["versions"] if qlearn else [],
    }

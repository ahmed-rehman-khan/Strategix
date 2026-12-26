"""Post-game review for chess: how good was every move, judged by the engine.

Each position of the game is searched once (to a time limit, so a review takes a predictable time). Its score S[n]
is from the side to move's point of view, so the move played at ply n is worth -S[n+1] to the player who made it,
and the best available was worth S[n]. Both are turned into winning chances with the logistic curve that Lichess
uses for the same purpose, and the drop in winning chance labels the move:
    best <= 2%, good <= 5%, inaccuracy <= 10%, mistake <= 20%, blunder above that
plus "book" for moves still in the opening book and "forced" when there was only one legal move.
Accuracy per side is the mean of 100 * exp(-4 * loss) over the scored moves, the same formula as the other games.
"""
import math
from collections.abc import Callable
from typing import Any

from app.domain.agents.chess_book import BOOK
from app.domain.agents.chess_explain import describe
from app.domain.agents.chess_search import MATE, ChessAgent
from app.domain.games.chess import Position, uci

LABELS = ("book", "best", "good", "inaccuracy", "mistake", "blunder", "forced")
TIME_MS = 350
MAX_DEPTH = 6
MATE_BOUND = MATE - 1000


def win_chance(cp: float) -> float:
    """Chance the side to move wins from a score in centipawns (Lichess's curve: +100 is about 59%)."""
    if cp >= MATE_BOUND:
        return 1.0
    if cp <= -MATE_BOUND:
        return 0.0
    return 1 / (1 + math.exp(-0.00368208 * cp))


def classify(loss: float) -> str:
    if loss <= 0.02:
        return "best"
    if loss <= 0.05:
        return "good"
    if loss <= 0.10:
        return "inaccuracy"
    return "mistake" if loss <= 0.20 else "blunder"


def _terminal_score(p: Position) -> int | None:
    out = p.outcome()
    if out is None:
        return None
    return 0 if out[1] is None else -MATE  # the side to move has been mated


def search_position(moves: list[int], time_ms: int = TIME_MS) -> tuple[int, int, list[str]]:
    """Search the position after `moves`: (score for the side to move, best move or 0 if the game is over, the
    expected line in notation). A plain function of plain values, so it can run in another process."""
    p = Position.from_moves(moves)
    end = _terminal_score(p)
    if end is not None:
        return end, 0, []
    agent = ChessAgent(depth=MAX_DEPTH, time_ms=time_ms)
    best = agent.best(p)
    return int(agent.value), best, _san_line(p, agent.pv)


Search = Callable[[list[int], int], tuple[int, int, list[str]]]


def review_chess(moves: list[tuple[str, int]], progress: Callable[[int, int], None] | None = None,
                 time_ms: int = TIME_MS, search: Search = search_position) -> dict[str, Any]:
    """`moves` is a list of (who moved: "human" or "ai", move), in order. `search` scores one position (the
    application runs it in a worker process so reviews do not slow the server's other requests)."""
    cells = [m for _, m in moves]
    scores: list[int] = []
    bests: list[int] = []
    lines: list[list[str]] = []
    n = len(moves)
    for ply in range(n + 1):
        if progress:
            progress(ply, n + 1)
        score, best, line = search(cells[:ply], time_ms)
        scores.append(score)
        bests.append(best)
        lines.append(line)

    p = Position.start()
    out: list[dict[str, Any]] = []
    in_book = True
    for ply, (by, move) in enumerate(moves):
        legal = p.legal_moves()
        history = tuple(uci(e[0]) for e in p._undo)
        in_book = in_book and any(uci(move) == m for m, _ in BOOK.get(history, []))
        best_value, played_value = scores[ply], -scores[ply + 1]
        if move == bests[ply]:
            played_value = max(played_value, best_value)  # the same move: differences are only search noise
        p_best, p_played = win_chance(best_value), win_chance(played_value)
        loss = max(0.0, p_best - p_played)
        label = "forced" if len(legal) == 1 else "book" if in_book else classify(loss)
        human = by == "human"
        white = ply % 2 == 0
        out.append({
            "ply": ply, "by": by, "cell": move, "san": p.san(move, legal), "best": bests[ply], "best_san": p.san(bests[ply], legal) if bests[ply] in legal else None,
            "label": label, "loss": round(loss, 3),
            # chances for the human, before (with best play) and after the move played, as the other games report
            "p_before": round(p_best if human else 1 - p_best, 3), "p_after": round(p_played if human else 1 - p_played, 3),
            # the engine's score after this move, from white's point of view, for the evaluation graph
            "eval_white": _white(scores[ply + 1], not white),
            "best_line": lines[ply][:5] if move != bests[ply] else [],
            "facts": describe(p, move, "your" if human else "its", "the engine's" if human else "your")
            if label in ("inaccuracy", "mistake", "blunder") or (label == "best" and human) else [],
        })
        p.make(move)
    costly = sorted((m for m in out if m["label"] in ("inaccuracy", "mistake", "blunder")), key=lambda m: -m["loss"])
    return {
        "depth": MAX_DEPTH, "time_ms": time_ms, "moves": out,
        "summary": {"human": _side([m for m in out if m["by"] == "human"]), "ai": _side([m for m in out if m["by"] == "ai"])},
        "critical": [m["ply"] for m in costly[:3]],
        "start_eval_white": _white(scores[0], True),
    }


def _white(score: int, white_to_move: bool) -> float:
    """A side-to-move score as pawns for white, capped at +-10 (mates show as +-10)."""
    v = score if white_to_move else -score
    if abs(v) >= MATE_BOUND:
        return 10.0 if v > 0 else -10.0
    return round(max(-10.0, min(10.0, v / 100)), 2)


def _side(moves: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [m for m in moves if m["label"] not in ("forced", "book")]
    accuracy = sum(100 * math.exp(-4 * m["loss"]) for m in scored) / len(scored) if scored else 100.0
    return {"accuracy": round(accuracy, 1), "counts": {label: sum(m["label"] == label for m in moves) for label in LABELS}}


def _san_line(p: Position, line: list[int]) -> list[str]:
    out = []
    for m in line:
        legal = p.legal_moves()
        if m not in legal:
            break
        out.append(p.san(m, legal))
        p.make(m)
    for _ in out:
        p.unmake()
    return out

"""Rookie: a chess agent that starts knowing only the rules and learns what the pieces are worth from data.

Its judgement of a position is a logistic model over the material balance (white minus black, for pawns, knights,
bishops, rooks and queens):
    P(white wins) = sigmoid(w . x)
Untrained, every weight is 0, so every position looks like an even game (50%) and every move looks the same: it
plays at random and has no reason to take a free piece. Training fits w to positions labelled with how their game
ended (logistic regression by gradient descent), so it learns which pieces matter and by how much.

It chooses a move by looking two moves ahead (its move, then the opponent's best reply) and picking the move whose
worst case gives it the highest predicted chance of winning. The rules themselves are not learned: checkmate is a
win, stalemate a draw. Equal moves are broken at random.
"""
import math
import random
import time
from dataclasses import dataclass, field

import numpy as np

from app.domain.games.chess import BISHOP, KNIGHT, PAWN, QUEEN, ROOK, WHITE, Position

PIECES = ["pawn", "knight", "bishop", "rook", "queen"]
_KIND = {PAWN: 0, KNIGHT: 1, BISHOP: 2, ROOK: 3, QUEEN: 4}
_FEN = {"p": 0, "n": 1, "b": 2, "r": 3, "q": 4}
MATE = 1e6  # a logit no material balance reaches
MAX_ROWS = 50_000
STEPS, LR = 400, 0.05


def material(p: Position) -> list[int]:
    """White minus black count of each piece kind."""
    x = [0] * 5
    for v in p.b:
        if v and v != 99 and abs(v) in _KIND:
            x[_KIND[abs(v)]] += 1 if v > 0 else -1
    return x


def fen_material(fen: str) -> list[int]:
    """The same counts read straight from a FEN's piece field (fast: no position is built)."""
    x = [0] * 5
    for ch in fen.split(" ", 1)[0]:
        k = _FEN.get(ch.lower())
        if k is not None:
            x[k] += 1 if ch.isupper() else -1
    return x


def sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-max(-60.0, min(60.0, z))))


@dataclass
class Choice:
    move: int
    scores: dict[int, float]  # root move -> predicted chance of winning for the side to move, after the best reply
    replies: dict[int, int | None]  # root move -> the reply it expects (the one worst for it); None if the game ends
    random_pick: bool  # several moves tied for best
    ms: float
    nodes: int = 0  # positions it looked at (its moves and every reply)


@dataclass
class Rookie:
    weights: list[float] = field(default_factory=lambda: [0.0] * 5)

    def logit(self, p: Position) -> float:
        """Log-odds that white wins, by the learned weights."""
        return sum(w * x for w, x in zip(self.weights, material(p)))

    def choose(self, p: Position, rng: random.Random | None = None) -> Choice:
        rng = rng or random.Random()
        t0 = time.perf_counter()
        sign = 1 if p.turn == WHITE else -1
        scores: dict[int, float] = {}
        expected: dict[int, int | None] = {}
        nodes = 0
        for m in p.legal_moves():
            p.make(m)
            replies = p.legal_moves()
            nodes += 1 + len(replies)
            feared: int | None = None
            if not replies:
                worst = MATE if p.in_check() else 0.0  # checkmate wins; stalemate is an even game
            else:
                worst = math.inf
                for r in replies:
                    p.make(r)
                    v = sign * self.logit(p)
                    if p.in_check() and not p.legal_moves():
                        v = -MATE  # the reply mates
                    p.unmake()
                    if v < worst:
                        worst, feared = v, r
            p.unmake()
            scores[m] = worst
            expected[m] = feared
        best = max(scores.values())
        top = [m for m, v in scores.items() if v >= best - 1e-9]
        return Choice(rng.choice(top), {m: sigmoid(v) for m, v in scores.items()}, expected, len(top) > 1, (time.perf_counter() - t0) * 1000, nodes)


class DataError(ValueError):
    pass


def parse(text: str) -> tuple[np.ndarray, np.ndarray, int]:
    """Rows of `FEN,result` (result 1-0, 0-1, 1/2-1/2, or 1, 0, 0.5 for white). A header line and blank lines are
    allowed. Returns (material rows, results, lines skipped)."""
    xs: list[list[int]] = []
    ys: list[float] = []
    bad = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.lower().startswith("fen"):
            continue
        fen, _, res = line.rpartition(",")
        y = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5, "1": 1.0, "0": 0.0, "0.5": 0.5}.get(res.strip())
        if y is None or fen.count("/") != 7:
            bad += 1
            continue
        xs.append(fen_material(fen))
        ys.append(y)
        if len(xs) > MAX_ROWS:
            raise DataError(f"The file has more than {MAX_ROWS:,} positions.")
    if len(xs) < 20:
        raise DataError("The file needs at least 20 positions, one per line as FEN,result.")
    if bad > len(xs) // 10:
        raise DataError(f"{bad} lines could not be read. Each line should be FEN,result (for example ...,1-0).")
    return np.array(xs, dtype=float), np.array(ys), bad


def _loss(w: np.ndarray, X: np.ndarray, y: np.ndarray) -> float:
    p = 1 / (1 + np.exp(-np.clip(X @ w, -60, 60)))
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def train(X: np.ndarray, y: np.ndarray) -> dict:
    """Logistic regression from zero weights by gradient descent (Adam). The first 80% of rows train, the last 20%
    test (rows are in game order, so this mostly keeps a game's positions on one side)."""
    t0 = time.perf_counter()
    cut = max(1, int(len(y) * 0.8))
    Xtr, ytr, Xte, yte = X[:cut], y[:cut], X[cut:], y[cut:]
    w = np.zeros(X.shape[1])
    m = np.zeros_like(w)
    v = np.zeros_like(w)
    curve = [{"step": 0, "train": _loss(w, Xtr, ytr), "test": _loss(w, Xte, yte) if len(yte) else None, "weights": [0.0] * X.shape[1]}]
    for t in range(1, STEPS + 1):
        p = 1 / (1 + np.exp(-np.clip(Xtr @ w, -60, 60)))
        g = Xtr.T @ (p - ytr) / len(ytr)
        m = 0.9 * m + 0.1 * g
        v = 0.999 * v + 0.001 * g * g
        w -= LR * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)
        if t % 20 == 0:
            curve.append({"step": t, "train": _loss(w, Xtr, ytr), "test": _loss(w, Xte, yte) if len(yte) else None,
                          "weights": [round(float(x), 4) for x in w]})
    decisive = yte != 0.5
    pred = Xte[decisive] @ w
    actual = yte[decisive]
    called = pred != 0
    accuracy = float(np.mean((pred[called] > 0) == (actual[called] == 1))) if called.any() else None
    white_share = float(np.mean(actual == 1)) if len(actual) else 0.5
    return {
        "weights": [float(x) for x in w],
        "positions": int(len(y)), "train_positions": int(cut), "test_positions": int(len(yte)),
        "loss_before": curve[0]["test"] if len(yte) else curve[0]["train"], "loss_after": curve[-1]["test"] if len(yte) else curve[-1]["train"],
        "accuracy": accuracy, "decided": int(called.sum()),
        "baseline": max(white_share, 1 - white_share) if len(actual) else None,  # always guessing the commoner winner
        "confusion": {  # held-back decisive positions: what it predicted against who won
            "white_white": int(np.sum((pred > 0) & (actual == 1))), "white_black": int(np.sum((pred > 0) & (actual == 0))),
            "black_white": int(np.sum((pred < 0) & (actual == 1))), "black_black": int(np.sum((pred < 0) & (actual == 0))),
            "even": int(np.sum(pred == 0)),
        },
        "calibration": calibration(Xte @ w, yte),
        "evidence": evidence(X, y),
        "curve": curve, "ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def calibration(logits: np.ndarray, y: np.ndarray, bins: int = 10) -> list[dict]:
    """Held-back positions grouped by the chance it gave White: what it predicted on average, and how White really
    scored (a win 1, a draw 1/2). A well-calibrated model sits on the diagonal."""
    p = 1 / (1 + np.exp(-np.clip(logits, -60, 60)))
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = (p >= lo) & ((p < hi) if b < bins - 1 else (p <= hi))
        if sel.sum():
            out.append({"from": lo, "to": hi, "predicted": float(p[sel].mean()), "actual": float(y[sel].mean()), "n": int(sel.sum())})
    return out


def evidence(X: np.ndarray, y: np.ndarray) -> list[dict]:
    """For each piece: how White scored when it had more of that piece than Black, fewer, or the same. This is the
    pattern the weights are fitted to."""
    out = []
    for k, name in enumerate(PIECES):
        row: dict = {"piece": name}
        for key, sel in (("up", X[:, k] > 0), ("level", X[:, k] == 0), ("down", X[:, k] < 0)):
            row[key] = {"n": int(sel.sum()), "score": float(y[sel].mean()) if sel.any() else None}
        out.append(row)
    return out


def piece_values(weights: list[float]) -> list[float] | None:
    """The learned weights in pawns (pawn = 1), when the pawn weight is clearly positive."""
    return [w / weights[0] for w in weights] if weights[0] > 1e-3 else None


# How much winning chance (for the side that moved, in Rookie's eyes) a move gave away, and what that is called.
VERDICTS = ((0.0, "pick"), (0.02, "fine"), (0.08, "inaccuracy"), (0.2, "mistake"), (1.01, "blunder"))
MAX_REVIEW = 200


def review(moves: list[int], weights: list[float]) -> list[dict]:
    """Replay a game and, before every move, run Rookie's own search with these weights: what it saw (material and its
    chance for White), the moves it compared with the reply it feared after each, and its verdict on the move that was
    played. Raises ValueError on an illegal move."""
    rookie = Rookie(list(weights))
    p = Position.start()
    out = []
    for ply, mv in enumerate(moves[:MAX_REVIEW]):
        legal = p.legal_moves()
        if mv not in legal:
            raise ValueError(f"move {ply + 1} is not legal")
        board, x, z = p.board64(), material(p), rookie.logit(p)
        c = rookie.choose(p, random.Random(ply))
        best = max(c.scores.values())
        tops = [m for m, v in c.scores.items() if v >= best - 1e-9]
        lost = max(0.0, best - c.scores[mv])
        verdict = "pick" if mv in tops else next(name for limit, name in VERDICTS if lost < limit)

        def option(m: int) -> dict:
            reply = c.replies.get(m)
            reply_san = None
            if reply is not None:
                p.make(m)
                reply_san = p.san(reply, p.legal_moves())
                p.unmake()
            return {"san": p.san(m, legal), "chance": round(c.scores[m], 4), "reply": reply_san, "played": m == mv, "best": m in tops}

        ranked = sorted(c.scores, key=lambda m: (-c.scores[m], m != mv))
        shown = ranked[:6] + ([mv] if mv not in ranked[:6] else [])
        out.append({
            "ply": ply, "side": "white" if p.turn == WHITE else "black", "san": p.san(mv, legal), "move": mv,
            "board": board, "material": x, "logit": round(z, 4), "white_chance": round(sigmoid(z), 4),
            "played_chance": round(c.scores[mv], 4), "best_chance": round(best, 4), "lost": round(lost, 4),
            "verdict": verdict, "tied": len(tops), "considered": len(c.scores), "nodes": c.nodes, "ms": round(c.ms, 1),
            "best": [p.san(m, legal) for m in tops[:4]], "options": [option(m) for m in shown],
            "preferred": None if mv in tops else sorted(tops)[0],  # a move it liked better, to draw on the board
        })
        p.make(mv)
    final_z = rookie.logit(p)
    out.append({"ply": len(out), "final": True, "board": p.board64(), "material": material(p), "logit": round(final_z, 4),
                "white_chance": round(sigmoid(final_z), 4)})
    return out

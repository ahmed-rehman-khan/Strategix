"""Ratings from match results: a Bradley-Terry fit expressed on the Elo scale."""
import math
from typing import Any

import numpy as np


def elo_gap(share: float) -> float:
    """Elo difference implied by a score share (win = 1, draw = 0.5)."""
    share = min(max(share, 0.01), 0.99)
    return 400 * math.log10(share / (1 - share))


def wilson(points: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a score share."""
    if n == 0:
        return 0.0, 1.0
    p = points / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def _fit(points: np.ndarray) -> np.ndarray:
    """Bradley-Terry strengths on the Elo scale from a matrix of points scored (row against column)."""
    n = len(points)
    points = points + 0.5 * (1 - np.eye(n))  # half a point against everyone keeps every rating finite
    meetings = points + points.T
    g = np.ones(n)
    for _ in range(1000):
        new = points.sum(1) / (meetings / (g[:, None] + g[None, :] + np.eye(n))).sum(1)
        new = new / math.exp(np.log(new).mean())
        done = np.allclose(new, g, rtol=1e-10)
        g = new
        if done:
            break
    return 1500 + 400 * np.log10(g)


def ratings(ids: list[str], records: list[dict[str, Any]], bootstrap: int = 0, seed: int = 1) -> list[dict[str, Any]]:
    """`records` hold {a, b, wins_a, draws, wins_b}. Returns agents sorted by rating, best first.

    With `bootstrap` > 0 every pairing is resampled that many times and the 5th and 95th percentile of each
    rating are returned as `lo` and `hi`: how much the ratings could move if the same games were played again.
    """
    n, index = len(ids), {a: i for i, a in enumerate(ids)}
    points = np.zeros((n, n))  # points[i, j]: what i scored against j
    for r in records:
        i, j = index[r["a"]], index[r["b"]]
        points[i, j] += r["wins_a"] + 0.5 * r["draws"]
        points[j, i] += r["wins_b"] + 0.5 * r["draws"]
    games = points.sum(1)
    played = (points + points.T).sum(1)  # every game gives exactly one point, split between its two players
    elo = _fit(points)
    lo = hi = elo
    if bootstrap:
        rng, samples = np.random.default_rng(seed), []
        for _ in range(bootstrap):
            p = np.zeros((n, n))
            for r in records:
                total = r["wins_a"] + r["draws"] + r["wins_b"]
                if not total:
                    continue
                wa, d, wb = rng.multinomial(total, [r["wins_a"] / total, r["draws"] / total, r["wins_b"] / total])
                i, j = index[r["a"]], index[r["b"]]
                p[i, j] += wa + 0.5 * d
                p[j, i] += wb + 0.5 * d
            samples.append(_fit(p))
        lo, hi = np.percentile(samples, 5, axis=0), np.percentile(samples, 95, axis=0)
    out = [{"id": a, "elo": round(float(elo[i]), 1), "lo": round(float(lo[i]), 1), "hi": round(float(hi[i]), 1),
            "points": float(games[i]), "games": int(round(played[i]))} for a, i in index.items()]
    return sorted(out, key=lambda r: -r["elo"])

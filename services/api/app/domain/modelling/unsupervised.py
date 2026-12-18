"""Unsupervised learning in NumPy: standard scaling, PCA, K-means (k-means++ start), silhouette score and an
Isolation Forest. Written from the definitions so the API image does not need scikit-learn, and so every model can
be saved to JSON and applied to a new player at request time."""
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

Arr = NDArray[np.float64]


@dataclass
class Scaler:
    mean: Arr
    std: Arr

    @staticmethod
    def fit(x: Arr) -> "Scaler":
        std = x.std(axis=0)
        return Scaler(x.mean(axis=0), np.where(std > 1e-9, std, 1.0))

    def transform(self, x: Arr) -> Arr:
        return (x - self.mean) / self.std

    def to_dict(self) -> dict[str, Any]:
        return {"mean": self.mean.tolist(), "std": self.std.tolist()}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Scaler":
        return Scaler(np.array(d["mean"]), np.array(d["std"]))


@dataclass
class PCA:
    components: Arr  # shape (k, features), rows are unit directions
    explained: Arr  # share of the total variance each component explains

    @staticmethod
    def fit(z: Arr, k: int = 2) -> "PCA":
        """`z` must already be centred (standard-scaled data is)."""
        _, s, vt = np.linalg.svd(z - z.mean(axis=0), full_matrices=False)
        var = s**2
        comps = vt[:k]
        # Sign is arbitrary in SVD; fix it so the largest loading of each component is positive (stable plots).
        signs = np.sign(comps[np.arange(len(comps)), np.abs(comps).argmax(axis=1)])
        return PCA(comps * signs[:, None], var[:k] / var.sum())

    def transform(self, z: Arr) -> Arr:
        return z @ self.components.T

    def to_dict(self) -> dict[str, Any]:
        return {"components": self.components.tolist(), "explained": self.explained.tolist()}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "PCA":
        return PCA(np.array(d["components"]), np.array(d["explained"]))


def _sq_dist(x: Arr, c: Arr) -> Arr:
    return ((x[:, None, :] - c[None, :, :]) ** 2).sum(axis=2)


def kmeans(x: Arr, k: int, seed: int = 0, restarts: int = 10, iters: int = 100) -> tuple[Arr, NDArray[np.int_], float]:
    """Lloyd's algorithm with k-means++ seeding; the run with the lowest inertia wins.
    Returns (centroids, labels, inertia = total squared distance to the nearest centroid)."""
    rng = np.random.default_rng(seed)
    best: tuple[Arr, NDArray[np.int_], float] | None = None
    for _ in range(restarts):
        cents = [x[rng.integers(len(x))]]
        for _ in range(1, k):  # k-means++: pick far-away points with higher probability
            d = _sq_dist(x, np.array(cents)).min(axis=1)
            cents.append(x[rng.choice(len(x), p=d / d.sum())] if d.sum() > 0 else x[rng.integers(len(x))])
        c = np.array(cents)
        for _ in range(iters):
            labels = _sq_dist(x, c).argmin(axis=1)
            new = np.array([x[labels == j].mean(axis=0) if (labels == j).any() else c[j] for j in range(k)])
            if np.allclose(new, c):
                break
            c = new
        labels = _sq_dist(x, c).argmin(axis=1)
        inertia = float(_sq_dist(x, c)[np.arange(len(x)), labels].sum())
        if best is None or inertia < best[2]:
            best = (c, labels, inertia)
    assert best is not None
    return best


def assign(x: Arr, centroids: Arr) -> NDArray[np.int_]:
    return _sq_dist(x, centroids).argmin(axis=1)


def silhouette(x: Arr, labels: NDArray[np.int_]) -> float:
    """Mean of (b - a) / max(a, b): a = mean distance to the own cluster, b = to the nearest other cluster."""
    d = np.sqrt(_sq_dist(x, x))
    ks = np.unique(labels)
    if len(ks) < 2:
        return 0.0
    scores = []
    for i in range(len(x)):
        own = labels == labels[i]
        if own.sum() <= 1:
            scores.append(0.0)
            continue
        a = d[i, own].sum() / (own.sum() - 1)
        b = min(d[i, labels == j].mean() for j in ks if j != labels[i])
        scores.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)
    return float(np.mean(scores))


def adjusted_rand(truth: Sequence[Any], pred: Sequence[Any]) -> float:
    """Agreement between two groupings, corrected for chance: 1 = identical, about 0 = no better than random."""
    t_ids = {v: i for i, v in enumerate(sorted(set(truth), key=str))}
    p_ids = {v: i for i, v in enumerate(sorted(set(pred), key=str))}
    table = np.zeros((len(t_ids), len(p_ids)))
    for t, p in zip(truth, pred):
        table[t_ids[t], p_ids[p]] += 1
    def comb2(v: Arr | float) -> Any:
        return np.asarray(v) * (np.asarray(v) - 1) / 2
    n = table.sum()
    index = comb2(table).sum()
    rows, cols = comb2(table.sum(axis=1)).sum(), comb2(table.sum(axis=0)).sum()
    expected = rows * cols / comb2(n) if n > 1 else 0.0
    top = (rows + cols) / 2
    return float((index - expected) / (top - expected)) if top != expected else 1.0


# ---------------- Isolation Forest ----------------

def _c(n: float) -> float:
    """Average path length of an unsuccessful search in a binary search tree of n points (the normaliser)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2 * (math.log(n - 1) + 0.5772156649) - 2 * (n - 1) / n


class IsolationForest:
    """Anomalies are easier to isolate: random axis-aligned splits separate them from the rest in fewer steps.
    Each tree is stored as flat lists: feature (-1 for a leaf), threshold, left child, right child, leaf size."""

    def __init__(self, trees: list[dict[str, list[float]]], sample: int) -> None:
        self.trees, self.sample = trees, sample

    @staticmethod
    def fit(x: Arr, n_trees: int = 100, sample: int = 256, seed: int = 0) -> "IsolationForest":
        rng = np.random.default_rng(seed)
        psi = min(sample, len(x))
        limit = math.ceil(math.log2(max(psi, 2)))
        trees = []
        for _ in range(n_trees):
            t: dict[str, list[float]] = {"f": [], "s": [], "l": [], "r": [], "n": []}

            def grow(rows: Arr, depth: int, t: dict[str, list[float]] = t) -> int:
                i = len(t["f"])
                for key in t:
                    t[key].append(0)
                spread = rows.max(axis=0) - rows.min(axis=0) if len(rows) else np.zeros(x.shape[1])
                usable = np.flatnonzero(spread > 1e-12)
                if depth >= limit or len(rows) <= 1 or not len(usable):
                    t["f"][i], t["n"][i] = -1, len(rows)
                    return i
                f = int(rng.choice(usable))
                s = float(rng.uniform(rows[:, f].min(), rows[:, f].max()))
                t["f"][i], t["s"][i] = f, s
                t["l"][i] = grow(rows[rows[:, f] < s], depth + 1)
                t["r"][i] = grow(rows[rows[:, f] >= s], depth + 1)
                return i

            grow(x[rng.choice(len(x), psi, replace=False)], 0)
            trees.append(t)
        return IsolationForest(trees, psi)

    def _path(self, t: dict[str, list[float]], row: Arr) -> float:
        i, depth = 0, 0
        while t["f"][i] != -1:
            i = int(t["l"][i] if row[int(t["f"][i])] < t["s"][i] else t["r"][i])
            depth += 1
        return depth + _c(t["n"][i])

    def score(self, x: Arr) -> Arr:
        """Anomaly score in (0, 1): near 1 = clearly anomalous, about 0.5 or less = normal."""
        mean_path = np.array([np.mean([self._path(t, row) for t in self.trees]) for row in x])
        return np.asarray(2 ** (-mean_path / _c(self.sample)), dtype=np.float64)

    def to_dict(self) -> dict[str, Any]:
        rounded = [{k: [round(v, 5) if k == "s" else int(v) for v in vals] for k, vals in t.items()} for t in self.trees]
        return {"sample": self.sample, "trees": rounded}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "IsolationForest":
        return IsolationForest(d["trees"], d["sample"])

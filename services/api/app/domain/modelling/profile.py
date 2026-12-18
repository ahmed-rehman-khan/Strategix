"""Apply the trained population models to one player's reviewed games (pure: no database, no web)."""
import json
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, TypedDict

import numpy as np

from app.domain.modelling import fuzzy, hmm, markov
from app.domain.modelling.features import (
    GAME_FEATURES, PLAYER_FEATURES, game_features, human_steps, player_features, symbols, vector,
)
from app.domain.modelling.unsupervised import PCA, IsolationForest, Scaler, assign

MODELS = Path(__file__).resolve().parents[2] / "models" / "player_models.json"
PRIOR = {"tictactoe": [4, 0, 2, 6, 8, 1, 3, 5, 7], "connect4": [3, 2, 4, 1, 5, 0, 6]}
MIN_STYLE_GAMES = 3
RECENT_FOR_ADAPTIVE = 8
HMM_WINDOW = 80


class GameRecord(TypedDict):
    id: str
    created_at: str
    label: str
    result: str
    moves: list[tuple[str, int]]
    review: dict[str, Any]


@lru_cache(maxsize=1)
def load_models() -> dict[str, Any]:
    return json.loads(MODELS.read_text()) if MODELS.exists() else {}


def _features(game: str, records: Sequence[GameRecord]) -> list[dict[str, float]]:
    return [game_features(game, r["result"], r["moves"], r["review"]) for r in records]


def adaptive(game: str, records: Sequence[GameRecord]) -> dict[str, Any]:
    """Fuzzy adaptive difficulty from the most recent games (records oldest first)."""
    recent = records[-RECENT_FOR_ADAPTIVE:]
    if recent:
        trace = fuzzy.infer(fuzzy.recent_inputs(_features(game, recent)))
        note = f"Based on your last {len(recent)} game{'s' if len(recent) != 1 else ''}."
    else:
        trace = {"inputs": None, "memberships": None, "rules": [], "aggregate": [], "challenge": fuzzy.DEFAULT_CHALLENGE}
        note = "No analysed games yet, so the AI starts in the middle."
    return {**trace, "games_used": len(recent), "note": note, "settings": fuzzy.engine_settings(game, trace["challenge"]),
            "variables": fuzzy.variables()}


def _style(game: str, feats: dict[str, float], m: dict[str, Any]) -> dict[str, Any]:
    scaler = Scaler.from_dict(m["player_scaler"])
    z = scaler.transform(np.array([vector(feats, PLAYER_FEATURES)]))
    cents = np.array(m["clusters"]["centroids"])
    cluster = int(assign(z, cents)[0])
    dist = np.sqrt(((cents - z) ** 2).sum(axis=1))
    xy = PCA.from_dict(m["pca"]).transform(z)[0]
    return {
        "cluster": cluster,
        "distances": [round(float(d), 3) for d in dist],
        "point": {"x": round(float(xy[0]), 3), "y": round(float(xy[1]), 3)},
        "z": {f: round(float(v), 2) for f, v in zip(PLAYER_FEATURES, z[0])},
    }


def _form(game: str, records: Sequence[GameRecord], m: dict[str, Any]) -> dict[str, Any] | None:
    model = hmm.HMM.from_dict(m["hmm"])
    obs, starts = [], []
    for r in records:
        s = symbols(r["review"])
        if s:
            starts.append(len(obs))
            obs += s
    if len(obs) < 5:
        return None
    cut = max(0, len(obs) - HMM_WINDOW)
    window = obs[cut:]
    filt = model.filtered(window)
    return {
        "symbols": window,
        "careless_now": round(float(filt[-1][1]), 3),
        "careless": [round(float(p[1]), 3) for p in filt],
        "viterbi": model.viterbi(window),
        "game_starts": [s - cut for s in starts if s >= cut],
        "moves_total": len(obs),
    }


def _anomalies(game: str, records: Sequence[GameRecord], feats: Sequence[dict[str, float]], m: dict[str, Any]) -> list[dict[str, Any]]:
    scaler = Scaler.from_dict(m["game_scaler"])
    z = scaler.transform(np.array([vector(f, GAME_FEATURES) for f in feats]))
    scores = IsolationForest.from_dict(m["forest"]).score(z)
    out = []
    for r, f, zi, s in zip(records, feats, z, scores):
        top = int(np.abs(zi).argmax())
        out.append({"id": r["id"], "created_at": r["created_at"], "label": r["label"], "result": r["result"],
                    "score": round(float(s), 3), "flagged": bool(s >= m["anomaly"]["threshold"]),
                    "accuracy": round(f["accuracy"], 1),
                    "unusual": GAME_FEATURES[top], "direction": "high" if zi[top] > 0 else "low"})
    return out[::-1]


def build_profile(game: str, records: Sequence[GameRecord]) -> dict[str, Any]:
    """`records` are the player's reviewed games of one kind, oldest first."""
    m = load_models().get(game)
    feats = _features(game, records)
    out: dict[str, Any] = {"game": game, "games": len(records), "trained": m is not None}
    if not records:
        return out
    pf = player_features(feats)
    out["features"] = {k: round(v, 4) for k, v in pf.items()}
    steps = [human_steps(game, r["moves"]) for r in records]
    rep = markov.report(steps, PRIOR[game])
    model = markov.MarkovModel(1)
    for st in steps:
        hist: list[int] = []
        for _, mv in st:
            model.update(hist, mv)
            hist.append(mv)
    out["markov"] = {**rep, "next_opening": model.predict([], PRIOR[game], PRIOR[game])}
    if m is None:
        return out
    if len(records) >= MIN_STYLE_GAMES:
        out["style"] = _style(game, pf, m)
    out["form"] = _form(game, records, m)
    out["anomalies"] = _anomalies(game, records[-30:], feats[-30:], m)
    return out


def model_report(game: str) -> dict[str, Any] | None:
    """The population models and their measured quality, without the bulky forest."""
    m = load_models().get(game)
    if m is None:
        return None
    xy = PCA.from_dict(m["pca"]).transform(np.array(m["clusters"]["centroids"]))
    out = {k: v for k, v in m.items() if k not in ("forest", "game_scaler", "player_scaler")}
    out["clusters"] = {**m["clusters"], "centroids_xy": [{"x": round(float(a), 3), "y": round(float(b), 3)} for a, b in xy]}
    return out

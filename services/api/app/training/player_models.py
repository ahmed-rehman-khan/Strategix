"""Offline training of the player models on a simulated (and optionally real) population.

    python -m app.training.player_models --game tictactoe --players 40 --games 15
    python -m app.training.player_models --game connect4 --players 24 --games 8
    add --db to include real players from DATABASE_URL (players with at least 3 finished games)

Each simulated player is a persona (see domain/modelling/personas.py) playing the site's opponents. Every game is
reviewed by the same post-game analysis the site uses, turned into features, and then:
  * K-means (k chosen by silhouette) clusters players; PCA gives the 2-D map; the adjusted Rand index measures how
    well the clusters recover the personas.
  * An Isolation Forest scores games; ROC AUC measures how well it separates the two anomalous personas.
  * A 2-state HMM is fitted with Baum-Welch on 75% of players; on the other 25%, Viterbi states are compared with
    the Streaky persona's true hidden states.
  * Markov next-move prediction (orders 0, 1, 2) is evaluated per player, prequentially.
Results go into app/models/player_models.json under the game's key.
"""
import argparse
import json
import os
import random
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from typing import Any

import numpy as np

from app.domain.analysis.review import review
from app.domain.modelling import hmm, markov
from app.domain.modelling.features import (
    FEATURE_LABELS, GAME_FEATURES, PLAYER_FEATURES, game_features, human_steps, player_features, symbols, vector,
)
from app.domain.modelling.personas import BY_ID, PERSONAS, PersonaPlayer, play_game
from app.domain.modelling.unsupervised import PCA, IsolationForest, Scaler, adjusted_rand, kmeans, silhouette
from app.training.history import record

OUT = Path(__file__).resolve().parents[1] / "models" / "player_models.json"
CACHE = Path(__file__).resolve().parents[2] / ".cache"  # services/api/.cache (git-ignored)
PRIOR = {"tictactoe": [4, 0, 2, 6, 8, 1, 3, 5, 7], "connect4": [3, 2, 4, 1, 5, 0, 6]}  # tie-break: centre first


def simulate_player(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    game, persona_id, index, n_games, seed = args
    player = PersonaPlayer(BY_ID[persona_id], game, seed)
    rng = random.Random(seed + 1)
    games = []
    for g in range(n_games):
        level = rng.choice(["easy", "medium", "hard"])
        rec = play_game(player, level, human_first=rng.random() < 0.5, seed=seed * 1000 + g)
        rec["review"] = review(game, rec["moves"])
        games.append(rec)
    return {"id": f"{persona_id}-{index}", "persona": persona_id, "games": games}


def real_players(game: str) -> list[dict[str, Any]]:
    """Players from the database with at least 3 finished games of this kind, anonymised."""
    from sqlalchemy import select

    from app.infrastructure.db import SessionLocal
    from app.infrastructure.models import Analysis, Game

    out: dict[str, dict[str, Any]] = {}
    with SessionLocal() as db:
        for g in db.scalars(select(Game).where(Game.game == game, Game.agent != "online").order_by(Game.created_at)):
            moves = [(m.by, m.cell) for m in g.moves]
            cached = db.get(Analysis, g.id)
            rev = cached.data if cached else review(game, moves)
            p = out.setdefault(g.player_id, {"id": f"real-{len(out) + 1}", "persona": "real", "games": []})
            p["games"].append({"moves": moves, "result": g.result, "review": rev, "states": []})
    return [p for p in out.values() if len(p["games"]) >= 3]


def roc_auc(scores: list[float], positive: list[bool]) -> float:
    """Probability that a random anomalous game scores higher than a random normal one (ties count half)."""
    pos = [s for s, p in zip(scores, positive) if p]
    neg = [s for s, p in zip(scores, positive) if not p]
    if not pos or not neg:
        return float("nan")
    wins = sum((a > b) + 0.5 * (a == b) for a in pos for b in neg)
    return wins / (len(pos) * len(neg))


def train(game: str, players: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    for p in players:
        for g in p["games"]:
            g["features"] = game_features(game, g["result"], g["moves"], g["review"])
        p["features"] = player_features([g["features"] for g in p["games"]])

    # ---- clustering players ----
    xp = np.array([vector(p["features"], PLAYER_FEATURES) for p in players])
    pscaler = Scaler.fit(xp)
    zp = pscaler.transform(xp)
    k_curve = []
    for k in range(2, 8):
        _, labels, inertia = kmeans(zp, k, seed=seed)
        k_curve.append({"k": k, "inertia": round(inertia, 2), "silhouette": round(silhouette(zp, labels), 4)})
    best_k = max(k_curve, key=lambda r: r["silhouette"])["k"]
    centroids, labels, _ = kmeans(zp, best_k, seed=seed)
    personas = [p["persona"] for p in players]
    names = []
    for j in range(best_k):
        members = Counter(personas[i] for i in range(len(players)) if labels[i] == j)
        top, n = members.most_common(1)[0] if members else ("none", 0)
        size = sum(members.values())
        label = BY_ID[top].label if top in BY_ID else "Real players"
        names.append({"id": j, "name": f"{label}-like", "size": size, "purity": round(n / size, 3) if size else 0.0,
                      "members": dict(members),
                      "centroid": dict(zip(PLAYER_FEATURES, (centroids[j] * pscaler.std + pscaler.mean).round(3).tolist()))})
    main = [i for i, p in enumerate(players) if p["persona"] in BY_ID and not BY_ID[p["persona"]].anomaly]
    pca = PCA.fit(zp, 2)
    xy = pca.transform(zp)

    # ---- anomaly detection on games ----
    all_games = [(p, g) for p in players for g in p["games"]]
    xg = np.array([vector(g["features"], GAME_FEATURES) for _, g in all_games])
    gscaler = Scaler.fit(xg)
    forest = IsolationForest.fit(gscaler.transform(xg), n_trees=100, sample=256, seed=seed)
    gscores = forest.score(gscaler.transform(xg)).tolist()
    is_anom = [p["persona"] in BY_ID and BY_ID[p["persona"]].anomaly for p, _ in all_games]
    threshold = float(np.quantile(gscores, 0.95))
    flagged = [s >= threshold for s in gscores]
    tp = sum(f and a for f, a in zip(flagged, is_anom))
    by_persona_score: dict[str, list[float]] = {}
    for (p, _), s in zip(all_games, gscores):
        by_persona_score.setdefault(p["persona"], []).append(s)

    # ---- HMM of form ----
    rng = random.Random(seed)
    order = list(range(len(players)))
    rng.shuffle(order)
    test_ids = set(order[: max(1, len(players) // 4)])
    def seq(p: dict[str, Any]) -> list[int]:
        return [s for g in p["games"] for s in symbols(g["review"])]
    def truth(p: dict[str, Any]) -> list[int]:
        out = []
        for g in p["games"]:
            human = [m for m in g["review"]["moves"] if m["by"] == "human"]
            out += [st for m, st in zip(human, g["states"]) if m["label"] != "forced"]
        return out
    model, curve = hmm.fit([seq(players[i]) for i in range(len(players)) if i not in test_ids], seed=seed)
    hits = total = focused = 0
    for i in test_ids:
        p = players[i]
        if p["persona"] != "streaky":
            continue
        path, real = model.viterbi(seq(p)), truth(p)
        hits += sum(a == b for a, b in zip(path, real))
        total += len(real)
        focused += real.count(0)
    careless_share = {pid: round(float(np.mean([s for p in players if p["persona"] == pid for s in model.viterbi(seq(p))] or [0])), 3)
                      for pid in sorted({p["persona"] for p in players})}

    # ---- Markov next-move prediction ----
    mk: dict[str, Any] = {}
    for pid in sorted({p["persona"] for p in players}):
        reps = [markov.report([human_steps(game, g["moves"]) for g in p["games"]], PRIOR[game]) for p in players if p["persona"] == pid]
        mk[pid] = {
            "chance": round(float(np.mean([r["chance"] for r in reps])), 4),
            "orders": [{"order": k, "accuracy": round(float(np.mean([r["orders"][k]["accuracy"] for r in reps])), 4),
                        "table_size": round(float(np.mean([r["orders"][k]["table_size"] for r in reps])), 1)} for k in range(3)],
        }

    return {
        "trained": time.strftime("%Y-%m-%d"),
        "features": {"player": list(PLAYER_FEATURES), "game": list(GAME_FEATURES), "labels": FEATURE_LABELS},
        "population": {"players": len(players), "games": len(all_games),
                       "by_persona": dict(Counter(personas)),
                       "personas": [{"id": p.id, "label": p.label, "description": p.description, "anomaly": p.anomaly} for p in PERSONAS]},
        "player_scaler": pscaler.to_dict(),
        "pca": pca.to_dict(),
        "clusters": {"k": best_k, "centroids": centroids.round(5).tolist(), "names": names, "k_curve": k_curve,
                     "ari_all": round(adjusted_rand(personas, labels.tolist()), 4),
                     "ari_styles": round(adjusted_rand([personas[i] for i in main], [int(labels[i]) for i in main]), 4)},
        "points": [{"x": round(float(a), 3), "y": round(float(b), 3), "persona": p["persona"], "cluster": int(c)}
                   for (a, b), p, c in zip(xy, players, labels)],
        "game_scaler": gscaler.to_dict(),
        "forest": forest.to_dict(),
        "anomaly": {"threshold": round(threshold, 4), "auc": round(roc_auc(gscores, is_anom), 4),
                    "precision": round(tp / max(1, sum(flagged)), 4), "recall": round(tp / max(1, sum(is_anom)), 4),
                    "mean_score": {k: round(float(np.mean(v)), 4) for k, v in by_persona_score.items()}},
        "hmm": {**model.to_dict(), "states": list(hmm.STATE_NAMES), "symbols": list(hmm.SYMBOL_NAMES),
                "loglik_curve": [round(v, 2) for v in curve],
                "streaky_state_accuracy": round(hits / total, 4) if total else None, "streaky_moves_tested": total,
                "streaky_baseline": round(max(focused, total - focused) / total, 4) if total else None,
                "careless_share": careless_share},
        "markov": mk,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", choices=["tictactoe", "connect4"], required=True)
    ap.add_argument("--players", type=int, default=40, help="players per main persona")
    ap.add_argument("--games", type=int, default=15, help="games per player")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--workers", type=int, default=min(2, os.cpu_count() or 1), help="parallel processes (more = faster, more memory)")
    ap.add_argument("--out", type=Path, default=OUT, help="where to write the models (use a scratch path for trial runs)")
    ap.add_argument("--db", action="store_true", help="also include real players from DATABASE_URL")
    a = ap.parse_args()

    jobs, n = [], 0
    for p in PERSONAS:
        count = max(3, a.players // 8) if p.anomaly else a.players
        for i in range(count):
            n += 1
            jobs.append((a.game, p.id, i, a.games, a.seed * 100_000 + n))
    # Checkpoint: every finished player is appended to a file at once, so an interrupted run resumes where it stopped.
    ckpt = CACHE / f"{a.game}-seed{a.seed}-p{a.players}-g{a.games}.jsonl"
    CACHE.mkdir(exist_ok=True)
    players = [json.loads(line) for line in ckpt.read_text().splitlines() if line.strip()] if ckpt.exists() else []
    done = {p["id"] for p in players}
    todo = [j for j in jobs if f"{j[1]}-{j[2]}" not in done]
    if done:
        print(f"resuming: {len(done)} players already simulated", flush=True)
    start = time.time()
    with Pool(a.workers, maxtasksperchild=4) as pool, ckpt.open("a") as out:
        for i, res in enumerate(pool.imap_unordered(simulate_player, todo), 1):
            players.append(res)
            out.write(json.dumps(res, separators=(",", ":")) + "\n")
            out.flush()
            if i % 5 == 0 or i == len(todo):
                print(f"simulated {len(players)}/{len(jobs)} players ({time.time() - start:.0f}s)", flush=True)
    players.sort(key=lambda p: p["id"])
    if a.db:
        real = real_players(a.game)
        print(f"real players included: {len(real)}")
        players += real
    result = train(a.game, players, a.seed)
    data = json.loads(a.out.read_text()) if a.out.exists() else {}
    data[a.game] = result
    a.out.write_text(json.dumps(data, separators=(",", ":")))
    if a.out.resolve() == OUT.resolve():  # a trial run to a scratch path is not a new version
        record("player-models")
    c, an, h = result["clusters"], result["anomaly"], result["hmm"]
    print(f"k={c['k']} ARI(styles)={c['ari_styles']} AUC={an['auc']} HMM streaky acc={h['streaky_state_accuracy']}")
    print({pid: [o["accuracy"] for o in r["orders"]] + [r["chance"]] for pid, r in result["markov"].items()})
    print(f"done in {time.time() - start:.0f}s -> {a.out}")


if __name__ == "__main__":
    main()

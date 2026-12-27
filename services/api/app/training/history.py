"""Training history: one entry per training run of every model, kept in app/models/training_log.json.

The log travels with the code, like the models themselves: the training scripts run offline, and each one calls
`record()` after it saves its model, so the server can show how every model changed across retrains. Runs from before
the log existed were reconstructed from the git history of the model files:
    python -m app.training.history --backfill
"""
import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MODELS = Path(__file__).resolve().parent.parent / "models"
LOG = MODELS / "training_log.json"
FILES = {  # model id -> its file
    "tictactoe-qlearning": "tictactoe_qlearning.json",
    "connect4-eval": "connect4_eval.json",
    "connect4-ml": "connect4_ml_report.json",
    "player-models": "player_models.json",
    "chess-eval": "chess_eval.json",
}
LABELS = {
    "tictactoe-qlearning": "Tic-Tac-Toe Q-learning agent",
    "connect4-eval": "Connect Four learned evaluation",
    "connect4-ml": "Connect Four classifiers (UCI data)",
    "player-models": "Player models (clusters, anomaly, HMM)",
    "chess-eval": "Chess learned evaluation",
}


def summarise(model: str, d: dict[str, Any]) -> dict[str, Any]:
    """The few numbers that describe one trained version of a model."""
    if model == "tictactoe-qlearning":
        steps = [{"version": k, "episodes": v["episodes"], "states_learned": len(v["q"]) if isinstance(v["q"], dict) else v["q"],
                  "win_vs_random": v["win_vs_random"], "loss_vs_perfect": v["loss_vs_perfect"]} for k, v in d["versions"].items()]
        return {"trained_at": d.get("created"), **{k: v for k, v in steps[-1].items() if k != "version"}, "versions": steps}
    if model == "connect4-eval":
        t = d["training"]
        return {"trained_at": d.get("created"), "version": d.get("version"), "positions": t["uci_positions"] + t.get("selfplay_positions", 0),
                "test_sign_accuracy": t["uci_test_sign_accuracy"], "test_r2": t["uci_test_r2"], "hand_written_accuracy": t["hand_written_sign_accuracy"]}
    if model == "connect4-ml":
        best = max(d["models"], key=lambda m: m["test_acc"])
        return {"trained_at": d.get("created"), "rows": d["dataset"]["rows"], "models_compared": len(d["models"]),
                "best_model": best["name"], "best_test_accuracy": best["test_acc"], "majority_baseline": d["dataset"]["majority_baseline"]}
    if model == "chess-eval":
        t = d["training"]
        out = {"trained_at": d.get("created"), "positions": t["train_positions"] + t["test_positions"], "games": t["games"],
               "learned_test_mse": t["learned_test_mse"], "hand_test_mse": t["hand_test_mse"], "in_use": bool(d.get("use"))}
        for r in d.get("benchmark", []):
            out[f"score_vs_hand_depth{r['depth']}"] = r["learned_score"]
        return out
    if model == "player-models":
        out: dict[str, Any] = {"trained_at": max(g["trained"] for g in d.values())}
        for game, g in d.items():
            out[game] = {"players": g["population"]["players"], "games": g["population"]["games"],
                         "clusters": g["clusters"]["k"], "anomaly_auc": g["anomaly"]["auc"]}
        return out
    raise ValueError(f"Unknown model '{model}'.")


def load() -> list[dict[str, Any]]:
    return json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []


def record(model: str, source: str = "training script") -> dict[str, Any]:
    """Append the model's current file to the log. Call this after a training script saves its model."""
    data = json.loads((MODELS / FILES[model]).read_text(encoding="utf-8"))
    entry = {"model": model, "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": source, **summarise(model, data)}
    LOG.write_text(json.dumps([*load(), entry], indent=1), encoding="utf-8")
    return entry


def backfill() -> list[dict[str, Any]]:
    """Rebuild the log from every committed version of the model files (oldest first)."""
    root = MODELS.parents[3]
    entries = []
    for model, name in FILES.items():
        rel = f"services/api/app/models/{name}"
        last: dict[str, Any] | None = None
        commits = subprocess.run(["git", "log", "--reverse", "--format=%H %cI", "--", rel], cwd=root, capture_output=True, text=True, check=True).stdout.split("\n")
        for line in filter(None, commits):
            sha, when = line.split()
            blob = subprocess.run(["git", "show", f"{sha}:{rel}"], cwd=root, capture_output=True, check=True).stdout
            summary = summarise(model, json.loads(blob))
            if summary == last:  # re-committed without retraining: not a new run
                continue
            last = summary
            entries.append({"model": model, "recorded_at": when, "source": f"git {sha[:7]}", **summary,
                            "trained_at": summary.get("trained_at") or when})
    entries.sort(key=lambda e: str(e["trained_at"]))
    LOG.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    return entries


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backfill", action="store_true")
    if ap.parse_args().backfill:
        for e in backfill():
            print(e["model"], e["trained_at"], e["source"])

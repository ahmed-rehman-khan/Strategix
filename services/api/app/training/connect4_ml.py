"""Offline machine learning on the UCI Connect-4 dataset (67,557 eight-ply positions, labelled with the
game-theoretic outcome for the first player).

Run from services/api, stage by stage (needs scikit-learn: pip install -r requirements-train.txt):
    python -m app.training.connect4_ml tree nb lr knn pca assemble
Each stage writes app/models/parts/<stage>.json; `assemble` merges them into connect4_ml_report.json.
"""
import argparse
import gzip
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import sklearn
from sklearn.decomposition import PCA
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.naive_bayes import CategoricalNB
from sklearn.neighbors import KNeighborsClassifier, NearestNeighbors
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier

from app.training.history import record

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "connect-4.data.gz"
PARTS = ROOT / "app" / "models" / "parts"
REPORT = ROOT / "app" / "models" / "connect4_ml_report.json"
SEED = 42
CLASSES = ["win", "draw", "loss"]  # outcome for the first player (x)
CELLS = [f"{c}{r}" for c in "abcdefg" for r in range(1, 7)]  # dataset column order: column a bottom-up, then b, ...


def load() -> tuple[np.ndarray, np.ndarray]:
    rows = [line.split(",") for line in gzip.open(DATA, "rt").read().split()]
    ordinal = np.array([[{"b": 0, "x": 1, "o": 2}[c] for c in r[:42]] for r in rows], dtype=np.int8)
    y = np.array([CLASSES.index(r[42]) for r in rows])
    return ordinal, y


def split(X: np.ndarray, y: np.ndarray):
    return train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)


def numeric(X: np.ndarray) -> np.ndarray:
    """x = +1, o = -1, blank = 0 (used where distances matter)."""
    return np.where(X == 1, 1.0, np.where(X == 2, -1.0, 0.0)).astype(np.float32)


def score(name: str, make, Xtr, ytr, Xte, yte, encoding: str, params: str, folds: int = 5) -> dict:
    cv = StratifiedKFold(folds, shuffle=True, random_state=SEED)
    accs, f1s = [], []
    for a, b in cv.split(Xtr, ytr):
        m = make().fit(Xtr[a], ytr[a])
        p = m.predict(Xtr[b])
        accs.append(accuracy_score(ytr[b], p))
        f1s.append(f1_score(ytr[b], p, average="macro"))
    t0 = time.time()
    model = make().fit(Xtr, ytr)
    fit_s = time.time() - t0
    pred = model.predict(Xte)
    cm = confusion_matrix(yte, pred, labels=[0, 1, 2])
    return {
        "name": name, "encoding": encoding, "params": params, "cv_folds": folds,
        "cv_acc": round(float(np.mean(accs)), 4), "cv_acc_std": round(float(np.std(accs)), 4), "cv_f1": round(float(np.mean(f1s)), 4),
        "test_acc": round(float(accuracy_score(yte, pred)), 4), "test_f1": round(float(f1_score(yte, pred, average="macro")), 4),
        "recall": {c: round(float(cm[i, i] / cm[i].sum()), 4) for i, c in enumerate(CLASSES)},
        "confusion": cm.tolist(), "fit_s": round(fit_s, 2),
    }


def save(stage: str, payload: dict) -> None:
    PARTS.mkdir(parents=True, exist_ok=True)
    (PARTS / f"{stage}.json").write_text(json.dumps(payload, separators=(",", ":")))
    print(stage, "saved")


def stage_tree(X, y) -> None:
    Xtr, Xte, ytr, yte = split(X, y)
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    curve = []
    for depth in range(1, 31):
        tr, va = [], []
        for a, b in cv.split(Xtr, ytr):
            m = DecisionTreeClassifier(max_depth=depth, random_state=SEED).fit(Xtr[a], ytr[a])
            tr.append(m.score(Xtr[a], ytr[a]))
            va.append(m.score(Xtr[b], ytr[b]))
        curve.append({"depth": depth, "train": round(float(np.mean(tr)), 4), "cv": round(float(np.mean(va)), 4)})
        print("depth", depth, curve[-1])
    best = max(curve, key=lambda c: c["cv"])["depth"]
    models = [
        score(f"Decision Tree (depth {best})", lambda: DecisionTreeClassifier(max_depth=best, random_state=SEED), Xtr, ytr, Xte, yte, "ordinal", f"max_depth={best}, chosen by 5-fold CV"),
        score("Decision Tree (no depth limit)", lambda: DecisionTreeClassifier(random_state=SEED), Xtr, ytr, Xte, yte, "ordinal", "unlimited depth"),
        score(f"Decision Tree (depth {best}, balanced)", lambda: DecisionTreeClassifier(max_depth=best, class_weight="balanced", random_state=SEED), Xtr, ytr, Xte, yte, "ordinal", "class_weight=balanced"),
    ]
    tree = DecisionTreeClassifier(max_depth=best, random_state=SEED).fit(Xtr, ytr)
    importance = np.round(tree.feature_importances_.reshape(7, 6), 4).tolist()  # [column][row from the bottom]
    save("tree", {"curve": curve, "best_depth": best, "models": models, "importance": importance})


def stage_nb(X, y) -> None:
    Xtr, Xte, ytr, yte = split(X, y)
    base = score("Majority class", lambda: __import__("sklearn.dummy", fromlist=["x"]).DummyClassifier(strategy="most_frequent"), Xtr, ytr, Xte, yte, "none", "always predicts win")
    nb = score("Naive Bayes", lambda: CategoricalNB(min_categories=3), Xtr, ytr, Xte, yte, "ordinal", "categorical, Laplace smoothing")
    save("nb", {"models": [base, nb]})


def stage_lr(X, y) -> None:
    Xtr, Xte, ytr, yte = split(X, y)
    def make(weight=None):
        return lambda: make_pipeline(OneHotEncoder(categories=[[0, 1, 2]] * 42, sparse_output=False, dtype=np.float32),
                                     LogisticRegression(max_iter=400, class_weight=weight))
    models = [score("Logistic Regression", make(), Xtr, ytr, Xte, yte, "one-hot", "C=1, L2, multinomial", folds=3),
              score("Logistic Regression (balanced)", make("balanced"), Xtr, ytr, Xte, yte, "one-hot", "class_weight=balanced", folds=3)]
    save("lr", {"models": models})


def stage_knn(X, y) -> None:
    Xtr, Xte, ytr, yte = split(X, y)
    N, Nte = numeric(Xtr), numeric(Xte)
    ks = [1, 3, 7, 15, 31]
    cv = StratifiedKFold(3, shuffle=True, random_state=SEED)
    votes = {k: [] for k in ks}
    f1 = {k: [] for k in ks}
    for a, b in cv.split(N, ytr):
        _, idx = NearestNeighbors(n_neighbors=max(ks), algorithm="brute").fit(N[a]).kneighbors(N[b])
        for k in ks:
            pred = np.apply_along_axis(lambda r: np.bincount(r, minlength=3).argmax(), 1, ytr[a][idx[:, :k]])
            votes[k].append(accuracy_score(ytr[b], pred))
            f1[k].append(f1_score(ytr[b], pred, average="macro"))
        print("fold done")
    curve = [{"k": k, "cv": round(float(np.mean(votes[k])), 4)} for k in ks]
    best = max(curve, key=lambda c: c["cv"])["k"]
    t0 = time.time()
    model = KNeighborsClassifier(best, algorithm="brute").fit(N, ytr)
    pred = model.predict(Nte)
    cm = confusion_matrix(yte, pred, labels=[0, 1, 2])
    res = {
        "name": f"K-Nearest Neighbours (k={best})", "encoding": "numeric (x=+1, o=-1, blank=0)", "params": f"k={best}, Euclidean, chosen by 3-fold CV",
        "cv_folds": 3, "cv_acc": round(float(np.mean(votes[best])), 4), "cv_acc_std": round(float(np.std(votes[best])), 4), "cv_f1": round(float(np.mean(f1[best])), 4),
        "test_acc": round(float(accuracy_score(yte, pred)), 4), "test_f1": round(float(f1_score(yte, pred, average="macro")), 4),
        "recall": {c: round(float(cm[i, i] / cm[i].sum()), 4) for i, c in enumerate(CLASSES)},
        "confusion": cm.tolist(), "fit_s": round(time.time() - t0, 2),
    }
    save("knn", {"curve": curve, "models": [res]})


def stage_pca(X, y) -> None:
    Xtr, Xte, ytr, yte = split(X, y)
    enc = OneHotEncoder(categories=[[0, 1, 2]] * 42, sparse_output=False, dtype=np.float32).fit(Xtr)
    pca = PCA(n_components=15, random_state=SEED).fit(enc.transform(Xtr))
    rng = np.random.default_rng(SEED)
    pick = rng.choice(len(Xte), 1500, replace=False)
    pts = pca.transform(enc.transform(Xte[pick]))[:, :2]
    save("pca", {"explained": [round(float(v), 4) for v in pca.explained_variance_ratio_],
                 "points": [{"x": round(float(p[0]), 3), "y": round(float(p[1]), 3), "c": int(yte[i])} for p, i in zip(pts, pick)]})


def stage_assemble(X, y) -> None:
    part = lambda n: json.loads((PARTS / f"{n}.json").read_text())  # noqa: E731
    tree, nb, lr, knn, pca = (part(n) for n in ("tree", "nb", "lr", "knn", "pca"))
    counts = {c: int((y == i).sum()) for i, c in enumerate(CLASSES)}
    Xtr, Xte, ytr, yte = split(X, y)
    n = len(X)
    mirrored = X.reshape(n, 7, 6)[:, ::-1, :].reshape(n, 42)
    canon = {min(bytes(a), bytes(b)) for a, b in zip(X, mirrored)}
    report = {
        "version": 1, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seed": SEED,
        "libraries": {"python": platform.python_version(), "scikit-learn": sklearn.__version__, "numpy": np.__version__},
        "dataset": {
            "name": "Connect-4 opening database (UCI)", "donor": "John Tromp", "licence": "CC BY 4.0",
            "url": "https://archive.ics.uci.edu/dataset/26/connect+4",
            "rows": n, "features": 42, "classes": counts, "missing_values": 0,
            "exact_duplicates": n - len({bytes(r) for r in X}), "mirror_duplicates": n - len(canon),
            "symmetric_positions": int(sum((a == b).all() for a, b in zip(X, mirrored))),
            "majority_baseline": round(max(counts.values()) / n, 4),
        },
        "split": {"train": len(Xtr), "test": len(Xte), "method": "stratified 80/20 hold-out, seed 42"},
        "models": nb["models"] + tree["models"] + knn["models"] + lr["models"],
        "curves": {"tree": tree["curve"], "knn": knn["curve"]},
        "best_depth": tree["best_depth"], "importance": tree["importance"], "pca": pca,
    }
    REPORT.write_text(json.dumps(report, separators=(",", ":")))
    record("connect4-ml")
    print("report written", REPORT.stat().st_size // 1024, "KB")


STAGES = {"tree": stage_tree, "nb": stage_nb, "lr": stage_lr, "knn": stage_knn, "pca": stage_pca, "assemble": stage_assemble}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stages", nargs="+", choices=list(STAGES))
    names = ap.parse_args().stages
    X, y = load()
    for s in names:
        t = time.time()
        STAGES[s](X, y)
        print(f"{s}: {time.time() - t:.0f}s", file=sys.stderr)

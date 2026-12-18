import numpy as np
from fastapi.testclient import TestClient

from app.domain.analysis.review import review
from app.domain.modelling import fuzzy, hmm, markov
from app.domain.modelling.features import game_features, human_steps, player_features, symbols
from app.domain.modelling.unsupervised import PCA, IsolationForest, Scaler, adjusted_rand, kmeans, silhouette
from app.main import app

client = TestClient(app)
TTT_WIN = [("human", 0), ("ai", 3), ("human", 1), ("ai", 4), ("human", 2)]


def guest() -> dict[str, str]:
    return {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}


# ---------- features ----------
def test_game_features_from_a_review() -> None:
    f = game_features("tictactoe", "win", TTT_WIN, review("tictactoe", TTT_WIN))
    assert f["score"] == 1.0 and abs(f["length"] - 5 / 9) < 1e-9
    assert 0 <= f["accuracy"] <= 100 and 0 <= f["error_rate"] <= 1
    steps = human_steps("tictactoe", TTT_WIN)
    assert [m for _, m in steps] == [0, 1, 2] and len(steps[0][0]) == 9
    assert player_features([f, f])["accuracy_spread"] == 0
    assert all(s in (0, 1, 2) for s in symbols(review("tictactoe", TTT_WIN)))


# ---------- fuzzy ----------
def test_fuzzy_memberships_and_rules() -> None:
    assert fuzzy.membership(50, (0, 50, 50, 100)) == 1 and fuzzy.membership(25, (0, 50, 50, 100)) == 0.5
    strong = fuzzy.infer({"accuracy": 95, "results": 0.9, "errors": 0.02})["challenge"]
    weak = fuzzy.infer({"accuracy": 30, "results": 0.1, "errors": 0.45})["challenge"]
    middle = fuzzy.infer({"accuracy": 68, "results": 0.5, "errors": 0.15})["challenge"]
    assert weak < 30 < middle < 70 < strong


def test_engine_settings_get_harder_with_challenge() -> None:
    for game in ("tictactoe", "connect4"):
        settings = [fuzzy.engine_settings(game, c) for c in range(0, 101, 5)]
        eps = [s["epsilon"] for s in settings]
        depth = [s["depth"] if s["depth"] is not None else 99 for s in settings]
        assert eps == sorted(eps, reverse=True) and depth == sorted(depth) and eps[-1] == 0


# ---------- Markov ----------
def test_markov_learns_a_habit_and_backs_off() -> None:
    legal = list(range(7))
    games = [[(legal, 3), (legal, 4), (legal, 5)] for _ in range(10)]
    rep = markov.report(games)
    first, second = rep["orders"][0], rep["orders"][1]
    assert second["accuracy"] > first["accuracy"] and second["accuracy"] >= 0.9  # wrong only before the habit is first seen
    assert rep["chance"] == 1 / 7
    model = markov.MarkovModel(2)
    model.update([], 3)
    assert model.predict([6, 6], legal) == 3  # unseen context: falls back to shorter ones


# ---------- HMM ----------
def test_hmm_recovers_hidden_states() -> None:
    rng = np.random.default_rng(1)
    true = hmm.HMM(np.array([0.8, 0.2]), np.array([[0.9, 0.1], [0.2, 0.8]]), np.array([[0.85, 0.1, 0.05], [0.2, 0.3, 0.5]]))
    seqs, states = [], []
    for _ in range(30):
        s, obs, st = int(rng.random() < 0.2), [], []
        for _ in range(60):
            st.append(s)
            obs.append(int(rng.choice(3, p=true.b[s])))
            s = int(rng.choice(2, p=true.a[s]))
        seqs.append(obs)
        states.append(st)
    model, curve = hmm.fit(seqs, restarts=2, seed=0)
    assert all(b >= a - 1e-6 for a, b in zip(curve, curve[1:]))  # EM never lowers the likelihood
    assert model.b[0, 0] > model.b[1, 0]  # state 0 is the "focused" one
    hits = sum(a == b for o, st in zip(seqs, states) for a, b in zip(model.viterbi(o), st))
    assert hits / (30 * 60) > 0.75
    assert np.allclose(model.smoothed(seqs[0]).sum(axis=1), 1)


# ---------- clustering, PCA, anomalies ----------
def test_kmeans_pca_and_isolation_forest() -> None:
    rng = np.random.default_rng(0)
    centres = np.array([[0, 0, 0], [6, 6, 0], [0, 6, 6]])
    x = np.vstack([c + rng.normal(0, 0.5, (40, 3)) for c in centres])
    truth = [i for i in range(3) for _ in range(40)]
    z = Scaler.fit(x).transform(x)
    _, labels, _ = kmeans(z, 3, seed=0)
    assert adjusted_rand(truth, labels.tolist()) > 0.95 and silhouette(z, labels) > 0.6
    pca = PCA.fit(z, 2)
    assert 0.9 < pca.explained.sum() <= 1.0 + 1e-9
    forest = IsolationForest.fit(z, n_trees=60, sample=64, seed=0)
    outlier = Scaler.fit(x).transform(np.array([[20.0, -10.0, 20.0]]))
    assert forest.score(outlier)[0] > forest.score(z).max() - 0.05
    assert IsolationForest.from_dict(forest.to_dict()).score(outlier)[0] > 0.6


# ---------- API ----------
def test_profile_and_adaptive_endpoints() -> None:
    h = guest()
    empty = client.get("/profile?game=tictactoe", headers=h).json()
    assert empty["games"] == 0 and empty["pending"] == 0
    start = client.get("/profile/adaptive?game=connect4", headers=h).json()
    assert start["challenge"] == fuzzy.DEFAULT_CHALLENGE and start["games_used"] == 0
    body = {"agent": "search", "label": "Search AI · adaptive 50", "human_mark": 1,
            "moves": [{"cell": c, "by": b} for b, c in TTT_WIN]}
    for _ in range(3):
        assert client.post("/history/tictactoe", json=body, headers=h).status_code == 200
    prof = client.get("/profile?game=tictactoe", headers=h).json()
    assert prof["games"] == 3 and prof["features"]["score"] == 1.0
    assert prof["markov"]["next_opening"] == 0  # this player always opens in the corner
    if prof["trained"]:
        assert "cluster" in prof["style"] and len(prof["anomalies"]) == 3
    adaptive = client.get("/profile/adaptive?game=tictactoe", headers=h).json()
    assert adaptive["games_used"] == 3 and adaptive["challenge"] > fuzzy.DEFAULT_CHALLENGE  # three quick wins
    assert client.get("/profile?game=chess", headers=h).status_code == 422


def test_adaptive_level_moves() -> None:
    ttt = client.post("/games/tictactoe/move", json={"board": [1, 0, 0, 0, 0, 0, 0, 0, 0], "level": "adaptive", "challenge": 90})
    assert ttt.status_code == 200 and ttt.json()["move"] in range(1, 9)
    c4 = client.post("/games/connect4/move", json={"moves": [3], "level": "adaptive", "challenge": 10})
    assert c4.status_code == 200 and c4.json()["depth"] <= 2
    bad = client.post("/games/connect4/move", json={"moves": [3], "level": "adaptive", "challenge": 150})
    assert bad.status_code == 422

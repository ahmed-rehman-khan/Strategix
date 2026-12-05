import random

from fastapi.testclient import TestClient

from app.domain.agents.connect4_eval import STATES, HybridEval, LearnedEval, features, load_evaluator, load_spec
from app.domain.agents.connect4_search import C4Agent, evaluate
from app.domain.games.connect4 import ConnectFour, from_moves
from app.main import app

client = TestClient(app)
game = ConnectFour()


def test_ml_report_compares_the_course_models_honestly() -> None:
    r = client.get("/ml/connect4/report").json()
    assert r["dataset"]["rows"] == 67557 and r["dataset"]["missing_values"] == 0 and r["split"]["test"] + r["split"]["train"] == 67557
    names = " ".join(m["name"] for m in r["models"])
    for needed in ("Majority", "Naive Bayes", "Decision Tree", "Nearest Neighbours", "Logistic Regression"):
        assert needed in names
    baseline = next(m for m in r["models"] if m["name"] == "Majority class")["test_acc"]
    best = max(m["test_acc"] for m in r["models"])
    assert best > baseline + 0.05  # real learning, not just the majority class
    assert len(r["pca"]["points"]) == 1500 and len(r["curves"]["tree"]) == 30


def test_learned_evaluation_predicts_outcomes_better_but_is_reported_honestly() -> None:
    spec = client.get("/ml/connect4/evaluation").json()
    assert len(spec["weights"]) == len(STATES) + 14 and len(spec["feature_names"]) == len(spec["weights"])
    t = spec["training"]
    assert t["uci_test_sign_accuracy"] > t["hand_written_sign_accuracy"] + 0.05
    assert [b["depth"] for b in spec["benchmark"]] == [2, 3, 4, 5] and spec["findings"]
    for b in spec["benchmark"]:
        assert b["hybrid"]["games"] == b["hybrid"]["new_wins"] + b["hybrid"]["draws"] + b["hybrid"]["hand_wins"]


def test_learned_evaluation_is_antisymmetric_and_plays_legally() -> None:
    spec = load_spec()
    learned = LearnedEval(spec["weights"], spec["bias"], spec["scale"])
    first, second = 0b1 << 3 | 0b1 << 17, 0b1 << 10 | 0b1 << 24  # two discs each: the first player is to move
    assert learned(first, second) == learned.first_player_value(first, second)
    assert learned(second | 1 << 31, first) == -learned.first_player_value(first, second | 1 << 31)  # odd disc count: negated
    assert len(features(first, second)) == len(spec["weights"])
    agent = C4Agent(depth=2, evaluator=load_evaluator(), rng=random.Random(1))
    assert agent.choose_move(game, from_moves([0, 6, 1, 6, 2, 5])) == 3  # still takes an immediate win
    assert isinstance(load_evaluator(), HybridEval) and abs(load_evaluator()(first, second) - evaluate(first, second)) < 1000


def test_api_can_use_the_learned_evaluation() -> None:
    res = client.post("/games/connect4/move", json={"moves": [3, 3, 2], "level": "easy", "evaluation": "learned"})
    assert res.status_code == 200 and 0 <= res.json()["move"] <= 6

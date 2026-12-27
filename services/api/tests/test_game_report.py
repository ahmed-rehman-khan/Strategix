from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.application import coach as coach_app
from app.domain.analysis.review import review
from app.domain.coach.game_report import check_report, report_facts, write_report
from app.domain.coach.llm_coach import ChatFailed
from app.main import app
from tests.test_llm_coach import scripted

client = TestClient(app)
OPPONENT = "Search AI · hard"
GOOD = ("You lost a close game in 6 moves. Your accuracy was 71.2% against the AI's 100.0%. The turning point was move 5, "
        "where you played the left square; the bottom-left square was the move to find, and your chance fell from 50% to 0%.")


def blunder_game() -> dict[str, Any]:
    """Tic-Tac-Toe: the player (X) ignores the threat on the bottom-left square at move 5 and O wins there."""
    cells = [0, 4, 1, 2, 3, 6]
    return {"result": "loss", **review("tictactoe", [("human" if i % 2 == 0 else "ai", c) for i, c in enumerate(cells)])}


def test_facts_name_the_turning_point_and_its_moves() -> None:
    facts, named = report_facts("tictactoe", blunder_game(), OPPONENT)
    text = "\n".join(facts)
    assert "The player lost after 6 moves" in text and "71.2%" in text
    assert "They came at move 5 (blunder)." in text and "After move" not in text  # the blunder was the player's last move
    assert "Move 5, the player's blunder: the player played the left square" in text and "fell from 50% to 0%" in text and "the bottom-left square" in text and named == {"the left square", "the bottom-left square"}


def test_grounded_report_is_accepted() -> None:
    chat = scripted({"content": GOOD})
    r = write_report("tictactoe", blunder_game(), OPPONENT, chat)
    assert r["source"] == "llm" and r["text"] == GOOD and r["model"] == "fake-1"
    assert chat.sent[0][1] is None  # one call, no tools: a report needs nothing beyond the facts
    assert "Board" not in chat.sent[0][0][1]["content"]


@pytest.mark.parametrize("text, problem", [
    ("You lost, but your accuracy was 85%. Watch move 5.", "numbers"),
    ("You lost. At move 5 the centre was the move to find.", "named moves"),
    ("You lost after missing a three in a row at move 5.", "threats"),
    ("You won this one. Move 5 was the key moment.", "contradicted"),
    ("**Summary**: you lost at move 5.", "markdown"),
    ("", "empty"),
    ("You lost after move 5 despite a few later mistakes.", "without a move number"),
    ("You lost. The bottom-left square at move 5 would have kept your chances much higher.", "no number behind it"),
])
def test_ungrounded_reports_fall_back_to_the_template(text: str, problem: str) -> None:
    r = write_report("tictactoe", blunder_game(), OPPONENT, scripted({"content": text}, {"content": text}))  # the rewrite fails too
    assert r["source"] == "template" and any(problem in p for p in r["problems"])
    assert r["text"].startswith(f"You lost against {OPPONENT} after 6 moves, with 71.2% accuracy") and "move 5" in r["text"]


def test_facts_say_when_the_errors_stopped() -> None:
    mv = lambda ply, by, label: {"ply": ply, "by": by, "cell": 0, "best": 0, "label": label, "loss": 0.0, "p_before": 0.5, "p_after": 0.5}  # noqa: E731
    moves = [mv(0, "human", "mistake"), mv(1, "ai", "best"), mv(2, "human", "best"), mv(3, "ai", "best"), mv(4, "human", "forced")]
    side = {"accuracy": 80.0, "counts": {"mistake": 1}}
    facts, _ = report_facts("connect4", {"result": "draw", "moves": moves, "summary": {"human": side, "ai": side}, "critical": []}, OPPONENT)
    assert "They came at move 1 (mistake)." in facts and "The player's last error was move 1. From move 3 on, every move by the player was rated best, good or forced." in facts


def test_reports_stored_under_older_rules_are_written_again(monkeypatch: pytest.MonkeyPatch) -> None:
    game_id, h = save_blunder_game()
    monkeypatch.setattr(coach_app.llm, "configured", lambda: ["fake"])
    monkeypatch.setattr(coach_app, "_chat", scripted({"content": GOOD}, {"content": GOOD}))
    client.post(f"/history/{game_id}/report", headers=h)
    monkeypatch.setattr(coach_app, "VERSION", 99)
    assert "report" not in client.get(f"/history/{game_id}/analysis", headers=h).json()
    assert not client.post(f"/history/{game_id}/report", headers=h).json()["cached"]


def test_ai_errors_are_kept_apart_from_the_players() -> None:
    mv = lambda ply, by, label, b, a: {"ply": ply, "by": by, "cell": 2, "best": 3, "label": label, "loss": 0.3, "p_before": b, "p_after": a}  # noqa: E731
    moves = [mv(0, "human", "best", 0.5, 0.5), mv(1, "ai", "mistake", 0.5, 0.8), mv(2, "human", "best", 0.8, 0.8)]
    side = {"accuracy": 90.0, "counts": {}}
    facts, _ = report_facts("connect4", {"result": "win", "moves": moves, "summary": {"human": side, "ai": side}, "critical": [1]}, OPPONENT)
    line = next(f for f in facts if f.startswith("Move 2"))
    assert "the AI's mistake (not the player's)" in line and "rose from 50% to 80%" in line
    assert "The player made no inaccuracies, mistakes or blunders." in facts


def test_time_words_next_to_a_move_number_pass() -> None:
    facts, named = report_facts("tictactoe", blunder_game(), OPPONENT)
    assert check_report("tictactoe", "You lost. Earlier, at move 5, the bottom-left square was the move to find.", facts, named, "loss") == []
    assert check_report("tictactoe", "You lost after an early slip at move 5.", facts, named, "loss") == []
    assert check_report("tictactoe", "You lost after an early slip, which cost the game.", facts, named, "loss")
    assert check_report("tictactoe", "Your chance was 50% after move 5 and despite a few later mistakes.", facts, named, "loss")


def test_a_rejected_draft_is_rewritten_once_with_the_reasons() -> None:
    chat = scripted({"content": "You lost after an early slip."}, {"content": GOOD})
    r = write_report("tictactoe", blunder_game(), OPPONENT, chat)
    assert r["source"] == "llm" and r["text"] == GOOD and r["attempts"] == 2
    assert "without a move number" in r["rejected"][0][0]
    feedback = chat.sent[1][0][-1]["content"]
    assert feedback.startswith("That report was rejected by the fact check") and "early" in feedback


def test_provider_failure_on_the_rewrite_keeps_the_first_reasons() -> None:
    sent = []

    def flaky(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        sent.append(1)
        if len(sent) > 1:
            raise ChatFailed("rate limited")
        return {"content": "You won!", "provider": "fake", "model": "fake-1"}
    r = write_report("tictactoe", blunder_game(), OPPONENT, flaky)
    assert r["source"] == "template" and any("contradicted" in p for p in r["problems"]) and r["attempts"] == 1


def test_turning_point_is_the_biggest_swing_toward_the_result() -> None:
    facts, named = report_facts("tictactoe", blunder_game(), OPPONENT)
    assert any(f.startswith("The turning point (the biggest swing toward the final result) was move 5, the player's move") for f in facts)
    assert check_report("tictactoe", "You lost. Move 3 was decisive.", facts, named, "loss", turning=4)
    assert check_report("tictactoe", "You lost. The turning point was move 5.", facts, named, "loss", turning=4) == []
    assert check_report("tictactoe", "You lost. The turning point was move 5.", facts, named, "loss", turning=None)


def test_numbers_match_by_value() -> None:
    facts, named = report_facts("tictactoe", blunder_game(), OPPONENT)
    assert check_report("tictactoe", "You lost; the AI played at 100% accuracy.", facts, named, "loss") == []


def test_provider_failure_gives_the_template() -> None:
    def down(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        raise ChatFailed("all providers are resting")
    r = write_report("tictactoe", blunder_game(), OPPONENT, down)
    assert r["source"] == "template" and "resting" in r["note"] and r["problems"] == []


def save_blunder_game() -> tuple[str, dict[str, str]]:
    h = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    moves = [{"cell": c, "by": "human" if i % 2 == 0 else "ai"} for i, c in enumerate([0, 4, 1, 2, 3, 6])]
    saved = client.post("/history/tictactoe", json={"agent": "search", "label": OPPONENT, "human_mark": 1, "moves": moves}, headers=h).json()
    return saved["id"], h


def test_report_endpoint_stores_a_model_report_once(monkeypatch: pytest.MonkeyPatch) -> None:
    game_id, h = save_blunder_game()
    chat = scripted({"content": GOOD})
    monkeypatch.setattr(coach_app.llm, "configured", lambda: ["fake"])
    monkeypatch.setattr(coach_app, "_chat", chat)
    first = client.post(f"/history/{game_id}/report", headers=h).json()
    assert first["source"] == "llm" and not first["cached"]
    again = client.post(f"/history/{game_id}/report", headers=h).json()
    assert again["cached"] and again["text"] == GOOD and len(chat.sent) == 1  # stored with the analysis: no second call
    assert client.get(f"/history/{game_id}/analysis", headers=h).json()["report"]["text"] == GOOD
    other = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    assert client.post(f"/history/{game_id}/report", headers=other).status_code == 404


def test_report_endpoint_without_a_model_gives_the_template_and_stores_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    game_id, h = save_blunder_game()
    monkeypatch.setattr(coach_app.llm, "configured", lambda: [])
    r = client.post(f"/history/{game_id}/report", headers=h).json()
    assert r["source"] == "template" and "No language model" in r["note"]
    assert "report" not in client.get(f"/history/{game_id}/analysis", headers=h).json()

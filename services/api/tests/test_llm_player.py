import random
from typing import Any

from fastapi.testclient import TestClient

from app.domain.arena.llm_player import MAX_TRIES, LLMPlayer, board_text, play_game, prompt, read_move, summarise
from app.infrastructure.db import SessionLocal
from app.infrastructure.models import Experiment
from app.main import app
from app.training.llm_player import OutOfCalls, paced_chat, run

client = TestClient(app)


def replies(*texts: str) -> Any:
    """A fake model that answers with the given texts in turn, then repeats the last one."""
    sent: list[list[dict[str, Any]]] = []

    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        sent.append(messages)
        return {"content": texts[min(len(sent), len(texts)) - 1], "provider": "fake", "model": "fake-1"}
    chat.sent = sent  # type: ignore[attr-defined]
    return chat


def first_legal(kind: str) -> Any:
    """A fake model that always names the lowest legal move, read from the prompt's list of legal moves."""
    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        legal = messages[1]["content"].split("Legal moves: ")[1].split(",")[0].strip(" .")
        return {"content": f"MOVE: {legal}", "provider": "fake", "model": "fake-1"}
    return chat


def test_boards_are_drawn_as_text() -> None:
    assert board_text("tictactoe", [4, 0]).splitlines()[:3] == ["O . .", ". X .", ". . ."]
    c4 = board_text("connect4", [3, 3, 2]).splitlines()
    assert c4[5] == ". . X X . . ." and c4[4] == ". . . O . . ." and c4[6] == "1 2 3 4 5 6 7"


def test_moves_are_read_from_the_last_move_line() -> None:
    assert read_move("tictactoe", "I could try top.\nMOVE: center") == (4, "")
    assert read_move("connect4", "MOVE: column 4") == (3, "")
    assert read_move("connect4", "MOVE: 9")[0] is None and read_move("tictactoe", "the centre")[1] == "no MOVE line"


def test_only_the_second_condition_lists_the_legal_moves() -> None:
    assert "Legal moves" not in prompt("connect4", [3], "board")[1]["content"]
    assert "Legal moves: 1, 2, 3, 4, 5, 6, 7." in prompt("connect4", [3], "board+legal")[1]["content"]


def test_an_illegal_reply_is_sent_back_and_counted() -> None:
    chat = replies("MOVE: centre", "MOVE: top-left")  # the centre is taken
    player = LLMPlayer("tictactoe", chat, "board", random.Random(0))
    assert player.choose([4]) == 0
    assert "That move was rejected: the centre square is not legal here" in chat.sent[1][-1]["content"]
    s = summarise(player.log)
    assert s["first_try_illegal"] == 1 and s["illegal_replies"] == 1 and s["forfeits"] == 0 and player.examples


def test_a_move_is_forfeited_after_repeated_failures() -> None:
    player = LLMPlayer("connect4", replies("I am not sure."), "board", random.Random(0))
    assert player.choose([]) in range(7)
    assert player.log[0].forfeited and player.log[0].tries == MAX_TRIES


def test_games_finish_and_are_scored_from_the_models_side() -> None:
    player = LLMPlayer("tictactoe", first_legal("tictactoe"), "board+legal", random.Random(0))
    moves, result = play_game("tictactoe", player, lambda ms: [c for c in range(9) if c not in ms][-1], llm_first=True)
    assert moves[:2] == [0, 8] and result in ("win", "draw", "loss")


def test_the_run_cap_stops_cleanly_and_keeps_finished_games() -> None:
    chat, used = paced_chat(lambda m, t: {"content": "MOVE: " + m[1]["content"].split("Legal moves: ")[1].split(",")[0].strip(" .")} if "Legal" in m[1]["content"] else {"content": "MOVE: 1"}, max_calls=40, pace=0)
    data = run(chat, {"tictactoe": 2}, log=lambda *_: None)
    assert used["calls"] == 40 and "cap of 40" in data["stopped_early"]
    assert data["rows"] and all(r["game"] == "tictactoe" for r in data["rows"])
    assert {b["opponent"] for b in data["baseline"]} == {"Random", "Search AI · Hard"}
    assert all(b["first_try_illegal_rate"] == 0.0 for b in data["baseline"])
    assert all(e["game"] == "tictactoe" for e in data["examples"]) and len(data["examples"]) <= 4 and all(not e["cut"] for e in data["examples"])


def test_out_of_calls_is_raised_at_the_cap() -> None:
    chat, _ = paced_chat(replies("MOVE: 1"), max_calls=1, pace=0)
    chat([], None)
    try:
        chat([], None)
        raise AssertionError("expected OutOfCalls")
    except OutOfCalls:
        pass


def test_the_endpoint_serves_the_latest_run() -> None:
    with SessionLocal() as db:
        db.add(Experiment(kind="llm-player", data={"rows": [], "baseline": [], "examples": [], "stopped_early": "", "calls": 3}))
        db.commit()
    body = client.get("/arena/experiments/llm-player").json()
    assert body["created_at"] and body["calls"] == 3

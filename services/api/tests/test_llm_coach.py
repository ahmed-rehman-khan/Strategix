import json
import urllib.error
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain.coach.llm_coach import ChatFailed, check_text, explain, mentioned, parse_move
from app.infrastructure import llm
from app.main import app

client = TestClient(app)
BLOCK = [0, 4, 1]  # X threatens the top-right square; O (the player) must block it


def scripted(*replies: dict[str, Any]) -> Any:
    """A fake model that returns the given replies in order and records what it was sent."""
    sent: list[Any] = []

    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        sent.append((json.loads(json.dumps(messages)), tools))
        return {**replies[len(sent) - 1], "provider": "fake", "model": "fake-1"}

    chat.sent = sent  # type: ignore[attr-defined]
    return chat


def call(name: str, args: dict[str, Any], i: int = 0) -> dict[str, Any]:
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_move_names_are_parsed_and_found() -> None:
    assert parse_move("tictactoe", "the top-left square") == 0 and parse_move("tictactoe", "center") == 4
    assert parse_move("connect4", "column 4") == 3 and parse_move("connect4", "column 9") is None
    assert mentioned("tictactoe", "Take the centre, not the left square; on the left you are fine.") == {4, 3}
    assert mentioned("connect4", "Play column 4; columns 3 and 5 are weaker.") == {3, 2, 4}
    assert mentioned("connect4", "Try column 8.") is None


def test_grounded_reply_with_a_tool_call_is_accepted() -> None:
    chat = scripted(call("check_move", {"move": "the bottom square"}), {"content": "Block now: play the top-right square, or X wins on the top row."})
    out = explain("tictactoe", BLOCK, human_first=False, chat=chat)
    assert out["source"] == "llm" and out["hint"] == 2 and out["model"] == "fake-1"
    assert out["steps"][0]["result"]["move"] == "the bottom square"
    facts = chat.sent[0][0][1]["content"]
    assert "Engine's suggested move: the top-right square" in facts and "Board" not in facts  # the model gets facts, not a board to misread
    assert chat.sent[0][1] is not None  # tools offered


def test_illegal_tool_argument_goes_back_to_the_model_as_an_error() -> None:
    chat = scripted(call("check_move", {"move": "top-left"}), {"content": "Block at the top-right square before anything else."})
    out = explain("tictactoe", BLOCK, human_first=False, chat=chat)
    assert "not a legal move" in out["steps"][0]["result"]["error"] and out["source"] == "llm"


@pytest.mark.parametrize("text, problem", [
    ("Play the bottom-left square, it is strong.", "did not name the suggested move"),
    ("Block the top-right square, then take the bottom-left square.", "named moves it had not checked"),
    ("", "empty reply"),
    ("- Block the top-right square.", "used markdown"),
])
def test_ungrounded_text_falls_back_to_the_rule_coach(text: str, problem: str) -> None:
    out = explain("tictactoe", BLOCK, human_first=False, chat=scripted({"content": text}))
    assert out["source"] == "template" and any(problem in p for p in out["problems"])
    assert "Block it" in out["text"]


def test_provider_failure_falls_back_and_check_text_passes_clean_text() -> None:
    def broken(messages: Any, tools: Any) -> dict[str, Any]:
        raise ChatFailed("groq: HTTP 503")
    out = explain("connect4", [3, 3, 2], human_first=False, chat=broken)
    assert out["source"] == "template" and "HTTP 503" in out["note"]
    assert check_text("connect4", "Play column 5.", 4, {4}) == []


def test_provider_chain_skips_a_rate_limited_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "k1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k2")
    monkeypatch.setenv("LLM_DAILY_LIMIT", "10")
    monkeypatch.setattr(llm, "_resting", {})
    monkeypatch.setattr(llm, "_used", {})
    from app.infrastructure.db import SessionLocal
    from app.infrastructure.models import Event
    with SessionLocal() as db:  # start the day's count from zero
        db.query(Event).filter(Event.kind == "llm_call").delete()
        db.commit()
    tried: list[str] = []

    def send(p: llm.Provider, body: dict[str, Any]) -> dict[str, Any]:
        tried.append(p.name)
        if p.name == "groq":
            raise urllib.error.HTTPError(p.url, 429, "busy", {"retry-after": "30"}, None)  # type: ignore[arg-type]
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}

    monkeypatch.setattr(llm, "_send", send)
    assert llm.chat([{"role": "user", "content": "hi"}])["provider"] == "openrouter"
    assert llm.chat([{"role": "user", "content": "hi"}])["provider"] == "openrouter"
    assert tried == ["groq", "openrouter", "openrouter"]  # groq rests after its 429
    assert llm.status()["used_today"] == 3 and "k1" not in json.dumps(llm.status())

    monkeypatch.setenv("LLM_DAILY_LIMIT", "3")
    with pytest.raises(llm.LLMUnavailable):
        llm.chat([{"role": "user", "content": "hi"}])


def test_explain_endpoint_without_a_key_uses_the_rule_coach(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    res = client.post("/coach/explain", json={"game": "tictactoe", "moves": BLOCK, "human_first": False}).json()
    assert res["source"] == "template" and res["hint"] == 2 and "configured" in res["note"]
    assert client.get("/coach/status").json()["enabled"] is False
    assert client.post("/coach/explain", json={"game": "tictactoe", "moves": [4], "human_first": True}).status_code == 422


def test_invented_threats_are_rejected_when_no_tool_found_any() -> None:
    out = explain("tictactoe", [], human_first=True, chat=scripted({"content": "Take the top-left square; the bottom row is already three in a row."}))
    assert out["source"] == "template" and any("described threats" in p for p in out["problems"])
    ok = explain("tictactoe", [], human_first=True, chat=scripted({"content": "Take the top-left square: a corner is part of three lines."}))
    assert ok["source"] == "llm"

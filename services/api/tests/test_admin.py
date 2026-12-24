import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.application import coach as coach_app
from app.application import health as health_app
from app.infrastructure import llm
from app.main import app
from app.training.history import FILES, MODELS, load, summarise

client = TestClient(app)


def account(monkeypatch: pytest.MonkeyPatch, admin: bool) -> dict[str, str]:
    guest = client.post("/auth/guest").json()["token"]
    email = f"{uuid.uuid4().hex[:8]}@example.com"
    token = client.post("/auth/register", json={"username": f"ada{uuid.uuid4().hex[:6]}", "email": email, "password": "correct horse 1"},
                        headers={"Authorization": f"Bearer {guest}"}).json()["token"]
    if admin:
        monkeypatch.setenv("ADMIN_EMAILS", f"someone@else.org, {email.upper()}")
    return {"Authorization": f"Bearer {token}"}


def test_only_listed_accounts_are_admins(monkeypatch: pytest.MonkeyPatch) -> None:
    guest = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    monkeypatch.setenv("ADMIN_EMAILS", "")
    assert client.get("/admin/health", headers=guest).status_code == 403
    plain = account(monkeypatch, admin=False)
    assert client.get("/admin/health", headers=plain).status_code == 403 and client.get("/auth/me", headers=plain).json()["is_admin"] is False
    admin = account(monkeypatch, admin=True)
    assert client.get("/auth/me", headers=admin).json()["is_admin"] is True  # matched case-insensitively
    assert client.get("/admin/health").status_code == 401


def test_health_checks_every_part(monkeypatch: pytest.MonkeyPatch) -> None:
    h = client.get("/admin/health", headers=account(monkeypatch, admin=True)).json()
    by = {c["name"]: c for c in h["checks"]}
    assert set(by) == {"API", "Database", "Language models", "Engines", "Coaches", "ML models"}
    assert by["Database"]["status"] == "ok" and by["Engines"]["status"] in ("ok", "warn")
    assert all(a["legal"] for a in by["Engines"]["agents"]) and all(r["legal"] for r in by["Coaches"]["rule_coach"])
    assert by["ML models"]["status"] == "ok" and all(m["runs_recorded"] >= 1 for m in by["ML models"]["models"])
    assert "key" not in str(by["Language models"]).lower().replace("no key set (optional fallback)", "")  # never leaks a key


def test_a_provider_whose_last_call_failed_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "health", lambda: {"used_today": 3, "daily_limit": 80, "providers": [
        {"name": "groq", "model": "m", "configured": True, "resting_s": 0, "ok_at": "2026-12-24T01:00:00+00:00", "ok_ms": 900,
         "error_at": "2026-12-24T02:00:00+00:00", "error": "HTTP 500"},
        {"name": "openrouter", "model": "m2", "configured": False, "resting_s": 0}]})
    c = health_app._language_models()
    assert c["status"] == "warn" and c["providers"][0]["why"] == "last call failed (HTTP 500)" and c["providers"][1]["why"] == "no key set (optional fallback)" and c["providers"][1]["status"] == "off"


def test_coach_outcomes_are_recorded_and_summarised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(coach_app.llm, "configured", lambda: [])
    client.post("/coach/explain", json={"game": "tictactoe", "moves": [4], "human_first": False})
    h = client.get("/admin/health", headers=account(monkeypatch, admin=True)).json()
    coach = next(c for c in h["checks"] if c["name"] == "Coaches")["last_24h"]["coach"]
    assert coach["total"] >= 1 and coach["template"] >= 1
    assert any(reason.startswith("No AI explanation") for reason, _ in coach["reasons"])


def test_llm_test_reports_failure_without_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*a: Any, **k: Any) -> Any:
        raise llm.LLMUnavailable("No language model is configured.")
    monkeypatch.setattr(llm, "chat", down)
    r = client.post("/admin/llm-test", headers=account(monkeypatch, admin=True)).json()
    assert r["ok"] is False and "configured" in r["error"]


def test_training_log_matches_the_model_files() -> None:
    log = load()
    for model, name in FILES.items():
        current = summarise(model, json.loads((MODELS / name).read_text(encoding="utf-8")))
        latest = [e for e in log if e["model"] == model][-1]
        assert latest["trained_at"] == current["trained_at"] or current["trained_at"] is None

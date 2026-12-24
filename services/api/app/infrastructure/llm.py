"""Chat with a hosted language model through OpenAI-compatible endpoints, with a provider fallback chain.

Keys and model names come from the environment (GROQ_API_KEY, GROQ_MODEL, OPENROUTER_API_KEY, OPENROUTER_MODEL), so a
provider or model can be changed without touching code. A provider that answers "too many requests" is skipped for a
while. A daily budget (LLM_DAILY_LIMIT) keeps the free quota for the people who need it most.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from app.domain.coach.llm_coach import ChatFailed

TIMEOUT_S = 10.0


@dataclass(frozen=True)
class Provider:
    name: str
    url: str
    key_env: str
    model_env: str
    default_model: str

    @property
    def key(self) -> str:
        return os.environ.get(self.key_env, "").strip()

    @property
    def model(self) -> str:
        return os.environ.get(self.model_env, "").strip() or self.default_model


PROVIDERS = (
    Provider("groq", "https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b"),
    Provider("openrouter", "https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "openai/gpt-oss-20b:free"),
)


class LLMUnavailable(ChatFailed):
    """No provider could answer (none configured, all resting after rate limits, budget spent, or errors)."""


_lock = threading.Lock()
_resting: dict[str, float] = {}  # provider name -> time it may be tried again
_used: dict[str, int] = {}  # ISO date -> requests sent that day
_last: dict[str, dict[str, Any]] = {}  # provider name -> last success and last error, for the admin health page


def daily_limit() -> int:
    try:
        return max(0, int(os.environ.get("LLM_DAILY_LIMIT", "80")))
    except ValueError:
        return 80


def configured() -> list[Provider]:
    return [p for p in PROVIDERS if p.key]


def status() -> dict[str, Any]:
    today = date.today().isoformat()
    now = time.monotonic()
    return {
        "enabled": bool(configured()),
        "providers": [{"name": p.name, "model": p.model, "resting": _resting.get(p.name, 0) > now} for p in configured()],
        "used_today": _used.get(today, 0), "daily_limit": daily_limit(),
    }


def health() -> dict[str, Any]:
    """Admin view: every provider, configured or not, with its last success and last error. Never returns keys."""
    today = date.today().isoformat()
    now = time.monotonic()
    return {
        "providers": [{"name": p.name, "model": p.model, "configured": bool(p.key),
                       "resting_s": max(0, round(_resting.get(p.name, 0) - now)), **_last.get(p.name, {})} for p in PROVIDERS],
        "used_today": _used.get(today, 0), "daily_limit": daily_limit(),
    }


def _note(name: str, **fields: Any) -> None:
    with _lock:
        _last.setdefault(name, {}).update(fields)


def _take_budget() -> bool:
    today = date.today().isoformat()
    with _lock:
        for day in [d for d in _used if d != today]:
            del _used[day]
        if _used.get(today, 0) >= daily_limit():
            return False
        _used[today] = _used.get(today, 0) + 1
        return True


def _send(provider: Provider, body: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(
        provider.url, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {provider.key}", "Content-Type": "application/json", "User-Agent": "strategix-coach/1.0"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:  # noqa: S310 - fixed https URLs only
        return json.loads(res.read())  # type: ignore[no-any-return]


def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None, max_tokens: int = 1500) -> dict[str, Any]:
    """Send one chat request, trying each configured provider in order. Returns the reply message plus `provider`/`model`."""
    errors = []
    for p in configured():
        if _resting.get(p.name, 0) > time.monotonic():
            errors.append(f"{p.name}: resting after a rate limit")
            continue
        if not _take_budget():
            raise LLMUnavailable("The daily budget for AI explanations is used up.")
        body: dict[str, Any] = {"model": p.model, "messages": messages, "temperature": 0.3, "max_tokens": max_tokens}
        if tools:
            body["tools"] = tools
        if "gpt-oss" in p.model:
            body["reasoning_effort"] = "low"  # gpt-oss thinks before answering; thinking counts towards max_tokens
        t0 = time.perf_counter()
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            data = _send(p, body)
            message = {**data["choices"][0]["message"], "provider": p.name, "model": p.model}
            _note(p.name, ok_at=stamp, ok_ms=round((time.perf_counter() - t0) * 1000))
            return message
        except urllib.error.HTTPError as exc:
            _note(p.name, error_at=stamp, error=f"HTTP {exc.code}")
            if exc.code == 429:
                wait = exc.headers.get("retry-after") if exc.headers else None
                _resting[p.name] = time.monotonic() + (float(wait) if wait and wait.replace(".", "", 1).isdigit() else 60.0)
            errors.append(f"{p.name}: HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as exc:
            _note(p.name, error_at=stamp, error=type(exc).__name__)
            errors.append(f"{p.name}: {type(exc).__name__}")
    raise LLMUnavailable("; ".join(errors) or "No language model is configured.")

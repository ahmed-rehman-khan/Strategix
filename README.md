# Strategix

An intelligent game-playing platform: Tic-Tac-Toe, Connect Four and Chess against explainable, learning AI agents.

| Path | Purpose |
|---|---|
| `apps/web` | React + TypeScript frontend (deployed on Vercel) |
| `services/api` | FastAPI backend: `domain` (games, agents), `application`, `infrastructure`, `api` |
| `deploy` | Docker Compose stack for the VPS (API, PostgreSQL, own Caddy on port 8443) |

## Local development
```bash
# API
cd services/api && python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
ALLOWED_ORIGINS=http://localhost:5173 uvicorn app.main:app --reload --port 8080
pytest -q && ruff check .

# Web (second terminal)
cd apps/web && cp .env.example .env.local   # set VITE_API_URL=http://localhost:8080 for local
npm install && npm run dev
```

## Deploy
1. **VPS:** `cd deploy && cp .env.example .env`, fill it in, then `docker compose up -d --build`.
2. **Vercel:** import the repo, set Root Directory to `apps/web`, add `VITE_API_URL`.
3. Add the Vercel URL to `ALLOWED_ORIGINS` in `deploy/.env`, then `docker compose up -d`.

The stack is isolated: its own network, volumes and database, hard CPU/memory limits, and no host ports except 8443.

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.arena import router as arena_router
from app.api.auth import router as auth_router
from app.api.chess import router as chess_router
from app.api.connect4 import router as c4_router
from app.api.health import router as health_router
from app.api.history import router as history_router
from app.api.lab import router as lab_router
from app.api.ml import router as ml_router
from app.api.admin import router as admin_router
from app.api.agents import router as agents_router
from app.api.play import router as play_router
from app.api.rookie import router as rookie_router
from app.api.profile import router as profile_router
from app.infrastructure.db import init_db
from app.api.tictactoe import router as ttt_router


def create_app() -> FastAPI:
    init_db()
    app = FastAPI(title="Strategix API", version=__version__)
    origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(ttt_router)
    app.include_router(c4_router)
    app.include_router(chess_router)
    app.include_router(arena_router)
    app.include_router(auth_router)
    app.include_router(history_router)
    app.include_router(lab_router)
    app.include_router(ml_router)
    app.include_router(profile_router)
    app.include_router(agents_router)
    app.include_router(admin_router)
    app.include_router(play_router)
    app.include_router(rookie_router)
    return app


app = create_app()

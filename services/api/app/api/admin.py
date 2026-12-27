from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import admin_player
from app.application.analytics import analytics
from app.application.health import system_health, test_language_model
from app.infrastructure.db import get_db

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(admin_player)])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Every part of the system, checked now: API, database, language models, engines, coaches and ML models."""
    return system_health(db)


@router.post("/llm-test")
def llm_test() -> dict[str, Any]:
    """One real language-model call, to check the providers live. Spends one call of the daily budget."""
    return test_language_model()


@router.get("/analytics")
def usage(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Players, games, engine results by level, online play, AI feature use (last 14 days) and training history."""
    return analytics(db)

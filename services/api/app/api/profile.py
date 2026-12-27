from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import current_player
from app.application.achievements import achievements
from app.application.analysis import analyse_later
from app.application.profile import player_records
from app.domain.modelling.profile import adaptive, build_profile, model_report
from app.infrastructure.db import get_db
from app.infrastructure.models import Player

router = APIRouter(prefix="/profile", tags=["profile"])
GameId = Literal["tictactoe", "connect4"]
AdaptiveGame = Literal["tictactoe", "connect4", "chess"]


@router.get("/achievements")
def my_achievements(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return achievements(db, player)


@router.get("")
def profile(game: GameId, background: BackgroundTasks, player: Player = Depends(current_player),
            db: Session = Depends(get_db)) -> dict[str, Any]:
    """The player's style, habits, form and unusual games, computed from their analysed games."""
    records, pending = player_records(db, player.id, game)
    if pending:
        background.add_task(analyse_later, pending[-20:])
    return {**build_profile(game, records), "pending": len(pending)}


@router.get("/adaptive")
def adaptive_difficulty(game: AdaptiveGame, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The fuzzy controller's challenge for the player's next game, with every intermediate step."""
    records, _ = player_records(db, player.id, game)
    return adaptive(game, records)


@router.get("/models")
def models(game: GameId) -> dict[str, Any]:
    """How the population models were trained and how well they recover the simulated personas."""
    report = model_report(game)
    if report is None:
        raise HTTPException(404, "The player models for this game have not been trained yet.")
    return report

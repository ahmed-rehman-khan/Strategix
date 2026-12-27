import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/ml", tags=["machine-learning"])
MODELS = Path(__file__).resolve().parents[1] / "models"


def _read(name: str) -> dict[str, Any]:
    return json.loads((MODELS / name).read_text())  # type: ignore[no-any-return]


@router.get("/connect4/report")
def report() -> dict[str, Any]:
    """Results of the offline model comparison on the UCI Connect-4 dataset."""
    return _read("connect4_ml_report.json")


@router.get("/connect4/evaluation")
def evaluation() -> dict[str, Any]:
    """The learned evaluation function: its weights, how it was trained and how it played."""
    return _read("connect4_eval.json")


@router.get("/chess/evaluation")
def chess_evaluation() -> dict[str, Any]:
    """The chess evaluation's weights tuned from self-play games (Texel tuning), its error and its benchmark."""
    if not (MODELS / "chess_eval.json").exists():
        raise HTTPException(404, "The chess evaluation has not been trained yet.")
    return _read("chess_eval.json")

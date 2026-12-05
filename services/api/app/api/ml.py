import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/ml/connect4", tags=["machine-learning"])
MODELS = Path(__file__).resolve().parents[1] / "models"


def _read(name: str) -> dict[str, Any]:
    return json.loads((MODELS / name).read_text())  # type: ignore[no-any-return]


@router.get("/report")
def report() -> dict[str, Any]:
    """Results of the offline model comparison on the UCI Connect-4 dataset."""
    return _read("connect4_ml_report.json")


@router.get("/evaluation")
def evaluation() -> dict[str, Any]:
    """The learned evaluation function: its weights, how it was trained and how it played."""
    return _read("connect4_eval.json")

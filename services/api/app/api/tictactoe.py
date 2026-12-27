import json
import math
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.domain.coach.move_facts import move_facts
from app.domain.analysis.regression import fit_report
from app.domain.agents.minimax import MinimaxAgent
from app.domain.agents.qlearning import QAgent, load_model
from app.domain.agents.ttt_reflex import ReflexAgent
from app.domain.games.tictactoe import TicTacToe, TTTState, winner
from app.domain.modelling.fuzzy import DEFAULT_CHALLENGE, engine_settings

router = APIRouter(prefix="/games/tictactoe", tags=["tic-tac-toe"])

MODELS = Path(__file__).resolve().parents[1] / "models"
Level = Literal["easy", "medium", "hard", "adaptive"]
# depth = how far the search AI looks ahead; epsilon = chance it plays a random move on purpose.
LEVELS: dict[str, dict[str, float | int | None]] = {
    "easy": {"depth": 1, "epsilon": 0.5},
    "medium": {"depth": 3, "epsilon": 0.15},
    "hard": {"depth": None, "epsilon": 0.0},
}


class MoveRequest(BaseModel):
    board: list[int] = Field(min_length=9, max_length=9)
    agent: Literal["search", "reflex", "learner"] = "search"
    level: Level = "hard"  # used by the search agent
    challenge: float | None = Field(None, ge=0, le=100)  # used by the adaptive level (from /profile/adaptive)
    version: Literal["v1", "v2", "v3"] = "v3"  # used by the learning agent
    algorithm: Literal["minimax", "alphabeta"] = "alphabeta"


class MoveResponse(BaseModel):
    move: int
    value: float
    nodes: int
    time_ms: float
    scores: dict[int, float]
    reason: str
    facts: list[str] = []


def _parse_state(board: list[int]) -> TTTState:
    if any(v not in (0, 1, 2) for v in board):
        raise HTTPException(422, "Board cells must be 0 (empty), 1 (X) or 2 (O).")
    if board.count(1) - board.count(2) not in (0, 1):
        raise HTTPException(422, "Board is not a reachable position.")
    state = TTTState(tuple(board))
    if TicTacToe().is_terminal(state):
        raise HTTPException(422, "The game is already over.")
    return state


def _search_reason(state: TTTState, move: int, value: float, slipped: bool) -> str:
    """A short key describing why the search agent played this move."""
    if slipped:
        return "slip"
    mine = 1 if TicTacToe().to_play(state) == 0 else 2
    after = list(state.board)
    after[move] = mine
    if winner(tuple(after)) == mine:
        return "win"
    probe = list(state.board)
    probe[move] = 3 - mine
    if winner(tuple(probe)) == 3 - mine:
        return "block"
    return "forced_win" if value > 0 else "lost" if value < 0 else "solid"


def _as_moves(board: tuple[int, ...]) -> list[int]:
    """A move order that reaches this board (X and O alternate, X first); the facts only depend on the board."""
    xs, os = [i for i, v in enumerate(board) if v == 1], [i for i, v in enumerate(board) if v == 2]
    return [m for pair in zip(xs, [*os, None]) for m in pair if m is not None]


def _respond(agent: Any, move: int, reason: str, state: TTTState | None = None) -> MoveResponse:
    return MoveResponse(
        facts=move_facts("tictactoe", _as_moves(state.board), move) if state is not None else [],
        move=move,
        value=agent.value,
        nodes=agent.nodes,
        time_ms=round(agent.elapsed_ms, 2),
        scores=agent.scores,
        reason=reason,
    )


@router.post("/move", response_model=MoveResponse)
def choose_move(req: MoveRequest) -> MoveResponse:
    game, state = TicTacToe(), _parse_state(req.board)

    if req.agent == "reflex":
        reflex = ReflexAgent()
        return _respond(reflex, reflex.choose_move(game, state), reflex.reason, state)
    if req.agent == "learner":
        learner = QAgent(load_model()["versions"][req.version]["q"])
        return _respond(learner, learner.choose_move(game, state), "learned", state)

    cfg = engine_settings("tictactoe", req.challenge if req.challenge is not None else DEFAULT_CHALLENGE) \
        if req.level == "adaptive" else LEVELS[req.level]
    search: MinimaxAgent[TTTState, int] = MinimaxAgent(
        depth=cfg["depth"],  # type: ignore[arg-type]
        alpha_beta=req.algorithm == "alphabeta",
        epsilon=float(cfg["epsilon"] or 0),
    )
    move = search.choose_move(game, state)
    return _respond(search, move, _search_reason(state, move, search.value, search.slipped), state)


@router.get("/models")
def models() -> dict[str, Any]:
    """Training results for the learning agent: versions and the learning curve (no Q-tables)."""
    m = load_model()
    versions = [
        {"id": k, **{f: v[f] for f in ("episodes", "win_vs_random", "draw_vs_random", "loss_vs_random", "loss_vs_perfect")}}
        for k, v in m["versions"].items()
    ]
    return {"versions": versions, "curve": m["curve"]}


@router.get("/models/regression")
def regression(
    degree: int = Query(3, ge=1, le=5),
    metric: Literal["win_vs_random", "loss_vs_perfect"] = "win_vs_random",
) -> dict[str, Any]:
    """Polynomial regression of a learning-curve metric on log10(training games)."""
    curve = load_model()["curve"]
    x = [math.log10(p["episodes"]) for p in curve]
    y = [p[metric] for p in curve]
    table = [
        {k: v for k, v in fit_report(x, y, d, grid=0).items() if k != "fit"} for d in range(1, 6)
    ]
    best = min(table, key=lambda r: r["loo_rmse"])["degree"]
    return {"metric": metric, "x": x, "y": y, **fit_report(x, y, degree), "table": table, "best_degree": best}


class CompareRequest(BaseModel):
    board: list[int] = Field(min_length=9, max_length=9)


@router.post("/compare")
def compare(req: CompareRequest) -> dict[str, Any]:
    """Run plain minimax and alpha-beta on the same position and report the work each did."""
    state = _parse_state(req.board)
    if req.board.count(0) == 9:
        raise HTTPException(422, "Make at least one move first; the empty board is too large for plain minimax.")
    game, out = TicTacToe(), {}
    for name, pruning in (("minimax", False), ("alphabeta", True)):
        agent: MinimaxAgent[TTTState, int] = MinimaxAgent(alpha_beta=pruning)
        agent.choose_move(game, state)
        out[name] = {"nodes": agent.nodes, "ms": round(agent.elapsed_ms, 2), "value": agent.value}
    return {
        **out,
        "same_value": out["minimax"]["value"] == out["alphabeta"]["value"],
        "pruned": round(1 - out["alphabeta"]["nodes"] / out["minimax"]["nodes"], 4),
    }


@router.get("/benchmark")
def benchmark() -> list[dict[str, Any]]:
    """Pre-computed results of every agent against random and perfect play."""
    return json.loads((MODELS / "tictactoe_benchmark.json").read_text())  # type: ignore[no-any-return]

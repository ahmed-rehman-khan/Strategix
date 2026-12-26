"""Chess against the engine. The browser never needs the rules: every response carries the position, the legal
moves (with their notation) and the result, and every request is checked by replaying the moves on the server."""
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.agents.chess_search import MATE, ChessAgent
from app.domain.games.chess import Position, decode, to120, uci
from app.domain.modelling.fuzzy import DEFAULT_CHALLENGE, engine_settings

router = APIRouter(prefix="/games/chess", tags=["chess"])

Level = Literal["easy", "medium", "hard", "adaptive"]
MAX_PLIES = 600
LEVELS: dict[str, dict[str, Any]] = {
    "easy": {"depth": 1, "time_ms": None, "epsilon": 0.3, "jitter": 30},
    "medium": {"depth": 2, "time_ms": None, "epsilon": 0.08, "jitter": 15},
    "hard": {"depth": None, "time_ms": 2000, "epsilon": 0.0, "jitter": 5},
}
REASON_TEXT = {"checkmate": "Checkmate", "stalemate": "Stalemate", "material": "Draw: neither side can mate",
               "repetition": "Draw by threefold repetition", "fifty": "Draw by the fifty-move rule"}


class Moves(BaseModel):
    moves: list[int] = Field(default_factory=list, max_length=MAX_PLIES, description="Moves so far: from*64 + to + promotion*4096.")


class MoveRequest(Moves):
    level: Level = "medium"
    challenge: float | None = Field(None, ge=0, le=100)


def replay(moves: list[int]) -> Position:
    try:
        return Position.from_moves(moves)
    except ValueError as exc:
        raise HTTPException(422, "The move list is not a legal game.") from exc


def view(p: Position) -> dict[str, Any]:
    """Everything the board needs: pieces (a1 first, signed: white positive), whose turn, legal moves and result."""
    out = p.outcome()
    legal = [] if out else p.legal_moves()
    return {
        "board": p.board64(), "turn": p.turn, "fen": p.fen(), "check": p.in_check(),
        "legal": [{"move": m, "from": decode(m)[0], "to": decode(m)[1], "promo": decode(m)[2], "uci": uci(m), "san": p.san(m, legal)} for m in legal],
        "outcome": None if out is None else {"reason": out[0], "winner": out[1], "text": REASON_TEXT[out[0]]},
    }


@router.post("/position")
def position(req: Moves) -> dict[str, Any]:
    return view(replay(req.moves))


def _reason(before: Position, move: int, agent: ChessAgent) -> str:
    if agent.slipped:
        return "slip"
    if agent.value >= MATE - 100:
        return "forced_win"
    if agent.value <= -(MATE - 100):
        return "lost"
    _, to, promo = decode(move)
    if before.b[to120(to)] != 0:
        return "capture"
    if promo:
        return "promote"
    before.make(move)
    check = before.in_check()
    before.unmake()
    return "check" if check else "solid"


@router.post("/move")
def choose_move(req: MoveRequest) -> dict[str, Any]:
    p = replay(req.moves)
    if p.outcome():
        raise HTTPException(422, "The game is already over.")
    cfg = {**engine_settings("chess", req.challenge if req.challenge is not None else DEFAULT_CHALLENGE), "time_ms": None, "jitter": 20} \
        if req.level == "adaptive" else LEVELS[req.level]
    agent = ChessAgent(depth=cfg["depth"], time_ms=cfg["time_ms"], epsilon=float(cfg["epsilon"] or 0), jitter=cfg["jitter"])
    move = agent.best(p)
    san = p.san(move)
    reason = _reason(p, move, agent)
    p.make(move)
    return {"move": move, "san": san, "uci": uci(move), "value": agent.value, "depth": agent.reached, "nodes": agent.nodes,
            "time_ms": round(agent.elapsed_ms, 1), "reason": reason, "position": view(p)}


@router.post("/replay")
def replay_game(req: Moves) -> list[dict[str, Any]]:
    """The board after every move (index 0 is the start), with each move's notation, for History's replay."""
    p = replay([])
    frames: list[dict[str, Any]] = [{"board": p.board64(), "san": None, "check": False, "from": None, "to": None}]
    for m in req.moves:
        legal = p.legal_moves()
        if m not in legal:
            raise HTTPException(422, "The move list is not a legal game.")
        san = p.san(m, legal)
        p.make(m)
        frames.append({"board": p.board64(), "san": san, "check": p.in_check(), "from": decode(m)[0], "to": decode(m)[1]})
    return frames

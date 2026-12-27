"""Chess against the engine. The browser never needs the rules: every response carries the position, the legal
moves (with their notation) and the result, and every request is checked by replaying the moves on the server."""
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import client_id
from app.application.coach import chess_coach_explanation
from app.domain.agents.chess_book import opening_name
from app.domain.coach.chess_coach import advise_chess
from app.domain.agents.chess_compare import opinions
from app.domain.agents.chess_explain import describe
from app.domain.agents.chess_search import MATE, ChessAgent
from app.domain.games.chess import Position, decode, uci
from app.domain.modelling.fuzzy import DEFAULT_CHALLENGE, engine_settings

router = APIRouter(prefix="/games/chess", tags=["chess"])

Level = Literal["easy", "medium", "hard", "adaptive"]
MAX_PLIES = 600
LEVELS: dict[str, dict[str, Any]] = {
    "easy": {"depth": 1, "time_ms": None, "epsilon": 0.3, "jitter": 40, "book": False},
    "medium": {"depth": 3, "time_ms": None, "epsilon": 0.05, "jitter": 25, "book": True},
    "hard": {"depth": None, "time_ms": 2500, "epsilon": 0.0, "jitter": 8, "book": True},
}
CANDIDATE_WINDOW = 120  # root moves within 1.2 pawns of the best get exact scores, for the candidate list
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


def _reason(agent: ChessAgent, facts: list[str]) -> str:
    """A one-word category for the move (the facts carry the detail)."""
    if agent.opening:
        return "book"
    if agent.slipped:
        return "slip"
    if agent.value >= MATE - 1000:
        return "forced_win"
    if agent.value <= -(MATE - 1000):
        return "lost"
    return "search"


def _line_san(p: Position, line: list[int]) -> list[str]:
    """The expected continuation in notation (p is left unchanged)."""
    out = []
    for m in line:
        legal = p.legal_moves()
        if m not in legal:
            break
        out.append(p.san(m, legal))
        p.make(m)
    for _ in out:
        p.unmake()
    return out


def _candidates(p: Position, agent: ChessAgent, chosen: int) -> list[dict[str, Any]]:
    """The engine's best few moves with exact scores, best first, always including the move it played."""
    legal = p.legal_moves()
    exact = sorted((m for m in agent.scores if m in agent.exact_done), key=lambda m: -agent.scores[m])[:3]
    if chosen not in exact and chosen in agent.scores:
        exact.append(chosen)
    return [{"san": p.san(m, legal), "value": agent.scores[m], "played": m == chosen, "exact": m in agent.exact_done} for m in exact]


def _history_uci(p: Position) -> list[str]:
    return [uci(entry[0]) for entry in p._undo]


@router.post("/move")
def choose_move(req: MoveRequest) -> dict[str, Any]:
    p = replay(req.moves)
    if p.outcome():
        raise HTTPException(422, "The game is already over.")
    if req.level == "adaptive":
        fuzzy = engine_settings("chess", req.challenge if req.challenge is not None else DEFAULT_CHALLENGE)
        cfg = {"depth": fuzzy["depth"], "time_ms": None, "epsilon": float(fuzzy["epsilon"] or 0), "jitter": 25, "book": fuzzy["depth"] >= 3}
    else:
        cfg = LEVELS[req.level]
    agent = ChessAgent(depth=cfg["depth"], time_ms=cfg["time_ms"], epsilon=float(cfg["epsilon"] or 0), jitter=cfg["jitter"],
                       book=cfg["book"], window=CANDIDATE_WINDOW)
    move = agent.best(p)
    legal = p.legal_moves()
    san = p.san(move, legal)
    facts = describe(p, move)
    reason = _reason(agent, facts)
    line = [] if agent.slipped or agent.opening else _line_san(p, agent.pv)
    candidates = [] if agent.opening else _candidates(p, agent, move)
    p.make(move)
    return {"move": move, "san": san, "uci": uci(move), "value": agent.value, "depth": agent.reached, "nodes": agent.nodes,
            "time_ms": round(agent.elapsed_ms, 1), "reason": reason, "facts": facts, "line": line, "candidates": candidates,
            "opening": agent.opening or opening_name(_history_uci(p)), "position": view(p)}


@router.post("/compare")
def compare(req: Moves) -> dict[str, Any]:
    """How textbook algorithms would play the position: greedy, minimax and alpha-beta, with positions visited."""
    p = replay(req.moves)
    if p.outcome():
        raise HTTPException(422, "The game is already over.")
    legal = p.legal_moves()
    return {"opinions": [{"algorithm": o.algorithm, "san": p.san(o.move, legal), "move": o.move, "value": o.value,
                          "nodes": o.nodes, "time_ms": o.time_ms} for o in opinions(p)]}


@router.post("/coach")
def coach(req: Moves) -> dict[str, Any]:
    """The rule-based chess coach for the side to move: advice and the engine's suggested move, with its tool calls."""
    p = replay(req.moves)
    if p.outcome():
        raise HTTPException(422, "The game is already over.")
    return advise_chess(req.moves)


@router.post("/coach/explain")
def coach_explain(req: Moves, request: Request) -> dict[str, Any]:
    """The language-model chess coach, grounded in the rule coach's facts; falls back to them when no model is
    available or its text fails the checks."""
    p = replay(req.moves)
    if p.outcome():
        raise HTTPException(422, "The game is already over.")
    return chess_coach_explanation(req.moves, client_id(request))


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

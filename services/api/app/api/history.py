from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_id, current_player
from fastapi.responses import JSONResponse

from app.application.analysis import analyse_later, analyse_on_save_enabled, ensure_analysis, is_cached, progress_of
from app.application.coach import current_report, game_report
from app.domain.games.chess import Position
from app.domain.games.connect4 import ConnectFour
from app.domain.games.tictactoe import TicTacToe, winner
from app.infrastructure.db import get_db
from app.infrastructure.models import Game, Move, Player

router = APIRouter(prefix="/history", tags=["history"])


class MoveIn(BaseModel):
    cell: int = Field(ge=0, le=41)  # a cell (Tic-Tac-Toe) or a column (Connect Four); rules decide legality
    by: Literal["human", "ai"]
    value: float | None = None
    reason: str | None = Field(default=None, max_length=20)
    nodes: int = Field(default=0, ge=0)
    time_ms: float = Field(default=0, ge=0)
    scores: dict[str, float] | None = None


class RecordIn(BaseModel):
    agent: Literal["search", "reflex", "learner"]
    label: str = Field(max_length=60)
    human_mark: Literal[1, 2]
    moves: list[MoveIn] = Field(min_length=1, max_length=9)


class RecordC4(BaseModel):
    agent: Literal["search"]
    label: str = Field(max_length=60)
    human_mark: Literal[1, 2]
    moves: list[MoveIn] = Field(min_length=7, max_length=42)


class ChessMoveIn(MoveIn):
    cell: int = Field(ge=0, le=5 * 4096)  # from*64 + to + promotion*4096


class RecordChess(BaseModel):
    agent: Literal["search"]
    label: str = Field(max_length=60)
    human_mark: Literal[1, 2]  # 1 = the player had white
    moves: list[ChessMoveIn] = Field(min_length=1, max_length=600)
    resigned: bool = False  # the player gave up before the end


class SummaryOut(BaseModel):
    id: str
    game: str
    created_at: datetime
    agent: str
    label: str
    human_mark: int
    result: str
    moves: int


def _summary(g: Game) -> SummaryOut:
    return SummaryOut(id=g.id, game=g.game, created_at=g.created_at, agent=g.agent, label=g.label,
                      human_mark=g.human_mark, result=g.result, moves=len(g.moves))


@router.post("/tictactoe", response_model=SummaryOut)
def record(body: RecordIn, background: BackgroundTasks, player: Player = Depends(current_player),
           db: Session = Depends(get_db)) -> SummaryOut:
    """Store a finished game. The server replays it with the real rules, so it cannot be forged."""
    game, state = TicTacToe(), TicTacToe().initial_state()
    human_player = 0 if body.human_mark == 1 else 1
    for m in body.moves:
        expected = "human" if game.to_play(state) == human_player else "ai"
        if m.by != expected or m.cell not in game.legal_moves(state):
            raise HTTPException(422, "The move list is not a legal game.")
        state = game.apply(state, m.cell)
    if not game.is_terminal(state):
        raise HTTPException(422, "The game is not finished.")
    w = winner(state.board)
    result = "draw" if w == 0 else "win" if w == body.human_mark else "loss"
    stored = Game(player_id=player.id, game="tictactoe", agent=body.agent, label=body.label,
                  human_mark=body.human_mark, result=result,
                  moves=[Move(ply=i, **m.model_dump()) for i, m in enumerate(body.moves)])
    db.add(stored)
    db.commit()
    if analyse_on_save_enabled():
        background.add_task(analyse_later, stored.id)
    return _summary(stored)


@router.post("/connect4", response_model=SummaryOut)
def record_connect4(body: RecordC4, background: BackgroundTasks, player: Player = Depends(current_player),
                    db: Session = Depends(get_db)) -> SummaryOut:
    """Store a finished Connect Four game after replaying it with the real rules."""
    game, state = ConnectFour(), ConnectFour().initial_state()
    human_player = 0 if body.human_mark == 1 else 1
    for m in body.moves:
        expected = "human" if game.to_play(state) == human_player else "ai"
        if m.by != expected or m.cell not in game.legal_moves(state):
            raise HTTPException(422, "The move list is not a legal game.")
        state = game.apply(state, m.cell)
    if not game.is_terminal(state):
        raise HTTPException(422, "The game is not finished.")
    result = "draw" if not state.won else "win" if (state.moves - 1) % 2 == human_player else "loss"
    stored = Game(player_id=player.id, game="connect4", agent=body.agent, label=body.label,
                  human_mark=body.human_mark, result=result,
                  moves=[Move(ply=i, **m.model_dump()) for i, m in enumerate(body.moves)])
    db.add(stored)
    db.commit()
    if analyse_on_save_enabled():
        background.add_task(analyse_later, stored.id)
    return _summary(stored)


@router.post("/chess", response_model=SummaryOut)
def record_chess(body: RecordChess, background: BackgroundTasks, player: Player = Depends(current_player),
                 db: Session = Depends(get_db)) -> SummaryOut:
    """Store a chess game after replaying it with the real rules: finished, or resigned by the player."""
    p = Position.start()
    human_side = 0 if body.human_mark == 1 else 1
    for m in body.moves:
        expected = "human" if p.turn == human_side else "ai"
        if m.by != expected or m.cell not in p.legal_moves():
            raise HTTPException(422, "The move list is not a legal game.")
        p.make(m.cell)
    out = p.outcome()
    if out is None and not body.resigned:
        raise HTTPException(422, "The game is not finished.")
    result = "loss" if out is None else "draw" if out[1] is None else "win" if out[1] == human_side else "loss"
    stored = Game(player_id=player.id, game="chess", agent=body.agent, label=body.label, human_mark=body.human_mark, result=result,
                  moves=[Move(ply=i, **m.model_dump()) for i, m in enumerate(body.moves)])
    db.add(stored)
    db.commit()
    if analyse_on_save_enabled():
        background.add_task(analyse_later, stored.id)  # a chess review takes a while: start it straight away
    return _summary(stored)


@router.get("", response_model=list[SummaryOut])
def list_games(limit: int = 50, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> list[SummaryOut]:
    rows = db.scalars(select(Game).where(Game.player_id == player.id).order_by(Game.created_at.desc()).limit(min(limit, 200)))
    return [_summary(g) for g in rows]


@router.get("/decisions")
def decisions(limit: int = 300, game: str | None = None, player: Player = Depends(current_player),
              db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Every AI move the player has faced, newest first, with the position the AI saw before moving."""
    stmt = select(Game).where(Game.player_id == player.id, Game.agent != "online").order_by(Game.created_at.desc()).limit(100)
    out: list[dict[str, Any]] = []
    for g in db.scalars(stmt):
        if game and g.game != game:
            continue
        if g.game == "chess":
            out.extend(reversed(_chess_decisions(g)))
            continue
        board, columns, entries = [0] * 9, [], []
        for m in g.moves:
            if m.by == "ai":
                entries.append({
                    "id": f"{g.id}:{m.ply}", "game_id": g.id, "game": g.game, "label": g.label, "agent": g.agent,
                    "human_mark": g.human_mark, "when": g.created_at.isoformat(), "ply": m.ply, "cell": m.cell,
                    "value": m.value, "reason": m.reason, "nodes": m.nodes, "time_ms": m.time_ms, "scores": m.scores,
                    "before": board[:] if g.game == "tictactoe" else columns[:],
                })
            if g.game == "tictactoe":
                board[m.cell] = 1 if m.ply % 2 == 0 else 2
            else:
                columns.append(m.cell)
        out.extend(reversed(entries))
    return out[: min(limit, 500)]


def _chess_decisions(g: Game) -> list[dict[str, Any]]:
    """The engine's moves in one chess game, each with its notation and the board it saw (64 squares, a1 first)."""
    p, entries = Position.start(), []
    for m in g.moves:
        legal = p.legal_moves()
        if m.cell not in legal:
            break
        if m.by == "ai":
            entries.append({
                "id": f"{g.id}:{m.ply}", "game_id": g.id, "game": "chess", "label": g.label, "agent": g.agent,
                "human_mark": g.human_mark, "when": g.created_at.isoformat(), "ply": m.ply, "cell": m.cell,
                "value": m.value, "reason": m.reason, "nodes": m.nodes, "time_ms": m.time_ms, "scores": None,
                "before": p.board64(), "san": p.san(m.cell, legal),
            })
        p.make(m.cell)
    return entries


@router.get("/stats")
def stats(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    games = list(db.scalars(select(Game).where(Game.player_id == player.id, Game.agent != "online")))  # results against the AI
    def tally(rows: list[Game]) -> dict[str, int]:
        return {"games": len(rows), "wins": sum(g.result == "win" for g in rows),
                "draws": sum(g.result == "draw" for g in rows), "losses": sum(g.result == "loss" for g in rows)}
    labels = sorted({g.label for g in games})
    return {**tally(games), "by_agent": [{"label": lb, **tally([g for g in games if g.label == lb])} for lb in labels]}


@router.get("/{game_id}/analysis")
def game_analysis(game_id: str, background: BackgroundTasks, player: Player = Depends(current_player),
                  db: Session = Depends(get_db)) -> Any:
    """Post-game review of one of the player's games. Computed on first request, then cached. A chess review takes
    tens of seconds, so it runs in the background: until it is ready the answer is 202 with how far it has got."""
    g = db.get(Game, game_id)
    if g is None or g.player_id != player.id:
        raise HTTPException(404, "Game not found.")
    if g.game == "chess" and not is_cached(db, g.id):
        running = progress_of(g.id)
        if running is None:
            background.add_task(analyse_later, g.id)
            running = (0, len(g.moves) + 1)
        return JSONResponse({"status": "pending", "done": running[0], "total": running[1] or len(g.moves) + 1}, status_code=202)
    data = ensure_analysis(db, g)
    report = current_report(data)
    return {**{k: v for k, v in data.items() if k != "report"}, **({"report": report} if report else {})}


@router.post("/{game_id}/report")
def written_report(game_id: str, request: Request, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """A short written report on one of the player's games, by the language model from the engine's review, checked
    against the review's facts. Falls back to a plain template report built from the same facts."""
    g = db.get(Game, game_id)
    if g is None or g.player_id != player.id:
        raise HTTPException(404, "Game not found.")
    if g.game == "chess" and not is_cached(db, g.id):
        raise HTTPException(409, "The engine is still reviewing this game; the report can be written once the review is ready.")
    if g.agent == "online":
        raise HTTPException(409, "Written reports are for games against the AI; the move-by-move review works for online games.")
    return game_report(db, g, client_id(request))


@router.get("/{game_id}")
def game_detail(game_id: str, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    g = db.get(Game, game_id)
    if g is None or g.player_id != player.id:
        raise HTTPException(404, "Game not found.")
    return {
        **_summary(g).model_dump(mode="json"),
        "moves": [{"ply": m.ply, "by": m.by, "cell": m.cell, "value": m.value, "reason": m.reason,
                   "nodes": m.nodes, "time_ms": m.time_ms, "scores": m.scores} for m in g.moves],
    }

"""The coach's tools: small, exact functions over a position, each backed by the game rules or the engine.

The coach agent decides which tools to call and what to say; the tools are the only source of facts. The same
tools will serve the language-model coach later, so every tool has a name, a description and plain JSON output.
"""
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Literal

from app.domain.agents.connect4_search import C4Agent
from app.domain.agents.minimax import MinimaxAgent
from app.domain.analysis.review import C4_DEPTH, c4_prob, classify, ttt_prob
from app.domain.games.connect4 import C4State, ConnectFour, from_moves, wins_at
from app.domain.games.tictactoe import TicTacToe, TTTState, winner

GameKind = Literal["tictactoe", "connect4"]
CELL_NAMES = ("top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right")
LINE_DEPTH = 5  # plies searched for each step of a shown line in Connect Four (keeps a hint under a second or two)


def place(kind: GameKind, move: int) -> str:
    return f"the {CELL_NAMES[move]} square" if kind == "tictactoe" else f"column {move + 1}"


@dataclass(frozen=True)
class Position:
    kind: GameKind
    moves: tuple[int, ...]
    state: Any

    @staticmethod
    def build(kind: GameKind, moves: list[int]) -> "Position":
        """Rebuild a position from the moves played so far; raises ValueError for an illegal sequence."""
        if kind == "connect4":
            return Position(kind, tuple(moves), from_moves(moves))
        game, state = TicTacToe(), TTTState()
        for m in moves:
            if m not in game.legal_moves(state):
                raise ValueError("Illegal move sequence.")
            state = game.apply(state, m)
        return Position(kind, tuple(moves), state)

    @property
    def game(self) -> Any:
        return TicTacToe() if self.kind == "tictactoe" else ConnectFour()

    def legal(self) -> list[int]:
        return list(self.game.legal_moves(self.state))

    def over(self) -> bool:
        return bool(self.game.is_terminal(self.state))

    def play(self, move: int) -> "Position":
        return Position(self.kind, self.moves + (move,), self.game.apply(self.state, move))

    def back(self, plies: int) -> "Position":
        return Position.build(self.kind, list(self.moves[: len(self.moves) - plies]))


# ---------------------------------------------------------------- the tools

def legal_moves(pos: Position) -> list[int]:
    return pos.legal()


def winning_moves(pos: Position, side: Literal["me", "opponent"] = "me") -> list[int]:
    """Moves that win at once for the side to move ("me"), or that the opponent would win with if it were their turn."""
    if pos.kind == "tictactoe":
        st: TTTState = pos.state
        mark = 1 if TicTacToe().to_play(st) == 0 else 2
        if side == "opponent":
            mark = 3 - mark
        return [c for c in pos.legal() if winner(st.board[:c] + (mark,) + st.board[c + 1:]) == mark]
    c4: C4State = pos.state
    stones = c4.position if side == "me" else c4.position ^ c4.mask
    return [c for c in pos.legal() if wins_at(stones, c4.mask, c)]


def threats_after(pos: Position, move: int) -> list[int]:
    """After playing `move`, the places where the same player could win on their next turn."""
    after = pos.play(move)
    if after.over():
        return []
    return winning_moves(after, "opponent")  # after the move it is the opponent's turn, so "opponent" is the mover


def gives_away(pos: Position) -> list[int]:
    """Connect Four: columns where playing lets the opponent win straight on top of the new disc."""
    if pos.kind != "connect4":
        return []
    out = []
    for c in pos.legal():
        after = pos.play(c)
        if not after.over() and c in after.legal() and wins_at(after.state.position, after.state.mask, c):
            out.append(c)
    return out


@lru_cache(maxsize=256)  # the rule coach, the trace and the language-model coach often ask about the same position
def evaluate_moves(pos: Position) -> dict[str, Any]:
    """The engine's verdict on every legal move: value, chance of winning with best play after it, and its label."""
    if pos.kind == "tictactoe":
        engine: MinimaxAgent[TTTState, int] = MinimaxAgent()
        engine.choose_move(TicTacToe(), pos.state)
        values, prob, depth = dict(engine.scores), ttt_prob, None
    else:
        values, prob, depth = C4Agent().root_values(ConnectFour(), pos.state, C4_DEPTH), c4_prob, C4_DEPTH
    probs = {m: prob(v) for m, v in values.items()}
    best = max(values, key=lambda m: (probs[m], values[m]))
    moves = {
        m: {"value": round(values[m], 3), "p_win": round(probs[m], 3), "loss": round(probs[best] - probs[m], 3),
            "label": "forced" if len(values) == 1 else classify(probs[best] - probs[m], probs[m])}
        for m in values
    }
    return {"best": best, "p_win": round(probs[best], 3), "depth": depth, "moves": moves}


def best_line(pos: Position, plies: int = 4) -> list[int]:
    """The engine's principal line: its best move for each side in turn."""
    line, cur = [], pos
    for _ in range(plies):
        if cur.over():
            break
        if cur.kind == "tictactoe":
            engine: MinimaxAgent[TTTState, int] = MinimaxAgent()
            engine.choose_move(TicTacToe(), cur.state)
            move = max(cur.legal(), key=lambda m: (engine.scores[m], -m))
        else:
            values = C4Agent().root_values(ConnectFour(), cur.state, LINE_DEPTH)
            move = max(cur.legal(), key=lambda m: values[m])  # legal() is centre-first, so ties go to the centre
        line.append(move)
        cur = cur.play(move)
    return line


def review_move(pos: Position, move: int) -> dict[str, Any]:
    """How good `move` was in `pos`, judged like the post-game review."""
    ev = evaluate_moves(pos)
    return {"move": move, "best": ev["best"], **ev["moves"][move]}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    run: Callable[..., Any]


TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("legal_moves", "List the moves allowed by the rules.", legal_moves),
    Tool("winning_moves", "Find moves that win at once, for me or for the opponent.", winning_moves),
    Tool("threats_after", "After a move, list where the same player could win next turn.", threats_after),
    Tool("gives_away", "Connect Four: columns that let the opponent win straight on top.", gives_away),
    Tool("evaluate_moves", "Score every legal move with the engine (exact in Tic-Tac-Toe, 7 moves deep in Connect Four).", evaluate_moves),
    Tool("best_line", "The engine's best line for both sides from here.", best_line),
    Tool("review_move", "Judge a move already played, like the post-game review.", review_move),
)}


@dataclass
class Toolbox:
    """Runs tools for an agent and keeps a log of every call, so the agent's reasoning can be shown."""

    log: list[dict[str, Any]] = field(default_factory=list)

    def call(self, name: str, pos: Position, summary: Callable[[Any], str], **args: Any) -> Any:
        t0 = time.perf_counter()
        result = TOOLS[name].run(pos, **args)
        self.log.append({"tool": name, "args": {k: v for k, v in args.items()}, "result": summary(result),
                         "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return result

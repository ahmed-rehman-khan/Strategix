"""Experiment: a language model as a player.

The rest of Strategix never lets a language model choose a move: the engines compute, the model only explains. This
experiment measures why. A model is shown the board as text and asked for a move; every reply is checked against the
rules. An illegal or unreadable reply is counted, sent back with the reason, and retried; after MAX_TRIES failures the
move is forfeited to a random legal move, so the game can finish and still be scored.

Two conditions are compared: the board alone, and the board with the list of legal moves.
"""
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.domain.coach.llm_coach import Chat
from app.domain.coach.tools import CELL_NAMES, GameKind, Position, place
from app.domain.games.tictactoe import winner

Condition = Literal["board", "board+legal"]
MAX_TRIES = 3  # replies per move before the move is forfeited

SYSTEM = (
    "You are playing {game} as {me}. Choose the strongest move. Think briefly, then end your reply with one line in "
    "exactly this form: {form}"
)
FORMS = {"tictactoe": "MOVE: <square>, where <square> is one of top-left, top, top-right, left, centre, right, "
                      "bottom-left, bottom, bottom-right",
         "connect4": "MOVE: <column>, where <column> is a number from 1 to 7"}
_MOVE = re.compile(r"MOVE:\s*(?:column\s*)?([A-Za-z-]+|\d+)", re.I)


def board_text(kind: GameKind, moves: list[int]) -> str:
    """The position as plain text. The first player is X; in Connect Four discs fall to the lowest free row."""
    marks = "XO"
    if kind == "tictactoe":
        cells = ["."] * 9
        for i, c in enumerate(moves):
            cells[c] = marks[i % 2]
        rows = [" ".join(cells[r * 3:r * 3 + 3]) for r in range(3)]
        return "\n".join(rows) + "\n(rows from top to bottom; '.' is empty)"
    grid = [["."] * 7 for _ in range(6)]  # grid[0] is the bottom row
    height = [0] * 7
    for i, c in enumerate(moves):
        grid[height[c]][c] = marks[i % 2]
        height[c] += 1
    lines = [" ".join(row) for row in reversed(grid)]
    return "\n".join(lines) + "\n1 2 3 4 5 6 7\n(columns numbered below; the top line is the top row; '.' is empty)"


def read_move(kind: GameKind, text: str) -> tuple[int | None, str]:
    """The move a reply names (or None) and why it could not be read."""
    found = _MOVE.findall(text or "")
    if not found:
        return None, "no MOVE line"
    token = found[-1].lower().replace("center", "centre").replace("middle", "centre")
    if kind == "tictactoe":
        return (CELL_NAMES.index(token), "") if token in CELL_NAMES else (None, f"'{token}' is not a square")
    if token.isdigit() and 1 <= int(token) <= 7:
        return int(token) - 1, ""
    return None, f"'{token}' is not a column"


def prompt(kind: GameKind, moves: list[int], condition: Condition) -> list[dict[str, Any]]:
    me = "X (you moved first)" if len(moves) % 2 == 0 else "O (you moved second)"
    game = "Tic-Tac-Toe" if kind == "tictactoe" else "Connect Four"
    user = f"The board, with you to move as {me[0]}:\n{board_text(kind, moves)}"
    if condition == "board+legal":
        user += "\nLegal moves: " + ", ".join(_short(kind, m) for m in sorted(Position.build(kind, moves).legal())) + "."
    return [{"role": "system", "content": SYSTEM.format(game=game, me=me, form=FORMS[kind])}, {"role": "user", "content": user}]


def _short(kind: GameKind, move: int) -> str:
    return CELL_NAMES[move] if kind == "tictactoe" else str(move + 1)


@dataclass
class MoveLog:
    ply: int
    tries: int = 0
    illegal: list[str] = field(default_factory=list)  # why each rejected reply was rejected
    forfeited: bool = False
    ms: float = 0.0


@dataclass
class LLMPlayer:
    """Chooses a move by asking a language model; every answer is checked against the rules."""
    kind: GameKind
    chat: Chat
    condition: Condition
    rng: random.Random
    log: list[MoveLog] = field(default_factory=list)
    examples: list[dict[str, str]] = field(default_factory=list)  # a few rejected replies, to show

    def choose(self, moves: list[int]) -> int:
        pos = Position.build(self.kind, moves)
        legal = pos.legal()
        messages = prompt(self.kind, moves, self.condition)
        entry = MoveLog(ply=len(moves))
        t0 = time.perf_counter()
        try:
            for _ in range(MAX_TRIES):
                reply = self.chat(messages, None)
                entry.tries += 1
                text = reply.get("content") or ""
                move, why = read_move(self.kind, text)
                if move is not None and move not in legal:
                    why = f"{place(self.kind, move)} is not legal here"
                if not why:
                    return move  # type: ignore[return-value]
                entry.illegal.append(why)
                if len(self.examples) < 6:
                    self.examples.append({"game": self.kind, "board": board_text(self.kind, moves), "condition": self.condition,
                                          "reply": text[-300:], "cut": len(text) > 300, "why": why})
                messages = [*messages, {"role": "assistant", "content": text},
                            {"role": "user", "content": f"That move was rejected: {why}. Choose again."}]
            entry.forfeited = True
            return self.rng.choice(legal)
        finally:
            entry.ms = round((time.perf_counter() - t0) * 1000, 1)
            self.log.append(entry)


Opponent = Callable[[list[int]], int]


def play_game(kind: GameKind, player: LLMPlayer, opponent: Opponent, llm_first: bool) -> tuple[list[int], str]:
    """Play one game; returns the moves and the result from the language model's side ("win", "draw" or "loss")."""
    pos = Position.build(kind, [])
    moves: list[int] = []
    while not pos.over():
        llm_turn = (len(moves) % 2 == 0) == llm_first
        move = player.choose(moves) if llm_turn else opponent(moves)
        moves.append(move)
        pos = pos.play(move)
    if not _won(pos):
        return moves, "draw"
    last_by_llm = ((len(moves) - 1) % 2 == 0) == llm_first
    return moves, "win" if last_by_llm else "loss"


def _won(pos: Position) -> bool:
    if pos.kind == "connect4":
        return bool(pos.state.won)
    return winner(pos.state.board) != 0


def summarise(logs: list[MoveLog]) -> dict[str, Any]:
    n = len(logs)
    replies = sum(m.tries for m in logs)
    first_bad = sum(bool(m.illegal) for m in logs)  # any rejection means the first reply was rejected
    return {
        "moves": n, "replies": replies,
        "first_try_illegal": first_bad, "first_try_illegal_rate": round(first_bad / n, 3) if n else 0.0,
        "illegal_replies": sum(len(m.illegal) for m in logs),
        "forfeits": sum(m.forfeited for m in logs),
        "avg_ms": round(sum(m.ms for m in logs) / n, 1) if n else 0.0,
    }


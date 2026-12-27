"""What an AI move in Tic-Tac-Toe or Connect Four does on the board, in plain sentences.

Shown under "Why the AI chose its move" so the explanation follows the position, not just the search's verdict.
Every fact comes from the coach's tools (winning moves, threats after a move, columns that give a win away) or
from counting discs, so none of them can be wrong about the board.
"""
from app.domain.coach.tools import GameKind, Position, gives_away, place, threats_after, winning_moves

ROWS, COLS = 6, 7
DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))
CORNERS, CENTRE = {0, 2, 6, 8}, 4


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _grid(moves: list[int]) -> list[list[int]]:
    """Connect Four discs: grid[row][col], row 0 at the bottom, 1 for the first player and 2 for the second."""
    grid = [[0] * COLS for _ in range(ROWS)]
    for i, c in enumerate(moves):
        r = next(r for r in range(ROWS) if grid[r][c] == 0)
        grid[r][c] = 1 + i % 2
    return grid


def _longest_line(grid: list[list[int]], r: int, c: int) -> int:
    """The longest straight line of the same colour through (r, c)."""
    me, best = grid[r][c], 1
    for dr, dc in DIRECTIONS:
        n = 1
        for sign in (1, -1):
            rr, cc = r + sign * dr, c + sign * dc
            while 0 <= rr < ROWS and 0 <= cc < COLS and grid[rr][cc] == me:
                n, rr, cc = n + 1, rr + sign * dr, cc + sign * dc
        best = max(best, n)
    return best


def move_facts(kind: GameKind, before: list[int], move: int) -> list[str]:
    """Up to three sentences about the move `move` played from the position after `before`, by the side to move."""
    pos = Position.build(kind, before)
    if move not in pos.legal():
        return []
    facts: list[str] = []
    mine, theirs = winning_moves(pos, "me"), winning_moves(pos, "opponent")
    if move in mine:
        return ["It completes a line and wins." if kind == "tictactoe" else "It completes four in a row and wins."]
    if move in theirs:
        facts.append(f"It blocks your win at {place(kind, move)}.")
        if len(theirs) > 1:
            facts.append(f"You had {len(theirs)} winning moves, so it could only block one.")
    elif len(theirs) >= 2:
        facts.append(f"You already have {len(theirs)} winning moves ({_join([place(kind, t) for t in theirs])}), so it cannot stop both.")
    threats = threats_after(pos, move)
    if len(threats) >= 2:
        facts.append(f"It makes two threats at once ({_join([place(kind, t) for t in threats])}): you can only block one.")
    elif threats:
        facts.append(f"It threatens to win next at {place(kind, threats[0])}, so you have to answer.")
    if kind == "connect4":
        risky = [c for c in gives_away(pos) if c != move]
        if risky and len(facts) < 3:
            facts.append(f"It stays out of {_join([place(kind, c) for c in risky])}, where you could win on top of its disc.")
        grid = _grid([*before, move])
        row = next(r for r in range(ROWS - 1, -1, -1) if grid[r][move])
        line = _longest_line(grid, row, move)
        if not threats and line >= 3:
            facts.append(f"It makes three in a row through {place(kind, move)}, one short of four.")
        elif not threats and line == 2 and len(facts) < 2:
            facts.append(f"It places its disc in {place(kind, move)}, next to one of its own.")
        if move == 3 and len(facts) < 2:
            facts.append("It plays the centre column, which is part of more possible fours than any other.")
    else:
        if move == CENTRE and len(facts) < 2:
            facts.append("It takes the centre, which is part of four possible lines.")
        elif move in CORNERS and len(facts) < 2:
            facts.append("It takes a corner, which is part of three possible lines.")
        elif not facts:
            facts.append("It takes a side square, which is part of two possible lines.")
    return facts[:3]

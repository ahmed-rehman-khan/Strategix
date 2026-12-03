import random
from dataclasses import dataclass

Cell = tuple[int, int]  # (row, column)
MUD = 5  # cost of entering a muddy cell; ordinary open cells cost 1


@dataclass(frozen=True)
class Maze:
    grid: tuple[tuple[int, ...], ...]  # 0 = wall, otherwise the cost of entering the cell
    start: Cell
    goal: Cell

    def cost(self, cell: Cell) -> int:
        return self.grid[cell[0]][cell[1]]

    def neighbours(self, cell: Cell) -> list[Cell]:
        r, c = cell
        out = []
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):  # right, down, left, up
            nr, nc = r + dr, c + dc
            if 0 <= nr < len(self.grid) and 0 <= nc < len(self.grid[0]) and self.grid[nr][nc]:
                out.append((nr, nc))
        return out

    def open_cells(self) -> list[Cell]:
        return [(r, c) for r, row in enumerate(self.grid) for c, v in enumerate(row) if v]


def generate(size: int, seed: int, loops: float = 0.12, mud: float = 0.0) -> Maze:
    """Carve a perfect maze with randomised depth-first search, then open some walls to create loops."""
    n = size | 1
    rng = random.Random(seed)
    g = [[0] * n for _ in range(n)]
    g[1][1] = 1
    stack = [(1, 1)]
    while stack:
        r, c = stack[-1]
        options = [(r + dr, c + dc, dr, dc) for dr, dc in ((0, 2), (2, 0), (0, -2), (-2, 0))
                   if 0 < r + dr < n - 1 and 0 < c + dc < n - 1 and g[r + dr][c + dc] == 0]
        if not options:
            stack.pop()
            continue
        nr, nc, dr, dc = rng.choice(options)
        g[r + dr // 2][c + dc // 2] = 1
        g[nr][nc] = 1
        stack.append((nr, nc))
    walls = [(r, c) for r in range(1, n - 1) for c in range(1, n - 1)
             if g[r][c] == 0 and ((g[r - 1][c] and g[r + 1][c]) or (g[r][c - 1] and g[r][c + 1]))]
    rng.shuffle(walls)
    for r, c in walls[: int(len(walls) * loops)]:
        g[r][c] = 1
    start, goal = (1, 1), (n - 2, n - 2)
    for r in range(n):
        for c in range(n):
            if g[r][c] and (r, c) not in (start, goal) and rng.random() < mud:
                g[r][c] = MUD
    return Maze(tuple(tuple(row) for row in g), start, goal)

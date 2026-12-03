import heapq
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from app.domain.lab.maze import Cell, Maze


@dataclass
class SearchResult:
    name: str
    found: bool
    path: list[Cell]
    cost: int
    expanded: list[Cell]  # cells in the order they were expanded (this drives the animation)
    max_frontier: int
    ms: float


Heuristic = Callable[[Cell, Cell], float]
HEURISTICS: dict[str, Heuristic] = {
    "manhattan": lambda a, b: abs(a[0] - b[0]) + abs(a[1] - b[1]),
    "euclidean": lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]),
    "weighted": lambda a, b: 3 * (abs(a[0] - b[0]) + abs(a[1] - b[1])),  # overestimates: not admissible
}


def _finish(name: str, maze: Maze, parent: dict[Cell, Cell | None], expanded: list[Cell], peak: int, t0: float, found: bool) -> SearchResult:
    path: list[Cell] = []
    if found:
        node: Cell | None = maze.goal
        while node is not None:
            path.append(node)
            node = parent[node]
        path.reverse()
    cost = sum(maze.cost(c) for c in path[1:])
    return SearchResult(name, found, path, cost, expanded, peak, round((time.perf_counter() - t0) * 1000, 3))


def bfs(maze: Maze) -> SearchResult:
    t0 = time.perf_counter()
    parent: dict[Cell, Cell | None] = {maze.start: None}
    queue, expanded, peak = deque([maze.start]), [], 1
    while queue:
        cell = queue.popleft()
        expanded.append(cell)
        if cell == maze.goal:
            return _finish("Breadth-first", maze, parent, expanded, peak, t0, True)
        for nb in maze.neighbours(cell):
            if nb not in parent:
                parent[nb] = cell
                queue.append(nb)
        peak = max(peak, len(queue))
    return _finish("Breadth-first", maze, parent, expanded, peak, t0, False)


def dfs(maze: Maze) -> SearchResult:
    t0 = time.perf_counter()
    parent: dict[Cell, Cell | None] = {maze.start: None}
    stack, seen, expanded, peak = [maze.start], set(), [], 1
    while stack:
        cell = stack.pop()
        if cell in seen:
            continue
        seen.add(cell)
        expanded.append(cell)
        if cell == maze.goal:
            return _finish("Depth-first", maze, parent, expanded, peak, t0, True)
        for nb in reversed(maze.neighbours(cell)):
            if nb not in seen:
                parent[nb] = cell
                stack.append(nb)
        peak = max(peak, len(stack))
    return _finish("Depth-first", maze, parent, expanded, peak, t0, False)


def _best_first(name: str, maze: Maze, h: Heuristic | None) -> SearchResult:
    """Uniform-cost search when h is None, otherwise A* with f = g + h."""
    t0 = time.perf_counter()
    est: Callable[[Cell], float] = (lambda c: h(c, maze.goal)) if h else (lambda c: 0)
    best = {maze.start: 0}
    parent: dict[Cell, Cell | None] = {maze.start: None}
    heap, tie, expanded, peak = [(est(maze.start), 0, 0, maze.start)], 0, [], 1
    while heap:
        _, _, g, cell = heapq.heappop(heap)
        if g > best[cell]:
            continue  # stale entry: a cheaper route to this cell was found later
        expanded.append(cell)
        if cell == maze.goal:
            return _finish(name, maze, parent, expanded, peak, t0, True)
        for nb in maze.neighbours(cell):
            ng = g + maze.cost(nb)
            if ng < best.get(nb, math.inf):
                best[nb], parent[nb] = ng, cell
                tie += 1
                heapq.heappush(heap, (ng + est(nb), tie, ng, nb))
        peak = max(peak, len(heap))
    return _finish(name, maze, parent, expanded, peak, t0, False)


def run_all(maze: Maze, heuristic: str) -> list[SearchResult]:
    return [bfs(maze), dfs(maze), _best_first("Uniform-cost", maze, None), _best_first("A*", maze, HEURISTICS[heuristic])]

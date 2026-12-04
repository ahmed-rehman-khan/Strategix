import heapq
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from app.domain.lab.maze import Cell, Maze


@dataclass
class SearchResult:
    name: str
    found: bool
    path: list[Cell]
    cost: int
    expanded: list[Cell]  # cells in the order they were first expanded (drives the animation)
    max_frontier: int  # peak frontier size, or the deepest stack for IDA*
    ms: float
    nodes: int = 0  # total expansions; IDA* re-expands cells on every iteration
    expanded_back: list[Cell] = field(default_factory=list)  # bidirectional search: cells expanded from the goal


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
    return SearchResult(name, found, path, cost, expanded, peak, round((time.perf_counter() - t0) * 1000, 3), len(expanded))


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


def _best_first(name: str, maze: Maze, h: Heuristic | None, weight: float = 1.0) -> SearchResult:
    """Uniform-cost search (Dijkstra) when h is None, A* with f = g + h, or weighted A* with f = g + w*h."""
    t0 = time.perf_counter()
    est: Callable[[Cell], float] = (lambda c: weight * h(c, maze.goal)) if h else (lambda c: 0)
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


def greedy(maze: Maze, h: Heuristic) -> SearchResult:
    """Greedy best-first: always expands the cell that looks closest to the goal, ignoring cost so far."""
    t0 = time.perf_counter()
    parent: dict[Cell, Cell | None] = {maze.start: None}
    heap, tie, seen, expanded, peak = [(h(maze.start, maze.goal), 0, maze.start)], 0, set(), [], 1
    while heap:
        _, _, cell = heapq.heappop(heap)
        if cell in seen:
            continue
        seen.add(cell)
        expanded.append(cell)
        if cell == maze.goal:
            return _finish("Greedy best-first", maze, parent, expanded, peak, t0, True)
        for nb in maze.neighbours(cell):
            if nb not in parent:
                parent[nb] = cell
                tie += 1
                heapq.heappush(heap, (h(nb, maze.goal), tie, nb))
        peak = max(peak, len(heap))
    return _finish("Greedy best-first", maze, parent, expanded, peak, t0, False)


class _Cap(Exception):
    pass


def ida_star(maze: Maze, h: Heuristic, node_cap: int = 400_000) -> SearchResult:
    """Iterative-deepening A*: depth-first search limited by f = g + h, raising the limit each round.

    It needs memory only for the current route, at the price of re-expanding cells every iteration.
    """
    t0, goal = time.perf_counter(), maze.goal
    path, on_path = [maze.start], {maze.start}
    seen: set[Cell] = set()
    expanded: list[Cell] = []
    stats = {"nodes": 0, "peak": 1}

    def probe(g: int, bound: float) -> float:
        cell = path[-1]
        f = g + h(cell, goal)
        if f > bound:
            return f
        stats["nodes"] += 1
        if stats["nodes"] > node_cap:
            raise _Cap
        if cell not in seen:
            seen.add(cell)
            expanded.append(cell)
        if cell == goal:
            return -1.0
        stats["peak"] = max(stats["peak"], len(path))
        lowest = math.inf
        for nb in maze.neighbours(cell):
            if nb in on_path:
                continue
            path.append(nb)
            on_path.add(nb)
            t = probe(g + maze.cost(nb), bound)
            if t < 0:
                return -1.0
            path.pop()
            on_path.discard(nb)
            lowest = min(lowest, t)
        return lowest

    bound, found = h(maze.start, goal), False
    try:
        while True:
            t = probe(0, bound)
            if t < 0:
                found = True
                break
            if t == math.inf:
                break
            bound = t
    except _Cap:
        pass
    route = list(path) if found else []
    cost = sum(maze.cost(c) for c in route[1:])
    return SearchResult("IDA*", found, route, cost, expanded, stats["peak"], round((time.perf_counter() - t0) * 1000, 3), stats["nodes"])


def bidirectional(maze: Maze) -> SearchResult:
    """Bidirectional Dijkstra: two cheapest-first searches, from the start and from the goal, until they meet.

    It stops when the two cheapest frontier costs add up to at least the best route found so far.
    """
    t0, start, goal = time.perf_counter(), maze.start, maze.goal
    dist = ({start: 0}, {goal: 0})  # forward and backward distances
    parent: tuple[dict[Cell, Cell | None], dict[Cell, Cell | None]] = ({start: None}, {goal: None})
    heaps = ([(0, 0, start)], [(0, 0, goal)])
    done: tuple[set[Cell], set[Cell]] = (set(), set())
    expanded: tuple[list[Cell], list[Cell]] = ([], [])
    state: dict[str, object] = {"best": math.inf, "meet": None, "tie": 0}
    peak = 2

    def settle(side: int) -> None:
        other = 1 - side
        g, _, cell = heapq.heappop(heaps[side])
        if cell in done[side] or g > dist[side][cell]:
            return
        done[side].add(cell)
        expanded[side].append(cell)
        for nb in maze.neighbours(cell):
            ng = g + (maze.cost(nb) if side == 0 else maze.cost(cell))  # the cost of entering a cell is paid going forward
            if ng < dist[side].get(nb, math.inf):
                dist[side][nb] = ng
                parent[side][nb] = cell
                state["tie"] = int(state["tie"]) + 1  # type: ignore[call-overload]
                heapq.heappush(heaps[side], (ng, int(state["tie"]), nb))  # type: ignore[call-overload]
                if nb in dist[other] and ng + dist[other][nb] < state["best"]:  # type: ignore[operator]
                    state["best"], state["meet"] = ng + dist[other][nb], nb

    while heaps[0] and heaps[1] and heaps[0][0][0] + heaps[1][0][0] < state["best"]:  # type: ignore[operator]
        settle(0)
        if heaps[1]:
            settle(1)
        peak = max(peak, len(heaps[0]) + len(heaps[1]))
    meet = state["meet"]
    path: list[Cell] = []
    if meet is not None:
        node: Cell | None = meet  # type: ignore[assignment]
        while node is not None:
            path.append(node)
            node = parent[0][node]
        path.reverse()
        node = parent[1][meet]  # type: ignore[index]
        while node is not None:
            path.append(node)
            node = parent[1][node]
    cost = sum(maze.cost(c) for c in path[1:])
    return SearchResult("Bidirectional (Dijkstra)", meet is not None, path, cost, expanded[0], peak,
                        round((time.perf_counter() - t0) * 1000, 3), len(expanded[0]) + len(expanded[1]), expanded[1])


def run_all(maze: Maze, heuristic: str) -> list[SearchResult]:
    h = HEURISTICS[heuristic]
    return [bfs(maze), dfs(maze), _best_first("Uniform-cost (Dijkstra)", maze, None), greedy(maze, h),
            _best_first("A*", maze, h), ida_star(maze, h), _best_first("Weighted A* (w=2)", maze, h, 2.0), bidirectional(maze)]

"""A path through a maze as a constraint satisfaction problem.

Variables X0..XL are the cells visited at steps 0..L. Domains start as every open cell.
Constraints: X0 = start, XL = goal, consecutive cells are neighbours, and no cell repeats.
AC-3 enforces arc consistency; backtracking search then assigns the variables.
"""
import time
from collections import deque

from app.domain.lab.maze import Cell, Maze
from app.domain.lab.search import bfs


TRACE_CAP = 12_000  # events kept per strategy; the flag `truncated` says when a trace was cut


def initial_domains(maze: Maze, length: int) -> list[set[Cell]]:
    cells = set(maze.open_cells())
    return [{maze.start}] + [set(cells) for _ in range(length - 1)] + [{maze.goal}]


def ac3(domains: list[set[Cell]], nbrs: dict[Cell, frozenset[Cell]], arcs: list[tuple[int, int]] | None = None) -> dict[str, int | bool]:
    n = len(domains)
    queue: deque[tuple[int, int]] = deque()
    queued: set[tuple[int, int]] = set()

    def push(a: int, b: int) -> None:
        if (a, b) not in queued:
            queued.add((a, b))
            queue.append((a, b))

    for a, b in arcs if arcs is not None else [(i, j) for i in range(n) for j in range(n) if i != j]:
        push(a, b)
    revisions = 0
    while queue:
        i, j = queue.popleft()
        queued.discard((i, j))
        revisions += 1
        if abs(i - j) == 1:  # neighbour constraint: keep cells that still have a neighbour in D(j)
            gone = {x for x in domains[i] if not nbrs[x] & domains[j]}
        else:  # all-different constraint: bites only once D(j) is a single value
            gone = domains[i] & domains[j] if len(domains[j]) == 1 else set()
        if gone:
            domains[i] -= gone
            if not domains[i]:
                return {"revisions": revisions, "wipeout": True}
            for k in (i - 1, i + 1):
                if 0 <= k < n:
                    push(k, i)
            if len(domains[i]) == 1:
                for k in range(n):
                    if k != i:
                        push(k, i)
    return {"revisions": revisions, "wipeout": False}


def backtrack(domains: list[set[Cell]], nbrs: dict[Cell, frozenset[Cell]], mrv: bool, node_limit: int = 100_000) -> dict:
    n = len(domains)
    assignment: dict[int, Cell] = {}
    used: set[Cell] = set()
    stats = {"nodes": 0, "backtracks": 0}
    events: list[list[int]] = []  # [0, step, row, col] = assign, [1, step, row, col] = undo

    def emit(kind: int, i: int, cell: Cell) -> None:
        if len(events) < TRACE_CAP:
            events.append([kind, i, cell[0], cell[1]])

    def ok(i: int, cell: Cell) -> bool:
        if cell in used:
            return False
        return all(cell in nbrs[assignment[k]] for k in (i - 1, i + 1) if k in assignment)

    def pick() -> int:
        free = [i for i in range(n) if i not in assignment]
        return min(free, key=lambda i: (len(domains[i] - used), i)) if mrv else free[0]

    def rec() -> bool:
        if len(assignment) == n:
            return True
        stats["nodes"] += 1
        if stats["nodes"] > node_limit:
            raise TimeoutError
        i = pick()
        for cell in sorted(domains[i]):
            if ok(i, cell):
                assignment[i] = cell
                used.add(cell)
                emit(0, i, cell)
                if rec():
                    return True
                del assignment[i]
                used.discard(cell)
                emit(1, i, cell)
                stats["backtracks"] += 1
        return False

    t0 = time.perf_counter()
    try:
        solved, timed_out = rec(), False
    except TimeoutError:
        solved, timed_out = False, True
    path = [assignment[i] for i in range(n)] if solved else None
    return {**stats, "solved": solved, "timed_out": timed_out, "path": path, "ms": round((time.perf_counter() - t0) * 1000, 2),
            "trace": events, "truncated": len(events) >= TRACE_CAP}


def mac(domains: list[set[Cell]], nbrs: dict[Cell, frozenset[Cell]], node_limit: int = 100_000) -> dict:
    """Maintaining arc consistency: assign the smallest-domain variable (MRV), then re-run AC-3."""
    stats = {"nodes": 0, "backtracks": 0}
    events: list[list[int]] = []

    def emit(kind: int, i: int, cell: Cell) -> None:
        if len(events) < TRACE_CAP:
            events.append([kind, i, cell[0], cell[1]])

    def rec(doms: list[set[Cell]], known: set[int]) -> list[set[Cell]] | None:
        stats["nodes"] += 1
        if stats["nodes"] > node_limit:
            raise TimeoutError
        newly = [(i, next(iter(d))) for i, d in enumerate(doms) if len(d) == 1 and i not in known]
        for i, cell in newly:  # steps that propagation has just fixed
            emit(0, i, cell)
        open_vars = [i for i, d in enumerate(doms) if len(d) > 1]
        if not open_vars:
            return doms  # every domain is a single value and every arc is consistent: a solution
        i = min(open_vars, key=lambda k: (len(doms[k]), k))
        for cell in sorted(doms[i]):
            trial = [set(d) for d in doms]
            trial[i] = {cell}
            if ac3(trial, nbrs, [(k, i) for k in range(len(doms)) if k != i])["wipeout"]:
                emit(0, i, cell)  # tried and refuted straight away
                emit(1, i, cell)
            else:
                found = rec(trial, known | {k for k, _ in newly})
                if found:
                    return found
            stats["backtracks"] += 1
        for i, cell in reversed(newly):
            emit(1, i, cell)
        return None

    t0 = time.perf_counter()
    start = [set(d) for d in domains]
    wiped = bool(ac3(start, nbrs)["wipeout"])
    try:
        solution, timed_out = (None if wiped else rec(start, set())), False
    except TimeoutError:
        solution, timed_out = None, True
    path = [next(iter(d)) for d in solution] if solution else None
    return {**stats, "solved": path is not None, "timed_out": timed_out, "path": path, "ms": round((time.perf_counter() - t0) * 1000, 2),
            "trace": events, "truncated": len(events) >= TRACE_CAP}


def run_csp(maze: Maze, slack: int) -> dict:
    shortest = len(bfs(maze).path) - 1
    length = shortest + 2 * slack  # path lengths on a grid keep the same parity
    nbrs = {c: frozenset(maze.neighbours(c)) for c in maze.open_cells()}
    before = initial_domains(maze, length)
    after = initial_domains(maze, length)
    t0 = time.perf_counter()
    stats = ac3(after, nbrs)
    stats["ms"] = round((time.perf_counter() - t0) * 1000, 2)
    support = [[sum((r, c) in d for d in after) for c in range(len(maze.grid[0]))] for r in range(len(maze.grid))]
    runs = []
    for name, use_ac, mrv in (("Backtracking", False, False), ("+ MRV", False, True), ("+ AC-3 first", True, False)):
        doms = [set(d) for d in (after if use_ac else before)]
        runs.append({"name": name, **backtrack(doms, nbrs, mrv)})
    runs.append({"name": "MAC + MRV", **mac(before, nbrs)})
    solved = next((r["path"] for r in reversed(runs) if r["path"]), None)
    return {
        "shortest": shortest, "length": length, "ac3": stats, "support": support,
        "domain_sizes": {"before": [len(d) for d in before], "after": [len(d) for d in after]},
        "solution": solved, "runs": [{k: v for k, v in r.items() if k != "path"} for r in runs],
    }

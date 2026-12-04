from fastapi.testclient import TestClient

from app.domain.lab.csp import run_csp
from app.domain.lab.maze import generate
from app.domain.lab.search import run_all
from app.main import app

client = TestClient(app)


def test_maze_is_deterministic_and_solvable() -> None:
    a, b = generate(21, 4, mud=0.2), generate(21, 4, mud=0.2)
    assert a == b and a.grid != generate(21, 5, mud=0.2).grid
    assert all(r.found for r in run_all(a, "manhattan"))


def test_search_algorithms_have_the_expected_guarantees() -> None:
    maze = generate(21, 3, loops=0.12, mud=0.3)
    bfs, dfs, ucs, greedy, astar, ida, wastar, bidir = run_all(maze, "manhattan")
    assert ucs.cost == astar.cost == ida.cost == bidir.cost <= min(bfs.cost, dfs.cost, greedy.cost)  # these four are optimal
    assert ucs.cost <= wastar.cost <= 2 * ucs.cost  # weighted A* trades optimality for speed, within its bound
    assert bidir.expanded_back and bidir.path[0] == maze.start and bidir.path[-1] == maze.goal
    assert ida.nodes >= len(ida.expanded) and ida.max_frontier <= len(ida.path) + len(maze.grid) ** 2
    assert len(bfs.path) <= len(dfs.path) and len(bfs.path) <= len(ucs.path)  # BFS: fewest steps
    assert len(astar.expanded) <= len(ucs.expanded)  # the heuristic only ever saves work here
    weighted = run_all(maze, "weighted")[4]
    assert weighted.cost >= ucs.cost  # an inadmissible heuristic can lose optimality


def test_csp_pruning_and_solution_are_valid() -> None:
    maze = generate(13, 1, loops=0.25)
    out = run_csp(maze, 1)
    sizes = out["domain_sizes"]
    assert sum(sizes["after"]) < sum(sizes["node"]) < sum(sizes["before"])  # node consistency, then AC-3, each prune
    path = out["solution"]
    assert path is not None and len(path) == out["length"] + 1 and len(set(path)) == len(path)
    assert path[0] == maze.start and path[-1] == maze.goal
    assert all(b in maze.neighbours(a) for a, b in zip(path, path[1:]))
    runs = {r["name"]: r for r in out["runs"]}
    assert runs["AC-3 at every step"]["solved"] and runs["AC-3 at every step"]["nodes"] <= runs["Backtracking"]["nodes"]
    assert out["ac3"]["revisions"] > 0 and not out["ac3"]["wipeout"]


def test_lab_endpoints() -> None:
    s = client.post("/lab/search", json={"size": 15, "seed": 2, "mud": 0.2, "heuristic": "euclidean"}).json()
    assert [r["name"] for r in s["results"]] == ["Breadth-first", "Depth-first", "Uniform-cost (Dijkstra)", "Greedy best-first", "A*", "IDA*", "Weighted A* (w=2)", "Bidirectional (Dijkstra)"]
    c = client.post("/lab/csp", json={"seed": 1, "slack": 1, "size": 13}).json()
    assert c["solution"] and len(c["support"]) == 13


def replay(trace: list[list[int]]) -> dict[int, tuple[int, int]]:
    state: dict[int, tuple[int, int]] = {}
    for kind, i, r, c in trace:
        if kind == 0:
            state[i] = (r, c)
        else:
            state.pop(i, None)
    return state


def test_csp_traces_replay_to_valid_routes() -> None:
    maze = generate(13, 1, loops=0.25)
    out = run_csp(maze, 1)
    for run in out["runs"]:
        assert run["solved"] and run["trace"] and not run["truncated"]
        final = replay(run["trace"])
        route = [final[i] for i in range(out["length"] + 1)]
        assert route[0] == maze.start and route[-1] == maze.goal and len(set(route)) == len(route)
        assert all(b in maze.neighbours(a) for a, b in zip(route, route[1:]))

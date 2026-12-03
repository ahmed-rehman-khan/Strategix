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
    bfs, dfs, ucs, astar = run_all(maze, "manhattan")
    assert ucs.cost == astar.cost <= min(bfs.cost, dfs.cost)  # UCS and admissible A* are optimal
    assert len(bfs.path) <= len(dfs.path) and len(bfs.path) <= len(ucs.path)  # BFS: fewest steps
    assert len(astar.expanded) <= len(ucs.expanded)  # the heuristic only ever saves work here
    weighted = run_all(maze, "weighted")[3]
    assert weighted.cost >= ucs.cost  # an inadmissible heuristic can lose optimality


def test_csp_pruning_and_solution_are_valid() -> None:
    maze = generate(13, 1, loops=0.25)
    out = run_csp(maze, 1)
    assert sum(out["domain_sizes"]["after"]) < sum(out["domain_sizes"]["before"])
    path = out["solution"]
    assert path is not None and len(path) == out["length"] + 1 and len(set(path)) == len(path)
    assert path[0] == maze.start and path[-1] == maze.goal
    assert all(b in maze.neighbours(a) for a, b in zip(path, path[1:]))
    runs = {r["name"]: r for r in out["runs"]}
    assert runs["MAC + MRV"]["solved"] and runs["MAC + MRV"]["nodes"] <= runs["Backtracking"]["nodes"]
    assert out["ac3"]["revisions"] > 0 and not out["ac3"]["wipeout"]


def test_lab_endpoints() -> None:
    s = client.post("/lab/search", json={"size": 15, "seed": 2, "mud": 0.2, "heuristic": "euclidean"}).json()
    assert [r["name"] for r in s["results"]] == ["Breadth-first", "Depth-first", "Uniform-cost", "A*"]
    c = client.post("/lab/csp", json={"seed": 1, "slack": 1, "size": 13}).json()
    assert c["solution"] and len(c["support"]) == 13

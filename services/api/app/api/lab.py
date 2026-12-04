from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.domain.lab.csp import run_csp
from app.domain.lab.maze import Maze, generate
from app.domain.lab.search import run_all

router = APIRouter(prefix="/lab", tags=["algorithm-lab"])


def _maze_json(m: Maze) -> dict[str, Any]:
    return {"grid": m.grid, "start": m.start, "goal": m.goal}


class SearchRequest(BaseModel):
    size: int = Field(21, ge=9, le=41)
    seed: int = Field(1, ge=0, le=1_000_000)
    mud: float = Field(0.0, ge=0, le=0.5)
    heuristic: Literal["manhattan", "euclidean", "weighted"] = "manhattan"


@router.post("/search")
def search(req: SearchRequest) -> dict[str, Any]:
    maze = generate(req.size, req.seed, loops=0.12, mud=req.mud)
    results = [{"name": r.name, "found": r.found, "path": r.path, "cost": r.cost, "expanded": r.expanded,
                "max_frontier": r.max_frontier, "ms": r.ms, "nodes": r.nodes,
                "expanded_back": r.expanded_back} for r in run_all(maze, req.heuristic)]
    return {**_maze_json(maze), "heuristic": req.heuristic, "results": results}


class CspRequest(BaseModel):
    size: int = Field(13, ge=9, le=17)
    seed: int = Field(1, ge=0, le=1_000_000)
    slack: int = Field(0, ge=0, le=4, description="Extra step pairs beyond the shortest path.")


@router.post("/csp")
def csp(req: CspRequest) -> dict[str, Any]:
    maze = generate(req.size, req.seed, loops=0.25)
    return {**_maze_json(maze), **run_csp(maze, req.slack)}

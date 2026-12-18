"""A language-model coach agent that explains a position, grounded in the rule coach's facts and its own tool calls.

The engine computes and the language model only explains: the suggested move always comes from the engine, the model
can call tools to check moves before it mentions them, and its final text is checked before anyone sees it. If the
check fails, or no model is available, the rule coach's own sentences are shown instead.
"""
import json
import re
import time
from collections.abc import Callable
from typing import Any

from app.domain.coach.rule_coach import advise
from app.domain.coach.tools import CELL_NAMES, GameKind, Position, best_line, evaluate_moves, gives_away, place, threats_after

class ChatFailed(Exception):
    """The language model could not be reached; raised by the chat function the agent is given."""


Chat = Callable[[list[dict[str, Any]], list[dict[str, Any]] | None], dict[str, Any]]
MAX_ROUNDS = 3  # model replies; tools are offered in all but the last
MAX_TOOL_CALLS = 4
MAX_CHARS = 700

SYSTEM = (
    "You are the coach on Strategix, a site for learning board games against AI. Explain the position to the player "
    "in 2 to 4 short sentences (at most 80 words), as plain text with no lists or markdown. Use only facts given to you "
    "or returned by your tools; never invent threats, evaluations or lines. Recommend the engine's suggested move and "
    "no other move. Name squares exactly as given (for example 'the top-left square') and columns as 'column N'. "
    "Before you mention any other move, check it with a tool. Be encouraging and concrete."
)

TOOLS = [
    {"type": "function", "function": {
        "name": "check_move", "description": "The engine's verdict on one legal move: its label, the player's chance of winning after it, and the threats it creates.",
        "parameters": {"type": "object", "properties": {"move": {"type": "string", "description": "A square name such as 'top-left' or a column such as 'column 4'."}}, "required": ["move"]}}},
    {"type": "function", "function": {
        "name": "best_line", "description": "The engine's best line from here, for both sides in turn.",
        "parameters": {"type": "object", "properties": {"plies": {"type": "integer", "minimum": 1, "maximum": 6}}, "required": []}}},
]

_NAMED = re.compile(r"\b(top-left|top-right|bottom-left|bottom-right|centre|center|middle)\b", re.I)  # unambiguous on their own
_EDGE = re.compile(r"(?<![-\w])(top|bottom|left|right)\s+(?:square|cell|edge|spot)\b", re.I)  # need a noun: "left" alone is ordinary English
_COLUMNS = re.compile(r"\bcolumns?\s+((?:\d+\s*(?:,|and|or|&)?\s*)+)", re.I)


def parse_move(kind: GameKind, text: str) -> int | None:
    t = text.strip().lower().replace("the ", "").replace(" square", "").replace("center", "centre").replace("middle", "centre")
    if kind == "tictactoe":
        return CELL_NAMES.index(t) if t in CELL_NAMES else None
    m = re.fullmatch(r"(?:column\s*)?(\d)", t)
    return int(m.group(1)) - 1 if m and 1 <= int(m.group(1)) <= 7 else None


def mentioned(kind: GameKind, text: str) -> set[int] | None:
    """Every move the text names; None if it names something that is not a move on this board."""
    found: set[int] = set()
    if kind == "tictactoe":
        for m in [*_NAMED.finditer(text), *_EDGE.finditer(text)]:
            found.add(CELL_NAMES.index(m.group(1).lower().replace("center", "centre").replace("middle", "centre")))
        return found
    for group in _COLUMNS.finditer(text):
        for d in re.findall(r"\d+", group.group(1)):
            if not 1 <= int(d) <= 7:
                return None
            found.add(int(d) - 1)
    return found


def board_text(pos: Position, human_first: bool) -> str:
    me = "x"
    if pos.kind == "tictactoe":
        b = pos.state.board
        mine = 1 if human_first else 2
        cell = lambda v: "." if v == 0 else me if v == mine else "o"  # noqa: E731
        return "\n".join(" ".join(cell(b[r * 3 + c]) for c in range(3)) for r in range(3))
    grid = [["."] * 7 for _ in range(6)]
    heights = [0] * 7
    for i, col in enumerate(pos.moves):
        grid[heights[col]][col] = me if (i % 2 == 0) == human_first else "o"
        heights[col] += 1
    return "\n".join(" ".join(row) for row in reversed(grid)) + "\n1 2 3 4 5 6 7"


def facts_message(kind: GameKind, pos: Position, human_first: bool, rule: dict[str, Any]) -> str:
    game = "Tic-Tac-Toe" if kind == "tictactoe" else "Connect Four"
    lines = [
        f"Game: {game}. The player is 'x', the AI opponent is 'o'. It is the player's move.",
        "Board (top row first):", board_text(pos, human_first),
        "Legal moves: " + ", ".join(place(kind, m) for m in pos.legal()) + ".",
        f"Engine's suggested move: {place(kind, rule['hint'])}.",
        "Facts found by the rule-based coach:",
        *[f"- {a['text']}" for a in rule["advice"]],
        f"Overall: {rule['outcome']['text']}",
    ]
    if rule["line"]:
        lines.append("Engine line: " + ", ".join(f"{'player' if i % 2 == 0 else 'AI'} {place(kind, m)}" for i, m in enumerate(rule["line"])) + ".")
    return "\n".join(lines)


def run_tool(pos: Position, name: str, args: dict[str, Any], human_first: bool) -> tuple[dict[str, Any], int | None]:
    """Execute one tool call from the model. Arguments are validated; errors go back to the model as results."""
    kind = pos.kind
    if name == "check_move":
        move = parse_move(kind, str(args.get("move", "")))
        if move is None or move not in pos.legal():
            return {"error": f"'{args.get('move')}' is not a legal move here. Legal moves: " + ", ".join(place(kind, m) for m in pos.legal())}, None
        verdict = evaluate_moves(pos)["moves"][move]
        made = threats_after(pos, move)
        out = {"move": place(kind, move), "label": verdict["label"], "player_win_chance": verdict["p_win"],
               "threats_created": [place(kind, m) for m in made]}
        if kind == "connect4":
            out["lets_opponent_win_on_top"] = move in gives_away(pos)
        return out, move
    if name == "best_line":
        plies = args.get("plies", 4)
        plies = max(1, min(6, plies if isinstance(plies, int) else 4))
        line = best_line(pos, plies)
        return {"line": [f"{'player' if i % 2 == 0 else 'AI'} {place(kind, m)}" for i, m in enumerate(line)]}, None
    return {"error": f"Unknown tool '{name}'."}, None


def check_text(kind: GameKind, text: str, hint: int, allowed: set[int]) -> list[str]:
    """Reasons to reject the model's text (empty list means it passed)."""
    problems = []
    if not text.strip():
        problems.append("empty reply")
    if len(text) > MAX_CHARS:
        problems.append("too long")
    if "```" in text or re.search(r"^\s*[-*#]\s", text, re.M):
        problems.append("used markdown")
    named = mentioned(kind, text)
    if named is None:
        problems.append("named a column that does not exist")
    else:
        if hint not in named:
            problems.append(f"did not name the suggested move ({place(kind, hint)})")
        stray = named - allowed
        if stray:
            problems.append("named moves it had not checked: " + ", ".join(place(kind, m) for m in sorted(stray)))
    return problems


def explain(kind: GameKind, moves: list[int], human_first: bool, chat: Chat) -> dict[str, Any]:
    t0 = time.perf_counter()
    rule = advise(kind, moves, human_first)
    pos = Position.build(kind, moves)
    fallback = " ".join(a["text"] for a in rule["advice"]) + " " + rule["outcome"]["text"]
    allowed = {rule["hint"], *moves, *rule["line"], *(c for a in rule["advice"] for c in a["cells"])}
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": facts_message(kind, pos, human_first, rule)}]
    steps: list[dict[str, Any]] = []
    model = provider = None
    text, calls = "", 0

    def done(source: str, body: str, problems: list[str], note: str = "") -> dict[str, Any]:
        return {"text": body.strip(), "source": source, "hint": rule["hint"], "provider": provider, "model": model,
                "steps": steps, "problems": problems, "note": note, "ms": round((time.perf_counter() - t0) * 1000, 1)}

    try:
        for rnd in range(MAX_ROUNDS):
            reply = chat(messages, TOOLS if rnd < MAX_ROUNDS - 1 else None)
            provider, model = reply.get("provider"), reply.get("model")
            tool_calls = reply.get("tool_calls") or []
            if not tool_calls:
                text = reply.get("content") or ""
                break
            messages.append({"role": "assistant", "content": reply.get("content") or "", "tool_calls": tool_calls})
            for tc in tool_calls:
                calls += 1
                fn = tc.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                if calls > MAX_TOOL_CALLS:
                    result, move = {"error": "Tool call limit reached; answer now."}, None
                else:
                    result, move = run_tool(pos, str(fn.get("name")), args if isinstance(args, dict) else {}, human_first)
                if move is not None:
                    allowed.add(move)
                steps.append({"tool": fn.get("name"), "args": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": json.dumps(result)})
    except ChatFailed as exc:  # the provider chain failed: fall back to the rule coach's sentences
        return done("template", fallback, [], f"No AI explanation: {exc}" if str(exc) else "No AI explanation available.")

    problems = check_text(kind, text, rule["hint"], allowed)
    if problems:
        return done("template", fallback, problems, "The AI explanation failed its checks, so the rule-based advice is shown.")
    return done("llm", text, [])

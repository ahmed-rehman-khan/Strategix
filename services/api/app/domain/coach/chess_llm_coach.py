"""The language-model coach for chess: the same agent as llm_coach.py, with chess notation.

The engine computes and the model only explains. It gets the rule coach's facts, may call tools to check a move or
read the engine's line before it names them, and its text is checked: it must recommend the engine's move, may name
only moves and squares that appear in its facts or tool results, and may not use markdown. Otherwise the rule
coach's sentences are shown.
"""
import json
import re
import time
from typing import Any

from app.domain.agents.chess_explain import WORTH, describe
from app.domain.analysis.chess_review import classify, win_chance
from app.domain.coach.chess_coach import advise_chess, line_san, search
from app.domain.coach.llm_coach import MAX_CHARS, MAX_ROUNDS, MAX_TOOL_CALLS, Chat, ChatFailed
from app.domain.games.chess import KING, TO120, Position

SYSTEM = (
    "You are the chess coach on Strategix, a site for learning board games against AI. Explain the position to the "
    "player in 2 to 4 short sentences (at most 80 words), as plain text with no lists or markdown. You cannot see the "
    "board: say only what the facts below or your tools state. Write moves in the standard notation exactly as given "
    "(for example Nf3, exd5, O-O). Describe material only as the facts state it. Recommend the engine's suggested move and no other move. Before you mention any "
    "other move, check it with a tool. Be encouraging and concrete."
)
TOOLS = [
    {"type": "function", "function": {
        "name": "check_move", "description": "The engine's verdict on one legal move in standard notation: its rating, the player's chance of winning after it, and what it does on the board.",
        "parameters": {"type": "object", "properties": {"move": {"type": "string", "description": "A legal move such as 'Nf3' or 'exd5'."}}, "required": ["move"]}}},
    {"type": "function", "function": {
        "name": "best_line", "description": "The engine's expected continuation from here, in standard notation.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
]
CHECK_MS = 300
# Moves (Nf3, exd5, e4, Qxh7+, O-O, e8=Q) and bare squares (f7): everything a chess text can name on the board.
_TOKEN = re.compile(r"\b(O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8](?:=[QRBN])?)(?![\w-])")


def tokens(text: str) -> set[str]:
    return {t for t in _TOKEN.findall(text)}


def _norm(san: str) -> str:
    return san.rstrip("+#")


# Claims about the material count, checked against the real count.
_EVEN = re.compile(r"\b(material(ly)?\s+(is\s+|stays\s+|remains\s+)?(balanced|equal|even|level)|(balanced|equal|even|level)\s+material|keep(s|ing)?\s+(the\s+)?material\s+(balanced|equal|even|level)|material\s+balance)\b", re.I)
_AHEAD = re.compile(r"\b(you\s+are|you're)\s+(up|ahead)\b|\b(an?|one|two|extra)\s+(pawn|piece|exchange)\s+up\b|\bmaterial\s+(advantage|lead|edge)\b", re.I)
_BEHIND = re.compile(r"\b(you\s+are|you're)\s+(down|behind)\b|\b(an?|one|two)\s+(pawn|piece|exchange)\s+down\b", re.I)


def material(p: Position) -> int:
    """The side to move's material lead in pawns (pawn 1, knight and bishop 3, rook 5, queen 9)."""
    sign = 1 if p.turn == 0 else -1
    return sum(WORTH[abs(v)] * (1 if v * sign > 0 else -1) for sq in TO120 for v in [p.b[sq]] if v and abs(v) != KING)


def material_text(lead: int) -> str:
    if lead == 0:
        return "Material is level."
    n = abs(lead)
    return f"The player is {n} pawn{'s' if n != 1 else ''} worth of material {'ahead' if lead > 0 else 'behind'}."


def facts_message(p: Position, rule: dict[str, Any]) -> str:
    legal = p.legal_moves()
    lines = [
        f"Game: chess. The player has {'white' if p.turn == 0 else 'black'} and it is the player's move against the AI.",
        "Legal moves: " + ", ".join(_norm(p.san(m, legal)) for m in legal) + ".",
        f"Engine's suggested move: {_norm(rule['hint_san'])}.",
        "Facts found by the rule-based coach:",
        *[f"- {a['text']}" for a in rule["advice"]],
        f"Overall: {rule['outcome']['text']}",
        f"Material: {material_text(material(p))}",
    ]
    if rule["line_san"]:
        lines.append("Engine line: " + " ".join(rule["line_san"]) + ".")
    return "\n".join(lines)


def run_tool(p: Position, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    """Execute one tool call. Returns the result for the model and the names it may now use."""
    legal = p.legal_moves()
    by_san = {_norm(p.san(m, legal)): m for m in legal}
    if name == "check_move":
        asked = _norm(str(args.get("move", "")).strip())
        if asked not in by_san:
            return {"error": f"'{args.get('move')}' is not a legal move here. Legal moves: " + ", ".join(by_san)}, set()
        m = by_san[asked]
        before = search(p, CHECK_MS)
        q = p.copy()
        q.make(m)
        end = q.outcome()
        if end:
            after_value = 0 if end[1] is None else 100_000 if end[1] == p.turn else -100_000
        else:
            after_value = -search(q, CHECK_MS).value
        loss = max(0.0, win_chance(before.value) - win_chance(after_value))
        facts = describe(p, m, "your", "the engine's")
        out = {"move": asked, "rating": classify(loss), "player_win_chance": round(win_chance(after_value), 2), "what_it_does": facts}
        return out, {asked} | tokens(" ".join(facts))
    if name == "best_line":
        agent = search(p, CHECK_MS * 2)
        line = line_san(p, agent.pv)
        return {"line": line}, {_norm(x) for x in line}
    return {"error": f"Unknown tool '{name}'."}, set()


def check_text(text: str, hint_san: str, allowed: set[str], lead: int | None = None) -> list[str]:
    problems = []
    if lead is not None:
        if lead != 0 and _EVEN.search(text):
            problems.append(f"said material is level, but {material_text(lead)[0].lower() + material_text(lead)[1:]}")
        if lead <= 0 and _AHEAD.search(text):
            problems.append("said the player is ahead in material, but they are not")
        if lead >= 0 and _BEHIND.search(text):
            problems.append("said the player is behind in material, but they are not")
    if not text.strip():
        problems.append("empty reply")
    if len(text) > MAX_CHARS:
        problems.append("too long")
    if "```" in text or re.search(r"^\s*[-*#]\s|\*\*", text, re.M):
        problems.append("used markdown")
    named = {_norm(t) for t in tokens(text)}
    if _norm(hint_san) not in named:
        problems.append(f"did not name the suggested move ({_norm(hint_san)})")
    stray = named - allowed
    if stray:
        problems.append("named moves or squares it had not checked: " + ", ".join(sorted(stray)))
    return problems


def explain_chess(moves: list[int], chat: Chat) -> dict[str, Any]:
    t0 = time.perf_counter()
    rule = advise_chess(moves)
    p = Position.from_moves(moves)
    fallback = " ".join(a["text"] for a in rule["advice"]) + " " + rule["outcome"]["text"]
    first = facts_message(p, rule)
    # Names the model may use: those in its facts, but not the list of legal moves (naming one of those needs a check).
    allowed = {_norm(t) for line in first.splitlines() if not line.startswith("Legal moves:") for t in tokens(line)}
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": first}]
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
                    result, names = {"error": "Tool call limit reached; answer now."}, set()
                else:
                    result, names = run_tool(p, str(fn.get("name")), args if isinstance(args, dict) else {})
                allowed |= names
                steps.append({"tool": fn.get("name"), "args": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": json.dumps(result)})
    except ChatFailed as exc:
        return done("template", fallback, [], f"No AI explanation: {exc}" if str(exc) else "No AI explanation available.")
    problems = check_text(text, rule["hint_san"], allowed, material(p))
    if problems:  # the checker acts as a critic: the model sees what failed and rewrites once
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "That explanation was rejected by the fact check: " + "; ".join(problems)
                      + ". Rewrite it, fixing only these points and keeping to the same rules."}]
        try:
            reply = chat(messages, None)
            text = reply.get("content") or ""
            problems = check_text(text, rule["hint_san"], allowed, material(p))
        except ChatFailed:
            pass
    if problems:
        return done("template", fallback, problems, "The AI explanation failed its checks, so the rule-based advice is shown.")
    return done("llm", text, [])

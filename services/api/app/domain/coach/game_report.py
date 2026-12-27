"""Post-game written report: the engine's review of a finished game, retold by a language model.

The same rule as the coach: the engine computes, the model only explains. The model gets a list of facts taken from
the stored review and no board. Its text is checked before anyone sees it: every number and every move it names must
come from the facts, it may not invent threats, and it may not contradict the result. Otherwise the template report,
built from the same facts, is shown instead.
"""
import re
import time
from typing import Any, Literal

from app.domain.coach.llm_coach import THREAT_WORDS, Chat, ChatFailed, mentioned
from app.domain.coach.tools import place

ReportKind = Literal["tictactoe", "connect4", "chess"]
GAME_NAME = {"tictactoe": "Tic-Tac-Toe", "connect4": "Connect Four", "chess": "Chess"}

MAX_CHARS = 1100
TURNING_MIN = 0.1  # a swing smaller than 10 points is not called a turning point
_TURNING = re.compile(r"turning point|decisive|pivotal|game-changing|key moment|deciding", re.I)
VERSION = 5  # raise when the facts or checks change, so reports stored under older rules are written again
RESULT_WORDS = {"win": "won", "loss": "lost", "draw": "drew"}
_CONTRADICTS = {
    "win": re.compile(r"\byou (?:lost|drew)\b|\b(?:a|the) (?:loss|draw)\b", re.I),
    "loss": re.compile(r"\byou (?:won|drew)\b|\b(?:a|the) (?:win|victory|draw)\b", re.I),
    "draw": re.compile(r"\byou (?:won|lost)\b|\b(?:a|the) (?:win|victory|loss)\b", re.I),
}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# When something happened may only be said by move number: "a few later mistakes" was an invented claim.
_TIMING = re.compile(r"\b(early|earlier|opening|late|later|endgame|end ?game|middle ?game|mid-?game|beginning)\b", re.I)
# Comparisons need the facts' numbers: "much higher" has none behind it.
_MOVE_REF = re.compile(r"\bmoves?\s+\d+", re.I)
# A time word is concrete only if a move number follows it in the same clause ("earlier, at move 19", "an early slip at
# move 15"). A number before it does not count: "after move 33 ... despite a few later mistakes" was an invented claim.
TIMING_REACH = 25
MAX_ATTEMPTS = 2  # the first draft, plus one rewrite after the model is told why its draft was rejected
_VAGUE = re.compile(r"\b(much|far|significantly|dramatically|greatly|considerably|a lot)\s+(higher|lower|better|worse|more|less|stronger|weaker)\b", re.I)

SYSTEM = (
    "You are the coach on Strategix, a site for learning board games against AI. Write a short report on a finished "
    "game for the player: 3 to 5 sentences (at most 120 words), plain text, no lists, headings or markdown. You cannot "
    "see the board: use only the facts below, copy numbers exactly as written, and name moves exactly as written (for "
    "example 'column 4', 'the top-left square' or, in chess, 'Nf3'). Never describe threats, lines or pieces. Say how the game went, "
    "name the turning point given in the facts if there is one (call no other move decisive or the turning point), and end with one concrete lesson taken from the facts. Point to every "
    "moment as 'at move N', with the move numbers from the facts, instead of words for parts of the game. Compare "
    "chances only with the numbers given. Do not mention errors other than those listed. Be honest and encouraging."
)


def _pct(p: float) -> str:
    return f"{round(p * 100)}%"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def num(kind: ReportKind, ply: int) -> int:
    """The move number the report uses: every move in Tic-Tac-Toe and Connect Four; in chess, the usual full-move
    number (white's move and black's reply share one), matching the review's "2. Nf3"."""
    return ply // 2 + 1 if kind == "chess" else ply + 1


def move_name(kind: ReportKind, m: dict[str, Any], key: str = "cell") -> str:
    """A move from the review as the report writes it: a square, a column, or chess notation (stored by the review,
    since chess notation depends on the position)."""
    if kind == "chess":
        return (m["san"] if key == "cell" else m.get("best_san") or "").rstrip("+#")
    return place(kind, m[key])


def names_in(kind: ReportKind, text: str) -> set[str] | None:
    """Every move the text names, written as `move_name` writes them; None if it names an impossible column."""
    if kind == "chess":
        from app.domain.coach.chess_llm_coach import tokens
        return {t.rstrip("+#") for t in tokens(text)}
    found = mentioned(kind, text)
    return None if found is None else {place(kind, m) for m in found}


def report_facts(kind: ReportKind, analysis: dict[str, Any], opponent: str) -> tuple[list[str], set[str]]:
    """Fact sentences for the model and the template, and every move they name."""
    moves, summary = analysis["moves"], analysis["summary"]
    human = [m for m in moves if m["by"] == "human"]
    named: set[str] = set()
    game = GAME_NAME[kind]
    clean = sum(m["label"] in ("best", "good") for m in human)
    facts = [
        f"Game: {game} against the AI player '{opponent}'. The player {RESULT_WORDS[analysis['result']]} after {num(kind, len(moves) - 1)} moves in total.",
        f"The player's accuracy: {summary['human']['accuracy']}%. The AI's accuracy: {summary['ai']['accuracy']}%.",
        f"{clean} of the player's {len(human)} moves were rated best or good.",
    ]
    errors = {label: summary["human"]["counts"].get(label, 0) for label in ("inaccuracy", "mistake", "blunder")}
    if any(errors.values()):
        facts.append("The player's errors: " + ", ".join(f"{n} {label}{'s' if n > 1 else ''}" for label, n in errors.items() if n) + ".")
        wrong = [m for m in human if m["label"] in errors]
        facts.append("They came at " + _join([f"move {num(kind, m['ply'])} ({m['label']})" for m in wrong]) + ".")
        later = [m for m in human if m["ply"] > wrong[-1]["ply"]]
        if later:  # named by the first clean move, so "from move N on" and "after move N" both read correctly
            facts.append(f"The player's last error was move {num(kind, wrong[-1]['ply'])}. From move {num(kind, later[0]['ply'])} on, "
                         "every move by the player was rated best, good or forced.")
    else:
        facts.append("The player made no inaccuracies, mistakes or blunders.")
    if moves:
        peak = max(moves, key=lambda m: m["p_after"])
        start, end = _pct(moves[0]["p_before"]), _pct(moves[-1]["p_after"])
        if peak["p_after"] > moves[0]["p_before"] + 0.05:
            facts.append(f"The player's chance of winning with best play started at {start}, was highest at "
                         f"{_pct(peak['p_after'])} after move {num(kind, peak['ply'])} and ended at {end}.")
        else:
            facts.append(f"The player's chance of winning with best play started at {start} and ended at {end}.")
    for ply in sorted(analysis["critical"]):
        m = moves[ply]
        named.update((move_name(kind, m), move_name(kind, m, "best")))
        if m["by"] == "human":
            facts.append(f"Move {num(kind, ply)}, the player's {m['label']}: the player played {move_name(kind, m)} where the engine preferred "
                         f"{move_name(kind, m, 'best')}; the player's chance of winning fell from {_pct(m['p_before'])} to {_pct(m['p_after'])}.")
        else:  # the AI's error helps the player, so the player's chance rises
            facts.append(f"Move {num(kind, ply)}, the AI's {m['label']} (not the player's): the AI played {move_name(kind, m)} where the engine "
                         f"preferred {move_name(kind, m, 'best')}; the player's chance of winning rose from {_pct(m['p_before'])} to {_pct(m['p_after'])}.")
    if not analysis["critical"]:
        facts.append("No move by either side gave away much.")
    tp = turning_point(analysis)
    if tp:
        m, before = tp
        who = "the player's" if m["by"] == "human" else "the AI's"
        facts.append(f"The turning point (the biggest swing toward the final result) was move {num(kind, m['ply'])}, {who} move, "
                     f"when the player's chance of winning went from {_pct(before)} to {_pct(m['p_after'])}.")
    else:
        facts.append("There was no clear turning point.")
    worst = next((moves[p] for p in analysis["critical"] if moves[p]["by"] == "human"), None)
    if worst:
        facts.append(f"Lesson: at move {num(kind, worst['ply'])}, {move_name(kind, worst, 'best')} was the move to find.")
    elif analysis["result"] != "win":
        facts.append("Lesson: the player made no costly move; the result came from the AI's accurate play.")
    else:
        facts.append("Lesson: keep playing the same way; the player's moves held up against the engine.")
    return facts, named


def turning_point(analysis: dict[str, Any]) -> tuple[dict[str, Any], float] | None:
    """The move with the biggest change in the player's chance toward the final result, as drawn on the chances chart
    (each point compared with the one before). Toward 0 for a loss, toward 1 for a win, either way for a draw."""
    moves = analysis["moves"]
    if not moves:
        return None
    sign = {"win": 1, "loss": -1, "draw": 0}[analysis["result"]]
    best: tuple[float, dict[str, Any], float] | None = None
    prev = moves[0]["p_before"]
    for m in moves:
        delta = m["p_after"] - prev
        size = abs(delta) if sign == 0 else delta * sign
        if size >= TURNING_MIN and (best is None or size > best[0]):
            best = (size, m, prev)
        prev = m["p_after"]
    return (best[1], best[2]) if best else None


def template_report(kind: ReportKind, analysis: dict[str, Any], opponent: str) -> str:
    """The plain report, from the same review, shown when no model is available or its text fails the checks."""
    moves, summary = analysis["moves"], analysis["summary"]
    out = [f"You {RESULT_WORDS[analysis['result']]} against {opponent} after {num(kind, len(moves) - 1)} moves, with "
           f"{summary['human']['accuracy']}% accuracy (the AI: {summary['ai']['accuracy']}%)."]
    mine = [moves[p] for p in analysis["critical"] if moves[p]["by"] == "human"]
    theirs = [moves[p] for p in analysis["critical"] if moves[p]["by"] == "ai"]
    tp = turning_point(analysis)
    if tp:
        out.append(f"The turning point was move {num(kind, tp[0]['ply'])}, when your chance of winning went from {_pct(tp[1])} to {_pct(tp[0]['p_after'])}.")
    if mine:
        m = mine[0]
        out.append(f"Your costliest move was move {num(kind, m['ply'])}: you played {move_name(kind, m)}, but "
                   f"{move_name(kind, m, 'best')} was the move to find, and your chance of winning fell from {_pct(m['p_before'])} to {_pct(m['p_after'])}.")
    else:
        out.append("None of your moves gave away much.")
    if theirs:
        m = theirs[0]
        out.append(f"The AI slipped too, at move {num(kind, m['ply'])} ({move_name(kind, m)} instead of {move_name(kind, m, 'best')}).")
    return " ".join(out)


def check_report(kind: ReportKind, text: str, facts: list[str], named: set[str], result: str, turning: int | None = None) -> list[str]:
    """Reasons to reject the model's report (empty list means it passed)."""
    problems = []
    joined = "\n".join(facts)
    if not text.strip():
        problems.append("empty reply")
    if len(text) > MAX_CHARS:
        problems.append("too long")
    if "```" in text or re.search(r"^\s*[-*#]\s|\*\*", text, re.M):
        problems.append("used markdown")
    if THREAT_WORDS.search(text):
        problems.append("described threats or lines that the review does not mention")
    for m in _TIMING.finditer(text):
        if not _MOVE_REF.search(re.split(r"[.!?;]", text[m.end():m.end() + TIMING_REACH])[0]):
            problems.append(f"said when something happened without a move number ('{m.group(0)}')")
            break
    if _VAGUE.search(text):
        problems.append(f"made a comparison with no number behind it ('{_VAGUE.search(text).group(0)}')")  # type: ignore[union-attr]
    for sentence in re.split(r"(?<=[.!?])\s+", text):  # "turning point" or "decisive" only for the facts' turning point
        word = _TURNING.search(sentence)
        if word and (turning is None or not re.search(rf"\bmove {num(kind, turning)}\b", sentence)):
            where = f"; the turning point in the facts is move {num(kind, turning)}" if turning is not None else "; the facts name no turning point"
            problems.append(f"called a move '{word.group(0)}' that is not the turning point in the facts{where}")
            break
    if _CONTRADICTS[result].search(text):
        problems.append("contradicted the result")
    if kind == "chess":  # the digits inside moves (Nf3, e4) are checked as moves below, not as numbers
        from app.domain.coach.chess_llm_coach import _TOKEN
        joined, plain = _TOKEN.sub(" ", joined), _TOKEN.sub(" ", text)
    else:
        plain = text
    known = {float(n) for n in _NUMBER.findall(joined)}  # compared as values, so "100%" matches "100.0%"
    stray = sorted({n for n in _NUMBER.findall(plain) if float(n) not in known}, key=float)
    if stray:
        problems.append("used numbers that are not in the facts: " + ", ".join(stray))
    moves = names_in(kind, text)
    if moves is None:
        problems.append("named a column that does not exist")
    elif moves - named:
        problems.append("named moves the review does not mention: " + ", ".join(sorted(moves - named)))
    return problems


def write_report(kind: ReportKind, analysis: dict[str, Any], opponent: str, chat: Chat) -> dict[str, Any]:
    t0 = time.perf_counter()
    facts, named = report_facts(kind, analysis, opponent)
    fallback = template_report(kind, analysis, opponent)
    provider = model = None
    tp = turning_point(analysis)
    turning = tp[0]["ply"] if tp else None
    attempts, rejected = 0, []  # rejected: the problems of each draft that failed, in order

    def done(source: str, body: str, problems: list[str], note: str = "") -> dict[str, Any]:
        return {"version": VERSION, "text": body.strip(), "source": source, "provider": provider, "model": model, "facts": facts,
                "problems": problems, "note": note, "attempts": attempts, "rejected": rejected,
                "ms": round((time.perf_counter() - t0) * 1000, 1)}

    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "Facts from the engine's review:\n" + "\n".join(f"- {f}" for f in facts)}]
    problems: list[str] = []
    while attempts < MAX_ATTEMPTS:
        try:
            reply = chat(messages, None)
        except ChatFailed as exc:
            if attempts:  # the rewrite could not be fetched: the first draft's problems stand
                break
            return done("template", fallback, [], f"No AI report: {exc}" if str(exc) else "No AI report available.")
        attempts += 1
        provider, model = reply.get("provider"), reply.get("model")
        text = reply.get("content") or ""
        problems = check_report(kind, text, facts, named, analysis["result"], turning)
        if not problems:
            return done("llm", text, [])
        rejected.append(problems)
        # The checker acts as a critic: the model sees exactly what failed and rewrites once.
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "That report was rejected by the fact check: " + "; ".join(problems)
                      + ". Rewrite it, fixing only these points and keeping to the same rules."}]
    return done("template", fallback, problems, "The AI report failed its checks, so the plain report is shown.")

"""Strategix's agents described in textbook terms (Russell and Norvig, chapter 2), with links to the code that does the work.

Numbers that come from trained models are read from the model files, so the page never drifts from the code.
"""
from typing import Any

from app.domain.agents.qlearning import load_model

PEAS: dict[str, dict[str, str]] = {
    "tictactoe": {
        "performance": "Win, otherwise draw; never lose at full strength. At lower levels: a fair game that a person can win.",
        "environment": "A 3 × 3 board and one opponent: a person, or another agent in the Arena.",
        "actuators": "Placing its mark in an empty square (the move it returns).",
        "sensors": "The whole board, sent with every move request.",
    },
    "connect4": {
        "performance": "Win, otherwise draw; at lower levels a fair game. Measured in the Arena by results against other agents.",
        "environment": "A 6 × 7 grid where discs fall to the lowest free cell, and one opponent.",
        "actuators": "Dropping a disc into a column that is not full.",
        "sensors": "The list of columns played so far, which fixes the whole position.",
    },
}

PROPERTIES: list[dict[str, str]] = [
    {"property": "Observable", "value": "Fully", "why": "The agent sees every square; nothing is hidden."},
    {"property": "Agents", "value": "Multi-agent, competitive", "why": "Two players with opposite goals: one's win is the other's loss (zero-sum)."},
    {"property": "Deterministic", "value": "Yes", "why": "A move always has the same result; there are no dice. Only the opponent's reply is unknown."},
    {"property": "Episodic", "value": "No, sequential", "why": "Every move changes what is possible later, so agents must look ahead."},
    {"property": "Static", "value": "Yes", "why": "The board does not change while the agent thinks. The Connect Four clock limits thinking but never changes the score."},
    {"property": "Discrete", "value": "Yes", "why": "Finitely many positions and moves."},
    {"property": "Known", "value": "Yes", "why": "The rules are programmed in; the agents do not have to learn what a move does."},
]

PLAYER_NOTE = (
    "One part of the environment is not fully observable: the person. Whether you are focused or careless is hidden, "
    "so the Profile page infers it with a hidden Markov model, and the Adaptive level acts on that estimate."
)


def agent_types() -> list[dict[str, Any]]:
    versions = load_model()["versions"]
    newest = max(versions.values(), key=lambda v: v["episodes"])
    return [
        {
            "id": "simple-reflex", "type": "Simple reflex agent",
            "definition": "Chooses an action from the current percept alone, using condition-action rules. No memory, no look-ahead.",
            "agents": ["Reflex AI (Tic-Tac-Toe)"],
            "percept": "The board now", "state": "None", "decide": "First matching rule: win, block, centre, corner, side", "act": "Place a mark",
            "code": "app/domain/agents/ttt_reflex.py",
            "limit": "It cannot see two moves ahead, so a fork (two threats at once) beats it.",
        },
        {
            "id": "model-based", "type": "Model-based reflex agent",
            "definition": "Keeps an internal state about the parts of the world it cannot see, updates it from each percept, then applies rules to that state.",
            "agents": ["Adaptive difficulty controller"],
            "percept": "Your finished games", "state": "Your recent accuracy, results and error rate",
            "decide": "Fuzzy rules (Mamdani): e.g. IF accuracy is high AND results are even THEN challenge is tough",
            "act": "Set the search depth and slip rate of the Adaptive opponent",
            "code": "app/domain/modelling/fuzzy.py",
            "limit": "Its action is choosing a difficulty, not a move; the moves come from the search agent it configures.",
        },
        {
            "id": "goal-based", "type": "Goal-based agent",
            "definition": "Considers sequences of actions and picks one that reaches a goal state, here a won game.",
            "agents": ["Search AI · Hard (Tic-Tac-Toe)"],
            "percept": "The board now", "state": "The game tree it builds while searching",
            "decide": "Minimax with alpha-beta to the end of the game", "act": "Play a move on a winning (or drawing) path",
            "code": "app/domain/agents/minimax.py",
            "limit": "Only practical when the whole tree is small enough. It also prefers faster wins, which is a small utility on top of the goal.",
        },
        {
            "id": "utility-based", "type": "Utility-based agent",
            "definition": "When the goal is out of reach of search, rates how good each state is with a utility function and maximises the expected utility.",
            "agents": ["Search AI (Connect Four)", "Learned evaluation correction", "MCTS"],
            "percept": "The moves so far", "state": "A search tree cut off at a depth or a time limit",
            "decide": "Alpha-beta to a depth, scoring cut-off positions by open lines and the centre (or a learned correction); MCTS uses win rates from random playouts instead",
            "act": "Drop a disc in the highest-rated column",
            "code": "app/domain/agents/connect4_search.py · app/domain/agents/mcts.py",
            "limit": "Only as good as its utility function past the search horizon.",
        },
        {
            "id": "learning", "type": "Learning agent",
            "definition": "Improves its own performance from experience. Its four parts: a performance element that acts, a critic that judges the outcome, a learning element that changes the performance element, and a problem generator that suggests exploratory actions.",
            "agents": ["Learning AI (Tic-Tac-Toe)"],
            "percept": "The board now", "state": f"A table of learned values for {len(newest['q']):,} positions (Q-table)",
            "decide": "Look up the move with the highest learned value", "act": "Place a mark",
            "code": "app/domain/agents/qlearning.py · app/training/tictactoe_qlearning.py",
            "limit": f"It knows only what self-play showed it: the newest version trained on {newest['episodes']:,} games.",
            "parts": [
                {"part": "Performance element", "here": "QAgent: plays the move with the highest Q-value; no search at play time.", "code": "domain/agents/qlearning.py"},
                {"part": "Critic", "here": "The game result as a reward: +1 for a win, 0 for a draw, and the negated value of the opponent's best reply in between (negamax).", "code": "training/tictactoe_qlearning.py · self_play"},
                {"part": "Learning element", "here": "The Q-learning update Q(s,a) ← Q(s,a) + α (target − Q(s,a)), with α = 0.3.", "code": "training/tictactoe_qlearning.py · self_play"},
                {"part": "Problem generator", "here": "ε-greedy exploration: a random move with chance ε, which falls from 1 to 0.05 over the first 60% of training.", "code": "training/tictactoe_qlearning.py · self_play"},
            ],
        },
        {
            "id": "tool-using", "type": "Tool-using agent",
            "definition": "Perceives a situation, decides which tools to call to gather facts, then acts on what the tools return.",
            "agents": ["Coach (rules)", "Coach (language model)"],
            "percept": "The position and whose turn it is", "state": "The facts its tools returned",
            "decide": "Ordered rules over those facts: win, block, forced win, traps, your last move, the engine's plan. The language-model coach also chooses which moves to check with tools before it explains",
            "act": "Advice and a suggested move. The move always comes from the engine; the language model's text is checked and replaced by the rule advice if it names a move nobody checked",
            "code": "app/domain/coach/tools.py · rule_coach.py · llm_coach.py",
            "limit": "The rule coach speaks in fixed templates. The language-model coach reads better but depends on a free hosted model, so it is rate-limited and falls back to the rules when unavailable.",
        },
    ]


def catalogue() -> dict[str, Any]:
    return {"peas": PEAS, "properties": PROPERTIES, "player_note": PLAYER_NOTE, "types": agent_types()}

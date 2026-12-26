"""Elo ratings for people playing each other online.

A new player starts at 1200. The K-factor (how far one game moves a rating) is 40 for a player's first 10 rated
games, so a newcomer finds their level quickly, then 20.
"""
START = 1200
NEW_GAMES, K_NEW, K = 10, 40, 20


def expected(a: float, b: float) -> float:
    """The score `a` is expected to take from `b` (win = 1, draw = 0.5)."""
    return 1 / (1 + 10 ** ((b - a) / 400))


def k_factor(games: int) -> int:
    return K_NEW if games < NEW_GAMES else K


def update(a: int, b: int, score_a: float, games_a: int, games_b: int) -> tuple[int, int]:
    """New ratings after one game; score_a is 1, 0.5 or 0 from a's side."""
    ea = expected(a, b)
    return round(a + k_factor(games_a) * (score_a - ea)), round(b + k_factor(games_b) * ((1 - score_a) - (1 - ea)))

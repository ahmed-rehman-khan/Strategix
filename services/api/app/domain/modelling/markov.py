"""Markov-chain prediction of a player's next move.

An order-k model assumes the next move depends only on the player's previous k moves in the same game. It counts
what followed each context and predicts the most frequent legal follow-up. When a context has never been seen it
backs off to the shorter context (order k-1, ..., order 0 = overall move frequencies).

Evaluation is prequential ("predict, then learn"): each move is predicted from everything seen before it, then
added to the counts. That is exactly how the model would be used live, and it never peeks at the future.
"""
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

Context = tuple[int, ...]
Step = tuple[list[int], int]  # (legal moves, move played)
START = -1


@dataclass
class MarkovModel:
    order: int
    counts: dict[Context, Counter[int]] = field(default_factory=lambda: defaultdict(Counter))

    def _contexts(self, history: Sequence[int]) -> list[Context]:
        padded = [START] * self.order + list(history)
        return [tuple(padded[len(padded) - k:]) if k else () for k in range(self.order, -1, -1)]

    def predict(self, history: Sequence[int], legal: Sequence[int], prior: Sequence[int] = ()) -> int:
        """Most likely next move. Ties are broken by `prior` (a preference order), then by the lowest index."""
        rank = {m: i for i, m in enumerate(prior)}
        for ctx in self._contexts(history):
            seen = self.counts.get(ctx)
            if seen and any(seen[m] for m in legal):
                return max(legal, key=lambda m: (seen[m], -rank.get(m, len(rank)), -m))
        return min(legal, key=lambda m: (rank.get(m, len(rank)), m))

    def update(self, history: Sequence[int], move: int) -> None:
        for ctx in self._contexts(history):
            self.counts[ctx][move] += 1

    def table_size(self) -> int:
        """Number of stored (context, move) counts: the memory cost that grows with the order."""
        return sum(len(c) for c in self.counts.values())


def prequential(games: Sequence[Sequence[Step]], order: int, prior: Sequence[int] = ()) -> dict[str, float]:
    """Predict every move from the past only. `games` are in the order they were played."""
    model, hits, total = MarkovModel(order), 0, 0
    for steps in games:
        history: list[int] = []
        for legal, move in steps:
            if len(legal) > 1:  # a forced move is not a prediction
                hits += model.predict(history, legal, prior) == move
                total += 1
            model.update(history, move)
            history.append(move)
    return {"order": order, "accuracy": hits / total if total else 0.0, "predictions": total, "table_size": model.table_size()}


def chance_baseline(games: Sequence[Sequence[Step]]) -> float:
    """Expected accuracy of guessing uniformly among the legal moves."""
    probs = [1 / len(legal) for steps in games for legal, _ in steps if len(legal) > 1]
    return sum(probs) / len(probs) if probs else 0.0


def report(games: Sequence[Sequence[Step]], prior: Sequence[int] = (), orders: Sequence[int] = (0, 1, 2)) -> dict[str, object]:
    return {"chance": chance_baseline(games), "orders": [prequential(games, k, prior) for k in orders]}

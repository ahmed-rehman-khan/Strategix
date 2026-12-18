"""A discrete hidden Markov model of a player's form.

Hidden states: the player's form, which we cannot see ("focused" or "careless").
Observations: the quality of each move, which the engine can measure (0 good, 1 inaccuracy, 2 mistake/blunder).
Learning: Baum-Welch (expectation-maximisation with the scaled forward-backward algorithm), several random restarts.
Inference: filtering (the chance of each state now), smoothing (in hindsight) and Viterbi (the single most likely
sequence of states).
"""
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

Arr = NDArray[np.float64]
STATE_NAMES = ("Focused", "Careless")
SYMBOL_NAMES = ("Good move", "Inaccuracy", "Mistake or blunder")


@dataclass
class HMM:
    pi: Arr  # start probabilities, shape (S,)
    a: Arr  # transitions, a[i, j] = P(next state j | state i)
    b: Arr  # emissions, b[i, k] = P(symbol k | state i)

    # ---- inference ----
    def _forward(self, obs: Sequence[int]) -> tuple[Arr, Arr]:
        t_len, s = len(obs), len(self.pi)
        alpha, scale = np.zeros((t_len, s)), np.zeros(t_len)
        alpha[0] = self.pi * self.b[:, obs[0]]
        for t in range(t_len):
            if t:
                alpha[t] = (alpha[t - 1] @ self.a) * self.b[:, obs[t]]
            scale[t] = alpha[t].sum() or 1e-300
            alpha[t] /= scale[t]
        return alpha, scale

    def _backward(self, obs: Sequence[int], scale: Arr) -> Arr:
        t_len = len(obs)
        beta = np.ones((t_len, len(self.pi)))
        for t in range(t_len - 2, -1, -1):
            beta[t] = (self.a @ (self.b[:, obs[t + 1]] * beta[t + 1])) / scale[t + 1]
        return beta

    def log_likelihood(self, obs: Sequence[int]) -> float:
        return float(np.log(self._forward(obs)[1]).sum()) if len(obs) else 0.0

    def filtered(self, obs: Sequence[int]) -> Arr:
        """P(state at t | moves up to t): what a live system could know at each moment."""
        return self._forward(obs)[0]

    def smoothed(self, obs: Sequence[int]) -> Arr:
        """P(state at t | all moves): the best estimate in hindsight."""
        alpha, scale = self._forward(obs)
        gamma = alpha * self._backward(obs, scale)
        return gamma / gamma.sum(axis=1, keepdims=True)

    def viterbi(self, obs: Sequence[int]) -> list[int]:
        t_len = len(obs)
        if not t_len:
            return []
        la, lb = np.log(self.a + 1e-300), np.log(self.b + 1e-300)
        delta = np.log(self.pi + 1e-300) + lb[:, obs[0]]
        back = np.zeros((t_len, len(self.pi)), dtype=int)
        for t in range(1, t_len):
            cand = delta[:, None] + la
            back[t] = cand.argmax(axis=0)
            delta = cand.max(axis=0) + lb[:, obs[t]]
        path = [int(delta.argmax())]
        for t in range(t_len - 1, 0, -1):
            path.append(int(back[t][path[-1]]))
        return path[::-1]

    def to_dict(self) -> dict[str, Any]:
        return {"pi": self.pi.tolist(), "a": self.a.tolist(), "b": self.b.tolist()}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "HMM":
        return HMM(np.array(d["pi"]), np.array(d["a"]), np.array(d["b"]))


def _random_hmm(rng: np.random.Generator, states: int, symbols: int) -> HMM:
    def rows(n: int, m: int) -> Arr:
        x = rng.random((n, m)) + 0.5
        return x / x.sum(axis=1, keepdims=True)
    return HMM(rows(1, states)[0], rows(states, states), rows(states, symbols))


def _em_step(m: HMM, seqs: Sequence[Sequence[int]]) -> tuple[HMM, float]:
    s, k = m.b.shape
    pi, a_num, b_num, ll = np.zeros(s), np.zeros((s, s)), np.zeros((s, k)), 0.0
    for obs in seqs:
        alpha, scale = m._forward(obs)
        beta = m._backward(obs, scale)
        gamma = alpha * beta
        gamma /= gamma.sum(axis=1, keepdims=True)
        o = np.asarray(obs)
        pi += gamma[0]
        # Expected transitions summed over time: sum_t alpha_t(i) a_ij b_j(o_t+1) beta_t+1(j) / c_t+1 (with scaling
        # each time step's terms already sum to 1).
        nxt = (m.b[:, o[1:]].T * beta[1:]) / scale[1:, None]
        a_num += m.a * (alpha[:-1].T @ nxt)
        for sym in range(k):
            b_num[:, sym] += gamma[o == sym].sum(axis=0)
        ll += float(np.log(scale).sum())
    smooth = 1e-3  # a tiny pseudo-count keeps every probability above zero
    return HMM(
        (pi + smooth) / (pi + smooth).sum(),
        (a_num + smooth) / (a_num + smooth).sum(axis=1, keepdims=True),
        (b_num + smooth) / (b_num + smooth).sum(axis=1, keepdims=True),
    ), ll


def fit(seqs: Sequence[Sequence[int]], states: int = 2, symbols: int = 3, iters: int = 60,
        restarts: int = 5, seed: int = 0) -> tuple[HMM, list[float]]:
    """Baum-Welch from several random starts; keep the best. Returns the model and its log-likelihood curve."""
    seqs = [s for s in seqs if len(s) >= 2]
    rng = np.random.default_rng(seed)
    best: tuple[HMM, list[float]] | None = None
    for _ in range(restarts):
        m, curve = _random_hmm(rng, states, symbols), []
        for _ in range(iters):
            m, ll = _em_step(m, seqs)
            curve.append(ll)
            if len(curve) > 1 and abs(curve[-1] - curve[-2]) < 1e-4:
                break
        if best is None or curve[-1] > best[1][-1]:
            best = (m, curve)
    assert best is not None
    return order_states(best[0]), best[1]


def order_states(m: HMM) -> HMM:
    """EM finds states in an arbitrary order; put the state most likely to play a good move first ("Focused")."""
    idx = np.argsort(-m.b[:, 0])
    return HMM(m.pi[idx], m.a[np.ix_(idx, idx)], m.b[idx])

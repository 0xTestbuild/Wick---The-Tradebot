"""The AI check: a small machine learning model that runs on this computer.

It learns the next day's price change from the asset's own past: changes over 1, 5 and 21 days, how much the price swings, and its
distance from the 50 and 200 day averages (ridge regression, retrained every 21 days). It is tested on the last 250 days as if
they were the future: every test forecast uses only earlier days. The yardstick is the plain guess that the price stays the same.

It can veto a new trade. It has no way to start a trade, change a size, or touch an exit.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

TEST, REFIT, MIN_TRAIN, PENALTY = 250, 21, 400, 10.0


@dataclass(frozen=True)
class Check:
    ready: bool
    text: str
    forecast: float | None = None       # expected change until the next day, as a fraction
    error: float | None = None          # average miss of the model in the test, as a fraction
    naive: float | None = None          # average miss of "no change"
    hits: float | None = None           # how often the direction was right
    tests: int = 0

    @property
    def leads(self) -> bool:
        """Its misses are smaller by more than a rounding difference."""
        return self.ready and self.error < 0.995 * self.naive

    def vetoes(self, cost: float) -> bool:
        """Say no when the model expects a fall that is larger than the cost of buying and selling."""
        return self.ready and self.forecast < -cost


def features(c: np.ndarray) -> np.ndarray:
    n, lc = len(c), np.log(c)
    x = np.full((n, 6), np.nan)
    for k, d in enumerate((1, 5, 21)):
        x[d:, k] = lc[d:] - lc[:-d]
    r = np.r_[np.nan, np.diff(lc)]
    win = np.lib.stride_tricks.sliding_window_view
    x[21:, 3] = win(r[1:], 21).std(axis=1)
    for k, d in ((4, 50), (5, 200)):
        x[d - 1:, k] = lc[d - 1:] - np.log(win(c, d).mean(axis=1))
    return x


def fit(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    m, s = x.mean(0), x.std(0) + 1e-12
    z = np.c_[np.ones(len(x)), (x - m) / s]
    p = np.eye(z.shape[1]) * PENALTY
    p[0, 0] = 0
    return np.linalg.solve(z.T @ z + p, z.T @ y), m, s


def use(w: tuple[np.ndarray, np.ndarray, np.ndarray], x: np.ndarray) -> np.ndarray:
    return np.c_[np.ones(len(x)), (x - w[1]) / w[2]] @ w[0]


def score(err: float, naive: float) -> str:
    gap = err / naive - 1 if naive else 0.0
    return "about the same as" if abs(gap) < 0.005 else f"{abs(gap):.1%} {'larger' if gap > 0 else 'smaller'} than"


def check(close: np.ndarray) -> Check:
    c = np.asarray(close, float)
    start = 199
    if len(c) - start - 1 < MIN_TRAIN + TEST:
        return Check(False, "Not enough history for the AI yet")
    x = features(c)[start:]
    y = c[start + 1:] / c[start:-1] - 1                    # y[i] is known one day after x[i]
    n = len(y)
    out = np.empty(TEST)
    for a in range(0, TEST, REFIT):
        first = n - TEST + a
        w = fit(x[:first], y[:first])                      # the last training outcome is the price of the forecast day itself
        b = min(a + REFIT, TEST)
        out[a:b] = use(w, x[first:n - TEST + b])
    real = y[-TEST:]
    err, naive = float(np.abs(out - real).mean()), float(np.abs(real).mean())
    moved = real != 0
    f = float(use(fit(x[:n], y), x[-1:])[0])
    return Check(True, f"Over the last {TEST} days its misses were {score(err, naive)} assuming no change", f, err, naive, float((np.sign(out[moved]) == np.sign(real[moved])).mean()), TEST)

"""The rules taken from popular open source bots."""
import numpy as np
import pytest

from wick_companion import popular
from wick_companion.active import Candles


def bars(n=700, seed=3):
    g = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(g.normal(0, 0.02, n)))
    o = np.r_[100, c[:-1]]
    return Candles(np.arange(n) * 86400.0, o, np.maximum(o, c) * (1 + g.random(n) / 50), np.minimum(o, c) * (1 - g.random(n) / 50), c, np.zeros(n))


@pytest.mark.parametrize("name", popular.SOURCES)
def test_no_rule_looks_ahead(name):
    b = bars()
    buy, leave, stop = popular.signals(name, b, "1d")
    for n in (300, 455, 699):
        x, y, s = popular.signals(name, b.upto(n), "1d")
        assert np.array_equal(x, buy[:n]) and np.array_equal(y, leave[:n]) and np.allclose(s[13:], stop[13:n])


def test_rules_trade_somewhere():
    many = [bars(3000, s) for s in range(6)]
    for name in popular.SOURCES:
        assert sum(popular.signals(name, b, "1d")[0].sum() for b in many) > 0, name
        assert sum(popular.signals(name, b, "1d")[1].sum() for b in many) > 0, name


@pytest.mark.parametrize("name", popular.CLOSES)
def test_closing_prices_are_enough(name):
    b = bars()
    flat = Candles(b.t, b.o, np.maximum(b.o, b.c), np.minimum(b.o, b.c), b.c, b.gap)
    x, y = popular.rule(name, b), popular.rule(name, flat)
    assert np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1])


def test_against_known_values():
    c = np.r_[np.linspace(100, 50, 300), np.linspace(50, 120, 300)]
    b = Candles(np.arange(600) * 86400.0, c, c + 1, c - 1, c, np.zeros(600))
    assert popular.supertrend(b, 10, 3)[250] == False and popular.supertrend(b, 10, 3)[500] == True     # noqa: E712
    s = popular.sar(b)
    assert s[250] > c[250] and s[500] < c[500]
    assert popular.rsi(c, 14)[250] < 1 and popular.rsi(c, 14)[599] > 99
    buy, _ = popular.rule("golden", b)
    assert not buy[299] and buy[599]

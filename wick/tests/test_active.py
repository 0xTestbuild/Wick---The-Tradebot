"""The active rules and the practice run of the six robots, on invented prices."""
import numpy as np
import pytest
from conftest import WICK  # noqa: F401  (puts the companion on the path)

from wick_companion import active, six
from wick_companion.active import HOUR, Candles

START = 1_788_220_800.0             # 2026-09-01 00:00 UTC
DAYS = 260


def walk(seed: int, days: int = DAYS, swing: float = 0.004) -> Candles:
    r = np.random.default_rng(seed)
    n = days * 24
    c = 100 * np.exp(np.cumsum(r.normal(0, swing, n)))
    o = np.r_[100, c[:-1]]
    w = np.abs(r.normal(0, swing / 2, n)) * c
    return Candles(START - days * 86400 + np.arange(n) * HOUR, o, np.maximum(o, c) + w, np.minimum(o, c) - w, c, np.full(n, 1e-4))


@pytest.mark.parametrize("rule", active.RULES)
def test_a_signal_never_changes_when_later_prices_arrive(rule):
    h = walk(1)
    b, d = active.group(h, "4h", True), active.group(h, "1d", True)
    full = active.signals(rule, b, "4h", True, d)
    for n in (900, 1100, 1400):
        t = b.t[n - 1] + 4 * HOUR
        part = active.signals(rule, b.upto(n), "4h", True, d.upto(int((d.t + 86400 <= t).sum()) + 1))
        for x, y in zip(full, part, strict=True):
            np.testing.assert_allclose(np.nan_to_num(x[n - 50:n]).astype(float), np.nan_to_num(y[-50:]).astype(float), rtol=1e-9)


def test_new_york_time_and_days():
    t = np.array([six.seconds(x) for x in ("2026-03-08T06:30:00", "2026-03-08T07:30:00", "2026-11-01T05:30:00", "2026-11-01T06:30:00", "2026-07-01T21:00:00", "2026-07-01T20:00:00")])
    assert (active.ny(t) // HOUR % 24).tolist() == [1, 3, 1, 1, 17, 16]
    k = active.bucket(t[-2:], "1d", False)
    assert k[0] == k[1] + 1                                         # 17:00 in New York begins the next day


def market(days: int = 60):
    got = {}
    for i, s in enumerate(six.KIND):
        h = walk(i + 10)
        got[s] = (h, active.group(h, "1d", True) if six.KIND[s] == "stock" else None)
    end = START
    return got, end - days * 86400, end


def known(got, t):
    return {s: (six.complete(h, t), None if d is None else d.upto(int((d.t + 86400 <= t).sum()))) for s, (h, d) in got.items()}


def test_the_run_does_not_depend_on_when_it_is_called_and_starts_empty(tmp_path):
    got, a, z = market()
    for name, steps in (("once", 1), ("often", 37)):
        six.run(tmp_path / name, a, lambda n: (known(got, n), {}))
        for i in range(1, steps + 1):
            t = a + (z - a) * i / steps
            doc = six.run(tmp_path / name, t, lambda n: (known(got, n), {}))
        if name == "once":
            first = doc
    for x, y in zip(first["characters"], doc["characters"], strict=True):
        assert x["closed"] == y["closed"] and x["open"] == y["open"] and x["equity"] == y["equity"] and x["history"] == y["history"]
        assert x["trades_total"] > 0 and all(six.seconds(t["bought_at"]) >= a for t in (*x["closed"], *x["open"]))
        assert x["equity"] == pytest.approx(1000 + x["realized"] + x["open_result"], abs=0.02)
        assert x["cash"] >= 0 and x["costs"] > 0 and len(x["open"]) <= 50


def test_missing_prices_hold_a_robot_back_and_it_catches_up(tmp_path):
    got, a, z = market(20)
    six.run(tmp_path, a, lambda n: (known(got, n), {}))
    gap = known(got, z)
    del gap["EUR/USD"]
    doc = six.run(tmp_path, z, lambda n: (gap, {"EUR/USD": "OANDA did not answer"}))
    c = {x["key"]: x for x in doc["characters"]}
    assert "EUR/USD" in c["nightveil"]["problem"] and c["nightveil"]["checked_until"] == six.iso(a) and not c["drake"]["problem"]
    assert not {x["key"]: x for x in six.run(tmp_path, z + 60, lambda n: (known(got, n), {}))["characters"]}["nightveil"]["problem"]


def test_the_fall_limit_stops_purchases_until_the_owner_goes_on(tmp_path):
    got, a, z = market(30)
    r, acc = six.ROBOTS["drake"], six.fresh(a)
    ms = {s: six.prepare(r, s, *got[s]) for s in r.symbols}
    acc["fallen"] = six.iso(a)
    six.advance(r, acc, ms, z)
    assert not acc["open"] and not acc["closed"] and acc["cash"] == 1000
    assert six.view("drake", acc, ms, z, "")["bottom"]["word"] == "PAUSE"
    (tmp_path / "state.json").write_text(__import__("json").dumps({k: six.fresh(a) | ({"fallen": six.iso(a)} if k == "drake" else {}) for k in six.ROBOTS}))
    six.run(tmp_path, a + 1, lambda n: (known(got, n), {}), go_on="drake")
    assert __import__("json").loads((tmp_path / "state.json").read_text())["drake"]["fallen"] is None


def test_a_pair_in_yen_is_paid_in_dollars():
    assert six.result("USD/JPY", 100, 110) == pytest.approx(10 / 110)
    assert six.result("EUR/USD", 1.0, 1.1) == pytest.approx(0.1)

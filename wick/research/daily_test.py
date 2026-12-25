"""The daily candle test as laid down in PLAN_DAILY.md. Prices come from `cryptobot_test.py fetch`.

python wick/research/daily_test.py   -> results in daily_results.json
"""
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import datetime

import numpy as np
from active_test import COIN, HERE, holding, stamp
from cryptobot_test import CORE, DEAR, YEARS, cut, load, market, measure
from wick_companion import six, trend

SIZES = ("4h", "1d")
RULES = ("crypto-bot rules", "Keycap Cat's own rule", "Vault Drake's own rule")


def quiet(a: dict, first: float, last: float) -> int:
    """The longest time without a new trade, in days."""
    at = sorted([datetime.fromisoformat(x["bought_at"]).timestamp() for x in a["closed"]] + [x["at"] for x in a["open"].values()])
    return round(float(np.diff([first, *at, last]).max()) / 86400)


def run(job: tuple[str, str]) -> tuple[str, str, dict]:
    rule, size = job
    six.FALL = 9.0
    six.SIDE = six.SIDE | {"crypto": DEAR}
    if rule == RULES[0]:
        r = replace(six.ROBOTS["keycap"], trend=True, short=False)
        ms = {f"{s}/USD": market(s, CORE | {"short": False, "span": size}) for s in COIN}
        assert (trend.RISK, trend.DAILY) == (0.005, 0.03)
    else:
        r = replace(six.ROBOTS["keycap" if rule == RULES[1] else "drake"], size=size, trend=False)
        ms = {f"{s}/USD": six.prepare(r, f"{s}/USD", load(s, "1h")[0]) for s in COIN}
    r = replace(r, symbols=tuple(ms))
    out = {}
    for w, y in YEARS.items():
        first, last = map(stamp, y)
        a = six.fresh(first)
        six.advance(r, a, {s: cut(m, first, last) for s, m in ms.items() if m.h.t[0] < last and np.any((m.h.t >= first) & (m.h.t < last))}, last)
        out[w] = measure(a, first, last) | {"quiet_days": quiet(a, first, last)}
    return rule, size, out


def main() -> None:
    closes = {}
    for s in COIN:
        h = load(s, "1h")[0]
        closes[s] = (h.t + 3600, h.c)
    out: dict = {"hold": {w: holding(COIN, closes, *map(stamp, y)) for w, y in YEARS.items()}}
    print("holding", out["hold"])
    with ProcessPoolExecutor(4) as pool:
        for rule, size, x in pool.map(run, [(r, s) for r in RULES for s in SIZES]):
            out.setdefault(rule, {})[size] = x
            print(f"{rule:24}{size:4}" + " | ".join(f"{w} {z['growth']:+7.1%} fall {z['fall']:.0%} {z['per_week']:.1f}/w won {z['won']:.0%} quiet {z['quiet_days']}d costs ${z['costs']:.0f}" for w, z in x.items()))
    (HERE / "daily_results.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()

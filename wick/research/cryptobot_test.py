"""The crypto-bot test as laid down in PLAN_CRYPTOBOT.md, run with the engine of the practice run.

python wick/research/cryptobot_test.py fetch     -> prices, taker volume and funding into a folder outside the repository. 2023 and 2024 are left out
python wick/research/cryptobot_test.py options   -> the core and each option, results in cryptobot_options.json
python wick/research/cryptobot_test.py robots    -> the robots with their own coin rules and with the trend rules, results in cryptobot_robots.json
"""
import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import replace

import numpy as np
from active_test import COIN, FX, HERE, HOURS, INDEX, stamp

from wick_companion import active, six, trend
from wick_companion.active import Candles

FLOW, FUND = HOURS.parent / "flow", HOURS.parent / "funding"
YEARS = {"choose": ("2018-01-01", "2021-01-01"), "test": ("2021-01-01", "2023-01-01"), "new": ("2026-01-01", "2026-12-01")}
DEAR, CHEAP = 0.0027, 0.0008        # costs of a side: practice run, futures exchange
SPANS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
CORE = {"span": "4h", "filter": True, "short": True, "exit": "trail", "risk": 0.005, "daily": 0.01, "more": "", "coins": COIN}
OPTIONS = {"core": {}, "candles 15m": {"span": "15m", "coins": COIN[:3]}, "candles 1h": {"span": "1h"}, "candles 1d": {"span": "1d"}, "no 50 day average": {"filter": False}, "no shorts": {"short": False},
           "exit at 20 candle low, no shorts": {"exit": "low20", "short": False}, "risk 1%": {"risk": 0.01}, "daily limit 3%": {"daily": 0.03}, "taker volume": {"more": "taker"}, "volume": {"more": "volume"}, "BTC, ETH, SOL": {"coins": COIN[:3]}}


def fetch() -> None:
    from fetch_hours import get
    FLOW.mkdir(parents=True, exist_ok=True)
    FUND.mkdir(exist_ok=True)
    months = [(y, m) for y in (*range(2017, 2023), 2025, 2026) for m in range(1, 13) if (2017, 8) <= (y, m) <= (2026, 11)]

    def rows(url: str) -> list[list[str]]:
        z = get(url)
        if z is None:
            return []                                       # not listed yet
        f = zipfile.ZipFile(io.BytesIO(z))
        return [q for q in (line.split(",") for line in f.read(f.namelist()[0]).decode().splitlines()) if q[0].isdigit()]

    def one(job: tuple[str, str]) -> None:
        s, size = job
        if size == "funding":
            got = [(int(q[0]) / 1e3, float(q[2])) for y, m in months if y >= 2020 for q in rows(f"https://data.binance.vision/data/futures/um/monthly/fundingRate/{s}USDT/{s}USDT-fundingRate-{y}-{m:02}.zip")]
            np.save(FUND / f"{s}.npy", np.array(sorted(got)))
            return
        got = [(int(q[0]) / (1e6 if len(q[0]) > 13 else 1e3), *map(float, q[1:6]), float(q[9])) for y, m in months for q in rows(f"https://data.binance.vision/data/spot/monthly/klines/{s}USDT/{size}/{s}USDT-{size}-{y}-{m:02}.zip")]
        np.save(FLOW / f"{s}-{size}.npy", np.array(sorted(set(got))))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, [(s, "1h") for s in COIN] + [(s, "15m") for s in COIN[:3]] + [(s, "funding") for s in COIN]))


# --- one version of the rules on the candles of the engine ---
def load(s: str, size: str) -> tuple[Candles, np.ndarray, np.ndarray]:
    x = np.load(FLOW / f"{s}-{size}.npy")
    return Candles(*x.T[:5], np.zeros(len(x))), x[:, 5], x[:, 6]


def bars(h: Candles, span: int) -> tuple[Candles, np.ndarray]:
    k = h.t // span
    first = np.r_[0, np.flatnonzero(np.diff(k)) + 1]
    last = np.r_[first[1:] - 1, len(h) - 1]
    return Candles(h.t[first], h.o[first], np.maximum.reduceat(h.h, first), np.minimum.reduceat(h.l, first), h.c[last], h.gap[first]), first


def market(s: str, v: dict) -> six.Market:
    h, vol, taker = load(s, "15m" if v["span"] == "15m" else "1h")
    span = SPANS[v["span"]]
    b, first = bars(h, span)
    day, _ = bars(h, 86400)
    x = trend.signals(b, day, v["short"], span)
    if not v["filter"]:
        up, down = b.c > active.extreme(b.h, trend.BREAK, np.max), b.c < active.extreme(b.l, trend.BREAK, np.min)
        x.side = np.where(x.dist > 0, up.astype(int) - (down & v["short"]), 0)
    if v["more"]:
        vb = np.add.reduceat(vol, first)
        y = np.add.reduceat(taker, first) / np.where(vb > 0, vb, 1) if v["more"] == "taker" else vb
        usual = np.r_[np.nan, active.mean(y, trend.BREAK)[:-1]]
        x.side = np.where((x.side > 0) & (y > usual) | (x.side < 0) & ((y < usual) if v["more"] == "taker" else (y > usual)), x.side, 0)
    n = np.searchsorted(b.t, h.t, side="right") - 1
    act = np.where(b.t[n] == h.t, n - 1, -1)
    sig = {}
    if v["exit"] == "low20":
        sig["break55"] = (x.side > 0, b.c < active.extreme(b.l, 20, np.min), x.dist)
    return six.Market(h, act, sig, b.t, b, (act, x, b, day))


def paid(s: str) -> tuple[np.ndarray, np.ndarray]:
    """Funding paid by a long until each moment, as a part of the position."""
    x = np.load(FUND / f"{s}.npy")
    x = x[(x[:, 0] >= stamp("2020-01-01"))]
    old = np.arange(stamp("2017-08-01"), x[0, 0] - 3600, 8 * 3600.0)
    return np.r_[old, x[:, 0]], np.cumsum(np.r_[np.full(len(old), 1e-4), x[:, 1]])


def measure(a: dict, first: float, last: float) -> dict:
    v = np.array([x[1] for x in a["history"]])
    years, r = (last - first) / six.YEAR, np.array([x["result"] for x in a["closed"]] or [0.0])
    fall = float((1 - v / np.maximum.accumulate(v)).max())
    growth = float((v[-1] / 1000) ** (1 / years) - 1)
    return {"trades": len(a["closed"]), "per_week": round(len(a["closed"]) / years / 52.18, 2), "shorts": sum(x.get("side") == "SHORT" for x in a["closed"]), "won": round(float((r > 0).mean()), 3), "growth": round(growth, 4), "fall": round(fall, 4),
            "score": round(growth / fall, 3) if fall else 0.0, "end": round(float(v[-1]), 2), "costs": round(a["costs"], 2)}


def go(r: six.Robot, ms: dict[str, six.Market], which: str) -> dict:
    first, last = map(stamp, YEARS[which])
    a = six.fresh(first)
    six.advance(r, a, {s: cut(m, first, last) for s, m in ms.items() if m.h.t[0] < last and np.any((m.h.t >= first) & (m.h.t < last))}, last)
    return measure(a, first, last)


def cut(m: six.Market, first: float, last: float) -> six.Market:
    """Only the hours of the period. The signals before it stay, for the averages are already inside them."""
    i, j = np.searchsorted(m.h.t, (first, last))
    return replace(m, h=Candles(*(getattr(m.h, k)[i:j] for k in ("t", "o", "h", "l", "c", "gap"))), act=m.act[i:j], trend=m.trend and (m.trend[0][i:j], *m.trend[1:]))


def option(job: tuple[str, str]) -> tuple[str, str, dict]:
    name, costs = job
    v = CORE | OPTIONS[name]
    six.FALL, six.DAILY = 9.0, 9.0
    six.SIDE = six.SIDE | {"crypto": DEAR if costs == "dear" else CHEAP}
    trend.RISK, trend.DAILY, six.RISK = v["risk"], v["daily"], v["risk"]
    six.HOUR = 900 if v["span"] == "15m" else 3600
    if costs == "cheap":
        fund = {f"{s}/USD": paid(s) for s in v["coins"]}

        def night(p: dict, symbol: str, at: float) -> float:
            t, c = fund[symbol]
            i, j = np.searchsorted(t, (p["at"], at), side="right") - 1
            return p["used"] * float(c[j] - c[i]) * (-1 if p.get("side") == "SHORT" else 1)

        six.night = night
    ms = {f"{s}/USD": market(s, v) for s in v["coins"]}
    r = replace(six.ROBOTS["keycap"], symbols=tuple(ms), trend=v["exit"] == "trail", short=v["short"])
    return name, costs, {w: go(r, ms, w) for w in YEARS}


def options() -> None:
    out: dict[str, dict] = {"dear": {}, "cheap": {}}
    with ProcessPoolExecutor(4) as pool:
        for name, costs, x in pool.map(option, [(n, c) for c in out for n in OPTIONS]):
            out[costs][name] = x
    for costs, x in out.items():
        print(f"\n{costs}: {DEAR if costs == 'dear' else CHEAP:.2%} a side" + (" and funding" if costs == "cheap" else ""))
        for name, y in x.items():
            better = "" if name in ("core", "risk 1%") else "ADOPT" if all(y[w]["score"] > x["core"][w]["score"] for w in ("choose", "test")) else ""
            print(f"  {name:34}" + " | ".join(f"{w} {z['trades']:5} trades won {z['won']:.0%} {z['growth']:+7.1%} fall {z['fall']:.0%} score {z['score']:+.2f} costs ${z['costs']:.0f}" for w, z in y.items()), better)
    (HERE / "cryptobot_options.json").write_text(json.dumps(out, indent=1) + "\n")


# --- the robots as they run ---
COINS3 = ("BTC/USD", "ETH/USD", "BCH/USD")
METALS = {"Gold": "XAU_USD", "Silver": "XAG_USD"}
HOLD_YEAR = 0.11                    # holding a coin contract at OANDA for a year. An assumption: 0.01% every 8 hours, for a long and a short
_blank = dict(market="", text="", week=0, tested={})
RUNS = {"coins bought outright": {k: six.ROBOTS[k] for k in ("keycap", "drake", "tux")},
        "OANDA prices": {"keycap": six.Robot("Keycap Cat", symbols=(*COINS3, *six.PAIRS), rule="break55", size="4h", up=False, **_blank), "drake": six.Robot("Vault Drake", symbols=(*METALS, *COINS3), rule="momentum", size="4h", up=True, **_blank),
                         "tux": six.Robot("Tux Terminal", symbols=(*six.PAIRS, *six.INDICES, *COINS3), rule="ema", size="4h", up=False, **_blank)}}


def prices(s: str, run: str) -> Candles:
    name = {**six.INDICES, **METALS}.get(s) or s.replace("/", "_")
    if run == "coins bought outright" and six.KIND[s] == "crypto":
        return load(s[:-4], "1h")[0]
    x = np.load(HOURS / f"{name}.npy")
    gap = np.where(x[:, 5] > 0, x[:, 5], np.median(x[x[:, 5] > 0, 5][:1000]))       # the oldest candles come without a gap
    return Candles(*x.T[:5], gap)


def robot(job: tuple[str, str]) -> tuple[str, str, dict]:
    run, key = job
    r = RUNS[run][key]
    oanda = run == "OANDA prices"
    if oanda:
        six.KIND = dict.fromkeys(COINS3, "coin") | dict.fromkeys(METALS, "metal") | dict.fromkeys(six.INDICES, "index") | dict.fromkeys(six.PAIRS, "fx")
        six.SIDE = {"coin": DEAR, "metal": 0.0002, "index": 0.00002, "fx": 0.00002}
        six.WHY = six.WHY | {"ema": ("", "")}
        six.night = lambda p, s, at: p["used"] * HOLD_YEAR * (at - p["at"]) / six.YEAR if six.KIND[s] == "coin" else 0.0
    h = {s: prices(s, run) for s in r.symbols}
    out: dict[str, dict] = {}
    coins = tuple(s for s in r.symbols if six.KIND[s] in six.COINLIKE)
    for part, symbols in {"coins": coins, "all": r.symbols}.items() if len(coins) < len(r.symbols) else (("coins", coins),):
        for rules in ("own", "trend"):
            x = replace(r, symbols=symbols, trend=rules == "trend", short=oanda)
            ms = {s: six.prepare(x, s, h[s]) for s in symbols}
            for limit, fall in (("no fall limit", 9.0), ("10% fall limit", 0.10)):
                six.FALL = fall
                out[f"{part}, {rules}, {limit}"] = {w: go(x, ms, w) for w in YEARS if w != "choose" or not oanda}
    return run, key, out


def robots() -> None:
    out: dict[str, dict] = {k: {} for k in RUNS}
    with ProcessPoolExecutor(4) as pool:
        for run, key, x in pool.map(robot, [(a, k) for a, b in RUNS.items() for k in b]):
            out[run][key] = x
            print(f"\n{run}: {key}")
            for name, y in x.items():
                print(f"  {name:32}" + " | ".join(f"{w} {z['trades']:5} trades {z['per_week']:4.1f}/w won {z['won']:.0%} {z['growth']:+7.1%} fall {z['fall']:.0%} score {z['score']:+.2f}" for w, z in y.items()))
    (HERE / "cryptobot_robots.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    {"fetch": fetch, "options": options, "robots": robots}[sys.argv[1]]()

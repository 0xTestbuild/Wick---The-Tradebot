"""The activity test as laid down in PLAN_ACTIVE.md. Prices lie in a folder outside the repository (see fetch_hours.py).

python wick/research/active_test.py choose   -> every version in the choosing years, and the choice, kept in active_choice.json
python wick/research/active_test.py final    -> the chosen versions in the testing years, results in active_results.json
python wick/research/active_test.py built    -> what the app and the practice run really use, results in active_built.json
"""
import json
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "companion"), str(HERE)]
import bots_test as old  # noqa: E402
from wick_companion import active, forecast  # noqa: E402

HOURS = old.CACHE / "h1"
FX = ("EUR_USD", "GBP_USD", "AUD_USD", "NZD_USD", "USD_JPY", "USD_CHF", "USD_CAD")
INDEX = ("SPX500_USD", "NAS100_USD", "US30_USD", "US2000_USD")
COIN = ("BTC", "ETH", "SOL", "LTC", "LINK", "DOGE", "AVAX", "BCH", "UNI", "AAVE")
SHARE = old.INDUSTRIES
KIND = {**dict.fromkeys(FX, "fx"), **dict.fromkeys(INDEX, "index"), **dict.fromkeys(COIN, "crypto"), **dict.fromkeys(SHARE, "stock")}
PERIODS = {"fx": ("2006-01-01", "2010-07-01", "2015-01-01", "2023-01-01"), "crypto": ("2018-01-01", "2019-07-01", "2021-01-01", "2023-01-01"), "stock": ("1990-01-01", "2000-01-01", "2010-01-01", "2023-01-01")}
PERIODS["index"] = PERIODS["fx"]
NEW = ("2026-01-01", "2026-12-22")
SIDE = {"crypto": 0.0027, "fx": 0.00002, "index": 0.00002, "stock": 0.0002}
RISK, PART = 0.01, 0.25
VERSIONS = [(r, u) for r in ("rsi2", "ibs", "band") for u in (False, True)] + [(r, False) for r in ("break20", "break55", "ema", "momentum")]
ALL = [(r, s, u) for r, u in VERSIONS for s in ("1h", "4h", "1d")]
NIGHT = [("night", "1h", False), ("night", "1h", True)]
QUIET = [("quiet", "1h", False)]
BOTS = {"raster": (INDEX, ALL + NIGHT), "nightveil": (FX, [v for v in ALL if v[0] in ("rsi2", "ibs", "band")] + NIGHT + QUIET),
        "drake": (COIN, [v for v in ALL if v[0] in ("break20", "break55", "ema", "momentum")]), "keycap": ((*COIN, *FX), ALL + NIGHT + QUIET),
        "shiftforge": (SHARE, [v for v in ALL if v[1] == "1d" and v[0] != "ibs"]), "tux": ((*COIN, *FX, *INDEX), ALL + NIGHT + QUIET)}

# What was built. Raster, Tux and Keycap Cat differ from the test's own pick, because the app gets no four hour prices of indices and no
# highs and lows of currencies: see wick/docs/ACTIVITY.md.
BUILT = {"raster": (INDEX, ("ibs", "1d", False)), "nightveil": (FX, ("rsi2", "1d", True)), "drake": (COIN, ("momentum", "4h", False)), "keycap": (COIN, ("break55", "4h", False)),
         "shiftforge": (SHARE, ("rsi2", "1d", False)), "tux": ((*COIN, *INDEX), ("ibs", "1d", True))}


def stamp(d: str) -> float:
    return (date.fromisoformat(d) - date(1970, 1, 1)).days * 86400.0


@dataclass
class Trade:
    market: str
    a: float            # times of purchase and sale
    b: float
    buy: float          # prices after costs
    sell: float
    raw: float          # result before costs
    part: float         # part of the account
    veto: bool


def load() -> dict[str, active.Candles]:
    out = {}
    for m in (*FX, *INDEX, *COIN):
        x = np.load(HOURS / f"{m}.npy")
        gap = x[:, 5]
        if m not in COIN:                                   # the oldest index candles come without a gap: take the usual one of the first 1,000 that have it
            gap = np.where(gap > 0, gap, np.median(gap[gap > 0][:1000]))
        out[m] = active.Candles(*x.T[:5], gap)
    days, head, r = old.french("10_Industry_Portfolios_daily")
    keep = [i for i, d in enumerate(days) if d >= "1988-01-01"]
    t = np.array([stamp(days[i]) for i in keep])
    for j, n in enumerate(head):
        c = 100 * np.cumprod(1 + r[keep, j])
        out[n] = active.Candles(t, np.r_[c[0], c[:-1]], np.maximum(c, np.r_[c[0], c[:-1]]), np.minimum(c, np.r_[c[0], c[:-1]]), c, np.zeros(len(c)))
    return out


def result(m: str, buy: float, sell: float) -> float:
    """Result in dollars for each dollar used. A pair like USD/JPY pays in yen, which are changed back at the final price."""
    return 1 - buy / sell if m.startswith("USD_") else sell / buy - 1


def trades(m: str, b: active.Candles, size: str, sig: tuple, no: np.ndarray, first: float, last: float) -> list[Trade]:
    """Every trade of one rule on one market whose purchase falls into the period. The last one ends with the period."""
    buy, leave, dist = sig
    k, close_only = SIDE[KIND[m]], KIND[m] == "stock"
    n = int(np.searchsorted(b.t, last))
    buys, leaves = np.flatnonzero(buy[:n - 1]), np.flatnonzero(leave[:n - 1])
    out, i = [], int(np.searchsorted(buys, np.searchsorted(b.t, first)))
    px = b.c if close_only else b.o
    while i < len(buys):
        s = int(buys[i])
        e = s + 1
        p, d = float(px[e]), float(dist[s])
        stop = p - d
        x = int(np.searchsorted(leaves, e + close_only))
        end = int(leaves[x]) + 1 if x < len(leaves) else n - 1
        q = float(px[end])
        if close_only:
            hit = np.flatnonzero(b.c[e + 1:end - 1] <= stop)
            if len(hit):
                end = e + 1 + int(hit[0]) + 1
                q = float(b.c[end])
        else:
            hit = np.flatnonzero(b.l[e:end] <= stop)
            if len(hit):
                end = e + int(hit[0])
                q = min(float(b.o[end]), stop) if end > e else stop
        ca, cb = k + float(b.gap[e]) / 2, k + float(b.gap[end]) / 2
        pa, pb = p * (1 + ca), q * (1 - cb)
        out.append(Trade(m, float(b.t[e]), float(b.t[end]), pa, pb, result(m, p, q), min(PART, RISK * p / d), bool(no[s])))
        i = int(np.searchsorted(buys, end if not close_only else end))
    return out


def account(ts: list[Trade], closes: dict[str, tuple[np.ndarray, np.ndarray]], first: float, last: float, veto: bool = False) -> dict:
    """One account of $1,000 that takes the trades in the order of time while it has money for them."""
    ts = sorted((t for t in ts if first <= t.a < last and not (veto and t.veto)), key=lambda t: (t.a, t.market))
    grid = np.arange(first, last, 86400.0)
    done, moving = np.zeros(len(grid) + 1), np.zeros(len(grid) + 1)
    cash = value = 1000.0
    open_, took, paid, used = [], [], 0.0, 0.0
    for t in ts:
        for x in sorted((x for x in open_ if x[0] <= t.a), key=lambda x: x[0]):
            open_.remove(x)
            cash += x[1] + x[2]
            value += x[2]
        w = min(t.part * value, cash)
        if w < 0.02 * value:
            continue
        r = result(t.market, t.buy, t.sell)
        cash -= w
        open_.append((t.b, w, w * r))
        took.append(r)
        paid += w * (t.raw - r)
        used += w / value * (t.b - t.a)
        i, j = int(np.searchsorted(grid, t.a)), int(np.searchsorted(grid, t.b))
        if j > i:
            tt, c = closes[t.market]
            px = c[np.maximum(np.searchsorted(tt, grid[i:j]) - 1, 0)]
            moving[i:j] += w * (1 - t.buy / px if t.market.startswith("USD_") else px / t.buy - 1)
        done[j] += w * r
    v = 1000 + np.cumsum(done) + moving
    v = np.r_[1000, v]
    years = (last - first) / 86400 / 365.25
    r = np.array(took) if took else np.zeros(1)
    return {"trades": len(took), "per_year": round(len(took) / years, 1), "won": round(float((r > 0).mean()), 3), "average": round(float(r.mean()), 6),
            "growth": round(float((v[-1] / 1000) ** (1 / years) - 1), 4) if v[-1] > 0 else -1.0, "end": round(float(v[-1]), 2), "fall": round(float((1 - v / np.maximum.accumulate(v)).max()), 4),
            "costs": round(paid, 2), "invested": round(used / (last - first), 3), "t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(took) > 2 else 0.0}


def holding(ms: tuple, closes: dict, first: float, last: float) -> dict:
    grid, v = np.arange(first, last, 86400.0), 0
    n = 0
    for m in ms:
        t, c = closes[m]
        a = np.searchsorted(t, first)
        if t[a] - first > 30 * 86400:
            continue                                    # did not exist yet
        px = c[np.maximum(np.searchsorted(t, grid) - 1, 0)]
        v, n = v + (2 - c[a] / px if m.startswith("USD_") else px / c[a]), n + 1
    v = 1000 * v / n
    return {"growth": round(float((v[-1] / 1000) ** (365.25 * 86400 / (last - first)) - 1), 4), "fall": round(float((1 - v / np.maximum.accumulate(v)).max()), 4), "end": round(float(v[-1]), 2)}


def ai(b: active.Candles, day: active.Candles, cost: float) -> np.ndarray:
    """For each bar: does the AI check, trained on earlier days only, object to a purchase?"""
    f, _ = old.brain(day.c)
    k = np.searchsorted(day.t, b.t, side="right") - 2
    return np.where(k >= 0, np.nan_to_num(f)[np.maximum(k, 0)] < -cost, False)


class Lab:
    def __init__(self) -> None:
        self.hours = load()
        self.bars, self.closes, self.no = {}, {}, {}
        for m, b in self.hours.items():
            for s in ("1h", "4h", "1d") if KIND[m] != "stock" else ("1d",):
                self.bars[m, s] = b if KIND[m] == "stock" else active.group(b, s, KIND[m] == "crypto")
            d = self.bars[m, "1d"]
            self.closes[m] = (d.t + 86400, d.c)
            for s in ("1h", "4h", "1d"):
                if (m, s) in self.bars:
                    self.no[m, s] = ai(self.bars[m, s], d, 2 * SIDE[KIND[m]] + 0.0002)

    def go(self, bot: str, v: tuple, which: str) -> tuple[list[Trade], dict[str, tuple]]:
        """All trades of a version. Markets with different periods each use their own."""
        out = []
        for m in BOTS[bot][0]:
            if v[0] in ("night", "quiet") and KIND[m] == "crypto":
                continue
            p = PERIODS[KIND[m]]
            a, z = {"choose": (p[0], p[2]), "test": (p[2], p[3]), "new": NEW}[which]
            b = self.bars[m, v[1]]
            sig = active.signals(v[0], b, v[1], v[2], self.bars[m, "1d"])
            out += trades(m, b, v[1], sig, self.no[m, v[1]], stamp(a), stamp(z))
        return out


def span(bot: str, which: str) -> tuple[float, float, float]:
    """Start, middle and end. A robot with several kinds of markets starts with the first one that has prices."""
    ks = {KIND[m] for m in BOTS[bot][0]}
    if which == "new":
        return stamp(NEW[0]), 0, stamp(NEW[1])
    i = 0 if which == "choose" else 2
    a, z = min(PERIODS[k][i] for k in ks), max(PERIODS[k][i + (2 if i == 0 else 1)] for k in ks)
    return stamp(a), (stamp(a) + stamp(z)) / 2 if len(ks) > 1 else stamp(PERIODS[next(iter(ks))][1]), stamp(z)


def name(v: tuple) -> str:
    return f"{v[0]} {v[1]}" + (" up" if v[2] else "")


def study(lab: Lab, bot: str, which: str, versions: list[tuple]) -> dict[str, dict]:
    a, mid, z = span(bot, which)
    out = {}
    for v in versions:
        ts = lab.go(bot, v, which)
        x = account(ts, lab.closes, a, z)
        if which == "choose":
            x["halves"] = [account(ts, lab.closes, a, mid)["growth"], account(ts, lab.closes, mid, z)["growth"]]
        if bot == "tux":
            x["with_ai"] = account(ts, lab.closes, a, z, veto=True)
        kinds = sorted({KIND[t.market] for t in ts})
        if len(kinds) > 1:
            x["by_kind"] = {k: account([t for t in ts if KIND[t.market] == k], lab.closes, a, z) for k in kinds}
        out[name(v)] = x
    return out


def choice(res: dict[str, dict]) -> dict:
    good = [k for k, x in res.items() if x["growth"] > 0 and min(x["halves"]) > 0]
    busy = [k for k, x in res.items() if x["per_year"] >= 50]
    return {"counted": sorted(good, key=lambda k: -res[k]["per_year"]), "go_on": sorted(good, key=lambda k: -res[k]["per_year"])[:3], "demo_only": max(busy, key=lambda k: res[k]["average"], default=None)}


def show(res: dict[str, dict]) -> None:
    for k, x in sorted(res.items(), key=lambda i: -i[1]["per_year"]):
        ai_ = f"  with AI {x['with_ai']['growth']:+.1%}" if "with_ai" in x else ""
        print(f"  {k:16} {x['per_year']:7.1f} a year  won {x['won']:.0%}  each {x['average']:+.3%} (t {x['t']:+.1f})  growth {x['growth']:+.1%} {x.get('halves', '')}  fall {x['fall']:.0%}  costs ${x['costs']:.0f}{ai_}")


def main() -> None:
    lab, step = Lab(), sys.argv[1]
    f = HERE / "active_choice.json"
    if step == "built":
        out = {}
        for bot, (ms, v) in BUILT.items():
            BOTS[bot] = (ms, [v])
            same = len({KIND[m] for m in ms}) == 1
            out[bot] = {"version": name(v), "markets": ms} | {w: study(lab, bot, w, [v])[name(v)] | ({"hold": holding(ms, lab.closes, *span(bot, w)[::2])} if same or w == "new" else {}) for w in ("choose", "test", "new")}
            print(bot, name(v))
            for w in ("choose", "test", "new"):
                print("  " + w, out[bot][w].get("hold", ""))
                show({name(v): out[bot][w]})
        (HERE / "active_built.json").write_text(json.dumps(out, indent=1) + "\n")
        return
    if step == "choose":
        out = {}
        for bot, (ms, vs) in BOTS.items():
            res = study(lab, bot, "choose", vs)
            out[bot] = {"choice": choice(res), "hold": holding(ms, lab.closes, *span(bot, "choose")[::2]) if len({KIND[m] for m in ms}) == 1 else None, "versions": res}
            print(bot, out[bot]["choice"])
            show(res)
        f.write_text(json.dumps(out, indent=1) + "\n")
        return
    out = {}
    for bot, x in json.loads(f.read_text()).items():
        ms, vs = BOTS[bot]
        go = x["choice"]["go_on"] + ([x["choice"]["demo_only"]] if x["choice"]["demo_only"] else [])
        pick = [v for v in vs if name(v) in go]
        test, new = study(lab, bot, "test", pick), study(lab, bot, "new", pick)
        held = [k for k in x["choice"]["go_on"] if test[k]["growth"] > 0]
        got = held[0] if held else x["choice"]["demo_only"]
        same = len({KIND[m] for m in ms}) == 1
        out[bot] = {"gets": got, "held_up": bool(held), "test": test, "new": new, "hold_test": holding(ms, lab.closes, *span(bot, "test")[::2]) if same else None,
                    "hold_new": holding([m for m in ms if KIND[m] != "stock" or lab.closes[m][0][-1] > stamp("2026-06-01")], lab.closes, *span(bot, "new")[::2]) if same else None}
        print(bot, "gets", got, "held up:", bool(held), "| hold", out[bot]["hold_test"], out[bot]["hold_new"])
        show(test)
        print("  2026")
        show(new)
    (HERE / "active_results.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()

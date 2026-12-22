"""Tests changes to the six bots' daily rules as laid down in PLAN.md. Prices are downloaded to a folder outside the repository.

python wick/research/bots_test.py choose   -> results of the choosing years, and the choice
python wick/research/bots_test.py final    -> the testing years, for the choice stored by the first step
"""
import csv
import io
import json
import re
import sys
import urllib.request
import zipfile
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "companion"))
import daily_rules as rules  # noqa: E402
from daily_rules import BOTS  # noqa: E402
from wick_companion import forecast  # noqa: E402
from wick_companion.risk import LEVELS  # noqa: E402

# The bots as they were when PLAN.md was written. Tux had an AI rule then, which only this file still knows.
BOTS = {**BOTS, "tux": replace(BOTS["tux"], rule="forecast", days=7, extra_days=2, stop_atr=3, review=False)}
HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache" / "wick-research"
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
VARIANTS = ("now", "no-ai", "hold", "cash200", "record", "hold+cash200", "trend200")
PERIODS = {"stock": (("1927-07-01", "1989-12-31"), ("1990-01-01", "2022-12-31")), "fx": (("1999-07-01", "2012-12-31"), ("2013-01-01", "2022-12-31")),
           "crypto": (("2018-01-01", "2020-12-31"), ("2021-01-01", "2022-12-31"))}
NEW = ("2026-01-01", "2026-12-21")
COST = {"crypto": 0.003, "stock": 0.0002, "fx": 0.0001}
INDUSTRIES = ("NoDur", "Durbl", "Manuf", "Enrgy", "HiTec", "Telcm", "Shops", "Hlth", "Utils", "Other")


def load(url: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / re.sub(r"\W+", "_", url)
    if not f.exists():
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research"}), timeout=60) as r:
            f.write_bytes(r.read())
    return f.read_bytes()


def unzip(b: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(b))
    return z.read(z.namelist()[0]).decode("latin-1")


def french(name: str) -> tuple[list[str], list[str], np.ndarray]:
    """The first table of a file: dates, column names, daily returns as fractions."""
    days, rows, head = [], [], []
    for line in unzip(load(f"{FRENCH}{name}_CSV.zip")).splitlines():
        p = [x.strip() for x in line.split(",")]
        if re.fullmatch(r"\d{8}", p[0]) and len(p) > 1:
            if days and p[0] < days[-1].replace("-", ""):
                break
            days.append(f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:]}")
            rows.append([float(x) / 100 for x in p[1:]])
        elif not days and len(p) > 2:
            head = p[1:]
    return days, head, np.array(rows)


def prices() -> tuple[dict[str, rules.Bars], tuple[list[str], np.ndarray]]:
    out = {}
    days, head, r = french("F-F_Research_Data_Factors_daily")
    bills = (days, r[:, head.index("RF")])
    c = 100 * np.cumprod(1 + r[:, head.index("Mkt-RF")] + r[:, head.index("RF")])
    out["MARKET"] = rules.Bars(days, c, c, c)
    days, head, r = french("10_Industry_Portfolios_daily")
    for i, n in enumerate(head):
        assert n in INDUSTRIES and r[:, i].min() > -0.9
        c = 100 * np.cumprod(1 + r[:, i])
        out[n] = rules.Bars(days, c, c, c)
    rows = list(csv.DictReader(io.StringIO(unzip(load("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip")))))[::-1]
    for s in ("EUR/USD", "GBP/USD", "AUD/USD"):
        good = [(x["Date"], float(x["USD"]) / (1 if s[:3] == "EUR" else float(x[s[:3]]))) for x in rows if x["USD"] not in ("", "N/A") and (s[:3] == "EUR" or x[s[:3]] not in ("", "N/A"))]
        c = np.array([p for _, p in good])
        out[s] = rules.Bars([d for d, _ in good], c, c, c)
    for s in ("BTC", "ETH", "SOL"):
        bars = []
        for y in range(2017, 2027):
            for m in range(1, 13):
                if (y, m) < (2017, 8) or (s == "SOL" and (y, m) < (2020, 8)) or (y, m) > (2026, 11):
                    continue
                for line in unzip(load(f"https://data.binance.vision/data/spot/monthly/klines/{s}USDT/1d/{s}USDT-1d-{y}-{m:02}.zip")).splitlines():
                    p = line.split(",")
                    if p[0].isdigit():
                        t = int(p[0]) / (1e6 if len(p[0]) > 13 else 1e3)
                        bars.append((date.fromordinal(719163 + int(t // 86400)).isoformat(), float(p[2]), float(p[3]), float(p[4])))
        bars.sort()
        assert len({b[0] for b in bars}) == len(bars)
        out[f"{s}/USD"] = rules.Bars([b[0] for b in bars], *(np.array([b[i] for b in bars]) for i in (1, 2, 3)))
    return out, bills


def mean(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    s = np.cumsum(np.r_[0, x])
    out[n - 1:] = (s[n:] - s[:-n]) / n
    return out


def extreme(x: np.ndarray, n: int, f) -> np.ndarray:
    """Highest or lowest of the n days before each day."""
    out = np.full(len(x), np.nan)
    out[n:] = f(np.lib.stride_tricks.sliding_window_view(x, n)[:-1], axis=1)
    return out


def monthly(b: rules.Bars) -> tuple[np.ndarray, np.ndarray]:
    """Buy and leave signals of the 10 month rule, known on each day from completed months only."""
    buy, leave = np.zeros(len(b.c), bool), np.zeros(len(b.c), bool)
    done: list[float] = []
    up = None
    for i in range(1, len(b.c)):
        if b.day[i][:7] != b.day[i - 1][:7]:
            done.append(b.c[i - 1])
            if len(done) >= 10:
                up = done[-1] > np.mean(done[-10:])
        buy[i], leave[i] = up is True or bool(up), up is not None and not up
    return buy, leave


def brain(c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The AI forecast of each day, and whether its last 250 finished forecasts beat "no change". Retrained every 21 days on the past."""
    n = len(c)
    f, lead = np.full(n, np.nan), np.zeros(n, bool)
    x, y = forecast.features(c), np.r_[c[1:] / c[:-1] - 1, np.nan]
    for a in range(199 + forecast.MIN_TRAIN + 1, n, forecast.REFIT):
        w = forecast.fit(x[199:a], y[199:a])
        f[a:a + forecast.REFIT] = forecast.use(w, x[a:a + forecast.REFIT])
    miss, plain = np.abs(f - y), np.abs(y)
    m, p = mean(np.nan_to_num(miss), 250), mean(np.nan_to_num(plain), 250)
    first = 199 + forecast.MIN_TRAIN + 1 + 250
    lead[first + 1:] = m[first:-1] < 0.995 * p[first:-1]
    f[:first + 1] = np.nan                                  # like the app: silent until it has been tested on 250 days
    return f, lead


def signals(bot, b: rules.Bars, cost: float) -> dict[str, np.ndarray]:
    c, tr = b.c, rules.true_range(b)
    tr[0] = np.nan
    stop = bot.stop_atr * (rules.wilder(tr, 14) if bot.rule != "monthly" else mean(np.nan_to_num(tr), 20))
    ai, lead = brain(c)
    mb, ml = monthly(b)
    if bot.rule == "trend":
        f, s, x = rules.ema(c, 20), rules.ema(c, 60), rules.adx(b)
        buy, leave = (x >= 20) & (f > s) & (c > f), f < s
    elif bot.rule == "stretched":
        mid = mean(c, 20)
        sd = np.r_[np.full(19, np.nan), np.lib.stride_tricks.sliding_window_view(c, 20).std(axis=1)]
        buy, leave = (rules.rsi(c) <= 30) & (c < mid - 2 * sd), c >= mid
    elif bot.rule == "breakout":
        buy, leave = c > extreme(b.h, 55, np.max), c < extreme(b.l, 20, np.min)
    elif bot.rule == "monthly":
        buy, leave = mb, ml
    elif bot.rule == "simple":
        z, move = mean(c, 50), np.r_[np.full(5, np.nan), np.abs(c[5:] / c[:-5] - 1)]
        usual = np.full(len(c), np.nan)
        usual[64:] = mean(move[5:], 60)[59:]
        buy, leave = (c > z) & (usual >= 5 * cost), c < z
    else:
        mid = mean(c, 20)
        buy, leave = (c > mid) & lead & (ai > 0), c < mid
    ok = np.arange(len(c)) >= 119
    return {"buy": buy & ok, "leave": leave, "stop": stop, "ai": ai, "above200": c > mean(c, 200), "mb": mb & ok, "ml": ml, "mstop": 6 * mean(np.nan_to_num(tr), 20)}


def past(gains: list[float]) -> bool:
    return len(gains) < 10 or float(np.mean(gains[-40:])) > 0


def shadow(sig: dict, b: rules.Bars, days: int, cost: float) -> list[tuple[int, float]]:
    """Every trade the plain rule would have made on this market, with its gain after costs, by the day it ended."""
    out, own, due = [], None, 0
    ords = np.array([date.fromisoformat(d).toordinal() for d in b.day])
    for i in range(120, len(b.c)):
        if own is None:
            if sig["buy"][i - 1]:
                own, stop, due = b.c[i], b.c[i] - sig["stop"][i - 1], ords[i] + days
        elif b.c[i - 1] <= stop or sig["leave"][i - 1] or ords[i] >= due:
            out.append((i, b.c[i] / own * (1 - cost) / (1 + cost) - 1))
            own = None
    return out


def run(bot, bars: dict[str, rules.Bars], sigs: dict, cost: float, first: str, last: str, variant: str, start: float = 1000.0) -> tuple[list[str], np.ndarray, int, float]:
    """One account over the shared calendar. Returns days, value, trades, and the average part that was invested."""
    lv = LEVELS["balanced"]
    risk, most = float(lv.risk), float(lv.position)
    cal = sorted({d for b in bars.values() for d in b.day if first <= d <= last})
    at = {s: {d: i for i, d in enumerate(b.day)} for s, b in bars.items()}
    hold = variant.startswith("hold") or variant == "trend200"
    old = {s: shadow(sigs[s], b, bot.days, cost) for s, b in bars.items()} if variant == "record" else {}
    cash, own, value, n, inv = start, {}, [], 0, []
    price = {}
    for d in cal:
        today = date.fromisoformat(d).toordinal()
        now = {s: at[s][d] for s in bars if d in at[s] and at[s][d] > 0}
        for s, i in now.items():
            price[s] = bars[s].c[i]
        for s, i in now.items():                             # exits first: yesterday's close decides, today's close pays
            if s not in own:
                continue
            q, stop, due, ext, day = own[s]
            g, k = sigs[s], i - 1
            left = g["ml"][k] if variant == "trend200" else g["leave"][k]
            out = bars[s].c[k] <= stop or (left and bars[s].day[k] >= day)
            if not out and not hold and today >= due:
                if g["buy"][k] and not ext:
                    own[s] = (q, stop, due + bot.extra_days, True, day)
                else:
                    out = True
            if out:
                cash += q * price[s] * (1 - cost)
                del own[s]
                n += 1
        eq = cash + sum(q[0] * price[s] for s, q in own.items())
        for s, i in now.items():
            g, k = sigs[s], i - 1
            if s in own or not (g["mb"][k] if variant == "trend200" else g["buy"][k]):
                continue
            if "cash200" in variant and not g["above200"][k]:
                continue
            if variant != "no-ai" and g["ai"][k] < -2 * cost:
                continue
            if variant == "record" and not past([x for j, x in old[s] if j <= k]):
                continue
            gap = g["mstop" if variant == "trend200" else "stop"][k]
            q = min(risk * eq / gap, most * eq / price[s], cash / (price[s] * (1 + cost)))
            if q * price[s] < 1:
                continue
            cash -= q * price[s] * (1 + cost)
            own[s] = (q, price[s] - gap, today + bot.days, False, d)
        held = sum(q[0] * price[s] for s, q in own.items())
        value.append(cash + held)
        inv.append(held / value[-1])
    return cal, np.array(value), n, float(np.mean(inv))


def facts(cal: list[str], v: np.ndarray) -> dict[str, float]:
    years = (date.fromisoformat(cal[-1]).toordinal() - date.fromisoformat(cal[0]).toordinal()) / 365.25
    r = np.diff(np.log(v))
    grow, swing = (v[-1] / v[0]) ** (1 / years) - 1, r.std() * np.sqrt(len(r) / years)
    return {"growth": grow, "swing": swing, "fall": float((1 - v / np.maximum.accumulate(v)).max()), "ratio": float(np.log1p(grow) / swing) if swing > 0 else 0.0, "end": 1000 * v[-1] / v[0]}


def keep(bars: dict[str, rules.Bars], cost: float, first: str, last: str) -> tuple[list[str], np.ndarray]:
    """Equal parts of every market that existed at the start, bought once and kept."""
    cal = sorted({d for b in bars.values() for d in b.day if first <= d <= last})
    total = np.zeros(len(cal))
    use = [b for b in bars.values() if b.day[0] <= cal[0]]
    for b in use:
        i = np.searchsorted(np.array(b.day), np.array(cal), side="right") - 1
        total += b.c[i] / b.c[i[0]] / len(use)
    return cal, 1000 * total * (1 - cost)


def same_as_the_app(bot, b: rules.Bars, g: dict, cost: float) -> None:
    """The fast signals here and the app's own rule agree on sampled days. The AI part is compared only for the other rules."""
    if bot.rule == "forecast":
        return
    bot = replace(bot, above200=False)                       # the rule itself, before this test's result was built in
    for i in np.random.default_rng(1).choice(np.arange(400, len(b.c) - 1), 60, replace=False):
        cut = rules.Bars(b.day[:i + 1], b.h[:i + 1], b.l[:i + 1], b.c[:i + 1])
        look = rules.look(bot, cut, forecast.Check(False, ""), 2 * cost, b.day[i])
        assert look.buy == bool(g["buy"][i]), (bot.key, b.day[i], look, g["buy"][i])
        assert bool(rules.broken(bot, cut, forecast.Check(False, ""), b.day[i])) == bool(g["leave"][i]), (bot.key, b.day[i])
        if look.buy:
            assert abs(look.stop / g["stop"][i] - 1) < 1e-6


def main(step: str) -> None:
    p, bills = prices()
    markets = {"shiftforge": INDUSTRIES, "raster": ("MARKET",)}
    out = json.loads((HERE / "results.json").read_text()) if step == "final" else {}
    for bot in BOTS.values():
        names = markets.get(bot.key, bot.symbols)
        groups = {s: "stock" if bot.key in markets else "crypto" if s[:3] in ("BTC", "ETH", "SOL") else "fx" for s in names}
        kinds = sorted(set(groups.values()))
        for k in kinds:                                      # a bot with crypto and currencies is tested on each kind alone, because their years differ
            bars = {s: p[s] for s in names if groups[s] == k}
            sigs = {s: signals(bot, b, 2 * COST[k]) for s, b in bars.items()}
            for s, b in bars.items():
                same_as_the_app(bot, b, sigs[s], COST[k])
            tag = f"{bot.key}/{k}"
            spans = {"choosing": PERIODS[k][0]} if step == "choose" else {"testing": PERIODS[k][1], "2026": NEW}
            for name, (a, z) in spans.items():
                res = {}
                for v in VARIANTS:
                    cal, val, n, inv = run(bot, bars, sigs, COST[k], a, z, v)
                    res[v] = {**facts(cal, val), "trades": n, "invested": inv}
                cal, val = keep(bars, COST[k], a, z)
                res["buy and hold"] = facts(cal, val)
                rate = dict(zip(*bills))
                res["bills"] = facts(cal, 1000 * np.cumprod([1 + rate.get(d, 0) for d in cal])) if k == "stock" else None
                res["span"] = [cal[0], cal[-1]]
                out.setdefault(tag, {})[name] = res
        if step == "choose":
            mean_ratio = {v: float(np.mean([out[f"{bot.key}/{k}"]["choosing"][v]["ratio"] for k in kinds])) for v in VARIANTS if v != "no-ai"}
            out.setdefault("choice", {})[bot.key] = max(mean_ratio, key=mean_ratio.get)
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=float) + "\n")
    for tag, spans in out.items():
        if tag == "choice":
            continue
        for name, res in spans.items():
            print(f"\n{tag} {name} {res['span'][0]} to {res['span'][1]}   choice: {out['choice'][tag.split('/')[0]]}")
            for v, x in res.items():
                if v != "span" and x:
                    print(f"  {v:13} growth {x['growth']:7.2%}  swing {x['swing']:6.2%}  fall {x['fall']:6.2%}  ratio {x['ratio']:5.2f}" + (f"  trades {x['trades']:5}  invested {x['invested']:4.0%}" if "trades" in x else ""))


if __name__ == "__main__":
    main(sys.argv[1])

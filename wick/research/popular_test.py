"""The test of popular open source strategies as laid down in PLAN_POPULAR.md. Same prices, costs and account as active_test.py.

python wick/research/popular_test.py choose   -> every version in the choosing years, and the choice, kept in popular_choice.json
python wick/research/popular_test.py final    -> the chosen versions in the testing years, alone and beside the robot's own rule, in popular_results.json
"""
import json
import sys

import active_test as base
from active_test import BUILT, COIN, FX, HERE, INDEX, KIND, NEW, PERIODS, SHARE, account, holding, show, stamp
from wick_companion import active, popular

WHO = {"raster": (INDEX, ("1d",)), "nightveil": (FX, ("1d",)), "drake": (COIN, ("1h", "4h", "1d")), "keycap": (COIN, ("1h", "4h", "1d")),
       "shiftforge": (SHARE, ("1d",)), "tux": ((*COIN, *INDEX), ("1d",))}
WAY = dict(zip(("choose", "test", "new"), (0, 2, None)))


def versions(bot: str) -> list[str]:
    names = popular.CLOSES if bot in ("nightveil", "shiftforge") else tuple(popular.SOURCES)
    return [f"{n} {s}" for n in names for s in WHO[bot][1]]


class Shop(base.Lab):
    def __init__(self) -> None:
        super().__init__()
        self.kept = {}

    def sig(self, m: str, v: str) -> tuple:
        if (m, v) not in self.kept:
            n, s = v.split()[:2]
            b = self.bars[m, s]
            self.kept[m, v] = popular.signals(n, b, s) if n in popular.SOURCES else active.signals(n, b, s, v.endswith(" up"), self.bars[m, "1d"])
        return self.kept[m, v]

    def deals(self, bot: str, v: str, which: str) -> list[base.Trade]:
        out = []
        for m in WHO[bot][0]:
            i, s = WAY[which], v.split()[1]
            a, z = NEW if i is None else (PERIODS[KIND[m]][i], PERIODS[KIND[m]][i + (2 if i == 0 else 1)])
            out += base.trades(m, self.bars[m, s], s, self.sig(m, v), self.no[m, s], stamp(a), stamp(z))
        return out


def apart(a: list[base.Trade], b: list[base.Trade]) -> list[base.Trade]:
    """Both rules together with one position per market: a purchase is left out while the market is still owned."""
    out, busy = [], {}
    for t in sorted(a + b, key=lambda t: (t.a, t.market)):
        if t.a >= busy.get(t.market, 0):
            out.append(t)
            busy[t.market] = t.b
    return out


def main() -> None:
    shop, step = Shop(), sys.argv[1]
    for bot, (ms, _) in WHO.items():
        base.BOTS[bot] = (ms, [])                       # span() reads the markets from here
    f = HERE / "popular_choice.json"
    if step == "choose":
        out = {}
        for bot in WHO:
            a, mid, z = base.span(bot, "choose")
            res = {}
            for v in versions(bot):
                ts = shop.deals(bot, v, "choose")
                res[v] = account(ts, shop.closes, a, z) | {"halves": [account(ts, shop.closes, a, mid)["growth"], account(ts, shop.closes, mid, z)["growth"]]}
            good = sorted((v for v, x in res.items() if x["growth"] > 0 and min(x["halves"]) > 0 and x["per_year"] >= 10), key=lambda v: -res[v]["per_year"])
            out[bot] = {"counted": good, "go_on": good[:3], "versions": res}
            print(bot, len(res), "versions, counted:", good)
            show(res)
        f.write_text(json.dumps(out, indent=1) + "\n")
        return
    out, taken = {}, {}
    for bot, x in json.loads(f.read_text()).items():
        own = base.name(BUILT[bot][1])
        out[bot] = {"own": own, "test": {}, "new": {}, "together_test": {}, "together_new": {}}
        for w in ("test", "new"):
            a, _, z = base.span(bot, w)
            mine = shop.deals(bot, own, w)
            out[bot][w][own] = account(mine, shop.closes, a, z)
            for v in x["go_on"]:
                ts = shop.deals(bot, v, w)
                out[bot][w][v] = account(ts, shop.closes, a, z)
                out[bot][f"together_{w}"][v] = account(apart(mine, ts), shop.closes, a, z)
            out[bot][f"hold_{w}"] = holding(WHO[bot][0], shop.closes, a, z) if len({KIND[m] for m in WHO[bot][0]}) == 1 or w == "new" else None
        ok = [v for v in x["go_on"] if out[bot]["test"][v]["growth"] > 0 and out[bot]["together_test"][v]["growth"] > 0 and not (bot == "keycap" and v == taken.get("drake"))]
        taken[bot] = out[bot]["gets"] = ok[0] if ok else None
        print(f"\n{bot} gets {taken[bot]}")
        for k in ("test", "together_test", "new", "together_new"):
            print(" ", k, out[bot].get("hold_" + k.split("_")[-1], ""))
            show(out[bot][k])
    (HERE / "popular_results.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()

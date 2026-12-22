"""The hourly currency bot for the OANDA practice account. An activity test with demo money, separate from Horizon Lab's own rules.

One pass reads the finished hourly candles, sells what the rule wants to leave, and buys at most once in each pair. Then it ends.
It is meant to be started once an hour. The rule is `rsi2` on hourly bars above the 200 hour average, the code that
wick/research/active_test.py tested. It LOST money in that test after costs, see wick/research/active_choice.json.

The broker's own trade list is the only memory of what is held. Every purchase carries its stop to OANDA, so the stop works
while nothing runs here. Order submissions are never repeated: a lost reply shows up as a trade in the next pass.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..config import ROOT, RiskConfig
from ..models import BrokerReject, BrokerTimeout
from ..risk import RiskScope
from ..util import D, D0, digest, ds, epoch, floor_step, iso
from .common import parse_ts
from .lease import LeaseStore
from .oanda import Oanda
from .paper import NotReady

PAIRS = ("EUR_USD", "GBP_USD", "AUD_USD", "NZD_USD", "USD_JPY", "USD_CHF", "USD_CAD")
RULE = dict(rule="rsi2", size="1h", up=True)
TAG = "wick-hourly"
BUDGET = D(1000)            # for each pair, the largest position too
RISK_PER_TRADE = D("0.01")  # of the pair's money, lost at the stop
HOUR = 3600
BARS = 600                  # the 200 hour average and the RSI need fewer
LATE = 1500                 # a purchase is made only in the first 25 minutes after its bar ended
WHY = {"BUY": "The price dipped (RSI of 2 hours below 10) while it was above its 200 hour average.", "NO_SIGNAL": "No dip in an upward trend at the last full hour.",
       "HOLD": "The price has not recovered yet (RSI of 2 hours not above 65).", "RECOVERED": "The price recovered (RSI of 2 hours above 65).",
       "MARKET_CLOSED": "No fresh hourly price. The market is closed or the pass came too late.", "HALTED": "A loss limit stops new purchases.",
       "JUST_CLOSED": "A trade in this pair ended after the last full hour. The next full hour decides.", "SPREAD": "The gap between bid and ask is too wide.",
       "FOREIGN": "The account holds trades or orders that this bot did not create. It buys nothing until they are gone.", "STOP": "The protective stop at OANDA was reached.",
       "OUTSIDE": "Closed by somebody else.", "NO_MONEY": "The pair's money is too small for one unit."}


def rules_module() -> Any:
    p = str(ROOT / "wick" / "companion")
    if p not in sys.path:
        sys.path.insert(0, p)
    from wick_companion import active
    return active


def write(path: Path, doc: Any) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(doc, indent=1))
    tmp.replace(path)


class HourlyRunner:
    def __init__(self, venue: Oanda, state: Path, home: Path, *, now: Callable[[], datetime] = lambda: datetime.now(UTC), log: Callable[[str], None] = print):
        if venue.mode != "paper":
            raise NotReady("this bot trades on the practice account only")
        self.v, self.dir, self.home, self.now, self.log = venue, state, home, now, log
        self.risk = RiskConfig()

    # --- reading the account ---
    def trades(self) -> list[dict]:
        """Every trade the account ever had, newest first."""
        out: list[dict] = []
        while True:
            more = {"beforeID": out[-1]["id"]} if out else {}
            page = self.v._get(f"{self.v._acc}/trades", state="ALL", count=500, **more)["trades"]
            seen = {t["id"] for t in out}
            page = [t for t in page if t["id"] not in seen]
            out += page
            if len(page) < 499:
                return out

    def candles(self, pair: str) -> Any:
        rows = [(epoch(parse_ts(c["time"])), *((float(c["bid"][k]) + float(c["ask"][k])) / 2 for k in "ohlc"), 0.0)
                for c in self.v._get(f"/instruments/{pair}/candles", price="BA", granularity="H1", count=BARS)["candles"] if c["complete"]]
        return self.active.Candles(*np.array(rows, dtype=float).T) if rows else None

    def transaction(self, i: str) -> dict:
        return self.v._get(f"{self.v._acc}/transactions/{i}")["transaction"]

    @staticmethod
    def mine(t: dict) -> bool:
        return (t.get("clientExtensions") or {}).get("tag") == TAG

    @staticmethod
    def result(t: dict) -> Decimal:
        return D(t["realizedPL"]) + D(t.get("financing") or 0) + D(t.get("unrealizedPL") or 0)

    # --- loss limits, the same as everywhere: 5% in a day and 15% from the highest value ---
    def limits(self, st: dict, ours: list[dict], now: datetime) -> dict[str, str]:
        gain = {p: sum((self.result(t) for t in ours if t["instrument"] == p), D0) for p in PAIRS}
        value = {p: BUDGET + gain[p] for p in PAIRS} | {"PORTFOLIO": BUDGET * len(PAIRS) + sum(gain.values(), D0)}
        halted = {}
        for name, eq in value.items():
            start = BUDGET * (len(PAIRS) if name == "PORTFOLIO" else 1)
            s = RiskScope.load(st["scopes"][name]) if name in st["scopes"] else RiskScope(name, now.date().isoformat(), start, start)
            s.roll_day(now, eq)
            for e in s.update(now, eq, self.risk):
                if e != "NEW_HIGH":
                    self.note(now, name, e, f"value ${eq:.2f}")
            if h := s.halted(now):
                halted[name] = h
            st["scopes"][name] = s.doc()
        self.value = value
        return halted

    def note(self, now: datetime, pair: str, what: str, why: str, **more: Any) -> None:
        with (self.dir / "journal.jsonl").open("a") as f:
            f.write(json.dumps({"at": iso(now), "pair": pair, "what": what, "why": why} | more) + "\n")
        if what in ("BUY", "SELL") or "HALT" in what or what in ("REJECTED", "UNKNOWN"):
            self.log(f"{pair}: {what}. {why}")

    def load(self, ours: list[dict]) -> dict:
        f = self.dir / "state.json"
        if f.exists():
            return json.loads(f.read_text())
        if ours:
            raise NotReady(f"{f} is missing although this bot has traded before. Without it the loss limits have no memory. Restore the file")
        return {"scopes": {}, "closed": {}, "started": iso(self.now())}

    # --- one pass ---
    def run(self, *, trade: bool = True) -> dict:
        now = self.now()
        acct = self.v.account_info()
        if not acct.trading_allowed:
            raise NotReady(f"the account may not trade this product: {acct.detail}")
        self.active = rules_module()
        self.dir.mkdir(parents=True, exist_ok=True)
        # the same lease as `paper oanda`, so that both can never use the account together on this machine
        lease = LeaseStore(self.home / "leases.sqlite").acquire(f"oanda:{digest(['oanda', acct.account_id], 12)}", ttl=600, info="hourly runner")
        try:
            return self._run(now, trade, lease)
        finally:
            lease.release()

    def _run(self, now: datetime, trade: bool, lease: Any) -> dict:
        every = self.trades()
        ours = [t for t in every if self.mine(t)]
        st = self.load(ours)
        orders = self.v._get(f"{self.v._acc}/pendingOrders")["orders"]
        held_ids = {t["id"] for t in ours}
        foreign = [t for t in every if t["state"] == "OPEN" and not self.mine(t)] or [o for o in orders if o.get("tradeID") not in held_ids]
        info = {i["name"]: i for i in self.v._get(f"{self.v._acc}/instruments", instruments=",".join(PAIRS))["instruments"]}
        halted = self.limits(st, ours, now)
        rows = {}
        for p in PAIRS:
            if p not in info:
                rows[p] = {"decision": "NOT_OFFERED", "why": "This account does not offer the pair."}
                continue
            try:
                rows[p] = self.pair(p, info[p], [t for t in ours if t["instrument"] == p], now, halted.get(p) or halted.get("PORTFOLIO"), bool(foreign), trade, lease)
            except (BrokerTimeout, BrokerReject) as e:
                rows[p] = {"decision": "UNKNOWN" if isinstance(e, BrokerTimeout) else "REJECTED", "why": self.v.redact(e)}
            self.note(now, p, **{"what": rows[p]["decision"], "why": rows[p]["why"]}, **{k: v for k, v in rows[p].items() if k not in ("decision", "why")})
        after = [t for t in self.trades() if self.mine(t)] if trade else ours
        self.limits(st, after, now)
        doc = self.report(st, after, rows, now)
        write(self.dir / "state.json", st)
        write(self.dir / "report.json", doc)
        return doc

    def pair(self, p: str, i: dict, ours: list[dict], now: datetime, halt: str | None, foreign: bool, trade: bool, lease: Any) -> dict:
        b = self.candles(p)
        if b is None or len(b) < 201:
            return self.say("MARKET_CLOSED")
        buy, leave, dist = self.active.signals(RULE["rule"], b, RULE["size"], up=RULE["up"])
        end = b.t + HOUR
        seen = {"bar_ended": iso(datetime.fromtimestamp(end[-1], UTC)), "rsi": round(float(self.active.rsi2(b.c)[-1]), 1), "average_200": round(float(b.c[-200:].mean()), 5), "price": round(float(b.c[-1]), 5)}
        fresh = 0 <= epoch(now) - end[-1] <= LATE
        held = [t for t in ours if t["state"] == "OPEN"]
        if held:
            t = held[0]
            if not np.any(leave & (end > epoch(parse_ts(t["openTime"])))):
                return self.say("HOLD", **seen)
            if epoch(now) - end[-1] > HOUR:
                return self.say("MARKET_CLOSED", **seen)
            if trade:
                lease.renew()
                for t in held:
                    j = self.v._http("PUT", f"{self.v._acc}/trades/{t['id']}/close", body={"units": "ALL"})
                    if "orderFillTransaction" not in j:
                        raise BrokerReject(f"not closed: {(j.get('orderCancelTransaction') or {}).get('reason')}")
            return {"decision": "SELL", "why": WHY["RECOVERED"]} | seen
        if not fresh:
            return self.say("MARKET_CLOSED", **seen)
        if any(t.get("closeTime") and epoch(parse_ts(t["closeTime"])) >= end[-1] for t in ours):
            return self.say("JUST_CLOSED", **seen)
        if not buy[-1]:
            return self.say("NO_SIGNAL", **seen)
        if foreign or halt:
            return self.say("FOREIGN" if foreign else "HALTED", **seen, limit=halt)
        q = self.v.quote(p)
        if (q.ask - q.bid) / q.mid * 10000 > self.risk.max_spread_bps:
            return self.say("SPREAD", **seen)
        tick = Decimal(1).scaleb(-int(i["displayPrecision"]))
        d = D(str(float(dist[-1])))
        stop, bound = floor_step(q.mid - d, tick), floor_step(q.ask * (1 + self.risk.slippage_bound_bps / 10000), tick)
        money = min(BUDGET, self.value[p])
        use = min(money, money * RISK_PER_TRADE * q.mid / d)
        units = floor_step(use if p.startswith("USD_") else use / q.ask, Decimal(1).scaleb(-int(i["tradeUnitsPrecision"])))
        if units < D(i["minimumTradeSize"]) or stop >= q.bid:
            return self.say("NO_MONEY", **seen)
        if trade:
            lease.renew()
            ext = {"id": f"{TAG}-{p}-{int(end[-1])}", "tag": TAG}
            j = self.v._http("POST", f"{self.v._acc}/orders", body={"order": {"type": "MARKET", "timeInForce": "FOK", "positionFill": "OPEN_ONLY", "instrument": p, "units": ds(units), "priceBound": ds(bound),
                                                                              "stopLossOnFill": {"price": ds(stop), "timeInForce": "GTC"}, "clientExtensions": ext, "tradeClientExtensions": ext}})
            if "orderFillTransaction" not in j:
                raise BrokerReject(f"not bought: {(j.get('orderCancelTransaction') or {}).get('reason')}")
        return self.say("BUY", **seen, units=ds(units), stop=ds(stop))

    @staticmethod
    def say(code: str, **more: Any) -> dict:
        return {"decision": code, "why": WHY[code]} | {k: v for k, v in more.items() if v is not None}

    # --- what the dashboard gets: no account number ---
    def report(self, st: dict, ours: list[dict], rows: dict, now: datetime) -> dict:
        for t in ours:
            if t["state"] == "CLOSED" and t["id"] not in st["closed"]:
                try:
                    a, z = self.transaction(t["id"]), self.transaction(t["closingTransactionIDs"][-1])
                except (BrokerTimeout, BrokerReject):
                    continue                                   # the next pass asks again
                # money for a round trip through the gap between bid and ask, as OANDA counted it. It is part of the result
                why = "STOP" if z["reason"].startswith("STOP_LOSS") else "RECOVERED" if z["reason"] == "MARKET_ORDER_TRADE_CLOSE" else "OUTSIDE"
                st["closed"][t["id"]] = {"exit": why, "spread_cost": ds(D(a.get("halfSpreadCost") or 0) + D(z.get("halfSpreadCost") or 0))}
        done = [t for t in ours if t["state"] == "CLOSED"]
        line = lambda t: {"pair": t["instrument"], "units": t["initialUnits"], "bought_at": iso(parse_ts(t["openTime"])), "buy_price": t["price"], "reason_in": WHY["BUY"], "result_usd": ds(self.result(t)),   # noqa: E731
                          "financing_usd": t.get("financing", "0")}
        closed = [line(t) | {"sold_at": iso(parse_ts(t["closeTime"])), "sell_price": t.get("averageClosePrice"), "reason_out": WHY.get(st["closed"].get(t["id"], {}).get("exit", ""), "Reason not read yet."),
                             "spread_cost_usd": st["closed"].get(t["id"], {}).get("spread_cost")} for t in done]
        open_ = [line(t) | {"stop": (t.get("stopLossOrder") or {}).get("price")} for t in ours if t["state"] == "OPEN"]
        scopes = {k: RiskScope.load(v).halted(now) for k, v in st["scopes"].items()}
        return {"kind": "hourly bot on the OANDA practice account", "demo_money": True, "updated_at": iso(now), "started_at": st["started"], "budget_per_pair_usd": ds(BUDGET), "budget_usd": ds(BUDGET * len(PAIRS)),
                "value_usd": ds(self.value["PORTFOLIO"]), "result_usd": ds(self.value["PORTFOLIO"] - BUDGET * len(PAIRS)), "closed_trades": len(done), "gained": sum(self.result(t) > 0 for t in done),
                "spread_cost_usd": ds(sum((D(c["spread_cost"]) for c in st["closed"].values()), D0)), "halt": scopes.get("PORTFOLIO"),
                "rule": "Buys a dip in an upward trend on hourly prices and sells the recovery. In the test on 2006 to 2014 it lost money after costs.",
                "pairs": [{"pair": p, "value_usd": ds(self.value[p]), "halt": scopes.get(p)} | rows[p] for p in PAIRS], "open": open_, "closed": closed[:200]}

    def reset(self, scope: str, operator: str, why: str) -> str:
        """Only a person lifts the 15% halt. Name and reason are kept."""
        if not operator or not why:
            raise NotReady("operator and reason are required")
        f = self.dir / "state.json"
        st = json.loads(f.read_text())
        if scope not in st["scopes"]:
            raise NotReady(f"unknown scope {scope}. Available: {', '.join(st['scopes'])}")
        s = RiskScope.load(st["scopes"][scope])
        if s.dd_since is None:
            return f"{scope} has no drawdown halt. Nothing was changed."
        ours = [t for t in self.trades() if self.mine(t) and scope in ("PORTFOLIO", t["instrument"])]
        s.dd_since, s.hwm = None, BUDGET * (len(PAIRS) if scope == "PORTFOLIO" else 1) + sum((self.result(t) for t in ours), D0)
        st["scopes"][scope] = s.doc()
        write(f, st)
        self.note(self.now(), scope, "DRAWDOWN_RESET", why, operator=operator)
        return f"The drawdown halt of {scope} was reset by {operator} and recorded."



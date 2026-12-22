"""Shared builders. Expected values never come from here: they are in tests/expected or written out in each test."""
from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from horizonlab import scenarios
from horizonlab.config import ROOT, CostConfig
from horizonlab.db import Store
from horizonlab.engine import Engine, ReplayMarket
from horizonlab.models import BrokerEvent, BrokerTimeout
from horizonlab.simbroker import SimBroker
from horizonlab.util import D1, epoch, from_epoch, iso, parse_iso

EXPECTED = json.loads((ROOT / "tests" / "expected" / "acceptance.json").read_text())
NO_COST = dict(half_spread_bps="0", slippage_bps="0", fee_schedule="flat", fee_asset="quote", fee_fixed="0", fee_rate="0")


def D(x) -> Decimal:
    return Decimal(str(x))


def run_named(name: str, store: Store | None = None) -> tuple[Store, Engine]:
    st = store or Store(":memory:", "offline")
    return st, scenarios.run_scenario(st, name)


def spec(symbol: str, bars: list[list], entries: list[dict], *, start: str, end: str, rules: dict | None = None, **kw) -> dict:
    """A scripted scenario. bars = [[open time, open, high, low, close], ...]"""
    return dict(label="test", symbol=symbol, start=start, end=end, rules=rules if rules is not None else dict(NO_COST), bars=bars,
                entries=[dict(thesis="t", invalidation="i") | e for e in entries], forecasts=kw.pop("forecasts", []), **kw)


def flat_bars(symbol: str, start: str, end: str, price, path: dict[str, object] | None = None) -> list[list]:
    """30 minute bars on the venue calendar at a constant price; path changes the price from given times on."""
    from horizonlab.calendars import get_calendar
    from horizonlab.config import INSTRUMENTS
    cal, out, p = get_calendar(INSTRUMENTS[symbol].calendar), [], str(price)
    steps = sorted((path or {}).items())
    t, stop = parse_iso(start), parse_iso(end)
    while t < stop:
        while steps and parse_iso(steps[0][0]) <= t:
            p = str(steps.pop(0)[1])
        if cal.is_open(t):
            out.append([iso(t), p, p, p, p])
        t += timedelta(minutes=30)
    return out


def run_spec(sp: dict, store: Store | None = None, run_id: str = "r", until: str | None = None, broker_factory=None, **cfg) -> tuple[Store, Engine]:
    st = store or Store(":memory:", "offline")
    eng = scenarios.build(st, copy.deepcopy(sp), run_id, broker_factory=broker_factory)
    if cfg:
        eng.cfg = eng.cfg.model_copy(update=cfg)
    end = parse_iso(until or sp["end"])
    eng.run(parse_iso(sp["start"]), end)
    eng.finish(end)
    return st, eng


def fc(symbol: str, horizon: str, at: str, matures: str, predicted: str = "0.05") -> dict:
    return dict(symbol=symbol, horizon=horizon, issued_at=at, matures_at=matures, predicted=predicted)


class FaultyBroker(SimBroker):
    """The simulated venue with a scripted unreliable connection. State survives a restart of the engine."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.lose_reply = 0          # the venue accepts, the reply is lost
        self.lose_request = 0        # the venue never hears the request
        self.lookup_down = False
        self.duplicate = False
        self.submitted: list[str] = []
        self.cancels: list[str] = []
        self.foreign: list[BrokerEvent] = []

    def submit(self, req):
        if self.lose_request:
            self.lose_request -= 1
            raise BrokerTimeout("connection lost before the request arrived")
        ack = super().submit(req)
        self.submitted.append(req.client_order_id)
        if self.lose_reply:
            self.lose_reply -= 1
            raise BrokerTimeout("connection lost before the reply arrived")
        return ack

    def cancel(self, cid):
        self.cancels.append(cid)
        super().cancel(cid)

    def lookup(self, cid):
        if self.lookup_down:
            raise BrokerTimeout("status endpoint unreachable")
        return super().lookup(cid)

    def poll(self):
        q = super().poll() + self.foreign
        self.foreign = []
        return [e for ev in q for e in ((ev, ev) if self.duplicate and ev.kind == "FILL" else (ev,))]


def broker_factory(cls=FaultyBroker, costs: CostConfig | None = None, sink: list | None = None):
    def make(data, rules, cfg_costs, rates, now):
        b = cls(data, rules, costs or cfg_costs, rates, now)
        if sink is not None:
            sink.append(b)
        return b
    return make


def restart(eng: Engine, at: datetime) -> Engine:
    """A new process: everything is rebuilt from the database. Only the venue keeps its own memory."""
    from horizonlab.clock import VirtualClock
    clock = VirtualClock(at)
    m = ReplayMarket(eng.data, eng.market.rules)
    m.start(at)
    eng.broker.now = clock.now
    e2 = Engine(eng.store, eng.cfg, eng.run_id, m, eng.broker, eng.provider, clock, signals=eng.signals, extra_rates=eng.extra_rates, start=at,
                end=from_epoch(int(next(iter(eng.data.values())).cl[-1])))
    eng.signals.engine = e2
    return e2


def closes_at(eng: Engine, ts: datetime):
    return [(s, d.pos_close[epoch(ts)]) for s, d in eng.data.items() if epoch(ts) in d.pos_close]


def opens_at(eng: Engine, ts: datetime):
    return [(s, d.pos_open[epoch(ts)]) for s, d in eng.data.items() if epoch(ts) in d.pos_open]


def doc(row, key="detail") -> dict:
    return json.loads(row[key])


def cash_of(eng: Engine, sleeve: str | None = None) -> Decimal:
    sl = sleeve or next(iter(eng.ledger.sleeves))
    return eng.value(sl)["cash"]


__all__ = [n for n in dir() if not n.startswith("_")]
_ = (Path, replace, D1)

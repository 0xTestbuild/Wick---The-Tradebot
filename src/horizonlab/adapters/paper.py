"""Bounded paper trading runner. The same engine as in replay, connected to one authenticated broker sandbox.

One process per account: a lease is taken before the ledger opens, renewed on every cycle and checked again right before
each order. Stops, targets and entry expiry are watched by this process, so they work only while it runs; every start,
report and stop message says so.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..calendars import get_calendar
from ..clock import SystemClock
from ..config import INSTRUMENTS, ForecastConfig, Mode, RiskConfig, RunConfig, Settings
from ..data.cache import ParquetCache
from ..db import Store
from ..engine import Engine, register_run
from ..forecasting import HORIZONS, Forecast, ForecastBook, Forecaster, persist_score
from ..market import InstrumentData
from ..models import BrokerEvent, BrokerReject, BrokerTimeout, OrderReport, OrderRequest, Quote, VenueRules
from ..runner import code_fingerprint, dataset_manifest
from ..util import D, D0, digest, ds, dumps, epoch, floor_step, from_epoch, iso, parse_iso
from .common import MissingCredentials, Venue
from .feed import PollingFeed
from .lease import Lease, LeaseStore
from .live_gate import val

VENUE_SYMBOLS = {"alpaca": ("SPY",), "binance": ("BTC/USDT", "ETH/USDT", "SOL/USDT"), "oanda": ("EUR_USD", "USD_JPY", "GBP_USD")}
CREDENTIALS = {"alpaca": ("ALPACA_PAPER_KEY_ID", "ALPACA_PAPER_SECRET_KEY"), "binance": ("BINANCE_TESTNET_API_KEY", "BINANCE_TESTNET_SECRET"),
               "oanda": ("OANDA_PRACTICE_TOKEN", "OANDA_PRACTICE_ACCOUNT_ID")}
BASE_BUDGET = RunConfig.model_fields["base_budget_usd"].default
# Sandbox money each instrument may use when a run is created. The studies keep their own amounts; this does not touch them.
PAPER_BUDGET = {"alpaca": BASE_BUDGET, "binance": BASE_BUDGET, "oanda": D(1000)}
HISTORY_DAYS = {"alpaca": 3650, "binance": 2600, "oanda": 3650}
DATA_WAIT = timedelta(seconds=90)          # how long a review waits for its last completed bar
QUOTE_AGE_S = 120
STOP_NOTE = "Stops, targets and entry expiry are watched by this process. They do nothing while it is not running."


def paper_run_id(venue: str, budget: Decimal) -> str:
    """Another amount is another experiment with its own ledger, so it never continues the records of the $10 run."""
    return f"paper-{venue}" + ("" if budget == BASE_BUDGET else f"-{ds(budget)}")


class NotReady(RuntimeError):
    """A start condition failed. Nothing was sent."""


def connect(venue: str, s: Settings, transport: Any = None) -> Venue:
    """Sandbox client only. Live credentials are never read here, so a missing paper key cannot fall back to a live one."""
    missing = [n for n in CREDENTIALS[venue] if not val_str(getattr(s, n.lower()))]
    if missing:
        raise MissingCredentials(f"{venue} paper mode needs {' and '.join(missing)} in the environment or in .env")
    if venue == "alpaca":
        from .alpaca import Alpaca
        return Alpaca(val(s.alpaca_paper_key_id), val(s.alpaca_paper_secret_key), feed=s.alpaca_data_feed, transport=transport)
    if venue == "binance":
        from .binance import Binance
        return Binance(val(s.binance_testnet_api_key), val(s.binance_testnet_secret), transport=transport)
    from .oanda import Oanda
    return Oanda(val(s.oanda_practice_token), str(s.oanda_practice_account_id), transport=transport)


def val_str(x: Any) -> str:
    return x if isinstance(x, str) else val(x)


# ---------------------------------------------------------------------------------------------------------------------
class PaperMarket:
    """What the engine may see: completed bars from the feed and the latest venue quote."""

    def __init__(self, data: dict[str, InstrumentData], rules: dict[str, VenueRules], feed: PollingFeed):
        self.data, self.rules, self.feed = data, rules, feed
        self.bar = {s: len(d) - 1 for s, d in data.items()}
        self.mid_f = {s: float(d.c[-1]) for s, d in data.items()}

    def replace(self, s: str, d: InstrumentData) -> None:
        self.data[s], self.bar[s] = d, len(d) - 1

    def set_close(self, s: str, i: int) -> None:
        self.bar[s] = i

    def set_open(self, s: str, i: int) -> None:
        return None

    def quote(self, s: str) -> Quote | None:
        q = self.feed.state[s].quote
        if q is not None:
            self.mid_f[s] = float(q.mid)
        return q


class PaperBook(ForecastBook):
    """Forecasts issued while the bot runs are stored when they are issued. Older ones only rebuild the error history."""

    def __init__(self, book_id: str, cfg: ForecastConfig, kind: str = "paper issued"):
        super().__init__(book_id, {}, cfg, kind, {})
        self.done: dict[str, int] = {}

    def warm(self, sym: str, data: InstrumentData, until: datetime, store: Store) -> None:
        self.fc[sym] = f = Forecaster(data, self.cfg)
        n = int(np.searchsorted(f.R[:f.n], epoch(until), side="right"))
        end = from_epoch(int(data.cl[-1]))
        for h in HORIZONS:
            for i in range(n):
                if f.scheduled(h, i):
                    for m in ("zero", "ridge"):
                        self._add(self._issue(f, sym, h, i, m, end))
        self.done[sym] = int(f.R[n - 1]) if n else 0
        for r in store.all("SELECT * FROM forecasts WHERE book_id=? AND symbol=?", (self.book_id, sym)):       # what was really issued wins over a rebuild
            for x in self._by.get((sym, r["horizon"], r["model"]), []):
                if x.forecast_id == r["forecast_id"]:
                    x.reference, x.predicted, x.status = D(r["reference_price"]) if r["reference_price"] else None, D(r["predicted_return"]) if r["predicted_return"] else None, r["status"]

    def refresh(self, sym: str, data: InstrumentData) -> None:
        self.fc[sym] = Forecaster(data, self.cfg)

    def issue(self, sym: str, review: datetime, now: datetime, store: Store) -> list[Forecast]:
        """Issue every scheduled horizon for the session that is under review, once."""
        f, te = self.fc[sym], epoch(review)
        if self.done.get(sym, 0) >= te:
            return []
        i = int(np.searchsorted(f.R[:f.n], te))
        self.done[sym] = te
        if i >= f.n or f.R[i] != te:
            return []
        out = []
        with store.tx():
            for h in HORIZONS:
                if f.scheduled(h, i):
                    for m in ("zero", "ridge"):
                        x = self._issue(f, sym, h, i, m, now)
                        x.detail["ingested_at"] = iso(now)
                        self._add(x)
                        out.append(x)
                        store.insert("forecasts", dict(
                            forecast_id=x.forecast_id, book_id=self.book_id, symbol=sym, horizon=h, model=m, status=x.status, kind=self.kind, issued_at=iso(x.issued_at),
                            information_cutoff=iso(x.issued_at), data_vintage=x.vintage, reference_price=ds(x.reference), predicted_return=ds(x.predicted),
                            target_price=ds(x.reference * (1 + x.predicted)) if x.predicted is not None and x.reference is not None else None,
                            matures_at=iso(x.matures_at), links_to=None, detail=x.detail, known_at=iso(now)))
        return out

    def score_due(self, store: Store, now: datetime, books: tuple[str, ...]) -> int:
        """Score every stored forecast whose maturity has passed and whose observation is available."""
        n = 0
        q = f"SELECT f.* FROM forecasts f LEFT JOIN forecast_scores s USING(forecast_id) WHERE f.book_id IN ({','.join('?' * len(books))}) AND f.status='ISSUED' AND s.forecast_id IS NULL AND f.matures_at<=?"
        for r in store.all(q, (*books, iso(now))):
            f, mat = self.fc.get(r["symbol"]), parse_iso(r["matures_at"])
            if f is None or (int(f.data.cl[-1]) < epoch(mat) and now < mat + timedelta(hours=1)):
                continue                                                    # give a late bar one hour before calling the observation missing
            i = int(np.searchsorted(f.R[:f.n], epoch(parse_iso(r["issued_at"]))))
            x = Forecast(r["forecast_id"], r["symbol"], r["horizon"], r["model"], "ISSUED", parse_iso(r["issued_at"]), mat, D(r["reference_price"]), D(r["predicted_return"]),
                         r["data_vintage"], json.loads(r["detail"]))
            if i >= f.n:
                continue
            self._score(f, x, i, mat)
            for y in self._by.get((x.symbol, x.horizon, x.model), []):
                if y.forecast_id == x.forecast_id:
                    y.observed, y.actual, y.score_status, y.scored_at = x.observed, x.actual, x.score_status, now
            persist_score(store, r["book_id"], x, known_at=now)
            n += 1
        return n

    def prior_errors(self, symbol: str, horizon: str, direction: int, ts: datetime):
        h = super().prior_errors(symbol, horizon, direction, ts)
        h.grouping += "; intervals before this run started are reconstructed from history, not issued live"
        return h


class GuardedBroker:
    """The venue as one run may use it: lease checked before every order, order count bounded, foreign inventory excluded."""
    resting_stops = False

    def __init__(self, venue: Venue, lease: Lease, baseline: dict[str, Decimal], max_orders: int):
        self.venue, self.lease, self.baseline, self.max_orders = venue, lease, baseline, max_orders
        self.name, self.account, self.sent = venue.name, venue.account, 0

    def rules(self, symbol: str) -> VenueRules:
        return self.venue.rules(symbol)

    def submit(self, req: OrderRequest) -> BrokerEvent:
        self.lease.check()
        if not req.reduce_only and self.sent >= self.max_orders:
            raise BrokerReject(f"this bounded run may send {self.max_orders} entry orders and has sent them")       # exits are never limited
        self.sent += not req.reduce_only
        return self.venue.submit(req)

    def cancel(self, cid: str) -> None:
        self.lease.check()
        self.venue.cancel(cid)

    def poll(self) -> list[BrokerEvent]:
        return self.venue.poll()

    def lookup(self, cid: str) -> OrderReport | None:
        return self.venue.lookup(cid)

    def positions(self) -> dict[str, Decimal]:
        return {s: q - self.baseline.get(s, D0) for s, q in self.venue.positions().items()}

    def open_orders(self) -> list[str]:
        return self.venue.open_orders()


# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class PaperRunner:
    venue: Venue
    home: Path
    symbols: tuple[str, ...] = ()
    run_id: str = ""
    clock: Any = field(default_factory=SystemClock)
    sleep: Callable[[float], None] | None = None
    max_orders: int = 10
    poll_s: float = 20
    log: Callable[[str], None] = print
    history_days: int | None = None
    lease_clock: Callable[[], float] | None = None
    budget_usd: Decimal | None = None          # per instrument. None: $10 for a new run, the stored amount for an existing one

    # What a runner on another account type changes. Not dataclass fields.
    mode, account_kind, data_dir = Mode.PAPER, "sandbox", "data"

    def start(self, until: datetime) -> Engine:
        """Every check happens before the ledger can trade. A failed check raises and sends nothing."""
        v, now = self.venue, self.clock.now()
        acct = v.account_info()
        if not acct.trading_allowed:
            raise NotReady(f"the {v.name} account may not trade this product: {acct.detail}")
        self.account_ref = digest([v.name, acct.account_id], 12)            # the account number itself is not stored
        leases = LeaseStore(self.home / "leases.sqlite", self.lease_clock) if self.lease_clock else LeaseStore(self.home / "leases.sqlite")
        self.lease = leases.acquire(f"{v.name}:{self.account_ref}", info=f"{self.mode.value} runner")
        try:
            return self._start(until, acct, now)
        except BaseException:
            self.lease.release()
            raise

    def _start(self, until: datetime, acct: Any, now: datetime) -> Engine:
        v = self.venue
        want = list(self.symbols or VENUE_SYMBOLS[v.name])
        elig = v.eligibility(want)
        unavailable = {e.symbol: e.reason for e in elig if not e.ok}
        syms = tuple(e.symbol for e in elig if e.ok)
        if not syms:
            raise NotReady(f"no instrument is eligible: {unavailable}")
        self.run_id = self.run_id or f"{self.mode.value}-{v.name}"
        self.store = Store(self.home / f"{self.mode.value}.sqlite", self.mode.value)
        old = self.store.one("SELECT * FROM runs WHERE run_id=?", (self.run_id,))
        for r in self.store.all("SELECT run_id, assumptions FROM runs WHERE run_id<>?", (self.run_id,)):
            if json.loads(r["assumptions"]).get("account_ref") == self.account_ref and self.store.one("SELECT 1 FROM lots WHERE run_id=? AND CAST(qty AS REAL)<>0", (r["run_id"],)):
                raise NotReady(f"run {r['run_id']} still owns positions in this account. One account serves one profile at a time.")
        self.feed = PollingFeed(v, ParquetCache(self.home / self.data_dir), f"{v.name}_{getattr(v, 'feed', 'api')}", list(syms), self.history_days or HISTORY_DAYS[v.name], self.clock.now)
        data: dict[str, InstrumentData] = {}
        for s in syms:
            self.feed.refresh_actions(s, now - timedelta(days=self.feed.history_days))
            self.feed.fetch_bars(s)
            d = self.feed.data(s)
            q = self.feed.poll_quote(s)
            if d is None or q is None:
                raise NotReady(f"no market data for {s}: {self.feed.state[s].last_error or 'empty history'}")
            data[s] = d
        rules = {s: v.rules(s) for s in syms}
        if old is None:
            budget = self.budget_usd or BASE_BUDGET
            cfg = RunConfig(label=self._label(budget), mode=self.mode, symbols=syms, synthetic=False, multiplier=budget / BASE_BUDGET,
                            risk=RiskConfig(max_quote_age_s=QUOTE_AGE_S), forecast=frozen_forecast_config())
            need = budget * len(syms)
            if acct.buying_power < need:
                raise NotReady(f"the {self.account_kind} account has {acct.buying_power} {acct.currency} available, the profile needs {need}")
            held = {s: q for s, q in v.positions().items() if q}
            foreign = v.open_orders()
            mine = {s: q for s, q in held.items() if s in syms}
            if (mine and v.name != "binance") or foreign:
                raise NotReady(f"the account already holds {sorted(mine)} or has {len(foreign)} open orders that this bot did not create. They are never claimed, sold or cancelled. Use a dedicated paper account.")
            man = dataset_manifest(data) | {s: {"source": None, "unavailable": why, "bars": 0} for s, why in unavailable.items()}
            register_run(self.store, cfg, self.run_id, now, manifest=man, rules=rules, book_id=f"{self.run_id}-book", fingerprint=code_fingerprint(), assumptions={
                "account_ref": self.account_ref, "baseline_positions": {s: ds(q) for s, q in mine.items()}, "venue_anchor": dict(v.anchor), "endpoint": getattr(v, "endpoint", ""),
                "stops": STOP_NOTE, "baseline_note": "Holdings that existed before this run are external. They are excluded from every balance and never sold."} | self._assumptions())
            self.store.insert("forecast_books", dict(book_id=f"{self.run_id}-book", kind=f"{self.mode.value} issued", config=cfg.forecast.model_dump_json(), dataset=man, known_at=iso(now)))
            begin = now
        else:
            cfg = RunConfig.model_validate_json(old["config"])
            budget = cfg.base_budget_usd * cfg.multiplier
            if self.budget_usd is not None and self.budget_usd != budget:
                raise NotReady(f"run {self.run_id} was created with ${ds(budget)} per instrument, not ${ds(self.budget_usd)}. The amount of a run never changes; use another run id")
            if set(cfg.symbols) - set(syms):
                raise NotReady(f"this run also holds {sorted(set(cfg.symbols) - set(syms))}, which the venue does not offer now")
            begin = parse_iso(old["started_at"])
        info = json.loads(self.store.one("SELECT assumptions FROM runs WHERE run_id=?", (self.run_id,))[0])
        if info["account_ref"] != self.account_ref:
            raise NotReady("this run belongs to another account")
        v.anchor.update(info["venue_anchor"])
        self.began = begin
        self.broker = GuardedBroker(v, self.lease, {s: D(q) for s, q in info["baseline_positions"].items()}, self.max_orders)
        self.book = PaperBook(f"{self.run_id}-book", cfg.forecast, f"{self.mode.value} issued")
        for s in cfg.symbols:
            self.book.warm(s, data[s], now, self.store)
        extra = self._extra_rates()
        market = PaperMarket({s: data[s] for s in cfg.symbols}, rules, self.feed)
        self.eng = eng = Engine(self.store, cfg, self.run_id, market, self.broker, self.book, self.clock, extra_rates=extra, start=begin, end=until + timedelta(days=5))
        if hasattr(v, "watch"):
            for r in self.store.all("SELECT client_order_id, symbol FROM orders WHERE run_id=?", (self.run_id,)):
                v.watch(r[0], r[1])
        self._restore_account()
        with self.store.tx():
            self.store.conn.execute("UPDATE runs SET status='running' WHERE run_id=?", (self.run_id,))
        eng.recover()
        self._account_activity()
        if old is not None and self._mismatch():
            self.log("The account and the ledger disagree. New entries stay blocked until a review; exits continue.")
        self.snapshot()
        self._next_snap = now + timedelta(minutes=5)
        self._next_check = now + timedelta(minutes=2)
        self._pending = {s: [] for s in cfg.symbols}
        self._retry: dict[str, datetime] = {}
        self.log(f"{self.run_id}: connected to {self._connected_to()}, {len(cfg.symbols)} instruments, ${ds(budget)} each. {STOP_NOTE}")
        for s, why in unavailable.items():
            self.log(f"{s} is not traded: {why}")
        return eng

    # --- what the account type decides ---
    def _label(self, budget: Decimal) -> str:
        return f"Paper: {self.venue.name} sandbox, ${ds(budget)} per instrument"

    def _connected_to(self) -> str:
        return f"the {self.venue.name} sandbox"

    def _assumptions(self) -> dict[str, str]:
        return {}

    def _restore_account(self) -> None:
        """A real sandbox keeps its own records."""

    def _extra_rates(self) -> dict[str, tuple[Decimal, str]]:
        if self.venue.name != "binance":
            return {}
        q = self.venue.quote("BNB/USDT")                 # fees may be charged in BNB
        return {"BNB": (q.mid, f"BNB/USDT mid {ds(q.mid)} at {iso(q.ts)}")}

    # --- checks ---
    def _positions(self) -> dict[str, Decimal] | None:
        try:
            return {s: q for s, q in self.broker.positions().items() if s in self.eng.cfg.symbols}
        except (BrokerTimeout, BrokerReject):
            return None

    def _mismatch(self) -> bool:
        p = self._positions()
        return p is None or bool(self.eng.ledger.reconcile(self.clock.now(), p, record=False))

    def _account_activity(self) -> None:
        """Late fills, financing and anything on the account that this run did not do."""
        eng, v = self.eng, self.venue
        try:
            fills, cash, orders = v.recent_fills(self.began - timedelta(minutes=1)), v.cash_activities(self.began), v.open_orders()
        except (BrokerTimeout, BrokerReject) as e:
            self.log(f"account activity could not be read: {e}")
            return
        for ev in fills:
            if ev.ts >= self.began:
                eng.om.handle(ev)
        for cid in orders:
            if cid not in eng.om.by_cid:
                eng.om.handle(BrokerEvent("ACK", cid, self.clock.now()))
        for a in cash:
            if a.ts >= self.began - timedelta(days=1) and a.symbol in eng.cfg.symbols:
                eng.post_broker_cash(a.kind, a.symbol, a.amount_usd, a.ts, a.ref, a.detail)

    def snapshot(self) -> None:
        now, eng = self.clock.now(), self.eng
        if eng.om.orders:
            eng.om.reconcile(every_open_order=True)
        pos = self._positions()
        if pos is not None and eng.ledger.reconcile(now, pos, record=False):       # a fill may have crossed this check: ask for it before calling it a mismatch
            self._account_activity()
            pos = self._positions()
        eng.snapshot(now, pos)
        with self.store.tx():
            for s in self.eng.cfg.symbols:
                st = self.feed.status(s, QUOTE_AGE_S)
                d = self.eng.data[s]
                self.store.conn.execute("INSERT OR REPLACE INTO feed_status VALUES(?,?,?,?,?,?)", (self.run_id, s, st["quote_at"], iso(from_epoch(int(d.cl[-1]))), st["status"], dumps(st)))

    # --- cycle ---
    def cycle(self) -> None:
        """One pass: lease, quotes, completed bars, forecasts, venue orders, engine step, account checks."""
        eng, now = self.eng, self.clock.now()
        self.lease.renew()
        due = [(from_epoch(e[0]), e[2]) for e in eng._schedule[eng._sp:] if e[0] <= epoch(now)]
        for s in eng.cfg.symbols:
            self.feed.poll_quote(s)
            d, cal = eng.data[s], get_calendar(INSTRUMENTS[s].calendar)
            nxt = int(d.cl[-1]) + 1800
            review_due = any(c == INSTRUMENTS[s].calendar and int(d.cl[-1]) < epoch(r) for r, c in due)
            if epoch(now) >= nxt + 5 and (cal.is_open(now) or cal.is_open(from_epoch(nxt - 1)) or review_due):
                new = self.feed.fetch_bars(s)
                if new and (nd := self.feed.data(s)) is not None:
                    eng.market.replace(s, nd)
                    self.book.refresh(s, nd)
                    self._pending[s] += [nd.pos_close[c] for c in new if c in nd.pos_close]
        t = now
        for r, c in due:                                                    # a review waits a moment for its own last bar
            late = [s for s in eng.cfg.symbols if INSTRUMENTS[s].calendar == c and int(eng.data[s].cl[-1]) < epoch(r)]
            if late and now < r + DATA_WAIT:
                t = min(t, r - timedelta(seconds=1))
            else:
                for s in eng.cfg.symbols:
                    if INSTRUMENTS[s].calendar == c:
                        self.book.issue(s, r, now, self.store)
        self.book.score_due(self.store, now, (f"{self.run_id}-book", self.run_id))
        self._splits(now)
        if eng.om.orders:
            eng.om.reconcile(every_open_order=True)
        closes: list[tuple[str, int]] = []
        for s, idx in self._pending.items():
            for i in idx[:-1]:
                eng._shadow_range([(s, i)], from_epoch(int(eng.data[s].cl[i])))
            closes += [(s, i) for i in idx[-1:]]
            idx.clear()
        opens = [(s, eng.market.bar[s]) for s in {x["symbol"] for x in eng.shadows.values()} if eng.fresh(s) and eng.cal(s).is_open(now)]
        self._retry_exits(now)
        eng.step(t, closes, opens)
        if now >= self._next_check:
            self._next_check = now + timedelta(minutes=2)
            self._account_activity()
        if now >= self._next_snap or closes:
            self._next_snap = now + timedelta(minutes=5)
            self.snapshot()

    def _retry_exits(self, now: datetime) -> None:
        """A refused exit is tried again every five minutes while the venue is open."""
        for tr in list(self.eng.open.values()):
            if tr.status == "OPEN" and tr.exit_requested_at and tr.trade_id not in self.eng._exiting and not self.eng.om.for_trade(tr.trade_id):
                if self.eng.cal(tr.symbol).is_open(now) and now >= self._retry.get(tr.trade_id, now):
                    self._retry[tr.trade_id] = now + timedelta(minutes=5)
                    self.eng._exiting.add(tr.trade_id)

    def _splits(self, now: datetime) -> None:
        """The venue changes share counts on a split. Cash dividends are booked only when the venue reports a payment."""
        eng = self.eng
        for s in eng.cfg.symbols:
            ses = eng.cal(s).session_at(now)
            if INSTRUMENTS[s].market != "equity" or ses is None or eng.kv(f"split:{s}:{ses.label}"):
                continue
            self.feed.refresh_actions(s, now - timedelta(days=self.feed.history_days))
            if self.feed.state[s].failures:
                continue
            d = eng.data[s]
            nd = self.feed.data(s)
            eng.market.replace(s, nd if nd is not None else d)
            self.book.refresh(s, eng.data[s])
            keep = eng.data[s].actions
            eng.data[s].actions = tuple(a for a in keep if a.kind == "split" and a.ex_date == ses.label.isoformat())
            try:
                if eng.data[s].actions:
                    eng._corporate_actions(ses.open, [(s, eng.market.bar[s])])
            finally:
                eng.data[s].actions = keep
            with self.store.tx():
                eng.put(f"split:{s}:{ses.label}", {"checked_at": iso(now)})

    def run(self, minutes: float) -> dict[str, Any]:
        import time
        nap = self.sleep or time.sleep
        until = self.clock.now() + timedelta(minutes=minutes)
        self.start(until)
        why = f"the requested {minutes:g} minutes are over"
        try:
            while self.clock.now() < until:
                self.cycle()
                nap(self.poll_s)
        except KeyboardInterrupt:
            why = "stopped by the operator"
        finally:
            self.stop(why)
        return self.report()

    def stop(self, why: str) -> None:
        """Positions stay open. Entry orders that still wait are cancelled, because nobody would watch their expiry."""
        eng = self.eng
        try:
            self.lease.renew()
            for o in [o for o in eng.om.orders.values() if o.purpose == "entry"]:
                eng.om.request_cancel(o, "the runner stops")
            if eng.om.orders:
                eng.om.reconcile(every_open_order=True)
            self.snapshot()
        finally:
            with self.store.tx():
                self.store.conn.execute("UPDATE runs SET status=? WHERE run_id=?", (f"stopped at {iso(self.clock.now())}: {why}", self.run_id))
            self.lease.release()
        held = [t for t in eng.open.values() if t.status == "OPEN"]
        self.log(f"{self.run_id}: {why}. {len(held)} open positions" + (f" are not watched until the next start. {STOP_NOTE}" if held else "."))

    def report(self) -> dict[str, Any]:
        q = lambda sql: {r[0]: r[1] for r in self.store.all(sql, (self.run_id,))}       # noqa: E731
        return {"run_id": self.run_id, "venue": self.venue.name, "endpoint": getattr(self.venue, "endpoint", ""), "ended_at": iso(self.clock.now()),
                "ledger_order_states": q("SELECT state, COUNT(DISTINCT order_id) FROM order_events WHERE run_id=? GROUP BY state"),
                "venue_order_states_observed": dict(self.venue.observed), "decisions": q("SELECT action||':'||reason_code, COUNT(*) FROM decisions WHERE run_id=? GROUP BY 1"),
                "reconciliations": q("SELECT status, COUNT(*) FROM reconciliations WHERE run_id=? GROUP BY 1"), "feeds": {s: self.feed.status(s, QUOTE_AGE_S) for s in self.eng.cfg.symbols}}


def frozen_forecast_config() -> ForecastConfig:
    """Ridge penalties chosen on 2021 and 2022 data, read from the frozen study manifest."""
    from ..config import ROOT
    p = ROOT / "config" / "study_manifest.json"
    if not p.exists():
        return ForecastConfig()
    return ForecastConfig(alphas=json.loads(p.read_text())["body"]["alpha_selection"]["selected"])


# ---------------------------------------------------------------------------------------------------------------------
def check_connection(venue: Venue, symbols: tuple[str, ...], now: datetime) -> dict[str, Any]:
    """Read only: account, instrument rules, quote and two days of bars. Sends no order."""
    out: dict[str, Any] = {"venue": venue.name, "at": iso(now), "endpoint": getattr(venue, "endpoint", ""), "steps": {}}

    def step(name: str, fn: Callable[[], Any]) -> None:
        try:
            out["steps"][name] = {"ok": True, "result": fn()}
        except Exception as e:                                             # noqa: BLE001  every failure is reported, none is hidden
            out["steps"][name] = {"ok": False, "error": f"{type(e).__name__}: {venue.redact(e)}"[:300]}

    def acct() -> dict[str, Any]:
        a = venue.account_info()
        return {"account": f"...{a.account_id[-3:]}", "currency": a.currency, "buying_power": ds(a.buying_power), "trading_allowed": a.trading_allowed, **a.detail}
    step("account", acct)
    step("instruments", lambda: {e.symbol: "eligible" if e.ok else e.reason for e in venue.eligibility(list(symbols))})
    for s in symbols:
        step(f"quote {s}", lambda s=s: (lambda q: {"bid": ds(q.bid), "ask": ds(q.ask), "age_s": q.age(now), "source": q.source})(venue.quote(s)))
        step(f"bars {s}", lambda s=s: {"completed_30m_bars": len(venue.bars(s, now - timedelta(days=5), now))})
    out["ok"] = all(x["ok"] for x in out["steps"].values())
    return out


def order_check(venue: Venue, symbol: str, lease: Lease, clock: Any, sleep: Callable[[float], None], budget_usd: Decimal = Decimal(10)) -> dict[str, Any]:
    """Sandbox only. A resting order that is cancelled, then one small buy and the sale of what it bought. Records each state the venue reported."""
    if venue.mode != "paper":
        raise NotReady("the order check exists for sandboxes only")
    ins, seq = INSTRUMENTS[symbol], []
    if not get_calendar(ins.calendar).is_open(clock.now()):
        raise NotReady(f"the market for {symbol} is closed, so order states cannot be observed now")
    venue.account_info()
    if not next(e for e in venue.eligibility([symbol])).ok:
        raise NotReady(f"{symbol} is not eligible")
    r, q, before = venue.rules(symbol), venue.quote(symbol), venue.positions().get(symbol, D0)
    from ..costs import round_price, sellable
    per = D(1) if ins.base == "USD" else q.ask

    def go(tag: str, side: str, qty: Decimal, bound: Decimal | None, reduce: bool = False) -> str:
        cid = f"hl-check-{tag}-{epoch(clock.now())}"
        lease.check()
        ack = venue.submit(OrderRequest(cid, symbol, side, qty, price_bound=bound, reduce_only=reduce, expires_at=clock.now() + timedelta(minutes=10)))
        seq.append({"order": tag, "event": "acknowledged", "at": iso(ack.ts)})
        return cid

    def watch(tag: str, cid: str, want: set[str], tries: int = 15) -> OrderReport | None:
        rep = None
        for _ in range(tries):
            try:
                rep = venue.lookup(cid)
            except BrokerTimeout:
                rep = None
            if rep and rep.state.value in want:
                break
            sleep(1)
        seq.append({"order": tag, "event": rep.state.value.lower() if rep else "no answer", "filled": ds(sum((f.qty for f in rep.fills), D0)) if rep else None})
        return rep

    far = round_price(q.bid * Decimal("0.97"), r.price_tick, "BUY")
    rest = go("resting", "BUY", floor_step(budget_usd * Decimal("0.95") / (D(1) if ins.base == "USD" else far), r.qty_step), far)
    watch("resting", rest, {"ACKNOWLEDGED"})
    venue.cancel(rest)
    watch("resting", rest, {"CANCELED"})
    buy = go("buy", "BUY", floor_step(budget_usd * Decimal("0.95") / per, r.qty_step), round_price(q.ask * Decimal("1.003"), r.price_tick, "BUY"))
    rep = watch("buy", buy, {"FILLED"})
    if rep and rep.state.value != "FILLED":
        venue.cancel(buy)
        rep = watch("buy", buy, {"CANCELED", "FILLED"})
    got = venue.positions().get(symbol, D0) - before
    if got > 0 and (n := sellable(r, got, venue.quote(symbol).bid)) > 0:
        watch("sell", go("sell", "SELL", n, None, True), {"FILLED"})
    left = venue.positions().get(symbol, D0) - before
    return {"venue": venue.name, "symbol": symbol, "at": iso(clock.now()), "sequence": seq, "venue_states_observed": dict(venue.observed), "position_left": ds(left),
            "ok": {"acknowledged", "canceled", "filled"} <= {x["event"] for x in seq}}

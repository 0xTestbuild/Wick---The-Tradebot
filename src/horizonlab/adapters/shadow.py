"""Shadow mode: live prices, simulated account. The paper runner and the engine are used unchanged; only the account is ours.

No order can leave. ShadowVenue keeps orders, fills and positions in this process, and the connection that reads prices
refuses every request that is not a GET. Shadow has its own database, price cache and credentials, and never falls back to
the keys of paper or live mode.

Fill rule: an order fills in full at the first live quote requested after it was accepted, if the market is open and the
quote is recent. The price is the bid or ask plus the assumed slippage; an entry never fills beyond its limit or after its
window. Fees and overnight financing follow the venue rules of the run.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..calendars import get_calendar
from ..config import INSTRUMENTS, Mode, Settings
from ..costs import compute_fee, executable, financing_amount_quote, offline_rules
from ..models import BrokerEvent, BrokerReject, OrderReport, OrderRequest, OrderState, Quote
from ..util import CENT, D, D0, ds, floor_step, parse_iso
from .binance import Binance
from .common import AccountInfo, Bar, CashActivity, Eligibility, MissingCredentials, Venue, read_only
from .live_gate import val
from .paper import QUOTE_AGE_S, VENUE_SYMBOLS, PaperRunner, val_str

CREDENTIALS = {"alpaca": ("ALPACA_SHADOW_KEY_ID", "ALPACA_SHADOW_SECRET_KEY"), "binance": (), "oanda": ("OANDA_SHADOW_TOKEN", "OANDA_SHADOW_ACCOUNT_ID")}
FILL_NOTE = "Simulated in full at the first live quote after the order, at the bid or ask plus assumed slippage. No order was sent and no broker confirmed a fill."


class ShadowSettings(BaseSettings):
    """Keys that shadow mode may read prices with. Separate from the paper and live fields in config.Settings."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    alpaca_shadow_key_id: SecretStr | None = None
    alpaca_shadow_secret_key: SecretStr | None = None
    oanda_shadow_token: SecretStr | None = None
    oanda_shadow_account_id: str | None = None


class BinancePublic(Binance):
    """Production market data without a key. The private endpoints are out of reach: no key exists and their host is not allowed."""

    def __init__(self, now: Callable[[], datetime], transport: Any = None):
        super().__init__("", "", transport=transport)
        self.mode, self.api, self.now = "shadow", self.public, now
        self.endpoint = self.public.urls["api"]["public"]

    def _fees(self, symbol: str) -> tuple[Decimal, str, str]:
        r = offline_rules(symbol)
        return r.fee_rate, r.fee_asset, "assumed fee (docs/ASSUMPTIONS.md)"

    def quote(self, symbol: str) -> Quote:
        return replace(super().quote(symbol), ts=self.now())       # this endpoint has no timestamp: the time of receipt is used


def connect_shadow(venue: str, now: Callable[[], datetime], s: ShadowSettings | None = None, transport: Any = None) -> "ShadowVenue":
    s = s or ShadowSettings()
    missing = [n for n in CREDENTIALS[venue] if not val_str(getattr(s, n.lower()))]
    if missing:
        raise MissingCredentials(f"{venue} shadow mode needs {' and '.join(missing)} in the environment or in .env, to read prices only")
    if venue == "binance":
        src: Venue = BinancePublic(now, transport)
        sessions = [src.public.session]
    elif venue == "alpaca":
        from .alpaca import Alpaca
        src = Alpaca(val(s.alpaca_shadow_key_id), val(s.alpaca_shadow_secret_key), feed=Settings().alpaca_data_feed, transport=transport)
        sessions = [src.api._session, src.data._session]
    else:
        from .oanda import Oanda
        src = Oanda(val(s.oanda_shadow_token), str(s.oanda_shadow_account_id), transport=transport)
        sessions = [src.s]
    for x in sessions:
        read_only(x)
    return ShadowVenue(src, now)


@dataclass
class _Held:
    req: OrderRequest
    broker_id: str
    state: OrderState = OrderState.ACKNOWLEDGED
    fill: BrokerEvent | None = None


class ShadowVenue(Venue):
    """Prices and trading rules come from the source. Orders, fills, positions, financing and dividends are simulated here."""

    def __init__(self, source: Any, now: Callable[[], datetime]):
        super().__init__("shadow", source.redact)
        self._source, self.now, self.name, self.account = source, now, source.name, f"shadow-{source.name}"
        self.endpoint, self.feed = f"{source.endpoint} (read only)", getattr(source, "feed", "public" if source.name == "binance" else "api")
        self.budget = D(10)                                                # simulated dollars for each instrument the venue offers
        self.orders: dict[str, _Held] = {}
        self.moves: list[tuple[datetime, str, Decimal]] = []               # every change of a position, oldest first
        self._actions: dict[str, list[dict[str, str]]] = {}
        if hasattr(source, "corporate_actions"):
            self.corporate_actions = self._corporate_actions

    # --- read from the venue ---
    def eligibility(self, symbols: list[str]) -> list[Eligibility]:
        out = self._source.eligibility(symbols)
        self._rules = {s: replace(r, notes="Shadow: the rules are the venue's, every fill is simulated.") for s, r in self._source._rules.items()}
        return out

    def bars(self, symbol: str, start: datetime, end: datetime) -> list[Bar]:
        return self._source.bars(symbol, start, end)

    def _corporate_actions(self, symbol: str, start: datetime, end: datetime) -> list[dict[str, str]]:
        self._actions[symbol] = self._source.corporate_actions(symbol, start, end)
        return self._actions[symbol]

    def quote(self, symbol: str) -> Quote:
        """A new live quote. Orders that were waiting for one fill against it."""
        q = self._source.quote(symbol)
        self.last_quote[symbol] = q
        for cid, o in self.orders.items():
            if o.req.symbol == symbol and o.state == OrderState.ACKNOWLEDGED:
                self._match(cid, o, q)
        return q

    # --- simulated account ---
    def account_info(self) -> AccountInfo:
        money = self.budget * len(VENUE_SYMBOLS[self.name])
        return AccountInfo(self.account, "USDT" if self.name == "binance" else "USD", money, money, True, {"account": "simulated in this process"})

    def _match(self, cid: str, o: _Held, q: Quote) -> None:
        now, r, req = self.now(), self._rules[o.req.symbol], o.req
        if req.expires_at and now >= req.expires_at:
            o.state = OrderState.EXPIRED                                    # also after a restart: a closed window never fills
            return
        if q.age(now) > QUOTE_AGE_S or not get_calendar(INSTRUMENTS[req.symbol].calendar).is_open(now):
            return
        px = executable(r, q, req.side)
        if req.price_bound is not None and ((px > req.price_bound) if req.side == "BUY" else (px < req.price_bound)):
            return
        fee = compute_fee(r, req.side, req.qty, px, now)
        edge = q.ask if req.side == "BUY" else q.bid
        o.fill = BrokerEvent("FILL", cid, now, o.broker_id, f"{cid}/1", req.qty, px, fee.amount, fee.asset, q.mid, abs(edge - q.mid), abs(px - edge), "simulated at a live quote")
        o.state = OrderState.FILLED
        got = req.qty - (fee.amount if r.accounting == "spot" and req.side == "BUY" and fee.asset == INSTRUMENTS[req.symbol].base else D0)
        self.moves.append((now, req.symbol, got if req.side == "BUY" else -req.qty))

    def submit(self, req: OrderRequest) -> BrokerEvent:
        r = self._rules[req.symbol]
        if req.client_order_id in self.orders:
            raise BrokerReject("duplicate client order id")
        if floor_step(req.qty, r.qty_step) != req.qty or req.qty < r.min_qty:
            raise BrokerReject(f"quantity {req.qty} violates step {r.qty_step} or minimum {r.min_qty}")
        if req.symbol in self.last_quote and req.qty * self.last_quote[req.symbol].bid < r.min_notional:
            raise BrokerReject(f"the order is below the venue's minimum value of {r.min_notional}")
        if r.accounting == "spot" and req.side == "SELL":
            busy = sum((o.req.qty for o in self.orders.values() if o.state == OrderState.ACKNOWLEDGED and o.req.symbol == req.symbol and o.req.side == "SELL"), D0)
            if req.qty > self.positions().get(req.symbol, D0) - busy:
                raise BrokerReject("insufficient balance: more than the simulated account holds")
        o = self.orders[req.client_order_id] = _Held(req, f"SHADOW-{req.client_order_id}")
        return BrokerEvent("ACK", req.client_order_id, self.now(), o.broker_id)

    def cancel(self, client_order_id: str) -> None:
        o = self.orders.get(client_order_id)
        if o is not None and o.state == OrderState.ACKNOWLEDGED:
            o.state = OrderState.CANCELED

    def lookup(self, client_order_id: str) -> OrderReport | None:
        o = self.orders.get(client_order_id)
        return OrderReport(client_order_id, o.broker_id, o.state, [o.fill] if o.fill else []) if o else None

    def open_orders(self) -> list[str]:
        return [c for c, o in self.orders.items() if o.state == OrderState.ACKNOWLEDGED]

    def recent_fills(self, since: datetime) -> list[BrokerEvent]:
        return [o.fill for o in self.orders.values() if o.fill and o.fill.ts >= since]

    def held(self, symbol: str, until: datetime | None = None) -> Decimal:
        """Position now, or as it was just before a moment."""
        return sum((q for ts, s, q in self.moves if s == symbol and (until is None or ts < until)), D0)

    def positions(self) -> dict[str, Decimal]:
        return {s: q for s in {m[1] for m in self.moves} if (q := self.held(s)) != 0}

    def cash_activities(self, since: datetime) -> list[CashActivity]:
        """Overnight financing at each session close and dividends at each ex-date in (since, now]. The reference is stable, so the ledger books each once."""
        out, now = [], self.now()
        for s in {m[1] for m in self.moves}:
            r, q, cal = self._rules.get(s), self.last_quote.get(s), get_calendar(INSTRUMENTS[s].calendar)
            if r is None or q is None:
                continue
            if r.accounting == "margin":
                for x in cal.sessions[cal.last_session_opened(since).index:cal.last_session_opened(now).index + 1]:
                    if since < x.close <= now and (qty := self.held(s, x.close)):
                        days = 3 if x.label.weekday() == 2 else 1            # the same rule as in replays
                        amt = financing_amount_quote(r, qty, q.mid, days) / (q.mid if INSTRUMENTS[s].base == "USD" else 1)
                        if amt := amt.quantize(r.accounting_quantum):
                            out.append(CashActivity(f"shadow:financing:{s}:{x.label}", "financing", s, amt, x.close, {"days": days, "simulated": True, "assumption": r.source}))
            for a in self._actions.get(s, []):
                if a["kind"] == "dividend":
                    t = cal.on_or_after(date.fromisoformat(a["ex_date"])).open
                    if since < t <= now and (amt := (self.held(s, t) * D(a["amount"])).quantize(CENT)):
                        out.append(CashActivity(f"shadow:dividend:{s}:{a['ex_date']}", "dividend", s, amt, t, {"per_share": a["amount"], "simulated": True}))
        return out

    def split(self, symbol: str, day: str) -> None:
        for a in self._actions.get(symbol, []):
            if a["kind"] == "split" and a["ex_date"] == day and (q := self.held(symbol)):
                self.moves.append((self.now(), symbol, q * (D(a["amount"]) - 1)))

    def restore(self, orders: list[Any], moves: list[tuple[datetime, str, Decimal]]) -> None:
        """After a restart. A requested cancel counts as done, because nothing outside this process could have filled the order."""
        self.moves = list(moves)
        for o in orders:
            req = OrderRequest(o.client_order_id, o.symbol, o.side, o.qty, o.type, o.trigger_price, o.price_bound, reduce_only=o.purpose != "entry", expires_at=o.expires_at)
            self.orders[o.client_order_id] = _Held(req, f"SHADOW-{o.client_order_id}", OrderState.CANCELED if o.state == OrderState.CANCEL_REQUESTED else OrderState.ACKNOWLEDGED)


@dataclass
class ShadowRunner(PaperRunner):
    """The paper runner on a simulated account. It differs in what it stores and in what the account cannot remember by itself."""
    max_orders: int = 1_000_000                                            # nothing is sent, so nothing needs a bound

    mode, account_kind, data_dir = Mode.SHADOW, "simulated", "shadow_data"

    def __post_init__(self) -> None:
        if not isinstance(self.venue, ShadowVenue):
            raise TypeError("shadow mode runs only on a simulated account")
        self.venue.budget = self.budget_usd or self.venue.budget

    def _label(self, budget: Decimal) -> str:
        return f"Shadow: live {self.venue.name} prices, ${ds(budget)} per instrument"

    def _connected_to(self) -> str:
        return f"live {self.venue.name} prices, read only. All orders and fills are simulated"

    def _assumptions(self) -> dict[str, str]:
        return {"fills": FILL_NOTE, "live_orders": "None. The price connection can only read.", "financing": "Simulated at each currency session close from the venue rules of the run, at the latest price seen.",
                "dividends": "Simulated on the ex-date, although a broker pays later."}

    def _extra_rates(self) -> dict[str, tuple[Decimal, str]]:
        return {}

    def _restore_account(self) -> None:
        """Rebuild the simulated account from the append only records, not from the balances it is later compared with."""
        self.venue.restore([o for o in self.eng.om.orders.values() if o.state != OrderState.INTENT],
                           [(parse_iso(r["known_at"]), r["symbol"], D(r["qty"])) for r in self.store.all("SELECT symbol, qty, known_at FROM qty_entries WHERE run_id=? ORDER BY entry_id", (self.run_id,))])
        self._carried = self.began

    def cycle(self) -> None:
        now = self.clock.now()
        self.lease.renew()
        for a in self.venue.cash_activities(self._carried):                 # before a new quote can fill an exit, so it reaches the lots that were held
            self.eng.post_broker_cash(a.kind, a.symbol, a.amount_usd, a.ts, a.ref, a.detail)
        self._carried = now
        super().cycle()

    def _splits(self, now: datetime) -> None:
        eng = self.eng
        days = {s: x.label.isoformat() for s in eng.cfg.symbols if (x := eng.cal(s).session_at(now)) and not eng.kv(f"split:{s}:{x.label}")}
        super()._splits(now)
        for s, day in days.items():
            if eng.kv(f"split:{s}:{day}"):
                self.venue.split(s, day)

    def report(self) -> dict[str, Any]:
        return super().report() | {"mode": "shadow", "fills": FILL_NOTE, "orders_sent_to_a_broker": 0}


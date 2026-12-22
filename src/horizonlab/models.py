"""Shared records used by the engine, the ledger and the adapters."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol

from .util import D, D0, ds, iso, parse_iso


class OrderState(StrEnum):
    INTENT = "INTENT"
    SUBMITTED = "SUBMITTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELED = "CANCELED"
    REPLACED = "REPLACED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    UNKNOWN = "UNKNOWN"


TERMINAL = {OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED, OrderState.EXPIRED, OrderState.REPLACED}


@dataclass(slots=True)
class Quote:
    symbol: str
    ts: datetime
    bid: Decimal
    ask: Decimal
    mid: Decimal
    source: str
    simulated_spread: bool = True

    def age(self, now: datetime) -> float:
        return (now - self.ts).total_seconds()

    @property
    def spread_bps(self) -> Decimal:
        return (self.ask - self.bid) / self.mid * 10000 if self.mid else D0


@dataclass(slots=True)
class VenueRules:
    """Venue metadata in force for a symbol. Stored with each run."""
    symbol: str
    venue: str
    effective_from: str
    source: str
    verified: bool
    price_tick: Decimal
    qty_step: Decimal
    min_qty: Decimal
    min_notional: Decimal
    accounting: str                  # 'spot' (cash exchanged) or 'margin' (FX: gains posted in home currency)
    settlement_days: int = 0
    margin_rate: Decimal = Decimal(1)
    fee_rate: Decimal = D0           # proportional fee per fill
    fee_fixed: Decimal = D0          # fixed fee per fill in quote currency
    fee_asset: str = "quote"         # 'quote', 'received' (base on buys, quote on sells) or an asset code
    fee_schedule: str = "flat"       # 'flat' or 'us_equity_regulatory'
    half_spread_bps: Decimal = D0
    slippage_bps: Decimal = D0
    financing_long: Decimal = D0     # annual rate, negative = cost
    financing_short: Decimal = D0
    fractionable: bool = True
    accounting_quantum: Decimal = Decimal("0.00000001")
    notes: str = ""

    def doc(self) -> dict[str, Any]:
        return {k: (ds(v) if isinstance(v, Decimal) else v) for k, v in asdict_slots(self).items()}


def asdict_slots(o: Any) -> dict[str, Any]:
    return {f.name: getattr(o, f.name) for f in fields(o)}


@dataclass(slots=True)
class OrderRequest:
    client_order_id: str
    symbol: str
    side: str                       # BUY or SELL
    qty: Decimal
    type: str = "MARKET"            # MARKET, STOP, TAKE_PROFIT
    trigger_price: Decimal | None = None
    price_bound: Decimal | None = None
    reduce_only: bool = False
    tif: str = "WINDOW"
    oco_group: str | None = None
    expires_at: datetime | None = None


@dataclass(slots=True)
class BrokerEvent:
    kind: str                       # ACK, FILL, CANCELED, REJECTED, EXPIRED, CORRECTION
    client_order_id: str
    ts: datetime
    broker_order_id: str | None = None
    exec_id: str | None = None
    qty: Decimal = D0
    price: Decimal = D0
    fee: Decimal = D0
    fee_asset: str = ""
    mid: Decimal | None = None      # market reference at the fill, for cost attribution
    half_spread: Decimal = D0       # price units, already inside price
    slippage: Decimal = D0          # price units, already inside price
    reason: str = ""
    rate_gain: Decimal | None = None    # venue's own quote to home currency factors, when it reports them (margin FX)
    rate_loss: Decimal | None = None


@dataclass(slots=True)
class OrderReport:
    """Broker's view of one order, used by reconciliation."""
    client_order_id: str
    broker_order_id: str | None
    state: OrderState
    fills: list[BrokerEvent] = field(default_factory=list)


class BrokerTimeout(RuntimeError):
    """The request may or may not have reached the venue."""


class BrokerReject(RuntimeError):
    """The venue definitively refused the request."""


class Broker(Protocol):
    name: str
    account: str
    resting_stops: bool

    def rules(self, symbol: str) -> VenueRules: ...
    def submit(self, req: OrderRequest) -> BrokerEvent: ...
    def cancel(self, client_order_id: str) -> None: ...
    def poll(self) -> list[BrokerEvent]: ...
    def lookup(self, client_order_id: str) -> OrderReport | None: ...
    def positions(self) -> dict[str, Decimal]: ...
    def open_orders(self) -> list[str]: ...


@dataclass
class Order:
    order_id: str
    client_order_id: str
    run_id: str
    sleeve_id: str
    trade_id: str
    symbol: str
    category: str
    purpose: str                    # entry, exit, protect, sweep
    side: str
    qty: Decimal
    type: str
    state: OrderState
    created_at: datetime
    allocations: list[tuple[str, Decimal]]      # (trade_id, quantity), fixed before submission
    trigger_price: Decimal | None = None
    price_bound: Decimal | None = None
    expires_at: datetime | None = None
    filled_qty: Decimal = D0
    avg_price: Decimal = D0
    broker_order_id: str | None = None
    decision_id: str | None = None
    not_found_checks: int = 0
    reason: str = ""
    submit_attempts: int = 0
    oco_group: str | None = None

    @property
    def open(self) -> bool:
        return self.state not in TERMINAL

    @property
    def remaining(self) -> Decimal:
        return self.qty - self.filled_qty


@dataclass
class Trade:
    trade_id: str
    run_id: str
    sleeve_id: str
    symbol: str
    category: str
    strategy: str
    strategy_version: str
    direction: int
    status: str                     # PLANNED, OPEN, CLOSED, CANCELED
    decision_id: str
    created_at: datetime
    thesis: str
    invalidation: str
    regime: str
    planned_qty: Decimal
    entry_deadline: datetime
    planned_target: str             # nominal target date before anchoring
    planned_hold_days: int
    forecast_id: str | None = None
    baseline_forecast_id: str | None = None
    forecast_ref: Decimal | None = None
    forecast_return: Decimal | None = None
    stop_price: Decimal | None = None
    stop_distance: Decimal | None = None
    take_profit: Decimal | None = None
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    anchor_session: str | None = None
    nominal_target: str | None = None
    original_deadline: datetime | None = None
    active_deadline: datetime | None = None
    execution_window_end: datetime | None = None
    hard_limit: datetime | None = None
    mandatory_flat: datetime | None = None
    extensions: int = 0
    entry_qty: Decimal = D0
    entry_value_quote: Decimal = D0
    exit_qty: Decimal = D0
    exit_value_quote: Decimal = D0
    fees_usd: Decimal = D0
    spread_cost_usd: Decimal = D0
    slippage_cost_usd: Decimal = D0
    financing_usd: Decimal = D0
    dividends_usd: Decimal = D0
    exit_reason: str | None = None
    exit_requested_at: datetime | None = None
    overdue_since: datetime | None = None
    halted: bool = False
    open_ended: bool = False        # benchmark holdings only
    intraday: bool = False
    split_ratio: Decimal = Decimal(1)   # product of splits since the forecast reference was fixed

    @property
    def entry_price(self) -> Decimal:
        return self.entry_value_quote / self.entry_qty if self.entry_qty else D0

    @property
    def exit_price(self) -> Decimal:
        return self.exit_value_quote / self.exit_qty if self.exit_qty else D0


_DT = {"created_at", "entry_deadline", "opened_at", "closed_at", "original_deadline", "active_deadline",
       "execution_window_end", "hard_limit", "mandatory_flat", "exit_requested_at", "overdue_since", "expires_at"}


def to_doc(o: Order | Trade) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in asdict(o).items():
        if isinstance(v, Decimal):
            v = ds(v)
        elif isinstance(v, datetime):
            v = iso(v)
        elif k == "allocations":
            v = [[t, ds(q)] for t, q in v]
        out[k] = v
    return out


def _load(cls: type, doc: dict[str, Any]) -> Any:
    kw: dict[str, Any] = {}
    for f in fields(cls):
        if f.name not in doc:
            continue
        v = doc[f.name]
        if v is not None:
            if f.name in _DT:
                v = parse_iso(v)
            elif "Decimal" in str(f.type) and f.name != "allocations":
                v = D(v)
            elif f.name == "allocations":
                v = [(t, D(q)) for t, q in v]
            elif f.name == "state":
                v = OrderState(v)
        kw[f.name] = v
    return cls(**kw)


def order_from_doc(doc: dict[str, Any]) -> Order:
    return _load(Order, doc)


def trade_from_doc(doc: dict[str, Any]) -> Trade:
    return _load(Trade, doc)

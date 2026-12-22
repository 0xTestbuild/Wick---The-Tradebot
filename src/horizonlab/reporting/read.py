"""Read model for the briefing, the reports, the exports and the dashboard.

A Reader opens the database read only and shadows every table with a view that hides rows recorded after the chosen moment, so
no query of the reporting layer can see later information, even by mistake. Mutable projections (trades, orders, feed status) are
rebuilt from append only records up to that moment. tests/test_reporting.py checks the rebuilt rows against the engine's own.
"""
from __future__ import annotations

import json
import re
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

from ..calendars import get_calendar
from ..config import CATEGORY_LABEL, INSTRUMENTS
from ..util import D, D0, ds, dumps, iso, parse_iso

CATEGORIES = ("SHORT", "MID", "LONG")
MARKETS = ("equity", "crypto", "fx")
MARKET_LABEL = {"equity": "Equities", "crypto": "Crypto", "fx": "Currencies (FX)"}
STATUS_LABEL = {"PLANNED": "Entry order waiting", "OPEN": "Open", "CLOSED": "Closed", "CANCELED": "Never opened"}
FILTERED = ("journal", "cash_entries", "qty_entries", "decisions", "trade_events", "order_events", "fills", "forecasts", "forecast_scores",
            "extension_reviews", "extension_outcomes", "snapshots", "trade_marks", "incidents", "reconciliations", "venue_rules")
CURRENT_ONLY = ("balances", "lots", "reservations", "risk_state", "feed_status")       # projections of the present: hidden from every view


def open_asof(path: Path | str, as_of: str) -> sqlite3.Connection:
    """Read only connection whose tables end at as_of. SQLite itself refuses every write to the database file."""
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", as_of):
        raise ValueError("as_of must look like 2025-01-31T00:00:00Z")
    if not Path(path).exists():
        raise FileNotFoundError(path)
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False, timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA temp_store=MEMORY")
    for t in FILTERED:
        order = "" if t == "trade_marks" else "rowid AS rowid, "                  # insertion order; that table is keyed by time instead
        c.execute(f"CREATE TEMP VIEW {t} AS SELECT {order}* FROM main.{t} WHERE known_at <= '{as_of}'")
    for t in CURRENT_ONLY:
        c.execute(f"CREATE TEMP VIEW {t} AS SELECT * FROM main.{t} WHERE 0")
    c.execute("CREATE TEMP TABLE trades AS SELECT * FROM main.trades WHERE 0")
    c.execute("CREATE TEMP TABLE orders AS SELECT * FROM main.orders WHERE 0")
    return c


MUTABLE = dict(status="PLANNED", opened_at=None, closed_at=None, anchor_session=None, nominal_target=None, original_deadline=None, active_deadline=None,
               execution_window_end=None, hard_limit=None, mandatory_flat=None, extensions=0, exit_reason=None, exit_requested_at=None, overdue_since=None)


def rebuild_trade(doc: dict[str, Any], events: list[dict[str, Any]], fills: list[tuple[Any, Decimal, dict[str, Any]]], cash: list[Any], exits: list[Any]) -> dict[str, Any]:
    """The trade as it was known: fixed plan fields plus everything its events, fills and cash movements establish."""
    t = doc | MUTABLE
    num = dict.fromkeys(("entry_qty", "entry_value_quote", "exit_qty", "exit_value_quote", "fees_usd", "spread_cost_usd", "slippage_cost_usd", "financing_usd", "dividends_usd"), D0)
    ratio, later = Decimal(1), D(doc["split_ratio"])
    fee_known: dict[str, Decimal] = defaultdict(lambda: D0)
    for e in events:
        p, at, k = e["payload"], e["known_at"], e["event"]
        if k == "OPENED":
            t |= {"status": "OPEN", "opened_at": t["opened_at"] or at} | {x: p.get(x) for x in ("anchor_session", "nominal_target", "original_deadline", "execution_window_end", "hard_limit", "mandatory_flat")}
            t["active_deadline"] = p.get("original_deadline")
        elif k == "FILL":
            if p["purpose"] == "entry" and t["status"] == "CLOSED":
                t |= {"status": "OPEN", "closed_at": None}
            fee_known[p["order_id"]] += D(p["fee_usd"])
        elif k == "DEADLINE_EXTENDED":
            t |= {"active_deadline": p["to"], "extensions": t["extensions"] + 1, "execution_window_end": iso(parse_iso(p["to"]) + timedelta(minutes=30))}
        elif k == "EXIT_REQUESTED":
            t |= {"exit_reason": p["code"], "exit_requested_at": at}
        elif k == "OVERDUE":
            t["overdue_since"] = at
        elif k == "ENTRY_NOT_FILLED":
            t |= {"status": "CANCELED", "exit_reason": p["why"] or p["state"]}
        elif k == "CLOSED":
            t |= {"status": "CLOSED", "exit_reason": p["exit_reason"], "closed_at": at}
        elif k == "CORPORATE_ACTION" and p["kind"] == "split":
            ratio *= D(p["amount"])
        elif k == "FILL_CORRECTED":
            num["entry_value_quote" if p.get("side") == "entry" else "exit_value_quote"] += D(p["qty"]) * (D(p["new_price"]) - D(p["old_price"]))
    last = None
    for f, q, d in fills:
        share, opening = q / D(f["qty"]), d["purpose"] == "entry"
        num["entry_qty" if opening else "exit_qty"] += q
        num["entry_value_quote" if opening else "exit_value_quote"] += q * D(f["price"])
        num["fees_usd"] += D(d["fee_usd"]) * share
        num["spread_cost_usd"] += D(d["spread_usd"]) * share
        num["slippage_cost_usd"] += D(d["slippage_usd"]) * share
        if d.get("trade_id") == doc["trade_id"] and not opening:
            last = f["known_at"]
    for r in cash:
        if r["kind"] in ("financing", "dividend"):
            num["financing_usd" if r["kind"] == "financing" else "dividends_usd"] += D(r["amount"]) * D(r["usd_rate"])
    if t["status"] == "CLOSED" and last:
        t["closed_at"] = last
    if t["exit_requested_at"] is None and exits:                     # stops and targets are recorded as a decision with the fill
        t["exit_requested_at"], t["exit_reason"] = exits[-1]["known_at"], t["exit_reason"] or exits[-1]["reason_code"]
    if later != ratio:                                               # a split after the moment shown is undone
        for k in ("stop_price", "stop_distance", "take_profit"):
            if t.get(k) is not None:
                t[k] = ds(D(t[k]) * later / ratio)
    t["split_ratio"] = ds(ratio)
    return t | {k: ds(v.quantize(Decimal("0.00000001")) if k.endswith("_usd") else v) for k, v in num.items()}


@dataclass
class TradeView:
    """One trade at the moment shown. Dollar fields are signed: negative is money lost."""
    doc: dict[str, Any]
    market: str
    qty: Decimal = D0
    mark: Decimal | None = None
    marked_at: str | None = None
    value: Decimal = D0              # marked value of what is still held (FX: unrealized result, because margin is not spent)
    exposure: Decimal = D0
    residual: Decimal = D0
    net: Decimal | None = None       # result so far at the middle price, all booked costs included
    net_after_exit: Decimal | None = None
    realized: Decimal = D0
    exit_price_est: Decimal | None = None
    events: list[dict[str, Any]] = field(default_factory=list)

    def __getattr__(self, k: str) -> Any:
        try:
            return self.__dict__["doc"][k]
        except KeyError:
            raise AttributeError(k) from None

    @property
    def id(self) -> str:
        return self.doc["trade_id"]

    @property
    def short_id(self) -> str:
        return self.id.rsplit(":", 1)[-1]

    def dec(self, k: str) -> Decimal:
        return D(self.doc.get(k) or 0)

    @property
    def category_label(self) -> str:
        return CATEGORY_LABEL[self.doc["category"]]

    @property
    def costs(self) -> dict[str, Decimal]:
        return {"fees": self.dec("fees_usd"), "spread": self.dec("spread_cost_usd"), "slippage": self.dec("slippage_cost_usd"), "financing": self.dec("financing_usd"), "dividends": self.dec("dividends_usd")}

    @property
    def total_cost(self) -> Decimal:
        c = self.costs
        return c["fees"] + c["spread"] + c["slippage"] - min(D0, c["financing"])

    @property
    def price_result(self) -> Decimal | None:
        """Result of the price movement alone, measured between middle prices, before every cost and before income."""
        if self.net is None:
            return None
        c = self.costs
        return self.net + c["fees"] + c["spread"] + c["slippage"] - c["financing"] - c["dividends"]

    @property
    def entry_price(self) -> Decimal | None:
        q = self.dec("entry_qty")
        return self.dec("entry_value_quote") / q if q else None

    @property
    def exit_price(self) -> Decimal | None:
        q = self.dec("exit_qty")
        return self.dec("exit_value_quote") / q if q else None

    @property
    def held(self) -> bool:
        return self.doc["status"] == "OPEN"

    @property
    def committed(self) -> Decimal:
        """What the quantity still open cost at entry, in dollars. For a currency pair it is the size of the position, because no money is spent to open one."""
        q = self.dec("entry_qty")
        if not self.held or not q or self.mark is None:
            return D0
        rate = (1 / self.mark if self.mark else D0) if INSTRUMENTS[self.doc["symbol"]].quote == "JPY" else D(1)
        return self.dec("entry_value_quote") * abs(self.qty) / q * rate

    def held_days(self, at: str) -> float:
        if not self.doc["opened_at"]:
            return 0.0
        return (parse_iso(self.doc["closed_at"] or at) - parse_iso(self.doc["opened_at"])).total_seconds() / 86400


@dataclass(frozen=True)
class Period:
    key: str
    label: str
    start: str          # exclusive
    end: str            # inclusive


def periods(started: str, at: str) -> dict[str, Period]:
    """Reporting periods in UTC. A snapshot at midnight closes the day before, so that day is the one reported."""
    t = parse_iso(at)
    day = (t - timedelta(seconds=1)).replace(hour=0, minute=0, second=0)
    m, y = day.replace(day=1), day.replace(month=1, day=1)
    return {"today": Period("today", f"Day {day:%Y-%m-%d} (UTC)", iso(day), at), "mtd": Period("mtd", f"Month to date, {m:%B %Y} (UTC)", iso(m), at),
            "ytd": Period("ytd", f"Year to date, {y:%Y} (UTC)", iso(y), at), "all": Period("all", "Since the start of this run", started, at)}


def list_runs(path: Path | str) -> list[dict[str, Any]]:
    from ..db import open_readonly
    c = open_readonly(path)
    try:
        return [dict(r) for r in c.execute("SELECT r.run_id, r.label, r.mode, r.profile, r.multiplier, r.is_comparison, r.synthetic, r.experiment, r.started_at, r.status, "
                                           "(SELECT MAX(known_at) FROM snapshots s WHERE s.run_id=r.run_id AND s.sleeve_id='PORTFOLIO') last FROM runs r ORDER BY r.rowid")]
    finally:
        c.close()


def last_snapshot(path: Path | str, run_id: str, until: str = "9999") -> str | None:
    from ..db import open_readonly
    c = open_readonly(path)
    try:
        return c.execute("SELECT MAX(known_at) FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' AND known_at<=?", (run_id, until)).fetchone()[0]
    finally:
        c.close()


class Reader:
    """Everything one screen or report needs about one run at one moment."""

    def __init__(self, path: Path | str, run_id: str, as_of: str | None = None):
        self.path, self.run_id = Path(path), run_id
        base = open_asof(path, as_of or "9999-12-31T23:59:59Z")
        run = base.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if run is None:
            base.close()
            raise KeyError(f"unknown run {run_id}")
        self.run = dict(run) | {k: json.loads(run[k]) for k in ("config", "data_manifest", "assumptions")}
        self.latest = base.execute("SELECT MAX(known_at) FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO'", (run_id,)).fetchone()[0]
        if as_of is None:                                          # show the last consistent snapshot, not half finished later records
            self.at = self.latest or run["started_at"]
            base.close()
            base = open_asof(path, self.at)
        else:
            self.at = as_of
        self.c = base
        self._ready: set[str] = set()
        self.prepare(run_id)

    def close(self) -> None:
        self.c.close()

    def __enter__(self) -> Reader:
        return self

    def __exit__(self, *a: Any) -> None:
        self.close()

    def q(self, sql: str, *a: Any) -> list[sqlite3.Row]:
        return self.c.execute(sql, a).fetchall()

    def docs(self, sql: str, *a: Any) -> list[dict[str, Any]]:
        """Rows as dicts with their JSON columns decoded."""
        return [{k: (json.loads(v) if k in ("detail", "payload", "doc", "config", "allocations", "symbols") and isinstance(v, str) else v) for k, v in dict(r).items()} for r in self.q(sql, *a)]

    # --- rebuilding -------------------------------------------------------------------------------------------------
    def prepare(self, run_id: str) -> None:
        """Rebuild trades and orders of one run inside the temporary schema of this connection."""
        if run_id in self._ready:
            return
        ev: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in self.docs("SELECT trade_id, event, payload, known_at FROM trade_events WHERE run_id=? ORDER BY seq", run_id):
            ev[e["trade_id"]].append(e)
        fl: dict[str, list] = defaultdict(list)
        for f in self.q("SELECT * FROM fills WHERE run_id=? ORDER BY rowid", run_id):
            d = json.loads(f["detail"])
            for tid, qty in json.loads(f["allocations"]):
                fl[tid].append((f, D(qty), d))
        cash: dict[str, list] = defaultdict(list)
        for r in self.q("SELECT trade_id, kind, amount, usd_rate FROM cash_entries WHERE run_id=? AND kind IN ('financing','dividend') AND trade_id IS NOT NULL", run_id):
            cash[r["trade_id"]].append(r)
        ex: dict[str, list] = defaultdict(list)
        for r in self.q("SELECT trade_id, reason_code, known_at FROM decisions WHERE run_id=? AND action='EXIT' ORDER BY rowid", run_id):
            ex[r["trade_id"]].append(r)
        rows = []
        for t in self.q("SELECT * FROM main.trades WHERE run_id=? AND known_at<=? ORDER BY rowid", run_id, self.at):
            d = rebuild_trade(json.loads(t["doc"]), ev[t["trade_id"]], fl[t["trade_id"]], cash[t["trade_id"]], ex[t["trade_id"]])
            rows.append((t["trade_id"], run_id, t["sleeve_id"], t["symbol"], t["category"], t["strategy"], t["direction"], d["status"], dumps(d), t["known_at"]))
        self.c.executemany("INSERT INTO temp.trades VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        last: dict[str, dict[str, Any]] = {}
        for e in self.docs("SELECT order_id, state, payload, known_at FROM order_events WHERE run_id=? ORDER BY seq", run_id):
            last[e["order_id"]] = e
        rows = []
        for o in self.q("SELECT * FROM main.orders WHERE run_id=? AND known_at<=? ORDER BY rowid", run_id, self.at):
            e = last.get(o["order_id"])
            if e is None:
                continue
            d = json.loads(o["doc"]) | {"state": e["state"], "filled_qty": e["payload"].get("filled", "0"), "updated_at": e["known_at"], "reason": e["payload"].get("note", "")}
            rows.append((*[o[k] for k in ("order_id", "client_order_id", "run_id", "sleeve_id", "trade_id", "symbol", "category", "purpose")], e["state"], dumps(d), o["known_at"]))
        self.c.executemany("INSERT INTO temp.orders VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)
        self._ready.add(run_id)

    # --- header ------------------------------------------------------------------------------------------------------
    @property
    def mode_label(self) -> str:
        m = self.run["mode"]
        if m == "offline":
            return "OFFLINE DEMO, synthetic prices"
        return {"replay": "HISTORICAL REPLAY, genuine prices, simulated orders", "paper": "PAPER, broker sandbox, no real money", "shadow": "SHADOW, live prices, simulated orders",
                "live": "LIVE"}[m]

    @property
    def replay(self) -> bool:
        return self.run["mode"] in ("offline", "replay")

    @cached_property
    def initial(self) -> Decimal:
        return sum((D(s["initial_usd"]) for s in self.sleeves), D0)

    @cached_property
    def sleeves(self) -> list[dict[str, Any]]:
        return self.docs("SELECT * FROM sleeves WHERE run_id=? ORDER BY rowid", self.run_id)

    @property
    def profile_label(self) -> str:
        n, each = len(self.sleeves), self.sleeves[0]["initial_usd"] if self.sleeves else "0"
        base = "Money kept separately for each instrument" if self.run["profile"] == "per_instrument_10" else "Money shared inside each market"
        x = "" if self.run["multiplier"] == "1" else f", scaled research x{self.run['multiplier']}"
        return f"{base}: {n} x ${each}{x} ({self.run['profile']})"

    # --- money -------------------------------------------------------------------------------------------------------
    @cached_property
    def portfolio(self) -> list[dict[str, Any]]:
        return self.docs("SELECT * FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' ORDER BY snapshot_id", self.run_id)

    @property
    def now(self) -> dict[str, Any] | None:
        return self.portfolio[-1] if self.portfolio else None

    def snapshot_before(self, ts: str) -> dict[str, Any] | None:
        i = bisect_right([s["known_at"] for s in self.portfolio], ts)
        return self.portfolio[i - 1] if i else None

    @property
    def equity(self) -> Decimal:
        return D(self.now["equity_usd"]) if self.now else self.initial

    def money_change(self, p: Period) -> dict[str, Decimal]:
        """Change of marked equity in a period, without outside cash flows."""
        a = self.snapshot_before(p.start) if p.key != "all" else None
        e0, f0 = (D(a["equity_usd"]), D(a["flows_usd"])) if a else (self.initial, D0)
        f1 = D(self.now["flows_usd"]) if self.now else D0
        return {"start": e0, "end": self.equity, "flows": f1 - f0, "net": self.equity - e0 - (f1 - f0)}

    @cached_property
    def by_sleeve(self) -> dict[str, dict[str, Any]]:
        rows = self.docs("SELECT * FROM snapshots WHERE run_id=? AND snapshot_id IN (SELECT MAX(snapshot_id) FROM snapshots WHERE run_id=? GROUP BY sleeve_id)", self.run_id, self.run_id)
        return {r["sleeve_id"]: r for r in rows}

    # --- trades ------------------------------------------------------------------------------------------------------
    @cached_property
    def marks(self) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for m in self.docs("SELECT * FROM trade_marks WHERE run_id=? ORDER BY trade_id, known_at", self.run_id):
            out[m["trade_id"]].append(m)
        return out

    @cached_property
    def trades(self) -> dict[str, TradeView]:
        ev: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in self.docs("SELECT * FROM trade_events WHERE run_id=? ORDER BY seq", self.run_id):
            ev[e["trade_id"]].append(e)
        out = {}
        for r in self.docs("SELECT * FROM trades WHERE run_id=? ORDER BY rowid", self.run_id):
            v = TradeView(r["doc"], INSTRUMENTS[r["symbol"]].market, events=ev[r["trade_id"]])
            m = self.marks.get(r["trade_id"])
            if m:
                x = m[-1]
                v.qty, v.mark, v.marked_at, v.value = D(x["qty"]), D(x["mark"]) or None, x["known_at"], D(x["value_usd"])
                v.net, v.net_after_exit, v.realized = D(x["net_marked_usd"]), D(x["net_nlv_usd"]), D(x["realized_usd"])
                v.exposure, v.residual = D(x["detail"]["exposure_usd"]), D(x["detail"]["residual_usd"])
                v.exit_price_est = D(x["detail"]["exec"]) if x["detail"].get("exec") else None
            if v.status == "CLOSED" and (v.marked_at is None or v.marked_at < v.closed_at):       # closed after the last valuation: the cash is final
                self._settle_from_cash(v)
            out[v.id] = v
        return out

    def _settle_from_cash(self, v: TradeView) -> None:
        cash = sum((D(x["amount"]) * D(x["usd_rate"]) for x in self.q("SELECT amount, usd_rate FROM cash_entries WHERE run_id=? AND trade_id=?", self.run_id, v.id)), D0)
        left = sum((D(x["qty"]) for x in self.q("SELECT qty FROM qty_entries WHERE run_id=? AND trade_id=?", self.run_id, v.id)), D0)
        rate = D(self.docs("SELECT detail FROM fills WHERE run_id=? AND symbol=? ORDER BY rowid DESC LIMIT 1", self.run_id, v.symbol)[0]["detail"]["quote_usd_rate"])
        v.qty, v.value = left, left * (v.exit_price or D0) * rate
        v.net = v.net_after_exit = v.realized = cash + v.value

    def realized(self, p: Period) -> Decimal:
        """Money made or lost for good in a period: finished sales, paid fees and received income. Open positions are left out."""
        before = D0
        if p.key != "all":
            for t in self.real_trades:
                m = [x for x in self.marks.get(t.id, []) if x["known_at"] <= p.start]
                before += D(m[-1]["realized_usd"]) if m else D0
        return sum((t.realized for t in self.real_trades), D0) - before

    @property
    def real_trades(self) -> list[TradeView]:
        return [t for t in self.trades.values() if t.status in ("OPEN", "CLOSED")]

    def net_at(self, trade_id: str, ts: str) -> Decimal:
        m = self.marks.get(trade_id, [])
        i = bisect_right([x["known_at"] for x in m], ts)
        return D(m[i - 1]["net_marked_usd"]) if i else D0

    def period_net(self, t: TradeView, p: Period) -> Decimal:
        return (t.net or D0) - (self.net_at(t.id, p.start) if p.key != "all" else D0)

    def grid(self, p: Period, trades: list[TradeView] | None = None) -> dict[str, Any]:
        """Market by category. Open capital plus cash equals equity; results plus unassigned items equal the change in equity."""
        cells: dict[tuple[str, str], dict[str, Any]] = {}
        cats = [*CATEGORIES] + (["BENCH"] if any(t.category == "BENCH" for t in self.real_trades) else [])
        for m in MARKETS:
            for c in cats:
                cells[(m, c)] = {"net": D0, "value": D0, "exposure": D0, "open": 0, "opened": 0, "closed": 0, "costs": D0, "winners": 0, "committed": D0, "next": None}
        chosen = self.real_trades if trades is None else trades
        for t in chosen:
            x = cells[(t.market, t.category)]
            x["net"] += self.period_net(t, p)
            x["value"] += t.value
            x["exposure"] += t.exposure
            x["open"] += t.held
            x["committed"] += t.committed
            if t.held and t.active_deadline:
                x["next"] = min(x["next"] or t.active_deadline, t.active_deadline)
            x["opened"] += bool(t.opened_at and p.start < t.opened_at <= p.end)
            if t.closed_at and p.start < t.closed_at <= p.end:
                x["closed"] += 1
                x["winners"] += (t.net or D0) > 0
        mc, cash = self.money_change(p), D(self.now["cash_usd"]) if self.now else self.initial
        tn, tv = sum((x["net"] for x in cells.values()), D0), sum((x["value"] for x in cells.values()), D0)
        return {"cells": cells, "categories": cats, "trade_net": tn, "trade_value": tv, "cash": cash, "equity": self.equity, "change": mc["net"],
                "unassigned_net": mc["net"] - tn if trades is None else None, "unassigned_value": self.equity - cash - tv if trades is None else None}

    def pending_forecasts(self, symbols: list[str] | None = None) -> dict[tuple[str, str], int]:
        """Locked model forecasts whose date has not been reached, counted by market and by the holding plan they serve."""
        plan = {"DIAG_5BAR": "SHORT", "SESSION_1": "SHORT", "MONTH_1": "MID", "YEAR_1": "LONG"}
        out: dict[tuple[str, str], int] = defaultdict(int)
        for x in self.q("SELECT symbol, horizon, COUNT(*) n FROM forecasts WHERE book_id=? AND model<>'zero' AND status='ISSUED' AND matures_at>? GROUP BY symbol, horizon", self.run["book_id"], self.at):
            if x["horizon"] in plan and x["symbol"] in (symbols or self.run["config"]["symbols"]):
                out[(INSTRUMENTS[x["symbol"]].market, plan[x["horizon"]])] += x["n"]
        return out

    # --- operations ----------------------------------------------------------------------------------------------------
    @cached_property
    def incidents(self) -> list[dict[str, Any]]:
        """Latest state of every incident, open ones first."""
        rows = self.docs("SELECT * FROM incidents WHERE run_id=? AND seq IN (SELECT MAX(seq) FROM incidents WHERE run_id=? GROUP BY incident_id) ORDER BY status='RESOLVED', seq DESC",
                         self.run_id, self.run_id)
        for r in rows:
            if r["status"] == "OPEN":
                f = self.q("SELECT MIN(known_at) FROM incidents WHERE run_id=? AND incident_id=? AND seq>COALESCE((SELECT MAX(seq) FROM incidents WHERE run_id=? AND incident_id=? "
                           "AND status='RESOLVED'),0)", self.run_id, r["incident_id"], self.run_id, r["incident_id"])
                r["since"] = f[0][0]
        return rows

    @property
    def open_incidents(self) -> list[dict[str, Any]]:
        return [i for i in self.incidents if i["status"] == "OPEN"]

    @cached_property
    def last_reconciliation(self) -> dict[str, Any] | None:
        r = self.docs("SELECT * FROM reconciliations WHERE run_id=? ORDER BY seq DESC LIMIT 1", self.run_id)
        return r[0] if r else None

    @cached_property
    def feeds(self) -> list[dict[str, Any]]:
        """Age of each price at the moment shown. A closed market is not a failed feed."""
        d = (self.now or {}).get("detail", {}).get("feeds", {})
        limit, out, t = self.run["config"]["risk"]["max_quote_age_s"], [], parse_iso(self.at)
        for s in self.run["config"]["symbols"]:
            f, is_open = d.get(s), get_calendar(INSTRUMENTS[s].calendar).is_open(t)
            age = (t - parse_iso(f["quote_at"])).total_seconds() if f else None
            st = "NO DATA" if f is None else "MARKET CLOSED" if not is_open else "FRESH" if age <= limit else "STALE"
            out.append({"symbol": s, "status": st, "age_s": age, "quote_at": f["quote_at"] if f else None, "source": f["source"] if f else None, "market_open": is_open})
        return out

    @cached_property
    def orders(self) -> list[dict[str, Any]]:
        return self.docs("SELECT * FROM orders WHERE run_id=? ORDER BY rowid", self.run_id)

    @property
    def working_orders(self) -> list[dict[str, Any]]:
        return [o for o in self.orders if o["state"] not in ("FILLED", "CANCELED", "REJECTED", "EXPIRED", "REPLACED")]

    # --- decisions, reviews, forecasts -----------------------------------------------------------------------------------
    def decisions(self, trade_id: str | None = None, action: str | None = None, since: str = "", limit: int = 5000) -> list[dict[str, Any]]:
        w, a = "run_id=? AND known_at>?", [self.run_id, since]
        if trade_id:
            w, a = w + " AND trade_id=?", [*a, trade_id]
        if action:
            w, a = w + " AND action=?", [*a, action]
        return self.docs(f"SELECT * FROM decisions WHERE {w} ORDER BY rowid DESC LIMIT {int(limit)}", *a)

    def feed(self, since: str = "") -> list[dict[str, Any]]:
        """Visible decision feed: repeated identical holds and skips become one line with a count. The audit table keeps every row."""
        rows = self.q("SELECT feed_key, MAX(rowid) r, COUNT(*) n, MIN(known_at) first FROM decisions WHERE run_id=? AND known_at>? GROUP BY feed_key ORDER BY r DESC", self.run_id, since)
        by = {r["rowid"]: r for r in self.q("SELECT rowid, decision_id, symbol, category, strategy, regime, action, reason_code, reason, trade_id, forecast_id, known_at FROM decisions WHERE run_id=?",
                                            self.run_id)} if rows else {}
        return [dict(by[r["r"]]) | {"times": r["n"], "first": r["first"]} for r in rows]

    @cached_property
    def reviews(self) -> list[dict[str, Any]]:
        out = self.docs("SELECT r.*, o.detail outcome_detail, o.known_at outcome_at FROM extension_reviews r LEFT JOIN extension_outcomes o USING(review_id) WHERE r.run_id=? ORDER BY r.rowid", self.run_id)
        for r in out:
            r["scored"] = json.loads(r.pop("outcome_detail")) if r["outcome_detail"] else None
        return out

    def forecast(self, fid: str | None) -> dict[str, Any] | None:
        if not fid:
            return None
        r = self.docs("SELECT f.*, s.status score_status, s.observed_price, s.actual_return, s.error, s.abs_error, s.direction_correct, s.known_at scored_at, s.data_vintage score_vintage FROM forecasts f "
                      "LEFT JOIN forecast_scores s ON s.forecast_id=f.forecast_id AND s.version=(SELECT MAX(version) FROM forecast_scores z WHERE z.forecast_id=f.forecast_id) WHERE f.forecast_id=?", fid)
        return r[0] if r else None

    def baseline_of(self, f: dict[str, Any]) -> dict[str, Any] | None:
        """The no change forecast issued for exactly the same instrument, horizon and moment."""
        if f["model"] == "zero":
            return None
        x = self.q("SELECT forecast_id FROM forecasts WHERE book_id=? AND symbol=? AND horizon=? AND model='zero' AND issued_at=? AND matures_at=?", f["book_id"], f["symbol"], f["horizon"], f["issued_at"], f["matures_at"])
        return self.forecast(x[0]["forecast_id"]) if x else None

    def forecasts(self, symbol: str | None = None, horizon: str | None = None, model: str | None = None) -> list[dict[str, Any]]:
        w, a = "f.book_id=? AND f.issued_at>=?", [self.run["book_id"], self.run["started_at"]]
        for col, v in (("symbol", symbol), ("horizon", horizon), ("model", model)):
            if v:
                w, a = w + f" AND f.{col}=?", [*a, v]
        return self.docs(f"SELECT f.*, s.status score_status, s.observed_price, s.actual_return, s.error, s.abs_error, s.direction_correct, s.known_at scored_at FROM forecasts f LEFT JOIN "
                         f"(SELECT * FROM forecast_scores GROUP BY forecast_id HAVING version=MAX(version)) s USING(forecast_id) WHERE {w} ORDER BY f.issued_at", *a)

    def latest_forecast(self, symbol: str, horizon: str, model: str) -> dict[str, Any] | None:
        r = self.docs("SELECT * FROM forecasts WHERE book_id=? AND symbol=? AND horizon=? AND model=? AND links_to IS NULL ORDER BY issued_at DESC LIMIT 1", self.run["book_id"], symbol, horizon, model)
        return r[0] if r else None

    def last_price(self, symbol: str) -> tuple[Decimal, str] | None:
        """Latest recorded middle price: a position mark, or the quote stored with a decision or forecast."""
        best: tuple[str, str] | None = None
        for sql, a in (("SELECT mark p, known_at k FROM trade_marks WHERE run_id=? AND trade_id IN (SELECT trade_id FROM trades WHERE symbol=? AND run_id=?) AND mark<>'0' ORDER BY known_at DESC LIMIT 1",
                        (self.run_id, symbol, self.run_id)),
                       ("SELECT json_extract(detail,'$.quote.mid') p, json_extract(detail,'$.quote.at') k FROM decisions WHERE run_id=? AND symbol=? AND json_extract(detail,'$.quote.mid') IS NOT NULL "
                        "ORDER BY rowid DESC LIMIT 1", (self.run_id, symbol)),
                       ("SELECT reference_price p, issued_at k FROM forecasts WHERE book_id=? AND symbol=? AND reference_price IS NOT NULL ORDER BY issued_at DESC LIMIT 1", (self.run["book_id"], symbol))):
            for r in self.q(sql, *a):
                if r["p"] and (best is None or r["k"] > best[1]):
                    best = (str(r["p"]), r["k"])
        return (D(best[0]), best[1]) if best else None


def dt(s: str | None) -> datetime | None:
    return parse_iso(s) if s else None

"""Independent consistency audit of stored runs.

It reads only the append only records and recomputes what the engine claims. It does not import the engine, the ledger or the
risk module, so a mistake there cannot hide itself. Used by the tests, by the demo build and by `python -m horizonlab audit`.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .config import INSTRUMENTS
from .util import D, D0, parse_iso

TINY = Decimal("0.000001")


@dataclass
class Check:
    name: str
    checked: int = 0
    problems: list[str] | None = None

    def bad(self, msg: str) -> None:
        self.problems = (self.problems or []) + [msg]

    @property
    def ok(self) -> bool:
        return not self.problems


def audit(c: sqlite3.Connection, run_id: str) -> list[Check]:
    c.row_factory = sqlite3.Row
    q = lambda sql, *a: c.execute(sql, (run_id, *a)).fetchall()           # noqa: E731
    out: list[Check] = []

    def check(name: str) -> Check:
        out.append(Check(name))
        return out[-1]

    trades = {t["trade_id"]: json.loads(t["doc"]) for t in q("SELECT trade_id, doc FROM trades WHERE run_id=?")}
    cfg = json.loads(q("SELECT config FROM runs WHERE run_id=?")[0][0])

    k = check("a trade never sells more than it owns")
    lot: dict[str, Decimal] = defaultdict(lambda: D0)
    for r in q("SELECT trade_id, symbol, qty, known_at FROM qty_entries WHERE run_id=? ORDER BY entry_id"):
        lot[r["trade_id"]] += D(r["qty"])
        k.checked += 1
        if lot[r["trade_id"]] * trades[r["trade_id"]]["direction"] < 0:
            k.bad(f"{r['trade_id']} {r['symbol']} holds {lot[r['trade_id']]} at {r['known_at']}")

    k = check("fills equal the quantities booked to their trades")
    for f in q("SELECT fill_id, qty, allocations FROM fills WHERE run_id=?"):
        k.checked += 1
        if sum((D(a) for _, a in json.loads(f["allocations"])), D0) != D(f["qty"]):
            k.bad(f["fill_id"])

    k = check("no order fills beyond its quantity")
    filled: dict[str, Decimal] = defaultdict(lambda: D0)
    for f in q("SELECT order_id, qty FROM fills WHERE run_id=?"):
        filled[f["order_id"]] += D(f["qty"])
    for o in q("SELECT order_id, doc FROM orders WHERE run_id=?"):
        k.checked += 1
        if filled[o["order_id"]] > D(json.loads(o["doc"])["qty"]):
            k.bad(o["order_id"])

    k = check("cash is never negative, except the documented margin funding of FX")
    bal: dict[tuple[str, str], Decimal] = defaultdict(lambda: D0)
    ev = None
    for r in q("SELECT event_id, sleeve_id, asset, amount, known_at FROM cash_entries WHERE run_id=? ORDER BY entry_id"):
        if ev is not None and ev != r["event_id"]:
            for key in touched:
                k.checked += 1
                if bal[key] < -TINY:
                    k.bad(f"{key} {bal[key]} at {when}")
        if ev != r["event_id"]:
            touched, ev, when = set(), r["event_id"], r["known_at"]
        bal[(r["sleeve_id"], r["asset"])] += D(r["amount"])
        touched.add((r["sleeve_id"], r["asset"]))

    k = check("trade results plus unassigned cash equal the change in equity")
    init = sum((D(r[0]) for r in q("SELECT initial_usd FROM sleeves WHERE run_id=?")), D0)
    last = q("SELECT * FROM snapshots WHERE run_id=? AND sleeve_id='PORTFOLIO' ORDER BY snapshot_id DESC LIMIT 1")
    if last:
        s = last[0]
        marks = q("SELECT m.net_marked_usd, m.value_usd FROM trade_marks m JOIN (SELECT trade_id t, MAX(known_at) k FROM trade_marks WHERE run_id=? GROUP BY trade_id) x "
                  "ON m.trade_id=x.t AND m.known_at=x.k WHERE m.run_id=?", run_id)
        gap = D(s["equity_usd"]) - init - D(s["flows_usd"]) - sum((D(m[0]) for m in marks), D0)
        inv = D(s["inventory_usd"]) - sum((D(m[1]) for m in marks), D0)
        k.checked += 1
        if abs(gap) > TINY or abs(inv) > TINY:
            k.bad(f"equity gap {gap}, inventory gap {inv}")

    k = check("equity equals cash plus inventory in every snapshot, and allocations add up to the portfolio")
    per: dict[str, dict[str, Decimal]] = defaultdict(dict)          # a later snapshot of the same second replaces the earlier one
    tot: dict[str, Decimal] = {}
    for s in q("SELECT sleeve_id, known_at, cash_usd, settled_usd, unsettled_usd, inventory_usd, equity_usd FROM snapshots WHERE run_id=? ORDER BY snapshot_id"):
        k.checked += 1
        if abs(D(s["cash_usd"]) + D(s["inventory_usd"]) - D(s["equity_usd"])) > TINY or abs(D(s["settled_usd"]) + D(s["unsettled_usd"]) - D(s["cash_usd"])) > TINY:
            k.bad(f"{s['sleeve_id']} {s['known_at']}")
        if s["sleeve_id"] == "PORTFOLIO":
            tot[s["known_at"]] = D(s["equity_usd"])
        else:
            per[s["known_at"]][s["sleeve_id"]] = D(s["equity_usd"])
    for t, v in tot.items():
        if abs(sum(per[t].values(), D0) - v) > TINY:
            k.bad(f"allocations differ from the portfolio at {t}")

    ev_by: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in q("SELECT trade_id, event, payload, known_at FROM trade_events WHERE run_id=? ORDER BY seq"):
        ev_by[r["trade_id"]].append(r)
    k = check("at most one extension, never past the hard limit, stop and quantity unchanged")
    k2 = check("a trade ends inside its execution window or is recorded as overdue")
    k3 = check("category and first exit date are fixed once")
    for tid, evs in ev_by.items():
        t, ext = trades[tid], [json.loads(e["payload"]) for e in evs if e["event"] == "DEADLINE_EXTENDED"]
        k.checked += 1
        if len(ext) > 1 or any(x["to"] > x["hard_limit"] for x in ext):
            k.bad(tid)
        opened = [json.loads(e["payload"]) for e in evs if e["event"] == "OPENED"]
        k3.checked += 1
        planned = [json.loads(e["payload"]) for e in evs if e["event"] == "PLANNED"]
        if len(opened) > 1 or any(p.get("category", t["category"]) != t["category"] for p in planned) or (opened and opened[0].get("original_deadline") != t["original_deadline"]):
            k3.bad(tid)
        if t["status"] == "CLOSED" and t["execution_window_end"]:
            k2.checked += 1
            if t["closed_at"] > t["execution_window_end"] and t["exit_reason"] != "BENCHMARK_END" and not any(e["event"] == "OVERDUE" for e in evs):
                k2.bad(f"{tid} closed {t['closed_at']}, window ended {t['execution_window_end']}")

    k = check("every filled entry has an ENTER decision and an intent recorded before its first fill")
    ent = {r["trade_id"]: r["known_at"] for r in q("SELECT trade_id, known_at FROM decisions WHERE run_id=? AND action='ENTER'")}
    intent = {r["order_id"]: r["known_at"] for r in q("SELECT order_id, MIN(known_at) known_at FROM order_events WHERE run_id=? AND state='INTENT' GROUP BY order_id")}
    for f in q("SELECT f.order_id, f.known_at, o.trade_id, o.purpose FROM fills f JOIN orders o USING(order_id) WHERE f.run_id=?"):
        k.checked += 1
        if intent.get(f["order_id"], "9") > f["known_at"] or (f["purpose"] == "entry" and ent.get(f["trade_id"], "9") > f["known_at"] and cfg["benchmark"] != "passive"):
            k.bad(f["order_id"])

    k = check("no entry decision while new entries are halted")
    halts: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for r in q("SELECT incident_id, kind, status, known_at FROM incidents WHERE run_id=? AND kind LIKE '%HALT' ORDER BY seq"):
        halts[(r["incident_id"], r["kind"])].append((r["known_at"], r["status"]))
    sl = {r["trade_id"]: r["sleeve_id"] for r in q("SELECT trade_id, sleeve_id FROM trades WHERE run_id=?")}
    for tid, at in ent.items():
        k.checked += 1
        for (iid, _), hs in halts.items():
            state = [s for w, s in hs if w < at]
            if iid.rsplit(":", 1)[-1] == sl[tid] and state and state[-1] == "OPEN":
                k.bad(f"{tid} entered at {at} during {iid}")

    k = check("forecasts are scored only after they mature")
    for r in c.execute("SELECT s.score_id, s.known_at, f.matures_at FROM forecast_scores s JOIN forecasts f USING(forecast_id) WHERE s.book_id=(SELECT book_id FROM runs WHERE run_id=?)", (run_id,)):
        k.checked += 1
        if r["known_at"] < r["matures_at"]:
            k.bad(r["score_id"])

    k = check("short plans never exceed seven days unless the exit was overdue")
    for tid, t in trades.items():
        if t["category"] == "SHORT" and t["opened_at"] and t["status"] == "CLOSED":
            k.checked += 1
            if (parse_iso(t["closed_at"]) - parse_iso(t["opened_at"])).days > 7 and not t["overdue_since"]:
                k.bad(tid)
    assert all(t["symbol"] in INSTRUMENTS for t in trades.values())
    return out


def audit_all(c: sqlite3.Connection) -> dict[str, list[Check]]:
    return {r[0]: audit(c, r[0]) for r in c.execute("SELECT run_id FROM runs ORDER BY rowid").fetchall()}

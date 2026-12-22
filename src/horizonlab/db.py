"""SQLite storage: schema, migrations, append only guards, mode isolation and transactions.

Every row carries known_at, the (virtual or real) time at which the record existed. Historical "as of" views
filter on it. Tables listed in APPEND_ONLY reject UPDATE and DELETE through triggers. Projection tables
(balances, lots, reservations, orders, trades, risk_state) can be rebuilt from append only records.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .util import dumps

MIGRATIONS: list[tuple[int, str]] = [(1, """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE runs(run_id TEXT PRIMARY KEY, label TEXT NOT NULL, mode TEXT NOT NULL, profile TEXT NOT NULL,
  multiplier TEXT NOT NULL, is_comparison INTEGER NOT NULL, synthetic INTEGER NOT NULL, experiment TEXT,
  config_hash TEXT NOT NULL, config TEXT NOT NULL, engine_version TEXT NOT NULL, code_fingerprint TEXT,
  data_manifest TEXT NOT NULL, assumptions TEXT NOT NULL, book_id TEXT, seed INTEGER,
  started_at TEXT NOT NULL, known_at TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE sleeves(run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL, name TEXT NOT NULL, market TEXT NOT NULL,
  symbols TEXT NOT NULL, funding_asset TEXT NOT NULL, initial_usd TEXT NOT NULL, cap_usd TEXT NOT NULL,
  PRIMARY KEY(run_id, sleeve_id));
CREATE TABLE journal(seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL, sleeve_id TEXT,
  event_type TEXT NOT NULL, trade_id TEXT, order_id TEXT, fill_id TEXT, decision_id TEXT, payload TEXT NOT NULL,
  known_at TEXT NOT NULL);
CREATE INDEX ix_journal_run ON journal(run_id, known_at);
CREATE TABLE cash_entries(entry_id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, run_id TEXT NOT NULL,
  sleeve_id TEXT NOT NULL, trade_id TEXT, category TEXT, asset TEXT NOT NULL, amount TEXT NOT NULL,
  bucket TEXT NOT NULL CHECK(bucket IN ('settled','unsettled')), settles_at TEXT, kind TEXT NOT NULL,
  usd_rate TEXT NOT NULL, rate_source TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_cash_run ON cash_entries(run_id, sleeve_id, known_at);
CREATE INDEX ix_cash_trade ON cash_entries(trade_id);
CREATE TABLE qty_entries(entry_id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, run_id TEXT NOT NULL,
  sleeve_id TEXT NOT NULL, trade_id TEXT NOT NULL, symbol TEXT NOT NULL, qty TEXT NOT NULL, cost_quote TEXT NOT NULL,
  kind TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_qty_trade ON qty_entries(trade_id);
CREATE INDEX ix_qty_run ON qty_entries(run_id, known_at);
CREATE TABLE balances(run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL, asset TEXT NOT NULL, settled TEXT NOT NULL,
  unsettled TEXT NOT NULL, PRIMARY KEY(run_id, sleeve_id, asset));
CREATE TABLE lots(trade_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL, symbol TEXT NOT NULL,
  category TEXT NOT NULL, qty TEXT NOT NULL, cost_quote TEXT NOT NULL);
CREATE INDEX ix_lots_run ON lots(run_id, sleeve_id);
CREATE TABLE reservations(order_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL, asset TEXT NOT NULL,
  cash_amount TEXT NOT NULL, exposure_usd TEXT NOT NULL, status TEXT NOT NULL);
CREATE INDEX ix_res_run ON reservations(run_id, sleeve_id, status);
CREATE TABLE decisions(decision_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, sleeve_id TEXT, symbol TEXT, category TEXT,
  strategy TEXT, strategy_version TEXT, regime TEXT, action TEXT NOT NULL, reason_code TEXT NOT NULL,
  reason TEXT NOT NULL, trade_id TEXT, forecast_id TEXT, scheduled_for TEXT, detail TEXT NOT NULL,
  feed_key TEXT, known_at TEXT NOT NULL);
CREATE INDEX ix_dec_run ON decisions(run_id, known_at);
CREATE INDEX ix_dec_trade ON decisions(trade_id);
CREATE TABLE trades(trade_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL, symbol TEXT NOT NULL,
  category TEXT NOT NULL, strategy TEXT NOT NULL, direction INTEGER NOT NULL, status TEXT NOT NULL,
  doc TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_trades_run ON trades(run_id, status);
CREATE TABLE trade_events(seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL, trade_id TEXT NOT NULL, event TEXT NOT NULL,
  payload TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_te_trade ON trade_events(trade_id);
CREATE INDEX ix_te_run ON trade_events(run_id, known_at);
CREATE TABLE orders(order_id TEXT PRIMARY KEY, client_order_id TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL,
  sleeve_id TEXT NOT NULL, trade_id TEXT NOT NULL, symbol TEXT NOT NULL, category TEXT NOT NULL, purpose TEXT NOT NULL,
  state TEXT NOT NULL, doc TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_orders_run ON orders(run_id, state);
CREATE TABLE order_events(seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL, order_id TEXT NOT NULL, state TEXT NOT NULL,
  payload TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_oe_order ON order_events(order_id);
CREATE INDEX ix_oe_run ON order_events(run_id, known_at);
CREATE TABLE fills(fill_id TEXT PRIMARY KEY, exec_key TEXT NOT NULL, run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL,
  order_id TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, qty TEXT NOT NULL, price TEXT NOT NULL,
  fee TEXT NOT NULL, fee_asset TEXT NOT NULL, allocations TEXT NOT NULL, detail TEXT NOT NULL, known_at TEXT NOT NULL,
  UNIQUE(run_id, exec_key));
CREATE INDEX ix_fills_run ON fills(run_id, known_at);
CREATE TABLE forecast_books(book_id TEXT PRIMARY KEY, kind TEXT NOT NULL, config TEXT NOT NULL, dataset TEXT NOT NULL,
  known_at TEXT NOT NULL);
CREATE TABLE forecasts(forecast_id TEXT PRIMARY KEY, book_id TEXT NOT NULL, symbol TEXT NOT NULL, horizon TEXT NOT NULL,
  model TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('ISSUED','ABSTAINED')), kind TEXT NOT NULL,
  issued_at TEXT NOT NULL, information_cutoff TEXT NOT NULL, data_vintage TEXT NOT NULL, reference_price TEXT,
  predicted_return TEXT, target_price TEXT, matures_at TEXT NOT NULL, links_to TEXT, detail TEXT NOT NULL,
  known_at TEXT NOT NULL);
CREATE INDEX ix_fc ON forecasts(book_id, symbol, horizon, model, issued_at);
CREATE TABLE forecast_scores(score_id TEXT PRIMARY KEY, forecast_id TEXT NOT NULL, book_id TEXT NOT NULL,
  version INTEGER NOT NULL, data_vintage TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('SCORED','MISSING')),
  observed_price TEXT, actual_return TEXT, error TEXT, abs_error TEXT, direction_correct INTEGER, detail TEXT NOT NULL,
  known_at TEXT NOT NULL, UNIQUE(forecast_id, version));
CREATE INDEX ix_scores ON forecast_scores(book_id, known_at);
CREATE TABLE extension_reviews(review_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, trade_id TEXT NOT NULL,
  symbol TEXT NOT NULL, category TEXT NOT NULL, outcome TEXT NOT NULL, reason_code TEXT NOT NULL, reason TEXT NOT NULL,
  eligible INTEGER NOT NULL, detail TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE INDEX ix_ext_run ON extension_reviews(run_id, known_at);
CREATE TABLE extension_outcomes(outcome_id TEXT PRIMARY KEY, review_id TEXT NOT NULL UNIQUE, run_id TEXT NOT NULL,
  trade_id TEXT NOT NULL, detail TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE TABLE snapshots(snapshot_id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, sleeve_id TEXT NOT NULL, known_at TEXT NOT NULL,
  cash_usd TEXT NOT NULL, settled_usd TEXT NOT NULL, unsettled_usd TEXT NOT NULL, reserved_usd TEXT NOT NULL,
  inventory_usd TEXT NOT NULL, residual_usd TEXT NOT NULL, exposure_usd TEXT NOT NULL, equity_usd TEXT NOT NULL,
  nlv_usd TEXT NOT NULL, flows_usd TEXT NOT NULL, gross_equity_usd TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX ix_snap ON snapshots(run_id, sleeve_id, known_at);
CREATE TABLE trade_marks(run_id TEXT NOT NULL, trade_id TEXT NOT NULL, category TEXT NOT NULL, known_at TEXT NOT NULL,
  qty TEXT NOT NULL, mark TEXT NOT NULL, value_usd TEXT NOT NULL, realized_usd TEXT NOT NULL, net_marked_usd TEXT NOT NULL,
  net_nlv_usd TEXT NOT NULL, detail TEXT NOT NULL, PRIMARY KEY(run_id, trade_id, known_at)) WITHOUT ROWID;
CREATE TABLE risk_state(run_id TEXT NOT NULL, scope TEXT NOT NULL, doc TEXT NOT NULL, PRIMARY KEY(run_id, scope));
CREATE TABLE incidents(seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL, incident_id TEXT NOT NULL, status TEXT NOT NULL,
  kind TEXT NOT NULL, symbol TEXT, trade_id TEXT, message TEXT NOT NULL, action TEXT NOT NULL, resume TEXT NOT NULL,
  known_at TEXT NOT NULL);
CREATE INDEX ix_inc ON incidents(run_id, incident_id);
CREATE TABLE reconciliations(seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL,
  detail TEXT NOT NULL, known_at TEXT NOT NULL);
CREATE TABLE venue_rules(run_id TEXT NOT NULL, symbol TEXT NOT NULL, venue TEXT NOT NULL, effective_from TEXT NOT NULL,
  source TEXT NOT NULL, doc TEXT NOT NULL, known_at TEXT NOT NULL, PRIMARY KEY(run_id, symbol, effective_from));
"""), (2, """
CREATE TABLE feed_status(run_id TEXT NOT NULL, symbol TEXT NOT NULL, last_quote_at TEXT, last_bar_close TEXT,
  status TEXT NOT NULL, detail TEXT NOT NULL, PRIMARY KEY(run_id, symbol));
""")]

APPEND_ONLY = ["journal", "cash_entries", "qty_entries", "decisions", "trade_events", "order_events", "fills",
               "forecasts", "forecast_scores", "extension_reviews", "extension_outcomes", "snapshots", "trade_marks",
               "incidents", "reconciliations"]


class ModeMismatch(RuntimeError):
    pass


def _migrate(conn: sqlite3.Connection, target: int | None = None) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY)")
    done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    for version, sql in MIGRATIONS:
        if version in done or (target is not None and version > target):
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in sql.split(";\n"):
                if stmt.strip():
                    conn.execute(stmt)
            if version == 1:
                for t in APPEND_ONLY:
                    for op in ("UPDATE", "DELETE"):
                        conn.execute(f"CREATE TRIGGER ro_{t}_{op.lower()} BEFORE {op} ON {t} "
                                     f"BEGIN SELECT RAISE(ABORT, '{t} is append only'); END")
            conn.execute("INSERT INTO schema_migrations VALUES(?)", (version,))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


class Store:
    """One writer connection. Use tx() for every write; nested tx() joins the outer transaction."""

    def __init__(self, path: Path | str, mode: str, *, fast: bool = False, target_version: int | None = None):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, isolation_level=None, timeout=30, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute(f"PRAGMA synchronous={'OFF' if fast else 'FULL'}")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._depth = 0
        _migrate(self.conn, target_version)
        row = self.conn.execute("SELECT value FROM meta WHERE key='mode'").fetchone()
        if row is None:
            self.conn.execute("INSERT OR IGNORE INTO meta VALUES('mode', ?)", (mode,))
        elif row[0] != mode:
            self.conn.close()
            raise ModeMismatch(f"database {self.path} holds {row[0]} records and cannot be opened as {mode}")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        if self._depth:
            self._depth += 1
            try:
                yield self.conn
            finally:
                self._depth -= 1
            return
        self.conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield self.conn
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        finally:
            self._depth = 0

    def insert(self, table: str, row: dict[str, Any]) -> int:
        cols = ",".join(row)
        cur = self.conn.execute(f"INSERT INTO {table}({cols}) VALUES({','.join('?' * len(row))})",
                                [dumps(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        return cur.lastrowid

    def all(self, sql: str, args: tuple | list = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple | list = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, args).fetchone()

    def close(self) -> None:
        self.conn.close()

    def backup(self, dest: Path | str) -> None:
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(dest)) as out:
            self.conn.backup(out)


def open_readonly(path: Path | str) -> sqlite3.Connection:
    """Read only connection for the dashboard. SQLite itself refuses every write."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn

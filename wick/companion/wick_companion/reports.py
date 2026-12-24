"""The monthly report and trade journal. It only counts what the ledgers of the accounts say, and it changes nothing in them."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .bots import BOTS, NAMES

D = Decimal
KINDS = {"live": "Real money", "demo": "Practice at your platform", "practice": "Wick's practice account"}


def title(month: str) -> str:
    return f"{datetime.fromisoformat(month + '-01'):%B %Y}"


def _month(at: str) -> str:
    """The owner's own month. The ledger writes UTC."""
    t = datetime.fromisoformat(at)
    return f"{(t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone():%Y-%m}"


def _ledgers(data: Path) -> list[tuple[str, str, Path]]:
    """Every account, also the ones that were started again."""
    out = []
    for kind in KINDS:
        for f in sorted((data / kind).glob("*/ledger.sqlite")):
            if (bot := f.parent.name.split("-until-")[0]) in BOTS:
                out.append((kind, bot, f))
    return out


def _read(f: Path) -> dict[str, Any] | None:
    try:
        with closing(sqlite3.connect(f"{f.absolute().as_uri()}?mode=ro", uri=True, timeout=5)) as db:
            return {"finished": [json.loads(r[0]) for r in db.execute("SELECT body FROM finished ORDER BY n")], "values": [(r[0], D(r[1])) for r in db.execute("SELECT at, usd FROM value ORDER BY at")],
                    "bought": [r[0] for r in db.execute("SELECT r.at FROM intents i JOIN reasons r ON r.intent=i.intent WHERE i.side='BUY' AND CAST(i.filled AS REAL)>0")],
                    "budget": D(db.execute("SELECT amount FROM entries WHERE kind='funding'").fetchone()[0])}
    except (sqlite3.Error, ValueError, TypeError):
        return None


def months(data: Path) -> list[str]:
    """Every month with a record, the newest first."""
    out = set()
    for _, _, f in _ledgers(data):
        if x := _read(f):
            out |= {_month(v[0]) for v in x["values"]} | {_month(t["at"]) for t in x["finished"]}
    return sorted(out, reverse=True)


_whole: dict[Path, tuple[str, str]] = {}


def newest_whole(data: Path, now: datetime) -> str:
    """Last month, if it has a record. Looked up once in each month."""
    this = _month(now.isoformat())
    if _whole.get(data, ("",))[0] != this:
        last = f"{datetime.fromisoformat(this + '-01') - timedelta(days=1):%Y-%m}"
        _whole[data] = (this, last if last in months(data) else "")
    return _whole[data][1]


def make(data: Path, month: str) -> dict[str, Any]:
    out = []
    for kind, bot, f in _ledgers(data):
        x = _read(f)
        if x is None:
            continue
        inside = [v for at, v in x["values"] if _month(at) == month]
        before = [v for at, v in x["values"] if _month(at) < month]
        done = [t for t in x["finished"] if _month(t["at"]) == month]
        if not inside and not done:
            continue
        nets = [D(t["net"]) for t in done]
        start = before[-1] if before else x["budget"]
        end = inside[-1] if inside else None
        out.append({"kind": kind, "kind_text": KINDS[kind], "bot": bot, "name": BOTS[bot].name, "over": "-until-" in f.parent.name,
                    "start": str(start), "end": None if end is None else str(end), "change": None if end is None else str(end - start), "low": str(min(inside)) if inside else None,
                    "bought": sum(_month(a) == month for a in x["bought"]), "finished": len(done), "gained": sum(n > 0 for n in nets), "lost": sum(n < 0 for n in nets),
                    "net": str(sum(nets, D(0))), "fees": str(sum((D(t["fees"]) for t in done), D(0))),
                    "trades": [{"at": t["at"], "symbol": t["symbol"], "bought": t["bought"], "sold": t["sold"], "net": t["net"], "fees": t["fees"], "opened": t.get("opened_because", ""), "closed": t.get("reason", "")} for t in reversed(done)]})
    return {"month": month, "title": title(month), "accounts": out}


def table(r: dict[str, Any]) -> str:
    """The journal for a spreadsheet."""
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["closed at", "account", "bot", "market", "bought at", "sold at", "fees", "result after fees", "opened because", "closed because"])
    for a in r["accounts"]:
        for t in a["trades"]:
            w.writerow([t["at"], a["kind_text"], a["name"], NAMES.get(t["symbol"], t["symbol"]), t["bought"], t["sold"], t["fees"], t["net"], t["opened"], t["closed"]])
    return f.getvalue()

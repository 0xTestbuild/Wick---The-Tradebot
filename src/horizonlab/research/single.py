"""The reference study for one more market, as a study of its own.

The BTC/USDT study is frozen. Adding a market to it would pool the choice of the forecast penalty over both markets and evaluate
BTC/USDT again. So another market gets the same rules, splits, variants and costs, its own validation choice, its own frozen
manifest and its own log of every look at the final period. The engine and research/study.py are used unchanged.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..util import digest, iso
from . import study

SOURCE = {"BTC/USDT": "binance_vision", "EUR_USD": "oanda", "SPY": "alpaca"}
FETCH = {"EUR_USD": "python -m horizonlab fetch-history --venue oanda (practice token)", "SPY": "python -m horizonlab fetch-history --venue alpaca (paper keys)"}


def slug(symbol: str) -> str:
    return symbol.replace("/", "").replace("_", "").lower()


@contextmanager
def only(root: Path, symbol: str) -> Iterator[Path]:
    """The price cache with this one market in it, so a study never picks up another market by accident."""
    src = root / SOURCE[symbol]
    with tempfile.TemporaryDirectory(prefix="horizonlab-") as d:
        view = Path(d)
        if src.exists():
            try:
                (view / src.name).symlink_to(src.resolve(), target_is_directory=True)
            except OSError:                                     # no permission for links
                shutil.copytree(src, view / src.name)
        yield view


def develop(root: Path, out: Path, symbol: str, workers: int = 4) -> dict[str, Any]:
    if not (root / SOURCE[symbol]).exists():
        raise SystemExit(f"UNVERIFIED: no genuine {symbol} history is stored. Run: {FETCH[symbol]}")
    with only(root, symbol) as view:
        return study.develop(view, out, workers)


def freeze(out: Path, manifest: Path, symbol: str) -> dict[str, Any]:
    dev = json.loads((out / "development.json").read_text())
    body = study.manifest_body(dev["data"], dev["selection"]) | {
        "study": f"horizonlab reference study, {symbol} on its own", "version": 1, "symbols_required": [symbol], "data": {"available": dev["data"]["available"], "unavailable": {}},
        "retrieval": {symbol: FETCH[symbol]},
        "revisions": [{"version": 1, "status": "current", "why": f"{symbol} history became available after the BTC/USDT study was frozen. Splits, strategies, thresholds, costs, extension policy and variants are those of the BTC/USDT study, version {study.VERSION}. "
                       f"Only the forecast penalty was chosen again, by the same rule, on {symbol} validation data of 2021 and 2022.",
                       "effect_on_data_reservation": f"No {symbol} result of 2023 to 2025 had been calculated when this manifest was frozen."}]}
    m = {"body": body, "sha256": digest(body, 64), "frozen_at": iso(datetime.now(UTC).replace(microsecond=0)), "code_fingerprint_at_freeze": study.code_fingerprint()}
    manifest.write_text(json.dumps(m, indent=1, sort_keys=True))
    return m


def evaluate(root: Path, out: Path, manifest: Path, symbol: str, replay_db: Path | None = None, workers: int = 4) -> dict[str, Any]:
    with only(root, symbol) as view:
        return study.evaluate(view, out, manifest, replay_db, workers)

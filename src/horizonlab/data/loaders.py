"""Turn cached provider bars into engine data."""
from __future__ import annotations

from pathlib import Path

from ..market import InstrumentData
from .cache import ParquetCache


def load_binance(root: Path, symbol: str) -> tuple[InstrumentData | None, dict]:
    from .binance_archive import META, SOURCE
    df = ParquetCache(root).load(SOURCE, symbol, "30m")
    if df is None:
        return None, {"reason": "not in the local cache; run: python -m horizonlab fetch-history"}
    on_grid = df["open_ts"] % 1800 == 0
    info = {"irregular_bars_excluded": int((~on_grid).sum()), "rows": len(df)}
    return InstrumentData(symbol, df[on_grid], source=META["provider"], synthetic=False, access=META["license"]), info

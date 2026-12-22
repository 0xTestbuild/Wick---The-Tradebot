"""Incremental Parquet cache with provenance, integrity checks and data vintages.

A stored bar is never rewritten. Late bars are appended with their ingestion time. A provider value that differs from a
stored one goes to a corrections file and becomes visible only when a caller asks for a later vintage.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..calendars import get_calendar
from ..config import INSTRUMENTS
from ..util import epoch, from_epoch, iso

VALUE_COLS = ["open", "high", "low", "close", "volume"]


@dataclass
class IngestReport:
    added: int
    duplicates: int
    late: int
    corrections: int


class ParquetCache:
    def __init__(self, root: Path):
        self.root = Path(root)

    def dir(self, source: str, symbol: str, freq: str) -> Path:
        return self.root / source / symbol.replace("/", "") / freq

    def manifest(self, source: str, symbol: str, freq: str) -> dict[str, Any]:
        p = self.dir(source, symbol, freq) / "manifest.json"
        return json.loads(p.read_text()) if p.exists() else {"parts": {}}

    def _write_manifest(self, source: str, symbol: str, freq: str, m: dict[str, Any]) -> None:
        p = self.dir(source, symbol, freq) / "manifest.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(m, indent=1, sort_keys=True))
        tmp.replace(p)

    def ingest(self, source: str, symbol: str, freq: str, part: str, df: pd.DataFrame, meta: dict[str, Any], now: datetime) -> IngestReport:
        """Append new bars to a part (for example one month)."""
        d = self.dir(source, symbol, freq)
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{part}.parquet"
        df = df.sort_values("close_ts", kind="stable").copy()
        inner = int(df["close_ts"].duplicated().sum())
        df = df.drop_duplicates("close_ts", keep="first")
        df["ingested_at"] = epoch(now)
        corrections = late = dup = 0
        if f.exists():
            old = pd.read_parquet(f)
            both = df.merge(old, on="close_ts", suffixes=("", "_old"))
            diff = np.zeros(len(both), dtype=bool)
            for c in VALUE_COLS:
                diff |= ~np.isclose(both[c], both[f"{c}_old"], rtol=1e-12, atol=0)
            dup, corrections = int((~diff).sum()), int(diff.sum())
            if corrections:
                cf = d / f"{part}.corrections.parquet"
                rows = both.loc[diff, df.columns]
                pd.concat([pd.read_parquet(cf), rows] if cf.exists() else [rows]).to_parquet(cf, index=False)
            new = df[~df["close_ts"].isin(old["close_ts"])]
            late = int((new["close_ts"] < old["close_ts"].max()).sum())
            out = pd.concat([old, new]).sort_values("close_ts")
        else:
            new = out = df
        out.to_parquet(f, index=False)
        m = self.manifest(source, symbol, freq)
        m |= {k: v for k, v in meta.items() if k != "part"}
        m["parts"][part] = {"rows": len(out), "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "retrieved_at": iso(now),
                            "first": iso(from_epoch(int(out["close_ts"].iloc[0]))), "last": iso(from_epoch(int(out["close_ts"].iloc[-1]))), **meta.get("part", {})}
        self._write_manifest(source, symbol, freq, m)
        return IngestReport(len(new), dup + inner, late, corrections)

    def load(self, source: str, symbol: str, freq: str, *, as_ingested_by: datetime | None = None, corrected: bool = False) -> pd.DataFrame | None:
        d = self.dir(source, symbol, freq)
        parts = sorted(p for p in d.glob("*.parquet") if ".corrections" not in p.name) if d.exists() else []
        if not parts:
            return None
        df = pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True)
        if corrected and (cf := sorted(d.glob("*.corrections.parquet"))):
            c = pd.concat([pd.read_parquet(p) for p in cf]).drop_duplicates("close_ts", keep="last")
            df = pd.concat([df[~df["close_ts"].isin(c["close_ts"])], c], ignore_index=True)
        if as_ingested_by is not None:
            df = df[df["ingested_at"] <= epoch(as_ingested_by)]
        return df.sort_values("close_ts").reset_index(drop=True)

    def has_part(self, source: str, symbol: str, freq: str, part: str) -> bool:
        return (self.dir(source, symbol, freq) / f"{part}.parquet").exists()


def coverage(symbol: str, df: pd.DataFrame, start: datetime, end: datetime) -> dict[str, Any]:
    """Expected versus present 30 minute bars on the venue calendar, with the longest gaps."""
    cal = get_calendar(INSTRUMENTS[symbol].calendar)
    exp: list[np.ndarray] = []
    for s in cal.sessions:
        if s.close <= start or s.open >= end:
            continue
        a = np.arange(epoch(s.open) + 1800, epoch(s.close) + 1, 1800)
        exp.append(a[(a > epoch(start)) & (a <= epoch(end))])
    want = np.concatenate(exp) if exp else np.array([], dtype=np.int64)
    have = df["close_ts"].to_numpy()
    miss = want[~np.isin(want, have)]
    gaps = []
    if len(miss):
        for r in np.split(miss, np.flatnonzero(np.diff(miss) > 1800) + 1):
            gaps.append({"from": iso(from_epoch(int(r[0]) - 1800)), "to": iso(from_epoch(int(r[-1]))), "bars": int(len(r))})
    gaps.sort(key=lambda g: -g["bars"])
    inside = have[(have > epoch(start)) & (have <= epoch(end))]
    return {"expected_bars": int(len(want)), "present_bars": int(np.isin(inside, want).sum()), "missing_bars": int(len(miss)),
            "coverage_pct": round(100 * (1 - len(miss) / max(1, len(want))), 4), "first_bar": iso(from_epoch(int(have.min()))) if len(have) else None,
            "gap_count": len(gaps), "longest_gaps": gaps[:5]}

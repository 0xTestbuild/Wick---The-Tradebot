"""Genuine BTC/USDT, ETH/USDT and SOL/USDT spot bars from Binance's official public archive (Binance Vision).

Terms: datasets are licensed CC BY-NC-SA 4.0 for personal and research use. The project therefore ships this retrieval
recipe and fingerprints, never the data. Requests run one at a time.
https://github.com/binance/binance-public-data (README.md and TERMS_AND_CONDITIONS.md)
"""
from __future__ import annotations

import hashlib
import io
import time
import zipfile
from datetime import UTC, date, datetime

import pandas as pd
import requests

from ..util import add_months
from .cache import IngestReport, ParquetCache

SOURCE = "binance_vision"
BASES = ("https://data.binance.vision/data/spot/monthly/klines",
         "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/spot/monthly/klines")   # the same bucket, regional endpoint
META = {"provider": "Binance Vision public archive", "license": "CC BY-NC-SA 4.0, personal and research use, see TERMS_AND_CONDITIONS.md",
        "price_basis": "raw trade prices (OHLC of executed trades), no bid or ask history", "timestamps": "UTC, bar open and close",
        "url_pattern": BASES[0] + "/{SYMBOL}/30m/{SYMBOL}-30m-{YYYY-MM}.zip"}


def parse_klines(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), header=None, usecols=range(7), names=["o_ts", "open", "high", "low", "close", "volume", "c_ts"], dtype=str)
    if not df["o_ts"].iloc[0].isdigit():         # some files carry a header row
        df = df.iloc[1:]
    ts = df["o_ts"].astype("int64")
    ts = ts.where(ts < 10**14, ts // 1000) // 1000     # microseconds from 2025-01-01, milliseconds before
    out = pd.DataFrame({"open_ts": ts, "close_ts": ts + 1800})
    for c in ("open", "high", "low", "close", "volume"):
        out[c] = df[c].astype(float).to_numpy()
    return out


def _get(session: requests.Session, path: str) -> bytes | None:
    err: Exception | None = None
    for base in BASES:
        for attempt in range(3):
            try:
                r = session.get(f"{base}/{path}", timeout=60)
            except requests.RequestException as e:
                err = e
                if isinstance(e, requests.exceptions.ProxyError):
                    break
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 404:
                return None
            if r.ok:
                return r.content
            err = RuntimeError(f"HTTP {r.status_code}")
            time.sleep(2 ** attempt)
    raise ConnectionError(f"archive unreachable for {path}: {err}")


def fetch(cache: ParquetCache, symbol: str, first: date, last: date, log=print) -> dict[str, IngestReport]:
    """Download missing months, verify the published SHA-256 and append them to the cache."""
    sym, out, m = symbol.replace("/", ""), {}, date(first.year, first.month, 1)
    with requests.Session() as s:
        while m <= last:
            part = f"{m:%Y-%m}"
            if not cache.has_part(SOURCE, symbol, "30m", part):
                name = f"{sym}/30m/{sym}-30m-{part}.zip"
                raw = _get(s, name)
                if raw is None:
                    log(f"{symbol} {part}: not in the archive")
                else:
                    want = (_get(s, name + ".CHECKSUM") or b"").decode().split()
                    got = hashlib.sha256(raw).hexdigest()
                    if not want or want[0] != got:
                        raise ValueError(f"checksum mismatch for {name}")
                    with zipfile.ZipFile(io.BytesIO(raw)) as z:
                        df = parse_klines(z.read(z.namelist()[0]))
                    out[part] = cache.ingest(SOURCE, symbol, "30m", part, df, META | {"part": {"archive_sha256": got, "checksum_verified": True}}, datetime.now(UTC))
                    log(f"{symbol} {part}: {len(df)} bars")
                    time.sleep(0.05)
            m = add_months(m, 1)
    return out

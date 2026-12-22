"""Loads the hourly candles for active_test.py into a folder outside the repository. 2023 and 2024 are left out, 2025 only fills the averages.

OANDA: needs OANDA_PRACTICE_TOKEN of a practice account. Its prices may not be passed on. Binance: public archive, for personal and research use.
"""
import io
import json
import os
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import numpy as np
from active_test import COIN, FX, HOURS, INDEX

UTC = timezone.utc
SPANS = ((datetime(2005, 1, 2, tzinfo=UTC), datetime(2023, 1, 1, tzinfo=UTC)), (datetime(2025, 1, 1, tzinfo=UTC), datetime(2026, 12, 22, tzinfo=UTC)))


def get(url: str, headers: dict[str, str] | None = None) -> bytes | None:
    for i in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research", **(headers or {})}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except OSError:
            pass
        time.sleep(2 + 3 * i)
    raise SystemExit(f"No answer from {url.split('?')[0]}")


def oanda(p: str) -> list[tuple[float, ...]]:
    rows, key = [], {"Authorization": f"Bearer {os.environ['OANDA_PRACTICE_TOKEN']}"}
    for t, end in SPANS:
        while t < end:
            e = min(end, t + timedelta(hours=4900))
            url = f"https://api-fxpractice.oanda.com/v3/instruments/{p}/candles?granularity=H1&price=BA&from={t:%Y-%m-%dT%H:%M:%SZ}&to={e:%Y-%m-%dT%H:%M:%SZ}"
            for c in json.loads(get(url, key))["candles"]:
                if c["complete"]:
                    b, a = c["bid"], c["ask"]
                    rows.append((datetime.fromisoformat(c["time"][:19] + "+00:00").timestamp(), *((float(b[k]) + float(a[k])) / 2 for k in "ohlc"), (float(a["o"]) - float(b["o"])) / float(b["o"])))
            t = e
    return rows


def binance(s: str) -> list[tuple[float, ...]]:
    rows = []
    for y in (*range(2017, 2023), 2025, 2026):
        for m in range(1, 13):
            if not (2017, 8) <= (y, m) <= (2026, 11):
                continue
            z = get(f"https://data.binance.vision/data/spot/monthly/klines/{s}USDT/1h/{s}USDT-1h-{y}-{m:02}.zip")
            if z is None:
                continue                            # not listed yet
            f = zipfile.ZipFile(io.BytesIO(z))
            for line in f.read(f.namelist()[0]).decode().splitlines():
                q = line.split(",")
                if q[0].isdigit():
                    rows.append((int(q[0]) / (1e6 if len(q[0]) > 13 else 1e3), *map(float, q[1:5]), 0.0))
    return rows


def store(name: str) -> str:
    f = HOURS / f"{name}.npy"
    if not f.exists():
        a = np.array(sorted(set(binance(name) if name in COIN else oanda(name))))
        assert len(np.unique(a[:, 0])) == len(a)
        np.save(f, a)
    return name


if __name__ == "__main__":
    HOURS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        for n in pool.map(store, (*FX, *INDEX, *COIN)):
            print(n, flush=True)

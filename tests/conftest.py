"""One small synthetic market with several runs, built once per test process and used read only."""
from decimal import Decimal

import pytest

from horizonlab.config import CostConfig, ExtensionConfig, Mode, RunConfig
from horizonlab.data.synthetic import generate
from horizonlab.db import Store
from horizonlab.runner import dataset_manifest, make_book, replay
from horizonlab.scenarios import SCENARIOS, run_scenario
from horizonlab.util import utc

SYMS, HIST, START, END = ("SPY", "BTC/USDT", "EUR_USD"), utc(2023, 1, 1), utc(2025, 1, 1, 12), utc(2025, 5, 15, 21, 30)


def small_configs() -> dict[str, RunConfig]:
    base = dict(mode=Mode.OFFLINE, symbols=SYMS, synthetic=True, seed=8, entry_gate=False, costs=CostConfig(partial_fill_every=3))
    return {"small": RunConfig(label="small", **base), "small-fixed": RunConfig(label="small fixed", extension=ExtensionConfig(policy="fixed"), is_comparison=True, **base),
            "small-always": RunConfig(label="small always", extension=ExtensionConfig(policy="always"), is_comparison=True, **base),
            "small-cash": RunConfig(label="small cash", benchmark="cash", is_comparison=True, **base), "small-passive": RunConfig(label="small passive", benchmark="passive", is_comparison=True, **base),
            "small-x100": RunConfig(label="small x100", multiplier=Decimal(100), **base)}


@pytest.fixture(scope="session")
def market():
    data = {s: generate(s, HIST, utc(2025, 5, 17), 8) for s in SYMS}
    return data, make_book("small-book", data, small_configs()["small"], HIST, END, kind="synthetic replay")


@pytest.fixture(scope="session")
def small(market, tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "offline.sqlite"
    data, book = market
    st = Store(path, "offline", fast=True)
    book.persist(st, START, dataset_manifest(data), since=START)
    for rid, cfg in small_configs().items():
        replay(st, cfg, rid, data, book, START, END, experiment="small")
    for n in SCENARIOS:
        run_scenario(st, n)
    st.close()
    return path

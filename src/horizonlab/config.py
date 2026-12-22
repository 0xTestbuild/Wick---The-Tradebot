"""Versioned run configuration (pydantic) and environment settings (pydantic-settings).

RunConfig describes an experiment and is hashed and stored with every run.
Settings holds paths, credentials and live switches; it is never stored with a run.
"""
from __future__ import annotations

import tomllib
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .util import digest

CONFIG_VERSION = "cfg-1.0.0"
EXTENSION_POLICY_VERSION = "ext-1.0.0"


class Category(StrEnum):
    """Original holding category. Stable identifiers; never derived from actual age."""
    SHORT = "SHORT"
    MID = "MID"
    LONG = "LONG"


CATEGORY_LABEL = {"SHORT": "Short term (daily)", "MID": "Mid term (monthly)", "LONG": "Long term (yearly)",
                  "BENCH": "Benchmark"}


class Mode(StrEnum):
    OFFLINE = "offline"   # synthetic fixtures and demos
    REPLAY = "replay"     # genuine historical observations
    PAPER = "paper"       # authenticated broker sandbox
    SHADOW = "shadow"     # live data, simulated fills
    LIVE = "live"         # never used in this project; path exists to be refused


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Instrument(Frozen):
    symbol: str
    market: Literal["equity", "crypto", "fx"]
    venue: Literal["alpaca", "binance", "oanda"]
    base: str
    quote: str
    allow_short: bool = False

    @property
    def calendar(self) -> str:
        return {"equity": "XNYS", "crypto": "CRYPTO", "fx": "FX"}[self.market]


INSTRUMENTS: dict[str, Instrument] = {i.symbol: i for i in [
    Instrument(symbol="SPY", market="equity", venue="alpaca", base="SPY", quote="USD"),
    Instrument(symbol="BTC/USDT", market="crypto", venue="binance", base="BTC", quote="USDT"),
    Instrument(symbol="ETH/USDT", market="crypto", venue="binance", base="ETH", quote="USDT"),
    Instrument(symbol="SOL/USDT", market="crypto", venue="binance", base="SOL", quote="USDT"),
    Instrument(symbol="EUR_USD", market="fx", venue="oanda", base="EUR", quote="USD", allow_short=True),
    Instrument(symbol="USD_JPY", market="fx", venue="oanda", base="USD", quote="JPY", allow_short=True),
    Instrument(symbol="GBP_USD", market="fx", venue="oanda", base="GBP", quote="USD", allow_short=True),
]}


class ProfileName(StrEnum):
    PER_INSTRUMENT = "per_instrument_10"
    THREE_MARKETS = "three_markets_30"


class HorizonConfig(Frozen):
    """One original holding category. Units: sessions, calendar days or calendar months."""
    target_unit: Literal["session", "day", "month"]
    target_n: int = Field(ge=1)
    extension_unit: Literal["session", "day", "month"]
    extension_n: int = Field(ge=0)
    schedule: Literal["session", "month", "year"]
    entry_window_bars: int = 2
    risk_fraction: Decimal
    stop_atr_mult: Decimal
    uncertainty_allowance_bps: Decimal
    forecast_horizon: str
    continuation_horizon: str
    intraday: bool = False
    scan_offset_bars: int = 2   # intraday preset only: scan this many completed bars after the session opens


DEFAULT_HORIZONS: dict[Category, HorizonConfig] = {
    Category.SHORT: HorizonConfig(
        target_unit="session", target_n=1, extension_unit="session", extension_n=1, schedule="session",
        risk_fraction=Decimal("0.02"), stop_atr_mult=Decimal("4"), uncertainty_allowance_bps=Decimal("5"),
        forecast_horizon="SESSION_1", continuation_horizon="CONT_SESSION_1"),
    Category.MID: HorizonConfig(
        target_unit="month", target_n=1, extension_unit="day", extension_n=7, schedule="month",
        risk_fraction=Decimal("0.06"), stop_atr_mult=Decimal("3"), uncertainty_allowance_bps=Decimal("25"),
        forecast_horizon="MONTH_1", continuation_horizon="CONT_DAY_7"),
    Category.LONG: HorizonConfig(
        target_unit="month", target_n=12, extension_unit="month", extension_n=1, schedule="month",
        risk_fraction=Decimal("0.15"), stop_atr_mult=Decimal("6"), uncertainty_allowance_bps=Decimal("100"),
        forecast_horizon="YEAR_1", continuation_horizon="CONT_MONTH_1"),
}

INTRADAY_SHORT = DEFAULT_HORIZONS[Category.SHORT].model_copy(update={"intraday": True})


class StrategyParams(Frozen):
    """Indicator windows per category. SHORT uses 30 minute bars, MID completed daily bars."""
    ema_fast: int = 20
    ema_slow: int = 60
    adx_n: int = 14
    adx_min: float = 20.0
    rsi_n: int = 14
    rsi_low: float = 30.0
    rsi_high: float = 70.0
    bb_n: int = 20
    bb_k: float = 2.0
    donchian_entry: int = 55
    donchian_exit: int = 20
    atr_n: int = 14
    atr_slow: int = 100
    breakout_vol_ratio: float = 1.2
    range_vol_ratio: float = 1.0
    month_sma: int = 10
    atr_long_n: int = 20


DEFAULT_STRATEGY: dict[Category, StrategyParams] = {
    Category.SHORT: StrategyParams(ema_fast=16, ema_slow=48, donchian_entry=48, donchian_exit=16),
    Category.MID: StrategyParams(),
    Category.LONG: StrategyParams(),
}


class RiskConfig(Frozen):
    daily_loss_pct: Decimal = Decimal("0.05")
    daily_halt_hours: int = 24
    drawdown_pct: Decimal = Decimal("0.15")
    drawdown_halt_enabled: bool = True
    max_spread_bps: Decimal = Decimal("50")
    max_quote_age_s: int = 2100          # 35 minutes: one 30 minute bar plus tolerance
    max_fx_rate_age_s: int = 4 * 86400
    slippage_bound_bps: Decimal = Decimal("50")   # conservative execution bound used in reservations
    fee_reserve_mult: Decimal = Decimal("1.5")


class ExtensionConfig(Frozen):
    version: str = EXTENSION_POLICY_VERSION
    policy: Literal["dynamic", "fixed", "always", "dynamic_any_pnl"] = "dynamic"
    hurdle_abs: Decimal = Decimal("0.01")
    hurdle_pct: Decimal = Decimal("0.001")
    quantile: Decimal = Decimal("0.90")
    min_errors: int = 30
    cash_return_annual: Decimal = Decimal("0")


class ForecastConfig(Frozen):
    version: str = "ridge-1.0.0"
    alphas: dict[str, float] = {"SESSION_1": 1.0, "MONTH_1": 1.0, "YEAR_1": 1.0, "DIAG_5BAR": 1.0,
                                "CONT_SESSION_1": 1.0, "CONT_DAY_7": 1.0, "CONT_MONTH_1": 1.0}
    max_train_sessions: int = 1500
    min_nonoverlap: dict[str, int] = {"SESSION_1": 250, "MONTH_1": 24, "YEAR_1": 3, "DIAG_5BAR": 250,
                                      "CONT_SESSION_1": 250, "CONT_DAY_7": 52, "CONT_MONTH_1": 24}
    direction_tolerance: Decimal = Decimal("0.0001")   # moves within 1 bp count as flat


class CostConfig(Frozen):
    """Multipliers used by the sensitivity study. 1 = the documented base assumption."""
    spread_mult: Decimal = Decimal("1")
    slippage_mult: Decimal = Decimal("1")
    fee_mult: Decimal = Decimal("1")
    financing_mult: Decimal = Decimal("1")
    delay_bars: int = 0
    usd_usdt_rate: Decimal = Decimal("1")
    usd_usdt_cost: Decimal = Decimal("0")
    usd_usdt_source: str = "assumption: 1 USDT = 1 USD, no conversion cost (documented in docs/ASSUMPTIONS.md)"
    crypto_fee_asset: str | None = None     # None: Binance default (received asset). "BNB": third asset fees.
    partial_fill_every: int = 0             # every n-th simulated entry fills in two parts


class RunConfig(Frozen):
    config_version: str = CONFIG_VERSION
    label: str
    mode: Mode = Mode.OFFLINE
    profile: ProfileName = ProfileName.PER_INSTRUMENT
    multiplier: Decimal = Decimal("1")
    base_budget_usd: Decimal = Decimal("10")
    symbols: tuple[str, ...]
    router: bool = True
    # (category, strategy) pairs evaluated when router is False
    strategies: tuple[tuple[Category, str], ...] = ()
    categories: tuple[Category, ...] = (Category.SHORT, Category.MID, Category.LONG)
    long_preset: Literal["monthly_trend", "annual_rebalance"] = "monthly_trend"
    benchmark: Literal["none", "cash", "passive"] = "none"
    entry_gate: bool = True
    switch_cooldown_scans: int = 3
    horizons: dict[Category, HorizonConfig] = DEFAULT_HORIZONS
    strategy: dict[Category, StrategyParams] = DEFAULT_STRATEGY
    risk: RiskConfig = RiskConfig()
    extension: ExtensionConfig = ExtensionConfig()
    forecast: ForecastConfig = ForecastConfig()
    costs: CostConfig = CostConfig()
    is_comparison: bool = False
    synthetic: bool = True
    seed: int = 7

    @model_validator(mode="after")
    def _check(self) -> RunConfig:
        if self.multiplier <= 0:
            raise ValueError("multiplier must be positive")
        if self.profile == ProfileName.PER_INSTRUMENT and self.base_budget_usd != 10 and self.mode != Mode.OFFLINE:
            raise ValueError("base budget is $10; use multiplier for scaled_research")
        unknown = [s for s in self.symbols if s not in INSTRUMENTS]
        if unknown:
            raise ValueError(f"unknown instruments {unknown}")
        return self

    @property
    def config_hash(self) -> str:
        return digest(self.model_dump(mode="json"))

    @property
    def profile_label(self) -> str:
        return self.profile.value if self.multiplier == 1 else f"scaled_research x{self.multiplier} ({self.profile.value})"


def load_run_config(path: Path, **overrides) -> RunConfig:
    data = tomllib.loads(Path(path).read_text())
    data.update(overrides)
    return RunConfig.model_validate(data)


ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment settings. Paper and live credentials are separate fields and never mixed."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    horizonlab_home: Path = ROOT / "var"
    display_timezone: str = "America/Santo_Domingo"

    alpaca_paper_key_id: SecretStr | None = None
    alpaca_paper_secret_key: SecretStr | None = None
    alpaca_data_feed: Literal["iex", "sip"] = "iex"
    binance_testnet_api_key: SecretStr | None = None
    binance_testnet_secret: SecretStr | None = None
    oanda_practice_token: SecretStr | None = None
    oanda_practice_account_id: str | None = None

    live_trading: bool = False
    confirm_live_trading: str = ""
    alpaca_live_key_id: SecretStr | None = None
    alpaca_live_secret_key: SecretStr | None = None
    binance_live_api_key: SecretStr | None = None
    binance_live_secret: SecretStr | None = None
    oanda_live_token: SecretStr | None = None
    oanda_live_account_id: str | None = None
    live_account_allowlist: str = ""
    live_verified_eligibility: str = ""   # comma separated venues whose eligibility the owner verified

    llm_provider: Literal["none", "openai", "anthropic"] = "none"
    llm_model: str = ""
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    llm_timeout_s: float = 20.0

    def db_path(self, mode: Mode) -> Path:
        return self.horizonlab_home / f"{mode.value}.sqlite"

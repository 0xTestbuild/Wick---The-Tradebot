"""The six bots: what each one watches, and the trading rule it follows. The rules are the daily versions of docs/STRATEGIES.md."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Bot:
    key: str
    name: str
    line: str
    symbols: tuple[str, ...]
    rule: str
    rule_text: str
    horizon: str                    # SHORT, MID or LONG
    days: int                       # planned holding time
    extra_days: int                 # one possible extension
    stop_atr: float                 # distance of the protective stop in average daily ranges
    accent: str
    above200: bool = False          # buys only above the 200 day average, otherwise stays in cash
    review: bool = False            # the planned date is a check: the trade goes on while its rule holds


BOTS = {b.key: b for b in (
    Bot("shiftforge", "Shiftforge", "Pit crew chief. Likes a trend that is already moving.", ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"), "trend",
        "Buys when the 20 day average is above the 60 day average, the price is above both, and the trend is strong enough (ADX 20 or more).", "MID", 30, 7, 3, "#e8721c"),
    Bot("nightveil", "Nightveil", "Patient night watch. Waits for a stretched price.", ("EUR/USD", "GBP/USD", "AUD/USD"), "stretched",
        "Buys when the price fell unusually far: RSI 30 or less and below its lower Bollinger Band, but still above its 200 day average. Otherwise it stays in cash, which is most of the time. Leaves when the price is back at its 20 day average.", "SHORT", 7, 2, 3, "#a070ff", True, True),
    Bot("tux", "Tux Terminal", "Cheerful scientist. Shows the working and the mistakes.", ("BTC/USD", "ETH/USD", "EUR/USD"), "forecast",
        "Buys when the price is above its 20 day average, but only while the AI forecast is up and its recent misses are smaller than assuming no change. Leaves below that average.", "SHORT", 7, 2, 3, "#f5b820"),
    Bot("raster", "Raster", "1987 floor veteran. Thinks in months.", ("SPY",), "monthly",
        "Buys the whole market when the last month closed above its 10 month average. Leaves after a month that closed below it.", "LONG", 365, 30, 6, "#50ff70"),
    Bot("keycap", "Keycap Cat", "Kind coach. Fees first, then the simplest trend.", ("BTC/USD", "EUR/USD", "GBP/USD"), "simple",
        "Buys when the price is above its 50 day average and its 200 day average, but only if a usual five day move is at least five times the costs. Leaves below the 50 day average.", "MID", 30, 7, 3, "#c8a8ff", True, True),
    Bot("drake", "Vault Drake", "Grumpy hoarder. Buys rarely and guards the pile.", ("BTC/USD", "ETH/USD", "SOL/USD"), "breakout",
        "Buys when the price closes above its highest price of the last 55 days. Leaves when it closes below the lowest price of the last 20 days.", "MID", 30, 7, 3, "#e0a030"),
)}
NAMES = {"AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "Nvidia", "AMZN": "Amazon", "GOOGL": "Alphabet", "SPY": "S&P 500 fund (SPY)", "BTC/USD": "Bitcoin", "ETH/USD": "Ether", "SOL/USD": "Solana",
         "EUR/USD": "Euro in dollars", "GBP/USD": "British pound in dollars", "AUD/USD": "Australian dollar in dollars"}
FX, CRYPTO = ("EUR/USD", "GBP/USD", "AUD/USD"), ("BTC/USD", "ETH/USD", "SOL/USD")


def kind(symbol: str) -> str:
    return "fx" if symbol in FX else "crypto" if symbol in CRYPTO else "stock"

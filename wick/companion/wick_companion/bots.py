"""The six bots: what each one watches, and the trading rules it follows. How they did on past prices is in wick/docs/ACTIVITY.md."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache


@dataclass(frozen=True)
class Bot:
    key: str
    name: str
    line: str
    symbols: tuple[str, ...]
    rule: str                       # its own rule, see active.py
    rule_text: str
    horizon: str                    # SHORT, MID or LONG
    accent: str
    week: float                     # trades a week in the 2026 test
    tested: str                     # what the test on past prices found
    size: str = "1d"                # length of the bars that the rules look at
    above200: bool = False          # its own rule buys only above the average of the last 200 bars
    second: str = ""                # a rule of a popular open source bot beside its own, see popular.py
    days: int = 30                  # planned holding time
    extra_days: int = 7             # one possible extension
    review: bool = True             # the planned date is a check: the trade goes on while its rule holds
    part: float = 0.5               # the bots watch many markets, so one trade gets this part of the risk level's largest position

    hourly_fx: bool = False         # trades currencies by finished hours, beside its own market

    def at(self, symbol: str) -> Bot:
        """The bot as it trades this market. Only Shiftforge has two ways: its own for shares, the hourly one for currencies."""
        return _hourly(self) if self.hourly_fx and kind(symbol) == "fx" else self

    @property
    def rules(self) -> tuple[str, ...]:
        return (self.rule, self.second) if self.second else (self.rule,)


@lru_cache
def _hourly(b: Bot) -> Bot:
    return replace(b, rule="rsi2", size="1h", above200=True, second="", hourly_fx=False)


COINS = {"BTC/USD": "Bitcoin", "ETH/USD": "Ether", "SOL/USD": "Solana", "LTC/USD": "Litecoin", "LINK/USD": "Chainlink", "DOGE/USD": "Dogecoin", "AVAX/USD": "Avalanche", "BCH/USD": "Bitcoin Cash", "UNI/USD": "Uniswap", "AAVE/USD": "Aave"}
PAIRS = {"EUR/USD": "Euro in dollars", "GBP/USD": "British pound in dollars", "AUD/USD": "Australian dollar in dollars", "NZD/USD": "New Zealand dollar in dollars"}
FUNDS = {"SPY": "S&P 500 fund (SPY)", "QQQ": "Nasdaq 100 fund (QQQ)", "DIA": "Dow 30 fund (DIA)", "IWM": "Russell 2000 fund (IWM)"}
SHARES = {"AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "Nvidia", "AMZN": "Amazon", "GOOGL": "Alphabet", "META": "Meta", "TSLA": "Tesla", "ORCL": "Oracle", "JPM": "JPMorgan Chase", "GS": "Goldman Sachs",
          "V": "Visa", "XOM": "Exxon Mobil", "CVX": "Chevron", "JNJ": "Johnson & Johnson", "LLY": "Eli Lilly", "UNH": "UnitedHealth", "PG": "Procter & Gamble", "KO": "Coca-Cola", "MCD": "McDonald's", "HON": "Honeywell"}
NAMES = {**SHARES, **FUNDS, **COINS, **PAIRS}
FX, CRYPTO = tuple(PAIRS), tuple(COINS)
SIMPLE = "Also uses Simple from the open source bot freqtrade: buys a strong rise (MACD positive and above its signal, 7 day RSI above 70) and sells when that RSI passes 80."

BOTS = {b.key: b for b in (
    Bot("shiftforge", "Shiftforge", "Pit crew chief. Grabs a sharp dip and hits the brakes on time.", (*SHARES, *PAIRS), "rsi2",
        "Buys a share after a short, sharp dip (2 day RSI below 10) and sells the bounce (above 65). Also uses Connors RSI2 from the open source bot jesse: the same kind of dip, only above the 200 day average, sold above the 5 day average. Currencies, at your OANDA account: the same kind of dip in finished hours (2 hour RSI below 10), only above the average of the last 200 hours.", "SHORT", "#e8721c",
        2.1, "Gained 3.9% a year from 2010 to 2022 on ten US industries and 5.6% a year in 2026. Holding them gained more. The hourly currency rule lost about 3% a year from 2006 to 2014.", second="connors", hourly_fx=True),
    Bot("nightveil", "Nightveil", "Patient night watch. Waits for a stretched price.", FX, "rsi2",
        "Buys a currency after a short, sharp dip (2 day RSI below 10) while it is above its 200 day average, and sells the bounce (above 65).", "SHORT", "#a070ff",
        0.8, "Lost 0.9% a year from 2015 to 2022 and 2.3% a year in 2026, tested on seven pairs. No currency rule we tried earned its costs. Best kept to practice money.", above200=True),
    Bot("tux", "Tux Terminal", "Cheerful scientist. Shows the working and the mistakes.", (*CRYPTO, *FUNDS), "ibs",
        "Buys when a day closes near its low while the price is above its 200 day average, and sells when a day closes near its high. " + SIMPLE, "SHORT", "#f5b820",
        3.7, "With coins and funds together it gained 3.4% a year from 2015 to 2022, with a fall of 32% on the way, and lost 4.9% a year in 2026.", above200=True, second="simple"),
    Bot("raster", "Raster", "1987 floor veteran. Buys the index when others get nervous.", tuple(FUNDS), "ibs",
        "Buys a US index fund when a day closes near its low, and sells when a day closes near its high. " + SIMPLE, "SHORT", "#50ff70",
        1.9, "Gained 3.7% a year from 2015 to 2022 and 6.4% a year in 2026, tested on the indices themselves. Holding them gained more and fell about twice as deep.", second="simple"),
    Bot("keycap", "Keycap Cat", "Kind coach. One clear rule, explained step by step.", CRYPTO, "break55",
        "Buys when a price closes above its highest price of the last 55 four hour bars, about nine days. Sells when it closes below the lowest price of the last 20 bars.", "MID", "#c8a8ff",
        1.9, "Gained 36% a year in 2021 and 2022 and lost 2.2% a year in 2026, with falls of 38% and 28%. The loss limits, which the test left out, stop it earlier.", size="4h"),
    Bot("drake", "Vault Drake", "Grumpy hoarder. Always on the move for the pile.", CRYPTO, "momentum",
        "Owns a coin while its price is higher than four days ago and above its average of the last 200 four hour bars. Sells when it is lower than four days ago.", "SHORT", "#e0a030",
        8.1, "Gained 49% a year in 2021 and 2022 and lost 27% a year in 2026, with falls of 39% and 45%. The loss limits, which the test left out, stop it earlier.", size="4h"),
)}


def kind(symbol: str) -> str:
    return "fx" if symbol in FX else "crypto" if symbol in CRYPTO else "stock"

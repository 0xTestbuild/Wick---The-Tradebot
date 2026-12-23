"""Accounts at the platforms: practice accounts, real money in the owner's own account, and a rehearsal on a simulated broker.

Real money starts with the owner's own hand: a key of the owner's account, one small trade that is bought, protected and sold again, and
the owner's limits. Each platform has its own first trade. Nothing here can happen from the practice account, and no key is ever asked for outside the app's own window.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .bots import Bot, kind
from .desk import CENT, D, EXPIRED, FILLED, REJECTED, LiveRefused, Offer, Refused, usd
from .exchange import SLIP, LiveBroker, down
from .platforms import PLATFORMS, Router, Venue, is_practice
from .practice import PracticeDesk

HOURS = 24                      # a rehearsal
DAYS = 30                       # real money. Then the owner looks at the limits again
MAX_ORDER, MAX_DAY, MAX_TOTAL = D(500), D(1000), D(2000)          # nobody can set more than this, whatever they type


@dataclass(frozen=True)
class Limits:
    order: Decimal                  # one new trade
    day: Decimal                    # all new trades of one day
    total: Decimal                  # everything held at once
    loss: Decimal                   # realized loss of one day that ends new trades

    @classmethod
    def read(cls, m: dict[str, Any]) -> "Limits":
        try:
            x = cls(*(D(str(m[k])).quantize(CENT) for k in ("order", "day", "total", "loss")))
        except (KeyError, InvalidOperation, ValueError):
            raise ValueError("Fill in all four limits as amounts in dollars") from None
        if not all(v.is_finite() and v > 0 for v in (x.order, x.day, x.total, x.loss)):
            raise ValueError("Every limit must be more than $0")
        if x.order > MAX_ORDER or x.day > MAX_DAY or x.total > MAX_TOTAL:
            raise ValueError(f"The highest possible limits are {usd(MAX_ORDER)} per trade, {usd(MAX_DAY)} per day and {usd(MAX_TOTAL)} in total")
        if not x.order <= x.day <= x.total or x.loss > x.total:
            raise ValueError("One trade can't be above the day's limit, the day's limit can't be above the total, and the loss can't be above the total")
        return x


@dataclass(frozen=True)
class Activation:
    limits: Limits
    until: datetime

    @classmethod
    def make(cls, limits: Limits, yes: bool, now: datetime, hours: int = HOURS) -> "Activation":
        if yes is not True:
            raise ValueError("Hold the button to switch it on")
        return cls(limits, now + timedelta(hours=hours))


def allow(broker: Any) -> None:
    """The lock. Pretend money passes. A platform with real money passes only after the owner made a first small trade there on this computer."""
    if isinstance(broker, Router) and broker.all:
        for _, b in broker.all:
            allow(b)
        return
    if is_practice(broker) or (isinstance(broker, LiveBroker) and not broker.exchange.practice and broker.unlocked):
        return
    raise LiveRefused("Make the first small trade with this platform first")


def named_right(desk: Any) -> bool:
    """Does the account say truly whether its money is real? A practice account never touches real money, and a live one holds nothing else."""
    b = getattr(desk, "broker", None)
    parts = [x for _, x in b.all] if isinstance(b, Router) else [b]
    if desk.mode == "LIVE":
        return bool(parts) and all(isinstance(x, LiveBroker) and not x.exchange.practice for x in parts)
    return desk.mode == "PAPER" and not any(isinstance(x, LiveBroker) and not is_practice(x) for x in parts)


class Limited(PracticeDesk):
    """An account with the owner's limits on top of the risk level."""

    def __init__(self, home, bot, feeds, activation: Activation, **kw: Any):
        super().__init__(home, bot, feeds, budget=activation.limits.total, **kw)
        allow(self.broker)
        self.activation = activation

    def spent_today(self) -> Decimal:
        day = self.today()
        rows = self.db.execute("SELECT i.qty, i.price, i.filled, i.state FROM intents i JOIN reasons r ON r.intent=i.intent WHERE i.opens=1 AND substr(r.at,1,10)=?", (day,))
        return sum((D(q if s in ("PENDING", "PARTIAL", "UNKNOWN", "FILLED") else f) * D(p) for q, p, f, s in rows), D(0))

    def lost_today(self) -> Decimal:
        return -sum((min(D(x["net"]), D(0)) for x in self.finished() if x["at"][:10] == self.today()), D(0))

    def limit(self, value: Decimal) -> str:
        lim, held = self.activation.limits, sum((self.lot(s).cost for s in self.held()), D(0))
        if self.feeds.now() >= self.activation.until:
            return "Activation has expired"
        if self.lost_today() >= lim.loss:
            return "Daily loss limit reached"
        if value > lim.order:
            return "Above your limit per trade"
        if self.spent_today() + value > lim.day:
            return "Above your limit per day"
        return "Above your total limit" if held + value > lim.total else ""

    def amount(self, symbol: str, stop: float | None = None) -> Decimal:
        """Never offer more than one trade may cost."""
        q, p = super().amount(symbol, stop), self.side_price(symbol, "BUY")
        if not q:
            return q
        step = self.step(symbol)
        q = min(q, (self.activation.limits.order * D("0.99") / p) // step * step)
        return q if q * p >= self.least(symbol) else D(0)

    def check(self, o: Offer) -> None:
        super().check(o)
        if o.opens and (w := self.limit(o.total)):
            raise Refused(w)

    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        allow(self.broker)
        super().submit(intent, o, protective=protective)


class Rehearsal(Limited):
    """The live path with every limit, on the simulated broker."""
    name = "Live rehearsal"
    note = "Simulated broker. No real order can leave."


def options(symbol_kind: str, practice: bool) -> list[str]:
    """The platforms for one kind of market."""
    return [k for k, x in PLATFORMS.items() if symbol_kind in x.kinds and x.practice is practice]


def fits(bot: Bot, chosen: list[Any] | None = None) -> Bot | None:
    """The bot with the markets that these platforms offer, or that any platform offers for real money. None when there is none."""
    ks = {k for x in (chosen if chosen is not None else [x for x in PLATFORMS.values() if not x.practice]) for k in x.kinds}
    out = tuple(s for s in bot.symbols if kind(s) in ks)
    return replace(bot, symbols=out) if out else None


def proven(root: Path | str, key: str) -> bool:
    """Did the owner's first trade with this platform go all the way through on this computer? root holds one folder for each platform."""
    f = Path(root) / key / "first-trade.json"
    return str(root) != ":memory:" and f.exists() and json.loads(f.read_text()).get("exchange") == key


class FirstTrade:
    """The owner's first real trade with a platform: the smallest purchase, a stop that rests there, and the sale. It checks the whole path with little money."""

    def __init__(self, home: Path, exchange: Any, *, wait: Callable[[float], None] = time.sleep, start: bool = True):
        self.home, self.exchange, self.wait, self.lines, self.over, self.good = home, exchange, wait, [], False, False
        self.start = start

    def say(self, text: str) -> None:
        self.lines.append(text)

    def run(self) -> None:
        b = None
        try:
            folder = self.home / f"first-{int(time.time())}"
            b = LiveBroker(folder / "exchange.sqlite", self.exchange, (self.exchange.first,), allow, True, start=self.start)
            self._go(b)
        except Exception as e:
            self.say(f"Stopped: {e}")
            held = self.got(b)[0] if b else D(0)
            if held > 0:
                self.say(f"Up to {held:f} {self.exchange.unit} from this trade may still be in your account, and an order may be open. Look at your open orders at {self.exchange.name}.")
        finally:
            if b:
                b.close()
            self.over = True

    @staticmethod
    def got(b: LiveBroker) -> tuple[Decimal, Decimal, Decimal]:
        """Coins still held, dollars gained or lost, fees."""
        coins = usd = fees = D(0)
        for r in b.reports(0):
            q, p, f = D(r["qty"]), D(r["price"]), D(r["fee"])
            sale = not r["client_id"].startswith("wickfirst-buy")
            coins, usd, fees = coins + (-q if sale else q), usd + (q * p if sale else -q * p) - f, fees + f
        return coins, usd, fees

    def _until(self, b: LiveBroker, done: Callable[[], Any], what: str) -> Any:
        for _ in range(90):
            if not self.start:
                b.step()
            if x := done():
                return x
            if b.problem.startswith(f"{self.exchange.name} did not accept"):
                raise RuntimeError(b.problem)
            self.wait(1)
        raise RuntimeError(f"{what} took too long. {b.problem}")

    def _end(self, b: LiveBroker, i: str, what: str) -> Any:
        o = self._until(b, lambda: (lambda o: o if o["step"] == b.DONE else None)(b.lookup(i)), what)
        if o["state"] != FILLED:
            raise RuntimeError(f"{what} was not filled. {b.reports(0)[-1]['reason'] if b.reports(0) else ''}")
        return o

    def _go(self, b: LiveBroker) -> None:
        c, x = self.exchange.first, self.exchange
        self._until(b, lambda: b.money and c in b.rules and b.asked_prices and c in b.rates, "Connecting")
        if not b.money.trades:
            raise RuntimeError(f"{x.name} does not let this key trade. Allow spot trading for it")
        if c not in b.quotes:
            raise RuntimeError("The market is closed now. The currency market opens on Sunday at 17:00 in New York")
        r, ask, n = b.rules[c], b.quotes[c].ask, int(time.time())
        qty = x.first_qty or (down(r.least * D("1.2") / ask, r.step) / r.step + 2) * r.step        # one step is lost to the fee, and the sale still needs the smallest value
        fee = f"Your fee is {100 * b.rates[c]:.3f}% per order." if b.rates[c] or not x.cost else x.cost + "."
        self.say(f"Connected. {fee} The smallest trade that can also be sold again is {usd(qty * ask)}.")
        if b.money.free.get(x.QUOTE, D(0)) < qty * ask * D("1.01"):
            raise RuntimeError(f"There are only {b.money.free.get(x.QUOTE, D(0)):.2f} {x.QUOTE} free in your account. Nothing was bought")
        b.submit(f"wickfirst-buy-{n}", "BUY", c, qty, ask)
        self._end(b, f"wickfirst-buy-{n}", "The purchase")
        held = self.got(b)[0]
        self.say(f"Bought {held:f} {x.unit}.")
        b.submit(f"wickfirst-stop-{n}", "SELL", c, held, ask * D("0.95"), "STOP")
        self._until(b, lambda: b.lookup(f"wickfirst-stop-{n}")["step"] in (b.OPEN, b.DONE), "The stop")
        guarded = b.lookup(f"wickfirst-stop-{n}")["step"] == b.OPEN
        self.say(f"A stop 5% lower rests at {x.name}." if guarded else "The platform refused the stop. Real money stays locked until this works.")
        b.submit(f"wickfirst-sell-{n}", "SELL", c, held, b.quotes[c].bid)
        self._end(b, f"wickfirst-sell-{n}", "The sale")
        _, net, fees = self.got(b)
        left = b.dust(c)
        self.say(f"Sold again. Result {usd(net, True)}, fees {usd(fees)}." + (f" {left:f} {x.unit}, worth about {usd(left * ask)}, is too small to sell and stays in your account." if left else ""))
        if guarded:
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / "first-trade.json").write_text(json.dumps({"exchange": x.key, "at": datetime.now().astimezone().isoformat(timespec="seconds"), "result": str(net), "fees": str(fees)}))
            self.good = True


class AtPlatform:
    """What an account at real platforms adds to the practice account: their prices, steps, fees and money, and stops that rest there.

    A market without a platform stays with the simulated broker, when there is one.
    """

    def _connect(self, home: Path | str, exchanges: list[Any], feeds: Any, *, start: bool, rest: Any = None, **kw: Any) -> None:
        mem = str(home) == ":memory:"
        parts = [LiveBroker(home if mem else home / f"{e.key}.sqlite", e, tuple(s for s in self.bot.symbols if e.serves(s)), allow, not e.practice and proven(Path(home).parent, e.key),
                            hourly=tuple(s for s in self.bot.symbols if self.bot.at(s).size == "1h"), start=start, **kw) for e in exchanges]
        self.broker = Router(home if mem else home / "router.sqlite", parts, rest)
        self.feeds = Venue(feeds, self.broker)
        self.name = " and ".join(e.name for e in exchanges)
        self.sold_at, self.stop_at = -1e9, {}

    # --- the platform's own numbers ---
    def side_price(self, symbol: str, side: str) -> Decimal | None:
        q = self.feeds.quotes.get(symbol)
        if q is None or self.broker.at(symbol) is None:
            return super().side_price(symbol, side)
        return q.ask if side == "BUY" else q.bid

    def source(self, symbol: str) -> dict[str, str]:
        return self.feeds.source(symbol) or super().source(symbol)

    def rate(self, symbol: str) -> Decimal:
        b = self.broker.at(symbol)
        return b.rates.get(symbol, D("0.01")) if b else super().rate(symbol)            # unknown counts as expensive

    def step(self, symbol: str) -> Decimal:
        b = self.broker.at(symbol)
        return (b.rules[symbol].step if symbol in b.rules else D(1)) if b else super().step(symbol)

    def least(self, symbol: str) -> Decimal:
        b = self.broker.at(symbol)
        if b is None:
            return super().least(symbol)
        return max(D(10), 3 * b.rules[symbol].least) if symbol in b.rules else D("Infinity")      # leaves room for a sale after a fall

    def assumed(self, symbol: str) -> str:
        b = self.broker.at(symbol)
        if b is None:
            return super().assumed(symbol)
        r = b.rates.get(symbol)
        return "Waiting for your fee" if r is None else f"{b.exchange.name}: {b.exchange.cost}" if b.exchange.cost and not r else f"Your fee at {b.exchange.name}: {100 * r:.3f}% per order"

    def _has(self, symbol: str) -> Decimal | None:
        """What the account at the platform holds, or None while that is not known for sure."""
        b = self.broker.at(symbol)
        if b is None or b.money is None or b.money_at <= self.sold_at + 1 or self.busy(symbol):
            return None
        return b.money.total.get(b.exchange.asset(symbol), D(0))

    def missing(self, symbol: str) -> bool:
        """The owner's account holds less than Wick bought. Somebody sold or moved it."""
        lot = self.lot(symbol)
        return bool(lot and (n := self._has(symbol)) is not None and n < lot.qty * D("0.995"))

    def block(self, symbol: str, own: bool = False) -> str:
        if w := super().block(symbol, own):
            return w
        b = self.broker.at(symbol)
        if b is None:
            return ""
        x = b.exchange
        if symbol not in b.rules or symbol not in b.rates or b.money is None:
            return b.problem or f"Waiting for {x.name}"
        if not b.money.trades:
            return f"{x.name} does not let this account trade"
        n = self._has(symbol)
        if n is not None and (n < 0 or (x.netting and n != 0)):
            return f"Your {x.name} account already trades this outside Wick. Give Wick an account of its own"
        if self.bot.at(symbol).size == "1h" and (self.feeds.now() - datetime.fromisoformat(self.ruled(symbol).day[-1] + "+00:00")).total_seconds() > 2.5 * 3600:
            return "The last finished hour is missing"
        if self.failed(symbol, "BUY", 300):
            return "The last order was not filled. Next try in a few minutes"
        return ""

    def busy(self, symbol: str) -> bool:
        """A stop at the exchange, also one that has sold a part, never holds up a sale. The sale lifts it first."""
        return self.db.execute("SELECT 1 FROM intents WHERE symbol=? AND state IN ('PENDING','PARTIAL','UNKNOWN') AND intent NOT LIKE 'wickstop-%'", (symbol,)).fetchone() is not None

    def failed(self, symbol: str, side: str, minutes_s: float) -> bool:
        r = self.db.execute("SELECT i.state, r.at FROM intents i JOIN reasons r ON r.intent=i.intent WHERE i.symbol=? AND i.side=? AND i.intent NOT LIKE 'wickstop-%' ORDER BY i.rowid DESC LIMIT 1", (symbol, side)).fetchone()
        return bool(r and r["state"] in (REJECTED, EXPIRED) and (self.feeds.now() - datetime.fromisoformat(r["at"])).total_seconds() < minutes_s)

    def resting(self, s: str) -> bool:
        return self.missing(s) or self.failed(s, "SELL", 30)

    def check(self, o: Offer) -> None:
        super().check(o)
        b = self.broker.at(o.symbol)
        if o.opens and b and o.total * (1 + SLIP) > b.money.free.get(b.exchange.QUOTE, D(0)):
            raise Refused(f"Not enough free dollars at {b.exchange.name}")

    # --- stops at the platform ---
    def _stops(self) -> None:
        for s in self.held():
            b = self.broker.at(s)
            if b is None or self.busy(s) or self.missing(s) or b.stop_of(s) or self.clock() < self.stop_at.get(s, -1e9) + 5 or s not in b.rules or self.exit_reason(s)[0]:
                continue
            n, lot = self.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0], self.lot(s)
            i, at = f"wickstop-{n}-{self.feeds.now():%m%d%H%M%S}", self.stop_price(s)
            if at <= 0:
                continue
            self.stop_at[s] = self.clock()
            self.note_reason(i, {"why": "Protective stop"})
            self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,0,'RESTING','0','',1)", (i, "SELL", s, self.bot.horizon, str(lot.qty), str(at)))
            self.broker.submit(i, "SELL", s, lot.qty, at, "STOP")
        for r in self.db.execute("SELECT intent FROM intents WHERE state='RESTING'").fetchall():
            o = self.broker.lookup(r[0])
            if o is None or (o["step"] == "DONE" and o["state"] in (REJECTED, EXPIRED) and D(o["given"]) == 0):
                self._state(r[0], EXPIRED, "The platform refused this stop. This computer watches it" if o is not None and o["state"] == REJECTED else "Lifted")

    def guarded(self, s: str) -> bool:
        b = self.broker.at(s)
        o = b.stop_of(s) if b else None
        return bool(o and o["step"] == "OPEN")

    def _exits(self) -> None:
        super()._exits()
        self._stops()

    def _closed(self, symbol: str, horizon: str, protective: bool) -> None:
        super()._closed(symbol, horizon, protective)
        self.sold_at = self.clock()

    def settle(self, symbol: str) -> None:
        """The owner sold or moved this elsewhere. Wick takes it off its records at the price it paid, because it does not know the result."""
        if not self.missing(symbol):
            raise Refused("This is still in your account")
        lot = self.lot(symbol)
        self.broker.at(symbol).lift(symbol)
        i = f"outside-{self.db.execute('SELECT COUNT(*) FROM intents').fetchone()[0]}"
        self.note_reason(i, {"why": "Sold or moved outside Wick, result unknown"})
        self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,0,'FILLED',?,'Sold or moved outside Wick',1)", (i, "SELL", symbol, lot.horizon, str(lot.qty), str(lot.cost / lot.qty), str(lot.qty)))
        self.db.execute("INSERT INTO entries(ref,intent,symbol,kind,amount,qty,price) VALUES(?,?,?,'sell',?,?,?)", (i, i, symbol, str(lot.cost), str(lot.qty), str(lot.cost / lot.qty)))

    def submit(self, intent: str, o: Offer, *, protective: bool = False) -> None:
        self.sold_at = self.clock()                                 # balances read before this order do not count
        super().submit(intent, o, protective=protective)

    def close(self) -> None:
        self.broker.close()                                         # first the second thread, then the records
        self.db.close()


class Demo(AtPlatform, PracticeDesk):
    """Practice orders that really go to the platform's practice account. Markets without such a platform stay with the simulated broker."""
    note = "Pretend money. Orders go to your practice account."

    def __init__(self, home: Path | str, bot: Bot, feeds: Any, exchanges: list[Any], *, start: bool = True, **kw: Any):
        if not all(e.practice for e in exchanges):
            raise LiveRefused("Practice never uses an account with real money")
        super().__init__(home, bot, feeds, **kw)
        self._connect(home, exchanges, feeds, start=start, rest=self.broker, **({"clock": kw["clock"]} if "clock" in kw else {}))


class Live(AtPlatform, Limited):
    """Real money at the owner's platforms. Same rules, risk levels and exits as practice, with the owner's limits on top.

    Every open trade has a stop that rests at the platform, so it also works while this computer is off.
    """
    mode = "LIVE"
    note = "Real money in your own account."

    def __init__(self, home: Path | str, bot: Bot, feeds: Any, exchanges: list[Any], activation: Activation, *, start: bool = True, **kw: Any):
        self.bot = fits(bot, exchanges)
        self._connect(home, exchanges, feeds, start=start, **({"clock": kw["clock"]} if "clock" in kw else {}))
        try:
            super().__init__(home, self.bot, self.feeds, activation, broker=self.broker, **kw)
        except LiveRefused:
            self.broker.close()
            raise
        self._activate(activation)

    # --- what is remembered between starts ---
    @staticmethod
    def remembered(home: Path) -> Activation | None:
        """The activation in the records of an earlier start, also when it has expired."""
        f = home / "activation.json"
        try:
            m = json.loads(f.read_text())
            return Activation(Limits.read(m), datetime.fromisoformat(m["until"]))
        except (OSError, ValueError, KeyError):
            return None

    @staticmethod
    def remember(home: Path, a: Activation) -> None:
        home.mkdir(parents=True, exist_ok=True)
        t = home / "activation.new"
        t.write_text(json.dumps({**{k: str(v) for k, v in asdict(a.limits).items()}, "until": a.until.isoformat()}))
        t.replace(home / "activation.json")

    def _activate(self, a: Activation) -> None:
        """Another total is money added to or taken from the bot's part of the account. It is neither a gain nor a loss."""
        self.activation = a
        more = a.limits.total - self.budget
        if more:
            self.db.execute("INSERT INTO entries(ref,symbol,kind,amount,qty,price) VALUES(?,'','funding',?,'0','0')", (f"fund-{self.db.execute('SELECT COUNT(*) FROM entries').fetchone()[0]}", str(more)))
            for k in ("peak", "day_value"):
                if self.get(k):
                    self.put(k, str(D(self.get(k)) + more))

    @property
    def budget(self) -> Decimal:
        return sum((D(r[0]) for r in self.db.execute("SELECT amount FROM entries WHERE kind='funding'")), D(0))

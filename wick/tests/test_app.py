"""Prices, rules, risk levels, the AI check, the practice account, the live rehearsal and the window. All offline, with recorded shapes of the real answers."""
from __future__ import annotations

import inspect
import io
import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import numpy as np
import pytest

from wick_companion import app as appmod
from wick_companion import feeds as F
from wick_companion import forecast, keys, live, record, rules, terms
from wick_companion.bots import BOTS, kind
from wick_companion.bridge import MODELS, Bridge
from wick_companion.desk import LiveRefused, Refused
from wick_companion.platforms import PLATFORMS
from wick_companion.practice import PracticeDesk
from wick_companion.risk import HARD, LEVELS, Level, level, size

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=timezone.utc)          # a Tuesday, 15:00 in New York


class World:
    """Prices moved by hand."""

    def __init__(self, bot="drake", **kw):
        self.now, self.t = NOW, 100.0
        self.bot = BOTS[bot] if isinstance(bot, str) else bot
        self.f = F.Feeds(now=lambda: self.now, get=self.no)
        for s in self.bot.symbols:
            self.history(s, np.linspace(50, 100, 700))
            self.price(s, 101)
        self.d = PracticeDesk(kw.pop("home", ":memory:"), self.bot, self.f, clock=lambda: self.t, **kw)
        self.d.set_paused(False, "")
        self.d.tick()

    def no(self, *a):
        raise AssertionError("no network in tests")

    def history(self, s, c, end=None):
        c = np.asarray(c, float)
        end = end or self.now.date() - timedelta(days=1)
        self.f.bars[s] = rules.Bars([(end - timedelta(days=len(c) - 1 - i)).isoformat() for i in range(len(c))], c * 1.0001, c * 0.995, c)
        last = self.now.replace(hour=self.now.hour // 4 * 4, minute=0, second=0) - timedelta(hours=4)
        self.f.four[s] = rules.Bars([f"{last - timedelta(hours=4 * (len(c) - 1 - i)):%Y-%m-%dT%H:%M}" for i in range(len(c))], c * 1.0001, c * 0.995, c)

    def price(self, s, p, spread="0.001"):
        p, g = D(str(p)), D(spread)
        self.f.quotes[s] = F.Quote(p * (1 - g / 2), p * (1 + g / 2), self.now, kind(s))

    def go(self, seconds=5):
        got = []
        for _ in range(int(seconds)):
            self.t += 1
            e = self.d.tick()
            got += e.closed
        return got

    def later(self, days):
        self.now += timedelta(days=days)
        for s, q in list(self.f.quotes.items()):
            self.f.quotes[s] = F.Quote(q.bid, q.ask, self.now, q.source)

    def buy(self, s=None, i="a"):
        p = next(p for p in self.d.plans() if p.ready and (s is None or p.symbol == s))
        o = self.d.offer(p)
        self.d.submit(i, o)
        self.go()
        return o


# --- prices ---
def ecb_zip():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("eurofxref-hist.csv", "Date,USD,JPY,GBP,AUD,\n2026-12-22,1.0690,172.84,0.83609,1.6458,\n2026-12-21,1.0700,173.05,0.83743,N/A,\n")
    return b.getvalue()


def test_the_sources_say_what_they_ask_for():
    """What the European Central Bank and CoinLore want to read beside their prices. web/app.js shows it under every page."""
    x = F.SOURCES["fx"]
    assert x["name"] == "European Central Bank, euro reference rates"
    assert x["more"] == "Rates between other currencies are calculated by Wick from ECB data. For information only, not for real trades."
    assert (F.SOURCES["crypto"]["credit"], F.SOURCES["crypto"]["url"]) == ("Data provided by CoinLore", "https://www.coinlore.com/")


def test_ecb_rates_keep_their_day_and_gaps_are_not_filled():
    f = F.Feeds(now=lambda: NOW, get=lambda url, h=None: ecb_zip())
    f.symbols = ("EUR/USD", "AUD/USD")
    f.refresh()
    assert f.quotes["EUR/USD"].mid == D("1.06900") and f.quotes["EUR/USD"].at == datetime(2026, 12, 22, 15, tzinfo=timezone.utc)
    assert f.quotes["GBP/USD"].mid == (D("1.0690") / D("0.83609")).quantize(D("0.00001"))
    assert f.bars["EUR/USD"].day == ["2026-12-21", "2026-12-22"] and f.bars["AUD/USD"].day == ["2026-12-22"]


def lore(now, gone=(), asked=None):
    """CoinLore's answers: one price for each coin, and 365 days up to the running one."""
    from wick_companion import coinlore
    names = {i: s.split("/")[0] for s, i in coinlore.IDS.items()}

    def get(url, h=None):
        assert url.startswith("https://api.coinlore.net/") and not h
        if asked is not None:
            asked.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if "price/" in url:
            return json.dumps({"data": {i: {"id": i, "symbol": names[i], "prices": {"USD": "100.5"}} for i in q["ids"].split(",")}, "meta": {"synced_at": f"{now() - timedelta(minutes=2):%Y-%m-%dT%H:%M:%SZ}"}}).encode()
        if q["coin"] in gone:
            raise OSError("down")
        rows = [{"time": f"{now() - timedelta(days=i):%Y-%m-%dT00:00:00Z}", "open": "9", "high": "11", "low": "8", "close": str(10 + i / 100)} for i in range(364, -1, -1)]
        return json.dumps({"meta": {"coin_id": q["coin"], "interval": "1d"}, "data": rows}).encode()
    return get


def test_coins_need_no_key_and_the_running_day_is_left_out():
    now, asked = [NOW], []
    f = F.Feeds(now=lambda: now[0], get=lore(lambda: now[0], asked=asked))
    f.pause = 0
    f.watch(("BTC/USD", "ETH/USD"))
    f.refresh()
    assert len(asked) == 3 and f.bars["BTC/USD"].day[-1] == "2026-12-21" and len(f.bars["ETH/USD"].day) == 364
    assert f.quotes["BTC/USD"].mid == D("100.5") and f.quotes["BTC/USD"].at == NOW - timedelta(minutes=2) and not f.why_not("BTC/USD")
    kept = f.bars["BTC/USD"]
    f.again()
    f.refresh()
    assert len(asked) == 4 and f.bars["BTC/USD"] is kept                      # finished days are read once
    now[0] = datetime(2026, 12, 23, 0, 9, tzinfo=timezone.utc)
    f.again()
    f.refresh()
    assert f.bars["BTC/USD"] is kept                                          # just after midnight the day may still change
    now[0] += timedelta(minutes=2)
    f.again()
    f.refresh()
    assert f.bars["BTC/USD"].day[-1] == "2026-12-22"


def test_one_coin_without_an_answer_keeps_the_others():
    f = F.Feeds(now=lambda: NOW, get=lore(lambda: NOW, gone=("80",)))
    f.pause = 0
    f.watch(("BTC/USD", "ETH/USD"))
    f.refresh()
    assert "BTC/USD" in f.bars and "ETH/USD" not in f.bars and f.problem["crypto"] == "No answer from CoinLore. Is the internet working?"


@pytest.mark.parametrize("key", ["keycap", "drake"])
def test_an_open_coin_trade_outlives_the_missing_four_hour_prices(tmp_path, key):
    """An owner updates while the bot holds coins: nothing is lost, the stop works, a sale works, and nothing new is bought."""
    w = World(key, home=tmp_path)
    a, b = w.buy(i="a").symbol, w.buy(i="b").symbol
    w.d.close()
    z = World(key, home=tmp_path)
    z.f.four.clear()                                                          # the new version has none
    assert z.d.held() == [a, b] and z.d.equity() is not None and z.d.fresh() and not any(p.ready for p in z.d.plans())
    assert z.d.advice(a) == ("HOLD", "Its stop is watched. Its rule waits until its prices are back")
    z.later(45)                                                               # the date of its review passes
    assert not z.go() and z.d.held() == [a, b]
    z.price(a, float(z.d.stop_price(a)) * .99)
    assert z.go()[0].reason == "Protective stop" and z.d.held() == [b]
    z.d.submit("mine", z.d.exit_offer(z.d.holdings()[0]))
    z.go()
    assert not z.d.held()
    z.history(a, np.linspace(50, 100, 700))                                   # the prices are back
    z.price(a, 101)
    z.now += timedelta(days=1)
    z.history(a, np.linspace(50, 100, 700))
    z.price(a, 101)
    assert z.d.advice(a)[0] == "BUY NOW"
    z.d.close()


def test_no_app_asks_alpaca_and_shares_say_that_they_come_back():
    asked = []

    def get(url, h=None):
        asked.append(url)
        return ecb_zip() if "ecb" in url else lore(lambda: NOW)(url, h)
    for b in BOTS.values():
        f = F.Feeds(lambda: ("PK" + "A" * 18, "s" * 40), now=lambda: NOW, get=get)
        f.pause = 0
        f.watch(b.symbols)
        f.refresh()
        d = PracticeDesk(":memory:", b, f)
        for s in b.symbols:
            if F.waits(b, s):
                assert d.advice(s) == ("PAUSE", F.SOON) and (s in f.quotes) is (kind(s) == "crypto")
                with pytest.raises(Refused, match=F.SOON):
                    d.own_pick(s)
        assert d.fresh() or b.key == "shiftforge"                             # no alarm for prices that nobody expects
    assert asked and not any("alpaca" in u for u in asked) and not any("alpaca" in x.url for x in PLATFORMS.values())


def test_missing_key_dead_source_and_old_price_are_said_not_filled(shares):
    f = F.Feeds(now=lambda: NOW, get=lambda *a: (_ for _ in ()).throw(OSError("down")))
    f.symbols = ("SPY", "BTC/USD")
    f.refresh()
    assert "free Alpaca account" in f.why_not("SPY") and "No answer" in f.why_not("BTC/USD") and not f.quotes
    f.quotes["BTC/USD"] = F.Quote(D(1), D(1), NOW - timedelta(minutes=16), "crypto")
    f.quotes["SPY"] = F.Quote(D(1), D(1), NOW, "stock")
    assert f.why_not("BTC/USD") == "The price is too old" and f.why_not("SPY") == ""
    f.now = lambda: datetime(2026, 12, 22, 22, tzinfo=timezone.utc)
    assert f.why_not("SPY") == "The stock market is closed"


# --- rules, risk and AI ---
def test_indicators_equal_horizon_lab():
    pytest.importorskip("horizonlab.market")
    from horizonlab import market as M
    c = 100 * np.exp(np.cumsum(np.random.default_rng(5).normal(0, .01, 400)))
    b = rules.Bars([""] * 400, c * 1.004, c * 0.995, c)
    for a, z in ((rules.ema(c, 20), M.ema(c, 20)), (rules.wilder(rules.true_range(b), 14), M.wilder(M.true_range(b.h, b.l, c), 14)), (rules.adx(b), M.adx(b.h, b.l, c, 14)), (rules.rsi(c), M.rsi(c, 14))):
        assert np.allclose(a, z, equal_nan=True)


SITUATIONS = {                       # the last closing prices, after a slow rise
    "rsi2": [.98, .96, .94], "ibs": [1, 1, .97], "break55": [1, 1, 1.08], "momentum": [1, 1.02, 1.04], "connors": [.98, .96, .94], "simple": [1.01, 1.03, 1.02, 1.04, 1.03, 1.05]}


@pytest.mark.parametrize("key", MODELS)
def test_every_bot_has_a_situation_to_buy_and_one_to_wait(key):
    bot, n = BOTS[key], 700

    def mk(end, close=.5):
        c = 100 * np.exp(np.linspace(0, 1, n))
        c = np.r_[c[:-len(end)], c[-len(end) - 1] * np.array(end)]
        return rules.Bars([(NOW.date() - timedelta(days=n - i)).isoformat() for i in range(n)], c * (1 + .02 * (1 - close)), c * (1 - .02 * close), c)
    i = rules.look(bot, mk(SITUATIONS[bot.rule], .05 if bot.rule == "ibs" else .5))
    assert i.buy and i.rule == bot.rule and i.stop > 0 and len(i.why) <= 30 and i.text
    falling = mk([1 - k / 500 for k in range(1, 120)] + [.77, .775, .78])
    j = rules.look(bot, falling)
    assert not j.buy and len(j.why) <= 30 and j.text
    assert len(rules.look(bot, rules.Bars(falling.day[:150], falling.h[:150], falling.l[:150], falling.c[:150])).why) <= 30
    if bot.above200:
        x = mk(SITUATIONS[bot.rule], .05)
        x.c[:-3] *= 3
        assert not rules.look(bot, x).buy


def test_a_second_rule_buys_and_ends_its_own_trades():
    bot = BOTS["raster"]
    c = 100 + np.sin(np.arange(700) / 5)
    c[-8:] = [101, 102, 101.8, 103, 104, 103.8, 105, 105.5]
    b = rules.Bars([""] * 700, c * 1.001, c * .98, c)
    i = rules.look(bot, b)
    assert i.buy and i.rule in ("simple", "ibs")
    assert {k: bool(rules.signals(bot, k, b)[1][-1]) for k in bot.rules} == {k: bool(rules.broken(bot, b, k)) for k in bot.rules}
    assert rules.broken(bot, b, "unknown") == rules.broken(bot, b)                      # trades from before the rules had names


def walk(n=900, seed=3, drift=.0004):
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(r.normal(drift, .015, n)))
    return rules.Bars([(NOW.date() - timedelta(days=n - i)).isoformat() for i in range(n)], c * (1 + r.random(n) * .01), c * (1 - r.random(n) * .01), c)


@pytest.mark.parametrize("key", MODELS)
def test_the_signals_of_a_day_do_not_change_later(key):
    bot, b = BOTS[key], walk(700)
    full, bought = {k: rules.signals(bot, k, b) for k in bot.rules}, 0
    for i in range(250, len(b.c), 3):
        x = rules.look(bot, rules.Bars(b.day[:i + 1], b.h[:i + 1], b.l[:i + 1], b.c[:i + 1]))
        first = next((k for k in bot.rules if full[k][0][i]), "")
        assert x.rule == first and x.buy == bool(first)
        if first:
            bought += 1
            assert x.stop == pytest.approx(full[first][2][i])
    assert bought


def test_how_sure_is_low_unless_the_past_is_clearly_better_than_luck():
    noise = [record.past(BOTS["drake"], walk(2200, i, 0), .006) for i in range(12)]
    assert all(r.trades and 0 <= r.gained <= r.trades for r in noise) and sum(r.sure == "Medium" for r in noise) <= 3
    assert record.past(BOTS["drake"], walk(200), .006) == record.Record() and record.Record().sure == "Low"
    b = walk(2200, 5)
    cheap, dear = record.past(BOTS["keycap"], b, .0001), record.past(BOTS["shiftforge"], b, .05)
    assert cheap.sure in ("Low", "Medium") and dear.average < record.past(BOTS["shiftforge"], b, 0).average


def test_the_bottom_line_repeats_what_the_rules_decided():
    w = World(ai_veto=True)
    s = w.bot.symbols[0]
    assert w.d.advice(s) == ("BUY NOW", "Higher than four days ago") and w.d.plans()[0].headline.startswith("BUY NOW $") and w.d.plans()[0].lines[1].startswith("SURE: ")
    w.d.set_paused(True, "")
    assert w.d.advice(s)[0] == "BUY NOW"                             # the owner's pause is shown beside the word
    w.d.put("halted_until", (w.now + timedelta(hours=1)).isoformat())
    assert w.d.advice(s) == ("PAUSE", "Daily loss limit reached")
    w.d.put("halted_until", "")
    w.d.set_paused(False, "")
    idea, ai, cost = w.d.study(s)
    w.d._study[s] = (idea, forecast.Check(True, "", -.5, 1, 1, .5, 250), cost)
    assert w.d.advice(s) == ("WAIT", "The AI check said no")
    w.d._study[s] = (idea, ai, cost)
    w.buy(s)
    assert w.d.advice(s)[0] == "HOLD" and next(h for h in w.d.holdings() if h.symbol == s).advice == "HOLD"
    w.price(s, float(w.d.stop_price(s)) * .99)
    assert w.d.advice(s) == ("SELL", "Protective stop")
    w.go()
    assert not w.d.lot(s)
    w.now += timedelta(minutes=20)
    assert w.d.advice(s) == ("PAUSE", "The price is too old")
    for x in w.d.plans():
        assert len(x.headline) <= 17 and all(len(line) <= 30 for line in x.lines)


def test_a_trade_goes_on_past_its_planned_date_while_the_rule_holds():
    w = World("keycap")
    s = w.buy().symbol
    first = next(h for h in w.d.holdings() if h.symbol == s)
    w.later(31)
    w.history(s, np.linspace(50, 100, 700))
    assert not w.go()
    h = next(h for h in w.d.holdings() if h.symbol == s)
    assert h.due > first.due and not h.extended and h.advice == "HOLD"


def test_after_a_sale_the_same_bar_does_not_buy_again():
    w = World()
    s = w.buy().symbol
    w.price(s, float(w.d.stop_price(s)) * .99)
    assert w.go()[0].reason == "Protective stop"
    w.price(s, 101)
    assert w.d.advice(s) == ("WAIT", "Just sold, waits for a new bar")
    w.now += timedelta(days=1)
    w.history(s, np.linspace(50, 100, 700))
    w.price(s, 101)
    assert w.d.advice(s)[0] == "BUY NOW"


def test_one_trade_gets_at_most_a_quarter_at_balanced():
    w = World()
    o = w.buy()
    assert o.total <= 252 and LEVELS["balanced"].position * D(str(w.bot.part)) == D("0.25")


def test_no_level_is_looser_than_the_hard_limits():
    for k in LEVELS:
        lv = level(k)
        assert lv.risk <= HARD.risk and lv.position <= HARD.position <= 1 and lv.daily <= HARD.daily and lv.fall <= HARD.fall
    LEVELS["wild"] = Level("Wild", "", D(1), D(5), D(1), D(1))
    try:
        assert level("wild").risk == HARD.risk and level("wild").position == 1
    finally:
        del LEVELS["wild"]
    qs = [size(level(k), D(1000), D(1000), D(100), D(5), D(0), D("0.001")) for k in ("safe", "balanced", "aggressive")]
    assert qs == [D(1), D(2), D(4)]
    assert size(level("aggressive"), D(1000), D(1000), D(100), D("0.01"), D("0.0025"), D("0.001")) * 100 < 1000       # never more than the cash


def test_the_ai_never_sees_the_future():
    c = 100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, .02, 1200)))
    a = forecast.features(c)
    later = c.copy()
    later[1000:] *= 3
    assert np.allclose(a[:1000], forecast.features(later)[:1000], equal_nan=True)
    noise = forecast.check(c)
    assert noise.ready and noise.error > 0.97 * noise.naive          # nothing to learn in noise, so no miracle score


def test_the_ai_can_only_say_no():
    src = inspect.getsource(forecast)
    assert "submit" not in src and "Offer" not in src and "import" in src
    assert World().d.ai_veto is False                                # an opinion, until the owner lets it stop trades
    w = World(ai_veto=True)
    s = w.bot.symbols[0]
    q = w.d.amount(s)
    idea, _, cost = w.d.study(s)
    for f, ready in ((-.5, False), (.5, True), (-cost / 2, True)):
        w.d._study[s] = (idea, forecast.Check(True, "", f, 1, 1, .5, 250), cost)
        assert w.d.plans()[0].ready is ready and w.d.amount(s) == q
    w.d._study[s] = (idea, forecast.Check(True, "", -.5, 1, 1, .5, 250), cost)
    assert w.d.plans()[0].lines == ("The AI check said no",) and w.d.own_pick(s).qty == q


# --- practice account ---
def test_buy_stop_and_ledger():
    w = World(risk="aggressive")
    o = w.buy()
    s = o.symbol
    assert o.price == w.f.quotes[s].ask and w.d.lot(s).qty == o.qty
    assert w.d.balance() == D(1000) - o.qty * o.price - w.d.fee(s, o.qty, o.price)
    w.d.set_paused(True, "")
    w.price(s, float(w.d.stop_price(s)) * .99)
    c, = w.go()
    assert c.reason == "Protective stop" and c.net < 0 and w.d.balance() == D(1000) + c.net and not w.d.held()
    assert abs(c.net) < D("0.05") * 1000 and w.d.finished()[0]["opened_because"] == "Higher than four days ago"


def test_price_must_be_usable_for_a_fill():
    w = World()
    s = w.bot.symbols[0]
    o = w.d.offer(next(p for p in w.d.plans() if p.symbol == s))
    w.d.submit("a", o)
    w.now += timedelta(minutes=20)                                   # the feed stops
    w.go()
    assert w.d.find("a").state == "PENDING" and w.d.plans()[0].ready is False
    w.price(s, 102.5)                                                # more than 0.5% higher
    w.go()
    assert w.d.find("a").state == "REJECTED" and w.d.balance() == 1000


def test_rule_exit_needs_a_completed_day_after_the_purchase():
    w = World()
    o = w.buy()
    c = np.r_[np.linspace(50, 100, 700), 60]
    w.history(o.symbol, c)
    w.go()
    assert w.d.held()                                                # yesterday's price can't break a trade of today
    w.later(1)
    w.history(o.symbol, c)
    x, = w.go()
    assert x.reason == "The price is lower than four days ago"


@pytest.mark.parametrize("still", [True, False])
def test_planned_end_and_one_extension(still):
    w = World(replace(BOTS["drake"], review=False))
    o = w.buy()
    w.later(30)
    w.history(o.symbol, np.linspace(50, 100, 700) if still else np.r_[np.linspace(50, 101, 700), [99] * 30])
    got = w.go()
    if not still:
        assert got[0].reason == "Planned end date"
        return
    h, = w.d.holdings()
    assert not got and h.extended and h.why.startswith("Its rule still says buy") and h.first_due < h.due and h.horizon == "SHORT"
    w.later(7)
    w.history(o.symbol, np.linspace(50, 100, 700))
    assert w.go()[0].reason == "Planned end date"


def test_daily_loss_and_fall_stop_new_trades_only():
    w = World(risk="aggressive")
    w.d.put("day_value", "1060")
    w.go(1)
    assert w.d.halt() == "Daily loss limit reached" and not any(p.ready for p in w.d.plans())
    w.later(1.1)
    w.go(1)
    assert w.d.halt() == ""
    w.d.put("peak", "1300")
    w.go(1)
    w.later(5)
    w.go(1)
    assert w.d.halt() == "Fall limit reached"
    w.d.go_on()
    w.go(1)
    assert w.d.halt() == ""


def test_restart_keeps_the_practice_account(tmp_path):
    w = World(home=tmp_path)
    o = w.buy()
    cash = w.d.balance()
    w.d.close()
    z = World(home=tmp_path)
    assert z.d.balance() == cash and z.d.lot(o.symbol).qty == o.qty and z.d.stop_price(o.symbol) > 0
    z.d.close()


# --- live ---
OK = {"order": 25, "day": 50, "total": 100, "loss": 10}


@pytest.mark.parametrize("bad", [{"order": 60}, {"total": 5000}, {"loss": 0}, {"day": "x"}, {"order": "NaN"}, {"total": "Infinity"}, {"loss": 101}])
def test_live_limits_must_make_sense(bad):
    with pytest.raises(ValueError):
        live.Limits.read(OK | bad)


def test_live_is_locked_and_only_the_simulated_broker_passes(shares):
    from wick_companion.simulator import SimBroker

    class Real(SimBroker):
        pass
    with pytest.raises(LiveRefused):
        live.allow(object())
    with pytest.raises(LiveRefused):
        live.allow(Real(":memory:", None))
    with pytest.raises(ValueError):
        live.Activation.make(live.Limits.read(OK), "yes", NOW)
    w = World()
    w.d.mode = "LIVE"
    with pytest.raises(LiveRefused):
        Bridge(w.d, lambda m: None)
    with pytest.raises(keys.NoStore):
        keys.save("alpaca-live", "AKxxxxxxxxxxxxxxxx", "y" * 40)
    with pytest.raises(ValueError):
        keys.save(keys.DATA, "AKxxxxxxxxxxxxxxxx", "y" * 40)


def rehearsal(limits=OK, **kw):
    w = World(**kw)
    w.d = live.Rehearsal(":memory:", w.bot, w.f, live.Activation.make(live.Limits.read(limits), True, w.now), clock=lambda: w.t, risk="aggressive")
    w.d.set_paused(False, "")
    w.go(1)
    return w


def test_rehearsal_limits_and_expiry():
    w = rehearsal()
    a = w.buy(i="a")
    assert a.total <= 25
    w.buy(i="b")
    with pytest.raises(Refused, match="limit per day"):
        w.buy(i="c")
    w.later(1.01)
    assert w.d.limit(D(1)) == "Activation has expired"
    s = a.symbol
    w.price(s, 50)
    assert w.go()[0].reason == "Protective stop"                     # exits outlive the activation


def test_rehearsal_daily_loss():
    w = rehearsal(OK | {"loss": 1})
    s = w.buy().symbol
    w.price(s, 60)
    w.go()
    w.price(s, 101)
    with pytest.raises(Refused, match="Daily loss"):
        w.d.check(w.d.offer(next(p for p in w.d.plans() if p.ready))) if any(p.ready for p in w.d.plans()) else (_ for _ in ()).throw(Refused(w.d.halt()))


# --- the window ---
class Settings:
    def __init__(self, **v):
        self.v = {"terms": {"version": terms.VERSION, "at": "2026-12-01T12:00:00+00:00"}, **v}

    def save(self, k, v):
        self.v[k] = v


@pytest.fixture
def window(tmp_path):
    w = World()
    a = appmod.App(Settings(model="drake"), tmp_path, feeds=w.f, log=lambda s: None)
    server, url = appmod.serve(a)
    base, token = url.split("#")

    def call(path, body=None, **h):
        r = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, {"X-Wick": token, **h})
        try:
            with urllib.request.urlopen(r, timeout=5) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    w.app, w.call = a, call
    w.do = lambda **m: (lambda c, b: (c, json.loads(b)))(*call("api/do", m))
    w.state = lambda: json.loads(call("api/state")[1])
    yield w
    server.shutdown()
    server.server_close()
    a.close()


def test_the_window_is_closed_to_others(window):
    assert window.call("api/state")[0] == 200
    assert window.call("api/state", **{"X-Wick": "wrong"})[0] == 403
    assert window.call("api/state", Origin="https://evil.example")[0] == 403
    assert window.call("api/state", Host="evil.example")[0] == 403
    assert window.call("api/do", {"action": "resume"}, **{"X-Wick": ""})[0] == 403
    assert window.call("../app.py")[0] == 404 and window.call("app.js")[0] == 200


def test_a_trade_in_the_window(window):
    w = window
    s = "BTC/USD"
    assert w.state()["paused"] and w.do(action="look", symbol=s)[0] == 200
    o = w.state()["offer"]
    assert w.do(action="approve", id=o["id"], digest=o["digest"])[0] == 400           # still paused
    w.do(action="resume")
    w.do(action="look", symbol=s)
    o = w.state()["offer"]
    assert w.do(action="approve", id=o["id"], digest="0")[0] == 400
    w.do(action="look", symbol=s)
    o = w.state()["offer"]
    for _ in range(3):
        assert w.do(action="approve", id=o["id"], digest=o["digest"])[0] == 200
    assert len(w.state()["orders"]) == 1
    w.do(action="streaming", on=True)
    text = json.dumps(w.state())
    assert not any(k in w.state() for k in ("cash", "value", "holdings", "orders", "finished", "offer", "events", "budget")) and "approved" not in text
    assert w.do(action="look", symbol="ETH/USD")[0] == 400


def test_rehearsal_and_settings_in_the_window(window):
    w = window
    assert w.do(action="account", to="rehearsal")[0] == 400
    assert w.do(action="rehearse", yes="no", **OK)[0] == 400
    assert w.do(action="rehearse", yes=True, **OK)[0] == 200
    s = w.state()
    assert s["account"] == "rehearsal" and s["paused"] and s["budget"] == "100.00" and not s["live"]["on"]
    w.do(action="account", to="practice")
    assert w.state()["account"] == "practice" and w.state()["budget"] == "1000"
    w.do(action="rehearse", stop=True)
    for bad in ("5", "NaN", "Infinity", "x"):
        assert w.do(action="reset", budget=bad)[0] == 400
    assert w.do(action="reset", budget="100")[0] == 200 and w.state()["budget"] == "100"
    w.do(action="risk", level="safe")
    w.do(action="bot", key="keycap")
    s = w.state()
    assert s["bot"]["name"] == "Keycap Cat" and s["risk"] == "safe" and not s["auto"]


def test_ask_first_or_trade_by_itself(window):
    w = window

    def turn():
        w.app.bridge.desk._next = 0
        w.app.step()

    def bought():
        return [o for o in w.state()["orders"] if o["side"] == "BUY"]
    w.do(action="resume")
    turn()
    assert not w.state()["auto"] and any(p["ready"] for p in w.state()["plans"]) and not bought()       # it recommends and waits
    w.do(action="pause")
    turn()
    assert w.do(action="auto", on=True)[0] == 200 and w.state()["auto"] and not w.state()["paused"]     # one press is enough
    turn()
    assert len(bought()) == 1 and bought()[0]["intent"].startswith("auto-")
    w.do(action="auto", on=False)
    for _ in range(3):
        turn()
    assert len(bought()) == 1


def test_an_idea_that_nobody_answered_is_offered_again(window):
    w = window
    b = w.app.bridge
    t = [b.clock()]
    b.clock = lambda: t[0]
    w.do(action="resume")
    w.do(action="look", symbol="BTC/USD")
    first = w.state()["offer"]
    t[0] += 64
    w.price("BTC/USD", 102)
    w.app.step()
    o = w.state()["offer"]
    assert o["id"] != first["id"] and o["price"] != first["price"]
    assert w.do(action="approve", id=first["id"], digest=first["digest"])[0] == 400          # only what is on the screen now can be approved
    w.do(action="look", symbol="BTC/USD")
    for _ in range(15):
        t[0] += 64
        w.app.step()
    assert w.state()["offer"] is None                                                       # nobody is there


def test_the_choice_belongs_to_one_bot_and_goes_on_by_itself(window, tmp_path):
    w = window
    w.do(action="auto", on=True)
    w.do(action="bot", key="keycap")
    s = w.state()
    assert not s["auto"] and s["paused"] and {b["key"] for b in s["bots"] if b["auto"]} == {"drake"}
    w.do(action="bot", key="drake")
    w.app.step()
    assert w.state()["auto"] and not w.state()["paused"]                                                # goes on without a question
    w.do(action="rehearse", yes=True, **OK)
    assert w.state()["account"] == "rehearsal" and not w.state()["auto"]
    w.do(action="auto", on=True)
    assert w.state()["auto"]
    w.do(action="account", to="practice")
    w.do(action="auto", on=False)
    w.do(action="account", to="rehearsal")
    assert not w.state()["auto"]
    w.do(action="account", to="practice")
    w.do(action="auto", on=True)
    b = appmod.App(Settings(**w.app.settings.v), tmp_path / "second", feeds=w.f, log=lambda s: None)     # the next start
    b.step()
    assert b.bridge.auto and not b.bridge.paused
    b.do({"action": "pause"})
    b.step()
    assert b.bridge.paused
    c = appmod.App(Settings(**b.settings.v), tmp_path / "third", feeds=w.f, log=lambda s: None)
    c.step()
    assert c.bridge.auto and c.bridge.paused                                                            # the owner's own pause holds
    b.close()
    c.close()


def test_the_key_goes_to_the_system_store_and_nowhere_else(window, monkeypatch, shares):
    kept = {}

    class Store:
        set_password = staticmethod(lambda a, b, c: kept.__setitem__((a, b), c))
        get_password = staticmethod(lambda a, b: kept.get((a, b)))
        delete_password = staticmethod(lambda a, b: kept.pop((a, b)))
    monkeypatch.setattr(keys, "_store", lambda: Store)
    key, secret = "PK" + "A" * 18, "s3cr3t" * 7
    monkeypatch.setattr(window.app, "make", lambda x, k, s: PLATFORMS[x](k, s, send=lambda m, u, h, b=None: (200, b'[]' if "positions" in u else b'{"status":"ACTIVE","trading_blocked":false,"account_blocked":false,"cash":"5","buying_power":"9"}')))
    monkeypatch.setattr(window.app, "threads", False)
    code, said = window.do(action="connect", platform=keys.DATA, key=key, secret=secret)
    assert code == 200 and keys.load(keys.DATA) == (key, secret)
    assert secret not in json.dumps(said) + json.dumps(window.state()) + json.dumps(window.app.settings.v) + json.dumps(window.app.events)
    window.do(action="disconnect", platform=keys.DATA)
    assert not kept


def test_only_one_companion_per_records(tmp_path):
    a = appmod.only_one(tmp_path)
    assert a and appmod.only_one(tmp_path) is None
    a.close()
    b = appmod.only_one(tmp_path)
    assert b
    b.close()


def test_the_page_is_valid_javascript():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node on this computer")
    assert subprocess.run([node, "--check", str(appmod.WEB / "app.js")], capture_output=True).returncode == 0


@pytest.mark.parametrize("on", [True, False])
def test_the_first_start_is_one_choice(tmp_path, on):
    w = World("keycap")
    a = appmod.App(Settings(model="keycap"), tmp_path, feeds=w.f, log=lambda s: None, threads=False)
    try:
        assert a.state()["first"] and a.state()["paused"]
        assert a.asked({"action": "begin", "key": "nobody"})["error"]
        assert a.asked({"action": "begin", "key": "drake", "on": on})["ok"]
        for _ in range(3):
            a.step()
        s = a.state()
        assert not s["first"] and s["bot"]["key"] == "drake" and s["auto"] is on and not s["paused"] and s["account"] == "practice"
        assert not any(x.startswith("live:") for x in a.settings.v["auto"])         # real money keeps its own switch
        a.asked({"action": "pause"})
        a.step()
        assert a.state()["paused"]                                                  # the owner's own pause stays
        a.asked({"action": "begin", "key": "drake", "on": True})
        assert a.state()["auto"] is on                                              # a second time it changes nothing
    finally:
        a.close()


@pytest.mark.parametrize("have", [{"auto": ["drake"]}, {"held": True}, {"real": {"crypto": "binance-us"}}, {"demo": {"fx": "oanda-practice"}}])
def test_who_used_wick_before_is_not_asked_again(tmp_path, have):
    w = World("drake")
    a = appmod.App(Settings(model="drake", **have), tmp_path, feeds=w.f, log=lambda s: None, threads=False)
    try:
        assert not a.state()["first"]
    finally:
        a.close()

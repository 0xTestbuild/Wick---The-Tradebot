"""Adapters against a mock exchange. These tests prove our request, parsing and recovery code. They are not venue verifications."""
from datetime import timedelta
from decimal import Decimal

import pytest
import requests
from fakes import FakeExchange, SteppingClock

from horizonlab.adapters.alpaca import Alpaca
from horizonlab.adapters.binance import Binance
from horizonlab.adapters.common import CredentialMismatch, EndpointRefused, Redactor, guard
from horizonlab.adapters.oanda import Oanda
from horizonlab.adapters.paper import MissingCredentials, connect, order_check
from horizonlab.adapters.lease import LeaseStore
from horizonlab.config import Settings
from horizonlab.models import BrokerTimeout, OrderRequest, OrderState
from horizonlab.util import D, utc

NOW = utc(2024, 4, 2, 15, 0, 10)
CASES = {"alpaca": ("SPY", "500", D("0.019")), "binance": ("BTC/USDT", "60000", D("0.00015")), "oanda": ("EUR_USD", "1.08", D(8))}


def make(venue: str, price=None):
    clock = SteppingClock(NOW)
    ex = FakeExchange(clock, price or CASES[venue][1])
    v = {"alpaca": lambda: Alpaca("PKTESTKEY", "secret-secret", transport=ex), "binance": lambda: Binance("k" * 64, "s" * 64, transport=ex),
         "oanda": lambda: Oanda("token-token", "101-001-1-001", transport=ex)}[venue]()
    v.account_info()
    v.eligibility([CASES[venue][0]])
    return clock, ex, v


def order(venue: str, cid="hl-1", side="BUY", bound: str | None = "up", reduce=False) -> OrderRequest:
    s, p, q = CASES[venue]
    b = None if bound is None else D(p) * (D("1.005") if bound == "up" else D("0.9"))
    return OrderRequest(cid, s, side, q, price_bound=b.quantize(D("0.01")) if b and venue != "oanda" else b, reduce_only=reduce, expires_at=NOW + timedelta(hours=1))


@pytest.mark.parametrize("venue", CASES)
def test_order_lifecycle(venue):
    _, ex, v = make(venue)
    v.quote(CASES[venue][0])
    assert v.lookup("hl-1") is None if venue != "binance" else True
    ack = v.submit(order(venue))
    assert ack.kind == "ACK" and ack.broker_order_id
    rep = v.lookup("hl-1")
    assert rep.state == OrderState.FILLED and sum(f.qty for f in rep.fills) == CASES[venue][2]
    f = rep.fills[0]
    assert f.exec_id and f.price == ex.orders["hl-1"].fills[0]["price"] and f.half_spread > 0 and f.slippage == 0
    ex.mode = "rest"
    v.submit(order(venue, "hl-2"))
    assert v.lookup("hl-2").state == OrderState.ACKNOWLEDGED and v.open_orders() == ["hl-2"]
    v.cancel("hl-2")
    assert v.lookup("hl-2").state == OrderState.CANCELED and v.open_orders() == []
    assert len(v.recent_fills(NOW - timedelta(hours=1))) == 1
    assert v.observed


@pytest.mark.parametrize("venue", CASES)
def test_partial_fill_then_cancel(venue):
    _, ex, v = make(venue)
    ex.mode = "partial"
    v.submit(order(venue))
    rep = v.lookup("hl-1")
    assert rep.state == OrderState.PARTIALLY_FILLED and 0 < rep.fills[0].qty < CASES[venue][2]
    v.cancel("hl-1")
    rep = v.lookup("hl-1")
    assert rep.state == OrderState.CANCELED and len(rep.fills) == 1


@pytest.mark.parametrize("venue", CASES)
def test_lost_reply_is_a_timeout_and_the_order_is_found_again(venue):
    _, ex, v = make(venue)
    ex.lose_reply_on_post = 1
    with pytest.raises(BrokerTimeout):
        v.submit(order(venue))
    if venue == "binance":
        v.watch("hl-1", "BTC/USDT")
    assert v.lookup("hl-1").state == OrderState.FILLED
    assert sum(1 for r in ex.requests if r[0] == "POST") == 1          # nobody resent it


@pytest.mark.parametrize("venue", CASES)
def test_order_is_never_retried_on_a_gateway_error(venue):
    _, ex, v = make(venue)
    before = len(ex.requests)
    ex.down = 1
    with pytest.raises(BrokerTimeout):
        v.submit(order(venue))
    assert len(ex.requests) == before + 1


@pytest.mark.parametrize("venue", ["alpaca", "binance"])
def test_duplicate_client_id_returns_the_existing_order(venue):
    _, ex, v = make(venue)
    a = v.submit(order(venue))
    b = v.submit(order(venue))
    assert a.broker_order_id == b.broker_order_id and len(ex.orders) == 1


@pytest.mark.parametrize("venue", CASES)
def test_order_check_reports_what_was_observed(venue, tmp_path):
    clock, ex, v = make(venue)
    lease = LeaseStore(tmp_path / "l.sqlite").acquire("x")
    out = order_check(v, CASES[venue][0], lease, clock, clock.sleep)
    assert out["ok"], out
    assert out["position_left"] == "0"
    assert [x["event"] for x in out["sequence"] if x["order"] == "resting"] == ["acknowledged", "acknowledged", "canceled"]


def test_foreign_position_is_not_in_the_check_or_touched(tmp_path):
    clock, ex, v = make("alpaca")
    ex.pos["SPY"] = D(3)
    order_check(v, "SPY", LeaseStore(tmp_path / "l.sqlite").acquire("x"), clock, clock.sleep)
    assert ex.pos["SPY"] == 3


def test_oanda_conversion_factors_and_financing():
    _, ex, v = make("oanda", "150")
    v.eligibility(["USD_JPY"])
    v.submit(OrderRequest("hl-1", "USD_JPY", "BUY", D(9), price_bound=D(151)))
    f = v.lookup("hl-1").fills[0]
    assert f.rate_gain < f.rate_loss
    ex.cash_events.append({"id": "900", "type": "DAILY_FINANCING", "time": "2024-04-02T21:00:00.000000000Z", "positionFinancings": [{"instrument": "USD_JPY", "financing": "-0.0012"}]})
    a = v.cash_activities(NOW)
    assert [(x.symbol, x.amount_usd) for x in a] == [("USD_JPY", D("-0.0012"))]


def test_binance_commission_in_the_received_asset():
    _, ex, v = make("binance")
    ex.fee_rate = D("0.001")
    v.eligibility(["BTC/USDT"])
    assert v.rules("BTC/USDT").fee_rate == D("0.001") and v.rules("BTC/USDT").fee_asset == "received"
    v.submit(order("binance"))
    f = v.lookup("hl-1").fills[0]
    assert (f.fee, f.fee_asset) == (D("0.00000015"), "BTC")


def test_public_market_data_requests_carry_no_key():
    _, ex, v = make("binance")
    v.bars("BTC/USDT", NOW - timedelta(days=1), NOW)
    m, host, path, headers, q = ex.requests[-1]
    assert host == "data-api.binance.vision" and "X-MBX-APIKEY" not in headers and "signature" not in q


# --- isolation of endpoints and credentials ---
@pytest.mark.parametrize("url", ["https://api.alpaca.markets/v2/orders", "https://api.binance.com/api/v3/order", "https://api-fxtrade.oanda.com/v3/accounts", "http://paper-api.alpaca.markets/v2/account"])
def test_paper_session_cannot_reach_a_live_or_plain_endpoint(url):
    from horizonlab.adapters.common import PAPER_HOSTS
    s = guard(requests.Session(), frozenset().union(*PAPER_HOSTS.values()), inner=None)
    with pytest.raises(EndpointRefused):
        s.get(url)


@pytest.mark.parametrize("venue", CASES)
def test_redirected_client_library_is_stopped_below(venue):
    """Even if a library were configured with the live URL, the transport refuses before anything leaves."""
    _, ex, v = make(venue)
    n = len(ex.requests)
    if venue == "alpaca":
        v.api._base_url = "https://api.alpaca.markets"
    elif venue == "binance":
        v.api.urls["api"]["private"] = "https://api.binance.com/api/v3"
    else:
        v.endpoint = "https://api-fxtrade.oanda.com/v3"
    with pytest.raises(Exception) as e:
        v.submit(order(venue))
    assert "not an allowed endpoint" in str(e.value) and len(ex.requests) == n


def test_key_kinds_are_not_interchangeable():
    with pytest.raises(CredentialMismatch):
        Alpaca("AKLIVEKEY", "x" * 10)
    with pytest.raises(CredentialMismatch):
        Alpaca("PKPAPERKEY", "x" * 10, mode="live")


def test_missing_paper_key_never_falls_back_to_live(monkeypatch):
    s = Settings(_env_file=None, alpaca_live_key_id="AKLIVE", alpaca_live_secret_key="livesecret", live_trading=True, confirm_live_trading="I_ACCEPT_RISK")
    with pytest.raises(MissingCredentials):
        connect("alpaca", s)


def test_secrets_are_redacted_everywhere():
    assert Redactor("abcd1234", None)("key abcd1234 failed") == "key [redacted] failed"
    s = Settings(_env_file=None, alpaca_paper_secret_key="topsecretvalue")
    assert "topsecretvalue" not in repr(s) and "topsecretvalue" not in str(s.model_dump())


_ = Decimal

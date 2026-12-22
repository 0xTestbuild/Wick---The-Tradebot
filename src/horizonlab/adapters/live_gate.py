"""The only way to live mode. Every condition must hold; the gate reports all failures and fails closed.

Shipped state: no venue has the live capability enabled, so live mode is refused even with perfect settings. Turning a venue
on is a reviewed code change. Nothing in this project has ever connected to a live account.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from ..config import Settings
from .common import LIVE_HOSTS

CONFIRMATION = "I_ACCEPT_RISK"
LIVE_CAPABILITY: dict[str, bool] = {"alpaca": False, "binance": False, "oanda": False}
CREDS = {"alpaca": (("alpaca_live_key_id", "alpaca_live_secret_key"), ("alpaca_paper_key_id", "alpaca_paper_secret_key")),
         "binance": (("binance_live_api_key", "binance_live_secret"), ("binance_testnet_api_key", "binance_testnet_secret")),
         "oanda": (("oanda_live_token",), ("oanda_practice_token",))}


class LiveRefused(RuntimeError):
    def __init__(self, failures: list[str]):
        super().__init__("live trading refused: " + "; ".join(failures))
        self.failures = failures


@dataclass
class GateFacts:
    """Evidence gathered before the gate is asked. Missing evidence counts as a failure."""
    cli_live: bool = False
    account_id: str | None = None
    endpoint: str | None = None
    reconciliation_ok: bool = False
    eligibility_ok: bool = False


def val(s: Any) -> str:
    return s.get_secret_value() if s is not None else ""


def failures(venue: str, s: Settings, f: GateFacts) -> list[str]:
    out = []
    if not f.cli_live:
        out.append("no explicit live choice on the command line")
    if s.live_trading is not True:
        out.append("LIVE_TRADING is not true")
    if s.confirm_live_trading != CONFIRMATION:
        out.append(f"CONFIRM_LIVE_TRADING is not {CONFIRMATION}")
    live, paper = ([val(getattr(s, n)) for n in names] for names in CREDS[venue])
    if not all(live):
        out.append("live credentials are missing")
    if set(filter(None, live)) & set(filter(None, paper)):
        out.append("live and paper credentials are the same")
    allow = {x.strip() for x in s.live_account_allowlist.split(",") if x.strip()}
    if not f.account_id or f"{venue}:{f.account_id}" not in allow:
        out.append("the account is not on LIVE_ACCOUNT_ALLOWLIST")
    host = urlsplit(f.endpoint or "").hostname
    if (f.endpoint or "").split(":", 1)[0] != "https" or host not in LIVE_HOSTS[venue]:
        out.append(f"endpoint {host or 'unknown'} is not the live endpoint of {venue}")
    if venue not in {x.strip() for x in s.live_verified_eligibility.split(",")} or not f.eligibility_ok:
        out.append("account and product eligibility is not verified")
    if not f.reconciliation_ok:
        out.append("no successful reconciliation of this account")
    if not LIVE_CAPABILITY.get(venue, False):
        out.append(f"live capability of {venue} is disabled in this release")
    return out


def require_live(venue: str, s: Settings, f: GateFacts) -> None:
    bad = failures(venue, s, f)
    if bad:
        raise LiveRefused(bad)

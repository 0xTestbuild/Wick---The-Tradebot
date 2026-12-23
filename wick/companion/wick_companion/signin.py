"""Signing in at Alpaca in the browser instead of copying a key. Practice account only, and switched off until Alpaca has given Wick an id.

The app keeps a random word to itself and shows only its hash. The helper in wick/connect holds the app's secret, which must not be in
a program that everybody can read. It gives the token only to whoever knows the word.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.parse
from collections.abc import Callable
from typing import Any

from .desk import Refused
from .exchange import NoAnswer, http

CLIENT_ID = ""
HELPER = ""                         # https address of wick/connect/worker.mjs
AUTHORIZE = "https://app.alpaca.markets/oauth/authorize"
SIGNED_IN = "alpaca-sign-in"        # stands where the key would be. The secret beside it is the token
WAIT_S = 600


class SignIn:
    def __init__(self, client_id: str = "", helper: str = "", send: Callable[..., tuple[int, bytes]] = http, clock: Callable[[], float] = time.monotonic):
        self.client_id, self.helper, self.send, self.clock = client_id or CLIENT_ID, (helper or HELPER).rstrip("/"), send, clock
        self.proof, self.state, self.until = "", "", 0.0

    @property
    def on(self) -> bool:
        return bool(self.client_id and self.helper.startswith("https://"))

    def begin(self, port: int) -> str:
        """The address of Alpaca's page. It always asks for the practice account."""
        if not self.on:
            raise Refused("Signing in is not available yet. Use a key")
        self.proof = secrets.token_urlsafe(48)
        self.state = base64.urlsafe_b64encode(hashlib.sha256(self.proof.encode()).digest()).decode().rstrip("=") + f".{port}"
        self.until = self.clock() + WAIT_S
        return AUTHORIZE + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": self.client_id, "redirect_uri": self.helper + "/alpaca/return", "state": self.state, "scope": "trading data", "env": "paper"})

    def finish(self, q: dict[str, str]) -> str:
        """The token, for the browser that comes back. Each start is good for one try."""
        proof, state, until = self.proof, self.state, self.until
        if not state or not secrets.compare_digest(q.get("state", "").encode(), state.encode()):
            raise Refused("This sign-in was not started here. Start it again in Wick")
        self.proof = self.state = ""
        if self.clock() > until:
            raise Refused("The sign-in took too long. Start it again in Wick")
        if not q.get("code") or not q.get("ticket"):
            raise Refused("Alpaca did not give access. Nothing was connected")
        try:
            code, raw = self.send("POST", self.helper + "/alpaca/token", {"Content-Type": "application/json"}, json.dumps({"code": q["code"], "state": state, "ticket": q["ticket"], "proof": proof}).encode())
            m: dict[str, Any] = json.loads(raw)
        except (NoAnswer, ValueError):
            raise Refused("No answer from Wick's sign-in address. Try again, or use a key") from None
        token = m.get("access_token")
        if code != 200 or not isinstance(token, str):
            raise Refused(str(m.get("error") or "The sign-in did not work")[:160])
        return token

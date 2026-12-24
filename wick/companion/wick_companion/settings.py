"""Where the records are kept, and the choices that Wick remembers."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from .bridge import MODELS


def home() -> Path:
    if v := os.environ.get("WICK_HOME"):
        return Path(v)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Wick"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Wick"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "wick"


class Settings:
    """Looks and habits only. Keys and account numbers have no place in this file."""
    KEYS = {"model": str, "level": int, "quiet": bool, "streaming": bool, "budget": int, "risk": str, "ai_veto": bool, "stock_key": bool, "auto": list, "held": bool, "account": str, "exchange": str, "real": dict, "demo": dict, "met": bool, "stay_on": bool,
            "terms": dict, "plus": list, "alerts_off": list, "alerts_phone": str, "ai_outside": bool, "ai_address": str}

    def __init__(self) -> None:
        self.path = home() / "settings.json"
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError):
            raw = {}
        self.v = {k: raw[k] for k, t in self.KEYS.items() if type(raw.get(k)) is t}
        if self.v.get("model") not in MODELS:
            self.v.pop("model", None)

    def save(self, k: str, v: Any) -> None:
        self.v[k] = v
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".new")
        tmp.write_text(json.dumps(self.v, indent=1))
        tmp.replace(self.path)

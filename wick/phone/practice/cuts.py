"""What make.py leaves out of the companion's files for the practice edition, file by file. One function for each file: feeds_py for feeds.py."""
from __future__ import annotations

from make import cut_page, cut_python, cut_script, swap


def app_py(t: str) -> str:
    t = swap(t, '            if m.get("action") == "connect":\n                self.ask_platform(m)\n')
    t = swap(t, '("real money" if d is self.live else "simulated money")', '"simulated money"')
    t = swap(t, 'raise Refused(f"{self.bot.name} holds real money positions and must keep watching them. Sell them first")', 'raise Refused("Sell first")')
    t = swap(t, 'make: Any = lambda x, key, secret: PLATFORMS[x](key, secret)', 'make: Any = None')
    t = swap(t, "[shown(x) for x in PLATFORMS]", "[]")
    return cut_python(t, methods=("shown", "ask_platform", "_connect", "signed_in", "_disconnect", "_reopen", "_free_to_change", "_try_first", "_start_live", "_rehearse"), functions=("serve",),
                      actions=("without_robot", "rehearse", "account", "connect", "sign_in", "disconnect", "first_trade", "live_start", "live_stop", "settle", "plus_code", "alert_phone", "ai_outside", "ask_ai", "light", "save_report", "quit"))


def alerts_py(t: str) -> str:
    t = swap(t, 'kind = "Real money." if desk.mode == "LIVE" else "Practice."', 'kind = "Practice."')
    t = swap(t, 'real = "real money" if d.mode == "LIVE" else "practice"', 'real = "practice"')
    return swap(t, ', "trouble": "Trouble at a connected platform"')


def phone_py(t: str) -> str:
    return swap(t, 'real = "Real money" if d.mode == "LIVE" else "Practice"', 'real = "Practice"')


def reports_py(t: str) -> str:
    return swap(t, '{"live": "Real money", "demo": "Practice at your platform", "practice": "Wick\'s practice account"}', '{"practice": "Practice account"}')


def terms_py(t: str) -> str:
    return swap(t, 'VERSION = "1.1"', 'VERSION = "practice 1.0"')


def index_html(t: str) -> str:
    a, b = t.index('  <nav class="tabs"'), t.index('  <div class="run">')
    return t[:a] + t[b:]

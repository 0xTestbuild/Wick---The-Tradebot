"""What make.py leaves out of the companion's files for the practice edition, file by file. One function for each file: feeds_py for feeds.py.

Two bots are in it, because only their markets have a price source whose terms allow this app: Nightveil with currencies and Tux Terminal with
coins. Keycap Cat and Vault Drake need bars of four hours, Raster and Shiftforge need shares or a broker.
"""
from __future__ import annotations

import re

from make import Changed, cut_page, cut_python, cut_script, line, swap

BOTS = ("nightveil", "tux")
TUX = ('"Buys when a day closes near its low while the price is above its 200 day average, and sells when a day closes near its high.", "SHORT", "#f5b820",\n'
       '        0, "This form, for coins alone, has no test on past prices. Similar rules for coins gained in some years and lost in others.", above200=True),')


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


def bots_py(t: str) -> str:
    t = line(t, "SIMPLE = ")
    head, rest = t.split("BOTS = {", 1)
    body, tail = rest.split("\n)}\n", 1)
    first, *bots = re.split(r'\n(?=    Bot\(")', body)
    kept = {m[1]: b for b in bots if (m := re.match(r'    Bot\("(\w+)"', b)) and m[1] in BOTS}
    if set(kept) != set(BOTS):
        raise Changed("make.py: bots.py lists its bots in another way")
    kept["tux"] = swap(kept["tux"], "(*CRYPTO, *FUNDS)", "CRYPTO").split("\n")[0] + "\n        " + TUX
    return head + "BOTS = {" + "\n".join([first, *(kept[k] for k in BOTS)]) + "\n)}\n" + tail


def feeds_py(t: str) -> str:
    t = line(t, "ALPACA = ")
    t = line(t, '    "stock": {')
    t = swap(t, 'OFF = {"stock", "4h"}', "OFF = set()")
    t = swap(t, 'SOON = "Prices coming back soon"', 'SOON = ""')
    t = swap(t, " if k == \"crypto\" else self._alpaca(what, syms)")
    t = swap(t, '"Alpaca did not accept the key. Check it under Connections." if k == "stock" and e.code in (401, 403) else ')
    return cut_python(t, methods=("_headers", "_alpaca"), functions=("alpaca_head",))


def phone_py(t: str) -> str:
    return swap(t, 'real = "Real money" if d.mode == "LIVE" else "Practice"', 'real = "Practice"')


def practice_py(t: str) -> str:
    return swap(t, "Connect your OANDA account, practice or real, to trade currencies", "No prices for this market")


def reports_py(t: str) -> str:
    return swap(t, '{"live": "Real money", "demo": "Practice at your platform", "practice": "Wick\'s practice account"}', '{"practice": "Practice account"}')


def rules_py(t: str) -> str:
    t = line(t, '    if name == "connors":')
    t = line(t, '        return f"jesse\'s rule')
    return line(t, '    return f"freqtrade\'s rule', '    raise ValueError(name)')


def terms_py(t: str) -> str:
    return swap(t, 'VERSION = "1.1"', 'VERSION = "practice 1.0"')


def index_html(t: str) -> str:
    a, b = t.index('  <nav class="tabs"'), t.index('  <div class="run">')
    return t[:a] + t[b:]


HELP = '''  "Help": () => [h1("Help"), el("section", { class: "panel" }, el("h2", {}, "First steps"), el("ol", { class: "steps" }, ["Choose who trades. You can change the bot under Bots, and Trade for me or Ask me first at the end of Home.", "With Trade for me the bot starts at once and goes on after every start until you press Pause.", "With Ask me first, read the bottom line. If new trades are paused, press Resume. At BUY NOW, open the exact order and hold the button until the bar is full.", "Watch the trade under Trades. The stop and the planned end work by themselves whenever Wick looks at the market."].map((x) => el("li", {}, x)))),
    el("section", { class: "panel" }, el("h2", {}, "Good to know"), [["Is any of this money real?", "No. The prices are real, the money is not. Wick has no connection to a bank, a broker or an exchange, and you can't pay in or out."],
      ["What do the words mean?", "BUY NOW: the rule and your limits agree, and the AI check too if you let it stop trades. HOLD: the bot owns it and the reason still holds. SELL: the stop, the rule or the planned date ends the trade. WAIT: no reason to buy. PAUSE: a loss limit is active, or the price is missing or old."],
      ["How sure is the bot?", "It counts what the same rule did on the same market before, after costs. Medium needs at least 20 trades and a gain that is larger than luck often gives. Everything else is low. There is no high."],
      ["Why does the bot not trade?", "Its rule waits for a certain situation, and it looks only at finished days. Many days have no trade. The reason for each market is on the Home page."],
      ["The price rose and I still lost. Why?", "As with a real broker, buying and selling costs fees and the gap between both prices. A small rise can be less than that."],
      ["What happens while the app is closed?", "Wick looks at the market when iOS allows it, see More, Phone. Stops are checked only when it looks."],
      ["Does practice show what would happen with my own money?", "Not exactly. Orders in a real market can fill at worse prices, and fees differ. Most short-term traders lose money."],
      ["Which strategies are inside?", "Two known ideas: buying after a short, sharp dip, and buying when a day closes near its low, both only above the average of the last 200 days."]].map(([q, a]) => [el("b", {}, q), el("p", {}, a)])),
    el("section", { class: "panel" }, el("h2", {}, "Terms, privacy and licences"), el("p", {}, `You accepted version ${s.terms.version} of the Terms of Use on ${day(s.terms.at)}.`), el("details", {}, el("summary", {}, "Read the terms"), termsText()),
      el("details", {}, el("summary", {}, "Privacy policy"), textOf(PRIVACY.parts)),
      el("details", {}, el("summary", {}, "Open source licences"), el("ul", { class: "steps" }, LICENCES.map(([a, b, c]) => el("li", {}, el("a", { href: c, target: "_blank", rel: "noreferrer" }, a), `, ${b}`))))),
    el("p", { class: "dim" }, `Wick ${s.version}. A simulation, not investment advice.`)],
'''


def app_js(t: str) -> str:
    t = line(t, "const SECTIONS = ", 'const SECTIONS = ["Overview", "Market", "Trades", "Bots", "More"];')
    t = line(t, "const MORE = ", 'const MORE = { Phone: "Background, notifications, streaming mode", Reports: "Your month, trade by trade", Alerts: "What Wick tells you by itself", Risk: "Safe, Balanced or Aggressive", "AI check": "A small model on this phone checks every idea", Help: "First steps, answers, privacy" };')
    for page in ("Wick Plus", "Robot", "Connections", "Help"):
        t = cut_page(t, page)
    t = swap(t, '\n};\n\nconst day = ', "\n" + HELP + "};\n\nconst day = ")
    t = cut_script(t, ("TONES", "second", "todo", "SOON", "soon", "waits", "needPlus", "LICENCES", "field", "FIRST", "limits", "typed", "KIND", "HOW", "at", "connect", "firstTrade", "live", "rehearsal", "off", "real", "often"))
    t = line(t, "// The second opinion")
    t = line(t, "// The practice platforms")
    t = line(t, "// Markets without prices")
    t = line(t, "// Is the bot on duty without")
    t = line(t, "// One way to connect")
    t = line(t, 'let place = "";')
    t = swap(t, "!off(m.kind) && el(", "el(")
    t = swap(t, ".filter((m) => !off(m.kind))")
    t = swap(t, "// Before anything else. Until", '''const textOf = (x) => el("div", { class: "terms", tabindex: 0 }, x.map(([t, ...ps]) => [el("h2", {}, t), ps.map((p) => el("p", {}, p))]));
const LICENCES = [["Python", "Python Software Foundation License", "https://docs.python.org/3/license.html"], ["NumPy", "BSD 3-Clause", "https://github.com/numpy/numpy/blob/main/LICENSE.txt"], ["tzdata", "Apache License 2.0", "https://github.com/python/tzdata"],
  ["certifi", "Mozilla Public License 2.0", "https://github.com/certifi/python-certifi"], ["Python Apple Support", "MIT License", "https://github.com/beeware/Python-Apple-support"]];
// Before anything else. Until''')
    # buying
    t = swap(t, 'buttons && second(m.symbol, w !== "BUY NOW"), ')
    t = swap(t, ", m.rule && second(m.symbol)]", "]")
    t = line(t, '    el("p", { class: "dim" }, real() ? "Stops rest', '    el("p", { class: "dim" }, "Wick also trades while the app is closed, whenever iOS lets it, see More, Phone. In both, sales by the stop, the strategy or the planned date need no approval.")];')
    t = swap(t, 'el("span", { class: "tag" }, real() ? "Real money" : s.account === "rehearsal" ? "Rehearsal, simulated broker" : "Practice, pretend money")', 'el("span", { class: "tag" }, "Practice, pretend money")')
    t = swap(t, '      el("div", { id: "second" }), ', "      ")
    t = line(t, '  $("#second").replaceChildren')
    # bots
    t = line(t, '      el("b", {}, b.name), el("p", {}, b.line), el("p", { class: "dim" }, b.rule_text)', '      el("b", {}, b.name), el("p", {}, b.line), el("p", { class: "dim" }, b.rule_text), el("p", { class: "dim" }, b.tested), el("p", {}, el("span", { class: "tag" }, b.auto ? "Trades for you" : "Asks you first")), el("small", {}, b.symbols.map(name).join(", ")))));')
    t = line(t, "const LINES = ", 'const LINES = { Overview: "M3 11 12 4l9 7v9h-6v-6H9v6H3z", Market: "M3 17l6-6 4 4 8-9M21 6v5M21 6h-5", Trades: "M4 8h14l-4-4M20 16H6l4 4", Bots: "M12 3v4M5 7h14v12H5zM9 12v2M15 12v2", More: "M5 12h.01M12 12h.01M19 12h.01" };')
    t = line(t, "// The first start: ", "// The first start: one choice, then the bot works with pretend money.")
    t = swap(t, "picked ||= waits() ? s.bots.find((b) => b.on).key : s.bot.key", "picked ||= s.bot.key")
    t = swap(t, "You can switch at any time, and connect your own account when you want real money.", "Nothing here can cost you a cent. You can switch at any time.")
    t = line(t, '    el("div", { class: "cards" }, s.bots.map((b) => el("button", { class: "pick", disabled:', '    el("div", { class: "cards" }, s.bots.map((b) => el("button", { class: "pick", "aria-pressed": String(b.key === picked), onclick: () => { picked = b.key; welcome(true); } }, el("span", { class: "head" }, eyes(b.key, b.accent), el("b", {}, b.name)), el("p", {}, b.line), el("small", {}, WHAT[b.key] + ".")))),')
    t = line(t, "const WHAT = ", 'const WHAT = { nightveil: "Currencies, with the daily rates of the European Central Bank", tux: "Ten coins, such as Bitcoin and Ether" };')
    # pages
    t = swap(t, 'Leave streaming mode under " + (PHONE ? "More, Phone." : "Robot.")', 'Leave streaming mode under More, Phone."')
    t = line(t, "    return [h1(real() ? `Real money at", '    return [h1("Practice account", s.account_note),')
    t = line(t, "      s.live.missing.map(")
    t = line(t, "      waits() && el(")
    t = line(t, '      s.account === "practice" && todo(),')
    t = line(t, '      !ideas.length && el("p", { class: "dim" }, waits()', '      !ideas.length && el("p", { class: "dim" }, "Many days have no trade."), !ideas.length && !s.holdings.length && el("p", {}, el("button", { onclick: () => go("Market") }, "Try a trade now with my own pick")),')
    t = line(t, '      el("p", {}, "It learns from past prices only. It reads no news', '      el("p", {}, "It learns from past prices only, on this phone. It reads no news, and no chatbot decides anything here."))],')
    t = swap(t, 'h1("Reports", "Each month: what every account did, and why each trade was opened and closed."), needPlus()', 'h1("Reports")')
    t = line(t, '      !PHONE && btn("Save the journal', "      ];")
    t = line(t, '    !PHONE && !s.streaming && el("section", { class: "panel" }, el("h2", {}, "On your phone too")')
    t = line(t, '        el("p", {}, el("small", {}, "Whoever knows this name')
    t = line(t, '      : [el("p", {}, "Through the free app ntfy')
    t = swap(t, ', k.plus && !s.plus.on && el("small", {}, " (Wick Plus)")')
    t = line(t, '    el("p", { class: "dim" }, "Stops at a connected platform', '    el("p", { class: "dim" }, "Stops are checked only when Wick looks at the market.")],')
    t = swap(t, "keep an iPhone or iPad plugged in with", "keep the iPhone plugged in with")
    t = swap(t, "allow it unrestricted battery use", "allow it to work in the background")
    # the frame
    t = line(t, '  for (const t of ["practice", "live"]) $("#tab-" + t).setAttribute')
    t = line(t, 'for (const t of ["practice", "live"]) $("#tab-" + t).addEventListener')
    t = swap(t, 'waits() ? "Waiting for prices" : ')
    t = swap(t, 'PHONE ? { Overview: "Home", Connections: "Accounts" }[x] || x : x', 'x === "Overview" ? "Home" : x')
    t = line(t, "  const bars = [", '  const bars = [s.fallen && !s.streaming ? el("div", { class: "bar" }, el("span", {}, "The account fell to your fall stop. New trades wait."), btn("I have seen this, continue", { action: "go_on" })) : null];')
    t = swap(t, 'tab === "live" ? live() : pages[part]()', "pages[part]()")
    return re.sub(r"^\s*//.*\n", "", t, flags=re.M)              # notes for programmers

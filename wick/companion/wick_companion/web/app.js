"use strict";
const token = location.hash.slice(1), $ = (s) => document.querySelector(s);
const SECTIONS = ["Overview", "Market", "Trades", "AI check", "Risk", "Robot", "Connections", "Help"];
let s = null, tab = "practice", part = "Overview", shown = "", noteTimer = 0, busy = false;

// Text from the companion is always set as text, never as markup.
function el(tag, attrs, ...kids) {
  const e = document.createElementNS(["svg", "path", "rect"].includes(tag) ? "http://www.w3.org/2000/svg" : "http://www.w3.org/1999/xhtml", tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of kids.flat(9)) if (c != null && c !== false) e.append(c);
  return e;
}
const h1 = (t, sub) => [el("h1", {}, t), sub && el("p", { class: "dim" }, sub)];
const usd = (x, sign) => { const v = Number(x), a = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); return (v < 0 && a !== "0.00" ? "-" : sign && v > 0 ? "+" : "") + "$" + a; };
const dot = (t) => (t.endsWith(".") ? t : t + ".");
const pct = (x, d = 1) => (100 * x).toFixed(d) + "%";
const tone = (x) => (Number(x) > 0.004 ? "good" : Number(x) < -0.004 ? "bad" : "");
const name = (y) => s.names[y] || y;
const clock = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const facts = (o) => el("dl", { class: "facts" }, Object.entries(o).map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));

function note(t, bad) { const n = $("#note"); n.textContent = t || ""; clearTimeout(noteTimer); if (t) noteTimer = setTimeout(() => (n.textContent = ""), bad ? 9000 : 5000); }
async function act(m) {
  if (busy) return false;
  busy = true;
  try {
    const r = await fetch("/api/do", { method: "POST", headers: { "Content-Type": "application/json", "X-Wick": token }, body: JSON.stringify(m) });
    const a = await r.json();
    note(a.error || a.text, !!a.error);
    await load(true);
    return !a.error;
  } catch { note("The companion does not answer. Is it still running?", true); return false; } finally { busy = false; }
}
const btn = (t, m, cls) => el("button", { class: cls, onclick: () => act(typeof m === "function" ? m() : m) }, t);

const short = (x) => x.toLocaleString("en-US", { maximumFractionDigits: x >= 100 ? 0 : x >= 10 ? 2 : 4 });
function chart(points, label) {
  if (!points || points.length < 2) return el("p", { class: "dim" }, "No history yet.");
  const v = points.map((p) => p[1]), lo = Math.min(...v), hi = Math.max(...v), r = hi - lo || 1;
  const d = v.map((y, i) => (i ? "L" : "M") + (i / (v.length - 1) * 600).toFixed(1) + " " + (145 - (y - lo) / r * 140).toFixed(1)).join("");
  return [el("svg", { class: "chart", viewBox: "0 0 600 150", preserveAspectRatio: "none", role: "img", "aria-label": label }, el("path", { d })),
    el("div", { class: "ends" }, el("span", {}, points[0][0].slice(0, 10)), el("span", {}, "Low " + short(lo) + ", high " + short(hi)), el("span", {}, points[points.length - 1][0].slice(0, 10)))];
}
const source = (m) => el("small", {}, "Source: ", el("a", { href: m.source.url, target: "_blank", rel: "noreferrer" }, m.source.name), m.at ? ". Price of " + clock(m.at) + "." : ".");

const sure = (m) => m.record && el("p", { class: "dim" }, el("b", {}, `${m.advice.word === "BUY NOW" ? "How sure" : "How sure when it says buy"}: ${m.record.sure.toLowerCase()}. `), m.record.text + ". Past trades do not promise the next one.");
function bottom(m, buttons) {
  const w = m.advice.word, held = w === "HOLD" || w === "SELL";
  return [el("div", { class: "word " + { "BUY NOW": "good", SELL: "bad", PAUSE: "warn" }[w] }, w), el("p", {}, dot(m.advice.why)), sure(m),
    m.price != null && m.cost != null && el("p", { class: "dim" }, `Buying and selling once costs about ${pct(m.cost, 2)}.`), source(m),
    buttons && w === "BUY NOW" && s.paused && el("p", {}, "New trades are paused. Press Resume first."),
    buttons && w === "BUY NOW" && btn("See the exact order", { action: "look", symbol: m.symbol }, "primary"), buttons && held && btn("Sell", { action: "sell", symbol: m.symbol })];
}

// A button that has to be held, for steps that cost money.
function hold(text, m, off) {
  const go = el("button", { class: "hold primary", disabled: !!off }, el("i"), el("span", {}, text));
  let t = 0;
  const down = (e) => { if (go.disabled || t || (e.type === "keydown" && (e.repeat || ![" ", "Enter"].includes(e.key)))) return; e.preventDefault(); go.classList.add("on"); t = setTimeout(() => { t = 0; go.classList.remove("on"); go.disabled = true; act(m()).then((ok) => { if (!ok) go.disabled = false; }); }, 1200); };
  const up = () => { clearTimeout(t); t = 0; go.classList.remove("on"); };
  for (const x of ["pointerdown", "keydown"]) go.addEventListener(x, down);
  for (const x of ["pointerup", "pointerleave", "pointercancel", "keyup", "blur"]) go.addEventListener(x, up);
  return go;
}
const real = () => s.account === "live";
// Who presses the button for a purchase. One press, remembered for each bot, and separately for real money.
function choice() {
  const b = s.bot.name, pick = (on, title, text) => el("button", { class: "pick", "aria-pressed": String(s.auto === on), onclick: () => (s.auto !== on || (on && s.paused)) && act({ action: "auto", on }) }, el("b", {}, title), el("p", {}, text));
  return [el("h2", {}, `How ${b} trades`), el("div", { class: "cards" },
    pick(true, "Trade for me", `${b} buys and sells by itself within your risk limits. It never asks, and goes on by itself after a restart.` + (s.auto && s.paused ? " You have paused it. Press here or Resume to go on." : ""))),
    pick(false, "Ask me first", `${b} recommends a trade with its reason, stop and cost. Nothing is bought until you approve it.`)),
    el("p", { class: "dim" }, real() ? "Stops rest at your exchange, so they also work while this computer is off. Other sales need Wick to run." : "Trades happen while Wick runs. In both, sales by the stop, the strategy or the planned date need no approval.")];
}

const pages = {
  "Overview": () => {
    if (s.streaming) return h1("On stream", "Money is hidden and approvals are locked. Leave streaming mode under Robot.");
    const v = s.value, gain = v == null ? null : v - s.budget, ideas = s.plans.filter((p) => p.ready), rank = ["SELL", "BUY NOW", "HOLD"], quiet = {},
      now = s.markets.filter((m) => rank.includes(m.advice.word)).sort((a, b) => rank.indexOf(a.advice.word) - rank.indexOf(b.advice.word));
    for (const m of s.markets) if (!rank.includes(m.advice.word)) ((quiet[m.advice.word] ??= {})[m.advice.why] ??= []).push(name(m.symbol));
    return [h1(real() ? `Real money at ${s.account_name}` : s.account === "rehearsal" ? "Live rehearsal" : "Practice account", real() ? "Your own account, within your limits." : s.account === "rehearsal" ? "Simulated broker. No real order can leave." : "Real market prices, pretend money."),
      choice(), el("h2", {}, "Your account"),
      el("section", { class: "panel" }, el("div", { class: "row" }, el("div", { class: "grow" }, el("small", {}, "Account value"), el("div", { class: "big" }, v == null ? "Waiting for prices" : usd(v)),
        v != null && el("div", { class: tone(gain) }, `${usd(gain, true)} since the start, after fees`)), el("div", { class: "grow" }, s.values.length > 1 ? chart(s.values, "Account value over time") : el("p", { class: "dim" }, "Your value curve starts here. It gets a point every hour while the companion runs."))),
        facts({ "Started with": usd(s.budget), "Free cash": usd(s.cash), "Risk level": s.levels[s.risk].name, "New trades": !s.auto ? "You approve each one" : s.paused ? "Automatic, paused" : "Automatic" })),
      el("h2", {}, "Bottom line"), now.length ? el("div", { class: "cards" }, now.map((m) => el("section", { class: "panel" }, el("b", {}, name(m.symbol)), bottom(m, true)))) : null,
      Object.entries(quiet).map(([w, whys]) => el("section", { class: "panel" }, el("div", { class: "word" + (w === "PAUSE" ? " warn" : "") }, w), Object.entries(whys).map(([why, who]) => el("p", {}, el("b", {}, dot(why) + " "), who.join(", "))))),
      !ideas.length && el("p", { class: "dim" }, `${s.bot.name} made about ${s.bot.week < 1 ? "one trade" : Math.round(s.bot.week) + " trades"} a week in our test. Some weeks have none. Want to try a trade today? Choose your own under Market.`),
      el("h2", {}, "You own"), holdings(),
      s.finished.length ? [el("h2", {}, "Last result"), result(s.finished[0])] : null];
  },
  "Market": () => [h1("Market", `The markets that ${s.bot.name} watches, with real prices.`), el("div", { class: "cards" }, s.markets.map((m) => el("section", { class: "panel" },
    el("div", { class: "row" }, el("b", { class: "grow" }, name(m.symbol)), m.change != null && el("span", { class: tone(m.change * 100) }, (m.change > 0 ? "Up " : m.change < 0 ? "Down " : "") + pct(Math.abs(m.change), 2))),
    el("div", { class: "big" }, m.price ? (m.kind === "fx" ? "$" + m.price : "$" + Number(m.price).toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 })) : "No price"),
    m.problem && el("p", { class: "warn" }, m.problem), chart(m.chart, name(m.symbol) + ", last 120 days"),
    !s.streaming && [el("p", {}, el("b", {}, m.advice.word + ". "), dot(m.advice.why) + " ", m.rule && el("span", { class: "dim" }, m.rule.text)), sure(m)], source(m), m.assumed && el("p", {}, el("small", {}, m.assumed + ".")),
    !s.streaming && el("div", { class: "row" }, el("button", { onclick: () => act({ action: "look", symbol: m.symbol, own: true }), disabled: !!m.problem || !m.rule }, "Buy as my own pick")))))],
  "Trades": () => s.streaming ? pages.Overview() : [h1("Trades"), el("h2", {}, "Open"), holdings(), el("h2", {}, "Finished"), s.finished.length ? s.finished.map(result) : el("p", { class: "dim" }, "None yet."),
    el("h2", {}, "All orders"), s.orders.length ? el("div", { class: "scroll" }, el("table", {}, el("tr", {}, ["Time", "Order", "Amount", "Filled", "State", "Reason"].map((x) => el("th", {}, x))), s.orders.map((o) => {
      const b = o.body ? JSON.parse(o.body) : {};
      return el("tr", {}, el("td", {}, o.at ? clock(o.at) : ""), el("td", {}, (o.side === "BUY" ? "Buy " : "Sell ") + name(o.symbol)), el("td", {}, o.qty), el("td", {}, o.filled), el("td", {}, word(o.state)), el("td", { class: "wrap" }, o.reason || b.why || ""));
    }))) : el("p", { class: "dim" }, "None yet."), el("h2", {}, "Log"), el("ul", { class: "steps" }, s.events.slice(0, 30).map((e) => el("li", {}, el("small", {}, clock(e.at) + " "), e.text)))],
  "AI check": () => [h1("AI check", "A small machine learning model on this computer. It gives a second opinion on every idea."),
    el("section", { class: "panel" }, el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.ai_veto, onchange: (e) => act({ action: "ai_veto", on: e.target.checked }) }), el("span", {}, el("b", {}, "Let the AI stop new trades"), el("br"), el("span", { class: "dim" }, "Off at first, because it made results slightly worse in our test. When it is on, it says no if it expects a fall larger than the cost of buying and selling. It can't start a trade, make one bigger, or touch a sale.")))),
    el("div", { class: "cards" }, s.markets.map((m) => el("section", { class: "panel" }, el("b", {}, name(m.symbol)), !m.ai ? el("p", { class: "dim" }, m.problem || "Waiting for data, or hidden on stream.") : !m.ai.ready ? el("p", {}, m.ai.text + ".") : [
      el("p", {}, el("span", { class: "tag " + (m.ai.veto ? "bad" : "good") }, m.ai.veto ? "Says no" : "No objection")),
      facts({ "Forecast, next day": (m.ai.forecast > 0 ? "+" : "") + pct(m.ai.forecast, 2), "Average miss": pct(m.ai.error, 2), "Miss of no change": pct(m.ai.naive, 2), "Right direction": pct(m.ai.hits, 0) }), el("p", {}, m.ai.text + ".")]))),
    el("section", { class: "panel" }, el("h2", {}, "How to read the score"), el("p", {}, "The model is tested on the last 250 days as if they were the future. Its average miss is compared with the simplest guess: the price stays the same. If the misses are nearly equal, the model knows little about that market. That is common, because daily prices are very hard to forecast."),
      el("p", {}, "It learns from past prices only. It reads no news, and no chatbot decides anything here."))],
  "Risk": () => [h1("Risk", "One choice for all new trades. Open trades keep their stop."),
    el("div", { class: "cards" }, Object.entries(s.levels).map(([k, l]) => el("button", { class: "pick", "aria-pressed": String(s.risk === k), onclick: () => act({ action: "risk", level: k }) }, el("b", {}, l.name), el("p", {}, l.text),
      facts({ "Lost if a stop is hit": "up to " + pct(l.risk), "Largest position": pct(l.position * s.bot.part, 0), "Daily loss stop": pct(l.daily, 0), "Fall stop": pct(l.fall, 0) })))),
    el("p", { class: "dim" }, "All parts are parts of your account value. After a daily loss stop, new trades wait 24 hours. After a fall stop they wait until you continue. A price can jump over a stop, so a loss can be larger than planned. Wick never borrows money and never sells what it does not own."),
    !s.streaming && s.account === "practice" && el("section", { class: "panel" }, el("h2", {}, "Start practice again"), el("p", {}, "Sets a new amount of pretend money. The old records are kept in a folder."), el("label", {}, "Pretend money in dollars", el("input", { id: "budget", type: "number", min: 10, max: 100000, value: s.budget })), btn("Start again", () => ({ action: "reset", budget: $("#budget").value })))],
  "Robot": () => [h1("Robot", s.robot.text), !s.robot.linked && s.robot.shell && el("div", { class: "bar" }, el("span", {}, "The robot is not connected. New trades stay paused."), btn("Use without robot", { action: "without_robot" })),
    el("section", { class: "panel" }, el("label", {}, `Brightness ${s.level} of 10`, el("input", { type: "range", min: 1, max: 10, value: s.level, onchange: (e) => act({ action: "light", level: Number(e.target.value) }) })),
      el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.quiet, onchange: (e) => act({ action: "quiet", on: e.target.checked }) }), el("span", {}, "Quiet lights: dim and without blinking")),
      el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.streaming, onchange: (e) => act({ action: "streaming", on: e.target.checked }) }), el("span", {}, "Streaming mode: hides money on the robot and in this window, and locks approvals"))),
    el("h2", {}, "Who is on duty"), el("p", { class: "dim" }, "Each bot has its own practice account and its own choice between Ask me first and Trade for me, set under Overview. One bot is on duty at a time."), el("div", { class: "cards" }, s.bots.map((b) => el("button", { class: "pick", "aria-pressed": String(b.key === s.bot.key), onclick: () => b.key !== s.bot.key && act({ action: "bot", key: b.key }) },
      el("b", {}, b.name), el("p", {}, b.line), el("p", { class: "dim" }, b.rule_text), el("p", { class: "dim" }, `About ${b.week} trades a week in the 2026 test. ${b.tested}`), el("p", {}, el("span", { class: "tag" }, b.auto ? "Trades for you" : "Asks you first")), el("small", {}, b.symbols.map(name).join(", ")))))],
  "Connections": () => [h1("Connections", "Where the prices come from."), el("div", { class: "cards" }, Object.entries(s.sources).map(([k, x]) => el("section", { class: "panel" }, el("b", {}, { fx: "Currencies", crypto: "Crypto", stock: "Stocks" }[k]),
      el("p", {}, el("a", { href: x.url, target: "_blank", rel: "noreferrer" }, x.name)), el("p", { class: "dim" }, x.note), s.problems[k] && el("p", { class: "warn" }, s.problems[k])))),
    !s.streaming && el("section", { class: "panel" }, el("h2", {}, "Alpaca paper account for stock prices"), s.stock_key ? [el("p", {}, "A key is saved in this computer's key store."), btn("Remove the key", { action: "forget_key" })] : [
      el("p", {}, "Create a free account at ", el("a", { href: "https://alpaca.markets/", target: "_blank", rel: "noreferrer" }, "alpaca.markets"), ", open the paper account and create a key there. Wick uses it to read prices only."),
      el("label", {}, "Key (starts with PK)", el("input", { id: "akey", autocomplete: "off", spellcheck: "false" })), el("label", {}, "Secret", el("input", { id: "asecret", type: "password", autocomplete: "off" })),
      btn("Save in this computer's key store", () => ({ action: "stock_key", key: $("#akey").value, secret: $("#asecret").value }), "primary"), el("p", {}, el("small", {}, "Never enter the key of an account with real money. This release refuses it."))])],
  "Help": () => [h1("Help"), el("section", { class: "panel" }, el("h2", {}, "First steps"), el("ol", { class: "steps" }, ["Under Overview, choose Trade for me or Ask me first.", "With Trade for me the bot starts at once and goes on after every start until you press Pause.", "With Ask me first, press Resume and read the bottom line. At BUY NOW, open the exact order and hold the button until the bar is full. On the robot, hold the dial.", "Watch the trade under Trades. The stop and the planned end work by themselves while the companion runs."].map((x) => el("li", {}, x)))),
    el("section", { class: "panel" }, el("h2", {}, "Good to know"), [["What do the words mean?", "BUY NOW: the rule and your limits agree, and the AI check too if you let it stop trades. HOLD: you own it and the reason still holds. SELL: the stop, the rule or the planned date ends the trade. WAIT: no reason to buy. PAUSE: a loss limit is active, or the price is missing or old. With Ask me first you decide about each purchase, with Trade for me the bot buys by itself. Sales by the stop or the rule happen by themselves."],
      ["How sure is the bot?", "It counts what the same rule did on the same market before, after costs. Medium needs at least 20 trades and a gain that is larger than luck often gives. Everything else is low. There is no high."],
      ["Why does the bot not trade?", "Its rules wait for a certain situation, and they look only at finished bars of a day or four hours. Under Robot you see how often each bot traded in the test. The reason for each market is on the Overview page."],
      ["The price rose and I still lost money. Why?", "Buying and selling costs fees and the gap between both prices. A small rise can be less than that."],
      ["What happens when the companion is closed?", "Nothing is bought, and practice stops are not watched. With real money, the stop of every open trade rests at your exchange and also works while the computer is off. After the next start Wick checks all open trades first."],
      ["Does practice show what would happen with real money?", "Not exactly. Real orders can fill at worse prices, and fees differ by broker."],
      ["Can this make money?", "It can lose money too, and most short-term traders do. In our own tests, no bot that gained did better than simply holding the same markets, but most fell less on the way. On currencies every active rule lost money, and in 2026 the crypto bots lost too. The results are public in wick/docs/ACTIVITY.md."], ["Which strategies are inside?", "Known ideas such as Connors RSI2 and price breakouts, and two rules of popular open source bots that passed our test: RSI2 of jesse (MIT licence) and Simple of freqtrade (GPL-3.0). Those projects have not checked or endorsed Wick. Sources: wick/docs/ACTIVITY.md."], ["Is Wick open source?", "The software is: GPL-3.0, so anyone can read, change and share it. The robot designs are public too, but not for resale: github.com/0xTestbuild/Wick---The-Tradebot"]].map(([q, a]) => [el("b", {}, q), el("p", {}, a)])),
    el("section", { class: "panel" }, el("h2", {}, "Close Wick"), el("p", {}, "Closing this tab leaves Wick running, so stops stay watched. This button ends it."), btn("Close Wick", { action: "quit" })),
    el("p", { class: "dim" }, `Wick companion ${s.version}. This is not investment advice.`)],
};

const field = (id, text, more) => el("label", {}, text, el("input", { id, autocomplete: "off", ...more }));
const FIRST = [["order", "Most for one trade", 25], ["day", "Most for all new trades of a day", 50], ["total", "Money for this bot in total", 100], ["loss", "Loss in a day that stops new trades", 10]];
const limits = (have) => FIRST.map(([k, t, v]) => field("l-" + k, t + ", in dollars", { type: "number", min: 1, value: have ? have[k] : v }));
const typed = () => Object.fromEntries(FIRST.map(([k]) => [k, $("#l-" + k).value]));
let place = "";
function live() {
  const L = s.live, x = L.exchanges.find((e) => e.key === (place || L.exchange)), top = h1("Live account", "Real money in your own account. Wick never holds it.");
  if (s.streaming) return [top, el("p", {}, "Hidden on stream.")];
  const step = (n, title, done, ...kids) => el("section", { class: "panel" }, el("h2", {}, `${n}. ${title} `, done && el("span", { class: "tag good" }, "Done")), kids);
  if (!L.fits) return [top, el("section", { class: "panel" }, el("p", {}, `${s.bot.name}'s markets are in practice only for now. Vault Drake, Keycap Cat and Tux Terminal can trade coins with real money.`), el("button", { onclick: () => { tab = "practice"; part = "Robot"; draw(true); } }, "Choose another bot"))];
  if (L.on && !place) return [real() ? null : el("div", { class: "bar" }, el("span", {}, "Real money is ready. The buttons and the robot use practice now."), btn("Use real money", { action: "account", to: "live" }, "primary")),
    L.problem && el("div", { class: "bar" }, L.problem), L.limits.over && el("div", { class: "bar" }, el("span", {}, "Your limits ran out after 30 days, so new trades wait. Open trades are still watched. Set the limits again below.")),
    L.missing.map((y) => el("div", { class: "bar" }, el("span", {}, `Your account holds less ${name(y)} than Wick bought. Did you sell or move it?`), btn("Yes, take it off Wick's records", { action: "settle", symbol: y }))),
    real() ? pages.Overview() : top,
    el("section", { class: "panel" }, el("h2", {}, "Limits"), el("p", { class: "dim" }, `Valid until ${clock(L.limits.until)}. Also in force: your risk level under Risk.`), limits(L.limits), hold("Hold to save the limits", () => ({ action: "live_start", yes: true, ...typed() }))),
    el("section", { class: "panel" }, el("h2", {}, "Leave"), el("div", { class: "row" }, real() && btn("Back to practice", { action: "account", to: "practice" }), btn("Switch real money off", { action: "live_stop" }), btn("Remove the key", { action: "live_forget" })))];
  const T = L.trying;
  return [top, el("p", {}, "Three steps, then ", s.bot.name, " trades for you or asks you first, as you choose. You can lose what you put in."),
    step(1, "Connect your exchange", !!L.exchange && !place, L.exchange && !place ? [el("p", {}, `${x.name} is connected.`), el("button", { onclick: () => { place = L.exchange; draw(true); } }, "Change it")] : [
      el("div", { class: "cards" }, L.exchanges.map((e) => el("button", { class: "pick", "aria-pressed": String(place === e.key), onclick: () => { place = e.key; draw(true); } }, el("b", {}, e.name), el("p", {}, e.where + "."), el("p", { class: "dim" }, "Fee: " + e.fees + "."), el("p", { class: "dim" }, `Pays in ${e.quote}.`)))),
      place && x && [el("p", {}, "Open ", el("a", { href: x.keys_url, target: "_blank", rel: "noreferrer" }, `API management at ${x.name}`), ", create a key, allow reading and spot trading, and leave withdrawals off."),
        field("x-key", "Key", { spellcheck: "false" }), field("x-secret", "Secret", { type: "password" }),
        el("button", { class: "primary", onclick: async () => { const m = { action: "exchange_key", exchange: place, key: $("#x-key").value, secret: $("#x-secret").value }; if (await act(m)) { place = ""; draw(true); } } }, "Connect"), el("p", {}, el("small", {}, "The key stays in this computer's own key store."))]]),
    L.exchange && !place && step(2, "Make one small real trade", !!L.first, L.first ? el("p", {}, `Done on ${clock(L.first.at)}. Result ${usd(L.first.result, true)}.`) : [
      el("p", {}, `Wick buys the smallest amount of Bitcoin that ${x.name} allows, sets a stop, and sells it again. It takes about a minute and costs a few cents. Keep about $10 in ${x.quote} free there.`),
      T && el("ul", { class: "steps" }, T.lines.map((l) => el("li", {}, l))), T && !T.over ? el("p", { class: "dim" }, "Working.") : hold(T ? "Hold to try again" : "Hold to make the trade", () => ({ action: "first_trade", yes: true }))]),
    L.first && !place && step(3, "Set your limits", false, limits(null), el("p", {}, el("small", {}, `Highest possible: ${usd(s.live_max[0])} per trade, ${usd(s.live_max[1])} per day, ${usd(s.live_max[2])} in total. Trades under $10 are not made, because they could not always be sold.`)), hold("Hold to switch real money on", () => ({ action: "live_start", yes: true, ...typed() }))),
    !L.exchange && !place && rehearsal()];
}
function rehearsal() {
  const a = s.activation;
  return el("section", { class: "panel" }, el("h2", {}, "Or rehearse without an account"), a ? [el("p", {}, "The rehearsal runs on a simulated broker with real prices until " + clock(a.until) + "."), facts({ "Per trade": usd(a.order), "Per day": usd(a.day), "In total": usd(a.total), "Daily loss": usd(a.loss) }), el("p", {}),
      el("div", { class: "row" }, s.account === "rehearsal" ? [el("span", { class: "tag good" }, "The buttons and the robot use the rehearsal"), btn("Back to practice", { action: "account", to: "practice" })] : btn("Use the rehearsal", { action: "account", to: "rehearsal" }, "primary"), btn("End rehearsal", { action: "rehearse", stop: true })), s.account === "rehearsal" ? pages.Overview() : null]
    : [el("p", {}, "The same limits on a simulated broker."), limits(null), hold("Hold to start the rehearsal", () => ({ action: "rehearse", yes: true, ...typed() }))]);
}
const word = (x) => ({ PENDING: "Pending", PARTIAL: "Partly filled", FILLED: "Filled", REJECTED: "Rejected", UNKNOWN: "No reply yet", EXPIRED: "Not filled", RESTING: "Stop at the exchange" }[x] || x);
const holdings = () => s.holdings.length ? el("div", { class: "cards" }, s.holdings.map((h) => el("section", { class: "panel" }, el("b", {}, name(h.symbol)), el("div", { class: tone(h.estimate) }, usd(h.estimate, true) + " estimated if sold now"),
  facts({ "Amount": h.qty, "Bought at": h.entry, "Stop": h.stop, [s.bot.review && h.why !== "Your own pick" ? "Next review" : "Planned end"]: h.due }), h.extended && el("p", {}, `Extended once from ${h.first_due}. ${h.extended}.`), el("p", {}, el("small", {}, "Reason: " + h.why)), btn("Sell", { action: "sell", symbol: h.symbol })))) : el("p", { class: "dim" }, "Nothing right now.");
const result = (t) => { const up = t.sold > 0 && Number(t.sold) !== Number(t.bought) ? (Number(t.sold) > Number(t.bought) ? "The price rose " : "The price fell ") + pct(Math.abs(t.sold / t.bought - 1), 2) : "The price did not change", n = Number(t.net), a = Math.abs(n) < 0.005;
  return el("section", { class: "panel" }, el("b", {}, name(t.symbol)), el("p", {}, up + ". ", el("b", { class: tone(n) }, a ? "You broke even" : (n > 0 ? "You gained " : "You lost ") + usd(Math.abs(n))), ` after ${usd(t.fees)} in fees.`), el("small", {}, `Closed ${clock(t.at)}: ${t.reason}. Opened: ${t.opened_because}.`)); };

function order() {
  const d = $("#order"), o = s.offer;
  if (!o) { if (d.open) d.close(); d.dataset.id = ""; return; }
  if (d.dataset.id !== o.id && !d.querySelector(".hold.on")) {
    d.dataset.id = o.id;
    const wait = s.paused && o.opens;
    const go = hold(wait ? "Resume first" : "Hold to approve", () => ({ action: "approve", id: o.id, digest: o.digest }), wait);
    d.replaceChildren(el("span", { class: "tag" }, real() ? "Real money" : s.account === "rehearsal" ? "Rehearsal, simulated broker" : "Practice, pretend money"), el("h1", { id: "order-title" }, (o.side === "BUY" ? "Buy " : "Sell ") + name(o.symbol)),
      ...s.markets.filter((m) => m.symbol === o.symbol && o.opens).map((m) => el("p", {}, el("b", {}, `Bottom line: ${m.advice.word}. `), `${m.advice.why}. How sure: ${m.record ? m.record.sure.toLowerCase() : "low"}.`)),
      el("p", {}, o.text || o.why), facts({ "Amount": o.qty, "Order": "At market price", "Price now": o.price, "Fee": o.fee, [o.side === "BUY" ? "Total, estimated" : "You get, estimated"]: o.total, ...(o.stop ? { "Protective stop": o.stop } : {}) }),
      el("p", {}, el("small", { id: "left" })), go, el("p", {}), el("button", { class: "quietbtn", onclick: () => act({ action: "cancel" }) }, "Cancel"));
    if (!d.open) d.showModal();
  }
  $("#left").textContent = `New price in ${o.left} seconds. Not sent if the price moves more than 0.5%.`;
}
$("#order").addEventListener("cancel", (e) => { e.preventDefault(); act({ action: "cancel" }); });

function face(accent) {
  const f = { shiftforge: [[6, 5, 12, 3], [22, 5, 12, 3]], nightveil: [[8, 6, 9, 2], [10, 5, 5, 1], [23, 6, 9, 2], [25, 5, 5, 1]], tux: [[10, 3, 6, 8], [24, 3, 6, 8], [17, 11, 6, 2]], raster: [[9, 3, 5, 7], [26, 3, 5, 7], [16, 12, 8, 1]],
    keycap: [[8, 7, 2, 2], [10, 5, 4, 2], [14, 7, 2, 2], [24, 7, 2, 2], [26, 5, 4, 2], [30, 7, 2, 2], [19, 10, 2, 1]], drake: [[8, 4, 9, 6], [23, 4, 9, 6], [4, 1, 4, 3], [32, 1, 4, 3]] }[s.bot.key];
  return el("svg", { viewBox: "0 -3 40 20" }, f.map(([x, y, width, height]) => el("rect", { x, y, width, height, fill: accent })));
}
function draw(force) {
  document.documentElement.style.setProperty("--accent", matchMedia("(prefers-color-scheme:light)").matches ? { shiftforge: "#c2570c", nightveil: "#7a45e0", tux: "#a87400", raster: "#0f8a3c", keycap: "#7c55c9", drake: "#976300" }[s.bot.key] : s.bot.accent);
  document.documentElement.style.setProperty("--ink", matchMedia("(prefers-color-scheme:light)").matches ? "#fff" : "#12151b");
  $("#face").replaceChildren(face(s.bot.accent)); $("#botname").textContent = s.bot.name; $("#botline").textContent = s.bot.line;
  for (const t of ["practice", "live"]) $("#tab-" + t).setAttribute("aria-selected", String(t === tab));
  $("#runstate").textContent = s.checking ? "Checking orders" : s.paused ? "New trades paused" : s.auto ? "Trading for you" : "Asks you first";
  $("#pause").textContent = s.paused ? "Resume" : "Pause"; $("#pause").className = s.paused ? "primary" : "";
  $("#side").hidden = tab === "live"; $(".body").classList.toggle("wide", tab === "live");
  $("#side").replaceChildren(...SECTIONS.map((x) => el("button", { "aria-current": x === part && tab === "practice" ? "page" : false, onclick: () => { part = x; tab = "practice"; draw(true); $("#main").focus(); scrollTo(0, 0); } }, x)));
  order();
  // Leave the page alone while somebody types or when nothing changed.
  const { offer, ...rest } = s, key = tab + part + JSON.stringify(rest, (k, v) => (k === "age" ? undefined : v)), m = $("#main"), typing = m.contains(document.activeElement) && document.activeElement.matches("input");
  if (m.querySelector(".hold.on") || (!force && (key === shown || typing))) return;
  const kept = Object.fromEntries([...m.querySelectorAll("input[id]")].filter((x) => x.value !== x.defaultValue).map((x) => [x.id, x.value]));
  shown = key;
  const at = [...m.querySelectorAll("button")].indexOf(document.activeElement);
  const bars = [tab === "practice" && real() ? el("div", { class: "bar" }, el("span", {}, el("b", {}, "Real money. "), `The buttons and the robot use your account at ${s.account_name}.`), btn("Back to practice", { action: "account", to: "practice" })) : null, s.fallen && !s.streaming ? el("div", { class: "bar" }, el("span", {}, "The account fell to your fall stop. New trades wait."), btn("I have seen this, continue", { action: "go_on" })) : null, tab === "practice" && s.account === "rehearsal" ? el("div", { class: "bar" }, "You see the live rehearsal, not practice.", btn("Back to practice", { action: "account", to: "practice" })) : null];
  m.replaceChildren(...[bars, tab === "live" ? live() : pages[part]()].flat(9).filter(Boolean));
  for (const [id, v] of Object.entries(kept)) { const x = document.getElementById(id); if (x) x.value = v; }          // what the owner typed survives a refresh
  if (at >= 0) m.querySelectorAll("button")[at]?.focus();
}
let lost = 0;
async function load(force) {
  try {
    const r = await fetch("/api/state", { headers: { "X-Wick": token } }), a = await r.json();
    if (a.error) { $("#main").textContent = a.error; return; }
    s = a; lost = 0; draw(force);
  } catch (e) { if (e instanceof TypeError && ++lost === 3) note("The companion does not answer. Is it still running?", true); else if (!(e instanceof TypeError)) throw e; }
}
$("#pause").addEventListener("click", () => act({ action: s.paused ? "resume" : "pause" }));
for (const t of ["practice", "live"]) $("#tab-" + t).addEventListener("click", () => { tab = t; draw(true); });
load(true); setInterval(() => !busy && load(), 1000);

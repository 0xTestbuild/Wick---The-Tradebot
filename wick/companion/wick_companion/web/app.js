"use strict";
const token = location.hash.slice(1), $ = (s) => document.querySelector(s);
// Inside the phone app there is no web server: the page talks to the app around it.
const PHONE = window.WickPhone ? "android" : window.webkit?.messageHandlers?.wick ? "ios" : "";
const SECTIONS = PHONE ? ["Overview", "Market", "Trades", "Connections", "More"] : ["Overview", "Market", "Trades", "Reports", "Alerts", "AI check", "Risk", "Robot", "Connections", "Wick Plus", "Help"];
const MORE = { Bots: "Choose who trades", Phone: "Background, notifications, streaming mode", Reports: "Your month, trade by trade", Alerts: "What Wick tells you by itself", "Wick Plus": "Second opinion, more alerts, reports", Risk: "Safe, Balanced or Aggressive", "AI check": "A small model on this phone checks every idea", Help: "First steps and answers" };
const HERE = PHONE ? "phone" : "computer", answers = {};
let asked = 0;
window.wickAnswer = (n, text) => { answers[n]?.(text); delete answers[n]; };
function tell(what, arg) {
  if (PHONE === "ios") return window.webkit.messageHandlers.wick.postMessage({ what, arg });
  return new Promise((done) => { answers[++asked] = done; window.WickPhone.ask(asked, what, arg); });
}
const post = async (m) => PHONE ? JSON.parse(await tell("do", JSON.stringify(m))) : (await fetch("/api/do", { method: "POST", headers: { "Content-Type": "application/json", "X-Wick": token }, body: JSON.stringify(m) })).json();
const get = async () => PHONE ? JSON.parse(await tell("state", "")) : (await fetch("/api/state", { headers: { "X-Wick": token } })).json();
let s = null, tab = "practice", part = "Overview", shown = "", menu = "", noteTimer = 0, busy = false;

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
    const a = await post(m);
    note(a.error || a.text, !!a.error);
    await load(true);
    return !a.error;
  } catch { note(PHONE ? "Wick does not answer. Close the app and open it again." : "Wick does not answer. Is it still running?", true); return false; } finally { busy = false; }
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
const origin = (x) => [x.credit ? "" : "Source: ", el("a", { href: x.url, target: "_blank", rel: "noreferrer" }, x.credit || x.name)];
const credit = (x) => el("p", {}, el("small", {}, origin(x), ".", x.more && " " + x.more));
// Every page names the sources of the prices in use, with what they ask for.
const credits = () => [...new Map(s.markets.filter((m) => !off(m.kind)).flatMap((m) => [m.source, m.days]).filter(Boolean).map((x) => [x.name, x])).values()].map(credit);
const off = (kind) => s.off.includes(kind);
const source = (m) => !off(m.kind) && el("small", {}, origin(m.source), m.at ? ". Price of " + clock(m.at) + "." : ".");
const often = (b) => b.week < 1 ? `${Math.round(b.week * 4.3) || 1} ${Math.round(b.week * 4.3) > 1 ? "trades" : "trade"} a month` : `${Math.round(b.week)} trades a week`;
// Markets without prices for now
const SOON = { stock: "US shares and index funds: prices coming back soon", crypto: "Four hour coin prices coming back soon" };
const soon = (kinds) => kinds.map((k) => el("span", { class: "tag warn" }, SOON[k]));

const sure = (m) => m.record && el("p", { class: "dim" }, el("b", {}, `${m.advice.word === "BUY NOW" ? "How sure" : "How sure when it says buy"}: ${m.record.sure.toLowerCase()}. `), m.record.text + ". Past trades do not promise the next one.");
// The second opinion of Wick's own AI. It is only shown: no trade waits for it.
const TONES = { agree: "good", doubt: "bad", unclear: "warn" };
function second(y, small) {
  const o = s.opinions[y];
  if (s.streaming || (!o && s.plus.ai_off)) return null;
  if (!o) return small ? null : el("p", {}, btn("Ask OG", { action: "ask_ai", symbol: y }));
  if (o.state === "asking") return el("p", { class: "dim" }, "OG is looking at it. This can take a minute.");
  if (o.state === "waking") return el("p", { class: "dim" }, `OG is waking up. Wick asks it again by itself in a few minutes. ${s.bot.name} goes on by its rules as always.`);
  if (o.state === "failed") return [el("p", { class: "dim" }, `${dot(o.text)} ${s.bot.name} goes on by its rules as always.`), !small && el("p", {}, btn("Ask again", { action: "ask_ai", symbol: y }))];
  return el("div", { class: "second" }, el("p", {}, el("b", {}, "AI second opinion by OG "), el("span", { class: "tag " + TONES[o.view] }, o.says)), el("p", {}, o.reason), !small && el("p", {}, el("b", {}, "What to watch: "), o.watch),
    el("small", {}, "Written by OG, Wick's own AI, from finished prices alone. It can be wrong, and it changes no trade."));
}
function bottom(m, buttons) {
  const w = m.advice.word, held = w === "HOLD" || w === "SELL";
  return [el("div", { class: "word " + { "BUY NOW": "good", SELL: "bad", PAUSE: "warn" }[w] }, w), el("p", {}, dot(m.advice.why)), sure(m),
    m.price != null && m.cost != null && el("p", { class: "dim" }, `Buying and selling once costs about ${pct(m.cost, 2)}.`), source(m),
    buttons && second(m.symbol, w !== "BUY NOW"), buttons && w === "BUY NOW" && s.paused && el("p", {}, "New trades are paused. Press Resume first."),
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
    pick(true, "Trade for me", `${b} buys and sells by itself within your risk limits. It never asks, and goes on by itself after a restart.` + (s.auto && s.paused ? " You have paused it. Press here or Resume to go on." : "")),
    pick(false, "Ask me first", `${b} recommends a trade with its reason, stop and cost. Nothing is bought until you approve it.`)),
    el("p", { class: "dim" }, real() ? "Stops rest at your platform, so they also work while this " + HERE + " is off. " + (PHONE ? "Other sales happen when Wick looks at the market." : "Other sales need Wick to run.") : (PHONE ? "Wick also trades while the app is closed, see More, Phone." : "Trades happen while Wick runs.") + " In both, sales by the stop, the strategy or the planned date need no approval.")];
}

// The practice platforms that this bot could use and that are not connected yet.
function todo() {
  const k = s.live.kinds.filter((x) => !s.live.demo[x] && s.live.platforms.some((p) => p.practice && p.kinds.includes(x)));
  return k.length > 0 && el("div", { class: "bar" }, el("span", {}, `${s.bot.name} can trade ${k.map((x) => ({ fx: "currencies at OANDA", stock: "shares" })[x]).join(" and ")}, with their free practice accounts.`), el("button", { class: "primary", onclick: () => { part = "Connections"; draw(true); } }, "Connect"));
}

const bots = () => el("div", { class: "cards" }, s.bots.map((b) => el("button", { class: "pick", "aria-pressed": String(b.key === s.bot.key), onclick: () => b.key !== s.bot.key && act({ action: "bot", key: b.key }) },
      el("b", {}, b.name), el("p", {}, b.line), el("p", { class: "dim" }, b.rule_text), el("p", { class: "dim" }, b.on ? `About ${often(b)} in its test${b.off.length ? ", with all its markets" : ""}. ${b.tested}` : "It trades again as soon as its prices are back."), b.off.length > 0 && el("p", {}, soon(b.off)), el("p", {}, el("span", { class: "tag" }, b.auto ? "Trades for you" : "Asks you first")), el("small", {}, b.symbols.map(name).join(", ")))));
const go = (x) => { part = x; tab = "practice"; draw(true); $("#main").focus(); scrollTo(0, 0); };
const LINES = { Overview: "M3 11 12 4l9 7v9h-6v-6H9v6H3z", Market: "M3 17l6-6 4 4 8-9M21 6v5M21 6h-5", Trades: "M4 8h14l-4-4M20 16H6l4 4", Connections: "M4 10h16M5 10v8M12 10v8M19 10v8M3 20h18M12 3l9 5H3z", More: "M5 12h.01M12 12h.01M19 12h.01" };
const icon = (x) => el("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, el("path", { d: LINES[x] }));

// The first start: one choice, then the bot works with pretend money. With a robot on the desk its own character is chosen already.
let picked = "";
function welcome(force) {
  if (shown === "welcome" && !force) return;
  shown = "welcome"; picked ||= waits() ? s.bots.find((b) => b.on).key : s.bot.key;
  const who = s.bots.find((b) => b.key === picked).name, begin = (on) => { part = "Overview"; act({ action: "begin", key: picked, on }); };
  $("#main").replaceChildren(...[h1("Who trades for you?", "Each bot trades by itself with $1,000 of pretend money at real prices. You can switch at any time, and connect your own account when you want real money."),
    el("div", { class: "cards" }, s.bots.map((b) => el("button", { class: "pick", disabled: !b.on && b.key !== picked, "aria-pressed": String(b.key === picked), onclick: () => { picked = b.key; welcome(true); } }, el("span", { class: "head" }, eyes(b.key, b.accent), el("b", {}, b.name)), el("p", {}, b.line), el("small", {}, `${WHAT[b.key]}. ` + (b.on ? `About ${often(b)} in our test${b.off.length ? ", with all its markets" : ""}.` : "")), b.off.length > 0 && el("p", {}, soon(b.off))))),
    !PHONE && el("p", { class: "dim" }, "Wick works while its app runs, also when you close this page. Open the app again to see the page again."),
    el("div", { class: "start" }, el("button", { class: "primary", onclick: () => begin(true) }, `Start with ${who}`), !PHONE && el("button", { class: "quietbtn", onclick: () => begin(false) }, `Start, but ask me before ${who} buys`))].flat(9).filter(Boolean));
}
const WHAT = { shiftforge: "US shares, and currencies with a free OANDA account", nightveil: "Currencies", tux: "Coins and US index funds", raster: "US index funds", keycap: "Coins", drake: "Coins" };

// Is the bot on duty without prices for its rule?
const waits = () => !s.bots.find((b) => b.key === s.bot.key).on;

const pages = {
  "Overview": () => {
    if (s.streaming) return h1("On stream", "Money is hidden and approvals are locked. Leave streaming mode under " + (PHONE ? "More, Phone." : "Robot."));
    const v = s.value, gain = v == null ? null : v - s.budget, ideas = s.plans.filter((p) => p.ready), rank = ["SELL", "BUY NOW", "HOLD"], quiet = {},
      now = s.markets.filter((m) => rank.includes(m.advice.word)).sort((a, b) => rank.indexOf(a.advice.word) - rank.indexOf(b.advice.word));
    for (const m of s.markets) if (!rank.includes(m.advice.word)) ((quiet[m.advice.word] ??= {})[m.advice.why] ??= []).push(name(m.symbol));
    return [h1(real() ? `Real money at ${s.account_name}` : s.account === "rehearsal" ? "Live rehearsal" : "Practice account", real() ? "Your own account, within your limits." : s.account === "rehearsal" ? "Simulated broker. No real order can leave." : s.account_note),
      s.live.missing.map((y) => el("div", { class: "bar" }, el("span", {}, `Your account holds less ${name(y)} than Wick bought. Did you sell or move it?`), btn("Yes, take it off Wick's records", { action: "settle", symbol: y }))),
      waits() && el("div", { class: "bar" }, el("span", {}, `${s.bot.name}'s prices are coming back soon. Until then it buys nothing. ` + (s.holdings.length ? "What it holds keeps its stop, and you can sell it here at any time. Sell it before you choose another bot, because only the bot on duty is watched." : "Choose another bot meanwhile.")), !s.holdings.length && el("button", { class: "primary", onclick: () => go(PHONE ? "Bots" : "Robot") }, "Choose another bot")),
      s.account === "practice" && todo(),
      !PHONE && [choice(), el("h2", {}, "Your account")],
      el("section", { class: "panel" }, el("div", { class: "row" }, el("div", { class: "grow" }, el("small", {}, "Account value"), el("div", { class: "big" }, v == null ? "Waiting for prices" : usd(v)),
        v != null && [el("div", { class: tone(gain) }, `${usd(gain, true)} since the start, after fees`), gain < 0 && s.holdings.length > 0 && !s.finished.length && el("small", {}, "Every purchase costs a fee, so an account starts a little below zero.")]), el("div", { class: "grow" }, s.values.length > 1 ? chart(s.values, "Account value over time") : el("p", { class: "dim" }, "Your value curve starts here. It gets a point every hour while Wick runs."))),
        facts({ "Started with": usd(s.budget), "Free cash": usd(s.cash), "Risk level": s.levels[s.risk].name, "New trades": !s.auto ? "You approve each one" : s.paused ? "Automatic, paused" : "Automatic" })),
      s.holdings.length > 0 && [el("h2", {}, "You own"), holdings()],
      el("h2", {}, "Bottom line"), now.length ? el("div", { class: "cards" }, now.map((m) => el("section", { class: "panel" }, el("b", {}, name(m.symbol)), bottom(m, true)))) : null,
      Object.entries(quiet).map(([w, whys]) => el("section", { class: "panel" }, el("div", { class: "word" + (w === "PAUSE" ? " warn" : "") }, w), Object.entries(whys).map(([why, who]) => el("p", {}, el("b", {}, dot(why) + " "), who.join(", "))))),
      !ideas.length && el("p", { class: "dim" }, waits() ? "" : `${s.bot.name} made about ${often(s.bot)} in our test${s.live.kinds.some(off) ? ", with all its markets" : ""}. Some weeks have none.`), !ideas.length && !s.holdings.length && !real() && !waits() && el("p", {}, el("button", { onclick: () => go("Market") }, "Try a trade now with my own pick")),
      s.finished.length ? [el("h2", {}, "Last result"), result(s.finished[0])] : null, PHONE && choice()];
  },
  "Market": () => [h1("Market", `The markets that ${s.bot.name} watches, with real prices.`), el("div", { class: "cards" }, s.markets.map((m) => el("section", { class: "panel" },
    el("div", { class: "row" }, el("b", { class: "grow" }, name(m.symbol)), m.change != null && el("span", { class: tone(m.change * 100) }, (m.change > 0 ? "Up " : m.change < 0 ? "Down " : "") + pct(Math.abs(m.change), 2))),
    el("div", { class: "big" }, m.price ? (m.kind === "fx" ? "$" + m.price : "$" + Number(m.price).toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 })) : "No price"),
    m.problem && el("p", { class: "warn" }, m.problem), chart(m.chart, name(m.symbol) + ", last 120 days"),
    !s.streaming && [el("p", {}, el("b", {}, m.advice.word + ". "), dot(m.advice.why) + " ", m.rule && el("span", { class: "dim" }, m.rule.text)), sure(m), m.rule && second(m.symbol)], source(m), m.assumed && el("p", {}, el("small", {}, m.assumed + ".")),
    !s.streaming && el("div", { class: "row" }, el("button", { onclick: () => act({ action: "look", symbol: m.symbol, own: true }), disabled: !!m.problem || !m.rule }, "Buy as my own pick")))))],
  "Trades": () => s.streaming ? pages.Overview() : [h1("Trades"), el("h2", {}, "Open"), holdings(), el("h2", {}, "Finished"), s.finished.length ? s.finished.map(result) : el("p", { class: "dim" }, "None yet."),
    el("h2", {}, "All orders"), s.orders.length ? el("div", { class: "scroll" }, el("table", {}, el("tr", {}, ["Time", "Order", "Amount", "Filled", "State", "Reason"].map((x) => el("th", {}, x))), s.orders.map((o) => {
      const b = o.body ? JSON.parse(o.body) : {};
      return el("tr", {}, el("td", {}, o.at ? clock(o.at) : ""), el("td", {}, (o.side === "BUY" ? "Buy " : "Sell ") + name(o.symbol)), el("td", {}, o.qty), el("td", {}, o.filled), el("td", {}, word(o.state)), el("td", { class: "wrap" }, o.reason || b.why || ""));
    }))) : el("p", { class: "dim" }, "None yet."), el("h2", {}, "Log"), el("ul", { class: "steps" }, s.events.slice(0, 30).map((e) => el("li", {}, el("small", {}, clock(e.at) + " "), e.text)))],
  "AI check": () => [h1("AI check", "A small machine learning model on this " + HERE + " that checks every idea."),
    el("section", { class: "panel" }, el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.ai_veto, onchange: (e) => act({ action: "ai_veto", on: e.target.checked }) }), el("span", {}, el("b", {}, "Let the AI stop new trades"), el("br"), el("span", { class: "dim" }, "Off at first, because it made results slightly worse in our test. When it is on, it says no if it expects a fall larger than the cost of buying and selling. It can't start a trade, make one bigger, or touch a sale.")))),
    el("div", { class: "cards" }, s.markets.map((m) => el("section", { class: "panel" }, el("b", {}, name(m.symbol)), !m.ai ? el("p", { class: "dim" }, m.problem || "Waiting for data, or hidden on stream.") : !m.ai.ready ? el("p", {}, m.ai.text + ".") : [
      el("p", {}, el("span", { class: "tag " + (m.ai.veto ? "bad" : "good") }, m.ai.veto ? "Says no" : "No objection")),
      facts({ "Forecast, next day": (m.ai.forecast > 0 ? "+" : "") + pct(m.ai.forecast, 2), "Average miss": pct(m.ai.error, 2), "Miss of no change": pct(m.ai.naive, 2), "Right direction": pct(m.ai.hits, 0) }), el("p", {}, m.ai.text + ".")]))),
    el("section", { class: "panel" }, el("h2", {}, "How to read the score"), el("p", {}, "The model is tested on the last 250 days as if they were the future, for coins on the last 100. Its average miss is compared with the simplest guess: the price stays the same. If the misses are nearly equal, the model knows little about that market. That is common, because daily prices are very hard to forecast."),
      el("p", {}, "It learns from past prices only. It reads no news, and no chatbot decides anything here. The AI second opinion in words is a different one, see " + (PHONE ? "More, " : "") + "Wick Plus."))],
  "Reports": () => {
    if (s.streaming) return [h1("Reports"), el("p", {}, "Hidden on stream.")];
    const r = s.reports, x = r && r.shown;
    if (!r) return [h1("Reports", "Each month: what every account did, and why each trade was opened and closed."), needPlus()];
    if (!x) return [h1("Reports"), el("p", { class: "dim" }, "Your first report starts with the first hour that Wick runs.")];
    return [h1(`Report for ${x.title}`, "Counted from Wick's own records of your accounts, after fees. Account values are noted once an hour."), r.months.length > 1 && el("div", { class: "row" }, r.months.map((m) => el("button", { "aria-pressed": String(m.key === x.month), class: m.key === x.month ? "primary" : "", onclick: () => act({ action: "report", month: m.key }) }, m.title))),
      x.accounts.map((a) => el("section", { class: "panel" }, el("h2", {}, `${a.name}, ${a.kind_text}` + (a.over ? ", ended" : "")),
        facts({ "Value at the start": usd(a.start), [x.month === r.months[0].key ? "Latest value" : "Value at the end"]: a.end == null ? "Not known" : usd(a.end), "Change": a.change == null ? "Not known" : el("span", { class: tone(a.change) }, usd(a.change, true)), "Lowest value": a.low == null ? "Not known" : usd(a.low), "Purchases": String(a.bought), "Finished trades": `${a.finished}, ${a.gained} gained, ${a.lost} lost`, "Finished trades, after fees": el("span", { class: tone(a.net) }, usd(a.net, true)), "Fees of these trades": usd(a.fees) }),
        a.trades.length ? [el("h2", {}, "Journal"), el("div", { class: "scroll" }, el("table", {}, el("tr", {}, ["Closed", "Market", "Bought at", "Sold at", "Result", "Opened because", "Closed because"].map((h) => el("th", {}, h))), a.trades.map((t) => el("tr", {}, el("td", {}, clock(t.at)), el("td", {}, name(t.symbol)), el("td", {}, short(Number(t.bought))), el("td", {}, short(Number(t.sold))), el("td", { class: tone(t.net) }, usd(t.net, true)), el("td", { class: "wrap" }, t.opened), el("td", { class: "wrap" }, t.closed)))))] : el("p", { class: "dim" }, "No finished trade in this month."))),
      !PHONE && btn("Save the journal for a spreadsheet", { action: "save_report" })];
  },
  "Alerts": () => [h1("Alerts", PHONE ? "Wick tells you by a notification." : "Wick shows a notification on your screen."),
    el("section", { class: "panel" }, s.alerts.kinds.map((k) => el("label", { class: "switch" }, el("input", { type: "checkbox", checked: k.on && (!k.plus || s.plus.on), disabled: (k.plus && !s.plus.on) || s.streaming, onchange: (e) => act({ action: "alert", kind: k.key, on: e.target.checked }) }), el("span", {}, k.text, k.plus && !s.plus.on && el("small", {}, " (Wick Plus)")))),
      !s.streaming && btn("Send a test", { action: "alert_test" })),
    !PHONE && !s.streaming && el("section", { class: "panel" }, el("h2", {}, "On your phone too"), !s.plus.on ? needPlus() : s.alerts.phone ? [el("ol", { class: "steps" }, el("li", {}, "Install the free app ntfy on your phone."), el("li", {}, "Press + there and enter this name: ", el("code", {}, s.alerts.phone)), el("li", {}, "Press Send a test above.")),
        el("p", {}, el("small", {}, "Whoever knows this name can read the alerts, so keep it to yourself. They never contain amounts of money. They travel through ntfy.sh, a service of its own.")), btn("Stop sending to the phone", { action: "alert_phone", on: false })]
      : [el("p", {}, "Through the free app ntfy, without an account. Not needed if Wick itself trades on your phone."), btn("Set it up", { action: "alert_phone", on: true })]),
    el("h2", {}, "Latest"), s.alerts.list.length ? el("ul", { class: "steps" }, s.alerts.list.map((a) => el("li", {}, el("small", {}, clock(a.at) + " "), el("b", {}, dot(a.title)), " ", a.text))) : el("p", { class: "dim" }, "None yet.")],
  "Wick Plus": () => [h1("Wick Plus", s.plus.on ? `On until ${day(s.plus.until)}, ${s.plus.left} ${s.plus.left === 1 ? "day" : "days"} left.` : s.plus.until ? `Ended on ${day(s.plus.until)}. ${s.bot.name} keeps running its rule without it.` : "90 days come with every Wick robot."),
    s.streaming ? el("p", {}, "Hidden on stream.") : [
    el("section", { class: "panel" }, el("h2", {}, "What it adds"), el("ul", { class: "steps" }, [["AI second opinion. ", "OG, Wick's own AI, reads each idea and says in plain words what speaks for it and against it."], ["More alerts. ", "New ideas, prices close to a stop, large moves, new reports" + (PHONE ? "." : ", and all of them on your phone.")], ["Monthly report. ", "Every account and every trade, with its reason."]].map(([a, b]) => el("li", {}, el("b", {}, a), b))),
      el("p", { class: "dim" }, "Rules, limits, stops, and alerts about your orders and losses never need it.")),
    el("section", { class: "panel" }, el("h2", {}, s.plus.until ? "Add more days" : "Enter your code"), field("plus-code", "Your code, it starts with WICK-PLUS", { spellcheck: "false", autocapitalize: "off" }), el("button", { class: "primary", onclick: async () => { const code = $("#plus-code").value; $("#plus-code").value = ""; if (!(await act({ action: "plus_code", code }))) $("#plus-code").value = code; } }, "Switch on"),
      el("p", {}, el("small", {}, s.plus.on ? "New days are added at the end." : "The days start when you enter it."))),
    el("section", { class: "panel" }, el("h2", {}, "AI second opinion"), el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.plus.ai, onchange: (e) => act({ action: "ai_outside", on: e.target.checked }) }), el("span", {}, "Ask OG about every idea")),
      s.plus.on && s.plus.ai && s.plus.ai_off && el("p", {}, dot(s.plus.ai_off)), el("p", {}, el("small", {}, `It runs on the maker's own equipment, not on this ${HERE}. Wick sends your Plus code, the market, and rounded changes of finished prices. Your keys, balances, amounts and orders never leave.`)))]],
  "Risk": () => [h1("Risk", "One choice for all new trades. Open trades keep their stop."),
    el("div", { class: "cards" }, Object.entries(s.levels).map(([k, l]) => el("button", { class: "pick", "aria-pressed": String(s.risk === k), onclick: () => act({ action: "risk", level: k }) }, el("b", {}, l.name), el("p", {}, l.text),
      facts({ "Lost if a stop is hit": "up to " + pct(l.risk), "Largest position": pct(l.position * s.bot.part, 0), "Daily loss stop": pct(l.daily, 0), "Fall stop": pct(l.fall, 0) })))),
    el("p", { class: "dim" }, "All parts are parts of your account value. After a daily loss stop, new trades wait 24 hours. After a fall stop they wait until you continue. A price can jump over a stop, so a loss can be larger than planned. Wick never borrows money and never sells what it does not own."),
    !s.streaming && s.account === "practice" && el("section", { class: "panel" }, el("h2", {}, "Start practice again"), el("p", {}, "Sets a new amount of pretend money. The old records are kept in a folder."), el("label", {}, "Pretend money in dollars", el("input", { id: "budget", type: "number", min: 10, max: 100000, value: s.budget })), btn("Start again", () => ({ action: "reset", budget: $("#budget").value })))],
  "Robot": () => [h1("Robot", s.robot.text), !s.robot.linked && s.robot.shell && el("div", { class: "bar" }, el("span", {}, "The robot is not connected. New trades stay paused."), btn("Use without robot", { action: "without_robot" })),
    el("section", { class: "panel" }, el("label", {}, `Brightness ${s.level} of 10`, el("input", { type: "range", min: 1, max: 10, value: s.level, onchange: (e) => act({ action: "light", level: Number(e.target.value) }) })),
      el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.quiet, onchange: (e) => act({ action: "quiet", on: e.target.checked }) }), el("span", {}, "Quiet lights: dim and without blinking")),
      el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.streaming, onchange: (e) => act({ action: "streaming", on: e.target.checked }) }), el("span", {}, "Streaming mode: hides money on the robot and in this window, and locks approvals"))),
    el("h2", {}, "Who is on duty"), el("p", { class: "dim" }, "Each bot has its own practice account and its own choice between Ask me first and Trade for me, set under Overview. One bot is on duty at a time."), bots()],
  "Connections": () => [h1("Connections", "Your accounts at the platforms. Practice orders go to their practice accounts, and stops rest there."), s.streaming ? el("p", {}, "Hidden on stream.") : [
    s.live.kinds.map((k) => el("section", { class: "panel" }, el("h2", {}, KIND[k]), connect(k, true), !off(k) && el("p", {}, el("small", {}, s.markets.filter((m) => m.kind === k).slice(0, 1).map((m) => origin(m.source))), s.problems[k] && !s.live.demo[k] && el("p", { class: "warn" }, s.problems[k])))),
    el("p", {}, `Shown are the markets of ${s.bot.name}. Other bots use the same accounts. `, el("button", { onclick: () => { tab = "live"; draw(true); } }, "Connect real money"))]],
  "More": () => [h1("More"), el("div", { class: "cards" }, Object.entries(MORE).map(([k, t]) => el("button", { class: "pick", onclick: () => go(k) }, el("b", {}, k), el("small", {}, t)))), el("p", { class: "dim" }, `Wick ${s.version}`)],
  "Bots": () => [h1("Bots", "Each bot has its own account of pretend money and its own choice between Trade for me and Ask me first. One is on duty at a time."), bots()],
  "Phone": () => [h1("Phone", "How Wick works while the app is closed."),
    el("section", { class: "panel" }, el("h2", {}, "In the background"), el("p", {}, s.phone.system === "ios" ? "iOS decides when a closed app may work, often several times a day, sometimes not for hours. Wick then checks prices, trades and stops. For trading around the clock, keep an iPhone or iPad plugged in with Wick open and the switch below on." : "Wick checks prices, trades and stops about every ten minutes, and about every minute while the phone charges. A notification shows that it runs."),
      s.phone.looked && el("p", { class: "dim" }, `Last look in the background: ${clock(s.phone.looked)}.`), el("p", {}, s.phone.system === "ios" ? "Swiping Wick away in the app switcher stops this until you open it again." : "If your phone stops Wick anyway, allow it unrestricted battery use."),
      el("button", { onclick: () => tell("settings", "") }, "Open the phone's settings for Wick")),
    el("section", { class: "panel" }, el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.phone.stay_on, onchange: (e) => act({ action: "stay_on", on: e.target.checked }) }), el("span", {}, "Keep the screen on while Wick is open. Then it trades without a break.")),
      el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.streaming, onchange: (e) => act({ action: "streaming", on: e.target.checked }) }), el("span", {}, "Streaming mode: hides money here and in notifications, and locks approvals"))),
    el("p", { class: "dim" }, "Stops at a connected platform rest there. They also work while the phone is off.")],
  "Help": () => [h1("Help"), el("section", { class: "panel" }, el("h2", {}, "First steps"), el("ol", { class: "steps" }, [PHONE ? "Choose who trades. You can change the bot under More, Bots, and Trade for me or Ask me first at the end of Home." : "Choose who trades. You can change the bot under Robot, and Trade for me or Ask me first under Overview.", "With Trade for me the bot starts at once and goes on after every start until you press Pause.", "With Ask me first, read the bottom line. If new trades are paused, press Resume. At BUY NOW, open the exact order and hold the button until the bar is full. " + (PHONE ? "" : "On the robot, hold the dial."), "Watch the trade under Trades. The stop and the planned end work by themselves while Wick runs."].map((x) => el("li", {}, x)))),
    el("section", { class: "panel" }, el("h2", {}, "Good to know"), [["What do the words mean?", "BUY NOW: the rule and your limits agree, and the AI check too if you let it stop trades. HOLD: you own it and the reason still holds. SELL: the stop, the rule or the planned date ends the trade. WAIT: no reason to buy. PAUSE: a loss limit is active, or the price is missing or old. With Ask me first you decide about each purchase, with Trade for me the bot buys by itself. Sales by the stop or the rule happen by themselves."],
      ["How sure is the bot?", "It counts what the same rule did on the same market before, after costs. Medium needs at least 20 trades and a gain that is larger than luck often gives. Everything else is low. There is no high."],
      ["Why does the bot not trade?", "Its rules wait for a certain situation, and they look only at finished bars, most of them of a whole day. Under " + (PHONE ? "More, Bots" : "Robot") + " you see how often each bot traded in the test. The reason for each market is on the Overview page."],
      ["The price rose and I still lost money. Why?", "Buying and selling costs fees and the gap between both prices. A small rise can be less than that."],
      [PHONE ? "What happens while the app is closed?" : "What happens when Wick is closed?", PHONE ? "Wick looks at the market in the background, see More, Phone. With real money, and at a connected practice account, the stop of every open trade rests at the platform and works even with the phone off. Stops of Wick's own practice account are checked only when Wick looks." : "Nothing is bought, and stops of Wick's own practice account are not watched. With real money, and at a connected practice account, the stop of every open trade rests at the platform and also works while the computer is off. After the next start Wick checks all open trades first."],
      ["Does practice show what would happen with real money?", "Not exactly. Real orders can fill at worse prices, and fees differ by broker."],
      ["Can this make money?", "It can lose money too, and most short-term traders do. In our own tests, no bot that gained did better than simply holding the same markets, but most fell less on the way. On currencies every active rule lost money, and in 2026 the crypto bots lost too. The results are public in wick/docs/ACTIVITY.md."], ["Which strategies are inside?", "Known ideas such as Connors RSI2 and price breakouts, and two rules of popular open source bots that passed our test: RSI2 of jesse (MIT licence) and Simple of freqtrade (GPL-3.0). Those projects have not checked or endorsed Wick. Sources: wick/docs/ACTIVITY.md."], ["Is Wick open source?", "The software is: GPL-3.0, so anyone can read, change and share it. The robot designs are public too, but not for resale: github.com/0xTestbuild/Wick---The-Tradebot"]].map(([q, a]) => [el("b", {}, q), el("p", {}, a)])),
    el("section", { class: "panel" }, el("h2", {}, "Terms and licences"), el("p", {}, `You accepted version ${s.terms.version} of the Terms of Use on ${day(s.terms.at)}.`), el("details", {}, el("summary", {}, "Read the terms"), termsText()),
      el("details", {}, el("summary", {}, "Open source licences"), el("p", {}, "Wick's software is under the GNU General Public License, version 3. It is built with:"), el("ul", { class: "steps" }, LICENCES.map(([a, b, c]) => el("li", {}, el("a", { href: c, target: "_blank", rel: "noreferrer" }, a), `, ${b}`))))),
    !PHONE && el("section", { class: "panel" }, el("h2", {}, "Close Wick"), el("p", {}, "Closing this tab leaves Wick running, so stops stay watched. This button ends it."), btn("Close Wick", { action: "quit" })),
    el("p", { class: "dim" }, `Wick ${s.version}. This is not investment advice.`)],
};

const day = (iso) => new Date(iso).toLocaleDateString([], { dateStyle: "long" });
const needPlus = () => el("div", {}, el("p", {}, s.plus.until ? "Your Wick Plus has ended." : "Part of Wick Plus. 90 days come with every Wick robot."), el("button", { onclick: () => go("Wick Plus") }, s.plus.until ? "Add more days" : "Enter your code"));
const LICENCES = [["Python", "Python Software Foundation License", "https://docs.python.org/3/license.html"], ["NumPy", "BSD 3-Clause", "https://github.com/numpy/numpy/blob/main/LICENSE.txt"], ["tzdata", "Apache License 2.0", "https://github.com/python/tzdata"], ["certifi", "Mozilla Public License 2.0", "https://github.com/certifi/python-certifi"],
  ...(PHONE === "android" ? [["Chaquopy", "MIT License", "https://github.com/chaquo/chaquopy"]] : PHONE ? [["Python Apple Support", "MIT License", "https://github.com/beeware/Python-Apple-support"]] : [["pySerial", "BSD 3-Clause", "https://github.com/pyserial/pyserial"], ["keyring", "MIT License", "https://github.com/jaraco/keyring"], ["PyInstaller", "GPL 2.0 with an exception for packed apps", "https://github.com/pyinstaller/pyinstaller"]]),
  ["jesse, the rule RSI2", "MIT License", "https://github.com/jesse-ai/jesse"], ["freqtrade, the rule Simple", "GPL 3.0", "https://github.com/freqtrade/freqtrade-strategies"]];
const termsText = () => el("div", { class: "terms", tabindex: 0 }, el("p", {}, `Version ${TERMS.version}. Effective ${TERMS.date}.`), el("p", {}, el("b", {}, TERMS.first)), TERMS.parts.map(([t, ...ps]) => [el("h2", {}, t), ps.map((p) => el("p", {}, p))]));
// Before anything else. Until it is accepted Wick opens no trade, but what is held can be sold.
function agree() {
  const m = $("#main");
  if (shown === "terms") return;
  shown = "terms";
  const next = el("button", { class: "primary", disabled: true, onclick: () => act({ action: "agree", version: TERMS.version, yes: true }) }, "Agree and continue");
  m.replaceChildren(...[h1(s.terms.at ? "The Terms of Use have changed" : "Welcome to Wick", "Please read the Terms of Use first."), termsText(),
    s.holdings?.length ? [el("p", {}, "Your open trades keep their stops while you read."), holdings()] : null,
    el("div", { class: "start" }, el("label", { class: "switch" }, el("input", { type: "checkbox", id: "terms-yes", onchange: (e) => (next.disabled = !e.target.checked) }), el("span", {}, "I am 18 or older, I have read the Terms of Use, and I accept them.")), next)].flat(9).filter(Boolean));
}

const field = (id, text, more) => el("label", {}, text, el("input", { id, autocomplete: "off", ...more }));
const FIRST = [["order", "Most for one trade", 25], ["day", "Most for all new trades of a day", 50], ["total", "Money for this bot in total", 100], ["loss", "Loss in a day that stops new trades", 10]];
const limits = (have) => FIRST.map(([k, t, v]) => field("l-" + k, t + ", in dollars", { type: "number", min: 1, value: have ? have[k] : v }));
const typed = () => Object.fromEntries(FIRST.map(([k]) => [k, $("#l-" + k).value]));
const KIND = { fx: "Currencies", crypto: "Coins", stock: "US shares and funds" };
const HOW = { "binance-us": "allow reading and spot trading, and leave withdrawals off", binance: "allow reading and spot trading, and leave withdrawals off", oanda: "open API access and generate a token",
  "oanda-practice": "choose the demo account, open API access and generate a token there. If another program trades on that account, open a second demo account first: Wick picks one without open trades", "alpaca-practice": "open the paper account and create a key there" };
const at = (key) => s.live.platforms.find((p) => p.key === key);
let place = "";
// One way to connect any platform: choose it, enter the key, and see the account.
function connect(kind, practice) {
  const all = s.live.platforms.filter((p) => p.practice === practice && p.kinds.includes(kind)), have = at((practice ? s.live.demo : s.live.chosen)[kind]);
  if (off(kind)) return el("p", {}, "Prices coming back soon. We are changing where Wick gets them.");
  if (!all.length) return el("p", {}, practice ? "Practice uses live prices and Wick's own pretend money. There is nothing to connect." : "Practice only for now. Alpaca has to approve Wick before it can trade real money for you.");
  const open = all.find((p) => p.key === place) || (!have && all.length === 1 ? all[0] : null);
  if (have && !open) return [el("p", {}, el("span", { class: "tag good" }, "Connected"), ` ${have.name}` + (have.free != null ? `. Free there: ${usd(have.free)}` : "") + "."), have.problem && el("p", { class: "warn" }, dot(have.problem)),
    el("div", { class: "row" }, el("button", { onclick: () => { place = have.key; draw(true); } }, "Change the key"), all.filter((p) => p !== have).map((p) => el("button", { onclick: () => { place = p.key; draw(true); } }, `Use ${p.name} instead`)), btn("Disconnect", { action: "disconnect", platform: have.key }))];
  const id = (x) => `${x}-${kind}-${practice ? "p" : "r"}`, saved = open && open.key === "alpaca-practice" && s.stock_key;
  const go = (m) => async () => { note(`Asking ${open.name}`); if (await act({ action: "connect", platform: open.key, ...m() })) { place = ""; draw(true); } };
  return [all.length > 1 && el("div", { class: "cards" }, all.map((e) => el("button", { class: "pick", "aria-pressed": String(open === e), onclick: () => { place = e.key; draw(true); } }, el("b", {}, e.name), el("p", {}, e.where + "."), el("p", { class: "dim" }, "Cost: " + e.fees + "."), el("p", { class: "dim" }, `Pays in ${e.quote}.`)))),
    open && [all.length === 1 && el("p", {}, el("b", {}, open.name + ". "), `${open.where}. Cost: ${open.fees}.`),
      saved && el("p", {}, "Your key is already here, for prices only. ", el("button", { class: "primary", onclick: go(() => ({})) }, "Send practice orders there too")),
      open.sign_in && el("p", {}, btn("Sign in with Alpaca", { action: "sign_in" }, "primary"), " Or use a key:"),
      el("p", {}, "Open ", el("a", { href: open.keys_url, target: "_blank", rel: "noreferrer" }, `your account at ${open.name}`), `, ${HOW[open.key]}.`),
      field(id("key"), open.one_key ? "Token" : "Key", { spellcheck: "false", type: open.one_key ? "password" : "text" }), !open.one_key && field(id("secret"), "Secret", { type: "password" }),
      el("div", { class: "row" }, el("button", { class: "primary", onclick: go(() => ({ key: $("#" + id("key")).value, secret: open.one_key ? "" : $("#" + id("secret")).value })) }, "Connect"), have && el("button", { onclick: () => { place = ""; draw(true); } }, "Cancel")),
      el("p", {}, el("small", {}, "The key stays in this " + HERE + "'s own key store." + (PHONE ? " Use an account on one device only: this phone or a computer, not both." : "")))]];
}
function firstTrade(p) {
  const T = s.live.trying && s.live.trying.key === p.key ? s.live.trying : null;
  if (p.first) return el("p", {}, el("span", { class: "tag good" }, "First trade done"), ` ${clock(p.first.at)}. Result ${usd(p.first.result, true)}.`);
  return [el("h2", {}, "Now one small real trade"), el("p", {}, p.unit === "euro" ? "Wick buys one euro, about one dollar, sets a stop, and sells it again. It takes about a minute and costs less than a cent. The market is closed at weekends." : `Wick buys the smallest amount of Bitcoin that ${p.name} allows, sets a stop, and sells it again. It takes about a minute and costs a few cents. Keep about $10 in ${p.quote} free there.`),
    T && el("ul", { class: "steps" }, T.lines.map((l) => el("li", {}, l))), T && !T.over ? el("p", { class: "dim" }, "Working.") : hold(T ? "Hold to try again" : "Hold to make the trade", () => ({ action: "first_trade", platform: p.key, yes: true }))];
}
function live() {
  const L = s.live, top = h1("Live account", "Real money in your own accounts. Wick never holds it.");
  if (s.streaming) return [top, el("p", {}, "Hidden on stream.")];
  const places = L.kinds.map((k) => { const p = at(L.chosen[k]); return el("section", { class: "panel" }, el("h2", {}, KIND[k]), connect(k, false), p && place === "" && firstTrade(p)); });
  if (!L.kinds.some((k) => L.platforms.some((p) => !p.practice && p.kinds.includes(k)))) return [top, places, el("button", { onclick: () => { tab = "practice"; part = PHONE ? "Bots" : "Robot"; draw(true); } }, "Choose another bot")];
  if (L.on) return [real() ? null : el("div", { class: "bar" }, el("span", {}, "Real money is ready. You see practice now."), btn("Use real money", { action: "account", to: "live" }, "primary")),
    L.problem && el("div", { class: "bar" }, L.problem), L.limits.over && el("div", { class: "bar" }, el("span", {}, "Your limits ran out after 30 days, so new trades wait. Open trades are still watched. Set the limits again below.")),
    real() ? pages.Overview() : top,
    el("section", { class: "panel" }, el("h2", {}, "Limits"), el("p", { class: "dim" }, `Valid until ${clock(L.limits.until)}. Also in force: your risk level under Risk.`), limits(L.limits), hold("Hold to save the limits", () => ({ action: "live_start", yes: true, ...typed() }))),
    el("h2", {}, "Your platforms"), places,
    el("section", { class: "panel" }, el("h2", {}, "Leave"), el("div", { class: "row" }, real() && btn("Back to practice", { action: "account", to: "practice" }), btn("Switch real money off", { action: "live_stop" })))];
  return [top, el("p", {}, "Connect, make one small real trade, set your limits. Then ", s.bot.name, " trades for you or asks you first, as you choose. You can lose what you put in."), places,
    L.ready && el("section", { class: "panel" }, el("h2", {}, "Set your limits"), limits(null), el("p", {}, el("small", {}, `Highest possible: ${usd(s.live_max[0])} per trade, ${usd(s.live_max[1])} per day, ${usd(s.live_max[2])} in total. Trades under $10 are not made, because they could not always be sold.`)), hold("Hold to switch real money on", () => ({ action: "live_start", yes: true, ...typed() }))),
    !Object.keys(L.chosen).length && rehearsal()];
}
function rehearsal() {
  const a = s.activation;
  return el("section", { class: "panel" }, el("h2", {}, "Or rehearse without an account"), a ? [el("p", {}, "The rehearsal runs on a simulated broker with real prices until " + clock(a.until) + "."), facts({ "Per trade": usd(a.order), "Per day": usd(a.day), "In total": usd(a.total), "Daily loss": usd(a.loss) }), el("p", {}),
      el("div", { class: "row" }, s.account === "rehearsal" ? [el("span", { class: "tag good" }, PHONE ? "The buttons use the rehearsal" : "The buttons and the robot use the rehearsal"), btn("Back to practice", { action: "account", to: "practice" })] : btn("Use the rehearsal", { action: "account", to: "rehearsal" }, "primary"), btn("End rehearsal", { action: "rehearse", stop: true })), s.account === "rehearsal" ? pages.Overview() : null]
    : [el("p", {}, "The same limits on a simulated broker."), limits(null), hold("Hold to start the rehearsal", () => ({ action: "rehearse", yes: true, ...typed() }))]);
}
const word = (x) => ({ PENDING: "Pending", PARTIAL: "Partly filled", FILLED: "Filled", REJECTED: "Rejected", UNKNOWN: "No reply yet", EXPIRED: "Not filled", RESTING: "Stop at the platform" }[x] || x);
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
      ...s.markets.filter((m) => m.symbol === o.symbol).map((m) => credit(m.source)),
      el("div", { id: "second" }), el("p", {}, el("small", { id: "left" })), go, el("p", {}), el("button", { class: "quietbtn", onclick: () => act({ action: "cancel" }) }, "Cancel"));
    if (!d.open) d.showModal();
  }
  $("#second").replaceChildren(...[o.opens && second(o.symbol, true)].flat(9).filter(Boolean));
  $("#left").textContent = `New price in ${o.left} seconds. Not sent if the price moves more than 0.5%.`;
}
$("#order").addEventListener("cancel", (e) => { e.preventDefault(); act({ action: "cancel" }); });

const face = (accent) => eyes(s.bot.key, accent);
function eyes(key, accent) {
  const f = { shiftforge: [[6, 5, 12, 3], [22, 5, 12, 3]], nightveil: [[8, 6, 9, 2], [10, 5, 5, 1], [23, 6, 9, 2], [25, 5, 5, 1]], tux: [[10, 3, 6, 8], [24, 3, 6, 8], [17, 11, 6, 2]], raster: [[9, 3, 5, 7], [26, 3, 5, 7], [16, 12, 8, 1]],
    keycap: [[8, 7, 2, 2], [10, 5, 4, 2], [14, 7, 2, 2], [24, 7, 2, 2], [26, 5, 4, 2], [30, 7, 2, 2], [19, 10, 2, 1]], drake: [[8, 4, 9, 6], [23, 4, 9, 6], [4, 1, 4, 3], [32, 1, 4, 3]] }[key];
  return el("svg", { viewBox: "0 -3 40 20" }, f.map(([x, y, width, height]) => el("rect", { x, y, width, height, fill: accent })));
}
function draw(force) {
  document.documentElement.style.setProperty("--accent", matchMedia("(prefers-color-scheme:light)").matches ? { shiftforge: "#c2570c", nightveil: "#7a45e0", tux: "#a87400", raster: "#0f8a3c", keycap: "#7c55c9", drake: "#976300" }[s.bot.key] : s.bot.accent);
  document.documentElement.style.setProperty("--ink", matchMedia("(prefers-color-scheme:light)").matches ? "#fff" : "#12151b");
  $("#face").replaceChildren(face(s.bot.accent)); $("#botname").textContent = s.bot.name; $("#botline").textContent = s.bot.line;
  for (const t of ["practice", "live"]) $("#tab-" + t).setAttribute("aria-selected", String(t === tab));
  $("#runstate").textContent = s.checking ? "Checking orders" : waits() ? "Waiting for prices" : s.paused ? "New trades paused" : s.auto ? "Trading for you" : "Asks you first";
  $("#pause").textContent = s.paused ? "Resume" : "Pause"; $("#pause").className = s.paused ? "primary" : "";
  $("#side").hidden = !PHONE && tab === "live"; document.body.classList.toggle("welcome", !!s.first || !s.terms.agreed); $(".body").classList.toggle("wide", tab === "live");
  if (menu !== tab + part) $("#side").replaceChildren(...SECTIONS.map((x) => el("button", { "aria-current": (x === part || (x === "More" && part in MORE)) && tab === "practice" ? "page" : false, onclick: () => go(x) }, PHONE && icon(x), PHONE ? { Overview: "Home", Connections: "Accounts" }[x] || x : x)));
  menu = tab + part;
  order();
  if (!s.terms.agreed) { agree(); return; }
  if (s.first) { welcome(force); return; }
  // Leave the page alone while somebody types or when nothing changed.
  const { offer, ...rest } = s, key = tab + part + JSON.stringify(rest, (k, v) => (k === "age" ? undefined : v)), m = $("#main"), typing = m.contains(document.activeElement) && document.activeElement.matches("input");
  if (m.querySelector(".hold.on") || (!force && (key === shown || typing))) return;
  const kept = Object.fromEntries([...m.querySelectorAll("input[id]")].filter((x) => x.value !== x.defaultValue).map((x) => [x.id, x.value]));
  shown = key;
  const at = [...m.querySelectorAll("button")].indexOf(document.activeElement);
  const bars = [tab === "practice" && real() ? el("div", { class: "bar" }, el("span", {}, el("b", {}, "Real money. "), `The buttons${PHONE ? "" : " and the robot"} use your account at ${s.account_name}.`), btn("Back to practice", { action: "account", to: "practice" })) : null, s.plus.soon && !s.streaming ? el("div", { class: "bar" }, el("span", {}, `Wick Plus ends in ${s.plus.left} ${s.plus.left === 1 ? "day" : "days"}. The bot keeps running its rule without it.`)) : null, s.fallen && !s.streaming ? el("div", { class: "bar" }, el("span", {}, "The account fell to your fall stop. New trades wait."), btn("I have seen this, continue", { action: "go_on" })) : null, tab === "practice" && s.account === "rehearsal" ? el("div", { class: "bar" }, "You see the live rehearsal, not practice.", btn("Back to practice", { action: "account", to: "practice" })) : null];
  m.replaceChildren(...[bars, tab === "live" ? live() : pages[part](), credits()].flat(9).filter(Boolean));
  for (const [id, v] of Object.entries(kept)) { const x = document.getElementById(id); if (x) x.value = v; }          // what the owner typed survives a refresh
  if (at >= 0) m.querySelectorAll("button")[at]?.focus();
}
// A click counts only if its button is still there when the finger leaves it. So no refresh while one is down, for at most 1.5 seconds.
let lost = 0, still = 0;
// The program behind this page has ended. Old prices would look like current ones, so they go.
function gone() {
  if (PHONE) return note("Wick does not answer. Close the app and open it again.", true);
  shown = "gone"; if ($("#order").open) $("#order").close();
  document.body.classList.add("welcome");
  $("#main").replaceChildren(...h1("Wick is closed", "Open the Wick app to go on. It opens a new page, so you can close this one."), el("p", {}, "While Wick is closed it buys nothing, and it does not watch the stops of its own practice account."));
}
addEventListener("pointerdown", () => { still = performance.now() + 1500; }, true);
for (const x of ["pointerup", "pointercancel"]) addEventListener(x, () => { still = performance.now() + 300; }, true);
async function load(force) {
  try {
    const a = await get();
    if (a.error && PHONE) { if (++lost > 5) note(a.error); return; }
    if (a.error) { $("#main").textContent = a.error; return; }
    s = a; lost = 0;
    if (force || shown === "gone" || performance.now() > still) draw(force || shown === "gone");
  } catch (e) { if (e instanceof TypeError && ++lost === 3) gone(); else if (!(e instanceof TypeError)) throw e; }
}
$("#pause").addEventListener("click", () => act({ action: s.paused ? "resume" : "pause" }));
for (const t of ["practice", "live"]) $("#tab-" + t).addEventListener("click", () => { tab = t; draw(true); });
if (PHONE) {
  // Android's back key: close the order, then the inner page, then leave Wick.
  window.wickBack = () => { if (s?.offer) act({ action: "cancel" }); else if (!s || !s.terms.agreed || s.first || (tab === "practice" && part === "Overview")) return false; else go(part in MORE && tab === "practice" ? "More" : "Overview"); return true; };
  document.body.classList.add("phone", PHONE);
  // Pages of the platforms open in the phone's browser, never inside Wick.
  addEventListener("click", (e) => { const a = e.target.closest("a[href]"); if (a) { e.preventDefault(); tell("open", a.href); } });
}
load(true); setInterval(() => !busy && !document.hidden && load(), 1000);
document.addEventListener("visibilitychange", () => !document.hidden && load(true));

// The live panel. It draws the state that a bot reports and sends button presses. It decides nothing itself.
// WickPanel(root, {send(name, arg, press) -> Promise<{ok, text}>}, {extra, overview, connections: elements, sections: [{id, name, el, first}]}) -> {show(state), lost(text)}
// link.checked() -> Promise<{rows}> gives stored decisions of the real bot, for a page that has no bot behind it.
// link.market() -> Promise<{groups: [{title, source, url, at, rows, error}]}> gives the genuine market prices with their sources.
window.WickPanel = (root, link, opts = {}) => {
  const $ = (t, a = {}, ...k) => { const e = document.createElement(t); for (const [n, v] of Object.entries(a)) n === 'class' ? e.className = v : n.startsWith('on') ? e.addEventListener(n.slice(2), v) : v !== false && v != null && e.setAttribute(n, v); e.append(...k.filter(x => x != null)); return e; };
  const set = (e, t, c) => { t = String(t); if (e.textContent !== t) e.textContent = t; if (c != null && e.className !== c) e.className = c; };
  const PLAN = {SHORT: 'Short term', MID: 'Mid term', LONG: 'Long term'};
  const WHY = {PLANNED_DEADLINE: 'planned date reached', REVISED_DEADLINE: 'extended date reached', PROTECTIVE_STOP: 'protective stop', TARGET_REACHED: 'profit target', THESIS_BROKEN: 'the reason for the trade no longer held', MANUAL: 'closed by you'};
  const usd = (v, sign) => { v = +v; const a = Math.abs(v), d = a && a < .005 ? 4 : 2; return (v < 0 ? '-' : sign && v > 0 ? '+' : '') + '$' + a.toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d}); };
  const px = v => v == null ? 'no price' : (+v).toLocaleString('en-US', {maximumFractionDigits: +v >= 1000 ? 2 : +v >= 20 ? 3 : 5});
  const when = t => t ? new Date(t).toLocaleString('en-CA', {timeZone: 'America/Santo_Domingo', dateStyle: 'short', timeStyle: 'short', hour12: false}).replace(',', '') : 'not set';
  const tone = v => +v < 0 ? 'm neg' : +v > 0 ? 'm pos' : 'm';
  let s = null, off = true, hide = false, section = 'overview', account = 'practice', busy = new Set();
  const press = () => (crypto.randomUUID ? crypto.randomUUID() : [...crypto.getRandomValues(new Uint8Array(16))].map(x => x.toString(16)).join(''));
  const say = (t, no) => set(note, t, 'wp-say' + (no ? ' no' : ''));
  async function send(name, arg = '') {
    const k = name + arg; if (off || busy.has(k)) return; busy.add(k); lock(); say('Sent. Waiting for the bot.');
    try { const r = await link.send(name, arg, press()); say(r.text, !r.ok); } catch { say('No answer from the bot. Look at the state before you press again.', true); }
    busy.delete(k); lock();
  }
  // a button that needs a second press within four seconds
  const twice = (text, sure, name, cls = 'risk') => { let t; const b = $('button', {type: 'button', class: cls, onclick: () => { if (b.dataset.sure) { clearTimeout(t); reset(); send(name, b.dataset.arg || ''); } else { b.dataset.sure = 1; b.textContent = sure; b.className = 'sure'; t = setTimeout(reset, 4000); } }}, text); const reset = () => { delete b.dataset.sure; b.textContent = text; b.className = cls; }; return b; };
  const mode = $('span', {class: 'wp-mode'}), state = $('b', {class: 'wp-state off'}, 'Connecting'), clock = $('span'), note = $('p', {class: 'wp-say', role: 'status', 'aria-live': 'polite'});
  const pause = $('button', {type: 'button', class: 'main', id: 'wp-pause', onclick: () => send(s.paused ? 'resume' : 'pause')}, 'Pause new entries');
  const ask = $('button', {type: 'button', id: 'wp-ask', onclick: () => s.auto && send('ask')}, 'Ask me first'), auto = $('button', {type: 'button', id: 'wp-auto', onclick: () => (!s.auto || s.paused) && send('auto')}, 'Trade for me');
  const who = $('p', {class: 'wp-small'});
  const all = twice('Close all positions', 'Press again to close all', 'close_all'), stop = twice('Stop the bot', 'Press again to stop', 'stop');
  const cam = $('button', {type: 'button', id: 'wp-hide', 'aria-pressed': 'false', onclick: () => { hide = !hide; root.classList.toggle('hide', hide); cam.setAttribute('aria-pressed', hide); say(hide ? 'Amounts are hidden and approvals are locked.' : ''); lock(); }}, 'Hide amounts');
  const num = l => { const b = $('b', {class: 'm'}); return [$('div', {}, $('span', {}, l), b), b]; };
  const [n1, eq] = num('Total value'), [n2, ch] = num('Change since the start'), [n3, cash] = num('Cash'), [n4, ic] = num('If all were closed now (estimate)');
  const warn = $('div'), offers = $('div'), noOffer = $('p', {class: 'wp-small'}), openList = $('div'), noOpen = $('p', {class: 'wp-small'}, 'No open position.'), closedList = $('div'), noClosed = $('p', {class: 'wp-small'}, 'None yet.'), prices = $('div'), orders = $('div'), noOrders = $('p', {class: 'wp-small'}, 'No order yet.'), log = $('div'), passed = $('div');
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), limits = $('p', {class: 'wp-small'});
  svg.setAttribute('role', 'img');
  root.classList.add('wp');
  const sec = (h, ...k) => $('section', {}, $('h3', {}, h), ...k), row = (...k) => $('div', {class: 'wp-row'}, ...k), small = t => $('p', {class: 'wp-small'}, t);
  const levels = $('div', {class: 'wp-levels', role: 'group', 'aria-label': 'Trading style'}), levelStop = $('p', {class: 'wp-note', hidden: ''}), real = $('div'), connection = $('dl', {class: 'wp-facts'}), badge = $('i', {hidden: ''}), openMarket = $('button', {type: 'button', class: 'link', onclick: () => go('market')}, 'Real market prices');
  const help = [['What does the bot do?', 'Once a day it checks each market with fixed rules and a small forecast model. If a trade passes every check, it shows you a card. With “Trade for me” it enters the trade by itself. With “Ask me first” it shows you a card and waits.'],
    ['What does “Hold to approve” do?', 'You see it only with “Ask me first”. It sends exactly the order on the card, once. A card stays open for up to an hour. If the price moved too far, nothing is sent and you can refresh it.'],
    ['What happens when I pause?', 'No new trade starts and waiting entries are cancelled. Stops and planned exits keep working.'],
    ['What is a protective stop?', 'A price at which the bot closes a trade to limit a loss. In a fast market the real price can be worse.'],
    ['Can I lose money?', 'Yes, with every style. Safe makes trades smaller and stops sooner, but it does not prevent losses. No style promises a profit.'],
    ['What if I stop the bot or switch off the computer?', 'Open positions stay open, and nobody watches the stops kept in this program until the bot runs again.']];
  const liveSteps = ['A completed trade on the broker’s practice system, from the bot’s own decision to its exit.', 'Your own broker account, and a key that can trade but cannot withdraw money.', 'The key is kept in your computer’s own key store, never in a chat, on a web page or on a robot.', 'You switch it on yourself with a limit for each order, each day and in total. It ends after 24 hours.', 'Letting the bot decide with real money is a separate choice. It is never taken over from Practice.', 'A legal check for the country where it is used.'];
  const bottom = $('div'), realBottom = $('div'), realSec = sec('Real market, the bot’s last check', realBottom);
  const views = {
    overview: [opts.overviewName || 'Overview', sec('Who decides about new trades', row(auto, ask), who), link.checked ? realSec : null, sec(link.checked || opts.overviewName ? 'Bottom line in the play market' : 'The bot’s bottom line', bottom, small('What the bot’s rules say now, not financial advice and no promise of a gain. “How sure” only counts the bot’s own closed trades in this run.')), sec('New trades', offers, noOffer, opts.overview), $('div', {class: 'wp-nums'}, n1, n2, n3, n4), $('div', {class: 'wp-two'}, sec('Open positions', openList, noOpen, row(all)), sec('Total value', svg))],
    market: ['Market', sec('Real market', small('Genuine prices, for you to look at. The bot does not trade on this list.'), real), sec('Prices the bot is using', $('p', {class: 'wp-small', id: 'wp-using'}), prices)],
    trades: ['Trades', $('div', {class: 'wp-two'}, $('div', {}, sec('Closed trades, result after fees', closedList, noClosed), sec('Trades the bot passed on', passed)), $('div', {}, sec('Orders', orders, noOrders), sec('What happened', log)))],
    risk: ['Risk', levelStop, sec('Trading style', small('A style can only make the bot’s fixed limits tighter. It changes new trades, not open ones.'), levels), limits],
    settings: ['Settings', opts.extra ? sec('Practice time', opts.extra) : null, sec('Streaming', row(cam), small('Hides every amount and locks approvals.')), link.canStop === false ? null : sec('Stop the bot', row(stop), small('Open positions stay open and are not watched until the bot runs again.'))],
    connections: ['Connections', sec('This bot', connection), ...(opts.connections || [])],
    help: ['Help', ...help.map(([q, a]) => sec(q, $('p', {}, a)))]
  };
  const order = [], extraViews = opts.sections || []; for (const x of extraViews) { views[x.id] = [x.name, x.el]; if (x.first) order.push(x.id); }
  order.push(...Object.keys(views).filter(k => !order.includes(k)));
  const tabs = {}, panes = {}, menu = $('nav', {class: 'wp-menu', 'aria-label': 'Sections'}), body = $('div', {class: 'wp-body'});
  for (const id of order) { const [name, ...k] = views[id]; tabs[id] = $('button', {type: 'button', id: 'wp-go-' + id, onclick: () => go(id)}, name, id === 'overview' ? badge : null); menu.append(tabs[id]); body.append(panes[id] = $('div', {id: 'wp-' + id}, $('h2', {}, name), ...k)); }
  const accounts = {practice: 'Practice', live: 'Live account'}, accTabs = Object.fromEntries(Object.entries(accounts).map(([id, name]) => [id, $('button', {type: 'button', role: 'tab', id: 'wp-tab-' + id, 'aria-controls': 'wp-acc-' + id, onclick: () => turn(id)}, name)]));
  const about = opts.about ? $('p', {class: 'wp-note wp-about'}, opts.about) : null;
  const practice = $('div', {id: 'wp-acc-practice', role: 'tabpanel', 'aria-labelledby': 'wp-tab-practice'}, $('div', {class: 'wp-top'}, mode, state, clock, pause), about, note, warn, $('div', {class: 'wp-main'}, menu, body));
  const live = $('div', {id: 'wp-acc-live', role: 'tabpanel', 'aria-labelledby': 'wp-tab-live'}, $('div', {class: 'wp-top'}, $('span', {class: 'wp-mode'}, 'LIVE'), $('b', {class: 'wp-state off'}, 'Switched off')), $('h2', {}, 'No live account is connected'),
    $('p', {}, 'This version refuses to trade with real money. No setting on this page changes that. Nothing you do under Practice touches a real account.'), sec('What must happen before it can be switched on', $('ol', {}, ...liveSteps.map(t => $('li', {}, t)))),
    sec('Before you think about real money', $('p', {}, 'In this project’s own study on past prices, buying and holding did better than the bot. A strategy that loses in practice will not get better with real money.')));
  root.replaceChildren($('div', {class: 'wp-tabs', role: 'tablist', 'aria-label': 'Account'}, ...Object.values(accTabs)), practice, live);
  noOffer.after(openMarket);
  function go(id, keep) { if (!views[id]) id = order[0]; section = id; for (const k in views) { panes[k].hidden = k !== id; tabs[k].setAttribute('aria-current', k === id ? 'page' : 'false'); } if (!keep) remember(); if (id === 'market') market(); if (s && id === 'overview') chart(); opts.onSection?.(id); }
  function turn(id, keep) { account = id; practice.hidden = id !== 'practice'; live.hidden = id !== 'live'; for (const k in accTabs) accTabs[k].setAttribute('aria-selected', k === id); if (!keep) remember(); if (s && id === 'practice') chart(); }
  const remember = () => { try { history.replaceState(null, '', '#/' + (account === 'live' ? 'live' : section)); } catch {} };
  let asked = 0;
  async function market() {
    clearTimeout(asked); if (section !== 'market' || account !== 'practice' || document.hidden || !link.market) { asked = setTimeout(market, 1000); return; }
    try { drawMarket(await link.market()); } catch { if (!real.children.length) real.replaceChildren($('p', {class: 'wp-small'}, 'The real market prices could not be loaded.')); else real.classList.add('stale'); }
    clearTimeout(asked); asked = setTimeout(market, opts.marketEvery || 5000);
  }
  function spark(line, up) { const n = 'http://www.w3.org/2000/svg', e = document.createElementNS(n, 'svg'), p = document.createElementNS(n, 'path'), lo = Math.min(...line), d = Math.max(...line) - lo || 1; e.setAttribute('viewBox', '0 0 100 30'); e.setAttribute('preserveAspectRatio', 'none'); e.setAttribute('aria-hidden', 'true'); e.setAttribute('class', 'wp-spark');
    p.setAttribute('d', 'M' + line.map((v, i) => (i * 100 / (line.length - 1)).toFixed(1) + ' ' + (28 - (v - lo) / d * 26).toFixed(1)).join('L')); for (const [k, v] of [['fill', 'none'], ['stroke', up ? 'var(--blue)' : 'var(--red)'], ['stroke-width', 2], ['vector-effect', 'non-scaling-stroke']]) p.setAttribute(k, v); e.append(p); return e; }
  function drawMarket(m) {
    real.classList.remove('stale');
    real.replaceChildren(...m.groups.map(g => $('div', {class: 'wp-group'}, $('h4', {}, g.title), g.error ? $('p', {class: g.rows.length ? 'wp-note' : 'wp-small'}, g.error) : null,
      ...g.rows.map(r => $('div', {class: 'wp-quote'}, $('b', {}, r.symbol), spark(r.line, r.line.at(-1) >= r.line[0]), $('span', {}, px(r.price)), $('span', {class: r.change < 0 ? 'neg' : 'pos'}, (r.change > 0 ? '+' : '') + r.change.toFixed(2) + '%'), $('span', {class: 'wp-small wide'}, `${px(r.low)} to ${px(r.high)}`))),
      g.source ? $('p', {class: 'wp-small'}, 'Source: ', $('a', {href: g.url, target: '_blank', rel: 'noopener noreferrer'}, g.source), `, ${g.daily ? 'rates of ' + g.at : when(g.at) + ' Santo Domingo'}. ${g.note}`) : null)));
  }
  // rows stay in place while their numbers change, so a button never moves away under a finger
  const list = (box, items, key, make, fill) => { const old = new Map([...box.children].map(e => [e.dataset.k, e])); items.forEach((x, i) => { const k = String(key(x)); let e = old.get(k); if (!e) { e = make(x); e.dataset.k = k; } old.delete(k); fill(e, x); if (box.children[i] !== e) box.insertBefore(e, box.children[i] || null); }); old.forEach(e => e.remove()); };
  function holdButton(id) {
    let t; const b = $('button', {type: 'button', class: 'main wp-hold'}, $('i'), $('span', {}, 'Hold to approve'));
    const go = () => { if (b.disabled || t) return; b.classList.add('on'); t = setTimeout(() => { end(); send('approve', id); }, 1000); }, end = () => { clearTimeout(t); t = 0; b.classList.remove('on'); };
    b.addEventListener('pointerdown', e => { if (e.button === 0) go(); }); for (const n of ['pointerup', 'pointerleave', 'pointercancel', 'blur', 'keyup']) b.addEventListener(n, end);
    b.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) { e.preventDefault(); go(); } }); b.addEventListener('contextmenu', e => e.preventDefault()); b.cancelHold = end; return b;
  }
  function makeOffer(p) {
    const e = $('article', {class: 'wp-card'}), r = e.r = {}, d = (l, v, m) => $('div', {}, $('dt', {}, l), $('dd', {class: m ? 'm' : ''}, v));
    r.hold = holdButton(p.id); r.no = $('button', {type: 'button', onclick: () => send('decline', p.id)}, 'Decline'); r.again = $('button', {type: 'button', class: 'main', onclick: () => send('refresh', p.id)}, 'Refresh preview'); r.age = $('span', {class: 'wp-small'});
    e.append($('h4', {}, `${p.side} ${p.symbol}`), $('p', {}, `${PLAN[p.plan] || p.plan}. ${p.why}`), $('dl', {}, d('Quantity', `${p.qty} ${p.unit}`, 1), d('Order', p.type), d('Price now', px(p.price)), d(p.side === 'BUY' ? 'Never pay more than' : 'Never sell below', px(p.limit)),
      d('Total at the limit, with fee', usd(p.total), 1), d('Costs in and out (estimate)', usd(p.costs), 1), d('Gain the bot expects', p.gain == null ? 'not estimated' : usd(p.gain, 1), 1), d('Loss if the stop is reached (estimate)', p.risk == null ? 'not known' : usd(-p.risk), 1), d('Planned exit', when(p.exit)), d('Protective stop', p.stop ? px(p.stop) : 'none')), $('div', {class: 'wp-row'}, r.hold, r.again, r.no, r.age));
    return e;
  }
  const makePos = t => { const e = $('div', {class: 'wp-pos'}), r = e.r = {a: $('b'), b: $('div', {class: 'wp-small'}), c: $('div', {class: 'wp-small'}), n: $('b'), i: $('div', {class: 'wp-small m'}), x: $('button', {type: 'button', class: 'risk', onclick: () => send('close', t.id)}, 'Close')}; e.append($('div', {}, r.a, r.b, r.c), $('div', {}, r.n, r.i, r.x)); return e; };
  const TONE = {'BUY NOW': 'buy', 'SELL SHORT': 'buy', SELL: 'sell', 'BUY BACK': 'sell', HOLD: 'keep', WAIT: 'keep', PAUSE: 'halt'};
  const makeBottom = () => { const e = $('div', {class: 'wp-bottom'}); e.a = $('b'); e.w = $('strong'); e.y = $('span'); e.r = $('span', {class: 'wp-small'}); e.append(e.a, e.w, $('div', {}, e.y, e.r)); return e; };
  const fillBottom = (e, b) => { set(e.a, b.symbol); set(e.w, b.word, TONE[b.word] || 'keep'); set(e.y, b.why); const r = b.record;
    set(e.r, [r && `${b.word === 'WAIT' || b.word === 'PAUSE' ? 'How sure when it says buy' : 'How sure'}: ${r.sure}. ${r.n ? `${r.n} closed trade${r.n > 1 ? 's' : ''} here, ${r.won} gained, ${hide ? 'average hidden' : usd(r.mean, 1) + ' on average after costs'}.` : 'No closed trade here yet.'}`, b.price && `Price ${b.price}.`, b.at && `Decided ${when(b.at)}.`, b.source].filter(Boolean).join(' ')); };
  const makeLine = () => { const e = $('div', {class: 'wp-line'}); e.a = $('span'); e.b = $('span'); e.append(e.a, e.b); return e; };
  function lock() {
    const dead = off || !s;
    for (const b of root.querySelectorAll('.wp-row button,.wp-pos button,.wp-note button,.wp-levels button,#wp-pause')) if (b !== cam && !b.closest('[data-free]')) b.disabled = dead;
    if (dead) { root.querySelectorAll('.wp-hold').forEach(b => b.cancelHold()); return; }
    pause.disabled = busy.has('pause') || busy.has('resume'); ask.disabled = busy.has('ask'); auto.disabled = busy.has('auto');
    for (const b of levels.children) b.disabled = busy.has('level' + b.dataset.k);
    for (const e of offers.children) { const p = e.p, wait = busy.has('approve' + p.id) || busy.has('refresh' + p.id) || busy.has('decline' + p.id); e.r.hold.disabled = wait || hide || !p.fresh || s.paused; e.r.no.disabled = e.r.again.disabled = wait; if (e.r.hold.disabled) e.r.hold.cancelHold(); }
    for (const e of openList.children) e.r.x.disabled = e.t.closing || e.t.status !== 'OPEN' || busy.has('close' + e.t.id);
  }
  function chart() {
    if (!svg.clientWidth) return;
    const h = s.history || [], W = svg.clientWidth || 600, H = 190, L = 62; svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('aria-label', 'Total value over time'); const out = [];
    const el = (n, a, t) => { const e = document.createElementNS('http://www.w3.org/2000/svg', n); for (const k in a) e.setAttribute(k, a[k]); if (t) e.textContent = t; out.push(e); };
    if (h.length > 1) {
      const T = h.map(x => +new Date(x[0])), V = h.map(x => +x[1]), st = +s.start; let lo = Math.min(st, ...V), hi = Math.max(st, ...V); const pad = (hi - lo) * .1 || .01; lo -= pad; hi += pad;
      const X = t => L + (t - T[0]) / (T.at(-1) - T[0] || 1) * (W - L - 6), Y = v => H - 26 - (v - lo) / (hi - lo) * (H - 36);
      for (const v of [lo + pad, (lo + hi) / 2, hi - pad]) { el('line', {x1: L, x2: W - 6, y1: Y(v), y2: Y(v), stroke: 'var(--line)'}); el('text', {x: L - 8, y: Y(v) + 4, 'text-anchor': 'end', class: 'm'}, hide ? '' : usd(v)); }
      el('line', {x1: L, x2: W - 6, y1: Y(st), y2: Y(st), stroke: 'var(--soft)', 'stroke-dasharray': '5 5'}); el('path', {d: 'M' + T.map((t, i) => X(t).toFixed(1) + ' ' + Y(V[i]).toFixed(1)).join('L'), fill: 'none', stroke: 'var(--blue)', 'stroke-width': 2.5, 'stroke-linejoin': 'round'});
      el('text', {x: L, y: H - 6}, when(h[0][0])); el('text', {x: W - 6, y: H - 6, 'text-anchor': 'end'}, when(h.at(-1)[0]));
    } else el('text', {x: 0, y: 40}, 'The line starts with the next valuation.');
    svg.replaceChildren(...out);
  }
  function show(x) {
    if (x.starting) { off = true; set(state, 'Starting', 'wp-state off'); lock(); return; }
    s = x; off = !!x.stopping;
    const replay = x.practice && x.prices_from; set(mode, replay ? `PLAY MONEY, real ${replay} prices` : x.practice ? 'PRACTICE, invented prices' : x.mode === 'paper' ? 'PAPER, no real money' : 'SHADOW, real prices, simulated money');
    set(state, x.stopping ? 'Stopping' : x.finished ? 'The practice market has ended' : x.at_end ? 'At the newest real price' : x.paused ? 'New entries paused' : x.auto ? 'Running, trades for you' : 'Running, asks you first', 'wp-state' + (x.stopping || x.finished ? ' off' : x.paused ? ' paused' : ''));
    set(clock, `${replay ? 'Replay, now at' : x.practice ? 'Practice time' : 'As of'} ${when(x.now)}`);
    set(pause, x.paused ? 'Resume new entries' : 'Pause new entries'); ask.setAttribute('aria-pressed', !x.auto); set(who, x.auto ? (x.paused ? 'Trade for me is chosen, but new entries are paused. Press it again to go on.' : 'The bot buys and sells by itself, inside its limits. It asks you nothing.') : 'The bot shows you each trade and waits for your approval.'); auto.setAttribute('aria-pressed', x.auto);
    set(eq, usd(x.equity)); const c = x.equity - x.start; set(ch, usd(c, 1), tone(c)); set(cash, usd(x.cash)); set(ic, usd(x.if_closed));
    const venue = {binance: 'Binance', oanda: 'OANDA', alpaca: 'Alpaca'}[x.venue] || 'the broker', styles = {safe: 'Safe', balanced: 'Balanced', aggressive: 'Aggressive'}, pc = v => +(v * 100).toFixed(1) + '%';
    list(levels, x.levels || [], y => y.name, y => { const b = $('button', {type: 'button', onclick: () => s.level !== y.name && send('level', y.name)}); b.append($('b', {}, styles[y.name]), $('span', {}, y.share === 1 ? 'The bot’s full trade size' : `${pc(y.share)} of the bot’s full trade size, or the smallest order the market takes`), $('span', {}, `No new trades after losing ${pc(y.day)} in a day or ${pc(y.peak)} from the peak`)); return b; }, (b, y) => b.setAttribute('aria-pressed', y.name === x.level));
    levelStop.hidden = !x.level_stop; set(levelStop, x.level_stop || ''); badge.hidden = !x.previews.length; set(badge, x.previews.length || '');
    const using = root.querySelector('#wp-using'); set(using, replay ? `Real ${replay} prices of the last weeks, replayed hour by hour.` : x.practice ? 'Invented prices of the practice market. They are not the real market above.' : `Live prices from ${venue}.`);
    list(connection, [['Money', x.mode === 'paper' ? 'Broker’s practice account' : 'Simulated on this computer'], ['Prices', replay ? `Real, from ${replay}, replayed` : x.practice ? 'Invented' : 'Live, from ' + (venue)], ['Instruments', x.prices.map(p => p.symbol).join(', ')], ['Last report', when(x.now)], ['Real money', 'Switched off']], y => y[0], y => { const e = $('div', {}, $('dt', {}, y[0])); e.v = $('dd'); e.append(e.v); return e; }, (e, y) => set(e.v, y[1]));
    const w = [x.review_needed && {k: 'review', t: 'The account and the records disagree. New entries are blocked until this is reviewed. Exits continue.'}, x.uncertain && {k: 'uncertain', t: 'An order has no answer from the broker yet. The bot is checking. Approvals wait.'}, x.level_stop && {k: 'level', t: `${x.level_stop} Exits continue. See Risk.`}, ...x.halts.map(h => ({k: h.scope, t: `${h.scope === 'PORTFOLIO' ? 'Whole account' : h.scope}: new entries stopped after ${h.why === 'DRAWDOWN_HALT' ? 'a large loss from the high' : 'a daily loss'}. Exits continue.`, r: h.release}))].filter(Boolean);
    list(warn, w, y => y.k, y => { const e = $('div', {class: 'wp-note'}); e.a = $('span'); e.append(e.a); if (y.r) { const b = twice('Allow entries again', 'Press again to allow', 'reset_halt'); b.dataset.arg = y.k; b.style.marginLeft = '12px'; e.append(b); } return e; }, (e, y) => set(e.a, y.t));
    const src = replay ? `Real ${replay} price.` : x.practice ? 'Invented prices.' : `Source: ${venue}.`; list(bottom, x.bottom || [], b => b.symbol, makeBottom, (e, b) => { const q = x.prices.find(p => p.symbol === b.symbol); fillBottom(e, {...b, price: q && q.mid != null ? px(q.mid) + (q.at && !x.practice ? ' at ' + when(q.at).slice(11) : '') : '', source: src}); });
    list(offers, x.previews, p => p.id, makeOffer, (e, p) => { e.p = p; e.classList.toggle('old', !p.fresh); e.r.again.hidden = p.fresh; e.r.hold.hidden = !p.fresh; set(e.r.age, p.fresh ? `Good for ${Math.max(1, Math.ceil((p.life - p.age) / 60))} more minutes` : 'Too old to approve. No order was sent.'); });
    noOffer.hidden = x.previews.length > 0; set(noOffer, `${x.paused ? 'Nothing. New entries are paused.' : x.auto ? 'The bot enters trades by itself. Nothing needs your approval.' : 'Nothing. A card appears here when the bot finds a trade.'}${x.next ? ` It next looks for trades at ${when(x.next)}.` : ''}`);
    const op = x.trades.filter(t => t.status !== 'CLOSED'), cl = x.trades.filter(t => t.status === 'CLOSED');
    list(openList, op, t => t.id, makePos, (e, t) => { e.t = t; const r = e.r; set(r.a, `${t.symbol}, ${t.status === 'PLANNED' ? (t.side === 'LONG' ? 'to buy' : 'to sell short') : t.side === 'LONG' ? 'bought' : 'sold short'}`); set(r.b, `${PLAN[t.plan]}. ${t.status === 'PLANNED' ? 'Entry order waiting.' : t.closing ? 'Closing.' : `Planned exit ${when(t.original)}.`}`);
      set(r.c, t.extended ? `Extended to ${when(t.deadline)}. ${t.extension_reason}` : ''); set(r.n, t.net == null ? '' : usd(t.net, 1), tone(t.net)); set(r.i, t.if_closed == null ? '' : `${usd(t.if_closed, 1)} if closed now (estimate)`); }); noOpen.hidden = op.length > 0;
    list(closedList, cl, t => t.id, makeLine, (e, t) => { set(e.a, `${t.symbol}, ${PLAN[t.plan].toLowerCase()}: ${WHY[t.exit_reason] || (t.exit_reason || '').toLowerCase().replaceAll('_', ' ')}`); set(e.b, usd(t.net, 1), tone(t.net)); }); noClosed.hidden = cl.length > 0;
    list(prices, x.prices, p => p.symbol, makeLine, (e, p) => { set(e.a, p.symbol); set(e.b, px(p.mid) + (p.state === 'ok' ? '' : p.state === 'closed' ? ', market closed' : ', OLD PRICE'), p.state === 'stale' ? 'bad' : ''); });
    list(orders, x.orders, o => o.id, makeLine, (e, o) => { set(e.a, `${o.for} ${o.symbol}`); set(e.b, o.state + (o.state === 'partly filled' ? ` ${o.filled} of ${o.qty}` : ''), ['rejected', 'checking with the broker'].includes(o.state) ? 'bad' : ''); }); noOrders.hidden = x.orders.length > 0;
    list(log, x.log.slice(0, 8), l => l.at + l.text, () => { const e = $('p'); e.a = $('span', {class: 'wp-small'}); e.b = $('span'); e.append(e.a, ' ', e.b); return e; }, (e, l) => { set(e.a, when(l.at).slice(5)); set(e.b, l.text); });
    list(passed, x.passed.slice(0, 5), (l) => l.at + l.symbol + l.plan, () => $('p', {class: 'wp-small'}), (e, l) => set(e, `${l.symbol}, ${(PLAN[l.plan] || '').toLowerCase()}: ${l.why}`));
    set(limits, `Fixed limit: ${usd(x.limit)} for each instrument. No button can raise it.`);
    chart(); lock();
  }
  const lost = t => { off = true; set(state, t || 'No connection to the bot', 'wp-state off'); if (s) set(clock, `Last known state from ${when(s.now)}. The buttons are off.`); lock(); };
  if (link.checked) link.checked().then(r => list(realBottom, r.rows, b => b.symbol, makeBottom, fillBottom)).catch(() => realBottom.replaceChildren(small('The last check could not be loaded.')));
  const at = location.hash.startsWith('#/') ? location.hash.slice(2) : ''; go(at === 'live' ? order[0] : at || order[0], true); turn(at === 'live' ? 'live' : 'practice', true);
  lock();
  return {go, show, lost, say};
};

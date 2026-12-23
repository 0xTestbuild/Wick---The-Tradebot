"""The owner's controls on a running bot: pause, resume, approve or decline an entry, close a position, choose who decides.

They act on the engine from outside and change none of its rules. An owner can only hold back or end what the bot would do:
no control raises a limit, picks a trade the strategy did not find, or switches to live money. Exits are never held back.

All commands run on the engine's own thread. The one exception is the pause flag, which is set at once, so an entry that is
being decided at that moment is already stopped.
"""
from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from .calendars import get_calendar
from .config import INSTRUMENTS
from .costs import sellable
from .engine import PORTFOLIO, Candidate, Engine, Scan
from .models import OrderState
from .util import D, D0, ceil_step, ds, floor_step, iso, money

DEMO_LIFE_S = 3600                               # with demo money a card stays open as long as its entry window. The price limit and every check still apply
PREVIEW_LIFE_S = 60                              # how long a preview may be approved before it must be read again
KEY = "owner:control"
# Each level: share of the size the bot itself would take, and the losses of the whole account at which new entries stop.
# Aggressive is the bot's own fixed limits, so a level can only make them tighter.
LEVELS = {"safe": (D("0.25"), D("0.02"), D("0.06")), "balanced": (D("0.5"), D("0.03"), D("0.10")), "aggressive": (D("1"), D("0.05"), D("0.15"))}
LIVE_ORDER = {"INTENT": "sending", "SUBMITTED": "pending", "ACKNOWLEDGED": "pending", "UNKNOWN": "checking with the broker", "PARTIALLY_FILLED": "partly filled", "CANCEL_REQUESTED": "cancelling",
              "FILLED": "filled", "CANCELED": "cancelled", "REJECTED": "rejected", "EXPIRED": "expired"}


class Refused(ValueError):
    """The command was understood and not carried out. The text says why."""


class Preview:
    def __init__(self, pid: str, c: Candidate, sc: Scan, made: float, at: datetime):
        self.id, self.c, self.sc, self.made, self.at = pid, c, sc, made, at


class Control:
    def __init__(self, eng: Engine, *, tick: Callable[[], float] = time.monotonic, life_s: float = PREVIEW_LIFE_S, start_auto: bool = False, start_level: str = "balanced"):
        self.eng, self.tick, self.life_s = eng, tick, life_s
        self.lock = threading.RLock()                                      # held while the engine works
        self.previews: OrderedDict[str, Preview] = OrderedDict()
        self.results: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.log: list[dict[str, str]] = []
        self._n = 0
        self.history: list[tuple[str, str]] = []                           # total value over time, for the chart of the page
        self.stop_requested = False
        kv = eng.kv(KEY) or {}
        self.pause_flag = bool(kv.get("paused", False))
        self.chosen = bool(kv.get("chosen", False))                        # the owner pressed one of the two buttons, so a restart keeps that choice
        self.auto = bool(kv["auto"]) if self.chosen else start_auto or bool(kv.get("auto", False))
        self.level = kv["level"] if kv.get("level") in LEVELS else start_level
        self._admit = eng._admit
        eng._admit = self._gate                                            # type: ignore[method-assign]

    # --- between the strategy and the order --------------------------------------------------------------------------------
    def _gate(self, c: Candidate, sc: Scan) -> None:
        if self.pause_flag:
            self._skip(c, sc, "PAUSED_BY_OWNER", "You paused new entries.")
        elif why := self.level_stop():
            self._skip(c, sc, "RISK_LEVEL_STOP", why)
        elif (small := self._sized(c, sc)) is None:
            pass                                                            # the engine has recorded why
        elif self.auto:
            self._admit(small, sc)
        else:
            self._offer(small, sc)

    def level_stop(self) -> str | None:
        """Why the chosen level allows no new entry now. It ends when the account recovers or the owner chooses another level."""
        sc = self.eng.scopes.get(PORTFOLIO)
        if sc is None:
            return None
        _, day, peak = LEVELS[self.level]
        eq = self.eng._portfolio_equity()
        for start, most, what in ((sc.day_start, day, "since the start of the day"), (sc.hwm, peak, "from its highest value")):
            if start > 0 and (start - eq) / start >= most:
                return f"The account is down {most:.0%} or more {what}. The {self.level} level allows no new trade then."
        return None

    def _sized(self, c: Candidate, sc: Scan) -> Candidate | None:
        """The trade at the size of the chosen level, but not below the smallest order the venue takes. The engine calculates it
        again with a smaller risk share, so that costs, checks and records belong to the size that is really sent."""
        share, eng, r = LEVELS[self.level][0], self.eng, self.eng.broker.rules(c.symbol)
        want = D(c.detail["sizing"]["wanted_qty"])
        if share == 1 or want <= 0 or c.signal.inputs.get("fixed_qty") is not None:
            return c
        low = min(x for x in (c.bound, c.quote.bid, c.stop_price) if x)
        least = max(r.min_qty, ceil_step(r.min_notional / low, r.qty_step))
        while least < c.qty and not sellable(r, least * (1 - r.fee_rate) if r.fee_asset == "received" and r.accounting == "spot" else least, low) > 0:
            least += max(r.qty_step, ceil_step(least / 100, r.qty_step))
        qty = max(floor_step(c.qty * share, r.qty_step), least)
        if qty >= c.qty:
            return c
        cfg = eng.cfg
        h = cfg.horizons[c.category]
        part = h.model_copy(update={"risk_fraction": h.risk_fraction * (qty + r.qty_step / 2) / want})
        try:
            eng.cfg = cfg.model_copy(update={"horizons": {**cfg.horizons, c.category: part}})
            return eng._evaluate(c.symbol, c.category, sc)
        finally:
            eng.cfg = cfg

    def _skip(self, c: Candidate, sc: Scan, code: str, why: str) -> None:
        self.eng._skip(c.symbol, c.category, code, c.signal, c.regime, sc, c.detail, c.forecast, why)

    def _offer(self, c: Candidate, sc: Scan) -> Preview:
        self._n += 1
        p = Preview(f"{self.eng.run_id}:P{iso(self.eng.now())}:{self._n}", c, sc, self.tick(), self.eng.now())
        self.previews[p.id] = p
        self._say(f"{c.symbol}: the bot found a trade and waits for your answer.")
        return p

    def fresh(self, p: Preview) -> bool:
        return self.tick() - p.made <= self.life_s

    def expire(self) -> None:
        """An unanswered preview ends with its entry window. The refusal is recorded."""
        self._enter_waiting()
        for p in list(self.previews.values()):
            if self.eng.now() >= p.sc.expires:
                del self.previews[p.id]
                self._skip(p.c, p.sc, "NOT_APPROVED_IN_TIME", "You did not approve it before its entry window ended.")
                self._say(f"{p.c.symbol}: not approved in time, so no order was sent.")

    def _enter_waiting(self) -> int:
        """When the bot decides, nothing may keep waiting for an answer. Every check runs again at this moment, as for a press of the owner."""
        if not self.auto or self.pause_flag or self.eng.om.uncertain():
            return 0
        n = len(self.eng.trades)
        for p in [p for p in self.previews.values() if self.eng.now() < p.sc.expires]:
            del self.previews[p.id]
            if why := self.level_stop():
                self._skip(p.c, p.sc, "RISK_LEVEL_STOP", why)
            elif c := self._again(p):
                self._admit(c, p.sc)
        return len(self.eng.trades) - n

    # --- commands ----------------------------------------------------------------------------------------------------------
    def _say(self, text: str) -> None:
        self.log = [{"at": iso(self.eng.now()), "text": text}, *self.log[:39]]

    def _save(self) -> None:
        with self.eng.store.tx():
            self.eng.put(KEY, {"paused": self.pause_flag, "auto": self.auto, "chosen": self.chosen, "level": self.level})

    def command(self, cid: str, name: str, arg: str = "") -> dict[str, Any]:
        """Carry out one press of a button. The same press sent twice is answered from memory and never done twice."""
        with self.lock:
            if cid in self.results:
                return self.results[cid]
            fn = {"pause": self._pause, "resume": self._resume, "auto": self._auto, "ask": self._ask, "level": self._level, "approve": self._approve, "decline": self._decline, "refresh": self._refresh, "close": self._close,
                  "close_all": self._close_all, "reset_halt": self._reset_halt, "stop": self._stop}.get(name)
            try:
                if fn is None:
                    raise Refused("This control does not exist.")
                out = {"ok": True, "text": fn(arg)}
            except Refused as e:
                out = {"ok": False, "text": str(e)}
            with self.eng.store.tx():
                self.eng.ledger.event("OWNER_COMMAND", self.eng.now(), {"command": name, "argument": arg, "press": cid} | out)
            self._say(out["text"])
            self.results[cid] = out
            while len(self.results) > 500:
                self.results.popitem(last=False)
            return out

    def _pause(self, _: str) -> str:
        self.pause_flag = True
        self._save()
        n = 0
        for p in list(self.previews.values()):
            del self.previews[p.id]
            self._skip(p.c, p.sc, "PAUSED_BY_OWNER", "You paused new entries.")
        for o in [o for o in self.eng.om.orders.values() if o.purpose == "entry" and o.state != OrderState.CANCEL_REQUESTED]:
            self.eng.om.request_cancel(o, "the owner paused new entries")
            n += 1
        self.eng.om.drain()
        return "New entries are paused. Stops and planned exits keep working." + (f" {n} waiting entry order{'s' if n != 1 else ''} asked to cancel." if n else "")

    def _resume(self, _: str) -> str:
        if self.eng.blocked:
            raise Refused("Not resumed. The account and the records disagree, and that must be reviewed first.")
        if self.eng.om.uncertain():
            raise Refused("Not resumed. An earlier order has no answer from the broker yet. Try again when it is settled.")
        self.pause_flag = False
        self._save()
        return "New entries are allowed again."

    def _auto(self, _: str) -> str:
        self.auto = self.chosen = True
        if self.pause_flag and not self.eng.blocked and not self.eng.om.uncertain():
            self.pause_flag = False                                         # who asks the bot to trade does not want it to stand still
        self._save()
        n = self._enter_waiting()
        return "The bot now trades for you and does not ask, inside its fixed limits. This stays on after a restart." + (f" {n} waiting trade{'s' if n != 1 else ''} entered." if n else "") + (
            " New entries are still paused until the records are checked." if self.pause_flag else "")

    def _ask(self, _: str) -> str:
        self.auto, self.chosen = False, True
        self._save()
        return "The bot now asks you before every new trade."

    def _level(self, name: str) -> str:
        if name not in LEVELS:
            raise Refused("This trading style does not exist.")
        self.level = name
        self._save()
        share, day, peak = LEVELS[name]
        return f"Trading style: {name}. New trades use {share:.0%} of the bot's full size and stop after a daily loss of {day:.0%} or a fall of {peak:.0%} from the peak. Open positions stay as they are."

    def _take(self, pid: str) -> Preview:
        p = self.previews.get(pid)
        if p is None:
            raise Refused("This preview is no longer open. No order was sent for this press.")
        return p

    def _again(self, p: Preview) -> Candidate | None:
        """Every check of the strategy, the limits and the price, at this moment. A refusal is recorded by the engine."""
        c = self.eng._evaluate(p.c.symbol, p.c.category, p.sc)
        return c and self._sized(c, p.sc)

    def _approve(self, pid: str) -> str:
        p, eng = self._take(pid), self.eng
        c = p.c
        if self.pause_flag:
            raise Refused("New entries are paused. Resume first.")
        if eng.om.uncertain():
            raise Refused("Wait: an earlier order has no answer from the broker yet.")
        if not self.fresh(p):
            raise Refused("This preview is too old. Refresh it and read it again.")
        if why := self.level_stop():
            raise Refused(why + " No order was sent.")
        now = self._again(p)
        if now is None:
            del self.previews[pid]
            raise Refused(f"{c.symbol}: the bot's own checks no longer allow this trade. No order was sent.")
        price = now.quote.ask if c.signal.direction > 0 else now.quote.bid
        if now.signal.direction != c.signal.direction or (price > c.bound if c.signal.direction > 0 else price < c.bound):
            raise Refused("The price has moved past the limit you saw. Refresh the preview and read it again.")
        if now.qty < c.qty * Decimal("0.98"):
            raise Refused("The size the limits allow is smaller now. Refresh the preview and read it again.")
        del self.previews[pid]
        before = len(eng.trades)
        self._admit(c, p.sc)                                                # the exact quantity and price limit that were shown
        if len(eng.trades) == before:
            raise Refused(f"{c.symbol}: the money for this trade is in use now. No order was sent.")
        return f"{c.symbol}: approved. The order was sent once."

    def _decline(self, pid: str) -> str:
        p = self._take(pid)
        del self.previews[pid]
        self._skip(p.c, p.sc, "DECLINED_BY_OWNER", "You declined this trade.")
        return f"{p.c.symbol}: declined. No order was sent."

    def _refresh(self, pid: str) -> str:
        p = self._take(pid)
        c = self._again(p)
        del self.previews[pid]
        if c is None:
            raise Refused(f"{p.c.symbol}: the bot's own checks no longer allow this trade.")
        self._offer(c, p.sc)
        return f"{c.symbol}: new preview."

    def _close(self, tid: str) -> str:
        tr = next((t for t in self.eng.open.values() if t.trade_id.rsplit(":", 1)[-1] == tid), None)
        if tr is None or tr.status != "OPEN":
            raise Refused("This position is not open any more.")
        if tr.exit_requested_at:
            raise Refused(f"{tr.symbol}: an exit is already on its way.")
        self.eng.request_exit(tr, "MANUAL", "The owner asked to close it.", {"by": "owner"})
        is_open = get_calendar(INSTRUMENTS[tr.symbol].calendar).is_open(self.eng.now())
        return f"{tr.symbol}: " + ("closing at the next price." if is_open else "it will be closed when the market opens.")

    def _close_all(self, _: str) -> str:
        if not self.pause_flag:
            self._pause("")
        ts = [t for t in self.eng.open.values() if t.status == "OPEN" and not t.exit_requested_at]
        for t in ts:
            self.eng.request_exit(t, "MANUAL", "The owner asked to close every position.", {"by": "owner"})
        return (f"Closing {len(ts)} position{'s' if len(ts) != 1 else ''}. " if ts else "Nothing was open. ") + "New entries are paused."

    def _reset_halt(self, scope: str) -> str:
        sc = self.eng.scopes.get(scope)
        if sc is None or sc.dd_since is None:
            raise Refused("There is no loss stop to release here.")
        self.eng.reset_drawdown(scope, "owner", "released with the button on the control page")
        return f"The loss stop of {'the whole account' if scope == PORTFOLIO else scope} was released."

    def _stop(self, _: str) -> str:
        self.stop_requested = True
        return "The bot stops after this round. Open positions stay open and are not watched until it runs again."

    # --- what the page shows ---------------------------------------------------------------------------------------------------
    def _preview(self, p: Preview) -> dict[str, Any]:
        c, buy = p.c, p.c.signal.direction > 0
        e, px = c.detail["economics"], c.quote.ask if buy else c.quote.bid
        return {"id": p.id, "symbol": c.symbol, "side": "BUY" if buy else "SELL SHORT", "qty": ds(c.qty), "unit": INSTRUMENTS[c.symbol].base, "type": "Market order with a price limit", "price": ds(px), "limit": ds(c.bound),
                "total": ds(c.exposure), "costs": ds(e["round_trip_cost_usd"]), "gain": ds(e["net_edge_usd"]) if e["net_edge_usd"] is not None else None, "plan": c.category.value, "risk": ds(money(abs(px - c.stop_price) * c.qty * self.eng.rate(INSTRUMENTS[c.symbol].quote)[0] + e["round_trip_cost_usd"])) if c.stop_price else None,
                "exit": iso(c.plan.target_review) if c.plan else None, "stop": ds(c.stop_price) if c.stop_price else None, "why": c.signal.thesis, "age": round(self.tick() - p.made, 1), "life": self.life_s, "fresh": self.fresh(p),
                "ends": iso(p.sc.expires)}

    def _trade(self, t: Any, ext: dict[str, str]) -> dict[str, Any]:
        x = {"id": t.trade_id.rsplit(":", 1)[-1], "symbol": t.symbol, "plan": t.category, "status": t.status, "side": "LONG" if t.direction > 0 else "SHORT", "opened": iso(t.opened_at) if t.opened_at else None,
             "original": iso(t.original_deadline) if t.original_deadline else None, "deadline": iso(t.active_deadline) if t.active_deadline else None, "extended": bool(t.extensions), "extension_reason": ext.get(t.trade_id, ""),
             "closing": bool(t.exit_requested_at) and t.status == "OPEN", "exit_reason": t.exit_reason, "closed": iso(t.closed_at) if t.closed_at else None}
        if t.status in ("OPEN", "CLOSED"):
            m, n = self.eng.trade_net(t.trade_id)
            x |= {"net": ds(m), "if_closed": ds(n)}
        return x

    def _bottom(self, sym: str, price: str) -> dict[str, Any]:
        """One word for one market, and why. It repeats what the rules, the limits and the owner have already decided and judges nothing itself."""
        eng = self.eng
        ts = [t for t in eng.open.values() if t.symbol == sym]
        held = [t for t in ts if t.status == "OPEN"]
        offers = [p for p in self.previews.values() if p.c.symbol == sym]
        checks = eng.store.all("SELECT reason, scheduled_for FROM decisions WHERE run_id=? AND symbol=? AND action='SKIP' ORDER BY rowid DESC LIMIT 6", (eng.run_id, sym))
        at = max((r[1] for r in checks if r[1]), default=None)
        halt = eng.halted(eng._sleeve_of[sym])

        # How often the bot was right here in this run, after costs. Fewer than 30 closed trades say very little.
        past = [eng.trade_net(t.trade_id)[0] for t in eng.trades.values() if t.symbol == sym and t.status == "CLOSED"]
        mean = sum(past, D0) / len(past) if past else D0
        record = {"n": len(past), "won": sum(x > 0 for x in past), "mean": ds(money(mean)) if past else None, "sure": "Medium" if len(past) >= 30 and mean > 0 else "Low"}

        def say(word: str, why: str, when: str | None = None) -> dict[str, Any]:
            return {"symbol": sym, "word": word, "why": why.strip(), "at": when, "record": record}
        if going := [t for t in held if t.exit_requested_at]:
            return say("SELL" if going[0].direction > 0 else "BUY BACK", "The bot is closing this position.", iso(going[0].exit_requested_at))
        if new := [p for p in offers if self.fresh(p)]:
            c = new[0].c
            return say("BUY NOW" if c.signal.direction > 0 else "SELL SHORT", f"{c.signal.thesis} Every check passed. " + ("The bot enters it by itself." if self.auto else "Read the card before you approve."), iso(new[0].at))
        if held:
            return say("HOLD", "The position is open and no exit rule applies.", iso(held[0].opened_at) if held[0].opened_at else None)
        if self.pause_flag:
            return say("PAUSE", "You paused new entries.")
        if eng.blocked or eng.om.uncertain():
            return say("PAUSE", "The bot is checking its records with the account.")
        if halt or self.level_stop():
            return say("PAUSE", self.level_stop() or "New entries stopped after a loss.")
        if price == "stale":
            return say("PAUSE", "The price is too old to decide on.")
        if offers:
            return say("WAIT", "The suggestion is too old. Refresh its card to check it again.", iso(offers[0].at))
        if ts:
            return say("WAIT", "The order was sent and waits to be filled.", iso(ts[0].created_at))
        if price == "closed" and not at:
            return say("WAIT", "The market is closed.")
        if at:
            return say("WAIT", " ".join(dict.fromkeys(r[0] for r in checks if r[1] == at)), at)
        return say("WAIT", "The bot has not made its first daily check yet.")

    def _remember(self, at: str, equity: str) -> None:
        if not self.history or self.history[-1][0] != at:
            self.history.append((at, equity))
        if len(self.history) > 600:
            self.history = [*self.history[:-1:2], self.history[-1]]

    def state(self) -> dict[str, Any]:
        with self.lock:
            eng, now, st = self.eng, self.eng.now(), self.eng.store
            vals = {s: eng.value(s) for s in eng.ledger.sleeves}
            start = sum((x.initial_usd for x in eng.ledger.sleeves.values()), D0)
            total = lambda k: sum((v[k] for v in vals.values()), D0)        # noqa: E731
            ext = {r[0]: r[1] for r in st.all("SELECT trade_id, reason FROM extension_reviews WHERE run_id=? AND outcome='approved'", (eng.run_id,))}
            prices = []
            for s in eng.cfg.symbols:
                q, is_open = eng.market.quote(s), get_calendar(INSTRUMENTS[s].calendar).is_open(now)
                prices.append({"symbol": s, "bid": ds(q.bid) if q else None, "ask": ds(q.ask) if q else None, "mid": ds(q.mid) if q else None, "at": iso(q.ts) if q else None,
                               "state": "closed" if not is_open else "ok" if q and eng.fresh(s) else "stale"})
            orders = [{"id": r["order_id"].rsplit(":", 1)[-1], "symbol": r["symbol"], "for": {"entry": "Open", "exit": "Close", "protect": "Stop"}.get(d["purpose"], d["purpose"]), "side": d["side"], "qty": d["qty"],
                       "filled": d.get("filled_qty", "0"), "state": LIVE_ORDER.get(r["state"], r["state"].lower()), "at": d["created_at"]}
                      for r in st.all("SELECT order_id, symbol, state, doc FROM orders WHERE run_id=? ORDER BY rowid DESC LIMIT 12", (eng.run_id,)) for d in [json.loads(r["doc"])]]
            ts = [t for t in eng.trades.values() if t.status in ("OPEN", "PLANNED")] + [t for t in list(eng.trades.values())[::-1] if t.status == "CLOSED"][:15]
            halts = [{"scope": n, "why": h, "release": sc.dd_since is not None} for n, sc in eng.scopes.items() if (h := sc.halted(now))]
            nxt = next((e for e in eng._schedule[eng._sp:]), None)
            passed = st.all("SELECT symbol, category, reason, known_at FROM decisions WHERE run_id=? AND action='SKIP' ORDER BY rowid DESC LIMIT 8", (eng.run_id,))
            self._remember(iso(now), ds(total("equity")))
            return {"history": self.history, "now": iso(now), "mode": eng.cfg.mode.value, "synthetic": eng.cfg.synthetic, "label": eng.cfg.label, "run_id": eng.run_id, "paused": self.pause_flag, "auto": self.auto, "level": self.level, "level_stop": self.level_stop(),
                    "levels": [{"name": n, "share": float(a), "day": float(b), "peak": float(p)} for n, (a, b, p) in LEVELS.items()], "review_needed": eng.blocked,
                    "uncertain": bool(eng.om.uncertain()), "stopping": self.stop_requested, "start": ds(start), "equity": ds(total("equity")), "cash": ds(total("cash")), "if_closed": ds(total("nlv")),
                    "limit": ds(eng.cfg.base_budget_usd * D(eng.cfg.multiplier)), "halts": halts, "prices": prices, "previews": [self._preview(p) for p in self.previews.values()], "trades": [self._trade(t, ext) for t in ts],
                    "orders": orders, "bottom": [self._bottom(p["symbol"], p["state"]) for p in prices], "log": self.log, "passed": [{"symbol": r[0], "plan": r[1], "why": r[2], "at": r[3]} for r in passed], "next": iso(datetime.fromtimestamp(nxt[0], now.tzinfo)) if nxt else None}



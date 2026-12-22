"""The adapter on the unchanged Horizon Lab engine, seeded synthetic market. No account, no network."""
from __future__ import annotations

import pytest

from wick_companion.bridge import AUTO_PHRASE
from wick_companion.desk import Refused
from wick_companion.horizonlab import open_replay
from conftest import Rig


def replay(tmp, gated, months=2):
    d = open_replay(tmp / f"{gated}.sqlite", log=lambda s: None)
    if gated:
        d.set_paused(False, "")
    else:
        d.eng._admit = d.gate.admit
    while d.eng.now().month <= months:
        d.advance()
        for p in d.ready():
            try:
                d.submit(f"i{len(d.intents)}", d.offer(p))
            except Refused:
                pass
    return d


def rows(d):
    return [(t.symbol, t.category, t.status, t.planned_qty, t.entry_price, t.exit_price, t.fees_usd, t.extensions, t.exit_reason) for t in d.eng.trades.values()]


def test_approving_everything_gives_the_engines_own_trades(tmp_path):
    a, b = replay(tmp_path, False), replay(tmp_path, True)
    assert len(rows(a)) >= 8 and rows(a) == rows(b)
    assert a.cash() == b.cash()


def test_with_the_robot(tmp_path):
    from horizonlab.cli import run_audit
    r = Rig()
    d = open_replay(tmp_path / "w.sqlite", log=lambda s: None, clock=r.clock, hold_s=5)
    r = Rig(desk=d)
    d.clock = r.clock
    d.last = r.clock.t
    start = d.eng.now()
    r.go(3)
    assert d.eng.now() == start                     # nothing runs before the first resume
    r.plug()
    for _ in range(400):
        r.go(0.1)
        if d.ready():
            break
    p = d.ready()[0]
    at = d.eng.now()
    r.go(1)
    assert d.eng.now() == at                        # time waits for the owner
    pv = r.look("plan", p.symbol)
    assert pv["mode"] == "PAPER" and d.offer(p).total <= 10
    for _ in range(3):
        r.approve(pv)
    assert len(d.eng.trades) == 1
    r.go(1)
    v = d.find(next(iter(d.intents)))
    assert v.state == "FILLED" and v.filled == v.qty
    r.b.receive({"t": "pause"})
    n = len(d.eng.trades)
    r.go(20)
    assert len(d.eng.trades) == n                   # paused: no entry, while the engine still ends the open trade
    assert not d.eng.open
    assert d.exit_offer(None) is None
    r.b.receive({"t": "resume"})
    r.b.set_auto(True, AUTO_PHRASE)
    r.go(40)
    assert len(d.eng.trades) > n
    assert d.eng.store.one("SELECT COUNT(*) FROM decisions WHERE reason_code='NOT_APPROVED'")[0] > 0
    d.close()
    assert run_audit(tmp_path / "w.sqlite", quiet=True) == 0


def test_live_mode_is_refused(tmp_path):
    from wick_companion.desk import LiveRefused
    from wick_companion.horizonlab import Gate
    d = open_replay(tmp_path / "l.sqlite", log=lambda s: None)

    class Live:
        cfg = type("C", (), {"mode": "live"})
    with pytest.raises(LiveRefused):
        Gate(Live())
    d.close()

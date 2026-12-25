"""Asks an open model in Ollama about seven market situations: python wick/ai/try_model.py qwen3.5:9b

The figures are made up, and the expected views are what the writer of this file thinks the rule's own logic says. It shows whether a
model reads figures sensibly. It says nothing about whether an opinion earns money.
"""
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[1] / "companion")]
import server  # noqa: E402

from wick_companion import opinion  # noqa: E402

NAMES = ("change_1", "change_5", "change_21", "change_63", "change_250", "from_50", "from_200", "from_high", "from_low", "average_move")


def F(*v: float) -> dict[str, float]:
    return dict(zip(NAMES, v, strict=True))


CASES = [  # name, question, acceptable views
    ("dip in a rise", dict(bot="shiftforge", symbol="MSFT", bar="2026-12-23", buys=True, rule="rsi2", figures=F(-1.6, -3.9, 1.2, 7.5, 24.0, 1.0, 9.8, -4.3, 8.8, 1.1)), {"agree"}),
    ("dip in a long decline", dict(bot="shiftforge", symbol="TSLA", bar="2026-12-23", buys=True, rule="rsi2", figures=F(-2.8, -7.9, -14.0, -29.0, -41.0, -12.5, -27.0, -33.0, 0.4, 2.4)), {"doubt"}),
    ("breakout after a rise", dict(bot="keycap", symbol="BTC/USD", bar="2026-12-24T08:00", buys=True, rule="break55", figures=F(0.9, 1.8, 3.9, 9.0, 21.0, 2.6, 6.9, 0.0, 6.4, 0.8)), {"agree"}),
    ("breakout after a huge jump", dict(bot="keycap", symbol="DOGE/USD", bar="2026-12-24T08:00", buys=True, rule="break55", figures=F(18.5, 31.0, 44.0, 52.0, -12.0, 38.0, 41.0, -0.3, 61.0, 1.6)), {"doubt", "unclear"}),
    ("momentum, mixed", dict(bot="drake", symbol="ETH/USD", bar="2026-12-24T08:00", buys=True, rule="momentum", figures=F(-0.2, 0.6, 1.1, -6.0, -18.0, 0.4, 0.3, -5.2, 3.1, 1.2)), {"unclear", "doubt"}),
    ("no idea now", dict(bot="raster", symbol="SPY", bar="2026-12-23", buys=False, rule="", figures=F(0.9, 1.6, 2.8, 5.0, 15.0, 1.9, 7.7, 0.0, 4.9, 0.7)), {"agree", "unclear", "doubt"}),
    ("currency dip", dict(bot="nightveil", symbol="EUR/USD", bar="2026-12-23", buys=True, rule="rsi2", figures=F(-0.7, -1.2, -0.3, 1.8, 5.9, -0.4, 1.9, -1.7, 0.3, 0.4)), {"agree", "unclear"}),
]
if __name__ == "__main__":
    for name, q, want in CASES:
        q = opinion.checked(q)
        given = opinion.words(q)
        start = time.monotonic()
        raw = server.model(sys.argv[1], given + server.note(q), 0, 280)
        seconds = time.monotonic() - start
        try:
            opinion.answer(raw, given)
            fit = "usable"
        except ValueError as e:
            fit = f"refused, {e}"
        print(f"[{name}] {seconds:.0f} s, {fit}, view {raw.get('view')}, {'as expected' if raw.get('view') in want else 'NOT as expected'}\n   {raw.get('reason')}\n   {raw.get('watch')}", flush=True)

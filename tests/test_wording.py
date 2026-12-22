"""The optional language model may only change wording. Every failure leaves the original briefing."""
import ast
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from horizonlab.reporting import wording as W

A = "The bot extended once because its estimate, after an uncertainty deduction, favored holding by six cents."
B = "Selling then was estimated to leave $9.98 of your $10 after fees."


@pytest.mark.parametrize("old,new,ok", [
    (B, "It was estimated that selling then would leave $9.98 of your $10 after fees.", False),        # adds would
    (B, "After fees, selling then was estimated to leave you $9.98 of your $10.", True),
    (B, "Selling then was estimated to leave $9.89 of your $10 after fees.", False),
    (B, "Selling then left $9.98 of your $10 after fees.", False),                                     # an estimate became a fact
    (A, "The bot extended once because its estimate favored holding by six cents, after an uncertainty deduction.", True),
    (A, "The bot extended once because its estimate, after an uncertainty deduction, favored holding by seven cents.", False),
    (A, "The bot extended once because the Fed cut rates and its estimate, after an uncertainty deduction, favored holding by six cents.", False),
    ("SPY gained $0.42.", "BTC/USDT gained $0.42.", False),
    ("The trade gained $0.42.", "The trade lost $0.42.", False),
    ("The exit has not executed.", "The exit has executed.", False),
    ("It passed on 3 opportunities.", "", False),
])
def test_only_wording_may_change(old, new, ok):
    assert (W.problem(old, new) is None) == ok, W.problem(old, new)


def test_every_failure_returns_the_original():
    def boom(*a):
        raise TimeoutError
    for ask in (boom, lambda *a: "sorry", lambda *a: "[]", lambda *a: json.dumps([1]), lambda *a: json.dumps(["SPY lost $1.00."])):
        out, notes = W.reword(["SPY gained $0.42."], ask)
        assert out == {} and notes
    assert W.reword([B], None)[0] == {}
    out, notes = W.reword([B, A], lambda s, t: "```json\n" + json.dumps(["After fees, selling then was estimated to leave you $9.98 of your $10.", "nonsense 12"]) + "\n```")
    assert list(out) == [B] and len(notes) == 1


def test_both_providers_through_their_official_clients(monkeypatch):
    seen = {}
    text = json.dumps(["After fees, selling then was estimated to leave you $9.98 of your $10."])

    def make(name, reply):
        def create(**kw):
            seen[name] = kw
            return reply()
        ns = SimpleNamespace(create=create)
        return lambda **kw: SimpleNamespace(messages=ns, chat=SimpleNamespace(completions=ns))
    state = {"stop": "end_turn"}
    a, o = ModuleType("anthropic"), ModuleType("openai")
    a.Anthropic = make("anthropic", lambda: SimpleNamespace(stop_reason=state["stop"], content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)]))
    o.OpenAI = make("openai", lambda: SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=text))]))
    monkeypatch.setitem(__import__("sys").modules, "anthropic", a)
    monkeypatch.setitem(__import__("sys").modules, "openai", o)
    for p in ("anthropic", "openai"):
        assert W.reword([B], W.from_settings(p, "test-model", "k", 5))[0]
        assert seen[p]["model"] == "test-model"
    state["stop"] = "refusal"
    assert W.reword([B], W.from_settings("anthropic", "test-model", "k", 5))[0] == {}
    with pytest.raises(W.WordingUnavailable):
        W.from_settings("openai", "", "k", 5)
    monkeypatch.setitem(__import__("sys").modules, "anthropic", None)
    with pytest.raises(W.WordingUnavailable):
        W.from_settings("anthropic", "test-model", "k", 5)


def test_the_module_cannot_reach_trading_code_or_credentials():
    tree = ast.parse(Path(W.__file__).read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"__future__", "json", "re", "collections", "collections.abc", "anthropic", "openai"}

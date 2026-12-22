"""Optional rewording of finished sentences by a language model. Off by default.

The model receives sentences that were already generated from the ledger, and nothing else: no database, prices feed, order function,
forecast, risk setting or credential is reachable from this module (a test checks its imports). Its answer is accepted only if
every number, date, symbol, status word and direction survives and no new claim word appears. Any failure returns the original text.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Sequence

PROMPT = ("You make short sentences about a trading log easier to read. You get a JSON list of sentences. Return only a JSON list of the same length and order. "
          "Reword each sentence in plain English. Keep every number, date, time, symbol and identifier exactly as written. Keep words that say something is estimated, hypothetical, pending, synthetic, "
          "paper or a replay, and every negation. Add no reasons, causes, advice, opinions or new facts. If a sentence is already clear, return it unchanged.")
NEGATION = {"not", "no", "never", "nothing", "cannot", "without", "none", "neither", "nor"}
KEEP = {"synthetic", "replay", "estimate", "hypothetical", "pending", "paper", "historical", "simulate", "simulator", "scenario", "if", "would", "could", "may", "overdue", "late", "unsettled", "assume", "stale"}
DIRECTION = {"gain", "lose", "lost", "earn", "cost", "more", "less", "larger", "smaller", "rise", "risen", "rose", "fall", "fallen", "fell", "right", "wrong", "better", "worse", "above", "below", "favorable", "unfavorable",
             "bought", "sold", "buy", "sell", "short", "long", "open", "close", "extend", "refuse", "deny", "up", "down", "before", "after"}
NUMBER_WORDS = set("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty once twice half double all every each only".split())
NEUTRAL = set("a an the and or of in on at to for from by with as is are was were be been being it its this that these those there then than so far you your bot has have had do does did which who when while also just still "
              "now amount total money dollar account trade position price value result time date day overall came come leave left make made take took put place about around into out over during since until".split())
TOKEN = re.compile(r"[-+]?\$?\d[\d,.:/%-]*\d%?|[-+]?\$?\d%?|[A-Z]{2,}[/_][A-Z]{2,}|[A-Za-z]+\d+")


class WordingUnavailable(RuntimeError):
    pass


def stem(w: str) -> str:
    w = w.lower().removesuffix("'s")
    for s in ("ings", "ing", "edly", "ed", "es", "s", "ly", "d", "e"):
        if w.endswith(s) and len(w) - len(s) >= 3:
            w = w[: -len(s)]
            break
    return w[:-1] if len(w) > 4 and w[-1] == w[-2] else w


STEMS = {name: {stem(w) for w in xs} for name, xs in (("neg", NEGATION), ("keep", KEEP), ("dir", DIRECTION), ("num", NUMBER_WORDS), ("ok", NEUTRAL))}


def _parts(s: str) -> tuple[Counter, Counter, set[str]]:
    toks = Counter(t.rstrip(".,:") for t in TOKEN.findall(s))
    words = [stem(w) for w in re.findall(r"[A-Za-z']+", TOKEN.sub(" ", s.replace("n't", " not").replace("n’t", " not")))]
    return toks, Counter(words), set(words)


def problem(old: str, new: str) -> str | None:
    """Why a rewording is refused, or None."""
    if not isinstance(new, str) or not new.strip() or "\n" in new or len(new) > 1.5 * len(old) + 20:
        return "empty or too long"
    (t0, c0, w0), (t1, c1, w1) = _parts(old), _parts(new)
    if t0 != t1:
        return "a number, date or name changed"
    if sum(c0[w] for w in STEMS["neg"]) != sum(c1[w] for w in STEMS["neg"]):
        return "a negation changed"
    for k, why in (("keep", "a status word changed"), ("dir", "a direction word changed"), ("num", "a number word changed")):
        if w0 & STEMS[k] != w1 & STEMS[k]:
            return why
    extra = w1 - w0 - STEMS["ok"]
    return f"new words: {', '.join(sorted(extra))}" if extra else None


# --- providers --------------------------------------------------------------------------------------------------------------
Ask = Callable[[str, str], str]


def anthropic_ask(key: str, model: str, timeout: float) -> Ask:
    try:
        import anthropic
    except ImportError as e:
        raise WordingUnavailable("the anthropic package is not installed; see requirements-llm.txt") from e
    client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1)

    def ask(system: str, text: str) -> str:
        r = client.messages.create(model=model, max_tokens=16000, system=system, messages=[{"role": "user", "content": text}])
        if r.stop_reason != "end_turn":
            raise WordingUnavailable(f"the model stopped early ({r.stop_reason})")
        return "".join(b.text for b in r.content if b.type == "text")
    return ask


def openai_ask(key: str, model: str, timeout: float) -> Ask:
    try:
        import openai
    except ImportError as e:
        raise WordingUnavailable("the openai package is not installed; see requirements-llm.txt") from e
    client = openai.OpenAI(api_key=key, timeout=timeout, max_retries=1)

    def ask(system: str, text: str) -> str:
        r = client.chat.completions.create(model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": text}])
        c = r.choices[0]
        if c.finish_reason != "stop" or not c.message.content:
            raise WordingUnavailable(f"the model stopped early ({c.finish_reason})")
        return c.message.content
    return ask


def reword(sentences: Sequence[str], ask: Ask | None) -> tuple[dict[str, str], list[str]]:
    """Accepted rewordings by original sentence, and notes about everything refused. Never raises."""
    if ask is None:
        return {}, ["No language model is configured. The original text is complete."]
    src = list(dict.fromkeys(sentences))
    try:
        raw = ask(PROMPT, json.dumps(src))
        m = re.search(r"\[.*\]", raw, re.S)
        got = json.loads(m.group(0)) if m else None
        if not isinstance(got, list) or len(got) != len(src):
            raise WordingUnavailable("the answer was not a list of the same length")
    except Exception as e:                                       # noqa: BLE001  the briefing must survive every provider failure
        return {}, [f"The language model was not used ({type(e).__name__}). The original text is complete."]
    out, notes = {}, []
    for a, b in zip(src, got):
        why = problem(a, b)
        if why:
            notes.append(f"Kept the original of one sentence: {why}.")
        elif b != a:
            out[a] = b
    return out, notes


def from_settings(provider: str, model: str, key: str | None, timeout: float) -> Ask | None:
    if provider == "none":
        return None
    if not model or not key:
        raise WordingUnavailable("LLM_MODEL and the provider's key must both be set")
    return {"anthropic": anthropic_ask, "openai": openai_ask}[provider](key, model, timeout)

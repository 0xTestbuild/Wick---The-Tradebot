"""Shared pieces of the dashboard: labels, sentence lists with record links, tables and number formats."""
from __future__ import annotations

import html
from collections.abc import Callable, Iterable
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import pandas as pd
import streamlit as st

from ..reporting.briefing import Section
from ..reporting.read import Reader
from ..reporting.text import BASIS_HELP, ESTIMATE, HYPOTHETICAL, PENDING, RECORDED, Sentence, exact, usd
from ..util import D

CSS = """
<style>
.block-container {padding-top: 3.2rem; max-width: 1240px;}
[data-testid="stMetricValue"] {font-variant-numeric: tabular-nums; font-size:1.75rem;}
[data-testid="stMainBlockContainer"] h2 {font-size:1.7rem; padding-top:.2rem;} [data-testid="stMainBlockContainer"] h3 {font-size:1.12rem; padding:.9rem 0 .3rem 0;}
[data-testid="stSidebar"] h2 {font-size:1.25rem;}
.hl-chip {display:inline-block; font-size:.72rem; line-height:1.15rem; padding:0 .45rem; border-radius:.6rem; border:1px solid; white-space:nowrap; vertical-align:middle; font-weight:600;}
.hl-estimate {color:#1b63b8; border-color:#1b63b8; background:rgba(37,125,224,.08);}
.hl-hypothetical {color:#6a4ce2; border-color:#6a4ce2; background:rgba(106,76,226,.08); border-style:dashed;}
.hl-pending {color:#8a5b00; border-color:#b07a10; background:rgba(242,166,0,.10); border-style:dotted;}
.hl-recorded {color:#17713a; border-color:#17713a; background:rgba(10,172,35,.07);}
.hl-mode {color:#fff; background:#454b54; border-color:#454b54;}
.hl-dark .hl-estimate {color:#8ec0f8; border-color:#5ea2f0;} .hl-dark .hl-hypothetical {color:#b9adf8; border-color:#9887ef;}
.hl-dark .hl-pending {color:#f0c460; border-color:#d28e05;} .hl-dark .hl-recorded {color:#67d483; border-color:#0aac23;}
.hl-s {margin:.18rem 0 .5rem 0; line-height:1.5;}
.hl-ref {font-size:.76rem; opacity:.75; margin-left:.35rem; white-space:nowrap;}
.hl-strip {display:flex; flex-wrap:wrap; gap:.35rem 1.5rem; font-size:.86rem; padding:.55rem .8rem; border:1px solid rgba(128,128,128,.3); border-radius:.5rem; margin:.2rem 0 1rem 0;}
.hl-strip b {font-weight:600;} .hl-strip span.k {opacity:.7; margin-right:.3rem;}
.hl-alert {border-left:4px solid; padding:.45rem .8rem; margin:.4rem 0; background:rgba(128,128,128,.07); border-radius:0 .4rem .4rem 0;}
.hl-critical {border-color:#dc3c3d;} .hl-warning {border-color:#fbb315;} .hl-info {border-color:#8a8f98;}
</style>
"""


def link(r: Reader, kind: str, rid: str, label: str | None = None) -> str:
    """A link that opens the stored record behind a sentence."""
    base = {"db": st.session_state.get("db", ""), "run": r.run_id}
    if st.session_state.get("as_of"):
        base["at"] = st.session_state["as_of"]
    q = base | ({"view": "Trade details", "trade": rid} if kind == "trade" else {"view": "Record", "kind": kind, "id": rid})
    short = rid.rsplit(":", 1)[-1] if kind != "forecast" else rid.split(":", 1)[-1]
    return f'<a href="?{html.escape(urlencode(q))}" target="_blank" rel="noopener">{html.escape(label or f"{kind} {short}")}</a>'


def chip(basis: str) -> str:
    return f'<span class="hl-chip hl-{basis.lower()}" title="{html.escape(BASIS_HELP[basis])}">{basis.capitalize()}</span>'


def sentence(r: Reader, s: Sentence, records: int = 3) -> str:
    refs = [link(r, *k) for k in s.refs[:records]]
    more = f" and {len(s.refs) - records} more" if len(s.refs) > records else ""
    return f'<div class="hl-s">{html.escape(s.text)} {chip(s.basis)}<span class="hl-ref">{" · ".join(refs)}{more}</span></div>'


def sentences(r: Reader, xs: Iterable[Sentence | None], records: int = 3) -> None:
    body = "".join(sentence(r, s, records) for s in xs if s)
    if body:
        st.html(body)


def section(r: Reader, s: Section, title: str | None = None) -> None:
    st.subheader(title or s.title, anchor=False)
    if s.lines:
        sentences(r, s.lines)
    if s.table:
        st.table(pd.DataFrame(s.table[1], columns=s.table[0]).set_index(s.table[0][0]))
    if s.note:
        st.caption(s.note)


def legend() -> None:
    st.html('<div class="hl-ref" style="margin:0 0 .6rem 0; white-space:normal">' + " &nbsp; ".join(f"{chip(k)} {html.escape(BASIS_HELP[k])}" for k in (RECORDED, ESTIMATE, HYPOTHETICAL, PENDING)) + "</div>")


def metric(col: Any, label: str, value: Any, delta: Any = None, note: str = "", signed: bool = False) -> None:
    """A dollar tile. The tooltip holds the unrounded amount."""
    tip = f"Exact: {exact(value)}. {note}" if value is not None else note
    col.metric(label, "n/a" if value is None else usd(value, signed), None if delta is None else usd(delta, True), help=tip.strip(), border=True)


def table(rows: list[dict[str, Any]], money: Iterable[str] = (), signed: Iterable[str] = (), fmt: dict[str, Callable[[Any], str]] | None = None, key: str | None = None, select: bool = False, height: int | None = None,
          empty: str = "Nothing to show.") -> list[int]:
    """A sortable table. Numbers stay numbers; small dollar amounts keep their digits."""
    if not rows:
        st.info(empty)
        return []
    df = pd.DataFrame(rows)
    f: dict[str, Any] = {c: usd for c in money if c in df} | {c: (lambda v: usd(v, True)) for c in signed if c in df} | {k: v for k, v in (fmt or {}).items() if k in df}
    for c in f:
        df[c] = df[c].map(lambda v: float(v) if isinstance(v, Decimal) else v)
    safe = {c: (lambda v, g=g: "–" if v is None or v != v else g(v)) for c, g in f.items()}
    kw: dict[str, Any] = {"placeholder": "–"} | ({"height": height} if height else {})
    ev = st.dataframe(df.style.format(safe, na_rep="–"), hide_index=True, width="stretch", key=key, on_select="rerun" if select else "ignore", selection_mode="single-row", **kw)
    return list(ev["selection"]["rows"]) if select and ev else []


def goto(view: str, **state: Any) -> None:
    """Change the view on the next run. Used as a button callback."""
    st.session_state["view"] = view
    for k, v in state.items():
        st.session_state[k] = v


_ = D

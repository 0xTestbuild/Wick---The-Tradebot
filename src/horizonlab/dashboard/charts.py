"""Plotly charts. One axis each, fixed colour per meaning, hover values, and a table next to or below every chart."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import plotly.graph_objects as go
import streamlit as st

LIGHT = dict(blue="#257de0", orange="#f47230", aqua="#00b894", yellow="#f2a600", magenta="#ee7fac", green="#008a17", violet="#6a4ce2", red="#ec4647", ink="#191919", soft="#666666", grid="#e4e6ea", paper="#ffffff", mid="#9aa0a8")
DARK = dict(blue="#338ced", orange="#e76624", aqua="#00a888", yellow="#d28e05", magenta="#e24d8b", green="#0aac23", violet="#9887ef", red="#eb6263", ink="#efefef", soft="#9c9c9c", grid="#34363a", paper="#191919", mid="#7d828a")
# one colour per thing, in every chart
ENTITY = {"This run": "blue", "Buy and hold": "orange", "Always sell on schedule": "aqua", "Extend every eligible loser": "yellow", "Winners and losers test": "magenta", "Automatic extensions": "green", "Cash": "mid",
          "Short term": "blue", "Mid term": "orange", "Long term": "aqua", "Price": "blue", "Forecast target": "orange"}


def theme() -> dict[str, str]:
    try:
        return DARK if st.context.theme.type == "dark" else LIGHT
    except Exception:                                                 # noqa: BLE001  not available in tests
        return LIGHT


def cents(values: Sequence[float]) -> str:
    """Axis format with enough digits that neighbouring ticks never read the same."""
    m = max([abs(v) for v in values] or [1])
    return "$,.2f" if m >= 0.05 else "$,.3f" if m >= 0.005 else "$,.5f"


def _base(c: dict[str, str], height: int, money: bool = True) -> dict[str, Any]:
    ax = dict(automargin=True, gridcolor=c["grid"], zeroline=False, linecolor=c["grid"], tickfont=dict(color=c["soft"], size=12))
    return dict(height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor=c["paper"], plot_bgcolor=c["paper"], font=dict(color=c["ink"], size=13, family='"Source Sans", "Source Sans Pro", sans-serif'), hovermode="x unified",
                hoverlabel=dict(bgcolor=c["paper"], bordercolor=c["grid"], font=dict(color=c["ink"])), xaxis=ax | dict(showgrid=False), yaxis=ax | (dict(tickformat="$,.2f") if money else {}),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(color=c["ink"])))


def show(fig: go.Figure, key: str) -> None:
    st.plotly_chart(fig, key=key, theme=None, width="stretch", config={"displayModeBar": False})


def lines(series: dict[str, tuple[Sequence[str], Sequence[float]]], key: str, height: int = 320, ref: tuple[float, str] | None = None, percent: bool = False) -> None:
    c, fig = theme(), go.Figure()
    for name, (x, y) in series.items():
        main, own = name == "This run", name.startswith("This run")             # the same run before costs keeps its color and is dotted
        fig.add_scatter(x=list(x), y=list(y), name=name, mode="lines", line=dict(color=c[ENTITY.get("This run" if own else name, "violet")], width=2.5 if main else 2, dash="dot" if own and not main else "solid"), hovertemplate="%{y:.2f}%" if percent else "$%{y:,.2f}")
    fig.update_layout(**_base(c, height, not percent), showlegend=len(series) > 1)
    if percent:
        fig.update_yaxes(ticksuffix="%")
    if ref:
        fig.add_hline(y=ref[0], line=dict(color=c["soft"], width=1.5, dash="dash"), annotation_text=ref[1], annotation_position="bottom left", annotation_font=dict(color=c["soft"], size=12))
    show(fig, key)


def bars(names: Sequence[str], values: Sequence[float], key: str, height: int | None = None, texts: Sequence[str] | None = None) -> None:
    """Horizontal bars around zero: blue for money gained, red for money lost, with the sign in the label."""
    c = theme()
    fig = go.Figure(go.Bar(x=list(values), y=list(names), orientation="h", marker=dict(color=[c["blue"] if v >= 0 else c["red"] for v in values], cornerradius=4), text=list(texts or []), textposition="outside",
                           textfont=dict(color=c["ink"]), cliponaxis=False, hovertemplate="%{y}: $%{x:,.4f}<extra></extra>", width=0.55))
    b = _base(c, height or 60 + 38 * len(names))
    b["hovermode"] = "closest"
    m = max([abs(v) for v in values] or [1]) or 1
    fig.update_layout(**b, showlegend=False)
    fig.update_xaxes(tickformat=cents(values), showgrid=True, zeroline=True, zerolinecolor=c["soft"], zerolinewidth=1, range=[-1.45 * m if min(values, default=0) < 0 else -0.05 * m, 1.45 * m if max(values, default=0) > 0 else 0.05 * m])
    fig.update_yaxes(tickformat="", autorange="reversed", showgrid=False, tickfont=dict(color=c["ink"]))
    show(fig, key)


def price_path(x: Sequence[str], y: Sequence[float], levels: list[tuple[str, float, str]], events: list[tuple[str, float, str]], key: str) -> None:
    """Recorded daily marks of one trade with its fixed levels and events. levels: (label, price, colour name)."""
    c, fig = theme(), go.Figure()
    fig.add_scatter(x=list(x), y=list(y), mode="lines+markers" if len(x) < 40 else "lines", name="Price at each valuation", line=dict(color=c["blue"], width=2), marker=dict(size=5), hovertemplate="%{y:,.5g}")
    for label, v, col in levels:
        fig.add_hline(y=v, line=dict(color=c[col], width=1.5, dash="dash"), annotation_text=label, annotation_position="top left", annotation_font=dict(color=c["ink"], size=12))
    if events:
        fig.add_scatter(x=[e[0] for e in events], y=[e[1] for e in events], mode="markers", name="Events", text=[e[2] for e in events], marker=dict(size=11, color=c["paper"], line=dict(color=c["ink"], width=2)),
                        hovertemplate="%{text}<extra></extra>")
    fig.update_layout(**_base(c, 320, money=False), showlegend=False)
    ys = [*y, *(v for _, v, _ in levels), *(e[1] for e in events)]
    pad = (max(ys) - min(ys)) * 0.12 or abs(ys[0]) * 0.02
    fig.update_yaxes(range=[min(ys) - pad, max(ys) + pad])
    show(fig, key)


def expected_actual(rows: list[tuple[str, float, float]], key: str) -> None:
    """Dumbbell: what waiting was expected to add, and what it added. rows: (label, expected, actual)."""
    c, fig = theme(), go.Figure()
    for lab, a, b in rows:
        fig.add_scatter(x=[a, b], y=[lab, lab], mode="lines", line=dict(color=c["grid"], width=3), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=[a for _, a, _ in rows], y=[r[0] for r in rows], mode="markers", name="Expected then (after the uncertainty deduction)", marker=dict(size=11, color=c["paper"], line=dict(color=c["blue"], width=2.5)), hovertemplate="expected $%{x:,.4f}<extra></extra>")
    fig.add_scatter(x=[b for _, _, b in rows], y=[r[0] for r in rows], mode="markers", name="Actually added", marker=dict(size=11, color=c["orange"]), hovertemplate="actual $%{x:,.4f}<extra></extra>")
    b = _base(c, 90 + 34 * len(rows))
    b["hovermode"] = "closest"
    fig.update_layout(**b)
    fig.update_xaxes(tickformat=cents([v for _, a, b in rows for v in (a, b)]), rangemode="tozero", showgrid=True, zeroline=True, zerolinecolor=c["soft"], zerolinewidth=1)
    fig.update_yaxes(tickformat="", autorange="reversed", showgrid=False, tickfont=dict(color=c["ink"]))
    show(fig, key)

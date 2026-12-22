"""Zero change baseline, ridge challenger and the published forecast opportunity calendar.

Horizons (reference price = mid price of the last completed bar at the scheduled review):
  SESSION_1       review to the next session's review          issued every session
  MONTH_1         review to the review one calendar month on   issued on the first session of a month
  YEAR_1          review to the review twelve months on        issued on the first session of a month
  DIAG_5BAR       close of the fifth subsequent eligible bar   issued every session, diagnostic only
  CONT_SESSION_1, CONT_DAY_7, CONT_MONTH_1   separately fitted continuation intervals used by extension reviews,
                  issued daily, on non overlapping weeks, and monthly, so an error history exists before use
"""
from __future__ import annotations

import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

import numpy as np

from .calendars import Session
from .config import ForecastConfig
from .db import Store
from .market import InstrumentData, nth_bar_close
from .util import D, D0, add_months, ds, epoch, from_epoch, iso

HORIZONS = ("SESSION_1", "MONTH_1", "YEAR_1", "DIAG_5BAR", "CONT_SESSION_1", "CONT_DAY_7", "CONT_MONTH_1")
HORIZON_TEXT = {"SESSION_1": "next session", "MONTH_1": "one month", "YEAR_1": "one year", "DIAG_5BAR": "fifth subsequent bar",
                "CONT_SESSION_1": "one extra session", "CONT_DAY_7": "seven extra days", "CONT_MONTH_1": "one extra month"}
FEATURES = ("ret_since_close", "ret_1d", "ret_5d", "ret_21d", "vol_21d", "trend_50", "trend_200")
STALE_S = 2100
RETURN_DIGITS = Decimal("0.0000000001")


@dataclass
class Fit:
    ok: bool
    reason: str = ""
    n: int = 0
    n_eff: int = 0
    mu: np.ndarray | None = None
    sd: np.ndarray | None = None
    beta: np.ndarray | None = None
    trained_from: str = ""
    trained_to: str = ""
    fit_at: str = ""


@dataclass
class Forecast:
    forecast_id: str
    symbol: str
    horizon: str
    model: str
    status: str
    issued_at: datetime
    matures_at: datetime
    reference: Decimal | None
    predicted: Decimal | None
    vintage: str
    detail: dict[str, Any] = field(default_factory=dict)
    actual: Decimal | None = None
    observed: Decimal | None = None
    scored_at: datetime | None = None
    score_status: str | None = None
    links_to: str | None = None


class ForecastProvider(Protocol):
    book_id: str

    def at(self, symbol: str, horizon: str, ts: datetime, model: str = "ridge") -> Forecast | None: ...
    def continuation(self, symbol: str, horizon: str, ts: datetime, target: datetime, link: str | None,
                     tag: str) -> Forecast | None: ...
    def prior_errors(self, symbol: str, horizon: str, direction: int, ts: datetime) -> "ErrorHistory": ...


@dataclass
class ErrorHistory:
    errors: list[Decimal]
    grouping: str
    total_matured: int = 0

    @property
    def n(self) -> int:
        return len(self.errors)


class Forecaster:
    """Causal walk forward ridge regression for one instrument. All arrays are indexed by session - s_lo."""

    def __init__(self, data: InstrumentData, cfg: ForecastConfig):
        self.data, self.cfg = data, cfg
        self.n = data.s_hi - data.s_lo + 1
        self.R = data.review_epochs
        self.idx = data.review_idx
        good = self.idx >= 0
        self.fresh = good & ((self.R[:self.n] - data.cl[np.maximum(self.idx, 0)]) <= STALE_S)
        adj = data.c * data.sig_factor
        self.P = np.where(self.fresh, (data.c * data.split_factor)[np.maximum(self.idx, 0)], np.nan)   # split adjusted
        self.X = self._features(np.where(self.fresh, adj[np.maximum(self.idx, 0)], np.nan))
        self._J: dict[str, np.ndarray] = {}
        self._Y: dict[str, np.ndarray] = {}
        self._fits: dict[tuple[str, int], Fit] = {}
        self._month_first = self._month_firsts()

    def _features(self, p: np.ndarray) -> np.ndarray:
        d = self.data.daily
        c, k = d["c"], np.searchsorted(d["sess"], np.arange(self.n) + self.data.s_lo)     # completed bars before session
        cs = np.r_[0.0, np.cumsum(c)]
        lr = np.r_[np.nan, np.diff(np.log(c))]
        l1, l2 = np.r_[0.0, np.nancumsum(lr)], np.r_[0.0, np.nancumsum(lr ** 2)]
        X = np.full((self.n, len(FEATURES)), np.nan)
        ok = k >= 201
        q = k[ok]
        c1 = c[q - 1]
        X[ok, 0] = p[ok] / c1 - 1
        X[ok, 1] = c1 / c[q - 2] - 1
        X[ok, 2] = c1 / c[q - 6] - 1
        X[ok, 3] = c1 / c[q - 22] - 1
        m = (l1[q] - l1[q - 21]) / 21
        X[ok, 4] = np.sqrt(np.maximum((l2[q] - l2[q - 21]) / 21 - m ** 2, 0))
        X[ok, 5] = c1 / ((cs[q] - cs[q - 50]) / 50) - 1
        X[ok, 6] = c1 / ((cs[q] - cs[q - 200]) / 200) - 1
        return X

    def _month_firsts(self) -> np.ndarray:
        cal, out, cur = self.data.cal, np.zeros(self.n, dtype=np.int64), 0
        for i in range(self.n):
            if cal.is_first_of_month(cal.sessions[self.data.s_lo + i]):
                cur = i
            out[i] = cur
        return out

    # --- targets ---
    def target_session(self, h: str, s: Session) -> Session:
        cal = self.data.cal
        if h in ("SESSION_1", "CONT_SESSION_1"):
            return cal.offset(s, 1)
        if h == "MONTH_1":
            return cal.on_or_after(add_months(s.label, 1))
        if h == "YEAR_1":
            return cal.on_or_after(add_months(s.label, 12))
        t = cal.on_or_before(add_months(s.label, 1) if h == "CONT_MONTH_1" else s.label + timedelta(days=7))
        return t if t.index > s.index else cal.offset(s, 1)

    def maturity(self, h: str, i: int) -> datetime:
        cal, s = self.data.cal, self.data.cal.sessions[self.data.s_lo + i]
        if h == "DIAG_5BAR":
            return nth_bar_close(cal, cal.review_time(s), 5)
        return cal.review_time(self.target_session(h, s))

    def labels(self, h: str) -> tuple[np.ndarray, np.ndarray]:
        """(maturity epoch, realised simple return) for every session. NaN when unobserved."""
        if h not in self._J:
            cal, lo, n = self.data.cal, self.data.s_lo, self.n
            if h == "DIAG_5BAR":
                J = np.array([epoch(self.maturity(h, i)) for i in range(n)], dtype=np.int64)
                k = np.searchsorted(self.data.cl, J, side="right") - 1
                hit = self.data.cl[np.maximum(k, 0)] == J
                px = np.where(hit, (self.data.c * self.data.split_factor)[np.maximum(k, 0)], np.nan)
            else:
                t = np.array([self.target_session(h, cal.sessions[lo + i]).index - lo for i in range(n)])
                J = self.R[t]
                px = np.where(t < n, self.P[np.minimum(t, n - 1)], np.nan)
            self._J[h], self._Y[h] = J, px / self.P - 1
        return self._J[h], self._Y[h]

    @staticmethod
    def nonoverlapping(R: np.ndarray, J: np.ndarray) -> list[int]:
        out, i = [], 0
        while i < len(R):
            out.append(i)
            i = max(i + 1, int(np.searchsorted(R, J[i])))
        return out

    # --- fit and predict ---
    def fit(self, h: str, i: int) -> Fit:
        r = int(self._month_first[i])
        key = (h, r)
        if key in self._fits:
            return self._fits[key]
        J, Y = self.labels(h)
        t0 = self.R[r]
        usable = np.flatnonzero((J[:r] <= t0) & np.isfinite(Y[:r]) & np.isfinite(self.X[:r]).all(axis=1))[-self.cfg.max_train_sessions:]
        need = self.cfg.min_nonoverlap[h]
        n_eff = len(self.nonoverlapping(self.R[usable], J[usable])) if len(usable) else 0
        at = iso(from_epoch(int(t0)))
        if n_eff < need:
            f = Fit(False, f"needs {need} non overlapping matured outcomes, has {n_eff}", len(usable), n_eff, fit_at=at)
        else:
            X, y = self.X[usable], Y[usable]
            mu, sd = X.mean(axis=0), X.std(axis=0)
            sd = np.where(sd > 0, sd, 1.0)
            Z = np.c_[np.ones(len(y)), np.clip((X - mu) / sd, -4, 4)]
            a = self.cfg.alphas[h]
            # Every coefficient, the intercept included, shrinks towards the zero change baseline.
            beta = np.linalg.solve(Z.T @ Z / len(y) + a * np.eye(Z.shape[1]), Z.T @ y / len(y))
            f = Fit(True, "", len(usable), n_eff, mu, sd, beta, iso(from_epoch(int(self.R[usable[0]]))),
                    iso(from_epoch(int(self.R[usable[-1]]))), at)
        self._fits[key] = f
        return f

    def predict(self, h: str, i: int) -> tuple[float | None, Fit, str]:
        if not self.fresh[i]:
            return None, Fit(False), "reference price missing or stale at the review"
        if not np.isfinite(self.X[i]).all():
            return None, Fit(False), "fewer than 201 completed daily bars"
        f = self.fit(h, i)
        if not f.ok:
            return None, f, f.reason
        z = np.r_[1.0, np.clip((self.X[i] - f.mu) / f.sd, -4, 4)]
        return float(z @ f.beta), f, ""

    def scheduled(self, h: str, i: int) -> bool:
        cal = self.data.cal
        s = cal.sessions[self.data.s_lo + i]
        if h in ("MONTH_1", "YEAR_1", "CONT_MONTH_1"):
            return cal.is_first_of_month(s)
        if h == "CONT_DAY_7":     # first session of each ISO week, so consecutive intervals do not overlap
            return i == 0 or cal.sessions[s.index - 1].label.isocalendar()[1] != s.label.isocalendar()[1]
        return True


class ForecastBook:
    """Issues, abstains, matures and scores forecasts on their own calendar, independent of any position."""

    def __init__(self, book_id: str, data: dict[str, InstrumentData], cfg: ForecastConfig, kind: str = "replay",
                 forecasters: dict[str, Forecaster] | None = None):
        self.book_id, self.cfg, self.kind = book_id, cfg, kind
        self.fc = forecasters or {s: Forecaster(d, cfg) for s, d in data.items()}
        self.items: list[Forecast] = []
        self._by: dict[tuple[str, str, str], list[Forecast]] = {}
        self._times: dict[tuple[str, str, str], list[datetime]] = {}
        self.linked: list[Forecast] = []
        self.fits: dict[str, dict[str, Any]] = {}       # model coefficients, stored once per monthly refit

    def build(self, start: datetime, end: datetime, horizons: tuple[str, ...] = HORIZONS) -> "ForecastBook":
        for sym, f in self.fc.items():
            a, b = int(np.searchsorted(f.R[:f.n], epoch(start))), int(np.searchsorted(f.R[:f.n], epoch(end), side="right"))
            for h in horizons:
                for i in range(a, b):
                    if f.scheduled(h, i):
                        for m in ("zero", "ridge"):
                            self._add(self._issue(f, sym, h, i, m, end))
        self.items.sort(key=lambda x: (x.issued_at, x.forecast_id))
        return self

    def _add(self, x: Forecast) -> None:
        self.items.append(x)
        k = (x.symbol, x.horizon, x.model)
        self._by.setdefault(k, []).append(x)
        self._times.setdefault(k, []).append(x.issued_at)

    def _issue(self, f: Forecaster, sym: str, h: str, i: int, model: str, end: datetime, *, matures: datetime | None = None,
               fid: str | None = None, link: str | None = None) -> Forecast:
        ts = from_epoch(int(f.R[i]))
        mat = matures or f.maturity(h, i)
        ref = D(float(f.data.c[f.idx[i]])) if f.fresh[i] else None
        detail: dict[str, Any] = {"horizon_text": HORIZON_TEXT[h], "return_definition": "target price / reference price - 1, split adjusted, excludes dividends",
                                  "scoring_observation": "mid price of the last completed 30 minute bar at maturity",
                                  "ingested_at": iso(ts), "observation_time": iso(from_epoch(int(f.data.cl[max(f.idx[i], 0)])))}
        pred: Decimal | None
        if model == "zero":
            pred, why = (D0, "") if ref is not None else (None, "reference price missing or stale at the review")
            detail["model_version"] = "zero-change-1.0.0"
        else:
            p, fit, why = f.predict(h, i)
            pred = D(p).quantize(RETURN_DIGITS) if p is not None else None
            detail |= {"model_version": self.cfg.version, "alpha": self.cfg.alphas[h], "train_rows": fit.n,
                       "effective_sample": fit.n_eff, "trained_from": fit.trained_from, "trained_to": fit.trained_to,
                       "fit_at": fit.fit_at}
            if p is not None:
                detail["features"] = {k: round(float(v), 8) for k, v in zip(FEATURES, f.X[i])}
                key = f"{sym}:{h}:{fit.fit_at}"
                detail["fit_id"] = key
                self.fits.setdefault(key, {"coefficients": [round(float(v), 8) for v in fit.beta], "feature_means": [round(float(v), 8) for v in fit.mu],
                                           "feature_scales": [round(float(v), 8) for v in fit.sd], "order": ["intercept", *FEATURES]})
        if why:
            detail["abstain_reason"] = why
        x = Forecast(fid or f"{self.book_id}:{sym}:{h}:{model}:{ts:%Y%m%dT%H%M}", sym, h, model,
                     "ISSUED" if pred is not None else "ABSTAINED", ts, mat, ref, pred, f.data.vintage(int(f.idx[i])) if f.idx[i] >= 0 else "none", detail, links_to=link)
        if x.status == "ISSUED" and mat <= end:
            self._score(f, x, i, mat)
        return x

    def _score(self, f: Forecaster, x: Forecast, i: int, mat: datetime) -> None:
        d, t = f.data, epoch(mat)
        k = int(np.searchsorted(d.cl, t, side="right")) - 1
        x.scored_at = mat
        if k < 0 or t - d.cl[k] > STALE_S or d.cl[-1] < t - STALE_S:
            x.score_status = "MISSING"
            return
        ratio = D(float(d.split_factor[k] / d.split_factor[f.idx[i]])) if d.split_factor[k] != d.split_factor[f.idx[i]] else D(1)
        x.observed = D(float(d.c[k]))
        x.actual = (x.observed * ratio / x.reference - 1).quantize(RETURN_DIGITS)
        x.score_status = "SCORED"

    # --- provider interface ---
    def at(self, symbol: str, horizon: str, ts: datetime, model: str = "ridge") -> Forecast | None:
        k = (symbol, horizon, model)
        j = bisect_right(self._times.get(k, []), ts) - 1
        if j < 0:
            return None
        x = self._by[k][j]
        return x if (ts - x.issued_at) <= timedelta(hours=2) else None

    def continuation(self, symbol: str, horizon: str, ts: datetime, target: datetime, link: str | None, tag: str) -> Forecast | None:
        f = self.fc[symbol]
        i = int(np.searchsorted(f.R[:f.n], epoch(ts), side="right")) - 1
        if i < 0 or f.R[i] != epoch(ts):
            return None
        end = from_epoch(int(f.data.cl[-1]))
        x = self._issue(f, symbol, horizon, i, "ridge", end, matures=target, fid=f"{tag}:{horizon}:ridge", link=link)
        self.linked.append(x)
        return x

    def prior_errors(self, symbol: str, horizon: str, direction: int, ts: datetime) -> ErrorHistory:
        """Overestimation errors of matured, non overlapping continuation forecasts issued before ts."""
        out, last, total = [], None, 0
        for x in self._by.get((symbol, horizon, "ridge"), []):
            if x.issued_at >= ts:
                break
            if x.score_status != "SCORED" or x.matures_at > ts:
                continue
            total += 1
            if last is not None and x.issued_at < last:
                continue
            last = x.matures_at
            out.append((x.predicted - x.actual) * direction)
        return ErrorHistory(out, f"{symbol}, {HORIZON_TEXT[horizon]}, non overlapping intervals matured before the review", total)

    # --- persistence ---
    def persist(self, store: Store, now: datetime, dataset: dict[str, Any], since: datetime | None = None) -> None:
        """Store forecasts issued from since onwards. Earlier ones only feed the error history and can be regenerated."""
        rows = [x for x in self.items if since is None or x.issued_at >= since]
        used = {x.detail.get("fit_id") for x in rows}
        with store.tx():
            if store.one("SELECT 1 FROM forecast_books WHERE book_id=?", (self.book_id,)) is None:
                store.insert("forecast_books", dict(book_id=self.book_id, kind=self.kind, config=self.cfg.model_dump_json(),
                                                    dataset=dataset | {"fits": {k: v for k, v in self.fits.items() if k in used}}, known_at=iso(now)))
            for x in rows:
                persist_forecast(store, self.book_id, self.kind, x)
            for x in rows:
                if x.score_status:
                    persist_score(store, self.book_id, x)


def persist_forecast(store: Store, book_id: str, kind: str, x: Forecast) -> None:
    store.insert("forecasts", dict(
        forecast_id=x.forecast_id, book_id=book_id, symbol=x.symbol, horizon=x.horizon, model=x.model, status=x.status,
        kind=kind, issued_at=iso(x.issued_at), information_cutoff=iso(x.issued_at), data_vintage=x.vintage,
        reference_price=ds(x.reference), predicted_return=ds(x.predicted),
        target_price=ds(x.reference * (1 + x.predicted)) if x.predicted is not None and x.reference is not None else None,
        matures_at=iso(x.matures_at), links_to=x.links_to, detail=x.detail, known_at=iso(x.issued_at)))


def persist_score(store: Store, book_id: str, x: Forecast, *, version: int = 1, vintage: str | None = None,
                  known_at: datetime | None = None, note: str = "scored at original maturity",
                  tolerance: Decimal = Decimal("0.0001")) -> None:
    err = x.predicted - x.actual if x.actual is not None else None
    dirok = None
    if x.actual is not None:
        sg = lambda v: 0 if abs(v) <= tolerance else (1 if v > 0 else -1)      # noqa: E731
        dirok = int(sg(x.predicted) == sg(x.actual))
    store.insert("forecast_scores", dict(
        score_id=f"{x.forecast_id}:v{version}", forecast_id=x.forecast_id, book_id=book_id, version=version,
        data_vintage=vintage or x.vintage, status=x.score_status, observed_price=ds(x.observed), actual_return=ds(x.actual),
        error=ds(err), abs_error=ds(abs(err)) if err is not None else None, direction_correct=dirok,
        detail={"note": note, "matured_at": iso(x.matures_at)}, known_at=iso(known_at or x.scored_at)))


def correct_score(store: Store, forecast_id: str, corrected_price: Decimal, vintage: str, ts: datetime, why: str) -> str:
    """A data correction appends a new score version. The earlier score stays visible in as-of views."""
    f = store.one("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,))
    v = store.one("SELECT MAX(version) FROM forecast_scores WHERE forecast_id=?", (forecast_id,))[0] or 0
    x = Forecast(forecast_id, f["symbol"], f["horizon"], f["model"], "ISSUED", ts, datetime.fromisoformat(f["matures_at"]),
                 D(f["reference_price"]), D(f["predicted_return"]), f["data_vintage"], json.loads(f["detail"]))
    x.observed, x.actual = corrected_price, (corrected_price / x.reference - 1).quantize(RETURN_DIGITS)
    x.score_status, x.scored_at = "SCORED", ts
    with store.tx():
        persist_score(store, f["book_id"], x, version=v + 1, vintage=vintage, known_at=ts, note=why)
    return f"{forecast_id}:v{v + 1}"


def quantile_nearest_rank(values: list[Decimal], q: Decimal) -> Decimal:
    """Nearest rank quantile: the ceil(q*n)-th smallest value."""
    v = sorted(values)
    k = max(1, int((q * len(v)).to_integral_value(rounding="ROUND_CEILING")))
    return v[k - 1]


_ = bisect_left

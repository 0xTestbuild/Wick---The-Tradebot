"""Command line. Everything is offline or paper by default; live is refused by the gate in adapters/live_gate.py."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .config import INSTRUMENTS, ROOT, Mode, ProfileName, RunConfig, Settings, load_run_config
from .models import BrokerReject, BrokerTimeout
from .util import UTC, dumps, iso

DEFAULT_CONFIG = ROOT / "config" / "example_per_instrument.toml"
MANIFEST = ROOT / "config" / "study_manifest.json"


def moment(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC) if len(s) <= 10 else datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def home(a: argparse.Namespace) -> Path:
    p = Path(a.home) if a.home else Settings().horizonlab_home
    p.mkdir(parents=True, exist_ok=True)
    return p


def pick(a: argparse.Namespace) -> tuple[Path, str]:
    """Database and run for report, export and similar commands."""
    from .reporting.read import list_runs
    db = Path(a.db) if a.db else home(a) / "offline.sqlite"
    if not db.exists():
        raise SystemExit(f"{db} does not exist. Build the demo first: python -m horizonlab demo --no-dashboard")
    runs = [r["run_id"] for r in list_runs(db)]
    run = a.run or next((r["run_id"] for r in list_runs(db) if not r["is_comparison"]), runs[0])
    if run not in runs:
        raise SystemExit(f"unknown run {run}. Available: {', '.join(runs)}")
    return db, run


# --- offline -------------------------------------------------------------------------------------------------------------------
def cmd_demo(a: argparse.Namespace) -> int:
    from .demo import build_demo
    db = home(a) / "offline.sqlite"
    if a.rebuild or not db.exists():
        print("Building the offline demo. This takes about a minute and uses no network, account or key.")
        build_demo(db)
        bad = run_audit(db, quiet=True)
        if bad:
            return 1
    print(f"Demo database: {db}")
    return 0 if a.no_dashboard else launch(a, home(a))


def cmd_dashboard(a: argparse.Namespace) -> int:
    return launch(a, home(a))


def launch(a: argparse.Namespace, where: Path) -> int:
    app = Path(__file__).parent / "dashboard" / "app.py"
    env = os.environ | {"HORIZONLAB_HOME": str(where.resolve()), "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep)}
    for k in list(env):                                                      # the dashboard process gets no broker or model key
        if k.startswith(("ALPACA_", "BINANCE_", "OANDA_", "OPENAI_", "ANTHROPIC_", "LIVE_", "CONFIRM_LIVE")):
            env.pop(k)
    print(f"Dashboard: http://localhost:{a.port}  (read only, stop with Ctrl+C)", flush=True)
    cmd = [sys.executable, "-m", "streamlit", "run", str(app), "--server.port", str(a.port), "--server.address", a.address, "--server.headless", "true", "--browser.gatherUsageStats", "false"]
    if os.name == "posix":                                                   # one process, so stopping it stops the server
        os.chdir(ROOT)
        os.execve(sys.executable, cmd, env)
    try:
        return subprocess.call(cmd, env=env, cwd=ROOT)
    except KeyboardInterrupt:
        return 0


def _config(a: argparse.Namespace) -> RunConfig:
    over: dict[str, Any] = {}
    if a.genuine:
        over |= {"synthetic": False, "mode": Mode.REPLAY}
    if a.profile:
        over["profile"] = ProfileName(a.profile)
    if a.multiplier:
        over["multiplier"] = a.multiplier
    cfg = load_run_config(a.config, **over)
    if cfg.mode not in (Mode.OFFLINE, Mode.REPLAY):
        raise SystemExit("a replay configuration must use mode offline or replay")
    return cfg


def cmd_replay(a: argparse.Namespace) -> int:
    from . import experiments as x
    cfg = _config(a)
    db = home(a) / ("my_offline.sqlite" if cfg.synthetic else "my_replay.sqlite")
    rid = a.run_id or f"replay-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    x.run(cfg, rid, moment(a.start), moment(a.end), db, home(a) / "data")
    print(f"Stored in {db}. Report: python -m horizonlab report --db {db} --run {rid} --kind yearly")
    return 0


def cmd_policy(a: argparse.Namespace) -> int:
    from . import experiments as x
    from .reporting.text import usd
    cfg = _config(a)
    db = home(a) / ("my_offline.sqlite" if cfg.synthetic else "my_replay.sqlite")
    rid = a.run_id or f"policy-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    ids = x.run(cfg, rid, moment(a.start), moment(a.end), db, home(a) / "data", x.policy_variants(cfg, rid))
    rows = x.policy_table(db, ids)
    fixed = next(r for r in rows if r["policy"] == "fixed")
    print(f"\n{'SYNTHETIC PRICES. ' if cfg.synthetic else ''}Same money, data and forecasts; valued at {rows[0]['at']}. Starting money {usd(rows[0]['initial'])}.")
    print(f"{'policy':<18}{'equity':>12}{'if sold now':>13}{'vs fixed':>12}{'closed':>8}{'won':>6}{'open':>6}{'losing':>8}{'trade days':>12}{'eligible':>10}{'extended':>10}{'ext. result':>13}")
    for r in rows:
        print(f"{r['policy']:<18}{usd(r['equity']):>12}{usd(r['nlv']):>13}{usd(r['equity'] - fixed['equity'], True):>12}{r['closed']:>8}{r['won']:>6}{r['open']:>6}{r['open_losers']:>8}{r['days']:>12.0f}{r['eligible']:>10}{r['approved']:>10}"
              f"{usd(r['approved_diff'], True) if r['approved_scored'] else 'n/a':>13}")
    print("Losing trades that are still open stay in the comparison at their value after estimated selling costs.")
    return 0


def cmd_scenarios(a: argparse.Namespace) -> int:
    from .reporting.read import Reader
    from .reporting.story import closed_story, forecast_line, open_story
    from .scenarios import SCENARIOS, run_scenario
    from .db import Store
    import tempfile
    names = [a.name] if a.name else list(SCENARIOS)
    if a.name and a.name not in SCENARIOS:
        raise SystemExit(f"unknown scenario. Available: {', '.join(SCENARIOS)}")
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "offline.sqlite"
        st = Store(p, Mode.OFFLINE.value)
        for n in names:
            run_scenario(st, n)
        st.close()
        for n in names:
            with Reader(p, n) as r:
                t = r.real_trades[0]
                lines = closed_story(r, t) if t.status == "CLOSED" else [*open_story(r, t), forecast_line(r, r.forecast(t.forecast_id))]
                print(f"{SCENARIOS[n]} [{n}]\n  {' '.join(s.text for s in lines if s)}\n")
    return 0


# --- reports ---------------------------------------------------------------------------------------------------------------------
def cmd_report(a: argparse.Namespace) -> int:
    from .reporting.briefing import markdown, report, snapshot_for
    from .reporting.read import Reader
    db, run = pick(a)
    at = snapshot_for(db, run, a.kind, a.date) if a.date else None
    with Reader(db, run, at) as r:
        title, secs = report(r, a.kind)
        rew = None
        if a.reword:
            from .reporting.wording import from_settings, reword
            s = Settings()
            key = {"anthropic": s.anthropic_api_key, "openai": s.openai_api_key}.get(s.llm_provider)
            try:
                ask = from_settings(s.llm_provider, s.llm_model, key.get_secret_value() if key else None, s.llm_timeout_s)
            except Exception as e:                                           # noqa: BLE001  the report never depends on a model
                ask = None
                print(f"wording service not available: {e}", file=sys.stderr)
            rew, notes = reword([x.text for sec in secs for x in sec.lines], ask)
            for n in notes:
                print(n, file=sys.stderr)
        text = markdown(r, title, secs, rew)
    if a.out:
        Path(a.out).write_text(text)
        print(f"written: {a.out}")
    else:
        print(text)
    return 0


def cmd_export(a: argparse.Namespace) -> int:
    from .reporting.export import exports
    from .reporting.read import Reader, periods
    db, run = pick(a)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with Reader(db, run) as r:
        flt = {k: v for k, v in (("category", a.category), ("symbol", a.symbol)) if v}
        ts = [t for t in r.trades.values() if all(t.doc[k] in v for k, v in flt.items())]
        for name, text in exports(r, periods(r.run["started_at"], r.at)[a.period], ts, flt).items():
            (out / name).write_text(text)
            print(f"{out / name}: {text.count(chr(10)) - 1} rows")
    return 0


def cmd_webdata(a: argparse.Namespace) -> int:
    from .reporting.webdata import write_webdata
    db, run = pick(a)
    d = write_webdata(db, run, a.out)
    print(f"written: {a.out}, {d['label']} as of {d['at_text']}")
    return 0


def run_audit(db: Path, quiet: bool = False) -> int:
    from .audit import audit_all
    from .db import open_readonly
    tot: dict[str, list[int]] = {}
    for run, checks in audit_all(open_readonly(db)).items():
        for k in checks:
            t = tot.setdefault(k.name, [0, 0])
            t[0] += k.checked
            t[1] += len(k.problems or [])
            for p in (k.problems or [])[:3]:
                print(f"PROBLEM {run}: {k.name}: {p}")
    bad = sum(t[1] for t in tot.values())
    if not quiet:
        for n, (c, b) in tot.items():
            print(f"{'ok ' if not b else 'BAD'} {c:>8} checked  {n}")
    print(f"Consistency audit of {db.name}: {'no problems' if not bad else f'{bad} problems'} in {sum(t[0] for t in tot.values()):,} checks")
    return bad


def cmd_audit(a: argparse.Namespace) -> int:
    return 1 if run_audit(Path(a.db) if a.db else home(a) / "offline.sqlite") else 0


def cmd_backup(a: argparse.Namespace) -> int:
    from .db import Store
    src = home(a) / f"{a.mode}.sqlite"
    if not src.exists():
        raise SystemExit(f"{src} does not exist")
    if Path(a.to).exists():
        raise SystemExit(f"{a.to} exists already")
    st = Store(src, a.mode)
    st.backup(a.to)
    st.close()
    print(f"{src} copied to {a.to}. To restore, stop every process and copy it back to {src}.")
    return 0


# --- genuine history --------------------------------------------------------------------------------------------------------------
def cmd_fetch(a: argparse.Namespace) -> int:
    from .data.cache import ParquetCache
    cache, first, last = ParquetCache(home(a) / "data"), date.fromisoformat(a.start), date.fromisoformat(a.end)
    if a.venue == "binance":
        from .data.binance_archive import fetch
        try:
            for s in a.symbols or ["BTC/USDT"]:
                fetch(cache, s, max(first, date(2017, 8, 1)), last)
        except ConnectionError as e:
            print(f"UNVERIFIED: {e}")
            return 2
        return 0
    from .adapters.history import SYMBOL, fetch as venue_fetch
    from .adapters.paper import MissingCredentials, connect
    try:
        v = connect(a.venue, Settings())
        for s in a.symbols or [SYMBOL[a.venue]]:
            kw = {"feed": a.feed} if a.venue == "alpaca" else {}
            print(json.dumps(venue_fetch(v, cache, s, moment(a.start), moment(a.end) + timedelta(days=1), datetime.now(UTC), **kw), indent=1, default=str))
    except MissingCredentials as e:
        print(f"UNVERIFIED: {e}")
        return 2
    except Exception as e:                                                   # noqa: BLE001
        print(f"UNVERIFIED: {a.venue} history could not be read: {type(e).__name__}: {v.redact(e) if 'v' in locals() else e}")
        return 2
    return 0


def cmd_study(a: argparse.Namespace) -> int:
    from .research import single, study
    root, out = home(a) / "data", home(a) / "study"
    if a.symbol != "BTC/USDT":
        return _single_study(a, root)
    if a.step == "develop":
        with single.only(root, a.symbol) as view:
            study.develop(view, out, a.workers)
    elif a.step == "freeze":
        if MANIFEST.exists() and not a.new_version:
            raise SystemExit(f"{MANIFEST} is frozen already. A changed study needs a new version and unseen evaluation data; then use --new-version.")
        m = study.freeze(out, MANIFEST)
        print(f"frozen {m['sha256']}")
    elif a.step == "evaluate":
        if not (out / "development.json").exists() and not MANIFEST.exists():
            raise SystemExit("run develop and freeze first")
        with single.only(root, a.symbol) as view:
            study.evaluate(view, out, MANIFEST, home(a) / "replay.sqlite", a.workers)
    else:
        from .research.results import write_results
        print(f"written: {write_results(out, MANIFEST, ROOT / 'docs' / 'HISTORICAL_RESULTS.md')}")
    return 0


def _single_study(a: argparse.Namespace, root: Path) -> int:
    from .research import single
    from .research.results import write_results
    k = single.slug(a.symbol)
    out, manifest = home(a) / f"study_{k}", MANIFEST.with_name(f"study_manifest_{k}.json")
    if a.step == "develop":
        single.develop(root, out, a.symbol, a.workers)
    elif a.step == "freeze":
        if manifest.exists() and not a.new_version:
            raise SystemExit(f"{manifest} is frozen already. A changed study needs a new version and unseen evaluation data; then use --new-version.")
        if not (out / "development.json").exists():
            raise SystemExit("run develop first")
        print(f"frozen {single.freeze(out, manifest, a.symbol)['sha256']}")
    elif a.step == "evaluate":
        if not manifest.exists():
            raise SystemExit("run develop and freeze first")
        single.evaluate(root, out, manifest, a.symbol, home(a) / f"replay_{k}.sqlite", a.workers)
    else:
        print(f"written: {write_results(out, manifest, ROOT / 'docs' / f'HISTORICAL_RESULTS_{k.upper()}.md', a.symbol)}")
    return 0


# --- venues ------------------------------------------------------------------------------------------------------------------------
def _record(a: argparse.Namespace, name: str, doc: dict[str, Any]) -> None:
    d = home(a) / "verification"
    d.mkdir(exist_ok=True)
    f = d / f"{name}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    f.write_text(json.dumps(json.loads(dumps(doc)), indent=1))
    print(f"evidence: {f}")


def cmd_paper(a: argparse.Namespace) -> int:
    from .adapters.paper import PAPER_BUDGET, VENUE_SYMBOLS, MissingCredentials, NotReady, PaperRunner, check_connection, connect, order_check, paper_run_id
    from .adapters.lease import LeaseStore
    from .clock import SystemClock
    import time
    syms = tuple(a.symbols or VENUE_SYMBOLS[a.venue])
    wrong = [s for s in syms if s not in VENUE_SYMBOLS[a.venue]]
    if wrong:
        raise SystemExit(f"{a.venue} does not trade {', '.join(wrong)} here. Available: {', '.join(VENUE_SYMBOLS[a.venue])}")
    try:
        v = connect(a.venue, Settings())
    except MissingCredentials as e:
        print(f"UNVERIFIED: {e}")
        _record(a, f"{a.venue}-connect", {"venue": a.venue, "status": "UNVERIFIED", "reason": str(e), "at": iso(datetime.now(UTC).replace(microsecond=0))})
        return 2
    try:
        if a.check:
            doc = check_connection(v, syms, datetime.now(UTC).replace(microsecond=0))
            print(json.dumps(json.loads(dumps(doc)), indent=1))
            _record(a, f"{a.venue}-connection", doc)
            return 0 if doc["ok"] else 2
        if a.order_check:
            lease = LeaseStore(home(a) / "leases.sqlite").acquire(f"{a.venue}:order-check", info="order check")
            try:
                doc = order_check(v, syms[0], lease, SystemClock(), time.sleep)
            finally:
                lease.release()
            print(json.dumps(json.loads(dumps(doc)), indent=1))
            _record(a, f"{a.venue}-orders", doc)
            return 0 if doc["ok"] else 2
        budget = a.budget or PAPER_BUDGET[a.venue]
        doc = PaperRunner(v, home(a), symbols=syms, run_id=a.run_id or paper_run_id(a.venue, budget), max_orders=a.max_orders, budget_usd=budget).run(a.minutes)
        print(json.dumps(json.loads(dumps(doc)), indent=1))
        _record(a, f"{a.venue}-run", doc)
        return 0
    except (NotReady, OSError) as e:
        print(f"NOT STARTED: {v.redact(e)}")
        return 2


def cmd_hourly(a: argparse.Namespace) -> int:
    """One pass of the hourly currency bot. Practice account only: the connection cannot reach any other host."""
    from .adapters.hourly import HourlyRunner
    from .adapters.lease import LeaseHeld
    from .adapters.paper import MissingCredentials, NotReady, connect
    try:
        v = connect("oanda", Settings())
    except MissingCredentials as e:
        print(f"UNVERIFIED: {e}")
        return 2
    r = HourlyRunner(v, a.state or home(a) / "hourly", home(a))
    try:
        if a.reset:
            print(r.reset(a.reset, a.operator, a.why))
            return 0
        doc = r.run(trade=not a.check)
        for x in doc["pairs"]:
            print(f"{x['pair']}  {x['decision']:<14} {x['why']}")
        print(f"{len(doc['open'])} open, {doc['closed_trades']} closed, result ${Decimal(doc['result_usd']):.2f} of demo money" + (". Check only, nothing was sent" if a.check else ""))
        return 2 if any(x["decision"] in ("UNKNOWN", "REJECTED") for x in doc["pairs"]) else 0
    except (NotReady, LeaseHeld, OSError, BrokerTimeout, BrokerReject) as e:
        print(f"NOT DONE: {v.redact(e)}")
        return 2


def cmd_shadow(a: argparse.Namespace) -> int:
    """Live prices, simulated account. No order can be sent: the connection only reads."""
    from .adapters.lease import LeaseHeld
    from .adapters.paper import VENUE_SYMBOLS, MissingCredentials, NotReady, check_connection
    from .adapters.shadow import ShadowRunner, connect_shadow
    from .clock import SystemClock
    syms = tuple(a.symbols or VENUE_SYMBOLS[a.venue])
    wrong = [s for s in syms if s not in VENUE_SYMBOLS[a.venue]]
    if wrong:
        raise SystemExit(f"{a.venue} does not offer {', '.join(wrong)} here. Available: {', '.join(VENUE_SYMBOLS[a.venue])}")
    try:
        v = connect_shadow(a.venue, SystemClock().now)
    except MissingCredentials as e:
        print(f"UNVERIFIED: {e}")
        _record(a, f"{a.venue}-shadow", {"venue": a.venue, "mode": "shadow", "status": "UNVERIFIED", "reason": str(e), "at": iso(datetime.now(UTC).replace(microsecond=0))})
        return 2
    try:
        if a.check:
            doc = check_connection(v, syms, datetime.now(UTC).replace(microsecond=0)) | {"mode": "shadow", "note": "Prices only. The account is simulated."}
        else:
            doc = ShadowRunner(v, home(a), symbols=syms, run_id=a.run_id or "").run(a.minutes)
        print(json.dumps(json.loads(dumps(doc)), indent=1))
        _record(a, f"{a.venue}-shadow-{'connection' if a.check else 'run'}", doc)
        return 0 if doc.get("ok", True) else 2
    except (NotReady, LeaseHeld, OSError) as e:
        print(f"NOT STARTED: {v.redact(e)}")
        return 2


SHADOW_BUDGET = Decimal(1000)                    # simulated dollars for each instrument on the control page. With $10 most crypto orders fall below the exchange's minimum


def cmd_console(a: argparse.Namespace) -> int:
    """The control page of a running bot. Practice needs nothing, binance needs no key, --paper needs the practice account's key."""
    from .console import open_console, run_bot, run_practice
    if a.market == "practice":
        from .simulator import Simulator
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            sim = Simulator(Path(tmp) / "practice.sqlite", start_auto=True, life_s=3600)
            try:
                open_console(lambda desk: run_practice(desk, sim), a.port, a.lan)
            except KeyboardInterrupt:
                print("stopped")
        return 0
    from .adapters.lease import LeaseHeld
    from .adapters.paper import PAPER_BUDGET, VENUE_SYMBOLS, MissingCredentials, NotReady, PaperRunner, connect, paper_run_id
    from .adapters.shadow import ShadowRunner, connect_shadow
    from .clock import SystemClock
    syms = tuple(a.symbols or VENUE_SYMBOLS[a.market])
    if wrong := [s for s in syms if s not in VENUE_SYMBOLS[a.market]]:
        raise SystemExit(f"{a.market} does not offer {', '.join(wrong)} here. Available: {', '.join(VENUE_SYMBOLS[a.market])}")
    budget = a.budget or (PAPER_BUDGET[a.market] if a.paper else SHADOW_BUDGET)
    try:
        r = PaperRunner(connect(a.market, Settings()), home(a), symbols=syms, run_id=a.run_id or paper_run_id(a.market, budget), budget_usd=budget) if a.paper else ShadowRunner(
            connect_shadow(a.market, SystemClock().now), home(a), symbols=syms, run_id=a.run_id or f"shadow-{a.market}" + ("" if budget == 10 else f"-{budget}"), budget_usd=budget)
    except MissingCredentials as e:
        print(f"UNVERIFIED: {e}")
        return 2
    try:
        print("Starting. Loading the price history takes a few minutes the first time.", flush=True)
        doc = open_console(lambda desk: run_bot(desk, r, a.hours), a.port, a.lan)
        print(json.dumps(json.loads(dumps(doc)), indent=1))
        return 0
    except (NotReady, LeaseHeld, OSError) as e:
        print(f"NOT STARTED: {r.venue.redact(e)}")
        return 2


def cmd_admin(a: argparse.Namespace) -> int:
    """Audited manual actions on a paper or shadow run. The runner must be stopped; the account is read first so equity is current."""
    from .adapters.paper import PAPER_BUDGET, MissingCredentials, NotReady, PaperRunner, connect, paper_run_id
    from .adapters.lease import LeaseHeld
    try:
        if a.shadow:
            from .adapters.shadow import ShadowRunner, connect_shadow
            from .clock import SystemClock
            r: PaperRunner = ShadowRunner(connect_shadow(a.venue, SystemClock().now), home(a), run_id=a.run_id or f"shadow-{a.venue}")
        else:
            r = PaperRunner(connect(a.venue, Settings()), home(a), run_id=a.run_id or paper_run_id(a.venue, PAPER_BUDGET[a.venue]))
        print(admin(r, a.cmd, a.target, a.operator, a.why))
    except (MissingCredentials, NotReady, LeaseHeld, ValueError, KeyError) as e:
        print(f"NOT DONE: {e}")
        return 2
    return 0


def admin(r: Any, what: str, target: str, operator: str, why: str) -> str:
    eng = r.start(r.clock.now())
    try:
        if what == "reset-drawdown":
            if target not in eng.scopes:
                raise ValueError(f"unknown allocation {target}. Available: {', '.join(sorted(eng.scopes))}")
            if eng.scopes[target].dd_since is None:
                return f"{target} has no drawdown halt. Nothing was changed."
            eng.reset_drawdown(target, operator, why)
            return f"The drawdown halt of {target} was reset by {operator} and recorded."
        n = eng.clear_review(target, operator, why)
        return f"{n} open reviews of kind {target} were cleared by {operator} and recorded."
    finally:
        r.stop(f"manual action {what} by {operator}")


def cmd_live(a: argparse.Namespace) -> int:
    from .adapters.live_gate import GateFacts, failures
    print(f"Live trading on {a.venue} is refused:")
    for f in failures(a.venue, Settings(), GateFacts(cli_live=True)):
        print(f"  - {f}")
    print("Nothing was sent. This release has no enabled live venue.")
    return 3


def _dollars(text: str) -> Decimal:
    try:
        v = Decimal(text)
    except InvalidOperation:
        v = Decimal(0)
    if not v.is_finite() or v <= 0:
        raise argparse.ArgumentTypeError(f"{text} is not a positive amount")
    return v


# --- parser --------------------------------------------------------------------------------------------------------------------------
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="horizonlab", description="Multi horizon trading research and paper trading. Offline and paper by default.")
    p.add_argument("--home", help="folder for databases and data (default: var, or HORIZONLAB_HOME)")
    sp = p.add_subparsers(dest="cmd", required=True, metavar="command")

    def add(name: str, fn: Any, text: str) -> argparse.ArgumentParser:
        q = sp.add_parser(name, help=text, description=text)
        q.set_defaults(fn=fn)
        return q

    def dash(q: argparse.ArgumentParser) -> None:
        q.add_argument("--port", type=int, default=8501)
        q.add_argument("--address", default="localhost")

    def source(q: argparse.ArgumentParser) -> None:
        q.add_argument("--db", help="database file (default: the offline demo)")
        q.add_argument("--run", help="run id (default: the first main run)")

    def replayish(q: argparse.ArgumentParser) -> None:
        q.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
        q.add_argument("--start", default="2025-01-01T12:00:00Z")
        q.add_argument("--end", default="2025-06-30T21:30:00Z")
        q.add_argument("--run-id")
        q.add_argument("--genuine", action="store_true", help="use the downloaded history instead of synthetic prices")
        q.add_argument("--profile", choices=[x.value for x in ProfileName])
        q.add_argument("--multiplier", help="scaled research, for example 100")

    q = add("demo", cmd_demo, "build the offline demo if needed and open the dashboard")
    q.add_argument("--rebuild", action="store_true")
    q.add_argument("--no-dashboard", action="store_true")
    dash(q)
    dash(add("dashboard", cmd_dashboard, "open the read only dashboard"))
    q = add("scenarios", cmd_scenarios, "run the named scenarios and print their briefings")
    q.add_argument("name", nargs="?")
    replayish(add("replay", cmd_replay, "headless replay of one configuration"))
    replayish(add("policy-compare", cmd_policy, "replay one configuration with every extension policy, cash and buy and hold"))
    q = add("report", cmd_report, "write the daily, monthly or yearly report")
    source(q)
    q.add_argument("--kind", choices=["daily", "monthly", "yearly"], default="daily")
    q.add_argument("--date", help="2025-06-30, 2025-06 or 2025 (default: the last valuation)")
    q.add_argument("--out")
    q.add_argument("--reword", action="store_true", help="also show wording from the configured language model; the original stays")
    q = add("export", cmd_export, "write trades, decisions, forecasts, extensions, costs and the snapshot as CSV")
    source(q)
    q.add_argument("--out", required=True)
    q.add_argument("--period", choices=["today", "mtd", "ytd", "all"], default="all")
    q.add_argument("--category", action="append", choices=["SHORT", "MID", "LONG"])
    q.add_argument("--symbol", action="append", choices=list(INSTRUMENTS))
    q = add("webdata", cmd_webdata, "write one run as a JSON file for the private web page")
    source(q)
    q.add_argument("--out", required=True)
    q = add("audit", cmd_audit, "recalculate ledgers and rules of every stored run and list contradictions")
    q.add_argument("--db")
    q = add("backup", cmd_backup, "copy one database safely while it is in use")
    q.add_argument("--mode", choices=[m.value for m in Mode], default="paper")
    q.add_argument("--to", required=True)
    q = add("fetch-history", cmd_fetch, "download or continue genuine 30 minute history")
    q.add_argument("--venue", choices=["binance", "alpaca", "oanda"], default="binance")
    q.add_argument("--symbols", nargs="+", choices=list(INSTRUMENTS))
    q.add_argument("--start", default="2016-01-01")
    q.add_argument("--end", default="2025-12-31")
    q.add_argument("--feed", choices=["sip", "iex"], default="sip", help="Alpaca only")
    q = add("study", cmd_study, "historical study: develop, freeze, evaluate, report")
    q.add_argument("step", choices=["develop", "freeze", "evaluate", "report"])
    q.add_argument("--symbol", choices=["BTC/USDT", "EUR_USD", "SPY"], default="BTC/USDT", help="each market has its own frozen study")
    q.add_argument("--workers", type=int, default=4)
    q.add_argument("--new-version", action="store_true")
    q = add("paper", cmd_paper, "bounded paper trading on one broker sandbox")
    q.add_argument("venue", choices=["alpaca", "binance", "oanda"])
    q.add_argument("--minutes", type=float, default=60)
    q.add_argument("--max-orders", type=int, default=10, help="most entry orders this run may send; exits are never limited")
    q.add_argument("--budget", type=_dollars, help="sandbox dollars each instrument may use (default: 1000 on oanda, 10 elsewhere)")
    q.add_argument("--symbols", nargs="+", choices=list(INSTRUMENTS))
    q.add_argument("--run-id")
    g = q.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="read only connection check, sends no order")
    g.add_argument("--order-check", action="store_true", help="one resting order that is cancelled, one small buy and its sale, on the sandbox")
    q = add("hourly", cmd_hourly, "one pass of the hourly currency bot on the OANDA practice account; start it once an hour")
    q.add_argument("--check", action="store_true", help="read and decide, send no order")
    q.add_argument("--state", type=Path, help="folder for its records (default: hourly in the home folder)")
    q.add_argument("--reset", metavar="SCOPE", help="lift the 15 percent halt of a pair or PORTFOLIO; needs --operator and --why")
    q.add_argument("--operator")
    q.add_argument("--why")
    q = add("shadow", cmd_shadow, "bounded run on live prices with a simulated account; sends no order")
    q.add_argument("venue", choices=["alpaca", "binance", "oanda"])
    q.add_argument("--minutes", type=float, default=60)
    q.add_argument("--symbols", nargs="+", choices=list(INSTRUMENTS))
    q.add_argument("--run-id")
    q.add_argument("--check", action="store_true", help="only read instrument rules, quotes and bars")
    q = add("console", cmd_console, "control page: see a bot live and pause it, approve or decline its trades, close positions. Never live money")
    q.add_argument("market", nargs="?", default="practice", choices=["practice", "alpaca", "binance", "oanda"], help="practice: invented prices, fast time (default)")
    q.add_argument("--paper", action="store_true", help="trade on the broker's practice account instead of a simulated one")
    q.add_argument("--budget", type=_dollars, help="dollars each instrument may use (default: 1000 simulated; with --paper 1000 on oanda, 10 elsewhere)")
    q.add_argument("--hours", type=float, default=24)
    q.add_argument("--symbols", nargs="+", choices=list(INSTRUMENTS))
    q.add_argument("--run-id")
    q.add_argument("--port", type=int, default=8601)
    q.add_argument("--lan", action="store_true", help="also reachable from other devices in your network, for example a phone")
    for name, text, tgt in (("reset-drawdown", "audited manual reset of a drawdown halt on a paper or shadow run", "allocation, for example SPY or PORTFOLIO"),
                            ("clear-review", "audited release of a reconciliation review on a paper or shadow run", "kind, for example RECONCILIATION_MISMATCH")):
        q = add(name, cmd_admin, text)
        q.add_argument("venue", choices=["alpaca", "binance", "oanda"])
        q.add_argument("target", help=tgt)
        q.add_argument("--operator", required=True)
        q.add_argument("--why", required=True)
        q.add_argument("--shadow", action="store_true", help="act on the shadow run instead of the paper run")
        q.add_argument("--run-id")
    q = add("live", cmd_live, "show why live trading is refused")
    q.add_argument("venue", choices=["alpaca", "binance", "oanda"])
    return p


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    return int(a.fn(a) or 0)

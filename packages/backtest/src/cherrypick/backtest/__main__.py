"""cherrypick-backtest command line.

python -m cherrypick.backtest status              # config, key presence, store, licence clock
python -m cherrypick.backtest key status          # whether the vendor key is in the keyring
python -m cherrypick.backtest key set             # store it (hidden prompt; blank keeps the current one)
python -m cherrypick.backtest key import-env      # copy the vendor's env var into the keyring once
python -m cherrypick.backtest fetch --from 2026-10-13 --to 2026-10-16 [--dataset SPX] [--refetch]
python -m cherrypick.backtest fetch-vix --from 2022-05-16 --to 2025-06-30   # VIX options, then the recorder
python -m cherrypick.backtest fetch-vix --recorded-only --from 2026-08-24 --to 2026-12-04   # no login
python -m cherrypick.backtest fetch-chains --requests FILE [--workers 2] [--limit N]   # end-of-day chains
python -m cherrypick.backtest fetch-chain-paths --requests FILE [--workers 2]   # each expiry's daily path
python -m cherrypick.backtest chains-status        # what the end-of-day chain store holds
python -m cherrypick.backtest fetch-intraday-chains --requests FILE [--workers 1] [--limit N]   # item 31
python -m cherrypick.backtest intraday-status      # what the intraday chain store holds
python -m cherrypick.backtest fetch-addon-weeklies --requests FILE [--workers 1] [--limit N]   # item 35
python -m cherrypick.backtest addon-weeklies-status   # what the add-on weeklies store holds
python -m cherrypick.backtest fetch-stock-minutes --symbols TQQQ,SOXL --from 2021-01-04 --to 2026-12-08
python -m cherrypick.backtest stock-minutes-status   # what the stock minute store holds
python -m cherrypick.backtest coverage [--dataset SPX]
python -m cherrypick.backtest derive-regimes [--dataset SPX]   # regime rows from stored profiles
python -m cherrypick.backtest run flies --arms range-high --window design|holdout|all [--cadence 60]
python -m cherrypick.backtest run meic --arms bp-10k --window design [--cadence 60]   # MEIC's own engine
python -m cherrypick.backtest inventory           # count every changed store into the Data tab's cache
python -m cherrypick.backtest compress-runs [--apply]   # shrink finished runs on disk (dry run by default)
python -m cherrypick.backtest lean-store --all|--store FILE [--apply]   # keep each row once (dry run)
python -m cherrypick.backtest month-store --all|--store FILE [--apply]  # closed months to Parquet (dry run)
python -m cherrypick.backtest purge [--derived] [--apply]   # expunge the vendor's data (dry run by default)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from . import licensing, paths, purge, settings


def _emit(obj: dict) -> None:
    print(json.dumps(obj, indent=1, default=str))


def _emit_compact(obj: dict) -> None:
    """A large answer a program reads, on one line: indented, it takes a line for every value."""
    print(json.dumps(obj, separators=(",", ":"), default=str))


def _vendor_sessions(s: dict) -> int:
    """How many vendor month files exist. A count of files, not of validated sessions: the store's
    own coverage table arrives with the fetch."""
    d = paths.vendor_dir(s)
    return len(list(d.glob("*.db"))) if d.exists() else 0


def cmd_status(args) -> int:
    from . import credential  # not at the top: the keyring is slow to load and few verbs need it

    s = settings.load(args.config)
    vendor = s["vendor"]
    _emit(
        {
            "enabled": s["enabled"],
            "config_file": settings.config_file_present(),
            "vendor": vendor["name"],
            "subscription": vendor["subscription"],
            "transport": vendor["transport"],
            "key_present": credential.key_present(s),
            "key_hint": credential.PORTAL_HINT[vendor["name"]],
            "store": str(paths.vendor_dir(s)),
            "store_files": _vendor_sessions(s),
            "results": str(paths.results_db()),
            "windows": s["windows"],
            "license": licensing.status(s),
        }
    )
    return 0


def cmd_key(args) -> int:
    from . import credential

    s = settings.load(args.config)
    if args.action == "status":
        present = credential.key_present(s)
        _emit(
            {
                "present": present,
                "keyring_service": s["vendor"]["credential"]["keyring_service"],
                "where_to_get_it": credential.PORTAL_HINT[s["vendor"]["name"]],
                "set_with": "python -m cherrypick.backtest key set",
            }
        )
        return 0 if present else 1
    if args.action == "set":
        written = credential.set_key(s)
        _emit({"written": written})
        return 0
    res = credential.import_env(s)
    _emit(res)
    return 0 if res["ok"] else 1


def _fetch_refusal(s: dict) -> str | None:
    """Why a fetch may not run now, or None. Off is off; a lapsed licence forbids new data."""
    if not s["enabled"]:
        return "the backtest config is disabled (set enabled: true in ~/.cherrypick/config/backtest.json)"
    lic = licensing.status(s)
    if not lic["active"]:
        return f"the vendor licence ended on {lic['terminated_on']}; purge by {lic['purge_by']}"
    return None


def recent_span(n: int, today=None) -> tuple[str, str]:
    """The last `n` trading days through today (ET): the nightly job's span. The fetch skips any
    session already complete, so a span that overlaps last night's costs nothing."""
    from cherrypick.core import calendar as _cal
    from cherrypick.core import clock as _clock

    end = today or _clock.now_et().date()
    start = end if _cal.is_trading_day(end) else _cal.previous_trading_day(end)
    for _ in range(max(0, int(n) - 1)):
        start = _cal.previous_trading_day(start)
    return start.isoformat(), end.isoformat()


def _public_closes(symbol: str) -> dict[str, float]:
    """The index's public daily closes the suite keeps (`officialcloses.public_for`); empty for a
    symbol with no such file."""
    from cherrypick.core import volindex

    from . import officialcloses

    return officialcloses.public_for(symbol, volindex.closes)


def cmd_official_closes(args) -> int:
    """Settle a store's sessions on the official close (`officialcloses`): no vendor call. Counts
    what it would change; `--apply` writes it."""
    from . import officialcloses, store

    s = store.tagged(settings.load(args.config), args.store_tag)
    if not store.db_path(s, args.dataset, args.cadence).exists():
        _emit({"symbol": args.dataset.upper(), "corrected": 0, "left": 0, "applied": False})
        return 0
    conn = store.connect(s, args.dataset, args.cadence)
    conn.execute("PRAGMA busy_timeout = 60000")
    try:
        out = officialcloses.correct(conn, args.dataset, _public_closes(args.dataset), apply=args.apply)
        conn.commit()
    finally:
        conn.close()
    _emit(out)
    return 0


def cmd_fetch(args) -> int:
    from . import fetch, store
    from .vendor import VendorRefusal, client_for

    s = store.tagged(settings.load(args.config), args.store_tag)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch refused: {refusal}", file=sys.stderr)
        return 2
    if args.recent:
        args.start, args.end = recent_span(args.recent)
    if not (args.start and args.end):
        print("fetch: give --from and --to, or --recent N", file=sys.stderr)
        return 2
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch refused: {exc}", file=sys.stderr)
        return 2
    # The sessions, then the same sessions' VIX minute series, under one progress bar.
    report = fetch.fetch_with_vix(
        s,
        client,
        args.dataset,
        args.start,
        args.end,
        refetch=args.refetch,
        workers=args.workers,
        cadence=args.cadence,
        stop=_stop_by(args.stop_by),
        log=lambda m: print(m, file=sys.stderr),
        listing_only=args.listing_only,
        public_closes=_public_closes(args.dataset),
    )
    if "vix" in report:
        from . import vixfetch

        why = vixfetch.shortfall(report["vix"])
        if why:  # the SPX sessions are written; the VIX gap is reported, and `fetch-vix` retries it
            print(f"fetch: vix {why}", file=sys.stderr)
    _emit(report)
    return 1 if report.get("aborted") else 0


def cmd_fetch_vix(args) -> int:
    """VIX minute series for sessions already in the store (vixfetch.py): a network verb, refused on
    the same terms as `fetch`."""
    from . import store, vixfetch
    from .vendor import VendorRefusal, client_for

    s = store.tagged(settings.load(args.config), args.store_tag)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-vix refused: {refusal}", file=sys.stderr)
        return 2
    if args.recorded_only and args.refetch:
        print("fetch-vix refused: --recorded-only never replaces a series (drop --refetch)", file=sys.stderr)
        return 2
    client = None
    if not args.recorded_only:  # the recorder alone needs no vendor login, and takes no session lock
        try:
            client = client_for(s)
        except VendorRefusal as exc:
            print(f"fetch-vix refused: {exc}", file=sys.stderr)
            return 2
    report = vixfetch.fetch_vix(
        s, client, args.dataset, args.start, args.end, cadence=args.cadence, refetch=args.refetch,
        recorded_only=args.recorded_only, log=lambda m: print(m, file=sys.stderr),
    )  # fmt: skip
    _emit(report)
    why = vixfetch.shortfall(report)
    if why:
        print(f"fetch-vix incomplete: {why}", file=sys.stderr)
        return 1
    if report.get("aborted"):
        stopped = report["aborted"]
        print(f"fetch-vix: the vendor stopped ({stopped}); the recorder filled the rest", file=sys.stderr)
    if report.get("not_recorded"):
        print(f"fetch-vix: {len(report['not_recorded'])} session(s) not in the recorder", file=sys.stderr)
    return 0


def _stop_by(text: str | None):
    """`--stop-by` (ET wall clock, YYYY-MM-DDTHH:MM) as a callable the fetch asks before each new
    request; None without one."""
    if not text:
        return None
    from zoneinfo import ZoneInfo

    et = ZoneInfo("America/New_York")
    deadline = datetime.fromisoformat(text).replace(tzinfo=et)
    return lambda: datetime.now(et) >= deadline


def cmd_chain_progress(args) -> int:
    """How far the chain store has got through a request list (chainfetch.progress): counts, rate and
    ETA, never a price. Read-only; works for any run, queued or not."""
    from pathlib import Path

    from . import chainfetch

    report = chainfetch.progress(settings.load(args.config), chainfetch.read_requests(Path(args.requests)))
    print(json.dumps(report))
    return 0


def cmd_fetch_chains(args) -> int:
    """End-of-day chains for a study's list of (name, session, expiry) requests (chainfetch.py): a
    network verb, refused on the same terms as `fetch`."""
    from pathlib import Path

    from . import chainfetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-chains refused: {refusal}", file=sys.stderr)
        return 2
    requests = chainfetch.read_requests(Path(args.requests))
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-chains refused: {exc}", file=sys.stderr)
        return 2
    report = chainfetch.fetch_chains(
        s, client, requests, workers=args.workers, refetch=args.refetch, limit=args.limit,
        stop=_stop_by(args.stop_by), log=lambda m: print(m, file=sys.stderr),
    )  # fmt: skip
    _emit(report)
    return 1 if report.get("aborted") else 0


def cmd_fetch_chain_paths(args) -> int:
    """The daily path of each requested expiry (chainfetch.fetch_paths): a network verb, refused on
    the same terms as `fetch`."""
    from pathlib import Path

    from . import chainfetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-chain-paths refused: {refusal}", file=sys.stderr)
        return 2
    requests = chainfetch.read_path_requests(Path(args.requests))
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-chain-paths refused: {exc}", file=sys.stderr)
        return 2
    report = chainfetch.fetch_paths(
        s, client, requests, workers=args.workers, refetch=args.refetch, limit=args.limit,
        stop=_stop_by(args.stop_by), log=lambda m: print(m, file=sys.stderr),
    )  # fmt: skip
    _emit(report)
    return 1 if report.get("aborted") else 0


def cmd_chains_status(args) -> int:
    from . import chainfetch

    _emit(chainfetch.status(settings.load(args.config)))
    return 0


def cmd_fetch_intraday_chains(args) -> int:
    """Intraday chains for a study's list of (name, session, expiry, window) requests
    (intradayfetch.py): a network verb, refused on the same terms as `fetch`."""
    from pathlib import Path

    from . import intradayfetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-intraday-chains refused: {refusal}", file=sys.stderr)
        return 2
    requests, ranges = intradayfetch.read_request_file(Path(args.requests))
    target = intradayfetch.request_store(Path(args.requests))
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-intraday-chains refused: {exc}", file=sys.stderr)
        return 2
    report = intradayfetch.fetch_windows(
        s, client, requests, workers=args.workers, refetch=args.refetch, limit=args.limit,
        stop=_stop_by(args.stop_by), log=lambda m: print(m, file=sys.stderr), strike_ranges=ranges,
        store=target,
    )  # fmt: skip
    _emit(report)
    return 1 if report.get("aborted") else 0


def cmd_fetch_addon_weeklies(args) -> int:
    """SPXW weekly minute greeks for a study's list of (expiry, first session, last session) requests
    (addonfetch.py): a network verb, refused on the same terms as `fetch`."""
    from pathlib import Path

    from . import addonfetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-addon-weeklies refused: {refusal}", file=sys.stderr)
        return 2
    requests = addonfetch.read_requests(Path(args.requests))
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-addon-weeklies refused: {exc}", file=sys.stderr)
        return 2
    report = addonfetch.fetch_spans(
        s, client, requests, workers=args.workers, refetch=args.refetch, limit=args.limit,
        stop=_stop_by(args.stop_by), log=lambda m: print(m, file=sys.stderr),
    )  # fmt: skip
    _emit(report)
    return 1 if report.get("aborted") else 0


def cmd_addon_weeklies_status(args) -> int:
    from . import addonfetch

    _emit(addonfetch.status(settings.load(args.config)))
    return 0


def cmd_intraday_status(args) -> int:
    from . import intradayfetch

    _emit(intradayfetch.status(settings.load(args.config)))
    return 0


def cmd_fetch_flow(args) -> int:
    """The flow fetch (flowfetch.py): a network verb, refused on the same terms as `fetch`."""
    from . import flowfetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-flow refused: {refusal}", file=sys.stderr)
        return 2
    symbols = [x.strip().upper() for x in (args.symbols or "").split(",") if x.strip()]
    if bool(args.plan) == bool(symbols) or (symbols and not (args.start and args.end)):
        print("fetch-flow: give --plan FILE, or --symbols A,B,... with --from and --to", file=sys.stderr)
        return 2
    stop = _stop_by(args.stop_by)
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-flow refused: {exc}", file=sys.stderr)
        return 2
    try:
        plan = (
            flowfetch.read_plan(args.plan)
            if args.plan
            else [(d, sym) for d in flowfetch.sessions(args.start, args.end) for sym in symbols]
        )
        report = flowfetch.fetch_plan(
            s,
            client,
            plan,
            workers=args.workers,
            refetch=args.refetch,
            stop=stop,
            log=lambda m: print(m, file=sys.stderr),
        )
    except VendorRefusal as exc:
        _emit({"aborted": str(exc)})
        return 1
    _emit(report)
    return 0


def cmd_fetch_oi(args) -> int:
    """The open-interest fetch (oifetch.py): a network verb, refused on the same terms as `fetch`."""
    from . import flowfetch, oifetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-oi refused: {refusal}", file=sys.stderr)
        return 2
    stop = _stop_by(args.stop_by)
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-oi refused: {exc}", file=sys.stderr)
        return 2
    try:
        report = oifetch.fetch_plan(
            s,
            client,
            flowfetch.read_plan(args.plan),
            workers=args.workers,
            refetch=args.refetch,
            stop=stop,
            log=lambda m: print(m, file=sys.stderr),
        )
    except VendorRefusal as exc:
        _emit({"aborted": str(exc)})
        return 1
    _emit(report)
    return 0


def cmd_fetch_stock_minutes(args) -> int:
    """The stock minute fetch (stockfetch.py): a network verb, refused on the same terms as `fetch`,
    and before any client is built when its span starts before the tier's first stock session."""
    from . import stockfetch
    from .vendor import VendorRefusal, client_for

    s = settings.load(args.config)
    refusal = _fetch_refusal(s)
    if refusal:
        print(f"fetch-stock-minutes refused: {refusal}", file=sys.stderr)
        return 2
    if args.start < stockfetch.HISTORY_FROM:
        print(
            f"fetch-stock-minutes: --from {args.start} is before {stockfetch.HISTORY_FROM}, "
            "the first session the stock tier serves",
            file=sys.stderr,
        )
        return 2
    symbols = [x.strip().upper() for x in args.symbols.split(",") if x.strip()]
    stop = _stop_by(args.stop_by)
    try:
        client = client_for(s)
    except VendorRefusal as exc:
        print(f"fetch-stock-minutes refused: {exc}", file=sys.stderr)
        return 2
    try:
        report = stockfetch.fetch_plan(
            s,
            client,
            stockfetch.plan(symbols, args.start, args.end),
            workers=args.workers,
            refetch=args.refetch,
            stop=stop,
            log=lambda m: print(m, file=sys.stderr),
        )
    except VendorRefusal as exc:
        _emit({"aborted": str(exc)})
        return 1
    _emit(report)
    return 0


def cmd_stock_minutes_status(args) -> int:
    """What the stock minute store holds: counts only, never a price."""
    from . import stockfetch

    _emit(stockfetch.status_report(settings.load(args.config)))
    return 0


def cmd_flow_coverage(args) -> int:
    from . import flowfetch

    s = settings.load(args.config)
    if not flowfetch.db_path(s).exists():
        _emit({"store": None, "days": {}})
        return 0
    conn = flowfetch.connect(s)
    try:
        rows = conn.execute(
            "SELECT status, COUNT(*) n, COUNT(DISTINCT symbol) names, MIN(session) lo, MAX(session) hi "
            "FROM flow_days GROUP BY status"
        ).fetchall()
        _emit({"store": str(flowfetch.db_path(s)), "days": {r["status"]: dict(r) for r in rows}})
    finally:
        conn.close()
    return 0


def cmd_coverage(args) -> int:
    from . import store

    s = store.tagged(settings.load(args.config), args.store_tag)
    path = store.db_path(s, args.dataset, args.cadence)
    if not path.exists():
        _emit({"symbol": args.dataset.upper(), "complete": 0, "span": None, "refused": [], "store": None})
        return 0
    conn = store.connect(s, args.dataset, args.cadence)
    try:
        _emit({**store.coverage(conn, args.dataset), "store": str(path)})
    finally:
        conn.close()
    return 0


def cmd_derive_regimes(args) -> int:
    """Backfill `gex_regime_history` for every complete session from its stored profile (no vendor call)."""
    from . import regimes, store

    s = store.tagged(settings.load(args.config), args.store_tag)
    if not store.db_path(s, args.dataset, args.cadence).exists():
        _emit({"sessions": 0, "rows": 0})
        return 0
    conn = store.connect(s, args.dataset, args.cadence)
    conn.execute("PRAGMA busy_timeout = 60000")
    try:
        days = [
            r["trade_date"]
            for r in conn.execute(
                "SELECT trade_date FROM vendor_sessions WHERE symbol = ? AND status = ? ORDER BY trade_date",
                (args.dataset.upper(), store.COMPLETE),
            )
        ]
        rows = 0
        for day in days:
            rows += regimes.derive(conn, args.dataset, day)
            conn.commit()
        _emit({"sessions": len(days), "rows": rows})
    finally:
        conn.close()
    return 0


def cmd_rebuild_gamma(args) -> int:
    """List the stored sessions whose gamma counts to the wrong close (`gammarebuild`) and what a rebuild
    would change. A dry run that opens every store read-only, unless `--apply` rebuilds them or
    `--restore` puts the old values back; either way the report is written."""
    from cherrypick.core.jsonio import write_json_atomic

    from . import gammarebuild

    where = paths.vendor_dir(settings.load(args.config))
    options = {"workers": args.workers, "log": lambda m: print(m, file=sys.stderr)}
    if args.apply or args.restore:
        out = gammarebuild.apply(where, restore=args.restore, **options)
    else:
        out = gammarebuild.report(where, **options)
    name = "restored" if args.restore else "applied" if args.apply else "dry-run"
    target = paths.results_dir() / "gamma-rebuild" / f"{name}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(target, out)
    _emit({"stores": out["stores"], "report": str(target)})
    return 0


def cmd_run(args) -> int:
    from . import runner

    s = settings.load(args.config)
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    try:
        report = runner.run(
            s,
            arms,
            args.window,
            symbol=args.dataset,
            cadence=args.cadence,
            start=args.start,
            end=args.end,
            spend_holdout=args.spend_holdout,
            workers=args.workers,
            module=args.module,
            log=lambda m: print(m, file=sys.stderr),
        )
    except runner.RunRefused as exc:
        print(f"run refused: {exc}", file=sys.stderr)
        return 2
    _emit(report)
    return 0


def cmd_read(args) -> int:
    """The console's read surface (readout.py): JSON on stdout, read-only."""
    from . import readout

    if args.what == "overview":
        _emit(readout.overview(settings.load(args.config)))
        return 0
    if args.what == "study-compare":
        from . import paths
        from .study import compare

        root = paths.results_dir() / "research"
        if not args.ids:
            _emit({"ok": True, "studies": compare.listing(root) if root.is_dir() else []})
            return 0
        from cherrypick.core import volindex

        try:
            parents = json.loads(args.parents) if args.parents else {}
        except ValueError:
            parents = None
        if not isinstance(parents, dict):
            _emit({"ok": False, "error": "--parents is a JSON object of each child study's parent"})
            return 1
        out = compare.compare(
            root,
            [x.strip() for x in args.ids.split(",") if x.strip()],
            args.fill,
            design_only=[x.strip() for x in (args.design_only or "").split(",") if x.strip()],
            parents=parents,
            vix=volindex.closes("VIX"),
        )
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "study-trade-report":
        from . import paths
        from .study import compare, tradereport

        root = paths.results_dir() / "research"
        if not args.ids:
            _emit({"ok": True, "studies": tradereport.listing(root) if root.is_dir() else []})
            return 0
        from cherrypick.core import volindex

        folder = root / args.ids.strip()
        if not folder.is_dir():
            _emit({"ok": False, "error": "no result"})
            return 1
        try:
            cut = args.ids.strip() == (args.design_only or "").strip()
            doc = tradereport.document(folder, vix=volindex.closes("VIX"), design_only=cut)
        except compare.NotComparable as exc:
            _emit({"ok": False, "error": str(exc)})
            return 1
        out = tradereport.reply(doc, args.arm, args.window)
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "stores":
        _emit(readout.store_locations(settings.load(args.config)))
        return 0
    if args.what == "signals":
        _emit(readout.signal_studies())
        return 0
    if args.what == "signal":
        out = readout.signal_study(args.name or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "portfolio-sources":
        out = readout.portfolio_sources()
        _emit(out)
        return 0
    if args.what == "automation-specs":
        from . import automationspecs

        out = automationspecs.automation_specs(args.name)
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "automation-runs":
        out = readout.automation_runs(args.name or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "automation-run":
        out = readout.automation_run(args.name or "", args.id or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "automation-reference":
        out = readout.automation_reference(args.name or "", args.id or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "automation-reading":
        out = readout.automation_reading(args.name or "", args.id or "", args.declared)
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "automation-readings":
        out = readout.automation_readings(args.ids or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "group-budget":
        out = readout.group_budget(args.ids or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "arm-reading":
        from . import armref

        out = armref.arm_reading(args.module or "meic", args.name or "")
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "declared":
        from . import declared

        out = declared.declared(args.name)
        _emit(out)
        return 0
    if args.what in ("idea-searches", "idea-search"):
        from . import ideafiles

        out = (
            ideafiles.searches(args.name or "")
            if args.what == "idea-searches"
            else ideafiles.search_result(args.name or "", args.id or "")
        )
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what in ("settings-grids", "settings-grid"):
        from . import gridfiles

        out = (
            gridfiles.grids(args.name or "")
            if args.what == "settings-grids"
            else gridfiles.grid_result(args.name or "", args.id or "")
        )
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what in ("variant-batches", "variant-batch"):
        from . import variantfiles

        out = (
            variantfiles.batches(args.name or "")
            if args.what == "variant-batches"
            else variantfiles.batch_result(args.name or "", args.id or "")
        )
        _emit(out)
        return 0 if out.get("ok") else 1
    if args.what == "freshness":
        _emit({"ok": True, **readout.store_freshness(settings.load(args.config))})
        return 0
    if args.what == "fullset":
        from . import fullsetprogress, paths

        _emit({"ok": True, **fullsetprogress.progress(paths.vendor_dir(settings.load(args.config)))})
        return 0
    if args.what == "summaries":
        _emit(readout.run_summaries((args.ids or "").split(",")))
        return 0
    if args.what == "trades":
        out = readout.run_trades(args.id or "", args.arm or "")
        _emit(out)
        return 0 if out["ok"] else 1
    if args.what == "path":
        from . import tradepath

        out = tradepath.for_trade(args.id or "", args.arm or "", args.session or "", args.position or "")
        _emit(out)
        return 0 if out["ok"] else 1
    from .cards import DEFAULT_DD_PCT, parse_capital, parse_risk_pct, parse_risk_unit

    try:
        capital = parse_capital(args.capital)
        risk_pct = parse_risk_pct(args.risk_pct)
        risk_unit = parse_risk_unit(args.risk_unit)
        # The same rule as the risk percent: above 0, at most 100.
        dd_pct = DEFAULT_DD_PCT if args.dd_pct in (None, "") else parse_risk_pct(args.dd_pct)
    except ValueError as exc:
        _emit({"ok": False, "error": str(exc)})
        return 1
    out = readout.run_report(args.id or "", capital, risk_pct, risk_unit, dd_pct)
    _emit(out)
    return 0 if out["ok"] else 1


def cmd_ideas(args) -> int:
    """The idea search's three verbs (`ideafiles`): `plan` (the run a search would read and its split),
    `declare` (draft one surviving idea's register row into its result) and `holdout` (that idea's one
    held-out test, logged on the result). JSON on stdout."""
    from . import ideafiles

    if args.verb == "plan":
        out = ideafiles.plan(args.name)
    elif args.verb == "declare":
        out = ideafiles.declare(args.name, args.id or "", args.idea or "")
    else:
        out = ideafiles.holdout(args.name, args.id or "", args.idea or "", settings.load(args.config))
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_grid(args) -> int:
    """The settings grid's three verbs: `plan` (the run a grid would replay and its split, the idea
    search's own plan), `declare` (draft one surviving setting's register row into its result) and
    `holdout` (that setting's one held-out test, logged on the result). JSON on stdout."""
    from . import gridfiles, ideafiles

    if args.verb == "plan":
        out = ideafiles.plan(args.name)
    elif args.verb == "declare":
        out = gridfiles.declare(args.name, args.id or "", args.setting or "")
    else:
        out = gridfiles.holdout(args.name, args.id or "", args.setting or "", settings.load(args.config))
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_variants(args) -> int:
    """The advisor's variants' two verbs: `declare` (draft one surviving variant's register row into its
    result) and `holdout` (that variant's one held-out test, logged on the result). JSON on stdout. The
    replay is `scripts/variant_replay.py`, which needs the automations engine."""
    from . import variantfiles

    if args.verb == "declare":
        out = variantfiles.declare(args.name, args.id, args.variant)
    else:
        out = variantfiles.holdout(args.name, args.id, args.variant, settings.load(args.config))
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_library(args) -> int:
    """The library screen's two verbs (`library`): `results` (every candidate's design read, never its
    trades, and the library's trial count) and `declare` (draft one passing point's register row into
    its result). JSON on stdout. The plan and the replay are `scripts/library_screen.py`, which needs
    the automations engine."""
    from cherrypick.core.clock import now_et

    from . import library

    if args.verb == "results":
        out = library.results()
        _emit_compact(out)
        return 0 if out.get("ok") else 1
    if not (args.id and args.point):
        out = {"ok": False, "error": "declare needs --id and --point"}
    else:
        out = library.declare(args.id, args.point, now=now_et().isoformat(timespec="seconds"))
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_inventory(args) -> int:
    """Count every store changed since its last count (the supervisor's backtest-inventory job). The
    console's overview never counts, so this is what moves the Data tab's numbers. Names only out."""
    from . import stores

    out = stores.inventory(settings.load(args.config))
    pending = [s["file"] for s in out["stores"] + out["undeclared"] if s.get("pending")]
    _emit({"ok": True, "recounted": out["recounted"], "pending": pending})
    return 0


def cmd_purge(args) -> int:
    s = settings.load(args.config)
    if args.apply:
        report = purge.apply(s, derived=args.derived)
    else:
        report = purge.plan(s, derived=args.derived)
        report["dry_run"] = True
    if len(report["listing"]) > 20:
        report["listing"] = report["listing"][:20] + [f"... {len(report['listing']) - 20} more"]
    _emit(report)
    return 0 if not report.get("remaining") else 1


def cmd_compress_runs(args) -> int:
    from . import compressruns

    report = compressruns.run(
        apply=args.apply, unfinished=args.unfinished, verify=args.verify, only=args.run
    )  # fmt: skip
    _emit(report)
    return 0 if report["ok"] else 1


def cmd_lean_store(args) -> int:
    from . import leanstore

    s = settings.load(args.config)
    if args.all:
        log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
        report = leanstore.run_all(s, apply=args.apply, drop=args.drop_old, log=log)
    else:
        step = leanstore.drop_old if args.drop_old else leanstore.run
        report = step(s, args.store, apply=args.apply)
    _emit(report)
    return 0 if report["ok"] else 1


def cmd_month_store(args) -> int:
    from . import monthstore

    s = settings.load(args.config)
    if args.all:
        log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
        report = monthstore.run_all(s, apply=args.apply, drop=args.drop_old, workers=args.workers, log=log)
    elif args.drop_old:
        report = monthstore.drop_old(s, args.store, apply=args.apply)
    else:
        report = monthstore.run(s, args.store, apply=args.apply, workers=args.workers)
    _emit(report)
    return 0 if report["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m cherrypick.backtest")
    p.add_argument("--config", default=None, help="a config file to use instead of the usual search")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    k = sub.add_parser("key")
    k.add_argument("action", choices=("status", "set", "import-env"))
    k.set_defaults(fn=cmd_key)
    f = sub.add_parser("fetch", help="fetch vendor sessions into the store (the only network verb)")
    f.add_argument("--dataset", default="SPX")
    f.add_argument("--from", dest="start", default=None)
    f.add_argument("--to", dest="end", default=None)
    f.add_argument(
        "--recent", type=int, default=None, help="the last N trading days through today (the nightly job)"
    )
    f.add_argument("--refetch", action="store_true", help="re-fetch sessions already complete")
    f.add_argument(
        "--listing-only",
        action="store_true",
        help="record the span's days with no same-day expiry and pull no session (see fetch.fetch)",
    )
    f.add_argument(
        "--workers", type=int, default=1, help="sessions pulled at a time (default 1; see fetch.fetch)"
    )
    f.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: pull no new session after it")
    f.set_defaults(fn=cmd_fetch)
    fv = sub.add_parser(
        "fetch-vix", help="VIX minutes for stored sessions: VIX options (network), then the recorder"
    )
    fv.add_argument("--dataset", default="SPX")
    fv.add_argument("--from", dest="start", required=True)
    fv.add_argument("--to", dest="end", required=True)
    fv.add_argument("--refetch", action="store_true", help="replace sessions that already hold VIX rows")
    fv.add_argument(
        "--recorded-only",
        action="store_true",
        help="copy the gex recorder's VIX only: no vendor login (sessions it lacks are listed not_recorded)",
    )
    fv.set_defaults(fn=cmd_fetch_vix)
    fc = sub.add_parser("fetch-chains", help="end-of-day chains for a study's request list (a network verb)")
    fc.add_argument(
        "--requests", required=True, help='JSON: {"requests": [{"symbol","session","expiration"}]}'
    )
    fc.add_argument(
        "--workers",
        type=int,
        default=2,
        help="concurrent requests on the one session (the tier caps it: settings.concurrency)",
    )
    fc.add_argument("--limit", type=int, help="fetch at most this many requests this run")
    fc.add_argument("--refetch", action="store_true", help="replace requests already complete or empty")
    fc.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no request after it")
    fc.set_defaults(fn=cmd_fetch_chains)
    fi = sub.add_parser(
        "fetch-intraday-chains", help="intraday chains for a study's request list (a network verb)"
    )
    fi.add_argument(
        "--requests",
        required=True,
        help='JSON: {"requests": [{"symbol","session","expiration","start","end","interval"?}]}',
    )
    fi.add_argument("--workers", type=int, default=1, help="concurrent requests on the one session")
    fi.add_argument("--limit", type=int, help="fetch at most this many requests this run")
    fi.add_argument("--refetch", action="store_true", help="replace requests already complete or empty")
    fi.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no request after it")
    fi.set_defaults(fn=cmd_fetch_intraday_chains)
    fa = sub.add_parser(
        "fetch-addon-weeklies", help="SPXW weekly minute greeks for a study's request list (a network verb)"
    )
    fa.add_argument("--requests", required=True, help='JSON: {"requests": [{"expiration","first","last"}]}')
    fa.add_argument("--workers", type=int, default=1, help="concurrent requests on the one session")
    fa.add_argument("--limit", type=int, help="fetch at most this many requests this run")
    fa.add_argument("--refetch", action="store_true", help="replace requests already complete")
    fa.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no request after it")
    fa.set_defaults(fn=cmd_fetch_addon_weeklies)
    sub.add_parser("addon-weeklies-status", help="what the add-on weeklies store holds").set_defaults(
        fn=cmd_addon_weeklies_status
    )
    sub.add_parser("intraday-status", help="what the intraday chain store holds").set_defaults(
        fn=cmd_intraday_status
    )
    cp = sub.add_parser("chain-progress", help="how far the chain store is through a request list")
    cp.add_argument("--requests", required=True)
    cp.set_defaults(fn=cmd_chain_progress)
    fp = sub.add_parser(
        "fetch-chain-paths",
        help="each expiry's chain at every session's close in a range, one vendor call per symbol and "
        "session, every expiry at once (a network verb)",
    )
    fp.add_argument(
        "--requests", required=True, help='JSON: {"requests": [{"symbol","expiration","start","through"}]}'
    )
    fp.add_argument(
        "--workers",
        type=int,
        default=2,
        help="concurrent requests on the one session (the tier caps it: settings.concurrency)",
    )
    fp.add_argument("--limit", type=int, help="fetch at most this many paths this run")
    fp.add_argument("--refetch", action="store_true", help="replace paths already complete or empty")
    fp.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no path after it")
    fp.set_defaults(fn=cmd_fetch_chain_paths)
    cs = sub.add_parser("chains-status", help="what the end-of-day chain store holds")
    cs.set_defaults(fn=cmd_chains_status)
    ff = sub.add_parser("fetch-flow", help="large options orders per name and session (a network verb)")
    ff.add_argument("--symbols", help="comma-separated stock symbols (with --from/--to)")
    ff.add_argument("--from", dest="start")
    ff.add_argument("--to", dest="end")
    ff.add_argument(
        "--plan",
        help="a plan file, {sessions: {session: [symbols]}} (packages/backtest/scripts/flow_fetch_plan.py)",
    )
    ff.add_argument("--workers", type=int, default=1, help="concurrent requests on the one session")
    ff.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no request after it")
    ff.add_argument("--refetch", action="store_true", help="re-fetch days already complete")
    ff.set_defaults(fn=cmd_fetch_flow)
    sub.add_parser("flow-coverage", help="the flow store's days by status").set_defaults(fn=cmd_flow_coverage)
    fo = sub.add_parser("fetch-oi", help="open interest per contract per name and session (a network verb)")
    fo.add_argument("--plan", required=True, help="a plan file, {sessions: {session: [symbols]}}")
    fo.add_argument("--workers", type=int, default=1, help="concurrent requests on the one session")
    fo.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no request after it")
    fo.add_argument("--refetch", action="store_true", help="re-fetch days already complete")
    fo.set_defaults(fn=cmd_fetch_oi)
    fs = sub.add_parser(
        "fetch-stock-minutes", help="stock quotes each minute, 04:00-20:00 ET, and the close (a network verb)"
    )
    fs.add_argument("--symbols", required=True, help="comma-separated stock symbols")
    fs.add_argument("--from", dest="start", required=True)
    fs.add_argument("--to", dest="end", required=True)
    fs.add_argument("--workers", type=int, default=2, help="concurrent requests on the one session")
    fs.add_argument("--stop-by", help="ET wall clock, YYYY-MM-DDTHH:MM: start no request after it")
    fs.add_argument("--refetch", action="store_true", help="re-fetch days already complete")
    fs.set_defaults(fn=cmd_fetch_stock_minutes)
    sub.add_parser("stock-minutes-status", help="what the stock minute store holds").set_defaults(
        fn=cmd_stock_minutes_status
    )
    cv = sub.add_parser("coverage", help="sessions in the store, complete and refused")
    cv.add_argument("--dataset", default="SPX")
    cv.set_defaults(fn=cmd_coverage)
    oc = sub.add_parser(
        "official-closes", help="settle stored sessions on the official close (no vendor call)"
    )
    oc.add_argument("--dataset", default="SPX")
    oc.add_argument("--apply", action="store_true", help="write the closes (without it, only counts)")
    oc.set_defaults(fn=cmd_official_closes)
    dr = sub.add_parser("derive-regimes", help="backfill regime rows from stored profiles (no vendor call)")
    dr.add_argument("--dataset", default="SPX")
    dr.set_defaults(fn=cmd_derive_regimes)
    rg = sub.add_parser(
        "rebuild-gamma",
        help="list stored sessions whose gamma counts to the wrong close; a dry run unless told to write",
    )
    rg.add_argument("--workers", type=int, default=6, help="sessions read at once, one process each")
    how = rg.add_mutually_exclusive_group()
    how.add_argument("--apply", action="store_true", help="rebuild them, keeping the old values in the store")
    how.add_argument("--restore", action="store_true", help="put the old values back")
    rg.set_defaults(fn=cmd_rebuild_gamma)
    rn = sub.add_parser("run", help="replay a module's arms over the store's sessions (results stay local)")
    rn.add_argument("module", choices=("flies", "meic"))
    rn.add_argument("--arms", default="control", help="comma-separated; control always runs beside them")
    rn.add_argument("--window", required=True, choices=("design", "holdout", "all"))
    rn.add_argument("--dataset", default="SPX")
    rn.add_argument("--from", dest="start", default=None, help="a sub-span of the window")
    rn.add_argument("--to", dest="end", default=None)
    rn.add_argument(
        "--spend-holdout",
        dest="spend_holdout",
        action="store_true",
        help="accepted so older commands still run; does nothing",
    )
    rn.add_argument(
        "--provisional",
        action="store_true",
        help="accepted so older commands still run; does nothing",
    )
    rn.add_argument(
        "--unvalidated-holdout",
        dest="unvalidated_holdout",
        action="store_true",
        help="accepted so older commands still run; does nothing",
    )
    rn.add_argument("--workers", type=int, default=4)
    rn.set_defaults(fn=cmd_run)
    rd = sub.add_parser("read", help="the console's read surface: JSON, read-only")
    rd.add_argument(
        "what",
        choices=(
            "overview", "run", "trades", "path", "stores", "summaries", "signals", "signal",
            "automation-runs", "automation-run", "automation-reference", "automation-reading", "fullset",
            "freshness", "portfolio-sources", "idea-searches", "idea-search", "settings-grids",
            "settings-grid", "declared", "arm-reading", "group-budget", "automation-readings",
            "variant-batches", "variant-batch", "study-compare", "study-trade-report",
            "automation-specs",
        ),
    )  # fmt: skip
    rd.add_argument(
        "--ids",
        default=None,
        help="with `summaries`: run ids, comma separated; with `study-compare`: study folders (item122,...), "
        "none to list every study and whether it can be compared; with `group-budget`: automation=run pairs, "
        "comma separated; with `automation-readings`: automation=run or automation=run:declared pairs, "
        "comma separated",
    )
    rd.add_argument(
        "--name",
        default=None,
        help="with `signal`: the signal study's name; with `automation-runs`, `automation-run`, "
        "`automation-reference`, `automation-reading`, `idea-searches`, `idea-search`, `settings-grids`, "
        "`settings-grid`, `variant-batches` or `variant-batch`: the automation; with `declared` or "
        "`automation-specs`, only that "
        "automation's; with `arm-reading`, the module's paper arm",
    )
    rd.add_argument(
        "--id",
        default=None,
        help="with `run`, `trades` or `path`: the run id; with `automation-run`, `automation-reference`, "
        "`automation-reading`, `idea-search`, `settings-grid` or `variant-batch`: the result's name",
    )
    rd.add_argument("--arm", default=None, help="with `trades`, `path` or `study-trade-report`: the arm")
    rd.add_argument("--window", default=None, help="with `study-trade-report`: the judged window's key")
    rd.add_argument(
        "--fill",
        default="model",
        choices=("model", "mid"),
        help="with `study-compare`: the fill read (model, the verdict's; mid is a reading only)",
    )
    rd.add_argument(
        "--design-only",
        dest="design_only",
        default=None,
        help="with `study-compare`: studies read only before their first split (a seen holdout), "
        "comma separated",
    )
    rd.add_argument(
        "--parents",
        default=None,
        help="with `study-compare`: a JSON object, each child study's declared parent and filter",
    )
    rd.add_argument(
        "--declared",
        type=int,
        default=None,
        help="with `automation-reading`: the sample the automation's forward rule declares (`min_obs`)",
    )
    rd.add_argument("--session", default=None, help="with `path`: the trade's session (YYYY-MM-DD)")
    rd.add_argument(
        "--module",
        default=None,
        help="with `arm-reading`: the module whose paper arm `--name` is (meic, the default)",
    )
    rd.add_argument("--position", default=None, help="with `path`: the trade's position id")
    rd.add_argument(
        "--capital",
        default=None,
        help="with `run`: the cards' account in dollars (default: peak session risk)",
    )
    rd.add_argument(
        "--risk-pct",
        default=None,
        help="with `run`: the compounded lens's share of equity at risk each session, in percent (default 2)",
    )
    rd.add_argument(
        "--risk-unit",
        default=None,
        help="with `run`: the lens's risk per unit, `max_loss` (default) or `stop` (MEIC's stops at trigger)",
    )
    rd.add_argument(
        "--dd-pct",
        default=None,
        help="with `run` and a capital: the sizing check's p99 drawdown cap, % of it (default 30)",
    )
    rd.set_defaults(fn=cmd_read)
    ix = sub.add_parser("ideas", help="the idea search: plan one, declare an idea, its one held-out test")
    ix.add_argument("verb", choices=("plan", "declare", "holdout"))
    ix.add_argument("--name", required=True, help="the saved automation")
    ix.add_argument("--id", default=None, help="with `declare` or `holdout`: the search result's name")
    ix.add_argument("--idea", default=None, help="with `declare` or `holdout`: the idea's id in that result")
    ix.set_defaults(fn=cmd_ideas)
    gx = sub.add_parser("grid", help="the settings grid: plan one, declare a setting, its one held-out test")
    gx.add_argument("verb", choices=("plan", "declare", "holdout"))
    gx.add_argument("--name", required=True, help="the saved automation")
    gx.add_argument("--id", default=None, help="with `declare` or `holdout`: the grid result's name")
    gx.add_argument("--setting", default=None, help="with `declare` or `holdout`: the setting's id there")
    gx.set_defaults(fn=cmd_grid)
    vx = sub.add_parser("variants", help="the advisor's variants: declare one, its one held-out test")
    vx.add_argument("verb", choices=("declare", "holdout"))
    vx.add_argument("--name", required=True, help="the saved automation")
    vx.add_argument("--id", required=True, help="the variant batch's result name")
    vx.add_argument("--variant", required=True, help="the variant's id in that result")
    vx.set_defaults(fn=cmd_variants)
    lx = sub.add_parser("library", help="the library screen: its results, declare a passing point")
    lx.add_argument("verb", choices=("results", "declare"))
    lx.add_argument("--id", default=None, help="with `declare`: the library result's name")
    lx.add_argument("--point", default=None, help="with `declare`: `base` or a setting's id there")
    lx.set_defaults(fn=cmd_library)
    sub.add_parser(
        "inventory", help="count every store changed since its last count (the Data tab's numbers)"
    ).set_defaults(fn=cmd_inventory)
    for sp in (f, fv, cv, oc, dr, rn):
        sp.add_argument(
            "--cadence",
            type=int,
            default=None,
            help="seconds between samples (default store.cadence_seconds); each cadence is its own file",
        )
    from .store import TAGS

    for sp in (f, fv, cv, oc, dr):
        sp.add_argument(
            "--store-tag",
            default=None,
            choices=tuple(TAGS),
            help="a declared store variant (store.TAGS, e.g. wide): its own file and strike count",
        )
    cr = sub.add_parser("compress-runs")
    cr.add_argument("--run", action="append", help="only this run (repeatable)")
    cr.add_argument("--unfinished", action="store_true", help="also runs with no report, idle for a day")
    cr.add_argument("--verify", action="store_true", help="compare each file's contents before and after")
    cr.add_argument("--apply", action="store_true", help="actually compress (default is a dry run)")
    cr.set_defaults(fn=cmd_compress_runs)
    ls = sub.add_parser("lean-store")
    which = ls.add_mutually_exclusive_group(required=True)
    which.add_argument("--store", help="the intraday chain store's file name")
    which.add_argument("--all", action="store_true", help="every intraday chain store, the smallest first")
    ls.add_argument(
        "--drop-old",
        action="store_true",
        help="with --store, only delete the old file a pass kept; with --all, delete each as it goes",
    )
    ls.add_argument("--apply", action="store_true", help="actually do it (default is a dry run)")
    ls.set_defaults(fn=cmd_lean_store)
    ms = sub.add_parser("month-store", help="move an intraday store's closed months to Parquet")
    which = ms.add_mutually_exclusive_group(required=True)
    which.add_argument("--store", help="the intraday chain store's file name")
    which.add_argument("--all", action="store_true", help="every full-set intraday store, the smallest first")
    ms.add_argument(
        "--drop-old",
        action="store_true",
        help="with --store, only delete the old file a pass kept; with --all, delete each as it goes",
    )
    ms.add_argument("--workers", type=int, default=4, help="months written or compared at once (default 4)")
    ms.add_argument("--apply", action="store_true", help="actually do it (default is a dry run)")
    ms.set_defaults(fn=cmd_month_store)
    pg = sub.add_parser("purge")
    pg.add_argument("--derived", action="store_true", help="also remove results derived from the data")
    pg.add_argument("--apply", action="store_true", help="actually delete (default is a dry run)")
    pg.set_defaults(fn=cmd_purge)
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except settings.SettingsError as exc:
        print(f"backtest config: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

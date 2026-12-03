"""`python -m cherrypick.core.portfolio` -- the portfolio reading of a chosen set of arms, as JSON.

Command:
    read --manifest JSON --start YYYY-MM-DD [--from YYYY-MM-DD|shared] [--end YYYY-MM-DD]
         [--last N] [--compare halves|before]
         [--period day|week] [--weights equal_risk|booked] [--account DOLLARS]

`--start` is the floor: the earliest session read. The window is `--from` (default the floor; `shared`:
the latest first close among the arms) to `--end` (default the latest close), cut to its last N
periods by `--last` (`portfolio.resolve_window`). An arm that closed something before the window
starts was running, so its span starts with the window rather than at its first close inside it.
`--compare` reads the same arms again over other windows (`portfolio.compare_windows`) and adds
`compare: {how, windows: [portfolio.headline]}`, the window itself first; a window with nothing to
read (before the floor) has start null.

`--manifest` is a JSON list, one entry per arm, of two kinds:

- **A ledger arm** {"key", "db", "schema", "tag", "era"} (`kind` absent or "ledger"): `tag` the
  metrics group tag (`<arm>` or `<arm>@<experiment>`), `era` the module's stamped era or null. Read
  exactly as `python -m cherrypick.core.metrics read` reads it (`ledgers.READERS`, the era filter,
  `session_nets_dated`), so a session net here is the P&L calendar's cell.
- **A backtest arm** {"key", "kind": "backtest", "path", "arm"}: one arm of a backtest result file
  (a Builder run or a study result, `portfolio.results`), its net per exit session at the verdict
  pricing kind. Its span starts at the run's first session, not its first close. Optional
  "licensed": true marks it licensed where the file itself does not say so (the caller knows the
  folder it came from).

Output: {"ok": true, **portfolio(...), "floor", "open_risk": openrisk.open_risk(...), "sources": {key: {kind,
licensed, window}}, "licensed": bool, "failures": [{key, error}]}. An arm whose source cannot be read
is named under `failures` and left out, never read as zeros. `open_risk` is the max loss the arms
hold at once (`portfolio.openrisk`), against `--account` when given. `licensed` is true when any arm
read was derived from licensed vendor data: the reading then stays under ~/.cherrypick like the
result it came from.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from cherrypick.core import ledgers
from cherrypick.core import metrics as _metrics

from . import compare_windows, headline, portfolio, resolve_window
from . import openrisk as _openrisk
from . import results as _results


def _arm_records(entry: dict, start: str, end: str) -> list[dict]:
    schema = ledgers.canonical_schema(entry["schema"])
    reader = ledgers.READERS.get(schema)
    if reader is None:
        raise ValueError(f"unknown schema {entry['schema']!r}")
    conn = ledgers.connect_ro(entry["db"])
    try:
        records = reader(conn, start, end)
    finally:
        conn.close()
    era = entry.get("era")
    if era and era != "ALL" and schema in ledgers.ERA_SCHEMAS:
        records = [r for r in records if r.get("era") == era]
    # A tag is the arm alone, as core.metrics groups it (#1579).
    return [r for r in records if r["arm"] == entry["tag"]]


def _backtest_trades(entry: dict, start: str, end: str | None) -> tuple[list[dict], dict]:
    doc = json.loads(Path(entry["path"]).read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise _results.ResultError("not a backtest result")
    trades = [
        t
        for t in _results.trades_of(doc, entry["arm"])
        if (s := _results.exit_session(t)) is not None and s >= start and (end is None or s <= end)
    ]
    window = _results.window_of(doc)
    source = {
        "kind": "backtest",
        "licensed": _results.licensed(doc) or bool(entry.get("licensed")),
        "window": list(window) if window else None,
    }
    return trades, source


def cmd_read(args) -> dict:
    try:
        manifest = json.loads(args.manifest)
    except ValueError as exc:
        return {"ok": False, "error": f"manifest is not JSON: {exc}"}
    floor = args.start
    series, sources, runs, intervals, failures = {}, {}, {}, {}, []
    for entry in manifest:
        try:
            kind = entry.get("kind", "ledger")
            key = entry["key"]
            if kind == "backtest":
                trades, sources[key] = _backtest_trades(entry, floor, args.end)
                series[key] = _results.session_nets(trades)
                intervals[key] = [(_results.exit_session(t), _openrisk.backtest_interval(t)) for t in trades]
                window = sources[key]["window"]
                if window:
                    runs[key] = max(window[0], floor)
            elif kind == "ledger":
                records = _arm_records(entry, floor, args.end)
                series[key] = dict(_metrics.session_nets_dated(records))
                intervals[key] = [(r.get("session"), _openrisk.ledger_interval(r)) for r in records]
                sources[key] = {"kind": "ledger", "licensed": False, "window": None}
            else:
                raise ValueError(f"unknown manifest kind {kind!r}")
        except (sqlite3.Error, OSError, ValueError, KeyError) as exc:
            failures.append({"key": entry.get("key"), "error": str(exc)})
    start, end = resolve_window(
        series,
        floor=floor,
        start=getattr(args, "window_from", None),
        end=args.end,
        period=args.period,
        last=getattr(args, "last", None),
        span_from=runs,
    )

    def spans(lo: str) -> dict[str, str]:
        # A backtest arm counts from its run's start; any arm that closed before the window was running.
        out = {k: max(r, lo) for k, r in runs.items()}
        for k, nets in series.items():
            if k not in out and any(s[:10] < lo for s in nets):
                out[k] = lo
        return out

    def read(lo: str, hi: str) -> dict:
        return portfolio(
            series, start=lo, end=hi, period=args.period, weights=args.weights, span_from=spans(lo)
        )

    reading = read(start, end)
    held = {k: [iv for s, iv in rows if s and start <= s[:10] <= end] for k, rows in intervals.items()}
    account = getattr(args, "account", None)
    extra = {}
    how = getattr(args, "compare", None)
    if how:
        windows = [headline(reading, "window")]
        for w in compare_windows(start, end, floor=floor, how=how, period=args.period):
            windows.append(w if w["start"] is None else headline(read(w["start"], w["end"]), w["kind"]))
        extra["compare"] = {"how": how, "windows": windows}
    return {
        "ok": True,
        **reading,
        "floor": floor,
        **extra,
        "open_risk": _openrisk.open_risk(held, account=account),
        "sources": sources,
        "licensed": any(s["licensed"] for s in sources.values()),
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.portfolio", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rd = sub.add_parser("read")
    rd.add_argument("--manifest", required=True)
    rd.add_argument("--start", required=True)
    rd.add_argument("--from", dest="window_from", default=None, help="the window's start: a date or 'shared'")
    rd.add_argument("--end", default=None, help="default: the latest close any arm made")
    rd.add_argument("--last", type=int, default=None, help="only the window's last N periods")
    rd.add_argument("--compare", choices=("halves", "before"), default=None)
    rd.add_argument("--period", choices=("day", "week"), default="day")
    rd.add_argument("--weights", choices=("equal_risk", "booked"), default="equal_risk")
    rd.add_argument(
        "--account", type=float, default=None, help="dollars: open risk is also read as a share of it"
    )
    args = ap.parse_args(argv)
    result = cmd_read(args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

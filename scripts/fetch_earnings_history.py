"""Each earnings-calendar name's past reports: how the stock moved against the move its options priced.

**What it is for.** The console's Screeners > earnings tab opens a calendar row into a chart of that
name's past reports: the expected move, the reaction day's open, high, low and close. This builds the
file the chart reads, one per name; the console reads it and decides nothing.

**Which names.** Every row of the earnings-calendar files of the last `DAYS_BEHIND` days whose report
is still ahead or at most `DAYS_BEHIND` days past. The calendar lists only the names the liquidity
verdict calls tradable, so this does too. After the run a name outside that window has its file
removed; it is built again when the name next appears on the calendar.

**Report dates.** Dolt's earnings calendar first. It misses some reports (COST's March reports are
absent from 2024 on), so Yahoo's earnings dates (yfinance `get_earnings_dates`) fill the gaps: a
Yahoo date counts only when no Dolt date is within `SAME_REPORT_DAYS` days of it, so the two never
list one report twice. Yahoo's time of day gives its timing (at or after 16:00 New York: after the
close; before 09:30: before the open; otherwise unknown). Each report carries its `source`. A 403 or
429 from Yahoo ends Yahoo's part of the run, and a name whose Yahoo read failed keeps the file it had.

**Prices and the expected move are Dolt's**, read the way the earnings module's winrate reads them
(`scanner.pre_and_reaction_closes`, `scanner.fetch_atm_straddle_price`): the close before the report,
the reaction day's bar, and the ATM straddle on the first expiry on or after the reaction day. The
chart's expected move is the FULL straddle, as the broker's platform shows it (the user's choice,
2026-12-11), not the 0.85 of it the suite's screens use (`core.structures.expected_move`). Dolt's chains are
monthlies, so that expiry can be weeks past the report and the straddle carries that time too; each
report records the expiry. A report whose timing is unknown is listed without a reaction; one with
no chain row has no expected move. The broker's daily candles start in late 2022, so prices stay
Dolt's.

Written to `technicals/earnings-calendar/history/<SYMBOL>.json`. A script, not package code: it
reaches the network (Yahoo).

    python scripts/fetch_earnings_history.py [--symbols COST,ORCL]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DAYS_BEHIND = 7
SAME_REPORT_DAYS = 20
FIRST_DAY = date(2019, 1, 1)  # Dolt's option chains start in 2019
MAX_REPORTS = 24
YAHOO_LIMIT = 40
PAUSE_S = 1.0
DOLT_TIMING = {"After market close": "amc", "Before market open": "bmo"}


# ------------------------------------------------------------------------------------------------
# Pure rules


def yahoo_timing(ts: datetime) -> str | None:
    """A Yahoo earnings timestamp's time of day: after the close, before the open, or unknown."""
    t = ts.astimezone(ET)
    minutes = t.hour * 60 + t.minute
    if minutes >= 16 * 60:
        return "amc"
    if minutes < 9 * 60 + 30:
        return "bmo"
    return None


def merge_dates(dolt: list[tuple[date, str | None]], yahoo: list[tuple[date, str | None]]) -> list[dict]:
    """Dolt's reports, plus each Yahoo report with no Dolt report within `SAME_REPORT_DAYS` days,
    oldest first, each tagged with its source."""
    out = [{"date": d, "timing": t, "source": "dolt"} for d, t in dolt]
    for d, t in yahoo:
        if all(abs((d - o).days) > SAME_REPORT_DAYS for o, _ in dolt):
            out.append({"date": d, "timing": t, "source": "yahoo"})
    out.sort(key=lambda r: r["date"])
    return out


def window_symbols(calendars: dict[str, list[dict]], today: date, days_behind: int = DAYS_BEHIND) -> set[str]:
    """The names of the calendar files of the last `days_behind` days whose report is ahead, or at
    most `days_behind` days past. `calendars` maps a file's session to its rows."""
    first = today - timedelta(days=days_behind)
    names = set()
    for session, rows in calendars.items():
        if date.fromisoformat(session) < first:
            continue
        for row in rows:
            if row.get("symbol") and row.get("date") and date.fromisoformat(row["date"]) >= first:
                names.add(row["symbol"])
    return names


def stale_files(have: set[str], keep: set[str]) -> list[str]:
    """The names whose file goes: every name held that the window does not keep."""
    return sorted(have - keep)


def pct(value: float, base: float) -> float:
    return round((value / base - 1.0) * 100.0, 3)


def report_row(report: dict, pre: dict | None, bar: dict | None, straddle: dict | None) -> dict:
    """One report as the file keeps it: percentages from the close before the report, and the
    full ATM straddle as a percentage of that close (the chart's expected move)."""
    row = {"date": report["date"].isoformat(), "timing": report["timing"], "source": report["source"]}
    if report["timing"] is None:
        return {**row, "skipped": "timing unknown"}
    if pre is None or bar is None:
        return {**row, "skipped": "no prices"}
    base = float(pre["close"])
    row.update(
        pre_date=str(pre["date"]),
        pre_close=base,
        reaction_date=str(bar["date"]),
        open_pct=pct(float(bar["open"]), base),
        high_pct=pct(float(bar["high"]), base),
        low_pct=pct(float(bar["low"]), base),
        close_pct=pct(float(bar["close"]), base),
        straddle_pct=None,
        expiration=None,
    )
    if straddle is not None:
        row["straddle_pct"] = round(float(straddle["straddle_mid"]) / base * 100.0, 3)
        row["expiration"] = straddle["expiration"]
    return row


# ------------------------------------------------------------------------------------------------
# Reads


def out_dir() -> Path:
    from cherrypick.technicals import paths

    return paths.data_dir() / "earnings-calendar" / "history"


def read_calendars(today: date) -> dict[str, list[dict]]:
    from cherrypick.technicals import paths

    root = paths.data_dir() / "earnings-calendar"
    first = today - timedelta(days=DAYS_BEHIND)
    out = {}
    for p in sorted(root.glob("????-??-??.json")):
        if date.fromisoformat(p.stem) < first:
            continue
        try:
            out[p.stem] = json.loads(p.read_text(encoding="utf-8")).get("rows") or []
        except (OSError, ValueError):
            continue
    return out


def dolt_dates(symbol: str, today: date, config: dict) -> list[tuple[date, str | None]]:
    from cherrypick.earnings import scanner

    conn = scanner._dolt_connect(config, config.get("dolthub_earnings_database", "earnings"))
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT date, `when` FROM earnings_calendar WHERE act_symbol = %s AND date >= %s AND date < %s",
            (symbol, FIRST_DAY, today),
        )
        return [(d, DOLT_TIMING.get(w)) for d, w in cur.fetchall()]
    finally:
        conn.close()


def yahoo_dates(symbol: str, today: date) -> list[tuple[date, str | None]]:
    import yfinance as yf

    frame = yf.Ticker(symbol.replace(".", "-")).get_earnings_dates(limit=YAHOO_LIMIT)
    out = []
    for ts in [] if frame is None else frame.index:
        d = ts.astimezone(ET).date()
        if FIRST_DAY <= d < today:
            out.append((d, yahoo_timing(ts.to_pydatetime())))
    return out


def reaction_bar(symbol: str, day, config: dict) -> dict | None:
    from cherrypick.earnings import scanner

    conn = scanner._dolt_connect(config, config.get("dolthub_stocks_database", "stocks"))
    try:
        cur = conn.cursor(dictionary=True)
        sql = "SELECT date, open, high, low, close FROM ohlcv WHERE date = %s AND act_symbol = %s"
        cur.execute(sql, (day, symbol))
        row = cur.fetchone()
    finally:
        conn.close()
    if not row or None in (row["open"], row["high"], row["low"], row["close"]):
        return None
    return row


def build(symbol: str, reports: list[dict], config: dict) -> list[dict]:
    from cherrypick.earnings import scanner

    timing_arg = {"amc": scanner.TIMING_AMC, "bmo": scanner.TIMING_BMO}
    rows = []
    for rep in reports[-MAX_REPORTS:]:
        pre = bar = straddle = None
        if rep["timing"] is not None:
            closes = scanner.pre_and_reaction_closes(symbol, rep["date"], timing_arg[rep["timing"]], config)
            if closes is not None:
                pre, reaction = closes
                bar = reaction_bar(symbol, reaction["date"], config)
                straddle = scanner.fetch_atm_straddle_price(
                    symbol, pre["date"], reaction["date"], float(pre["close"]), config
                )
        rows.append(report_row(rep, pre, bar, straddle))
    return rows


# ------------------------------------------------------------------------------------------------


def main(argv=None) -> int:
    from cherrypick.core import progress
    from cherrypick.core.jsonio import write_json_atomic

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbols", help="comma-separated; skips the window and the prune")
    args = ap.parse_args(argv)
    today = datetime.now(ET).date()
    config: dict = {}
    if args.symbols:
        symbols = sorted(args.symbols.split(","))
    else:
        symbols = sorted(window_symbols(read_calendars(today), today))
    folder = out_dir()
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    written, kept, failed = [], [], []
    yahoo_ok = True
    rep = progress.Reporter("fetch_earnings_history")
    rep.phase("names", total=len(symbols), unit="names")
    for k, sym in enumerate(symbols):
        rep.advance("names", current=sym)
        try:
            dolt = dolt_dates(sym, today, config)
        except Exception as exc:  # noqa: BLE001 -- one name failing is a gap, not the run
            failed.append(f"{sym}: dolt: {type(exc).__name__}: {str(exc)[:100]}")
            continue
        yahoo, yahoo_note = [], None
        if yahoo_ok:
            if k:
                time.sleep(PAUSE_S)
            try:
                yahoo = yahoo_dates(sym, today)
            except Exception as exc:  # noqa: BLE001 -- Yahoo failing leaves Dolt's dates
                yahoo_note = f"{type(exc).__name__}: {str(exc)[:100]}"
                if any(code in str(exc) for code in ("403", "429", "Too Many Requests", "Rate limited")):
                    yahoo_ok = False
        else:
            yahoo_note = "Yahoo stopped earlier in this run"
        path = folder / f"{sym}.json"
        if yahoo_note is not None and path.exists():
            kept.append(sym)
            failed.append(f"{sym}: yahoo: {yahoo_note} (kept the file it had)")
            continue
        try:
            reports = build(sym, merge_dates(dolt, yahoo), config)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{sym}: {type(exc).__name__}: {str(exc)[:100]}")
            continue
        doc = {
            "symbol": sym,
            "built_at": datetime.now(UTC).isoformat(),
            "yahoo": "read" if yahoo_note is None else f"failed: {yahoo_note}",
            "reports": reports,
        }
        write_json_atomic(path, doc, indent=None, default=None, separators=(",", ":"))
        written.append(sym)
    rep.finish("done")
    removed = []
    if not args.symbols and symbols:
        for name in stale_files({p.stem for p in folder.glob("*.json")}, set(symbols)):
            (folder / f"{name}.json").unlink(missing_ok=True)
            removed.append(name)
    print(
        json.dumps(
            {
                "ok": not failed,
                "names": len(symbols),
                "written": len(written),
                "kept": kept,
                "removed": removed,
                "failed": failed,
                "seconds": round(time.monotonic() - started),
            },
            indent=1,
        )
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

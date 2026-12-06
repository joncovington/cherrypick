"""The VIX minute series for the vendor store: what MEIC's replay reads its VIX from, tick by tick.

MEIC moves its short-delta band the moment VIX crosses 18, 25 or 35, and a design-window session's VIX
range straddled one of those about one time in five, so a VIX fixed for the day cannot reproduce it
(quote-history-replay-plan (archived), Phase 2, amended 2026-10-18). The account's index tier is refused
(`index_history_price` needs a paid index subscription), but every VIX option reports the VIX index as
its underlying price, so one narrow request a session (the nearest expiry after it, one strike either
side, one-minute bars) gives the day's series.

Written into the store's `market_regime_history`, the recorder's own table, in the recorder's own form
(`reading = 'vix'`, `symbol = 'VIX'`, `usable = 1`, `basis_ts` the minute), so `core.regime.markets_at`
reads a vendor session exactly as it reads a recorded one. A session is filled whole or not at all; a
session already holding VIX rows is skipped (resumable), and `refetch` replaces them. A refusal
that is the account's, not the session's, stops the pass with every session left reported refused:
`vendor.FATAL` always, and `not_on_tier` while the pass has written nothing (a tier whose quotes
carry no underlying price, Value, refuses every session alike; once a session has been written the
tier serves VIX, and a later `not_on_tier` is that session's gap).

A session the vendor leaves without a series is copied from the gex recorder's own history
(`core.regime.default_history_db()`, read-only): that day's `vix` rows as they stand, unusable ones
included, and only when its usable minutes cover RECORDED_MIN_COVERAGE of the session's regular hours,
so a thin day keeps the readers' fallback. The recorder never replaces a series the store holds, and
without one (another installer) the copy is a no-op. `recorded_only` copies without asking the vendor.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from cherrypick.core import calendar as core_calendar
from cherrypick.core import db as core_db
from cherrypick.core import progress as core_progress
from cherrypick.core import regime as core_regime
from cherrypick.core.clock import ET

from . import store
from .vendor import FATAL, VendorRefusal

READING = "vix"
SYMBOL = "VIX"
#: Expiries tried per session, nearest first, before the session is refused.
EXPIRIES_TRIED = 3
#: The progress file of a `fetch-vix` run of its own (inside `fetch` the caller's file carries it).
JOB = "backtest-fetch-vix"
#: A recorded session is copied only when its usable VIX minutes cover this share of the session's
#: regular hours: a thinner one stays without VIX, so the readers keep their fallback for it.
RECORDED_MIN_COVERAGE = 0.8


def _sessions(conn, symbol: str, start: str, end: str) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT trade_date FROM vendor_sessions WHERE symbol = ? AND status = ? "
            "AND trade_date BETWEEN ? AND ? "
            "ORDER BY trade_date",
            (symbol.upper(), store.COMPLETE, start, end),
        )
    ]


def _stops_the_pass(reason: str, written: dict) -> bool:
    """`vendor.FATAL` stops the pass; so does a tier refusal before any session has been written."""
    return reason in FATAL or (reason == "not_on_tier" and not written)


def _has_vix(conn, day: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM market_regime_history WHERE trade_date = ? AND reading = ? LIMIT 1", (day, READING)
        ).fetchone()
        is not None
    )


def _recorder():
    """The gex recorder's history, read-only, or None where there is none (another installer, or a
    file without the table): the copy is then a no-op."""
    path = core_regime.default_history_db()
    if not path.exists():
        return None
    conn = core_db.connect_ro(path, row_factory=None)
    try:
        conn.execute("SELECT 1 FROM market_regime_history LIMIT 0")
    except sqlite3.Error:
        conn.close()
        return None
    return conn


def _recorded(rec, day: str) -> list[tuple] | None:
    """`day`'s VIX rows in the recorder, every column as it stands, or None when its usable minutes
    cover less than RECORDED_MIN_COVERAGE of the session's regular hours."""
    rows = rec.execute(
        "SELECT trade_date, ts, reading, symbol, value, basis_ts, usable, reason FROM market_regime_history "
        "WHERE trade_date = ? AND reading = ? ORDER BY ts",
        (day, READING),
    ).fetchall()
    d = date.fromisoformat(day)
    opens = datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET).timestamp()
    hh, mm = (int(x) for x in core_calendar.session_close_hhmm(d).split(":"))
    closes = datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET).timestamp()
    minutes = {int((r[1] - opens) // 60) for r in rows if r[6] and opens <= r[1] < closes}
    return rows if len(minutes) >= RECORDED_MIN_COVERAGE * (closes - opens) / 60 else None


def _copy_recorded(conn, rec, days, *, progress=None, sym: str = "", log=print) -> tuple[dict, list]:
    """Copy the recorder's VIX into each of `days` that still holds none (never over a series the
    store holds). Returns ({day: rows copied}, [days left]). With `progress`, each day is counted."""
    recorded, left = {}, []
    for day in days:
        try:
            rows = _recorded(rec, day) if rec is not None and not _has_vix(conn, day) else None
            if rows:
                conn.executemany(
                    "INSERT INTO market_regime_history "
                    "(trade_date, ts, reading, symbol, value, basis_ts, usable, reason) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    rows,
                )
                conn.commit()
                recorded[day] = len(rows)
                log(f"{day} vix {len(rows)} rows from the recorder")
            else:
                left.append(day)
        finally:
            if progress is not None:
                progress.advance("vix", current=day, key=sym)
    return recorded, left


def write_series(conn, day: str, minutes: list[tuple[float, float]]) -> int:
    """Replace `day`'s VIX rows with `minutes` ((epoch, value)), in one transaction."""
    conn.execute("DELETE FROM market_regime_history WHERE trade_date = ? AND reading = ?", (day, READING))
    conn.executemany(
        "INSERT INTO market_regime_history "
        "(trade_date, ts, reading, symbol, value, basis_ts, usable, reason) "
        "VALUES (?, ?, ?, ?, ?, ?, 1, NULL)",
        [(day, ts, READING, SYMBOL, value, ts) for ts, value in minutes],
    )
    conn.commit()
    return len(minutes)


def fetch_vix(
    settings: dict,
    client,
    symbol: str,
    start: str,
    end: str,
    *,
    cadence: float | None = None,
    refetch: bool = False,
    recorded_only: bool = False,
    log=print,
    progress=None,
) -> dict:
    """Fill the VIX minute series for every complete session of `symbol`'s store in [start, end]:
    the vendor first, then the recorder's own rows (`_copy_recorded`) for each session the vendor left
    without one. `recorded_only` asks no vendor (`client` may be None): sessions the recorder cannot
    fill are listed `not_recorded`, not refused. `progress`, a caller's `core.progress.Reporter`, gets a
    `vix` phase counting the sessions asked for, each once it is done; the caller finishes it. Without
    one the fetch writes and finishes a progress file of its own."""
    if progress is None:
        with core_progress.Reporter(JOB) as rep:
            report = fetch_vix(
                settings, client, symbol, start, end, cadence=cadence, refetch=refetch,
                recorded_only=recorded_only, log=log, progress=rep,
            )  # fmt: skip
            rep.finish("failed" if shortfall(report) else "done")
        return report
    conn = store.connect(settings, symbol, cadence)
    rec = _recorder()
    try:
        sym = symbol.upper()
        asked = _sessions(conn, symbol, start, end)
        days = [d for d in asked if refetch or not _has_vix(conn, d)]
        # Every complete session of the span is counted; those already holding a series are skipped.
        progress.split("vix", [sym] * len(asked), unit="sessions", done=[sym] * (len(asked) - len(days)))
        if recorded_only:
            recorded, left = _copy_recorded(conn, rec, days, progress=progress, sym=sym, log=log)
            return {"sessions": len(days), "written": {}, "recorded": recorded, "empty": [], "refused": {},
                    "not_recorded": left}  # fmt: skip
        report = _from_vendor(conn, client, days, sym=sym, log=log, progress=progress)
        # The sessions the vendor left without a series, from the recorder: those its pass counted
        # already, the rest (after a stop) counted here.
        missing = [d for d in days if d in report["refused"] or d in report["empty"]]
        counted = set(report.pop("counted"))
        recorded, _left = _copy_recorded(conn, rec, [d for d in missing if d in counted], sym=sym, log=log)
        late, _ = _copy_recorded(
            conn, rec, [d for d in missing if d not in counted], progress=progress, sym=sym, log=log
        )
        recorded.update(late)
        for day in recorded:
            report["refused"].pop(day, None)
        report["empty"] = [d for d in report["empty"] if d not in recorded]
        report["recorded"] = recorded
        return report
    finally:
        if rec is not None:
            rec.close()
        conn.close()


def _from_vendor(conn, client, days: list[str], *, sym: str, log, progress) -> dict:
    """The vendor's pass over `days`: VIX options' underlying price, the nearest expiries first.
    `counted` lists the sessions it counted in `progress` (a stop leaves the rest uncounted)."""
    written, empty, refused, counted = {}, [], {}, []
    stop = None  # a refusal that is the account's, not the session's: the pass stops
    try:
        expirations = sorted(client.expirations(SYMBOL)) if days else []
    except Exception as exc:  # noqa: BLE001 -- the listing refused: every session waits, nothing raises
        reason = f"vix_expirations: {type(exc).__name__}: {exc}"[:200]
        progress.note(f"stopped: {reason}")
        return {
            "sessions": len(days),
            "written": written,
            "empty": empty,
            "refused": dict.fromkeys(days, reason),
            "aborted": reason,
            "counted": counted,
        }
    for day in days:
        try:
            # The nearest expiry is sometimes a thin weekly the vendor holds nothing for (2022-12-01,
            # 2022-12-28, 2022-12-30, 2026-05-20); every expiry reports the same spot index, so the
            # next one is as good. Up to EXPIRIES_TRIED, nearest first.
            later = [e for e in expirations if e > day][:EXPIRIES_TRIED]
            if not later:
                refused[day] = "no_vix_expiry_after_session"
                continue
            minutes, last_error = [], None
            for expiry in later:
                try:
                    minutes = client.vix_minutes(day, expiry)
                except Exception as exc:  # noqa: BLE001 -- one session's refusal, never the run's
                    last_error = f"{type(exc).__name__}: {exc}"[:200]
                    if isinstance(exc, VendorRefusal) and _stops_the_pass(exc.reason, written):
                        stop = f"vix_minutes: {last_error}"[:200]
                        break
                    continue
                if minutes:
                    break
            if stop:
                break
            if not minutes and last_error is not None:
                refused[day] = last_error
                continue
            if not minutes:
                empty.append(day)  # never an empty series: the replay falls back to the declared open
                continue
            written[day] = write_series(conn, day, minutes)
            log(f"{day} vix {written[day]} minutes")
        finally:
            progress.advance("vix", current=day, key=sym)
            counted.append(day)
    report = {
        "sessions": len(days),
        "written": written,
        "empty": empty,
        "refused": refused,
        "counted": counted,
    }
    if stop:
        progress.note(f"stopped: {stop}")
        refused.update(dict.fromkeys(days[days.index(day) :], stop))
        report["aborted"] = stop
    return report


def shortfall(report: dict) -> str | None:
    """Why a VIX fetch left sessions without a series, or None when every session asked for holds one
    (the vendor's or the recorder's). A vendor stop the recorder made good is not a shortfall; the
    report keeps `aborted` for the record. `not_recorded` (a `recorded_only` run) is not one either:
    no vendor was asked. Such a session replays on the Cboe daily open, so a fetch that leaves one is
    not a success."""
    parts = []
    refused = report.get("refused") or {}
    if refused:
        stopped = f", the vendor stopped (aborted: {report['aborted']})" if report.get("aborted") else ""
        parts.append(f"{len(refused)} session(s) refused{stopped}")
    if report.get("empty"):
        parts.append(f"{len(report['empty'])} session(s) came back empty")
    if not parts:
        return None
    return (
        "; ".join(parts)
        + ": those sessions have no intraday VIX and MEIC's replay falls back to the Cboe daily open"
    )

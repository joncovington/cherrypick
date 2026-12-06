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
"""

from __future__ import annotations

from cherrypick.core import progress as core_progress

from . import store
from .vendor import FATAL, VendorRefusal

READING = "vix"
SYMBOL = "VIX"
#: Expiries tried per session, nearest first, before the session is refused.
EXPIRIES_TRIED = 3
#: The progress file of a `fetch-vix` run of its own (inside `fetch` the caller's file carries it).
JOB = "backtest-fetch-vix"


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
    log=print,
    progress=None,
) -> dict:
    """Fill the VIX minute series for every complete session of `symbol`'s store in [start, end].
    `progress`, a caller's `core.progress.Reporter`, gets a `vix` phase counting the sessions asked
    for, refused and empty ones included, each once it is done; the caller finishes it. Without one
    the fetch writes and finishes a progress file of its own."""
    if progress is None:
        with core_progress.Reporter(JOB) as rep:
            report = fetch_vix(
                settings, client, symbol, start, end, cadence=cadence, refetch=refetch, log=log, progress=rep
            )
            rep.finish("failed" if shortfall(report) else "done")
        return report
    conn = store.connect(settings, symbol, cadence)
    try:
        sym = symbol.upper()
        asked = _sessions(conn, symbol, start, end)
        days = [d for d in asked if refetch or not _has_vix(conn, d)]
        # Every complete session of the span is counted; those already holding a series are skipped.
        progress.split("vix", [sym] * len(asked), unit="sessions", done=[sym] * (len(asked) - len(days)))
        written, empty, refused = {}, [], {}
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
        report = {"sessions": len(days), "written": written, "empty": empty, "refused": refused}
        if stop:
            progress.note(f"stopped: {stop}")
            refused.update(dict.fromkeys(days[days.index(day) :], stop))
            report["aborted"] = stop
        return report
    finally:
        conn.close()


def shortfall(report: dict) -> str | None:
    """Why a VIX fetch left sessions without a series, or None when every session asked for got one.
    Such a session replays on the Cboe daily open, so a fetch that leaves one is not a success."""
    parts = []
    if report.get("aborted"):
        parts.append(f"aborted ({report['aborted']})")
    refused = report.get("refused") or {}
    if refused and not report.get("aborted"):
        parts.append(f"{len(refused)} session(s) refused")
    if report.get("empty"):
        parts.append(f"{len(report['empty'])} session(s) came back empty")
    if not parts:
        return None
    return (
        "; ".join(parts)
        + ": those sessions have no intraday VIX and MEIC's replay falls back to the Cboe daily open"
    )

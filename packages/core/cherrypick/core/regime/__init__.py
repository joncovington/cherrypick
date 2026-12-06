"""The one way to join a timestamp against the suite's recorded market regime.

The gex package's recorder writes two joinable series into its own history database
(``~/.cherrypick/data/gex/gex_history.db``): ``market_regime_history`` (the vol complex, breadth
and cross-asset quotes, one row per reading per ~minute during RTH — raw measures only) and
``gex_regime_history`` (net GEX, zero gamma, walls, per symbol per ~5 minutes). This module is the
read side every consumer joins through — review tagging entries and exits, the advisor's fact pack,
the console — because three consumers doing the nearest-row join by hand is how three subtly
different staleness rules get born.

Two rules, stated once here and relied on everywhere:

- **At-or-before only, never nearest.** ``regime_at(ts)`` answers "what was the regime WHEN that
  happened", and a sample from after the moment is look-ahead. A backtest-shaped consumer that
  joined forward would quietly grade decisions against information they could not have had.
- **Beyond the staleness bound is unmeasured, never the last value.** A join that returns a
  two-hour-old VIX as "the regime" makes a recorder outage look like a calm market — the exact
  failure the recorder's own refusal rows exist to prevent. The default bound (15 minutes) is
  generous against a 1-minute series precisely so that tripping it means something is actually
  wrong, not that a sample landed late.

Derived values (the VIX/VIX3M ratio, RSP/SPY, HYG/LQD, sector dispersion) are computed HERE, at
read time, from the raw readings — recording them would freeze a derivation this module can re-cut
forever (the suite's store-the-measure rule).

This module reads a database another package's recorder writes, which is the suite's ordinary
read-model relationship (the console reads the same file) — not an import reach-back; core stays
import-self-contained.
"""

from __future__ import annotations

import sqlite3
import statistics
from datetime import datetime
from pathlib import Path

from cherrypick.core import clock as _clock
from cherrypick.core import db as _db
from cherrypick.core import home as _home
from cherrypick.core.regime import measures as measures

DEFAULT_MAX_STALENESS_SECONDS = measures.DEFAULT_MAX_STALENESS_SECONDS

# Readings recorded once per UNDERLYING rather than once per suite (the recorder's Tier 2 chain
# math). Kept as a literal here rather than imported: core cannot import a consumer package, and
# an unknown reading simply lands in `readings` as before, so the two drifting is a display
# nuisance rather than a correctness fault.
_CHAIN_READINGS = frozenset(
    {"atm_iv", "expected_move", "risk_reversal_25d", "put_call_oi_ratio", "gamma_concentration"}
)

_SECTORS = ("xlb", "xlc", "xle", "xlf", "xli", "xlk", "xlp", "xlre", "xlu", "xlv", "xly")

# (derived name, numerator reading, denominator reading) — computed only when both parts were
# usable at the same sample tick, so a ratio can never mix two moments.
_RATIOS = (
    ("vix_vix3m_ratio", "vix", "vix3m"),
    # Front-of-curve: above ~1 means the next nine days are priced richer than the next thirty —
    # an event (FOMC/CPI) inside the window. A sharper read of that than VIX/VIX3M gives.
    ("vix9d_vix_ratio", "vix9d", "vix"),
    ("vvix_vix_ratio", "vvix", "vix"),
    ("rsp_spy_ratio", "rsp", "spy"),
    ("hyg_lqd_ratio", "hyg", "lqd"),
    ("gld_spy_ratio", "gld", "spy"),
)


def default_history_db() -> Path:
    """Where the gex recorder keeps its history (the default; a relocated config overrides by
    passing ``history_db`` explicitly)."""
    return _home.data_dir("gex") / "gex_history.db"


_GAP_SESSIONS = 20
_unmeasured = measures._unmeasured  # one marker shape for the join and the measures


def _market_block(conn, ts: float, max_staleness: float) -> dict:
    row = conn.execute("SELECT MAX(ts) FROM market_regime_history WHERE ts <= ?", (ts,)).fetchone()
    if not row or row[0] is None:
        return _unmeasured("no_sample_at_or_before")
    sample_ts = float(row[0])
    if (ts - sample_ts) > max_staleness:
        return _unmeasured("stale_sample")
    readings: dict[str, dict] = {}
    # Tier 2 chain readings are per SYMBOL, so `atm_iv` exists once per underlying and cannot live
    # in `readings`, which is keyed by reading alone. They are grouped under `chain[symbol]`
    # instead — a consumer asking "what was SPX's ATM IV then" reads chain["SPX"]["atm_iv"].
    chain: dict[str, dict[str, float]] = {}
    trade_date: str | None = None
    for r in conn.execute(
        "SELECT trade_date, reading, symbol, value, basis_ts, usable, reason "
        "FROM market_regime_history WHERE ts = ?",
        (sample_ts,),
    ):
        trade_date = r["trade_date"]
        if r["reading"] in _CHAIN_READINGS:
            if r["value"] is not None and r["symbol"]:
                chain.setdefault(str(r["symbol"]), {})[r["reading"]] = float(r["value"])
            continue
        readings[r["reading"]] = {
            "value": None if r["value"] is None else float(r["value"]),
            "symbol": r["symbol"],
            "usable": bool(r["usable"]),
            "reason": r["reason"],
        }
    derived: dict[str, float | None] = {}
    for name, num, den in _RATIOS:
        a, b = readings.get(num), readings.get(den)
        ok = a and b and a["usable"] and b["usable"] and b["value"]
        derived[name] = (a["value"] / b["value"]) if ok else None
    derived["sector_dispersion"] = _sector_dispersion(conn, readings, trade_date)
    return {
        "status": "measured",
        "chain": chain,
        "sample_ts": sample_ts,
        "age_seconds": round(ts - sample_ts, 1),
        "readings": readings,
        "derived": derived,
    }


def _sector_dispersion(conn, readings: dict, trade_date: str | None) -> float | None:
    """Population stdev of the sectors' same-moment % change vs each sector's close from BEFORE the
    sample's own session — bounded by the sample's trade_date, because a retroactive join runs
    after that day's close has landed in ``daily_closes`` and "latest" would be look-ahead.
    Refuses (None) under 8 of 11 measurable sectors — a dispersion over three sectors reads as a
    market statistic and is not one."""
    if trade_date is None:
        return None
    changes: list[float] = []
    for s in _SECTORS:
        r = readings.get(s)
        if not r or not r["usable"] or not r["value"]:
            continue
        row = conn.execute(
            "SELECT close FROM daily_closes WHERE symbol = ? AND trade_date < ? AND close > 0 "
            "ORDER BY trade_date DESC LIMIT 1",
            (r["symbol"], trade_date),
        ).fetchone()
        if not row:
            continue
        changes.append((r["value"] - float(row[0])) / float(row[0]) * 100.0)
    if len(changes) < 8:
        return None
    return statistics.pstdev(changes)


def _gex_block(conn, ts: float, max_staleness: float, symbol: str | None) -> dict:
    if symbol is not None:
        symbols = [symbol.strip().upper()]
    else:
        symbols = [
            r[0] for r in conn.execute("SELECT DISTINCT symbol FROM gex_regime_history WHERE ts <= ?", (ts,))
        ]
    out: dict[str, dict] = {}
    for sym in symbols:
        # `expiration >= trade_date` refuses a reading computed from a chain that had already
        # expired. The producer admitted those until 2026-08-26 — it ordered candidate expirations
        # by ABSOLUTE distance from now, and `stream_greeks` is never pruned, so an expired chain's
        # stale gammas won the horizon and froze net_gex at one value for hours. 3,991 of 10,516
        # recorded readings (38%) are of that kind and they are still on disk.
        #
        # Filtered on READ rather than deleted: the rows carry the expiration they used, so the bad
        # ones are identifiable, and a regime series is evidence — the honest move is to stop
        # believing them, not to remove the record that they happened. A symbol whose only samples
        # are expired-chain ones now reads `no_sample_at_or_before`, which is true.
        #
        # RTH rows only, on the same terms (2026-09-30). The recorder wrote around the clock until
        # then, and off-hours the session's own chain has no greeks yet, so the provider fell
        # forward to whatever chain was still streaming -- another expiry, filed under today. 79% of
        # the rows on disk are of that kind. Without this, an entry at 09:35 joined a 09:25 pre-open
        # reading off a different chain, inside the staleness bound. Walked newest-first, so it
        # stops at the first RTH row rather than reading the table.
        row = None
        for candidate in conn.execute(
            "SELECT ts, spot, net_gex, net_gex_vol, zero_gamma, call_wall, put_wall, expiration "
            "FROM gex_regime_history WHERE symbol = ? AND ts <= ? "
            "AND (expiration IS NULL OR expiration >= trade_date) "
            "ORDER BY ts DESC",
            (sym, ts),
        ):
            if _clock.in_rth(datetime.fromtimestamp(float(candidate["ts"]), _clock.ET)):
                row = candidate
                break
        if row is None:
            out[sym] = _unmeasured("no_sample_at_or_before")
        elif (ts - float(row["ts"])) > max_staleness:
            out[sym] = _unmeasured("stale_sample")
        else:
            out[sym] = {
                "status": "measured",
                "sample_ts": float(row["ts"]),
                "age_seconds": round(ts - float(row["ts"]), 1),
                "spot": row["spot"],
                "net_gex": row["net_gex"],
                "net_gex_vol": row["net_gex_vol"],
                "zero_gamma": row["zero_gamma"],
                "call_wall": row["call_wall"],
                "put_wall": row["put_wall"],
                "expiration": row["expiration"],
            }
    return out


def gex_at(
    ts: float,
    symbol: str,
    *,
    history_db: Path | str | None = None,
    max_staleness_seconds: float = DEFAULT_MAX_STALENESS_SECONDS,
) -> dict:
    """One symbol's recorded GEX summary row as of ``ts``: ``regime_at(ts, symbol=...)["gex"][symbol]``
    under the same rules, without reading the market series. For a caller on a tick (flies'
    snapshot, every 15 s), where the market block's scan of ``market_regime_history`` buys nothing."""
    sym = symbol.strip().upper()
    path = Path(history_db) if history_db is not None else default_history_db()
    if not path.exists():
        return _unmeasured("no_history_db")
    conn = _db.connect_ro(path)
    try:
        try:
            return _gex_block(conn, float(ts), float(max_staleness_seconds), sym)[sym]
        except Exception:  # noqa: BLE001 — an older DB without the table is unmeasured, not an error
            return _unmeasured("no_gex_regime_table")
    finally:
        conn.close()


def markets_at(
    timestamps,
    *,
    history_db: Path | str | None = None,
    max_staleness_seconds: float = DEFAULT_MAX_STALENESS_SECONDS,
) -> list[dict]:
    """``regime_at(ts)["market"]`` for each of ``timestamps``, in order, over one connection and
    under the same rules -- for a reader joining a whole ledger's entries (core.analysis), where a
    connection and a GEX scan per trade buy nothing. A missing or table-less history database is
    unmeasured for every timestamp."""
    stamps = [float(t) for t in timestamps]
    path = Path(history_db) if history_db is not None else default_history_db()
    if not path.exists():
        return [_unmeasured("no_history_db") for _ in stamps]
    conn = _db.connect_ro(path)
    try:
        out = []
        for ts in stamps:
            try:
                out.append(_market_block(conn, ts, float(max_staleness_seconds)))
            except Exception:  # noqa: BLE001 — an older DB without the table is unmeasured, not an error
                out.append(_unmeasured("no_market_regime_table"))
        return out
    finally:
        conn.close()


def regime_at(
    ts: float,
    *,
    symbol: str | None = None,
    history_db: Path | str | None = None,
    max_staleness_seconds: float = DEFAULT_MAX_STALENESS_SECONDS,
) -> dict:
    """The recorded market regime as of unix timestamp ``ts`` (at-or-before; see module docstring).

    Returns ``{"ts", "market", "gex"}``: ``market`` is one sample tick's readings plus the derived
    ratios, or ``{"status": "unmeasured", "reason"}``; ``gex`` maps each symbol (all recorded, or
    just ``symbol``) to its latest summary row or an unmeasured marker. A missing or table-less
    history database is unmeasured throughout — never a raise, never a default."""
    path = Path(history_db) if history_db is not None else default_history_db()
    if not path.exists():
        missing = _unmeasured("no_history_db")
        return {"ts": ts, "market": missing, "gex": {} if symbol is None else {symbol.upper(): missing}}
    conn = _db.connect_ro(path)
    try:
        try:
            market = _market_block(conn, float(ts), float(max_staleness_seconds))
        except Exception:  # noqa: BLE001 — an older DB without the table is unmeasured, not an error
            market = _unmeasured("no_market_regime_table")
        try:
            gex = _gex_block(conn, float(ts), float(max_staleness_seconds), symbol)
        except Exception:  # noqa: BLE001
            gex = {} if symbol is None else {symbol.upper(): _unmeasured("no_gex_regime_table")}
        return {"ts": ts, "market": market, "gex": gex}
    finally:
        conn.close()


def measures_at(
    ts: float,
    symbol: str,
    *,
    history_db: Path | str | None = None,
    max_staleness_seconds: float = DEFAULT_MAX_STALENESS_SECONDS,
    ma_windows: tuple[int, ...] = (20, 50),
) -> dict:
    """The derived measures (``regime.measures``) for ``symbol`` as of ``ts``, read from the recorded
    history: the session's spot trail up to ``ts``, the closes and opens strictly BEFORE that
    session (a retroactive join runs after the day's close has landed, so "latest" would be
    look-ahead), and the calendar context of the date. ``spot`` is unmeasured under the same
    staleness bound as ``regime_at``; ``daily`` carries the distance of the trail's last spot from
    each ``ma_windows`` average, and the opening-gap summary over the last 20 sessions."""
    sym = symbol.strip().upper()
    day = measures.session_date(ts)
    out: dict = {"ts": ts, "symbol": sym, "calendar": measures.calendar_context(day)}
    path = Path(history_db) if history_db is not None else default_history_db()
    if not path.exists():
        out["spot"] = out["daily"] = _unmeasured("no_history_db")
        return out
    conn = _db.connect_ro(path)
    try:
        try:
            trail = [
                (float(r["ts"]), float(r["spot"]))
                for r in conn.execute(
                    "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? "
                    "AND ts <= ? AND spot IS NOT NULL ORDER BY ts",
                    (sym, day.isoformat(), float(ts)),
                )
            ]
        except sqlite3.OperationalError:  # an older DB without the table is unmeasured, not an error
            trail = None
        out["spot"] = (
            _unmeasured("no_spot_history_table")
            if trail is None
            else measures.spot_measures(trail, float(ts), max_staleness_seconds=float(max_staleness_seconds))
        )
        try:
            # one close beyond the 20-session gap window, so its first open has a prior close
            closes = [
                (r["trade_date"], float(r["close"]))
                for r in conn.execute(
                    "SELECT trade_date, close FROM daily_closes WHERE symbol = ? AND trade_date < ? "
                    "AND close > 0 ORDER BY trade_date DESC LIMIT ?",
                    (sym, day.isoformat(), max((*ma_windows, _GAP_SESSIONS + 1))),
                )
            ][::-1]
        except sqlite3.OperationalError:
            closes = None
        if closes is None:
            out["daily"] = _unmeasured("no_daily_closes_table")
            return out
        if not closes:
            out["daily"] = _unmeasured("no_close_before_session")
            return out
        # the distance is from the live spot; with no measured spot there is none (never the prior close)
        last = trail[-1][1] if out["spot"]["status"] == "measured" else None
        distance = {
            str(w): measures.distance_from_ma(closes, w, last) if last is not None else None
            for w in ma_windows
        }
        gap_from = closes[-min(_GAP_SESSIONS, len(closes))][0]
        try:
            opens = [
                (r["trade_date"], float(r["day_open"]))
                for r in conn.execute(
                    "SELECT trade_date, day_open FROM daily_sessions WHERE symbol = ? "
                    "AND trade_date >= ? AND trade_date < ? AND day_open > 0 ORDER BY trade_date",
                    (sym, gap_from, day.isoformat()),
                )
            ]
        except sqlite3.OperationalError:
            opens = []
        gap = measures.gap_stats(closes, opens)
        measured = gap["count"] > 0 or any(v is not None for v in distance.values())
        out["daily"] = {
            "status": "measured" if measured else "unmeasured",
            "distance_from_ma": distance,
            "gaps": gap,
        }
        if not measured:
            out["daily"]["reason"] = "insufficient_or_holed_closes"
        return out
    finally:
        conn.close()

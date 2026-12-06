"""Snapshot providers — turn a data source into a ``GexSnapshot`` the core aggregator consumes.

The only provider today reads a MEIC-style ``stream_cache.db`` **read-only** (``?mode=ro``): the streamer
writes live option-chain data there (chain metadata, greeks, DXLink Summary open-interest, DXLink Trade
per-option volume), and we only ever read it — never the broker, never the network. This is the exact
cache path MEIC's own dashboard uses, lifted here so the umbrella can surface GEX without importing the
MEIC module's internals. The provider owns the (MEIC-specific) stream-cache schema; the pure GEX math it
feeds lives in ``cherrypick.core.gex`` and is shared with MEIC.

Precondition: MEIC's streamer must be running (or have run this session) so the cache is populated —
open interest and live per-option volume exist *only* because the streamer subscribes Summary + Trade
for the ATM/GEX window.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

# Read-only opens go through cherrypick.core.db.connect_ro: it percent-escapes the path, so a
# directory containing '?', '#' or '%' cannot silently change the URI's meaning. The local
# copies interpolated the path raw, where a '#' truncated the URI and opened a DIFFERENT,
# empty database — which a provider reports as "nothing cached" rather than as an error.
from cherrypick.core import clock as _clock
from cherrypick.core import gex as _core_gex
from cherrypick.core.db import connect_ro as _connect_ro
from cherrypick.core.streamcache import read_spot as _core_read_spot
from cherrypick.core.streamcache import usable_quote as _usable_quote


@dataclass
class GexSnapshot:
    """An already-fetched option-chain snapshot, ready for ``compute_gex_profile``.

    ``strike_scale`` maps a scaled underlying (e.g. XSP options quoted at 1/10 of SPX) back into the
    requested symbol's price domain; the file provider never rescales, so it is always 1.0 here.
    """

    symbol: str
    spot: float | None
    expiration: str | None
    chain_entries: list[dict] = field(default_factory=list)
    greeks: dict[str, dict] = field(default_factory=dict)
    oi: dict[str, int] = field(default_factory=dict)
    volume: dict[str, int] = field(default_factory=dict)
    source: str = "stream_cache"
    strike_scale: float = 1.0
    # How old the inputs behind this snapshot are, in seconds (None when nothing was read). A GEX
    # surface built from a dead feed renders exactly like a live one, which is how a stalled
    # streamer stayed invisible here; carrying the age lets the viewer say so. Deliberately
    # ANNOTATED, not filtered: this is a read-only dashboard, and a stale chart labelled stale is
    # more useful to a human than a blank one. The trading path (flies' provider) does refuse.
    input_age_seconds: float | None = None
    # Strike rows dropped as leftovers of an earlier window (see LEFTOVER_ROW_SECONDS).
    leftover_rows_dropped: int = 0


# A strike whose greeks stopped updating this long before the chain's newest row is a LEFTOVER: the
# producer re-centred its window away from it and unsubscribed it, but nothing deletes the row, so
# its gamma stays frozen at whatever it was when spot was nearby. Summed in, it is gamma exposure
# from a different market. Measured 2026-09-30: on that day's 0DTE chain 30 leftovers moved net GEX
# by 0.07% (far-OTM 0DTE gamma is tiny), but on the 10-02 chain -- an extra window bwb had held for
# a week -- 284 leftovers up to 5.4 days old moved zero-gamma from 7,420 to 6,875. That is the chain
# this provider falls forward to when the session's own chain is not live. Live rows refresh every
# few seconds and a re-centred one is minutes to days behind, so the gap separates them cleanly.
LEFTOVER_ROW_SECONDS = _core_gex.LEFTOVER_ROW_SECONDS  # 600; shared with flies' snapshot


# SQLite's default host-parameter limit is 999; stay under it with room to spare.
_SPOT_CHUNK = 900


def nearest_strikes(strikes, spot: float, each_side: int) -> list[float]:
    """The `each_side` strikes below spot and the `each_side` at or above it."""
    distinct = sorted({float(k) for k in strikes if k is not None})
    below = [k for k in distinct if k < spot][-each_side:] if each_side else []
    return below + [k for k in distinct if k >= spot][:each_side]


def chain_quotes(
    db_path: Path | str,
    snap: GexSnapshot,
    *,
    each_side: int,
    max_age_seconds: float,
    held_symbols: frozenset[str] | set[str] = frozenset(),
) -> list[dict]:
    """The usable quotes (`core.streamcache.usable_quote`, the suite's one definition) and fresh
    deltas for the strikes nearest spot on `snap`'s chain, read-only. One row per (side, strike);
    a strike with no usable quote is absent, never a zero.

    `held_symbols` adds, on both rights, every strike of this chain one of those streamer symbols
    names -- the legs modules declare they hold, so a position that drifted outside the window is
    still recorded. A symbol on another chain matches nothing."""
    if not snap.chain_entries or snap.spot is None:
        return []
    keep = set(nearest_strikes((e["strike_price"] for e in snap.chain_entries), snap.spot, each_side))
    keep.update(
        float(e["strike_price"])
        for e in snap.chain_entries
        if e["streamer_symbol"] in held_symbols and e["strike_price"] is not None
    )
    legs = {
        e["streamer_symbol"]: (
            "call" if "C" in str(e["option_type"]).upper() else "put",
            float(e["strike_price"]),
        )
        for e in snap.chain_entries
        if e["strike_price"] is not None and float(e["strike_price"]) in keep
    }
    if not legs:
        return []
    conn = _connect_ro(db_path)
    try:
        now_ts = time.time()
        ph = ", ".join("?" * len(legs))
        # The feed's greek with how old it is and the option price and vol it was computed at
        # (2026-10-27). The feed's delta lags its quotes by about a minute, so a recorded delta means
        # little without its age; the price it was computed at, against the quote's own mid, shows how
        # far the market had moved since.
        greeks = {}
        for r in conn.execute(
            f"SELECT symbol, delta, updated_at, price, iv FROM stream_greeks WHERE symbol IN ({ph})",
            list(legs),
        ):
            if (
                r["delta"] is not None
                and r["updated_at"] is not None
                and now_ts - float(r["updated_at"]) <= max_age_seconds
            ):
                greeks[r["symbol"]] = {
                    "delta": float(r["delta"]),
                    "delta_age_seconds": round(now_ts - float(r["updated_at"]), 1),
                    "greek_price": None if r["price"] is None else float(r["price"]),
                    "greek_iv": None if r["iv"] is None else float(r["iv"]),
                }
        out = []
        for r in conn.execute(
            f"SELECT symbol, bid, ask, mid, updated_at FROM stream_quotes WHERE symbol IN ({ph})", list(legs)
        ):
            q = _usable_quote(r, now_ts, max_age_seconds)
            if q is None:
                continue
            side, strike = legs[r["symbol"]]
            g = greeks.get(r["symbol"]) or {}
            out.append(
                {
                    "side": side,
                    "strike": strike,
                    **q,
                    "delta": g.get("delta"),
                    "delta_age_seconds": g.get("delta_age_seconds"),
                    "greek_price": g.get("greek_price"),
                    "greek_iv": g.get("greek_iv"),
                }
            )
        return sorted(out, key=lambda x: (x["side"], x["strike"]))
    finally:
        conn.close()


def _normalise_iv(raw_iv: float) -> float:
    """Stream cache stores IV as a raw decimal (0.20); the chart wants percent. Values already > 1
    are assumed to be percent already (defensive, matches MEIC's dashboard)."""
    return raw_iv if raw_iv > 1 else raw_iv * 100


def read_spot(db_path: Path | str, symbol: str, *, max_age_seconds: float | None = None) -> float | None:
    """The underlying's latest spot (``stream_trades.last``) for one symbol, read-only. ``None``
    when the cache is missing, the symbol isn't cached, or the print is older than
    ``max_age_seconds``. Passing ``None`` keeps the last known price whatever its age."""
    return _core_read_spot(db_path, symbol, max_age_seconds=max_age_seconds)


def read_spots(
    db_path: Path | str, symbols: list[str], *, max_age_seconds: float | None = None
) -> dict[str, float]:
    """Latest spot for several symbols at once, read-only. Absent symbols are simply missing.

    A symbol whose print is older than ``max_age_seconds`` is treated as absent, which is the point
    rather than an optimisation. This feeds the spot TRAIL, and the trail is a record of what the
    market did: writing a frozen print as a fresh sample every tick makes a stalled feed and a
    quiet market look identical, which is the one thing the suite's recording rules exist to
    prevent. Skipping leaves a GAP, and a gap is legible as "we were not receiving prices".

    Chunked under SQLite's variable limit, the same way the other providers in the suite do it.
    """
    syms = [s.strip().upper() for s in symbols if s and s.strip()]
    db_path = Path(db_path)
    if not syms or not db_path.exists():
        return {}
    now = time.time()
    out: dict[str, float] = {}
    conn = _connect_ro(db_path)
    try:
        for i in range(0, len(syms), _SPOT_CHUNK):
            chunk = syms[i : i + _SPOT_CHUNK]
            placeholders = ",".join("?" for _ in chunk)
            for r in conn.execute(
                f"SELECT symbol, last, updated_at FROM stream_trades WHERE symbol IN ({placeholders})",
                chunk,
            ):
                if r["last"] is None:
                    continue
                if max_age_seconds is not None:
                    updated = r["updated_at"]
                    if updated is None or (now - float(updated)) > max_age_seconds:
                        continue
                out[str(r["symbol"]).upper()] = float(r["last"])
    finally:
        conn.close()
    return out


def prints_since(db_path: Path | str, symbol: str, received_after: float) -> list[dict]:
    """The underlying's options prints (`stream_time_and_sale`) the producer received after
    `received_after`, each joined to its chain row for expiration, strike and right, read-only.
    Raw, as the cache holds them. A print whose option the cache no longer lists a chain row for is
    skipped (nothing to say what it was). Empty when the cache, or the table, is absent."""
    db_path = Path(db_path)
    if not db_path.exists():
        return []
    conn = _connect_ro(db_path)
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'stream_time_and_sale'"
        ).fetchone():
            return []
        # CROSS JOIN fixes the order: walk the tape by `received_at` (idx_tas_received) and look each
        # print's option up, rather than every print of every option of the underlying, then filter.
        # The planner picked the second, which cost ~7 s a tick over the cache's three days of tape.
        rows = conn.execute(
            "SELECT t.*, c.expiration AS expiration, c.data_json AS data_json FROM stream_time_and_sale t "
            "CROSS JOIN stream_chain c ON c.streamer_symbol = t.symbol "
            "WHERE c.underlying_symbol = ? AND t.received_at > ? ORDER BY t.received_at",
            (symbol.strip().upper(), received_after),
        ).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        try:
            meta = json.loads(r["data_json"])
            strike = float(meta["strike_price"])
        except (TypeError, ValueError, KeyError):
            continue
        right = "call" if "C" in str(meta.get("option_type", "")).upper() else "put"
        row = {k: r[k] for k in r.keys() if k != "data_json"}
        row.update(strike=strike, side=right)
        out.append(row)
    return out


def chain_from_stream_cache(db_path: Path | str, symbol: str, today: str | None = None) -> GexSnapshot:
    """The chain ``snapshot_from_stream_cache`` would pick -- spot, expiration and chain entries, by
    the same rule -- without the greeks, open interest and volume behind a profile. What the quote
    recorder needs every tick: it prices nothing, and the full read loads all three for every
    contract on the chain only to discard them."""
    symbol = symbol.strip().upper()
    db_path = Path(db_path)
    if not db_path.exists():
        return GexSnapshot(symbol=symbol, spot=None, expiration=None, source="missing")
    conn = _connect_ro(db_path)
    try:
        spot, expiration, entries, _ = _nearest_live_chain(conn, symbol, today)
        return GexSnapshot(symbol=symbol, spot=spot, expiration=expiration, chain_entries=entries)
    finally:
        conn.close()


def _nearest_live_chain(conn, symbol: str, today: str | None) -> tuple:
    """(spot, expiration, chain entries, streamer symbols) of the nearest expiration at or after
    `today` with live greeks; see `snapshot_from_stream_cache` for why each clause is there."""
    tr = conn.execute("SELECT last FROM stream_trades WHERE symbol = ?", (symbol,)).fetchone()
    spot = float(tr["last"]) if tr and tr["last"] is not None else None

    # Candidate expirations for this underlying, nearest first. The underlying_symbol filter
    # matters: XSP and SPX share 0DTE dates, so an expiration-only match would blend two chains.
    #
    # **Never an expiration that has already passed**, and this is the load-bearing clause. It
    # used to order by ABS(JULIANDAY(expiration) - JULIANDAY('now')), which ranks yesterday's
    # chain as near as tomorrow's and nearer than the day after. Nothing prunes `stream_greeks`,
    # so an expired chain keeps stale non-zero gammas, satisfies the has-greeks test in the loop
    # below, and wins — producing a GEX reading frozen at one value for the whole session.
    #
    # It was not rare. Measured 2026-08-26 over `gex_regime_history`: 3,991 of 10,516 recorded
    # readings (38%) came from a chain that had already expired, nearly all of them a single
    # constant net_gex repeated for hours — 96 readings on 2026-08-19 all reading -16.99bn off
    # the expired 08-18 chain, and so on across 23 sessions. Those readings reach the advisor's
    # fact pack as `market.gex.today_counts` and the overview's gamma flip and walls, and they
    # are what made the advisor report a regime signal that "three sources in this pack describe
    # three different ways".
    #
    # A forward-only ordering, so "nearest" means nearest AHEAD. When nothing valid has greeks
    # the loop below falls back to the nearest future expiration and the caller reports "not
    # ready", which is the correct answer and the one a stale chain was silently replacing.
    today = today or _clock.today_iso()
    exps = [
        r["expiration"]
        for r in conn.execute(
            "SELECT expiration FROM stream_chain WHERE underlying_symbol = ? "
            "AND expiration >= ? "
            "GROUP BY expiration ORDER BY JULIANDAY(expiration) - JULIANDAY(?)",
            (symbol, today, today),
        )
    ]
    if not exps:
        return spot, None, [], []

    # Pick the nearest expiration that actually has LIVE greeks. Nearest-by-date alone can land on a
    # future expiration that has chain metadata but no greeks yet — the streamer only subscribes
    # Greeks/Summary/Trade for its active 0DTE ATM window, so an all-strikes metadata chain for a
    # later date reads as all-zero GEX. Fall back to plain nearest (a "not ready" zero profile) when
    # no cached expiration has greeks.
    expiration = exps[0]
    entries: list[dict] = []
    chain_syms: list[str] = []
    for cand in exps:
        cand_entries: list[dict] = []
        cand_syms: list[str] = []
        for row in conn.execute(
            "SELECT data_json FROM stream_chain WHERE expiration = ? AND underlying_symbol = ?",
            (cand, symbol),
        ):
            try:
                opt = json.loads(row["data_json"])
            except Exception:
                continue
            sym = opt.get("streamer_symbol")
            if not sym:
                continue
            cand_syms.append(sym)
            cand_entries.append(
                {
                    "strike_price": opt.get("strike_price"),
                    "streamer_symbol": sym,
                    "option_type": opt.get("option_type"),
                    "shares_per_contract": opt.get("shares_per_contract") or 100,
                }
            )
        if not cand_syms:
            continue
        if cand == exps[0]:  # remember the nearest as the fallback
            expiration, entries, chain_syms = cand, cand_entries, cand_syms
        ph = ", ".join("?" * len(cand_syms))
        has_greeks = conn.execute(
            f"SELECT COUNT(*) FROM stream_greeks WHERE symbol IN ({ph}) AND gamma IS NOT NULL AND gamma != 0",
            cand_syms,
        ).fetchone()[0]
        if has_greeks:
            expiration, entries, chain_syms = cand, cand_entries, cand_syms
            break
    return spot, expiration, entries, chain_syms


def snapshot_from_stream_cache(db_path: Path | str, symbol: str, today: str | None = None) -> GexSnapshot:
    """Build a ``GexSnapshot`` for ``symbol`` from a MEIC-style stream cache, read-only.

    Returns a snapshot with ``spot``/``expiration`` possibly ``None`` when the symbol (or its chain)
    isn't cached yet — the caller reports that as "not ready" rather than an error.

    ``today`` (ET, ISO) bounds which expirations may be used; it is a parameter so a test can pin it.
    """
    symbol = symbol.strip().upper()
    db_path = Path(db_path)
    if not db_path.exists():
        return GexSnapshot(symbol=symbol, spot=None, expiration=None, source="missing")

    conn = _connect_ro(db_path)
    try:
        spot, expiration, entries, chain_syms = _nearest_live_chain(conn, symbol, today)
        if expiration is None:
            return GexSnapshot(symbol=symbol, spot=spot, expiration=None)

        greeks: dict[str, dict] = {}
        oi: dict[str, int] = {}
        volume: dict[str, int] = {}
        oldest_age: float | None = None
        dropped = 0
        now_ts = time.time()

        def _note_age(updated) -> None:
            nonlocal oldest_age
            if updated is None:
                return
            age = now_ts - float(updated)
            if oldest_age is None or age > oldest_age:
                oldest_age = age

        if chain_syms:
            # Filter every follow-up read to this chain's own symbols — an unfiltered SELECT * would
            # scan every other tracked symbol's rows on each refresh, for no benefit.
            ph = ", ".join("?" * len(chain_syms))
            rows = conn.execute(f"SELECT * FROM stream_greeks WHERE symbol IN ({ph})", chain_syms).fetchall()
            stamps = [float(r["updated_at"]) for r in rows if r["updated_at"] is not None]
            cutoff = (max(stamps) - LEFTOVER_ROW_SECONDS) if stamps else None
            for r in rows:
                if cutoff is not None and r["updated_at"] is not None and float(r["updated_at"]) < cutoff:
                    dropped += 1
                    continue
                _note_age(r["updated_at"])
                greeks[r["symbol"]] = {
                    "gamma": float(r["gamma"] or 0),
                    "iv": _normalise_iv(float(r["iv"] or 0)),
                }
            # Live OI comes from DXLink Summary events (stream_oi), never the static chain metadata.
            # Only for strikes whose greeks survived: a leftover's OI carries no gamma to weight,
            # and its age would make a live chain read as stale.
            for r in conn.execute(
                f"SELECT symbol, open_interest, updated_at FROM stream_oi WHERE symbol IN ({ph})",
                chain_syms,
            ):
                if r["symbol"] not in greeks:
                    continue
                _note_age(r["updated_at"])
                oi[r["symbol"]] = int(r["open_interest"] or 0)
            # Live per-option volume comes from DXLink Trade events (stream_trades.volume).
            for r in conn.execute(
                f"SELECT symbol, volume FROM stream_trades WHERE symbol IN ({ph})", chain_syms
            ):
                volume[r["symbol"]] = int(r["volume"] or 0)

        return GexSnapshot(
            symbol=symbol,
            spot=spot,
            expiration=expiration,
            chain_entries=entries,
            greeks=greeks,
            oi=oi,
            volume=volume,
            input_age_seconds=round(oldest_age, 1) if oldest_age is not None else None,
            leftover_rows_dropped=dropped,
        )
    finally:
        conn.close()

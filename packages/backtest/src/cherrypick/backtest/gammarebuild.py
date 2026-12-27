"""Which stored same-day sessions hold gamma built on the vendor's clock, and what a rebuild would change.

The vendor's IV counts to 16:00 on every day and never less than an hour (`fetch.profile_ivs`). A
session fetched before that rule, on a tier with greeks, paired that IV with the time really left, so its
`gex_profile_history` gamma is wrong wherever the two differ: the last hour, and all of an early close.
A session fetched on a tier without greeks was solved here: right on a full day, but counted to 16:00
too, so its early closes are wrong as well. Both kinds sit in one store, so each session is judged on its
own rows (`judge`), never by its date or its store: the correction would corrupt a session that is
already right.

`rebuilt` is the rule a rebuild follows. A strike inside the stored quotes' range is solved from its own
mid as the fetch does now, and left blank where no vol prices it or it has no usable quote. A strike
outside that range has no stored quote, so its IV is rescaled by the root of the vendor's clock over the
time really left.

Read-only: every store is opened read-only and nothing here writes to one. The report holds counts and
dates, and stays under the backtest data directory with the stores it describes.
"""

from __future__ import annotations

import bisect
import math
import statistics
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from cherrypick.core import calendar as _cal
from cherrypick.core import chaindelta
from cherrypick.core import db as _db
from cherrypick.core import progress as core_progress

from . import fetch, greeks, store
from .regimes import regime_row

JOB = "backtest-rebuild-gamma"
RIGHT, WRONG, UNCLEAR = "right", "wrong", "unclear"
#: `judge` reads strikes with a solved |delta| in this range: near the money, where the IV is well fixed.
JUDGE_DELTA = (0.15, 0.85)
#: Instants whose two clocks differ by less than this factor in IV cannot tell the two kinds apart.
JUDGE_MAX_SHRINK = 0.9
#: How far the stored IV sits from the solved one (0) toward the vendor's clock (1), and the bounds that
#: call a session right or wrong. Between them it is unclear, and a rebuild leaves it alone.
RIGHT_BELOW, WRONG_ABOVE = 0.25, 0.75
#: Sessions one worker takes at a time.
CHUNK = 20


def clocks(day: str, ts: float) -> tuple[float, float]:
    """(seconds really left to the session's close, seconds the vendor's IV counted) at `ts`."""
    hh, mm = (int(x) for x in _cal.session_close_hhmm(date.fromisoformat(day)).split(":"))
    left = max(0.0, fetch._at(day, hh, mm) - ts)
    return left, max(fetch._at(day, *fetch.VENDOR_IV_CLOSE) - ts, fetch.VENDOR_IV_FLOOR_SECONDS)


def _solved(quotes: list[dict], left: float) -> dict[tuple[float, str], tuple[float | None, float | None]]:
    out = chaindelta.computed_greeks(quotes, years=left / chaindelta.YEAR_SECONDS)
    return {(q["strike"], q["right"]): g for q, g in zip(quotes, out, strict=True)}


def lean(profile: list[dict], quotes: list[dict], left: float, counted: float) -> float | None:
    """Where the stored IV sits at one instant: 0 on the time really left, 1 on the vendor's clock."""
    shrink = math.sqrt(left / counted)
    if not 0 < shrink <= JUDGE_MAX_SHRINK:
        return None
    solved, seen = _solved(quotes, left), []
    for r in profile:
        for side in ("call", "put"):
            delta, iv = solved.get((r["strike"], side.upper()), (None, None))
            stored = r[f"{side}_iv"]
            if stored and iv and delta and JUDGE_DELTA[0] < abs(delta) < JUDGE_DELTA[1]:
                seen.append(stored / 100.0 / iv)
    return math.log(statistics.median(seen)) / math.log(shrink) if seen else None


def judge(leans: Iterable[float | None]) -> str:
    """A session's kind from its instants' `lean`: `right`, `wrong`, or `unclear` with nothing to read."""
    seen = [x for x in leans if x is not None]
    if not seen:
        return UNCLEAR
    mid = statistics.median(seen)
    return RIGHT if mid < RIGHT_BELOW else WRONG if mid > WRONG_ABOVE else UNCLEAR


def rebuilt(profile: list[dict], quotes: list[dict], spot: float, left: float, counted: float) -> list[dict]:
    """The instant's profile rows with IV and gamma on the time really left; open interest kept."""
    solved = _solved(quotes, left)
    strikes = [q["strike"] for q in quotes]
    lo, hi = (min(strikes), max(strikes)) if strikes else (math.inf, -math.inf)
    years, stretch = greeks.year_fraction(left), math.sqrt(counted / left) if left else None
    out = []
    for r in profile:
        row = dict(r)
        for side in ("call", "put"):
            stored = r[f"{side}_iv"]
            if lo <= r["strike"] <= hi:
                iv = solved.get((r["strike"], side.upper()), (None, None))[1]
            else:
                iv = stored / 100.0 * stretch if stored and stretch else None
            row[f"{side}_iv"] = round(iv * 100.0, 2) if iv else None
            row[f"{side}_gamma"] = greeks.bs_gamma(spot, r["strike"], iv, years)
        out.append(row)
    return out


def _moved(old: float | None, new: float | None) -> bool:
    if old is None or new is None:
        return old is not new
    return not math.isclose(old, new, rel_tol=1e-3, abs_tol=1e-12)


def read_session(conn, symbol: str, day: str) -> dict:
    """One session's verdict and, where it is wrong, what a rebuild would change in it."""
    # Bounded by time as well as by day: the profile's index is on (symbol, ts), so a day alone reads
    # every row the symbol has.
    start = fetch._at(day, *fetch.OPEN)
    end = fetch._at(day, *fetch.VENDOR_IV_CLOSE)
    profiles: dict[float, list[dict]] = {}
    for r in conn.execute(
        "SELECT ts, strike, call_oi, put_oi, call_gamma, put_gamma, call_iv, put_iv "
        "FROM gex_profile_history WHERE symbol = ? AND ts BETWEEN ? AND ? AND trade_date = ? ORDER BY ts",
        (symbol, start, end, day),
    ):
        profiles.setdefault(float(r["ts"]), []).append(dict(r))
    affected = [(ts, *clocks(day, ts)) for ts in profiles]
    affected = [(ts, left, counted) for ts, left, counted in affected if left != counted]
    out = {
        "day": day,
        "half_day": _cal.session_close_hhmm(date.fromisoformat(day)) != "16:00",
        "kind": UNCLEAR,
        "instants": len(affected),
    }
    if not affected:
        return out
    sample_ids = {
        float(r["ts"]): r["id"]
        for r in conn.execute(
            "SELECT id, ts FROM gex_quote_samples WHERE symbol = ? AND trade_date = ? AND ts >= ?",
            (symbol, day, affected[0][0]),
        )
    }
    rights = {v: k for k, v in store.SIDES.items()}
    quotes = {
        ts: [
            {"strike": r["strike"], "right": rights[r["side"]], "bid": r["bid"], "ask": r["ask"]}
            for r in conn.execute(
                "SELECT side, strike, bid, ask FROM gex_quotes WHERE sample_id = ?", (sample_ids[ts],)
            )
        ]
        for ts, _left, _counted in affected
        if ts in sample_ids
    }
    out["kind"] = judge(lean(profiles[ts], quotes.get(ts, []), left, n) for ts, left, n in affected)
    if out["kind"] != WRONG:
        return out
    trail = [
        (float(r["ts"]), float(r["spot"]))
        for r in conn.execute(
            "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? ORDER BY ts",
            (symbol, day),
        )
    ]
    times = [t for t, _ in trail]
    moved = {"rows": 0, "read": 0, "call_wall": 0, "put_wall": 0, "net_sign": 0}
    for ts, left, counted in affected:
        i = bisect.bisect_right(times, ts) - 1
        if i < 0:
            continue
        spot, old = trail[i][1], profiles[ts]
        new = rebuilt(old, quotes.get(ts, []), spot, left, counted)
        moved["rows"] += sum(
            any(_moved(a[f"{s}_gamma"], b[f"{s}_gamma"]) for s in ("call", "put"))
            for a, b in zip(old, new, strict=True)
        )
        was, now = regime_row(old, spot), regime_row(new, spot)
        if was is None or now is None:
            continue
        moved["read"] += 1
        moved["call_wall"] += was["call_wall"] != now["call_wall"]
        moved["put_wall"] += was["put_wall"] != now["put_wall"]
        moved["net_sign"] += (was["net_gex"] > 0) != (now["net_gex"] > 0)
    return {**out, **moved}


def stored_sessions(path: Path) -> list[tuple[str, str]]:
    """Every (symbol, day) held complete in one store, or none when it is not a same-day store."""
    conn = _db.connect_ro(path)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'gex_profile_history'").fetchone():
            return []
        return [
            (r["symbol"], r["trade_date"])
            for r in conn.execute(
                "SELECT symbol, trade_date FROM vendor_sessions WHERE status = ? ORDER BY symbol, trade_date",
                (store.COMPLETE,),
            )
        ]
    finally:
        conn.close()


def _read_chunk(path: str, symbol: str, days: list[str]) -> list[dict]:
    conn = _db.connect_ro(Path(path))
    try:
        return [{"store": Path(path).name, "symbol": symbol, **read_session(conn, symbol, d)} for d in days]
    finally:
        conn.close()


def summary(sessions: list[dict]) -> list[dict]:
    """One line per store and symbol: sessions by kind, and what a rebuild moves in the wrong ones."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for s in sessions:
        groups.setdefault((s["store"], s["symbol"]), []).append(s)
    out = []
    for (name, symbol), rows in sorted(groups.items()):
        wrong = [s for s in rows if s["kind"] == WRONG]
        days = sorted(s["day"] for s in wrong)
        out.append(
            {
                "store": name,
                "symbol": symbol,
                "sessions": len(rows),
                **{k: sum(s["kind"] == k for s in rows) for k in (RIGHT, WRONG, UNCLEAR)},
                "wrong_half_days": sum(s["half_day"] for s in wrong),
                "first": days[0] if days else None,
                "last": days[-1] if days else None,
                **{
                    k: sum(s.get(k, 0) for s in wrong)
                    for k in ("rows", "read", "call_wall", "put_wall", "net_sign")
                },
            }
        )
    return out


def report(vendor_dir: Path, *, workers: int, log=print) -> dict:
    """Judge every complete session in every same-day store under `vendor_dir`. Writes to none of them."""
    work = []
    for path in sorted(vendor_dir.glob("*.db")):
        by_symbol: dict[str, list[str]] = {}
        for symbol, day in stored_sessions(path):
            by_symbol.setdefault(symbol, []).append(day)
        for symbol, days in by_symbol.items():
            work += [(str(path), symbol, days[i : i + CHUNK]) for i in range(0, len(days), CHUNK)]
    sessions: list[dict] = []
    totals: dict[str, int] = {}
    for _path, symbol, days in work:
        totals[symbol] = totals.get(symbol, 0) + len(days)
    with core_progress.Reporter(JOB) as rep:
        rep.phase("sessions", total=sum(totals.values()), unit="sessions", by=totals)
        with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(_read_chunk, *w): w for w in work}
            for f in as_completed(futures):
                rows = f.result()
                sessions += rows
                rep.advance("sessions", len(rows), key=futures[f][1])
    sessions.sort(key=lambda s: (s["store"], s["symbol"], s["day"]))
    lines = summary(sessions)
    log(f"{len(sessions)} sessions read, {sum(x[WRONG] for x in lines)} on the vendor's clock")
    return {"stores": lines, "sessions": sessions}

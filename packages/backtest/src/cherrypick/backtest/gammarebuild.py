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

`report` is the dry run: it opens every store read-only. `apply` rebuilds. Each session is one
transaction that keeps the old values in the same store, rewrites the profile and the regime rows derived
from it, and commits only if the session then reads `right`. A stopped run is started again: a session
already rebuilt is passed over. `apply(..., restore=True)` puts the old values back.
"""

from __future__ import annotations

import bisect
import math
import sqlite3
import statistics
import time
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from cherrypick.core import calendar as _cal
from cherrypick.core import chaindelta
from cherrypick.core import db as _db
from cherrypick.core import progress as core_progress

from . import fetch, greeks, store
from .regimes import regime_row, write_row

JOB = "backtest-rebuild-gamma"
RIGHT, WRONG, UNCLEAR = "right", "wrong", "unclear"
REBUILT, DONE, REFUSED = "rebuilt", "done", "refused"
RESTORED, NOT_REBUILT = "restored", "none"
#: The profile columns a rebuild rewrites. Open interest, quotes and delta are never touched.
VALUES = ("call_gamma", "put_gamma", "call_iv", "put_iv")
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


def _load(conn, symbol: str, day: str) -> dict:
    """One session's affected instants, each with its profile rows, quotes and spot, and its verdict."""
    # Bounded by time as well as by day: the profile's index is on (symbol, ts), so a day alone reads
    # every row the symbol has.
    start = fetch._at(day, *fetch.OPEN)
    end = fetch._at(day, *fetch.VENDOR_IV_CLOSE)
    profiles: dict[float, list[dict]] = {}
    for r in conn.execute(
        "SELECT rowid AS id, ts, strike, call_oi, put_oi, call_gamma, put_gamma, call_iv, put_iv "
        "FROM gex_profile_history WHERE symbol = ? AND ts BETWEEN ? AND ? AND trade_date = ? ORDER BY ts",
        (symbol, start, end, day),
    ):
        profiles.setdefault(float(r["ts"]), []).append(dict(r))
    at = [(ts, *clocks(day, ts)) for ts in profiles]
    at = [(ts, left, counted) for ts, left, counted in at if left != counted]
    out = {
        "day": day,
        "half_day": _cal.session_close_hhmm(date.fromisoformat(day)) != "16:00",
        "kind": UNCLEAR,
        "instants": [],
    }
    if not at:
        return out
    sample_ids = {
        float(r["ts"]): r["id"]
        for r in conn.execute(
            "SELECT id, ts FROM gex_quote_samples WHERE symbol = ? AND trade_date = ? AND ts >= ?",
            (symbol, day, at[0][0]),
        )
    }
    trail = [
        (float(r["ts"]), float(r["spot"]))
        for r in conn.execute(
            "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? ORDER BY ts",
            (symbol, day),
        )
    ]
    times = [t for t, _ in trail]
    rights = {v: k for k, v in store.SIDES.items()}
    for ts, left, counted in at:
        quotes = [
            {"strike": r["strike"], "right": rights[r["side"]], "bid": r["bid"], "ask": r["ask"]}
            for r in conn.execute(
                "SELECT side, strike, bid, ask FROM gex_quotes WHERE sample_id = ?", (sample_ids.get(ts),)
            )
        ]
        i = bisect.bisect_right(times, ts) - 1
        out["instants"].append(
            {
                "ts": ts,
                "left": left,
                "counted": counted,
                "profile": profiles[ts],
                "quotes": quotes,
                "spot": trail[i][1] if i >= 0 else None,
            }
        )
    out["kind"] = judge(lean(x["profile"], x["quotes"], x["left"], x["counted"]) for x in out["instants"])
    return out


def _corrected(loaded: dict) -> list[tuple[dict, list[dict]]]:
    """(instant, its rebuilt rows) for each affected instant with a spot."""
    return [
        (x, rebuilt(x["profile"], x["quotes"], x["spot"], x["left"], x["counted"]))
        for x in loaded["instants"]
        if x["spot"] is not None
    ]


def read_session(conn, symbol: str, day: str) -> dict:
    """One session's verdict and, where it is wrong, what a rebuild would change in it."""
    loaded = _load(conn, symbol, day)
    out = {**loaded, "instants": len(loaded["instants"])}
    if out["kind"] != WRONG:
        return out
    moved = {"rows": 0, "read": 0, "call_wall": 0, "put_wall": 0, "net_sign": 0}
    for x, new in _corrected(loaded):
        old = x["profile"]
        moved["rows"] += sum(
            any(_moved(a[f"{s}_gamma"], b[f"{s}_gamma"]) for s in ("call", "put"))
            for a, b in zip(old, new, strict=True)
        )
        was, now = regime_row(old, x["spot"]), regime_row(new, x["spot"])
        if was is None or now is None:
            continue
        moved["read"] += 1
        moved["call_wall"] += was["call_wall"] != now["call_wall"]
        moved["put_wall"] += was["put_wall"] != now["put_wall"]
        moved["net_sign"] += (was["net_gex"] > 0) != (now["net_gex"] > 0)
    return {**out, **moved}


def _write(conn, symbol: str, day: str, instants: list[tuple[float, float, list[dict]]]) -> None:
    """Write `(ts, spot, rows)` over the stored profile rows and the regime rows derived from them. A
    session that never had regime rows gets none."""
    conn.executemany(
        f"UPDATE gex_profile_history SET {', '.join(f'{c} = ?' for c in VALUES)} WHERE rowid = ?",
        [(*(r[c] for c in VALUES), r["id"]) for _ts, _spot, rows in instants for r in rows],
    )
    for ts, spot, rows in instants:
        had = conn.execute(
            "DELETE FROM gex_regime_history WHERE symbol = ? AND ts = ? AND trade_date = ?", (symbol, ts, day)
        ).rowcount
        reading = regime_row(rows, spot) if had else None
        if reading is not None:
            write_row(conn, symbol, day, ts, reading)


def rebuild_session(conn, symbol: str, day: str) -> str:
    """Rebuild one session in one transaction, its old values kept in `gamma_before_rebuild`. Returns
    `rebuilt`, or why nothing was written: `done` (rebuilt before), its verdict when that is not `wrong`,
    or `refused` when the rebuilt session does not read `right`."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        done = "SELECT 1 FROM gamma_rebuilds WHERE symbol = ? AND trade_date = ?"
        if conn.execute(done, (symbol, day)).fetchone():
            conn.rollback()
            return DONE
        loaded = _load(conn, symbol, day)
        if loaded["kind"] != WRONG:
            conn.rollback()
            return loaded["kind"]
        new = _corrected(loaded)
        rows = [r for x, _ in new for r in x["profile"]]
        conn.executemany(
            f"INSERT INTO gamma_before_rebuild (symbol, trade_date, ts, strike, {', '.join(VALUES)}) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(symbol, day, r["ts"], r["strike"], *(r[c] for c in VALUES)) for r in rows],
        )
        _write(conn, symbol, day, [(x["ts"], x["spot"], made) for x, made in new])
        if _load(conn, symbol, day)["kind"] != RIGHT:
            conn.rollback()
            return REFUSED
        conn.execute("INSERT INTO gamma_rebuilds VALUES (?,?,?,?)", (symbol, day, time.time(), len(rows)))
        conn.commit()
        return REBUILT
    except BaseException:
        conn.rollback()
        raise


def restore_session(conn, symbol: str, day: str) -> str:
    """Put one rebuilt session's old values back, in one transaction. `restored`; `none` when the
    session was never rebuilt; `refused`, the kept values left in place, when they are not exactly the rows
    a restore would write."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        old = {
            (r["ts"], r["strike"]): dict(r)
            for r in conn.execute(
                "SELECT * FROM gamma_before_rebuild WHERE symbol = ? AND trade_date = ?", (symbol, day)
            )
        }
        if not old:
            conn.rollback()
            return NOT_REBUILT
        back = []
        instants = [x for x in _load(conn, symbol, day)["instants"] if x["spot"] is not None]
        if {(r["ts"], r["strike"]) for x in instants for r in x["profile"]} != set(old):
            conn.rollback()
            return REFUSED
        for x in instants:
            rows = [{**r, **{c: old[r["ts"], r["strike"]][c] for c in VALUES}} for r in x["profile"]]
            back.append((x["ts"], x["spot"], rows))
        _write(conn, symbol, day, back)
        for table in ("gamma_before_rebuild", "gamma_rebuilds"):
            conn.execute(f"DELETE FROM {table} WHERE symbol = ? AND trade_date = ?", (symbol, day))
        conn.commit()
        return RESTORED
    except BaseException:
        conn.rollback()
        raise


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


def _apply_store(path: str, sessions: list[tuple[str, str]], restore: bool) -> list[dict]:
    """Rebuild (or restore) one store's sessions, by one writer."""
    conn = store.open_store(Path(path), *store.RECORDER_DDL, *store.VENDOR_DDL, row_factory=sqlite3.Row)
    act = restore_session if restore else rebuild_session
    try:
        return [
            {"store": Path(path).name, "symbol": s, "day": d, "outcome": act(conn, s, d)} for s, d in sessions
        ]
    finally:
        conn.close()


def apply(vendor_dir: Path, *, workers: int, restore: bool = False, log=print) -> dict:
    """Rebuild every wrong session under `vendor_dir`, or put every rebuilt one back. Stores run beside
    each other, each with one writer; the outcomes are counted by store."""
    work = []
    for path in sorted(vendor_dir.glob("*.db")):
        found = stored_sessions(path)
        work += [(str(path), found[i : i + CHUNK]) for i in range(0, len(found), CHUNK)]
    queues: dict[str, list] = {}
    for path, chunk in work:
        queues.setdefault(path, []).append(chunk)
    rows: list[dict] = []
    totals = core_progress.counts_by(Path(p).stem for p, chunk in work for _ in chunk)
    with core_progress.Reporter(JOB) as rep:
        rep.phase("sessions", total=sum(totals.values()), unit="sessions", by=totals)
        with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
            # One chunk of a store is in flight at a time, so a store never has two writers.
            live = {pool.submit(_apply_store, p, q.pop(0), restore): p for p, q in queues.items()}
            while live:
                f = next(as_completed(live))
                path = live.pop(f)
                done = f.result()
                rows += done
                rep.advance("sessions", len(done), key=Path(path).stem)
                if queues[path]:
                    live[pool.submit(_apply_store, path, queues[path].pop(0), restore)] = path
    counts: dict[str, dict[str, int]] = {}
    for r in rows:
        line = counts.setdefault(r["store"], {})
        line[r["outcome"]] = line.get(r["outcome"], 0) + 1
    written = sum(r["outcome"] in (REBUILT, RESTORED) for r in rows)
    log(f"{len(rows)} sessions, {written} written")
    rows.sort(key=lambda r: (r["store"], r["symbol"], r["day"]))
    return {"stores": dict(sorted(counts.items())), "sessions": rows}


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

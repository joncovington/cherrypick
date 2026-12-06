"""Backtest automations through the engine paper runs, over a stored history.

    python packages/backtest/scripts/automation_backtest.py run --arms iron-fly-1000,long-put-1030 \\
        --symbol SPX --name my-run --from 2026-10-13 --to 2026-11-13 [--source recorded-0dte] \\
        [--one-contract] [--go-on] [--queue-placebo]
    python packages/backtest/scripts/automation_backtest.py placebo --name my-run

The replay is `cherrypick.automations.driver` (the engine, the snapshot builder and paper's own arm
stacking), so a backtest's entries, exits, gates and fills are paper's. This script chooses the data and
writes the result:

- **The store** comes from the source registry (`cherrypick.core.sources`): a same-day-expiry chain for
  the symbol over the dates, the source that covers them, or the one named by `--source`. A vendor
  source is refused unless the licence is active (`licensing.status`): new work never reads the
  vendor's data after its subscription ends.
- **Daily bars** for a daily signal come from the recorder's index sessions (`index-sessions`).
- **The result** is descriptive (an explore run: no trial, no verdict) and goes where its inputs allow:
  under `results/automations/` when it read the vendor's store (licensed, purged with it), beside it
  otherwise (`paths.automations_dir`). Never into the repo.
- **A run cut short resumes** (`cherrypick.backtest.replayresume`): its book is saved as it goes, and a
  retry over the same inputs on the same committed code carries on from where it stopped.
- **A pre-flight runs first** (`cherrypick.automations.preflight`): a few sessions of the window, on each
  weekday an automation trades, read for whether its expiries resolve, its strikes are listed, its legs
  price, one contract fits its size rule and its close before expiry prices. A check that fails on most
  of them refuses the run (exit 2, the reason printed as the error the Builder shows) unless `--go-on`;
  each failing check is printed to stderr, and the reports are kept in the result either way.
- **`--one-contract`** replays every automation at one contract, its group's caps set aside, without
  saving a copy: the read of whether the trade works, before the sized run's read of how the sizing
  behaves. The result records `sizing` (`one_contract` or `as_saved`) and keeps the saved automation,
  size rule and all.
- **The random-entry placebo** (`cherrypick.backtest.placebo`, #1730) is a step of its own, since it
  costs several times the run: `placebo --name <run>` replays each signal-entered arm's structure at
  minutes drawn from its own entries, every session, and writes `<run>.placebo.json` beside the result,
  once. `run --queue-placebo` (the Builder's) queues that step on the research queue when the result is
  written and a signal-entered arm traded, so a run that fails leaves nothing waiting. `placebo --name
  <run> --filtered` is the filtered control (#1792) of each arm whose signal keeps `only_when` filters:
  the same draws entered only where the filters hold, written to `<run>.filtered-placebo.json`, queued
  beside the plain step when such an arm traded.
- **The summary** carries, per automation, sessions entered against the sessions open to it (`entered`,
  `available`), and in `entries` how the rest were lost and a warning under the floor
  (`automations.entries.entry_share`), the net at each fill kind, the closes by
  exit kind with how each was read, and the exit rules it ran with (`automationcards.fill_model`).

Same-session arms read the recorder-schema stores through the day. Others read end-of-day chains (Dolt,
or the vendor's store while licensed) at one tick a session, 15:59: an arm whose entry is not at the
close counts `needs_intraday`, the source cannot price it. Daily bars come from the stock history (raw),
or the recorder's index sessions for an index.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from cherrypick.automations import arms as ens_arms
from cherrypick.automations import config as ens_config
from cherrypick.automations import driver, engine, enrollment, entries, events, history, preflight
from cherrypick.core import chaindelta, floortotals, home, jsonio, progress, volindex
from cherrypick.core import sources as src
from cherrypick.core.clock import ET
from cherrypick.core.sources import inventory as src_inventory

from cherrypick.backtest import automationcards, fullset, licensing, paths, placebo, replayresume, settings


class Refused(Exception):
    pass


def store_path(source: src.Source, settings_doc: dict) -> Path:
    """The file a recorder-schema source reads: our recorder's under the data root, the vendor's in its
    licensed directory."""
    if source.probe.backend == "store_cache":
        return paths.vendor_dir(settings_doc) / source.probe.where
    return home.data_dir() / source.probe.where


def choose_source(
    symbol: str, start: str, end: str, named: str | None, *, licensed_ok: bool, inv: dict
) -> src.Source:
    """The 0DTE chain source for the run: `named`, or the registry's best cover. A licensed source only
    while the licence allows new work; one the registry cannot cover is refused with its reason."""
    if named:
        s = src.by_name(named)
        if s.licensed and not licensed_ok:
            raise Refused(f"{named} is the vendor's and the licence does not allow new work")
        if "0dte" not in s.expiries or s.probe.backend not in ("sqlite", "store_cache"):
            raise Refused(f"{named} is not a same-day chain store in the recorder's schema")
        return s
    cov = src.coverage(inv, "chain", symbol, start, end, expiry="0dte", licensed=licensed_ok, min_density=0.0)
    if not cov["best"]:
        why = "; ".join(f"{x['source']}: {x['why']}" for x in cov["sources"]) or "no source holds it"
        raise Refused(f"no store covers {symbol} 0DTE chains {start}..{end} ({why})")
    return src.by_name(cov["best"])


def index_daily(symbol: str) -> list[dict]:
    """The recorder's daily OHLC sessions for `symbol` (the `index-sessions` source), oldest first."""
    db = home.data_dir("gex") / "gex_history.db"
    if not db.exists():
        return []
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT trade_date, day_open, day_high, day_low, day_close FROM daily_sessions WHERE symbol = ? "
            "ORDER BY trade_date",
            (symbol,),
        ).fetchall()
    finally:
        conn.close()
    return [{"session": d, "open": o, "high": h, "low": lo, "close": c} for d, o, h, lo, c in rows]


#: The end-of-day chain sources a multi-day automation reads (one tick a session, at 15:59).
EOD_SOURCES = ("dolt-chains", "vendor-eod-chains")


def same_day(arms: dict[str, dict]) -> bool:
    """Every arm expires the session it enters, with no leg on a later expiry: the recorder-schema
    stores price it through the day (they hold no later expiry)."""
    return all(
        a["expiry"]["kind"] == "dte" and a["expiry"]["days"] == 0 and not engine.has_far_legs(a)
        for a in arms.values()
    )


def choose_eod_source(
    symbol, start, end, named, *, licensed_ok: bool, inv: dict, min_density: float
) -> src.Source:
    """The end-of-day chain source for a multi-day run: `named`, or the first that covers the dates at
    `min_density` (Dolt's chains are about three days a week before 2025), the vendor's only while the
    licence allows new work."""
    if named:
        if named not in EOD_SOURCES:
            raise Refused(f"{named} is not an end-of-day chain source ({', '.join(EOD_SOURCES)})")
        s = src.by_name(named)
        if s.licensed and not licensed_ok:
            raise Refused(f"{named} is the vendor's and the licence does not allow new work")
        return s
    cov = src.coverage(
        inv, "chain", symbol, start, end, cadence="1d", licensed=licensed_ok, min_density=min_density
    )
    for x in cov["sources"]:
        if x["source"] in EOD_SOURCES and x["covers"]:
            return src.by_name(x["source"])
    why = "; ".join(f"{x['source']}: {x['why']}" for x in cov["sources"] if x["source"] in EOD_SOURCES)
    raise Refused(f"no end-of-day chains cover {symbol} {start}..{end} ({why or 'no source holds it'})")


def intraday(arms: dict[str, dict]) -> bool:
    """An arm enters inside the session on a later expiry, or holds a leg on one: its chains are read
    through the session from the full set's intraday chain stores, with the same-day store beside them
    (`enrollment.needs` asks for each at their cadence)."""
    return any(enrollment.run_chain(a)["cadence"] == enrollment.INTRADAY_CADENCE for a in arms.values())


def choose_intraday_source(
    symbol, start, end, named, *, licensed_ok: bool, inv: dict, min_density: float
) -> src.Source:
    """One of the full set's intraday chain stores for the symbol: `named`, or the first that covers
    the dates (each is the vendor's, so only while the licence allows new work). The run reads every
    intraday store the set holds for the symbol; this names the one coverage found."""
    if named:
        s = src.by_name(named)
        if not s.probe.where.endswith(enrollment.INTRADAY_STORES):
            raise Refused(f"{named} is not one of the full set's intraday chain stores")
        if s.licensed and not licensed_ok:
            raise Refused(f"{named} is the vendor's and the licence does not allow new work")
        return s
    cov = src.coverage(inv, "chain", symbol, start, end, cadence=enrollment.INTRADAY_CADENCE,
                       licensed=licensed_ok, min_density=min_density,
                       only=lambda s: s.probe.where.endswith(enrollment.INTRADAY_STORES))  # fmt: skip
    if cov["best"]:
        return src.by_name(cov["best"])
    why = "; ".join(f"{x['source']}: {x['why']}" for x in cov["sources"]) or "the full set holds none for it"
    raise Refused(f"no intraday chain store covers {symbol} {start}..{end} ({why})")


def intraday_history(symbol: str, settings_doc: dict, daily: list[dict], step: _LoadSteps | None = None):
    """The symbol's intraday chain history: its near (1-minute) and middle (5-minute) stores, and its
    same-day store for the day's own expiry and spot where it holds the session. With `step`, each
    store read is counted in a `stores` phase of the load step under way."""
    vendor = paths.vendor_dir(settings_doc)
    sym = symbol.upper()
    spec = fullset.SPEC.get(sym, {})
    same = vendor / fullset.zero_store(sym)
    chains = [(vendor / fullset.near_store(sym), 1), (vendor / fullset.mid_store(sym), 5)]
    same_day = same if same.exists() else None
    stores = len(chains) + (same_day is not None)
    with (step or _LoadSteps(None)).phase("stores", [sym] * stores, "stores", by=False) as tick:
        return history.IntradayChainHistory(
            sym,
            chains,
            same_day=same_day,
            root=spec.get("root", sym),
            daily=daily,
            on_store=lambda _path: tick(sym),
        )


def volume_symbols(arms: dict) -> set[str]:
    return {s for a in arms.values() for s in ens_arms.volume_symbols(a)}


def history_kind(arm: dict) -> tuple:
    """What `prepare` chooses a store and history by, for one automation: same-day, intraday on a later
    expiry, or end-of-day, and the volume symbols it reads. Two automations with the same kind replay
    on one store."""
    one = {"_": {**arm, "enabled": True}}
    return same_day(one), intraday(one), tuple(sorted(volume_symbols(one)))


def check_volume(symbols, start, end, *, inv: dict, min_density: float) -> None:
    """Refuse a run whose declared volume symbols the recorded one-minute bars (`profile-bars`) do not
    cover: a session without them would only count `no_volume`."""
    for sym in sorted(symbols):
        cov = src.coverage(
            inv, "volume", sym, start, end, cadence="1m", licensed=False, min_density=min_density
        )
        hit = [x for x in cov["sources"] if x["source"] == "profile-bars"]
        if not (hit and hit[0]["covers"]):
            why = hit[0]["why"] if hit else "not in the inventory"
            raise Refused(f"no one-minute volume covers {sym} {start}..{end} (profile-bars: {why})")


def profile_volumes(symbol: str, db: Path | None = None) -> dict[str, dict[int, float]]:
    """{session: {minute: volume of the one-minute bar starting then}} for the regular session, from the
    recorded bars (`profile-bars`)."""
    db = db or home.data_dir("market-files") / "profile_bars.db"
    if not db.exists():
        return {}
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT et_day, et_time, volume FROM profile_bars WHERE symbol = ?", (symbol.upper(),)
        ).fetchall()
    finally:
        conn.close()
    out: dict[str, dict[int, float]] = {}
    for day, hhmm, vol in rows:
        h, m = (int(x) for x in hhmm.split(":"))
        minute = h * 60 + m
        if 570 <= minute < 960 and vol is not None:
            out.setdefault(day, {})[minute] = float(vol)
    return out


def stock_daily(symbol: str) -> list[dict]:
    """Raw daily OHLC from the stock history (`stock-history`): the prices option strikes are quoted
    against, never adjusted."""
    db = home.data_dir("technicals") / "history.db"
    if not db.exists():
        return []
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT date, open, high, low, close FROM bars WHERE symbol = ? ORDER BY date", (symbol,)
        ).fetchall()
    finally:
        conn.close()
    return [{"session": d, "open": o, "high": h, "low": lo, "close": c} for d, o, h, lo, c in rows]


def _years(session: str, expiry: str) -> float:
    return max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 0) / 365.0


def vendor_eod_loader(db: Path, symbol: str):
    """The vendor's end-of-day store (`eod_chains.db`): each expiry's quotes on a session, with delta
    computed from the chain's own mids (`core.chaindelta`), the store keeping no greeks."""
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)

    def load(session: str) -> dict[str, list[dict]]:
        by_exp: dict[str, list[dict]] = {}
        for exp, k, right, bid, ask in conn.execute(
            "SELECT expiration, strike, right, bid, ask FROM eod_chain_quotes "
            "WHERE symbol = ? AND session = ?",
            (symbol, session),
        ):
            r = "C" if str(right).upper().startswith("C") else "P"
            by_exp.setdefault(exp, []).append({"strike": float(k), "right": r, "bid": bid, "ask": ask})
        return {
            e: chaindelta.with_computed_delta(rows, years=_years(session, e)) for e, rows in by_exp.items()
        }

    return load


def dolt_loader(symbol: str):
    """Dolt's `options.option_chain` (`dolt-chains`): each expiry's quotes on a session with the
    dataset's own delta and IV. Read a date at a time, the table's key leading with the date."""
    import mysql.connector

    conn = mysql.connector.connect(
        host="127.0.0.1", port=3306, user="root", database="options", connection_timeout=10
    )

    def load(session: str) -> dict[str, list[dict]]:
        cur = conn.cursor()
        cur.execute(
            "SELECT expiration, strike, call_put, bid, ask, delta, vol FROM option_chain "
            "WHERE date = %s AND act_symbol = %s",
            (session, symbol),
        )
        out: dict[str, list[dict]] = {}
        for exp, k, cp, bid, ask, delta, vol in cur.fetchall():
            out.setdefault(str(exp), []).append(
                {
                    "strike": float(k),
                    "right": "C" if str(cp).upper().startswith("C") else "P",
                    "bid": None if bid is None else float(bid),
                    "ask": None if ask is None else float(ask),
                    "delta": None if delta is None else float(delta),
                    "iv": None if vol is None else float(vol),
                }
            )
        return out

    return load


#: The code a run's replay rests on, for resuming it (`replayresume`): the engine and the driver, core,
#: the backtest package and this script.
REPLAY_CODE = (
    "packages/automations/src",
    "packages/core/cherrypick",
    "packages/backtest/src",
    "packages/backtest/scripts/automation_backtest.py",
)


def resume_parts(chosen, symbol, sessions, source, store, h, cfg, vix_daily, volumes) -> dict:
    """What a run's replay reads, for matching a stopped run to its retry. The daily bars, the VIX
    closes and the volumes grow every day, so only those up to the run's last session count. The
    sessions count which days the store holds, so a backfill starts afresh. Not here: the event calendar
    (its past dates are fixed) and a session the store already held being written again (a re-fetch by
    hand), so after one, delete `results/replays/pending/`."""
    last = sessions[-1] if sessions else ""
    return {
        "arms": chosen,
        "symbol": symbol,
        "sessions": sessions,
        "source": source,
        "store": str(store),
        "history": type(h).__name__,
        "daily": [r for r in getattr(h, "daily", []) if r.get("session", "") <= last],
        "config": cfg,
        "vix": {d: v for d, v in vix_daily.items() if d <= last},
        "volumes": {s: {d: v for d, v in by.items() if d <= last} for s, by in volumes.items()},
    }


def replay_resumed(
    job: str,
    code: tuple[str, ...],
    chosen: dict[str, dict],
    h,
    sessions: list[str],
    *,
    symbol: str,
    source: str,
    store,
    cfg: dict,
    calendar,
    vix_daily,
    volumes,
    rep,
):
    """`chosen` replayed session by session on one book, carrying on from a stopped replay of the same
    inputs under the same `job` and `code` (`replayresume`): the book, and the resume to `finish` once
    the result is written. The Builder backtest, the settings grid and the advisor variants replay here."""
    rs = replayresume.open_resume(
        job, resume_parts(chosen, symbol, sessions, source, store, h, cfg, vix_daily, volumes), code
    )
    book, done = rs.start(driver.Book, sessions)
    rep.split("sessions", [symbol] * len(sessions), unit="days", done=[symbol] * len(done))
    finished = set(done)
    for session in sessions:
        if session in finished:
            continue
        rep.at("sessions", session)
        book = driver.run(
            chosen,
            h,
            [session],
            events=calendar,
            costs=cfg,
            vix_daily=vix_daily,
            volumes=volumes,
            book=book,
        )
        rs.saved(book, session)
        rep.advance("sessions", key=symbol, current=session)
    return book, rs


def summarise(book, arms: dict[str, dict] | None = None) -> dict:
    """Per automation: its sessions and why each did not enter, the sessions entered against those open
    to it (`entries.entry_share`, with a warning under the floor), its trades and net (the verdict
    kind's) with the floor-settled and estimated counts, the net at each fill kind and its closes by
    exit kind (`automationcards.fill_model`), and the exit rules it ran with."""
    out = {}
    for name, why in sorted(book.why.items()):
        trades = [t for t in book.trades if t["arm"] == name]
        whole = floortotals.totals(trades, lambda t: t["net"]["verdict"])  # see `engine.settle_position`
        out[name] = {
            "sessions": sum(why.values()),
            "trades": whole["trades"],
            "net": whole["net"],
            "mean_net": whole["mean_net"],
            "reasons": dict(why),
        }
        share = entries.entry_share(why)
        out[name]["entered"], out[name]["available"] = share["entered"], share["available"]
        out[name]["entries"] = {k: share[k] for k in ("passed_over", "share", "floor", "lost", "warning")}
        model = automationcards.fill_model(trades)
        out[name]["net_by_kind"] = model["net"]
        out[name]["closes"] = model["closes"]
        out[name]["exit_rules"] = ((arms or {}).get(name) or {}).get("exit")
        if whole["floor_settled"]:
            for k in ("floor_settled", "net_priced", "mean_net_priced"):
                out[name][k] = whole[k]
        if estimated := sum(1 for t in trades if t.get("estimated")):  # `engine.close_position`
            out[name]["estimated"] = estimated
    return out


def prepare(
    chosen: dict[str, dict],
    symbol: str,
    start: str,
    end: str,
    named,
    s: dict,
    *,
    min_density: float,
    rep: progress.Reporter | None = None,
):
    """The store a run of `chosen` reads over `start`..`end` and its history: (source, store path,
    history, VIX closes, volumes). Raises `Refused` with why none can be read. The Builder's run and the
    settings grid (`exit_grid.py`) both read through this, so the grid replays the run's own store.

    With `rep`, it reports a `load` phase of its three steps (the source, the volumes, the history; the
    history of a long intraday span reads every session its stores hold and can take many minutes),
    closed when the history is built so the caller's own phases are not nested under it."""
    step = _LoadSteps(rep)
    step("source")
    licensed_ok, inv = licensing.status(s)["active"], src_inventory.load()
    if same_day(chosen):
        source = choose_source(symbol, start, end, named, licensed_ok=licensed_ok, inv=inv)
    elif intraday(chosen):
        source = choose_intraday_source(
            symbol,
            start,
            end,
            named,
            licensed_ok=licensed_ok,
            inv=inv,
            min_density=min_density,
        )
    else:
        source = choose_eod_source(
            symbol,
            start,
            end,
            named,
            licensed_ok=licensed_ok,
            inv=inv,
            min_density=min_density,
        )
    step("volumes")
    vols = volume_symbols(chosen)
    check_volume(vols, start, end, inv=inv, min_density=min_density)
    vix_daily = volindex.closes("VIX")
    volumes = {s: profile_volumes(s) for s in step.items("volume-symbols", sorted(vols), "symbols")}
    step("history")
    if same_day(chosen):
        store = store_path(source, s)
        h = history.StoreHistory(store, symbol, daily=index_daily(symbol))
    elif intraday(chosen):
        store = store_path(source, s)
        h = intraday_history(symbol, s, stock_daily(symbol) or index_daily(symbol), step)
    else:
        store = (
            store_path(source, s) if source.name == "vendor-eod-chains" else Path("dolt/options.option_chain")
        )
        loader = (
            vendor_eod_loader(store, symbol) if source.name == "vendor-eod-chains" else dolt_loader(symbol)
        )
        bars = stock_daily(symbol) or index_daily(symbol)
        h = history.DailyChainHistory(symbol, bars, loader, vix_daily=vix_daily)
    step.close()
    return source, store, h, vix_daily, volumes


class _LoadSteps:
    """`prepare`'s `load` phase on `rep`: each call names the step being worked on and counts the one
    before it done, written at once (a step can take minutes, and the throttle would hold back the
    step that follows a quick one). Without a reporter it does nothing."""

    STEPS = 3

    def __init__(self, rep: progress.Reporter | None):
        self.rep, self.started = rep, False

    def __call__(self, name: str) -> None:
        if self.rep is None:
            return
        if self.started:
            self.rep.advance("load")
        else:
            self.rep.phase("load", total=self.STEPS, unit="steps")
            self.started = True
        self.rep.at("load", name)
        self.rep.flush()

    @contextmanager
    def phase(self, name: str, keys: list[str], unit: str, *, by: bool = True):
        """A counted phase inside the step under way, one item per key (its symbol), so the step has
        its own count, rate and time left beside the load's. Yields `tick(key)`, to call as each item
        is done; closed on the way out. `by` counts each key's own items too (the card's per-symbol
        bar), only right when each key is a thing of its own. No reporter or no items, nothing is
        counted."""
        rep = self.rep if keys else None
        if rep is not None and by:
            rep.split(name, keys, unit=unit)
        elif rep is not None:
            rep.phase(name, total=len(keys), unit=unit)
        try:
            yield (
                (lambda key: rep.advance(name, key=key if by else None))
                if rep is not None
                else (lambda key: None)
            )
        finally:
            if rep is not None:
                rep.close_phase(name)

    def items(self, name: str, keys: list[str], unit: str):
        """Yield `keys`, counting each once its work is done, in a phase of its own."""
        with self.phase(name, keys, unit) as tick:
            for key in keys:
                yield key
                tick(key)

    def close(self) -> None:
        if self.rep is not None:
            self.rep.close_phase("load")


def stored(store: Path) -> str:
    """A store's path as a result records it: under the data folder when it is there."""
    return (
        store.relative_to(home.data_dir()).as_posix()
        if store.is_relative_to(home.data_dir())
        else store.as_posix()
    )


def one_contract(arm: dict) -> dict:
    """`arm` at one contract, its group's caps set aside: what `--one-contract` replays. The saved arm is
    untouched."""
    out = {k: v for k, v in arm.items() if k != "budget"}
    out["size"] = {"contracts": 1}
    return out


def run_preflight(chosen: dict[str, dict], h, sessions: list[str], rep, **reads) -> list[dict]:
    """Each automation's pre-flight over the window, counted in a `preflight` phase on `rep`, one item a
    sampled session per automation."""
    plans = {n: preflight.sample(sessions, a["weekdays"]) for n, a in chosen.items()}
    rep.split("preflight", [n for n, days in plans.items() for _ in days], unit="sessions")
    try:
        return [
            preflight.check(
                a, h, sessions, days=plans[n], tick=lambda _d, n=n: rep.advance("preflight", key=n), **reads
            )
            for n, a in chosen.items()
        ]
    finally:
        rep.close_phase("preflight")


def cmd_run(args) -> int:
    s = settings.load(None)
    cfg = ens_config.load_config()
    every = ens_config.load_arms(cfg)
    names = [n.strip() for n in args.arms.split(",") if n.strip()]
    missing = [n for n in names if n not in every]
    if missing:
        print(json.dumps({"ok": False, "error": f"no arm {missing[0]!r}"}))
        return 1
    chosen = {n: {**every[n], "enabled": True} for n in names}
    replayed = {n: one_contract(a) for n, a in chosen.items()} if args.one_contract else chosen
    symbol = args.symbol.upper()
    start, end = args.start, args.end
    with progress.Reporter("automation_backtest-run") as rep:
        try:
            source, store, h, vix_daily, volumes = prepare(
                replayed, symbol, start, end, args.source, s, min_density=args.min_density, rep=rep
            )
        except Refused as exc:
            rep.finish("failed")
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
        sessions = [d for d in h.sessions if start <= d <= end]
        calendar = events.load_calendar((cfg.get("events") or {}).get("path"))
        checked = run_preflight(
            replayed, h, sessions, rep, events=calendar, vix_daily=vix_daily, volumes=volumes
        )
        for line in (line for r in checked for line in preflight.words(r)):
            print(f"pre-flight: {line}", file=sys.stderr)
        refused = [f"{r['arm']}: {', '.join(r['refuse'])}" for r in checked if r["refuse"]]
        if refused and not args.go_on:
            rep.finish("failed")
            why = "; ".join(refused)
            error = (
                f"pre-flight: most sampled sessions fail {why}; nothing was replayed (--go-on replays anyway)"
            )
            print(json.dumps({"ok": False, "error": error, "preflight": checked}))
            return 2
        book, rs = replay_resumed(
            "automation_backtest-run", REPLAY_CODE, replayed, h, sessions, symbol=symbol,
            source=source.name, store=store, cfg=cfg, calendar=calendar, vix_daily=vix_daily,
            volumes=volumes, rep=rep,
        )  # fmt: skip
    result = {
        "name": args.name,
        "kind": "explore",
        "symbol": symbol,
        "arms": chosen,
        "sizing": automationcards.ONE_CONTRACT if args.one_contract else "as_saved",
        "preflight": {"reports": checked, "refused": refused, "went_on": bool(refused)},
        "signal_versions": ens_config.signal_versions(cfg, names),
        "source": source.name,
        "store": stored(store),
        "cadence": "1d at 15:59"
        if getattr(h, "close_only", False)
        else (
            "stored minutes; later expiries from the intraday chain stores (1 and 5 min bars)"
            if isinstance(h, history.IntradayChainHistory)
            else "stored minutes"
        ),
        "licensed": source.licensed,
        "sessions": [sessions[0], sessions[-1]] if sessions else None,
        "session_count": len(sessions),
        "summary": summarise(book, replayed),
        "trades": book.trades,
        "still_open": len(book.open),
        "generated_at": datetime.now(ET).isoformat(timespec="seconds"),
    }
    out = paths.automations_dir(source.licensed) / f"{args.name}.json"
    jsonio.write_json_atomic(out, result)
    rs.finish()
    summary = result["summary"]
    warnings = [f"{n}: {w}" for n, v in summary.items() if (w := v["entries"]["warning"])]
    queued = queue_placebo(args.name, chosen, book.trades) if args.queue_placebo else None
    if queued and not queued["queued"]:
        warnings.append(f"the random-entry placebo was not queued: {queued['why']}")
    print(json.dumps({"ok": True, "path": str(out), "source": source.name, "trades": len(book.trades),
                      "warnings": warnings, "placebo": queued}))  # fmt: skip
    return 0


PLACEBO_STUDY = "builder"
DRIVER = "packages/backtest/scripts/automation_backtest.py"


def queue_add(*args, **kwargs) -> dict:
    """The research queue's `add`, imported only when a run queues its placebo: the orchestrator is
    there in an install, not in the backtest package's own test environment."""
    from cherrypick.orchestrator import researchqueue

    return researchqueue.add(*args, **kwargs)


def queue_placebo(run: str, chosen: dict[str, dict], trades: list[dict]) -> dict | None:
    """Queue run `run`'s placebo step when a signal-entered arm traded (`trades`): the queue row, or why
    not. None when none did. Queued once the result is written, so a failed run leaves nothing waiting."""
    traded = {t.get("arm") for t in trades}
    if not any(placebo.is_signal(a) and n in traded for n, a in chosen.items()):
        return None
    step = f"{run.removeprefix(PLACEBO_STUDY + '-')}-placebo"
    out = queue_step(PLACEBO_STUDY, DRIVER, ["placebo", "--name", run], step)
    if any(placebo.filters_of(a) and n in traded for n, a in chosen.items()):
        out["filtered"] = queue_step(
            PLACEBO_STUDY, DRIVER, ["placebo", "--name", run, "--filtered"], f"{step}-filtered"
        )
    return out


def queue_step(study: str, driver_path: str, args: list[str], step: str) -> dict:
    """One `script` row on the research queue: the row, or why not. Called once a result is written,
    so a queue that refuses or fails costs the step, never the result: it is reported, never raised."""
    try:
        row = queue_add(study, "script", {"path": driver_path, "args": args}, step=step)
    except Exception as exc:  # noqa: BLE001 — see the docstring
        print(f"{study}/{step}: not queued: {exc}", file=sys.stderr)
        return {"queued": False, "why": str(exc)}
    return {"queued": True, "task": row.get("id")}


def find_result(run: str) -> Path | None:
    """Run `run`'s result file, the licensed folder first, or None."""
    for licensed in (True, False):
        path = paths.automations_dir(licensed) / f"{run}.json"
        if path.is_file():
            return path
    return None


def replay_placebo(
    arms: dict[str, dict],
    trades: dict[str, list[dict]],
    symbol: str,
    first: str,
    last: str,
    source: str | None,
    *,
    job: str,
    store: str | None = None,
    count: int | None = None,
    filtered: bool = False,
):
    """`arms`' random-entry placebo over `first`..`last` of `source`'s store: (the sessions, the book).
    `trades` are each arm's own, by its name, the minutes it draws from. Raises `Refused` when the store
    cannot be read, or differs from the run's (`store`, `count` sessions): the control replays what the
    run replayed. The Builder's placebo step and the library's both replay here; with `filtered`, the
    filtered control on the same draws (`placebo.arms_for`)."""
    s = settings.load(None)
    cfg = ens_config.load_config()
    with progress.Reporter(job) as rep:
        try:
            _source, path, h, vix_daily, volumes = prepare(
                arms, symbol, first, last, source, s, min_density=0.0, rep=rep
            )
        except Refused:
            rep.finish("failed")
            raise
        sessions = [d for d in h.sessions if first <= d <= last]
        if (store and stored(path) != store) or (count is not None and len(sessions) != count):
            rep.finish("failed")
            raise Refused(
                f"the store or its sessions differ from the run's ({stored(path)}, {len(sessions)} sessions)"
            )
        calendar = events.load_calendar((cfg.get("events") or {}).get("path"))
        drawn = placebo.plan(trades, sessions)
        book = driver.Book()
        rep.split("placebo", [symbol] * len(sessions), unit="days")
        for session in sessions:
            rep.at("placebo", session)
            todays = placebo.arms_for(session, arms, drawn, filtered=filtered)
            if todays:
                book = driver.run(todays, h, [session], events=calendar, costs=cfg, vix_daily=vix_daily,
                                  volumes=volumes, book=book)  # fmt: skip
            rep.advance("placebo", key=symbol, current=session)
    return sessions, book


def cmd_placebo(args) -> int:
    """Replay each signal-entered arm of run `args.name` at random entry minutes and write the answer;
    with `--filtered`, each one with filters inside them."""
    filtered = args.filtered
    path = find_result(args.name)
    if path is None:
        print(json.dumps({"ok": False, "error": f"no result {args.name!r}"}))
        return 1
    out = placebo.file_for(path, filtered=filtered)
    if out.exists():
        print(json.dumps({"ok": False, "error": f"{out.name} is written already: a placebo is write-once"}))
        return 1
    doc = json.loads(path.read_text(encoding="utf-8"))
    one = doc.get("sizing") == automationcards.ONE_CONTRACT
    replayed = {
        n: one_contract(a) if one else a for n, a in (doc.get("arms") or {}).items() if placebo.is_signal(a)
    }
    # The filtered control draws over every signal arm in the plain one's order, so each arm rides the
    # same minutes in both; it is answered only for the arms whose signal keeps filters.
    answered = [n for n, a in replayed.items() if not filtered or placebo.filters_of(a)]
    if not answered:
        why = "no arm's signal keeps filters" if filtered else "no arm enters on a signal"
        print(json.dumps({"ok": True, "path": None, "why": why}))
        return 0
    if not doc.get("sessions"):
        print(json.dumps({"ok": False, "error": f"{args.name} replayed no session"}))
        return 1
    first, last = doc["sessions"]
    trades = {n: [t for t in doc.get("trades") or [] if t.get("arm") == n] for n in replayed}
    try:
        sessions, book = replay_placebo(
            replayed, trades, doc["symbol"], first, last, doc["source"], job="automation_backtest-placebo",
            store=doc.get("store"), count=doc.get("session_count"), filtered=filtered,
        )  # fmt: skip
    except Refused as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 2
    now = datetime.now(ET).isoformat(timespec="seconds")
    result = placebo.document(
        args.name, sessions, {n: trades[n] for n in answered}, book.trades, now=now, filtered=filtered
    )
    if out.exists():  # again: another placebo of this run may have finished while this one replayed
        print(json.dumps({"ok": False, "error": f"{out.name} is written already: a placebo is write-once"}))
        return 1
    jsonio.write_json_atomic(out, result)
    answers = {n: a["answer"] for n, a in result["arms"].items()}
    print(json.dumps({"ok": True, "path": str(out), "answers": answers}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rn = sub.add_parser("run", help="backtest arms over a stored history and write the result")
    rn.add_argument("--arms", required=True, help="comma-separated arm names (shipped or this machine's)")
    rn.add_argument("--symbol", required=True)
    rn.add_argument("--name", required=True, help="the result's file name")
    rn.add_argument("--source", default=None, help="a source registry name; default: the best that covers")
    rn.add_argument("--from", dest="start", required=True)
    rn.add_argument("--to", dest="end", required=True)
    rn.add_argument(
        "--min-density",
        type=float,
        default=0.95,
        help="end-of-day: accept a thinner source (Dolt before 2025)",
    )
    rn.add_argument(
        "--one-contract",
        action="store_true",
        help="replay at one contract, the group's caps set aside, without saving a copy",
    )
    rn.add_argument(
        "--go-on",
        action="store_true",
        help="replay even when the pre-flight finds the store cannot price most entries",
    )
    rn.add_argument(
        "--queue-placebo",
        action="store_true",
        help="once the result is written, queue its random-entry placebo when a signal-entered arm traded",
    )
    rn.set_defaults(fn=cmd_run)
    pl = sub.add_parser("placebo", help="replay a run's signal-entered arms at random entry minutes")
    pl.add_argument("--name", required=True, help="the run's result name")
    pl.add_argument(
        "--filtered",
        action="store_true",
        help="the filtered control: entered only where the signal's filters hold",
    )
    pl.set_defaults(fn=cmd_placebo)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

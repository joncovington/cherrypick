"""The broker snapshot the daily position evaluation is judged on (`run.py manage`).

packages/manage is credential-free and network-free: it evaluates a snapshot and nothing else. This is
where the snapshot comes from -- the one broker-touching step, and every call in it is a READ: the
`positions` verb's priced positions and balances, the broker's market metrics (last price, the next
earnings date, the ex-dividend date) for every underlying held and for SPY and VIX, each underlying's
trade history, the XSP option chain the hedge is sized from, and the chain of any expiry holding a
short strangle. Nothing here
places, cancels or modifies an order. Account numbers arrive masked from `positions`, and the history
rows carry none.

The history is what lets manage see an ORDER CHAIN -- the opening order and every roll since -- rather
than the one average open price per leg the positions endpoint keeps. Without it a rolled trade's
basis is wrong (GLD on 2026-10-13: the open legs said $1,104 in, the chain $193, because two rolls had
taken in $640).

Metrics and history come from the first enabled module whose broker tool answers (meic's does). A
failure to get either is recorded in the snapshot, never fatal: the evaluation still runs every rule
that needs only prices, and says what was unavailable.

Version 3 (2026-10-18) adds what a portfolio reading needs (portfolio-guidance-plan (archived)): each
underlying's beta and three-month correlation to SPY as the broker states them -- the beta the broker's
own beta-weighted delta uses, so the two can agree -- and the benchmark's metrics whether or not it is
held, since a beta-weighted delta is priced in its units. The account's kind (margin or cash, IRA or
not) rides on `positions`, from the broker's account record.

Version 4 adds each underlying's implied volatility index and 30-day historical volatility, kept in
the broker's own units and named for them (`iv_index` is a decimal, 0.196; `hv_30_day_pct` a
percentage, 10.45). SPY's are what a day's expected move is read against.

Version 5 adds the hedge chain: one expiry of XSP, quoted, for manage to size a beta-weighted-delta
hedge from. XSP because it is European and cash-settled (no early assignment, no shares delivered,
allowed in an IRA as a defined-risk spread) and a tenth of SPX, so a small account can size it. The
expiry is the standard monthly 28-63 days out, preferring 45-60 -- the suite's premium-selling cycle --
and the window is HEDGE_STRIKES strikes either side of spot, wide enough to reach a 15-delta strike.
Its metrics are quoted every day with the benchmark's.

Version 6 quotes VIX every day too: the buying-power band rises with it.

Version 7 carries the income reading: the newest `screener-greeks/income/<date>.json` (written by
`fetch_screener_greeks.py income` the previous afternoon; never a `.trial` file), at most
INCOME_MAX_AGE_DAYS old, which manage sizes candidate trades from. A file read, not a broker call, so
the snapshot stays the record of everything an evaluation was judged on.

Version 8 fills an earnings report's time of day where the broker leaves it blank, from the timings
file `scripts/fetch_earnings_times.py` records (`market-report/earnings/times/`: Nasdaq's public
calendar, or Yahoo's for a date Nasdaq did not answer), for the same report date only and in the
broker's own spelling (`BTO` / `AMC`), marked with that date's `earnings_time_source` ("nasdaq" or
"yahoo"). An earnings trade closes on its report's day when that is before
the open and the day after otherwise, and on 2026-10-18 the broker timed none of RTX, NFLX and CLF:
CLF and RTX report before the open, so without this both would have been held a day past the call.

Version 9 carries the broker's own greeks for every option leg held (`broker_greeks`, keyed by the
leg's symbol, per share as the feed states them): the stream cache's where it holds them fresh, the
feed's for the rest through the broker tool's read-only `get_greeks`. manage prices every leg itself,
so these are not inputs to any verdict; they let each day's reading set its beta-weighted delta and
theta beside the same sums on the broker's model, which is the check the portfolio plan asks for
before the bands are trusted.

Version 10 carries the account's orders as the broker lists them for the day (`working_orders`,
through the broker tool's read-only `get_working_orders`): working ones and the day's filled or
cancelled ones alike, each slimmed to its id, status, underlying, type, price and legs, with every
account number left out. manage counts a call still being sold against shares as already written
(the wheel view reads it for its resting buy-to-close).

Version 11 carries `roll_chains`: for every expiry in which one underlying is short both a put and a
call (a short strangle or straddle, or anything holding one), that expiry's chain, quoted, ROLL_STRIKES
strikes either side of spot. manage rolls a tested strangle's untested short toward the money (the
tastylive strategy guide's defence), and needs a strike that is listed and a price that was quoted for
it, which the trade's own legs cannot supply. One read per such expiry; none when the account holds
none.

Version 12 carries `skate_bands`, the skate screen's range bands for the
names the account holds, so the wheel view can judge each short strike against today's band and
`reevaluate` still gets the same answer twice. A file read, not a broker call: the newest
`technicals/skate/<day>.json` on or before the session and at most SKATE_MAX_SESSIONS trading sessions
behind it, cut to the held names and to what manage reads (the band day's close; each row's side,
expiry and bands with their skate curves; the file's `offsets` and the settings that say what the
rates mean), since the whole file is ~2 MB. The band is copied as the file states it, at the band
day's close; manage moves it to today's price (`wheel._band`, band + today's spot - that close, as
`technicals.skate.shift_for` does), so a re-run with a different spot stays consistent. A missing,
stale or unreadable file is `skate_bands: null` with `skate_bands_error` saying why, never fatal.

Version 13 carries `underlying_history` for each name holding a long call: the underlying's close on
every day the history shows that call bought to open, and its dividends and splits around those days,
read-only from the technicals history store (`technicals/history.db`, Dolt's raw daily bars for every
tradable name from 2015, topped up daily). Not the end-of-day store `eod.db`: that holds only the
market report's names, and on 2026-10-19 52 of 458 tradable names had no bars there (IVV, FXI, BRK.B
among them), the reason the income stress reading moved to the history store too (#440).
manage's PMCC view solves the long's delta at entry from its opening fill
and that day's close, carrying the dividend yield (the dividends gone ex in the year before, over the
close), and today's from the same dividends over today's price. The store's raw dividend table is
used as Dolt states it, not reconciled with the broker's. A close the store does not hold yet (a long
bought today: bars land overnight) is simply absent, and manage says the delta at entry is unknown. A
missing or unreadable store is `underlying_history: null` with `underlying_history_error`.

Version 14 carries `roll_out_chains`: the expiries a short would be rolled OUT to. Until it, a PMCC's
roll candidates (manage's `pmcc.width` / `pmcc.assignment`) and the wheel's tested-short rolls
(`wheel.tested`) were priced only from what the snapshot happened to quote, in practice the income
reading's one cycle monthly and a strangle's own expiry; a roll to next week or the month after had
no price. Now each short a roll out in time starts from (`roll_out_anchors`: a covered call, a PMCC's
short, a short put on a name holding no long put, a put calendar's or diagonal's short, within
`max_short_days` of expiry) gets the next
`expiries` listed expiries after it -- before the long's expiry for a PMCC, within `max_days` of the
short's otherwise -- each read like `roll_chains` (`_chain_slice`: quotes and the broker's greeks,
ROLL_STRIKES strikes a side) but centred on the short's strike, where a roll's strikes start, and kept
to the short's right. The listing comes from the streamer's `stream_expirations` where it holds the
name (the broker tool answers a listing from the cache's nearest expiry alone when it holds that), the
broker's otherwise. The step is capped (`manage.roll_out` in the orchestrator config: `max_calls`
reads, `max_seconds`), and what the cap cuts is listed in `skipped`; a failed read is an entry with
`error`, never fatal. A snapshot without the field is read exactly as before.

Version 16 (2026-11-03) carries `live_known_orders`: every live loop's published order ids
(`core.execution.read_known_orders`, the files each loop's orphan sweep writes), so manage can tell a
loop's 0DTE fill from a hand-placed one by the loops' own belief, and a re-evaluation of the session
gets the same answer. A local file read, never the broker. A folder that cannot be listed is
`live_known_orders_error`; a snapshot without the field has no hand 0DTE view.

Version 17 (2026-11-06) carries `time_spreads`: the session's own time-spread reading
(scripts/fetch_time_spreads.py), the shortlist's quoted chains manage
builds calendars and diagonals from. A local file read, never the broker; only today's file counts, and
its absence is the reading's `error`. A snapshot without the field has no time-spread rows.

Version 18 (2026-11-06) carries `spot_vol_history`: Cboe's daily SPX and VIX closes on or before the
session (`market-files/cboe`, scripts/fetch_market_files.py), the days both list, so manage's risk
matrix can move IV with the market as VIX has moved over windows like the one it models. A local file
read; a missing or unreadable file is `spot_vol_history: null` with `spot_vol_history_error`, and the
matrix then has no realistic row. A snapshot without the field is read exactly as before.

Version 19 reads every broker login (`broker.logins`). The top-level `transactions`,
`account_transactions` and `working_orders` stay the broker tool's default account's, which
`history_account` names by its account key (`<login>-<last4>`; null when no evaluated account can
be said to be it, as when nothing is designated and the main login holds several). Each `managed`
account (on a login flagged `manage`) reads its own three from its own login by its last 4 into
`accounts_history[<account_key>]`, so manage judges every account on its own history and never on
another's. A snapshot without the two fields is read as before: the designated account, or the only
one, owns the top-level history.

Version 20 carries `cost_call`: for each name holding shares and no short call, every standard
monthly 28-63 days out with its calls quoted 40 strikes either side of the name's price
(`cost_call_chains`; the listing from the streamer's cache where it holds the name, the broker's
otherwise), and `quotes`, the stream cache's fresh quote for each call read. manage's cost-strike
reading (`attention.cost_call`) picks the expiry and the strike from it; the minute re-mark replaces
`quotes` with the cache's newer ones. The step is capped (`manage.cost_call`: `max_calls`,
`max_seconds`) and what the cap cuts is in `skipped`; a failed read is recorded on its name, never
fatal. A snapshot without the field has no cost-strike reading.

Version 22 carries `live_ledger_positions`: per live loop (`meic`, `meic.<login>`, `flies`, `bwb`,
`ladder`, `ladder.<login>`, `earnings`), every position its live ledger has recorded, each with its key,
arm, session and the broker order ids it placed with each one's role (`entry`, `completion`, `addon`, `close`,
`stop`).
Earnings' block joins its live loop's ledger to the hand orders from before v0.12.0.
manage's trade record tells a loop's trade from a hand trade by these, and groups a loop's fills by the
loop's own position. Local files read with `connect_ro`, never the broker; a missing ledger is no
positions, an unreadable one is that loop's `error`. It also carries `entry_closes`: each name's close
(history store) on each day a put was sold to open on it in any account, which the trade record sizes a
naked put's Reg T requirement at. A snapshot without the fields is read as before.

Version 23 carries `order_history`, for the history account and in each `accounts_history` entry: every order
the account changed since the last session manage recorded that account's (`order_history_from`: its store's
`read_through`, less ORDER_HISTORY_OVERLAP_DAYS), finished ones included, with the times, the trigger, the
linked-order id and the order it replaced. manage records from it what was done with each closing order on a
hand trade, wherever it was entered. Read through the broker tool's read-only `get_order_history`; no account
number or user name is in it. A failed read is `order_history_error`, and the next starts from the same day.
"""

from __future__ import annotations

import json
import subprocess
import time
from datetime import date, timedelta
from typing import Any

from cherrypick.core import calendar, clock, streamcache
from cherrypick.core import execution as _execution
from cherrypick.core.db import connect_ro

from . import config as cfgmod
from . import doctor
from . import positions as positions_mod
from .util import first_json, read_json

SNAPSHOT_VERSION = 23
# Greeks move far more slowly than a bid; the cache's are used up to this old, the feed's otherwise.
GREEKS_MAX_AGE_SECONDS = 900.0
# Monday reads Friday's afternoon reading; anything older is a stale book of quotes.
INCOME_MAX_AGE_DAYS = 4
# The timings file is fetched nightly a month ahead; a week-old one still knows this week's reports.
EARNINGS_TIMES_MAX_AGE_DAYS = 7
# The timings file's spelling to the broker's, which manage reads.
EARNINGS_TIME_SPELLING = {"bmo": "BTO", "amc": "AMC"}
# What a beta-weighted delta is stated in. The broker's betas are against SPY, so this is not a free
# choice: a different benchmark would need betas the broker does not supply.
BENCHMARK = "SPY"
# What the buying-power band is scaled by.
VOLATILITY_INDEX = "VIX"
# The instrument a delta hedge is sized in, and the slice of its chain the snapshot carries.
HEDGE_ROOT = "XSP"
HEDGE_DTE = (28, 63)
HEDGE_PREFER_MIN_DTE = 45
# The standard monthlies read for the cost-strike call: the widest window manage's `attention.cost_call`
# may use (its fallback stops at the far end).
COST_CALL_DTE = (28, 63)
# XSP lists 1-point strikes near the money; 60 a side reaches past the 15-delta strike at 45 days.
HEDGE_STRIKES = 60
# Strikes either side of spot a short strangle's expiry is quoted at: an untested short rolls toward
# the money, so the window is centred there, and 40 a side reaches a 30-delta strike on a $1 ladder.
ROLL_STRIKES = 40
# The streamer's listing of a name's expirations is used up to this old (it is refetched with the
# chain); past it, or for a name the streamer does not carry, the broker is asked.
LISTING_MAX_AGE_SECONDS = 3 * 86400
# How far back a chain is rebuilt. A LEAPS-backed position can roll for a year; anything older than
# this is reported as an incomplete chain rather than guessed.
HISTORY_DAYS = 400
# The account-wide read goes back before any account this suite trades could have opened, so manage's
# ledger sees every trade (2026-11-04; it read HISTORY_DAYS before). The broker reads every page since
# core's fix the same day; the account's history was about 0.9 MB at six months.
ACCOUNT_HISTORY_FROM = "2000-01-01"
# How far back the first read of the order history goes, and how many days each later one reads again, for an
# order the broker was late to update.
ORDER_HISTORY_FIRST_DAYS = 45
ORDER_HISTORY_OVERLAP_DAYS = 3
# The band file is built at 06:45 ET from the previous session's bars, so it is normally one session
# behind; two is one missed build, three two. Past that the range under the band is a week old and its
# weekly expiries have begun to roll off, so the wheel check says it has no band rather than use it.
SKATE_MAX_SESSIONS = 3
# What the snapshot copies of a band file: per row, and per band within a row (the skate curves are
# what the rate at a strike is read from, on the file's `offsets`), and the settings that say what
# the rates mean (`recent` is the last `recent_years` from `history_from`; `soft` the screen's marks).
SKATE_ROW_KEEP = ("side", "expiry", "days", "sessions")
SKATE_BAND_KEEP = ("haircut", "band", "n", "n_recent", "skate", "skate_recent")
SKATE_CONFIG_KEEP = ("history_from", "recent_years", "soft")


def _metric(entry: dict[str, Any]) -> dict[str, Any]:
    earnings = entry.get("earnings") if isinstance(entry.get("earnings"), dict) else {}
    return {
        "last": entry.get("last"),
        "earnings_date": earnings.get("expected_report_date"),
        "earnings_time": earnings.get("time_of_day"),
        "ex_dividend_date": entry.get("dividend_ex_date"),
        "dividend_rate_per_share": entry.get("dividend_rate_per_share"),
        "iv_rank": entry.get("implied_volatility_index_rank"),
        "beta": entry.get("beta"),
        "beta_updated_at": entry.get("beta_updated_at"),
        "corr_spy_3month": entry.get("corr_spy_3month"),
        "iv_index": entry.get("implied_volatility_index"),
        "hv_30_day_pct": entry.get("historical_volatility_30_day"),
    }


def _first_answer(
    cfg: dict[str, Any], prefer: str | None, argv: list[str], timeout: int = 35, login: str | None = None
) -> tuple[dict, str | None]:
    """The first enabled module whose broker tool answers `argv` ok, or the last error. `login` names
    an extra broker login (`--login`); None or `main` leaves the argv as it always was."""
    modules = cfgmod.enabled_modules(cfg)
    order = [m for m in ([prefer] if prefer else []) + ["meic", *modules] if m in modules]
    last_error = "no enabled module with a broker tool"
    for name in dict.fromkeys(order):
        mcfg = modules[name]
        try:
            run = doctor._run(
                cfgmod.module_root(mcfg, name),
                [*cfgmod.broker_tool(mcfg, name), *cfgmod.login_argv(login), *argv],
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            # A slow broker read is a missing piece of the snapshot, never the end of it: until
            # 2026-10-18 one timed-out metrics call took the whole evaluation down with it.
            last_error = f"{name}: {argv[0]} timed out after {timeout}s"
            continue
        payload = first_json(run.stdout)
        if payload.get("ok"):
            return payload, None
        last_error = f"{name}: {payload.get('error') or f'no answer to {argv[0]}'}"
    return {}, last_error


def market_metrics(
    cfg: dict[str, Any], symbols: list[str], prefer: str | None = None
) -> tuple[dict, str | None]:
    """{symbol: metrics} for `symbols`, and an error string when no broker tool could supply them."""
    if not symbols:
        return {}, None
    payload, error = _first_answer(cfg, prefer, ["get_market_overview", "--symbols", *symbols])
    out = {}
    for entry in payload.get("metrics") or []:
        if isinstance(entry, dict) and entry.get("symbol"):
            out[str(entry["symbol"]).upper()] = _metric(entry)
    return out, error


def _which(suffix: str | None) -> list[str]:
    """The argv that picks one account by its last 4 (`--account_suffix`); nothing for the broker
    tool's default account."""
    return ["--account_suffix", str(suffix)[-4:]] if suffix else []


def transactions(
    cfg: dict[str, Any],
    symbols: list[str],
    prefer: str | None = None,
    *,
    login: str | None = None,
    suffix: str | None = None,
) -> tuple[dict, str | None]:
    """{underlying: [trade history rows]} reaching back HISTORY_DAYS, so manage can rebuild each
    position's order chain (its opening order and every roll); an error string when unavailable.
    `login` and `suffix` read another account's (default: the broker tool's default account)."""
    if not symbols:
        return {}, None
    since = (date.today() - timedelta(days=HISTORY_DAYS)).isoformat()
    payload, error = _first_answer(
        cfg,
        prefer,
        ["get_transactions", "--underlyings", *symbols, "--since", since, *_which(suffix)],
        timeout=180,
        login=login,
    )
    return payload.get("transactions") or {}, error


def account_transactions(
    cfg: dict[str, Any], prefer: str | None = None, *, login: str | None = None, suffix: str | None = None
) -> tuple[list, str | None]:
    """The whole account's trade history since it opened (`ACCOUNT_HISTORY_FROM`), closed names
    included, for manage's premium pace (v15) and its ledger (each name's earnings over every window,
    ALL included): what was collected and kept on trades no longer held, which the per-underlying read
    cannot see. One list; an error string when unavailable."""
    payload, error = _first_answer(
        cfg,
        prefer,
        ["get_transactions", "--account_wide", "--since", ACCOUNT_HISTORY_FROM, *_which(suffix)],
        timeout=180,
        login=login,
    )
    rows = payload.get("account")
    if error is None and not isinstance(rows, list):
        return [], "the broker tool answered without an account-wide list"
    return rows or [], error


def _option_symbols(positions: dict[str, Any]) -> dict[str, str]:
    """{leg symbol: streamer symbol} for every option leg held, in every account."""
    out: dict[str, str] = {}
    for account in positions.get("accounts") or []:
        for u in account.get("underlyings") or []:
            for leg in u.get("legs") or []:
                occ = str(leg.get("symbol") or "")
                if leg.get("right") in ("C", "P") and occ:
                    out[occ] = streamcache.occ_to_streamer_symbol(occ) or occ.strip()
    return out


def _cached_greeks(streamer_syms: list[str]) -> dict[str, dict]:
    path = streamcache.cache_path()
    if not streamer_syms or not path.exists():
        return {}
    try:
        conn = connect_ro(path)
    except Exception:  # noqa: BLE001 -- an unreadable cache means ask the feed instead
        return {}
    try:
        return streamcache.greeks_for(
            conn, streamer_syms, now_ts=time.time(), max_age_seconds=GREEKS_MAX_AGE_SECONDS
        )
    finally:
        conn.close()


def broker_greeks(
    cfg: dict[str, Any], positions: dict[str, Any], prefer: str | None = None
) -> tuple[dict[str, dict], str | None]:
    """{leg symbol: the broker's per-share greeks} for every option leg held, cache first, feed second;
    and an error string when the feed was needed and could not answer. A leg neither has is absent."""
    wanted = _option_symbols(positions)
    unique = sorted(set(wanted.values()))
    found = {sym: dict(g, source="cache") for sym, g in _cached_greeks(unique).items()}
    missing = [s for s in unique if s not in found]
    error = None
    if missing:
        payload, error = _first_answer(cfg, prefer, ["get_greeks", "--symbols", *missing], timeout=60)
        for sym, g in (payload.get("greeks") or {}).items():
            found[sym] = dict(g, source="feed")
    keep = ("delta", "gamma", "theta", "vega", "iv", "source")
    return (
        {occ: {k: found[s].get(k) for k in keep} for occ, s in wanted.items() if s in found},
        error,
    )


# The broker's reply also carries the account number, the user's name and id: none of them is kept.
ORDER_KEEP = ("id", "status", "underlying_symbol", "order_type", "time_in_force", "price", "size")
LEG_KEEP = ("symbol", "instrument_type", "action", "quantity", "remaining_quantity")


def _slim_order(order: dict[str, Any]) -> dict[str, Any]:
    """An order without its account number or fills: what manage reads, nothing else."""
    out = {k: order.get(k) for k in ORDER_KEEP}
    out["legs"] = [
        {k: leg.get(k) for k in LEG_KEEP} for leg in order.get("legs") or [] if isinstance(leg, dict)
    ]
    return out


def working_orders(
    cfg: dict[str, Any], prefer: str | None = None, *, login: str | None = None, suffix: str | None = None
) -> tuple[list[dict], str | None]:
    """The day's orders on the account, slimmed (`_slim_order`), and an error string when unavailable."""
    payload, error = _first_answer(cfg, prefer, ["get_working_orders", *_which(suffix)], login=login)
    return [_slim_order(o) for o in payload.get("orders") or [] if isinstance(o, dict)], error


def order_history_from(session: date, account: str | None, path=None) -> str:
    """The day one account's order history is read from: a few days before the last session manage recorded
    it, or ORDER_HISTORY_FIRST_DAYS back when it has recorded none or its store cannot be read. Each account
    has its own, so one that could not be read for a while is caught up whatever the others did."""
    from cherrypick.core import home

    path = home.data_dir("manage", env="MANAGE_DATA_DIR") / "exit-orders.json" if path is None else path
    try:
        through = date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["read_through"][account])
    except (OSError, ValueError, KeyError, TypeError):
        return (session - timedelta(days=ORDER_HISTORY_FIRST_DAYS)).isoformat()
    return (through - timedelta(days=ORDER_HISTORY_OVERLAP_DAYS)).isoformat()


def order_history(
    cfg: dict[str, Any],
    since: str,
    prefer: str | None = None,
    *,
    login: str | None = None,
    suffix: str | None = None,
) -> tuple[list[dict] | None, str | None]:
    """Every order the account changed since `since` (v23); None with an error when it could not be read,
    never an empty list, which would say nothing was done."""
    payload, error = _first_answer(
        cfg, prefer, ["get_order_history", "--since", since, *_which(suffix)], timeout=60, login=login
    )
    rows = payload.get("orders")
    if error is None and not isinstance(rows, list):
        return None, "the broker tool answered without an order list"
    return (None, error) if error else (rows, None)


def history_account_key(entries: list[dict[str, Any]]) -> str | None:
    """The account the snapshot's top-level history belongs to: the broker tool's default, which is
    the designated account, or the main login's only account. None when neither: the tool would read
    the login's first account, which no evaluated account can be said to be -- so no account claims
    that history, as before named logins (`designated or n_accounts == 1`)."""
    main = [e for e in entries if (e.get("login") or "main") == "main"]
    designated = [e for e in main if e.get("designated")]
    if designated:
        return designated[0].get("account_key")
    return main[0].get("account_key") if len(main) == 1 else None


def evaluated_elsewhere(entries: list[dict[str, Any]], history_key: str | None) -> list[dict[str, Any]]:
    """The accounts manage evaluates beyond the history account: each `managed` one (on a login
    flagged `manage`) that was read without error."""
    return [
        e
        for e in entries
        if e.get("role") == "managed" and e.get("account_key") != history_key and not e.get("error")
    ]


def account_histories(
    cfg: dict[str, Any], entries: list[dict[str, Any]], prefer: str | None, session: date
) -> dict[str, dict[str, Any]]:
    """{account_key: its own trade history, account-wide history, day's orders and order history} for each
    account in `entries`, read from its own login by its last 4. One account's failed read is that account's
    error, never another's. Read-only, like every call here."""
    out: dict[str, dict[str, Any]] = {}
    for e in entries:
        login = e.get("login") or "main"
        suffix = str(e.get("account") or "")[-4:]
        symbols = sorted(
            {str(u.get("underlying")).upper() for u in e.get("underlyings") or [] if u.get("underlying")}
        )
        tx, tx_error = transactions(cfg, symbols, prefer, login=login, suffix=suffix)
        acct, acct_error = account_transactions(cfg, prefer, login=login, suffix=suffix)
        orders, orders_error = working_orders(cfg, prefer, login=login, suffix=suffix)
        since = order_history_from(session, e["account_key"])
        past, past_error = order_history(cfg, since, prefer, login=login, suffix=suffix)
        out[e["account_key"]] = {
            "transactions": tx,
            "transactions_error": tx_error,
            "account_transactions": acct,
            "account_transactions_error": acct_error,
            "working_orders": orders,
            "working_orders_error": orders_error,
            "order_history": past,
            "order_history_error": past_error,
        }
    return out


def _merged_history(history: dict[str, list], others: dict[str, dict[str, Any]]) -> dict[str, list]:
    """Every account's per-underlying rows in one map, for the readings keyed by name alone (which
    names hold a long call and when it was bought: `underlying_history`)."""
    merged = {k: list(v) for k, v in history.items()}
    for own in others.values():
        for sym, rows in (own.get("transactions") or {}).items():
            merged.setdefault(sym, []).extend(rows or [])
    return merged


def pick_hedge_expiry(listing: dict[str, list[dict]], session: date) -> str | None:
    """The standard monthly 28-63 days out, preferring 45-60 and then the nearest to 45; a weekly
    only when no monthly falls in the window."""
    lo, hi = HEDGE_DTE
    found = []
    for exp, rows in listing.items():
        try:
            dte = (date.fromisoformat(exp) - session).days
        except ValueError:
            continue
        if lo <= dte <= hi:
            monthly = any(
                str(r.get("expiration_type")) in ("Regular", "ExpirationType.REGULAR") for r in rows
            )
            found.append((not monthly, dte < HEDGE_PREFER_MIN_DTE, abs(dte - HEDGE_PREFER_MIN_DTE), exp))
    return min(found)[-1] if found else None


def _option_row(row: dict[str, Any]) -> dict[str, Any] | None:
    right = str(row.get("option_type") or "")
    right = (
        "C" if right.endswith(("C", "CALL", "Call")) else "P" if right.endswith(("P", "PUT", "Put")) else None
    )
    if right is None or row.get("strike_price") is None:
        return None
    return {
        "symbol": row.get("symbol"),
        "strike": float(row["strike_price"]),
        "right": right,
        "bid": row.get("bid"),
        "ask": row.get("ask"),
        "mid": row.get("mid"),
        # The broker's own greeks, kept for comparison; manage prices from the mid.
        "broker_delta": row.get("delta"),
        "broker_iv": row.get("iv"),
    }


def hedge_chain(cfg: dict[str, Any], spot: float | None, session: date, prefer: str | None) -> dict[str, Any]:
    """One quoted expiry of HEDGE_ROOT around `spot`, or a record of why there is none. Two reads:
    the expiry listing, then the slice with quotes and greeks."""
    out: dict[str, Any] = {"root": HEDGE_ROOT, "expiration": None, "options": [], "error": None}
    if not spot:
        out["error"] = f"no {HEDGE_ROOT} price to centre the chain on"
        return out
    listing, error = _first_answer(
        cfg, prefer, ["get_option_chain", "--symbol", HEDGE_ROOT, "--strike_count", "0"]
    )
    expiry = pick_hedge_expiry(listing.get("chain") or {}, session)
    if expiry is None:
        out["error"] = error or f"no {HEDGE_ROOT} expiry {HEDGE_DTE[0]}-{HEDGE_DTE[1]} days out"
        return out
    argv = [
        "get_option_chain",
        "--symbol",
        HEDGE_ROOT,
        "--expiration",
        expiry,
        "--include_quotes",
        "--include_greeks",
        "--strike_count",
        str(HEDGE_STRIKES),
        "--around_price",
        str(spot),
    ]
    payload, error = _first_answer(cfg, prefer, argv, timeout=60)
    rows = (payload.get("chain") or {}).get(expiry) or []
    first = rows[0] if rows else {}
    out.update(
        {
            "expiration": expiry,
            "dte": (date.fromisoformat(expiry) - session).days,
            "spot": spot,
            "settlement_type": first.get("settlement_type"),
            "exercise_style": first.get("exercise_style"),
            "quotes_complete": payload.get("quotes_complete"),
            "options": [o for o in (_option_row(r) for r in rows) if o is not None],
            "error": error,
        }
    )
    return out


def short_pairs(positions: dict[str, Any]) -> list[tuple[str, str]]:
    """(underlying, expiry) for every expiry in which one underlying is short both a put and a call."""
    out: set[tuple[str, str]] = set()
    for account in positions.get("accounts") or []:
        for u in account.get("underlyings") or []:
            short_rights: dict[str, set[str]] = {}
            for leg in u.get("legs") or []:
                try:
                    qty = float(leg.get("quantity") or 0)
                except (TypeError, ValueError):
                    continue
                if leg.get("right") in ("C", "P") and qty < 0 and leg.get("expiration"):
                    short_rights.setdefault(str(leg["expiration"])[:10], set()).add(leg["right"])
            for exp, rights in short_rights.items():
                if rights == {"C", "P"} and u.get("underlying"):
                    out.add((str(u["underlying"]).upper(), exp))
    return sorted(out)


def _chain_slice(
    cfg: dict[str, Any], prefer: str | None, underlying: str, expiry: str, centre: float
) -> tuple[list[dict], Any, str | None]:
    """One expiry of `underlying`, quoted with the broker's greeks, ROLL_STRIKES strikes either side of
    `centre`: (option rows, the tool's quotes_complete, an error string or None). One read."""
    argv = [
        "get_option_chain",
        "--symbol",
        underlying,
        "--expiration",
        expiry,
        "--include_quotes",
        "--include_greeks",
        "--strike_count",
        str(ROLL_STRIKES),
        "--around_price",
        str(centre),
    ]
    payload, error = _first_answer(cfg, prefer, argv, timeout=60)
    rows = (payload.get("chain") or {}).get(expiry) or []
    options = [o for o in (_option_row(r) for r in rows) if o is not None]
    return options, payload.get("quotes_complete"), error


def roll_chains(
    cfg: dict[str, Any], positions: dict[str, Any], metrics: dict[str, dict], prefer: str | None
) -> dict[str, dict[str, Any]]:
    """{"<UNDERLYING>|<expiry>": that expiry's quoted chain around spot} for every `short_pairs` entry,
    each with `error` saying why it is empty when it is."""
    out: dict[str, dict[str, Any]] = {}
    for underlying, expiry in short_pairs(positions):
        spot = (metrics.get(underlying) or {}).get("last")
        entry: dict[str, Any] = {"underlying": underlying, "expiration": expiry, "spot": spot, "options": []}
        if not spot:
            out[f"{underlying}|{expiry}"] = {
                **entry,
                "error": f"no {underlying} price to centre the chain on",
            }
            continue
        options, complete, error = _chain_slice(cfg, prefer, underlying, expiry, spot)
        out[f"{underlying}|{expiry}"] = {
            **entry,
            "quotes_complete": complete,
            "options": options,
            "error": error or (None if options else f"no quoted {underlying} strikes for {expiry}"),
        }
    return out


def _qty(leg: dict[str, Any]) -> float:
    try:
        return float(leg.get("quantity") or 0)
    except (TypeError, ValueError):
        return 0.0


def roll_out_anchors(positions: dict[str, Any], session: date, max_short_days: int) -> list[dict[str, Any]]:
    """The shorts a roll out in time starts from, nearest expiry first: each short call covered by
    shares (a covered call) or by the name's one long call expiring later (a PMCC's shape: one long
    and one short call of the same size, the short first), and each short put on a name holding no long
    put (a short put; a put spread's short is rolled with its wing), and the short of a put time
    spread (one long and one short put of the same size, the short first: a put calendar or
    diagonal). Only shorts within `max_short_days` of expiry: one further out is not rolled yet. A
    PMCC's anchor, and a put time spread's, carries the long's expiry, which its rolls must stay
    before."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, float]] = set()
    for account in positions.get("accounts") or []:
        for u in account.get("underlyings") or []:
            name = str(u.get("underlying") or "").upper()
            legs = [leg for leg in u.get("legs") or [] if _qty(leg)]
            options = [leg for leg in legs if leg.get("right") in ("C", "P") and leg.get("expiration")]
            shares = sum(_qty(leg) for leg in legs if leg.get("right") not in ("C", "P"))
            calls = [leg for leg in options if leg["right"] == "C"]
            long_calls = [leg for leg in calls if _qty(leg) > 0]
            short_calls = [leg for leg in calls if _qty(leg) < 0]
            short_puts = [leg for leg in options if leg["right"] == "P" and _qty(leg) < 0]
            long_puts = [leg for leg in options if leg["right"] == "P" and _qty(leg) > 0]
            picked: list[tuple[dict, str | None]] = []
            written = -sum(_qty(leg) for leg in short_calls)
            if short_calls and not long_calls and shares >= 100 * written - 1e-9:
                picked += [(leg, None) for leg in short_calls]
            elif len(long_calls) == 1 and len(short_calls) == 1:
                lo, sh = long_calls[0], short_calls[0]
                lexp, sexp = str(lo["expiration"])[:10], str(sh["expiration"])[:10]
                if abs(_qty(lo) + _qty(sh)) < 1e-9 and sexp < lexp:
                    picked.append((sh, lexp))
            if short_puts and not long_puts:
                picked += [(leg, None) for leg in short_puts]
            elif len(long_puts) == 1 and len(short_puts) == 1:
                lo, sh = long_puts[0], short_puts[0]
                lexp, sexp = str(lo["expiration"])[:10], str(sh["expiration"])[:10]
                if abs(_qty(lo) + _qty(sh)) < 1e-9 and sexp < lexp:
                    picked.append((sh, lexp))
            for leg, before in picked:
                exp = str(leg["expiration"])[:10]
                try:
                    days = (date.fromisoformat(exp) - session).days
                    strike = float(leg["strike"])
                except (KeyError, TypeError, ValueError):
                    continue
                key = (name, leg["right"], exp, strike)
                if not 0 <= days <= max_short_days or key in seen:
                    continue
                seen.add(key)
                out.append(
                    {
                        "underlying": name,
                        "right": leg["right"],
                        "expiration": exp,
                        "strike": strike,
                        "before": before,
                    }
                )
    return sorted(out, key=lambda a: (a["expiration"], a["underlying"], a["right"], a["strike"]))


def _cached_listing(underlying: str) -> list[str]:
    """The expirations the streamer last listed for `underlying`, when it did so within
    LISTING_MAX_AGE_SECONDS; empty otherwise. A file read, so a name the streamer carries costs no
    listing call."""
    path = streamcache.cache_path()
    if not path.exists():
        return []
    try:
        conn = connect_ro(path)
    except Exception:  # noqa: BLE001 -- an unreadable cache means ask the broker instead
        return []
    try:
        listed, fetched_at = streamcache.listed_expirations(conn, underlying)
    except Exception:  # noqa: BLE001
        return []
    finally:
        conn.close()
    if not listed or fetched_at is None or time.time() - float(fetched_at) > LISTING_MAX_AGE_SECONDS:
        return []
    return listed


def _broker_listing(cfg: dict[str, Any], prefer: str | None, underlying: str) -> tuple[list[str], str | None]:
    """The broker's listed expirations for `underlying`, through the tool's chain read with no quotes.
    The tool answers a listing from the stream cache's nearest expiry when it holds one, which is why
    `_cached_listing` is read first."""
    payload, error = _first_answer(
        cfg, prefer, ["get_option_chain", "--symbol", underlying, "--strike_count", "0"]
    )
    return sorted(str(e)[:10] for e in (payload.get("chain") or {})), error


def roll_out_chains(
    cfg: dict[str, Any],
    positions: dict[str, Any],
    session: date,
    prefer: str | None,
    settings: dict[str, int],
) -> dict[str, Any]:
    """For each `roll_out_anchors` short, the next `expiries` listed expiries after it (before a PMCC's
    long; within `max_days` of the short otherwise), each quoted ROLL_STRIKES strikes either side of
    the short's strike and kept to the short's right. One listing per name (none when the stream cache
    lists it) and one read per expiry, at most `max_calls` reads in `max_seconds`; what that cuts is in
    `skipped`. A failed read is recorded on its entry, never fatal."""
    n, max_days = int(settings["expiries"]), int(settings["max_days"])
    max_calls, max_seconds = int(settings["max_calls"]), float(settings["max_seconds"])
    out: dict[str, Any] = {
        "expiries": n,
        "max_days": max_days,
        "max_calls": max_calls,
        "taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "anchors": [],
        "listings": {},
        "chains": {},
        "skipped": [],
        "calls": 0,
    }
    started = time.monotonic()
    listings: dict[str, list[str]] = {}

    def budget_left() -> str | None:
        if out["calls"] >= max_calls:
            return f"over the cap of {max_calls} broker reads"
        if time.monotonic() - started > max_seconds:
            return f"over the {max_seconds:g}s the step may take"
        return None

    for anchor in roll_out_anchors(positions, session, int(settings["max_short_days"])):
        name, right, sexp = anchor["underlying"], anchor["right"], anchor["expiration"]
        record = {**anchor, "wanted": [], "read": []}
        out["anchors"].append(record)
        if name not in listings:
            listed = _cached_listing(name)
            source, error = "stream cache", None
            if not listed:
                why = budget_left()
                if why:
                    out["skipped"].append({"underlying": name, "what": "listing", "why": why})
                    listings[name] = []
                    out["listings"][name] = {"source": None, "count": 0, "error": why}
                    record["why"] = why
                    continue
                out["calls"] += 1
                listed, error = _broker_listing(cfg, prefer, name)
                source = "broker"
            listings[name] = listed
            out["listings"][name] = {"source": source, "count": len(listed), "error": error}
        limit = anchor["before"]
        last = (date.fromisoformat(sexp) + timedelta(days=max_days)).isoformat()
        wanted = [e for e in listings[name] if e > sexp and (e < limit if limit else e <= last)][:n]
        record["wanted"] = wanted
        if not wanted:
            record["why"] = f"no listed expiry after {sexp}" + (
                f" and before the long's {limit}" if limit else f" within {max_days} days of it"
            )
        for expiry in wanted:
            key = f"{name}|{right}|{expiry}"
            if key in out["chains"]:
                record["read"].append(expiry)  # another short on the name wanted it first
                continue
            why = budget_left()
            if why:
                out["skipped"].append({"underlying": name, "right": right, "expiration": expiry, "why": why})
                continue
            out["calls"] += 1
            options, complete, error = _chain_slice(cfg, prefer, name, expiry, anchor["strike"])
            mine = [o for o in options if o["right"] == right]
            out["chains"][key] = {
                "underlying": name,
                "right": right,
                "expiration": expiry,
                "centre": anchor["strike"],
                "quotes_complete": complete,
                "options": mine,
                "error": error or (None if mine else f"no quoted {name} {right} strikes for {expiry}"),
            }
            record["read"].append(expiry)
    return out


def cost_call_names(positions: dict[str, Any], instances: set[str]) -> list[dict[str, Any]]:
    """The names a cost-strike call is read for, by name: each holding a round lot of shares and no
    short call (a name with one written is not waiting for its next leg), with the producer instance
    that quotes its account. A name two accounts hold is read once, for the first."""
    out: dict[str, dict[str, Any]] = {}
    for account in positions.get("accounts") or []:
        for u in account.get("underlyings") or []:
            name = str(u.get("underlying") or "").upper()
            legs = [leg for leg in u.get("legs") or [] if _qty(leg)]
            shares = sum(_qty(leg) for leg in legs if leg.get("right") not in ("C", "P"))
            short_calls = [leg for leg in legs if leg.get("right") == "C" and _qty(leg) < 0]
            if name and shares >= 100 and not short_calls and name not in out:
                out[name] = {"underlying": name, "instance": _account_instance(account, instances)}
    return [out[k] for k in sorted(out)]


def cost_call_chains(
    cfg: dict[str, Any],
    positions: dict[str, Any],
    metrics: dict[str, dict],
    session: date,
    prefer: str | None,
    settings: dict[str, int],
    instances: list[str] | None = None,
) -> dict[str, Any]:
    """For each `cost_call_names` name, every standard monthly COST_CALL_DTE days out, its calls quoted
    ROLL_STRIKES strikes either side of the name's price, for manage's cost-strike reading
    (`costcall.py`). The listing comes from the streamer where it holds the name, else the broker; one
    read per monthly, at most `max_calls` in `max_seconds`, what that cuts in `skipped`. A failed read is
    recorded on its name, never fatal. `quotes` is the stream cache's fresh quote for each call read."""
    lo, hi = COST_CALL_DTE
    out: dict[str, Any] = {
        "taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "dte": [lo, hi],
        # Strikes each side of the price a chain was read (`_chain_slice`): a chain full on the low side
        # may have cut off the strike a cost below it wants.
        "window_strikes": ROLL_STRIKES,
        "max_calls": int(settings["max_calls"]),
        "calls": 0,
        "names": {},
        "skipped": [],
        "quotes": {},
    }
    started = time.monotonic()

    def budget_left() -> str | None:
        if out["calls"] >= int(settings["max_calls"]):
            return f"over the cap of {settings['max_calls']} broker reads"
        if time.monotonic() - started > float(settings["max_seconds"]):
            return f"over the {settings['max_seconds']}s the step may take"
        return None

    instances = list(instances or [])
    for held in cost_call_names(positions, set(instances)):
        name = held["underlying"]
        entry: dict[str, Any] = {"instance": held["instance"], "chains": {}, "error": None}
        out["names"][name] = entry
        spot = (metrics.get(name) or {}).get("last")
        if not spot:
            entry["error"] = f"no {name} price to centre the chain on"
            continue
        listed = _cached_listing(name)
        if not listed:
            why = budget_left()
            if why:
                out["skipped"].append({"underlying": name, "what": "listing", "why": why})
                entry["error"] = why
                continue
            out["calls"] += 1
            listed, entry["error"] = _broker_listing(cfg, prefer, name)
        wanted = []
        for exp in listed:
            try:
                day = date.fromisoformat(exp)
            except ValueError:
                continue
            if lo <= (day - session).days <= hi and calendar.is_monthly_expiry(day):
                wanted.append(exp)
        if not wanted and not entry["error"]:
            entry["error"] = f"no standard monthly {lo}-{hi} days out is listed"
        for expiry in wanted:
            why = budget_left()
            if why:
                out["skipped"].append({"underlying": name, "expiration": expiry, "why": why})
                continue
            out["calls"] += 1
            options, complete, error = _chain_slice(cfg, prefer, name, expiry, float(spot))
            mine = [o for o in options if o["right"] == "C"]
            entry["chains"][expiry] = {
                "quotes_complete": complete,
                "options": mine,
                "error": error or (None if mine else f"no quoted {name} calls for {expiry}"),
            }
    try:
        out["quotes"] = cache_quotes({"stream_instances": list(instances), "cost_call": out})
    except Exception as exc:  # noqa: BLE001 -- an unreadable cache is no quotes; the chains still carry bids
        out["quotes_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


def newest_dated(folder, session: date) -> tuple[date, Any] | None:
    """The newest `YYYY-MM-DD.json` in `folder` dated on or before `session`, as (day, path), or None
    when there is none. Files that do not parse as a date (a `.trial` run) are never picked. Each
    caller applies its own age limit and words its own error."""
    days = []
    for f in folder.glob("????-??-??.json") if folder.is_dir() else []:
        try:
            d = date.fromisoformat(f.stem)
        except ValueError:
            continue
        if d <= session:
            days.append((d, f))
    return max(days) if days else None


def income_dir():
    from cherrypick.core import home

    return home.data_dir("market-report") / "screener-greeks" / "income"


def income_reading(session: date, folder=None) -> dict[str, Any]:
    """The newest income reading on or before `session` and at most INCOME_MAX_AGE_DAYS old, with
    `error` saying why there is none. A `.trial` file is a test run and is never read."""
    folder = income_dir() if folder is None else folder
    newest = newest_dated(folder, session)
    if newest is None:
        return {"error": "no income reading yet (fetch_screener_greeks.py income, 14:45 ET)"}
    day, path = newest
    if (session - day).days > INCOME_MAX_AGE_DAYS:
        return {"error": f"the newest income reading is from {day.isoformat()}, too old to size from"}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"error": f"{path.name} is unreadable: {exc}"[:200]}
    return {**doc, "error": None}


def time_spreads_dir():
    from cherrypick.core import home

    return home.data_dir("time-spreads")


def time_spreads_reading(session: date, folder=None) -> dict[str, Any]:
    """The session's own time-spread reading (scripts/fetch_time_spreads.py), with `error` saying why
    there is none. Only today's: its quotes size today's trades, and a day-old scan would offer a
    front week already a day shorter. A `.trial` file is never read."""
    folder = time_spreads_dir() if folder is None else folder
    path = folder / f"{session.isoformat()}.json"
    if not path.exists():
        return {"error": "no time-spread reading today (scripts/fetch_time_spreads.py, about 10:30 ET)"}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"error": f"{path.name} is unreadable: {exc}"[:200]}
    return {**doc, "error": None}


def cboe_dir():
    from cherrypick.core import home

    return home.data_dir("market-files") / "cboe"


def _cboe_closes(path) -> dict[str, float]:
    """One Cboe daily history file as {ISO date: close}: the last column is the close in both the
    index files (DATE,SPX) and the OHLC ones (DATE,OPEN,HIGH,LOW,CLOSE). A row that does not parse is
    skipped, as the header is."""
    out: dict[str, float] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split(",")]
        if len(cells) < 2:
            continue
        try:
            month, day, year = (int(x) for x in cells[0].split("/"))
            close = float(cells[-1])
        except ValueError:
            continue
        if close > 0:
            out[date(year, month, day).isoformat()] = close
    return out


def spot_vol_history(session: date, folder=None) -> tuple[dict[str, Any] | None, str | None]:
    """Cboe's SPX and VIX daily closes on or before `session`, on the days both list, oldest first, as
    `rows` of [date, spx, vix]; or None and why."""
    folder = cboe_dir() if folder is None else folder
    try:
        spx = _cboe_closes(folder / "SPX.csv")
        vix = _cboe_closes(folder / "VIX.csv")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"Cboe SPX/VIX history unreadable: {exc}"[:200]
    through = session.isoformat()
    days = sorted(d for d in spx.keys() & vix.keys() if d <= through)
    if not days:
        return None, "no Cboe SPX/VIX history (scripts/fetch_market_files.py)"
    return {"source": "cboe", "rows": [[d, spx[d], vix[d]] for d in days]}, None


def skate_dir():
    from cherrypick.core import home

    # technicals' own home for the band files (`technicals.paths.data_dir`), override included.
    return home.data_dir("technicals", env="TECHNICALS_DATA_DIR") / "skate"


def _slim_skate_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **{k: row.get(k) for k in SKATE_ROW_KEEP},
        "bands": {
            which: {k: (b or {}).get(k) for k in SKATE_BAND_KEEP}
            for which, b in (row.get("bands") or {}).items()
        },
    }


def skate_bands(session: date, symbols: list[str], folder=None) -> tuple[dict[str, Any] | None, str | None]:
    """The held names' entries from the newest skate band file on or before `session`, at most
    SKATE_MAX_SESSIONS trading sessions behind it, and an error string when there is none.

    Only `symbols` are copied, and of each only what manage reads: the band day's close, and each row's
    side, expiry and bands with their skate curves. With the file's `offsets` (the grid the curves are
    recorded on) that is enough to read the skate rate at any strike. A band file keys BRK.B where the
    broker says BRK/B; the copy is keyed by the broker's spelling, which is what the positions use."""
    from cherrypick.core import calendar as cal

    folder = skate_dir() if folder is None else folder
    newest = newest_dated(folder, session)
    if newest is None:
        return None, "no skate band file yet (python -m cherrypick.technicals skate, 06:45 ET)"
    day, path = newest
    behind = cal.trading_days_between(day, session)
    if behind > SKATE_MAX_SESSIONS:
        return None, (
            f"the newest skate band file is from {day.isoformat()}, {behind} sessions old; "
            f"bands older than {SKATE_MAX_SESSIONS} are not read"
        )
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{path.name} is unreadable: {exc}"[:200]
    names = doc.get("names") if isinstance(doc.get("names"), dict) else {}
    out: dict[str, dict] = {}
    for sym in symbols:
        entry = next(
            (names[s] for s in (sym, sym.replace("/", "."), sym.replace(".", "/")) if s in names), None
        )
        if isinstance(entry, dict):
            out[sym] = {
                "spot": entry.get("spot"),
                "rows": [_slim_skate_row(r) for r in entry.get("rows") or [] if isinstance(r, dict)],
            }
    cfg = doc.get("config") if isinstance(doc.get("config"), dict) else {}
    return {
        "day": doc.get("day") or day.isoformat(),
        "sessions_behind": behind,
        "offsets": doc.get("offsets"),
        "config": {k: cfg.get(k) for k in SKATE_CONFIG_KEEP},
        "names": out,
        "not_banded": [s for s in symbols if s not in out],
    }, None


def history_db():
    from cherrypick.core import home

    # technicals' history store (`technicals.paths.history_db`), override included.
    return home.data_dir("technicals", env="TECHNICALS_DATA_DIR") / "history.db"


def _store_spellings(name: str) -> tuple[str, ...]:
    """The broker's spelling first (BRK/B), then the store's (BRK.B), as `technicals.skate._spellings`."""
    return tuple(dict.fromkeys((name, name.replace("/", "."), name.replace(".", "/"))))


def _option_names(positions: dict[str, Any]) -> set[str]:
    """Every underlying holding an option leg, in every account."""
    return {
        str(u.get("underlying") or "").upper()
        for account in positions.get("accounts") or []
        for u in account.get("underlyings") or []
        if any(leg.get("right") in ("C", "P") for leg in u.get("legs") or [])
    } - {""}


def _long_call_openings(positions: dict[str, Any], history: dict[str, list]) -> dict[str, set[str]]:
    """{underlying: the days each long call held was bought to open}, from the trade history."""
    held: dict[str, set[str]] = {}
    for account in positions.get("accounts") or []:
        for u in account.get("underlyings") or []:
            for leg in u.get("legs") or []:
                if leg.get("right") == "C" and (leg.get("quantity") or 0) > 0:
                    sym = " ".join(str(leg.get("symbol") or "").split())
                    held.setdefault(str(u.get("underlying") or "").upper(), set()).add(sym)
    out: dict[str, set[str]] = {}
    for name, symbols in held.items():
        for row in history.get(name) or []:
            if (
                isinstance(row, dict)
                and row.get("action") == "Buy to Open"
                and " ".join(str(row.get("symbol") or "").split()) in symbols
                and str(row.get("executed_at") or "")[:10]
            ):
                out.setdefault(name, set()).add(str(row["executed_at"])[:10])
    return out


def underlying_history(
    session: date, positions: dict[str, Any], history: dict[str, list], db=None
) -> tuple[dict[str, Any] | None, str | None]:
    """For each name holding a long call: its close on each day a held long call was bought to open,
    its dividends from a year before the earliest of those days to the session, and its splits since
    that day, from the history store. Every other name holding an option gets its dividends of the
    last year and no closes (2026-11-04), so manage's payoff can carry each name's yield rather than
    assume none. Read-only; the store's own spelling (BRK.B) is tried after the broker's (BRK/B)."""
    from cherrypick.core.db import connect_ro

    wanted: dict[str, set[str]] = {name: set() for name in _option_names(positions)}
    wanted.update(_long_call_openings(positions, history))
    if not wanted:
        return {}, None
    path = history_db() if db is None else db
    if not path.exists():
        return None, f"no history store at {path.name} (python -m cherrypick.technicals history land)"
    try:
        conn = connect_ro(path)
    except Exception as exc:  # noqa: BLE001 -- a missing input, never a missing snapshot
        return None, f"{path.name} is unreadable: {exc}"[:200]
    out: dict[str, Any] = {}
    try:
        for name, days in sorted(wanted.items()):
            first = min(days) if days else session.isoformat()
            since = (date.fromisoformat(first) - timedelta(days=366)).isoformat()
            for store_sym in _store_spellings(name):
                closes = (
                    {
                        r["date"]: r["close"]
                        for r in conn.execute(
                            "SELECT date, close FROM bars WHERE symbol = ? AND date IN "
                            f"({','.join('?' * len(days))})",
                            (store_sym, *sorted(days)),
                        )
                        if r["close"] is not None
                    }
                    if days
                    else {}
                )
                through = conn.execute(
                    "SELECT MAX(date) FROM bars WHERE symbol = ?", (store_sym,)
                ).fetchone()[0]
                if through is None:
                    continue
                out[name] = {
                    "store_symbol": store_sym,
                    "through": through,
                    "closes": closes,
                    "dividends": [
                        [r["ex_date"], r["amount"]]
                        for r in conn.execute(
                            "SELECT ex_date, amount FROM dividends WHERE symbol = ? AND ex_date > ? "
                            "AND ex_date <= ? ORDER BY ex_date",
                            (store_sym, since, session.isoformat()),
                        )
                    ],
                    "splits": [
                        r["ex_date"]
                        for r in conn.execute(
                            "SELECT ex_date FROM splits WHERE symbol = ? AND ex_date > ? ORDER BY ex_date",
                            (store_sym, first),
                        )
                    ],
                }
                break
    except Exception as exc:  # noqa: BLE001
        return None, f"{path.name} could not be read: {exc}"[:200]
    finally:
        conn.close()
    return out, None


def earnings_times_dir():
    from cherrypick.core import home

    return home.data_dir("market-report") / "earnings" / "times"


def earnings_times(session: date, folder=None) -> dict[str, dict[str, tuple[str, str]]]:
    """{report date: {symbol: ("BTO" | "AMC", source)}} from the newest timings file on or before
    `session` and at most EARNINGS_TIMES_MAX_AGE_DAYS old, the source the date's (`sources`: Nasdaq's,
    or Yahoo's where Nasdaq did not answer; 'nasdaq' for a file without it); empty when there is none
    or it cannot be read."""
    folder = earnings_times_dir() if folder is None else folder
    newest = newest_dated(folder, session)
    if newest is None or (session - newest[0]).days > EARNINGS_TIMES_MAX_AGE_DAYS:
        return {}
    doc = read_json(newest[1])
    sources = doc.get("sources") or {}
    out: dict[str, dict[str, tuple[str, str]]] = {}
    for day, symbols in (doc.get("dates") or {}).items():
        source = str(sources.get(day) or "nasdaq")
        for symbol, when in (symbols or {}).items():
            spelled = EARNINGS_TIME_SPELLING.get(str(when or "").lower())
            if spelled:
                out.setdefault(day, {})[str(symbol).upper()] = (spelled, source)
    return out


def fill_earnings_times(metrics: dict[str, dict], times: dict[str, dict[str, tuple[str, str]]]) -> None:
    """Give each metric the broker left untimed the timings file's time for the SAME report date."""
    for symbol, m in metrics.items():
        if m.get("earnings_time") or not m.get("earnings_date"):
            continue
        got = (times.get(str(m["earnings_date"])[:10]) or {}).get(symbol)
        if got:
            m["earnings_time"], m["earnings_time_source"] = got


def ladder_ledger_path():
    """The ladder's live ledger, read here and never written (the ladder's `live_db.live_db_path`)."""
    from cherrypick.core import home

    return home.data_dir("ladder") / "live_trades.db"


def real_known_orders() -> tuple[dict[str, dict[str, Any]], str | None]:
    """The real loops' published order ids. A paper pair's are ids at another broker, and its publishing
    every minute would make a real loop that has gone quiet look fresh."""
    from cherrypick.core.auth import accountnames as _names

    known, error = _execution.read_known_orders()
    return {k: v for k, v in known.items() if not _names.is_paper_key(k)}, error


def ladder_lots(path=None) -> tuple[list[dict[str, Any]], str | None]:
    """The ladder's open live lots, each with the sell order working on it (`sell`, None when none is
    working), so manage shows the ladder's shares lot by lot: the broker's trade history cannot tell
    them apart. No ledger is no lots (the ladder never ran live); one that cannot be read is said."""
    path = ladder_ledger_path() if path is None else path
    try:
        if not path.exists():
            return [], None
        conn = connect_ro(path)
        try:
            rows = conn.execute(
                "SELECT position_id, symbol, quantity, buy_price, buy_time, target_price, account"
                " FROM ladder_positions WHERE status = 'open' ORDER BY buy_time, position_id"
            ).fetchall()
            sells = {
                r["lot_id"]: {"limit_price": r["limit_price"], "state": r["state"]}
                for r in conn.execute(
                    "SELECT lot_id, limit_price, state FROM ladder_orders"
                    " WHERE side = 'sell' AND final = 0 AND lot_id IS NOT NULL ORDER BY rowid"
                )
            }
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 -- a missing piece of the snapshot, never the end of it
        return [], f"the ladder's live ledger is unreadable: {type(exc).__name__}: {exc}"[:300]
    return [{**dict(r), "sell": sells.get(r["position_id"])} for r in rows], None


def _ladder_logins(data_dir) -> list[tuple[str, Any]]:
    """(login, ledger) for each further real account the ladder has a live ledger for, found by its folder
    as MEIC's are, so an account switched off while it holds is still read. A paper pair's is no real
    account's and is left out."""
    from cherrypick.core.auth import accountnames as _names

    base = data_dir("ladder")
    if not base.is_dir():
        return []
    return [
        (sub.name, sub / "live_trades.db")
        for sub in sorted(base.iterdir())
        if (sub / "live_trades.db").exists() and not _names.is_paper_key(f"ladder.{sub.name}")
    ]


def all_ladder_lots() -> tuple[list[dict[str, Any]], str | None]:
    """Every real ladder account's open lots, each with the `login` it is held on: `main`, then each
    further account's. A ledger that cannot be read is named in the error and leaves the others' lots."""
    from cherrypick.core import home

    out: list[dict[str, Any]] = []
    errors = []
    for login, path in [("main", ladder_ledger_path()), *_ladder_logins(home.data_dir)]:
        lots, error = ladder_lots(path)
        out += [{**lot, "login": login} for lot in lots]
        if error:
            errors.append(error if login == "main" else f"{login}: {error}")
    return out, "; ".join(errors) or None


def _short_put_openings(rows: list[dict[str, Any]]) -> dict[str, set[str]]:
    """{NAME: {ET day}}: each day a put was sold to open on a name, in one account's whole history."""
    from zoneinfo import ZoneInfo

    eastern = ZoneInfo("America/New_York")
    out: dict[str, set[str]] = {}
    for row in rows or []:
        sym = str(row.get("symbol") or "")
        if row.get("action") != "Sell to Open" or len(sym) < 15 or sym[-9] != "P":
            continue
        name = str(row.get("underlying_symbol") or sym[:6].strip())
        try:
            from datetime import datetime

            day = datetime.fromisoformat(str(row["executed_at"]).replace("Z", "+00:00")).astimezone(eastern)
        except (KeyError, ValueError):
            continue
        out.setdefault(name, set()).add(day.date().isoformat())
    return out


def entry_closes(
    histories: list[list[dict[str, Any]]], db=None
) -> tuple[dict[str, dict[str, float]] | None, str | None]:
    """{NAME: {day: close}}: the name's close on each day a put was sold to open on it, in any account's
    history, from the history store, so manage's trade record can size a naked put's Reg T requirement
    at entry. A day the store lacks is absent, never guessed. Read-only."""
    wanted: dict[str, set[str]] = {}
    for rows in histories:
        for name, days in _short_put_openings(rows).items():
            wanted.setdefault(name, set()).update(days)
    if not wanted:
        return {}, None
    path = history_db() if db is None else db
    if not path.exists():
        return None, f"no history store at {path.name} (python -m cherrypick.technicals history land)"
    try:
        conn = connect_ro(path)
    except Exception as exc:  # noqa: BLE001 -- a missing input, never a missing snapshot
        return None, f"{path.name} is unreadable: {exc}"[:200]
    out: dict[str, dict[str, float]] = {}
    try:
        for name, days in sorted(wanted.items()):
            for store_sym in _store_spellings(name):
                closes = {
                    r["date"]: r["close"]
                    for r in conn.execute(
                        "SELECT date, close FROM bars WHERE symbol = ? AND date IN "
                        f"({','.join('?' * len(days))})",
                        (store_sym, *sorted(days)),
                    )
                    if r["close"] is not None
                }
                if closes:
                    out[name] = closes
                    break
    except Exception as exc:  # noqa: BLE001
        return None, f"{path.name} could not be read: {exc}"[:200]
    finally:
        conn.close()
    return out, None


# The MEIC ledger's order-id columns and the role each plays. Held equal to the loop's own
# `_ORDER_ID_COLUMNS` (plus the combined entry, `ic_order_id`) by a test that reads its source as text.
MEIC_ORDER_ID_ROLES = {
    "ic_order_id": "entry",
    "put_spread_entry_order_id": "entry",
    "call_spread_entry_order_id": "entry",
    "put_stop_order_id": "stop",
    "call_stop_order_id": "stop",
    "put_resting_stop_order_id": "stop",
    "call_resting_stop_order_id": "stop",
}


def _columns(conn, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _orders(row, roles: dict[str, str], have: set[str]) -> list[dict[str, str]]:
    """Each non-null order id of `row` with its role, once (a ledger can name one order twice)."""
    out: list[dict[str, str]] = []
    for col, role in roles.items():
        if col in have and row[col] and str(row[col]) not in {o["order_id"] for o in out}:
            out.append({"order_id": str(row[col]), "role": role})
    return out


def _ledger_positions_meic(conn) -> list[dict[str, Any]]:
    have = _columns(conn, "ic_trades")
    cols = ", ".join(c for c in MEIC_ORDER_ID_ROLES if c in have)
    paper = "WHERE COALESCE(is_paper, 0) = 0 " if "is_paper" in have else ""
    arm = "arm" if "arm" in have else "NULL AS arm"
    return [
        {
            "key": str(r["id"]),
            "arm": r["arm"],
            "session": r["trade_date"],
            "orders": _orders(r, MEIC_ORDER_ID_ROLES, have),
        }
        for r in conn.execute(f"SELECT id, {arm}, trade_date, {cols} FROM ic_trades {paper}ORDER BY id")
    ]


def _ledger_positions_flies(conn) -> list[dict[str, Any]]:
    by_pos: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        "SELECT position_id, arm, trade_date, entry_order_id, completion_order_id, close_order_id"
        " FROM fly_positions ORDER BY id"
    ):
        orders = [
            {"order_id": str(r[c]), "role": role}
            for c, role in (
                ("entry_order_id", "entry"),
                ("completion_order_id", "completion"),
                ("close_order_id", "close"),
            )
            if r[c]
        ]
        by_pos[r["position_id"]] = {
            "key": r["position_id"],
            "arm": r["arm"],
            "session": r["trade_date"],
            "orders": orders,
        }
    for r in conn.execute(
        "SELECT order_id, position_id, leg FROM fly_live_orders WHERE position_id IS NOT NULL ORDER BY rowid"
    ):
        pos = by_pos.get(r["position_id"])
        if (
            pos is None
            or not r["order_id"]
            or any(o["order_id"] == str(r["order_id"]) for o in pos["orders"])
        ):
            continue
        leg = str(r["leg"] or "")
        role = (
            "entry"
            if leg == "entry"
            else "completion"
            if leg == "completion"
            else "close"
            if leg == "close"
            else leg or "entry"
        )
        pos["orders"].append({"order_id": str(r["order_id"]), "role": role})
    return list(by_pos.values())


def _ledger_positions_bwb(conn) -> list[dict[str, Any]]:
    out = []
    for r in conn.execute(
        "SELECT position_id, arm, entry_session, entry_order_id, addon_order_id"
        " FROM bwb_positions ORDER BY id"
    ):
        orders = [
            {"order_id": str(r[c]), "role": role}
            for c, role in (("entry_order_id", "entry"), ("addon_order_id", "addon"))
            if r[c]
        ]
        out.append(
            {"key": r["position_id"], "arm": r["arm"], "session": r["entry_session"], "orders": orders}
        )
    return out


def _ledger_positions_ladder(conn) -> list[dict[str, Any]]:
    arms = {r["position_id"]: r["arm"] for r in conn.execute("SELECT position_id, arm FROM ladder_positions")}
    by_lot: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        "SELECT position_id, arm, buy_session, buy_order_id, sell_order_id FROM ladder_positions ORDER BY id"
    ):
        by_lot[r["position_id"]] = {
            "key": r["position_id"],
            "arm": r["arm"],
            "session": r["buy_session"],
            "orders": _orders(r, {"buy_order_id": "entry", "sell_order_id": "close"}, set(r.keys())),
        }
    for r in conn.execute(
        "SELECT order_id, side, lot_id, placed_session FROM ladder_orders"
        " WHERE order_id IS NOT NULL AND lot_id IS NOT NULL ORDER BY id"
    ):
        pos = by_lot.setdefault(
            r["lot_id"],
            {"key": r["lot_id"], "arm": arms.get(r["lot_id"]), "session": r["placed_session"], "orders": []},
        )
        if str(r["order_id"]) not in {o["order_id"] for o in pos["orders"]}:
            pos["orders"].append(
                {"order_id": str(r["order_id"]), "role": "entry" if r["side"] == "buy" else "close"}
            )
    return list(by_lot.values())


def _ledger_positions_earnings(conn) -> list[dict[str, Any]]:
    return [
        {
            "key": str(r["order_id"]),
            "arm": r["arm"],
            "session": str(r["opened_at"] or "")[:10],
            "orders": [{"order_id": str(r["order_id"]), "role": "entry"}],
        }
        for r in conn.execute(
            "SELECT order_id, arm, opened_at FROM trades WHERE order_id IS NOT NULL ORDER BY rowid"
        )
    ]


def _ledger_positions_earnings_live(conn) -> list[dict[str, Any]]:
    """The live loop's own ledger (`earnings.live_db`): each position with every order placed for it."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    eastern = ZoneInfo("America/New_York")
    out: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        "SELECT order_id, arm, opened_at, entry_order_id, exit_order_id FROM trades ORDER BY rowid"
    ):
        opened = r["opened_at"]  # epoch seconds, unlike the historic ledger's text
        out[r["order_id"]] = {
            "key": str(r["order_id"]),
            "arm": r["arm"],
            "session": datetime.fromtimestamp(float(opened), eastern).date().isoformat() if opened else "",
            "orders": _orders(r, {"entry_order_id": "entry", "exit_order_id": "close"}, set(r.keys())),
        }
    for r in conn.execute(
        "SELECT broker_order_id, trade_id, side FROM live_orders"
        " WHERE broker_order_id IS NOT NULL AND trade_id IS NOT NULL ORDER BY rowid"
    ):
        pos = out.get(r["trade_id"])
        if pos is not None and str(r["broker_order_id"]) not in {o["order_id"] for o in pos["orders"]}:
            role = "entry" if r["side"] == "entry" else "close"
            pos["orders"].append({"order_id": str(r["broker_order_id"]), "role": role})
    return list(out.values())


def _live_ledgers(data_dir) -> list[tuple[str, Any, Any]]:
    """(loop key, ledger path, reader) for every live ledger, retired loops included. A loop with two
    ledgers (earnings: the hand orders from before v0.12.0, and the live loop's own) is listed twice and
    read as one."""
    out = [
        ("meic", data_dir("meic") / "meic_trades.db", _ledger_positions_meic),
        ("flies", data_dir("flies") / "live_trades.db", _ledger_positions_flies),
        ("bwb", data_dir("bwb") / "live_trades.db", _ledger_positions_bwb),
        ("ladder", data_dir("ladder") / "live_trades.db", _ledger_positions_ladder),
        ("earnings", data_dir("earnings") / "earnings_trades.db", _ledger_positions_earnings),
        ("earnings", data_dir("earnings") / "live_trades.db", _ledger_positions_earnings_live),
    ]
    from cherrypick.core.auth import accountnames as _names

    meic = data_dir("meic")
    if meic.is_dir():
        for sub in sorted(p for p in meic.iterdir() if p.is_dir() and (p / "meic_trades.db").exists()):
            if _names.is_paper_key(f"meic.{sub.name}"):
                continue  # simulated trades: no position of any account manage reads
            out.insert(1, (f"meic.{sub.name}", sub / "meic_trades.db", _ledger_positions_meic))
    out += [(f"ladder.{login}", path, _ledger_positions_ladder) for login, path in _ladder_logins(data_dir)]
    return out


def live_ledger_positions(data_dir=None) -> tuple[dict[str, dict[str, Any]], str | None]:
    """{loop: {positions, error}}: every live ledger's positions and the broker order ids each placed,
    so manage can tell a loop's fill from a hand one and group a loop's fills by its own position. A
    missing ledger is no positions; one that cannot be read is that loop's `error`, the rest intact."""
    from cherrypick.core import home

    data_dir = home.data_dir if data_dir is None else data_dir
    out: dict[str, dict[str, Any]] = {}
    try:
        ledgers = _live_ledgers(data_dir)
    except Exception as exc:  # noqa: BLE001 -- a missing piece of the snapshot, never the end of it
        return {}, f"the live ledgers could not be listed: {type(exc).__name__}: {exc}"[:300]
    for loop, path, reader in ledgers:
        block = out.setdefault(loop, {"positions": [], "error": None})
        if not path.exists():
            continue
        try:
            conn = connect_ro(path)
            try:
                block["positions"] += reader(conn)
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001
            block["error"] = f"{loop}'s live ledger is unreadable: {type(exc).__name__}: {exc}"[:300]
    return out, None


def ladder_closing_bids(symbols: list[str], path=None) -> tuple[dict[str, dict[str, Any]], str | None]:
    """{SYMBOL: {bid, at}}: each ladder name's closing bid, the last good bid the ladder's paper loop
    recorded at or before 16:00 ET on its newest session (it ticks into the evening; the close is the
    mark wanted). Manage marks the ladder's lots at it only when the leg has no bid (a weekend, a
    holiday), and says so. No ledger is none; one that cannot be read is said."""
    from cherrypick.core import home

    path = home.data_dir("ladder") / "paper_trades.db" if path is None else path
    out: dict[str, dict[str, Any]] = {}
    try:
        if not symbols or not path.exists():
            return {}, None
        conn = connect_ro(path)
        try:
            for sym in sorted({str(s).upper() for s in symbols}):
                row = conn.execute(
                    "SELECT ts, bid FROM ladder_snapshots WHERE symbol = ? AND status = 'ok' AND bid > 0"
                    " AND substr(ts, 12, 8) <= '16:00:00' ORDER BY trade_date DESC, ts DESC LIMIT 1",
                    (sym,),
                ).fetchone()
                if row is not None:
                    out[sym] = {"bid": float(row["bid"]), "at": row["ts"]}
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 -- a missing piece of the snapshot, never the end of it
        return {}, f"the ladder's paper ledger is unreadable: {type(exc).__name__}: {exc}"[:300]
    return out, None


def build(cfg: dict[str, Any]) -> dict[str, Any]:
    # When the reads began: a fill heard after this is not in the snapshot (`managerefresh.stored_snapshot`).
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    positions = positions_mod.run(cfg)
    symbols = sorted(
        {
            str(u.get("underlying")).upper()
            for account in positions.get("accounts") or []
            for u in account.get("underlyings") or []
            if u.get("underlying")
        }
    )
    ok, prefer = positions.get("ok"), positions.get("broker_module")
    # The benchmark, the hedge root and VIX are quoted whether or not they are held; their history is not
    # wanted unless they are.
    quoted = sorted({*symbols, BENCHMARK, HEDGE_ROOT, VOLATILITY_INDEX})
    metrics, error = market_metrics(cfg, quoted, prefer) if ok else ({}, None)
    history, history_error = transactions(cfg, symbols, prefer) if ok else ({}, None)
    account_history, account_history_error = account_transactions(cfg, prefer) if ok else ([], None)
    # Each further account manage evaluates reads its own history and orders from its own login
    # (`accounts_history`); the top-level fields stay the history account's, as every reader before
    # named logins (and main's code on a rollback) reads them.
    entries = positions.get("accounts") or []
    history_key = history_account_key(entries)
    session = clock.today_iso()
    others = (
        account_histories(cfg, evaluated_elsewhere(entries, history_key), prefer, date.fromisoformat(session))
        if ok
        else {}
    )
    fill_earnings_times(metrics, earnings_times(date.fromisoformat(session)))
    hedge_spot = (metrics.get(HEDGE_ROOT) or {}).get("last")
    hedge = hedge_chain(cfg, hedge_spot, date.fromisoformat(session), prefer) if ok else None
    greeks, greeks_error = broker_greeks(cfg, positions, prefer) if ok else ({}, None)
    orders, orders_error = working_orders(cfg, prefer) if ok else ([], None)
    past, past_error = (
        order_history(cfg, order_history_from(date.fromisoformat(session), history_key), prefer)
        if ok
        else (None, "the positions were not read")
    )
    chains = roll_chains(cfg, positions, metrics, prefer) if ok else {}
    roll_out = (
        roll_out_chains(
            cfg, positions, date.fromisoformat(session), prefer, cfgmod.manage_settings(cfg)["roll_out"]
        )
        if ok
        else None
    )
    cost_call = (
        cost_call_chains(
            cfg,
            positions,
            metrics,
            date.fromisoformat(session),
            prefer,
            cfgmod.manage_settings(cfg)["cost_call"],
            cfgmod.streamer_instances(cfg),
        )
        if ok
        else None
    )
    bands, bands_error = skate_bands(date.fromisoformat(session), symbols)
    underlying, underlying_error = underlying_history(
        date.fromisoformat(session), positions, _merged_history(history, others)
    )
    # Read after the broker's history, so an order a loop placed before that read is already listed
    # (each loop publishes its ledger's ids every tick).
    known_orders, known_orders_error = real_known_orders()
    spot_vol, spot_vol_error = spot_vol_history(date.fromisoformat(session))
    lots, lots_error = all_ladder_lots()
    ledger_positions, ledger_positions_error = live_ledger_positions()
    closes_at_entry, closes_at_entry_error = entry_closes(
        [account_history or []]
        + [(v or {}).get("account_transactions") or [] for v in (others or {}).values()]
    )
    closing, closing_error = ladder_closing_bids([lot["symbol"] for lot in lots])
    return {
        "snapshot_version": SNAPSHOT_VERSION,
        "session": session,
        "started_at": started_at,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "benchmark": BENCHMARK,
        "positions": positions,
        "metrics": metrics,
        "metrics_error": error,
        "transactions": history,
        "transactions_error": history_error,
        "account_transactions": account_history,
        "account_transactions_error": account_history_error,
        "history_account": history_key,
        "accounts_history": others,
        # The broker logins with a producer of their own (`streamer.instances`): an account on one is
        # quoted from that producer's cache, and manage declares its legs there (`stream_request`).
        "stream_instances": cfgmod.streamer_instances(cfg),
        "hedge_chain": hedge,
        "broker_greeks": greeks,
        "broker_greeks_error": greeks_error,
        "working_orders": orders,
        "working_orders_error": orders_error,
        "order_history": past,
        "order_history_error": past_error,
        "roll_chains": chains,
        "roll_out_chains": roll_out,
        "cost_call": cost_call,
        "income": income_reading(date.fromisoformat(session)),
        "time_spreads": time_spreads_reading(date.fromisoformat(session)),
        "skate_bands": bands,
        "skate_bands_error": bands_error,
        "underlying_history": underlying,
        "underlying_history_error": underlying_error,
        "live_known_orders": known_orders,
        "live_known_orders_error": known_orders_error,
        "spot_vol_history": spot_vol,
        "spot_vol_history_error": spot_vol_error,
        "ladder_lots": lots,
        "ladder_lots_error": lots_error,
        "ladder_closing_bids": closing,
        "ladder_closing_bids_error": closing_error,
        "live_ledger_positions": ledger_positions,
        "live_ledger_positions_error": ledger_positions_error,
        "entry_closes": closes_at_entry,
        "entry_closes_error": closes_at_entry_error,
    }


# --------------------------------------------------------------------------- the minute re-mark
def stored_snapshot_path(session: str):
    """Where manage keeps a session's snapshot: its own home, read here, never written."""
    from cherrypick.core import home

    return home.data_dir("manage", env="MANAGE_DATA_DIR") / f"snapshot-{session}.json"


def overlay_symbols(snapshot: dict[str, Any]) -> list[str]:
    """The streamer symbols a re-mark of `snapshot` can use: every held leg and every quoted
    underlying (manage's `remark.wanted`, which this must not import)."""
    return sorted({s for symbols in overlay_routes(snapshot).values() for s in symbols})


def _account_instance(account: dict[str, Any], instances: set[str]) -> str:
    """The producer an account's legs are quoted from: its login's own when it has one, else main."""
    login = account.get("login") or "main"
    return login if login in instances else "main"


def overlay_routes(snapshot: dict[str, Any]) -> dict[str, list[str]]:
    """{producer instance: the streamer symbols to read from its cache}. An account on a login with
    a producer of its own (`stream_instances`) is read from that producer's cache only -- a dead
    instance shows as its legs unpriced, never as another login's quotes passed off as its own. The
    metrics' names (benchmark, VIX, the hedge root) are main's."""
    instances = set(snapshot.get("stream_instances") or [])
    routes: dict[str, set[str]] = {"main": {str(s) for s in snapshot.get("metrics") or {}}}
    for account in (snapshot.get("positions") or {}).get("accounts") or []:
        which = _account_instance(account, instances)
        for u in account.get("underlyings") or []:
            for leg in u.get("legs") or []:
                if leg.get("symbol"):
                    s = str(leg["symbol"])
                    routes.setdefault(which, set()).add(streamcache.occ_to_streamer_symbol(s) or s.strip())
    # The calls read for manage's cost-strike reading, from the cache of the producer that quotes the
    # account holding the name (manage's `remark.cost_call_symbols`, which this must not import).
    for entry in ((snapshot.get("cost_call") or {}).get("names") or {}).values():
        which = entry.get("instance") or "main"
        for chain in (entry.get("chains") or {}).values():
            for option in (chain or {}).get("options") or []:
                if option.get("symbol"):
                    s = str(option["symbol"])
                    routes.setdefault(which, set()).add(streamcache.occ_to_streamer_symbol(s) or s.strip())
    return {k: sorted(v) for k, v in routes.items()}


def cache_quotes(snapshot: dict[str, Any], cache_path=None) -> dict[str, Any]:
    """The stream cache's fresh quotes for every symbol `overlay_routes` names for `snapshot`, keyed by
    streamer symbol. Each producer's cache serves the symbols it quotes; main's is the shared cache (or
    `cache_path`, the seam tests use). A cache that is missing contributes nothing."""
    quotes: dict[str, Any] = {}
    for which, symbols in overlay_routes(snapshot).items():
        cache = (
            (cache_path or streamcache.cache_path())
            if which == "main"
            else streamcache.instance_cache_path(which)
        )
        if not symbols or not cache.exists():
            continue
        conn = connect_ro(cache)
        try:
            got = streamcache.quote_mids(
                conn, symbols, max_age_seconds=positions_mod.REPORT_QUOTE_MAX_AGE_SECONDS
            )
        finally:
            conn.close()
        for symbol, quote in got.items():
            quotes.setdefault(symbol, quote)
    return quotes


def marks_overlay(session: str, *, now_iso: str, cache_path=None) -> dict[str, Any] | None:
    """The stream cache's fresh quotes for what the session's stored snapshot holds, as manage's
    `remark` reads them, or None when there is no snapshot yet today or the cache quotes none of it
    (before the open, after the close, or with the streamer down). A file read and a cache read: no
    broker call. The freshness bound is the full snapshot's own (`positions.REPORT_QUOTE_MAX_AGE_SECONDS`),
    so a re-marked leg is never older than a full snapshot would allow."""
    path = stored_snapshot_path(session)
    if not path.exists():
        return None
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    quotes = cache_quotes(snapshot, cache_path)
    if not quotes:
        return None
    return {
        "session": session,
        "base_generated_at": snapshot.get("generated_at"),
        "at": now_iso,
        "max_age_seconds": positions_mod.REPORT_QUOTE_MAX_AGE_SECONDS,
        "quotes": quotes,
    }

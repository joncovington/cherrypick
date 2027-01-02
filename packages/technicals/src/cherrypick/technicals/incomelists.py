"""Our own short-put and covered-call lists, built from the afternoon income chains.

The vendor's income lists stop on 2026-10-24. These replace its short-put and covered-call tabs with
the suite's own universe and rule:

- **Names**: every name the afternoon chain fetch read (`fetch_screener_greeks.py income`): the
  options-tradable ones (weekly options and $100M a day in the stock, the liquidity verdict) plus
  the reference funds that pass the same test.
- **Short put**: the put nearest `incomerules.SHORT_PUT_DELTA` (16) on the cycle monthly.
- **Within the study's tolerance**: a pick whose delta misses its target by more than
  `incomerules.DELTA_TOLERANCE` (0.05) is no row, counted -- the replay took no such entry.
- **Covered call**: the call nearest `incomerules.COVERED_CALL_DELTA` (16) above the price, on the
  reading's covered-call expiry (`cc`: the monthly 30-45 days out, else the cycle monthly). A reading
  from before that block (2026-10-19) has no covered-call list.

Each option's delta is Black-Scholes on its own IV, solved from its mid at `incomerules.RATE`, the
screen rules' way. The price a row states is the WORKING price (`legbars.working_premium`: the mid
less a quarter of the width), the one a limit at the mid stepped down is modelled to fill at; the
return is that premium over the cash it ties up -- the strike for a put, the share price for a call --
and the annual figure is simple (x 365 / days). The liquidity verdict is the reading's own
(`passes`, against `core.legbars`), never re-judged here.

**No row is a recommendation.** The rule is the least-bad cell of two studies that found no edge
(see `cherrypick.core.incomerules`), and the list is ordered by symbol, never by yield: a yield
ranking would read as a ranking by edge. Earnings are judged against each trade's own expiry:
`in-trade` when the next report falls between the session and expiry, `clear` when it falls after,
`unknown` when a company has no date (or only a past one), `none` for a fund. A report before the
open on the session day is past by the afternoon quote, so it is not in the trade. A covered call's
ex-dividend date is carried with its state the same way: `in-trade`, `after`, `past` or `unknown`.

**Credit spreads** (2026-10-24, version 2): the chart setups' fresh entries as spreads on the 30-45
day monthly, no tested edge -- see `creditspreads.py`. The signals are walked over the history store, so a
reading with no `cs` block, or a build without the store, has no credit-spread list.

**Fair value** (2026-10-27, version 3): every row carries the session's DCF estimate from the
fair-value file (packages/fundamentals `valuation.py`, `cherrypick.core.valuation`): `fair_value`,
`fair_low`, `fair_high`,
`fair_gap` (the price over the estimate, less one: positive is a price above the model's value) and
`fair_state` (`valued`, `not-applicable` for a fund or a bank, `no-statements`, `refused`, or
`unbuilt` when no file has been built). A model estimate of value, tested 2018-26 with no edge, shown
beside the row's own figures and never ordering the list.

**Debit spreads** (version 5): the same fresh entries bought instead of sold, on names whose own IV
rank is low -- see `debitspreads.py`. Needs the history store (signals), the nightly
store (IV rank) and the `cs` block.

**What a trade makes and loses** (version 6): each short put and covered call carries `trade`, one
contract at the working price less the fee to open it (`trade_terms`). Closing early or being assigned
costs more and is not in it. A covered call is read with its 100 shares, from the list's own share
price, never what the holder paid. From version 7 each credit spread carries its own
(`creditspreads.trade_terms`), and from version 8 each form of a jade lizard (`jadelizards.trade_terms`).

**A refresh during the day** (`--intraday`) builds today's refreshed reading into
`income-lists/intraday/<session>.json`. The afternoon's list stays the recorded one: nothing that reads
the recorded lists looks in that folder.

    python -m cherrypick.technicals income-lists [--day YYYY-MM-DD] [--source FILE] | --intraday

Network-free: it reads the chain file, the security list, the history store and the fair-value file,
and writes `income-lists/<session>.json` under this package's data dir (a `--source` run writes
`.trial.json`).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from cherrypick.core import bs, incomerules, legbars
from cherrypick.core import jsonio as _jsonio

from . import paths, securities
from .skate import open_fee

LISTS = ("short-puts", "covered-calls")
# The folder of a refresh during the day, inside the readings' folder and inside the lists' own.
INTRADAY = "intraday"
CREDIT_SPREADS = "credit-spreads"
JADE_LIZARDS = "jade-lizards"
DEBIT_SPREADS = "debit-spreads"
# 2: the credit-spread list (2026-10-24). 3: the fair-value fields on every row (2026-10-27).
# 4: the jade lizard list. 5: the debit-spread list. 6: `trade` on the short puts and covered calls.
# 7: `trade` on every credit spread, and its short's chance of ending past the strike.
# 8: `trade` on each form of a jade lizard, and its put's IV and chance of ending under the strike.
# 9: `trade` on every debit spread width.
LIST_VERSION = 9
# How far under its reference price a fall is read at (`trade.down_price`).
DOWN = 0.20
FAIR_FIELDS = ("fair_value", "fair_low", "fair_high", "fair_gap", "fair_state", "fair_flags")


def fair_fields(valued: dict | None) -> dict:
    """The six fair-value fields from one row of the fair-value file (packages/fundamentals
    `valuation.py`); `unbuilt`
    when there is no file, `unlisted` when the file has no row for the name."""
    if valued is None:
        return dict.fromkeys(FAIR_FIELDS, None) | {"fair_state": "unbuilt", "fair_flags": []}
    return {
        "fair_value": valued.get("fair_value"),
        "fair_low": valued.get("low"),
        "fair_high": valued.get("high"),
        "fair_gap": valued.get("gap"),
        "fair_state": valued.get("state") or "unlisted",
        "fair_flags": list(valued.get("flags") or []),
    }


def income_dir() -> Path:
    """The afternoon income chains (`fetch_screener_greeks.py income`). Read-only here."""
    return paths.market_report_dir() / "screener-greeks" / "income"


# ------------------------------------------------------------------------------------------------
# Pure: pricing a chain and picking the strike.


def priced(options: list[dict], spot: float, dte: int, rate: float = incomerules.RATE) -> list[dict]:
    """The options with a two-sided quote, each with its mid, the IV solved from it and its delta.
    An option whose mid no vol prices is left out."""
    if not spot or not dte or dte <= 0:
        return []
    years = dte / 365.0
    out = []
    for o in options:
        bid, ask, k, right = o.get("bid"), o.get("ask"), o.get("strike"), o.get("right")
        if bid is None or ask is None or k is None or right not in ("C", "P") or ask < bid or ask <= 0:
            continue
        mid = (bid + ask) / 2.0
        if mid <= 0:
            continue
        iv = bs.implied_vol(spot, float(k), years, mid, right, rate)
        d = bs.delta(spot, float(k), years, iv, right, rate) if iv else None
        if d is None:
            continue
        out.append({**o, "strike": float(k), "mid": mid, "iv": iv, "delta": d})
    return out


def nearest(options: list[dict], right: str, target: float, spot: float) -> dict | None:
    """The out-of-the-money option of `right` whose |delta| is nearest `target`; the lower strike on
    a tie, so the pick is the same every run."""
    pool = [
        o
        for o in options
        if o["right"] == right and (o["strike"] < spot if right == "P" else o["strike"] > spot)
    ]
    if not pool:
        return None
    return min(pool, key=lambda o: (abs(abs(o["delta"]) - target), o["strike"]))


def within(o: dict | None, target: float) -> dict | None | bool:
    """`o` when its |delta| is inside the tolerance of `target`; False when it is outside; None for
    no option at all."""
    if o is None:
        return None
    return o if abs(abs(o["delta"]) - target) <= incomerules.DELTA_TOLERANCE + 1e-9 else False


# A report before the open: the broker spells it BTO, most calendars BMO (as `cherrypick.manage`
# spells it; mirrored, since technicals does not depend on manage).
BEFORE_OPEN = {"BTO", "BMO"}


def earnings_state(entry: dict, session: str, expiry: str, kind: str | None) -> str:
    """in-trade / clear / unknown / none (see the module note). The chain is quoted in the afternoon,
    so a report before the open on the session day has already happened: it is the report just made,
    not one in the trade (`unknown`, as any past date is, until the next is posted). An untimed report
    that day stays in the trade, the safe reading."""
    if kind in securities.NO_EARNINGS:
        return "none"
    er = entry.get("earnings_date")
    if not er:
        return "unknown"
    if er == session and str(entry.get("earnings_time") or "").upper() in BEFORE_OPEN:
        return "unknown"
    if session <= er <= expiry:
        return "in-trade"
    return "clear" if er > expiry else "unknown"


def ex_dividend_state(ex: str | None, session: str, expiry: str) -> str:
    """in-trade (between the session and expiry), after (past expiry), past (before the session: the
    broker's date is the last one, the next not posted) or unknown (no date). Only `after` is clear of
    the trade, and only for that expiry."""
    if not ex:
        return "unknown"
    if ex < session:
        return "past"
    return "in-trade" if ex <= expiry else "after"


def trade_terms(o: dict, spot: float, dte: int, premium: float | None) -> dict | None:
    """One contract held to expiry, whole dollars after the opening fee; None with no working price.

    A short put stands on its strike; a covered call on 100 shares at the list's price. `down_*` is
    that price `down_fraction` lower at expiry and `zero_net` a share worth nothing. `net_return` is the
    net credit over the same cash `return` is on. `prob_past_strike` is the model's chance of ending past
    the strike (`bs.prob_itm` on the option's own IV), not its delta."""
    if premium is None:
        return None
    k, put = float(o["strike"]), o["right"] == "P"
    base = k if put else spot
    fee = open_fee()
    net = round(premium - fee, 2)
    down = round(base * (1 - DOWN), 2)
    p = bs.prob_itm(spot, k, dte / 365.0, o["iv"], o["right"], incomerules.RATE) if o.get("iv") else None
    return {
        "fee_open": fee,
        "net_credit": net,
        "net_return": round(net / (base * 100), 6),
        "max_profit": net if put else round((k - spot) * 100 + net, 2),
        "breakeven": round(base - net / 100, 4),
        "down_fraction": DOWN,
        "down_price": down,
        "down_net": round((down - base) * 100 + net, 2),
        "zero_net": round(-base * 100 + net, 2),
        "prob_past_strike": None if p is None else round(p, 4),
    }


def row(
    sym: str,
    entry: dict,
    o: dict,
    expiry: str,
    dte: int,
    session: str,
    kind: str | None,
    leveraged: str | None = None,
    fair: dict | None = None,
) -> dict:
    spot = float(entry["spot"])
    work = legbars.working_premium(o)
    basis = o["strike"] if o["right"] == "P" else spot
    ret = work / basis if work is not None and basis else None
    ex = entry.get("ex_dividend_date")
    premium = None if work is None else round(work * 100, 2)
    return {
        "symbol": sym,
        "type": kind,
        "spot": round(spot, 4),
        "expiry": expiry,
        "dte": dte,
        "strike": o["strike"],
        "option": o.get("option"),
        "delta": round(o["delta"], 4),
        "iv": round(o["iv"], 4),
        "bid": o.get("bid"),
        "ask": o.get("ask"),
        "mid": round(o["mid"], 4),
        "working": work,
        "premium": premium,
        "trade": trade_terms(o, spot, dte, premium),
        "return": None if ret is None else round(ret, 6),
        "annual": None if ret is None or not dte else round(ret * 365 / dte, 6),
        "distance": round(o["strike"] / spot - 1, 6),
        "open_interest": o.get("open_interest"),
        "volume": o.get("volume"),
        "passes": o.get("passes"),
        "quiet": o.get("quiet"),
        "earnings": earnings_state(entry, session, expiry, kind),
        "earnings_date": entry.get("earnings_date"),
        "earnings_estimated": entry.get("earnings_estimated"),
        # A call written across an ex-date can be assigned early for the dividend: flagged, not modelled.
        "ex_dividend_in_trade": bool(ex and session <= ex <= expiry) if o["right"] == "C" else None,
        # The date and its state, so a past or missing date never reads as clear (calls only).
        "ex_dividend": ex_dividend_state(ex, session, expiry) if o["right"] == "C" else None,
        "ex_dividend_date": ex if o["right"] == "C" else None,
        "iv_index": entry.get("iv_index"),
        # `leveraged`, `inverse` or `volatility` from the declared fund list skate leaves out
        # (`leveraged_funds.json`): a daily-reset fund decays and gaps in ways its delta does not
        # price, so the row says so. Badged, never dropped (income review plan, item 9).
        "leveraged": leveraged,
        # The session's DCF estimate (version 3): a model's value beside the price, never an ordering.
        **fair_fields(fair),
    }


def fair_value_file(session: str) -> dict | None:
    """The newest fair-value file on or before the session (packages/fundamentals writes it; read by
    path, so this package never imports that one), or None when none has been built."""
    root = paths.fair_value_dir()
    days = sorted(p.stem for p in root.glob("????-??-??.json")) if root.is_dir() else []
    pick = max((d for d in days if d <= session), default=None)
    if pick is None:
        return None
    try:
        return json.loads((root / f"{pick}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build_lists(
    doc: dict,
    kinds: dict[str, str] | None = None,
    leveraged: dict[str, str] | None = None,
    signals: dict[str, list[dict]] | None = None,
    fair: dict[str, dict] | None = None,
    allowed: set[str] | None = None,
    iv_ranks: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """{"lists": {list: [rows by symbol]}, "dropped": {list: {reason: count}}} from one income reading.
    `leveraged` is {symbol: kind} for the declared leveraged, inverse and volatility funds. `signals`
    is each name's fresh setup entries (`creditspreads.fresh_entries`); None builds no credit-spread
    list at all, an empty one an empty list. `fair` is the fair-value file's rows by symbol; None
    marks every row `unbuilt`. `allowed` is the names the liquidity verdict calls tradable
    (`liquidity.tradable_names` and the reference funds); None lists every name read. `iv_ranks` is
    each name's IV rank as of the session (`iv_ranks()`); without it, or without `signals`, there is no
    debit-spread list.

    A row whose own option fails the leg bars (`passes` false) is no row, counted: the user never
    trades it (2026-10-27). A reading from before the bars carries no verdict and keeps its rows."""
    from cherrypick.core import calendar

    from . import creditspreads, debitspreads, jadelizards

    session = str(doc.get("session") or "")
    kinds = kinds or {}
    leveraged = leveraged or {}

    def fair_of(sym: str) -> dict | None:
        if fair is None:
            return None
        return fair.get(sym) or fair.get(sym.replace(".", "/")) or {"state": "unlisted"}

    names = (*LISTS, CREDIT_SPREADS) if signals is not None else LISTS
    symbols = doc.get("symbols") or {}
    # A reading that carries the `cs` key (even None, when no name has a monthly in the window) gets the
    # list, so an empty day keeps its drop counts; only a reading from before `cs` existed has none.
    if any("cs" in e for e in symbols.values()):
        names = (*names, JADE_LIZARDS)
        if signals is not None and iv_ranks is not None:
            names = (*names, DEBIT_SPREADS)
    half_day = bool(session) and calendar.is_early_close(date.fromisoformat(session))
    lists: dict[str, list] = {name: [] for name in names}
    dropped: dict[str, dict[str, int]] = {name: {} for name in names}

    def drop(name: str, why: str) -> None:
        dropped[name][why] = dropped[name].get(why, 0) + 1

    for sym, entry in sorted(symbols.items()):
        spot = entry.get("spot")
        if allowed is not None and sym not in allowed:
            for name in names:
                drop(name, "not tradable by the liquidity verdict")
            continue
        if entry.get("error") or not spot:
            for name in names:
                drop(name, "no chain")
            continue
        kind = kinds.get(sym)
        lev = leveraged.get(sym) or leveraged.get(sym.replace(".", "/"))
        if JADE_LIZARDS in names:
            cs = entry.get("cs")
            if half_day:
                drop(JADE_LIZARDS, jadelizards.HALF_DAY)
            elif not cs:
                drop(JADE_LIZARDS, "no 30-45 or 28-63 day monthly")
            else:
                jrow, why = jadelizards.build_row(
                    sym,
                    entry,
                    priced(cs.get("options") or [], spot, cs.get("dte")),
                    session,
                    kind,
                    doc.get("bars"),
                    lev,
                    fair_of(sym),
                )
                if jrow is not None:
                    lists[JADE_LIZARDS].append(jrow)
                else:
                    drop(JADE_LIZARDS, str(why))
        if DEBIT_SPREADS in names:
            entries = (signals or {}).get(sym) or []
            rank = (iv_ranks or {}).get(sym)
            cs = entry.get("cs")
            if half_day:
                drop(DEBIT_SPREADS, debitspreads.HALF_DAY)
            elif not entries:
                drop(DEBIT_SPREADS, "no fresh setup entry")
            elif (high := debitspreads.rank_drop(rank)) is not None:
                drop(DEBIT_SPREADS, high)
            elif not cs:
                drop(DEBIT_SPREADS, "no 30-45 or 28-63 day monthly")
            else:
                drows, whys = debitspreads.build_rows(
                    sym,
                    entry,
                    entries,
                    rank or {},
                    priced(cs.get("options") or [], spot, cs.get("dte")),
                    session,
                    kind,
                    doc.get("bars"),
                    lev,
                    fair_of(sym),
                )
                lists[DEBIT_SPREADS].extend(drows)
                for w in whys:
                    drop(DEBIT_SPREADS, w)
        if signals is not None:
            fresh = signals.get(sym) or []
            cs = entry.get("cs")
            if not fresh:
                drop(CREDIT_SPREADS, "no fresh setup entry")
            elif not cs:
                drop(CREDIT_SPREADS, "no 30-45 or 28-63 day monthly")
            else:
                rows, why = creditspreads.build_rows(
                    sym,
                    entry,
                    fresh,
                    priced(cs.get("options") or [], spot, cs.get("dte")),
                    session,
                    kind,
                    doc.get("bars"),
                    lev,
                    fair_of(sym),
                )
                lists[CREDIT_SPREADS].extend(rows)
                for w in why:
                    drop(CREDIT_SPREADS, w)
        puts = priced(
            [o for o in entry.get("options") or [] if o.get("right") == "P"], spot, entry.get("dte")
        )
        p = within(nearest(puts, "P", incomerules.SHORT_PUT_DELTA, spot), incomerules.SHORT_PUT_DELTA)
        if p is False:
            drop("short-puts", "no strike within the delta tolerance")
        elif p and p.get("passes") is False:
            drop("short-puts", "the put fails the leg bars")
        elif p:
            lists["short-puts"].append(
                row(sym, entry, p, entry["expiry"], entry["dte"], session, kind, lev, fair_of(sym))
            )
        else:
            drop("short-puts", "no priced put out of the money")
        cc = entry.get("cc")
        if not cc:
            drop("covered-calls", "reading has no covered-call expiry")
            continue
        calls = priced([o for o in cc.get("options") or [] if o.get("right") == "C"], spot, cc.get("dte"))
        c = within(nearest(calls, "C", incomerules.COVERED_CALL_DELTA, spot), incomerules.COVERED_CALL_DELTA)
        if c is False:
            drop("covered-calls", "no strike within the delta tolerance")
        elif c and c.get("passes") is False:
            drop("covered-calls", "the call fails the leg bars")
        elif c:
            r = row(sym, entry, c, cc["expiry"], cc["dte"], session, kind, lev, fair_of(sym))
            r["window"] = cc.get("window")
            lists["covered-calls"].append(r)
        else:
            drop("covered-calls", "no priced call out of the money")
    return {"lists": lists, "dropped": dropped}


# ------------------------------------------------------------------------------------------------
# The build.


def _kinds(day: str) -> dict[str, str]:
    """{store spelling: type} from the security list readers use (`securities.latest`)."""
    rows, _ = securities.latest(day)
    return {str(r["symbol"]).replace("/", "."): r.get("type") for r in rows if r.get("symbol")}


def setup_signals(names: list[str], session: str) -> dict[str, list[dict]] | None:
    """Each name's fresh setup entries, walked over the history store as the item-17 study walks
    them (`study.load`, `setups.run`); None when there is no store, so no list rather than an empty
    one. A name the store does not hold has no entries."""
    from . import creditspreads, setups, store, study

    path = paths.history_db()
    if not path.exists():
        return None
    conn = store.connect(path)
    try:
        out: dict[str, list[dict]] = {}
        for sym in names:
            nm = study.load(conn, sym, session)
            if nm is None:
                continue
            runs = {sid: setups.run(sid, nm.readings) for sid in creditspreads.SPREAD_SIDE}
            fresh = creditspreads.fresh_entries(runs, nm.dates)
            if fresh:
                out[sym] = fresh
        return out
    finally:
        conn.close()


def iv_ranks(names: list[str], session: str) -> dict[str, dict] | None:
    """Each name's IV rank on or before the session (`store.iv_rank`), from the nightly store: the
    history store carries no IV. None when there is no store. A name with no rank is left out."""
    from . import store

    path = paths.eod_db()
    if not path.exists():
        return None
    conn = store.connect(path)
    try:
        ranks = {sym: store.iv_rank(conn, sym, session) for sym in names}
        return {sym: r for sym, r in ranks.items() if r is not None}
    finally:
        conn.close()


def intraday_reading() -> Path | None:
    """Today's refreshed income file (`fetch_screener_greeks.py income --intraday`), None without one.
    Never an earlier day's: a refresh is only worth showing on the day it was taken."""
    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    path = income_dir() / INTRADAY / f"{today}.json"
    return path if path.exists() else None


def latest_reading(day: str | None = None) -> Path | None:
    """The newest day's income file (never a trial or provisional one) on or before `day`."""
    day = day or date.today().isoformat()
    root = income_dir()
    days = sorted(p.stem for p in root.glob("????-??-??.json")) if root.is_dir() else []
    pick = max((d for d in days if d <= day), default=None)
    return None if pick is None else root / f"{pick}.json"


def build(day: str | None = None, source: Path | None = None, intraday: bool = False) -> dict[str, Any]:
    """Build the lists and write them. `intraday` builds today's refreshed reading into its own folder, which
    no reader of the recorded lists looks in."""
    path = intraday_reading() if intraday else source or latest_reading(day)
    if intraday and path is None:
        return {"ok": False, "reason": "no refreshed income reading today"}
    if path is None or not path.exists():
        return {
            "ok": False,
            "reason": f"no income reading on or before {day or 'today'} (report-income-chains)",
        }
    doc = json.loads(path.read_text(encoding="utf-8"))
    session = str(doc.get("session") or path.stem[:10])
    from .skate import leveraged_funds

    lev = {s: str(f.get("kind") or "leveraged") for s, f in leveraged_funds().items()}
    from . import creditspreads, debitspreads, jadelizards, liquidity

    signals = setup_signals(sorted(doc.get("symbols") or {}), session)
    allowed = liquidity.tradable_names() | liquidity.reference_tradable()
    # Only a tradable name with a fresh entry can be a debit-spread row, and a lookup that falls back to
    # the broker's file reads the whole file each time.
    ranks = None if signals is None else iv_ranks(sorted(set(signals) & allowed), session)
    fair_doc = fair_value_file(session)
    built = build_lists(
        doc,
        _kinds(session),
        lev,
        signals,
        None if fair_doc is None else fair_doc.get("rows"),
        allowed=allowed,
        iv_ranks=ranks,
    )
    out = {
        "version": LIST_VERSION,
        "session": session,
        "built_at": datetime.now(UTC).isoformat(),
        "chain_taken_at": doc.get("taken_at"),
        "chain_complete": doc.get("complete"),
        "chain_problem": doc.get("problem"),
        "source": path.name,
        "rule": {
            "short_put_delta": incomerules.SHORT_PUT_DELTA,
            "covered_call_delta": incomerules.COVERED_CALL_DELTA,
            "delta_tolerance": incomerules.DELTA_TOLERANCE,
            "rate": incomerules.RATE,
            "price": "working (mid less a quarter of the width)",
            "chains": doc.get("rule"),
            "bars": doc.get("bars"),
            "credit_spreads": creditspreads.rule(),
            "jade_lizards": jadelizards.rule(),
            "debit_spreads": debitspreads.rule(),
            "fair_value": None if fair_doc is None else fair_doc.get("rule"),
        },
        "fair_value_session": None if fair_doc is None else fair_doc.get("session"),
        "names": len(doc.get("symbols") or {}),
        **built,
    }
    name = f"{session}{'.trial' if source else ''}.json"
    folder = paths.data_dir() / "income-lists"
    written = _jsonio.write_json_atomic(
        (folder / INTRADAY if intraday else folder) / name, out, indent=None, default=None
    )
    return {
        "ok": True,
        "file": str(written),
        "session": session,
        "names": out["names"],
        "rows": {k: len(v) for k, v in built["lists"].items()},
        "dropped": built["dropped"],
    }

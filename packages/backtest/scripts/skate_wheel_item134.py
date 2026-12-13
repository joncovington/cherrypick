"""Item 134: the skate wheel against owning the same shares: the 14-day skate put, then skate calls.

The declaration is research/edge-hypotheses-plan.md section 134; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: pick the names (the skate universe's stocks today, hindsight), read their report dates,
  daily bars (put on the post-split basis by `study.splits`) and dividends, and lay out every expiry
  session from 2020 where the skate would sell the expiry two weeks out. Writes the frozen inputs
  (`plan.json`) and one chain request per candidate session (`path_requests.json`).
- `study`: run each name's wheel on its own $100,000: a cash-secured 14-day skate put at the
  screener's `by_expiry` haircut; on assignment the shares, with a 14-day skate call sold on them at
  each expiry close until they are called away; then puts again. Each week's row is the wheel less
  holding the same shares (`wheel-hold`), summed across names, judged by the declared RULE.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

from cherrypick.core import bs, fees, legbars
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import chainsource, checks, cli, common, splits
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on the weekly wheel-less-hold rows. The chains start in 2020, so there is no
#: design part: every week from 2020 is holdout, judged once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 134},
    "delta": True,
    "splits": [],
    # More than this share of the arm's eligible legs unpriced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (the plan's section 134 states each in words).
SPEC = {
    "first_entry": "2020-01-02",
    "bars_from": "2019-01-01",  # the band's warm-up before the first entry
    "account": 100_000.0,  # each name's own cash
    "fourteen": (13, 15),  # the expiry two weeks out: 14 days, 15 from a holiday Thursday
    "smoothing": 10,
    "report_gap_days": 120,
    "universe": {"min_two_sided": 0.60, "min_strikes": 15},
    "min_bars": 300,
    "split_window": 5,  # days around a split the history store records
    "split_jump": 1.8,  # a post-split close move past this near one: the calendar missed the split
    "cost_stress": 1.5,
    "cost_reported": 2.0,
    "stress_fill_frac": 0.25,
}
ARM = "wheel-hold"
NOT_FETCHED = "not fetched"
EPS = 1e-9

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json", "limit": 20},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json"},
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# ------------------------------------------------------------------------------------------------
# Pure: the calendar and the band (the skate screener's rules, as item 126 replays them).


def is_expiry_session(d: date) -> bool:
    """A Friday that trades, or the Thursday before a Friday that does not."""
    if not cal.is_trading_day(d):
        return False
    if d.weekday() == 4:
        return True
    return d.weekday() == 3 and not cal.is_trading_day(d + timedelta(days=1))


def next_report(reports: list[str], day: str) -> str | None:
    """The name's next report on or after `day`, or None when it is not known (no report before it,
    none after it, or a gap longer than a quarter allows): the screener does not enter then."""
    prev = max((r for r in reports if r < day), default=None)
    nxt = min((r for r in reports if r >= day), default=None)
    if prev is None or nxt is None:
        return None
    if (date.fromisoformat(nxt) - date.fromisoformat(prev)).days > SPEC["report_gap_days"]:
        return None
    return nxt


def fourteen_expiry(day: date, report: str) -> date | None:
    """The expiry two weeks out among those the screener lists (`skate.expiries`), when it falls
    before the next report and 13 to 15 days away; else None."""
    from cherrypick.technicals import skate

    listed = skate.expiries(day, skate.DEFAULTS["max_days"], skate.DEFAULTS["min_sessions"])
    two = listed[1] if len(listed) > 1 else None
    lo, hi = SPEC["fourteen"]
    if two is None or two.isoformat() >= report or not lo <= (two - day).days <= hi:
        return None
    return two


def sessions_to(dates: list[str], i: int, expiry: str) -> int:
    """The trading sessions after session i through the expiry."""
    n = 0
    for s in dates[i + 1 :]:
        if s > expiry:
            break
        n += 1
    return n


def band_range(highs: list[float], lows: list[float], i: int, n: int) -> float | None:
    """`technicals.skate`'s range at session i for an n-session expiry, through session i."""
    from cherrypick.technicals import skate

    w = n + SPEC["smoothing"] + 1
    if i + 1 < w:
        return None
    return skate.smoothed_range(highs[i + 1 - w : i + 1], lows[i + 1 - w : i + 1], n, SPEC["smoothing"])[-1]


def week_of(d: str) -> str:
    """The Friday of the calendar week holding `d`."""
    x = date.fromisoformat(d)
    return (x + timedelta(days=4 - x.weekday())).isoformat()


def weeks_between(first: str, last: str) -> list[str]:
    out, w = [], date.fromisoformat(week_of(first))
    end = date.fromisoformat(week_of(last))
    while w <= end:
        out.append(w.isoformat())
        w += timedelta(days=7)
    return out


def candidates(sym: str, bars: list[dict], reports: list[str], listed) -> tuple[list[dict], dict]:
    """Every expiry session from the first entry where the skate would sell the 14-day expiry, with
    the band at that close: the sessions the wheel may sell a leg on, put or call. `bars` are
    post-split daily bars (`date`, `high`, `low`, `close`, `raw_close`); `listed(day)` is the
    quality floor. A session it may not sell on is counted by why. An expiry past the last bar is not
    sold, so no leg is open at the run's end."""
    from cherrypick.technicals import skate

    dates = [b["date"] for b in bars]
    at = {d: k for k, d in enumerate(dates)}
    hi, lo = [b["high"] for b in bars], [b["low"] for b in bars]
    out, why = [], Counter()
    for i, d in enumerate(dates):
        if d < SPEC["first_entry"]:
            continue
        day = date.fromisoformat(d)
        if not is_expiry_session(day):
            continue
        if cal.is_early_close(day):
            why["half_day"] += 1
            continue
        if not listed(d):
            why["quality"] += 1
            continue
        report = next_report(reports, d)
        if report is None:
            why["report_unknown"] += 1
            continue
        e = fourteen_expiry(day, report)
        if e is None:
            why["report_first"] += 1
            continue
        exp = e.isoformat()
        if exp not in at:
            why["no_expiry_bar"] += 1
            continue
        n = sessions_to(dates, i, exp)
        rng = band_range(hi, lo, i, n)
        if rng is None:
            why["short_history"] += 1
            continue
        if (
            abs(bars[at[exp]]["raw_close"] / bars[at[exp]]["close"] - bars[i]["raw_close"] / bars[i]["close"])
            > EPS
        ):
            why["split"] += 1  # a split before the expiry: the leg's strike would not be on one basis
            continue
        days = (e - day).days
        raw = bars[i]["raw_close"] / bars[i]["close"]  # post-split price x raw = the price quoted then
        out.append(
            {
                "symbol": sym,
                "entry": d,
                "expiry": exp,
                "days": days,
                "haircut": skate.haircut_for(days, "by_expiry", skate.DEFAULTS),
                "range": round(rng * raw, 6),
            }
        )
    return out, dict(why)


# ------------------------------------------------------------------------------------------------
# Pure: one leg, sold at the band from its entry chain and held to expiry.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def pick_strike(chain, side: str, lvl: float) -> dict | None:
    """The first listed strike at or past the level (`technicals.skate.snap`)."""
    from cherrypick.technicals import skate

    right = "P" if side == "put" else "C"
    ks = chain.by[right]
    k = skate.snap(lvl + (EPS if side == "put" else -EPS), right, list(ks))
    return ks[k] if k is not None else None


def put_lots(strike: float) -> int:
    """Cash-secured lots on the name's account: the whole lots whose strike value fits it."""
    return int(SPEC["account"] // (100.0 * strike))


def sell_leg(symbol: str, chain, side: str, lvl: float, lots: int | None = None) -> dict:
    """Short options at the band level, or {"skip": why}: a put on as many lots as the account
    secures, a call on `lots`. Costs: the broker's opening fee and the suite's slippage model
    (`slip_q` the quarter-spread stress); the settlement fee is charged when it settles in the
    money. `tight` says whether the leg passes `core.legbars`' spread bar, for a reported cut."""
    if chain is None:
        return {"skip": "no chain"}
    if chain.forward is None:
        return {"skip": "no forward"}
    q = pick_strike(chain, side, lvl)
    if q is None:
        return {"skip": "no strike"}
    if side == "put":
        lots = put_lots(q["strike"])
        if lots < 1:
            return {"skip": "account too small"}
    if not lots or lots < 1:
        return {"skip": "under a lot"}
    if not legbars.two_sided(q):
        return {"skip": "one-sided"}
    delta, iv = chain.delta(q), chain.iv(q)
    if delta is None or iv is None:
        return {"skip": "no delta"}
    stress = {"tastytrade_costs": {"slippage_frac_of_spread": SPEC["stress_fill_frac"]}}
    return {
        "side": side,
        "right": q["right"],
        "strike": q["strike"],
        "lots": lots,
        "iv": iv,
        "credit": 100.0 * _mid(q) * lots,
        "fees": fees.ic_open_fee(symbol, lots, legs=1, sell_legs=1, ndigits=4),
        "slip": fees.slippage_dollars([q], lots, {}, symbol=symbol),
        "slip_q": fees.slippage_dollars([q], lots, stress, symbol=symbol),
        "delta": -100.0 * delta * lots,  # the short leg's delta in shares
        "f0": chain.forward,
        "tight": bool(legbars._tight(q["ask"] - q["bid"], _mid(q), legbars.LEG_BARS)),
    }


def leg_value(leg: dict, close: float, basis: float, day: str, expiry: str) -> float:
    """What it costs to buy the short leg back at a close: Black-76 at its entry implied vol on a
    forward kept at the entry's forward-to-close ratio before expiry, intrinsic on the expiry close."""
    k, n = leg["strike"], 100.0 * leg["lots"]
    if day >= expiry:
        return n * max(0.0, (k - close) if leg["right"] == "P" else (close - k))
    t = (date.fromisoformat(expiry) - date.fromisoformat(day)).days / 365.0
    return n * bs.price(close * basis, k, t, leg["iv"], leg["right"], 0.0)


# ------------------------------------------------------------------------------------------------
# Pure: one name's wheel, as weekly pieces of the wheel less the same shares held.


def wheel_name(
    sym: str,
    bars: list[dict],
    dividends: dict[str, float],
    cands: list[dict],
    chain_for,
    rate,
    mult: float = 1.0,
    fill: str = "model",
    tight_only: bool = False,
) -> dict:
    """One name's wheel from its first candidate session to its last bar.

    States: `cash` (no leg, or a put out) and `shares` (held, a call out or uncovered). At each
    candidate session with no leg open the wheel sells the 14-day put (in cash) or a call on its
    shares' whole lots (on shares) at the band. A chain not listed, a leg it cannot price, or a
    session that is not a candidate (a report in the way) leaves it waiting: cash earns the bill,
    shares sit uncovered. A put settling in the money buys its shares at the strike; a call settling
    in the money sells them at its strike.

    The hold side owns the share count of the wheel's current cycle: the put's lots in shares while
    in cash (the last put's while it waits), the wheel's own shares while it holds them, re-sized at
    no cost when a new put sets a new count. So each day's piece is, in cash, the put's change in
    value plus the bill on the hold's shares' value, less the shares' move and dividends; on shares,
    the call's change in value alone (the shares and their dividends are on both sides). `financed`
    is the difference in delta (the leg's entry delta, less the hold's shares in cash) times the
    post-split close's move. The capital is the hold's shares' value. Pieces add up by the week of
    the day they end on; the opening costs fall in the entry week, the settlement fee on expiry.

    `chain_for(candidate)` returns the chain, None for one the store answered empty (not listed), or
    `NOT_FETCHED`. `mult` scales every cost, `fill="quarter"` takes the quarter-spread slippage, and
    `tight_only` treats a leg outside the spread bar as unpriced."""
    # Per week: net, financed, capital-days, legs sold.
    rows: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
    ev: Counter = Counter()
    eligible: list[str] = []
    skipped: list[str] = []
    why: Counter = Counter()
    if not cands:
        return {
            "rows": {},
            "events": ev,
            "eligible": eligible,
            "skipped": skipped,
            "why": why,
            "end_state": "cash",
        }
    dates = [b["date"] for b in bars]
    adj = {b["date"]: b["close"] for b in bars}
    raw = {b["date"]: b["raw_close"] for b in bars}
    by_entry = {c["entry"]: c for c in cands}
    state, shares, count = "cash", 0.0, 0.0  # post-split shares: the wheel's, the hold side's
    leg, leg_exp, basis, prev = None, None, 1.0, None
    for d in dates[dates.index(cands[0]["entry"]) :]:
        pf = adj[d] / raw[d]  # post-split shares = raw shares / pf
        if prev is not None:
            days = (date.fromisoformat(d) - date.fromisoformat(prev)).days
            move = adj[d] - adj[prev]
            piece = 0.0
            if leg:
                piece += leg_value(leg, raw[prev], basis, prev, leg_exp) - leg_value(
                    leg, raw[d], basis, d, leg_exp
                )
            held = count if state == "cash" else 0.0  # the shares only the hold side carries
            cap = (count if state == "cash" else shares) * adj[prev]
            piece += checks.bill_on(held * adj[prev], rate(prev), days) - held * move
            piece -= held * pf * dividends.get(d, 0.0)  # a dividend is per share on its own day's basis
            leg_delta = leg["delta"] * raw[prev] / adj[prev] if leg else 0.0  # into post-split shares
            fin = (leg_delta - held) * move
            w = rows[week_of(d)]
            w[0] += piece
            w[1] += fin
            w[2] += cap * days
        if leg and d >= leg_exp:  # the expiry: settle, buying or selling the shares at the strike
            k = leg["strike"]
            itm = raw[d] < k if leg["right"] == "P" else raw[d] > k
            if itm:
                rows[week_of(d)][0] -= mult * fees.ic_expire_fee(1)
            if leg["side"] == "put":
                ev["puts settled"] += 1
                if itm:
                    ev["assigned"] += 1
                    state, shares = "shares", 100.0 * leg["lots"] / pf
                    count = shares
            else:
                ev["calls settled"] += 1
                if itm:
                    ev["called away"] += 1
                    state, shares = "cash", 0.0
            leg, leg_exp = None, None
        c = by_entry.get(d)
        if leg is None and c is not None:
            side = "put" if state == "cash" else "call"
            ch = chain_for(c)
            if ch is None:
                ev[f"{side}: not listed"] += 1
            else:
                eligible.append(d)
                if ch == NOT_FETCHED:
                    t = {"skip": NOT_FETCHED}
                elif side == "put":
                    t = sell_leg(sym, ch, "put", raw[d] - c["haircut"] * c["range"])
                else:
                    t = sell_leg(
                        sym, ch, "call", raw[d] + c["haircut"] * c["range"], int(shares * pf / 100 + EPS)
                    )
                if tight_only and "skip" not in t and not t["tight"]:
                    t = {"skip": "spread bar"}
                if "skip" in t:
                    skipped.append(d)
                    why[f"{side}: {t['skip']}"] += 1
                else:
                    leg, leg_exp, basis = t, c["expiry"], t["f0"] / raw[d]
                    if side == "put":
                        count = 100.0 * t["lots"] / pf
                    w = rows[week_of(d)]
                    w[0] -= mult * (t["fees"] + (t["slip_q"] if fill == "quarter" else t["slip"]))
                    w[3] += 1
                    ev[f"{side}s sold"] += 1
        if state == "shares" and leg is None and week_of(d) == d:
            ev["uncovered share-weeks"] += 1
        prev = d
    return {
        "rows": dict(rows),
        "events": ev,
        "eligible": eligible,
        "skipped": skipped,
        "why": why,
        "end_state": state,
    }


def weekly_rows(names: dict[str, dict], weeks: list[str]) -> list[dict]:
    """The weekly rows summed across names, a quiet week at zero. The bill and the shares' carry are
    already in `net`, so `rate` is 0; `bp` is the shares' value held that week."""
    out = []
    for w in weeks:
        net = fin = capd = 0.0
        legs = 0
        for got in names.values():
            r = got["rows"].get(w)
            if r:
                net, fin, capd, legs = net + r[0], fin + r[1], capd + r[2], legs + r[3]
        out.append(
            {
                "date": w,
                "net": round(net, 4),
                "bp": round(capd / 7.0, 2) or 1.0,
                "days": 7,
                "rate": 0.0,
                "financed": round(fin, 4),
                "entries": legs,
            }
        )
    return out


# ------------------------------------------------------------------------------------------------
# The plan (reads the history store, the store's quality report and report dates; no price).


def pick_names() -> dict:
    """Every stock in the skate universe today (hindsight), leveraged and other funds left out and
    named (item 126's list)."""
    from cherrypick.technicals import liquidity, securities, skate

    lev = set(skate.leveraged_funds())
    tradable = sorted(
        {s for s, v in liquidity.load().items() if v.get("verdict") == liquidity.TRADABLE}
        | liquidity.reference_tradable()
    )
    rows, _ = securities.latest(date.today().isoformat())
    types = {r["symbol"]: r.get("type") for r in rows}
    stocks, left = [], {}
    for s in tradable:
        ss, bs_ = s.replace("/", "."), s.replace(".", "/")
        if ss in lev or bs_ in lev:
            left[s] = "leveraged, inverse or volatility fund"
        elif (types.get(ss) or types.get(bs_)) in skate.FUND_TYPES:
            left[s] = "fund"
        else:
            stocks.append(s)
    return {
        "label": "the skate universe's stocks, today's list: hindsight",
        "names": stocks,
        "left_out": left,
    }


def fetch_reports(names: list[str], rep=None) -> dict:
    """Each stock's report dates: Yahoo's (yfinance) joined with Dolt's earnings calendar (item 126's
    reading). Read once into the plan; the study never reads them again."""
    import yfinance as yf
    from cherrypick.technicals import land

    got: dict[str, set[str]] = defaultdict(set)
    failed = []
    if rep is not None:
        rep.split("report dates", names, unit="names")
    for s in names:
        try:
            df = yf.Ticker(s.replace(".", "-")).get_earnings_dates(limit=60)
            for ts in df.index:
                got[s].add(ts.tz_convert("America/New_York").date().isoformat())
        except Exception as exc:  # noqa: BLE001 -- a name Yahoo cannot answer keeps Dolt's dates only
            failed.append(f"{s}: {type(exc).__name__}")
        if rep is not None:
            rep.advance("report dates", key=s, current=s)
    db = land._connect(land.DEFAULTS, "earnings")
    try:
        cur = db.cursor()
        marks = ",".join(["%s"] * len(names))
        cur.execute(
            f"SELECT act_symbol, date FROM earnings_calendar WHERE act_symbol IN ({marks})", list(names)
        )
        for sym, d in cur.fetchall():
            got[str(sym)].add(d.isoformat() if hasattr(d, "isoformat") else str(d)[:10])
    finally:
        db.close()
    return {
        "source": "Yahoo via yfinance, joined with Dolt earnings_calendar",
        "failed": failed,
        "dates": {s: sorted(got.get(s, set())) for s in names},
    }


def quality_years(doc: dict, sym: str, last_year: int) -> tuple[set[str], set[str]]:
    """The years from the first entry the name's chains meet the store's floor, and the years the
    quality report holds no quotes for (held to the floor chain by chain in the study)."""
    from cherrypick.backtest import storequality

    u = SPEC["universe"]
    ok, unread = set(), set()
    for y in range(int(SPEC["first_entry"][:4]), last_year + 1):
        short = storequality.meets(
            doc, sym, [str(y)], min_two_sided=u["min_two_sided"], min_strikes=u["min_strikes"]
        )
        if not short:
            ok.add(str(y))
        elif all(r.endswith("no quotes") for r in short):
            unread.add(str(y))
    return ok, unread


def split_gap(bars: list[dict], store_splits: list) -> list[str]:
    """The splits the history store records that `study.splits`' calendar did not take out of the
    post-split closes: a day-to-day close move past `split_jump` within `split_window` days of one
    (the store's own dates can sit days from the ex-date). A name with any is dropped, since its
    shares could not be carried across one."""
    dates = [b["date"] for b in bars]
    out = []
    for s in store_splits:
        d = date.fromisoformat(str(s.ex_date)[:10])
        lo = (d - timedelta(days=SPEC["split_window"])).isoformat()
        hi = (d + timedelta(days=SPEC["split_window"])).isoformat()
        for k in range(1, len(dates)):
            if lo <= dates[k] <= hi:
                r = bars[k]["close"] / bars[k - 1]["close"]
                if r > SPEC["split_jump"] or r < 1.0 / SPEC["split_jump"]:
                    out.append(d.isoformat())
                    break
    return out


def name_bars(hist, sym: str) -> list[dict]:
    """The name's daily bars from `bars_from`, on the post-split basis from `study.splits`' calendar,
    each with its raw close."""
    from cherrypick.technicals import store

    raw = [b for b in store.raw_bars(hist, sym) if b.date >= SPEC["bars_from"]]
    adj = splits.adjust_bars(sym, [splits.Bar(b.date, b.open, b.high, b.low, b.close, b.volume) for b in raw])
    return [
        {"date": a.date, "high": a.high, "low": a.low, "close": a.close, "raw_close": r.close}
        for a, r in zip(adj, raw, strict=True)
    ]


def plan_doc(rep=None) -> dict:
    """The frozen inputs: names, report dates, each name's bars, dividends and candidate sessions,
    and why any name or session is left out."""
    from cherrypick.technicals import paths as tpaths
    from cherrypick.technicals import store

    from cherrypick.backtest import paths as bpaths

    quality = json.loads((bpaths.results_dir() / "quality" / "eod_chains.json").read_text(encoding="utf-8"))
    uni = pick_names()
    reports = fetch_reports(uni["names"], rep)
    hist = store.connect(tpaths.history_db())
    names: dict[str, dict] = {}
    dropped: dict[str, object] = {}
    if rep is not None:
        rep.split("names", uni["names"], unit="names")
    try:
        for sym in uni["names"]:
            bars = name_bars(hist, sym)
            gap = split_gap(bars, store.splits(hist, sym))
            if len(bars) < SPEC["min_bars"]:
                dropped[sym] = "short history"
            elif gap:
                dropped[sym] = {"splits missing from the calendar": gap}
            else:
                good, unread = quality_years(quality, sym, int(bars[-1]["date"][:4]))
                divs, _ = store.dividends(hist, sym)
                cands, why = candidates(
                    sym, bars, reports["dates"].get(sym, []), lambda d, g=good | unread: d[:4] in g
                )
                names[sym] = {
                    "bars": [b for b in bars],
                    "unread_years": sorted(unread),
                    "skipped_sessions": why,
                    "dividends": {d.ex_date: d.amount for d in divs if d.ex_date >= SPEC["first_entry"]},
                    "candidates": cands,
                }
            if rep is not None:
                rep.advance("names", key=sym, current=sym)
    finally:
        hist.close()
    return {"spec": SPEC, "universe": uni, "reports": reports, "dropped": dropped, "names": names}


def requests() -> list[dict]:
    """One chain request per candidate session: its entry session's chain on the 14-day expiry, so
    the wheel can sell a put or a call there whichever state it reaches. Writes `plan.json` beside."""
    with study_run.reporter("134-plan", False) as rep:
        doc = plan_doc(rep)
    write_text_atomic(common.out_dir(134) / "plan.json", json.dumps(doc))
    keys = sorted(
        {(c["entry"], c["symbol"], c["expiry"]) for n in doc["names"].values() for c in n["candidates"]}
    )
    return [{"symbol": s, "expiration": x, "start": d, "through": d} for d, s, x in keys]


# ------------------------------------------------------------------------------------------------
# The study.


def meets_floor(chain) -> bool:
    """`storequality`'s floor on one chain, for a year the quality report had not read: 60% of its
    quotes two-sided and 15 strikes a side."""
    u = SPEC["universe"]
    qs = [q for side in chain.by.values() for q in side.values()]
    if not qs:
        return False
    two = sum(1 for q in qs if legbars.two_sided(q)) / len(qs)
    return two >= u["min_two_sided"] and min(len(chain.by["C"]), len(chain.by["P"])) >= u["min_strikes"]


def chain_reader(inputs, conn, unread_years: set[str]):
    """`chain_for(candidate)`: the entry session's chain; None for a path the store answered empty
    or, in a year the quality report had not read, one below the floor (not listed); `NOT_FETCHED`
    for one it never answered. Read once per candidate and kept for the name's stress runs."""
    seen: dict[tuple, object] = {}

    def chain_for(c: dict):
        key = (c["symbol"], c["entry"], c["expiry"])
        if key not in seen:
            ch = inputs.chain(conn, *key)
            if ch is None:
                st = conn.execute(
                    "SELECT status FROM eod_chain_paths "
                    "WHERE symbol = ? AND expiration = ? AND start = ? AND through = ?",
                    (c["symbol"], c["expiry"], c["entry"], c["entry"]),
                ).fetchone()
                ch = None if st and st[0] == "empty" else NOT_FETCHED
            elif c["entry"][:4] in unread_years and not meets_floor(ch):
                ch = None
            seen[key] = ch
        return seen[key]

    return chain_for


def rate_source():
    """The 3-month bill before a session (`common.rate_reader`, ten days' staleness at most)."""
    return common.rate_reader(10)


#: The runs reported beside the verdict, never judged: (name, mult, fill, tight_only).
STRESSES = (
    (f"{ARM}@costs x{SPEC['cost_stress']}", SPEC["cost_stress"], "model", False),
    (f"{ARM}@costs x{SPEC['cost_reported']}", SPEC["cost_reported"], "model", False),
    (f"{ARM}@quarter fill", 1.0, "quarter", False),
    (f"{ARM}@spread bar", 1.0, "model", True),
)


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """Each name's wheel on the chains the requests file names, then the weekly rows across names.
    Reports overall and per symbol as it goes (one count per candidate session read)."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, x, d) for s, x, d, _ in inputs.keys}
    rate = rate_source()
    rep.split(
        "candidates",
        [
            s
            for s, n in doc["names"].items()
            for c in n["candidates"]
            if (s, c["expiry"], c["entry"]) in declared
        ],
        unit="sessions",
    )
    model: dict[str, dict] = {}
    stressed: dict[str, dict[str, dict]] = {s[0]: {} for s in STRESSES}
    for sym, n in doc["names"].items():
        cands = [c for c in n["candidates"] if (sym, c["expiry"], c["entry"]) in declared]
        if not cands:
            continue
        read = chain_reader(inputs, conn, set(n["unread_years"]))

        def chain_for(c: dict, read=read, sym=sym):
            try:
                return read(c)
            finally:
                rep.advance("candidates", key=sym, current=c["entry"])

        model[sym] = wheel_name(sym, n["bars"], n["dividends"], cands, chain_for, rate)
        for name, mult, fill, tight in STRESSES:
            stressed[name][sym] = wheel_name(
                sym, n["bars"], n["dividends"], cands, read, rate, mult, fill, tight
            )
    days = [w for got in model.values() for w in got["rows"]]
    weeks = weeks_between(min(days), max(days)) if days else []
    arms = {ARM: weekly_rows(model, weeks)}
    coverage = {
        ARM: {
            "eligible": sorted(d for g in model.values() for d in g["eligible"]),
            "skipped": sorted(d for g in model.values() for d in g["skipped"]),
        }
    }
    beside_arms = {k: weekly_rows(v, weeks) for k, v in stressed.items()}
    return common.Fills(
        arms, extra={"names": model, "coverage": coverage, "beside_arms": beside_arms, "plan": doc}
    )


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for the arm: the weeks and legs it read."""
    return {"n": len(rows), "legs": sum(r.get("entries", 0) for r in rows)}


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with the arm's one-line `why`, its coverage
    from the eligible and skipped legs, and what is reported beside it: the stress runs under the
    same bars, the wheel's events, why legs were skipped, each name's sum and the count of names
    ahead and behind, names left out, and the smallest weekly difference the read weeks could detect."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 134, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    names = extra.get("names") or {}
    if names:
        side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side)) if side else {"arms": {}}
        per_name = {s: round(sum(r[0] for r in g["rows"].values()), 2) for s, g in names.items()}
        nets = [r["net"] for r in arms.get(ARM, [])]
        events: Counter = Counter()
        why: Counter = Counter()
        for g in names.values():
            events.update(g["events"])
            why.update(g["why"])
        plan = extra.get("plan") or {}
        doc["beside"] = {
            "bars": {
                k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
                for k, v in own["arms"].items()
            },
            "events": dict(events),
            "holding_shares_at_end": sorted(s for s, g in names.items() if g["end_state"] == "shares"),
            "per_name": per_name,
            "names_ahead": sum(1 for v in per_name.values() if v > 0),
            "names_behind": sum(1 for v in per_name.values() if v < 0),
            "mde_weekly_difference": core_robustness.planned_mde(nets, len(nets)) if len(nets) > 1 else None,
        }
        doc["skips"] = dict(why)
        cov = coverage.get(ARM, {})
        doc["skip_share"] = (
            round(len(cov.get("skipped", [])) / len(cov["eligible"]), 4) if cov.get("eligible") else None
        )
        doc["universe"] = {
            "names": len(plan.get("universe", {}).get("names", [])),
            "left_out": plan.get("universe", {}).get("left_out", {}),
            "dropped": plan.get("dropped", {}),
            "sessions_not_entered": {s: n["skipped_sessions"] for s, n in plan.get("names", {}).items()},
        }
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 134, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())

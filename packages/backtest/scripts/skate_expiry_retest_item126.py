"""Item 126: skating at 14 days against the screener's own cycle, back to back from each expiry.

The declaration is research/edge-hypotheses-plan.md section 126; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: pick the names, read their report dates, and lay out each name's two programs from 2021:
  at each expiry session's close, the 14-day program sells the expiry two weeks out and the
  screener's cycle sells the expiry `technicals.skate.stage_one_expiry` picks, each on the screener's
  `by_expiry` band from split-adjusted daily bars, each held to its expiry before the next. Writes the
  positions (`plan.json`) and the chain requests (`path_requests.json`, one entry session each).
- `study`: price every position's strike from its entry chain on each side, settle it at the expiry
  close, and judge each side's weekly difference (the 14-day program less the screener's cycle, each
  position marked each Friday on Black-76 at its entry implied vol and net of costs less the bill
  on its own capital, its pieces adding up to its settled net) by the
  declared RULE: the kit's three bars over one holdout part, Holm across the two sides, a coverage
  floor. Written to `{results}/results.json` with what is reported beside it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, fees, legbars, treasury
from cherrypick.core import calendar as cal
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = (
    {
        "on": "2026-12-09",
        "what": "A leg is sold when its quote is two-sided; core.legbars' spread bar (10% of the mid or "
        "a nickel, set from intraday readings) no longer skips it, and the weeks of the positions whose "
        "legs pass it are reported beside the verdict, never judged.",
        "why": "The bar was set from intraday readings and the store holds end-of-day quotes; item "
        "125's first result (its coverage and skip reasons) prompted the same change there that "
        "day. This study's first run, on the bar, finished that day and its result was not opened "
        "in deciding the change; its recorded status word, not its figures, was seen afterwards.",
        "decided": "user, 2026-12-09, after reading item 125's first result",
        "before_read": False,
    },
)

#: The kit's three bars on each side's weekly rows. The suite's split is 2020-01-01; chains before
#: 2021 cannot be fetched, so there is no design part: every week from 2021 is holdout, judged once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 126},
    "delta": True,
    "splits": [],
    # Holm across the two sides, on each side's capital and delta p.
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    # More than this share of a side's eligible positions unpriced is no verdict for that side.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (the plan's section 126 states each in words).
SPEC = {
    "first_entry": "2021-01-04",
    "fourteen": (13, 15),  # the expiry two weeks out: 14 days, 15 from a holiday Thursday
    "smoothing": 10,
    "cost_stress": 1.5,  # reported beside the verdict, never judged
    "cost_reported": 2.0,
    "stress_fill_frac": 0.25,
    "universe": {"min_two_sided": 0.60, "min_strikes": 15},
    "report_gap_days": 120,
}
SIDES = ("put", "call")
PROGRAMS = ("14d", "screener")
JUDGED = tuple(f"{s}:14d-screener" for s in SIDES)
EPS = 1e-9

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: judges no trades shows in minutes, not after the whole fetch (#1072); the queue's study-first
#: rule runs the smoke as soon as the sample is in.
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


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item126"
    d.mkdir(parents=True, exist_ok=True)
    return d


def chain_store():
    import sqlite3

    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


# ------------------------------------------------------------------------------------------------
# Pure: the calendar, the screener's picks and the schedule.


def is_expiry_session(d: date) -> bool:
    """A Friday that trades, or the Thursday before a Friday that does not."""
    if not cal.is_trading_day(d):
        return False
    if d.weekday() == 4:
        return True
    return d.weekday() == 3 and not cal.is_trading_day(d + timedelta(days=1))


def next_report(reports: list[str], day: str) -> str | None:
    """The name's next report date on or after `day`, or None when it is not known: no report
    before it to anchor on, none after it, or a gap longer than a quarter allows. The screener does
    not enter a name whose next report is unknown."""
    prev = max((r for r in reports if r < day), default=None)
    nxt = min((r for r in reports if r >= day), default=None)
    if prev is None or nxt is None:
        return None
    if (date.fromisoformat(nxt) - date.fromisoformat(prev)).days > SPEC["report_gap_days"]:
        return None
    return nxt


def program_expiry(program: str, day: date, report: str) -> date | None:
    """The expiry `program` sells at `day`'s close, from the expiries the screener lists that day
    (`skate.expiries`), none on or after the next report (the screener's rule): the 14-day program
    the one two weeks out, the screener's cycle the one `skate.stage_one_expiry` picks."""
    from cherrypick.technicals import skate

    listed = skate.expiries(day, skate.DEFAULTS["max_days"], skate.DEFAULTS["min_sessions"])
    allowed = [e for e in listed if e.isoformat() < report]
    if program == "14d":
        lo, hi = SPEC["fourteen"]
        two = listed[1] if len(listed) > 1 else None
        return two if two in allowed and lo <= (two - day).days <= hi else None
    got = skate.stage_one_expiry([e.isoformat() for e in allowed], day)
    return date.fromisoformat(got) if got else None


def sessions_to(dates: list[str], i: int, expiry: str) -> int:
    """N: the trading sessions after session i through the expiry."""
    n = 0
    for s in dates[i + 1 :]:
        if s > expiry:
            break
        n += 1
    return n


def band_range(highs: list[float], lows: list[float], i: int, n: int) -> float | None:
    """`technicals.skate`'s range at session i for an n-session expiry: the SMA of the highest high
    less the lowest low over n sessions, through session i."""
    from cherrypick.technicals import skate

    w = n + SPEC["smoothing"] + 1
    if i + 1 < w:
        return None
    return skate.smoothed_range(highs[i + 1 - w : i + 1], lows[i + 1 - w : i + 1], n, SPEC["smoothing"])[-1]


def plan_name(sym: str, bars: list, reports: list[str], listed) -> tuple[list[dict], dict]:
    """One name's positions under both programs. `bars` are the split-adjusted daily bars (date,
    high, low, close, price_factor); `listed(day)` says whether that session's chains may be read
    (the quality floor). Each program enters at an expiry session's close once its last position has
    expired (on that session or before), sells the expiry `program_expiry` picks on the screener's
    `by_expiry` band, and holds it; a day it cannot enter, it waits for the next expiry session. An
    expiry past the last bar is not sold (`no_expiry_bar`), so both programs run to the same last
    close and neither settles past the other."""
    from cherrypick.technicals import skate

    dates = [b.date for b in bars]
    at = {d: k for k, d in enumerate(dates)}
    hi, lo, cl = [b.high for b in bars], [b.low for b in bars], [b.close for b in bars]
    pf = [b.price_factor for b in bars]
    # Each week's last session: where an open position is marked.
    week_end = {d for k, d in enumerate(dates) if k + 1 == len(dates) or week_of(dates[k + 1]) != week_of(d)}
    out: list[dict] = []
    why: dict[str, Counter] = {p: Counter() for p in PROGRAMS}
    free = dict.fromkeys(PROGRAMS, "")
    for i, d in enumerate(dates):
        if d < SPEC["first_entry"]:
            continue
        day = date.fromisoformat(d)
        if not is_expiry_session(day):
            continue
        for p in PROGRAMS:
            if d < free[p]:
                continue
            w = why[p]
            if cal.is_early_close(day):
                w["half_day"] += 1
                continue
            if not listed(d):
                w["quality"] += 1
                continue
            report = next_report(reports, d)
            if report is None:
                w["report_unknown"] += 1
                continue
            e = program_expiry(p, day, report)
            if e is None:
                w["report_first" if p == "14d" else "no_expiry"] += 1
                continue
            exp = e.isoformat()
            j = at.get(exp)
            if j is None:
                w["no_expiry_bar"] += 1
                continue
            if abs(pf[j] - pf[i]) > EPS:
                w["split"] += 1
                continue
            n = sessions_to(dates, i, exp)
            rng = band_range(hi, lo, i, n)
            if rng is None:
                w["short_history"] += 1
                continue
            days = (e - day).days
            raw = 1.0 / pf[i]  # adjusted price x raw = the price that session quoted
            out.append({
                "program": p, "symbol": sym, "entry": d, "expiry": exp, "n": n, "days": days,
                "haircut": skate.haircut_for(days, "by_expiry", skate.DEFAULTS),
                "haircut_fixed": float(skate.DEFAULTS["haircut"]),
                "close": round(cl[i] * raw, 6), "settle": round(cl[j] * raw, 6),
                "range": round(rng * raw, 6),
                "marks": [[dates[k], round(cl[k] * raw, 6)] for k in range(i + 1, j) if dates[k] in week_end],
            })  # fmt: skip
            free[p] = exp
    return out, {p: dict(c) for p, c in why.items()}


def path_requests(entries: list[dict]) -> list[dict]:
    """One request per position: its entry session's chain on its expiry, ordered by entry so the
    20-path sample holds whole early weeks for the smoke. Both programs' positions on one name, day
    and expiry share a request."""
    keys = sorted({(e["entry"], e["symbol"], e["expiry"]) for e in entries})
    return [{"symbol": s, "expiration": x, "start": d, "through": d} for d, s, x in keys]


def level(e: dict, side: str, haircut: float) -> float:
    off = haircut * e["range"]
    return e["close"] - off if side == "put" else e["close"] + off


def week_of(d: str) -> str:
    """The Friday of the calendar week holding `d`: the week a position settling on `d` counts in."""
    x = date.fromisoformat(d)
    return (x + timedelta(days=4 - x.weekday())).isoformat()


def weeks_between(first: str, last: str) -> list[str]:
    out, w = [], date.fromisoformat(week_of(first))
    end = date.fromisoformat(week_of(last))
    while w <= end:
        out.append(w.isoformat())
        w += timedelta(days=7)
    return out


# ------------------------------------------------------------------------------------------------
# Pure: one leg, entered at the entry chain, held to expiry.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def spread_ok(q: dict | None) -> bool:
    """`core.legbars`' spread bar on one leg: two-sided, within 10% of its mid or a nickel. The store
    holds no open interest, so that bar is not read."""
    return bool(q) and legbars.two_sided(q) and legbars._tight(q["ask"] - q["bid"], _mid(q), legbars.LEG_BARS)


def pick_strike(chain, side: str, lvl: float) -> dict | None:
    """The first listed strike at or below the level for a put, at or above it for a call
    (`technicals.skate.snap`)."""
    from cherrypick.technicals import skate

    right = "P" if side == "put" else "C"
    ks = chain.by[right]
    k = skate.snap(lvl + (EPS if side == "put" else -EPS), right, list(ks))
    return ks[k] if k is not None else None


def leg_trade(symbol: str, chain, side: str, lvl: float, settle: float, close: float) -> dict:
    """One short option at the band level, held to expiry and settled at intrinsic, or {"skip": why}.
    Costs: the broker's opening fee, the suite's slippage model, the settlement fee in the money;
    `slip_q` is the same leg at a quarter of the spread, for the stress fill. Any two-sided quote is
    sold, its spread charged by the costs; `tight` says whether it passes `core.legbars`' spread bar,
    for the weeks reported beside the verdict."""
    if chain is None:
        return {"skip": "no chain"}
    if chain.forward is None:
        return {"skip": "no forward"}
    q = pick_strike(chain, side, lvl)
    if q is None:
        return {"skip": "no strike"}
    if not legbars.two_sided(q):
        return {"skip": "one-sided"}
    delta = chain.delta(q)
    if delta is None:
        return {"skip": "no delta"}
    k = q["strike"]
    owed = 100.0 * max(0.0, (k - settle) if q["right"] == "P" else (settle - k))
    credit = 100.0 * _mid(q)
    slip = fees.slippage_dollars([q], 1, {}, symbol=symbol)
    slip_q = fees.slippage_dollars(
        [q], 1, {"tastytrade_costs": {"slippage_frac_of_spread": SPEC["stress_fill_frac"]}}, symbol=symbol
    )
    fee = fees.ic_open_fee(symbol, 1, legs=1, sell_legs=1, ndigits=4)
    settlement = fees.ic_expire_fee(1) if owed > 0 else 0.0
    return {
        "strike": k, "credit": credit, "owed": owed, "fees": fee, "slip": slip, "slip_q": slip_q,
        "settlement": settlement, "net": credit - owed - fee - slip - settlement,
        "delta": -100.0 * delta, "f0": chain.forward, "bp": 100.0 * (k if side == "put" else close),
        "iv": chain.iv(q), "right": q["right"], "tight": spread_ok(q),
    }  # fmt: skip


def cost_net(t: dict, mult: float = 1.0, fill: str = "model") -> float:
    """A leg's net with its costs scaled by `mult`, at the model fill or the quarter-spread fill."""
    slip = t["slip_q"] if fill == "quarter" else t["slip"]
    return t["credit"] - t["owed"] - mult * (t["fees"] + slip + t["settlement"])


def excess(p: dict, leg: str = "trade", mult: float = 1.0, fill: str = "model") -> float:
    """A position's net less the bill on its own capital over its own days: what it earned beyond the
    cash it tied up, so a program that sits flat more often is not paid for it."""
    t = p[leg]
    return cost_net(t, mult, fill) - ck.bill_on(t["bp"], p["rate"], p["days"])


def weekly_path(p: dict, leg: str = "trade", mult: float = 1.0, fill: str = "model") -> list[tuple]:
    """A position's weeks: `(week, excess, delta move, capital-days)` for each calendar week it is open.
    Each Friday's close (`marks`) prices the option with Black-76 at its entry implied vol, on a
    forward kept at the entry's forward-to-close ratio, and the expiry settles it at intrinsic. Its
    opening costs fall in the entry week and the settlement fee in the expiry week; the bill on its
    capital accrues by the days in each week. The pieces add up to the position's `excess`, and the
    delta moves to its entry delta times the forward's change, so only the timing inside a position
    uses the model."""

    t = p[leg]
    k, right, iv, bp = t["strike"], t["right"], t["iv"], t["bp"]
    expiry = date.fromisoformat(p["expiry"])
    basis = t["f0"] / p["close"]
    open_cost = mult * (t["fees"] + (t["slip_q"] if fill == "quarter" else t["slip"]))
    out = [(week_of(p["entry"]), -open_cost, 0.0, 0.0)]
    prev_v, prev_f, prev_d = t["credit"], t["f0"], date.fromisoformat(p["entry"])
    for d, close in [*p["marks"], (p["expiry"], None)]:
        day = date.fromisoformat(d)
        if close is None:  # the expiry: intrinsic on the settlement close
            v, f = t["owed"], p["settle"]
        else:
            f = close * basis
            v = 100.0 * bs.price(f, k, (expiry - day).days / 365.0, iv, right, 0.0)
        days = (day - prev_d).days
        piece = prev_v - v - ck.bill_on(bp, p["rate"], days)
        if close is None:
            piece -= mult * t["settlement"]
        out.append((week_of(d), piece, t["delta"] * (f - prev_f), bp * days))
        prev_v, prev_f, prev_d = v, f, day
    return out


def weekly_rows(
    a: list[dict], b: list[dict], weeks: list[str], *, a_leg: str = "trade", mult: float = 1.0,
    fill: str = "model",
) -> list[dict]:  # fmt: skip
    """One row per calendar week in `weeks`, a quiet week at zero: `a`'s positions' marked excess in
    that week (`weekly_path`) less `b`'s, and `financed` the same difference of their delta moves.
    Each position's bill is already taken, so `rate` is 0; `bp` is the capital `b` held that week
    (`a`'s when `b` is empty), for the rows file only."""
    net: dict[str, float] = defaultdict(float)
    fin: dict[str, float] = defaultdict(float)
    cap: dict[str, dict[str, float]] = {"a": defaultdict(float), "b": defaultdict(float)}
    count: Counter = Counter()
    for ps, sign, leg, side in ((a, 1.0, a_leg, "a"), (b, -1.0, "trade", "b")):
        for p in ps:
            count[week_of(p["expiry"])] += 1
            for w, x, dm, capdays in weekly_path(p, leg, mult, fill):
                net[w] += sign * x
                fin[w] += sign * dm
                cap[side][w] += capdays / 7.0
    held = cap["b"] if b else cap["a"]
    return [
        {
            "date": w,
            "net": round(net[w], 4),
            "bp": round(held[w], 2) or 1.0,
            "days": 7,
            "rate": 0.0,
            "financed": round(fin[w], 4),
            "entries": count[w],
        }  # fmt: skip
        for w in weeks
    ]


def price_positions(entries: list[dict], chain_for, rate) -> tuple[dict, dict]:
    """Each side's priced positions per program, and each side's coverage: a position is eligible when
    its chain is listed (`chain_for` returns it; None is not listed; LookupError, never answered, is
    skipped), and skipped when its leg cannot be priced. Unlisted positions are counted by program
    and year (`unlisted`). A name-year where more than half of either program's positions are
    unlisted is a name whose expiries that program could not trade that year: it is dropped from both
    programs (`dropped_name_years`), so neither is judged on weeks the other could not hold. The
    14-day program's leg at the screener's fixed haircut is priced beside it where it can be (`alt`,
    None where not), never deciding."""
    seen: Counter = Counter()  # (symbol, year, program, listed | unlisted)
    unlisted: Counter = Counter()  # "program year"
    kept: list[tuple[tuple, dict, dict]] = []  # (name-year, entry, {side: leg or {"skip": why}})
    for e in entries:
        ny = (e["symbol"], e["entry"][:4])
        try:
            chain = chain_for(e)
        except LookupError:
            seen[(*ny, e["program"], "listed")] += 1
            kept.append((ny, e, dict.fromkeys(SIDES, {"skip": "not fetched"})))
            continue
        if chain is None:
            seen[(*ny, e["program"], "unlisted")] += 1
            unlisted[f"{e['program']} {ny[1]}"] += 1
            continue
        seen[(*ny, e["program"], "listed")] += 1
        legs = {}
        for s in SIDES:
            t = leg_trade(e["symbol"], chain, s, level(e, s, e["haircut"]), e["settle"], e["close"])
            if "skip" not in t and e["program"] == "14d":
                alt = leg_trade(
                    e["symbol"], chain, s, level(e, s, e["haircut_fixed"]), e["settle"], e["close"]
                )
                t["alt"] = None if "skip" in alt else alt
            legs[s] = t
        kept.append((ny, e, legs))
    dropped = sorted(
        f"{sym} {y}"
        for sym, y in {(k[0], k[1]) for k in seen}
        if any(seen[(sym, y, p, "unlisted")] > seen[(sym, y, p, "listed")] for p in PROGRAMS)
    )
    gone = {tuple(d.split(" ")) for d in dropped}
    got = {s: {p: [] for p in PROGRAMS} for s in SIDES}
    cover = {s: {"eligible": [], "skipped": [], "why": Counter(), "by_program": Counter()} for s in SIDES}
    for ny, e, legs in kept:
        if ny in gone:
            continue
        for s in SIDES:
            c, t = cover[s], legs[s]
            c["eligible"].append(e["entry"])
            c["by_program"][f"{e['program']} eligible"] += 1
            if "skip" in t:
                c["skipped"].append(e["entry"])
                c["why"][f"{e['program']}: {t['skip']}"] += 1
                c["by_program"][f"{e['program']} skipped"] += 1
                continue
            p = {k: e[k] for k in ("program", "symbol", "entry", "expiry", "days", "settle", "close")}
            p["marks"] = e["marks"]
            alt = t.pop("alt", None)
            p["rate"], p["trade"] = rate(e["entry"]), t
            if e["program"] == "14d":
                p["alt"] = alt
            got[s][e["program"]].append(p)
    for s in SIDES:
        cover[s]["unlisted"] = dict(sorted(unlisted.items()))
        cover[s]["dropped_name_years"] = dropped
    return got, cover


# ------------------------------------------------------------------------------------------------
# The kit's verdict and what is reported beside it.


def rate_reader():
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > 10:
                raise SystemExit(f"no Treasury 3-month yield within 10 days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm: the weeks and positions it read."""
    return {"n": len(rows), "entries": sum(r.get("entries", 0) for r in rows)}


def _reported_rule() -> dict:
    """The rule for what is reported beside the verdict: the same bars, no Holm and no coverage floor
    (those belong to the judged sides)."""
    return {k: v for k, v in RULE.items() if k not in ("holm", "coverage")}


def _bucket(days: int) -> str:
    return "up to 14" if days <= 14 else "15-29" if days < 30 else "30-44" if days < 45 else "45-60"


def beside(got: dict, weeks: list[str], window_days: int, rep: core_progress.Reporter | None = None) -> dict:
    """Everything reported beside the verdict, per side: each program's own positions under the same
    bars, the 14-day program at the screener's fixed haircut against the screener's cycle (on the
    14-day positions whose fixed-haircut leg priced), the difference at 1.5 and 2 times the costs and
    at the quarter-spread fill, the positions whose legs pass `core.legbars`' spread bar
    (`@spread bar`, with each program's share), the screener's cycle's days-to-expiry mix, each
    program's days in the market, the per-name sign count, each name-half's mean difference, and the
    smallest weekly difference the read weeks could detect (`core.robustness.planned_mde`)."""
    out: dict = {}
    for s in SIDES:
        a, b = got[s]["14d"], got[s]["screener"]
        if rep is not None:
            rep.at("bars", s)
        if not a and not b:
            out[s] = {"read": "nothing: the side held no priced positions"}
            if rep is not None:
                rep.advance("bars", key=s)
            continue
        arms = {"14d": weekly_rows(a, [], weeks), "screener": weekly_rows(b, [], weeks)}
        arms["14d@fixed haircut - screener"] = weekly_rows(
            [p for p in a if p.get("alt")], b, weeks, a_leg="alt"
        )
        for m in (SPEC["cost_stress"], SPEC["cost_reported"]):
            arms[f"14d-screener@costs x{m}"] = weekly_rows(a, b, weeks, mult=m)
        arms["14d-screener@quarter fill"] = weekly_rows(a, b, weeks, fill="quarter")
        tight = {k: [p for p in ps if p["trade"]["tight"]] for k, ps in (("14d", a), ("screener", b))}
        if tight["14d"] or tight["screener"]:
            arms["14d-screener@spread bar"] = weekly_rows(tight["14d"], tight["screener"], weeks)
        arms = {k: v for k, v in arms.items() if v}
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), arms))
        if rep is not None:
            rep.advance("bars", key=s)
        per_name: dict[str, float] = defaultdict(float)
        for ps, sign in ((a, 1.0), (b, -1.0)):
            for p in ps:
                per_name[p["symbol"]] += sign * excess(p)
        halves: dict[int, list[float]] = defaultdict(list)
        for sym, v in per_name.items():
            halves[core_robustness.name_half(sym)].append(v)
        diff = [r["net"] for r in weekly_rows(a, b, weeks)]
        n_names = len(per_name)
        out[s] = {
            "bars": {
                k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
                for k, v in own["arms"].items()
            },
            "screener_days_to_expiry": dict(Counter(_bucket(p["days"]) for p in b)),
            "spread_bar_share": {
                k: round(len(tight[k]) / len(ps), 4) if ps else None
                for k, ps in (("14d", a), ("screener", b))
            },  # fmt: skip
            "days_in_market_share": {
                k: round(sum(p["days"] for p in ps) / (n_names * window_days), 4)
                if n_names and window_days
                else None
                for k, ps in (("14d", a), ("screener", b))
            },
            "names_14d_ahead": sum(1 for v in per_name.values() if v > 0),
            "names_14d_behind": sum(1 for v in per_name.values() if v < 0),
            "names": n_names,
            "name_halves_mean_difference": {str(h): sum(v) / len(v) for h, v in sorted(halves.items())},
            "mde_weekly_difference": core_robustness.planned_mde(diff, len(diff)) if len(diff) > 1 else None,
        }
    return out


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it.
    `coverage` is each arm's eligible and skipped entry dates; without it every row counts as one
    eligible entry with none skipped."""
    if coverage is None:
        coverage = {a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()}
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 126, **block}
    # Everything reported beside the verdict covers only the parts each arm's verdict read.
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    # Year by year over the same parts, with the market each year: reported, never judged (#1770).
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def rows_file(arms: dict[str, list[dict]], doc: dict) -> list[dict]:
    """The rows file beside the result (`study.rows`): each arm's weekly rows over the run, cut to the
    parts its verdict read, under the one fill `model`, so the study can be compared with others."""
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study="item126", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


# ------------------------------------------------------------------------------------------------
# The plan (reads the history store, the store's quality report, report dates; no price).


def pick_names() -> dict:
    """The names: every stock in the skate universe today (hindsight), leveraged and other funds
    left out and named."""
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
        ss, bs = s.replace("/", "."), s.replace(".", "/")
        if ss in lev or bs in lev:
            left[s] = "leveraged, inverse or volatility fund"
        elif (types.get(ss) or types.get(bs)) in skate.FUND_TYPES:
            left[s] = "fund"
        else:
            stocks.append(s)
    return {
        "label": "the skate universe's stocks, today's list: hindsight",
        "names": stocks,
        "left_out": left,
    }


def quality_years(doc: dict, sym: str) -> tuple[set[str], set[str]]:
    """The years the name's chains meet the store's quality floor (`storequality.meets`) in the
    store's quality report `doc`, and the years the report holds no quotes for at all (not fetched
    yet: the study holds them to the floor on what it fetches)."""
    from cherrypick.backtest import storequality

    u = SPEC["universe"]
    ok, unread = set(), set()
    for y in range(int(SPEC["first_entry"][:4]), date.today().year + 1):
        short = storequality.meets(
            doc, sym, [str(y)], min_two_sided=u["min_two_sided"], min_strikes=u["min_strikes"]
        )
        if not short:
            ok.add(str(y))
        elif all(r.endswith("no quotes") for r in short):
            unread.add(str(y))
    return ok, unread


def fetch_reports(names: list[str], rep: core_progress.Reporter | None = None) -> dict:
    """Each stock's report dates: Yahoo's (yfinance) joined with Dolt's earnings calendar, so a date
    one source misses the other may hold. Read once into the results folder; the study never reads
    them again."""
    import yfinance as yf
    from cherrypick.technicals import land

    got: dict[str, set[str]] = defaultdict(set)
    failed = []
    if rep is not None:
        rep.split("report dates", names, unit="names")
    for s in names:
        if rep is not None:
            rep.at("report dates", s)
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
    return {"source": "Yahoo via yfinance, joined with Dolt earnings_calendar", "failed": failed,
            "dates": {s: sorted(got.get(s, set())) for s in names}}  # fmt: skip


def plan(rep=None) -> dict:
    from cherrypick.technicals import paths as tpaths
    from cherrypick.technicals import skate, store

    from cherrypick.backtest import paths as bpaths

    quality = json.loads((bpaths.results_dir() / "quality" / "eod_chains.json").read_text(encoding="utf-8"))
    uni = pick_names()
    names = uni["names"]
    reports = fetch_reports(names, rep)
    hist = store.connect(tpaths.history_db())
    entries: list[dict] = []
    dropped: dict[str, dict] = {}
    if rep is not None:
        rep.split("names", names, unit="names")
    try:
        for sym in names:
            bars = skate.price_bars(hist, sym)
            if len(bars) < 300:
                dropped[sym] = {"short history": 1}
            else:
                good, unread = quality_years(quality, sym)

                def listed(d: str, good: set[str] = good, unread: set[str] = unread) -> bool:
                    return d[:4] in good or d[:4] in unread

                got, why = plan_name(sym, bars, reports["dates"].get(sym, []), listed)
                for e in got:
                    # A year the store had not read is held to the floor by the study, on what it fetched.
                    e["unread"] = e["entry"][:4] in unread
                entries += got
                dropped[sym] = why
            if rep is not None:
                rep.advance("names", key=sym)
    finally:
        hist.close()
    entries.sort(key=lambda e: (e["entry"], e["symbol"], e["program"]))
    return {"spec": SPEC, "universe": uni, "reports": reports, "dropped": dropped, "entries": entries}


def cmd_plan(args) -> int:
    out = Path(args.out).parent if args.out else out_dir()
    with study_run.reporter("126-plan", False) as rep:
        doc = plan(rep)
    write_text_atomic(out / "plan.json", json.dumps(doc))
    path = Path(args.out) if args.out else out / "path_requests.json"
    write_text_atomic(path, json.dumps({"requests": path_requests(doc["entries"])}, indent=1))
    print(
        json.dumps(
            {"written": str(path), "positions": len(doc["entries"]), "names": len(doc["universe"]["names"])}
        )
    )
    return 0


# ------------------------------------------------------------------------------------------------
# The study.


def chain_reader(inputs: Inputs, conn):
    """`chain_for(entry)`: the entry session's chain, None for a path the store answered empty (not
    listed), LookupError for one it never answered. A path an earlier study already fetched counts as
    answered when the session has quotes."""

    def chain_for(e: dict):
        ch = inputs.chain(conn, e["symbol"], e["entry"], e["expiry"])
        if ch is not None:
            return ch
        st = conn.execute(
            "SELECT status FROM eod_chain_paths "
            "WHERE symbol = ? AND expiration = ? AND start = ? AND through = ?",
            (e["symbol"], e["expiry"], e["entry"], e["entry"]),
        ).fetchone()
        if st and st[0] == "empty":
            return None
        raise LookupError(f"{e['symbol']} {e['expiry']} on {e['entry']} not answered")

    return chain_for


def fetched_floor(
    conn, entries: list[dict], rep: core_progress.Reporter | None = None
) -> dict[str, list[str]]:
    """The quality floor on each name-year the plan could not read, measured as `storequality`
    measures a year but on the chains the study fetched for it: why each such name-year falls short.
    A name-year with nothing fetched is not judged here; its positions are unlisted or skipped as
    they come."""
    from cherrypick.backtest import storequality

    agg: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])  # rows, two-sided, chains
    unread = [e for e in entries if e.get("unread")]
    if rep is not None:
        rep.split("quality floor", [e["symbol"] for e in unread], unit="positions")
    for e in unread:
        if rep is not None:
            rep.advance("quality floor", key=e["symbol"], current=e["entry"])
        n, two = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN bid > 0 AND ask >= bid THEN 1 ELSE 0 END) "
            "FROM eod_chain_quotes WHERE symbol = ? AND session = ? AND expiration = ?",
            (e["symbol"], e["entry"], e["expiry"]),
        ).fetchone()
        if n:
            a = agg[(e["symbol"], e["entry"][:4])]
            a[0], a[1], a[2] = a[0] + n, a[1] + (two or 0), a[2] + 1
    u = SPEC["universe"]
    out = {}
    for (sym, y), (n, two, chains) in sorted(agg.items()):
        year = {"two_sided": round(two / n, 4), "strikes_per_chain": round(n / chains / 2, 1)}
        short = storequality.meets(
            {"quotes": {sym: {y: year}}},
            sym,
            [y],
            min_two_sided=u["min_two_sided"],
            min_strikes=u["min_strikes"],
        )
        if short:
            out[f"{sym} {y}"] = short
    return out


def trades(inputs: Inputs, conn, rep: core_progress.Reporter, rate) -> dict:
    """Every position the requests file names, priced on each side: each side's positions per program
    and its coverage, the weeks the run spans, and its length in days. Reports overall and per
    symbol as it goes."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, x, d) for s, x, d, _ in inputs.keys}
    entries = [e for e in doc["entries"] if (e["symbol"], e["expiry"], e["entry"]) in declared]
    floor = fetched_floor(conn, entries, rep)
    entries = [e for e in entries if f"{e['symbol']} {e['entry'][:4]}" not in floor]
    rep.split("positions", [e["symbol"] for e in entries], unit="positions")
    read = chain_reader(inputs, conn)

    def chain_for(e: dict):
        try:
            return read(e)
        finally:
            rep.advance("positions", key=e["symbol"], current=e["entry"])

    got, cover = price_positions(entries, chain_for, rate)
    if not entries:
        return {"got": got, "coverage": cover, "floor": floor, "weeks": [], "window_days": 0}
    first, last = min(e["entry"] for e in entries), max(e["expiry"] for e in entries)
    days = (date.fromisoformat(last) - date.fromisoformat(first)).days
    return {
        "got": got,
        "coverage": cover,
        "floor": floor,
        "weeks": weeks_between(first, last),
        "window_days": days,
    }


def study_doc(inputs: Inputs, conn, rep: core_progress.Reporter, rate) -> tuple[dict, dict]:
    """The whole study on what `inputs` declares: the judged arms and the result document."""
    t = trades(inputs, conn, rep, rate)
    got, weeks = t["got"], t["weeks"]
    arms = {f"{s}:14d-screener": weekly_rows(got[s]["14d"], got[s]["screener"], weeks) for s in SIDES}
    coverage = {f"{s}:14d-screener": {k: t["coverage"][s][k] for k in ("eligible", "skipped")} for s in SIDES}
    # The kit's bars on the verdict and on each side's tables beside it: seconds each, counted.
    rep.split("bars", ["verdict", *SIDES], unit="tables")
    rep.at("bars", "verdict")
    doc = result_doc(arms, coverage)
    rep.advance("bars", key="verdict")
    doc["beside"] = beside(got, weeks, t["window_days"], rep)
    doc["skips"] = {s: dict(t["coverage"][s]["why"]) for s in SIDES}
    # The coverage floor pools both programs; each program's own skip share is reported beside it.
    doc["skip_share_by_program"] = {
        s: {
            p: round(c[f"{p} skipped"] / c[f"{p} eligible"], 4) if c[f"{p} eligible"] else None
            for p in PROGRAMS
            for c in [t["coverage"][s]["by_program"]]
        }
        for s in SIDES
    }
    # Listing is the same on both sides: unlisted positions by program and year, and the name-years
    # dropped from both programs because one program's were mostly unlisted.
    doc["unlisted"] = t["coverage"][SIDES[0]]["unlisted"]
    doc["dropped_name_years"] = t["coverage"][SIDES[0]]["dropped_name_years"]
    doc["below_floor_when_fetched"] = t["floor"]
    doc["inputs"] = inputs.fingerprint(conn)
    return arms, doc


def cmd_study(args) -> int:
    results = out_dir()
    inputs = Inputs(results / "path_requests.json")
    conn = chain_store()
    try:
        with study_run.reporter(126, args.smoke) as rep:
            arms, doc = study_doc(inputs, conn, rep, rate_reader())
    finally:
        conn.close()
    kit_rows.write(Path(args.out).parent if args.out else results, rows_file(arms, doc), smoke=args.smoke)
    return study_run.write_result(doc, smoke=args.smoke, results=results, out=args.out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    for name, fn in (("plan", cmd_plan), ("study", cmd_study)):
        p = sub.add_parser(name)
        p.add_argument("--out", default=None)
        if name == "study":
            p.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

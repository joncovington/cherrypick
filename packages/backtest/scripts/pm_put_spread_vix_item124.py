"""Item 124: item 123's put spread sold only when D-1's VIX close is above 18, on sessions not yet read.

The declaration is research/edge-hypotheses-plan.md section 124; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

**The rule.** Item 123's trade with a session filter. A session is eligible when it is a regular full
session (early closes left out) from `WINDOW["from"]` through `WINDOW["through"]`, the store records a
same-day SPXW expiry for it (`vendor_unlisted_days` does not hold it), and Cboe's VIX close on the
session before it is above `VIX_FLOOR`. On each, at the 14:00 ET sample of the same-day expiry:

- the expected move is 0.85 of the at-the-money straddle at mid (`EM_MULT`): the call's and the
  put's mids at the listed strike nearest spot that quotes both two-sided (the lower strike on a tie);
- sell the highest two-sided put at or below spot less the expected move, and buy the put `WIDTH`
  points under it. One spread. The credit must lie between zero and the width.

Every judged session is holdout under the suite's 2020-01-01 split, judged once: there is no design
part. Four arms on the same entries, Holm across them:

- `hold`: held to the session's close and cash-settled ($5 per in-the-money leg).
- `stop1`, `stop2`, `stop3`: bought back at the first minute from 14:01 through 15:59 whose buy-back
  mid is at least 2 (3, 4) times the entry credit, both legs two-sided: a loss of one (two, three)
  credits before costs. Held to the close otherwise.

Each fill is mid less core's slippage (`fees.slippage_dollars`, the verdict fill) with core's fee
schedule, under `COSTS`, never the home config. The kit's three bars judge each arm (`RULE`): the delta
bar subtracts the spread's entry delta in index shares, financed on the same capital from the 14:00
spot to the exit. Everything reported beside the verdict covers only the parts each arm's verdict read.

The same filter over item 123's sessions (`SEEN`, already read) is replayed and reported beside the
verdict, never judged.

- `study`: one run over the store, written to `{results}/results.json`.
- `study --smoke`: the first `SMOKE_SESSIONS` judged sessions, to `smoke.json`, never a verdict.

Reads only `SPX-60s-full.db` (the full set's same-day store: quotes, spot, closes, unlisted days), the
Treasury curve (the bill) and Cboe's VIX closes (the filter).
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import math
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import fees, robustness
from cherrypick.core import progress as core_progress

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.reported import only_read, read_parts

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on each arm, over one run. The suite's split is 2020-01-01 (design 2000-2019,
#: holdout 2020 on); the store's same-day sessions start in 2020, so there is no design part: every
#: judged session is holdout, judged once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 124},
    "delta": True,
    "splits": [],
    # Holm across the four arms, on each arm's capital and delta p.
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    # A part where more than this share of an arm's sessions could not be priced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The judged sessions: the store's same-day sessions before item 123's window, never read by a study.
WINDOW = {"symbol": "SPX", "store": "SPX-60s-full.db", "from": "2020-01-02", "through": "2022-05-13"}
#: Item 123's sessions, already read: the same filter is replayed over them and reported, never judged.
SEEN = {"from": "2022-05-16", "through": "2026-12-04"}
#: A session is traded only when D-1's Cboe VIX close is above this (MEIC's low band's top).
VIX_FLOOR = 18.0
#: The study this one filters, and its filter, as Compare › studies reads them (a literal, never imported).
PARENT = {
    "study": "item123",
    "filter": {"measure": "prior_vix_close", "above": 18.0},
    "words": "prior session's VIX close above 18",
}
ENTRY_TIME = "14:00"
LAST_MARK = "15:59"
WIDTH = 20
#: The platforms' expected move: 0.85 of the at-the-money straddle.
EM_MULT = 0.85
#: Each arm's stop as the loss in credits before costs: bought back once the spread's mid reaches
#: (1 + stop) times the entry credit. None holds to the close.
STOPS = {"hold": None, "stop1": 1.0, "stop2": 2.0, "stop3": 3.0}
ARMS = tuple(STOPS)
#: Core's cost defaults, stated so the home config cannot move a verdict.
COSTS: dict = {}
FILLS = ("model", "mid")
VERDICT_FILL = "model"
#: Reported beside the verdict, never used to re-choose the declared setting.
NEIGHBORS = {"em_mult": (0.70, 1.0), "width": (10, 30)}
#: Calendar days the capital is held: the bill on a same-day trade is one day's.
DAYS_HELD = 1
SMOKE_SESSIONS = 10
RATE_STALE_DAYS = 10
#: MEIC's VIX bands (its config's defaults, unchanged in the owner's): each band's name and the
#: highest VIX it holds. A session's band is D-1's Cboe close, known before the entry. The filter keeps
#: the bands above `low`; the traded sessions are reported by band, never judged by it.
VIX_BANDS = (("low", 18.0), ("elevated", 25.0), ("high", 35.0), ("crisis", math.inf))
SIDE = {0: "P", 1: "C"}
ET = ZoneInfo("America/New_York")

CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the calendar
def sessions_in(start: str, through: str) -> list[str]:
    """Every regular full session from `start` through `through`: holidays and early closes left out."""
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d) and not cal.is_early_close(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def eligible(
    days: list[str], unlisted: set[str], prior_vix: dict[str, float | None]
) -> tuple[list[str], dict]:
    """The sessions traded, and each one set aside with why: no same-day expiry listed, no D-1 VIX close,
    or D-1's close at or below `VIX_FLOOR`. A session set aside is not a skip: it was never to trade."""
    keep, aside = [], {}
    for d in days:
        v = prior_vix.get(d)
        if d in unlisted:
            aside[d] = "no same-day expiry listed"
        elif v is None:
            aside[d] = "no D-1 VIX close"
        elif v <= VIX_FLOOR:
            aside[d] = "D-1 VIX at or below the floor"
        else:
            keep.append(d)
    return keep, aside


def unlisted_days(db) -> set[str]:
    """The sessions the store records as listing no same-day SPX expiry."""
    return {d for (d,) in db.execute("SELECT trade_date FROM vendor_unlisted_days WHERE symbol = 'SPX'")}


def hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts, ET).strftime("%H:%M")


# --------------------------------------------------------------------------- the structure
def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (a far long put can bid nothing)."""
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2


def expected_move(chain: dict, spot: float) -> float | None:
    """The at-the-money straddle at mid: the strike nearest spot quoting both sides two-sided."""
    both = [k for k, r in chain if r == "C" and two_sided(chain[(k, "C")]) and two_sided(chain.get((k, "P")))]
    if not both:
        return None
    k = min(both, key=lambda s: (abs(s - spot), s))
    return mid(chain[(k, "C")]) + mid(chain[(k, "P")])


def pick_short(chain: dict, spot: float, em: float) -> float | None:
    """The highest two-sided put at or below spot less `em`."""
    puts = [k for k, r in chain if r == "P" and k <= spot - em and two_sided(chain[(k, r)])]
    return max(puts) if puts else None


def spread_legs(short: float, width: float) -> list[tuple[tuple[float, str], int]]:
    """Short the put at `short`, long the put `width` points under it, signed as held."""
    return [((short, "P"), -1), ((short - width, "P"), 1)]


def quotes_for(chain: dict, legs: list) -> list[dict] | None:
    qs = [chain.get(k) for k, _ in legs]
    return qs if all(two_sided(q) for q in qs) else None


def spread_mid(qs: list[dict], legs: list) -> float:
    """The short spread's price per share at mid (positive: what selling it brings)."""
    return -sum(n * mid(q) for q, (_, n) in zip(qs, legs, strict=True))


def fill_at(qs: list[dict], legs: list, fill: str, *, opening: bool) -> tuple[float, float, float]:
    """(price per share at mid, fee $, slippage $) to sell the spread or buy it back. `model` charges
    core's slippage, `mid` none; the fee is core's schedule in both."""
    fee_of = fees.ic_open_fee if opening else fees.ic_close_fee
    fee = fee_of("SPX", 1, legs=2, sell_legs=1, ndigits=4)
    slip = fees.slippage_dollars(qs, 1, COSTS, symbol="SPX") if fill == "model" else 0.0
    return spread_mid(qs, legs), fee, slip


def owed_at(legs: list, s: float) -> tuple[float, int]:
    """What the short spread's holder owes per share at settlement, and the in-the-money legs."""
    owed, itm = 0.0, 0
    for (k, _), n in legs:
        v = max(0.0, k - s)
        owed -= n * v
        itm += v > 0
    return owed, itm


def position_delta(qs: list[dict], legs: list) -> float | None:
    """The spread's delta in index shares at entry, from each leg's stored (signed) delta."""
    if any(q.get("delta") is None for q in qs):
        return None
    return sum(n * q["delta"] * 100.0 for q, (_, n) in zip(qs, legs, strict=True))


# --------------------------------------------------------------------------- one session
def trade(session: dict, close: float, *, fill: str, em_mult: float = EM_MULT, width: float = WIDTH) -> dict:
    """Every arm of one session in whole-position dollars, or {"skip": why}. `session` is
    `load_session`'s: the 14:00 chain and spot, and each later minute's put quotes and spot."""
    if session.get("chain") is None:
        return {"skip": "no 14:00 same-day sample"}
    chain, spot = session["chain"], session["spot"]
    em = expected_move(chain, spot)
    if em is None:
        return {"skip": "no two-sided straddle"}
    short = pick_short(chain, spot, em * em_mult)
    if short is None:
        return {"skip": "no put at the expected move"}
    legs = spread_legs(short, width)
    qs = quotes_for(chain, legs)
    if qs is None:
        return {"skip": "long put not two-sided"}
    delta = position_delta(qs, legs)
    if delta is None:
        return {"skip": "a leg without a delta"}
    credit, open_fee, open_slip = fill_at(qs, legs, fill, opening=True)
    if credit <= 0 or credit >= width:
        return {"skip": "credit outside the width"}
    base = {
        "spot": spot,
        "em": round(em, 4),
        "short": short,
        "credit": round(credit, 4),
        "bp": round((width - credit) * 100.0, 2),
        "delta": delta,
    }
    owed, itm = owed_at(legs, close)
    opened = open_fee + open_slip
    arms = {}
    for arm, stop in STOPS.items():
        gross, cost, s1, how = (
            (credit - owed) * 100.0,
            opened + fees.ic_expire_fee(itm),
            close,
            f"settled {itm} itm",
        )
        if stop is not None:
            for t, (bars, s) in session["marks"]:
                mq = quotes_for(bars, legs)
                if mq is not None and spread_mid(mq, legs) >= (1.0 + stop) * credit:
                    debit, close_fee, close_slip = fill_at(mq, legs, fill, opening=False)
                    gross, cost, s1, how = (
                        (credit - debit) * 100.0,
                        opened + close_fee + close_slip,
                        s,
                        f"stopped {t}",
                    )
                    break
        arms[arm] = {"net": round(gross - cost, 2), "cost": round(cost, 2), "s1": s1, "how": how}
    return {**base, "arms": arms}


def kit_row(day: str, t: dict, arm: str, rate: float) -> dict:
    """One arm of one trade as the kit reads it, with its financed delta (the control)."""
    a = t["arms"][arm]
    return {
        "date": day,
        "net": a["net"],
        "cost": a["cost"],
        "bp": t["bp"],
        "days": DAYS_HELD,
        "rate": rate,
        "financed": ck.financed_delta(t["delta"], t["spot"], a["s1"], t["bp"], rate, DAYS_HELD),
        "credit": t["credit"],
        "em": t["em"],
        "how": a["how"],
    }


# --------------------------------------------------------------------------- the store
#: The declared setting and each neighbor, by name: what one session is replayed under.
SETTINGS: dict[str, dict] = {"declared": {}} | {
    f"{k}={v}": {k: v} for k, vals in NEIGHBORS.items() for v in vals
}


def candidate_strikes(chain: dict, spot: float) -> list[float]:
    """Every put strike a setting could hold, from the 14:00 chain: the later minutes read only these."""
    em = expected_move(chain, spot)
    if em is None:
        return []
    out = set()
    for setting in SETTINGS.values():
        short = pick_short(chain, spot, em * setting.get("em_mult", EM_MULT))
        if short is not None:
            out |= {short, short - setting.get("width", WIDTH)}
    return sorted(out)


def load_session(db, day: str, rep=None) -> dict:
    """{"chain": {(strike, right): quote} at 14:00 or None, "spot", "close", "source", "marks": [(hhmm,
    ({(strike, "P"): quote}, spot))] for each minute from 14:01 through 15:59, holding only the strikes
    a setting could trade}, the same-day expiry only, every read by key. Reported to `rep` under the
    inner phase `minutes`."""
    say = (lambda what: rep.at("minutes", f"{day} {what}")) if rep is not None else (lambda what: None)
    if rep is not None:
        rep.phase("minutes", unit="minutes")
    samples = db.execute(
        "SELECT id, ts FROM gex_quote_samples WHERE symbol = 'SPX' AND trade_date = ? AND expiration = ? "
        "ORDER BY ts",
        (day, day),
    ).fetchall()
    say("samples read")
    spots = dict(
        db.execute("SELECT ts, spot FROM gex_spot_history WHERE symbol = 'SPX' AND trade_date = ?", (day,))
    )
    say("spots read")
    got = db.execute(
        "SELECT close, source FROM daily_closes WHERE symbol = 'SPX' AND trade_date = ?", (day,)
    ).fetchone()
    out: dict = {"chain": None, "spot": None, "close": None, "source": None, "marks": []}
    if got:
        out["close"], out["source"] = got
    strikes: list[float] = []
    for sid, ts in samples:
        t = hhmm(ts)
        if rep is not None:
            rep.advance("minutes", current=f"{day} {t}")
        if t < ENTRY_TIME or t > LAST_MARK or spots.get(ts) is None:
            continue
        if t == ENTRY_TIME:
            if out["chain"] is None:
                out["chain"] = {
                    (k, SIDE[side]): {"bid": bid, "ask": ask, "delta": delta}
                    for side, k, bid, ask, delta in db.execute(
                        "SELECT side, strike, bid, ask, delta FROM gex_quotes WHERE sample_id = ?", (sid,)
                    )
                }
                out["spot"] = spots[ts]
                strikes = candidate_strikes(out["chain"], out["spot"])
            continue
        if not strikes:
            continue
        bars = {
            (k, "P"): {"bid": bid, "ask": ask}
            for k, bid, ask in db.execute(
                "SELECT strike, bid, ask FROM gex_quotes WHERE sample_id = ? AND side = 0 "
                f"AND strike IN ({','.join('?' * len(strikes))})",
                (sid, *strikes),
            )
        }
        out["marks"].append((t, (bars, spots[ts])))
    if rep is not None:
        rep.close_phase("minutes")
    return out


def digest_session(digest, day: str, s: dict) -> None:
    """Add what the run read of one session to the fingerprint, by value."""
    digest.update(f"{day}:{s['close']}:{s['source']}:{s['spot']};".encode())
    for k in sorted(s["chain"] or {}):
        q = s["chain"][k]
        digest.update(f"{k}|{q['bid']}|{q['ask']}|{q['delta']};".encode())
    for t, (bars, spot) in s["marks"]:
        digest.update(f"{t}@{spot};".encode())
        for k in sorted(bars):
            digest.update(f"{k}|{bars[k]['bid']}|{bars[k]['ask']};".encode())


def _rate_reader():
    from cherrypick.core import treasury

    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise SystemExit(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item124"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- the run
def trades(inputs: list[str], conn, rep: core_progress.Reporter, rate=None) -> dict:
    """One run over the sessions `inputs`, a session at a time: each is read once (reporting as it
    goes), replayed under every fill and setting, hashed into the fingerprint and let go."""
    rate = rate or _rate_reader()
    by_fill = {f: ({a: [] for a in ARMS}, {}) for f in FILLS}
    neighbors = {name: {a: [] for a in ARMS} for name in SETTINGS if name != "declared"}
    settled: dict[str, str] = {}
    digest = hashlib.sha256()
    rep.split("sessions", [WINDOW["symbol"]] * len(inputs), unit="days")
    for day in inputs:
        sess = load_session(conn, day, rep)
        digest_session(digest, day, sess)
        runs = [(f, "declared") for f in FILLS] + [(VERDICT_FILL, n) for n in neighbors]
        for fill, name in runs:
            if sess["close"] is None:
                t = {"skip": "no settlement close"}
            else:
                t = trade(sess, sess["close"], fill=fill, **SETTINGS[name])
            if name == "declared":
                rows, skips = by_fill[fill]
            else:
                rows, skips = neighbors[name], {}
            if "skip" in t:
                skips[day] = t["skip"]
                continue
            r = rate(day)
            for a in ARMS:
                rows[a].append(kit_row(day, t, a, r))
            if (fill, name) == (VERDICT_FILL, "declared"):
                settled[day] = sess["source"]
        rep.advance("sessions", key=WINDOW["symbol"], current=day)
    return {
        "by_fill": by_fill,
        "neighbors": neighbors,
        "settled": settled,
        "fingerprint": {"stores": [WINDOW["store"]], "sessions": len(inputs), "sha256": digest.hexdigest()},
    }


# --------------------------------------------------------------------------- reporting
def _mean(xs: list[float], nd: int = 2) -> float | None:
    return round(statistics.fmean(xs), nd) if xs else None


def summary(rows: list[dict]) -> dict:
    nets = [r["net"] for r in rows]
    return {
        "n": len(rows),
        "mean_net": _mean(nets),
        "win_share": round(sum(n > 0 for n in nets) / len(nets), 4) if nets else None,
        "mean_financed": _mean([r["financed"] for r in rows]),
        "mean_credit": _mean([r["credit"] for r in rows], 4),
        "mean_em": _mean([r["em"] for r in rows], 4),
        "stops_hit": sum(r["how"].startswith("stopped") for r in rows),
    }


def report(rows: list[dict]) -> dict:
    """What is reported beside one arm's verdict, over the parts it read."""
    return summary(rows)


def paired(a: list[dict], b: list[dict]) -> dict:
    """Arm `a` less arm `b` on the sessions both hold: mean, t and n. Reported, never judged."""
    bn = {r["date"]: r["net"] for r in b}
    d = [r["net"] - bn[r["date"]] for r in a if r["date"] in bn]
    if len(d) < 2:
        return {"n": len(d)}
    sd, mean = statistics.stdev(d), statistics.fmean(d)
    return {"n": len(d), "mean": round(mean, 2), "t": round(mean / (sd / len(d) ** 0.5), 3) if sd else None}


def unpriced(days: list[str], skips: dict) -> dict:
    """Each arm's sessions and the ones it could not price (a skipped entry counts against every arm)."""
    return {a: {"eligible": list(days), "skipped": [d for d in days if d in skips]} for a in ARMS}


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 124, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def vix_band(v: float | None) -> str:
    """MEIC's band for a VIX close, `unread` without one."""
    if v is None:
        return "unread"
    return next(name for name, top in VIX_BANDS if v <= top)


def prior_closes(series: dict[str, float], days: list[str]) -> dict[str, float | None]:
    """Each session's last close strictly before it (D-1's), None before the series starts."""
    dates = sorted(series)
    out = {}
    for d in days:
        i = bisect.bisect_left(dates, d)
        out[d] = series[dates[i - 1]] if i else None
    return out


def by_vix_band(rows: list[dict], prior_vix: dict[str, float | None]) -> dict[str, dict]:
    """`summary` of the rows in each of MEIC's bands by D-1's VIX close, the bands in order."""
    groups: dict[str, list[dict]] = {name: [] for name, _ in VIX_BANDS}
    for r in rows:
        groups.setdefault(vix_band(prior_vix.get(r["date"])), []).append(r)
    return {name: summary(g) for name, g in groups.items()}


def beside(doc: dict, got: dict, skips: dict, prior_vix: dict[str, float | None]) -> dict:
    """Fills, neighbors, the paired read against `hold`, each arm by VIX band and the MDE, over the
    parts each arm read."""
    rows = got["by_fill"][VERDICT_FILL][0]
    parts, splits = read_parts(doc), RULE["splits"]

    def seen(arm_rows: dict[str, list[dict]]) -> dict[str, list[dict]]:
        return {a: only_read(arm_rows[a], parts[a], splits) for a in ARMS}

    shown = seen(rows)
    return {
        "parts": {a: sorted(parts[a]) for a in ARMS},
        "paired_vs_hold": {a: paired(shown[a], shown["hold"]) for a in ARMS if a != "hold"},
        "fills": {f: {a: summary(v) for a, v in seen(got["by_fill"][f][0]).items()} for f in FILLS},
        "neighbors": {
            n: {a: summary(v) for a, v in seen(arm_rows).items()} for n, arm_rows in got["neighbors"].items()
        },
        "skips": skips,
        "by_vix_band": {a: by_vix_band(shown[a], prior_vix) for a in ARMS},
        "planned_mde": {
            a: robustness.planned_mde([r["net"] - r["financed"] for r in shown[a]], len(shown[a]))
            for a in ARMS
        },
    }


def only_days(got: dict, days: list[str]) -> dict:
    """`trades`' output cut to `days`: rows, skips and settlements of those sessions alone."""
    keep = set(days)

    def cut(arm_rows: dict[str, list[dict]]) -> dict[str, list[dict]]:
        return {a: [r for r in v if r["date"] in keep] for a, v in arm_rows.items()}

    return {
        "by_fill": {
            f: (cut(rows), {d: why for d, why in skips.items() if d in keep})
            for f, (rows, skips) in got["by_fill"].items()
        },
        "neighbors": {n: cut(v) for n, v in got["neighbors"].items()},
        "settled": {d: s for d, s in got["settled"].items() if d in keep},
        "fingerprint": got["fingerprint"],
    }


def settled_by(settled: dict[str, str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in settled.values():
        out[s] = out.get(s, 0) + 1
    return out


def seen_report(got: dict, days: list[str], aside: dict, prior_vix: dict[str, float | None]) -> dict:
    """The filter over item 123's sessions: each arm's summary, by year and by VIX band, and the paired
    read against `hold`. Reported, never judged."""
    rows, skips = got["by_fill"][VERDICT_FILL]
    years = sorted({r["date"][:4] for r in rows["hold"]})
    by_year = {a: {y: summary([r for r in rows[a] if r["date"][:4] == y]) for y in years} for a in ARMS}
    return {
        **SEEN,
        "sessions": len(days),
        "set_aside": len(aside),
        "skips": skips,
        "arms": {a: summary(rows[a]) for a in ARMS},
        "by_year": by_year,
        "by_vix_band": {a: by_vix_band(rows[a], prior_vix) for a in ARMS},
        "paired_vs_hold": {a: paired(rows[a], rows["hold"]) for a in ARMS if a != "hold"},
    }


def document(
    got: dict,
    days: list[str],
    prior_vix: dict[str, float | None] | None = None,
    *,
    aside: dict | None = None,
    seen_days: list[str] = (),
    seen_aside: dict | None = None,
) -> dict:
    """The whole result `cmd_study` writes, from `trades`' output over the judged `days` (and the seen
    window's `seen_days`, reported only), each session's D-1 VIX close and the sessions the filter set
    aside: pure. Only `days` reach the verdict."""
    prior_vix = prior_vix or {}
    judged = only_days(got, days)
    rows, skips = judged["by_fill"][VERDICT_FILL]
    doc = result_doc(rows, coverage=unpriced(days, skips))
    aside = aside or {}
    doc["window"] = {
        **WINDOW,
        "splits": RULE["splits"],
        "sessions": len(days),
        "vix_floor": VIX_FLOOR,
        "set_aside": {why: sum(1 for w in aside.values() if w == why) for why in sorted(set(aside.values()))},
    }
    doc["beside"] = {**beside(doc, judged, skips, prior_vix), "settled_by": settled_by(judged["settled"])}
    if seen_days:
        seen = list(seen_days)
        doc["beside"]["seen_window"] = seen_report(only_days(got, seen), seen, seen_aside or {}, prior_vix)
    doc["inputs"] = got["fingerprint"]
    return doc


def rows_file(got: dict, doc: dict, judged: dict = WINDOW, seen: dict = SEEN) -> list[dict]:
    """The rows file beside the result: every fill's trades in the judged window, cut to the parts each
    arm's verdict read, and item 123's sessions as a reported-only window, `seen` (`study.rows`): pure."""
    return kit_rows.lines(
        study="item124",
        block=doc,
        inputs=doc["inputs"],
        by_fill={f: got["by_fill"][f][0] for f in FILLS},
        verdict_fill=VERDICT_FILL,
        judged={"from": judged["from"], "through": judged["through"]},
        reported=[{"key": "seen", "from": seen["from"], "through": seen["through"]}],
    )


def cmd_study(args) -> int:
    import sqlite3

    from cherrypick.core import volindex

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 124 reads its store")
    vix = volindex.closes("VIX")
    if not vix:
        raise SystemExit("no Cboe VIX history in the market files: item 124 trades on D-1's VIX close")
    all_days = sessions_in(WINDOW["from"], WINDOW["through"])
    all_seen = sessions_in(SEEN["from"], SEEN["through"])
    prior_vix = prior_closes(vix, all_days + all_seen)
    conn = sqlite3.connect(f"file:{paths.vendor_dir(s) / WINDOW['store']}?mode=ro", uri=True)
    try:
        unlisted = unlisted_days(conn)
        days, aside = eligible(all_days, unlisted, prior_vix)
        seen_days, seen_aside = eligible(all_seen, unlisted, prior_vix)
        if args.smoke:
            days, seen_days = days[:SMOKE_SESSIONS], []
        with study_run.reporter(124, args.smoke) as rep:
            got = trades(days + seen_days, conn, rep)
    finally:
        conn.close()
    doc = document(got, days, prior_vix, aside=aside, seen_days=seen_days, seen_aside=seen_aside)
    done = study_run.write_result(doc, smoke=args.smoke, results=out_dir(), out=args.out)
    kit_rows.write(Path(args.out).parent if args.out else out_dir(), rows_file(got, doc), smoke=args.smoke)
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--out", default=None)
    p.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_SESSIONS} sessions")
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

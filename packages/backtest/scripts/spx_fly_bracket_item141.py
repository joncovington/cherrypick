"""Item 141: a video's same-day SPX butterfly bracket, two outer flies at 09:45 and a center fly bought cheap.

The declaration is research/items/item141.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

**The rule.** A session is eligible when it is a regular full session (early closes left out) from
`WINDOW["from"]` through the store's last, and the store records a same-day SPXW expiry for it
(`vendor_unlisted_days` does not hold it). On each:

- at the 09:45 ET sample of the same-day expiry, the straddle is the call's and the put's mids at the
  listed strike nearest spot quoting both two-sided (the lower strike on a tie), `k0`. The offset is
  half the straddle (`OFFSET_MULT`) rounded to the `GRID`-point strike grid, at least one step;
- buy one put fly centered at `k0 - offset` and one call fly centered at `k0 + offset`, each with
  `WIDTH`-point wings (+1 / -2 / +1), at the 09:45 sample;
- from 09:46 through 12:00, each minute, the call fly centered at the listed strike nearest that
  minute's spot (the lower on a tie) is bought the first minute its debit at mid is at most a fifth of
  its width (`RATIO`). If no minute qualifies, it is bought at the last minute at or before 12:00 that
  could price it, at what it then costs;
- all three are held to the session's settlement, cash-settled at the stored close.

A fly is priced only with every leg two-sided and a debit between zero and its width. A session where
any of the three cannot be priced is skipped for the bracket and counted. The judged arm is `bracket`,
the three flies' sum per session; each fly alone is reported beside it, never judged.

Each fill is mid plus core's slippage (`fees.slippage_dollars`, the verdict fill) with core's fee
schedule, under `COSTS`, never the home config; halfway from mid to the natural fill is the declared
stress and mid is context. The kit's three bars judge the bracket (`RULE`): the delta bar subtracts each
fly's entry delta in index shares, financed on its own debit from its entry spot to the close.

- `study`: one run over the store, written to `{results}/results.json`.
- `study --smoke`: the first `SMOKE_SESSIONS` eligible sessions, to `smoke.json`, never a verdict.

Reads only `SPX-60s-full.db` (the full set's same-day store: quotes, spot, closes, unlisted days) and
the Treasury curve (the bill).
"""

from __future__ import annotations

import argparse
import hashlib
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

#: The kit's three bars on the bracket, over one run. The store's same-day sessions start in 2020:
#: one read, no split, judged once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 141},
    "delta": True,
    "splits": [],
    # A run where more than this share of the eligible sessions could not be priced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The judged sessions: every same-day session the full store holds, from its first to its last.
WINDOW = {"symbol": "SPX", "store": "SPX-60s-full.db", "from": "2020-01-02"}
ENTRY_TIME = "09:45"
CENTER_FROM = "09:46"
CENTER_BY = "12:00"
WIDTH = 10
GRID = 5
#: The outer flies sit this share of the 09:45 straddle either side of `k0`.
OFFSET_MULT = 0.5
#: The center fly is bought the first minute its mid debit is at most width / RATIO (4 : 1 at mid).
RATIO = 5
ARMS = ("bracket",)
FLIES = ("put", "call", "center")
#: Core's cost defaults, stated so the home config cannot move a verdict.
COSTS: dict = {}
#: `model`: mid plus core's slippage (the verdict); `half`: halfway from mid to the natural fill (the
#: stress); `mid`: context.
FILLS = ("model", "half", "mid")
VERDICT_FILL = "model"
#: Reported beside the verdict, never used to re-choose the declared setting.
NEIGHBORS = {"offset_mult": (0.4, 0.6), "width": (5, 15), "ratio": (4, 6)}
DAYS_HELD = 1
SMOKE_SESSIONS = 10
RATE_STALE_DAYS = 10
#: The later minutes read the call strikes within this many points of spot: every center a setting
#: could pick, with its widest wings.
CENTER_BAND = GRID + max(NEIGHBORS["width"])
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


def eligible(days: list[str], unlisted: set[str]) -> tuple[list[str], dict]:
    """The sessions traded, and each set aside with why. A session set aside is not a skip."""
    keep, aside = [], {}
    for d in days:
        if d in unlisted:
            aside[d] = "no same-day expiry listed"
        else:
            keep.append(d)
    return keep, aside


def unlisted_days(db) -> set[str]:
    """The sessions the store records as listing no same-day SPX expiry."""
    return {d for (d,) in db.execute("SELECT trade_date FROM vendor_unlisted_days WHERE symbol = 'SPX'")}


def last_session(db) -> str | None:
    """The store's last SPX close."""
    return db.execute("SELECT MAX(trade_date) FROM daily_closes WHERE symbol = 'SPX'").fetchone()[0]


def hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts, ET).strftime("%H:%M")


# --------------------------------------------------------------------------- the structure
def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (a far wing can bid nothing)."""
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2


def straddle(chain: dict, spot: float) -> tuple[float, float] | None:
    """(k0, the straddle at mid) at the strike nearest spot quoting both sides two-sided."""
    both = [k for k, r in chain if r == "C" and two_sided(chain[(k, "C")]) and two_sided(chain.get((k, "P")))]
    if not both:
        return None
    k = min(both, key=lambda s: (abs(s - spot), s))
    return k, mid(chain[(k, "C")]) + mid(chain[(k, "P")])


def offset_of(straddle_mid: float, mult: float = OFFSET_MULT) -> float:
    """`mult` of the straddle rounded to the grid, at least one step."""
    return max(GRID, round(straddle_mid * mult / GRID) * GRID)


def fly_legs(center: float, right: str, width: float) -> list[tuple[tuple[float, str], int]]:
    """A long fly: +1 at center - width, -2 at center, +1 at center + width, signed as held."""
    return [((center - width, right), 1), ((center, right), -2), ((center + width, right), 1)]


def quotes_for(chain: dict, legs: list) -> list[dict] | None:
    qs = [chain.get(k) for k, _ in legs]
    return qs if all(two_sided(q) for q in qs) else None


def debit_mid(qs: list[dict], legs: list) -> float:
    """The fly's price per share at mid (positive: what buying it costs)."""
    return sum(n * mid(q) for q, (_, n) in zip(qs, legs, strict=True))


def fill_at(qs: list[dict], legs: list, fill: str) -> tuple[float, float, float]:
    """(debit per share at mid, fee $, slippage $) to buy one fly. `model` charges core's slippage,
    `half` half of each contract's half-spread (halfway from mid to the natural), `mid` none; the fee
    is core's schedule (four contracts, two sold) in all three."""
    fee = fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4)
    contracts = [q for q, (_, n) in zip(qs, legs, strict=True) for _ in range(abs(n))]
    if fill == "model":
        slip = fees.slippage_dollars(contracts, 1, COSTS, symbol="SPX")
    elif fill == "half":
        slip = round(sum((q["ask"] - q["bid"]) / 4 for q in contracts) * 100.0, 2)
    else:
        slip = 0.0
    return debit_mid(qs, legs), fee, slip


def settled_at(legs: list, s: float) -> tuple[float, int]:
    """The fly's value per share at settlement `s`, and its distinct in-the-money strikes."""
    value, itm = 0.0, 0
    for (k, r), n in legs:
        v = max(0.0, s - k) if r == "C" else max(0.0, k - s)
        value += n * v
        itm += v > 0
    return value, itm


def position_delta(qs: list[dict], legs: list) -> float | None:
    """The fly's delta in index shares at entry, from each leg's stored (signed) delta."""
    if any(q.get("delta") is None for q in qs):
        return None
    return sum(n * q["delta"] * 100.0 for q, (_, n) in zip(qs, legs, strict=True))


def buy(chain: dict, spot: float, center: float, right: str, width: float, fill: str, t: str) -> dict:
    """One fly bought from `chain` at minute `t`, or {"skip": why}."""
    legs = fly_legs(center, right, width)
    qs = quotes_for(chain, legs)
    if qs is None:
        return {"skip": "a leg not two-sided"}
    delta = position_delta(qs, legs)
    if delta is None:
        return {"skip": "a leg without a delta"}
    debit, fee, slip = fill_at(qs, legs, fill)
    if not 0 < debit < width:
        return {"skip": "debit outside the width"}
    return {"legs": legs, "center": center, "debit": debit, "fee": fee, "slip": slip,
            "delta": delta, "spot": spot, "at": t}  # fmt: skip


def nearest(chain: dict, spot: float) -> float | None:
    """The listed call strike nearest spot, the lower on a tie."""
    calls = [k for k, r in chain if r == "C"]
    return min(calls, key=lambda k: (abs(k - spot), k)) if calls else None


def center_fly(session: dict, fill: str, width: float, ratio: float) -> dict:
    """The center call fly: the first minute 09:46-12:00 whose fly at the strike nearest spot costs at
    most width / ratio at mid, else the last minute that could price it, as it then is."""
    last = None
    for t, (bars, spot) in session["marks"]:
        if t < CENTER_FROM:
            continue
        k = nearest(bars, spot)
        if k is None:
            continue
        got = buy(bars, spot, k, "C", width, fill, t)
        if "skip" in got:
            continue
        last = got
        if got["debit"] <= width / ratio:
            return {**got, "cheap": True}
    return {**last, "cheap": False} if last else {"skip": "no center fly priceable by 12:00"}


def settle(f: dict, close: float, rate: float) -> dict:
    """One bought fly at the settlement, in whole-position dollars."""
    value, itm = settled_at(f["legs"], close)
    cost = f["fee"] + f["slip"] + fees.ic_expire_fee(itm)
    bp = round(f["debit"] * 100.0, 2)
    return {
        "net": round((value - f["debit"]) * 100.0 - cost, 2),
        "cost": round(cost, 2),
        "bp": bp,
        "financed": ck.financed_delta(f["delta"], f["spot"], close, bp, rate, DAYS_HELD),
        "debit": round(f["debit"], 4),
        "center": f["center"],
        "at": f["at"],
    }


# --------------------------------------------------------------------------- one session
def trade(session: dict, close: float, rate: float, *, fill: str, offset_mult: float = OFFSET_MULT,
          width: float = WIDTH, ratio: float = RATIO) -> dict:  # fmt: skip
    """The three flies of one session, each settled. A fly that cannot be priced adds `skip` (the
    bracket skips the session) and the flies that could are kept for the report."""
    if session.get("chain") is None:
        return {"skip": "no 09:45 same-day sample", "flies": {}}
    chain, spot = session["chain"], session["spot"]
    got = straddle(chain, spot)
    if got is None:
        return {"skip": "no two-sided straddle", "flies": {}}
    k0, strad = got
    off = offset_of(strad, offset_mult)
    bought = {
        "put": buy(chain, spot, k0 - off, "P", width, fill, ENTRY_TIME),
        "call": buy(chain, spot, k0 + off, "C", width, fill, ENTRY_TIME),
        "center": center_fly(session, fill, width, ratio),
    }
    flies = {n: settle(f, close, rate) for n, f in bought.items() if "skip" not in f}
    out = {"k0": k0, "straddle": round(strad, 4), "offset": off, "spot": spot, "flies": flies,
           "cheap": bought["center"].get("cheap")}  # fmt: skip
    missing = [n for n in FLIES if n not in flies]
    if missing:
        out["skip"] = f"{missing[0]} fly: {bought[missing[0]]['skip']}"
    return out


def kit_row(day: str, t: dict, rate: float, names=FLIES) -> dict:
    """The flies `names` of one session summed as the kit reads them."""
    fs = [t["flies"][n] for n in names]
    return {
        "date": day,
        "net": round(sum(f["net"] for f in fs), 2),
        "cost": round(sum(f["cost"] for f in fs), 2),
        "bp": round(sum(f["bp"] for f in fs), 2),
        "days": DAYS_HELD,
        "rate": rate,
        "financed": round(sum(f["financed"] for f in fs), 2),
        "debit": round(sum(f["debit"] for f in fs), 4),
        "offset": t["offset"],
        "cheap": t["cheap"],
    }


# --------------------------------------------------------------------------- the store
#: The declared setting and each neighbor, by name: what one session is replayed under.
SETTINGS: dict[str, dict] = {"declared": {}} | {
    f"{k}={v}": {k: v} for k, vals in NEIGHBORS.items() for v in vals
}


def load_session(db, day: str, rep=None) -> dict:
    """{"chain": {(strike, right): quote} at 09:45 or None, "spot", "close", "source", "marks": [(hhmm,
    ({(strike, "C"): quote}, spot))] for each minute 09:46 through 12:00, holding only the call strikes
    within `CENTER_BAND` of that minute's spot}, the same-day expiry only, every read by key. Reported
    to `rep` under the inner phase `minutes`."""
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
    for sid, ts in samples:
        t = hhmm(ts)
        if rep is not None:
            rep.advance("minutes", current=f"{day} {t}")
        if t < ENTRY_TIME or t > CENTER_BY or spots.get(ts) is None:
            continue
        spot = spots[ts]
        if t == ENTRY_TIME:
            if out["chain"] is None:
                out["chain"] = {
                    (k, SIDE[side]): {"bid": bid, "ask": ask, "delta": delta}
                    for side, k, bid, ask, delta in db.execute(
                        "SELECT side, strike, bid, ask, delta FROM gex_quotes WHERE sample_id = ?", (sid,)
                    )
                }
                out["spot"] = spot
            continue
        bars = {
            (k, "C"): {"bid": bid, "ask": ask, "delta": delta}
            for k, bid, ask, delta in db.execute(
                "SELECT strike, bid, ask, delta FROM gex_quotes WHERE sample_id = ? AND side = 1 "
                "AND strike BETWEEN ? AND ?",
                (sid, spot - CENTER_BAND, spot + CENTER_BAND),
            )
        }
        out["marks"].append((t, (bars, spot)))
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

    d = paths.results_dir() / "research" / "item141"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- the run
def trades(inputs: list[str], conn, rep: core_progress.Reporter, rate=None) -> dict:
    """One run over the sessions `inputs`, a session at a time: each is read once (reporting as it
    goes), replayed under every fill and setting, hashed into the fingerprint and let go."""
    rate = rate or _rate_reader()
    by_fill = {f: ({a: [] for a in ARMS}, {}) for f in FILLS}
    flies = {n: [] for n in FLIES}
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
                t = {"skip": "no settlement close", "flies": {}}
            else:
                t = trade(sess, sess["close"], rate(day), fill=fill, **SETTINGS[name])
            if (fill, name) == (VERDICT_FILL, "declared"):
                for n in t["flies"]:
                    flies[n].append(kit_row(day, t, rate(day), (n,)))
            rows, skips = by_fill[fill] if name == "declared" else (neighbors[name], {})
            if "skip" in t:
                skips[day] = t["skip"]
                continue
            rows["bracket"].append(kit_row(day, t, rate(day)))
            if (fill, name) == (VERDICT_FILL, "declared"):
                settled[day] = sess["source"]
        rep.advance("sessions", key=WINDOW["symbol"], current=day)
    return {
        "by_fill": by_fill,
        "flies": flies,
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
        "mean_debit": _mean([r["debit"] for r in rows], 4),
        "mean_offset": _mean([r["offset"] for r in rows]),
    }


def report(rows: list[dict]) -> dict:
    """What is reported beside the bracket's verdict, over the parts it read."""
    return summary(rows)


def unpriced(days: list[str], skips: dict) -> dict:
    """The bracket's eligible sessions and the ones it could not price."""
    return {a: {"eligible": list(days), "skipped": [d for d in days if d in skips]} for a in ARMS}


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with the arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 141, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def beside(doc: dict, got: dict, skips: dict) -> dict:
    """Fills, neighbors, each fly alone, how often the center was bought cheap, each year and the MDE."""
    parts = read_parts(doc)

    def seen(arm_rows: dict[str, list[dict]]) -> dict[str, list[dict]]:
        return {a: only_read(arm_rows[a], parts[a], RULE["splits"]) for a in ARMS}

    shown = seen(got["by_fill"][VERDICT_FILL][0])["bracket"]
    years = sorted({r["date"][:4] for r in shown})
    return {
        "fills": {f: {a: summary(v) for a, v in seen(got["by_fill"][f][0]).items()} for f in FILLS},
        "neighbors": {n: {a: summary(v) for a, v in seen(r).items()} for n, r in got["neighbors"].items()},
        "flies": {n: summary(v) for n, v in got["flies"].items()},
        "center_cheap": {
            "cheap": sum(1 for r in shown if r["cheap"]),
            "at_noon": sum(1 for r in shown if not r["cheap"]),
        },
        "skips": skips,
        "by_year": {y: summary([r for r in shown if r["date"][:4] == y]) for y in years},
        "planned_mde": robustness.planned_mde([r["net"] - r["financed"] for r in shown], len(shown)),
    }


def settled_by(settled: dict[str, str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in settled.values():
        out[s] = out.get(s, 0) + 1
    return out


def document(got: dict, days: list[str], *, aside: dict | None = None) -> dict:
    """The whole result `cmd_study` writes, from `trades`' output over the eligible `days`: pure."""
    rows, skips = got["by_fill"][VERDICT_FILL]
    doc = result_doc(rows, coverage=unpriced(days, skips))
    aside = aside or {}
    doc["window"] = {
        **WINDOW,
        "through": days[-1] if days else None,
        "splits": RULE["splits"],
        "sessions": len(days),
        "set_aside": {why: sum(1 for w in aside.values() if w == why) for why in sorted(set(aside.values()))},
    }
    doc["beside"] = {**beside(doc, got, skips), "settled_by": settled_by(got["settled"])}
    doc["inputs"] = got["fingerprint"]
    return doc


def rows_file(got: dict, doc: dict) -> list[dict]:
    """The rows file beside the result: every fill's bracket rows, cut to the parts the verdict read."""
    w = doc["window"]
    return kit_rows.lines(
        study="item141",
        block=doc,
        inputs=doc["inputs"],
        by_fill={f: got["by_fill"][f][0] for f in FILLS},
        verdict_fill=VERDICT_FILL,
        judged={"from": w["from"], "through": w["through"]},
    )


def cmd_study(args) -> int:
    import sqlite3

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 141 reads its store")
    conn = sqlite3.connect(f"file:{paths.vendor_dir(s) / WINDOW['store']}?mode=ro", uri=True)
    try:
        through = last_session(conn)
        if through is None:
            raise SystemExit("the store holds no SPX closes")
        days, aside = eligible(sessions_in(WINDOW["from"], through), unlisted_days(conn))
        if args.smoke:
            days = days[:SMOKE_SESSIONS]
        with study_run.reporter(141, args.smoke) as rep:
            got = trades(days, conn, rep)
    finally:
        conn.close()
    doc = document(got, days, aside=aside)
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

"""Item 162: item 65's intraday premium map from 2020 on the full store, judged at the buyer's fill.

The declaration is research/items/item162.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

Item 65 read, at mids, how often SPX closes within +/- x% of its price at each time of day against
what the same-day chain priced. This item reads the same map on the full set's SPX store at one minute
(`SPX-60s-full.db`) from 2020, and judges each time-by-band cell on the gap a buyer of the band could
take: the band's price is built from the call or put spreads that make it, each bought at the ask of
its long leg and the bid of its short leg. Item 65's measure, at mids, is reported beside.

**The reading.** For each session, time T and band x: spot S is the store's spot at T; the band is
[S(1 - x), S(1 + x)]. The probability of closing above a listed strike K, D(K), comes from the
out-of-the-money spread over K's neighbours (calls at or above spot, puts below), at the mid for the
reported map, and at the side that costs a buyer for the judged one: owning D at the band's low
edge (the buyer's price) less selling D at its high edge (the seller's proceeds). Each curve is
clipped to [0, 1], made non-increasing, and interpolated linearly to the edges. Realised is 1 when
the session's settlement close is inside the band. The gap is realised less implied.

The rule is `FORECAST_RULE` (the queue's name for a rule the kit does not compute): every cell is
judged, with Holm across them.

- `study`: every session from `FORECAST_RULE["from"]`, to `{results}/results.json`.
- `study --smoke`: the sessions through `SMOKE_THROUGH`, to `{results}/smoke.json`, never a verdict.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import statistics
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import progress as core_progress
from cherrypick.core import stats
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import common

ITEM = 162

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run.
FORECAST_RULE = {
    "kind": "map",
    "symbol": "SPX",
    "store_tag": "full",
    "from": "2020-01-03",
    "times": ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30",
              "15:00", "15:30", "15:55"],
    "bands": [0.001, 0.002, 0.003, 0.005],
    "fill": "buyer",
    "test": {"measure": "gap_fill", "sign": 1},
    "t_bar": 2.0,
    "holm": {"alpha": 0.05},
    "min_n": 200,
    "halves": "2023-07-01",
    "years": {"min_n": 20, "majority": True},
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}  # fmt: skip

#: The research-queue chain. Nothing is fetched: the full set's store is kept current.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

SMOKE_THROUGH = "2020-03-31"
ET = ZoneInfo("America/New_York")
SIDE = {0: "P", 1: "C"}
PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"


def cell_name(time: str, band: float) -> str:
    return f"{time.replace(':', '')}-{100 * band:g}"


CELLS = [cell_name(t, x) for t in FORECAST_RULE["times"] for x in FORECAST_RULE["bands"]]


# --------------------------------------------------------------------------- the reading (pure)
def two_sided(q) -> bool:
    return q is not None and q[0] is not None and q[1] is not None and q[1] >= q[0] >= 0 and q[1] > 0


def _monotone(out: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """P(close > K) cannot rise with K."""
    for i in range(1, len(out)):
        if out[i][1] > out[i - 1][1]:
            out[i] = (out[i][0], out[i - 1][1])
    return out


def digitals(chain: dict, spot: float) -> dict[str, list[tuple[float, float]]]:
    """[(K, P(close > K))] at listed strikes with both neighbours two-sided, out of the money, three
    ways: `mid`, `buy` (what owning the digital costs) and `sell` (what selling it brings)."""
    ks = sorted({k for k, _ in chain})
    out: dict[str, list] = {"mid": [], "buy": [], "sell": []}
    for i in range(1, len(ks) - 1):
        lo, k, hi = ks[i - 1], ks[i], ks[i + 1]
        right = "C" if k >= spot else "P"
        a, b = chain.get((lo, right)), chain.get((hi, right))
        if not (two_sided(a) and two_sided(b)):
            continue
        w = hi - lo
        if right == "C":  # a call spread long `lo`, short `hi` pays off as the digital
            vals = {"mid": ((a[0] + a[1]) - (b[0] + b[1])) / 2 / w, "buy": (a[1] - b[0]) / w,
                    "sell": (a[0] - b[1]) / w}  # fmt: skip
        else:  # P(close > K) = 1 - a put spread long `hi`, short `lo`; owning it sells that spread
            vals = {"mid": 1 - ((b[0] + b[1]) - (a[0] + a[1])) / 2 / w, "buy": 1 - (b[0] - a[1]) / w,
                    "sell": 1 - (b[1] - a[0]) / w}  # fmt: skip
        for key, v in vals.items():
            out[key].append((k, min(1.0, max(0.0, v))))
    return {key: _monotone(v) for key, v in out.items()}


def digital_at(ds: list[tuple[float, float]], x: float) -> float | None:
    """P(close > x) by linear interpolation; None outside the priced strikes."""
    for (k0, d0), (k1, d1) in zip(ds, ds[1:], strict=False):
        if k0 <= x <= k1:
            return d0 + (d1 - d0) * (x - k0) / (k1 - k0) if k1 > k0 else d0
    return None


def implied_inside(curves: dict, spot: float, band: float) -> tuple[float, float] | None:
    """(at mids, at the buyer's fill) of closing inside the band; None where an edge is unpriced."""
    lo, hi = spot * (1 - band), spot * (1 + band)
    m_lo, m_hi = digital_at(curves["mid"], lo), digital_at(curves["mid"], hi)
    b_lo, s_hi = digital_at(curves["buy"], lo), digital_at(curves["sell"], hi)
    if None in (m_lo, m_hi, b_lo, s_hi):
        return None
    return max(0.0, m_lo - m_hi), min(1.0, max(0.0, b_lo - s_hi))


def session_rows(chains: dict[str, tuple[float, dict]], day: str, close: float) -> list[dict]:
    """One row per time and band the session priced: {time: (spot, chain)} in, the gaps out."""
    rows = []
    for t, (spot, chain) in chains.items():
        curves = digitals(chain, spot)
        for x in FORECAST_RULE["bands"]:
            got = implied_inside(curves, spot, x)
            if got is None:
                continue
            inside = 1.0 if abs(close - spot) <= x * spot else 0.0
            rows.append({"date": day, "cell": cell_name(t, x), "implied_mid": got[0],
                         "implied_fill": got[1], "realised": inside, "gap_mid": inside - got[0],
                         "gap_fill": inside - got[1]})  # fmt: skip
    return rows


# --------------------------------------------------------------------------- the judgement (pure)
def mean_t(xs: list[float]) -> tuple[float | None, float | None]:
    if not xs:
        return None, None
    mean = statistics.fmean(xs)
    sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
    return mean, (mean / (sd / math.sqrt(len(xs))) if sd else None)


def one_sided_p(t: float | None) -> float:
    return 1.0 if t is None else 0.5 * math.erfc(t / math.sqrt(2))


def judge(rows: list[dict], eligible: list[str], rule: dict = FORECAST_RULE) -> dict:
    """Every cell's word: t, halves and years on the fill gap, Holm across the cells, the floors."""
    sign, measure = rule["test"]["sign"], rule["test"]["measure"]
    by: dict[str, list[dict]] = {c: [] for c in CELLS}
    for r in rows:
        by[r["cell"]].append(r)
    arms: dict[str, dict] = {}
    pvals: dict[str, float] = {}
    for c, rs in by.items():
        xs = [sign * r[measure] for r in rs]
        mean, t = mean_t(xs)
        halves = {
            "first": mean_t([x for r, x in zip(rs, xs, strict=True) if r["date"] < rule["halves"]])[0],
            "second": mean_t([x for r, x in zip(rs, xs, strict=True) if r["date"] >= rule["halves"]])[0],
        }
        years: dict[str, list[float]] = {}
        for r, x in zip(rs, xs, strict=True):
            years.setdefault(r["date"][:4], []).append(x)
        counted = {
            y: statistics.fmean(v) for y, v in sorted(years.items()) if len(v) >= rule["years"]["min_n"]
        }
        skipped = len(eligible) - len({r["date"] for r in rs})
        arms[c] = {
            "n": len(rs), "mean": mean, "t": t, "halves": halves, "years": counted,
            "coverage": {"eligible": len(eligible), "skipped": skipped},
            "checks": {
                "t": t is not None and t >= rule["t_bar"],
                "halves": all(v is not None and v > 0 for v in halves.values()),
                "years": bool(counted) and sum(v > 0 for v in counted.values()) * 2 > len(counted),
            },
        }  # fmt: skip
        pvals[c] = one_sided_p(t)
    held = stats.holm(pvals, rule["holm"]["alpha"])
    for c, a in arms.items():
        a["p"], a["checks"]["holm"] = pvals[c], held[c]
        failed = [k for k, v in a["checks"].items() if not v]
        if a["n"] < rule["min_n"]:
            a["verdict"], a["why"] = NO_VERDICT, f"{a['n']} sessions < {rule['min_n']}"
        elif failed:
            a["verdict"], a["why"] = FAIL, "fails: " + ", ".join(failed)
        elif eligible and a["coverage"]["skipped"] / len(eligible) > rule["coverage"]["max_skipped_share"]:
            a["verdict"], a["why"] = NO_VERDICT, "more sessions unpriced than the coverage floor"
        else:
            a["verdict"], a["why"] = PASS, "the band's buyer gains after the spread"
    return arms


def reported(rows: list[dict]) -> dict:
    """Beside the verdict, never judged: item 65's mid gap per cell, and each cell's mean implied at
    both prices and realised."""
    out = {}
    for c in CELLS:
        rs = [r for r in rows if r["cell"] == c]
        mean, t = mean_t([r["gap_mid"] for r in rs])
        out[c] = {
            "gap_mid": mean, "t_mid": t,
            "implied_mid": statistics.fmean(r["implied_mid"] for r in rs) if rs else None,
            "implied_fill": statistics.fmean(r["implied_fill"] for r in rs) if rs else None,
            "realised": statistics.fmean(r["realised"] for r in rs) if rs else None,
        }  # fmt: skip
    return out


# --------------------------------------------------------------------------- the store
def hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts, ET).strftime("%H:%M")


def load_day(conn: sqlite3.Connection, day: str, rep) -> dict[str, tuple[float, dict]]:
    """{time: (spot, chain)} for each declared time the session holds a same-day sample and a spot."""
    symbol, times = FORECAST_RULE["symbol"], set(FORECAST_RULE["times"])
    ids = {}
    for sid, ts, exp in conn.execute(
        "SELECT id, ts, expiration FROM gex_quote_samples WHERE symbol = ? AND trade_date = ?", (symbol, day)
    ):
        if exp == day and hhmm(ts) in times:
            ids.setdefault(hhmm(ts), sid)
    rep.at("sessions", f"{day} spots")
    spots = {}
    for ts, s in conn.execute(
        "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? AND spot > 0",
        (symbol, day),
    ):
        if hhmm(ts) in ids:
            spots.setdefault(hhmm(ts), float(s))
    out = {}
    for t in sorted(ids.keys() & spots.keys()):
        rep.at("sessions", f"{day} {t}")
        chain = {
            (float(k), SIDE[side]): (b, a)
            for side, k, b, a in conn.execute(
                "SELECT side, strike, bid, ask FROM gex_quotes WHERE sample_id = ?", (ids[t],)
            )
        }
        out[t] = (spots[t], chain)
    return out


def study(conn: sqlite3.Connection, smoke: bool, rep) -> dict:
    rule = FORECAST_RULE
    closes = dict(
        conn.execute("SELECT trade_date, close FROM daily_closes WHERE symbol = ?", (rule["symbol"],))
    )
    days = [
        d
        for (d,) in conn.execute(
            "SELECT trade_date FROM vendor_sessions WHERE symbol = ? AND trade_date >= ? "
            "AND status = 'complete' ORDER BY trade_date",
            (rule["symbol"], rule["from"]),
        )
        if not smoke or d <= SMOKE_THROUGH
    ]
    rep.split("sessions", [rule["symbol"]] * len(days), unit="days")
    rows, eligible, no_close = [], [], []
    for d in days:
        chains = load_day(conn, d, rep)
        if chains:
            if closes.get(d):
                eligible.append(d)
                rows.extend(session_rows(chains, d, float(closes[d])))
            else:
                no_close.append(d)
        rep.advance("sessions", key=rule["symbol"], current=d)
    lines = "\n".join(days)
    inputs = {"sessions": len(days), "first": days[0] if days else None, "last": days[-1] if days else None,
              "sha256": hashlib.sha256(lines.encode()).hexdigest()}  # fmt: skip
    return {"rows": rows, "eligible": eligible, "no_close": no_close, "inputs": inputs}


def result_doc(run: dict, smoke: bool = False) -> dict:
    arms = judge(run["rows"], run["eligible"])
    eligible = run["eligible"]
    doc = {
        "licence": common.LICENSE,
        "item": ITEM,
        "rule": FORECAST_RULE,
        "window": {"from": eligible[0] if eligible else None, "through": eligible[-1] if eligible else None},
        "arms": arms,
        "verdict": {c: a["verdict"] for c, a in arms.items()},
        "reported": reported(run["rows"]),
        "beside": {"no_close": run["no_close"], "inputs": run.get("inputs")},
    }
    if smoke:
        doc["smoke"], doc["verdict"] = True, "smoke"
    return doc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("study")
    st.add_argument("--smoke", action="store_true", help=f"the sessions through {SMOKE_THROUGH}")
    st.add_argument("--out", default=None)
    args = p.parse_args(argv)
    from cherrypick.backtest import settings, store

    s = store.tagged(settings.load(None), "full")
    db = store.db_path(s, FORECAST_RULE["symbol"], 60)
    out = (
        Path(args.out)
        if args.out
        else common.out_dir(ITEM) / ("smoke.json" if args.smoke else "results.json")
    )
    job = f"premium_map_fill_item162-{'smoke' if args.smoke else 'study'}"
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        with core_progress.Reporter(job) as rep:
            run = study(conn, args.smoke, rep)
            rep.phase("write", total=1, unit="files")
            out.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(out, json.dumps(result_doc(run, args.smoke), indent=1, default=str))
            rep.advance("write")
    finally:
        conn.close()
    print(json.dumps({"written": str(out), "verdict": "smoke" if args.smoke else "study"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

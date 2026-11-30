"""Item 110: a put spread sold into the weekend, judged against the same delta held in the index.

The declaration is research/edge-hypotheses-plan.md section 110; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

**The rule.** On each session D whose closure to the next trading day E spans a Saturday (a Friday,
or the Thursday before a Friday holiday), and that is not an early close, at 15:50 sell the SPXW put
expiring E whose delta is nearest -0.40 among the two-sided puts below spot, and buy the put 25 points
under it. One spread. Nothing is managed in between. Two arms, Holm across them:

- `settle`: held to E's close and cash-settled ($5 per in-the-money leg).
- `buyback_0935`: bought back at E's 09:35 mark (the first of 09:35-09:50 that quotes both legs), the
  closure alone.

Each trade is filled at mid less core's slippage (`fees.slippage_dollars`, the verdict fill since
2026-11-07) with core's fee schedule, under `COSTS`, never the home config. The kit's three bars judge
each arm (`RULE`): the delta bar subtracts the spread's entry delta in index shares financed on the same
capital, the control. Holm across the arms gates the design part's capital and delta p; an arm Holm
refuses fails, and its holdout is not read. Everything reported beside the verdict (the breakdowns,
other fills, neighbours, the placebo, the MDE) covers only the parts each arm's verdict read, so a
holdout the rule did not read stays unseen.

- `study`: one run over the store, written to `{results}/results.json` with `verdict` per arm.
- `study --smoke`: the first `SMOKE_SESSIONS` weekend entries, to `smoke.json`, never a verdict.

Reads `SPX-time-warp.db` (entry and next-morning quotes), `SPX-60s.db`'s daily closes (E's settlement),
Cboe's VIX closes (description only) and the Treasury curve (the bill).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import fees, robustness
from cherrypick.core import progress as core_progress
from cherrypick.core import stats as core_stats

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as kit_rule

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = (
    {
        "on": "2026-11-30",
        "what": "everything reported beside the verdict covers only the parts each arm's verdict read",
        "why": "the first run's breakdowns, fills, neighbours, placebo and MDE covered the unread holdout",
        "decided": "user",
        "before_read": False,
    },
)

#: The kit's three bars on each arm, over one run cut at item 22's split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "holdout_min_n": 50,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 110},
    "delta": True,
    "splits": ["2025-01-01"],
}
#: Holm across the two arms, on the design part's capital and delta p.
HOLM_ALPHA = 0.05
#: A part where more than this share of its weekend entries could not be priced is no verdict.
MAX_SKIPPED_SHARE = 0.10

WINDOW = {
    "symbol": "SPX",
    "store": "SPX-time-warp.db",
    "closes": "SPX-60s.db",
    "from": "2022-05-16",
    "through": "2026-10-23",
}
ENTRY_TIME = "15:50"
SHORT_DELTA = 0.40
WIDTH = 25
BUYBACK_MARKS = ("09:35", "09:40", "09:45", "09:50")
ARMS = ("settle", "buyback_0935")
#: Core's cost defaults, stated so the home config cannot move a verdict.
COSTS: dict = {}
FILLS = ("model", "working", "mid")
VERDICT_FILL = "model"
#: Reported beside the verdict, never used to re-choose the declared setting.
NEIGHBOURS = {"delta": (0.30, 0.50), "width": (15, 50), "at": ("15:45", "15:55")}
VIX_BANDS = (15.0, 20.0, 25.0, math.inf)
SMOKE_SESSIONS = 10
RATE_STALE_DAYS = 10
WORST_N = 5

CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

PASS, FAIL, NO_VERDICT, NOT_READ = "pass", "fail", "no verdict", "not read"


# --------------------------------------------------------------------------- the calendar
def spans_saturday(day: str, expiration: str) -> bool:
    a, b = date.fromisoformat(day), date.fromisoformat(expiration)
    return any((a + timedelta(i)).weekday() == 5 for i in range(1, (b - a).days))


def entry_kind(day: str, expiration: str) -> str | None:
    """`weekend` for a judged entry, `weeknight` for a closure without a Saturday (the placebo), None
    for a session the rule never enters: an early close, or an expiry that is not the next session."""
    d = date.fromisoformat(day)
    if cal.is_early_close(d) or cal.next_trading_day(d).isoformat() != expiration:
        return None
    return "weekend" if spans_saturday(day, expiration) else "weeknight"


# --------------------------------------------------------------------------- pricing
def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed. Looser than `core.legbars.two_sided` (which wants a
    positive bid) on purpose: a far long put can bid nothing and still be bought at its ask."""
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def pick_short(chain: dict, spot: float, target: float) -> float | None:
    """The two-sided put below spot whose delta is nearest -`target`."""
    best = None
    for (k, r), q in chain.items():
        if r != "P" or k >= spot or q.get("delta") is None or not two_sided(q):
            continue
        gap = abs(q["delta"] + target)
        if best is None or gap < best[0] or (gap == best[0] and k > best[1]):
            best = (gap, k)
    return None if best is None else best[1]


def spread_legs(short: float, width: float) -> list[tuple[tuple[float, str], int]]:
    """Short the put at `short`, long the put `width` points under it, signed as held."""
    return [((short, "P"), -1), ((short - width, "P"), 1)]


def quotes_for(chain: dict, legs: list) -> list[dict] | None:
    """Each leg's quote, or None unless every leg is two-sided and carries a delta (the control needs it)."""
    qs = [chain.get(k) for k, _ in legs]
    return qs if all(two_sided(q) and q.get("delta") is not None for q in qs) else None


def held_mid(qs: list[dict], legs: list) -> float:
    """What the spread is worth to its holder per share at mid (negative for a short credit spread)."""
    return sum(n * (q["bid"] + q["ask"]) / 2 for q, (_, n) in zip(qs, legs, strict=True))


def touch(qs: list[dict], legs: list, *, opening: bool) -> float:
    """The spread's price at the touch: a sale hits the short's bid and the long's ask, a buy-back the
    short's ask and the long's bid."""
    near, far = ("bid", "ask") if opening else ("ask", "bid")
    return -sum(n * (q[near] if n < 0 else q[far]) for q, (_, n) in zip(qs, legs, strict=True))


def fill_at(qs: list[dict], legs: list, fill: str, *, opening: bool) -> tuple[float, float, float]:
    """(price per share, fee $, slippage $) to sell the spread (`opening`) or buy it back. `model` is
    mid less core's slippage, `working` halfway to the touch, `mid` the mid; the fee is core's
    schedule in every case."""
    mid = -held_mid(qs, legs)
    fee_of = fees.ic_open_fee if opening else fees.ic_close_fee
    fee = fee_of("SPX", 1, legs=2, sell_legs=1, ndigits=4)
    if fill == "model":
        return mid, fee, fees.slippage_dollars(qs, 1, COSTS, symbol="SPX")
    if fill == "working":
        return (mid + touch(qs, legs, opening=opening)) / 2, fee, 0.0
    return mid, fee, 0.0


def owed_at(legs: list, s: float) -> tuple[float, int]:
    """What the short spread's holder owes per share at settlement, and the in-the-money legs."""
    owed, itm = 0.0, 0
    for (k, _), n in legs:
        v = max(0.0, k - s)
        owed -= n * v
        itm += v > 0
    return owed, itm


def position_delta(qs: list[dict], legs: list) -> float:
    """The spread's delta in index shares at entry, from each leg's quoted (signed) delta."""
    return sum(n * q["delta"] * 100.0 for q, (_, n) in zip(qs, legs, strict=True))


# --------------------------------------------------------------------------- one trade
def trade(
    entry: dict,
    path: dict,
    settle: float,
    *,
    at: str,
    delta: float,
    width: float,
    fill: str,
    marks: tuple = BUYBACK_MARKS,
) -> dict:
    """Both arms of one entry in whole-position dollars, or {"skip": why}."""
    chain = entry.get(at)
    if not chain:
        return {"skip": "no entry quote"}
    spot = next(iter(chain.values()))["underlying"]
    if spot is None:
        return {"skip": "no spot at entry"}
    short = pick_short(chain, spot, delta)
    if short is None:
        return {"skip": "no short put"}
    legs = spread_legs(short, width)
    qs = quotes_for(chain, legs)
    if qs is None:
        return {"skip": "long put not two-sided or without a delta"}
    credit, open_fee, open_slip = fill_at(qs, legs, fill, opening=True)
    if credit <= 0 or credit >= width:
        return {"skip": "credit outside the width"}
    bp = round((width - credit) * 100.0, 2)
    base = {
        "spot": spot,
        "short": short,
        "credit": round(credit, 4),
        "bp": bp,
        "delta": position_delta(qs, legs),
    }
    arms = {}
    owed, itm = owed_at(legs, settle)
    cost = open_fee + open_slip + fees.ic_expire_fee(itm)
    gross = (credit - owed) * 100.0
    arms["settle"] = {
        "net": round(gross - cost, 2),
        "cost": round(cost, 2),
        "s1": settle,
        "how": f"settled {itm} itm",
    }
    t = next((m for m in marks if quotes_for(path.get(m) or {}, legs) is not None), None)
    arms["buyback_0935"] = None
    if t is not None:
        debit, close_fee, close_slip = fill_at(quotes_for(path[t], legs), legs, fill, opening=False)
        cost = open_fee + open_slip + close_fee + close_slip
        gross = (credit - debit) * 100.0
        arms["buyback_0935"] = {
            "net": round(gross - cost, 2),
            "cost": round(cost, 2),
            "s1": next(iter(path[t].values()))["underlying"],
            "how": f"bought {t}",
        }
    return {**base, "arms": arms}


def kit_row(day: str, expiration: str, t: dict, arm: str, rate: float) -> dict | None:
    """One arm of one trade as the kit reads it, with its financed delta (the control)."""
    a = t["arms"].get(arm)
    if a is None:
        return None
    days = (date.fromisoformat(expiration) - date.fromisoformat(day)).days
    return {
        "date": day,
        "net": a["net"],
        "cost": a["cost"],
        "bp": t["bp"],
        "days": days,
        "rate": rate,
        "financed": ck.financed_delta(t["delta"], t["spot"], a["s1"], t["bp"], rate, days),
    }


# --------------------------------------------------------------------------- verdict gates
# Both gates run on the kit's verdict block after `kit_rule.evaluate`: the kit leaves Holm across
# arms to the study, and has no coverage floor.
def refuse(b: dict, i: int, verdict: str, **why) -> None:
    """Rewrite arm `b`'s part `i` to `verdict`, mark every later part not read, and set the arm's verdict."""
    b["parts"][i] = {**b["parts"][i], "verdict": verdict, **why}
    b["parts"][i + 1 :] = [
        {"from": p["from"], "before": p["before"], "n": p["n"], "verdict": NOT_READ}
        for p in b["parts"][i + 1 :]
    ]
    b["verdict"] = verdict


def holm_gate(block: dict, alpha: float = HOLM_ALPHA) -> dict:
    """Holm across the arms on each one's design p (the larger of its capital and delta p). An arm whose
    design the kit passed but Holm refuses fails, and its later parts are marked not read."""
    ps = {}
    for arm, b in block["arms"].items():
        bars = b["parts"][0].get("bars") or {}
        p = [bars.get(k, {}).get("p") for k in ("capital", "delta")]
        ps[arm] = max(p) if all(x is not None for x in p) else 1.0
    ok = core_stats.holm(ps, alpha=alpha)
    for arm, b in block["arms"].items():
        b["holm"] = {"p": ps[arm], "ok": ok[arm]}
        if b["parts"][0].get("verdict") == PASS and not ok[arm]:
            refuse(b, 0, FAIL, failed=[*b["parts"][0].get("failed", []), "holm"])
        block["verdict"][arm] = b["verdict"]
    block["holm_alpha"] = alpha
    return block


def coverage_gate(
    block: dict,
    eligible: dict[int, int],
    skipped: dict[str, dict[int, int]],
    max_share: float = MAX_SKIPPED_SHARE,
) -> dict:
    """A part where more than `max_share` of its weekend entries could not be priced for an arm (`skipped`
    per arm, per part) is no verdict for that arm, and its later parts are not read (a fail stands)."""
    block["coverage"] = {
        arm: {
            i: {"eligible": eligible.get(i, 0), "skipped": skipped[arm].get(i, 0)} for i in sorted(eligible)
        }
        for arm in block["arms"]
    }
    for arm, b in block["arms"].items():
        short = {i for i, n in eligible.items() if n and skipped[arm].get(i, 0) / n > max_share}
        for i, part in enumerate(b["parts"]):
            if i in short and part.get("verdict") not in (NOT_READ, FAIL):
                refuse(b, i, NO_VERDICT, why="too many entries unpriced")
                break
        block["verdict"][arm] = b["verdict"]
    return block


def part_of(day: str, splits: list[str]) -> int:
    return sum(1 for s in splits if day >= s)


def read_parts(block: dict) -> dict[str, set[int]]:
    """Each arm's parts the verdict read. A part marked not read stays unseen in everything reported."""
    return {
        arm: {i for i, p in enumerate(b["parts"]) if p.get("verdict") != NOT_READ}
        for arm, b in block["arms"].items()
    }


def only_read(rows: list[dict], parts: set[int], splits: list[str]) -> list[dict]:
    """The rows dated in a part the verdict read, so nothing reported shows a holdout it did not read."""
    return [r for r in rows if part_of(r["date"], splits) in parts]


# --------------------------------------------------------------------------- reporting
def mean_or_none(xs: list[float]) -> float | None:
    return round(statistics.fmean(xs), 2) if xs else None


def summary(rows: list[dict]) -> dict:
    nets = [r["net"] for r in rows]
    return {
        "n": len(nets),
        "mean_net": mean_or_none(nets),
        "mean_financed": mean_or_none([r["financed"] for r in rows]),
        "mean_beyond_delta": mean_or_none([r["net"] - r["financed"] for r in rows]),
        "win_rate": round(sum(x > 0 for x in nets) / len(nets), 4) if nets else None,
    }


def vix_band(v: float | None) -> str:
    if v is None:
        return "unknown"
    low = 0.0
    for top in VIX_BANDS:
        if v < top:
            return f"{low:g}+" if top == math.inf else f"{low:g}-{top:g}"
        low = top
    return "unknown"


def described(rows: list[dict], prior_vix: dict[str, float | None]) -> dict:
    """Context, never judged: by year, by closure length, by VIX band (D-1's close), the worst entries."""
    groups: dict[str, dict[str, list]] = {
        "year": defaultdict(list),
        "closure_days": defaultdict(list),
        "vix": defaultdict(list),
    }
    for r in rows:
        groups["year"][r["date"][:4]].append(r)
        groups["closure_days"]["3" if r["days"] <= 3 else "4+"].append(r)
        groups["vix"][vix_band(prior_vix.get(r["date"]))].append(r)
    worst = sorted(rows, key=lambda r: r["net"])[:WORST_N]
    return {
        **{k: {g: summary(v) for g, v in sorted(d.items())} for k, d in groups.items()},
        "worst": [{"date": r["date"], "net": r["net"], "financed": r["financed"]} for r in worst],
        "cost_stress": robustness.cost_stress([r["net"] for r in rows], [r["cost"] for r in rows])
        if rows
        else None,
    }


# --------------------------------------------------------------------------- the store
def hhmm(ts: str) -> str:
    return ts[11:16]


def load_session(db: sqlite3.Connection, day: str) -> tuple[dict, dict]:
    """({hhmm: {(strike, right): quote}} for D's entry bars, the same for E's morning path)."""
    entry: dict = defaultdict(dict)
    path: dict = defaultdict(dict)
    for leg, ts, k, r, bid, ask, delta, und in db.execute(
        "SELECT leg, ts, strike, right, bid, ask, delta, underlying FROM quotes WHERE day = ?", (day,)
    ):
        bars = entry if leg == "entry" else path
        bars[hhmm(ts)][(float(k), r)] = {"bid": bid, "ask": ask, "delta": delta, "underlying": und}
    return entry, path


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

    d = paths.results_dir() / "research" / "item110"
    d.mkdir(parents=True, exist_ok=True)
    return d


def replay(
    entries: list[tuple[str, str]],
    sessions: dict[str, tuple[dict, dict]],
    closes: dict,
    rate,
    *,
    fill: str,
    rep=None,
    phase: str | None = None,
    **setting,
) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """Every arm's kit rows over `entries`, read from `sessions` (each loaded once by `load_session`),
    and the skip reason of each entry not priced."""
    kw = {"at": ENTRY_TIME, "delta": SHORT_DELTA, "width": WIDTH, **setting}
    rows: dict[str, list[dict]] = {a: [] for a in ARMS}
    skips: dict[str, str] = {}
    for day, exp in entries:
        settle = closes.get(exp)
        if settle is None:
            skips[day] = "no settlement close"
        else:
            entry, path = sessions[day]
            t = trade(entry, path, settle, fill=fill, **kw)
            if "skip" in t:
                skips[day] = t["skip"]
            else:
                r = rate(day)
                for a in ARMS:
                    row = kit_row(day, exp, t, a, r)
                    if row is None:
                        skips.setdefault(f"{day}:{a}", "no buy-back quote")
                    else:
                        rows[a].append(row)
        if rep is not None and phase is not None:
            rep.advance(phase, key=WINDOW["symbol"], current=day)
    return rows, skips


def fingerprint(sessions: dict[str, tuple[dict, dict]], closes: dict, entries: list[tuple[str, str]]) -> dict:
    """What the run read: every session's quotes (weekends and the placebo) and each expiry's
    settlement close, hashed by value."""
    digest = hashlib.sha256()
    for day, exp in entries:
        digest.update(f"{day}>{exp}:{closes.get(exp)};".encode())
        for bars in sessions[day]:
            for t in sorted(bars):
                for k in sorted(bars[t]):
                    q = bars[t][k]
                    digest.update(f"{t}|{k}|{q['bid']}|{q['ask']}|{q['delta']}|{q['underlying']};".encode())
    return {
        "stores": [WINDOW["store"], WINDOW["closes"]],
        "sessions": len(entries),
        "sha256": digest.hexdigest(),
    }


def cmd_study(args) -> int:
    from cherrypick.core import volindex

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 110 reads its store")
    vendor = paths.vendor_dir(s)
    tw = sqlite3.connect(f"file:{vendor / WINDOW['store']}?mode=ro", uri=True)
    spx = sqlite3.connect(f"file:{vendor / WINDOW['closes']}?mode=ro", uri=True)
    try:
        closes = {
            d: c for d, c in spx.execute("SELECT trade_date, close FROM daily_closes WHERE symbol = 'SPX'")
        }
        fetched = tw.execute(
            "SELECT DISTINCT day, expiration FROM fetched WHERE day BETWEEN ? AND ? ORDER BY day",
            (WINDOW["from"], WINDOW["through"]),
        ).fetchall()
        kinds = {(d, e): entry_kind(d, e) for d, e in fetched}
        weekends = [k for k, v in kinds.items() if v == "weekend"]
        weeknights = [k for k, v in kinds.items() if v == "weeknight"]
        if args.smoke:
            weekends, weeknights = weekends[:SMOKE_SESSIONS], weeknights[:SMOKE_SESSIONS]
        if not weekends:
            raise SystemExit(f"no weekend entries in {WINDOW['store']} {WINDOW['from']}..{WINDOW['through']}")
        vix = volindex.closes("VIX")
        prior_vix = {d: next(iter(volindex.before(vix, d, 1)), None) for d, _ in weekends}
        rate = _rate_reader()
        for d, _ in weekends + weeknights:
            rate(d)  # every bill rate up front: a gap stops the run before the replays, not after
        neighbour_runs = [(k, v) for k, vals in NEIGHBOURS.items() for v in vals]
        total = len(weekends) * (1 + len(FILLS) + len(neighbour_runs)) + 2 * len(weeknights)
        with core_progress.Reporter(
            "weekend_put_spread_item110-smoke" if args.smoke else "weekend_put_spread_item110-study"
        ) as rep:
            rep.split("sessions", [WINDOW["symbol"]] * total, unit="days")
            sessions = {}
            for d, _ in weekends + weeknights:
                sessions[d] = load_session(tw, d)
                rep.advance("sessions", key=WINDOW["symbol"], current=d)
            run = {"sessions": sessions, "closes": closes, "rate": rate, "rep": rep, "phase": "sessions"}
            by_fill = {fill: replay(weekends, fill=fill, **run) for fill in FILLS}
            rows, skips = by_fill[VERDICT_FILL]
            neighbours = {}
            for k, v in neighbour_runs:
                neighbours[f"{k}={v}"], _ = replay(weekends, fill=VERDICT_FILL, **run, **{k: v})
            placebo, placebo_skips = replay(weeknights, fill=VERDICT_FILL, **run)
        read = fingerprint(sessions, closes, weekends + weeknights)
    finally:
        tw.close()
        spx.close()

    splits = RULE["splits"]
    eligible = Counter(part_of(d, splits) for d, _ in weekends)
    # An entry is unpriced for an arm when the whole entry was skipped or only that arm's exit was.
    skipped = {
        a: Counter(part_of(d, splits) for d, _ in weekends if d in skips or f"{d}:{a}" in skips) for a in ARMS
    }
    block = kit_rule.evaluate(RULE, {a: rows[a] for a in ARMS})
    block = holm_gate(block)
    block = coverage_gate(block, eligible, skipped)
    parts = read_parts(block)

    def seen(arm_rows: dict[str, list[dict]]) -> dict[str, list[dict]]:
        return {a: only_read(arm_rows[a], parts[a], splits) for a in ARMS}

    shown = seen(rows)
    doc = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": 110,
        "rule": RULE,
        "window": {
            **WINDOW,
            "splits": splits,
            "entries": [weekends[0][0], weekends[-1][0]] if weekends else None,
        },
        "provisional": "item 22 read these sessions (a 10-delta condor, both sides): any pass is provisional",
        "arms": block["arms"],
        "bars": block,
        "verdict": block["verdict"],
        "reported": {
            "parts": {a: sorted(parts[a]) for a in ARMS},
            "described": {a: described(shown[a], prior_vix) for a in ARMS},
            "fills": {f: {a: summary(got) for a, got in seen(by_fill[f][0]).items()} for f in FILLS},
            "neighbours": {
                name: {a: summary(got) for a, got in seen(arm_rows).items()}
                for name, arm_rows in neighbours.items()
            },
            "weeknight_placebo": {a: summary(got) for a, got in seen(placebo).items()},
            "weeknight_skips": len(placebo_skips),
            "skips": skips,
            "planned_mde": {
                a: robustness.planned_mde([r["net"] - r["financed"] for r in shown[a]], len(shown[a]))
                for a in ARMS
            },
        },
        "inputs": read,
    }
    if args.smoke:
        doc = {**doc, "smoke": True, "verdict": "smoke"}
    name = "smoke.json" if args.smoke else "results.json"
    path = Path(args.out) if args.out else out_dir() / name
    path.write_text(json.dumps(doc, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--out", default=None)
    p.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_SESSIONS} weekend entries")
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

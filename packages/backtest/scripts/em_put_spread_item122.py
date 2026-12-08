"""Item 122: an SPX 0DTE put spread sold at the expected move at 10:00 ET, held or taken at a target.

The declaration is research/edge-hypotheses-plan.md section 122; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

**The rule.** On each regular session from `WINDOW["from"]` through `WINDOW["through"]` (early closes
left out), at the 10:00 ET sample of the same-day SPXW expiry:

- the expected move is 0.85 of the at-the-money straddle at mid (`EM_MULT`): the call's and the
  put's mids at the listed strike nearest spot that quotes both two-sided (the lower strike on a tie);
- sell the highest two-sided put at or below spot less the expected move, and buy the put `WIDTH`
  points under it. One spread. The credit must lie between zero and the width.

Three arms on the same entries, Holm across them:

- `hold`: held to the session's close and cash-settled ($5 per in-the-money leg).
- `pt25`, `pt50`: bought back at the first minute from 10:01 through 15:59 whose buy-back mid is at
  most 75% (50%) of the entry credit, both legs two-sided; held to the close otherwise.

Each fill is mid less core's slippage (`fees.slippage_dollars`, the verdict fill) with core's fee
schedule, under `COSTS`, never the home config. The kit's three bars judge each arm (`RULE`): the delta
bar subtracts the spread's entry delta in index shares, financed on the same capital from the 10:00
spot to the exit. Everything reported beside the verdict covers only the parts each arm's verdict read.

- `study`: one run over the store, written to `{results}/results.json`.
- `study --smoke`: the first `SMOKE_SESSIONS` sessions, to `smoke.json`, never a verdict.

Reads only `SPX-60s-full.db` (the full set's same-day store: quotes, spot, closes) and the Treasury
curve (the bill).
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

#: The kit's three bars on each arm, over one run cut at the backtest's declared split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "holdout_min_n": 50,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 122},
    "delta": True,
    "splits": ["2025-07-01"],
    # Holm across the three arms, on the design part's capital and delta p.
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    # A part where more than this share of an arm's sessions could not be priced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

WINDOW = {"symbol": "SPX", "store": "SPX-60s-full.db", "from": "2022-05-16", "through": "2026-12-04"}
ENTRY_TIME = "10:00"
LAST_MARK = "15:59"
WIDTH = 20
#: The platforms' expected move: 0.85 of the at-the-money straddle.
EM_MULT = 0.85
#: Each arm's profit target as the share of the entry credit kept; None holds to the close.
TARGETS = {"hold": None, "pt25": 0.25, "pt50": 0.50}
ARMS = tuple(TARGETS)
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
WORST_N = 5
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
    `load_session`'s: the 10:00 chain and spot, and each later minute's put quotes and spot."""
    if session.get("chain") is None:
        return {"skip": "no 10:00 same-day sample"}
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
    for arm, keep in TARGETS.items():
        gross, cost, s1, how = (
            (credit - owed) * 100.0,
            opened + fees.ic_expire_fee(itm),
            close,
            f"settled {itm} itm",
        )
        if keep is not None:
            for t, (bars, s) in session["marks"]:
                mq = quotes_for(bars, legs)
                if mq is not None and spread_mid(mq, legs) <= (1.0 - keep) * credit:
                    debit, close_fee, close_slip = fill_at(mq, legs, fill, opening=False)
                    gross, cost, s1, how = (
                        (credit - debit) * 100.0,
                        opened + close_fee + close_slip,
                        s,
                        f"bought {t}",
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
    """Every put strike a setting could hold, from the 10:00 chain: the later minutes read only these."""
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
    """{"chain": {(strike, right): quote} at 10:00 or None, "spot", "close", "source", "marks": [(hhmm,
    ({(strike, "P"): quote}, spot))] for each minute from 10:01 through 15:59, holding only the strikes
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

    d = paths.results_dir() / "research" / "item122"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- the run
def trades(inputs: list[str], conn, rep: core_progress.Reporter, rate=None) -> dict:
    """One run over the sessions `inputs`, a session at a time: each is read once (reporting as it
    goes), replayed under every fill and setting, hashed into the fingerprint and let go."""
    rate = rate or _rate_reader()
    by_fill = {f: ({a: [] for a in ARMS}, {}) for f in FILLS}
    neighbors = {name: {a: [] for a in ARMS} for name in SETTINGS if name != "declared"}
    settled_by: dict[str, int] = {}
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
                settled_by[sess["source"]] = settled_by.get(sess["source"], 0) + 1
        rep.advance("sessions", key=WINDOW["symbol"], current=day)
    return {
        "by_fill": by_fill,
        "neighbors": neighbors,
        "settled_by": settled_by,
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
        "targets_hit": sum(r["how"].startswith("bought") for r in rows),
    }


def report(rows: list[dict]) -> dict:
    """What is reported beside one arm's verdict, over the parts it read."""
    worst = sorted(rows, key=lambda r: r["net"])[:WORST_N]
    return {**summary(rows), "worst": [{k: r[k] for k in ("date", "net", "financed", "how")} for r in worst]}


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
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 122, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def beside(doc: dict, got: dict, skips: dict) -> dict:
    """Fills, neighbors, the paired read against `hold` and the MDE, over the parts each arm read."""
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
        "planned_mde": {
            a: robustness.planned_mde([r["net"] - r["financed"] for r in shown[a]], len(shown[a]))
            for a in ARMS
        },
    }


def document(got: dict, days: list[str]) -> dict:
    """The whole result `cmd_study` writes, from `trades`' output over `days`: pure."""
    rows, skips = got["by_fill"][VERDICT_FILL]
    doc = result_doc(rows, coverage=unpriced(days, skips))
    doc["window"] = {**WINDOW, "splits": RULE["splits"], "sessions": len(days)}
    doc["provisional"] = (
        "MEIC's 0DTE studies read these sessions (condors, both sides): any pass is provisional"
    )
    doc["beside"] = {**beside(doc, got, skips), "settled_by": got["settled_by"]}
    doc["inputs"] = got["fingerprint"]
    return doc


def rows_file(got: dict, doc: dict, judged: dict = WINDOW) -> list[dict]:
    """The rows file beside the result: every fill's trades in the judged window, cut to the parts each
    arm's verdict read (`study.rows`): pure."""
    return kit_rows.lines(
        study="item122",
        block=doc,
        inputs=doc["inputs"],
        by_fill={f: got["by_fill"][f][0] for f in FILLS},
        verdict_fill=VERDICT_FILL,
        judged={"from": judged["from"], "through": judged["through"]},
    )


def cmd_study(args) -> int:
    import sqlite3

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 122 reads its store")
    days = sessions_in(WINDOW["from"], WINDOW["through"])
    if args.smoke:
        days = days[:SMOKE_SESSIONS]
    conn = sqlite3.connect(f"file:{paths.vendor_dir(s) / WINDOW['store']}?mode=ro", uri=True)
    try:
        with study_run.reporter(122, args.smoke) as rep:
            got = trades(days, conn, rep)
    finally:
        conn.close()
    doc = document(got, days)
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

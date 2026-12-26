"""Item 174: METF, six afternoon SPX 0DTE credit spreads on the side an EMA pair picks, against no view

The declaration is research/items/item174.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

On each regular full session that lists a same-day expiry, Fed decision and Fed minutes days left out,
at each of `ENTRY_TIMES`: the fast EMA of the session's one-minute spots over the slow one sells a put
spread, under it a call spread. The spread is `width` points wide and sold where its mid credit is
nearest the target inside the credit band; no such spread is no entry. Each entry is held to the
settlement, or bought back at the minute after the one whose mid reaches twice the credit.

Two literals decide it, and a pass needs both: `RULE` (the kit's three bars over sessions, Holm across
the four arms) and `CONTROL_RULE` (each session's gated entries against selling both sides of the same
slots at half size, the seller with no view).

A minute-store study on the kit (`common.step` over `minutesource.source(MINUTE)`). SPX decides; the
XSP version (a tenth of the size, its own store and fees) and two other widths are reported.

- `study`: writes `{results}/results.json` and `trades.jsonl` beside it.
- `study --smoke`: the window's first `smoke_sessions` sessions, to `{results}/smoke.json`.
"""

from __future__ import annotations

import statistics
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import fees, progress, robustness
from cherrypick.core import indicators as ind

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import cli, common, minutesource
from cherrypick.backtest.study import reported as kit_reported
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on each arm's sessions, one read over the whole window.
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 174, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: The gate against no view, fixed by the declaration before any run.
CONTROL_RULE = {"t_bar": 2.0, "halves": "2023-07-01", "min_n": 150}

MINUTE = {"store": "SPX-60s-full.db", "from": "2020-01-02", "through": "2026-12-23", "smoke_sessions": 30}
XSP_STORE = "XSP-60s-full.db"

ENTRY_TIMES = ("12:30", "13:00", "13:30", "14:00", "14:30", "14:45")
#: The last minute a stop can trigger or fill on; a position past it settles at the close.
LAST_MARK = "15:59"
PAIRS = {"ema20-40": (20, 40), "ema5-40": (5, 40)}
#: A stop triggers once the spread's mid reaches this many times its credit; None holds.
EXITS = {"stop": 2.0, "hold": None}
ARMS = {f"{p}-{e}": (p, e) for p in PAIRS for e in EXITS}

#: What is traded: the width and the credit (target, least, most) per share. Only `SPX` is judged.
SETTINGS = {
    "SPX": {"symbol": "SPX", "width": 30.0, "credit": (2.00, 1.25, 2.50)},
    "SPX-25-wide": {"symbol": "SPX", "width": 25.0, "credit": (2.00, 1.25, 2.50)},
    "SPX-35-wide": {"symbol": "SPX", "width": 35.0, "credit": (2.00, 1.25, 2.50)},
    "XSP": {"symbol": "XSP", "width": 3.0, "credit": (0.20, 0.125, 0.25)},
}
JUDGED = "SPX"

#: Core's cost defaults, stated so the home config cannot move a verdict.
COSTS: dict = {}
RATE_STALE_DAYS = 10
WORST_N = 5
RIGHTS = ("P", "C")
SIDE = {0: "P", 1: "C"}
ET = ZoneInfo("America/New_York")
PASS, FAIL, NO_VERDICT = ck.PASS, ck.FAIL, ck.NO_VERDICT

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: the smoke first, so a
#: crash or an arm that judges no trades shows in minutes, not after the whole run.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the rule, pure
def fed_day(day: str) -> bool:
    """A Fed decision day, or its minutes' day three weeks later. A year core's calendar does not hold is
    refused, never read as quiet."""
    d = date.fromisoformat(day)
    earlier = d - timedelta(days=21)
    for x in (d, earlier):
        if not cal.fomc_year_known(x.year):
            raise SystemExit(f"item 174: core's calendar holds no Fed dates for {x.year}")
    return cal.is_fomc_day(d) or cal.is_fomc_day(earlier)


def gate_side(spots: list[float], pair: tuple[int, int]) -> str | None:
    """`P` with the fast EMA over the slow at the last spot, `C` under it, None when they are equal or
    the session is too short for the slow one."""
    fast, slow = (ind.ema(spots, n) for n in pair)
    if not spots or fast[-1] is None or slow[-1] is None or fast[-1] == slow[-1]:
        return None
    return "P" if fast[-1] > slow[-1] else "C"


def spread_mid(quotes: dict, legs: tuple) -> float | None:
    """What the short spread is worth per share at mid, None unless both legs are two-sided."""
    short, long = (quotes.get(k) for k in legs)
    if not (common.two_sided(short) and common.two_sided(long)):
        return None
    return (short["bid"] + short["ask"] - long["bid"] - long["ask"]) / 2


def pick(chain: dict, spot: float, right: str, width: float, credit: tuple) -> tuple | str:
    """The out-of-the-money spread whose mid credit is nearest the target inside the band, the one
    further out on a tie, as ((short, right), (long, right)). Otherwise why there is none: `no credit`
    (the rule's own floor, no entry) or `past the store's strikes` (every spread the store holds pays
    more than the band, so the one wanted is not there to read)."""
    target, least, most = credit
    out = -1 if right == "P" else 1
    priced = []
    for k, r in chain:
        if r != right or (k - spot) * out < 0:
            continue
        legs = ((k, right), (k + out * width, right))
        c = spread_mid(chain, legs)
        if c is not None:
            priced.append((c, abs(k - spot), legs))
    if not priced:
        return "unpriced"
    inside = [p for p in priced if least - 1e-9 <= p[0] <= most + 1e-9]
    if inside:
        return min(inside, key=lambda p: (round(abs(p[0] - target), 6), -p[1]))[2]
    return "past the store's strikes" if min(p[0] for p in priced) > most else "no credit"


def slippage(quotes: dict, legs: tuple, symbol: str) -> float:
    return fees.slippage_dollars([quotes[k] for k in legs], 1, COSTS, symbol=symbol)


def owed(legs: tuple, close: float) -> tuple[float, int]:
    """What the short spread owes per share at settlement, and how many legs are in the money."""
    value = [max(0.0, (k - close) if r == "P" else (close - k)) for k, r in legs]
    return value[0] - value[1], sum(v > 0 for v in value)


def enter(chain: dict, spot: float, right: str, setting: dict) -> dict | str:
    """One spread sold, or why not. A leg with no stored delta is `unpriced`: its control is unknown."""
    legs = pick(chain, spot, right, setting["width"], setting["credit"])
    if isinstance(legs, str):
        return legs
    deltas = [chain[k].get("delta") for k in legs]
    if None in deltas:
        return "unpriced"
    credit = spread_mid(chain, legs)
    return {
        "legs": legs,
        "right": right,
        "credit": credit,
        "spot": spot,
        "delta": (deltas[1] - deltas[0]) * 100.0,
        "bp": round((setting["width"] - credit) * 100.0, 2),
        "fees": fees.ic_open_fee(setting["symbol"], 1, legs=2, sell_legs=1, ndigits=4),
        "slip": slippage(chain, legs, setting["symbol"]),
    }


def close_out(pos: dict, marks: list, close: float, stop: float | None, symbol: str) -> dict:
    """The entry's result. `marks` are the minutes after it, `(hhmm, quotes, spot)`. A stop triggers on
    the first mid at or over `stop` credits and fills at the next minute that quotes both legs, at that
    minute's price, better or worse; with no such minute left it settles."""
    due = False
    for _t, quotes, spot in marks if stop is not None else ():
        m = spread_mid(quotes, pos["legs"])
        if m is None:
            continue
        if due:
            fee = pos["fees"] + fees.ic_close_fee(symbol, 1, legs=2, sell_legs=1, ndigits=4)
            slip = pos["slip"] + slippage(quotes, pos["legs"], symbol)
            back = m < stop * pos["credit"]
            return _result(pos, m, fee, slip, spot, "stopped, back under" if back else "stopped")
        due = m >= stop * pos["credit"] - 1e-9
    value, itm = owed(pos["legs"], close)
    return _result(pos, value, pos["fees"] + fees.ic_expire_fee(itm), pos["slip"], close, "settled")


def _result(pos: dict, paid: float, fee: float, slip: float, s1: float, how: str) -> dict:
    gross = (pos["credit"] - paid) * 100.0
    return {"gross": gross, "fees": fee, "slip": slip, "s1": s1, "how": how, **{
        k: pos[k] for k in ("right", "bp", "delta", "spot", "credit")
    }}  # fmt: skip


def session_row(day: str, entries: list[tuple[str, dict]], rate: float) -> dict:
    """One session's entries as the kit reads them: one row, the buying power of every entry added up
    and held for the day, though a stopped one frees its own early."""
    es = [e for _, e in entries]
    financed = sum(ck.financed_delta(e["delta"], e["spot"], e["s1"], e["bp"], rate, 1) for e in es)
    fee, slip = sum(e["fees"] for e in es), sum(e["slip"] for e in es)
    gross = sum(e["gross"] for e in es)
    return {
        "date": day,
        "net": round(gross - fee - slip, 2),
        "mid": round(gross - fee, 2),
        "bp": round(sum(e["bp"] for e in es), 2),
        "days": 1,
        "rate": rate,
        "financed": round(financed, 2),
        "fees": round(fee, 2),
        "slippage": round(slip, 2),
        "cost": round(fee + slip, 2),
        "entries": [
            {"at": t, "right": e["right"], "how": e["how"], "credit": round(e["credit"], 4),
             "net": round(e["gross"] - e["fees"] - e["slip"], 2)}
            for t, e in entries
        ],
    }  # fmt: skip


# --------------------------------------------------------------------------- one session
def play(session: dict, setting: dict) -> dict:
    """Every arm of one session under one setting: `{arm: {"entries", "unpriced", "control"}}`.
    `control` is the session's gated nets less the mean of both sides' over the slots that priced both,
    None with no such slot. `unpriced` counts slots whose wanted spread could not be read."""
    sym, close = setting["symbol"], session["close"]
    out = {a: {"entries": [], "unpriced": 0, "diffs": [], "no_credit": 0} for a in ARMS}
    for at in ENTRY_TIMES:
        got = session["entries"].get(at)
        if got is None or close is None:
            for a in ARMS:
                out[a]["unpriced"] += 1
            continue
        sold = {r: enter(got["chain"], got["spot"], r, setting) for r in RIGHTS}
        after = [mk for mk in session["marks"] if at < mk[0] <= LAST_MARK]
        done = {
            (r, e): close_out(p, after, close, stop, sym)
            for r, p in sold.items()
            if not isinstance(p, str)
            for e, stop in EXITS.items()
        }
        for a, (pair, e) in ARMS.items():
            side = gate_side(got["trail"], PAIRS[pair])
            if side is None:
                continue
            mine = done.get((side, e))
            if mine is None:
                out[a]["no_credit" if sold[side] == "no credit" else "unpriced"] += 1
                continue
            out[a]["entries"].append((at, mine))
            other = done.get(("C" if side == "P" else "P", e))
            if other is not None:
                nets = [x["gross"] - x["fees"] - x["slip"] for x in (mine, other)]
                out[a]["diffs"].append(nets[0] - sum(nets) / 2)
    for got in out.values():
        diffs = got.pop("diffs")
        got["control"] = round(sum(diffs), 2) if diffs else None
    return out


# --------------------------------------------------------------------------- the store
def hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts, ET).strftime("%H:%M")


def unlisted(conn, symbol: str, day: str) -> bool:
    """The vendor lists no same-day expiry for the day, so there is nothing to sell."""
    return bool(
        conn.execute("SELECT 1 FROM vendor_unlisted_days WHERE symbol = ? AND trade_date = ?", (symbol, day))
        .fetchone()
    )  # fmt: skip


def held_strikes(chain: dict, spot: float, settings: list[dict]) -> set[float]:
    legs = [pick(chain, spot, r, s["width"], s["credit"]) for s in settings for r in RIGHTS]
    return {k for got in legs if not isinstance(got, str) for k, _ in got}


def load_session(conn, symbol: str, day: str, settings: list[dict], rep: progress.Reporter) -> dict:
    """{"close", "entries": {hhmm: {"chain", "spot", "trail"}}, "marks": [(hhmm, quotes, spot)]}: whole
    chains at the entry times, and at every minute after the first only the strikes some entry holds."""
    rep.phase("minutes", unit="minutes")
    rep.at("minutes", f"{symbol} {day} samples")
    samples = conn.execute(
        "SELECT id, ts FROM gex_quote_samples WHERE symbol = ? AND trade_date = ? AND expiration = ? "
        "ORDER BY ts",
        (symbol, day, day),
    ).fetchall()
    rep.at("minutes", f"{symbol} {day} spots")
    spots = conn.execute(
        "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? ORDER BY ts", (symbol, day)
    ).fetchall()
    rep.at("minutes", f"{symbol} {day} close")
    at_ts = dict(spots)
    got = conn.execute(
        "SELECT close FROM daily_closes WHERE symbol = ? AND trade_date = ?", (symbol, day)
    ).fetchone()
    out: dict = {"close": got[0] if got else None, "entries": {}, "marks": []}
    held: set[float] = set()
    for sid, ts in samples:
        t = hhmm(ts)
        rep.advance("minutes", current=f"{symbol} {day} {t}")
        if t < ENTRY_TIMES[0] or t > LAST_MARK or at_ts.get(ts) is None:
            continue
        entry = t in ENTRY_TIMES and t not in out["entries"]
        if not entry and not held:
            continue
        sql, args = "SELECT side, strike, bid, ask, delta FROM gex_quotes WHERE sample_id = ?", [sid]
        if not entry:
            sql += f" AND side IN (0, 1) AND strike IN ({','.join('?' * len(held))})"
            args += sorted(held)
        quotes = {(k, SIDE[s]): {"bid": b, "ask": a, "delta": d} for s, k, b, a, d in conn.execute(sql, args)}
        if entry:
            trail = [s for x, s in spots if x <= ts and hhmm(x) >= "09:30"]
            out["entries"][t] = {"chain": quotes, "spot": at_ts[ts], "trail": trail}
            held |= held_strikes(quotes, at_ts[ts], settings)
        out["marks"].append((t, quotes, at_ts[ts]))
    rep.close_phase("minutes")
    return out


def fingerprint(day: str, symbol: str, s: dict) -> str:
    """What the run read of one session, by value and in order."""
    entries = [(t, e["spot"], e["trail"]) for t, e in s["entries"].items()]
    marks = [(t, sp, [(k, q["bid"], q["ask"], q["delta"]) for k, q in sorted(qs.items())])
             for t, qs, sp in s["marks"]]  # fmt: skip
    return repr((symbol, day, s["close"], entries, marks))


def open_xsp():
    return minutesource.minute_store(XSP_STORE)


# --------------------------------------------------------------------------- the run
def trades(
    inputs: minutesource.MinuteInputs,
    conn,
    rep: progress.Reporter,
    rate: Callable[[str], float] | None = None,
) -> common.Fills:
    """Every setting over the window, a session at a time. The judged setting's rows are the arms; the
    others, the control and the counts go to `result_doc` as `extra`."""
    rate = rate or common.rate_reader(RATE_STALE_DAYS)
    rows = {name: {a: [] for a in ARMS} for name in SETTINGS}
    control = {name: {a: [] for a in ARMS} for name in SETTINGS}
    coverage = {name: {a: {"eligible": [], "skipped": []} for a in ARMS} for name in SETTINGS}
    counts = {sym: {"fed days": 0, "no same-day expiry": 0} for sym in ("SPX", "XSP")}
    no_credit = {name: dict.fromkeys(ARMS, 0) for name in SETTINGS}
    rep.split("sessions", [s for s in ("SPX", "XSP") for _ in inputs.sessions], unit="days")
    xsp = open_xsp()
    try:
        for symbol, db in (("SPX", conn), ("XSP", xsp)):
            mine = {n: s for n, s in SETTINGS.items() if s["symbol"] == symbol}
            for day in inputs.sessions:
                why = "fed days" if fed_day(day) else None
                if why is None and unlisted(db, symbol, day):
                    why = "no same-day expiry"
                if why:
                    counts[symbol][why] += 1
                    rep.advance("sessions", key=symbol, current=day)
                    continue
                session = load_session(db, symbol, day, list(mine.values()), rep)
                inputs.saw(fingerprint(day, symbol, session))
                for name, setting in mine.items():
                    for a, got in play(session, setting).items():
                        coverage[name][a]["eligible"].append(day)
                        if got["unpriced"]:
                            coverage[name][a]["skipped"].append(day)
                        no_credit[name][a] += got["no_credit"]
                        if got["entries"]:
                            rows[name][a].append(session_row(day, got["entries"], rate(day)))
                        if got["control"] is not None:
                            control[name][a].append({"date": day, "net": got["control"]})
                rep.advance("sessions", key=symbol, current=day)
    finally:
        xsp.close()
    mid = {a: [{**r, "net": r["mid"], "slippage": 0.0} for r in rs] for a, rs in rows[JUDGED].items()}
    extra = {"rows": rows, "control": control, "coverage": coverage, "counts": counts, "no_credit": no_credit}
    return common.Fills(model=rows[JUDGED], mid=mid, extra=extra)


# --------------------------------------------------------------------------- the verdict
def mean_t(xs: list[float]) -> dict:
    """The mean, its t with sessions independent, and the count."""
    sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
    mean = statistics.fmean(xs) if xs else None
    return {"n": len(xs), "mean": mean, "t": mean / (sd / len(xs) ** 0.5) if sd else None}


def judge_control(rows: list[dict], rule: dict = CONTROL_RULE) -> dict:
    """The gate's part of the money: above zero at t >= `t_bar`, and above zero in each half."""
    whole = mean_t([r["net"] for r in rows])
    first = mean_t([r["net"] for r in rows if r["date"] < rule["halves"]])
    second = mean_t([r["net"] for r in rows if r["date"] >= rule["halves"]])
    out = {"whole": whole, "halves": {"first": first, "second": second}}
    if whole["n"] < rule["min_n"]:
        return {**out, "verdict": NO_VERDICT, "why": f"{whole['n']} sessions, under {rule['min_n']}"}
    ok = whole["t"] is not None and whole["t"] >= rule["t_bar"]
    ok = ok and all(h["mean"] is not None and h["mean"] > 0 for h in (first, second))
    return {**out, "verdict": PASS if ok else FAIL}


def combine(bars: str, control: str) -> str:
    """A pass needs both literals; a failure of either fails the arm."""
    if FAIL in (bars, control):
        return FAIL
    return PASS if bars == control == PASS else NO_VERDICT


def explain(kit_why: str, bars: str, control: dict) -> str:
    if control["verdict"] == PASS or (bars == NO_VERDICT and control["verdict"] == NO_VERDICT):
        return kit_why if bars != PASS else "the bars and the no-view control both passed"
    if control["verdict"] == NO_VERDICT:
        return f"{kit_why}; the no-view control: {control['why']}"
    return f"{kit_why}; the gate did not beat selling both sides by the declared t in both halves"


def summary(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    entries = [e for r in rows for e in r["entries"]]
    by: dict[str, list[float]] = {}
    for e in entries:
        for key in (e["at"], {"P": "puts", "C": "calls"}[e["right"]]):
            by.setdefault(key, []).append(e["net"])
    how: dict[str, int] = {}
    for e in entries:
        how[e["how"]] = how.get(e["how"], 0) + 1
    return {
        "n": len(rows),
        "entries": len(entries),
        "mean_net": round(statistics.fmean(r["net"] for r in rows), 2),
        "mean_mid": round(statistics.fmean(r["mid"] for r in rows), 2),
        "mean_financed": round(statistics.fmean(r["financed"] for r in rows), 2),
        "win_share": round(sum(e["net"] > 0 for e in entries) / len(entries), 4),
        "mean_credit": round(statistics.fmean(e["credit"] for e in entries), 4),
        "largest_bp": max(r["bp"] for r in rows),
        "by_time_and_side": {k: {"n": len(v), "mean": round(statistics.fmean(v), 2)}
                             for k, v in sorted(by.items())},
        "exits": how,
    }  # fmt: skip


def report(rows: list[dict]) -> dict:
    """Beside one arm's verdict, over the rows it read: a summary, the costs stressed, the worst days."""
    if not rows or "entries" not in rows[0]:
        return {"n": len(rows)}
    worst = sorted(rows, key=lambda r: r["net"])[:WORST_N]
    return {
        **summary(rows),
        "cost_stress": robustness.cost_stress([r["net"] for r in rows], [r["cost"] for r in rows]),
        "planned_mde": robustness.planned_mde([r["net"] - r["financed"] for r in rows], len(rows)),
        "worst": [{k: r[k] for k in ("date", "net", "financed")} for r in worst],
    }


def result_doc(arms: dict[str, list[dict]], extra: dict) -> dict:
    """The kit's block judged by RULE, each arm's word joined with the no-view control's, and what is
    reported beside it, cut to the parts each arm's verdict read."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=extra["coverage"][JUDGED]))
    controls = {a: judge_control(extra["control"][JUDGED][a]) for a in arms}
    bars = dict(block["verdict"])
    judged = {
        a: {**b, "verdict": combine(bars[a], controls[a]["verdict"]),
            "why": explain(b["why"], bars[a], controls[a])}
        for a, b in block["arms"].items()
    }  # fmt: skip
    block = {**block, "arms": judged, "verdict": {a: b["verdict"] for a, b in judged.items()}}
    doc = {"licence": common.LICENSE, "item": 174, **block}
    doc["bars_verdict"], doc["control_rule"], doc["control"] = bars, CONTROL_RULE, controls
    doc["window"] = {**MINUTE, "also_reads": XSP_STORE}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    parts = kit_reported.read_parts(block)
    doc["beside"] = {
        name: {
            a: {**report(kit_reported.only_read(rs, parts[a], RULE["splits"])),
                "control": judge_control(extra["control"][name][a]),
                "capital": beats_bills(rs),
                "unpriced_sessions": len(extra["coverage"][name][a]["skipped"])}
            for a, rs in by_arm.items()
        }
        for name, by_arm in extra["rows"].items() if name != JUDGED
    }  # fmt: skip
    doc["counts"] = {**extra["counts"], "no_credit_slots": extra["no_credit"]}
    return doc


def beats_bills(rows: list[dict]) -> dict:
    """The mean net over the bill, with its t: what the forward proposal reads of the XSP version."""
    return mean_t([r["net"] - ck.bill_on(r["bp"], r["rate"], r["days"]) for r in rows])


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the store opened read-only, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, 174, minutesource.source(MINUTE), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())

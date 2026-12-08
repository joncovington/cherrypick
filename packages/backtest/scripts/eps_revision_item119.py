"""Item 119: does the change in the consensus EPS estimate before a report predict the surprise and the move?

The declaration is research/edge-hypotheses-plan.md section 119; this script runs it. The inputs are the
Dolt earnings clone's rows and stay under the backtest results directory, never the repo.

A forecast study, not a trade. For each report on an options-tradable name, the signal is the percent
change in the consensus EPS for the quarter being reported, from the last weekly snapshot at least 28 days
before the report to the last snapshot before it. Reports whose consensus moved more than the baseline band
are the movers, cut into quintiles inside each calendar quarter. Four declared tests, each the top quintile
less the bottom one: `beat` (the beat rate), `move1` (the announcement move) and `drift5`, `drift21` (the
returns after the reaction session). The pass rule is `FORECAST_RULE`.

- `fetch`: read the clone once into `{results}/inputs.json` (`--window forward` reads the forward window
  into `inputs_forward.json`).
- `study`: one run over the whole history, judged by the declared rule, written to `{results}/results.json`
  in the shape the queue records (`cherrypick.core.studyresult`). `--smoke` judges only the last two years
  and marks the file a smoke.
- `forward`: the same spread over the forward reports, read once after the declared date.
"""

from __future__ import annotations

import argparse
import bisect
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import progress as core_progress
from cherrypick.core import robustness
from cherrypick.core.jsonio import canonical_sha256, write_text_atomic

#: The register item this script runs.
ITEM = 119

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run.
FORECAST_RULE = {
    "kind": "forecast",
    "first_report": "2017-12-01",
    "through": "2026-10-30",
    "forward": {
        "from": "2026-11-01",
        "through": "2027-05-31",
        "read_after": "2027-07-02",
        "min_movers": 400,
        "t_bar": 1.645,
    },
    "snapshot_gap_days": 28,
    "snapshot_slack_days": 7,
    "target_window_days": 120,
    "min_earlier_consensus": 0.10,
    "min_analysts": 3,
    "baseline_band_pct": 0.5,
    "report_earlier_consensus": 0.50,
    "quintiles": 5,
    "min_movers_per_quarter": 25,
    "year_min_quarters": 4,
    "year_min_movers": 200,
    "surprise_floor": 0.10,
    "horizons": {"drift5": 5, "drift21": 21},
    "max_reaction_gap_days": 5,
    "max_horizon_span_days": 40,
    "tests": {
        "beat": {"outcome": "beat", "sign": 1, "min_effect": 0.05},
        "move1": {"outcome": "move1", "sign": 1, "min_effect": 0.0075},
        "drift5": {"outcome": "drift5", "sign": 1, "min_effect": 0.010},
        "drift21": {"outcome": "drift21", "sign": 1, "min_effect": 0.015},
    },
    "t_bar": 2.5,
    "min_years": 5,
    "min_movers": 2000,
    "bootstrap": {"resamples": 10000, "seed": 119},
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: read the clone once,
#: prove the result's shape on a smoke, then the study.
CHAIN = (
    {"step": "fetch", "kind": "script", "args": ["fetch"], "output": "{results}/inputs.json"},
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

AFTER_CLOSE, BEFORE_OPEN = "After market close", "Before market open"
TIMINGS = (AFTER_CLOSE, BEFORE_OPEN)
PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"
OUTCOMES = ("beat", "surprise", "move1", "drift5", "drift21")
#: Calendar days before the first report the price rows start, so the four-week return has a base.
PRICE_MARGIN_DAYS = 70
#: How far before a report a snapshot can lie and still be read (the earlier mark, 28 days, and its slack).
SNAPSHOT_REACH_DAYS = FORECAST_RULE["snapshot_gap_days"] + FORECAST_RULE["snapshot_slack_days"]


# --------------------------------------------------------------------------- pure pieces


def _day(s: str) -> date:
    return date.fromisoformat(s)


def quarter_of(d: date) -> str:
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def target_period(history: list, d: date, rule: dict) -> tuple | None:
    """The quarter being reported: the latest `eps_history` period ending before the report, within
    `target_window_days` of it, that carries a reported EPS. Rows are `[period_end, reported, estimate]`."""
    best = None
    for period_end, reported, estimate in history:
        end = _day(period_end)
        if reported is None or end >= d or (d - end).days > rule["target_window_days"]:
            continue
        if best is None or period_end > best[0]:
            best = (period_end, float(reported), None if estimate is None else float(estimate))
    return best


def snapshot_pair(snaps: list, period_end: str, d: date, rule: dict) -> tuple[list | None, list | None, str]:
    """(earlier, later, reason): the snapshots of `period_end` the signal reads, each `[date, period_end,
    consensus, count]`; `reason` names why not when either is missing. Snapshots are weekly, so each must
    lie within `snapshot_slack_days` of its mark."""
    own = sorted((s for s in snaps if s[1] == period_end), key=lambda s: s[0])
    slack = rule["snapshot_slack_days"]
    before = [s for s in own if _day(s[0]) < d]
    if not before or (d - _day(before[-1][0])).days > slack:
        return None, None, "no late snapshot"
    cutoff = d - timedelta(days=rule["snapshot_gap_days"])
    earlier = [s for s in own if _day(s[0]) <= cutoff]
    if not earlier or (cutoff - _day(earlier[-1][0])).days > slack:
        return None, None, "no early snapshot"
    return earlier[-1], before[-1], ""


def revision_pct(early: float | None, late: float | None, base_floor: float) -> float | None:
    """The later consensus's change over the earlier, in percent; None when either is missing or the
    base is under the floor in absolute value."""
    if early is None or late is None or early == 0 or abs(early) < base_floor:
        return None
    return (late - early) / abs(early) * 100.0


def reaction_indices(dates: list[str], d: date, when: str, rule: dict) -> tuple[int, int] | None:
    """(base, reaction) session indexes: a report before the open reacts that day from the prior close, one
    after the close the next session from that day's close. The report date must itself be a session."""
    i = bisect.bisect_left(dates, d.isoformat())
    if i >= len(dates) or dates[i] != d.isoformat():
        return None
    base, react = (i - 1, i) if when == BEFORE_OPEN else (i, i + 1)
    if base < 0 or react >= len(dates):
        return None
    if (_day(dates[react]) - _day(dates[base])).days > rule["max_reaction_gap_days"]:
        return None
    return base, react


def price_outcomes(
    dates: list[str], closes: list[float], d: date, when: str, splits: list[str], rule: dict
) -> tuple[dict | None, str]:
    """The announcement move, the drifts and the stock's own prior four-week return, or (None, why not)."""
    idx = reaction_indices(dates, d, when, rule)
    if idx is None:
        return None, "no reaction session"
    base, react = idx
    if closes[base] <= 0 or closes[react] <= 0:
        return None, "bad close"
    out: dict = {"move1": closes[react] / closes[base] - 1.0}
    last = react
    for name, n in rule["horizons"].items():
        j = react + n
        if j >= len(dates):
            return None, "window not closed"
        if (_day(dates[j]) - _day(dates[react])).days > rule["max_horizon_span_days"]:
            return None, "gap in the closes"
        if closes[j] <= 0:
            return None, "bad close"
        out[name] = closes[j] / closes[react] - 1.0
        last = max(last, j)
    if any(dates[base] < e <= dates[last] for e in splits):
        return None, "split in the window"
    mark = d - timedelta(days=rule["snapshot_gap_days"])
    cut = bisect.bisect_right(dates, mark.isoformat()) - 1
    out["prior4w"] = None
    near = cut >= 0 and (mark - _day(dates[cut])).days <= rule["snapshot_slack_days"]
    if near and closes[cut] > 0 and not any(dates[cut] < e <= dates[base] for e in splits):
        out["prior4w"] = closes[base] / closes[cut] - 1.0
    return out, ""


def build_reports(inputs: dict, rule: dict, *, first: str, through: str) -> tuple[list[dict], Counter]:
    """Every usable report from `first` through `through`: its signal, its outcomes and its labels. Counts
    each drop by reason."""
    dropped: Counter = Counter()
    rows: list[dict] = []
    candidates, latest = [], {}
    for symbol, day_s, when in inputs["reports"]:
        if not first <= day_s <= through:
            continue
        target = target_period(inputs["history"].get(symbol, []), _day(day_s), rule)
        if target is None:
            dropped["no target period"] += 1
            continue
        candidates.append((symbol, day_s, when, target))
        key = (symbol, target[0])
        latest[key] = max(latest.get(key, ""), day_s)  # a revised date replaces the tentative one
    for symbol, day_s, when, target in candidates:
        period_end, reported, hist_est = target
        if latest[(symbol, period_end)] != day_s:
            dropped["duplicate report"] += 1
            continue
        d = _day(day_s)
        early, late, why = snapshot_pair(inputs["estimates"].get(symbol, []), period_end, d, rule)
        if early is None or late is None:
            dropped[why] += 1
            continue
        if early[2] is None or late[2] is None:
            dropped["no consensus"] += 1
            continue
        revision = revision_pct(float(early[2]), float(late[2]), rule["min_earlier_consensus"])
        if revision is None:
            dropped["small base"] += 1
            continue
        if late[3] is None or late[3] < rule["min_analysts"]:
            dropped["few analysts"] += 1
            continue
        px = inputs["prices"].get(symbol)
        if not px:
            dropped["no prices"] += 1
            continue
        out, why = price_outcomes(px["d"], px["c"], d, when, inputs["splits"].get(symbol, []), rule)
        if out is None:
            dropped[why] += 1
            continue
        sales = None
        s_early, s_late, _ = snapshot_pair(inputs["sales"].get(symbol, []), period_end, d, rule)
        if s_early is not None and s_late is not None:
            sales = revision_pct(s_early[2], s_late[2], 1.0)
        consensus = float(late[2])
        rows.append(
            {
                "symbol": symbol,
                "date": day_s,
                "quarter": quarter_of(d),
                "year": d.year,
                "half": robustness.name_half(symbol),
                "revision": revision,
                "early": abs(float(early[2])),
                "sales_revision": sales,
                "beat": 1.0 if reported > consensus else 0.0,
                "surprise": (reported - consensus) / max(abs(consensus), rule["surprise_floor"]),
                "beat_vs_history": None if hist_est is None else (1.0 if reported > hist_est else 0.0),
                **out,
            }
        )
    return rows, dropped


def quintiled(rows: list[dict], rule: dict, key: str = "revision") -> tuple[list[dict], dict]:
    """The movers (`key` beyond the baseline band) in quarters with enough of them, each with its quintile
    `q` (0 lowest) inside its calendar quarter, ties broken by symbol. Returns (movers, counts)."""
    band = rule["baseline_band_pct"]
    by_quarter: dict[str, list[dict]] = defaultdict(list)
    baseline = 0
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        if abs(v) <= band:
            baseline += 1
        else:
            by_quarter[r["quarter"]].append(r)
    out: list[dict] = []
    thin = 0
    for _, group in sorted(by_quarter.items()):
        if len(group) < rule["min_movers_per_quarter"]:
            thin += 1
            continue
        group = sorted(group, key=lambda r: (r[key], r["symbol"]))
        for rank, r in enumerate(group):
            out.append({**r, "q": rank * rule["quintiles"] // len(group)})
    return out, {"baseline": baseline, "thin_quarters": thin}


def spread(rows: list[dict], outcome: str, top: int) -> float | None:
    """The top quintile's mean outcome less the bottom quintile's."""
    hi = [r[outcome] for r in rows if r["q"] == top and r.get(outcome) is not None]
    lo = [r[outcome] for r in rows if r["q"] == 0 and r.get(outcome) is not None]
    if not hi or not lo:
        return None
    return sum(hi) / len(hi) - sum(lo) / len(lo)


def counted_years(movers: list[dict], rule: dict) -> dict[int, list[dict]]:
    """Each report year that counts: enough qualifying quarters and enough movers."""
    by_year: dict[int, list[dict]] = defaultdict(list)
    for r in movers:
        by_year[r["year"]].append(r)
    return {
        y: rs
        for y, rs in sorted(by_year.items())
        if len({r["quarter"] for r in rs}) >= rule["year_min_quarters"] and len(rs) >= rule["year_min_movers"]
    }


def quarter_boot_se(movers: list[dict], outcome: str, top: int, *, resamples: int, seed: int) -> float | None:
    """The standard error of the spread when whole calendar quarters are resampled with replacement."""
    cells: dict[str, list[float]] = defaultdict(lambda: [0.0, 0, 0.0, 0])  # top sum, n; bottom sum, n
    for r in movers:
        v = r.get(outcome)
        if v is None or r["q"] not in (0, top):
            continue
        c = cells[r["quarter"]]
        if r["q"] == top:
            c[0] += v
            c[1] += 1
        else:
            c[2] += v
            c[3] += 1
    pool = list(cells.values())
    if len(pool) < 2:
        return None
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples):
        st = nt = sb = nb = 0.0
        for c in (pool[rng.randrange(len(pool))] for _ in pool):
            st, nt, sb, nb = st + c[0], nt + c[1], sb + c[2], nb + c[3]
        if nt and nb:
            draws.append(st / nt - sb / nb)
    return statistics.stdev(draws) if len(draws) > 1 else None


def cell_boot_se(movers: list[dict], outcome: str, top: int, *, resamples: int, seed: int) -> float | None:
    """The standard error when reports are resampled within each quarter's top and bottom quintile: the
    forward read, which spans too few quarters to resample them."""
    cells: dict[tuple[str, int], list[float]] = defaultdict(list)
    for r in movers:
        if r["q"] in (0, top) and r.get(outcome) is not None:
            cells[(r["quarter"], r["q"])].append(r[outcome])
    if not any(k[1] == top for k in cells) or not any(k[1] == 0 for k in cells):
        return None
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples):
        sums = {top: [0.0, 0], 0: [0.0, 0]}
        for (_, q), vs in cells.items():
            sums[q][0] += sum(vs[rng.randrange(len(vs))] for _ in vs)
            sums[q][1] += len(vs)
        draws.append(sums[top][0] / sums[top][1] - sums[0][0] / sums[0][1])
    return statistics.stdev(draws) if len(draws) > 1 else None


def _t_stat(total: float | None, se: float | None) -> float | None:
    return None if total is None or not se else total / se


def _fmt(v: float | None, places: int) -> str:
    return "n/a" if v is None else f"{v:.{places}f}"


def judge_test(movers: list[dict], rule: dict, name: str, *, resamples: int | None = None) -> dict:
    """One declared test: the history's spread against its floor, its t from the quarter bootstrap, the
    sign in most counted years and in both name-halves."""
    spec = rule["tests"][name]
    outcome, sign = spec["outcome"], spec["sign"]
    top = rule["quintiles"] - 1
    years = counted_years(movers, rule)
    total = spread(movers, outcome, top)
    bs = rule["bootstrap"]
    se = quarter_boot_se(movers, outcome, top, resamples=resamples or bs["resamples"], seed=bs["seed"])
    limit = None if se is None else rule["t_bar"] * se  # the smallest spread the t bar can tell from noise
    out: dict = {"n": len(movers), "years_counted": len(years), "detectable": limit}
    if len(years) < rule["min_years"] or len(movers) < rule["min_movers"]:
        why = f"{len(movers)} movers in {len(years)} counted years: too few"
        if limit is not None:
            why += f", so no spread larger than {_fmt(limit, 4)} can be told from noise"
        return {**out, "verdict": NO_VERDICT, "why": why}
    t = _t_stat(total, se)
    by_year = {y: spread(rs, outcome, top) for y, rs in years.items()}
    signed = sum(1 for v in by_year.values() if v is not None and sign * v > 0)
    halves = {h: spread([r for r in movers if r["half"] == h], outcome, top) for h in (0, 1)}
    checks = {
        "effect": total is not None and sign * total >= spec["min_effect"],
        "t": t is not None and sign * t >= rule["t_bar"],
        "years": signed * 2 > len(years),
        "halves": all(v is not None and sign * v > 0 for v in halves.values()),
    }
    out.update({"spread": total, "se": se, "t": t, "by_year": by_year, "halves": halves, "checks": checks})
    out["verdict"] = PASS if all(checks.values()) else FAIL
    head = f"spread {_fmt(total, 4)}, t {_fmt(t, 2)}, signed in {signed} of {len(years)} years"
    if out["verdict"] == PASS:
        out["why"] = f"{head} and both name-halves; provisional until the forward read"
    else:
        failed = ", ".join(k for k, ok in checks.items() if not ok)
        out["why"] = f"{head}; fails {failed}; the t bar detects {_fmt(limit, 4)}"
    return out


def judge(movers: list[dict], rule: dict, *, resamples: int | None = None, reporter=None) -> dict:
    tests = {}
    for name in rule["tests"]:
        tests[name] = judge_test(movers, rule, name, resamples=resamples)
        if reporter is not None:
            reporter.advance("tests", key="reports", current=name)
    returns = {t["verdict"] for n, t in tests.items() if n != "beat"}
    if tests["beat"]["verdict"] == PASS and PASS not in returns:
        tests["beat"]["why"] += "; beat effect with no return effect: priced in"
    return {"tests": tests}


def smoke_rule(rule: dict) -> dict:
    """The rule a smoke judges by: the minimums relaxed so two years of reports reach the bootstrap, the
    year signs and the name-halves, the parts that crash on real data. The result echoes the real rule."""
    return {**rule, "min_years": 1, "min_movers": 100, "year_min_movers": 20, "year_min_quarters": 2}


def result_doc(
    rows: list[dict], dropped: Counter, rule: dict, *, resamples: int | None = None, rep=None
) -> dict:
    """The result in the shape the queue records (`core.studyresult`), and what is reported beside it."""
    movers, counts = quintiled(rows, rule)
    block = judge(movers, rule, resamples=resamples, reporter=rep)
    arms = {n: {"n": t["n"], "verdict": t["verdict"], "why": t["why"]} for n, t in block["tests"].items()}
    return {
        "item": ITEM,
        "rule": rule,
        "window": {"from": rule["first_report"], "through": rule["through"]},
        "reports": len(rows),
        "movers": len(movers),
        "dropped": dict(dropped),
        "grouping": counts,
        "arms": arms,
        "verdict": {n: a["verdict"] for n, a in arms.items()},
        "tests": block["tests"],
        "reported": reported(rows, movers, rule),
    }


def forward_doc(rows: list[dict], history: dict, rule: dict, *, resamples: int | None = None) -> dict:
    """The forward read: each test's spread over the forward reports against the forward bar. `history`
    is the history result's `arms`, named in each reason so a pass there reads as provisional until here."""
    fw = rule["forward"]
    top = rule["quintiles"] - 1
    movers, counts = quintiled(rows, rule)
    arms, tests = {}, {}
    for name, spec in rule["tests"].items():
        if (history.get(name) or {}).get("verdict") != PASS:
            continue  # the forward read only confirms a history pass
        total = spread(movers, spec["outcome"], top)
        se = cell_boot_se(
            movers, spec["outcome"], top,
            resamples=resamples or rule["bootstrap"]["resamples"], seed=rule["bootstrap"]["seed"],
        )  # fmt: skip
        t = _t_stat(total, se)
        if len(movers) < fw["min_movers"] or t is None:
            word = NO_VERDICT
        else:
            word = PASS if spec["sign"] * total > 0 and spec["sign"] * t >= fw["t_bar"] else FAIL
        why = f"forward spread {_fmt(total, 4)}, t {_fmt(t, 2)} over {len(movers)} movers; history: pass"
        arms[name] = {"n": len(movers), "verdict": word, "why": why}
        tests[name] = {"spread": total, "se": se, "t": t}
    return {
        "item": ITEM,
        "forward": True,
        "rule": rule,
        "window": {"from": fw["from"], "through": fw["through"]},
        "reports": len(rows),
        "movers": len(movers),
        "grouping": counts,
        "arms": arms,
        "verdict": {n: a["verdict"] for n, a in arms.items()},
        "tests": tests,
    }


# --------------------------------------------------------------------------- reported, never judged


def _stats(rows: list[dict]) -> dict:
    out: dict = {"n": len(rows)}
    for k in OUTCOMES:
        vs = [r[k] for r in rows if r.get(k) is not None]
        out[k] = {
            "mean": statistics.fmean(vs) if vs else None,
            "median": statistics.median(vs) if vs else None,
        }
    return out


def reported(rows: list[dict], movers: list[dict], rule: dict) -> dict:
    top = rule["quintiles"] - 1
    band = rule["baseline_band_pct"]

    def spreads(group: list[dict]) -> dict:
        return {n: spread(group, s["outcome"], top) for n, s in rule["tests"].items()}

    out: dict = {
        "quintiles": [_stats([r for r in movers if r["q"] == q]) for q in range(rule["quintiles"])],
        "baseline": _stats([r for r in rows if abs(r["revision"]) <= band]),
        "spreads": spreads(movers),
        "earlier_consensus_floor": spreads(
            [r for r in movers if r["early"] >= rule["report_earlier_consensus"]]
        ),
        "beat_vs_history_estimate": spread(
            [r for r in movers if r["beat_vs_history"] is not None], "beat_vs_history", top
        ),
    }
    sales, _ = quintiled([r for r in rows if r["sales_revision"] is not None], rule, key="sales_revision")
    out["sales_revision"] = spreads(sales)
    prior = sorted(r["prior4w"] for r in movers if r["prior4w"] is not None)
    if len(prior) >= 9:
        cuts = [prior[len(prior) // 3], prior[2 * len(prior) // 3]]
        terciles: list[list[dict]] = [[], [], []]
        for r in movers:
            if r["prior4w"] is not None:
                terciles[sum(1 for c in cuts if r["prior4w"] >= c)].append(r)
        out["within_prior_return_terciles"] = [spreads(g) for g in terciles]
    return out


# --------------------------------------------------------------------------- the clone (read-only)


def fingerprint(inputs: dict) -> dict:
    """What the run read, as counts and a hash of the rows: never an estimate or a price on its own."""
    keys = ("reports", "estimates", "sales", "history", "prices", "splits")
    return {
        "counts": {k: len(inputs[k]) for k in keys},
        "sha256": canonical_sha256({k: inputs[k] for k in keys}),
    }


def _spellings(symbol: str) -> set[str]:
    return {symbol, symbol.replace("/", "."), symbol.replace(".", "/")}


def read_clone(earn, stocks, names: list[str], first: str, through: str) -> dict:
    """The rows the study reads, from open connections to the clone's `earnings` and `stocks` databases."""
    spelled = {sp: n for n in names for sp in _spellings(n)}
    keys = tuple(spelled)
    marks = ",".join(["%s"] * len(keys))
    ec, sc = earn.cursor(), stocks.cursor()
    ec.execute(
        f"SELECT act_symbol, date, `when` FROM earnings_calendar WHERE date BETWEEN %s AND %s "
        f"AND act_symbol IN ({marks})",
        (first, through, *keys),
    )
    seen: dict[tuple[str, str], str] = {}
    for s, d, w in ec.fetchall():
        if w in TIMINGS:
            seen.setdefault((spelled[s], d.isoformat()), w)
    reports = [[s, d, w] for (s, d), w in sorted(seen.items(), key=lambda kv: (kv[0][1], kv[0][0]))]
    snaps: dict[str, dict[str, list]] = {
        "eps_estimate": defaultdict(list),
        "sales_estimate": defaultdict(list),
    }
    due: dict[str, list[str]] = defaultdict(list)
    for sym, day_s, _ in reports:
        due[sym].append(day_s)
    lo_snap = (_day(first) - timedelta(days=SNAPSHOT_REACH_DAYS)).isoformat()
    for table, into in snaps.items():
        ec.execute(
            f"SELECT act_symbol, date, period_end_date, consensus, `count` FROM {table} "
            f"WHERE date >= %s AND date < %s AND act_symbol IN ({marks})",
            (lo_snap, through, *keys),
        )
        for s, d, pe, cons, n in ec.fetchall():
            name = spelled[s]
            i = bisect.bisect_right(due[name], d.isoformat())  # the first report after the snapshot
            if pe is None or i >= len(due[name]) or (_day(due[name][i]) - d).days > SNAPSHOT_REACH_DAYS:
                continue  # a snapshot no report reads
            into[name].append([d.isoformat(), pe.isoformat(), None if cons is None else float(cons), n])
    ec.execute(
        f"SELECT act_symbol, period_end_date, reported, estimate FROM eps_history "
        f"WHERE period_end_date >= %s AND act_symbol IN ({marks})",
        ((_day(first) - timedelta(days=200)).isoformat(), *keys),
    )
    history: dict[str, list] = defaultdict(list)
    for s, pe, rep, est in ec.fetchall():
        history[spelled[s]].append(
            [pe.isoformat(), None if rep is None else float(rep), None if est is None else float(est)]
        )
    lo = (_day(first) - timedelta(days=PRICE_MARGIN_DAYS)).isoformat()
    sc.execute(
        f"SELECT act_symbol, date, close FROM ohlcv WHERE date >= %s AND close IS NOT NULL "
        f"AND act_symbol IN ({marks}) ORDER BY act_symbol, date",
        (lo, *keys),
    )
    closes: dict[str, dict[str, float]] = {}
    for (
        s,
        d,
        c,
    ) in sc.fetchall():  # two spellings of one name may both hold a date: one close each, in date order
        closes.setdefault(spelled[s], {})[d.isoformat()] = float(c)
    prices = {n: {"d": sorted(p), "c": [p[d] for d in sorted(p)]} for n, p in closes.items()}
    sc.execute(
        f"SELECT act_symbol, ex_date FROM split WHERE ex_date >= %s AND act_symbol IN ({marks})",
        (lo, *keys),
    )
    splits: dict[str, list] = defaultdict(list)
    for s, e in sc.fetchall():
        splits[spelled[s]].append(e.isoformat())
    return {
        "reports": reports,
        "estimates": dict(snaps["eps_estimate"]),
        "sales": dict(snaps["sales_estimate"]),
        "history": dict(history),
        "prices": prices,
        "splits": {n: sorted(set(v)) for n, v in splits.items()},
    }


def universe_names() -> tuple[list[str], str]:
    """The names the liquidity verdict calls tradable, and the file's `updated_on` (hindsight, declared)."""
    from cherrypick.earnings import universe

    verdict = universe.load()
    if verdict.get("error"):
        raise SystemExit(f"liquidity verdict unavailable: {verdict['error']}")
    names = sorted(s for s, v in verdict["names"].items() if (v or {}).get("verdict") == universe.TRADABLE)
    return names, str(verdict.get("updated_on"))


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / f"item{ITEM}"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- the steps


def cmd_fetch(args) -> int:
    import mysql.connector

    rule = FORECAST_RULE
    window = (
        rule["forward"]
        if args.window == "forward"
        else {"from": rule["first_report"], "through": rule["through"]}
    )
    if args.window == "forward" and date.today() < _day(rule["forward"]["read_after"]):
        print(
            json.dumps(
                {"ok": False, "error": f"the forward window is fetched from {rule['forward']['read_after']}"}
            )
        )
        return 1
    names, updated_on = universe_names()
    conns = [
        mysql.connector.connect(
            host=args.host, port=args.port, user="root", database=db, connection_timeout=10
        )
        for db in ("earnings", "stocks")
    ]
    try:
        inputs = read_clone(conns[0], conns[1], names, window["from"], window["through"])
    finally:
        for c in conns:
            c.close()
    inputs["universe"] = {"updated_on": updated_on, "names": len(names)}
    inputs["window"] = {"from": window["from"], "through": window["through"]}
    inputs["fetched_on"] = date.today().isoformat()
    inputs["fingerprint"] = fingerprint(inputs)
    default = "inputs_forward.json" if args.window == "forward" else "inputs.json"
    path = Path(args.out) if args.out else out_dir() / default
    write_text_atomic(path, json.dumps(inputs, separators=(",", ":")))
    print(json.dumps({"written": str(path), "reports": len(inputs["reports"]), "names": len(names)}))
    return 0


def _emit(path: Path, doc: dict, summary: dict) -> None:
    write_text_atomic(path, json.dumps(doc, indent=1, default=str))
    print(json.dumps({"written": str(path), **summary}))


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cmd_study(args) -> int:
    rule = FORECAST_RULE
    inputs = _read_json(Path(args.inputs) if args.inputs else out_dir() / "inputs.json")
    bad = window_problem(inputs, rule["first_report"], rule["through"])
    if bad:
        print(json.dumps({"ok": False, "error": bad}))
        return 1
    first = (_day(rule["through"]) - timedelta(days=730)).isoformat() if args.smoke else rule["first_report"]
    rows, dropped = build_reports(inputs, rule, first=first, through=rule["through"])
    with core_progress.Reporter(f"eps_revision_item{ITEM}-study") as rep:
        rep.split("tests", ["reports"] * len(rule["tests"]), unit="tests")
        doc = result_doc(
            rows,
            dropped,
            smoke_rule(rule) if args.smoke else rule,
            resamples=200 if args.smoke else None,
            rep=rep,
        )
    doc["rule"] = rule
    doc["inputs"] = inputs.get("fingerprint")
    doc["universe"] = inputs.get("universe")
    if args.smoke:
        doc["smoke"] = True
        doc["verdict"] = "smoke"
    path = Path(args.out) if args.out else out_dir() / ("smoke.json" if args.smoke else "results.json")
    _emit(path, doc, {"verdict": doc["verdict"]})
    return 0


def window_problem(inputs: dict, first: str, through: str) -> str | None:
    """Why `inputs` do not hold the window a step reads: they must cover it."""
    w = inputs.get("window") or {}
    if w.get("from") is None or w.get("through") is None or w["from"] > first or w["through"] < through:
        return f"the inputs cover {w.get('from')} to {w.get('through')}, not {first} to {through}"
    return None


def forward_refusal(
    rule: dict, today: date, history_doc: dict | None, inputs: dict | None, *, spent: bool
) -> str | None:
    """Why the forward read may not run now: it is read once, after its declared date, on inputs fetched
    after it, and only to confirm a history result the real rule judged."""
    fw = rule["forward"]
    if spent:
        return "the forward read is spent: forward.json exists"
    if today < _day(fw["read_after"]):
        return f"the forward read waits for {fw['read_after']}"
    if inputs is None:
        return "there are no forward inputs: run fetch --window forward"
    fetched = inputs.get("fetched_on")
    if fetched is None or _day(fetched) < _day(fw["read_after"]):
        when = fetched or "an unknown date"
        return f"the forward inputs were fetched on {when}, before {fw['read_after']}: fetch again"
    bad = window_problem(inputs, fw["from"], fw["through"])
    if bad:
        return bad
    if history_doc is None:
        return "there is no history result to confirm"
    if history_doc.get("smoke") or history_doc.get("verdict") == "smoke":
        return "the history result is a smoke, not the study's"
    arms = history_doc.get("arms") or {}
    if not any((arms.get(n) or {}).get("verdict") == PASS for n in rule["tests"]):
        return "no test passed history, so there is nothing to confirm"
    return None


def cmd_forward(args) -> int:
    rule = FORECAST_RULE
    fw = rule["forward"]
    spent = out_dir() / "forward.json"
    path = Path(args.out) if args.out else spent
    results = Path(args.history) if args.history else out_dir() / "results.json"
    where = Path(args.inputs) if args.inputs else out_dir() / "inputs_forward.json"
    history_doc = _read_json(results) if results.exists() else None
    inputs = _read_json(where) if where.exists() else None
    why_not = forward_refusal(rule, date.today(), history_doc, inputs, spent=spent.exists() or path.exists())
    if why_not:
        print(json.dumps({"ok": False, "error": why_not}))
        return 1
    rows, dropped = build_reports(inputs, rule, first=fw["from"], through=fw["through"])
    doc = forward_doc(rows, history_doc["arms"], rule)
    doc["dropped"] = dict(dropped)
    doc["inputs"] = inputs.get("fingerprint")
    _emit(path, doc, {"verdict": doc["verdict"]})
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("fetch")
    p.add_argument("--window", choices=("history", "forward"), default="history")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=3306)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_fetch)
    p = sub.add_parser("study")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--inputs", default=None)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_study)
    p = sub.add_parser("forward")
    p.add_argument("--inputs", default=None)
    p.add_argument("--history", default=None)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_forward)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

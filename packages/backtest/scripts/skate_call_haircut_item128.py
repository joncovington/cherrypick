"""Item 128: the 14-day skate call at the screener's fixed haircut, against 0.65 and the screener's cycle.

The declaration is research/edge-hypotheses-plan.md section 128; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

The programs are item 126's, loaded from its script so both studies trade one definition: at each
expiry session's close the 14-day program sells the expiry two weeks out and the screener's cycle
sells the expiry `technicals.skate.stage_one_expiry` picks, back to back, held to expiry, each open
position marked every Friday (`weekly_path`). This study prices the 14-day program's leg at two
haircuts, the screener's fixed 0.75 and the 0.65 its `by_expiry` schedule takes at 14 days, and judges
the 0.75 leg against each, on two windows of weeks the skate studies have not read: 2020, and the
weeks from 2026-12-11 on, read again each week until the rule has its rows (`REREAD_DAYS`).

- `plan`: the names and report dates (frozen by the first run, so a later read replays 2020 as the
  first did), each window's positions on split-adjusted daily bars, and the chain requests (one entry
  session each).
- `study`: price each position on each side, take each judged week's marked pieces, and judge the
  call side's two differences by the declared RULE: the kit's three bars over one part, Holm across
  the two, a coverage floor. The put side's are reported beside. Written to `{results}/results.json`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs

_HERE = Path(__file__).resolve().parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


#: Item 126's programs, positions, pricing and weekly marks, loaded by name so a change there marks
#: this study's result stale too (`orchestrator.studyversion`).
P = _load("skate_expiry_retest_item126")

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, filled by the declaration before any run. One part, judged once it holds
#: 100 weeks (the tail bar's bootstrap reads no fewer); Holm across the call side's two differences;
#: more than 10% of an arm's eligible entries unpriced is no verdict for it.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 128},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: The declared windows and haircuts. Each window's judged weeks end `horizon_days` (the longest
#: expiry the screener lists) before its last close, so every position open in a judged week has
#: settled and both programs are seen whole in every row.
SPEC = {
    "windows": (
        {"name": "2020", "first_entry": "2020-01-01", "bars_through": "2021-03-05"},
        {"name": "forward", "first_entry": "2026-12-11", "bars_through": None},
    ),
    "horizon_days": 63,
    "judged_haircut": 0.75,
    "base_haircut": 0.65,
    "cost_stress": 1.5,
    "cost_reported": 2.0,
    "frozen_before": "2026-12-01",
}

SIDES = ("put", "call")
DIFFS = ("0.75-0.65", "0.75-screener")
JUDGED = tuple(f"call:{d}" for d in DIFFS)

#: Read again a week after each read while the result says only no verdict (`studyautoqueue`).
REREAD_DAYS = 7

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

    d = paths.results_dir() / "research" / "item128"
    d.mkdir(parents=True, exist_ok=True)
    return d


def chain_store():
    return P.chain_store()


# ------------------------------------------------------------------------------------------------
# The windows.


def judged_through(bars_last: str) -> str:
    """A window's last judged day: `horizon_days` before its last close."""
    return (date.fromisoformat(bars_last) - timedelta(days=SPEC["horizon_days"])).isoformat()


def window_weeks(first_entry: str, bars_last: str) -> list[str]:
    """The window's judged weeks (each named by its Friday), from its first entry's week through its
    last judged day's; none while the window has not run that long."""
    last = judged_through(bars_last)
    return P.weeks_between(first_entry, last) if last >= first_entry else []


def _from(first_entry: str, fn, *args):
    """`fn(*args)` with item 126's first entry set to `first_entry`: its `plan_name` and
    `quality_years` read the year they start from there."""
    saved = P.SPEC["first_entry"]
    P.SPEC["first_entry"] = first_entry
    try:
        return fn(*args)
    finally:
        P.SPEC["first_entry"] = saved


def quality_years(doc: dict, sym: str) -> tuple[set[str], set[str]]:
    """Item 126's `quality_years` from the first window's year on: the years the name's chains meet
    the store's floor, and the years the store holds no quotes for."""
    return _from(min(w["first_entry"] for w in SPEC["windows"]), P.quality_years, doc, sym)


def plan_window(sym: str, bars: list, reports: list[str], listed, window: dict) -> tuple[list[dict], dict]:
    """One name's positions in one window: item 126's `plan_name` from the window's first entry, on
    bars cut at its `bars_through` (all of them when None), keeping the positions entered on or
    before its last judged day. Each carries its window's name."""
    cut = [b for b in bars if window["bars_through"] is None or b.date <= window["bars_through"]]
    if not cut:
        return [], {}
    got, why = _from(window["first_entry"], P.plan_name, sym, cut, reports, listed)
    last = judged_through(cut[-1].date)
    return [{**e, "window": window["name"]} for e in got if e["entry"] <= last], why


# ------------------------------------------------------------------------------------------------
# Pricing.


def _leg(e: dict, chain, side: str, haircut: float) -> dict:
    return P.leg_trade(e["symbol"], chain, side, P.level(e, side, haircut), e["settle"], e["close"])


def price_positions(entries: list[dict], chain_for, rate) -> tuple[dict, dict]:
    """Each side's priced positions per program and each difference's coverage. A 14-day position
    carries its leg at the judged haircut (`trade`) and at the base one (`base`), and is skipped when
    either cannot be priced; a screener position carries its leg at its own `by_expiry` haircut. A
    position whose chain is not listed is not eligible, counted by program and year (`unlisted`); a
    name-year where more than half of either program's positions are unlisted is dropped from both
    (`dropped_name_years`), as in item 126. A chain never answered is eligible and skipped."""
    seen: Counter = Counter()  # (symbol, year, program, listed | unlisted)
    unlisted: Counter = Counter()
    kept: list[tuple[tuple, dict, dict]] = []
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
            if e["program"] == "14d":
                t, b = _leg(e, chain, s, SPEC["judged_haircut"]), _leg(e, chain, s, SPEC["base_haircut"])
                why = t.get("skip") or b.get("skip")
                legs[s] = {"skip": why} if why else {"trade": t, "base": b}
            else:
                t = _leg(e, chain, s, e["haircut"])
                legs[s] = t if "skip" in t else {"trade": t}
        kept.append((ny, e, legs))
    dropped = sorted(
        f"{sym} {y}"
        for sym, y in {(k[0], k[1]) for k in seen}
        if any(seen[(sym, y, p, "unlisted")] > seen[(sym, y, p, "listed")] for p in P.PROGRAMS)
    )
    gone = {tuple(d.split(" ")) for d in dropped}
    got = {s: {p: [] for p in P.PROGRAMS} for s in SIDES}
    cover: dict = {
        s: {**{d: {"eligible": [], "skipped": []} for d in DIFFS}, "why": Counter()} for s in SIDES
    }
    for ny, e, legs in kept:
        if ny in gone:
            continue
        arms = DIFFS if e["program"] == "14d" else ("0.75-screener",)
        for s in SIDES:
            leg = legs[s]
            for d in arms:
                cover[s][d]["eligible"].append(e["entry"])
            if "skip" in leg:
                for d in arms:
                    cover[s][d]["skipped"].append(e["entry"])
                cover[s]["why"][f"{e['program']}: {leg['skip']}"] += 1
                continue
            keys = ("program", "symbol", "entry", "expiry", "days", "settle", "close", "window", "marks")
            p = {k: e[k] for k in keys}
            got[s][e["program"]].append({**p, "rate": rate(e["entry"]), **leg})
    for s in SIDES:
        cover[s]["unlisted"] = dict(sorted(unlisted.items()))
        cover[s]["dropped_name_years"] = dropped
    return got, cover


def at_base(ps: list[dict]) -> list[dict]:
    """The 14-day positions with their base-haircut leg as the one `weekly_rows` reads."""
    return [{**p, "trade": p["base"]} for p in ps]


def diff_rows(got: dict, side: str, d: str, weeks: list[str], **kw) -> list[dict]:
    """One difference's weekly rows on one side: the 14-day program at the judged haircut less the
    same positions at the base haircut (`0.75-0.65`), or less the screener's cycle (`0.75-screener`)."""
    a = got[side]["14d"]
    b = at_base(a) if d == "0.75-0.65" else got[side]["screener"]
    return P.weekly_rows(a, b, weeks, **kw)


# ------------------------------------------------------------------------------------------------
# The verdict and what is reported beside it.


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm: the weeks and positions it read."""
    return {"n": len(rows), "entries": sum(r.get("entries", 0) for r in rows)}


def _reported_rule() -> dict:
    """The same bars for what is reported beside the verdict, without Holm or the coverage floor."""
    return {k: v for k, v in RULE.items() if k not in ("holm", "coverage")}


def beside(got: dict, weeks: list[str], by_window: dict[str, list[str]], rep=None) -> dict:
    """Per side, reported and never judged: each program's own weekly rows (the 14-day at each
    haircut, the screener's cycle), the put side's two differences, each difference at 1.5 and 2
    times the costs, at the quarter-spread fill, on each window alone and on the positions whose legs
    pass `core.legbars`' spread bar, the share on the same strike, the per-name sign count, and the
    smallest weekly difference the read weeks could detect (`core.robustness.planned_mde`)."""
    out: dict = {}
    for s in SIDES:
        if rep is not None:
            rep.at("bars", s)
        a, b = got[s]["14d"], got[s]["screener"]
        if not a:
            out[s] = {"read": "nothing: the side held no priced 14-day positions"}
            if rep is not None:
                rep.advance("bars", key=s)
            continue
        arms = {
            "14d@0.75": P.weekly_rows(a, [], weeks),
            "14d@0.65": P.weekly_rows(at_base(a), [], weeks),
            "screener": P.weekly_rows(b, [], weeks),
        }
        for d in DIFFS:
            arms[d] = diff_rows(got, s, d, weeks)
            for m in (SPEC["cost_stress"], SPEC["cost_reported"]):
                arms[f"{d}@costs x{m}"] = diff_rows(got, s, d, weeks, mult=m)
            arms[f"{d}@quarter fill"] = diff_rows(got, s, d, weeks, fill="quarter")
            for w, ws in by_window.items():
                if ws:
                    arms[f"{d}@{w} only"] = diff_rows(got, s, d, ws)
        tight_a = [p for p in a if p["trade"]["tight"] and p["base"]["tight"]]
        tight_b = [p for p in b if p["trade"]["tight"]]
        if tight_a:
            arms["0.75-0.65@spread bar"] = P.weekly_rows(tight_a, at_base(tight_a), weeks)
            arms["0.75-screener@spread bar"] = P.weekly_rows(tight_a, tight_b, weeks)
        diffs = {d: [r["net"] for r in arms[d]] for d in DIFFS}
        arms = {k: v for k, v in arms.items() if v}
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), arms))
        per_name: dict[str, dict[str, float]] = {d: defaultdict(float) for d in DIFFS}
        for p in a:
            per_name["0.75-0.65"][p["symbol"]] += P.excess(p) - P.excess({**p, "trade": p["base"]})
            per_name["0.75-screener"][p["symbol"]] += P.excess(p)
        for p in b:
            per_name["0.75-screener"][p["symbol"]] -= P.excess(p)
        out[s] = {
            "bars": {
                k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
                for k, v in own["arms"].items()
            },
            "spread_bar_share": {
                "14d": round(len(tight_a) / len(a), 4),
                "screener": round(len(tight_b) / len(b), 4) if b else None,
            },
            "same_strike_share": round(
                sum(1 for p in a if p["trade"]["strike"] == p["base"]["strike"]) / len(a), 4
            ),
            "names_ahead": {d: sum(1 for v in per_name[d].values() if v > 0) for d in DIFFS},
            "names_behind": {d: sum(1 for v in per_name[d].values() if v < 0) for d in DIFFS},
            "mde_weekly_difference": {
                d: core_robustness.planned_mde(v, len(v)) if len(v) > 1 else None for d, v in diffs.items()
            },
        }
        if rep is not None:
            rep.advance("bars", key=s)
    return out


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it.
    `coverage` is each arm's eligible and skipped entry dates; without it every row counts as one
    eligible entry with none skipped."""
    if coverage is None:
        coverage = {a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()}
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 128, **block}
    # Everything reported beside the verdict covers only the parts each arm's verdict read.
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    # Year by year over the same parts, with the market each year: reported, never judged (#1770).
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def rows_file(arms: dict[str, list[dict]], doc: dict) -> list[dict]:
    """The rows file beside the result (`study.rows`): each arm's weekly rows under the one fill
    `model`, so the study can be compared with others."""
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study="item128", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


# ------------------------------------------------------------------------------------------------
# The plan.


def frozen(prior: dict | None, uni_now: dict, reports_now: dict) -> tuple[dict, dict]:
    """The universe and report dates a read uses. The first plan's names stand for every later read;
    its report dates stand before `frozen_before`, and a later read adds only dates from then on, so
    2020 replays as the first read laid it out."""
    if not prior:
        return uni_now, reports_now
    cut = SPEC["frozen_before"]
    dates = {}
    for s in prior["universe"]["names"]:
        old = [d for d in prior["reports"]["dates"].get(s, []) if d < cut]
        new = [d for d in reports_now["dates"].get(s, []) if d >= cut]
        dates[s] = sorted({*old, *new})
    return prior["universe"], {**prior["reports"], "dates": dates}


def plan(rep=None, prior: dict | None = None) -> dict:
    from cherrypick.technicals import paths as tpaths
    from cherrypick.technicals import skate, store

    from cherrypick.backtest import paths as bpaths

    quality = json.loads((bpaths.results_dir() / "quality" / "eod_chains.json").read_text(encoding="utf-8"))
    uni_now = prior["universe"] if prior else P.pick_names()
    uni, reports = frozen(prior, uni_now, P.fetch_reports(uni_now["names"], rep))
    names = uni["names"]
    hist = store.connect(tpaths.history_db())
    entries: list[dict] = []
    dropped: dict[str, dict] = {}
    last_close = ""
    if rep is not None:
        rep.split("names", names, unit="names")
    try:
        for sym in names:
            bars = skate.price_bars(hist, sym)
            if len(bars) < 300:
                dropped[sym] = {"short history": 1}
            else:
                last_close = max(last_close, bars[-1].date)
                good, unread = quality_years(quality, sym)

                def listed(d: str, good: set[str] = good, unread: set[str] = unread) -> bool:
                    return d[:4] in good or d[:4] in unread

                why_all = {}
                for w in SPEC["windows"]:
                    got, why = plan_window(sym, bars, reports["dates"].get(sym, []), listed, w)
                    for e in got:
                        # A year the store had not read is held to the floor by the study, on what it fetched.
                        e["unread"] = e["entry"][:4] in unread
                    entries += got
                    why_all[w["name"]] = why
                dropped[sym] = why_all
            if rep is not None:
                rep.advance("names", key=sym)
    finally:
        hist.close()
    entries.sort(key=lambda e: (e["entry"], e["symbol"], e["program"]))
    weeks = {
        w["name"]: window_weeks(w["first_entry"], w["bars_through"] or last_close or w["first_entry"])
        for w in SPEC["windows"]
    }
    return {"spec": SPEC, "universe": uni, "reports": reports, "dropped": dropped, "entries": entries,
            "weeks": weeks, "last_close": last_close}  # fmt: skip


def cmd_plan(args) -> int:
    out = Path(args.out).parent if args.out else out_dir()
    prior_path = out / "plan.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.exists() else None
    with study_run.reporter("128-plan", False) as rep:
        doc = plan(rep, prior)
    write_text_atomic(out / "plan.json", json.dumps(doc))
    path = Path(args.out) if args.out else out / "path_requests.json"
    write_text_atomic(path, json.dumps({"requests": P.path_requests(doc["entries"])}, indent=1))
    print(json.dumps({"written": str(path), "positions": len(doc["entries"]),
                      "weeks": {k: len(v) for k, v in doc["weeks"].items()}}))  # fmt: skip
    return 0


# ------------------------------------------------------------------------------------------------
# The study.


def trades(inputs: Inputs, conn, rep: core_progress.Reporter, rate) -> dict:
    """Every position the requests file names, priced on each side, with each window's judged weeks.
    Reports overall and per symbol as it goes."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, x, d) for s, x, d, _ in inputs.keys}
    entries = [e for e in doc["entries"] if (e["symbol"], e["expiry"], e["entry"]) in declared]
    floor = P.fetched_floor(conn, entries, rep)
    entries = [e for e in entries if f"{e['symbol']} {e['entry'][:4]}" not in floor]
    rep.split("positions", [e["symbol"] for e in entries], unit="positions")
    read = P.chain_reader(inputs, conn)

    def chain_for(e: dict):
        try:
            return read(e)
        finally:
            rep.advance("positions", key=e["symbol"], current=e["entry"])

    got, cover = price_positions(entries, chain_for, rate)
    by = {w: list(ws) for w, ws in doc["weeks"].items()}
    weeks = sorted({w for ws in by.values() for w in ws})
    return {"got": got, "coverage": cover, "floor": floor, "weeks": weeks, "by_window": by}


def study_doc(inputs: Inputs, conn, rep: core_progress.Reporter, rate) -> tuple[dict, dict]:
    """The whole study on what `inputs` declares: the judged arms and the result document."""
    t = trades(inputs, conn, rep, rate)
    got, weeks = t["got"], t["weeks"]
    arms = {f"call:{d}": diff_rows(got, "call", d, weeks) for d in DIFFS}
    coverage = {f"call:{d}": t["coverage"]["call"][d] for d in DIFFS}
    # The kit's bars on the verdict and on each side's tables beside it: seconds each, counted.
    rep.split("bars", ["verdict", *SIDES], unit="tables")
    rep.at("bars", "verdict")
    doc = result_doc(arms, coverage)
    rep.advance("bars", key="verdict")
    doc["beside"] = beside(got, weeks, t["by_window"], rep)
    doc["weeks_by_window"] = {w: len(ws) for w, ws in t["by_window"].items()}
    doc["skips"] = {s: dict(t["coverage"][s]["why"]) for s in SIDES}
    doc["skip_share"] = {
        s: {
            d: round(len(c["skipped"]) / len(c["eligible"]), 4) if c["eligible"] else None
            for d in DIFFS
            for c in [t["coverage"][s][d]]
        }
        for s in SIDES
    }
    # Listing is the same on both sides.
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
        with study_run.reporter(128, args.smoke) as rep:
            arms, doc = study_doc(inputs, conn, rep, P.rate_reader())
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

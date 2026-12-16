"""Item 154: four stops on MEIC's live rule against its own 2.0x, from 2020 on the three bars.

The declaration is research/items/item154.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_stop_variants_item154.py study --smoke
    python packages/backtest/scripts/meic_stop_variants_item154.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over the
full set's 60 s SPX store, every complete session from 2020-01-03. Nothing is planned or fetched.

**The arms, as declared.** `live` is item 149's: the registry's `pm-200` entering 14:00-14:30, one
condor a session, its 2.0x per-side stop resting at the broker's model. `s18` and `s22` are `live`
with the stop at 1.8x and 2.2x the whole credit, replayed by the runner. Two more cannot be told to
MEIC's engine, so they are composed from `live`'s own entries (`compose`): each entry is walked
minute by minute through the store's quotes by MEIC's own `paper.evaluate_open_trade`, with its own
fees, as the runner walks it, and only the declared change is made:

- `surv`: once one side stops, the surviving side's stop moves to `SURV_RATIO` times the whole credit
  (the trade's own `stop_trigger_current`, the key MEIC's evaluator reads).
- `short`: when a side's stop fires, only its short is bought back, at that minute's ask, and its
  long is held to settlement at intrinsic (sold at its bid on a force-close).

The composer is trusted only where it reproduces `live`: it walks every `live` entry under live's own
rule too, and a session whose composed net differs from the runner's by more than a cent leaves
both composed arms with no verdict (`REPRODUCE_TOLERANCE`).

**The verdict.** Each judged arm passes the kit's bars (`RULE`: capital with Holm across the four,
tail, no delta bar) AND beats `live` session by session (`PAIRED_RULE`: the mean of arm less live
above zero at t >= 2.0 over the window, and above zero in each half). `live` is reported beside and
never judged here: item 149 judged it.

- `study`: the whole window, written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the window's first weeks (`SPEC["smoke_through"]`), to `{results}/smoke.json`.
"""

from __future__ import annotations

import copy
import json
import math
import os
import sqlite3
import statistics
import sys
from datetime import datetime
from pathlib import Path

from cherrypick.core import home
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 154

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. No delta bar: a condor is entered
#: near delta-neutral, so financing its delta is the bill the capital bar already charges.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 154, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital"]},
    "coverage": {"max_skipped_share": 0.05},
}

#: The second literal a pass needs: the arm against `live` on the sessions both entered.
PAIRED_RULE = {"t_bar": 2.0, "halves": "2023-07-01", "min_n": 100}

#: The run, as the declaration states it in words.
SPEC = {
    "base_arm": "pm-200",
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "window": ("14:00", "14:30"),
    "spacing_minutes": 10,
    #: Live's stop rests at the broker (`live.resting_stop`, limit a tenth above the trigger).
    "resting": {"stop_resting": True, "stop_resting_limit_frac": 0.1},
    "rate_stale_days": 10,
}

LIVE = "live"
#: The replayed stop variants and their ratios.
STOPS = {"s18": 1.8, "s22": 2.2}
#: The surviving side's stop once the other side has stopped: the source's widest cut (25%).
SURV_RATIO = 1.5
#: The composed arms: `live`'s entries, walked again under one changed rule each.
COMPOSED = ("surv", "short")
#: The arms the verdict reads, in the order results list them.
JUDGED = (*STOPS, *COMPOSED)
#: Every arm the runner replays.
REPLAYED = (LIVE, *STOPS)
#: The most a composed `live` session may differ from the runner's, in dollars.
REPRODUCE_TOLERANCE = 0.01

PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`: the smoke first, so a
#: crash or an arm that judges no trades shows in minutes, not after the whole run.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the arms
def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry with this study's arms added, each built on `pm-200`. Refuses
    when `pm-200` is no longer the rule the arms are declared on."""
    profiles = dict(registry.get("profiles") or {})
    base = profiles.get(SPEC["base_arm"])
    if not isinstance(base, dict):
        raise SystemExit(f"the MEIC registry has no {SPEC['base_arm']!r} arm to build on")
    live = {k: v for k, v in base.items() if not k.startswith("_")}
    if float(live.get("stop_trigger_ratio", 0)) != 2.0 or not live.get("per_side_stop_management"):
        raise SystemExit(f"{SPEC['base_arm']!r} no longer stops at 2.0x a side: the arms are declared on it")
    live.update(
        enabled=True,
        paper_entry_window_start=SPEC["window"][0],
        entry_window_end=SPEC["window"][1],
        stagger_entries=True,
        min_minutes_between_entries=SPEC["spacing_minutes"],
        daily_ic_trade_target=1,
        **SPEC["resting"],
    )
    profiles[LIVE] = live
    for name, ratio in STOPS.items():
        profiles[name] = {**live, "stop_trigger_ratio": ratio}
    return {**registry, "profiles": profiles}


def freeze_registry() -> Path:
    """The study's registry, written once beside its results: every later step replays the same arms."""
    path = common.out_dir(ITEM) / "meic.risk.json"
    if not path.is_file():
        registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
        write_text_atomic(path, json.dumps(study_registry(registry), indent=1))
    return path


def run_settings() -> dict:
    """The backtest settings for the run: the full set's store, its history from 2020."""
    from cherrypick.backtest import settings as bsettings

    s = copy.deepcopy(bsettings.load(None))
    s["store"]["tag"] = SPEC["store_tag"]
    s["windows"]["design"][0] = SPEC["first_session"]
    return s


# --------------------------------------------------------------------------- the replay
def replay(smoke: bool, rep: core_progress.Reporter) -> dict:
    """One runner run over the window (its first weeks on a smoke): each replayed arm's session rows,
    every entry's ledger row, the sessions the store held and the ones the replay refused, and what
    the composer reads: each session's quotes from the same store and the close it settled at."""
    sys.path.insert(0, str(Path(__file__).parent))
    from meic_xsp_item72 import ledger_rows, session_rows

    from cherrypick.backtest import paths, runner, store

    os.environ["MEIC_RISK_CONFIG"] = str(freeze_registry())
    rep.split("replay", ["SPX"], unit="runs")
    settings = run_settings()
    report = runner.run(
        settings,
        list(REPLAYED),
        runner.ALL,
        module="meic",
        cadence=60,
        start=SPEC["first_session"],
        end=SPEC["smoke_through"] if smoke else None,
        log=lambda line: rep.note(str(line)[:200]),
    )
    rep.advance("replay", key="SPX", current="replayed")
    run_id = report["run_id"]
    sessions = session_rows(run_id)
    refused = dict(report.get("refused") or {})
    stored = sorted(set(refused) | {d for rows in sessions.values() for d in rows})
    history_db = store.db_path(settings, "SPX", 60)
    conn = sqlite3.connect(f"file:{history_db.as_posix()}?mode=ro", uri=True)
    try:
        closes = dict(conn.execute("SELECT trade_date, close FROM daily_closes WHERE symbol = 'SPX'"))
    finally:
        conn.close()
    return {
        "run_id": run_id,
        "store": report.get("store"),
        "data_fingerprint": report.get("data_fingerprint"),
        "sessions": sessions,
        "ledger": ledger_rows(paths.results_dir() / "runs" / run_id),
        "stored": stored,
        "refused": refused,
        "vix_fallback_sessions": report.get("vix_fallback_sessions"),
        "closes": closes,
        "history_db": str(history_db),
    }


class RunInputs:
    """What the kit's step holds for a runner study: the run once replayed (`run`; a test sets it,
    and then nothing is replayed) and what the result's `inputs` records of it."""

    def __init__(self, smoke: bool, run: dict | None = None):
        self.smoke = smoke
        self.run = run

    def fingerprint(self, conn=None) -> dict:
        run = self.run or {}
        return {
            "store": run.get("store"),
            "run_id": run.get("run_id"),
            "data_fingerprint": run.get("data_fingerprint"),
            "sessions": len(run.get("stored") or []),
        }


class RunSource:
    """The kit's source for a study the runner reads the store for: nothing planned, and no store
    connection of its own (the step closes the empty one it is handed)."""

    plan = None

    def open(self, results: Path, smoke: bool) -> tuple[RunInputs, sqlite3.Connection]:
        return RunInputs(smoke), sqlite3.connect(":memory:")


# --------------------------------------------------------------------------- the composer
class Meic:
    """MEIC's own pieces the composer calls, loaded once: its evaluator, fees and clock. A test hands
    in its own."""

    def __init__(self, registry: dict | None = None):
        from cherrypick.core import fees as core_fees
        from cherrypick.core import quotehistory
        from cherrypick.meic import paper
        from cherrypick.meic import replay as meic_replay

        self.paper, self.fees, self.quotehistory, self.root = (
            paper,
            core_fees,
            quotehistory,
            meic_replay.LEG_ROOTS,
        )
        self.cfg = paper.load_base_config()
        registry = registry or study_registry({"profiles": paper.load_profiles()})
        self.params = paper._merged_params(self.cfg, (registry.get("profiles") or registry)[LIVE])

    def leg_quotes(self, sample: dict) -> dict:
        """A sample's quotes keyed by leg symbol, as the replay's snapshot keys them."""
        out = {}
        for side, right in (("puts", "P"), ("calls", "C")):
            for strike, q in (sample.get(side) or {}).items():
                sym = self.quotehistory.leg_symbol(
                    "SPX", sample["expiration"], right, float(strike), root=self.root["SPX"]
                )
                out[sym] = q
        return out

    def samples(self, day: str, history_db: str) -> list[dict]:
        return self.quotehistory.RecordedDay("SPX", day, history_db=history_db).samples


#: The fields of a ledger row that describe the entry; everything else is the exit and is rebuilt.
ENTRY_FIELDS = (
    "ic_order_id", "trade_date", "symbol", "put_strike", "call_strike", "wing_width", "put_symbol",
    "call_symbol", "long_put_symbol", "long_call_symbol", "put_credit", "call_credit", "net_credit",
    "quantity", "put_wing", "call_wing", "stop_trigger_original", "entry_time",
)  # fmt: skip


def long_value(trade: dict, side: str, underlying: float) -> float:
    """A held long's intrinsic value at settlement, uncapped: it is no longer half of a spread."""
    wing = float(trade.get(f"{side}_wing") or trade["wing_width"])
    if side == "put":
        return max(float(trade["put_strike"]) - wing - underlying, 0.0)
    return max(underlying - (float(trade["call_strike"]) + wing), 0.0)


def compose(row: dict, samples: list[dict], settle: float, rule: str, meic: Meic) -> dict:
    """One entry walked again from the minute after it filled to its settlement under `rule`
    (`live`, `surv` or `short`), with MEIC's own evaluator and fees. Returns its pnl, fees and net,
    and the sides each stop touched."""
    p, cfg, params = meic.paper, meic.cfg, meic.params
    t = {k: row.get(k) for k in ENTRY_FIELDS}
    t.update(
        status="open",
        put_stop_cost=None,
        call_stop_cost=None,
        stop_trigger_current=row["stop_trigger_original"],
    )
    qty = int(t["quantity"] or 1)
    mult = 100 * qty
    out = {"pnl": 0.0, "fees": p.open_fees("SPX", qty), "stops": 0, "held_longs": []}
    entry = datetime.fromisoformat(row["entry_time"])
    for sample in samples:
        when = datetime.fromtimestamp(sample["ts"], entry.tzinfo)
        if when <= entry:
            continue
        snap = {
            "symbol": "SPX", "date": row["trade_date"], "now_et": when.strftime("%H:%M"),
            "expiration": sample["expiration"], "underlying_price": sample.get("underlying_price"),
        }  # fmt: skip
        force, why = p.force_close_active(snap, cfg, True)
        settle_now = p.settlement_active(snap, cfg, True)
        quotes = meic.leg_quotes(sample)
        with p.pinned_clock(when):
            d = p.evaluate_open_trade(
                t, quotes, params, force, underlying_price=sample.get("underlying_price"),
                is_cash_settled=True, force_close_reason=why, settle=settle_now,
            )  # fmt: skip
        _apply(t, d, out, rule, quotes, mult, qty, meic)
        if t["status"] in ("stopped", "closed"):
            break
    if t["status"] not in ("stopped", "closed"):
        when = datetime.fromisoformat(f"{row['trade_date']}T16:00").replace(tzinfo=entry.tzinfo)
        with p.pinned_clock(when):
            d = p.evaluate_open_trade(
                t, {}, params, False, underlying_price=settle, is_cash_settled=True, settle=True
            )
        _apply(t, d, out, rule, {}, mult, qty, meic)
    for side in out["held_longs"]:
        value = long_value(t, side, settle)
        out["pnl"] += round(value * mult, 2)
        if value > 0:
            out["fees"] += p.expire_fees(1)
    out["net"] = round(out["pnl"] - out["fees"], 2)
    return out


def _apply(t: dict, d: dict, out: dict, rule: str, quotes: dict, mult: int, qty: int, meic: Meic) -> None:
    """One decision's money on the walked trade, as paper's `_apply_exit_decision` books it, with the
    arm's one change."""
    p = meic.paper
    action = d["action"]
    if action == "hold":
        return
    if action in ("stop_put", "stop_call", "stop_both"):
        sides = [s for s in ("put", "call") if action in (f"stop_{s}", "stop_both")]
        out["stops"] += len(sides)
        for side in sides:
            if rule == "short":
                ask = float(quotes[t[f"{side}_symbol"]]["ask"])
                out["pnl"] += round((t[f"{side}_credit"] - ask) * mult, 2)
                out["fees"] += meic.fees.ic_close_fee("SPX", qty, legs=1, sell_legs=0, ndigits=4)
                out["held_longs"].append(side)
                t[f"{side}_stop_cost"] = ask
            else:
                out["pnl"] += round((t[f"{side}_credit"] - d[f"{side}_exit_price"]) * mult, 2)
                t[f"{side}_stop_cost"] = d[f"{side}_exit_price"]
        if rule != "short":
            out["fees"] += (
                p.close_fees_full_ic("SPX", qty) if len(sides) == 2 else p.close_fees_one_side("SPX", qty)
            )
        t["status"] = (
            "stopped"
            if action == "stop_both" or (t["put_stop_cost"] is not None and t["call_stop_cost"] is not None)
            else "partial"
        )
        if rule == "surv" and t["status"] == "partial":
            t["stop_trigger_current"] = SURV_RATIO
        return
    if action == "expire":
        n = p.settlement_itm_strikes(
            t["put_strike"], t["call_strike"], t["wing_width"], d.get("settle_underlying"),
            put_open=bool(d["put_open"]), call_open=bool(d["call_open"]),
            put_wing=t["put_wing"], call_wing=t["call_wing"],
        )  # fmt: skip
        out["fees"] += p.expire_fees(n or 0)
    elif action == "force_close":
        both = d["put_open"] and d["call_open"]
        out["fees"] += p.close_fees_full_ic("SPX", qty) if both else p.close_fees_one_side("SPX", qty)
        for side in list(out["held_longs"]):
            # A force-close sells a held long at its bid; it is not held to settlement after it.
            q = quotes.get(t[f"long_{side}_symbol"]) or {}
            out["pnl"] += round(float(q.get("bid") or 0.0) * mult, 2)
            out["fees"] += meic.fees.ic_close_fee("SPX", qty, legs=1, sell_legs=1, ndigits=4)
            out["held_longs"].remove(side)
    else:
        raise ValueError(f"an exit the composer does not book: {action!r}")
    for side in ("put", "call"):
        if d[f"{side}_open"]:
            out["pnl"] += round((t[f"{side}_credit"] - d[f"{side}_exit_price"]) * mult, 2)
    t["status"] = "closed"


def composed(run: dict, held: dict[str, list[dict]], meic: Meic, rep: core_progress.Reporter) -> dict:
    """Each composed arm's session nets from `live`'s entries, and how well the composer reproduced
    `live` itself: {"nets": {arm: {day: net}}, "fees": ..., "mismatch": [days], "stops": ...}."""
    days = sorted(d for d, rows in held.items() if rows)
    rep.split("composed", ["SPX"] * len(days), unit="sessions")
    nets: dict[str, dict[str, float]] = {a: {} for a in (LIVE, *COMPOSED)}
    fees: dict[str, dict[str, float]] = {a: {} for a in (LIVE, *COMPOSED)}
    stops: dict[str, int] = {a: 0 for a in (LIVE, *COMPOSED)}
    mismatch, unsettled = [], []
    runner_live = run["sessions"].get(LIVE, {})
    for day in days:
        settle = (run.get("closes") or {}).get(day)
        if settle is None:
            unsettled.append(day)
            rep.advance("composed", key="SPX", current=day)
            continue
        samples = run["paths"][day] if "paths" in run else meic.samples(day, run["history_db"])
        for arm in (LIVE, *COMPOSED):
            got = [compose(r, samples, float(settle), arm, meic) for r in held[day]]
            nets[arm][day] = round(sum(g["net"] for g in got), 2)
            fees[arm][day] = round(sum(g["fees"] for g in got), 4)
            stops[arm] += sum(g["stops"] for g in got)
        recorded = (runner_live.get(day) or {}).get("net")
        if recorded is None or abs(nets[LIVE][day] - float(recorded)) > REPRODUCE_TOLERANCE:
            mismatch.append(day)
        rep.advance("composed", key="SPX", current=day)
    return {"nets": nets, "fees": fees, "stops": stops, "mismatch": mismatch, "unsettled": unsettled}


# --------------------------------------------------------------------------- sessions to rows
def by_arm_day(ledger: list[dict]) -> dict[str, dict[str, list[dict]]]:
    """Every entry by arm and session, earliest first."""
    out: dict[str, dict[str, list[dict]]] = {}
    for r in ledger:
        out.setdefault(r.get("arm"), {}).setdefault(r.get("trade_date"), []).append(r)
    for days in out.values():
        for held in days.values():
            held.sort(key=lambda r: r.get("entry_time") or "")
    return out


def session_bp(held: list[dict]) -> float:
    """The session's condors' buying power summed, `(width - credit) x 100 x quantity` each (item 73's)."""
    return round(
        sum(
            (float(r.get("wing_width") or 0) - float(r.get("net_credit") or 0))
            * 100
            * int(r.get("quantity") or 1)
            for r in held
        ),
        2,
    )


def row(day: str, session: dict, held: list[dict], rate) -> dict:
    """One observation: a session the arm entered, in the kit's fields."""
    return {
        "date": day,
        "net": float(session.get("net") or 0.0),
        "cost": float(session.get("fees") or 0.0),
        "bp": session_bp(held),
        "days": 1,
        "rate": rate(day),
        "credit": round(
            sum(100.0 * float(r.get("net_credit") or 0) * int(r.get("quantity") or 1) for r in held), 2
        ),
    }


def arm_rows(sessions: dict[str, dict], held: dict[str, list[dict]], rate) -> list[dict]:
    """A replayed arm's observations: each session it entered. A session with no entry holds no
    capital and is not one."""
    return [row(day, sessions.get(day) or {}, held[day], rate) for day in sorted(held) if held[day]]


def composed_rows(comp: dict, arm: str, held: dict[str, list[dict]], rate) -> list[dict]:
    """A composed arm's observations: `live`'s sessions and buying power, the arm's own net and fees."""
    return [
        row(day, {"net": net, "fees": comp["fees"][arm][day]}, held[day], rate)
        for day, net in sorted(comp["nets"][arm].items())
    ]


# --------------------------------------------------------------------------- the paired rule
def paired(arm: list[dict], base: list[dict], lo: str | None = None, hi: str | None = None) -> dict:
    """The arm's net less `live`'s on each session both entered in [lo, hi): count, mean, t."""
    theirs = {r["date"]: r["net"] for r in base}
    diffs = [
        r["net"] - theirs[r["date"]]
        for r in arm
        if r["date"] in theirs and (lo is None or r["date"] >= lo) and (hi is None or r["date"] < hi)
    ]
    if len(diffs) < 2:
        return {"n": len(diffs), "mean": statistics.fmean(diffs) if diffs else None, "t": None}
    mean, sd = statistics.fmean(diffs), statistics.stdev(diffs)
    return {"n": len(diffs), "mean": mean, "t": mean / (sd / math.sqrt(len(diffs))) if sd > 0 else None}


def judge_paired(arm: list[dict], base: list[dict], rule: dict) -> dict:
    """The arm against `live`: the mean difference above zero at t >= t_bar over the window, and above
    zero in each half either side of `halves`. The floor counts paired sessions."""
    whole = paired(arm, base)
    first, second = paired(arm, base, hi=rule["halves"]), paired(arm, base, lo=rule["halves"])
    out = {"window": whole, "halves": {"first": first, "second": second}}
    if whole["n"] < rule["min_n"]:
        return {**out, "verdict": NO_VERDICT, "why": f"{whole['n']} paired sessions, under {rule['min_n']}"}
    ok = (
        whole["t"] is not None
        and whole["mean"] > 0
        and whole["t"] >= rule["t_bar"]
        and all(h["mean"] is not None and h["mean"] > 0 for h in (first, second))
    )
    return {**out, "verdict": PASS if ok else FAIL}


def combine(bars: str, pair: str) -> str:
    """A pass needs both literals; a failure of either fails it."""
    if FAIL in (bars, pair):
        return FAIL
    if bars == PASS and pair == PASS:
        return PASS
    return NO_VERDICT


def explain(kit_why: str, bars: str, pair: dict) -> str:
    """One line on how the arm got its combined word: the kit's own line when the bars decided it,
    else the paired rule's."""
    if bars == FAIL or (bars == NO_VERDICT and pair["verdict"] != FAIL):
        return kit_why
    lead = "the bars passed" if bars == PASS else "the bars gave no verdict"
    if pair["verdict"] == FAIL:
        return f"{lead}; it did not beat live session by session by the declared t in both halves"
    if pair["verdict"] == NO_VERDICT:
        return f"{lead}; against live: {pair.get('why') or 'too little to judge'}"
    return "the bars passed and it beat live in both halves"


# --------------------------------------------------------------------------- the study
def trades(inputs: RunInputs, conn, rep: core_progress.Reporter, meic: Meic | None = None) -> common.Fills:
    """Each judged arm's observations from one run, `live`'s beside them, and what is reported."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = by_arm_day(run["ledger"])
    arms: dict[str, list[dict]] = {}
    rep.split("arms", list(REPLAYED), unit="arms")
    for name in REPLAYED:
        arms[name] = arm_rows(run["sessions"].get(name, {}), held.get(name, {}), rate)
        rep.advance("arms", key=name, current=name)
    comp = composed(run, held.get(LIVE, {}), meic or Meic(), rep)
    for name in COMPOSED:
        arms[name] = composed_rows(comp, name, held.get(LIVE, {}), rate)
    eligible = list(run["stored"])
    skipped = sorted(run["refused"])
    coverage = {a: {"eligible": eligible, "skipped": skipped} for a in STOPS}
    for a in COMPOSED:
        coverage[a] = {"eligible": eligible, "skipped": sorted({*skipped, *comp["unsettled"]})}
    extra = {
        "coverage": coverage,
        "live": arms[LIVE],
        "reproduced": {
            "sessions": len(comp["nets"][LIVE]),
            "mismatch": comp["mismatch"],
            "unsettled": comp["unsettled"],
        },
        "stops": {**{a: None for a in STOPS}, **comp["stops"]},
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={a: arms[a] for a in JUDGED}, extra=extra)


def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one arm, over the rows its verdict read."""
    bp = [r["bp"] for r in rows]
    return {
        "n": len(rows),
        "net": round(sum(r["net"] for r in rows), 2),
        "fees": round(sum(r.get("cost", 0.0) for r in rows), 2),
        "median_bp": statistics.median(bp) if bp else None,
        "worst_session": min((r["net"] for r in rows), default=None),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE and PAIRED_RULE with each arm's one-line `why`, the shape
    the queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    live = extra.get("live")
    reproduced = extra.get("reproduced") or {}
    pairs = {}
    for name in arms:
        if live is None:
            pairs[name] = {"verdict": NO_VERDICT, "why": "no live rows to pair with"}
        elif name in COMPOSED and reproduced.get("mismatch"):
            n = len(reproduced["mismatch"])
            pairs[name] = {
                "verdict": NO_VERDICT,
                "why": f"the composer did not reproduce live on {n} sessions",
            }
        else:
            pairs[name] = judge_paired(arms[name], live, PAIRED_RULE)
    untrusted = bool(reproduced.get("mismatch"))
    for name in arms:
        bars = block["verdict"][name]
        if name in COMPOSED and untrusted:
            # Its nets are the composer's, and the composer did not reproduce live: no word stands on them.
            block["verdict"][name] = NO_VERDICT
            block["arms"][name]["why"] = pairs[name]["why"]
            continue
        block["verdict"][name] = combine(bars, pairs[name]["verdict"])
        block["arms"][name]["why"] = explain(block["arms"][name]["why"], bars, pairs[name])
    doc = {"licence": common.LICENSE, "item": ITEM, **block, "paired_rule": PAIRED_RULE, "paired": pairs}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["beside"] = {
        "live": {"reported": "never judged here (item 149 judged it)", **report(live)} if live else None,
        "reproduced": reproduced,
        "stops": extra.get("stops"),
        "surv_ratio": SURV_RATIO,
        "refused": extra.get("refused"),
        "run_id": extra.get("run_id"),
        "vix_fallback_sessions": extra.get("vix_fallback_sessions"),
    }
    return doc


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the progress file, the rows beside
    the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, ITEM, RunSource(), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())

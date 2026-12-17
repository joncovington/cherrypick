"""Item 167: a defense butterfly on MEIC's live condor, bought when price is halfway to a short, from 2020.

The declaration is research/items/item167.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_defense_fly_item167.py study --smoke
    python packages/backtest/scripts/meic_defense_fly_item167.py study

One run of the backtest's own MEIC replay (`cherrypick.backtest.runner`, MEIC's own engine) over the
full set's 60 s SPX store, every complete session from 2020-01-03. Nothing is planned or fetched.

**The base.** `live` is item 149's: the registry's `pm-200` entering 14:00-14:30, one condor a
session, its 2.0x per-side stop resting at the broker's model. `hold` is `live` with its per-side
stops off (item 163's switch), replayed beside.

**The overlay** (`walk`, `defend`). Each entry is walked minute by minute through the store's quotes by
MEIC's own `paper.evaluate_open_trade`, as the runner walks it. The first minute after the fill at
which a side is still open after that minute's decision and spot is at or past halfway from the entry
spot to that side's short strike is the trigger: one defense a session, on that side. A butterfly on
the threatened side's right is priced from that minute's quotes at mid plus core's slippage, with
core's fees, and held to the close, through any later stop, settling at intrinsic on the stored close.

- `chris` (**judged**): the fly's near wing 5 points toward the money from the short, 30 wide each
  side, bought only if its fill is under the condor's whole credit.
- Beside, never judged: the same fly uncapped, and four other placements each capped and uncapped
  (`PLACEMENTS`); `hold` with and without the judged fly; the trader's own box condor (`box`) with and
  without it.

The composer is trusted only where it reproduces the runner's net to the cent
(`REPRODUCE_TOLERANCE`); a session it does not reproduce leaves the overlay arms with no verdict.

**The verdict.** `chris` passes the kit's bars (`RULE`: capital, tail, no delta bar) AND beats `live`
session by session (`PAIRED_RULE`), with at least `FLY_FLOOR` sessions defended.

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
from zoneinfo import ZoneInfo

from cherrypick.core import fees, home
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.structures import expected_move

from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 167
ET = ZoneInfo("America/New_York")

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. One judged arm, so no Holm. No delta
#: bar: the condor is entered near delta-neutral and the fly is held a few hours.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 167, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}

#: The second literal a pass needs: `chris` against `live` on every session both entered.
PAIRED_RULE = {"t_bar": 2.0, "halves": "2023-07-01", "min_n": 100}

#: Fewer sessions defended than this is no verdict: the overlay was not tested.
FLY_FLOOR = 100

#: More than this share of triggered sessions with a fly that could not be priced is no verdict.
UNPRICED_CAP = 0.10

#: The run, as the declaration states it in words.
SPEC = {
    "base_arm": "pm-200",
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "window": ("14:00", "14:30"),
    "spacing_minutes": 10,
    "resting": {"stop_resting": True, "stop_resting_limit_frac": 0.1},
    "rate_stale_days": 10,
    "trigger": 0.5,  # the share of the way from the entry spot to a short strike
    "box": {
        "open_from": "09:30",
        "open_within_minutes": 10,
        #: The box is the prior close plus and minus this many expected moves: the 11-29 review's merged
        #: box, about 1.4 times one, so the order rests beyond the market instead of filling at the open.
        "em_mult": 1.4,
        "width": 20.0,
        "credit": 4.00,  # the resting limit: 20% of the width
        "rest_until": "15:00",
    },
}

#: Each placement: which strike the offset sets (`near` wing or `body`), the offset in points toward
#: the money from the threatened short, and the width each side.
PLACEMENTS = {
    "chris": {"anchor": "near", "offset": 5.0, "width": 30.0},
    "wing-at-short": {"anchor": "near", "offset": 0.0, "width": 30.0},
    "wide50": {"anchor": "near", "offset": 5.0, "width": 50.0},
    "body-inside": {"anchor": "body", "offset": -5.0, "width": 30.0},
    "body-toward": {"anchor": "body", "offset": 5.0, "width": 30.0},
}
JUDGED_PLACEMENT = "chris"

LIVE, HOLD, BOX = "live", "hold", "box"
#: The one judged arm.
JUDGED = (JUDGED_PLACEMENT,)
#: Every arm the runner replays.
REPLAYED = (LIVE, HOLD)
#: The most a walked session may differ from the runner's, in dollars.
REPRODUCE_TOLERANCE = 0.01

PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"

#: The research-queue chain: the smoke first, so a crash or an arm that judges nothing shows in minutes.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the arms
def study_registry(registry: dict) -> dict:
    """The machine's MEIC arm registry with `live` and `hold` added, both built on `pm-200`. Refuses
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
    profiles[HOLD] = {**live, "per_side_stop_management": False}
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
    every entry's ledger row, the sessions the store held and the ones the replay refused, the stored
    closes, and the store's path, from which the walk reads each session's quotes."""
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


# --------------------------------------------------------------------------- MEIC's pieces
class Meic:
    """MEIC's own pieces the walk calls, loaded once: its evaluator, fees and clock, and the merged
    parameters of `live` and `hold`. A test hands in its own registry."""

    def __init__(self, registry: dict | None = None):
        from cherrypick.core import quotehistory
        from cherrypick.meic import paper
        from cherrypick.meic import replay as meic_replay

        self.paper, self.quotehistory, self.root = paper, quotehistory, meic_replay.LEG_ROOTS
        self.cfg = paper.load_base_config()
        registry = registry or study_registry({"profiles": paper.load_profiles()})
        profiles = registry.get("profiles") or registry
        self.params = {a: paper._merged_params(self.cfg, profiles[a]) for a in REPLAYED}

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


# --------------------------------------------------------------------------- the walk
def entry_spot(row: dict, samples: list[dict]) -> float | None:
    """Spot at the entry: the last sample at or before the fill, else the first after it."""
    entry = datetime.fromisoformat(row["entry_time"]).timestamp()
    before = [s for s in samples if s["ts"] <= entry and s.get("underlying_price")]
    if before:
        return float(before[-1]["underlying_price"])
    after = [s for s in samples if s.get("underlying_price")]
    return float(after[0]["underlying_price"]) if after else None


def threatened(row: dict, spot0: float, spot: float, put_open: bool, call_open: bool) -> str | None:
    """The side spot has come `trigger` of the way to from the entry spot, while that side is open."""
    k = SPEC["trigger"]
    put_k, call_k = float(row["put_strike"]), float(row["call_strike"])
    if put_open and spot <= spot0 - k * (spot0 - put_k):
        return "put"
    if call_open and spot >= spot0 + k * (call_k - spot0):
        return "call"
    return None


def walk(row: dict, samples: list[dict], settle: float, arm: str, meic: Meic) -> dict:
    """One entry walked from the minute after it filled to its settlement under `arm`'s parameters
    (`live` or `hold`), with MEIC's own evaluator and fees, as the runner books it. Returns its pnl,
    fees and net, and the first trigger: the minute, the side and that minute's sample."""
    p, cfg, params = meic.paper, meic.cfg, meic.params[arm]
    t = {k: row.get(k) for k in ENTRY_FIELDS}
    t.update(status="open", put_stop_cost=None, call_stop_cost=None,
             stop_trigger_current=row["stop_trigger_original"])  # fmt: skip
    qty = int(t["quantity"] or 1)
    mult = 100 * qty
    out = {"pnl": 0.0, "fees": p.open_fees("SPX", qty), "stops": 0, "trigger": None}
    entry = datetime.fromisoformat(row["entry_time"])
    spot0 = entry_spot(row, samples)
    open_side = {"put": True, "call": True}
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
        _apply(t, d, out, mult, qty, p)
        for side in ("put", "call"):
            if t[f"{side}_stop_cost"] is not None:
                open_side[side] = False
        if t["status"] in ("stopped", "closed"):
            break
        spot = sample.get("underlying_price")
        if out["trigger"] is None and spot0 is not None and spot is not None:
            side = threatened(row, spot0, float(spot), open_side["put"], open_side["call"])
            if side:
                out["trigger"] = {"side": side, "at": when.strftime("%H:%M"), "sample": sample}
    if t["status"] not in ("stopped", "closed"):
        when = datetime.fromisoformat(f"{row['trade_date']}T16:00").replace(tzinfo=entry.tzinfo)
        with p.pinned_clock(when):
            d = p.evaluate_open_trade(t, {}, params, False, underlying_price=settle, is_cash_settled=True,
                                      settle=True)  # fmt: skip
        _apply(t, d, out, mult, qty, p)
    out["net"] = round(out["pnl"] - out["fees"], 2)
    return out


def _apply(t: dict, d: dict, out: dict, mult: int, qty: int, p) -> None:
    """One decision's money on the walked trade, as paper's `_apply_exit_decision` books it."""
    action = d["action"]
    if action == "hold":
        return
    if action in ("stop_put", "stop_call", "stop_both"):
        sides = [s for s in ("put", "call") if action in (f"stop_{s}", "stop_both")]
        out["stops"] += len(sides)
        for side in sides:
            out["pnl"] += round((t[f"{side}_credit"] - d[f"{side}_exit_price"]) * mult, 2)
            t[f"{side}_stop_cost"] = d[f"{side}_exit_price"]
        out["fees"] += (
            p.close_fees_full_ic("SPX", qty) if len(sides) == 2 else p.close_fees_one_side("SPX", qty)
        )
        t["status"] = (
            "stopped"
            if action == "stop_both" or (t["put_stop_cost"] is not None and t["call_stop_cost"] is not None)
            else "partial"
        )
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
    else:
        raise ValueError(f"an exit the walk does not book: {action!r}")
    for side in ("put", "call"):
        if d[f"{side}_open"]:
            out["pnl"] += round((t[f"{side}_credit"] - d[f"{side}_exit_price"]) * mult, 2)
    t["status"] = "closed"


# --------------------------------------------------------------------------- the fly
def fly_strikes(side: str, short: float, placement: dict) -> tuple[float, float, float]:
    """(near wing, body, far wing) of the defense on `side` for a short at `short`. Toward the money is
    up for a put and down for a call."""
    toward = 1.0 if side == "put" else -1.0
    w, off = placement["width"], placement["offset"]
    if placement["anchor"] == "near":
        near = short + toward * off
        body = near - toward * w
    else:
        body = short + toward * off
        near = body + toward * w
    return near, body, body - toward * w


def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (a far wing can bid nothing)."""
    return (
        bool(q)
        and q.get("bid") is not None
        and q.get("ask") is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def buy_fly(sample: dict, side: str, short: float, placement: dict, cap: float | None) -> dict:
    """One fly bought from `sample`'s quotes at mid plus core's slippage, with core's fee (four
    contracts, two sold), or {"skip": why}. `cap`: the fill per share must be under it (None: no cap)."""
    book = {float(k): q for k, q in (sample.get("puts" if side == "put" else "calls") or {}).items()}
    near, body, far = fly_strikes(side, short, placement)
    legs = [(near, 1), (body, -2), (far, 1)]
    qs = [book.get(float(k)) for k, _ in legs]
    if not all(two_sided(q) for q in qs):
        return {"skip": "a leg not two-sided"}
    debit = sum(n * (q["bid"] + q["ask"]) / 2 for q, (_, n) in zip(qs, legs, strict=True))
    contracts = [q for q, (_, n) in zip(qs, legs, strict=True) for _ in range(abs(n))]
    slip = fees.slippage_dollars(contracts, 1, {}, symbol="SPX")
    fee = fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4)
    if debit <= 0:
        return {"skip": "no debit at mid"}
    fill = debit + slip / 100.0
    if cap is not None and fill >= cap:
        return {"refused": "over the cap"}
    return {"legs": legs, "right": "P" if side == "put" else "C", "debit": debit, "slip": slip, "fee": fee}


def settle_fly(fly: dict, close: float) -> dict:
    """The fly at the settlement, whole-position dollars: intrinsic less its fill and costs."""
    value, itm = 0.0, 0
    for k, n in fly["legs"]:
        v = max(0.0, k - close) if fly["right"] == "P" else max(0.0, close - k)
        value += n * v
        itm += v > 0
    cost = fly["fee"] + fly["slip"] + fees.ic_expire_fee(itm)
    return {"net": round((value - fly["debit"]) * 100.0 - cost, 2), "cost": round(cost, 4),
            "debit": round(fly["debit"] * 100.0, 2)}  # fmt: skip


def defend(trigger: dict | None, row: dict, close: float, placement: dict, capped: bool) -> dict:
    """The defense on one entry: {"fly": settled} when bought, else {"none": why}."""
    if trigger is None:
        return {"none": "not threatened"}
    side = trigger["side"]
    short = float(row[f"{side}_strike"])
    cap = float(row["net_credit"]) if capped else None
    got = buy_fly(trigger["sample"], side, short, placement, cap)
    if "skip" in got:
        return {"none": "unpriced", "why": got["skip"]}
    if "refused" in got:
        return {"none": "over the cap"}
    return {"fly": settle_fly(got, close), "side": side, "at": trigger["at"]}


# --------------------------------------------------------------------------- the box condor
def hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts, ET).strftime("%H:%M")


def box_entry(samples: list[dict], prev_close: float | None) -> dict:
    """The trader's box condor on one session: the expected move from the at-the-money straddle at the
    first sample at or after the open (within ten minutes), the box at the prior close plus and minus
    `em_mult` of it, the shorts at the first strikes at or beyond each edge, `width` wide, resting until
    `rest_until` and filled at its limit the first minute its natural credit reaches it.
    Returns {"skip": why} or {"row": a condor row, "fill": the filling sample}."""
    b = SPEC["box"]
    if prev_close is None:
        return {"skip": "no prior close"}
    h0, m0 = (int(x) for x in b["open_from"].split(":"))
    first = [s for s in samples if b["open_from"] <= hhmm(s["ts"])]
    if not first:
        return {"skip": "no sample after the open"}
    s0 = first[0]
    t0 = datetime.fromtimestamp(s0["ts"], ET)
    if (t0.hour * 60 + t0.minute) - (h0 * 60 + m0) > b["open_within_minutes"]:
        return {"skip": "no sample near the open"}
    spot = s0.get("underlying_price")
    both = [
        k for k in (s0.get("calls") or {})
        if two_sided(s0["calls"][k]) and two_sided((s0.get("puts") or {}).get(k))
    ]  # fmt: skip
    if spot is None or not both:
        return {"skip": "no straddle at the open"}
    k = min(both, key=lambda x: (abs(x - spot), x))
    c, p = s0["calls"][k], s0["puts"][k]
    em = expected_move((c["bid"] + c["ask"]) / 2, (p["bid"] + p["ask"]) / 2)
    lo, hi = prev_close - b["em_mult"] * em, prev_close + b["em_mult"] * em
    puts = [x for x in (s0.get("puts") or {}) if x <= lo]
    calls = [x for x in (s0.get("calls") or {}) if x >= hi]
    if not puts or not calls:
        return {"skip": "no strike beyond an edge"}
    ps, cs = max(puts), min(calls)
    pl, cl = ps - b["width"], cs + b["width"]
    for s in first:
        if hhmm(s["ts"]) > b["rest_until"]:
            break
        qp, qc = s.get("puts") or {}, s.get("calls") or {}
        legs = [qp.get(ps), qp.get(pl), qc.get(cs), qc.get(cl)]
        if not all(two_sided(q) for q in legs):
            continue
        natural = legs[0]["bid"] - legs[1]["ask"] + legs[2]["bid"] - legs[3]["ask"]
        if natural >= b["credit"]:
            row = {"put_strike": ps, "call_strike": cs, "net_credit": b["credit"], "wing_width": b["width"],
                   "spot": float(s["underlying_price"]), "em": em}  # fmt: skip
            return {"row": row, "fill": s}
    return {"skip": "not filled"}


def box_settle(row: dict, close: float) -> dict:
    """The box condor held to the close, no stop: whole-position dollars."""
    w = row["wing_width"]
    put_loss = min(max(row["put_strike"] - close, 0.0), w)
    call_loss = min(max(close - row["call_strike"], 0.0), w)
    legs = [(row["put_strike"], "P"), (row["put_strike"] - w, "P"), (row["call_strike"], "C"),
            (row["call_strike"] + w, "C")]  # fmt: skip
    itm = sum(1 for k, r in legs if (k - close if r == "P" else close - k) > 0)
    cost = fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4) + fees.ic_expire_fee(itm)
    return {
        "net": round((row["net_credit"] - put_loss - call_loss) * 100.0 - cost, 2),
        "cost": round(cost, 4),
        "bp": round((w - row["net_credit"]) * 100.0, 2),
    }


def box_trigger(row: dict, samples: list[dict], fill: dict) -> dict | None:
    """The box condor's first trigger after its fill: halfway from the fill's spot to a short."""
    spot0 = row["spot"]
    for s in samples:
        if s["ts"] <= fill["ts"] or s.get("underlying_price") is None:
            continue
        side = threatened(row, spot0, float(s["underlying_price"]), True, True)
        if side:
            return {"side": side, "at": hhmm(s["ts"]), "sample": s}
    return None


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


def row(day: str, net: float, cost: float, bp: float, rate, **more) -> dict:
    """One observation in the kit's fields."""
    return {"date": day, "net": round(net, 2), "cost": round(cost, 4), "bp": round(bp, 2), "days": 1,
            "rate": rate(day), **more}  # fmt: skip


def arm_rows(sessions: dict[str, dict], held: dict[str, list[dict]], rate) -> list[dict]:
    """A replayed arm's observations: each session it entered."""
    return [
        row(day, float((sessions.get(day) or {}).get("net") or 0.0),
            float((sessions.get(day) or {}).get("fees") or 0.0), session_bp(held[day]), rate)
        for day in sorted(held) if held[day]
    ]  # fmt: skip


def overlay_name(placement: str, capped: bool) -> str:
    return placement if capped else f"{placement}-uncapped"


def overlay(run: dict, held: dict[str, dict[str, list[dict]]], meic: Meic, rep, rate) -> dict:
    """Each arm's walk, its defense under every placement, and the box condor, session by session."""
    closes = run.get("closes") or {}
    days = sorted(run["stored"])
    rep.split("sessions", ["SPX"] * len(days), unit="sessions")
    names = [overlay_name(p, c) for p in PLACEMENTS for c in (True, False)]
    arms: dict[str, list[dict]] = {n: [] for n in names}
    arms.update({f"{HOLD}+{JUDGED_PLACEMENT}": [], BOX: [], f"{BOX}+{JUDGED_PLACEMENT}": []})
    counts = {n: {"defended": 0, "not threatened": 0, "unpriced": 0, "over the cap": 0}
              for n in [*names, f"{HOLD}+{JUDGED_PLACEMENT}", f"{BOX}+{JUDGED_PLACEMENT}"]}  # fmt: skip
    mismatch: dict[str, list[str]] = {LIVE: [], HOLD: []}
    unsettled, box_skips = [], {}
    sorted_closes = sorted(closes)
    for day in days:
        close = closes.get(day)
        if close is None:
            unsettled.append(day)
            rep.advance("sessions", key="SPX", current=day)
            continue
        close = float(close)
        samples = run["paths"].get(day, []) if "paths" in run else meic.samples(day, run["history_db"])
        for arm in REPLAYED:
            entries = held.get(arm, {}).get(day) or []
            if not entries:
                continue
            walked = [walk(r, samples, close, arm, meic) for r in entries]
            recorded = ((run["sessions"].get(arm) or {}).get(day) or {}).get("net")
            net = round(sum(w["net"] for w in walked), 2)
            if recorded is None or abs(net - float(recorded)) > REPRODUCE_TOLERANCE:
                mismatch[arm].append(day)
            base_net = float(recorded if recorded is not None else net)
            base_cost = float(((run["sessions"].get(arm) or {}).get(day) or {}).get("fees") or 0.0)
            bp = session_bp(entries)
            todo = [(n, p, c) for p in PLACEMENTS for c in (True, False) for n in [overlay_name(p, c)]]
            if arm == HOLD:
                todo = [(f"{HOLD}+{JUDGED_PLACEMENT}", JUDGED_PLACEMENT, True)]
            first = entries[0]
            for name, placement, capped in todo:
                got = defend(walked[0]["trigger"], first, close, PLACEMENTS[placement], capped)
                fly = got.get("fly")
                counts[name]["defended" if fly else got["none"]] += 1
                arms[name].append(row(
                    day, base_net + (fly["net"] if fly else 0.0), base_cost + (fly["cost"] if fly else 0.0),
                    bp + (fly["debit"] if fly else 0.0), rate, defended=bool(fly),
                ))  # fmt: skip
        i = sorted_closes.index(day) if day in closes else -1
        prev = float(closes[sorted_closes[i - 1]]) if i > 0 else None
        got = box_entry(samples, prev)
        if "skip" in got:
            box_skips[got["skip"]] = box_skips.get(got["skip"], 0) + 1
        else:
            b = box_settle(got["row"], close)
            arms[BOX].append(row(day, b["net"], b["cost"], b["bp"], rate))
            d = defend(box_trigger(got["row"], samples, got["fill"]), got["row"], close,
                       PLACEMENTS[JUDGED_PLACEMENT], True)  # fmt: skip
            fly = d.get("fly")
            counts[f"{BOX}+{JUDGED_PLACEMENT}"]["defended" if fly else d["none"]] += 1
            arms[f"{BOX}+{JUDGED_PLACEMENT}"].append(row(
                day, b["net"] + (fly["net"] if fly else 0.0), b["cost"] + (fly["cost"] if fly else 0.0),
                b["bp"] + (fly["debit"] if fly else 0.0), rate, defended=bool(fly),
            ))  # fmt: skip
        rep.advance("sessions", key="SPX", current=day)
    return {
        "arms": arms,
        "counts": counts,
        "mismatch": mismatch,
        "unsettled": unsettled,
        "box_skips": box_skips,
    }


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
        return {"n": len(diffs), "mean": statistics.fmean(diffs) if diffs else None, "t": None, "mde": None}
    mean, sd = statistics.fmean(diffs), statistics.stdev(diffs)
    return {
        "n": len(diffs),
        "mean": mean,
        "t": mean / (sd / math.sqrt(len(diffs))) if sd > 0 else None,
        "mde": core_robustness.planned_mde(diffs, len(diffs)),
    }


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
    """One line on how the arm got its combined word."""
    if bars == FAIL or (bars == NO_VERDICT and pair["verdict"] != FAIL):
        return kit_why
    lead = "the bars passed" if bars == PASS else "the bars gave no verdict"
    if pair["verdict"] == FAIL:
        return f"{lead}; it did not beat live session by session by the declared t in both halves"
    if pair["verdict"] == NO_VERDICT:
        return f"{lead}; against live: {pair.get('why') or 'too little to judge'}"
    return "the bars passed and it beat live in both halves"


def untested(counts: dict, mismatch: list[str]) -> str | None:
    """Why the judged arm cannot be judged whatever its numbers, or None."""
    if mismatch:
        return f"the walk did not reproduce live on {len(mismatch)} sessions"
    if counts.get("defended", 0) < FLY_FLOOR:
        return f"{counts.get('defended', 0)} sessions defended, under {FLY_FLOOR}"
    triggered = sum(counts.get(k, 0) for k in ("defended", "unpriced", "over the cap"))
    if triggered and counts.get("unpriced", 0) / triggered > UNPRICED_CAP:
        return f"{counts['unpriced']} of {triggered} triggered sessions had a fly that could not be priced"
    return None


def refuse_a_smoke_with_no_fly(counts: dict) -> None:
    """A smoke whose uncapped judged fly was triggered but never priced refuses: every fly unpriced
    means the walk cannot read the store's quotes, and the full run would only say "no verdict"."""
    c = counts.get(overlay_name(JUDGED_PLACEMENT, False)) or {}
    if c.get("unpriced", 0) and not c.get("defended", 0):
        raise SystemExit(f"smoke: {c['unpriced']} sessions triggered and no fly could be priced")


# --------------------------------------------------------------------------- the study
def trades(inputs: RunInputs, conn, rep: core_progress.Reporter, meic: Meic | None = None) -> common.Fills:
    """The judged arm's observations from one run, every arm beside them, and what is reported."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = by_arm_day(run["ledger"])
    base = {a: arm_rows(run["sessions"].get(a, {}), held.get(a, {}), rate) for a in REPLAYED}
    got = overlay(run, held, meic or Meic(), rep, rate)
    if inputs.smoke:
        refuse_a_smoke_with_no_fly(got["counts"])
    eligible, skipped = list(run["stored"]), sorted({*run["refused"], *got["unsettled"]})
    side = {**base, **{k: v for k, v in got["arms"].items() if k not in JUDGED}}
    extra = {
        "coverage": {a: {"eligible": eligible, "skipped": skipped} for a in JUDGED},
        "live": base[LIVE],
        "beside_arms": side,
        "counts": got["counts"],
        "reproduced": {"mismatch": got["mismatch"], "unsettled": got["unsettled"]},
        "box_skips": got["box_skips"],
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={a: got["arms"][a] for a in JUDGED}, extra=extra)


def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one arm, over the rows its verdict read."""
    bp = [r["bp"] for r in rows]
    return {
        "n": len(rows),
        "net": round(sum(r["net"] for r in rows), 2),
        "fees": round(sum(r.get("cost", 0.0) for r in rows), 2),
        "defended": sum(1 for r in rows if r.get("defended")),
        "median_bp": statistics.median(bp) if bp else None,
        "worst_session": min((r["net"] for r in rows), default=None),
    }


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on `chris` by RULE and PAIRED_RULE with its one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and every other arm beside it."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    live = extra.get("live")
    counts = extra.get("counts") or {}
    mismatch = ((extra.get("reproduced") or {}).get("mismatch") or {}).get(LIVE, [])
    pairs = {}
    for name in arms:
        bars = block["verdict"][name]
        stop = untested(counts.get(name, {"defended": FLY_FLOOR}), mismatch) if extra else None
        if stop:
            block["verdict"][name] = NO_VERDICT
            block["arms"][name]["why"] = stop
            pairs[name] = {"verdict": NO_VERDICT, "why": stop}
            continue
        pairs[name] = (
            judge_paired(arms[name], live, PAIRED_RULE)
            if live is not None
            else {"verdict": NO_VERDICT, "why": "no live rows to pair with"}
        )
        block["verdict"][name] = combine(bars, pairs[name]["verdict"])
        block["arms"][name]["why"] = explain(block["arms"][name]["why"], bars, pairs[name])
    doc = {"licence": common.LICENSE, "item": ITEM, **block, "paired_rule": PAIRED_RULE, "paired": pairs}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {"reported": "never judged", **report(side[k]),
                **{x: y for x, y in v.items() if x in ("verdict", "why", "parts")}}
            for k, v in own["arms"].items()
        }  # fmt: skip
        # Each overlay beside, paired with its own base on the same sessions: live's for the placements,
        # hold's for hold's fly, the box condor alone for the box's fly.
        bases = {**dict.fromkeys(side, live), f"{HOLD}+{JUDGED_PLACEMENT}": side.get(HOLD),
                 f"{BOX}+{JUDGED_PLACEMENT}": side.get(BOX)}  # fmt: skip
        doc["beside_paired"] = {
            k: judge_paired(v, bases[k], PAIRED_RULE)["window"]
            for k, v in side.items()
            if k not in (*REPLAYED, BOX) and bases.get(k)
        }
    for k in ("counts", "reproduced", "box_skips", "refused", "run_id", "vix_fallback_sessions"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the progress file, the rows beside
    the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, ITEM, RunSource(), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())

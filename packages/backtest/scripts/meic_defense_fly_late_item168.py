"""Item 168: item 167's defense butterfly, bought late and close, priced by its own width, from 2020.

The declaration is research/items/item168.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/meic_defense_fly_late_item168.py study --smoke
    python packages/backtest/scripts/meic_defense_fly_late_item168.py study

One run of the backtest's own MEIC replay over the full set's 60 s SPX store, every complete session
from 2020-01-03, as item 167's: the same `live` and `hold` arms, the same walk by MEIC's own evaluator,
the same fly pricing and settlement (imported from item 167's script, unchanged). What differs:

- **The trigger** (`TRIGGERS`): the first minute at or after 15:00 at which, after that minute's stop
  decision, a side is still open and spot is at or past three quarters of the way from the entry spot
  to that side's short (`late75`, judged). `late100` (at the short, from 15:00) and `any75` (three
  quarters, any minute) are read beside.
- **The cap** (`CAPS`): the fly's fill per share must be under a share of its own wing width, 10%
  judged (a 30-wide fly under $3.00); 5%, 7.5%, 15% and no cap beside.
- **Two judged placements**, Holm across them on the capital bar: `chris` (near wing 5 toward the
  money, 30 wide) and `body-toward` (body 5 toward the money, 30 wide). `wide50` and `body-inside`
  beside; item 167's `wing-at-short` is dropped.
- **The box** is centred on the spot at the open, not the prior close (item 167's centred on the
  prior close, so a gap put one short at the money and the order filled at once against it).

The composer is trusted only where it reproduces the runner's net to the cent; a session it does not
reproduce leaves the judged arms with no verdict, as item 167's.
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import meic_defense_fly_item167 as base  # noqa: E402  (item 167's walk, fly and settlement, unchanged)
from cherrypick.core import home  # noqa: E402
from cherrypick.core import progress as core_progress  # noqa: E402
from cherrypick.core.jsonio import write_text_atomic  # noqa: E402
from cherrypick.core.structures import expected_move  # noqa: E402

from cherrypick.backtest.study import cli, common  # noqa: E402
from cherrypick.backtest.study import rule as kit_rule  # noqa: E402
from cherrypick.backtest.study import run as study_run  # noqa: E402

ITEM = 168

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. Two judged arms, Holm across them on
#: the capital bar. No delta bar: the condor is entered near delta-neutral and the fly is held an hour.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 168, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital"]},
    "coverage": {"max_skipped_share": 0.05},
}

#: The second literal a pass needs: each judged arm against `live` on every session both entered.
PAIRED_RULE = {"t_bar": 2.0, "halves": "2023-07-01", "min_n": 100}

#: Fewer sessions defended than this, per judged arm, is no verdict: the overlay was not tested.
FLY_FLOOR = 100
#: More than this share of triggered sessions with a fly that could not be priced is no verdict.
UNPRICED_CAP = 0.10

#: The run: item 167's, its box centred on the open.
SPEC = {
    "base_arm": "pm-200",
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-02-14",
    "rate_stale_days": 10,
    "box": {
        "open_from": "09:30",
        "open_within_minutes": 10,
        "centre": "the spot at the first sample at or after the open",
        "em_mult": 1.4,
        "width": 20.0,
        "credit": 4.00,
        "rest_until": "15:00",
    },
}

#: Each trigger: the share of the way from the entry spot to a short, and the first minute it may fire.
TRIGGERS = {
    "late75": {"share": 0.75, "from": "15:00"},
    "late100": {"share": 1.0, "from": "15:00"},
    "any75": {"share": 0.75, "from": None},
}
JUDGED_TRIGGER = "late75"

#: Each cap: the most the fly's fill per share may be, as a share of its wing width (None: no cap).
CAPS = {"cap10": 0.10, "cap5": 0.05, "cap7.5": 0.075, "cap15": 0.15, "uncapped": None}
JUDGED_CAP = "cap10"

#: Item 167's placements less `wing-at-short`.
PLACEMENTS = {
    "chris": {"anchor": "near", "offset": 5.0, "width": 30.0},
    "body-toward": {"anchor": "body", "offset": 5.0, "width": 30.0},
    "wide50": {"anchor": "near", "offset": 5.0, "width": 50.0},
    "body-inside": {"anchor": "body", "offset": -5.0, "width": 30.0},
}
JUDGED = ("chris", "body-toward")

LIVE, HOLD, BOX = "live", "hold", "box"
REPLAYED = (LIVE, HOLD)
HOLD_FLY, BOX_FLY = f"{HOLD}+chris", f"{BOX}+chris"
PASS, FAIL, NO_VERDICT = "pass", "fail", "no verdict"

#: The research-queue chain: the smoke first, so a crash or an arm that judges nothing shows in minutes.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


def arm_name(placement: str, trigger: str = JUDGED_TRIGGER, cap: str = JUDGED_CAP) -> str:
    """A judged combination by its placement alone; every other one spelled out."""
    if (trigger, cap) == (JUDGED_TRIGGER, JUDGED_CAP):
        return placement
    return f"{placement}@{trigger}/{cap}"


def overlays() -> list[tuple[str, str, str, str]]:
    """Every overlay on `live`: (name, placement, trigger, cap), the judged two first."""
    out = [(p, p, JUDGED_TRIGGER, JUDGED_CAP) for p in JUDGED]
    for p in JUDGED:
        out += [(arm_name(p, cap=c), p, JUDGED_TRIGGER, c) for c in CAPS if c != JUDGED_CAP]
        out += [(arm_name(p, trigger=t), p, t, JUDGED_CAP) for t in TRIGGERS if t != JUDGED_TRIGGER]
    out += [(p, p, JUDGED_TRIGGER, JUDGED_CAP) for p in PLACEMENTS if p not in JUDGED]
    return out


# --------------------------------------------------------------------------- the arms
def study_registry(registry: dict) -> dict:
    """Item 167's `live` and `hold` on `pm-200`, refused the same way when `pm-200` has changed."""
    return base.study_registry(registry)


def freeze_registry() -> Path:
    """The study's registry, written once beside its results: every later step replays the same arms."""
    path = common.out_dir(ITEM) / "meic.risk.json"
    if not path.is_file():
        registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
        write_text_atomic(path, json.dumps(study_registry(registry), indent=1))
    return path


def replay(smoke: bool, rep: core_progress.Reporter) -> dict:
    """Item 167's replay, its registry frozen beside this study's results."""
    from meic_xsp_item72 import ledger_rows, session_rows

    from cherrypick.backtest import paths, runner, store

    os.environ["MEIC_RISK_CONFIG"] = str(freeze_registry())
    rep.split("replay", ["SPX"], unit="runs")
    settings = copy.deepcopy(base.run_settings())
    report = runner.run(
        settings, list(REPLAYED), runner.ALL, module="meic", cadence=60, start=SPEC["first_session"],
        end=SPEC["smoke_through"] if smoke else None, log=lambda line: rep.note(str(line)[:200]),
    )  # fmt: skip
    rep.advance("replay", key="SPX", current="replayed")
    run_id = report["run_id"]
    sessions = session_rows(run_id)
    refused = dict(report.get("refused") or {})
    history_db = store.db_path(settings, "SPX", 60)
    conn = sqlite3.connect(f"file:{history_db.as_posix()}?mode=ro", uri=True)
    try:
        closes = dict(conn.execute("SELECT trade_date, close FROM daily_closes WHERE symbol = 'SPX'"))
    finally:
        conn.close()
    return {
        "run_id": run_id, "store": report.get("store"), "data_fingerprint": report.get("data_fingerprint"),
        "sessions": sessions, "ledger": ledger_rows(paths.results_dir() / "runs" / run_id),
        "stored": sorted(set(refused) | {d for rows in sessions.values() for d in rows}),
        "refused": refused, "vix_fallback_sessions": report.get("vix_fallback_sessions"),
        "closes": closes, "history_db": str(history_db),
    }  # fmt: skip


RunInputs, RunSource, Meic = base.RunInputs, base.RunSource, base.Meic


# --------------------------------------------------------------------------- the walk
def threatened(
    row: dict, spot0: float, spot: float, put_open: bool, call_open: bool, share: float
) -> str | None:
    """The side spot has come `share` of the way to from the entry spot, while that side is open."""
    put_k, call_k = float(row["put_strike"]), float(row["call_strike"])
    if put_open and spot <= spot0 - share * (spot0 - put_k):
        return "put"
    if call_open and spot >= spot0 + share * (call_k - spot0):
        return "call"
    return None


def walk(row: dict, samples: list[dict], settle: float, arm: str, meic) -> dict:
    """Item 167's walk, keeping every minute after its decision (`path`: the time, spot, which sides are
    still open, the sample) so each trigger is read from one walk. Its money is item 167's."""
    p, cfg, params = meic.paper, meic.cfg, meic.params[arm]
    t = {k: row.get(k) for k in base.ENTRY_FIELDS}
    t.update(status="open", put_stop_cost=None, call_stop_cost=None,
             stop_trigger_current=row["stop_trigger_original"])  # fmt: skip
    qty = int(t["quantity"] or 1)
    mult = 100 * qty
    out = {"pnl": 0.0, "fees": p.open_fees("SPX", qty), "stops": 0, "path": [],
           "spot0": base.entry_spot(row, samples)}  # fmt: skip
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
        with p.pinned_clock(when):
            d = p.evaluate_open_trade(
                t, meic.leg_quotes(sample), params, force, underlying_price=sample.get("underlying_price"),
                is_cash_settled=True, force_close_reason=why, settle=settle_now,
            )  # fmt: skip
        base._apply(t, d, out, mult, qty, p)
        if t["status"] in ("stopped", "closed"):
            break
        if sample.get("underlying_price") is not None:
            out["path"].append({
                "at": when.strftime("%H:%M"), "spot": float(sample["underlying_price"]),
                "put": t["put_stop_cost"] is None, "call": t["call_stop_cost"] is None, "sample": sample,
            })  # fmt: skip
    if t["status"] not in ("stopped", "closed"):
        when = datetime.fromisoformat(f"{row['trade_date']}T16:00").replace(tzinfo=entry.tzinfo)
        with p.pinned_clock(when):
            d = p.evaluate_open_trade(t, {}, params, False, underlying_price=settle, is_cash_settled=True,
                                      settle=True)  # fmt: skip
        base._apply(t, d, out, mult, qty, p)
    out["net"] = round(out["pnl"] - out["fees"], 2)
    return out


def first_trigger(row: dict, walked: dict, trigger: dict) -> dict | None:
    """The first walked minute at or after the trigger's start at which a still-open side is threatened
    at the trigger's share: one defense a session, on that side."""
    spot0 = walked.get("spot0")
    if spot0 is None:
        return None
    for mn in walked["path"]:
        if trigger["from"] is not None and mn["at"] < trigger["from"]:
            continue
        side = threatened(row, spot0, mn["spot"], mn["put"], mn["call"], trigger["share"])
        if side:
            return {"side": side, "at": mn["at"], "sample": mn["sample"]}
    return None


# --------------------------------------------------------------------------- the fly
def cap_for(placement: dict, cap: str) -> float | None:
    """The cap per share: the declared share of the fly's wing width (None: no cap)."""
    share = CAPS[cap]
    return None if share is None else share * placement["width"]


def defend(trig: dict | None, row: dict, close: float, placement: dict, cap: str) -> dict:
    """The defense on one entry: {"fly": settled} when bought, else {"none": why}."""
    if trig is None:
        return {"none": "not threatened"}
    side = trig["side"]
    got = base.buy_fly(trig["sample"], side, float(row[f"{side}_strike"]), placement, cap_for(placement, cap))
    if "skip" in got:
        return {"none": "unpriced", "why": got["skip"]}
    if "refused" in got:
        return {"none": "over the cap"}
    return {"fly": base.settle_fly(got, close), "side": side, "at": trig["at"]}


# --------------------------------------------------------------------------- the box condor
def box_entry(samples: list[dict]) -> dict:
    """Item 167's box condor centred on the spot at the open: the expected move from the at-the-money
    straddle at the first sample at or after the open (within ten minutes), the box at that sample's
    spot plus and minus `em_mult` of it, the shorts at the first strikes at or beyond each edge, `width`
    wide, resting until `rest_until` and filled at its limit the first minute its natural credit
    reaches it. Returns {"skip": why} or {"row": a condor row, "fill": the filling sample}."""
    b = SPEC["box"]
    first = [s for s in samples if b["open_from"] <= base.hhmm(s["ts"])]
    if not first:
        return {"skip": "no sample after the open"}
    s0 = first[0]
    h0, m0 = (int(x) for x in b["open_from"].split(":"))
    t0 = datetime.fromtimestamp(s0["ts"], base.ET)
    if (t0.hour * 60 + t0.minute) - (h0 * 60 + m0) > b["open_within_minutes"]:
        return {"skip": "no sample near the open"}
    spot = s0.get("underlying_price")
    both = [k for k in (s0.get("calls") or {})
            if base.two_sided(s0["calls"][k]) and base.two_sided((s0.get("puts") or {}).get(k))]  # fmt: skip
    if spot is None or not both:
        return {"skip": "no straddle at the open"}
    k = min(both, key=lambda x: (abs(x - spot), x))
    c, p = s0["calls"][k], s0["puts"][k]
    em = expected_move((c["bid"] + c["ask"]) / 2, (p["bid"] + p["ask"]) / 2)
    lo, hi = spot - b["em_mult"] * em, spot + b["em_mult"] * em
    puts = [x for x in (s0.get("puts") or {}) if x <= lo]
    calls = [x for x in (s0.get("calls") or {}) if x >= hi]
    if not puts or not calls:
        return {"skip": "no strike beyond an edge"}
    ps, cs = max(puts), min(calls)
    pl, cl = ps - b["width"], cs + b["width"]
    for s in first:
        if base.hhmm(s["ts"]) > b["rest_until"]:
            break
        qp, qc = s.get("puts") or {}, s.get("calls") or {}
        legs = [qp.get(ps), qp.get(pl), qc.get(cs), qc.get(cl)]
        if not all(base.two_sided(q) for q in legs):
            continue
        if legs[0]["bid"] - legs[1]["ask"] + legs[2]["bid"] - legs[3]["ask"] >= b["credit"]:
            row = {"put_strike": ps, "call_strike": cs, "net_credit": b["credit"], "wing_width": b["width"],
                   "spot": float(s["underlying_price"]), "em": em}  # fmt: skip
            return {"row": row, "fill": s}
    return {"skip": "not filled"}


def box_trigger(row: dict, samples: list[dict], fill: dict, trigger: dict) -> dict | None:
    """The box condor's first trigger after its fill, by the given trigger, from the fill's spot."""
    for s in samples:
        if s["ts"] <= fill["ts"] or s.get("underlying_price") is None:
            continue
        at = base.hhmm(s["ts"])
        if trigger["from"] is not None and at < trigger["from"]:
            continue
        side = threatened(row, row["spot"], float(s["underlying_price"]), True, True, trigger["share"])
        if side:
            return {"side": side, "at": at, "sample": s}
    return None


# --------------------------------------------------------------------------- sessions to rows
def _with_fly(day, net, cost, bp, fly, rate) -> dict:
    return base.row(day, net + (fly["net"] if fly else 0.0), cost + (fly["cost"] if fly else 0.0),
                    bp + (fly["debit"] if fly else 0.0), rate, defended=bool(fly))  # fmt: skip


def overlay(run: dict, held: dict, meic, rep, rate) -> dict:
    """Each arm's walk, its defense under every overlay, and the box condor, session by session."""
    closes = run.get("closes") or {}
    days = sorted(run["stored"])
    rep.split("sessions", ["SPX"] * len(days), unit="sessions")
    every = [*(o[0] for o in overlays()), HOLD_FLY, BOX_FLY]
    arms: dict[str, list[dict]] = {n: [] for n in [*every, BOX]}
    counts = {n: {"defended": 0, "not threatened": 0, "unpriced": 0, "over the cap": 0} for n in every}
    mismatch: dict[str, list[str]] = {LIVE: [], HOLD: []}
    unsettled, box_skips = [], {}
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
            if recorded is None or abs(net - float(recorded)) > base.REPRODUCE_TOLERANCE:
                mismatch[arm].append(day)
            base_net = float(recorded if recorded is not None else net)
            base_cost = float(((run["sessions"].get(arm) or {}).get(day) or {}).get("fees") or 0.0)
            bp = base.session_bp(entries)
            first = entries[0]
            todo = overlays() if arm == LIVE else [(HOLD_FLY, "chris", JUDGED_TRIGGER, JUDGED_CAP)]
            trig_by = {t: first_trigger(first, walked[0], TRIGGERS[t]) for t in {o[2] for o in todo}}
            for name, placement, trig, cap in todo:
                got = defend(trig_by[trig], first, close, PLACEMENTS[placement], cap)
                counts[name]["defended" if got.get("fly") else got["none"]] += 1
                arms[name].append(_with_fly(day, base_net, base_cost, bp, got.get("fly"), rate))
        got = box_entry(samples)
        if "skip" in got:
            box_skips[got["skip"]] = box_skips.get(got["skip"], 0) + 1
        else:
            b = base.box_settle(got["row"], close)
            arms[BOX].append(base.row(day, b["net"], b["cost"], b["bp"], rate))
            trig = box_trigger(got["row"], samples, got["fill"], TRIGGERS[JUDGED_TRIGGER])
            d = defend(trig, got["row"], close, PLACEMENTS["chris"], JUDGED_CAP)
            counts[BOX_FLY]["defended" if d.get("fly") else d["none"]] += 1
            arms[BOX_FLY].append(_with_fly(day, b["net"], b["cost"], b["bp"], d.get("fly"), rate))
        rep.advance("sessions", key="SPX", current=day)
    return {"arms": arms, "counts": counts, "mismatch": mismatch, "unsettled": unsettled,
            "box_skips": box_skips}  # fmt: skip


# --------------------------------------------------------------------------- the verdict
def untested(counts: dict, mismatch: list[str]) -> str | None:
    """Why a judged arm cannot be judged whatever its numbers, or None."""
    if mismatch:
        return f"the walk did not reproduce live on {len(mismatch)} sessions"
    if counts.get("defended", 0) < FLY_FLOOR:
        return f"{counts.get('defended', 0)} sessions defended, under {FLY_FLOOR}"
    triggered = sum(counts.get(k, 0) for k in ("defended", "unpriced", "over the cap"))
    if triggered and counts.get("unpriced", 0) / triggered > UNPRICED_CAP:
        return f"{counts['unpriced']} of {triggered} triggered sessions had a fly that could not be priced"
    return None


def refuse_a_smoke_with_no_fly(counts: dict) -> None:
    """A smoke whose uncapped judged flies were triggered but never priced refuses: the walk cannot read
    the store's quotes, and the full run would only say "no verdict"."""
    for p in JUDGED:
        c = counts.get(arm_name(p, cap="uncapped")) or {}
        if c.get("unpriced", 0) and not c.get("defended", 0):
            raise SystemExit(f"smoke: {c['unpriced']} {p} sessions triggered and no fly could be priced")


def trades(inputs, conn, rep: core_progress.Reporter, meic=None) -> common.Fills:
    """The judged arms' observations from one run, every arm beside them, and what is reported."""
    if inputs.run is None:
        inputs.run = replay(inputs.smoke, rep)
    run = inputs.run
    rate = common.rate_reader(SPEC["rate_stale_days"])
    held = base.by_arm_day(run["ledger"])
    rows = {a: base.arm_rows(run["sessions"].get(a, {}), held.get(a, {}), rate) for a in REPLAYED}
    got = overlay(run, held, meic or Meic(), rep, rate)
    if inputs.smoke:
        refuse_a_smoke_with_no_fly(got["counts"])
    eligible, skipped = list(run["stored"]), sorted({*run["refused"], *got["unsettled"]})
    extra = {
        "coverage": {a: {"eligible": eligible, "skipped": skipped} for a in JUDGED},
        "live": rows[LIVE],
        "beside_arms": {**rows, **{k: v for k, v in got["arms"].items() if k not in JUDGED}},
        "counts": got["counts"],
        "reproduced": {"mismatch": got["mismatch"], "unsettled": got["unsettled"]},
        "box_skips": got["box_skips"],
        "refused": run["refused"],
        "run_id": run["run_id"],
        "vix_fallback_sessions": run.get("vix_fallback_sessions"),
    }
    return common.Fills(model={a: got["arms"][a] for a in JUDGED}, extra=extra)


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k not in ("coverage", "holm")}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on the judged arms by RULE and PAIRED_RULE with each one-line `why`, the
    shape the queue records a verdict from (`cherrypick.core.studyresult`), and every other arm beside."""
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
            base.judge_paired(arms[name], live, PAIRED_RULE)
            if live is not None
            else {"verdict": NO_VERDICT, "why": "no live rows to pair with"}
        )
        block["verdict"][name] = base.combine(bars, pairs[name]["verdict"])
        block["arms"][name]["why"] = base.explain(block["arms"][name]["why"], bars, pairs[name])
    doc = {"licence": common.LICENSE, "item": ITEM, **block, "paired_rule": PAIRED_RULE, "paired": pairs}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], base.report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {"reported": "never judged", **base.report(side[k]),
                **{x: y for x, y in v.items() if x in ("verdict", "why", "parts")}}
            for k, v in own["arms"].items()
        }  # fmt: skip
        bases = {**dict.fromkeys(side, live), HOLD_FLY: side.get(HOLD), BOX_FLY: side.get(BOX)}
        doc["beside_paired"] = {
            k: base.judge_paired(v, bases[k], PAIRED_RULE)["window"]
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

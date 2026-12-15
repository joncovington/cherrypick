"""Item 132: the earnings module's condor with every paper gate it can be given, from 2020.

The declaration is research/edge-hypotheses-plan.md section 132; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests (`{results}/path_requests.json`): per event the front weekly
  from the entry session through its expiry, and the back expiry on the entry session.
- `oi-plan`: write the open-interest plan (`{results}/oi_plan.json`, for `fetch-oi`): each event's
  entry session, less the name-days the store already holds.
- `study`: one run over the whole history, judged by the declared RULE, written to
  `{results}/results.json` as the kit's verdict block.

**The replay is item 31's** (`earnings_item31.Study`): the earnings module's own admission, order,
sizing and management code run over the end-of-day chains through item 31's fake broker, with item
31's study config (the deployed screen of 2026-10-30, the 0.85 x straddle expected move). Item 31's
copy sets the open-interest floor to 0 and leaves the option-volume floor and the realized-move
dispersion ceiling off. This study applies those three after item 31's admission, with the module's
thresholds and definitions:

- *Open interest:* the front expiry's open interest summed over every strike and both rights, from
  the open-interest store on the entry session, at least 2,000 (`min_combined_open_interest`). A
  name-day the store does not hold is the module's `combined_open_interest_unverified`: rejected.
- *Option volume:* the front expiry's day volume summed over every strike and both rights (item 31's
  `front_volume`), at least 500 (`min_combined_option_volume`). None is a reject, as the module's
  soft gate at `pass` makes it.
- *Dispersion:* the population standard deviation of the previous eight absolute reaction moves
  (item 31's `dispersion`, the module's definition), at most 0.25. Fewer than two earlier reports
  leaves it None, and the module does not gate on None.

The judged arm `gated` holds the events that clear all three; `base` (item 31's admission alone) and
each gate alone are reported beside it.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import statistics
import sys
import threading
import time
from datetime import date
from pathlib import Path

from cherrypick.core import progress, robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import chainsource, cli, common


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


item131 = _load("earnings_condor_delta_item131", "earnings_condor_delta_item131.py")
item31 = item131.item31

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. No design part: the earnings
#: calendar starts in 2020, so the run is read once, whole. A condor is a neutral structure: no
#: delta bar.
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 132},
    "delta": False,
    "splits": [],
}

#: Also required for a pass, beside RULE: the mean net over capital at risk above zero in both
#: time-halves (cut at `date`) and both name-halves (`robustness.name_half`).
HALVES = {"date": "2023-07-01"}

#: The paper condor's run, reported apart (never judged): its first entry through the window's end.
PAPER_WINDOW = ("2026-07-15", "2026-12-04")

#: The three gates item 31 left off, at the module's deployed values.
OI_FLOOR = 2_000
VOLUME_FLOOR = 500
DISPERSION_CEILING = 0.25
GATES = ("open_interest", "option_volume", "dispersion")

STRATEGY = "iron_condor"
#: The exit judged: item 31's `managed` (the module's take profit, stop, PEAD close and backstop, at
#: session closes). Item 31's other exits on the same entries are reported.
EXIT = "managed"

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. The open interest
#: is fetched before the smoke, so the smoke's gates read real values.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {"step": "oi-plan", "kind": "script", "args": ["oi-plan"], "output": "{results}/oi_plan.json"},
    {"step": "fetch-oi", "kind": "fetch-oi", "task_args": {"plan": "{results}/oi_plan.json", "workers": 2}},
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

#: Counts, per run: why an event never became a trade (item 31's drops and rejects).
SKIPS: dict[str, int] = {}


# --------------------------------------------------------------------------- the events and the plans
def events() -> list[dict]:
    """Item 131's events: item 31's calendar reading for the 187 names, 2020-01-22 through 2026-12-04,
    each with its front weekly, half-day entries left out."""
    return item131.events()


def back_of(e: dict) -> str | None:
    """The back expiry the module reads for the term structure (item 31's `back_expiry`)."""
    entry = date.fromisoformat(e["entry_session"])
    back = item31.back_expiry(date.fromisoformat(e["expiration"]), item31.weekly_candidates(entry))
    return back.isoformat() if back else None


def requests_for(evs: list[dict]) -> list[dict]:
    """Per event the front path (entry through expiry) and the back expiry's entry chain, each once."""
    out: dict[tuple, dict] = {}
    for e in evs:
        sym, entry, front = e["symbol"], e["entry_session"], e["expiration"]
        out.setdefault(
            (sym, front, entry), {"symbol": sym, "expiration": front, "start": entry, "through": front}
        )
        back = back_of(e)
        if back is not None:
            out.setdefault(
                (sym, back, entry), {"symbol": sym, "expiration": back, "start": entry, "through": entry}
            )
    return list(out.values())


def requests() -> list[dict]:
    return requests_for(events())


def oi_db() -> Path:
    from cherrypick.backtest import oifetch, settings

    return oifetch.db_path(settings.load(None))


def oi_plan(evs: list[dict], held: set[tuple[str, str]]) -> dict:
    """The `fetch-oi` plan, {"sessions": {session: [symbols]}}: each event's entry session not in
    `held` (the store's complete name-days)."""
    sessions: dict[str, set[str]] = {}
    for e in evs:
        key = (e["symbol"].upper(), e["entry_session"])
        if key not in held:
            sessions.setdefault(e["entry_session"], set()).add(key[0])
    return {"sessions": {d: sorted(s) for d, s in sorted(sessions.items())}}


def held_oi_days() -> set[tuple[str, str]]:
    """The name-days the open-interest store has answered: complete, or refused because the vendor has
    no data for them (asking again gets the same refusal, and a fetch of nothing but those is a failed
    step). A refusal for any other reason is asked again."""
    path = oi_db()
    if not path.exists():
        return set()
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return set(
            conn.execute(
                "SELECT symbol, session FROM oi_days "
                "WHERE status = 'complete' OR (status = 'refused' AND reason LIKE 'no_data%')"
            )
        )
    finally:
        conn.close()


def front_open_interest(conn, symbol: str, session: str, expiration: str) -> int | None:
    """The front expiry's open interest over every strike and both rights; None when the store holds
    no complete day for the name."""
    day = conn.execute(
        "SELECT status FROM oi_days WHERE symbol = ? AND session = ?", (symbol.upper(), session)
    ).fetchone()
    if not day or day[0] != "complete":
        return None
    got = conn.execute(
        "SELECT SUM(open_interest) FROM oi_contracts WHERE symbol = ? AND session = ? AND expiration = ?",
        (symbol.upper(), session, expiration),
    ).fetchone()
    return int(got[0]) if got and got[0] is not None else 0


# --------------------------------------------------------------------------- the gates and rows (pure)
def gate_failures(rec: dict) -> list[str]:
    """The gates a traded record fails, each by the module's rule (see the module docstring)."""
    out = []
    oi = rec.get("front_open_interest")
    if oi is None or oi < OI_FLOOR:
        out.append("open_interest")
    vol = rec.get("front_volume")
    if vol is None or vol < VOLUME_FLOOR:
        out.append("option_volume")
    disp = rec.get("dispersion")
    if disp is not None and disp > DISPERSION_CEILING:
        out.append("dispersion")
    return out


def row_of(rec: dict, rate) -> dict:
    """The kit's row for one traded record under the judged exit; the other exits as `readings`."""
    ex = rec["exits"][EXIT]
    entry = rec["entry_session"]
    days = max((date.fromisoformat(str(ex["session"])) - date.fromisoformat(entry)).days, 1)
    return {
        "date": entry,
        "symbol": rec["symbol"],
        "net": ex["net"],
        "bp": rec["capital_at_risk"],
        "days": days,
        "rate": rate(entry),
        "how": ex["reason"],
        "gross": ex["gross"],
        "fees": ex["entry_fees"] + ex["exit_fees"] + ex["settlement"],
        "slippage": ex["entry_slippage"] + ex["exit_slippage"],
        "paper_name": rec["symbol"] in item131.PAPER_NAMES,
        "fails": gate_failures(rec),
        "readings": {k: {"net": v["net"], "how": v["reason"]} for k, v in rec["exits"].items() if k != EXIT},
    }


def arms_of(rows: list[dict]) -> dict[str, list[dict]]:
    """`gated`, the judged arm: the rows that clear all three gates."""
    return {"gated": [r for r in rows if not r["fails"]]}


# --------------------------------------------------------------------------- the replay
class StoreChains(item31.Chains):
    """Item 31's chain reader held to the paths this study asked for: a key outside them reads as no
    chain, so no other study's paths enter the run. Each read from the store is counted on `rep`'s
    "chains" phase, so a long event is never silent."""

    def __init__(self, conn, allowed: set[tuple[str, str, str]], rep: progress.Reporter | None = None):
        super().__init__(conn)
        self.allowed, self.rep = allowed, rep

    def rows(self, symbol, session, expiration):
        key = (symbol.upper(), session.isoformat(), expiration.isoformat())
        if key not in self.allowed:
            return []
        fresh = key not in self._cache
        got = super().rows(symbol, session, expiration)
        if fresh and self.rep is not None:
            self.rep.advance("chains", current=" ".join(key))
        return got


def allowed_keys(reqs: list[dict]) -> set[tuple[str, str, str]]:
    return {
        (r["symbol"].upper(), d, r["expiration"])
        for r in reqs
        for d in item131.trading_days(r["start"], r["through"])
    }


#: How often the market-data read says it is still waiting, in seconds.
MARKET_BEAT = 30.0


def market_data(names_: list[str], rep: progress.Reporter | None = None):
    """Item 31's bars and volatility history for every name (`load_market_data`, one `IN` query per
    table): the bars give the spot, the average volume, the point-in-time dollar volume and the
    reaction moves. It runs in a worker thread while this one names the wait every `MARKET_BEAT`
    seconds, so a read of many minutes is never silent."""
    got: dict = {}

    def read() -> None:
        try:
            got["data"] = item31.load_market_data(names_, *item131.DOLT)
        except BaseException as exc:  # re-raised below, on the caller's thread
            got["error"] = exc

    worker = threading.Thread(target=read, name="item132-market-data", daemon=True)
    started = time.monotonic()
    if rep is not None:
        rep.phase("market data", total=1, unit="reads")
        rep.at("market data", f"reading Dolt bars and IV/RV for {len(names_)} names")
        rep.flush()
    worker.start()
    while worker.is_alive():
        worker.join(MARKET_BEAT)
        if worker.is_alive() and rep is not None:
            rep.at("market data", f"reading Dolt bars and IV/RV for {len(names_)} names, "
                                  f"{time.monotonic() - started:.0f} s")  # fmt: skip
            rep.flush()
    if "error" in got:
        raise got["error"]
    if rep is not None:
        rep.advance("market data", current=f"{len(names_)} names read")
    return got["data"]


def all_reports(names_: list[str]) -> dict[str, list[tuple[date, str | None]]]:
    """Every report Dolt lists for the names, from the calendar's first row: the moves the dispersion
    reads (item 31's `reaction_moves` keeps the stated timings)."""
    by: dict[str, list] = {}
    for sym, d, when in item31.dolt_all_reports(names_, *item131.DOLT):
        by.setdefault(sym, []).append((d, when))
    return by


def replay(evs: list[dict], study, oi_conn, rep: progress.Reporter) -> list[dict]:
    """Item 31's record for each event's condor; each traded one carries its front open interest."""
    out = []
    SKIPS.clear()
    rep.split("sessions", [e["symbol"] for e in evs], unit="events")
    for e in sorted(evs, key=lambda e: (e["entry_session"], e["symbol"])):
        study.chains.clear()
        rep.phase("chains", unit="chains")
        rec = study.trade(STRATEGY, e, "event")
        if rec["ok"]:
            rec["front_open_interest"] = front_open_interest(
                oi_conn, e["symbol"], e["entry_session"], rec["front_expiration"]
            )
            out.append(rec)
        else:
            why = rec["drop"] or (
                "rejected: " + ", ".join(sorted(rec["reject"])) if rec["reject"] else "not traded"
            )
            SKIPS[why] = SKIPS.get(why, 0) + 1
        rep.advance("sessions", key=e["symbol"], current=e["entry_session"])
    return out


#: The run's traded rows, every gate outcome kept, for what is reported beside the judged arm.
LAST: dict[str, list[dict]] = {"rows": []}


def trades(inputs, conn, rep: progress.Reporter) -> dict[str, list[dict]]:
    """The judged arm's rows from one run over the whole history (the smoke: the events whose entry
    chains the sample fetched)."""
    rep.phase("calendar", total=1, unit="reads")
    evs = events()
    rep.advance("calendar", current=f"{len(evs)} events")
    if inputs.smoke:
        rep.split("sample", [e["symbol"] for e in evs], unit="events")
        kept = []
        for e in evs:
            if inputs.chain(conn, e["symbol"], e["entry_session"], e["expiration"]) is not None:
                kept.append(e)
            rep.advance("sample", key=e["symbol"], current=e["entry_session"])
        evs = kept
    names_ = sorted({e["symbol"] for e in evs})
    data = market_data(names_, rep)
    rep.phase("reports", total=1, unit="reads")
    moves = {s: item31.reaction_moves(s, rows, data) for s, rows in all_reports(names_).items()}
    rep.advance("reports", current=f"{len(moves)} names")
    study = item31.Study(
        data, StoreChains(conn, allowed_keys(requests_for(evs)), rep), item31.study_config(), moves
    )
    oi_conn = sqlite3.connect(f"file:{oi_db().as_posix()}?mode=ro", uri=True)
    try:
        recs = replay(evs, study, oi_conn, rep)
    finally:
        oi_conn.close()
    rate = common.rate_reader(10)
    rows = [row_of(r, rate) for r in recs]
    LAST["rows"] = rows
    return arms_of(rows)


# --------------------------------------------------------------------------- the result
def _mean_return(rows: list[dict]) -> float | None:
    return statistics.fmean(r["net"] / r["bp"] for r in rows) if rows else None


def summary(rows: list[dict]) -> dict:
    return {"n": len(rows), "net": sum(r["net"] for r in rows), "mean_return": _mean_return(rows),
            "win_rate": (sum(r["net"] > 0 for r in rows) / len(rows)) if rows else None}  # fmt: skip


def halves(rows: list[dict]) -> dict:
    """The mean net over capital at risk in each time-half and name-half."""
    cut = HALVES["date"]
    parts = {
        "before": [r for r in rows if r["date"] < cut],
        "after": [r for r in rows if r["date"] >= cut],
        "names_0": [r for r in rows if robustness.name_half(r["symbol"]) == 0],
        "names_1": [r for r in rows if robustness.name_half(r["symbol"]) == 1],
    }
    return {k: {"n": len(v), "mean_return": _mean_return(v)} for k, v in parts.items()}


def exit_readings(rows: list[dict]) -> dict:
    """Item 31's other exits on the same entries, beside the judged one."""
    out = {EXIT: summary(rows)}
    for name in [k for k in item31.EXIT_READINGS if k != EXIT]:
        got = [(r, r["readings"][name]) for r in rows if name in r.get("readings", {})]
        out[name] = {
            "n": len(got),
            "net": sum(x["net"] for _, x in got),
            "mean_return": statistics.fmean(x["net"] / r["bp"] for r, x in got) if got else None,
        }
    return out


def report(rows: list[dict]) -> dict:
    """What is reported beside the judged arm, never judged."""
    if not rows:
        return {"n": 0}
    nets = sorted(r["net"] for r in rows)
    losses = -sum(n for n in nets if n < 0)
    years: dict[str, list[dict]] = {}
    hows: dict[str, list[dict]] = {}
    for r in rows:
        years.setdefault(r["date"][:4], []).append(r)
        hows.setdefault(r["how"], []).append(r)
    return {
        **summary(rows),
        "gross": sum(r["gross"] for r in rows),
        "fees": sum(r["fees"] for r in rows),
        "slippage": sum(r["slippage"] for r in rows),
        "worst_5pct_mean": statistics.fmean(nets[: max(1, len(nets) // 20)]),
        "worst_2pct_share_of_losses": (-sum(nets[: max(1, len(nets) // 50)]) / losses) if losses else None,
        "exits": {k: summary(v) for k, v in sorted(hows.items())},
        "exit_readings": exit_readings(rows),
        "years": {y: summary(g) for y, g in sorted(years.items())},
        "paper_names": {str(k): summary([r for r in rows if r["paper_name"] is k]) for k in (False, True)},
        "halves": halves(rows),
        "worst": [
            {"symbol": r["symbol"], "date": r["date"], "net": r["net"], "how": r["how"]}
            for r in sorted(rows, key=lambda r: r["net"])[:20]
        ],  # fmt: skip
    }


def gate_breakdown(rows: list[dict]) -> dict:
    """`base` (item 31's admission alone), all three gates (`gated`), each gate alone, and the events
    each gate turns away. Reported, never judged."""
    out = {"base": summary(rows), "gated": summary([r for r in rows if not r["fails"]])}
    for g in GATES:
        out[f"{g}_only"] = summary([r for r in rows if g not in r["fails"]])
        out[f"{g}_rejected"] = summary([r for r in rows if g in r["fails"]])
    return out


def in_window(rows: list[dict]) -> list[dict]:
    return [r for r in rows if PAPER_WINDOW[0] <= r["date"] <= PAPER_WINDOW[1]]


def paper_trades() -> list[dict]:
    """The paper ledger's closed condors (item 131's reader)."""
    return item131.paper_trades()


def beside_paper(rows: list[dict], paper: list[dict]) -> dict:
    """The admission beside the paper ledger over the paper window, by name and entry session: paper
    trades the gates admit, paper trades the gates turn away, paper trades the replay never traded,
    and gated events paper skipped, each with its count and nets. Reported, never judged."""
    mine = {(r["symbol"], r["date"]): r for r in in_window(rows)}
    gated = {k: r for k, r in mine.items() if not r["fails"]}
    by_paper = {(t["symbol"], t["date"]): t for t in paper}
    both = [(t, gated[k]) for k, t in by_paper.items() if k in gated]
    turned = [(t, mine[k]) for k, t in by_paper.items() if k in mine and k not in gated]
    absent = [t for k, t in by_paper.items() if k not in mine]
    skipped = [r for k, r in gated.items() if k not in by_paper]
    return {
        "paper": len(paper),
        "admitted_by_gates": {"n": len(both), "paper_net": sum(t["net"] for t, _ in both),
                              "backtest_net": sum(r["net"] for _, r in both)},
        "turned_away_by_gates": {"n": len(turned), "paper_net": sum(t["net"] for t, _ in turned),
                                 "backtest_net": sum(r["net"] for _, r in turned),
                                 "by_gate": {g: sum(g in r["fails"] for _, r in turned) for g in GATES}},
        "not_traded_by_replay": {"n": len(absent), "paper_net": sum(t["net"] for t in absent)},
        "gated_paper_skipped": {"n": len(skipped), "backtest_net": sum(r["net"] for r in skipped)},
    }  # fmt: skip


def result_doc(arms: dict[str, list[dict]]) -> dict:
    """The kit's verdict block judged by RULE, then the halves, then what is reported beside it."""
    doc = common.result_doc(132, RULE, arms, report)
    for arm, got in arms.items():
        h = halves(got)
        weak = [k for k, v in h.items() if not (v["mean_return"] is not None and v["mean_return"] > 0)]
        doc["arms"][arm]["halves"] = h
        if doc["arms"][arm]["verdict"] == "pass" and weak:
            doc["arms"][arm]["verdict"] = doc["verdict"][arm] = "fail"
            doc["arms"][arm]["why"] = "the bars passed but the halves did not: " + ", ".join(weak)
    rows = LAST["rows"]
    doc["gates"] = gate_breakdown(rows)
    doc["paper_window"] = {
        "base": summary(in_window(rows)),
        "gated": summary(in_window(arms.get("gated", []))),
    }
    doc["beside_paper"] = beside_paper(rows, paper_trades())
    doc["skips"] = dict(SKIPS)
    return doc


# --------------------------------------------------------------------------- the steps
def write_oi_plan(out: str | None) -> int:
    path = Path(out) if out else common.out_dir(132) / "oi_plan.json"
    plan = oi_plan(events(), held_oi_days())
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, json.dumps(plan, indent=1))
    print(json.dumps({"written": str(path), "name_days": sum(len(v) for v in plan["sessions"].values())}))
    return 0


def main(argv: list[str] | None = None) -> int:
    """`plan`, `oi-plan` and `study` (`--smoke`, `--out`); `plan` and `study` run by the kit."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["oi-plan"]:
        return write_oi_plan(argv[argv.index("--out") + 1] if "--out" in argv else None)
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 132, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())

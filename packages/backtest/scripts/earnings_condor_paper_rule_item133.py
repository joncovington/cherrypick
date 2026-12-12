"""Item 133: the earnings paper condor's own selection rule, replayed from 2020, held to paper's picks.

The declaration is research/edge-hypotheses-plan.md section 133; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: the chain-path requests, item 132's (`{results}/path_requests.json`).
- `oi-plan`: the open-interest plan (`{results}/oi_plan.json`, for `fetch-oi`).
- `study`: one run over the whole history, judged by the declared RULE once the AGREEMENT holds,
  written to `{results}/results.json` as the kit's verdict block.

**The replay is item 132's** (item 31's `Study`, the earnings module's own admission, order, sizing
and managed exit, the condor only, plus the open-interest, option-volume and dispersion gates) with
one change: item 31's own point-in-time tests (`_pit_reasons`: the at-the-money spread at most 7.5%
and the 50-session median dollar volume at least $100M) are not applied. Those were item 31's stand-in
for the liquidity verdict and are stricter than paper's screen; without them the admission is the
module's own, the rule paper runs.

**The agreement precondition (`AGREEMENT`).** Over the paper window, the replay must admit at least
`admitted_share_min` of paper's condor trades (matched by name and entry session), and at most
`skipped_share_max` of the events it admits may be ones paper did not trade. If either fails, the arm
is **no verdict**: the replay does not stand for paper's selection, and each paper trade it did not
admit is reported with the reason.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

from cherrypick.core import progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import chainsource, cli, common

_spec = importlib.util.spec_from_file_location(
    "earnings_condor_gates_item132", Path(__file__).resolve().parent / "earnings_condor_gates_item132.py"
)
item132 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(item132)
item31 = item132.item31

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run (item 132's, its own seed).
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 133},
    "delta": False,
    "splits": [],
}

#: Also required for a pass: the mean net over capital at risk above zero in both time-halves (cut at
#: `date`) and both name-halves.
HALVES = {"date": "2023-07-01"}

#: Required before any verdict: the replay's admission agrees with paper's over the paper window.
AGREEMENT = {"admitted_share_min": 0.80, "skipped_share_max": 0.25}
PAPER_WINDOW = ("2026-07-15", "2026-12-04")

ARM = "paper_rule"

#: The research-queue chain, item 132's steps (its paths and open interest are already in the stores).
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

SKIPS: dict[str, int] = {}
#: Why each event the replay did not trade was not traded, by (name, entry session).
OUTCOMES: dict[tuple[str, str], str] = {}
LAST: dict[str, list[dict]] = {"rows": []}


def events() -> list[dict]:
    return item132.events()


def requests() -> list[dict]:
    return item132.requests_for(events())


class PaperStudy(item31.Study):
    """Item 31's Study with its own point-in-time tests left off: the module's admission alone."""

    def _pit_reasons(self, symbol, session, crit) -> list[str]:
        return []


def replay(evs: list[dict], study, oi_conn, rep: progress.Reporter) -> list[dict]:
    """Item 31's record for each event's condor; each traded one carries its front open interest, and
    each event not traded its reason in `OUTCOMES`."""
    out = []
    SKIPS.clear()
    OUTCOMES.clear()
    rep.split("sessions", [e["symbol"] for e in evs], unit="events")
    for e in sorted(evs, key=lambda e: (e["entry_session"], e["symbol"])):
        study.chains.clear()
        rep.phase("chains", unit="chains")
        rec = study.trade(item132.STRATEGY, e, "event")
        if rec["ok"]:
            rec["front_open_interest"] = item132.front_open_interest(
                oi_conn, e["symbol"], e["entry_session"], rec["front_expiration"]
            )
            out.append(rec)
        else:
            reject = ", ".join(sorted(rec["reject"]))
            why = rec["drop"] or (f"rejected: {reject}" if reject else "not traded")
            SKIPS[why] = SKIPS.get(why, 0) + 1
            OUTCOMES[(e["symbol"], e["entry_session"])] = why
        rep.advance("sessions", key=e["symbol"], current=e["entry_session"])
    return out


def trades(inputs, conn, rep: progress.Reporter) -> dict[str, list[dict]]:
    """The arm's rows from one run over the whole history (the smoke: the sampled entry chains)."""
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
    data = item132.market_data(names_, rep)
    rep.phase("reports", total=1, unit="reads")
    moves = {s: item31.reaction_moves(s, rows, data) for s, rows in item132.all_reports(names_).items()}
    rep.advance("reports", current=f"{len(moves)} names")
    chains = item132.StoreChains(conn, item132.allowed_keys(requests_for_events(evs)), rep)
    study = PaperStudy(data, chains, item31.study_config(), moves)
    oi_conn = sqlite3.connect(f"file:{item132.oi_db().as_posix()}?mode=ro", uri=True)
    try:
        recs = replay(evs, study, oi_conn, rep)
    finally:
        oi_conn.close()
    rate = common.rate_reader(10)
    rows = [item132.row_of(r, rate) for r in recs]
    LAST["rows"] = rows
    return {ARM: [r for r in rows if not r["fails"]]}


def requests_for_events(evs: list[dict]) -> list[dict]:
    return item132.requests_for(evs)


# --------------------------------------------------------------------------- the agreement (pure)
def paper_in_window(paper: list[dict]) -> list[dict]:
    return [t for t in paper if PAPER_WINDOW[0] <= t["date"] <= PAPER_WINDOW[1]]


def agreement(rows: list[dict], paper: list[dict], outcomes: dict[tuple[str, str], str]) -> dict:
    """How far the replay's admission agrees with paper's over the paper window, by name and entry
    session: the share of paper's trades the replay admits (all gates cleared), the share of the
    replay's admitted events paper did not trade, whether both clear `AGREEMENT`, and each paper trade
    the replay did not admit with its reason."""
    paper = paper_in_window(paper)
    mine = {(r["symbol"], r["date"]): r for r in item132.in_window(rows)}
    admitted = {k for k, r in mine.items() if not r["fails"]}
    picked = {(t["symbol"], t["date"]) for t in paper}
    missed = []
    for k in sorted(picked - admitted):
        if k in mine:
            why = "gates: " + ", ".join(mine[k]["fails"])
        else:
            why = outcomes.get(k, "no calendar event")
        missed.append({"symbol": k[0], "date": k[1], "why": why})
    admitted_share = len(picked & admitted) / len(picked) if picked else None
    skipped_share = len(admitted - picked) / len(admitted) if admitted else None
    ok = (
        admitted_share is not None
        and skipped_share is not None
        and admitted_share >= AGREEMENT["admitted_share_min"]
        and skipped_share <= AGREEMENT["skipped_share_max"]
    )
    reasons: dict[str, int] = {}
    for x in missed:
        head = x["why"].split(":")[0] if x["why"].startswith("gates") else x["why"]
        reasons[head] = reasons.get(head, 0) + 1
    return {
        "paper": len(picked),
        "admitted": len(admitted),
        "paper_admitted": len(picked & admitted),
        "admitted_share": admitted_share,
        "skipped_share": skipped_share,
        "bar": dict(AGREEMENT),
        "holds": ok,
        "missed_by_reason": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "missed": missed,
    }


def paper_trades() -> list[dict]:
    return item132.paper_trades()


def result_doc(arms: dict[str, list[dict]]) -> dict:
    """The kit's verdict block judged by RULE, then the halves, then the agreement: an arm the
    agreement does not hold for is no verdict, whatever the bars say."""
    doc = common.result_doc(133, RULE, arms, item132.report)
    rows = LAST["rows"]
    paper = paper_trades()
    agree = agreement(rows, paper, OUTCOMES)
    for arm, got in arms.items():
        h = item132.halves(got)
        weak = [k for k, v in h.items() if not (v["mean_return"] is not None and v["mean_return"] > 0)]
        doc["arms"][arm]["halves"] = h
        if not agree["holds"]:
            doc["arms"][arm]["verdict"] = doc["verdict"][arm] = "no verdict"
            doc["arms"][arm]["why"] = (
                "the replay does not pick paper's trades: "
                f"{_pct(agree['admitted_share'])} of paper's admitted, {_pct(agree['skipped_share'])} of its "
                f"own picks skipped by paper (bars {_pct(AGREEMENT['admitted_share_min'])} and "
                f"{_pct(AGREEMENT['skipped_share_max'])})"
            )
        elif doc["arms"][arm]["verdict"] == "pass" and weak:
            doc["arms"][arm]["verdict"] = doc["verdict"][arm] = "fail"
            doc["arms"][arm]["why"] = "the bars passed but the halves did not: " + ", ".join(weak)
    doc["agreement"] = agree
    doc["gates"] = item132.gate_breakdown(rows)
    doc["paper_window"] = {"all": item132.summary(item132.in_window(rows)),
                           ARM: item132.summary(item132.in_window(arms.get(ARM, [])))}  # fmt: skip
    doc["beside_paper"] = item132.beside_paper(rows, paper_in_window(paper))
    doc["skips"] = dict(SKIPS)
    return doc


def _pct(x) -> str:
    return "none" if x is None else f"{100 * x:.0f}%"


def write_oi_plan(out: str | None) -> int:
    path = Path(out) if out else common.out_dir(133) / "oi_plan.json"
    plan = item132.oi_plan(events(), item132.held_oi_days())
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
    return common.step(args, 133, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())

"""`python -m cherrypick.earnings.trade_report [--write] [--db PATH]`

Earnings' trade-analysis report (`cherrypick.core.tradereport`), paper only. Its own entry point rather
than a `cli.py` verb, as MEIC's is: this writes `trade_report-paper.json` in the data home. The ledger is
opened read-only and never created.

Scopes: one per arm the paper loop runs (`paper_loop.managed_book`: the `strat_test:` controls, the
filtered arm and the exit arms), each read alone, never pooled. A past `advised:` twin is history and has
no scope. Every scope reads only trades entered on or after `WINDOW_START`, the last measurement boundary
that changed what a control entry or exit means (docs/measurement-boundaries.md, 2026-11-06); the twins
start later by construction. A trade counts on the session it closed.

The report is exploratory: a band is a lead, never a rule change, and it changes no verdict. A bucket that
lies wholly inside a declared entry hypothesis's skip region (`entry_hypotheses.HYPOTHESES`) reads
`forward-test`, because the hypothesis's own scoring is its verdict.

The orchestrator runs it on trading days at `paper.trade_report_at` via `paper.trade_report_argv`.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Mapping, Sequence

from cherrypick.core import tradereport as _tr

PAPER_FILE = "trade_report-paper.json"

#: The last boundary that changed what a control entry or exit means (measurement-boundaries.md).
WINDOW_START = "2026-11-06"

#: Strategies that open for a credit: their stored `entry_credit` is the premium received.
CREDIT_STRATEGIES = frozenset({"iron_condor", "iron_fly", "directional_credit_spread"})

TIMING_BUCKETS = ("before open", "after close", "after close (assumed)")

STRUCTURES = {
    "iron_condor": "An iron condor opened the session before the report, short strikes about the expected "
    "move, closed after the reaction.",
    "iron_fly": "An iron fly opened the session before the report, shorts at the money, closed after the "
    "reaction.",
    "directional_credit_spread": "A directional credit spread opened the session before the report.",
    "expected_move_butterfly": "A debit butterfly with its body at the expected move on one side, opened "
    "the session before the report.",
}

BANDS: list[dict] = [
    {"name": "IV ÷ RV", "feature": "iv_rv_ratio", "edges": [0.75, 1.0, 1.3]},
    {"name": "Move dispersion", "feature": "dispersion", "edges": [0.1, 0.2]},
    {"name": "Implied ÷ average actual move", "feature": "implied_vs_avg_actual", "edges": [0.9]},
    {"name": "Capital at risk ($)", "feature": "capital_at_risk", "edges": [500, 1500, 2500]},
    {
        "name": "Expected-move method",
        "feature": "expected_move_method",
        "categories": ["event_variance", "straddle_fallback"],
    },
    {"name": "Report timing", "feature": "timing", "categories": list(TIMING_BUCKETS)},
]

#: Buckets wholly inside a declared hypothesis's skip region, per strategy: (feature, bucket, hypothesis).
HYPOTHESIS_BUCKETS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "iron_condor": (
        ("dispersion", "0.1–0.2", "dispersion_ge_0.10"),
        ("dispersion", "≥0.2", "dispersion_ge_0.10"),
        ("capital_at_risk", "<500", "risk_lt_500"),
        ("capital_at_risk", "≥2500", "risk_ge_2500"),
    ),
    "iron_fly": (
        ("dispersion", "0.1–0.2", "dispersion_ge_0.10"),
        ("dispersion", "≥0.2", "dispersion_ge_0.10"),
        ("capital_at_risk", "<500", "risk_lt_1500"),
        ("capital_at_risk", "500–1500", "risk_lt_1500"),
    ),
}

METHOD = [
    "Each band is a lead for a declared test, never a rule change; this report changes no verdict.",
    "A bucket inside a declared entry hypothesis reads forward-test: the hypothesis's own scoring is its "
    "verdict. The cheap_options hypothesis (IV ÷ RV < 1.3 and implied ÷ average actual < 0.9) is a "
    "conjunction and matches no single bucket.",
    f"Trades entered on or after {WINDOW_START}, the last boundary that changed a control's entry or exit.",
]

FILL_AND_COST = {
    "text": [
        "Fills are modelled: entries at mid less modelled slippage, exits priced at mid.",
        "Slippage is charged as a cost in its own column, beside the broker schedule's fees and any "
        "settlement fee.",
    ],
    "caveat": "Paper fills are optimistic by an unknown amount: a wide single-name spread can fill worse "
    "than the modelled slippage around a report, and no paper fill is ever refused.",
}


def strategy_of(arm: str) -> str:
    """The strategy an arm trades: the last part of its tag."""
    return arm.rsplit(":", 1)[-1]


def is_credit(arm: str) -> bool:
    return strategy_of(arm) in CREDIT_STRATEGIES


def _rules(arm: str) -> list[str]:
    from cherrypick.earnings import exit_arm, filtered_arm

    strategy = strategy_of(arm)
    rules = [STRUCTURES.get(strategy, f"The {strategy} structure, opened the session before the report.")]
    if filtered_arm.is_arm(arm):
        names = ", ".join(filtered_arm.RULES.get(strategy, ()))
        rules.append(f"A twin of the control that skips an entry its declared hypotheses skip: {names}.")
    elif exit_arm.is_arm(arm):
        rules.append(f"A twin of the control with one more exit: {exit_arm.exit_of(arm)}.")
    rules.append("Paper only; sized to the paper capital basis.")
    return rules


def spec_for(arm: str) -> dict:
    """The generator spec for one arm."""
    strategy = strategy_of(arm)
    reasons = sorted({h.name for h in _hypotheses() if strategy in h.strategies})
    ideas = [
        {
            "feature": feature,
            "bucket": bucket,
            "status": "forward-test",
            "reason": f"inside the declared hypothesis {name}, scored by its own forward test",
        }
        for feature, bucket, name in HYPOTHESIS_BUCKETS.get(strategy, ())
        if name in reasons
    ]
    footnote = ["Paper only; never pooled with another arm."]
    if not is_credit(arm):
        footnote.append(
            "This arm opens for a debit: the loss-floored-at-credit tile and loss ÷ credit read n/r, "
            "and the history's entry and exit columns are blank; gross, each cost and net still add up."
        )
    return {
        "rules": _rules(arm),
        "method": METHOD,
        "fill_and_cost": FILL_AND_COST,
        "bands": [*BANDS, _ENDING],
        "exit_reasons": {},
        "counterfactual_multiple": 1.0 if is_credit(arm) else None,
        "idea_status": ideas,
        "footnote": footnote,
    }


_ENDING = {"name": "Ending", "feature": "ending", "outcome": True, "categories": []}


def _hypotheses():
    from cherrypick.earnings import entry_hypotheses

    return entry_hypotheses.HYPOTHESES


# --------------------------------------------------------------------------- records


def _ctx(raw) -> dict:
    try:
        return json.loads(raw or "{}") or {}
    except (TypeError, ValueError):
        return {}


def _timing(review: Mapping | None) -> str | None:
    from cherrypick.earnings import scanner

    if not review:
        return None
    timing = (review.get("timing") or "").strip()
    if timing == scanner.TIMING_BMO:
        return "before open"
    if timing == scanner.TIMING_AMC:
        return "after close (assumed)" if review.get("timing_assumed") else "after close"
    return None


def _cols(conn, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _rows_by_order(conn) -> dict[str, dict]:
    have = _cols(conn, "trades")
    want = [c for c in ("order_id", "entry_credit", "entry_context", "exit_reason") if c in have]
    if "order_id" not in want:
        return {}
    rows = conn.execute(f"SELECT {', '.join(want)} FROM trades WHERE closed_at IS NOT NULL").fetchall()
    return {r["order_id"]: dict(r) for r in rows}


def _reviews(conn) -> dict[tuple[str, str], dict]:
    """The latest entry review per (scan date, symbol)."""
    have = _cols(conn, "entry_reviews")
    if not {"scan_date", "symbol", "timing"} <= have:
        return {}
    assumed = "timing_assumed" if "timing_assumed" in have else "NULL AS timing_assumed"
    rows = conn.execute(
        f"SELECT scan_date, symbol, timing, {assumed} FROM entry_reviews ORDER BY id"
    ).fetchall()
    return {(r["scan_date"], r["symbol"]): dict(r) for r in rows}


def records(conn) -> list[dict]:
    """Every closed trade as core's earnings closed record plus `label`, `outcome`, `features` and, for a
    credit, `entry_credit` in whole-position dollars."""
    from cherrypick.core import ledgers

    raw = ledgers.READERS["earnings"](conn, None, None)
    rows = _rows_by_order(conn)
    reviews = _reviews(conn)
    out = []
    for r in raw:
        row = rows.get(r.get("position_id")) or {}
        ctx = _ctx(row.get("entry_context"))
        entry = r.get("entry_session")
        r = dict(r)
        stored = row.get("entry_credit")
        r["entry_credit"] = round(stored * 100, 2) if (stored is not None and stored > 0) else None
        r["label"] = f"{r.get('symbol')} {str(entry or '')[5:]}".strip()
        r["outcome"] = row.get("exit_reason")
        r["features"] = {
            "iv_rv_ratio": ctx.get("iv_rv_ratio"),
            "dispersion": ctx.get("dispersion"),
            "implied_vs_avg_actual": ctx.get("implied_vs_avg_actual"),
            "capital_at_risk": r.get("capital"),
            "expected_move_method": ctx.get("expected_move_method"),
            "timing": _timing(reviews.get((entry, r.get("symbol")))),
            "ending": row.get("exit_reason"),
        }
        out.append(r)
    return out


# --------------------------------------------------------------------------- scopes


def scopes(recs: Sequence[Mapping]) -> list[tuple[dict, list]]:
    from cherrypick.earnings import paper_loop

    inside = [
        r
        for r in recs
        if paper_loop.managed_book(r.get("arm")) and str(r.get("entry_session") or "") >= WINDOW_START
    ]
    out = []
    for arm in sorted({r["arm"] for r in inside}):
        mine = [r for r in inside if r["arm"] == arm]
        as_of = max(str(r.get("session")) for r in mine)
        out.append(({"mode": "paper", "name": arm, "arm": arm, "as_of": as_of, "start": WINDOW_START}, mine))
    return out


def build(conn) -> dict:
    """The whole document: `{"mode": "paper", "as_of", "scopes": [report, ...]}`."""
    conn.row_factory = sqlite3.Row
    reports = []
    scoped = scopes(records(conn))
    for scope, rs in scoped:
        spec = spec_for(scope["arm"])
        endings = sorted({str(r["outcome"]) for r in rs if r.get("outcome")})
        spec["bands"] = [*BANDS, dict(_ENDING, categories=endings or ["not recorded"])]
        reports.append(_tr.build(rs, spec, scope=scope))
    as_of = max((s.get("as_of") or "" for s, _ in scoped), default="") or None
    return {"mode": "paper", "as_of": as_of, "scopes": reports}


# --------------------------------------------------------------------------- entry point


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="earnings trade-report", description=__doc__.splitlines()[2])
    ap.add_argument("--db", help="ledger path; default the paper ledger")
    ap.add_argument("--write", action="store_true", help="write the file in the data home")
    return ap


def run(db: str | None, write: bool) -> tuple[int, dict]:
    from pathlib import Path

    from cherrypick.core import jsonio

    from cherrypick.earnings import paths

    path = db or str(paths.paper_db_path())
    if not Path(path).exists():
        return 0, {"ok": True, "mode": "paper", "skipped": f"no ledger at {path}"}
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            doc = build(conn)
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        return 2, {"ok": False, "mode": "paper", "error": f"cannot read {path}: {exc}"}
    if not write:
        return 0, doc
    target = paths.data_dir() / PAPER_FILE
    jsonio.write_json_atomic(target, doc)
    return 0, {"ok": True, "mode": "paper", "written": str(target), "scopes": len(doc["scopes"])}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    code, out = run(args.db, args.write)
    print(_tr.dumps(out) if (code == 0 and not args.write and "scopes" in out) else json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())

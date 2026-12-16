"""`python -m cherrypick.meic.trade_report [--live] [--write [--both]] [--db PATH]`

MEIC's trade-analysis report (`cherrypick.core.tradereport`), paper or live, never both in one file. Its
own entry point rather than a `cli.py` verb, as `regime_cuts.py` is: `cli.py` is pinned to write nothing,
and this writes `trade_report-paper.json` or `trade_report-live.json` in the data home. Both ledgers are
opened read-only.

Scopes:
- paper: `arms`, every arm of the current era but the set-apart groups (`control`, `advised:*`), and one
  scope per arm read alone from its own window (`core.analysis.windows`), the set-apart arms included.
- live: one scope per arm that took the trade (`live_arm`) and symbol. No pooled scope. The stored `arm`
  stays the account, which the live kill check reads; this read names the arm through
  `ledgers.by_arm_that_took_it`.

The orchestrator runs it on trading days at `paper.trade_report_at` via `paper.trade_report_argv`.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from cherrypick.core import tradereport as _tr

CONTROL_ARM = "control"
ADVISED_PREFIX = "advised:"

PAPER_FILE = "trade_report-paper.json"
LIVE_FILE = "trade_report-live.json"
POOLED = "arms"
#: A live close whose arm was never recorded (no `live_arm`): its own scope under this name, never the account's.
NO_ARM = "arm not recorded"

SPEC: dict = {
    "rules": [
        "Many 0DTE iron condors a session, one at each entry time the arm allows, on cash-settled or "
        "physically settled index products.",
        "Each side carries its own stop: a stopped side is bought back and the other side rides on.",
        "Each arm sets its own delta target, wing widths, credit floor and entry window; the arm's "
        "configuration is in the Arms tab.",
        "Sides not stopped expire at the close, or are closed before the bell where the product settles "
        "physically.",
    ],
    "bands": [
        {
            "name": "Entry time (ET)",
            "feature": "entry_slot",
            "categories": [f"{h:02d}:{m:02d}" for h in range(9, 16) for m in (0, 30) if (h, m) >= (9, 30)],
        },
        {
            "name": "VIX band (prior close)",
            "feature": "vix_band",
            "categories": ["low", "elevated", "high", "crisis", "no prior close"],
        },
        {"name": "Net credit ($)", "feature": "net_credit", "edges": [50, 100, 200, 400]},
        {"name": "Wing width", "feature": "wing_width", "edges": [5, 10, 25]},
        {"name": "Credit ÷ width", "feature": "credit_over_width", "edges": [0.1, 0.15, 0.2, 0.3]},
        {
            "name": "Side stopped",
            "feature": "side_stopped",
            "outcome": True,
            "categories": ["none", "put", "call", "both"],
        },
        {
            "name": "Ending",
            "feature": "ending",
            "outcome": True,
            "categories": ["stopped", "expired_otm", "expired_itm", "expired_unknown", "force_closed"],
        },
        {"name": "Short delta at entry", "feature": "short_delta", "edges": [0.05, 0.1, 0.15, 0.2]},
        {"name": "GEX at entry", "feature": "gex_sign", "categories": ["positive", "negative"]},
        {"name": "Weekday", "feature": "weekday", "categories": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
    ],
    "exit_reasons": {},
    "counterfactual_multiple": 1.0,
    "idea_status": [],
}

#: The fill and cost model, per mode: paper's fills are modelled, live's are the broker's.
FILL_AND_COST: dict[str, dict] = {
    "paper": {
        "text": [
            "Fills at mid less slippage_frac_of_spread (0.125) of each vertical's bid-ask on every open and "
            "close; the slippage is inside the gross, shown as a measure.",
            "Fees are the broker schedule's per-contract open and close fees, modelled.",
        ],
        "caveat": "Paper fills are optimistic by an unknown amount: a stop can fill worse than the modelled "
        "slippage in a fast market, and no paper fill is ever refused.",
    },
    "live": {
        "text": [
            "Fills are the broker's own; the gross is the ledger's from those fills.",
            "Fees are the broker's once the nightly fee reconcile has run; until then a close missing its "
            "recorded fee carries the schedule's, flagged est. fee and counted in the footnote.",
        ],
        "caveat": "Live is one arm on one symbol at a time: a small sample, and a fee filled from the schedule "
        "is an estimate until the broker's lines replace it.",
    },
}

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def set_apart_group(arm: str) -> str | None:
    """`control` or `advised` for an arm a pooled MEIC figure leaves out, else None. The review's
    `meic_set_apart_group` and the console's `meicSetApartGroup` are the same rule."""
    if arm == CONTROL_ARM:
        return "control"
    if arm.startswith(ADVISED_PREFIX):
        return "advised"
    return None


# --------------------------------------------------------------------------- features


def _vix_band(vix: float | None) -> str:
    from cherrypick.core import volindex

    if vix is None:
        return "no prior close"
    for name, top in volindex.MEIC_BANDS:
        if vix <= top:
            return name
    return volindex.MEIC_BANDS[-1][0]


def _slot(entry_time) -> str | None:
    text = str(entry_time or "")
    try:
        hour, minute = int(text[11:13]), int(text[14:16])
    except ValueError:
        return None
    return f"{hour:02d}:{30 if minute >= 30 else 0:02d}"


def _side_stopped(put_stop, call_stop) -> str:
    put, call = put_stop is not None, call_stop is not None
    return {(False, False): "none", (True, False): "put", (False, True): "call", (True, True): "both"}[
        (put, call)
    ]


def features(row: Mapping, vix_prior: float | None) -> dict:
    """One condor's band features from its `ic_trades` row and the prior session's VIX close."""
    from datetime import date

    from cherrypick.meic import analytics

    mult = row.get("dollar_multiplier") or 100.0
    qty = row.get("quantity") or 1
    credit, width = row.get("net_credit"), row.get("wing_width")
    deltas = [
        abs(d) for d in (row.get("put_delta_at_entry"), row.get("call_delta_at_entry")) if d is not None
    ]
    gex = row.get("gex_positive_at_entry")
    try:
        weekday = _WEEKDAYS[date.fromisoformat(str(row.get("trade_date"))[:10]).weekday()]
    except ValueError:
        weekday = None
    return {
        "entry_slot": _slot(row.get("entry_time")),
        "vix_band": _vix_band(vix_prior),
        "net_credit": None if credit is None else round(credit * mult * qty, 2),
        "wing_width": width,
        "credit_over_width": round(credit / width, 4) if (credit is not None and width) else None,
        "side_stopped": _side_stopped(row.get("put_stop_cost"), row.get("call_stop_cost")),
        "ending": analytics.expired_detail(dict(row)),
        "short_delta": round(max(deltas), 4) if deltas else None,
        "gex_sign": None if gex is None else ("positive" if gex else "negative"),
        "weekday": weekday,
    }


_FEATURE_COLUMNS = (
    "ic_order_id",
    "trade_date",
    "entry_time",
    "symbol",
    "net_credit",
    "wing_width",
    "quantity",
    "dollar_multiplier",
    "put_delta_at_entry",
    "call_delta_at_entry",
    "gex_positive_at_entry",
    "status",
    "put_stop_cost",
    "call_stop_cost",
    "put_settle_value",
    "call_settle_value",
    "era",
)


def _rows_by_order(conn: sqlite3.Connection) -> dict[str, dict]:
    have = {r[1] for r in conn.execute("PRAGMA table_info(ic_trades)")}
    cols = [c for c in _FEATURE_COLUMNS if c in have]
    rows = conn.execute(f"SELECT {', '.join(cols)} FROM ic_trades WHERE exit_time IS NOT NULL").fetchall()
    return {r["ic_order_id"]: dict(r) for r in rows}


def records(conn: sqlite3.Connection, vix: Mapping[str, float] | None = None) -> list[dict]:
    """Every closed condor as a `core.ledgers` closed record (under the arm that took it), with `label`,
    `era` and `features`."""
    from cherrypick.core import ledgers, volindex

    vix = dict(vix) if vix is not None else volindex.closes("VIX")
    raw = ledgers.by_arm_that_took_it(ledgers.READERS["meic_ic"](conn, None, None))
    rows = _rows_by_order(conn)
    priors: dict[str, list[float]] = {}
    out = []
    for r in raw:
        row = rows.get(r.get("position_id")) or {}
        day = str(r.get("session"))
        if day not in priors:
            priors[day] = volindex.before(vix, day, 1)
        prior = priors[day]
        slot = _slot(r.get("entry_time"))
        r = dict(r)
        r["era"] = row.get("era")
        r["label"] = f"{r.get('symbol')} {str(r.get('session'))[5:]} {slot or ''}".strip()
        r["features"] = features(row, prior[-1] if prior else None) if row else {}
        out.append(r)
    return out


# --------------------------------------------------------------------------- scopes


def _arm_starts(conn, arms: Sequence[str], as_of: str | None) -> dict[str, dict]:
    from cherrypick.core.analysis import windows

    breaks, schema = windows.read_breaks(conn)
    return windows.arm_windows(breaks, schema, arms, as_of, None)


def paper_scopes(conn, recs: Sequence[Mapping], era: str) -> list[tuple[dict, list]]:
    current = [r for r in recs if r.get("era") == era]
    as_of = max((str(r.get("session")) for r in current), default=None)
    arms = sorted({r["arm"] for r in current})
    pooled = [r for r in current if set_apart_group(r["arm"]) is None]
    set_apart = sorted({r["arm"] for r in current if set_apart_group(r["arm"])})
    out = [({"mode": "paper", "name": POOLED, "era": era, "as_of": as_of, "set_apart": set_apart}, pooled)]
    starts = _arm_starts(conn, arms, as_of)
    for arm in arms:
        win = starts.get(arm) or {}
        start = win.get("start")
        mine = [r for r in current if r["arm"] == arm and (start is None or str(r.get("session")) >= start)]
        if not mine:
            continue
        scope = {
            "mode": "paper",
            "name": arm,
            "arm": arm,
            "era": era,
            "as_of": as_of,
            "start": start,
            "window_reason": win.get("reason"),
        }
        out.append((scope, mine))
    return out


def live_scopes(recs: Sequence[Mapping], era: str) -> list[tuple[dict, list]]:
    groups: dict[tuple[str, str], list] = {}
    for r in recs:
        if r.get("era") != era:
            continue
        arm = r["arm"] if r.get("live_arm") else NO_ARM
        groups.setdefault((arm, str(r.get("symbol"))), []).append(r)
    out = []
    for (arm, symbol), rs in sorted(groups.items()):
        as_of = max((str(r.get("session")) for r in rs), default=None)
        out.append(
            (
                {
                    "mode": "live",
                    "name": f"{arm} · {symbol}",
                    "arm": arm,
                    "symbol": symbol,
                    "era": era,
                    "as_of": as_of,
                },
                rs,
            )
        )
    return out


def build(conn, *, live: bool, era: str | None = None, vix: Mapping[str, float] | None = None) -> dict:
    """The whole document for one mode: `{"mode", "as_of", "scopes": [report, ...]}`."""
    from cherrypick.meic import analytics

    conn.row_factory = sqlite3.Row
    recs = records(conn, vix)
    era = era or analytics.CURRENT_ERA
    scoped = live_scopes(recs, era) if live else paper_scopes(conn, recs, era)
    reports = []
    for scope, rs in scoped:
        spec = dict(SPEC, fill_and_cost=FILL_AND_COST["live" if live else "paper"])
        notes = []
        if scope.get("set_apart"):
            notes.append("Set apart from this pooled scope: " + ", ".join(scope["set_apart"]) + ".")
        if not live:
            notes.append(
                f"Paper, era {scope['era']}; a measurement break inside it is listed in the Arms tab."
            )
        else:
            notes.append(f"Live, era {era}, one arm and one symbol; never pooled with paper or another arm.")
        spec["footnote"] = notes
        reports.append(_tr.build(rs, spec, scope=scope))
    as_of = max((s.get("as_of") or "" for s, _ in scoped), default="") or None
    return {"mode": "live" if live else "paper", "as_of": as_of, "scopes": reports}


# --------------------------------------------------------------------------- entry point


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="meic trade-report", description=__doc__.splitlines()[2])
    ap.add_argument("--live", action="store_true", help="read the live ledger (default: paper)")
    ap.add_argument("--db", help="ledger path; default the mode's own ledger")
    ap.add_argument("--era", help="paper era; default the current era")
    ap.add_argument("--write", action="store_true", help="write the mode's file in the data home")
    ap.add_argument(
        "--both", action="store_true", help="with --write: paper, then live, each to its own file"
    )
    return ap


def _one(live: bool, db: str | None, era: str | None, write: bool) -> tuple[int, dict]:
    from cherrypick.core import jsonio

    from cherrypick.meic import paths

    path = db or str(paths.live_db_path() if live else paths.paper_db_path())
    if db is None and not Path(path).exists():
        # A paper-only install has no live ledger: nothing to report, and nothing failed.
        return 0, {"ok": True, "mode": "live" if live else "paper", "skipped": f"no ledger at {path}"}
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            doc = build(conn, live=live, era=era)
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        return 2, {"ok": False, "mode": "live" if live else "paper", "error": f"cannot read {path}: {exc}"}
    if not write:
        return 0, doc
    target = paths.data_dir() / (LIVE_FILE if live else PAPER_FILE)
    jsonio.write_json_atomic(target, doc)
    return 0, {"ok": True, "mode": doc["mode"], "written": str(target), "scopes": len(doc["scopes"])}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.both:
        if not args.write or args.db or args.live:
            print(
                json.dumps({"ok": False, "error": "--both needs --write, and takes neither --db nor --live"})
            )
            return 2
        results = [_one(live, None, args.era, True) for live in (False, True)]
        print(json.dumps([r for _, r in results]))
        return max(code for code, _ in results)
    code, out = _one(args.live, args.db, args.era, args.write)
    print(_tr.dumps(out) if (code == 0 and not args.write) else json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())

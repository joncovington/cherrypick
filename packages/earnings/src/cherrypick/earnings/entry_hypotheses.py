"""Declared entry hypotheses, scored forward over the strat_test books.

Each hypothesis says which of a strategy's entries a proposed gate would have skipped. It is a pure
predicate over one control trade's recorded entry context, so it needs no new arm: the control holds
every trade the gate would have kept. The 2026 Q3 season review proposed them, choosing each threshold
on the trades it was reviewing. So rows opened before a hypothesis's declaration date are returned as
`design` and never reach its pass rule. Only rows opened on or after it are `forward`.

- A trade whose covariate is missing is `unscored`: never kept, never skipped. Kept, skipped and
  unscored partition the arm.
- Only `strat_test:<strategy>` rows are read; history books are never scored.
- Each group is also split by `entry_context.expected_move_method`, so a fallback row is visible.
- The verdict is `pending` until the forward rows hold `SAMPLE_EVENTS` events (a symbol on a session).
  Then it is `pass` when the skipped group's net is negative **and** the kept group's net over capital
  at risk beats the whole arm's, else `fail`. A pass proposes a gate, which is its own declared
  boundary; this module changes no entry.

The front-expiry question is not a hypothesis: `dte_cross_tab` gives counts and net by
`front_expiration_days`, entry weekday and `hold_days`, with no pass rule, because the review could not
tell it apart from which names happened to report in which weeks.

Read-only: no broker, no Dolt, writes nothing.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from cherrypick.earnings.verdict import net_of, session_of

SAMPLE_EVENTS = 70
DECLARED = "2026-12-16"
STRATEGIES = ("iron_condor", "iron_fly")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True)
class Hypothesis:
    name: str
    strategies: tuple[str, ...]
    declared: str
    rule: str
    # The trade's skip decision: True skip, False keep, None unscored (a covariate is missing).
    skips: Callable[[dict], bool | None]


def _ctx(t: dict) -> dict:
    try:
        return json.loads(t.get("entry_context") or "{}") or {}
    except (TypeError, ValueError):
        return {}


def _num(v) -> float | None:
    return None if v is None else float(v)


def _dispersion(t: dict) -> bool | None:
    d = _num(_ctx(t).get("dispersion"))
    return None if d is None else d >= 0.10


def _cheap_options(t: dict) -> bool | None:
    c = _ctx(t)
    ivrv, ratio = _num(c.get("iv_rv_ratio")), _num(c.get("implied_vs_avg_actual"))
    if ivrv is None or ratio is None:
        return None
    return ivrv < 1.3 and ratio < 0.9


def _risk(test: Callable[[float], bool]) -> Callable[[dict], bool | None]:
    def skips(t: dict) -> bool | None:
        r = _num(t.get("capital_at_risk"))
        return None if r is None else test(r)

    return skips


HYPOTHESES: tuple[Hypothesis, ...] = (
    Hypothesis(
        "dispersion_ge_0.10",
        ("iron_condor", "iron_fly"),
        DECLARED,
        "skip historical move dispersion >= 0.10",
        _dispersion,
    ),
    Hypothesis(
        "cheap_options",
        ("iron_condor",),
        DECLARED,
        "skip IV/RV < 1.3 and implied / average actual move < 0.9",
        _cheap_options,
    ),
    Hypothesis(
        "risk_ge_2500", ("iron_condor",), DECLARED, "skip capital at risk >= 2500", _risk(lambda r: r >= 2500)
    ),
    Hypothesis(
        "risk_lt_500", ("iron_condor",), DECLARED, "skip capital at risk < 500", _risk(lambda r: r < 500)
    ),
    Hypothesis(
        "risk_lt_1500", ("iron_fly",), DECLARED, "skip capital at risk < 1500", _risk(lambda r: r < 1500)
    ),
)


def _net(t: dict) -> float:
    return net_of(t) - float(t.get("settlement_fees") or 0.0)


def _group(rows: list[dict]) -> dict:
    by_method: dict[str, int] = {}
    for t in rows:
        m = _ctx(t).get("expected_move_method") or "unrecorded"
        by_method[m] = by_method.get(m, 0) + 1
    return {
        "n": len(rows),
        "net": round(sum(_net(t) for t in rows), 2),
        "capital_at_risk": round(sum(float(t.get("capital_at_risk") or 0.0) for t in rows), 2),
    }, by_method


def _split(rows: list[dict], h: Hypothesis) -> dict:
    groups: dict[str, list[dict]] = {"kept": [], "skipped": [], "unscored": []}
    for t in rows:
        s = h.skips(t)
        groups["unscored" if s is None else "skipped" if s else "kept"].append(t)
    out: dict = {}
    by_method: dict[str, dict] = {}
    for k, g in groups.items():
        out[k], methods = _group(g)
        for m, n in methods.items():
            by_method.setdefault(m, {"kept": 0, "skipped": 0, "unscored": 0})[k] = n
    out["by_method"] = by_method
    return out


def _ror(g: dict) -> float | None:
    return g["net"] / g["capital_at_risk"] if g["capital_at_risk"] else None


def _verdict(forward_rows: list[dict], split: dict) -> dict:
    events = len({(t.get("symbol"), session_of(t.get("opened_at"))) for t in forward_rows})
    if events < SAMPLE_EVENTS:
        return {"status": "pending", "events": events, "needed": SAMPLE_EVENTS}
    arm, _ = _group(forward_rows)
    kept_ror, arm_ror = _ror(split["kept"]), _ror(arm)
    ok = split["skipped"]["net"] < 0 and kept_ror is not None and arm_ror is not None and kept_ror > arm_ror
    return {
        "status": "pass" if ok else "fail",
        "events": events,
        "kept_ror": kept_ror,
        "arm_ror": arm_ror,
        "skipped_net": split["skipped"]["net"],
    }


def dte_cross_tab(rows: list[dict]) -> list[dict]:
    cells: dict[tuple, list[float]] = {}
    for t in rows:
        session = session_of(t.get("opened_at"))
        weekday = WEEKDAYS[date.fromisoformat(session).weekday()] if session else None
        key = (_ctx(t).get("front_expiration_days"), weekday, t.get("hold_days"))
        cells.setdefault(key, []).append(_net(t))
    return [
        {
            "front_expiration_days": k[0],
            "weekday": k[1],
            "hold_days": k[2],
            "n": len(v),
            "net": round(sum(v), 2),
        }
        for k, v in sorted(cells.items(), key=lambda kv: tuple("" if x is None else str(x) for x in kv[0]))
    ]


def score(conn: sqlite3.Connection, strategy: str) -> dict:
    """Every hypothesis declared for `strategy`, scored over its strat_test book (module docstring)."""
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM trades WHERE arm = ? AND status = 'closed' ORDER BY opened_at",
            (f"strat_test:{strategy}",),
        )
    ]
    out: dict = {}
    for h in HYPOTHESES:
        if strategy not in h.strategies:
            continue
        design = [t for t in rows if (session_of(t.get("opened_at")) or "") < h.declared]
        forward = [t for t in rows if (session_of(t.get("opened_at")) or "") >= h.declared]
        fwd = _split(forward, h)
        out[h.name] = {
            "rule": h.rule,
            "declared": h.declared,
            "design": _split(design, h),
            "forward": fwd,
            "verdict": _verdict(forward, fwd),
        }
    return {
        "strategy": strategy,
        "sample_events": SAMPLE_EVENTS,
        "hypotheses": out,
        "dte_cross_tab": dte_cross_tab(rows),
    }


def main(argv=None) -> int:
    """`python -m cherrypick.earnings.entry_hypotheses [--strategy iron_condor] [--db PATH]`

    Opens the ledger read-only before anything else, so a missing path raises and creates nothing.
    """
    import argparse

    from cherrypick.earnings import paths as _paths

    ap = argparse.ArgumentParser(prog="entry-hypotheses", description="score the declared entry hypotheses")
    ap.add_argument("--strategy", choices=STRATEGIES)
    ap.add_argument("--db", help="paper ledger path")
    args = ap.parse_args(argv)

    path = args.db or str(_paths.data_path("paper_trades.db"))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        out = [score(conn, s) for s in ([args.strategy] if args.strategy else STRATEGIES)]
    finally:
        conn.close()
    print(json.dumps({"ok": True, "results": out}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

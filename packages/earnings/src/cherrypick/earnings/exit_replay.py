"""Why a control trade that crossed its profit target did not close there.

`trades.max_unrealized_pnl` moves on every usable mark, the entry session's and those before the
execution window included, and `usable` means priced, not executable. So a high peak on a loser says
nothing on its own: the target may have been reached only where no rule could act, or reached and
held back by the execution gate, or outranked by another exit on the same mark.

`missed_targets` lists each closed strat_test trade of a strategy that has a usable mark at or above
its own profit target and did not close as `profit_target`, and gives its first crossing exactly one
class:

- `entry_session`: the mark is in the session the trade opened in (nothing but the expiry close and
  the pin guard acts there);
- `before_exec_window`: the mark is before the policy's `exec_window_start`;
- the recorded `gate` of the `profit_target` event decided on that mark, verbatim (`ungated` when the
  event carries none);
- `outranked`: another reason was decided on that mark;
- `no_event`: nothing was decided on it.

Beside the raw `max_unrealized_pnl` it reports the highest executable mark (usable, after the entry
session, at or after the window) as a share of the credit, banded against the arming level (half the
target) and the target. Trades held past the session cap are listed with the gates on their
`max_hold` events. Counts are grouped by the interval between measurement breaks a trade opened in,
and no count spans a break. Every loser's executable peak is banded too, crossed or not
(`loser_peaks_by_interval`): that is what a trailing exit could have acted on.

Read-only, pure over a connection: no broker, no Dolt, writes nothing.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime

from cherrypick.earnings import management as _management
from cherrypick.earnings import scanner as _scanner
from cherrypick.earnings.verdict import ET, net_of, session_of

STRATEGIES = ("iron_condor", "iron_fly")


def target_pct(strategy: str, config: dict) -> float:
    """The strategy's configured profit target as a share of credit, the value its exit reads."""
    cfg = (config.get("strategies") or {}).get(strategy) or {}
    return float(cfg.get("profit_target_pct", _scanner.CREDIT_EXIT_DEFAULTS["profit_target_pct"]))


def interval_of(session: str | None, breaks: list[str]) -> str:
    """The measurement-break interval a session falls in: `from <latest break on or before it>`, or
    `before <first break>`."""
    if not breaks:
        return "all"
    latest = None
    for b in breaks:
        if session is not None and b <= session:
            latest = b
    return f"from {latest}" if latest is not None else f"before {breaks[0]}"


def _share(credit: float, debit: float) -> float:
    return (credit - debit) / credit


def _band(share: float, pct: float) -> str:
    if share >= pct:
        return "at_or_above_target"
    if share >= pct / 2:
        return "arming_to_target"
    return "below_arming"


def _executable(mark: sqlite3.Row, entry_session: str | None, window) -> bool:
    if mark["session_date"] == entry_session:
        return False
    return datetime.fromtimestamp(float(mark["marked_at"]), ET).time() >= window


def _classify(conn, mark: sqlite3.Row, entry_session: str | None, window) -> str:
    if mark["session_date"] == entry_session:
        return "entry_session"
    if datetime.fromtimestamp(float(mark["marked_at"]), ET).time() < window:
        return "before_exec_window"
    events = conn.execute(
        "SELECT reason, gate FROM management_events WHERE mark_id = ? ORDER BY id", (mark["id"],)
    ).fetchall()
    for e in events:
        if e["reason"] == "profit_target":
            return e["gate"] or "ungated"
    return "outranked" if events else "no_event"


def missed_targets(conn: sqlite3.Connection, strategy: str, config: dict) -> dict:
    """The model described in the module docstring, for one strategy's strat_test book."""
    pct = target_pct(strategy, config)
    policy = _management.policy_for(strategy, config)
    window = _management.exec_window_start(policy)
    cap = int(policy["hold_winners_max_days"])
    breaks = sorted({r[0] for r in conn.execute("SELECT break_date FROM measurement_breaks")})
    trades = conn.execute(
        "SELECT * FROM trades WHERE arm = ? AND status = 'closed' ORDER BY opened_at",
        (f"strat_test:{strategy}",),
    ).fetchall()

    listed, overheld = [], []
    losers: dict[str, Counter] = {}
    by_interval: dict[str, dict] = {}
    for t in trades:
        entry_session = session_of(t["opened_at"])
        interval = interval_of(entry_session, breaks)
        if t["hold_days"] is not None and int(t["hold_days"]) > cap:
            gates = Counter(
                e["gate"] or "ungated"
                for e in conn.execute(
                    "SELECT gate FROM management_events WHERE order_id = ? AND reason = 'max_hold'",
                    (t["order_id"],),
                )
            )
            overheld.append(
                {
                    "order_id": t["order_id"],
                    "symbol": t["symbol"],
                    "opened": entry_session,
                    "interval": interval,
                    "hold_days": t["hold_days"],
                    "exit_reason": t["exit_reason"],
                    "max_hold_gates": dict(gates),
                }
            )
        if t["exit_reason"] == "profit_target" or not t["entry_credit"]:
            continue
        credit = abs(float(t["entry_credit"]))
        marks = conn.execute(
            "SELECT * FROM position_marks WHERE order_id = ? AND usable = 1 AND exit_debit IS NOT NULL"
            " ORDER BY marked_at",
            (t["order_id"],),
        ).fetchall()
        executable = [m for m in marks if _executable(m, entry_session, window)]
        peak = None
        if executable:
            best = min(executable, key=lambda m: float(m["exit_debit"]))
            share = _share(credit, float(best["exit_debit"]))
            peak = {
                "share_of_credit": round(share, 4),
                "band": _band(share, pct),
                "session": best["session_date"],
            }
        if net_of(dict(t)) < 0:
            # Every loser's executable peak, crossed or not: a trailing exit can only act on a loser
            # that sat between the arming level and the target on a mark a rule could act on.
            bands = losers.setdefault(interval, Counter())
            bands[peak["band"] if peak else "no_executable_mark"] += 1
        crossing = next((m for m in marks if _share(credit, float(m["exit_debit"])) >= pct), None)
        if crossing is None:
            continue
        cls = _classify(conn, crossing, entry_session, window)
        listed.append(
            {
                "order_id": t["order_id"],
                "symbol": t["symbol"],
                "opened": entry_session,
                "interval": interval,
                "exit_reason": t["exit_reason"],
                "hold_days": t["hold_days"],
                "max_unrealized_pnl": t["max_unrealized_pnl"],
                "first_crossing": {
                    "class": cls,
                    "session": crossing["session_date"],
                    "share_of_credit": round(_share(credit, float(crossing["exit_debit"])), 4),
                },
                "executable_peak": peak,
            }
        )
        bucket = by_interval.setdefault(interval, {"classes": Counter(), "peak_bands": Counter()})
        bucket["classes"][cls] += 1
        bucket["peak_bands"][peak["band"] if peak else "no_executable_mark"] += 1

    return {
        "strategy": strategy,
        "profit_target_pct": pct,
        "arming_pct": pct / 2,
        "hold_winners_max_days": cap,
        "trades": listed,
        "overheld": overheld,
        "by_interval": {k: {kk: dict(vv) for kk, vv in v.items()} for k, v in by_interval.items()},
        "loser_peaks_by_interval": {k: dict(v) for k, v in losers.items()},
    }


def main(argv=None) -> int:
    """`python -m cherrypick.earnings.exit_replay missed-targets --strategy iron_condor [--db PATH]`

    Opens the ledger read-only before anything else, so a missing path raises and creates nothing.
    """
    import argparse

    from cherrypick.earnings import paths as _paths

    ap = argparse.ArgumentParser(prog="exit-replay", description="why a crossed profit target did not close")
    sub = ap.add_subparsers(dest="verb", required=True)
    mt = sub.add_parser("missed-targets")
    mt.add_argument("--strategy", choices=STRATEGIES, required=True)
    mt.add_argument("--db", help="paper ledger path")
    args = ap.parse_args(argv)

    path = args.db or str(_paths.data_path("paper_trades.db"))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        out = missed_targets(conn, args.strategy, _scanner._load_config())
    finally:
        conn.close()
    print(json.dumps({"ok": True, **out}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

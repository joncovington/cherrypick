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

`derive` replays a named exit policy tick by tick over a control trade's executable marks: the first
mark where the policy triggers closes the trade there, and a trade where it never triggers before the
recorded close keeps its recorded exit. Every rule here is a truncation of the control, so its
counterfactual is already on the ledger. Caveats, carried in the output:

- the replay sees the loop's tick cadence, so a trigger between two ticks lands on the next one;
- `derived_net` is the mark's `exit_debit` on the trade's own (mid) basis less the recorded
  `entry_cost` and `exit_cost`: exit slippage cannot be recomputed without per-leg quotes;
- a trade entered before `scanner.MID_EXIT_FROM` (natural exit basis), or with a session the policy
  must read and no executable mark in it, is `derivable: False`, excluded and counted;
- every result re-derives the control's own target and stop from the same marks and lists the trades
  whose recorded exit it cannot reproduce.

Read-only, pure over a connection: no broker, no Dolt, writes nothing.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime

from cherrypick.earnings import management as _management
from cherrypick.earnings import scanner as _scanner
from cherrypick.earnings.verdict import ET, clustered_ci, net_of, session_of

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


# The policy table. A trailing policy arms once an executable mark reaches half the strategy's own
# profit target, then closes at the first executable mark at or below its floor: breakeven, or half
# the best share of credit seen since arming. A hold cap closes at the first executable mark of the
# Nth session after entry, whatever its P&L (the control's cap is 3 sessions, winners only).
POLICIES: dict[str, tuple[str, float] | None] = {
    "control": None,
    "protect-breakeven": ("trail", 0.0),
    "protect-half": ("trail", 0.5),
    "hold-1": ("hold", 1),
    "hold-2": ("hold", 2),
}


def _stop_multiple(strategy: str, config: dict) -> float:
    cfg = (config.get("strategies") or {}).get(strategy) or {}
    return float(
        cfg.get("stop_loss_credit_multiple", _scanner.CREDIT_EXIT_DEFAULTS["stop_loss_credit_multiple"])
    )


def _trigger(policy: str, marks: list, credit: float, pct: float, entry_session: str, calendar: list[str]):
    """The first mark (and its share of credit) where `policy` closes, or None."""
    spec = POLICIES[policy]
    if spec is None:
        return None
    kind, value = spec
    armed_peak = None
    for m in marks:
        share = _share(credit, float(m["exit_debit"]))
        if kind == "hold":
            held = sum(1 for s in calendar if entry_session < s <= m["session_date"])
            if held >= value:
                return m, share
            continue
        if armed_peak is None:
            if share >= pct / 2:
                armed_peak = share
            continue
        armed_peak = max(armed_peak, share)
        floor = 0.0 if value == 0.0 else armed_peak * value
        if share <= floor:
            return m, share
    return None


def _control_exit(marks: list, credit: float, pct: float, stop: float):
    for m in marks:
        debit = float(m["exit_debit"])
        if _share(credit, debit) >= pct:
            return m["session_date"], "profit_target"
        if debit >= credit * stop:
            return m["session_date"], "stop_loss"
    return None


def derive(conn: sqlite3.Connection, strategy: str, policy: str, config: dict) -> dict:
    """Replay `policy` over the strat_test book's executable marks (module docstring)."""
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}; one of {sorted(POLICIES)}")
    pct = target_pct(strategy, config)
    stop = _stop_multiple(strategy, config)
    window = _management.exec_window_start(_management.policy_for(strategy, config))
    breaks = sorted({r[0] for r in conn.execute("SELECT break_date FROM measurement_breaks")})
    calendar = sorted({r[0] for r in conn.execute("SELECT DISTINCT session_date FROM position_marks")})
    trades = conn.execute(
        "SELECT * FROM trades WHERE arm = ? AND status = 'closed' ORDER BY opened_at",
        (f"strat_test:{strategy}",),
    ).fetchall()

    rows, skipped = [], Counter()
    validation = {"checked": 0, "agree": 0, "disagree": []}
    for t in trades:
        trade = dict(t)
        entry_session = session_of(t["opened_at"])
        if _scanner.exit_basis(trade) != "mid":
            skipped["natural_exit_basis"] += 1
            continue
        if not t["entry_credit"] or t["closed_at"] is None:
            skipped["no_credit_or_close"] += 1
            continue
        credit = abs(float(t["entry_credit"]))
        closed_at = float(t["closed_at"])
        close_session = session_of(closed_at)
        marks = [
            m
            for m in conn.execute(
                "SELECT * FROM position_marks WHERE order_id = ? AND usable = 1 AND exit_debit IS NOT NULL"
                " AND marked_at <= ? ORDER BY marked_at",
                (t["order_id"], closed_at),
            )
            if _executable(m, entry_session, window)
        ]
        hit = _trigger(
            policy,
            [m for m in marks if float(m["marked_at"]) < closed_at],
            credit,
            pct,
            entry_session,
            calendar,
        )
        end_session = hit[0]["session_date"] if hit else close_session
        have = {m["session_date"] for m in marks}
        if any(s not in have for s in calendar if entry_session < s <= end_session):
            skipped["hole_in_path"] += 1
            continue

        validation["checked"] += 1
        control = _control_exit(marks, credit, pct, stop)
        recorded = (close_session, t["exit_reason"])
        if t["exit_reason"] in ("profit_target", "stop_loss"):
            agrees = control == recorded
        else:
            agrees = control is None or control[0] >= close_session
        if agrees:
            validation["agree"] += 1
        else:
            validation["disagree"].append(
                {"order_id": t["order_id"], "recorded": list(recorded), "derived": list(control or [])}
            )

        recorded_net = net_of(trade) - float(trade.get("settlement_fees") or 0.0)
        if hit:
            mark, share = hit
            derived_net = (
                (credit - float(mark["exit_debit"])) * 100
                - float(t["entry_cost"] or 0)
                - float(t["exit_cost"] or 0)
            )
            derived_exit = {
                "session": mark["session_date"],
                "reason": policy,
                "share_of_credit": round(share, 4),
            }
        else:
            derived_net, derived_exit = recorded_net, None
        rows.append(
            {
                "order_id": t["order_id"],
                "symbol": t["symbol"],
                "opened": entry_session,
                "opened_at": t["opened_at"],
                "capital_at_risk": trade.get("capital_at_risk"),
                "interval": interval_of(entry_session, breaks),
                "recorded_exit": t["exit_reason"],
                "derived_exit": derived_exit,
                "recorded_net": round(recorded_net, 2),
                "derived_net": round(derived_net, 2),
            }
        )

    by_interval: dict[str, dict] = {}
    for key in sorted({r["interval"] for r in rows}):
        group = [r for r in rows if r["interval"] == key]
        diffs = [
            {
                "symbol": r["symbol"],
                "opened_at": r["opened_at"],
                "pnl": r["derived_net"] - r["recorded_net"],
                "capital_at_risk": r["capital_at_risk"],
            }
            for r in group
        ]
        by_interval[key] = {
            "trades": len(group),
            "changed": sum(1 for r in group if r["derived_exit"]),
            "recorded_net": round(sum(r["recorded_net"] for r in group), 2),
            "derived_net": round(sum(r["derived_net"] for r in group), 2),
            "difference_per_trade_ci": clustered_ci(diffs)["expectancy"],
        }
    return {
        "strategy": strategy,
        "policy": policy,
        "profit_target_pct": pct,
        "arming_pct": pct / 2,
        "cost_basis": "mark exit_debit at mid, less recorded entry_cost and exit_cost; exit slippage not recomputed",
        "trades": rows,
        "not_derivable": dict(skipped),
        "validation": validation,
        "by_interval": by_interval,
    }


def main(argv=None) -> int:
    """`python -m cherrypick.earnings.exit_replay missed-targets --strategy iron_condor [--db PATH]`
    `python -m cherrypick.earnings.exit_replay derive --strategy iron_fly --policy protect-half`

    Opens the ledger read-only before anything else, so a missing path raises and creates nothing.
    """
    import argparse

    from cherrypick.earnings import paths as _paths

    ap = argparse.ArgumentParser(prog="exit-replay", description="why a crossed profit target did not close")
    sub = ap.add_subparsers(dest="verb", required=True)
    mt = sub.add_parser("missed-targets")
    mt.add_argument("--strategy", choices=STRATEGIES, required=True)
    mt.add_argument("--db", help="paper ledger path")
    dv = sub.add_parser("derive")
    dv.add_argument("--strategy", choices=STRATEGIES, required=True)
    dv.add_argument("--policy", choices=sorted(POLICIES), required=True)
    dv.add_argument("--db", help="paper ledger path")
    args = ap.parse_args(argv)

    path = args.db or str(_paths.data_path("paper_trades.db"))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        config = _scanner._load_config()
        if args.verb == "derive":
            out = derive(conn, args.strategy, args.policy, config)
        else:
            out = missed_targets(conn, args.strategy, config)
    finally:
        conn.close()
    print(json.dumps({"ok": True, **out}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

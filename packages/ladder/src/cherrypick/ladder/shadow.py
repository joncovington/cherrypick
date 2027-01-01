"""The shadow report: each armed day's live buys against what paper's arm did that day.

Read-only over both ledgers, no broker, no network. For a day the live loop journaled anything, per fund
the live pilot trades (`live.symbols`; paper's other funds are not compared), a live buy and a paper lot
are paired by their level, which both compute from the same rule (`rules.buy_level`):

- **A live buy** is a dry-run intent (`dry_run`, "would place buy") or, with `live.dry_run` false, a buy
  the broker took (`order`, "place buy"; a failed placement is journaled `refused` and is not one). Its
  row says which (`mode`: `dry_run` or `live`). A live buy with a paper lot at its level is `agree`: the
  decision is the level, not the share count, which each side sizes from its own `lot_dollars`. With
  none, it is `resting` when paper's lowest ask that day never reached the level, `live_only` when it did
  (paper would have bought and did not), and `paper_no_data` when paper recorded no quote that day.
- **A paper lot** no live buy accounts for is `capped` when one of the live pilot's own limits covers its
  minute (`LIVE_LIMITS`: its caps, the halt flag, an early close, the breaker, settled cash),
  `live_not_ticking` when the live loop ran no tick within two minutes of it, and `paper_only` otherwise.

`agree`, `resting` and `capped` are consistent; the rest are not. A dry-run loop fills nothing, so its lot
count never moves: past its first lot a fund's later live levels are blocked by the per-fund cap, which
is what `capped` reads. A placed buy rests at its level until it fills or the session ends, so `resting`
reads the same for it. Sells and fills are not compared: the pairing is the buy decision, by level.

**Sizing is reported beside the verdict, never judged.** Neither ledger stores the lot size a lot was
sized from, so both come from the config as it reads now (`live_lot_dollars`, `paper_lot_dollars`).
Each live row carries `lot_dollars` and `expected_shares` (`rules.lot_shares` of it at the level), each
paper row its `lot_dollars`, and a paired row a `sizing` note: `same` (equal shares), `lot_dollars` (they
differ and each side's shares are its own lot size's at the level), `unexplained`, or `unknown` when
a lot size is not known). `summary` counts
`sizing_gaps` (paired rows not `same`) and `live_off_config` (live buys whose shares differ from
`expected_shares`). None of it moves `consistent` or `mismatches`; an unknown lot size reads null.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from cherrypick.ladder import rules

CONSISTENT = frozenset({"agree", "resting", "capped"})
TICK_WINDOW = timedelta(minutes=2)

#: The block reasons (`orders.plan`'s `buys_blocked`) that are the live pilot's own limits, narrower than
#: paper's by design. Anything else (a missing reference close, a positions mismatch, an unreadable
#: broker, the day's start or end) does not explain a paper lot.
LIVE_LIMITS = frozenset(
    {
        "name_cap_full",
        "total_cap_full",
        "group_cap_full",
        "dollar_ceiling",
        "over_cap",
        "ladder_off",
        "lot_too_small",
        "settled_cash_short",
        "halted",
        "half_day_no_entries",
        "drawdown_breaker",
        "breaker_no_mark",
    }
)


def _when(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None


def _level(price) -> float:
    return round(float(price), 2)


def _live_days(live) -> list[str]:
    return [
        r[0] for r in live.execute("SELECT DISTINCT trade_date FROM ladder_decisions ORDER BY trade_date")
    ]


#: The journal rows that are a live buy: the mode `live_tick` writes and the reason's prefix, by what the
#: report calls it. A failed placement is journaled `refused` and matches neither.
BUY_ROWS = (("dry_run", "would place buy %", "dry_run"), ("order", "place buy %", "live"))


def _live_buys(live, day: str) -> dict[str, dict[float, dict]]:
    """Each fund's live buys that day by level (dry-run intents and placed buys, `BUY_ROWS`), from the
    journal's own `detail` (shares, limit); the latest row at a level carries its current terms, so a
    re-sized or re-placed buy replaces the old one, and a row whose `ok` is false is not a buy. The
    order layer is not read here (the module fence keeps it to the tick)."""
    out: dict[str, dict[float, dict]] = {}
    clauses = " OR ".join("(mode = ? AND reason LIKE ?)" for _ in BUY_ROWS)
    args = [v for mode, like, _ in BUY_ROWS for v in (mode, like)]
    named = {mode: name for mode, _, name in BUY_ROWS}
    for symbol, mode, detail in live.execute(
        f"SELECT symbol, mode, detail FROM ladder_decisions WHERE trade_date = ? AND ({clauses}) ORDER BY id",
        (day, *args),
    ):
        try:
            d = json.loads(detail or "{}")
            shares, level = int(d["shares"]), _level(d["limit"])
        except (TypeError, ValueError, KeyError):
            continue
        if d.get("ok") is False:
            continue
        out.setdefault(str(symbol).upper(), {})[level] = {
            "shares": shares,
            "level": level,
            "mode": named[mode],
        }
    return out


def _live_blocks(live, day: str, fund: str) -> list[dict]:
    rows = live.execute(
        "SELECT symbol, reason, occurrences, first_ts, last_ts FROM ladder_decisions WHERE trade_date = ? "
        "AND mode = 'blocked' AND symbol IN (?, '-') ORDER BY id",
        (day, fund),
    )
    return [
        dict(zip(("symbol", "reason", "occurrences", "first_ts", "last_ts"), r, strict=True)) for r in rows
    ]


def _live_ticks(live, day: str) -> list[datetime]:
    rows = live.execute("SELECT ran_at FROM ladder_loop_iterations WHERE session_date = ?", (day,))
    return [datetime.fromtimestamp(float(r[0])).astimezone() for r in rows if r[0] is not None]


def _paper_lots(paper, arm: str, day: str, fund: str) -> list[dict]:
    rows = paper.execute(
        "SELECT position_id, quantity, buy_level, buy_time FROM ladder_positions "
        "WHERE arm = ? AND symbol = ? AND buy_session = ? ORDER BY buy_time, id",
        (arm, fund, day),
    )
    return [{"shares": r[1], "level": _level(r[2]), "time": r[3]} for r in rows]


def _paper_low_ask(paper, day: str, fund: str) -> float | None:
    row = paper.execute(
        "SELECT MIN(ask) FROM ladder_snapshots WHERE trade_date = ? AND symbol = ? AND status = 'ok'",
        (day, fund),
    ).fetchone()
    return float(row[0]) if row and row[0] is not None else None


def _limits_covering(blocks: list[dict], at: datetime | None) -> list[str]:
    """The live pilot's own limits whose journaled span covers `at`, give or take a tick."""
    hits = []
    for b in blocks:
        if b["reason"] not in LIVE_LIMITS:
            continue
        first, last = _when(b["first_ts"]), _when(b["last_ts"])
        if at is None or first is None or last is None or first - TICK_WINDOW <= at <= last + TICK_WINDOW:
            hits.append(b["reason"])
    return sorted(set(hits))


def _expected(lot_dollars, level: float) -> int | None:
    return None if lot_dollars is None else rules.lot_shares(lot_dollars, level)


def _sizing(live_shares: int, paper_shares: int, level: float, live_dollars, paper_dollars) -> str:
    if live_shares == paper_shares:
        return "same"
    if live_dollars is None or paper_dollars is None:
        return "unknown"  # a lot size the config could not give: a missing input, not a fault
    explained = live_shares == _expected(live_dollars, level) and paper_shares == _expected(
        paper_dollars, level
    )
    return "lot_dollars" if explained else "unexplained"


def _fund_rows(
    live,
    paper,
    *,
    arm: str,
    day: str,
    fund: str,
    buys: dict[float, dict],
    live_dollars=None,
    paper_dollars=None,
) -> dict:
    lots = _paper_lots(paper, arm, day, fund)
    low = _paper_low_ask(paper, day, fund)
    blocks = _live_blocks(live, day, fund)
    ticks = _live_ticks(live, day)
    by_level = {lot["level"]: lot for lot in lots}
    rows = []
    for level, b in buys.items():
        row = {
            "level": level,
            "live": {
                "mode": b["mode"],
                "shares": b["shares"],
                "lot_dollars": live_dollars,
                "expected_shares": _expected(live_dollars, level),
            },
        }
        lot = by_level.get(level)
        if lot is not None:
            row["paper"] = {"shares": lot["shares"], "time": lot["time"], "lot_dollars": paper_dollars}
            row["verdict"] = "agree"
            row["sizing"] = _sizing(b["shares"], lot["shares"], level, live_dollars, paper_dollars)
        elif low is None:
            row["verdict"] = "paper_no_data"
        else:
            row["verdict"] = "live_only" if low <= level else "resting"
            row["paper_low_ask"] = low
        rows.append(row)
    for lot in lots:
        if lot["level"] in buys:
            continue
        at = _when(lot["time"])
        row = {
            "level": lot["level"],
            "paper": {"shares": lot["shares"], "time": lot["time"], "lot_dollars": paper_dollars},
        }
        limits = _limits_covering(blocks, at)
        if limits:
            row.update(verdict="capped", live_blocked=limits)
        elif at is not None and not any(abs(t - at) <= TICK_WINDOW for t in ticks):
            row["verdict"] = "live_not_ticking"
        else:
            row["verdict"] = "paper_only"
        rows.append(row)
    rows.sort(key=lambda r: -r["level"])
    return {
        "rows": rows,
        "live_blocked": {b["reason"]: b["occurrences"] for b in blocks},
        "paper_low_ask": low,
        "consistent": all(r["verdict"] in CONSISTENT for r in rows),
    }


def report(
    live,
    paper,
    *,
    arm: str,
    funds: list[str],
    since: str | None = None,
    live_lot_dollars: dict[str, float | None] | None = None,
    paper_lot_dollars: dict[str, float | None] | None = None,
) -> dict:
    """Every day the live loop journaled, from `since`: per fund the live pilot trades (`live.symbols`),
    each live buy (dry-run or placed) and each paper lot of `arm`, with a verdict, and whether the day is
    consistent.
    The lot sizes (each side's, per fund) are the config's today, shown beside and never judged.
    With no pilot funds there is nothing to compare, and that is a refusal, not an empty agreement."""
    pilot = sorted({str(f).strip().upper() for f in funds if str(f).strip()})
    if not pilot:
        return {"ok": False, "error": "live.symbols is empty: the live pilot trades no fund to compare"}
    days = []
    for day in _live_days(live):
        if since and day < since:
            continue
        buys = _live_buys(live, day)
        held = {r[0] for r in paper.execute(
            "SELECT DISTINCT symbol FROM ladder_positions WHERE arm = ? AND buy_session = ?", (arm, day)
        )}  # fmt: skip
        compared = [f for f in pilot if f in buys or f in held]
        per = {
            f: _fund_rows(
                live,
                paper,
                arm=arm,
                day=day,
                fund=f,
                buys=buys.get(f, {}),
                live_dollars=(live_lot_dollars or {}).get(f),
                paper_dollars=(paper_lot_dollars or {}).get(f),
            )
            for f in compared
        }
        days.append({"day": day, "funds": per, "consistent": all(v["consistent"] for v in per.values())})
    rows = [r for d in days for f in d["funds"].values() for r in f["rows"]]
    mismatches = sum(1 for r in rows if r["verdict"] not in CONSISTENT)
    sizing_gaps = sum(1 for r in rows if r.get("sizing", "same") != "same")
    off_config = sum(
        1 for r in rows if "live" in r and r["live"]["expected_shares"] not in (None, r["live"]["shares"])
    )
    return {
        "ok": True,
        "arm": arm,
        "funds": pilot,
        "days": days,
        "summary": {
            "days": len(days),
            "consistent_days": sum(1 for d in days if d["consistent"]),
            "mismatches": mismatches,
            "sizing_gaps": sizing_gaps,
            "live_off_config": off_config,
        },
    }

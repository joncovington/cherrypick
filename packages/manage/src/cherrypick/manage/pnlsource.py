"""Where the account's P&L came from: its positions against the 0DTE trades, tied to net liq.

Between two readings of one account, what a group of trades made is the cash its rows moved plus the
change in what its legs are marked at. That needs no matching of openings to closings, so a trade held
right through counts for exactly the days inside the period, and a trade closed inside it counts from
its mark when the period began.

- **0DTE** is every option on `exclude.zero_dte_underlyings` first traded on the day it expired: the
  live loops' books and any placed by hand. **Positions** is everything else, the ladder's shares
  included.
- **Money** follows the suite's layout. Gross is the rows' `value` plus the change in marks; fees are
  the broker's (`value - net_value`) on trades; settlement is the same difference on exercises,
  assignments and expirations; net = gross - fees - settlement.
- **Net liq change** is stated with deposits and withdrawals taken out. Dividends, interest and
  adjustments are `income`. What is left over is `unexplained`: the broker's net liq is struck on its
  own marks, which can sit away from ours, most of all on a wide quote. It is stated, never folded in.

The earlier readings come from the stored snapshots (`anchors`): the last one before the week, and
before each of the last three months, began. A full evaluation carries them into its own snapshot, so a
re-run reads the same ones. A period older than the record starts at the oldest snapshot and says so
(`partial`).
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from cherrypick.manage.premium import _et_day, _f, _is_option, _months_back, _occ_expiry

MONTHS = 3
DEPOSITS = {"Deposit", "Withdrawal", "Transfer"}


# --------------------------------------------------------------------------- the earlier readings
def _starts(session: date) -> tuple[date, list[date]]:
    """The Monday of the session's week, and the first of each of the last `MONTHS` months."""
    firsts = [date.fromisoformat(f"{m}-01") for m in _months_back(session, MONTHS)]
    return session - timedelta(days=session.weekday()), firsts


def account_key(account: dict[str, Any]) -> str:
    """The key an account's evaluation carries (absent on a snapshot from before named logins)."""
    return account.get("account_key") or f"main-{str(account.get('account') or '****')[-4:]}"


def held_legs(account: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "symbol": leg.get("symbol"),
            "underlying": u.get("underlying"),
            "right": leg.get("right"),
            "value": _f(leg.get("value")),
        }
        for u in account.get("underlyings") or []
        for leg in u.get("legs") or []
    ]


def read_at(snapshot: dict[str, Any]) -> str | None:
    """When a snapshot's positions were read. They are read first and `generated_at` is stamped last, so a
    fill in between is on no leg and must fall after the reading, not before it."""
    return snapshot.get("started_at") or snapshot.get("generated_at")


def _readings(path: Path) -> dict[str, dict[str, Any]]:
    """Each account's net liq and marked legs in one stored snapshot; empty when it was not read."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    positions = doc.get("positions") or {}
    if not positions.get("ok") or not read_at(doc):
        return {}
    out = {}
    for a in positions.get("accounts") or []:
        net_liq = _f((a.get("balances") or {}).get("net_liquidating_value"))
        if net_liq is None or a.get("error"):
            continue
        out[account_key(a)] = {
            "session": doc.get("session"),
            "at": read_at(doc),
            "net_liq": net_liq,
            "legs": held_legs(a),
        }
    return out


def anchors(session: str, folder: Path, accounts: set[str]) -> dict[str, list[dict[str, Any]]]:
    """For each of `accounts` (by `account_key`), the readings its periods start from, oldest first: the
    last stored snapshot that read that account before each start, else the oldest that did. Each account
    is looked for on its own, so one that failed in a snapshot does not borrow another's date. Only the
    files needed are opened."""
    paths = sorted(p for p in folder.glob("snapshot-*.json") if p.stem[9:] < session)
    monday, firsts = _starts(date.fromisoformat(session))
    chosen: dict[str, dict[str, dict[str, Any]]] = {}
    read: dict[Path, dict[str, dict[str, Any]]] = {}

    def find(wanted: set[str], candidates: list[Path]) -> set[str]:
        """Take the first reading of each wanted account; returns the accounts not found."""
        for p in candidates:
            if not wanted:
                break
            if p not in read:
                read[p] = _readings(p)
            for key in wanted & read[p].keys():
                found = read[p][key]
                chosen.setdefault(key, {})[found["session"]] = found
            wanted = wanted - read[p].keys()
        return wanted

    for start in (*firsts, monday):
        earlier = [p for p in paths if p.stem[9:] < start.isoformat()]
        find(find(set(accounts), earlier[::-1]), paths)
    return {k: [v[s] for s in sorted(v)] for k, v in chosen.items()}


# --------------------------------------------------------------------------- one period
def _stamp(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _zero_dte_symbols(rows: list[dict[str, Any]], names: set[str]) -> set[str]:
    """The option symbols on `names` first traded on the day they expire."""
    first: dict[str, date] = {}
    for r in rows:
        if r.get("transaction_type") != "Trade" or not _is_option(r):
            continue
        if str(r.get("underlying_symbol") or "").upper() not in names:
            continue
        day, symbol = _et_day(r.get("executed_at")), str(r.get("symbol") or "")
        if day is not None:
            first[symbol] = min(first.get(symbol, day), day)
    return {s for s, day in first.items() if _occ_expiry(s) == day}


def _money(gross: float, fees: float, settlement: float) -> dict[str, float]:
    g, f, s = round(gross + 0.0, 2), round(fees + 0.0, 2), round(settlement + 0.0, 2)
    return {"gross": g, "fees": f, "settlement": s, "net": round(g - f - s, 2)}


#: The broker stamps a settlement at 16:00 or 17:00 ET and moves the positions overnight.
SETTLES_WITHIN = timedelta(hours=16)


def _unsettled(rows: list[dict[str, Any]], reading_: dict[str, Any]) -> set[tuple[Any, Any]]:
    """The settlements stamped shortly before a reading that still holds the option they settle: that
    reading has neither the cash nor the shares yet, so its rows belong after it. Named by underlying and
    stamp, which an assignment's option row and its share row have in common."""
    at, held = _stamp(reading_["at"]), {leg["symbol"] for leg in reading_["legs"]}
    out = set()
    for r in rows:
        when = _stamp(r.get("executed_at"))
        if r.get("transaction_type") != "Receive Deliver" or not _is_option(r):
            continue  # shares are held before and after a delivery alike: only the option tells
        if r.get("symbol") in held and when and at:
            if timedelta(0) <= at - when < SETTLES_WITHIN:
                out.add((r.get("underlying_symbol"), r.get("executed_at")))
    return out


def _between(
    a: dict[str, Any], b: dict[str, Any], rows: list[dict[str, Any]], zero: set[str], oldest: datetime | None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "from": a["session"],
        "to": b["session"],
        "positions": None,
        "zero_dte": None,
        "by_name": [],
        "by_day": [],
        "net_liq_change": None,
        "deposits": None,
        "income": None,
        "unexplained": None,
        "error": None,
    }
    unmarked = sorted({str(x["underlying"]) for r in (a, b) for x in r["legs"] if x["value"] is None})
    if unmarked:
        return {**out, "error": f"a leg has no mark: {', '.join(unmarked)}"}
    start, end = _stamp(a["at"]), _stamp(b["at"])
    if start is None or end is None or oldest is None or oldest > start:
        return {**out, "error": "the account history does not reach back to the start of the period"}
    # Each side's parts: the positions by name, the 0DTE by expiry day and name. [gross, fees, settlement].
    parts: dict[str, dict[tuple[str, str], list[float]]] = {"positions": {}, "zero_dte": {}}

    def part(symbol: Any, underlying: Any) -> list[float]:
        name, symbol = str(underlying or "?").upper(), str(symbol or "")
        if symbol in zero:
            return parts["zero_dte"].setdefault((str(_occ_expiry(symbol)), name), [0.0, 0.0, 0.0])
        return parts["positions"].setdefault(("", name), [0.0, 0.0, 0.0])

    late_start, late_end = _unsettled(rows, a), _unsettled(rows, b)
    deposits = income = 0.0
    for sign, reading_ in ((1.0, b), (-1.0, a)):
        for leg in reading_["legs"]:
            part(leg["symbol"], leg["underlying"])[0] += sign * leg["value"]
    for r in rows:
        at = _stamp(r.get("executed_at"))
        if at is None:
            continue
        settles = (r.get("underlying_symbol"), r.get("executed_at"))
        settles = settles if r.get("transaction_type") == "Receive Deliver" else None
        in_start = at <= start and settles not in late_start
        in_end = at <= end and settles not in late_end
        if in_start or not in_end:
            continue
        value, net = _f(r.get("value")) or 0.0, _f(r.get("net_value")) or 0.0
        if r.get("transaction_type") == "Money Movement":
            if r.get("transaction_sub_type") in DEPOSITS:
                deposits += net
            else:
                income += net
            continue
        p = part(r.get("symbol"), r.get("underlying_symbol"))
        p[0] += value
        p[1 if r.get("transaction_type") == "Trade" else 2] += value - net
    # Each part is rounded first and the sides add those up, so a list shown sums to the figure over it.
    listed = {k: {key: _money(*v) for key, v in group.items()} for k, group in parts.items()}
    sides = {
        k: _money(*(sum(m[c] for m in group.values()) for c in ("gross", "fees", "settlement")))
        for k, group in listed.items()
    }
    change = round(b["net_liq"] - a["net_liq"] - deposits, 2)
    return {
        **out,
        **sides,
        # Worst first by name, newest first by day.
        "by_name": sorted(
            ({"underlying": n, **m} for (_, n), m in listed["positions"].items()), key=lambda x: x["net"]
        ),
        "by_day": sorted(
            ({"day": d, "underlying": n, **m} for (d, n), m in listed["zero_dte"].items()),
            key=lambda x: (x["day"], x["underlying"]),
            reverse=True,
        ),
        "net_liq_change": change,
        "deposits": round(deposits, 2),
        "income": round(income, 2),
        "unexplained": round(change - income - sides["positions"]["net"] - sides["zero_dte"]["net"] + 0.0, 2),
    }


def reading(
    rows: list[dict[str, Any]] | None,
    error: str | None,
    earlier: list[dict[str, Any]] | None,
    now: str | None,
    net_liq: float | None,
    legs: list[dict[str, Any]],
    session: date,
    rules: dict[str, Any],
) -> dict[str, Any]:
    """The week, the month and three months, then each of those months alone. `legs` are the account's
    held legs at the marks `net_liq` was struck on (a re-mark moves both)."""
    names = {str(s).upper() for s in ((rules.get("exclude") or {}).get("zero_dte_underlyings") or [])}
    out: dict[str, Any] = {"periods": [], "months": [], "zero_dte_underlyings": sorted(names), "error": None}
    if rows is None or error:
        return {**out, "error": error or "no account-wide history in this snapshot"}
    if not earlier or net_liq is None or not now:
        return {**out, "error": "no earlier reading of this account to measure from"}
    zero = _zero_dte_symbols(rows, names)
    oldest = min((s for s in (_stamp(r.get("executed_at")) for r in rows) if s is not None), default=None)
    last = {"session": session.isoformat(), "at": now, "net_liq": net_liq, "legs": legs}

    def start_of(day: date) -> tuple[dict[str, Any], bool]:
        before = [a for a in earlier if a["session"] < day.isoformat()]
        return (before[-1], False) if before else (earlier[0], True)

    monday, firsts = _starts(session)
    for pid, day in (("week", monday), ("month", firsts[-1]), ("quarter", firsts[0])):
        a, partial = start_of(day)
        out["periods"].append({"id": pid, "partial": partial, **_between(a, last, rows, zero, oldest)})
    for i, first in enumerate(firsts):
        a, partial = start_of(first)
        b = last
        if i + 1 < len(firsts):
            b, none_before = start_of(firsts[i + 1])
            if none_before or b["at"] == a["at"]:
                continue  # the record starts after this month ended
        out["months"].append(
            {"month": first.isoformat()[:7], "partial": partial, **_between(a, b, rows, zero, oldest)}
        )
    return out

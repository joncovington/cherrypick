"""What each automation decided, session by session, and why. Read only, for the console's decisions page.

Three reads, so the page draws before most large files are opened:

- **`read`**: every decision on the register, one per automation per session it was due, and every trade that
  ended or rolled. The ledger, and the minute record only for a reading today's rule would let through or an
  automation no longer configured. A
  decision is worded by `day.decision_of`, as the today page has it, and `daywords.kept_out` gives the few
  words it is counted by.
- **`one`**: one of them opened: each minute it tried, every rule in order against its reading, and what it
  opened. The tries and the readings are the loop's own, from that session's minute record (`record.py`), and
  the rules are the automation's as they stood then, not as they are set now.
- **`rule`**: the rule that decided it, read on each of its sessions. A session counts as passed when the loop
  passed it, whatever the bound was that day.

A session with no minute record shows the register's last reason and no reading. Times are the tick's own
minute, never the loop's wall clock.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from . import closedread, db, entries, record
from . import day as day_mod
from . import daywords as dw
from .feed import entry_window

#: The most sessions `rule` reads, each one file of the minute record.
SESSIONS = 60


def _window(arm: dict | None) -> tuple[int, int] | None:
    try:
        return None if arm is None else entry_window(arm)
    except (KeyError, ValueError):
        return None


def register(conn, today: date, now_minute: int, **which) -> list[dict]:
    return entries.final(db.entries(conn, **which), today=today, now_minute=now_minute)


# --------------------------------------------------------------------------- every decision
def _as_ruled(arm: dict | None, row: dict, path: Path) -> dict:
    """The row's decision, worded by the automation as it is set now, or by its own record where that no
    longer says how the reading missed: a rule changed since, or an automation gone from the config."""
    d = day_mod.decision_of(arm, row)
    g = d.get("gate")
    if d["kind"] != "rule" or g is None or not _number(g["value"]) or dw.side(g) is not None:
        return d
    then = _last_arm(row["arm"], path)
    return d if then is None else day_mod.decision_of(then, row)


def read(arms: dict[str, dict], conn, *, today: date, now_minute: int, directory: Path) -> dict:
    """Every decision, every trade that ended and every roll. `directory` holds the minute record."""
    recorded = {p.stem for p in directory.glob("*.jsonl")}
    rows = register(conn, today, now_minute)
    tries = {
        (r["arm"], r["trade_date"]): int(r["n"])
        for r in conn.execute(
            "SELECT arm, trade_date, SUM(occurrences) AS n FROM automations_decisions "
            "WHERE mode = 'entry' GROUP BY arm, trade_date"
        )
    }
    positions = [dict(r) for r in conn.execute("SELECT * FROM automations_positions ORDER BY id")]
    opened_at = {p["position_id"]: p.get("entry_minute") for p in positions}
    decisions = []
    for r in rows:
        arm = arms.get(r["arm"])
        d = _as_ruled(arm, r, directory / f"{r['entry_session']}.jsonl")
        window = _window(arm)
        entered = d["kind"] == "entered"
        decisions.append(
            {
                "name": r["arm"],
                "symbol": r["symbol"],
                "session": r["entry_session"],
                "kind": d["kind"],
                "out": dw.kept_out(r.get("refusal"), d),
                "brief": d["brief"],
                "minute": opened_at.get(r.get("position_id")) if entered else window[0] if window else None,
                "tries": tries.get((r["arm"], r["entry_session"]), 0),
            }
        )
    ended = [
        {
            "position_id": p["position_id"],
            "name": p["arm"],
            "symbol": p["symbol"],
            "session": closedread.closed_on(p),
            "minute": None if p.get("exit_reason") == "settlement" else p.get("exit_minute"),
            "reason": p.get("exit_reason"),
            "opened": p["entry_session"],
            "net": p.get("net_pnl"),
        }
        for p in positions
        if p["status"] == "closed" and closedread.closed_on(p)
    ]
    rolled = [
        {"name": p["arm"], "symbol": p["symbol"], "session": p["entry_session"]}
        for p in positions
        if p.get("rolled_from") is not None
    ]
    names = {x["name"]: x["symbol"] for x in [*rolled, *ended, *decisions]}
    over = {r["entry_session"] for r in rows if r["outcome"] != "pending"}
    return {
        "ok": True,
        "today": today.isoformat(),
        "automations": [
            {
                "name": n,
                "symbol": symbol,
                "structure": dw.structure((arms.get(n) or {}).get("legs") or []),
                "on": n in arms and arms[n].get("enabled", True) and not arms[n].get("retired"),
                "opens": (_window(arms.get(n)) or (None,))[0],
            }
            for n, symbol in sorted(names.items())
        ],
        "decisions": sorted(decisions, key=lambda d: (d["session"], d["name"])),
        "ended": ended,
        "rolled": rolled,
        "unrecorded": sorted(over - recorded),
    }


# --------------------------------------------------------------------------- one decision
def _ticks(name: str, path: Path) -> list[dict]:
    """Each try of `name` in a session's minute record: {minute, arm, enter, reason, checks}. Lines that do
    not name it are not parsed, and a last line the loop is still writing is left out."""
    if not path.exists():
        return []
    quoted = json.dumps(name)
    out = []
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            if quoted not in text:
                continue
            try:
                rec = json.loads(text)
            except json.JSONDecodeError:
                continue
            arm = record.as_they_ran(rec["arms"]).get(name)
            out += [
                {"minute": rec["minute"], "arm": arm, **{k: d[k] for k in ("enter", "reason", "checks")}}
                for d in rec["decisions"]
                if d["arm"] == name and arm is not None
            ]
    return sorted(out, key=lambda t: t["minute"])


def _last_arm(name: str, path: Path) -> dict | None:
    """`name` as it stood at its last try of a session. Most lines only mention it, in what had entered by
    then, so the ones that hold its rules are found before any is parsed."""
    if not path.exists():
        return None
    holds = re.compile(re.escape(json.dumps(name)) + r":\s*\{")
    with path.open(encoding="utf-8") as fh:
        mine = [text for text in fh if holds.search(text)]
    for text in reversed(mine):
        try:
            arm = json.loads(text)["arms"].get(name)
        except json.JSONDecodeError:
            continue
        if arm is not None:
            return arm
    return None


def _told(row: dict, tries: list[dict]) -> bool:
    """Whether the last recorded try is the one the register ended on. It is not where the loop was stopped
    later with no snapshot to record, or where a trade it decided on was not opened."""
    if not tries:
        return False
    last = tries[-1]
    return last["enter"] if row["outcome"] == "entered" else last["reason"] == row.get("refusal")


def first_tries(path: Path) -> dict[str, int]:
    """The minute each automation was first decided in a session's record."""
    out: dict[str, int] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            try:
                rec = json.loads(text)
            except json.JSONDecodeError:
                continue
            for d in rec["decisions"]:
                out[d["arm"]] = min(rec["minute"], out.get(d["arm"], rec["minute"]))
    return out


def _number(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _gates(t: dict) -> list[dict]:
    """The gates a try read: {gate, nth, spec, passed, value}. `nth` tells two of one name apart, and `spec`
    is the one in the automation's own list, which the engine reads in the order `daywords.checks` has."""
    specs = [
        g for stage in ("market", "structure") for g in t["arm"].get("gates") or [] if _stage(g) == stage
    ]
    seen: dict[str, int] = {}
    out = []
    for check, passed, value in t["checks"]:
        kind, _, gate = check.partition(":")
        if kind != "gate":
            continue
        nth = seen[gate] = seen.get(gate, -1) + 1
        same = [g for g in specs if g["gate"] == gate]
        spec = same[nth] if nth < len(same) else {"gate": gate}
        out.append({"gate": gate, "nth": nth, "spec": spec, "passed": bool(passed), "value": value})
    return out


def _stage(gate: dict) -> str:
    from . import gates

    return gates.stage_of(gate)


def _reading(g: dict) -> dict:
    return dw.gate_reading({"gates": [g["spec"]]}, g["gate"], g["value"])


def decider(tries: list[dict]) -> dict | None:
    """The gate the session turned on, where it read a number: the one that ended the last try; for one that
    entered, the one that held it back before, or else the last it passed. None when it was anything else."""
    if not tries:
        return None
    last = tries[-1]

    def stopper(t: dict) -> dict | None:
        found = _gates(t)
        return found[-1] if found and not t["enter"] and t["reason"] == f"gate:{found[-1]['gate']}" else None

    if not last["enter"]:
        g = stopper(last)
        return g if g is not None and _number(g["value"]) else None
    before = next((g for t in reversed(tries[:-1]) if (g := stopper(t)) and _number(g["value"])), None)
    return before or next((g for g in reversed(_gates(last)) if _number(g["value"])), None)


def _find(t: dict, g: dict) -> dict | None:
    return next((x for x in _gates(t) if (x["gate"], x["nth"]) == (g["gate"], g["nth"])), None)


def _try(t: dict, turned: dict | None, symbol: str, entered: bool) -> dict:
    """One try in a tile: what it read, and how it went in a word or two."""
    if t["enter"] and not entered:
        return {"minute": t["minute"], "entered": False, "read": None, "word": "not opened"}
    if t["enter"]:
        g = None if turned is None else _find(t, turned)
        return {"minute": t["minute"], "entered": True, "read": g and _reading(g)["read"], "word": "entered"}
    check, _, value = t["checks"][-1]
    d = day_mod.why_not(t["arm"], t["reason"], {"check": check, "value": value}, symbol)
    found = _gates(t)
    g = _reading(found[-1]) if found and "gate" in d else None
    word = dw.side(g) if g else None
    if word is None:
        said = dw.kept_out(t["reason"], d) or ""
        word = said if said[:2].isupper() else said[:1].lower() + said[1:]
    return {"minute": t["minute"], "entered": False, "read": g["read"] if g else None, "word": word}


def _opened(conn, position_id: str | None) -> dict | None:
    p = db.position(conn, position_id) if position_id else None
    if p is None:
        return None
    closed = p["status"] == "closed"
    return {
        "position_id": p["position_id"],
        "minute": p.get("entry_minute"),
        "expiration": p["expiration"],
        "quantity": p["quantity"],
        "legs": day_mod._legs(p),
        # A share, signed as cash, and the whole position's, both at the middle price.
        "price": p.get("entry_mid"),
        "cash": p.get("entry_value"),
        "max_loss": p.get("capital"),
        "closed_on": closedread.closed_on(p) if closed else None,
        "reason": p.get("exit_reason") if closed else None,
        "net": p.get("net_pnl") if closed else None,
    }


def one(
    arms: dict[str, dict], conn, name: str, session: str, *, today: date, now_minute: int, directory: Path
) -> dict:
    """What `name` decided on `session`, opened. `kind` is "not_due" where it was not due."""
    path = directory / f"{session}.jsonl"
    row = next((r for r in register(conn, today, now_minute, session=session) if r["arm"] == name), None)
    base = {
        "ok": True,
        "name": name,
        "session": session,
        "recorded": path.exists(),
        "times": first_tries(path),
    }
    if row is None:
        return {
            **base,
            "kind": "not_due",
            "out": None,
            "words": None,
            "window": None,
            "max_open": None,
            "turned_on": None,
            "tries": [],
            "rules": [],
            "later": False,
            "opened": None,
        }
    tries = _ticks(name, path)
    # The automation as it was decided: the record's own, or today's where there is no record of it.
    arm = tries[-1]["arm"] if tries else arms.get(name)
    d = day_mod.decision_of(arm, row)
    told = _told(row, tries)
    turned = decider(tries) if told else None
    window = _window(arm)
    last = tries[-1] if tries else None
    return {
        **base,
        "kind": d["kind"],
        "out": dw.kept_out(row.get("refusal"), d),
        "words": d["words"],
        "window": None if window is None else list(window),
        "max_open": ((arm or {}).get("limits") or {}).get("max_open"),
        "turned_on": None
        if turned is None
        else {k: _reading(turned)[k] for k in ("label", "read", "needs")} | {"passed": turned["passed"]},
        "tries": [_try(t, turned, row["symbol"], d["kind"] == "entered") for t in tries],
        "rules": []
        if last is None or not told
        else dw.checked(last["arm"], last["checks"], clock=day_mod._hhmm(last["minute"])),
        # It was stopped again after the last try the record holds: that reason is the register's alone.
        "later": bool(tries) and not told and d["kind"] != "entered",
        "opened": _opened(conn, row.get("position_id")),
    }


# --------------------------------------------------------------------------- one rule, on every session
def _miss(g: dict) -> float:
    """How far a reading fell outside its range."""
    lo, hi, v = g["spec"].get("min"), g["spec"].get("max"), g["value"]
    if lo is not None and v < lo:
        return lo - v
    return v - hi if hi is not None and v > hi else 0.0


def rule(
    conn,
    name: str,
    session: str,
    *,
    today: date,
    now_minute: int,
    directory: Path,
    first: str | None = None,
    last: str | None = None,
) -> dict:
    """The rule `name` turned on that `session`, as it read on each session it was due from `first` to `last`,
    the newest `SESSIONS` of them up to the one asked about. `found` is False where it turned on no number."""
    rows = {r["entry_session"]: r for r in register(conn, today, now_minute) if r["arm"] == name}
    tries = _ticks(name, directory / f"{session}.jsonl")
    turned = decider(tries) if session in rows and _told(rows[session], tries) else None
    if turned is None:
        return {"ok": True, "found": False, "name": name, "session": session}
    mine = {s: r["outcome"] for s, r in rows.items() if r["outcome"] != "pending"}
    due = sorted(s for s in mine if (first is None or s >= first) and (last is None or s <= last))
    at = due.index(session) + 1 if session in due else len(due)
    end = len(due) if len(due) - at < SESSIONS else at
    shown = due[max(0, end - SESSIONS) : end]
    points, missed, changed = [], [], False
    for s in shown:
        path = directory / f"{s}.jsonl"
        tries = _ticks(name, path)
        found = [g for t in tries if (g := _find(t, turned)) is not None and _number(g["value"])]
        g = found[-1] if found else None
        if g is not None:
            bounds = [(x["spec"].get("min"), x["spec"].get("max")) for x in (g, turned)]
            changed = changed or bounds[0] != bounds[1]
            if not g["passed"]:
                missed.append((_miss(g), s, g))
        points.append(
            {
                "session": s,
                "value": g["value"] if g else None,
                "read": _reading(g)["read"] if g else None,
                "passed": g["passed"] if g else None,
                "entered": mine[s] == "entered",
                "recorded": path.exists(),
            }
        )
    w = _reading(turned)
    near = min(missed, key=lambda m: (m[0], m[1]), default=None)
    return {
        "ok": True,
        "found": True,
        "name": name,
        "session": session,
        **{k: w[k] for k in ("label", "needs", "scale")},
        "bounds": dw.bounds(turned["spec"]),
        "points": points,
        "due": len(shown),
        "left_out": len(due) - len(shown),
        "reached": sum(1 for p in points if p["value"] is not None),
        "passed": sum(1 for p in points if p["passed"]),
        "closest": None if near is None else {"session": near[1], "read": _reading(near[2])["read"]},
        "changed": changed,
    }

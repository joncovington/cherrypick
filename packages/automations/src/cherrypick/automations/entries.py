"""How often each automation enters, and where the sessions it did not enter stopped.

Pure. The session register (`automations_entries`) holds one row per arm-day the automation was due:
`entered`, `missed` with the last reason a tick in its window gave, or `pending` while the window is
open. Each reason belongs to the step of `engine.decide` that gave it, and the steps run in order, so a
session that stopped at one step passed every step before it on that last try. The funnel counts, for
each step, the sessions that reached it, and lists the causes of the ones that stopped there.

The backtest driver gives each session's last reason in the same words (`summary.reasons` of a run), so
a run's reasons go through the same `funnel` and the two read side by side, step by step and cause by
cause (`side_by_side`).

A session's last reason is its last tick's. One that passed the gates at 10:00 and found no price at
10:04 counts as stopped at the structure: the funnel says where the last try stopped, not the furthest
any try got.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from cherrypick.core import calendar as cal

from . import gates

#: The steps in `engine.decide`'s order, each with the words for a session that passed it. `due` holds a
#: reason no step names, as stopped before any step.
STEPS = (
    ("due", "Gave a known reason"),
    ("data", "Had its data"),
    ("trigger", "Its entry fired"),
    ("limits", "Within its limits and calendar"),
    ("gates", "Passed its market gates"),
    ("structure", "Found its structure"),
    ("size", "Sized within its budget"),
)

#: Inputs that were not there: the feed, the loop's own record, or a store a backtest reads.
DATA = frozenset(
    {
        "no_spot",
        "no_prev_close",
        "no_chain",
        "no_fresh_quote",
        "no_fresh_quotes",
        "no_snapshot",
        "no_tick_in_window",
        "trail_incomplete",
        "no_volume",
        "event_dates_unknown",
        "stale_bars",
        "no_data",
        "needs_intraday",
    }
)
TRIGGER = frozenset({"symbol", "weekday", "entry_not_due", "no_breakout"})
LIMITS = frozenset(
    {
        "half_day_no_entries",
        "entered_today",
        "max_open",
        "every_days",
        "no_expiry",
        "no_far_expiry",
        "one_per_expiry",
        "group_per_day",
        "group_max_open",
        "group_same_side",
    }
)
STRUCTURE = frozenset({"unpriced", "unrealistic_price", "undefined_risk"})
SIZE = frozenset({"size", "group_risk"})

#: A replay that entered under this share of the sessions open to it is flagged (`entry_share`), and
#: the pre-flight refuses a check that fails on more than the rest of the sampled sessions.
ENTRY_FLOOR = 0.5
#: Limits that pass a session over because of what the automation already holds or the calendar: every
#: limit but a missing expiry, which is the store's, not the rule's.
HELD = LIMITS - {"no_expiry", "no_far_expiry"}


def step(reason: str) -> str:
    """The step of the decision that gave `reason`."""
    if reason in DATA:
        return "data"
    if reason in TRIGGER:
        return "trigger"
    if reason in LIMITS or reason.startswith("event:"):
        return "limits"
    if reason.startswith("gate:"):
        name = reason[len("gate:") :]
        if name not in gates.REGISTRY:
            return "due"
        return "gates" if gates.stage_of({"gate": name}) == "market" else "structure"
    if reason in STRUCTURE or reason.startswith("strike:"):
        return "structure"
    if reason in SIZE:
        return "size"
    return "due"


def by_rule(reason: str) -> bool:
    """Whether the automation's own rule passed the session over: its trigger did not fire, it held
    what its limits allow, the day was a half day or an event it skips, or one of its gates said no.
    Every other reason is a session it could have entered and did not: missing data, no listed
    expiry, a strike not listed, no price, or a size of none."""
    return reason in TRIGGER or reason in HELD or reason.startswith(("event:", "gate:"))


def entry_share(reasons: Mapping[str, int], floor: float = ENTRY_FLOOR) -> dict:
    """How many of the sessions open to the automation a replay entered (#1702). `reasons` is a run's
    `{last reason or entered: sessions}`. `available` is every decided session less those its own rule
    passed over (`by_rule`), and `share` is entered over available. `lost` groups the other sessions by
    the step that lost them, most first, each with its causes, and `warning` names the largest when the
    share is under `floor` (None otherwise, or when no session was open to it)."""
    counts = {str(k): int(v) for k, v in reasons.items() if int(v) > 0}
    due = sum(counts.values())
    entered = counts.get("entered", 0)
    passed_over = sum(n for r, n in counts.items() if r != "entered" and by_rule(r))
    available = due - passed_over
    by_step: dict[str, list[tuple[str, int]]] = {}
    for r, n in counts.items():
        if r != "entered" and not by_rule(r):
            by_step.setdefault(step(r), []).append((r, n))
    lost = sorted(
        (
            {
                "step": k,
                "sessions": sum(n for _, n in causes),
                "causes": [
                    {"reason": r, "sessions": n} for r, n in sorted(causes, key=lambda c: (-c[1], c[0]))
                ],
            }
            for k, causes in by_step.items()
        ),
        key=lambda s: (-s["sessions"], s["step"]),
    )
    share = round(entered / available, 4) if available else None
    warning = None
    if share is not None and share < floor:
        top = lost[0] if lost else None
        why = (
            f"; most were lost at {top['step']} ({top['sessions']}), "
            f"chiefly {top['causes'][0]['reason']} ({top['causes'][0]['sessions']})"
            if top
            else ""
        )
        warning = (
            f"entered {entered} of the {available} sessions open to it ({share:.0%}), "
            f"under the {floor:.0%} floor{why}"
        )
    return {
        "due": due,
        "entered": entered,
        "passed_over": passed_over,
        "available": available,
        "share": share,
        "floor": floor,
        "lost": lost,
        "warning": warning,
    }


def funnel(reasons: Mapping[str, int], pending: int = 0) -> dict:
    """The funnel of `reasons` ({last reason or `entered`: sessions}). `due` is every decided session;
    each step's `reached` the sessions that got to it, `stopped` those whose last try ended there, with
    their causes, most first, and `passed` the rest (the last step's is what entered). Shares are of
    `due`."""
    counts = {str(k): int(v) for k, v in reasons.items() if int(v) > 0}
    due = sum(counts.values())
    entered = counts.get("entered", 0)
    by_step: dict[str, list[tuple[str, int]]] = {k: [] for k, _ in STEPS}
    for reason, n in counts.items():
        if reason != "entered":
            by_step[step(reason)].append((reason, n))

    def share(n: int) -> float | None:
        return round(n / due, 4) if due else None

    steps, left = [], due
    for key, label in STEPS:
        causes = sorted(by_step[key], key=lambda c: (-c[1], c[0]))
        stopped = sum(n for _, n in causes)
        steps.append(
            {
                "step": key,
                "label": label,
                "reached": left,
                "reached_share": share(left),
                "stopped": stopped,
                "passed": left - stopped,
                "passed_share": share(left - stopped),
                "causes": [{"reason": r, "count": n, "share": share(n)} for r, n in causes],
            }
        )
        left -= stopped
    # The step that lost the most sessions; on a tie the earlier step, which the later ones depend on.
    worst = max((s for s in steps if s["stopped"]), key=lambda s: s["stopped"], default=None)
    return {
        "due": due,
        "pending": int(pending),
        "entered": entered,
        "missed": due - entered,
        "rate": share(entered),
        "steps": steps,
        "most_lost": None
        if worst is None
        else {
            "step": worst["step"],
            "label": worst["label"],
            "stopped": worst["stopped"],
            "share": share(worst["stopped"]),
        },
    }


def final(rows: list[dict], *, today: date, now_minute: int) -> list[dict]:
    """The register as it stands once a session is over: a `pending` row of a finished session is
    `missed`, with the reason its last tick gave. The loop's last tick is the minute before the close,
    so a window that ends on it left its row pending for good (the rows are not rewritten). Copies."""
    out = []
    for r in rows:
        if r["outcome"] == "pending":
            day = date.fromisoformat(str(r["entry_session"]))
            h, m = cal.session_close_hhmm(day).split(":")
            if day < today or (day == today and now_minute >= int(h) * 60 + int(m)):
                r = {**r, "outcome": "missed"}
        out.append(r)
    return out


def from_register(rows: list[dict]) -> dict[str, dict]:
    """Each arm's reason counts and pending days from its register rows."""
    out: dict[str, dict] = {}
    for r in rows:
        a = out.setdefault(str(r["arm"]), {"reasons": {}, "pending": 0, "first": None, "last": None})
        session = str(r["entry_session"])
        if r["outcome"] == "pending":
            a["pending"] += 1
            continue
        key = "entered" if r["outcome"] == "entered" else str(r.get("refusal") or "no_tick_in_window")
        a["reasons"][key] = a["reasons"].get(key, 0) + 1
        a["first"] = session if a["first"] is None or session < a["first"] else a["first"]
        a["last"] = session if a["last"] is None or session > a["last"] else a["last"]
    return out


def side_by_side(paper: dict, run: dict | None) -> list[dict]:
    """One row per cause either side gave, by step in the decision's order: its share of paper's due
    sessions and of the run's. A side that never gave a cause reads 0 there; no run reads None."""
    rows: dict[str, dict] = {}
    for side, f in (("paper", paper), ("run", run)):
        if f is None:
            continue
        for s in f["steps"]:
            for c in s["causes"]:
                row = rows.setdefault(c["reason"], {"reason": c["reason"], "step": s["step"]})
                row[side] = c["share"]
    order = {k: i for i, (k, _) in enumerate(STEPS)}
    out = []
    for row in rows.values():
        row.setdefault("paper", 0.0 if paper["due"] else None)
        row.setdefault("run", None if run is None else 0.0)
        out.append(row)
    return sorted(out, key=lambda r: (order[r["step"]], -(r["paper"] or 0), r["reason"]))


def view(arms: Mapping[str, dict], rows: list[dict]) -> list[dict]:
    """Every automation the config resolves to, and any the register names that it no longer does, each
    with its funnel and the span of sessions it covers."""
    per = from_register(rows)
    out = []
    for name in sorted(set(arms) | set(per)):
        a, p = arms.get(name), per.get(name) or {"reasons": {}, "pending": 0, "first": None, "last": None}
        out.append(
            {
                "name": name,
                "group": (a or {}).get("group"),
                "symbol": (a or {}).get("symbol"),
                "enabled": bool((a or {}).get("enabled", False)),
                "configured": a is not None,
                "first": p["first"],
                "last": p["last"],
                "funnel": funnel(p["reasons"], p["pending"]),
            }
        )
    return out


def one(name: str, rows: list[dict], run_reasons: Mapping[str, int] | None, *, days: int = 30) -> dict:
    """One automation's funnel, the run's beside it (from its `summary.reasons`), the causes side by
    side, and its latest `days` register rows, each with its step."""
    mine = [r for r in rows if r["arm"] == name]
    p = from_register(mine).get(name) or {"reasons": {}, "pending": 0, "first": None, "last": None}
    paper = funnel(p["reasons"], p["pending"])
    run = funnel(run_reasons) if run_reasons else None
    latest = sorted(mine, key=lambda r: str(r["entry_session"]), reverse=True)[:days]
    return {
        "name": name,
        "first": p["first"],
        "last": p["last"],
        "paper": paper,
        "run": run,
        "causes": side_by_side(paper, run),
        "days": [
            {
                "session": str(r["entry_session"]),
                "outcome": r["outcome"],
                "reason": r.get("refusal"),
                "step": None
                if r["outcome"] != "missed"
                else step(str(r.get("refusal") or "no_tick_in_window")),
            }
            for r in latest
        ],
    }

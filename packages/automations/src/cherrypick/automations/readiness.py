"""Readiness: three things worth knowing before an automation is switched on. A read, and only a warning:
nothing here stops a switch, and the loop never asks it.

    run        a finished explore run tested the automation as it is saved now
    reference  a Builder run is pinned as its backtest reference
    events     the calendar speaks today for every label its skips read

"As saved" is the five block hashes (`enrollment.block_hashes`): they leave out the switch, the start,
the group and the notes, so switching an automation on does not make its run stale. The runs come from
the caller (`cli readiness` takes them on stdin): this package never imports the backtest.
"""

from __future__ import annotations

from datetime import date

from . import enrollment
from .events import RULE_LABELS, EventCalendar

ONE_CONTRACT = "one_contract"


def _newest(runs: list[dict]) -> dict:
    return max(runs, key=lambda r: (str(r.get("generated_at") or ""), str(r.get("run") or "")))


def run_item(arm: dict, runs: list[dict] | None) -> dict:
    """`runs` is every finished Builder result for this automation, each `{run, generated_at, sizing,
    automation}` with the automation the result stored; None when no runs were handed in.

    study         every block is backtested by a study: no explore run is offered for it
    unknown       no runs were handed in, or no run at the saved size holds its automation
    none          no finished run at the saved size (a one-contract run does not count)
    ready         a run's stored automation hashes as the saved one does; names the newest such run
    earlier_edit  runs exist and none matches; names the newest and the blocks that differ from it
    """
    if all(row["state"] == enrollment.BACKTESTED for row in enrollment.labels(arm).values()):
        return {"state": "study"}
    if runs is None:
        return {"state": "unknown"}
    sized = [r for r in runs if r.get("sizing") != ONE_CONTRACT]
    if not sized:
        return {"state": "none"}
    stored = [r for r in sized if isinstance(r.get("automation"), dict)]
    if not stored:
        return {"state": "unknown"}
    now = enrollment.block_hashes(arm)
    same = [r for r in stored if enrollment.block_hashes(r["automation"]) == now]
    if same:
        r = _newest(same)
        return {"state": "ready", "run": r.get("run"), "generated_at": r.get("generated_at")}
    r = _newest(stored)
    then = enrollment.block_hashes(r["automation"])
    return {
        "state": "earlier_edit",
        "run": r.get("run"),
        "generated_at": r.get("generated_at"),
        "blocks": [b for b in enrollment.BLOCKS if then[b] != now[b]],
    }


def reference_item(name: str, pinned: dict[str, str] | None) -> dict:
    """`pinned` is `references.references(config)`, or None when that block does not load."""
    if pinned is None:
        return {"state": "unknown"}
    run = pinned.get(name)
    return {"state": "pinned", "run": run} if run else {"state": "none"}


def events_item(arm: dict, calendar: EventCalendar, today: date) -> dict:
    """Each label in the automation's `skip_events.labels`, asked of the calendar the engine reads, for
    `today` alone. A label the calendar cannot answer for is the one the engine records `unknown` and
    lets through. `through` is the end of the covered range holding today, for a label kept as data."""
    rows = []
    symbol = arm.get("symbol")
    for label in (arm.get("skip_events") or {}).get("labels", []):
        known = calendar.occurs(label, today, today, symbol) is not None
        through = None
        key = calendar.key(label, symbol)
        if known and key not in RULE_LABELS:
            day = today.isoformat()
            through = next((b for a, b in calendar.covered.get(key, []) if a <= day <= b), None)
        rows.append({"label": label, "known": known, "through": through})
    if not rows:
        return {"state": "none_read", "labels": []}
    return {"state": "covered" if all(r["known"] for r in rows) else "uncovered", "labels": rows}


def read(
    arms: dict[str, dict],
    runs: dict[str, list[dict]] | None,
    pinned: dict[str, str] | None,
    calendar: EventCalendar,
    today: date,
) -> dict[str, dict]:
    """{automation: {run, reference, events}}. `runs` maps an automation to its finished results; an
    automation it leaves out has none, and None means no runs were handed in at all."""
    return {
        name: {
            "run": run_item(arm, None if runs is None else list(runs.get(name) or [])),
            "reference": reference_item(name, pinned),
            "events": events_item(arm, calendar, today),
        }
        for name, arm in sorted(arms.items())
    }

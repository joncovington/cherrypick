"""What a study is waiting on, and which results await a decision (#1765).

Every study answers one question in one line: who or what acts next. `waiting_on` reads it from what
is already held (the register row, the study's queue rows, its forward checks) and stores nothing:

- `you`: a failed step to retry or set aside, a verdict to record, a chain to queue, a result to
  decide on;
- `queue`: a step is running or queued;
- `forward`: paper sessions are still being collected, with the count so far, the count needed and,
  once the pace can be told, about when;
- `code`: the study's script is not in this checkout yet;
- `nothing`: retired, an observation, or closed by a recorded action.

A study judged only by its forward check has no script and no queue rows by design, so it reads
`forward`, never as stalled.

`awaiting_decision` lists the results with a consequence named and no action recorded: every pass,
a fail whose card says something changes (`if_fail` not starting with "Nothing"), and a provisional
row whose forward read drifted (`forwardread`).
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from . import researchqueue as rq
from .forwardcheck import COLLECTING, DRIFT, INVALID, KILL
from .hypotheses import BACK, PROVISIONAL, VERDICTS, back_of

ON = ("you", "queue", "forward", "code", "nothing")
#: Paper sessions before a pace is read from them: fewer says nothing about when.
PACE_FROM = 5
WORD = {"passed": "It passed", "failed": "It failed", "no_verdict": "It reached no verdict"}


def consequence(row: dict) -> str | None:
    """What the row's result changes, from its card: `if_pass` for a pass, `if_fail` for a fail.
    None when there is no card, no verdict either way, or the card says nothing changes."""
    key = {"passed": "if_pass", "failed": "if_fail"}.get(row.get("status"))
    text = str((row.get("card") or {}).get(key) or "").strip() if key else ""
    return None if not text or text.lower().startswith("nothing") else text


def _drifted(row: dict) -> bool:
    """A provisional row whose forward read drifted: the user decides (`forwardread`)."""
    return (row.get("forward_read") or {}).get("state") == DRIFT


def needs_decision(row: dict) -> bool:
    """A result nobody has acted on that asks for it: every pass, a fail that names a consequence, and
    a provisional row whose forward read drifted."""
    if row.get("acted"):
        return False
    if row.get("status") == PROVISIONAL:
        return _drifted(row)
    if row.get("status") not in ("passed", "failed"):
        return False
    return row["status"] == "passed" or consequence(row) is not None


def awaiting_decision(reg: dict) -> list[dict]:
    """The rows whose result awaits a decision, passes first, then the newest item first."""
    rows = [r for r in reg.get("hypotheses", []) if needs_decision(r)]
    rows.sort(key=lambda r: (r["status"] != "passed", -(r.get("id") or 0)))
    return [
        {**{k: r.get(k) for k in ("id", "study", "title", "status")}, "consequence": consequence(r)}
        for r in rows
    ]


def _about(check: dict, today: date) -> str:
    """When a collecting check reaches its count at the pace so far (", about <date>"), or ""."""
    n, need = check.get("n") or 0, check.get("min_obs") or 0
    try:
        days = (today - date.fromisoformat(str(check.get("since")))).days
    except ValueError:
        return ""
    if n < PACE_FROM or days <= 0 or n >= need:
        return ""
    return f", about {today + timedelta(days=math.ceil((need - n) * days / n))}"


def _short(check: dict) -> bool:
    """Whether a check has fewer sessions than it needs."""
    return (check.get("n") or 0) < (check.get("min_obs") or 0)


def _furthest_behind(checks: list[dict]) -> dict | None:
    """The collecting check with the smallest share of its count: the one the study waits for."""
    collecting = [c for c in checks if c.get("state") == COLLECTING]
    return min(collecting, key=lambda c: (c.get("n") or 0) / (c.get("min_obs") or 1), default=None)


def _acted_line(acted: dict) -> tuple[str, str]:
    where = acted.get("link") or acted.get("note") or ""
    if acted.get("state") == "proposed":
        return "you", f"Proposed, not yet done: {where}."
    return "nothing", f"{str(acted.get('state')).capitalize()}: {where}."


def waiting_on(
    row: dict,
    tasks: list[dict],
    *,
    forward: list[dict] | None = (),
    written: bool = False,
    has_script: bool = True,
    today: date | None = None,
    unqueued: str | None = None,
    has_chain: bool = True,
    reread: int | None = None,
    sample: dict | None = None,
) -> dict:
    """`{on, line}` for one register row. `tasks` are the study's queue rows; `forward` its forward
    checks (`forwardcheck.run`'s rows for the study), or None when they were not read, which is said
    and never passed off as no sessions; `written` says a result file is there with no verdict
    recorded; `has_script` that its first script exists in this checkout; `unqueued` why the
    auto-queue job could not queue it (`studyautoqueue.held`); `has_chain` that its first script
    declares a CHAIN (a tracker run by hand does not); `reread` its `REREAD_DAYS`, when it is read again;
    `sample` such a tracker's declared paper sample as counted (`forwardcheck.sample_count`), or None."""
    on, line = _waiting(
        row, tasks, forward, written, has_script, today or date.today(), unqueued, has_chain, reread, sample
    )
    return {"on": on, "line": line}


def _waiting(
    row, tasks, forward, written, has_script, today, unqueued=None, has_chain=True, reread=None, sample=None
) -> tuple[str, str]:
    status = row.get("status")
    mark = row.get("superseded_by")
    if isinstance(mark, dict) and isinstance(mark.get("by"), int) and status != "declared":
        return "nothing", f"Replaced by item {mark['by']}."
    if status == "retired":
        return "nothing", "Retired without a run."
    if status == "observation":
        return "nothing", "An observation: nothing runs."
    unread, forward = forward is None, list(forward or [])
    if status == PROVISIONAL:
        if row.get("acted"):
            return _acted_line(row["acted"])
        if _drifted(row):
            return "you", "Its forward read drifted below its history: decide what to do and record it."
        return "forward", "Its history passed: the sessions after its declaration confirm it."
    if status in VERDICTS:
        return _after_verdict(row, forward, today)
    # An open failure with no later run of its name (`by`): a name that failed twice is one job, and
    # its newest failure is the row to act on. The earliest step comes first.
    states = ((t, rq.failure_state(t, tasks) or {}) for t in tasks)
    t = min(
        (t for t, s in states if s.get("state") == "open" and not s.get("by")),
        key=lambda t: t["id"],
        default=None,
    )
    if t is not None:
        return "you", f"Step {t.get('step')} failed (task {t['id']}): retry it or set it aside."
    live = sorted((t for t in tasks if t.get("status") in rq.LIVE), key=lambda t: t["id"])
    if live:
        first = next((t for t in live if t["status"] == "running"), live[0])
        more = f"; {len(live) - 1} more queued" if len(live) > 1 else ""
        return "queue", f"{first['status'].capitalize()}: {first.get('step')}{more}."
    if written:
        return "you", "Its result is written: record the verdict."
    if row.get("forward") and not row.get("scripts"):
        return ("forward", "Paper sessions: not read here.") if unread else _forward_only(forward, today)
    if (back := back_of(row)) is not None:
        # Declared from a Builder search or a library result (#1772): no chain, one held-out test.
        tool = BACK[back[0]]
        if not tool["held_out"]:
            return "code", f"Declared from {tool['tool']}: its one held-out replay is not built yet."
        return "you", f"Declared from {tool['tool']}: run its one held-out test there."
    if not has_script:
        return "code", "Its script is not in this checkout yet."
    if not [t for t in tasks if t.get("status") != "cancelled"]:
        if not has_chain and sample:
            count = f"Paper {sample['unit']}: {sample['n']} of {sample['needed']}"
            if sample["n"] >= sample["needed"]:
                return "you", f"{count}: run its script and record the verdict."
            return "forward", f"{count}; then its script is run by hand."
        if not has_chain:
            return "forward", "Its script queues no chain: run it by hand once its declared sample is in."
        if unqueued:
            return "you", f"Not queued by itself: {unqueued.rstrip('.')}."
        return "you", "Declared and not queued: queue its chain."
    if reread:
        return "forward", f"Read again every {reread} days until its sample is in."
    return "you", "Its steps finished and no result is written: look at the last step."


def _unsound(forward: list[dict]) -> tuple[str, str] | None:
    """A forward block that cannot be judged as declared: the declaration needs a person."""
    bad = [p for c in forward if c.get("state") == INVALID for p in c.get("problems") or ["no reason given"]]
    return ("you", f"Its forward block is unsound: {'; '.join(bad)}.") if bad else None


def _forward_only(forward: list[dict], today: date) -> tuple[str, str]:
    if not forward:
        return "forward", "Paper sessions: none read yet."
    if _unsound(forward):
        return _unsound(forward)
    behind = _furthest_behind(forward)
    if behind is None:
        states = ", ".join(sorted({str(c.get("state")) for c in forward}))
        return "you", f"Its forward read is in ({states}): record the verdict."
    if not _short(behind):
        return "you", f"Its forward check cannot be read: {behind.get('why') or 'no reason given'}."
    return "forward", f"Paper sessions: {behind['n']} of {behind['min_obs']}{_about(behind, today)}."


def _after_verdict(row: dict, forward: list[dict], today: date) -> tuple[str, str]:
    if row.get("acted"):
        return _acted_line(row["acted"])
    if _unsound(forward):
        return _unsound(forward)
    behind = _furthest_behind(forward)
    if behind is not None and _short(behind):
        return "forward", (
            f"Confirming on paper: {behind['n']} of {behind['min_obs']} sessions{_about(behind, today)}."
        )
    # Only a pass has a paper arm held against its backtest; the worse reading is the one named.
    states = {c.get("state") for c in forward} if row.get("status") == "passed" else set()
    against = next((s for s in (KILL, DRIFT) if s in states), None)
    if against:
        return "you", f"Paper reads {against} against the backtest: decide what to do and record it."
    if needs_decision(row):
        return "you", f"{WORD[row['status']]}: decide what to do and record it."
    return "nothing", "Closed: no consequence is named."

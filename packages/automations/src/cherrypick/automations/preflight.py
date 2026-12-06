"""Whether a stored history can price an automation, read before a replay starts (#1703).

A replay the store cannot price fails slowly and quietly: it runs its whole length and reports skips or
modeled closes. This samples a few sessions of the window, on each weekday the automation trades and
never a half day, and asks the engine's own readers what the replay would ask:

- `data`: the store holds a minute in its entry window and a snapshot there (spot, a close before);
- `expiry`: its expiry rule names a listed expiry, and `far_expiry` its far rule, where it has far legs
  (a calendar-day far expiry with no tolerance never resolves on some weekdays);
- `strikes`: its strike rules place every leg on a listed strike, the far legs on the far expiry;
- `price`: the legs price, at a believable mid;
- `size`: one contract fits its size rule (`sizing.base`, before compounding has moved anything);
- `close`: where it closes before its expiry (`exit.close_before_expiry_min`), the store holds a minute
  of that session when the close is due, and every leg is in the band of strikes held there, read
  through the chain the replay's close reads (`engine.held_chain`, a deep in-the-money near leg at its
  intrinsic value included). Whether the close then fills is the market's answer, not the store's: a
  leg worth nothing at its expiry settles at the print, as the replay settles it.

Each check reads the entry minute's snapshot as the driver builds it (`driver.snapshot_at`, an empty
book) and `engine.structure`, which places the legs without the timing, limits, event skips and gates,
so a session the automation's own rules would pass over is still read. A check fails on a session when
its reader says no; one that cannot be read (every check after a failed one, or the close of an expiry
past the window's last session) counts as `unread`, never as a pass. `refuse` is set when a check fails
on more than `1 - entries.ENTRY_FLOOR` of the sessions it read: that check alone would remove most
entries.

Read-only and deterministic: the same history gives the same answer, and nothing is written.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from cherrypick.core import calendar as cal

from . import driver, engine, entries, feed, paper_loop, pricing, sizing
from .model import Entry

#: Sessions read on each weekday the automation trades, spread evenly through the window.
PER_WEEKDAY = 3
CHECKS = ("data", "expiry", "strikes", "price", "size", "close")
#: `engine.structure`'s reasons, by the check that gave them.
_STRUCTURE = {
    "no_expiry": "expiry",
    "no_far_expiry": "expiry",
    "unpriced": "price",
    "unrealistic_price": "price",
}


def sample(sessions: list[str], weekdays, per: int = PER_WEEKDAY) -> list[str]:
    """Up to `per` sessions on each of `weekdays`, evenly spread through `sessions`, half days left out;
    in date order."""
    out: set[str] = set()
    for wd in sorted(set(weekdays)):
        days = [
            s
            for s in sessions
            if date.fromisoformat(s).weekday() == wd and not cal.is_early_close(date.fromisoformat(s))
        ]
        if not days:
            continue
        if len(days) <= per:
            out.update(days)
            continue
        step = (len(days) - 1) / (per - 1) if per > 1 else 0
        out.update(days[round(i * step)] for i in range(per))
    return sorted(out)


def _entry_minute(arm: dict, history, session: str) -> int | None:
    lo, hi = feed.entry_window(arm)
    return next((m for m in history.minutes(session) if lo <= m <= hi), None)


def _close_minute(arm: dict, history, session: str) -> int | None:
    """The first stored minute of `session` at which the close before expiry is due, or None."""
    before = (arm.get("exit") or {}).get("close_before_expiry_min")
    close = paper_loop.close_minute(date.fromisoformat(session))
    return next((m for m in history.minutes(session) if m >= close - before), None)


def read_session(
    arm: dict, history, session: str, *, last: str, events=None, vix_daily=None, volumes=None
) -> dict:
    """Each check's answer on one session: True, False, or None when it could not be read, and `why`,
    the reason each failed check gave. `last` is the window's last session: a close after it is not
    read."""
    out: dict = {**dict.fromkeys(CHECKS), "why": {}}
    minute = _entry_minute(arm, history, session)
    snap = (
        None
        if minute is None
        else driver.snapshot_at(
            [arm],
            history,
            session,
            minute,
            driver.Book(),
            events=events,
            vix_daily=vix_daily,
            volumes=volumes,
        )
    )
    out["data"] = snap is not None
    if snap is None:
        out["why"]["data"] = "no_entry_minute" if minute is None else "no_snapshot"
        return out
    s = engine.structure(arm, snap)
    why = s.get("why")
    failed = None
    if why:
        failed = "strikes" if str(why).startswith("strike:") else _STRUCTURE.get(why)
    for check in ("expiry", "strikes", "price"):
        if failed == check:
            out[check] = False
            out["why"][check] = why
            return out
        out[check] = True
    if why:  # a reason no check names (an undefined risk): the price check's, and nothing after it
        out["price"] = False
        out["why"]["price"] = why
        return out
    budget = arm.get("budget") or {}
    out["size"] = (
        sizing.base(arm["size"], s["max_loss"], allocation=sizing.allocation_of(arm["size"], budget)) >= 1
    )
    if not out["size"]:
        out["why"]["size"] = "size"
        return out
    if (arm.get("exit") or {}).get("close_before_expiry_min") is None:
        return out
    expiry = s["expiry"]
    if expiry > last:
        return out
    at = _close_minute(arm, history, expiry)
    if at is None:
        out["close"] = False
        out["why"]["close"] = "no_close_minute"
        return out
    entry = Entry(
        arm=arm["name"],
        session=session,
        minute=minute,
        expiry=expiry,
        legs=s["legs"],
        quantity=1,
        prices=s["prices"],
        max_loss=s["max_loss"],
        max_profit=s["max_profit"],
        spot=snap.spot,
        slippage=dict.fromkeys(pricing.KINDS, 0.0),
        fees_open=0.0,
    )
    shut = driver.snapshot_at(
        [arm],
        history,
        expiry,
        at,
        driver.Book(),
        events=events,
        vix_daily=vix_daily,
        expiries=driver.held_expiries(entry),
        volumes=volumes,
    )
    chain = None if shut is None else engine.held_chain(entry, shut, closing=True)
    out["close"] = chain is not None and pricing.quotes_for(entry.legs, chain) is not None
    if not out["close"]:
        out["why"]["close"] = "no_snapshot" if shut is None else "not_in_band"
    return out


def check(
    arm: dict, history, sessions: list[str], *, days: list[str] | None = None, tick=None, **reads
) -> dict:
    """The pre-flight of `arm` over `sessions` (the window the replay will run): the sessions read,
    each check's passes, fails and unread sessions with the reasons it failed on, the failing share of
    those it read, and whether any check fails on most of them (`refuse`). `tick(session)` is called as
    each session is read, for a caller's progress; `days`, the sample when the caller has drawn it."""
    days = sample(sessions, arm["weekdays"]) if days is None else days
    rows = []
    for d in days:
        rows.append({"session": d, **read_session(arm, history, d, last=sessions[-1], **reads)})
        if tick is not None:
            tick(d)
    limit = 1 - entries.ENTRY_FLOOR
    out: dict = {"arm": arm["name"], "sessions": days, "checks": {}, "refuse": []}
    for c in CHECKS:
        passed = sum(1 for r in rows if r[c] is True)
        failed = [r for r in rows if r[c] is False]
        read = passed + len(failed)
        share = round(len(failed) / read, 4) if read else None
        reasons = Counter(r["why"][c] for r in failed)
        out["checks"][c] = {
            "passed": passed,
            "failed": len(failed),
            "read": read,
            "unread": len(rows) - read,
            "fail_share": share,
            "reasons": dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
            "failed_on": [r["session"] for r in failed],
        }
        if share is not None and share > limit:
            out["refuse"].append(c)
    return out


def words(report: dict) -> list[str]:
    """One line per check that failed anywhere, and one when no session was sampled."""
    lines = []
    for c, r in report["checks"].items():
        if r["failed"]:
            why = ", ".join(f"{k} {v}" for k, v in r["reasons"].items())
            failed = f"{c} failed on {r['failed']} of {r['read']} sampled sessions"
            lines.append(f"{report['arm']}: {failed} ({why})")
    if not report["sessions"]:
        lines.append(f"{report['arm']}: no session of the window falls on a weekday it trades")
    return lines

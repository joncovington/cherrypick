"""The console's Groups pages: every group and every automation with the state it is in, and the check of
a change to them.

A group is a set of like automations switched as one (`config.groups`): its switch, its start, its
allocation and cap and each member's share. Membership is each automation's own `group` key, and each
automation has its own switch (`enabled`) and may have a start. This module owns all of it, so the
orchestrator's writer (`orchestrator.groupedit`) never reads them: it asks `check` and writes what that
returns, the `groups` block whole, each moved automation's `group` and each switched one's `enabled` and
`start`.

**State.** An automation enters on its days only when three things hold: its own switch is on, its group
(if it has one) is on, and its start has come (its own, or its group's when later: `config.apply_groups`).
`view` names, for each automation, the one that does not hold: `off_own`, `off_group`, `waiting` (with the
date), or `on`. An automation in no group answers to its own switch alone. A retired automation
(`arms` docstring: `retired`) is `retired` whatever its switches say, and `check` refuses to switch it on:
it is reinstated on its own page (`cli retire-check`), and stays off until switched on after that.

**Its shape.** Each automation carries the curve of its generic shape (`sketch.sketch`), drawn from its
rule alone, so a page can show the trade beside its name without a session.

**A group's budget.** `view` gives each group the budget its next session carries, the budget today,
any change waiting on a date, and the suggestion `budgets.suggested` makes from its members. Once a group
has run (its start has come), `check` never rewrites the budget it ran on: a different budget becomes a
dated change (`budget_changes`) from the next session, replacing one already waiting, and the same budget
as today's drops a waiting one. A group that has not run yet takes the budget as given.

**A share leaves with its automation.** A share is a member's slice, and the loop refuses one for an
automation outside the group, so an automation moved out of a group takes its share with it: `check`
drops it from that group's budget, today's, every dated change and one waiting alike (membership is the
config's now, so the group's record no longer reads that automation either), and says so.

**Switching on starts today while its entry is still ahead.** An automation switched on by a change (or set
trading by a move: out of a group that is off, into one that is on) is given today as its start when today is
a trading day and its first entry window opens more than the stream lead (`stream_lead_minutes`) from now, so
its chain is asked for in time and it has missed nothing that day; else the next trading day (`start_for`); a
13:00 close takes no new entries, so it is never a first session. It keeps a later start, and one that has
come when it starts today anyway, so a group or an automation switched back on keeps the date its record began
(`_stamp`). A group switched on starts today only when every member it switches on would (`_group_start`). An
automation with a forward rule keeps the start its rule reads from, and `check` says so. A budget change still
starts at the next session, the first one not yet open: today's before the 09:30 ET open, else the next
trading day's (`next_session`), so no session runs on two budgets. `view` and `check` read the clock when
given no `today`; a `today` given as a date is read as after that day's close, so everything starts the next
trading day.

**An automation's own start** is set by `starts` (`{automation: date}`): any date from the first session it
could still start (`start_for`), so a start set by hand never begins after an entry it missed; one with a
forward rule is never moved once its start has come, since its rule reads from it (`_start_problems`). A start
set with a switch on is the one written.

**What a move carries.** `check` gives each move its `cautions`, which a page shows beside the save: the
automation's record goes with it (a group is read over its members now, past sessions included), any
position it holds counts against its new group's cap from the save, and a new group with a budget was not
sized for it (no share there, only the cap; the suggested allocation it would carry).

`check` lays a proposal over the config and loads it as the loop would (`config.load_arms`), so every rule
the loop applies (a group no automation belongs to switched on, a share for an outsider, shares over 100,
a share of nothing) is refused here by the same code. Writes nothing.
"""

from __future__ import annotations

import copy
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import signallib

from . import arms as arms_mod
from . import budgets, feed
from . import config as config_mod
from . import sketch as sketch_mod

#: The keys a group's spec may carry from the page: the file's, less the dated changes this module writes.
SPEC_KEYS = config_mod.GROUP_KEYS - {"budget_changes"}
STATES = ("on", "waiting", "off_group", "off_own", "retired")
#: The regular session's open, ET: a switch made before it on a trading day starts that day.
OPEN = time(9, 30)
ET = ZoneInfo("America/New_York")


def today_et() -> date:
    return now_et().date()


def now_et() -> datetime:
    return datetime.now(ET)


def has_run(spec: dict, today: date) -> bool:
    """Whether a group (a `config.groups` row) has begun: switched on with no start, or its start come.
    From then on its budget changes only on a date."""
    start = spec.get("start")
    return bool(spec.get("enabled")) and start is None or (start is not None and start <= today.isoformat())


def _budget_of(spec: dict) -> dict:
    return {k: spec[k] for k in config_mod.BUDGET_KEYS if k in spec}


def _as_et(when: datetime) -> datetime:
    """`when` in ET; a naive datetime is taken as ET already, never as the host's zone."""
    return when.replace(tzinfo=ET) if when.tzinfo is None else when.astimezone(ET)


def next_session(when: date) -> date:
    """The first session not yet open at `when`: that day's on a trading day before the open, else the next
    trading day's. A plain date is read as after its open, so a switch made that day starts the next one."""
    if not isinstance(when, datetime):
        return cal.next_trading_day(when)
    when = _as_et(when)
    if cal.is_trading_day(when.date()) and when.time() < OPEN:
        return when.date()
    return cal.next_trading_day(when.date())


def start_for(arm: dict, when: date, lead: int) -> date:
    """The first session `arm`, switched on at `when`, may enter: today on a trading day while its first entry
    window opens more than `lead` minutes from now, else the next trading day. A 13:00 close is no first
    session: it takes no new entries. A plain date is after its close."""
    if not isinstance(when, datetime):
        return cal.next_trading_day(when)
    when = _as_et(when)
    day = when.date()
    ahead = when.hour * 60 + when.minute < feed.entry_window(arm)[0] - lead
    if cal.is_trading_day(day) and not cal.is_early_close(day) and ahead:
        return day
    return cal.next_trading_day(day)


def _later(a: str | None, b: str) -> str:
    return a if a is not None and a > b else b


def _on_from(arm: dict, when: date, lead: int) -> str | None:
    """The start switching `arm` on at `when` gives it (`check`'s rule)."""
    if arm.get("forward") is not None:
        return arm.get("start")
    return _later(arm.get("start"), start_for(arm, when, lead).isoformat())


def _group_start(members: list[dict], when: date, lead: int) -> str:
    """A group switched on at `when`: today only when every member it sets trading may start today (one
    with a forward rule keeps its own start), else the next trading day."""
    starts = [start_for(a, when, lead) for a in members if a.get("forward") is None]
    return (max(starts) if starts else next_session(when)).isoformat()


def _stamp(start: str | None, begin: str, today: date) -> str | None:
    """The start a switch on writes over `start`, or None to keep it: a later start is kept, and so is one
    that has come when the switch starts today anyway (a group or automation that has run keeps the date
    its record began)."""
    if start is not None and (start >= begin or (begin == today.isoformat() and start <= begin)):
        return None
    return begin


def _why(begin: str, today: date) -> str:
    return "today: its entry is still ahead" if begin == today.isoformat() else "the next session"


def _clock(today: date | None) -> tuple[date, date]:
    """(the day, its next session) for `today`, a date, a datetime or None (now, ET)."""
    when = today if today is not None else now_et()
    if isinstance(when, datetime):
        when = _as_et(when)
        return when.date(), next_session(when)
    return when, next_session(when)


def _own_arms(config: dict) -> dict[str, dict]:
    """Each automation as its own config resolves it, before any group switches it off."""
    overrides = config_mod.arm_overrides(config)
    if signallib.refs(overrides):
        overrides, _ = signallib.resolve(overrides, signallib.load())
    return arms_mod.load_arms(overrides)


def _state(own: dict, effective: dict, group_on: bool, today: date) -> tuple[str, str | None]:
    if own.get("retired"):
        return "retired", None
    if not own.get("enabled", True):
        return "off_own", None
    if own.get("group") is not None and not group_on:
        return "off_group", None
    start = effective.get("start")
    if start and start > today.isoformat():
        return "waiting", start
    return "on", None


def view(config: dict, today: date | datetime | None = None) -> dict:
    """{"today", "next_session", "counts": {state: n}, "groups": [{name, enabled, start?, allocation?,
    max_risk?, shares?, members: [...]}], "ungrouped": [...]}, each automation as {name, enabled (its own
    switch), start (its own), state, from (the date a `waiting` one starts), on_from (the start a switch
    on now gives it: `start_for`, or a later start it has, or its own with a forward rule), earliest (the
    first date its own start may be set to: `start_for`), verdict, symbol,
    shipped, forward}; each group's `on_from` is the start switching it on now gives, its members switched on
    as they are (`_group_start`). `next_session` is when a budget change starts. `today` is a date, a
    datetime, or None for now (`_clock`)."""
    when = today if today is not None else now_et()
    today, first = _clock(when)
    lead = int(config_mod.defaults(config)["stream_lead_minutes"])
    own = _own_arms(config)
    effective = config_mod.load_arms(config)
    switches = config_mod.groups(config, today)
    groups: dict[str, dict] = {}
    ungrouped = []
    counts = dict.fromkeys(STATES, 0)
    for name, arm in sorted(own.items()):
        g = arm.get("group")
        spec = switches.get(g, {"enabled": True}) if g is not None else {"enabled": True}
        state, start_from = _state(arm, effective[name], spec["enabled"], today)
        counts[state] += 1
        row = {
            "name": name,
            "enabled": bool(arm.get("enabled", True)),
            "start": arm.get("start"),
            "state": state,
            "from": start_from,
            "verdict": (arm.get("register") or {}).get("verdict"),
            "symbol": arm.get("symbol"),
            "shipped": name in arms_mod.ARMS,
            "forward": arm.get("forward") is not None,
            "on_from": _on_from(arm, when, lead),
            "earliest": start_for(arm, when, lead).isoformat(),
            "retired": arm.get("retired") or None,
            "shape": _shape(arm),
        }
        if g is None:
            ungrouped.append(row)
            continue
        entry = groups.setdefault(g, {"name": g, **_group_row(spec, today, first), "members": []})
        entry["members"].append(row)
    for g, spec in switches.items():  # a group kept with no automation yet: listed, off
        groups.setdefault(g, {"name": g, **_group_row(spec, today, first), "members": []})
    for row in groups.values():
        row["suggested"] = budgets.suggested({m["name"]: own[m["name"]] for m in row["members"]})
        trading = [own[m["name"]] for m in row["members"] if m["enabled"] and not m["retired"]]
        row["on_from"] = _later(row.get("start"), _group_start(trading, when, lead))
    return {
        "today": today.isoformat(),
        "next_session": first.isoformat(),
        "counts": counts,
        "groups": [groups[g] for g in sorted(groups)],
        "ungrouped": ungrouped,
    }


def _shape(arm: dict) -> dict | None:
    """The generic shape's curve and whether it is to scale, for a small drawing; None when it has no legs."""
    try:
        s = sketch_mod.sketch(arm)
    except (KeyError, ValueError, TypeError):
        return None
    return {"curve": s["curve"], "exact": s["exact"]} if s["curve"] else None


def _group_row(spec: dict, today: date, next_day: date) -> dict:
    """A group as the page edits it: its switch and start, the budget its next session carries (what a
    change starts from), and `budget`: {"today", "pending" (a change waiting on a date, or None), "dated"
    (whether a change is dated: the group has run), "history"}."""
    first = next_day.isoformat()
    row = {k: v for k, v in spec.items() if k not in ("budget_history", *config_mod.BUDGET_KEYS)}
    row.update(config_mod.budget_at(spec, first))
    later = [b for b in config_mod.history(spec) if b["from"] is not None and b["from"] > today.isoformat()]
    row["budget"] = {
        "today": _budget_of(spec),
        "pending": later[-1] if later else None,
        "dated": has_run(spec, today),
        "history": config_mod.history(spec) if "budget_history" in spec else [],
    }
    return row


def _group_name(v) -> bool:
    return isinstance(v, str) and v.strip() == v != "" and not v.startswith("_")


def _without_shares(budget: dict, names: set[str]) -> dict:
    """`budget` (a spec, a dated change or a `config.groups` row) with the shares of `names` dropped, and
    `shares` dropped whole when none is left."""
    shares = budget.get("shares")
    if not isinstance(shares, dict) or not names & set(shares):
        return budget
    out = {**budget, "shares": {m: v for m, v in shares.items() if m not in names}}
    if not any(not str(m).startswith("_") for m in out["shares"]):
        del out["shares"]
    return out


def _leaving(g: str, kept: dict, current: dict | None, names: set[str]) -> tuple[dict, dict | None]:
    """The file's spec and the loaded row of group `g` with the shares of `names`, its leavers, dropped
    from the budget it began with and from every dated change."""
    if not names:
        return kept, current
    kept = _without_shares(kept, names)
    if isinstance(kept.get("budget_changes"), list):
        kept = {
            **kept,
            "budget_changes": [
                _without_shares(c, names) if isinstance(c, dict) else c for c in kept["budget_changes"]
            ],
        }
    if current is not None:
        current = _without_shares(current, names)
        if "budget_history" in current:
            current = {
                **current,
                "budget_history": [_without_shares(b, names) for b in current["budget_history"]],
            }
    return kept, current


def _dated(g: str, spec: dict, kept: dict, current: dict, first: str, notes: list[str]) -> dict:
    """A group that has run: the budget it began with and the changes before `first` kept as they are, and
    the page's budget, when it differs from what `first` would carry, as a change from `first` (module
    docstring)."""
    want = config_mod._budget(f"groups.{g}", spec)
    out = {k: v for k, v in spec.items() if k not in config_mod.BUDGET_KEYS}
    out.update({k: kept[k] for k in config_mod.BUDGET_KEYS if k in kept})
    changes = [b for b in config_mod.history(current)[1:] if b["from"] < first]
    if want != config_mod.budget_at(
        {"budget_history": [{"from": None, **_budget_of(kept)}, *changes]}, first
    ):
        changes.append({"from": first, **want})
        notes.append(
            f"{g}'s budget changes from {first}, the next session; it ran on the one before until then"
        )
    if changes:
        out["budget_changes"] = changes
    return out


def _start_problems(name: str, day, arm: dict | None, when: date, today: date, lead: int) -> list[str]:
    """What is wrong with setting `name`'s own start to `day`: a date from the first session it could still
    start (`start_for`); never one that moves a forward rule's start once it has come."""
    where = f"starts.{name}"
    if arm is None:
        return [f"{where}: no such automation"]
    try:
        ok = isinstance(day, str) and date.fromisoformat(day).isoformat() == day
    except ValueError:
        ok = False
    if not ok:
        return [f"{where}: a date, YYYY-MM-DD"]
    if day == arm.get("start"):
        return []
    if arm.get("retired"):
        return [f"{where}: retired; reinstate it on its own page first"]
    held = arm.get("start")
    if arm.get("forward") is not None and held is not None and held <= today.isoformat():
        return [f"{where}: its forward rule reads from {held}, which has come"]
    earliest = start_for(arm, when, lead).isoformat()
    if day < earliest:
        return [f"{where}: the earliest it can start is {earliest}"]
    return []


def check(config: dict, proposal: dict, today: date | datetime | None = None) -> dict:
    """A proposal `{"groups": {group: spec}, "members": {automation: group or null}, "switches":
    {automation: true|false}, "starts": {automation: date}}` checked as the loop would load it. `members`,
    `switches` and `starts` (optional) name only the automations that change; `groups` gives every group
    that will have members, each spec whole (enabled required; allocation, max_risk, shares, start optional).

    Returns {"ok": True, "problems", "block": the `groups` block to write, "moves": {automation: group or
    null}, "switches": {automation: {"enabled"?, "start"?}}, "notes", "after": the view as it would be}.
    `block` keeps the file's notes (`_`-prefixed keys) and every group the proposal gives, one with no
    members included (it must be off); a group the proposal leaves out is deleted. A group or an
    automation switched on gets its start by the module docstring's rule. With problems, nothing in it is
    to be written."""
    if not isinstance(proposal, dict):
        return {"ok": False, "error": "proposal: an object with groups, members and switches"}
    specs = proposal.get("groups")
    moves = proposal.get("members") or {}
    flips = proposal.get("switches") or {}
    starts = proposal.get("starts") or {}
    if not all(isinstance(x, dict) for x in (specs, moves, flips, starts)):
        return {"ok": False, "error": "proposal: groups, members, switches and starts are objects"}
    when = today if today is not None else now_et()
    today, first_day = _clock(when)
    first = first_day.isoformat()
    lead = int(config_mod.defaults(config)["stream_lead_minutes"])

    problems: list[str] = []
    own = _own_arms(config)
    for name, g in moves.items():
        if name not in own:
            problems.append(f"members.{name}: no such automation")
        elif g is not None and not _group_name(g):
            problems.append(f"members.{name}: a group name, or null for none")
    for name, on in flips.items():
        if name not in own:
            problems.append(f"switches.{name}: no such automation")
        elif not isinstance(on, bool):
            problems.append(f"switches.{name}: true or false")
        elif on and own[name].get("retired"):
            problems.append(f"switches.{name}: retired; reinstate it on its own page first")
    for name, day in starts.items():
        problems += _start_problems(name, day, own.get(name), when, today, lead)
    starts = {n: d for n, d in starts.items() if d != (own.get(n) or {}).get("start")}
    placed = {n: (moves[n] if n in moves else a.get("group")) for n, a in own.items()}
    used = {g for g in placed.values() if g is not None}
    for g in sorted(used - set(specs)):
        problems.append(f"groups.{g}: has members, so say whether it is on")
    for g, spec in specs.items():
        if not _group_name(g):
            problems.append(f"groups.{g}: a group name")
        elif not isinstance(spec, dict) or set(spec) - SPEC_KEYS:
            extra = sorted(set(spec) - SPEC_KEYS) if isinstance(spec, dict) else []
            problems.append(
                f"groups.{g}: " + (f"unknown key {extra[0]!r}" if extra else "an object with enabled")
            )
    if problems:
        return {
            "ok": True,
            "problems": problems,
            "block": None,
            "moves": {},
            "switches": {},
            "notes": [],
            "after": None,
        }

    notes: list[str] = []
    current = config_mod.groups(config, today)
    raw = config.get("groups") if isinstance(config.get("groups"), dict) else {}
    block: dict = {k: v for k, v in raw.items() if k.startswith("_")}
    for g in sorted(set(specs) | used):
        kept = raw.get(g) if isinstance(raw.get(g), dict) else {}
        leavers = {n for n, a in own.items() if a.get("group") == g and placed[n] != g}
        held = {
            m
            for b in [kept, *(kept.get("budget_changes") or [])]
            if isinstance(b, dict) and isinstance(b.get("shares"), dict)
            for m in b["shares"]
        }
        for n in sorted(leavers & held):
            notes.append(f"{n}'s share of {g} goes with it: a share is a member's")
        kept, row = _leaving(g, kept, current.get(g), leavers)
        spec = {**{k: v for k, v in kept.items() if k.startswith("_")}, **_without_shares(specs[g], leavers)}
        if row is not None and "compound" not in spec and "allocation" in spec:
            # The page does not edit `compound`, so a save keeps the group's: it never turns it off.
            carried = config_mod.budget_at(row, first)
            if "compound" in carried:
                spec["compound"] = carried["compound"]
        if row is not None and has_run(row, today):
            spec = _dated(g, spec, kept, row, first, notes)
        was_on = current.get(g, {"enabled": g in {a.get("group") for a in own.values()}})["enabled"]
        if spec.get("enabled") is True and not was_on:
            trading = [
                a
                for n, a in own.items()
                if placed[n] == g and not a.get("retired") and flips.get(n, bool(a.get("enabled", True)))
            ]
            begin = _group_start(trading, when, lead)
            kept = spec.get("start")
            if _stamp(kept, begin, today) is not None:
                spec["start"] = begin
                notes.append(f"{g} switches on from {begin}, {_why(begin, today)}")
            elif kept < begin:
                notes.append(f"{g} switches on today and keeps its start {kept}")
        block[g] = spec

    moved = {n: g for n, g in moves.items() if g != own[n].get("group")}
    switched: dict[str, dict] = {}
    for n, on in flips.items():
        if on == bool(own[n].get("enabled", True)):
            continue
        entry: dict = {"enabled": on}
        if n in starts:  # a start set with the switch is the one written, on or off
            entry["start"] = starts[n]
            notes.append(f"{n} switches {'on' if on else 'off'}; its start becomes {starts[n]}")
        elif on:
            if own[n].get("forward") is not None:
                notes.append(f"{n} keeps its start {own[n].get('start')}: its forward rule reads from it")
            else:
                begin = start_for(own[n], when, lead).isoformat()
                kept = own[n].get("start")
                if _stamp(kept, begin, today) is not None:
                    entry["start"] = begin
                    notes.append(f"{n} switches on from {begin}, {_why(begin, today)}")
                elif kept < begin:
                    notes.append(f"{n} switches on today and keeps its start {kept}")
        switched[n] = entry
    for n, day in sorted(starts.items()):
        if n not in switched:
            switched[n] = {"start": day}
            notes.append(f"{n} starts {day}")

    for n, g in sorted(moved.items(), key=lambda x: x[0]):
        a = own[n]
        old = a.get("group")
        if a.get("retired") or n in switched or not a.get("enabled", True):
            continue
        was_trading = old is None or current.get(old, {"enabled": True})["enabled"]
        spec = block.get(g) if g is not None else None
        # The block as written, read before it is checked: a bad one is the load's problem below.
        joins = g is None or (
            isinstance(spec, dict) and spec.get("enabled") is True and str(spec.get("start") or "") < first
        )
        if was_trading or not joins:
            continue
        if a.get("forward") is not None:
            notes.append(f"{n} keeps its start {a.get('start')}: its forward rule reads from it")
        elif _stamp(a.get("start"), begin := start_for(a, when, lead).isoformat(), today) is not None:
            switched[n] = {"enabled": True, "start": begin}
            notes.append(f"{n} trades in {g or 'no group'} from {begin}, {_why(begin, today)}")

    trial = copy.deepcopy(config)
    trial["groups"] = block
    key = next((k for k in config_mod.REGISTRY_KEYS if isinstance(trial.get(k), dict)), "automations")
    entries = trial.setdefault(key, {})
    for n, g in moved.items():
        entries[n] = {**(entries.get(n) or {}), "group": g}
    for n, entry in switched.items():
        entries[n] = {**(entries.get(n) or {}), **entry}
    try:
        config_mod.load_arms(trial)
    except ValueError as exc:
        problems.extend(str(exc).split("; "))
    if problems:
        return {
            "ok": True,
            "problems": problems,
            "block": None,
            "moves": {},
            "switches": {},
            "notes": [],
            "after": None,
        }
    after = view(trial, when)
    after_groups = config_mod.groups(trial, today)
    return {
        "ok": True,
        "problems": [],
        "block": block,
        "moves": moved,
        "switches": switched,
        "notes": notes,
        "cautions": _cautions(own, moved, after_groups, after),
        "after": after,
    }


def _money(v: float) -> str:
    return f"${v:,.0f}"


def _cautions(own: dict, moved: dict, after_groups: dict, after: dict) -> list[str]:
    """What each move carries beyond the move (module docstring), in words a page shows as they are."""
    suggested = {r["name"]: (r.get("suggested") or {}).get("allocation") for r in after["groups"]}
    out = []
    for n, g in sorted(moved.items(), key=lambda x: x[0]):
        old = own[n].get("group")
        out.append(
            f"{n}'s record moves with it: {old or 'no group'} and {g or 'no group'} are read over their"
            " members now, so both groups' figures change, past sessions included"
        )
        if g is None:
            continue
        spec = after_groups[g]
        if "max_risk" in spec:
            out.append(f"Any position {n} holds counts against {g}'s cap from the save")
        if "allocation" in spec or "max_risk" in spec:
            total = suggested.get(g)
            out.append(
                f"{g}'s budget was not sized for {n}: it has no share there, only the group's cap"
                + (f"; the suggested allocation becomes {_money(total)}" if total is not None else "")
            )
    return out

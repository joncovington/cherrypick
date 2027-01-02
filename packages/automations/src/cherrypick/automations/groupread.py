"""Each automation group read as one unit: what it earned and how far it fell against its allocation, the
most risk it held at once against its cap, the entries its cap or a member's share refused, and how
closely its members' results move together. Pure over the ledger's rows and the config.

- **The group's line** is `analytics`' line over its members' closed trades, stacked as sized, with the
  running net after each one (`curve`) and the stretch of it that was the drawdown (`fall`), so the
  console's performance and costs pages can show a group as they show an automation. Membership is the
  config's now: an automation moved between groups takes its history with it.
- **Against its allocation**: the net and the drawdown as a share of the allocation, each trade's net
  read against the allocation the group carried on the session it closed (`config.budget_at`) and the
  shares added, never compounded (the configured figure, a group's allocation being fixed). With one
  allocation throughout
  this is the net over it; a dated change (`budget_changes`) moves the denominator from its session on
  and never restates the sessions before it. A trade closed on a session with no allocation is not
  counted, and `since` says where the counted ones begin. None when no session carried one.
- **Risk at once** is each position's `capital` (its maximum loss at the mid, the measure the cap reads),
  summed over the positions open on a session: from the session it entered through the session it
  closed, or still open. The peak is read at the sessions something entered, where the sum can rise. A
  position closed earlier in the session another entered counts with it, so the figure is an upper
  bound at a session's grain. The same is read per member against its share of the cap.
- **Refused**: the sessions a member missed with a group's rule as its last reason, by which rule bound:
  the risk cap (`cap`) or the member's share of it (`share`), the one with less room in the check's own
  reading; the group's entries in a session (`per_day`); its open positions (`max_open`); or its
  exclusion (`same_side`). As with the entry funnel, a session counts by its last try.
- **Together**: `core.portfolio` over the members' net per session (by the session each trade closed):
  each pair's correlation both ways, the effective number of members, and how much combining cut the
  drawdown. Every figure carries the periods behind it and `thin` under `core.portfolio.MIN_PERIODS`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from cherrypick.core import portfolio as core_portfolio

from . import analytics, words
from . import config as config_mod

NO_GROUP = None


def largest_fall(running: list[float]) -> dict | None:
    """The points of `running` the largest fall runs between, as `analytics.drawdown` measures it: {"start":
    the index it fell from, None where that is the zero before the first trade, "end"}; None where it never
    fell."""
    peak, at, worst, best = 0.0, None, 0.0, None
    for i, v in enumerate(running):
        if v > peak:
            peak, at = v, i
        if round(peak - v, 2) > worst:
            worst, best = round(peak - v, 2), {"start": at, "end": i}
    return best


def line(rows: list[dict]) -> dict:
    """`analytics`' line with the running net after each closed trade, in exit order, and its largest fall."""
    ordered = sorted(rows, key=lambda r: (r["exit_session"] or "", r["entry_session"], r["arm"]))
    run, curve = 0.0, []
    for r in ordered:
        run += float(r["net_pnl"])
        curve.append({"x": r["exit_session"], "y": round(run, 2)})
    return {**analytics._line(ordered), "curve": curve, "fall": largest_fall([p["y"] for p in curve])}


def peak_risk(positions: list[dict]) -> dict | None:
    """The most `capital` held at once over `positions`, at a session's grain, and the session."""
    starts = sorted({p["entry_session"] for p in positions if p.get("entry_session")})
    best: tuple[float, str] | None = None
    for s in starts:
        held = sum(
            float(p.get("capital") or 0.0)
            for p in positions
            if p["entry_session"] <= s
            and (p.get("status") == "open" or not p.get("exit_session") or s <= p["exit_session"])
        )
        if best is None or held > best[0]:
            best = (round(held, 2), s)
    return None if best is None else {"peak": best[0], "session": best[1]}


def detail_value(detail: str | None):
    """The `value` a check kept in a refusal's detail; None where there is none or it does not read."""
    try:
        return (json.loads(detail) if detail else {}).get("value")
    except (ValueError, AttributeError):
        return None


def bound_by(value) -> str:
    """Which cap a `group_risk` refusal hit: `cap` (the group's) or `share` (the member's), from the
    check's own reading {key: [held, limit]}; `unknown` where the detail does not say."""
    read = (value.get("group") if isinstance(value, dict) else None) or {}
    if not isinstance(read, dict):
        return "unknown"
    room = {k: float(v[1]) - float(v[0]) for k, v in read.items() if isinstance(v, list) and len(v) == 2}
    if not room:
        return "unknown"
    # The tighter cap bound; on a tie the group's, which binds every member.
    key = min(room, key=lambda k: (room[k], k != "group_max_risk"))
    return "cap" if key == "group_max_risk" else "share"


#: A group rule's refusal reason and the name `refused` counts it under, from the detail's value;
#: `group_risk`'s is the cap that bound, read from the check (`bound_by`).
REFUSALS = {
    "group_risk": bound_by,
    "group_per_day": lambda _: "per_day",
    "group_max_open": lambda _: "max_open",
    "group_same_side": lambda _: "same_side",
}


def refused_words(by: str, value, symbol: str | None) -> str:
    """What bound a refused entry, in `words.GROUP_REFUSED`'s words: the rule, then what its check read
    (`words.GROUP_REFUSED_DETAIL`: the count, or the lean held on `symbol`) where the detail kept it."""
    name = words.GROUP_REFUSED[by]
    said = words.GROUP_REFUSED_DETAIL.get(by)
    if said is None or not isinstance(value, (int, str)) or ("{symbol}" in said and not symbol):
        return name
    return f"{name}: {said.format(value=value, symbol=symbol)}"


def _share(v: float | None, of: float | None) -> float | None:
    return round(v / of, 4) if v is not None and of else None


def against_allocation(rows: list[dict], spec: Mapping) -> dict | None:
    """{net, drawdown, since, changes}: the closed trades' nets as shares of the allocation each one's
    exit session carried, added in exit order, and the largest peak-to-trough fall of that sum (module
    docstring). None when no counted trade's session carried an allocation and the group has none."""
    ordered = sorted(rows, key=lambda r: (r["exit_session"] or "", r["entry_session"], r["arm"]))
    run = peak = 0.0
    worst = 0.0
    since = None
    for r in ordered:
        alloc = config_mod.budget_at(spec, str(r["exit_session"] or "")).get("allocation")
        if not alloc:
            continue
        since = since or r["exit_session"]
        run += float(r["net_pnl"]) / alloc
        peak = max(peak, run)
        worst = max(worst, peak - run)
    dated = len(config_mod.history(spec)) > 1
    if since is None and not spec.get("allocation"):
        return None
    return {
        "net": round(run, 4),
        "drawdown": round(worst, 4),
        "since": since,
        "changes": [b["from"] for b in config_mod.history(spec) if b["from"]] if dated else [],
    }


def _together(closed: list[dict], members: list[str]) -> dict | None:
    series: dict[str, dict[str, float]] = {m: {} for m in members}
    for r in closed:
        s = series.get(r["arm"])
        if s is not None and r.get("exit_session"):
            s[r["exit_session"]] = s.get(r["exit_session"], 0.0) + float(r["net_pnl"])
    traded = {k: v for k, v in series.items() if v}
    if len(traded) < 2:
        return None
    start = min(s for v in traded.values() for s in v)
    p = core_portfolio.portfolio(traded, start=start)
    return {
        "pairs": p["correlation"],
        "effective_members": p["effective_arms"],
        "members_counted": p["shared"]["arms"],
        "shared_periods": p["shared"]["periods"],
        "thin": p["shared"]["thin"],
        "drawdown": {k: p["drawdown"][k] for k in ("combined", "sum_of_arms", "benefit")},
        "min_periods": p["min_periods"],
    }


def read(
    arms: Mapping[str, dict],
    switches: Mapping[str, dict],
    positions: list[dict],
    register: list[dict],
) -> dict:
    """Every group as a unit, and the automations in no group as one line beside them.

    `arms`: the config's automations as loaded (each with its `group`); `switches`: the `groups` block;
    `positions`: every ledger position; `register`: every session-register row."""
    by_group: dict[str | None, list[str]] = {}
    for name, arm in sorted(arms.items()):
        by_group.setdefault(arm.get("group"), []).append(name)
    closed = [p for p in positions if p.get("status") == "closed" and p.get("net_pnl") is not None]
    out = []
    for g in sorted(k for k in by_group if k is not None):
        members = by_group[g]
        spec = switches.get(g, {"enabled": True})
        mine = set(members)
        ln = line([r for r in closed if r["arm"] in mine])
        alloc = spec.get("allocation")
        cap = spec.get("max_risk")
        shares = spec.get("shares") or {}
        risk = peak_risk([p for p in positions if p["arm"] in mine])
        member_risk = []
        for m in members:
            pr = peak_risk([p for p in positions if p["arm"] == m])
            limit = round(cap * shares[m] / 100.0, 2) if cap is not None and m in shares else None
            member_risk.append(
                {
                    "name": m,
                    "share": shares.get(m),
                    "peak": None if pr is None else pr["peak"],
                    "session": None if pr is None else pr["session"],
                    "limit": limit,
                    "of_limit": _share(None if pr is None else pr["peak"], limit),
                }
            )
        refused = dict.fromkeys(words.GROUP_REFUSED, 0)
        latest = []
        for r in sorted(register, key=lambda r: str(r["entry_session"]), reverse=True):
            read = REFUSALS.get(r.get("refusal"))
            if r["arm"] in mine and r["outcome"] == "missed" and read is not None:
                value = detail_value(r.get("detail"))
                by = read(value)
                refused[by] += 1
                if len(latest) < 10:
                    latest.append({
                        "session": str(r["entry_session"]), "automation": r["arm"], "by": by,
                        "words": refused_words(by, value, r.get("symbol")),
                    })  # fmt: skip
        out.append(
            {
                "name": g,
                "enabled": bool(spec.get("enabled", True)),
                "allocation": alloc,
                "max_risk": cap,
                "shares": shares,
                "members": members,
                "line": ln,
                "against_allocation": against_allocation([r for r in closed if r["arm"] in mine], spec),
                "risk": None if risk is None else {**risk, "cap": cap, "of_cap": _share(risk["peak"], cap)},
                "member_risk": member_risk,
                "refused": {**refused, "latest": latest},
                "together": _together(closed, members),
            }
        )
    loose = by_group.get(NO_GROUP, [])
    mine = set(loose)
    return {
        "groups": out,
        "ungrouped": {"members": loose, "line": line([r for r in closed if r["arm"] in mine])},
    }

"""MEIC's arms for a reader who has never met them, for the console's help tab: what each one trading now
sets, which of those settings differ from the arm it is read against, and what it asks.

Whom an arm is read against and which settings differ are `changes`' own, so this tab and the changes tab
never disagree. Two notes in an arm's registry entry are read here and by no loop:

- `_asks`, the arm's question in plain words, up to its first question mark, then an optional line on how
  it answers. An arm without one reads as its `_summary`.
- `_retired_note`, else `_disabled_note`: why an arm that stopped did.

Pure over its inputs apart from `read`; writes nothing.
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from cherrypick.core import db as _core_db
from cherrypick.core import ledgers as _ledgers

from cherrypick.meic import changes as _changes

#: The table's columns, and the settings each one speaks for. A setting that differs and is in none of
#: them is counted in `also`.
COLUMNS: dict[str, frozenset[str]] = {
    "when": frozenset({"when"}),
    "a_day": frozenset({"meic:daily_ic_trade_target"}),
    "delta": frozenset({"meic:short_delta_target"}),
    "wings": frozenset({"meic:wing_width_points", "meic:wing_widths_by_symbol"}),
    "stop": frozenset({"meic:stop_trigger_ratio"}),
    "buying_power": frozenset({"meic:max_open_bp_dollars"}),
}


def _wings(params: Mapping) -> str | None:
    """The widths an arm may buy, in points. `wing_width_points` wins over the list, as `paper` reads it."""
    own = params.get("wing_width_points")
    if own:
        return f"{own:g}"
    by_symbol = params.get("wing_widths_by_symbol") or {}
    said = {}
    for s in params.get("symbols") or []:
        widths = by_symbol.get(s, by_symbol.get("DEFAULT")) or []
        said[str(s)] = " or ".join(f"{w:g}" for w in widths)
    if len(set(said.values())) <= 1:
        return next(iter(said.values()), None) or None
    return ", ".join(f"{s} {w}" for s, w in said.items())


def _stop(params: Mapping) -> str | None:
    if not _changes.stops(params):
        return "none"
    ratio = params.get("stop_trigger_ratio")
    return f"{ratio:g}× credit" if ratio else None


def cells(params: Mapping) -> dict[str, Any]:
    """One arm's columns, from the settings it resolves to."""
    a_day = params.get("daily_ic_trade_target")
    delta = params.get("short_delta_target")
    cap = params.get("max_open_bp_dollars")
    return {
        # The same two settings, and the same defaults, `armwords.shared` words as "when".
        "when": [
            params.get("paper_entry_window_start") or params.get("entry_window_start", "10:00"),
            params.get("entry_window_end", "14:30"),
        ],
        "a_day": "no limit" if a_day is None or a_day >= _changes.NO_COUNT_CAP else f"{a_day:g}",
        "delta": "by VIX" if delta is None else f"{delta * 100:g}",
        "wings": _wings(params),
        "stop": _stop(params),
        "buying_power": "no limit" if cap is None else f"${cap:,.0f}",
    }


def asks(entry: Mapping) -> tuple[str | None, str | None]:
    """`(the question, how the arm answers it)` out of its `_asks` note, each None where it has none."""
    note = str(entry.get("_asks") or "").strip()
    if not note:
        return None, None
    head, mark, rest = note.partition("?")
    return head + mark, rest.strip() or None


def _says(entry: Mapping) -> str | None:
    return str(entry.get("_summary") or "").removeprefix("Retired: ") or None


def document(
    lives: Mapping[str, tuple[str, str]],
    profiles: Mapping[str, Any],
    resolved: Mapping[str, Mapping],
    names: Iterable[str],
    *,
    session: str,
    live_arm: str | None = None,
) -> dict:
    """The tab's whole read. `lives` is each arm's first and last session in the ledger, `names` the arms
    trading now, `resolved` their settings and `live_arm` the arm live trades."""
    names = list(names)
    arms = []
    for arm in sorted(names, key=lambda a: a != _changes.CONTROL):
        entry = profiles.get(arm) or {}
        against, asked = (
            (None, None) if arm == _changes.CONTROL else _changes.against_of(arm, profiles, names)
        )
        unlike = [] if against is None else _changes.unlike(arm, against, resolved, profiles)
        keys = {row["key"] for row in unlike}
        columned = frozenset().union(*COLUMNS.values())
        first = lives.get(arm, (None, None))[0]
        starts = str(entry.get("_since") or "") or None
        question, how = asks(entry)
        arms.append(
            {
                "arm": arm,
                "against": against,
                "asked": asked,
                "says": _says(entry),
                "asks": question,
                "how": how,
                "first": first,
                "starts": starts,
                "started": first is not None or starts is None or starts <= session,
                "symbols": [str(s) for s in resolved[arm].get("symbols") or []],
                "cells": cells(resolved[arm]),
                "differs": [c for c, own in COLUMNS.items() if own & keys],
                "also": len(keys - columned),
                "settings": [{k: row[k] for k in ("label", "against", "own")} for row in unlike],
                "note": str(entry.get("_note") or "") or None,
            }
        )
    past = []
    for arm in [n for n in profiles if n not in names and not n.startswith("_")] + [
        a for a in lives if a not in profiles
    ]:
        entry = profiles.get(arm) or {}
        first, last = lives.get(arm, (None, None))
        ended = str(entry.get("_retired") or "") or None
        if arm == live_arm:
            state = "live"
        elif arm not in profiles:
            state = "gone"
        else:
            state = "ended" if ended or last else "off"
        past.append(
            {
                "arm": arm,
                "state": state,
                "says": _says(entry),
                "first": first,
                "last": last,
                "ended": ended,
                "why": str(entry.get("_retired_note") or entry.get("_disabled_note") or "") or None,
            }
        )
    # What live trades first, then those that say why they stopped, each newest first.
    past.sort(key=lambda p: p["arm"])
    past.sort(key=lambda p: p["ended"] or p["last"] or "", reverse=True)
    past.sort(key=lambda p: (p["state"] != "live", p["why"] is None))
    return {"session": session, "arms": arms, "past": past}


def _lives(path: Path) -> dict[str, tuple[str, str]]:
    if not path.exists():
        return {}
    conn = _ledgers.connect_ro(path)
    try:
        if not _core_db.column_set(conn, "ic_trades"):
            return {}  # a ledger with no trades table yet
        column = _core_db.arm_column(conn, "ic_trades")
        rows = conn.execute(
            f"SELECT {column}, MIN(trade_date), MAX(trade_date) FROM ic_trades"  # noqa: S608
            f" WHERE {column} IS NOT NULL AND status IS NOT 'cancelled' GROUP BY {column}"
        )
        return {str(r[0]): (str(r[1]), str(r[2])) for r in rows}
    finally:
        conn.close()


def read(*, db_path: str | Path | None = None, session: str | None = None) -> dict:
    """`document` over the paper ledger and this machine's registry."""
    from cherrypick.meic import paper
    from cherrypick.meic import paths as _paths

    profiles = {n: p for n, p in paper.load_profiles().items() if isinstance(p, Mapping)}
    base = paper.load_base_config()
    names = paper.all_profile_names(profiles)
    return {
        "ok": True,
        **document(
            _lives(Path(db_path) if db_path else _paths.paper_db_path()),
            profiles,
            {n: paper._merged_params(base, profiles[n]) for n in names},
            names,
            session=session or _dt.date.today().isoformat(),
            live_arm=paper.live_arm_name(base),
        ),
    }

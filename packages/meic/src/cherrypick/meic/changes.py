"""MEIC's changes under test, for the console's changes tab: each arm beside the one arm it is read
against, counted from the last rule change that touched either of them.

Two rules here are MEIC's own, and are why this is not `core.changes`, which reads every arm against
`control` from the latest break scoped to the whole book or to the arm itself:

- **Whom an arm is read against** is its registry entry's `_against`, else `control`. Like `_since` and
  `_retired` it is a note: no loop reads it and it changes no trade. An arm trading now can only be read
  against another trading now, or its count would stop with the other's last session.
- **A rule change restarts only the arms it touched** (`touches`). A break scoped to an arm touches that
  arm. A book-wide one touches every arm, unless its kind is in `ONLY_ARMS_WITH`: a change to how the
  per-side stop works never reached an arm that holds to the close. A kind not named there, `stop_changed`
  (stops switched on or off) included, restarts every arm. The
  journal does not record which arms a book-wide break reached, so an arm's settings now stand for its
  settings then. A pair restarts when either side was touched.

The pairing, the interval and the reading are core's (`compare.pair_with_control`, `changes.reading`).
Pure over its inputs apart from `read`; writes nothing.
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from cherrypick.core import armwords as _armwords
from cherrypick.core import changes as _changes
from cherrypick.core import compare as _compare
from cherrypick.core import db as _core_db
from cherrypick.core import ledgers as _ledgers
from cherrypick.core import regimecuts as _regimecuts
from cherrypick.core import stats as _stats

from cherrypick.meic import armwords

CONTROL = "control"
AGAINST_KEY = "_against"
SCHEMA = "meic_ic"
SCOPES = ("since", "all")
#: Fewer sessions than this draw no range on the chart: two points always look certain.
PATH_FROM = 3

#: Break kinds that restart no count: damage to a session, and an arm leaving, which ends its own.
NOT_A_RESTART = _regimecuts.NON_BOUNDING_KINDS | {"arm_retired"}

#: Book-wide kinds that reach only the arms with this setting on. Left out it is on, as the loop reads it.
ONLY_ARMS_WITH = {"stop_rule_changed": "per_side_stop_management"}

_MARKERS = frozenset({"meic:follows_live", "meic:shadow_of"})
#: How an arm stops, which means nothing beside one that does not: the trigger's row then says it all.
_STOP_AT = "meic:stop_trigger_ratio"
_STOP_ROWS = frozenset(
    f"meic:{k}"
    for k in (
        "per_side_stop_management",
        "stop_type",
        "stop_limit_ratio",
        "stop_blowout_multiple",
        "max_stop_adjustments_per_ic",
        "stop_resting",
        "stop_resting_fill",
        "stop_resting_limit_frac",
    )
)
#: What leaving a setting out means, where it means something of its own.
_ABSENT = {"meic:max_open_bp_dollars": "no limit", "meic:short_delta_target": "by VIX band"}
NO_COUNT_CAP = 999


def touches(brk: Mapping, arm: str, params: Mapping | None) -> bool:
    """Whether a break changed how `arm` trades. `params` is its resolved settings, None for an arm the
    registry no longer resolves, which any book-wide break is taken to have touched."""
    if brk["kind"] in NOT_A_RESTART:
        return False
    scope = brk.get("scope") or "*"
    if scope != "*":
        return scope == arm
    needs = ONLY_ARMS_WITH.get(brk["kind"])
    return needs is None or params is None or bool(params.get(needs, True))


def against_of(arm: str, profiles: Mapping, among: Iterable[str] | None = None) -> tuple[str, str | None]:
    """`(the arm this one is read against, the name it asked for where that will not do)`. `among` narrows
    whom it may name: the arms trading now, for one trading now."""
    asked = (profiles.get(arm) or {}).get(AGAINST_KEY)
    if not asked:
        return CONTROL, None
    asked = str(asked)
    if asked == arm or asked.startswith("_") or not isinstance(profiles.get(asked), Mapping):
        return CONTROL, asked
    if among is not None and asked not in among:
        return CONTROL, asked
    return asked, None


def stops(params: Mapping) -> bool:
    """Whether an arm stops each side. Left out it does, as `paper` reads it."""
    return bool(params.get("per_side_stop_management", True))


def _narrowed(params: Mapping) -> dict:
    """The per-symbol maps cut to the symbols the arm trades, so two arms never differ on another's."""
    symbols = {str(s) for s in params.get("symbols") or []}
    return {
        k: {s: x for s, x in v.items() if s in symbols} or v
        if k.endswith("_by_symbol") and isinstance(v, Mapping)
        else v
        for k, v in params.items()
    }


def unlike(arm: str, against: str, resolved: Mapping[str, Mapping], profiles: Mapping) -> list[dict]:
    """The settings two arms do not share, in words: `[{key, label, against, own}]`."""
    if arm not in resolved or against not in resolved:
        return []
    pair = [(n, _narrowed(resolved[n]), profiles.get(n) or {}) for n in (against, arm)]
    doc = _armwords.arm_settings("meic", pair, armwords.TABLE, armwords.SKIP, armwords.shared)
    both_stop = [stops(resolved[n]) for n in (against, arm)]
    left_out = _MARKERS if all(both_stop) else _MARKERS | _STOP_ROWS

    def said(row: Mapping, params: Mapping) -> str:
        key = row["key"]
        if key == _STOP_AT and not stops(params):
            return "no stop"
        if key == "meic:daily_ic_trade_target" and (params.get("daily_ic_trade_target") or 0) >= NO_COUNT_CAP:
            return "no limit"
        return _ABSENT.get(key, row["value"]) if row["value"] == _armwords.DEFAULT else row["value"]

    theirs, mine = ({r["key"]: r for r in a["rows"]} for a in doc["arms"])
    out = []
    for key in dict.fromkeys([*mine, *theirs]):
        if key in left_out:
            continue
        a, b = theirs.get(key), mine.get(key)
        left = said(a, resolved[against]) if a else _armwords.DEFAULT
        right = said(b, resolved[arm]) if b else _armwords.DEFAULT
        if left != right:
            out.append({"key": key, "label": (b or a)["label"], "against": left, "own": right})
    return out


def settings_between(
    arm: str, against: str, resolved: Mapping[str, Mapping], profiles: Mapping
) -> list[dict]:
    """`unlike` as the changes tab lists it: `[{label, against, own}]`."""
    return [{k: r[k] for k in ("label", "against", "own")} for r in unlike(arm, against, resolved, profiles)]


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def _without_ends(diffs: list[float]) -> float | None:
    """The mean gap less its best and its worst session."""
    if len(diffs) < 3:
        return None
    return _r(sum(sorted(diffs)[1:-1]) / (len(diffs) - 2))


def _path(sessions: list[str], diffs: list[float]) -> list[list]:
    """`[session, mean, low, high]` as sessions add up, the last one the card's own figures."""
    out = []
    for n in range(PATH_FROM, len(diffs) + 1):
        ci = _stats.bootstrap_ci(diffs[:n], level=_compare.LEVEL, resamples=_compare.RESAMPLES)
        out.append([sessions[n - 1], _r(sum(diffs[:n]) / n), _r(ci[0]), _r(ci[1])])
    return out


def pair(mine: list[dict], theirs: list[dict], *, path: bool) -> dict:
    """One arm's rows beside another's: core's per-condor pairing and reading, and what the card adds."""
    vs = _compare.pair_with_control(mine, theirs, schema=SCHEMA)
    read = _changes.reading(vs)
    block = (vs or {}).get("per_entry") or {}
    a = _compare.normalised_session_values(mine, "entry")
    b = _compare.normalised_session_values(theirs, "entry")
    sessions, diffs = _stats.paired_diffs(a, b, fill=None)
    n = int(block.get("sessions") or 0)
    return {
        "sessions": n,
        "gap": block.get("mean_diff"),
        "range": block.get("ci"),
        "reading": read["reading"],
        "direction": read["direction"] if n else None,
        "togo": read["sessions_to_decision"],
        "better": int(block.get("arm_better") or 0),
        "trimmed": _without_ends(diffs),
        "paired_first": block.get("first"),
        "paired_last": block.get("last"),
        "unscored": sum(1 for r in [*mine, *theirs] if r.get("net_pnl") is None),
        "path": _path(sessions, diffs) if path else [],
    }


_ORDER = {"ready": 0, "leaning": 1, "too_early": 2}


def document(
    records: Iterable[Mapping],
    breaks: Iterable[Mapping],
    profiles: Mapping[str, Any],
    resolved: Mapping[str, Mapping],
    names: Iterable[str],
    *,
    session: str,
    scope: str = "since",
) -> dict:
    """The tab's whole read. `records` are the ledger's closed rows already cut to a symbol and an era;
    `names` the arms trading now; `resolved` every arm's settings that resolve. `scope="all"` counts
    every session and restarts nothing."""
    if scope not in SCOPES:
        raise ValueError(f"changes: scope must be one of {SCOPES}, not {scope!r}")
    by_arm: dict[str, list[dict]] = {}
    for r in records:
        if r.get("session") and r["session"] <= session:
            by_arm.setdefault(r["arm"], []).append(dict(r))
    first = {a: min(r["session"] for r in rows) for a, rows in by_arm.items()}
    last = {a: max(r["session"] for r in rows) for a, rows in by_arm.items()}
    log = sorted(
        (dict(b) for b in breaks if str(b["break_date"]) <= session),
        key=lambda b: (str(b["break_date"]), str(b["kind"]), str(b.get("scope") or "*")),
    )
    names = list(names)
    lost: dict[str, set[int]] = {}

    def restarts(arm: str, until: str) -> list[str]:
        """The dates a rule changed under an arm, on or before `until`."""
        if arm not in first:
            return []
        return [
            str(b["break_date"])
            for b in log
            if str(b["break_date"]) <= until and touches(b, arm, resolved.get(arm))
        ]

    def one(arm: str, state: str) -> dict:
        against, asked = against_of(arm, profiles, names if state == "running" else None)
        until = session if state == "running" else last[arm]
        both = [d for d in (first.get(arm), first.get(against)) if d is not None]
        since = max(both) if arm in first else None
        if scope == "since" and since is not None:
            since = max([since, *restarts(arm, until), *restarts(against, until)])
        cut = lambda a: [  # noqa: E731 -- one arm's rows over the count
            r for r in by_arm.get(a, []) if since is not None and since <= r["session"] <= until
        ]
        mine, theirs = cut(arm), cut(against)
        lost[arm] = {id(r) for r in [*mine, *theirs] if r.get("net_pnl") is None}
        starts = str((profiles.get(arm) or {}).get("_since") or "") or None
        waiting = state == "running" and arm not in first and starts is not None and starts > session
        summary = str((profiles.get(arm) or {}).get("_summary") or "").removeprefix("Retired: ")
        return {
            "arm": arm,
            "against": against,
            "asked": asked,
            "state": "later" if waiting else state,
            "says": summary or None,
            "starts": starts,
            "first": first.get(arm),
            "last": last.get(arm),
            "since": since,
            "settings": settings_between(arm, against, resolved, profiles) if state == "running" else [],
            **pair(mine, theirs, path=state == "running"),
        }

    under = [one(a, "running") for a in names if a != CONTROL]
    under.sort(
        key=lambda c: (
            c["state"] == "later",
            c["sessions"] == 0,
            _ORDER[c["reading"]],
            c["togo"] is None,
            c["togo"] or 0,
            c["arm"],
        )
    )
    gone = [a for a in by_arm if a != CONTROL and a not in names]
    past = [one(a, "study" if a.startswith("advised:") else "retired") for a in gone]
    past.sort(key=lambda c: (str(c["last"]), c["arm"]), reverse=True)

    days = sorted({r["session"] for a in names for r in by_arm.get(a, [])})
    rules: dict[tuple[str, str, str], dict] = {}
    for b in log:
        date = str(b["break_date"])
        hit = [a for a in names if a in first and first[a] < date and touches(b, a, resolved.get(a))]
        if hit:
            rule = rules.setdefault(
                (date, str(b["kind"]), str(b["reason"])),
                {"date": date, "kind": str(b["kind"]), "reason": str(b["reason"]), "arms": []},
            )
            rule["arms"] += [a for a in hit if a not in rule["arms"]]
            rule["sessions"] = sum(1 for d in days if d >= date)
    return {
        "session": session,
        "scope": scope,
        "min_sessions": _changes.MIN_SESSIONS,
        "first": days[0] if days else None,
        "last": days[-1] if days else None,
        "changes": under,
        "past": past,
        # Each condor once: one of control's with no net sits in every pair read against it.
        "unscored": {
            k: len(set().union(*(lost[c["arm"]] for c in cards)))
            for k, cards in (("changes", under), ("past", past))
        },
        "rules": sorted(rules.values(), key=lambda r: (r["date"], r["kind"]), reverse=True),
    }


def _in_era(conn, era: str) -> set[str] | None:
    """The order ids of one era's condors, or None where the ledger holds no eras."""
    if era == "ALL" or "era" not in _core_db.column_set(conn, "ic_trades"):
        return None
    return {str(r[0]) for r in conn.execute("SELECT ic_order_id FROM ic_trades WHERE era = ?", (era,))}


def read(
    *,
    db_path: str | Path | None = None,
    scope: str = "since",
    symbol: str | None = None,
    era: str = "ALL",
    session: str | None = None,
) -> dict:
    """`document` over the paper ledger and this machine's registry."""
    from cherrypick.meic import paper
    from cherrypick.meic import paths as _paths

    profiles = {n: p for n, p in paper.load_profiles().items() if isinstance(p, Mapping)}
    base = paper.load_base_config()
    names = paper.all_profile_names(profiles)
    resolved = {n: paper._merged_params(base, p) for n, p in profiles.items() if not n.startswith("_")}
    records: list[dict] = []
    breaks: list[dict] = []
    path = Path(db_path) if db_path else _paths.paper_db_path()
    if path.exists():
        conn = _ledgers.connect_ro(path)
        try:
            records = _ledgers.READERS[SCHEMA](conn)
            breaks = _compare.read_breaks(conn)
            ids = _in_era(conn, era)
        finally:
            conn.close()
        if ids is not None:
            records = [r for r in records if str(r["position_id"]) in ids]
        if symbol is not None:
            records = [r for r in records if r["symbol"] == symbol]
    return {
        "ok": True,
        **document(
            records,
            breaks,
            profiles,
            resolved,
            names,
            session=session or _dt.date.today().isoformat(),
            scope=scope,
        ),
    }

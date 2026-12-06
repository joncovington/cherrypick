"""A module arm's settings in words (#1798), for the console's Compare › settings tab.

Each module keeps an arm in its own config shape. A module that offers its arms there declares a
table: each setting it words, the section it reads under, a label that carries its unit, and how its
value is written. This module turns the module's resolved arms into rows through that table and
prints them. Pure: the module resolves its own arms (its own merge, its own defaults) and hands them
here.

The table is an allow-list over the base config: a key in neither the table nor the module's skip
list is left out, so nothing the module keeps beside its settings (its live block, its accounts) is
printed under its own key. The one exception is a key an arm SETS itself that neither list names: it
gets a row under OTHER with the key as its label, so no difference between two arms is ever hidden.
A module that lets an arm carry something private skips it by name.

Core holds this, not each module, because every module hands the console the one row shape it reads.

A setting the module reads once for all its arms (`scope="module"`) is read from the module's own
config, never from an arm's block, since that is what runs; an arm that sets one anyway gets a row
under OTHER saying its value is not read, so a dead override never passes unseen.

Each arm carries its state: `running`, `off` (declared, not running today; still comparable) or
`retired` (with its reason). The module may add a `note` the tab shows above the rows.

A setting the automation format can say is handed over in that format (`spec`), so the console words
it with the Builder's own words and it reads the same beside an automation. Row keys an automation
row also has (`symbol`, `legs`, `expiry`, `when`) line up with it on one row.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

# What an arm reads when it leaves a setting to the module's default.
DEFAULT = "the default"
# An arm's state: running today, declared but not running (still comparable), or retired.
STATES = ("running", "off", "retired")
# A setting each arm reads from its own block, or one the module reads once for every arm.
SCOPES = ("arm", "module")


def _fixed(d: Decimal) -> str:
    """A decimal in plain notation with every digit it holds: never an exponent, never rounded."""
    return format(d.normalize(), "f")


def _num(v: Any) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, float):
        # Every digit the value holds, as Python reads it back: two arms that differ in the seventh
        # digit must not read the same.
        return _fixed(Decimal(repr(v)))
    return str(v)


def _frac(v: Any) -> str:
    """A fraction as a percent: 0.015 reads 1.5%."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{_fixed(Decimal(repr(v)) * 100)}%"
    return _num(v)


# How a value is written. Each takes the raw value; None is handled before any of them.
KINDS: dict[str, Callable[[Any], str]] = {
    "num": _num,
    "on": lambda v: _num(bool(v)),
    "frac": _frac,
    "pct": lambda v: f"{_num(v)}%",  # already in percent: 50 reads 50%
    "x": lambda v: f"{_num(v)}×",
    "time": lambda v: f"{v} ET",
    "min": lambda v: f"{_num(v)} min",
    "sec": lambda v: f"{_num(v)} s",
    "pts": lambda v: f"{_num(v)} points",
    "usd": lambda v: f"${_num(v)}",
    "text": str,
}


class Said(str):
    """A value already in words, written as it is whatever the setting's kind: what a module says of a
    setting one arm cannot use ("does not apply") or cannot run without."""


def why(exc: BaseException) -> str:
    """An arm's reason for reading off when its block does not read: the error's type and its text."""
    return f"{type(exc).__name__}: {exc}"


def words(v: Any, kind: str = "num") -> str:
    """One value as the tab shows it. A list joins with commas, a map reads `key: value · ...`."""
    if isinstance(v, Said):
        return str(v)
    if v is None:
        return "off"
    if isinstance(v, Mapping):
        return " · ".join(f"{k}: {words(x, kind)}" for k, x in v.items()) or "none"
    if isinstance(v, (list, tuple)):
        return ", ".join(words(x, kind) for x in v) or "none"
    return KINDS[kind](v)


@dataclass(frozen=True)
class Setting:
    """One worded setting: its config key, the section it reads under, its label and its kind.
    `scope` is "module" for a setting the module reads once for every arm. `absent` is what an arm
    that leaves the key out reads, where leaving it out means something of its own."""

    key: str
    section: str
    label: str
    kind: str = "num"
    scope: str = "arm"
    absent: str = DEFAULT

    def __post_init__(self) -> None:
        if self.scope not in SCOPES or self.kind not in KINDS:
            raise ValueError(f"{self.key}: scope must be one of {SCOPES} and kind one of {sorted(KINDS)}")


# The automation rows a module's own words can fill (Compare › settings' own layout).
AUTOMATION_ROWS = {
    "symbol": ("TRADE", "Symbol"),
    "legs": ("TRADE", "Legs"),
    "expiry": ("TRADE", "Expiry"),
    "when": ("ENTRY", "When"),
}


def automation_row(key: str, value: str) -> dict:
    """A row on one of the automation's own rows (`AUTOMATION_ROWS`), so an arm lines up beside it."""
    section, label = AUTOMATION_ROWS[key]
    return {"section": section, "key": key, "label": label, "value": value}


def _row(module: str, key: str, section: str, label: str, value: str, scope: str = "arm") -> dict:
    row = {"section": section, "key": f"{module}:{key}", "label": label, "value": value}
    return {**row, "scope": "module"} if scope == "module" else row


def _known(table: Iterable[Setting], skip: Iterable[str]) -> set[str]:
    return {s.key for s in table} | set(skip)


def arm_rows(
    module: str,
    params: Mapping,
    table: Iterable[Setting],
    keys: Iterable[str],
    extras: Iterable[str] = (),
) -> list[dict]:
    """The rows of one arm: each table setting in `keys`, then a row under OTHER for each of `extras`
    (keys some arm sets that the table does not know). A setting the arm leaves out reads its
    `absent` word."""
    keys = set(keys)

    def value(s: Setting) -> str:
        return words(params[s.key], s.kind) if s.key in params else s.absent

    rows = [_row(module, s.key, s.section, s.label, value(s), s.scope) for s in table if s.key in keys]
    return rows + [_row(module, k, "OTHER", k, value(Setting(k, "OTHER", k))) for k in extras]


def _unread_rows(module: str, unread: Iterable[Setting], own: Mapping) -> list[dict]:
    """One OTHER row for each module-wide setting some arm sets though the module never reads it
    there: this arm's value and that it is not read, or that this arm does not set it."""
    return [
        _row(
            module,
            f"{s.key}:arm",
            "OTHER",
            f"{s.label}, set on this arm",
            f"{words(own[s.key], s.kind)}, not read: the module's value runs" if s.key in own else "not set",
        )
        for s in unread
    ]


def arm_settings(
    module: str,
    arms: Iterable[tuple[str, Mapping, Mapping]],
    table: Iterable[Setting],
    skip: Iterable[str],
    shared: Callable[[Mapping], tuple[dict, list[dict]]] | None = None,
    base: Mapping | None = None,
    states: Mapping[str, tuple[str, str | None]] | None = None,
    note: str | None = None,
) -> dict:
    """Every arm's rows, `arms` being (name, resolved params, the arm's own overrides). A setting
    no arm holds is left out of all of them; one any arm holds is a row in each, so two arms always
    line up. A key an arm SETS that the table and the skip list do not name is a row under OTHER in
    every arm. `shared(params)` gives an arm's automation-format fragment and its rows on the keys an
    automation row also has.

    `base` is the module's own resolved config, its code defaults included: a module-wide setting
    reads its value there and only there, so one `base` leaves out reads absent in every arm.
    `states` maps an arm's name to (state, reason), each state one of `STATES`; an arm it leaves out
    is running. `note` is the module's word for the tab, or None."""
    table = list(table)
    names = set()
    base = base or {}
    # A module-wide setting reads the module's value; one the module has none of is absent, never
    # the arm's own value, which the module does not read.
    wide = {s.key for s in table if s.scope == "module"}
    module_wide = {k: base[k] for k in wide if k in base}
    resolved = []
    for name, params, own in arms:
        names.add(name)
        resolved.append((name, {**{k: v for k, v in params.items() if k not in wide}, **module_wide}, own))
    states = dict(states or {})
    if set(states) - names or any(st not in STATES for st, _ in states.values()):
        raise ValueError(f"{module}: states must name its arms, each one of {STATES}: {states}")
    held = {s.key for s in table if any(s.key in params for _, params, _ in resolved)}
    known = _known(table, skip)
    set_by_arms = (k for _, _, own in resolved for k in own)
    extras = list(dict.fromkeys(k for k in set_by_arms if not k.startswith("_") and k not in known))
    unread = [s for s in table if s.scope == "module" and any(s.key in own for _, _, own in resolved)]
    out = []
    for name, params, own in resolved:
        spec, rows = shared(params) if shared else ({}, [])
        state, reason = states.get(name, ("running", None))
        rows = rows + arm_rows(module, params, table, held, extras) + _unread_rows(module, unread, own)
        out.append({"name": name, "state": state, "reason": reason, "spec": spec, "rows": rows})
    return {"ok": True, "module": module, "note": note, "arms": out}


def unknown_keys(keys: Iterable[str], table: Iterable[Setting], skip: Iterable[str]) -> list[str]:
    """The keys in `keys` neither worded nor skipped: what a module's completeness test refuses."""
    known = _known(table, skip)
    return sorted(
        k for k in set(keys) if not k.startswith("_") and not k.endswith("_header") and k not in known
    )

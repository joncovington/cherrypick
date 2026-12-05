"""A module arm's settings in words (#1798), for the console's Compare › settings tab.

Each module keeps an arm in its own config shape. A module that offers its arms there declares a
table: each setting it words, the section it reads under, a label that carries its unit, and how its
value is written. This module turns the module's resolved arms into rows through that table and
prints them. Pure: the module resolves its own arms (its own merge, its own defaults) and hands them
here.

The table is an allow-list: a key in neither the table nor the module's skip list is left out of the
base config, so nothing the module keeps beside its settings (its live block, its accounts) is ever
printed. A key an arm SETS itself that the table does not know still gets a row, under OTHER with the
key as its label, so no difference between two arms is ever hidden.

A setting the automation format can say is handed over in that format (`spec`), so the console words
it with the Builder's own words and it reads the same beside an automation. Row keys an automation
row also has (`symbol`, `legs`, `expiry`, `when`) line up with it on one row.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

SECTIONS = ("TRADE", "ENTRY", "FILTERS", "EXITS", "SIZE", "OTHER")

# How a value is written. Each takes the raw value; None is handled before any of them.
KINDS: dict[str, Callable[[Any], str]] = {}

# What an arm reads when it leaves a setting to the module's default.
DEFAULT = "the default"


def _num(v: Any) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _kind(name: str):
    def register(fn: Callable[[Any], str]) -> Callable[[Any], str]:
        KINDS[name] = fn
        return fn

    return register


@_kind("num")
def _plain(v: Any) -> str:
    return _num(v)


@_kind("on")
def _on(v: Any) -> str:
    return "on" if v else "off"


@_kind("frac")
def _frac(v: Any) -> str:
    """A fraction as a percent: 0.015 reads 1.5%."""
    return f"{float(v) * 100:.4g}%" if isinstance(v, (int, float)) and not isinstance(v, bool) else _num(v)


@_kind("pct")
def _pct(v: Any) -> str:
    """A value already in percent: 50 reads 50%."""
    return f"{_num(v)}%"


@_kind("x")
def _times(v: Any) -> str:
    return f"{_num(v)}×"


@_kind("time")
def _time(v: Any) -> str:
    return f"{v} ET"


@_kind("min")
def _minutes(v: Any) -> str:
    return f"{_num(v)} min"


@_kind("sec")
def _seconds(v: Any) -> str:
    return f"{_num(v)} s"


@_kind("pts")
def _points(v: Any) -> str:
    return f"{_num(v)} points"


@_kind("usd")
def _dollars(v: Any) -> str:
    return f"${_num(v)}"


@_kind("text")
def _text(v: Any) -> str:
    return str(v)


def words(v: Any, kind: str = "num") -> str:
    """One value as the tab shows it. A list joins with commas, a map reads `key: value · ...`."""
    if v is None:
        return "off"
    if isinstance(v, Mapping):
        return " · ".join(f"{k}: {words(x, kind)}" for k, x in v.items()) or "none"
    if isinstance(v, (list, tuple)):
        return ", ".join(words(x, kind) for x in v) or "none"
    return KINDS[kind](v)


@dataclass(frozen=True)
class Setting:
    """One worded setting: its config key, the section it reads under, its label and its kind."""

    key: str
    section: str
    label: str
    kind: str = "num"


def _row(module: str, s: Setting, value: str) -> dict:
    return {"section": s.section, "key": f"{module}:{s.key}", "label": s.label, "value": value}


def arm_rows(
    module: str,
    params: Mapping,
    table: Iterable[Setting],
    keys: Iterable[str],
    extras: Iterable[str] = (),
) -> list[dict]:
    """The rows of one arm: each table setting in `keys`, then a row under OTHER for each of `extras`
    (keys some arm sets that the table does not know), a setting the arm leaves to the module's
    default reading `DEFAULT`."""
    keys = set(keys)

    def value(k: str, kind: str = "num") -> str:
        return words(params[k], kind) if k in params else DEFAULT

    rows = [_row(module, s, value(s.key, s.kind)) for s in table if s.key in keys]
    return rows + [_row(module, Setting(k, "OTHER", k), value(k)) for k in extras]


def arm_settings(
    module: str,
    arms: Iterable[tuple[str, Mapping, Mapping]],
    table: Iterable[Setting],
    skip: Iterable[str],
    shared: Callable[[Mapping], tuple[dict, list[dict]]] | None = None,
) -> dict:
    """Every arm's rows, `arms` being (name, resolved params, the arm's own overrides). A setting
    no arm holds is left out of all of them; one any arm holds is a row in each, so two arms always
    line up. A key an arm SETS that the table and the skip list do not name is a row under OTHER in
    every arm. `shared(params)` gives an arm's automation-format fragment and its rows on the keys an
    automation row also has."""
    arms = list(arms)
    table = list(table)
    held = {s.key for s in table if any(s.key in params for _, params, _ in arms)}
    known = {s.key for s in table} | set(skip)
    set_by_arms = (k for _, _, own in arms for k in own)
    extras = list(dict.fromkeys(k for k in set_by_arms if not k.startswith("_") and k not in known))
    out = []
    for name, params, _own in arms:
        spec, rows = shared(params) if shared else ({}, [])
        out.append({"name": name, "spec": spec, "rows": rows + arm_rows(module, params, table, held, extras)})
    return {"ok": True, "module": module, "arms": out}


def unknown_keys(keys: Iterable[str], table: Iterable[Setting], skip: Iterable[str]) -> list[str]:
    """The keys in `keys` neither worded nor skipped: what a module's completeness test refuses."""
    known = {s.key for s in table} | set(skip)
    return sorted(
        k for k in set(keys) if not k.startswith("_") and not k.endswith("_header") and k not in known
    )


def emit(doc: Mapping) -> int:
    print(json.dumps(doc, indent=2, default=str))
    return 0

"""The management ruleset: the shipped default and the operator's overrides.

Every default value is in `rules.default.json` beside this module, with a note on each; none is written
here, and a missing or unreadable file stops the run rather than falling back to anything.

The default is the rule set digested from the vendor's education library on 2026-10-13 (credit
trades take profit at 50% of the credit, stop when the loss equals the credit, close at 21 DTE; debit
trades stop at -50% and take profit at +75%; never roll a loser; never hold a physically-settled
option into expiry). The evidence behind each number, and where outside research disagrees, is in
this package's README; each rule's `evidence` grades the kind of evidence behind it (EVIDENCE_GRADES),
and is what an evaluation reports beside the rule's verdict. A grade is a category, never a number: it
cannot be read as a probability, and it is the README's source column stated in one word.

Overrides live in ``~/.cherrypick/config/manage.json`` and are merged key by key over the default, so
a file holding one changed threshold keeps every other rule. A key the default does not have is
reported, never silently accepted: a misspelt threshold would otherwise leave the default in force
while the operator believes it changed.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from cherrypick.core import home as _home

from cherrypick.manage import shapes as _shapes
from cherrypick.manage import tradeids as _tradeids

#: The shipped rules, notes and values. The one place a default value is written.
SHIPPED = Path(__file__).with_name("rules.default.json")


class ShippedRulesError(RuntimeError):
    """The shipped rules file is missing or is not a JSON object. Nothing stands in for it."""


def _values(node: Any) -> Any:
    """A node of the file without its notes: every key starting with `_` is prose."""
    if isinstance(node, dict):
        return {k: _values(v) for k, v in node.items() if not k.startswith("_")}
    return node


def read_shipped(path: Path = SHIPPED) -> dict[str, Any]:
    """The shipped rules' values. `ShippedRulesError`, naming the file, when they cannot be read."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ShippedRulesError(f"{path}: manage's shipped rules cannot be read ({exc})") from exc
    if not isinstance(doc, dict):
        raise ShippedRulesError(f"{path}: manage's shipped rules are not a JSON object")
    return _values(doc)


DEFAULT_RULES: dict[str, Any] = read_shipped()

# What a `trades` entry may hold, by its key: a PMCC's long contract, or a trade's stable ID.
TRADE_KEYS = frozenset({"intent", "continues", "note"})
TRADE_INTENTS = frozenset({"pmcc", "diagonal"})
TRADE_ID_KEYS = frozenset({"intent", "disable", "note"})

# Every rule id an override's `disable` list may name.
# The kinds of evidence a rule can rest on, strongest claim first. A rule's grade is one of these.
EVIDENCE_GRADES = {
    "mechanics": "follows from exchange or option mechanics, or plain arithmetic",
    "tested": "a published test, or our own declared study, supports it",
    "contested": "tests exist and point against it, or are mixed",
    "practice": "practitioner doctrine (a vendor, a guide), with no test",
    "ours": "our own rule, with no test",
}

# Which rule's reason a trade shows when several name the same action: safety first (expiry and
# assignment), then sizing, then stops and the broken thesis, then targets, then time, then rolls and
# reviews. A fixed order, not a number: changing a grade never changes which reason is shown.
RULE_ORDER = (
    "expiry",
    "ex_dividend",
    "pmcc.assignment",
    "covered_call.assigned",
    "risk.oversize",
    "credit.stop",
    "debit.stop",
    "directional.stop",
    "debit.price_stop",
    "credit.breached",
    "pmcc.width",
    "debit.diagonal_width",
    "earnings_trade",
    "credit.close_before_earnings",
    "credit.take_profit",
    "debit.take_profit",
    "directional.take_profit",
    "legs.short_take_profit",
    "wheel.take_profit",
    "legs.long_vertical",
    "days_held",
    "credit.time_exit",
    "debit.time_exit",
    "directional.time_exit",
    "roll.naked_put",
    "roll.diagonal_short",
    "wheel.tested",
    "roll.fly_off",
    "roll.untested_side",
    "pmcc.roll_long",
    "wheel.next_leg",
)

RULE_IDS = (
    "expiry",
    "days_held",
    "credit.take_profit",
    "credit.stop",
    "credit.time_exit",
    "credit.breached",
    "credit.close_before_earnings",
    "debit.stop",
    "debit.take_profit",
    "debit.diagonal_width",
    "debit.price_stop",
    "debit.time_exit",
    "legs.short_take_profit",
    "legs.long_vertical",
    "roll.naked_put",
    "roll.diagonal_short",
    "roll.fly_off",
    "roll.untested_side",
    "wheel.take_profit",
    "wheel.tested",
    "wheel.next_leg",
    "covered_call.assigned",
    "pmcc.width",
    "pmcc.assignment",
    "pmcc.roll_long",
    "directional.take_profit",
    "directional.stop",
    "directional.time_exit",
    "ex_dividend",
    "risk.oversize",
    "earnings_trade",
    "portfolio.theta",
    "portfolio.delta",
    "portfolio.breakeven",
    "portfolio.concentration",
    "portfolio.buying_power",
    "portfolio.stress",
    "portfolio.earnings_exposure",
    "portfolio.expiry_concentration",
    "portfolio.vol_expansion",
    "portfolio.dispersion",
    "portfolio.name_day",
)


#: The candidates' per-shape risk caps (`per_trade_risk_pct`).
RISK_BY_SHAPE = "per_trade_risk_pct_by_shape"


def overrides_path() -> Path:
    return _home.config_path("manage")


def _merge(base: Any, over: Any, path: str, warnings: list[str]) -> Any:
    if not isinstance(base, dict) or not isinstance(over, dict):
        if isinstance(base, dict) != isinstance(over, dict):
            warnings.append(
                f"{path or '(root)'}: expected {'an object' if isinstance(base, dict) else 'a value'}"
            )
            return base
        return copy.deepcopy(over)
    out = copy.deepcopy(base)
    for key, value in over.items():
        if key.startswith("_"):
            continue  # comments
        where = f"{path}.{key}" if path else key
        if key not in base:
            warnings.append(f"{where}: unknown key, ignored")
            continue
        if key in ("positions", "trades"):
            out[key] = copy.deepcopy(value) if isinstance(value, dict) else {}
            continue
        if key == "by_shape" and isinstance(value, dict):
            out[key] = _merge_by_shape(base, value, where, warnings)
            continue
        if key == RISK_BY_SHAPE and isinstance(value, dict):
            out[key] = _merge_risk_by_shape(base[key], value, where, warnings)
            continue
        out[key] = _merge(base[key], value, where, warnings)
    return out


def _known_shape(shape: str) -> bool:
    return shape in _shapes.NAMES or _shapes.is_ratio(shape)


def _merge_risk_by_shape(base: dict[str, Any], over: dict[str, Any], path: str, warnings: list[str]) -> dict:
    """The per-shape risk caps with `over` merged in. A shape `shapes.classify` never names, and a cap
    that is not a share of net liq above 0 and at most 1, are reported and leave the shared cap."""
    out = copy.deepcopy(base)
    for shape, value in over.items():
        if shape.startswith("_"):
            continue
        if not _known_shape(shape):
            warnings.append(f"{path}.{shape}: unknown shape, ignored")
        elif value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1
        ):
            warnings.append(f"{path}.{shape}: expected a share of net liq above 0 and at most 1, ignored")
        else:
            out[shape] = value
    return out


def per_trade_risk_pct(cands: dict[str, Any], shape: str | None) -> float:
    """The share of net liq one trade of `shape` may risk: the shape's own cap in
    `per_trade_risk_pct_by_shape`, else that of the shape it is a variant of ("jade lizard (put wing)"
    is a jade lizard), else the shared `per_trade_risk_pct`."""
    name = _risk_shape(cands, shape)
    return float(cands["per_trade_risk_pct"] if name is None else cands[RISK_BY_SHAPE][name])


def per_trade_risk_key(cands: dict[str, Any], shape: str | None) -> str:
    """The key `per_trade_risk_pct` reads its answer from."""
    name = _risk_shape(cands, shape)
    base = "portfolio.candidates"
    return f"{base}.per_trade_risk_pct" if name is None else f"{base}.{RISK_BY_SHAPE}.{name}"


def _risk_shape(cands: dict[str, Any], shape: str | None) -> str | None:
    own = cands.get(RISK_BY_SHAPE) or {}
    names = (shape or "", (shape or "").split(" (")[0])
    return next((n for n in names if own.get(n) is not None), None)


def _merge_by_shape(rule: dict[str, Any], over: dict[str, Any], path: str, warnings: list[str]) -> dict:
    """A rule's per-shape targets with `over` merged in. Any shape `shapes.classify` names may be added
    (a ratio butterfly by its quantities, "1-3-2"), carrying only the rule's own fields; a shape it
    never names is reported, as a misspelt key is."""
    out = copy.deepcopy(rule["by_shape"])
    fields = {k for k in rule if k not in ("enabled", "by_shape", "max_gain_cap")}
    for shape, entry in over.items():
        if shape.startswith("_"):
            continue
        where = f"{path}.{shape}"
        if not _known_shape(shape):
            warnings.append(f"{where}: unknown shape, ignored")
            continue
        if not isinstance(entry, dict):
            warnings.append(f"{where}: expected an object")
            continue
        if shape in out:
            out[shape] = _merge(out[shape], entry, where, warnings)
            continue
        kept = {}
        for name, value in entry.items():
            if name.startswith("_"):
                continue
            if name in fields:
                kept[name] = copy.deepcopy(value)
            else:
                warnings.append(f"{where}.{name}: unknown key, ignored")
        out[shape] = kept
    return out


def for_shape(rule: dict[str, Any], shape: str | None, field: str) -> tuple[float, Any, bool]:
    """A rule's threshold and evidence grade for a trade of `shape`: its `by_shape` entry where it has
    one (a field the entry leaves out is the rule's own), else the rule's. The flag is True when the
    shape's own entry set it."""
    entry = (rule.get("by_shape") or {}).get(shape or "") or {}
    return float(entry.get(field, rule[field])), entry.get("evidence", rule["evidence"]), bool(entry)


def _check_positions(rules: dict[str, Any], warnings: list[str]) -> None:
    for sym, entry in (rules.get("positions") or {}).items():
        if not isinstance(entry, dict):
            warnings.append(f"positions.{sym}: expected an object")
            continue
        for rule in entry.get("disable") or []:
            if rule not in RULE_IDS:
                warnings.append(f"positions.{sym}.disable: unknown rule '{rule}'")


def _is_call_contract(key: str) -> bool:
    """An OCC call contract, spaces ignored: a root, then YYMMDD, C, and the strike in eight digits."""
    compact = "".join(str(key).split()).upper()
    code = compact[-15:]
    return len(compact) > 15 and code[6] == "C" and (code[:6] + code[7:]).isdigit()


def _check_trades(rules: dict[str, Any], warnings: list[str]) -> None:
    """Say what a `trades` entry holds that does nothing. Keyed by a trade ID: a field other than intent,
    disable and note, or a rule `disable` does not know. Keyed by a long contract: a `continues` that is
    not a call contract or names its own long, a field other than intent, continues and note, an intent
    other than pmcc or diagonal. Any other key."""
    for key, entry in (rules.get("trades") or {}).items():
        if key.startswith("_"):
            continue
        if _tradeids.is_trade_id(key):
            if not isinstance(entry, dict):
                warnings.append(f"trades.{key}: expected an object")
                continue
            for field in entry:
                if not field.startswith("_") and field not in TRADE_ID_KEYS:
                    warnings.append(f"trades.{key}.{field}: unknown key for a trade ID, ignored")
            for rule in entry.get("disable") or []:
                if rule not in RULE_IDS:
                    warnings.append(f"trades.{key}.disable: unknown rule '{rule}'")
            continue
        if not _is_call_contract(key):
            warnings.append(
                f"trades.{key}: neither a trade ID (e.g. 'XYZ-260401-1') nor a call contract "
                "(e.g. 'XYZ 280121C00040000'), ignored"
            )
            continue
        if isinstance(entry, dict) and "continues" in entry:
            old = entry["continues"]
            if not isinstance(old, str) or not _is_call_contract(old):
                warnings.append(f"trades.{key}.continues: not a call contract, ignored")
            elif "".join(old.split()).upper() == "".join(key.split()).upper():
                warnings.append(f"trades.{key}.continues: a long cannot continue itself, ignored")
        if not isinstance(entry, dict):
            warnings.append(f"trades.{key}: expected an object")
            continue
        for field in entry:
            if not field.startswith("_") and field not in TRADE_KEYS:
                warnings.append(f"trades.{key}.{field}: unknown key, ignored")
        if entry.get("intent") is not None and entry["intent"] not in TRADE_INTENTS:
            warnings.append(f"trades.{key}.intent: '{entry['intent']}' is not pmcc or diagonal, ignored")


def effective(overrides: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    """The default with `overrides` merged over it, and every override that could not be applied."""
    warnings: list[str] = []
    rules = _merge(DEFAULT_RULES, overrides or {}, "", warnings)
    _check_positions(rules, warnings)
    _check_trades(rules, warnings)
    return rules, warnings


def load(path: Path | None = None) -> tuple[dict[str, Any], list[str], str | None]:
    """The effective ruleset, its warnings, and the override file used (None when there is none)."""
    target = path or overrides_path()
    if not target.exists():
        return effective(None) + (None,)
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        rules, warnings = effective(None)
        return (
            rules,
            [f"{target.name}: unreadable ({exc}); the default ruleset is in force", *warnings],
            str(target),
        )
    rules, warnings = effective(doc if isinstance(doc, dict) else {})
    return rules, warnings, str(target)


def _entries(
    rules: dict[str, Any], underlying: str, trade_id: str | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A name's override entry (`positions.<SYM>`) and a trade's own (`trades.<ID>`), each {} when absent or
    not an object."""
    name = (rules.get("positions") or {}).get(underlying) or {}
    own = ((rules.get("trades") or {}).get(trade_id) or {}) if trade_id else {}
    return (name if isinstance(name, dict) else {}), (own if isinstance(own, dict) else {})


def override(rules: dict[str, Any], underlying: str, trade_id: str | None = None) -> dict[str, Any]:
    """The overrides that apply to one trade: the name's (`positions.<SYM>`) with the trade's own
    (`trades.<ID>`) over them, field by field; `disable` lists add up."""
    name, own = _entries(rules, underlying, trade_id)
    out = {**name, **{k: v for k, v in own.items() if not k.startswith("_")}}
    out["disable"] = list(dict.fromkeys([*(name.get("disable") or []), *(own.get("disable") or [])]))
    return out


def name_intent(rules: dict[str, Any], underlying: str) -> str | None:
    """The intent set on a name (`positions.<SYM>.intent`), whatever trades it describes."""
    intent = _entries(rules, underlying, None)[0].get("intent")
    return intent if isinstance(intent, str) else None


def is_naked_short_puts(legs: list[dict[str, Any]]) -> bool:
    """Whether every leg is a short put (and there is one): the trade a wheel is about."""
    return bool(legs) and all(leg.get("right") == "P" and (leg.get("quantity") or 0) < 0 for leg in legs)


def intent_fits(intent: str, legs: list[dict[str, Any]]) -> bool:
    """Whether a name's intent can describe a trade of these legs. `wheel` and `no_wheel` are about a naked
    short put; `pmcc` and `diagonal` about a trade with a call in it. Any other intent is a free label
    (`hedge`, `income`), shown on the trade, and describes any trade."""
    if intent in ("wheel", "no_wheel"):
        return is_naked_short_puts(legs)
    if intent in ("pmcc", "diagonal"):
        return any(leg.get("right") == "C" for leg in legs)
    return True


def trade_intent(
    rules: dict[str, Any], underlying: str, trade_id: str | None, legs: list[dict[str, Any]]
) -> str | None:
    """A trade's intent. Its own (`trades.<ID>.intent`) is the answer. A name's (`positions.<SYM>.intent`)
    is one only for a trade it can describe: a name marked `pmcc` for its call diagonal says nothing about
    a naked put on the same name, which stays undecided and is asked."""
    own = _entries(rules, underlying, trade_id)[1].get("intent")
    if isinstance(own, str):
        return own
    intent = name_intent(rules, underlying)
    return intent if intent is not None and intent_fits(intent, legs) else None


def disabled(rules: dict[str, Any], underlying: str, rule_id: str, trade_id: str | None = None) -> bool:
    """Whether a rule is off for this trade: by the name's or the trade's `disable`, or its section."""
    if rule_id in override(rules, underlying, trade_id)["disable"]:
        return True
    section, _, name = rule_id.partition(".")
    node = rules.get(section) or {}
    # `risk.oversize` and the like are switched by their section's own `enabled`.
    node = node.get(name, node) if name else node
    return isinstance(node, dict) and node.get("enabled") is False

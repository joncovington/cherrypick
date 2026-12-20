"""Which arms a module runs now: its config's registry, and the one rule that reads a ledger by it.

**An arm the module's registry does not hold is history.** It is shown on its own, never paired with
or added into a registry arm, and needs no prefix to say so: a past `advised:` book of the retired
advisor loop and an arm deleted from a config read the same way. An arm switched off
(`enabled: false`) is still in the registry, so it is not history.

Each module names its arms in its own config under the suite's accepted spellings
(`config.ARM_REGISTRY_KEYS`), with three shapes of its own:

- **meic** keeps its registry in `meic.risk.json` (`$MEIC_RISK_CONFIG` when set), not `meic.json`.
- **earnings** books each strategy as `strat_test:<strategy>`, from its `strategies` block, plus
  `filtered:<strategy>` for the iron condor and iron fly (#2110) and the exit arms
  `exit:<exit>:<strategy>` (protect-breakeven on the condor, hold-3 on the expected move butterfly),
  each set apart from every pooled figure.
- **calendars** runs the same books again under a `friday:` prefix (its Friday entry regime).
- **automations** names each automation in its `automations` block; that name is the arm.

**Fail open.** A config that is missing, unreadable or names no registry is `None`, and `None` makes
nothing history: a lost file must never hide or unpair a live arm. Read by the CLIs alone; the
readers take the registry as a parameter, so a test never reads this machine's config.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path

from cherrypick.core import config as _config
from cherrypick.core import home as _home

#: Where a module's registry lives when it is not `<module>.json`, with the env var that moves it.
REGISTRY_FILES: dict[str, tuple[str, str | None]] = {"meic": ("meic.risk.json", "MEIC_RISK_CONFIG")}

EARNINGS_BOOK = "strat_test:"
#: Earnings' filtered arm (#2110): a paper twin of the control that opens only the entries the season
#: review's declared filters keep. A registry arm, set apart from every pooled earnings figure.
EARNINGS_FILTERED = "filtered:"
EARNINGS_FILTERED_STRATEGIES = ("iron_condor", "iron_fly")
#: Earnings' exit arm: a paper twin of the control that copies every entry and adds one exit. Exit ->
#: the strategies it runs on. A registry arm, set apart from every pooled earnings figure.
EARNINGS_EXIT = "exit:"
EARNINGS_EXIT_ARMS: dict[str, tuple[str, ...]] = {
    "protect-breakeven": ("iron_condor",),
    "hold-3": ("expected_move_butterfly",),
}
#: The earnings arms set apart from every pooled figure, by prefix -> group: the past advisor twins,
#: the filtered arm and the exit arm trade the same events as the strategy arms again.
EARNINGS_SET_APART_PREFIXES = {"advised:": "advised", EARNINGS_FILTERED: "filtered", EARNINGS_EXIT: "exit"}
FRIDAY_PREFIX = "friday:"


def registry_path(module: str, config_dir: Path | None = None) -> Path:
    """The file a module's registry is read from."""
    name, env = REGISTRY_FILES.get(module, (f"{module}.json", None))
    if env and os.environ.get(env):
        # `~` and `%VAR%`/`$VAR` resolve as the module's own path does (meic `paths.risk_profiles_path`).
        return Path(os.path.expandvars(os.environ[env])).expanduser()
    return Path(config_dir or _home.config_dir()) / name


def _names(block: object) -> list[str]:
    """A block's arm names: its keys, less the `_`-prefixed notes a config keeps beside them."""
    return [str(k) for k in block if not str(k).startswith("_")] if isinstance(block, dict) else []


def arms_in(module: str, doc: object) -> frozenset[str] | None:
    """The arms a module's config `doc` names, by the module's own shape; None when it names none."""
    if not isinstance(doc, dict):
        return None
    if module == "earnings":
        names = _names(doc.get("strategies"))
        if not names:
            return None
        filtered = (f"{EARNINGS_FILTERED}{s}" for s in names if s in EARNINGS_FILTERED_STRATEGIES)
        exits = (f"{EARNINGS_EXIT}{e}:{s}" for e, ss in EARNINGS_EXIT_ARMS.items() for s in names if s in ss)
        return frozenset(f"{EARNINGS_BOOK}{s}" for s in names) | frozenset(filtered) | frozenset(exits)
    if module == "automations":
        names = _names(doc.get("automations"))
        return frozenset(names) if names else None
    present = any(k in doc for k in _config.ARM_REGISTRY_KEYS)
    names = _names(_config.registry(doc, label=module))
    if not present or not names:
        return None
    if module == "calendars":
        return frozenset(names) | frozenset(f"{FRIDAY_PREFIX}{b}" for b in names)
    return frozenset(names)


def module_arms(module: str, config_dir: Path | None = None) -> frozenset[str] | None:
    """The arms the module's config names now, or None (fail open) when it cannot be read."""
    try:
        doc = json.loads(registry_path(module, config_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return arms_in(module, doc)


def registries(modules: Iterable[str], config_dir: Path | None = None) -> dict[str, frozenset[str] | None]:
    """`{module: its arms or None}` for each module."""
    return {m: module_arms(m, config_dir) for m in modules}


def is_history(arm: str | None, registry: frozenset[str] | set[str] | None) -> bool:
    """Whether `arm` is history: the registry is known and does not hold it."""
    return registry is not None and arm not in registry


def earnings_set_apart_group(arm: str | None) -> str | None:
    """The group an earnings arm is set apart in, or None for a strategy arm a pooled figure adds up.
    The console's `earningsSetApartGroup` is the same rule."""
    for prefix, group in EARNINGS_SET_APART_PREFIXES.items():
        if (arm or "").startswith(prefix):
            return group
    return None


__all__ = [
    "EARNINGS_EXIT",
    "EARNINGS_EXIT_ARMS",
    "EARNINGS_FILTERED",
    "EARNINGS_FILTERED_STRATEGIES",
    "EARNINGS_SET_APART_PREFIXES",
    "REGISTRY_FILES",
    "arms_in",
    "earnings_set_apart_group",
    "is_history",
    "module_arms",
    "registries",
    "registry_path",
]

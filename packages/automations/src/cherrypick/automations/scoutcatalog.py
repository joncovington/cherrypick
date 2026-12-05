"""What the advisor's scout (#1728) is told about automations, and what it must not repeat. Pure.

- **`catalog()`** is what the scout's model may read: the Builder's schema (`builderform.schema`, every
  choice the form offers, from the engine's own tables) and worked examples: the shipped automations
  cut to their trade (`core.automationkey.spec`) and the entry each entry preset writes. It reads **no
  config**: nothing of this machine's (its automations, groups, budgets, accounts) can reach a model
  through it. `tests/test_scoutcatalog.py` holds that, shown to fail.
- **`known(config)`** is the other way round: the hash of every automation saved on this machine
  (`drafts.editable`, the written spelling the Builder's check returns for a candidate), so a candidate
  already saved is refused. Hashes only; it never goes to a model.
"""

from __future__ import annotations

import copy

from cherrypick.core import automationkey

from . import arms as arms_mod
from . import builderform, drafts, entrypresets
from . import config as config_mod


def catalog() -> dict:
    """The schema and the examples a scout's brief is built from. Reads no config."""
    shipped = [automationkey.spec(drafts._written(copy.deepcopy(a))) for a in arms_mod.ARMS.values()]
    entries = []
    for name in entrypresets.ENTRIES:
        try:
            built = entrypresets.build_entry(name)
        except entrypresets.Refused:
            continue
        entries.append({"preset": name, "entry": built["entry"]})
    return {"ok": True, "schema": builderform.schema(), "examples": shipped, "entry_examples": entries}


def known(config: dict) -> dict:
    """The trade hash of every automation saved on this machine, shipped or added."""
    names = sorted({*arms_mod.ARMS, *config_mod.arm_overrides(config)})
    shas = sorted({automationkey.spec_sha(spec) for n in names if (spec := drafts.editable(config, n))})
    return {"ok": True, "count": len(shas), "shas": shas}

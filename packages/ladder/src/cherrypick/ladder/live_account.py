"""Which live account this process trades: the real one, or a paper pair (`live_loop --login <name>`).

The ladder has one real live account, the `live` block, designated through the suite's own login. Beside
it `live_accounts` may hold **paper pairs**, keyed by an Alpaca account name (`alpaca.paper`; the names
are `cherrypick.core.auth.accountnames`, defined in the suite config's `broker.accounts`). A pair is a
FULL live block of its own: its arm, funds, sizes, caps and attestation are written for it and never
taken from `live`, because a cap carried across is how one account trades another's size. Only what is
the same for every account comes from `live` when the pair leaves it out (`SHARED_KEYS`): the clock,
the splits of the funds and what the halt does to a resting buy. A second REAL account is not built, and
its name is refused.

`stage` says whether a pair's orders are sent (`STAGES`), so a pair that also carries `dry_run` or
`arm_persists` is refused. A pair has no arm record: the one in the state folder is the real account's.

A process names its account once, at startup (`activate`); every live file then follows from it. The
real account's process never calls more than `activate(None)`, which changes nothing.
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any

from cherrypick.core import home as _home
from cherrypick.core.auth import accountnames as _names

MODULE = "ladder"
STAGES = ("dry_run", "trial", "on")
SHARED_KEYS = ("session_start", "disarm_at", "splits", "on_halt")

_name: str | None = None
_stage: str | None = None


class LiveAccountError(ValueError):
    pass


def suite_config() -> dict[str, Any]:
    """The suite config, for its `broker` block; {} when it cannot be read, which names no account."""
    try:
        doc = json.loads(_home.config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def paper_name(name: Any) -> str:
    """`name` when it is a paper account the suite config defines, else raises saying why not."""
    try:
        found = _names.account(str(name), suite_config())
    except _names.AccountNameError as exc:
        raise LiveAccountError(str(exc)) from exc
    if not found.paper:
        raise LiveAccountError(f"{name}: a second real account on the ladder is not built")
    return found.name


# --------------------------------------------------------------------------- this process
def activate(name: str | None) -> None:
    global _name, _stage
    _name, _stage = (None if name is None else paper_name(name)), None


def use_stage(stage: str) -> None:
    """Work on one stage's ledger of the pair this process is."""
    global _stage
    if stage not in STAGES:
        raise LiveAccountError(f"stage {stage!r} is not one of {', '.join(STAGES)}")
    _stage = stage


def on_paper() -> bool:
    """Whether THIS process trades a paper pair: the one answer behind the adapter it gets."""
    return _name is not None


def arm_exempt() -> bool:
    """Whether this process trades with no arm record: a paper pair, whose orders are simulated, and never
    the real account. The record in the state folder is the real account's: an exempt process does not
    read it, write it or remove it."""
    return on_paper()


def sends() -> bool:
    """Whether a paper pair's orders go to Alpaca, by the LEDGER being worked on and not the config's
    stage: a lot bought in `trial` still needs its sell after the config went back to `dry_run`."""
    return stage() in ("trial", "on")


def id_tag() -> str:
    """What this stage's client ids end with, so that no two stages ever use, or adopt, one id."""
    return ".t" if stage() == "trial" else ""


def name() -> str | None:
    return _name


def stage() -> str | None:
    """The stage whose ledger this process works on; None for the real account."""
    return _stage if on_paper() else None


def live_key() -> str:
    """What the order ids it publishes are filed under: `ladder`, or `ladder.<account name>`."""
    return f"{MODULE}.{_name}" if _name else MODULE


def log_name() -> str:
    return f"ladder_live.{_name}.log" if _name else "ladder_live.log"


def account_dir() -> str:
    """The folder of what belongs to the ACCOUNT, whatever the stage: the hold and the tick lock."""
    return os.path.join(str(_home.home()), "data", "ladder", *([_name] if _name else []))


def stage_dir(which: str | None) -> str:
    """The folder of one stage's ledger and what is kept beside it. `on` is the account's own."""
    if on_paper() and which is None:
        raise LiveAccountError("a paper pair works on a stage's ledger, and none is chosen")
    return account_dir() if which in (None, "on") else os.path.join(account_dir(), which)


def data_dir() -> str:
    return stage_dir(stage())


def ledger_path(which: str | None) -> str:
    return os.path.join(stage_dir(which), "live_trades.db")


# --------------------------------------------------------------------------- the config
def _entries(config: dict) -> dict[str, dict]:
    raw = (config or {}).get("live_accounts")
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if not str(k).startswith("_") and isinstance(v, dict)}


def config_view(config: dict, name: str) -> dict:
    """The config a pair's loop reads: a copy with `live` replaced by the pair's own block."""
    name = paper_name(name)
    entry = _entries(config).get(name)
    if entry is None:
        raise LiveAccountError(f"no live_accounts.{name} entry in the ladder's config")
    for key in ("dry_run", "arm_persists"):
        if key in entry:
            raise LiveAccountError(f"live_accounts.{name}: a paper pair has `stage`, not `{key}`")
    which = entry.get("stage", "dry_run")
    if which not in STAGES:
        raise LiveAccountError(f"live_accounts.{name}: stage {which!r} is not one of {', '.join(STAGES)}")
    base = config.get("live") or {}
    shared = {k: base[k] for k in SHARED_KEYS if k in base and k not in entry}
    view = copy.deepcopy({**config, "live": {**entry, **shared}})
    view["live"].update(stage=which, dry_run=which == "dry_run")
    return view


def _holds(name: str) -> bool:
    """Whether a named pair has a lot or a working order in any stage."""
    from cherrypick.ladder import paper_pair

    before = _name, _stage
    try:
        activate(name)
        return any(paper_pair.holds(which) for which in STAGES)
    except LiveAccountError:
        return False
    finally:
        activate(before[0])
        if before[1] is not None:
            use_stage(before[1])


def shared_account_problem(config: dict, name: str) -> str | None:
    """Why this pair and another may not both run, or None. One Alpaca key is stored, so every paper name
    is the same account today, where each would read the other's shares as its own. One switched off that
    still holds counts too; it is not itself refused, so that its lots keep their sells."""
    entries = _entries(config)
    if (entries.get(name) or {}).get("enabled") is not True:
        return None
    others = [k for k in sorted(entries) if k != name and _names.is_paper_key(f"{MODULE}.{k}")]
    others = [k for k in others if entries[k].get("enabled") is True or _holds(k)]
    return f"the same Alpaca account is also traded by: {', '.join(others)}" if others else None


def problems(config: dict) -> list[str]:
    """What is wrong with `live_accounts`, one line each, for `cli check`."""
    out = []
    for name in _entries(config):
        try:
            config_view(config, name)
        except LiveAccountError as exc:
            out.append(str(exc))
            continue
        shared = shared_account_problem(config, name)
        if shared:
            out.append(f"live_accounts.{name}: {shared}")
    return out

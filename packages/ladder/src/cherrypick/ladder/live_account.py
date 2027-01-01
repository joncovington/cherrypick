"""Which live account this process trades: the main one, another broker login's, or a paper pair
(`live_loop --login <name>`).

The main account is the `live` block, designated through the suite's own login. Beside it `live_accounts`
may hold two kinds of entry, told apart by the key:

- **another real account**, keyed by its broker login (`margin`), a login of the suite config's
  `broker.logins`. A `tastytrade.*` name is refused: the suite's readers find a real account by login, so
  one under another spelling would trade unwatched. It has its own credentials, designation, arm record and
  files, and `dry_run` and `arm_persists` of its own. It yields to the other real accounts
  (`other_accounts`) and spends only its own cash.
- **a paper pair**, keyed by an Alpaca account name (`alpaca.paper`; the names are
  `cherrypick.core.auth.accountnames`, defined in `broker.accounts`). `stage` says whether its orders are
  sent (`STAGES`), so one that also carries `dry_run` or `arm_persists` is refused. It has no arm record.

Either is a FULL live block of its own: its arm, funds, sizes, caps and attestation are written for it and
never taken from `live`, because a cap carried across is how one account trades another's size. Only what
is the same for every account comes from `live` when the entry leaves it out (`SHARED_KEYS`): the clock,
the splits of the funds and what the halt does to a resting buy.

A process names its account once, at startup (`activate`); every live file then follows from it. The
main account's process never calls more than `activate(None)`, which changes nothing.
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any

from cherrypick.core import home as _home
from cherrypick.core.auth import accountnames as _names
from cherrypick.core.auth import logins as _logins

MODULE = "ladder"
STAGES = ("dry_run", "trial", "on")
SHARED_KEYS = ("session_start", "disarm_at", "splits", "on_halt")
LEDGER = "live_trades.db"
#: Where a further real account's view keeps the main account's block, which its own replaced.
MAIN_BLOCK = "main_live"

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
        block = "the `live` block" if _logins.is_default(found.login) else f"live_accounts.{found.login}"
        raise LiveAccountError(f"{name} trades under its login's own key: {block}")
    return found.name


def _suite_logins() -> set[str]:
    """The further logins the suite config names (`broker.logins`), main left out."""
    broker = suite_config().get("broker")
    raw = broker.get("logins") if isinstance(broker, dict) else None
    names = {e.get("name") for e in raw if isinstance(e, dict)} if isinstance(raw, list) else set()
    return {n for n in names if _logins.valid_login_name(n) and not _logins.is_default(n)}


def login_name(name: Any) -> str:
    """`name` when it is another broker login the suite config names, else raises saying why not."""
    try:
        login = _logins.check_login_name(str(name))
    except _logins.LoginNameError as exc:
        raise LiveAccountError(str(exc)) from exc
    if _logins.is_default(login):
        raise LiveAccountError(f"{name}: the main login's account is the `live` block, with no --login")
    if login not in _suite_logins():
        raise LiveAccountError(f"{name}: not in the suite config's broker.logins")
    return login


def account_name(name: Any) -> str:
    """The key of a live account beside the main one. No login name holds a dot and every account name
    does, so the dot says which kind it is."""
    return paper_name(name) if "." in str(name) else login_name(name)


# --------------------------------------------------------------------------- this process
def activate(name: str | None) -> None:
    global _name, _stage
    _name, _stage = (None if name is None else account_name(name)), None


def use_stage(stage: str) -> None:
    """Work on one stage's ledger of the pair this process is."""
    global _stage
    if stage not in STAGES:
        raise LiveAccountError(f"stage {stage!r} is not one of {', '.join(STAGES)}")
    _stage = stage


def on_paper() -> bool:
    """Whether THIS process trades a paper pair: the one answer behind the adapter it gets."""
    return _name is not None and _names.is_paper_key(live_key())


def login() -> str | None:
    """The broker login of the real account this process trades, when it is not the main one."""
    return None if _name is None or on_paper() else _name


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
    """What the order ids it publishes are filed under: `ladder`, or `ladder.<login or account name>`."""
    return f"{MODULE}.{_name}" if _name else MODULE


def arm_key() -> str:
    """Whose arm record this process reads and writes. A paper pair has none; one that asked by mistake
    gets the main account's name, which its own tests hold it never to touch."""
    return MODULE if on_paper() else live_key()


def log_name() -> str:
    return f"ladder_live.{_name}.log" if _name else "ladder_live.log"


def account_dir() -> str:
    """The folder of what belongs to the ACCOUNT, whatever the stage: the hold and the tick lock."""
    return os.path.join(main_dir(), *([_name] if _name else []))


def main_dir() -> str:
    """The main account's folder, which holds every other account's."""
    return os.path.join(str(_home.home()), "data", "ladder")


def stage_dir(which: str | None) -> str:
    """The folder of one stage's ledger and what is kept beside it. `on` is the account's own."""
    if on_paper() and which is None:
        raise LiveAccountError("a paper pair works on a stage's ledger, and none is chosen")
    return account_dir() if which in (None, "on") else os.path.join(account_dir(), which)


def data_dir() -> str:
    return stage_dir(stage())


def ledger_path(which: str | None) -> str:
    return os.path.join(stage_dir(which), LEDGER)


# --------------------------------------------------------------------------- the config
def _entries(config: dict) -> dict[str, dict]:
    raw = (config or {}).get("live_accounts")
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if not str(k).startswith("_") and isinstance(v, dict)}


def _shared(base: dict, entry: dict) -> dict:
    """What an entry takes from `live`: the `SHARED_KEYS` it leaves out, and nothing else."""
    return {k: base[k] for k in SHARED_KEYS if k in base and k not in entry}


def config_view(config: dict, name: str) -> dict:
    """The config the named account's loop reads: a copy with `live` replaced by the account's own block."""
    name = account_name(name)
    entry = _entries(config).get(name)
    if entry is None:
        raise LiveAccountError(f"no live_accounts.{name} entry in the ladder's config")
    view = copy.deepcopy({**config, "live": {**entry, **_shared(config.get("live") or {}, entry)}})
    if not _names.is_paper_key(f"{MODULE}.{name}"):
        if "stage" in entry:
            raise LiveAccountError(
                f"live_accounts.{name}: `stage` is a paper pair's key; this account is real"
            )
        view[MAIN_BLOCK] = copy.deepcopy(config.get("live"))
        return view
    for key in ("dry_run", "arm_persists"):
        if key in entry:
            raise LiveAccountError(f"live_accounts.{name}: a paper pair has `stage`, not `{key}`")
    which = entry.get("stage", "dry_run")
    if which not in STAGES:
        raise LiveAccountError(f"live_accounts.{name}: stage {which!r} is not one of {', '.join(STAGES)}")
    view["live"].update(stage=which, dry_run=which == "dry_run")
    return view


def _real_entries(config: dict) -> dict[str, dict]:
    """The `live_accounts` entries of further real accounts, by login: a paper pair's key has a dot."""
    return {k: v for k, v in _entries(config).items() if "." not in k}


def other_blocks(view: dict) -> dict[str, Any]:
    """The live block of every real account but this process's own, main's first, from its `config_view`."""
    mine = login()
    return {"main": view.get(MAIN_BLOCK)} | {k: v for k, v in _real_entries(view).items() if k != mine}


def same_account_problem(config: dict, designated: str | None) -> str | None:
    """Why this login's account may not trade, or None: another real live account of the ladder is
    designated to the same broker account, where each would read the other's shares as its own."""
    from cherrypick.ladder import credentials

    if login() is None or not designated:
        return None
    others = {"main": credentials.designated_account}
    for name in sorted(_real_entries(config)):
        if name != login() and _logins.valid_login_name(name):
            others[name] = credentials.designation(name).designated_account
    same = [name for name, number in others.items() if number() == designated]
    return f"the same broker account is also traded by: {', '.join(same)}" if same else None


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


def funds_of(block: Any) -> set[str]:
    """The funds a live block lists."""
    listed = block.get("symbols") if isinstance(block, dict) else None
    return {str(f).strip().upper() for f in listed} if isinstance(listed, list) else set()


def _overlaps(config: dict) -> list[str]:
    """Each fund that two real accounts both trade: the same bet twice, and a loss sold in one while the
    other buys the fund back can be lost for tax."""
    held = [("`live`", funds_of(config.get("live")))]
    held += [(f"live_accounts.{k}", funds_of(v)) for k, v in sorted(_real_entries(config).items())]
    out = []
    for i, (where, funds) in enumerate(held):
        for other, theirs in held[:i]:
            both = sorted(funds & theirs)
            if both:
                out.append(f"{where}: {', '.join(both)} also trades in {other}; one real account per fund")
    return out


def problems(config: dict) -> list[str]:
    """What is wrong with `live_accounts` and `live_total`, one line each, for `cli check`."""
    from cherrypick.ladder import live_gates

    out = []
    for name in _entries(config):
        try:
            view = config_view(config, name)
        except LiveAccountError as exc:
            out.append(str(exc))
            continue
        if _names.is_paper_key(f"{MODULE}.{name}"):
            shared = shared_account_problem(config, name)
            if shared:
                out.append(f"live_accounts.{name}: {shared}")
        else:
            out += [f"live_accounts.{name}: {bad}" for bad in live_gates.limit_problems(view["live"])]
    if _real_entries(config):
        out += _overlaps(config) + live_gates.total_problems(config)
    return out

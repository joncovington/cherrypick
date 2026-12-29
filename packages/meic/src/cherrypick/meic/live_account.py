"""One live account per process: the main login's, or another broker login's (`--login <name>`).

MEIC trades live in a LIVE ACCOUNT -- one (broker login, account) pair. The main login's is the top
level `live` block, as it always was. Each further login that trades has its own entry under
`live_accounts.<login>` in MEIC's config, a FULL live block of its own: its symbol, arm, caps, kill
criteria and gate-0 attestation are written for it, never inherited from `live`, because a cap carried
across from another account (another symbol's dollars, another account's size) is exactly the
"widen it once armed" failure the guarded live config exists to stop. Only the timing keys, which are
the same wall clock for every account, and `on_halt` are taken from `live` when the entry leaves them
out.

A process names its live account once, at startup (`activate`): from then on
- every live file is that account's (`paths.live_data_dir`, `paths.live_key`, `paths.live_log_name`);
- the broker session is that login's own (`core.auth.logins.login_store`, no fallback to main);
- the designated account is that login's for this module (keyring entry `meic:account_number` in the
  login's service, written by `cherrypick account --module meic --login <name> --set <last4>`);
- the config the loop reads is `config_view(cfg, login)`: `live` replaced by the entry, and
  `_live_account` recording which one, so `readiness` can require the entry's own `enabled`.

Main's process never calls any of this beyond `activate(None)`, which changes nothing.

**A paper pair** is an entry keyed by an Alpaca account name (`live_accounts."alpaca.paper"`, `--login
alpaca.paper`; names: `core.auth.accountnames`, defined in the suite config's `broker.accounts`). Its
orders go through `core.alpaca.AlpacaBroker`; its quotes and settlement print still come from the main
tastytrade login, through an object that cannot place an order. A tastytrade account is always keyed by
its login, never by its `tastytrade.*` name: the settlement, fee and watchdog jobs find it by login, so
one under another spelling would trade unwatched, and is refused.
"""

from __future__ import annotations

import copy
from typing import Any

from cherrypick.meic import credentials as _credentials
from cherrypick.meic import paths as _paths

_main_store = _credentials.store  # main's, whichever account this process then becomes

# Keys an entry may leave out and take from `live`: the same clock for every account, and what the halt
# does to a resting entry. Nothing that sizes, selects or permits a trade is here.
SHARED_KEYS = ("disarm_time", "disarm_grace_minutes", "entry_window_start", "entry_window_end", "on_halt")

# Top-level keys a live account carries for itself. `account_deploy_limit_pct` is a PERCENT of this
# account's own capacity, so main's figure is a safe default for it; anything in dollars is not.
ACCOUNT_TOP_KEYS = ("account_deploy_limit_pct",)


class LiveAccountError(ValueError):
    pass


def _suite_config() -> dict[str, Any]:
    """The suite config, for `broker.accounts`; {} when it cannot be read, which names no account."""
    import json

    from cherrypick.core import home as _home

    try:
        doc = json.loads(_home.config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def login_name(name: str | None) -> str:
    """The key of a live account: a login name, or a paper pair's account name (the one kind with a
    dot in it)."""
    from cherrypick.core.auth import accountnames as _names
    from cherrypick.core.auth import logins as _logins

    try:
        if name is None or "." not in str(name):
            return _logins.check_login_name(name)
        found = _names.account(str(name), _suite_config())
    except (_logins.LoginNameError, _names.AccountNameError) as exc:
        raise LiveAccountError(str(exc)) from exc
    if not found.paper:
        block = "the `live` block" if found.login == _paths.MAIN_LOGIN else f"live_accounts.{found.login}"
        raise LiveAccountError(f"{name} trades under its login's own key: {block}")
    return found.name


def is_paper(login: str | None) -> bool:
    """Whether a live account's key is a paper pair's. A login name can hold no dot, and `login_name`
    lets no other dotted name through."""
    return "." in str(login or "")


def on_paper() -> bool:
    """Whether THIS process trades a paper pair: the one answer behind the adapter it is given, its
    freedom from the daily arm and from `enable_live_trading`, and its simulated fees."""
    return is_paper(_paths.live_login())


def use_stage(stage: str) -> None:
    """Work on one stage's ledger of the paper pair this process is."""
    from cherrypick.meic import db as _db

    _paths.set_live_stage(stage)
    _db._DB_PATH = str(_paths.live_db_path())


def _paper_live(login: str, live: dict[str, Any]) -> dict[str, Any]:
    """A paper pair's block with its stage settled. `stage` alone says whether orders are sent, so a
    second key that also says so is refused, and so is a stage nobody defined."""
    if "dry_run" in live:
        raise LiveAccountError(f"live_accounts.{login}: a paper pair has `stage`, not `dry_run`")
    stage = live.get("stage", "dry_run")
    if stage not in _paths.STAGES:
        raise LiveAccountError(
            f"live_accounts.{login}: stage {stage!r} is not one of {', '.join(_paths.STAGES)}"
        )
    return {**live, "stage": stage, "dry_run": stage == "dry_run"}


def entries(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """`live_accounts` as {key: entry}, valid keys only (`main` is the `live` block, never an entry)."""
    raw = cfg.get("live_accounts")
    out: dict[str, dict[str, Any]] = {}
    for name, entry in raw.items() if isinstance(raw, dict) else []:
        if str(name).startswith("_") or not isinstance(entry, dict):
            continue
        try:
            login = login_name(name)
        except LiveAccountError:
            continue
        if login != _paths.MAIN_LOGIN:
            out[login] = entry
    return out


def config_view(cfg: dict[str, Any], login: str | None) -> dict[str, Any]:
    """The config one live account's loop reads. Main: `cfg` itself. Another login: a copy with
    `live` replaced by its `live_accounts` entry (plus the timing keys it leaves out), its own
    `account_deploy_limit_pct` when it names one, and `_live_account` = {login, enabled}. A login
    with no entry raises: there is nothing for that process to trade."""
    login = login_name(login)
    if login == _paths.MAIN_LOGIN:
        return cfg
    entry = entries(cfg).get(login)
    if entry is None:
        raise LiveAccountError(f"no live_accounts.{login} entry in MEIC's config")
    if "stage" in entry and not is_paper(login):
        raise LiveAccountError(f"live_accounts.{login}: `stage` is a paper pair's key; this account is real")
    view = copy.deepcopy(cfg)
    base = cfg.get("live") or {}
    live = {k: v for k, v in entry.items() if k not in ("enabled",) + ACCOUNT_TOP_KEYS}
    for key in SHARED_KEYS:
        if key not in live and key in base:
            live[key] = base[key]
    view["live"] = _paper_live(login, live) if is_paper(login) else live
    for key in ACCOUNT_TOP_KEYS:
        if key in entry:
            view[key] = entry[key]
    view["_live_account"] = {"login": login, "enabled": entry.get("enabled") is True}
    return view


def designation_store(login: str):
    """Where this module's designated account on `login` lives: the login's own keyring service,
    entry `meic:account_number` -- beside the login's secrets, apart from any other module's."""
    from cherrypick.core.auth import CredentialStore
    from cherrypick.core.auth import logins as _logins

    return CredentialStore(_logins.login_service(login), prefix="meic")


def activate(login: str | None) -> str:
    """Make this process the live account of `login` (None or `main`: the main login, a no-op).
    Rebinds the paths, the credentials the loop reads its designation from, and the broker session,
    so every caller that looks them up at call time -- all of them in the live path -- gets this
    account's. Returns the login in force."""
    login = login_name(login)
    _paths.set_live_login(login)
    if login == _paths.MAIN_LOGIN:
        return login
    from types import SimpleNamespace

    from cherrypick.core.auth import SessionManager
    from cherrypick.core.auth import logins as _logins

    from cherrypick.meic import credentials as _creds
    from cherrypick.meic import db as _db
    from cherrypick.meic import session as _session

    _db._DB_PATH = str(_paths.live_db_path())
    if is_paper(login):
        # The designation is the Alpaca account's. The session stays main's: it serves prices, through
        # `market_data`, and nothing on this process's order path is handed it.
        from cherrypick.core import alpaca as _alpaca

        _creds.store = SimpleNamespace(
            designated_account=_alpaca.designated_account,
            get_secret=_creds.store.get_secret,
            secrets_present=_creds.store.secrets_present,
            service_name=_creds.store.service_name,
        )
        return login
    secrets = _logins.login_store(login)
    designation = designation_store(login)
    # The loop reads `_creds.store.designated_account()`; the order path's other reads stay on the
    # login's own secrets. Nothing here can fall back to main's login.
    _creds.store = SimpleNamespace(
        designated_account=designation.designated_account,
        get_secret=secrets.get_secret,
        secrets_present=secrets.secrets_present,
        service_name=secrets.service_name,
    )
    manager = SessionManager(secrets, thread_local=True)
    _session._manager = manager
    _session.get_session = manager.get_session
    _session.reset_session = manager.reset_session
    return login


def shared_account_problem(cfg: dict[str, Any]) -> str | None:
    """Why this account's pair and another of MEIC's may not both run, or None: they are designated to
    one broker account, where their positions would net and each would manage the other's. Read only
    when another entry is enabled, so an install with one live account reads nothing more."""
    from cherrypick.core import alpaca as _alpaca

    mine = _paths.live_login()
    others = [k for k, e in entries(cfg).items() if e.get("enabled") is True and k != mine]
    if mine != _paths.MAIN_LOGIN:
        others.append(_paths.MAIN_LOGIN)
    if not others or (mine != _paths.MAIN_LOGIN and not (cfg.get("_live_account") or {}).get("enabled")):
        return None

    def number(key: str) -> tuple[bool, str | None]:
        if is_paper(key):
            return True, _alpaca.designated_account()
        store = _main_store if key == _paths.MAIN_LOGIN else designation_store(key)
        return False, store.designated_account()

    ours = number(mine)
    same = sorted(k for k in others if ours[1] and number(k) == ours)
    return f"the same broker account is also traded by: {', '.join(same)}" if same else None


def enabled_problem(cfg: dict[str, Any]) -> str | None:
    """Why a non-main live account's view may not act, or None: its own `enabled` must be true (the
    module's `enable_live_trading` stays the master switch over every account)."""
    acct = cfg.get("_live_account")
    if not acct:
        return None
    if not acct.get("enabled"):
        return f"live_accounts.{acct.get('login')}.enabled is not true"
    return None

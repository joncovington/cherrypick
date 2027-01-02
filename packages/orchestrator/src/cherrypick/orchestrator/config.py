"""Config loading and path resolution for cherrypick.

All paths are derived from this file's location or from config values — never hardcoded
absolute paths (a portability guardrail inherited from both sibling modules).
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

from cherrypick.core import home as _home
from cherrypick.core import jsonio as _jsonio
from cherrypick.core import vendor as _vendor

from .util import read_json

# cherrypick runtime root — where config.json, logs/, and state/ live. In a source checkout that is the
# repo root; this module sits at <root>/src/cherrypick/orchestrator/config.py, so the root is 3 parents
# up. An installed copy (no repo root) sets CHERRYPICK_HOME to its runtime dir instead.
# The per-user runtime home for an installed copy (config.json, logs/, state/, dashboard.html, modules/).
_USER_HOME = Path.home() / ".cherrypick"


def _checkout_root() -> Path | None:
    """The orchestrator checkout this code runs from (this file sits at
    <root>/src/cherrypick/orchestrator/config.py, so it is 3 parents up), or None when it is not one.
    Independent of CHERRYPICK_HOME: where the runtime files live says nothing about where the code is."""
    repo_root = Path(__file__).resolve().parents[3]
    if (repo_root / "run.py").exists() or (repo_root / "pyproject.toml").exists():
        return repo_root
    return None


def _source_root() -> Path:
    """The **source anchor** for resolving a module's relative `path` in config (e.g. `../meic`) — the
    orchestrator checkout dir. This stays tied to the checkout even though runtime files
    (config/state/dashboard/logs) now live under the per-user home, so an in-place `path: ../meic` keeps
    resolving into the repo regardless of where config.json physically lives. CHERRYPICK_HOME overrides
    it for an installed copy (where modules come from MODULES_HOME, not a relative checkout)."""
    if os.environ.get("CHERRYPICK_HOME"):
        return _home.home()  # expands ~ and $VARS, as every other package's resolver does
    return _checkout_root() or _USER_HOME


def _logs_home() -> Path:
    """Where cherrypick writes its logs. Always the per-user home (~/.cherrypick/logs), independent of
    ROOT — so log output never lands inside a source checkout and its location is stable and
    user-scoped regardless of how cherrypick is launched. Delegates to the suite-wide resolver, so
    CHERRYPICK_HOME relocates it uniformly with every other package's logs."""
    return _home.logs_dir()


# ROOT is the source anchor for relative module paths (see _source_root); the runtime files themselves
# — config.json, state/, dashboard.html, logs/ — all live under the per-user home now, so nothing runtime
# is written into the checkout.
ROOT = _source_root()
# The checkout the code runs from, whatever CHERRYPICK_HOME says (None when it is not a checkout). A config
# file's shipped example lives there, beside the code, never under the home.
CHECKOUT_ROOT = _checkout_root()
CONFIG_PATH = _home.config_path()
LOGS_DIR = _logs_home()
STATE_DIR = _home.state_dir()

# Where `cherrypick install` materializes module checkouts when a module declares no explicit `path`.
# Precedence: CHERRYPICK_MODULES_HOME (test/override) → CHERRYPICK_HOME/modules → ~/.cherrypick/modules.
# Kept independent of ROOT (via the shared resolver) so a source checkout still parks modules in the user
# dir rather than nesting them (and their runtime data — e.g. Earnings' multi-GB Dolt store) in the repo.
MODULES_HOME = _home.modules_dir()


LEGACY_CONFIG_PATH = ROOT / "config.json"


def effective_config_path() -> Path:
    """The config file to read: the per-user home config (`~/.cherrypick/config.json`) once it exists,
    otherwise a legacy in-repo `config.json` (a source checkout that predates the move). A pure lookup —
    it never writes, so importing/reading has no side effects and test runs can't pollute the real home;
    the actual file move into the home is an explicit step (`cherrypick migrate-home`). Falls back to the
    home path for the 'not found' message when neither exists."""
    if CONFIG_PATH.exists():
        return CONFIG_PATH
    return LEGACY_CONFIG_PATH if LEGACY_CONFIG_PATH.exists() else CONFIG_PATH


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Load and lightly validate the cherrypick config (home config, or a legacy in-repo one until
    migrated — see :func:`effective_config_path`)."""
    cfg_path = path or effective_config_path()
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"cherrypick config not found at {cfg_path}. Copy config.example.json there to create it."
        )
    raw = cfg_path.read_text(encoding="utf-8")
    try:
        cfg = json.loads(raw)
        if not isinstance(cfg, dict) or "modules" not in cfg:
            raise ValueError("config.json missing 'modules' section")
    except ValueError as exc:
        # The live config only: an explicit path is a caller's own file and fails as it always did.
        fallback = None if path is not None else _last_good_fallback(cfg_path, exc)
        if fallback is None:
            raise
        return fallback
    if path is None:
        _remember_good(raw)
    return cfg


# A config that cannot be parsed used to take the whole suite down with it (2026-10-08 audit): the
# supervisor kept its in-memory copy, but every job, the watchdog and every notifier load the file
# fresh, crashed, and could not even read which channels to warn on. Every good load of the live
# config now keeps a copy; a broken one runs on that copy and leaves a marker the watchdog raises.
# Beside the config file itself, never in a separately-resolved state dir: a test that points
# CONFIG_PATH at a temporary file must not overwrite the real home's fallback copy with its fixture.
def last_good_path() -> Path:
    return effective_config_path().with_name("config.last-good.json")


def broken_marker_path() -> Path:
    return effective_config_path().with_name("config.broken.json")


def _remember_good(raw: str) -> None:
    try:
        lg = last_good_path()
        if not lg.exists() or lg.read_text(encoding="utf-8") != raw:
            _jsonio.write_text_atomic(lg, raw)
        broken_marker_path().unlink(missing_ok=True)
    except OSError:
        pass  # keeping a copy is insurance; failing to must never fail a load


def _last_good_fallback(cfg_path: Path, exc: Exception) -> dict[str, Any] | None:
    lg = last_good_path()
    try:
        cfg = json.loads(lg.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # no good copy (a first install): fail loudly, as before
    try:
        from datetime import datetime, timezone

        marker = broken_marker_path()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps(
                {
                    "path": str(cfg_path),
                    "error": f"{type(exc).__name__}: {exc}"[:300],
                    "noticed_at": datetime.now(timezone.utc).isoformat(),
                    "running_on": str(lg),
                }
            ),
            encoding="utf-8",
        )
    except OSError:
        pass
    print(f"WARNING: {cfg_path} is unreadable ({exc}); running on {lg}", file=sys.stderr)
    return cfg


def module_dirname(module_cfg: dict[str, Any], name: str | None = None) -> str:
    """Checkout directory name under MODULES_HOME: the repo basename
    (…/cherrypick-meic.git → cherrypick-meic) when a 'repo' is configured, else the module's key."""
    repo = module_cfg.get("repo")
    if repo:
        stem = str(repo).rstrip("/").rsplit("/", 1)[-1]
        return stem[:-4] if stem.endswith(".git") else stem
    if name:
        return name
    raise ValueError("module config needs a 'repo', a 'path', or a name to locate its checkout")


def module_root(module_cfg: dict[str, Any], name: str | None = None) -> Path:
    """Resolve a module's on-disk root.

    An explicit 'path' (absolute, or relative to cherrypick ROOT) always wins — the dev override for a
    working checkout. With no 'path', the module lives at its managed install location
    MODULES_HOME/<dirname> (see module_dirname), which is where `cherrypick install` clones it.
    """
    raw = module_cfg.get("path")
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            p = ROOT / p
        return p.resolve()
    return (MODULES_HOME / module_dirname(module_cfg, name)).resolve()


def portable_path(p: Any) -> str:
    """Render a filesystem path for display without leaking a drive letter, username, or absolute home
    prefix — the suite guardrail forbids absolute paths on any surface (dashboard, doctor, section cards).
    Collapse the user home to ``~``; else show it relative to the cherrypick source root (ROOT); else
    just the final path component.

    The ROOT-relative leg only applies when the path is actually *under* ROOT. `os.path.relpath` will
    happily walk up out of ROOT and back down (`../../../tmp/...`), which keeps every original segment
    and defeats the whole point of this function. That escape never fired on Windows — a different
    drive raises ValueError — so it stayed invisible until orchestrator CI first ran on Linux.
    """
    path = Path(p)
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        pass
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def paper_db_path(module_cfg: dict[str, Any], name: str | None = None) -> Path:
    """Resolve a module's paper-trades DB file. `paper.paper_db` may be:
      - absolute (used as-is);
      - `~`- or env-prefixed — expanded, so a module whose data lives in the managed home can be pointed
        at e.g. `~/.cherrypick/data/meic/paper_trades.db` without a hardcoded machine path; or
      - relative — resolved against the module checkout root (the historical default).
    Mirrors `dolt_service.data_dir` resolution. One source of truth so every read surface (report,
    reconcile, calibrate, dashboard) and the watchdog freshness check agree on which file the module
    actually writes — a mismatch silently blinds the orchestrator to a module's paper data.
    """
    rel = (module_cfg.get("paper", {}) or {}).get("paper_db", "data/paper_trades.db")
    p = Path(os.path.expandvars(os.path.expanduser(str(rel))))
    if p.is_absolute():
        return p.resolve()
    return (module_root(module_cfg, name) / p).resolve()


# Known-module onboarding defaults (the redesign's step 6): applied when a config omits the
# key, so an existing machine-local config needs ZERO broker keys for connect/account to work.
# Config always wins when present; a genuinely new module still declares its keys in config.
KNOWN_MODULE_DEFAULTS: dict[str, dict[str, Any]] = {
    "meic": {"keyring_service": "meicagent", "broker_tool": ["-m", "cherrypick.meic.tt"]},
    "earnings": {"keyring_service": "earningsagent", "broker_tool": ["-m", "cherrypick.earnings.tt"]},
    "flies": {"keyring_service": "fliesagent", "broker_tool": ["-m", "cherrypick.flies.broker_cli"]},
}


def _module_default(name: str | None, key: str) -> Any:
    return (KNOWN_MODULE_DEFAULTS.get(name or "") or {}).get(key)


def broker_tool(module_cfg: dict[str, Any], name: str | None = None) -> list[str]:
    """The module's broker/credential CLI as an argv prefix, relative to its root. Resolution:
    explicit config -> known-module default (by name) -> a last-resort `-m cherrypick.<name>.tt`.
    Used by connect/account/reconcile so onboarding and the isolation guard drive every module
    through config-declared argv, like everything else."""
    fallback = ["-m", f"cherrypick.{name}.tt"] if name else []
    return list(module_cfg.get("broker_tool") or _module_default(name, "broker_tool") or fallback)


def broker_logins(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Every broker login the suite reads, `main` first: `[{"name", "label", "manage"}]`.

    `main` is the shared login every module reads through, always present. `broker.logins` adds
    others (`[{"name": "margin", "label": "Reg T", "manage": true}]`), each kept in its own keyring
    service (`cherrypick.core.auth.logins`). Absent, empty or malformed means `main` only, so a config
    from before named logins reads exactly as before. A bad or duplicate name is skipped, never
    guessed at. `manage: true` puts that login's accounts in manage's evaluated set and marks them
    as expected to hold positions (reconcile's `managed` role); `main`'s own flag defaults false,
    since its designated account is evaluated already."""
    from cherrypick.core.auth import logins as _logins

    raw = ((cfg.get("broker") or {}) if isinstance(cfg.get("broker"), dict) else {}).get("logins")
    out = [{"name": _logins.DEFAULT_LOGIN, "label": None, "manage": False}]
    seen = {_logins.DEFAULT_LOGIN}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if name == _logins.DEFAULT_LOGIN:
            out[0] = {**out[0], "label": entry.get("label") or None, "manage": bool(entry.get("manage"))}
            continue
        if not _logins.valid_login_name(name) or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "label": entry.get("label") or None, "manage": bool(entry.get("manage"))})
    return out


def broker_login_names(cfg: dict[str, Any]) -> list[str]:
    return [entry["name"] for entry in broker_logins(cfg)]


def read_module_doc(module: str) -> Any:
    """A module's own home config, or None when it is missing or cannot be read."""
    try:
        return json.loads(_home.config_path(module).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def live_ledger_path(module: str, login: str) -> Path:
    """The live ledger of a module's further account on `login`."""
    file, _ = LIVE_LEDGERS.get(module, (f"{module}_trades.db", None))
    return _home.data_dir(module) / login / file


def live_accounts(cfg: dict[str, Any], module: str, module_doc: dict[str, Any] | None = None) -> list[str]:
    """The further live accounts a module trades: the logins under `live_accounts` in its OWN config
    (`~/.cherrypick/config/<module>.json`) that are also in `broker.logins`, and that are either
    enabled or already have a live ledger (`live_ledger_path`; the ladder's must hold an open lot or a
    working order), so an account switched off while it still holds is still managed. The main login's
    live account is
    the module's `live` block and is never listed here. `module_doc` is the module config, for tests;
    absent, the home file is read, and an unreadable one lists nothing."""
    if module_doc is None:
        module_doc = read_module_doc(module)
    raw = module_doc.get("live_accounts") if isinstance(module_doc, dict) else None
    if not isinstance(raw, dict):
        return []
    _, holds = LIVE_LEDGERS.get(module, (None, _ledger_holds_trades))
    known = set(broker_login_names(cfg)[1:])
    out = []
    for login, entry in raw.items():
        if login not in known or not isinstance(entry, dict):
            continue
        if entry.get("enabled") is True or holds(live_ledger_path(module, login)):
            out.append(login)
    return sorted(out)


def paper_pairs(cfg: dict[str, Any], module: str, module_doc: dict[str, Any] | None = None) -> list[str]:
    """The paper pairs a module runs: the `live_accounts` entries keyed by an Alpaca account name the suite
    config defines (`broker.accounts`), that are enabled or whose ledger, in any stage, has traded (for
    the ladder, holds a lot or a working order), so one switched off while it holds is still run. Never
    in `live_accounts`: every reader of that list reads real money."""
    from cherrypick.core.auth import accountnames as _names

    if module_doc is None:
        module_doc = read_module_doc(module)
    raw = module_doc.get("live_accounts") if isinstance(module_doc, dict) else None
    out = []
    for name, entry in raw.items() if isinstance(raw, dict) else []:
        if not isinstance(entry, dict) or not _names.is_paper_key(f"{module}.{name}"):
            continue
        try:
            _names.account(name, cfg)
        except _names.AccountNameError:
            continue
        base = _home.data_dir(module) / name
        file, holds = LIVE_LEDGERS.get(module, (f"{module}_trades.db", _ledger_holds_trades))
        ledgers = [base / stage / file for stage in ("", "trial", "dry_run")]
        if entry.get("enabled") is True or any(holds(db) for db in ledgers):
            out.append(name)
    return sorted(out)


def _ledger_holds_trades(ledger: Path) -> bool:
    """Whether a live ledger holds a book to manage: a row in one of its `*_trades` tables. A
    ledger with only its schema and blocked entry attempts never traded, so it is not a book. One
    that can't be read counts as holding trades, so an account is never dropped on a read error."""
    try:
        if not ledger.exists() or ledger.stat().st_size == 0:
            return False
        conn = sqlite3.connect(f"file:{ledger.as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            names = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            tables = [n for (n,) in names if n.endswith("_trades")]
            return any(conn.execute(f'SELECT 1 FROM "{t}" LIMIT 1').fetchone() for t in tables)
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return True


def _ladder_holds(ledger: Path) -> bool:
    """Whether a ladder ledger has an open lot or a working order. A lot has no time limit, so what it
    sold in the past is no reason to keep running. One that can't be read counts as holding."""
    try:
        if not ledger.exists() or ledger.stat().st_size == 0:
            return False
        conn = sqlite3.connect(f"file:{ledger.as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            return any(
                conn.execute(f"SELECT 1 FROM {rows} LIMIT 1").fetchone()
                for rows in ("ladder_positions WHERE status = 'open'", "ladder_orders WHERE final = 0")
            )
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return True


#: A module whose live ledger is not `<module>_trades.db` with `*_trades` tables: its file, and whether
#: one still has something to run for.
LIVE_LEDGERS = {"ladder": ("live_trades.db", _ladder_holds)}


def streamer_instances(cfg: dict[str, Any]) -> list[str]:
    """The extra producer instances to run (`streamer.instances`), each named for a broker login in
    `broker.logins`: a name that is not a listed login is skipped, since it would have no secrets to
    stream with. Empty with the main producer off or nothing listed -- the shape before instances."""
    spec = cfg.get("streamer") or {}
    if not spec.get("enabled"):
        return []
    known = set(broker_login_names(cfg)[1:])
    raw = spec.get("instances")
    out: list[str] = []
    for name in raw if isinstance(raw, list) else []:
        if isinstance(name, str) and name in known and name not in out:
            out.append(name)
    return out


def streamer_specs(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{label: spec} for every producer to run: `streamer` (the main one, the block as it is) and
    `streamer.<name>` for each instance -- main's spec with `--instance <name>` on each argv, its own
    config name for the stale-config hash, and its own `instance` key. One spec per process, so every
    path that starts, stops, watches or recycles a producer loops over these and never builds one."""
    spec = cfg.get("streamer") or {}
    if not spec.get("enabled"):
        return {}
    out = {"streamer": spec}
    for name in streamer_instances(cfg):
        # `overnight_symbols` is main's: an instance has no default underlyings to keep fresh.
        inst = {k: v for k, v in spec.items() if k not in ("instances", "overnight_symbols")}
        for key in ("status_argv", "start_argv", "stop_argv"):
            if isinstance(spec.get(key), list):
                inst[key] = [*spec[key], "--instance", name]
        inst["config_name"] = f"streamer.{name}"
        inst["instance"] = name
        out[f"streamer.{name}"] = inst
    return out


def login_argv(login: str | None) -> list[str]:
    """The broker-tool argv prefix that selects `login`: nothing for `main`, so every existing
    call's argv is unchanged."""
    from cherrypick.core.auth import logins as _logins

    return [] if login in (None, "", _logins.DEFAULT_LOGIN) else ["--login", str(login)]


def module_keyring_service(module_cfg: dict[str, Any], name: str | None = None) -> str | None:
    """The module's keyring service: explicit config -> known-module default -> None (no
    account-selection surface for that module). An EXPLICIT null in config disables the
    default -- the escape hatch for deliberately opting a known module out."""
    if "keyring_service" in module_cfg:
        return module_cfg["keyring_service"] or None
    return _module_default(name, "keyring_service")


def live_db_path(module_cfg: dict[str, Any], name: str | None = None) -> Path | None:
    """Resolve a module's LIVE-trades DB from its top-level `live_db` key, or None when the module
    declares none (flies never will -- it is paper by design). Same resolution rules as
    `paper_db_path` (absolute / ~-and-env expanded / module-root relative). Deliberately a separate
    key and a separate resolver: the paper path feeds `report.run` and everything promotion reads;
    this one feeds only the explicitly live-tagged surfaces (`report.live_run`)."""
    rel = module_cfg.get("live_db")
    if not rel:
        return None
    p = Path(os.path.expandvars(os.path.expanduser(str(rel))))
    if p.is_absolute():
        return p.resolve()
    return (module_root(module_cfg, name) / p).resolve()


def sla_state_files(name: str, mcfg: dict) -> tuple[Path, Path]:
    """The (entry, exit) SLA heartbeat paths for a `cherrypick_scheduled` module.

    Derived from the module NAME, not hardcoded. These used to be spelled `earnings_entry.last.json`
    literally at both read sites, which was invisible while Earnings was the only scheduled module and
    silently wrong the moment a second one appeared — the dashboard showed Earnings' SLA as the other
    module's, and the watchdog raised a CRITICAL named after Earnings for it. `paper.sla_state_prefix`
    overrides the derivation for a module whose heartbeat files are named something else.
    """
    prefix = mcfg.get("paper", {}).get("sla_state_prefix", name)
    return (STATE_DIR / f"{prefix}_entry.last.json", STATE_DIR / f"{prefix}_exit.last.json")


def module_logs_dir(name: str) -> Path:
    """A module's logs home: `LOGS_DIR/<name>` (e.g. ~/.cherrypick/logs/meic) — the location the module's
    own `paths.logs_dir()` writes to by the shared convention. Used to find each module's log tails and
    the per-module `paper-eod-<day>.md` files the EOD digest links to. Both sides derive it the same way
    from the (CHERRYPICK_HOME-aware) logs home, so they agree without the orchestrator importing the
    module. A module-private override (MEIC_LOGS_DIR/EARNINGS_LOGS_DIR) is a test/machine escape hatch
    only; in normal operation the convention holds."""
    return LOGS_DIR / name


# Modules whose live loop trades the suite-wide designated account and never one of its own, so
# `account --module <m> --set` refuses for them.
SHARED_ACCOUNT_MODULES: frozenset[str] = frozenset({"earnings"})

# Modules whose only live switch is `live.enabled`. An earnings file from before v0.12.0 may still say
# `enable_live_trading: true`; the loop never reads it, so no surface may show it as live.
NESTED_SWITCH_MODULES: frozenset[str] = frozenset({"earnings"})

# Modules that have a live path at all: a `live_loop` that can place an order behind its own gate.
# Every other module is paper by construction, so a surface can say "no live path" instead of
# reading a missing switch as unknown. This names what exists and never decides a gate:
# `live_trading_enabled` still reads every module's switch as before, so a switch found on outside
# this set is shown, never hidden. `tests/test_live_path_modules.py` fails when a package gains or
# loses a `live_loop.py` without this set following, and the console mirrors it (`liveLock.ts`).
LIVE_PATH_MODULES: frozenset[str] = frozenset({"bwb", "earnings", "flies", "ladder", "meic"})


def has_live_path(module: str) -> bool:
    """Whether `module` has a live loop at all (`LIVE_PATH_MODULES`)."""
    return module in LIVE_PATH_MODULES


def live_trading_enabled(module_cfg_doc: dict[str, Any], module: str | None = None) -> bool:
    """Whether a module's OWN config document (not the orchestrator's) has live trading switched
    on, across the suite's two conventions: a top-level `enable_live_trading` bool (meic)
    or a nested `live.enabled` bool (flies — the only module armed per-day rather than by a static
    flag). Checking only the first convention left every flies-specific safety surface (the Live Ops
    card, `cherrypick account`'s live warning) blind to flies actually being armed — it always read
    as PAPER ONLY regardless of `live.enabled`. Either flag being true means true; a future module
    could use either shape without a code change here. For `NESTED_SWITCH_MODULES` the top-level key
    is a leftover that switches nothing, and only `live.enabled` counts."""
    if module not in NESTED_SWITCH_MODULES and bool(module_cfg_doc.get("enable_live_trading", False)):
        return True
    live = module_cfg_doc.get("live")
    return bool(isinstance(live, dict) and live.get("enabled", False))


# --------------------------------------------------------------------------- capabilities
# A capability is something the MACHINE has, as distinct from a feature someone switched on: the
# `claude` CLI (the advisor's variants and both narratives shell out to it) and a set-up Dolt server with the
# earnings/options/stocks clones (earnings and technicals read it). The installer probes for each
# and records the answer in `capabilities`; a person may set it by hand. ABSENT MEANS FALSE, the
# same rule as `modules.<m>.enabled`: a fresh machine has neither until something says it does.
#
# A feature runs only when its own switch AND every capability it needs are on. That AND lives
# here, in the resolvers below, so the scheduler, the watchdog, the reports and the console all see
# one answer -- an earnings module on a machine without Dolt is off everywhere, not "enabled but
# failing every night".
CAPABILITIES = ("claude", "dolt")

# What each module needs. A module not named here needs nothing beyond the broker.
MODULE_REQUIRES: dict[str, tuple[str, ...]] = {"earnings": ("dolt",)}

# What each non-module feature needs, keyed by the settings block and switch it gates.
FEATURE_REQUIRES: dict[str, tuple[str, ...]] = {
    "technicals": ("dolt",),
    "review.narrative": ("claude",),
    "morning.narrative": ("claude",),
}


def capabilities(cfg: dict[str, Any]) -> dict[str, bool]:
    """{capability: bool} from the `capabilities` block. Only a literal `true` counts: a string, a
    1 or a missing key is off, so a half-edited block cannot switch a dependency on."""
    raw = cfg.get("capabilities") or {}
    if not isinstance(raw, dict):
        raw = {}
    return {name: raw.get(name) is True for name in CAPABILITIES}


def missing_capabilities(cfg: dict[str, Any], needs: tuple[str, ...]) -> list[str]:
    caps = capabilities(cfg)
    return [c for c in needs if not caps.get(c, False)]


def module_states(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every configured module with both answers: `configured` (its own `enabled` switch) and
    `enabled` (configured AND every capability it needs). `missing` names what is absent, so a
    surface can say why a switched-on module is not running rather than just hiding it."""
    out: dict[str, dict[str, Any]] = {}
    for name, mcfg in (cfg.get("modules") or {}).items():
        if not isinstance(mcfg, dict):
            continue
        configured = bool(mcfg.get("enabled", False))
        missing = missing_capabilities(cfg, MODULE_REQUIRES.get(name, ()))
        out[name] = {"configured": configured, "enabled": configured and not missing, "missing": missing}
    return out


def dolt_hosts(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{name: module_cfg} for the modules whose declared `dolt_service` keeps the suite's one Dolt
    sql-server up: every enabled module that declares one, and -- when none does but the technicals
    block is on with Dolt set up -- the first configured module that declares one (earnings,
    switched off), because technicals reads the same server.

    Until 2026-10-19 only an enabled module's `dolt_service` counted, so turning the earnings module
    off silently took the server, the 05:30 pull and every technicals job with it. The service's
    settings stay where they are (`modules.earnings.paper.dolt_service`); only who needs them moved.
    The one gate every Dolt-server caller goes through (the keep-alive job, the pull, the managed
    daemon, `ensure-dolt`, `dolt-sql`)."""
    out = {n: m for n, m in enabled_modules(cfg).items() if (m.get("paper") or {}).get("dolt_service")}
    if out or not technicals_settings(cfg)["enabled"]:
        return out
    for n, m in (cfg.get("modules") or {}).items():
        if isinstance(m, dict) and (m.get("paper") or {}).get("dolt_service"):
            return {n: m}
    return {}


def dolt_read(cfg: dict[str, Any]) -> bool:
    """Whether anything on this machine reads the local Dolt clones: the earnings module (whether or
    not it declares the server it reads), or a server kept for technicals (`dolt_hosts`). The 05:30
    pull, its freshness check and the Dolt-reading technicals jobs follow this."""
    return "earnings" in enabled_modules(cfg) or bool(dolt_hosts(cfg))


def enabled_modules(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return {name: module_cfg} for modules with enabled=true AND every capability they need
    (MODULE_REQUIRES). The one gate every caller goes through, so the capability rule cannot be
    applied in one place and forgotten in another."""
    states = module_states(cfg)
    return {
        name: mcfg
        for name, mcfg in cfg.get("modules", {}).items()
        if states.get(name, {}).get("enabled", False)
    }


def enabled_services(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Long-running background daemons the orchestrator keeps alive (top-level `services`): started at
    `install`, kept up by the watchdog, and located by `path`/`repo` like modules. Each declares
    `status_argv` (prints `{"running": bool}`), `start_argv`, and `auto_restart`. Distinct from the
    `modules` registry (paper pipelines) — a service has no paper DB or schedule of its own, e.g. the gex
    spot-trail recorder that runs alongside the streamer."""
    return [s for s in (cfg.get("services") or []) if s.get("enabled") and s.get("id")]


def review_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved cross-module end-of-day review config (packages/review). ON by default.

    Two passes, because the modules do not all finish at the same time. `provisional_at` runs after
    the 0DTE modules settle and captures MEIC and flies complete, with earnings shown as carried
    overnight risk; `final_at` runs the next morning once earnings has closed, finalises the prior
    session, and is the only status the narrative is ever written against — which is what lets that
    narrative be written once and frozen.

    Read-only over every module's ledger and writes only into review's own home, so neither pass can
    affect a loop; a failed pass costs a report, never a trade.
    """
    rv = cfg.get("review", {}) or {}
    return {
        "enabled": rv.get("enabled", True),
        # ET, box-local like the modules' own entry/exit times. 16:30 is after the 0DTE settles;
        # 10:15 is after earnings' 09:45 close window has had time to run.
        "provisional_at": rv.get("provisional_at", "16:30"),
        "final_at": rv.get("final_at", "10:15"),
        # The narrative runs after the final pass, never with it: it must only ever see a finalised
        # session. OFF by default because it shells out to Claude Code, which is a dependency the
        # suite does not otherwise have -- turn it on once `claude` is on PATH.
        "narrative": bool(rv.get("narrative", False))
        and not missing_capabilities(cfg, FEATURE_REQUIRES["review.narrative"]),
        "narrative_at": rv.get("narrative_at", "10:45"),
        "file_issues": rv.get("file_issues", False),
    }


def manage_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved daily position-management evaluation config (packages/manage).

    OFF by default, unlike the review: the job reads the REAL broker account (positions, balances,
    earnings and dividend dates) every trading day, and that is a choice for whoever owns the account.
    Read-only all the same -- the evaluation is advice; nothing here places, closes or sizes an order.
    The ruleset itself is manage's own config (~/.cherrypick/config/manage.json), not this block.
    """
    mg = cfg.get("manage", {}) or {}
    ro = mg.get("roll_out") if isinstance(mg.get("roll_out"), dict) else {}
    mk = mg.get("marks") if isinstance(mg.get("marks"), dict) else {}
    ts = mg.get("time_spreads") if isinstance(mg.get("time_spreads"), dict) else {}
    oc = mg.get("on_change") if isinstance(mg.get("on_change"), dict) else {}
    return {
        # The time-spread scanner (`run.py time-spreads`): a read-only
        # scan of the tradable names' term structure and the shortlist's chains, then one full snapshot
        # so the portfolio page sizes the rows. On whenever manage is; 'enabled': false turns it off alone.
        "time_spreads": {
            "enabled": bool(mg.get("enabled", False)) and bool(ts.get("enabled", True)),
            "at": str(ts.get("at", "10:30")),
        },
        "enabled": bool(mg.get("enabled", False)),
        # ET. 10:00 leaves the open's first half hour to settle the marks the rules are judged on.
        "at": mg.get("at", "10:00"),
        # Further runs the same day (ET), more times of the same `manage-eval` job. Each rewrites the day's
        # evaluation, so the console shows the latest; one after the close leaves the day's final word.
        "also_at": sorted({str(t) for t in (mg.get("also_at") or [])} - {mg.get("at", "10:00")}),
        # ET, Sundays: one evaluation after the futures open (18:00 ET), the `manage-eval-sunday` job,
        # so the week starts with Monday's list already read. Equity and option quotes are still
        # Friday's then; what it adds is the weekend's calendar days and any assignment or transfer
        # posted since. Null turns it off.
        "sunday_at": None if mg.get("sunday_at", "18:15") is None else str(mg.get("sunday_at", "18:15")),
        # Every run posts the trades needing action (or that none does): the notification is the
        # Discord list a person reads at those times, not an alarm.
        "notify": bool(mg.get("notify", True)),
        # Post no more often than this (minutes; 0 = every run), so runs can be frequent for the
        # console while Discord hears hourly. The day's first run always posts; a failure always does.
        "notify_every_minutes": max(0, int(mg.get("notify_every_minutes", 0) or 0)),
        # Needs a look (manage's `attention`): post a name the first time a short option on it is near
        # its strike, in the money or likely exercised early, once a day, from the full runs and the
        # minute re-marks alike (managealert.py). The thresholds are manage's ruleset.
        "attention_notify": bool(mg.get("attention_notify", True)),
        # The day's loss past its alert (manage's `limits`): one post a session (managealert.py).
        "day_loss_notify": bool(mg.get("day_loss_notify", True)),
        # The quoted expiries the snapshot reads past each covered call, PMCC short and short put
        # (managesnap.roll_out_chains), and the cap on the broker reads that costs.
        "roll_out": {k: _int_or(ro.get(k), v) for k, v in ROLL_OUT_DEFAULTS.items()},
        # The standard monthlies the snapshot reads for a share-holding name with no call written (the
        # cost-strike reading, managesnap.cost_call_chains), and the cap on the broker reads that
        # costs. `max_calls` 0 reads nothing.
        "cost_call": {
            k: _int_or((mg.get("cost_call") if isinstance(mg.get("cost_call"), dict) else {}).get(k), v)
            for k, v in COST_CALL_DEFAULTS.items()
        },
        # The minute re-mark between full runs (`manage-marks`, packages/manage `remark`): the day's
        # snapshot moved to the stream cache's quotes, no broker call. From 2026-11-04 it starts at the
        # open (09:36) and takes a full snapshot instead on its first minute of the day and on the
        # minute after a fill (managerefresh.py); the evaluation marks 09:30-10:00 early, so the list
        # still waits for the first run past `early.verdicts_from`. It stands down after the close,
        # when the cache holds no fresh quote.
        # Evaluating when the account changes, not only at the scheduled times (the `manage-marks` job
        # takes the full snapshot; it needs `marks` on): after a fill once it has been quiet for
        # `settle_seconds` (a roll's legs or a burst of orders are one run), and when the broker's
        # positions differ from the stored snapshot's (an assignment, exercise or transfer, which
        # arrive as no order), read at most every `positions_check_seconds`. No such run starts within
        # `min_gap_seconds` of the last snapshot. A run then posts only when the trades needing action
        # differ from the last post's (the day's first run always posts), `notify_every_minutes`
        # staying a floor between posts. Off, a fill waits 30 s and a post follows the timer alone.
        "on_change": {
            "enabled": bool(mg.get("enabled", False)) and bool(oc.get("enabled", True)),
            "settle_seconds": _int_or(oc.get("settle_seconds"), 60),
            "min_gap_seconds": _int_or(oc.get("min_gap_seconds"), 120),
            "positions_check_seconds": max(60, _int_or(oc.get("positions_check_seconds"), 300)),
        },
        "marks": {
            "enabled": bool(mg.get("enabled", False)) and bool(mk.get("enabled", True)),
            "interval_seconds": max(30, _int_or(mk.get("interval_seconds"), 60)),
            "start": str(mk.get("start", "09:36")),
            "end": str(mk.get("end", "16:10")),
        },
    }


# `expiries`: how many quoted expiries past a short; `max_days`: how far past it a covered call's or
# short put's may lie (a PMCC's stop before its long instead); `max_short_days`: shorts further out
# than this are not rolled yet and get none; `max_calls` and `max_seconds`: the most broker reads the
# step may make, and how long it may take, before the rest are recorded as skipped.
ROLL_OUT_DEFAULTS = {"expiries": 5, "max_days": 60, "max_short_days": 60, "max_calls": 30, "max_seconds": 300}


# `max_calls` and `max_seconds`: the most broker reads the cost-strike step may make, and how long it
# may take, before the rest are recorded as skipped.
COST_CALL_DEFAULTS = {"max_calls": 12, "max_seconds": 120}


def _int_or(value: Any, default: int) -> int:
    try:
        out = int(value)
    except (TypeError, ValueError):
        return default
    return out if out >= 0 else default


def morning_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved pre-open market-overview config (packages/overview). ON by default for the pack,
    OFF for the narrative, mirroring the review's posture.

    Two jobs: `factpack_at` builds the deterministic morning pack (a pure stream-cache + GEX
    consumer — no credential, no network, so it is as safe to run unattended as the review), and
    `narrative_at` runs scripts/morning_narrative.py against it. The narrative shells out to Claude
    Code and — unlike the EOD narrative — is allowed web lookups for the macro calendar, which is
    one more reason it lives outside every package and stays off by default.
    """
    mv = cfg.get("morning", {}) or {}
    return {
        "enabled": mv.get("enabled", True),
        # ET, box-local. 08:30 leaves the pack a full hour before the open; the narrative follows
        # at 09:00 so a human reading pre-open gets facts even when the AI step fails or is off.
        "factpack_at": mv.get("factpack_at", "08:30"),
        "narrative": bool(mv.get("narrative", False))
        and not missing_capabilities(cfg, FEATURE_REQUIRES["morning.narrative"]),
        "narrative_at": mv.get("narrative_at", "09:00"),
        # The daily market files the pack reads (scripts/fetch_market_files.py): Cboe's index
        # histories, Treasury's curve (posted by ~18:00 ET), the release calendars, OCC's option
        # volume by underlying. Credential-free, so on with the pack. The evening run is the fetch
        # and the pre-pack run catches a missed one -- except OCC, which posts ~23:15 ET, so the
        # pre-pack run is the one that lands the prior session; each run lands what it lacks.
        "files": mv.get("files", True),
        "files_at": mv.get("files_at", "18:45"),
        "files_retry_at": mv.get("files_retry_at", "07:45"),
        # Next week's earnings with their implied moves (scripts/fetch_earnings_moves.py): reads the
        # broker (chains and quotes, read-only), so after the close, before the pack reads it.
        "earnings_moves": mv.get("earnings_moves", True),
        "earnings_moves_at": mv.get("earnings_moves_at", "18:40"),
        # The morning's headlines for the narrative (scripts/fetch_headlines.py): titles and links
        # from a few RSS feeds, one request each, before the narrative reads them.
        "headlines": mv.get("headlines", True),
        "headlines_at": mv.get("headlines_at", "08:45"),
    }


def technicals_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved scheduling for packages/technicals' end-of-day landing. ON by default: it reads only
    the local Dolt clones and writes only its own store. `land_at` follows the 05:30 Dolt pull
    (`earnings-dolt-pull`), so the previous session's bars are always there."""
    tc = cfg.get("technicals", {}) or {}
    # `dividends_at`: scripts/fetch_dividends.py, tastytrade's dividend history that the landing
    # reconciles Dolt's against (Dolt alone agreed with the vendor's adjusted bars on 86.8% of
    # prices; reconciled, 93.3%). It refetches only symbols older than a week, so a daily run is
    # light after the first.
    return {
        # ON by default, but only on a machine with the Dolt clones set up (capabilities.dolt).
        "enabled": bool(tc.get("enabled", True))
        and not missing_capabilities(cfg, FEATURE_REQUIRES["technicals"]),
        # The block's own switch, before the Dolt capability folds in: the jobs that read no Dolt
        # (the dollar-volume fetch) follow this one, so a machine without Dolt still runs them.
        "switch": bool(tc.get("enabled", True)),
        "land_at": tc.get("land_at", "06:15"),
        # `dollar_volume_at`: scripts/fetch_dollar_volume.py, every optionable name's 50-session median
        # dollar volume from the broker's daily candles (~140 s), which the security list's rank and
        # the liquidity verdict read. No Dolt; the shared broker credential, read-only. Before the
        # 18:48 security list, its first reader.
        "dollar_volume": bool(tc.get("dollar_volume", True)),
        "dollar_volume_at": tc.get("dollar_volume_at", "18:35"),
        # The market-report readings the console shows (stages by sector, breadth, rotation,
        # signals, leaders), written once from the bars the landing just refreshed.
        "report_at": tc.get("report_at", "06:30"),
        # `stage_lists_at`: our six stage lists on the close the landing just added, options-tradable
        # names only (`python -m cherrypick.technicals stage-lists`), scored against the vendor's
        # where one is filed for the session (none after 2026-10-23).
        "stage_lists_at": tc.get("stage_lists_at", "06:35"),
        # `stage_watchlists`: scripts/sync_stage_watchlists.py --apply, which mirrors those lists to
        # the broker's `cherrypick ...` watchlists. A write to the account (a watchlist, never an
        # order), so OFF by default. A morning-pipeline step after the lists; `stage_watchlists_at`
        # is its time when the pipeline is off.
        "stage_watchlists": bool(tc.get("stage_watchlists", False)),
        "stage_watchlists_at": tc.get("stage_watchlists_at", "06:40"),
        # `history_at` / `fundamentals_at`: the history store's daily top-up from the local Dolt clones
        # (`history land`, every listed name's bars, ~20 s; `history fundamentals`, the weekly estimate
        # snapshots and quarterly statements, ~10 s), which the board's fundamentals score reads.
        "history": bool(tc.get("history", True)),
        "history_at": tc.get("history_at", "06:20"),
        "fundamentals_at": tc.get("fundamentals_at", "06:25"),
        # `board_at`: the signal board (`python -m cherrypick.technicals board`), each name's count of
        # agreeing methods, from the same landing and the previous evening's analyst revisions.
        "board": bool(tc.get("board", True)),
        "board_at": tc.get("board_at", "06:45"),
        "dividends": bool(tc.get("dividends", True)),
        "dividends_at": tc.get("dividends_at", "19:30"),
        # `iv_rank_at`: scripts/fetch_iv_rank.py, tastytrade's IV rank for every stored name -- the
        # fallback `store.iv_rank` reads where Dolt has no IV for a name. After the close, once the
        # day's IV has posted.
        "iv_rank": bool(tc.get("iv_rank", True)),
        "iv_rank_at": tc.get("iv_rank_at", "18:50"),
        # `earnings_times_at`: scripts/fetch_earnings_times.py, the time of day of the next month's
        # announcements from Nasdaq's public calendar -- the earnings calendar's third timing source,
        # read before the 19:10 build. Network, no credential; one request per date, paced.
        "earnings_times": bool(tc.get("earnings_times", True)),
        "earnings_times_at": tc.get("earnings_times_at", "18:45"),
        # `sectors_at`: scripts/fetch_sectors.py, Yahoo's sector for the earnings calendar names the
        # vendor's sector map lacks, read before the 19:10 build. Network, no credential; one request
        # per name not read in six months, paced, so a few a night after the first run.
        "sectors": bool(tc.get("sectors", True)),
        "sectors_at": tc.get("sectors_at", "18:40"),
        # `revisions_at`: scripts/fetch_analyst_revisions.py, Yahoo's per-firm rating and target
        # history for every stored and screener name, appended so it stays point-in-time. After the
        # session's notes are out. Network, no credential; one request per name, paced (~35 min).
        "revisions": bool(tc.get("revisions", True)),
        "revisions_at": tc.get("revisions_at", "20:15"),
        # `yahoo_adjusted_at` / `adjust_check_at`: the corporate-action tripwire that replaced the
        # vendor's chart captures (2026-10-27). scripts/fetch_yahoo_adjusted.py reads a year of
        # Yahoo's adjusted closes for every stored name in the evening (network, no credential,
        # paced, ~15 minutes, before the revisions fetch); `python -m cherrypick.technicals
        # check-adjust` compares our adjusted bars with them the next morning, after the landing,
        # and exits non-zero on a step neither side explains -- the watchdog's failed-job warning.
        "adjust_check": bool(tc.get("adjust_check", True)),
        "yahoo_adjusted_at": tc.get("yahoo_adjusted_at", "19:45"),
        "adjust_check_at": tc.get("adjust_check_at", "06:55"),
        # `liquidity_at`: the nightly liquidity verdict (`python -m cherrypick.technicals liquidity`,
        # local data only). After the IV-rank fetch it judges from, before the 19:00 screener greeks
        # run that reads it; every broker-spending job skips the names it holds illiquid.
        "liquidity_at": tc.get("liquidity_at", "18:57"),
        # `securities_at`: the public security list and the current-list pointer (`python -m
        # cherrypick.technicals securities`, local files only). After the 18:45 market-files run
        # lands the symbol directory, before the 18:50 IV-rank fetch, its first reader.
        "securities_at": tc.get("securities_at", "18:48"),
        # `income_lists_at`: our own short-put and covered-call lists (`python -m cherrypick.technicals
        # income-lists`, local files only), from the 14:45 income chains -- after that run, which
        # takes ~10 minutes. Needs no Dolt; off with `market_report.income`, which writes its input.
        "income_lists_at": tc.get("income_lists_at", "15:10"),
        # `screeners_at`: score the income screens' rules on every saved list with its broker chain
        # (`python -m cherrypick.technicals score-screeners`, local files only). Morning, so the
        # previous evening's late greeks run (23:30) has landed.
        "screeners_at": tc.get("screeners_at", "06:40"),
        # `skate_at`: the skate screen's range bands and their history (`python -m
        # cherrypick.technicals skate`, the history store and local files only, ~90 s). After the
        # 06:20 history top-up, so the bands stand on the previous session's close.
        "skate": bool(tc.get("skate", True)),
        "skate_at": tc.get("skate_at", "06:45"),
        # `earnings_calendar_at` / `_late_at`: the earnings calendar (`python -m cherrypick.technicals
        # earnings-calendar`, local data and the local Dolt only). After the IV-rank fetch whose
        # per-expiration IVs make its expected move and the 17:15 chart run that saves the security
        # list; the late pass catches a list that landed after it (10-07's came at 19:56). A rerun
        # the same session replaces that session's file.
        "earnings_calendar_at": tc.get("earnings_calendar_at", "19:10"),
        "earnings_calendar_late_at": tc.get("earnings_calendar_late_at", "23:40"),
        # `earnings_history_at`: scripts/fetch_earnings_history.py, each calendar name's past reports
        # (Dolt's dates with Yahoo filling the gaps; Dolt's prices and straddles) for the console's
        # earnings rows. After the 19:10 calendar it reads. Network (Yahoo), no credential, paced.
        "earnings_history": bool(tc.get("earnings_history", True)),
        "earnings_history_at": tc.get("earnings_history_at", "19:20"),
        # `index_bars_at`: scripts/fetch_index_bars.py, the cash indexes' daily bars (SPX) from the
        # broker's candles, which Dolt does not carry. Ahead of `land_at`, so the previous session's
        # candle is final and lands the same morning.
        "index_bars": bool(tc.get("index_bars", True)),
        "index_bars_at": tc.get("index_bars_at", "06:00"),
        # `vol_curve_bars_at`: scripts/fetch_vol_curve_bars.py, intraday (5m, 1h) bars of the VIX term
        # structure and SPX, which the feed keeps for only months. After the indexes' final prints
        # (16:15), so the day's last bar is a finished one. No Dolt; the shared broker credential,
        # read-only.
        "vol_curve_bars": bool(tc.get("vol_curve_bars", True)),
        "vol_curve_bars_at": tc.get("vol_curve_bars_at", "16:30"),
        # `profile_bars_at`: scripts/fetch_profile_bars.py, 1-minute bars of SPX, SPY, NDX, QQQ, /ES and
        # /NQ for Market Profile (the feed gives only its newest 8,000). After the futures' 17:00 close,
        # so the day's last bars are finished. No Dolt; the shared broker credential, read-only.
        "profile_bars": bool(tc.get("profile_bars", True)),
        "profile_bars_at": tc.get("profile_bars_at", "17:15"),
        # `gold_bars_at`: scripts/fetch_gold_bars.py, 1-hour and daily bars of gold futures (/GC, the
        # map's active month, and the continuous /GC:XCEC) and GLD for the engulf work (#1171); the
        # feed keeps hourly bars for about 9.5 months. After GLD's extended hours end at 20:00, so the
        # day's last hourly bars are finished. No Dolt; the shared broker credential, read-only.
        "gold_bars": bool(tc.get("gold_bars", True)),
        "gold_bars_at": tc.get("gold_bars_at", "20:15"),
    }


# The generic keys the vendor-edition collector cannot run without (market_report_settings). The
# rule is `cherrypick.core.vendor`'s, shared with every reader that prefers a vendor file.
VENDOR_COLLECTOR_KEYS = _vendor.VENDOR_COLLECTOR_KEYS


def market_report_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved scheduling for the vendor-edition collector (scripts/fetch_vendor_edition.py), the
    fixture feed for the market report (packages/technicals/docs/reference.md). OFF by default: it needs
    a subscription login
    stored first (`credentials` / `login`), and a job that fails every morning for want of one is
    noise.

    The edition is published around 06:00-06:20 ET, so `edition_at` sits after it and
    `edition_retry_at` catches a late one (the script skips a day already saved). `charts_at` sits
    after the close plus the vendor's 20-minute data delay, so a capture describes that session.

    The stock-universe builder (scripts/build_stock_universe.py) is its own switch, `universe`,
    also OFF by default: it reads the shared broker credential. `universe_measure_at` are two
    regular-hours slots inside the script's own 10:00-to-30-minutes-before-the-close window (it
    refuses outside it); `universe_daily_at` harvests and rebuilds after the vendor's chart capture.

    `universe_watchlist` mirrors the members to a private tastytrade watchlist at
    `universe_watchlist_at`. A separate switch, OFF by default even with `universe` on, because it
    is the suite's one scheduled write to the broker account (a watchlist, never an order).

    `screener_greeks` records the broker's chain around every row of the evening's income screener
    lists (scripts/fetch_screener_greeks.py) at `screener_greeks_at`, after the chart capture that
    saves them, and again at `screener_greeks_late_at` for a capture that landed late (that run
    fails if today's lists never came). Its own switch, OFF by default: it reads the shared broker
    credential. The same
    switch runs `measure` at `screener_measure_at`: two regular-hours readings of the listed names'
    ATM monthly spreads, half an hour after the universe builder's, so the two never overlap. And
    `income` at `income_chains_at`: every tradable name's cycle-monthly chain, quoted in regular hours,
    for manage's sized candidates (needs no vendor list).
    """
    mr = cfg.get("market_report", {}) or {}
    # The collector signs in to a subscription site, so nothing about that site is in the code: its
    # address and its report's title are generic keys a person sets. Switched on without both, the
    # collector is still off -- `collector_missing` names what is absent.
    vendor = {key: mr.get(key) for key in VENDOR_COLLECTOR_KEYS}
    missing = _vendor.collector_missing(mr)
    return {
        "collector": _vendor.collector_on(cfg),
        "collector_switch": bool(mr.get("collector", False)),
        "collector_missing": missing,
        **vendor,
        "edition_at": mr.get("edition_at", "07:00"),
        "edition_retry_at": mr.get("edition_retry_at", "08:15"),
        "charts_at": mr.get("charts_at", "17:15"),
        "universe": bool(mr.get("universe", False)),
        "universe_measure_at": list(mr.get("universe_measure_at", ["11:00", "14:00"])),
        "universe_daily_at": mr.get("universe_daily_at", "18:00"),
        "universe_watchlist": bool(mr.get("universe_watchlist", False)),
        "universe_watchlist_at": mr.get("universe_watchlist_at", "18:30"),
        "screener_greeks": bool(mr.get("screener_greeks", False)),
        "screener_greeks_at": mr.get("screener_greeks_at", "19:00"),
        "screener_greeks_late_at": mr.get("screener_greeks_late_at", "23:30"),
        # `earnings_strikes_at`: the earnings calendar's suggested spreads on listed strikes, from the
        # evening's chain listing (`fetch_screener_greeks.py strikes`), after the 19:10 calendar build.
        "earnings_strikes_at": mr.get("earnings_strikes_at", "19:20"),
        "screener_measure_at": list(mr.get("screener_measure_at", ["11:30", "14:30"])),
        # `income`: every tradable name's cycle-monthly chain (and the covered call's 30-45 day
        # monthly), quoted in regular hours -- our own income lists and manage's candidates, no vendor
        # list needed. Its own switch from 2026-10-19, ON by default (it was `screener_greeks`, off):
        # it needs only the shared broker credential the installer sets up.
        "income": bool(mr.get("income", True)),
        # After the 14:30 measure (its chain listings are reused when that runs), inside the window
        # that closes half an hour before the bell.
        "income_chains_at": mr.get("income_chains_at", "14:45"),
        # `income_refresh_at`: the same lists refreshed earlier in the day, for the page alone
        # (`run.py income-refresh`). OFF by default (no times): about 110 broker calls each.
        "income_refresh_at": list(mr.get("income_refresh_at") or []),
        # `skate_quotes_at`: the skate screen's strikes quoted and scored in regular hours
        # (`fetch_screener_greeks.py skate`), after each measure and clear of the
        # income pass. The first run of a day lists the chains (~6 min); the second reuses them.
        "skate_quotes_at": list(mr.get("skate_quotes_at", ["12:00", "15:05"])),
    }


def fundamentals_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved scheduling for packages/fundamentals (2026-10-29): the fair-value file and what feeds it.
    ON by default wherever technicals is on: it reads technicals' bars and the local Dolt clones.

    - `sec_at`: scripts/fetch_sec_facts.py, SEC EDGAR's filing index for every fair-value name and a
      company's facts only when it filed a new report (network, no credential; the request header is
      `SEC_USER_AGENT` in the checkout's untracked `.env`). About 170 small requests, paced.
    - `damodaran_at`: scripts/fetch_damodaran.py, the implied ERP and the coverage-to-rating table; two
      requests, at most once a week (the script skips a fresh file).
    - `land_at`: `python -m cherrypick.fundamentals land all`, the filings, Dolt's annual statements and
      its revenue consensus into `fundamentals.db`, after technicals' 06:25 landing.
    - `valuation_at`: `python -m cherrypick.fundamentals valuation`, the fair-value file the income lists
      and the Screeners tab read."""
    fc = cfg.get("fundamentals", {}) or {}
    on = bool(fc.get("enabled", True)) and technicals_settings(cfg)["enabled"]
    return {
        "enabled": on,
        "sec_at": fc.get("sec_at", "06:00"),
        "damodaran_at": fc.get("damodaran_at", "06:02"),
        "land_at": fc.get("land_at", "06:30"),
        "valuation_at": fc.get("valuation_at", "06:35"),
    }


def research_queue_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """The research queue (its jobs, `research-queue-vendor` and one `research-queue-local[-N]` per
    local slot; orchestrator/researchqueue.py). On by default: with no
    rows it does nothing, and every row is an allow-listed kind. `interval_seconds` is how often the
    supervisor looks for a ready row. The ThetaData blackout follows `backtest.fetch_at`: from
    `blackout_before_minutes` before it to `blackout_after_minutes` after, on trading days."""
    q = cfg.get("research_queue", {}) or {}
    fr = q.get("forward_retests", {}) or {}
    aq = q.get("auto_queue", {}) or {}
    fs = q.get("fullset_refresh", {}) or {}
    lr = q.get("library_requeue", {}) or {}
    return {
        "enabled": bool(q.get("enabled", True)),
        "interval_seconds": int(q.get("interval_seconds", 60)),
        # How many local-lane rows run at once, each in its own job (`research-queue-local`, then
        # `research-queue-local-2`, ...). The vendor lane is always one: the vendor has one session.
        "local_slots": max(1, int(q.get("local_slots", 2))),
        "blackout_before_minutes": int(q.get("blackout_before_minutes", 15)),
        "blackout_after_minutes": int(q.get("blackout_after_minutes", 105)),
        # A declared study queues its own chain (#1766, `studyautoqueue`): on with the queue, every
        # `interval_minutes`; it only adds rows the queue's allow-list accepts.
        "auto_queue": {
            "enabled": bool(q.get("enabled", True)) and bool(aq.get("enabled", True)),
            "interval_minutes": max(1, int(aq.get("interval_minutes", 5))),
        },
        # A library candidate refused because our data did not cover it is screened again once it
        # does (`libraryqueue.requeue`): on with the queue, every `interval_minutes`; it only retries
        # those failed rows, and a refusal counted nothing.
        "library_requeue": {
            "enabled": bool(q.get("enabled", True)) and bool(lr.get("enabled", True)),
            "interval_minutes": max(1, int(lr.get("interval_minutes", 60))),
        },
        # The full set kept current (#1769, `fullsetrefresh`): on with the queue, each trading day at
        # `at` ET. The vendor gate and whether a set exists are read when it runs.
        "fullset_refresh": {
            "enabled": bool(q.get("enabled", True)) and bool(fs.get("enabled", True)),
            "at": str(fs.get("at", "06:00")),
        },
        # The monthly forward retests of passed items (#1085): OFF by default, since each queues
        # vendor fetches; `day` of the month and `at` (local) as the log archive takes them.
        "forward_retests": {
            "enabled": bool(fr.get("enabled", False)),
            "day": int(fr.get("day", 2)),
            "at": str(fr.get("at", "05:00")),
        },
    }


def reminders_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Dated reminders (`reminders`, orchestrator/reminders.py). On by default: with no rows it does
    nothing. `channels` default to the suite's `notify.channels`, so a reminder reaches wherever the
    suite's alerts do. Its own job, never a watchdog-tick call: it pushes to a webhook."""
    r = cfg.get("reminders", {}) or {}
    return {
        "enabled": bool(r.get("enabled", True)),
        "interval_seconds": int(r.get("interval_seconds", 900)),
        "channels": r.get("channels") or (cfg.get("notify") or {}).get("channels") or ["log"],
    }


def backtest_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """The nightly vendor fetch for packages/backtest (`backtest-fetch`). OFF by default: it needs a
    vendor subscription, its key in the keyring and the package's own config, none of which a fresh
    install has. Trading days only, after the vendor's end-of-day data has posted; it asks for the
    last `fetch_recent_sessions` sessions and skips any already complete, so a missed night is
    picked up by the next. `fetch_cadence` is the store's cadence in seconds (60: the vendor serves
    no sub-minute history before 2026).

    `inventory` is the store count behind the Backtest page's Data tab (`backtest-inventory`,
    2026-10-30), every `inventory_interval_minutes`. It follows `fetch` unless set: a machine that
    fetches has stores to count, and the console's read no longer counts them itself."""
    b = cfg.get("backtest", {}) or {}
    fetch = bool(b.get("fetch", False))
    return {
        "fetch": fetch,
        "fetch_at": b.get("fetch_at", "18:45"),
        "fetch_cadence": int(b.get("fetch_cadence", 60)),
        "fetch_recent_sessions": int(b.get("fetch_recent_sessions", 5)),
        "inventory": bool(b.get("inventory", fetch)),
        "inventory_interval_minutes": int(b.get("inventory_interval_minutes", 10)),
    }


def advisor_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """The advisor's models: `deep_model`, the model a batch of variants asks (#1548), which travels on
    the variants script's argv, and `scout_model`, the scout's own (`scripts/advisor_scout.py`), which
    falls back to `deep_model` when unset. No model id appears in this suite's code, so changing a model
    is a config edit. `structures` is the scout's: per strategy, the settings each structure a signal
    published on shares becomes is built with (#1919), or None when unset or not an object, and then
    every such signal is refused; no structure has a default in code.

    The paper-experiment loop's keys (`enabled`, `paused`, `checkpoints`, `deep_at`, `light_model`,
    `timeout_seconds`, `modules`, the experiment counts) were retired with the loop and are ignored
    where an older config still carries them: a config is a file a person keeps across upgrades.
    """
    av = cfg.get("advisor", {}) or {}
    structures = av.get("structures")
    return {
        "deep_model": av.get("deep_model", "opus"),
        "scout_model": av.get("scout_model"),
        "structures": structures if isinstance(structures, dict) else None,
    }


def archive_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved end-of-month log/report rotation scheduling. ON by default (opt out with
    `"log_archive": {"enabled": false}`): a monthly task zips each finished month's dated reports and
    rotated log backups into `logs/archive/`. `day` is the day of month it fires; `at` is local time."""
    la = cfg.get("log_archive", {}) or {}
    return {
        "enabled": la.get("enabled", True),
        "task_name": la.get("task_name", "cherrypick-log-archive"),
        "day": int(la.get("day", 1)),
        "at": la.get("at", "03:30"),
    }


def backup_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved nightly-backup settings (`orchestrator.backup`). ON by default (opt out with
    `"backup": {"enabled": false}`). `dest` defaults to <home>/backups -- the same disk, which covers a
    bad write or a corrupted ledger but not a lost drive; point it at another drive or a synced folder
    for that. `at` is ET. One backup is kept, the latest, rewritten nightly (orchestrator.backup)."""
    b = cfg.get("backup", {}) or {}
    dest = b.get("dest")
    return {
        "enabled": bool(b.get("enabled", True)),
        "at": b.get("at", "01:30"),
        "dest": Path(os.path.expandvars(os.path.expanduser(dest))) if dest else _home.home() / "backups",
    }


def config_backup_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved settings for the config-history job (`orchestrator.config_backup`). OFF by default:
    it only means anything once the person has made the cherrypick home a git repository
    (`run.py config-backup --init`), and pushing goes to a remote of their choosing. Every
    `interval_minutes` it commits whatever the home repo's own .gitignore allows (the config files,
    never data, state or logs) and, with `push`, pushes when a remote is set."""
    cb = cfg.get("config_backup", {}) or {}
    try:
        interval = max(1, int(cb.get("interval_minutes", 15)))
    except (TypeError, ValueError):
        interval = 15
    return {
        "enabled": cb.get("enabled") is True,
        "interval_minutes": interval,
        "push": cb.get("push", True) is not False,
    }


def data_epoch(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """The active data-epoch marker, or None when unset. An epoch is declared when a
    correctness fix RESTATES what recorded paper history means (e.g. the phase-0
    leg-ratio and win-definition fixes): `{"data_epoch": {"date": "YYYY-MM-DD",
    "note": "..."}}`. `report` surfaces it descriptively (history is never rewritten);
    `calibrate` enforces it — promotion readings use only sessions ON or AFTER the
    epoch date, so a rung can never graduate on numbers produced by retired code."""
    de = cfg.get("data_epoch") or {}
    date = de.get("date")
    if not date:
        return None
    return {"date": str(date), "note": de.get("note")}


def reconcile_schedule_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved scheduled-reconcile config (phase 5: reconcile promoted to a daily task during
    live operation). OFF by default -- the on-demand `cherrypick reconcile` and the serve-only
    dashboard card remain the manual surfaces. When enabled, `install` registers a daily task
    running `reconcile --scheduled`, which notifies on a non-FLAT verdict; its own task, off the
    watchdog tick, so the broker call never rides the reliability path."""
    sch = (cfg.get("reconcile", {}) or {}).get("schedule", {}) or {}
    return {
        "enabled": sch.get("enabled", False),
        "task_name": sch.get("task_name", "cherrypick-reconcile"),
        "at": sch.get("at", "16:30"),
    }


def preopen_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved pre-open supervision config. ON by default — it exists to protect a window that
    cannot be recovered once missed (the 09:30–09:35 opening range), so opting IN would put the
    protection behind a step nobody takes until after it has already cost them a session.

    Its own task on a tight interval rather than a shorter global watchdog interval: dropping the
    full tick to every 2 minutes would multiply module checks, dashboard renders and EOD triggers
    all day to cover 35 minutes. `start`/`end` are ET wall-clock like every other time in this
    config; `install` converts to the host's local time when registering."""
    po = (cfg.get("watchdog", {}) or {}).get("preopen", {}) or {}
    return {
        "enabled": po.get("enabled", True),
        "task_name": po.get("task_name", "cherrypick-preopen"),
        "interval_minutes": po.get("interval_minutes", 2),
        "start": po.get("start", "09:00"),
        "end": po.get("end", "09:35"),
    }


# The follow_feed and lossdog notifier settings lived here until 2026-08-21, when both feed
# notifiers moved wholesale to the standalone follow-feed-notifier repo (~/Claude/follow-feed-
# notifier), which schedules itself through the OS Task Scheduler and manages its own keyring
# entries. Nothing in this suite reads a `follow_feed` or `lossdog` config block any more.


def login_check_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """The pre-open login check (`preopen-check`): one forced token refresh per broker login, on
    trading days at `at` ET. On by default: a refused login found at 08:30 is an hour to re-enter
    it, found at the open it is a held loop."""
    lc = (
        ((cfg.get("watchdog") or {}).get("login_check") or {})
        if isinstance(cfg.get("watchdog"), dict)
        else {}
    )
    return {"enabled": lc.get("enabled", True), "at": lc.get("at", "08:30")}


def status_digest_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved hourly suite-status digest config (status_digest.py -> Discord). OFF by default.
    Its own supervisor job, never a watchdog-tick call: it pushes to a webhook, and the reliability
    path stays free of network calls. Everything it reads is a file another
    job already writes; the one subprocess is an extra provisional review build, which is the same
    idempotent operation the 16:30 review-provisional job performs."""
    sd = cfg.get("status_digest", {}) or {}
    return {
        "enabled": sd.get("enabled", False),
        "interval_minutes": int(sd.get("interval_minutes", 60)),
        # ET wall-clock like every schedule here. 10:00 gives the first card a half-session of
        # entries to describe; 16:10 lets the ~16:00 fire land after the 0DTE modules settle.
        "start": sd.get("start", "10:00"),
        "end": sd.get("end", "16:10"),
        # The one daily CLOSE card, after the 0DTE modules settle (~16:15) and after the official
        # review-provisional build (16:30) — the day's final intraday word, deltas against the
        # last hourly post.
        "close_at": sd.get("close_at", "16:35"),
        "channels": sd.get("channels") or ["log"],
    }


def flies_payoff_post_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved flies payoff-chart post (scripts/flies_payoff_post.py -> Discord). OFF by default.
    A webhook push and a browser capture, so its own supervisor job, never the watchdog tick. It
    posts each ledger once per session, only after the module says that ledger has settled (live
    waits for the official print), so the job repeats inside a window rather than firing once."""
    fp = cfg.get("flies_payoff_post", {}) or {}
    return {
        "enabled": bool(fp.get("enabled", False)),
        "modes": [m for m in (fp.get("modes") or ["live", "paper"]) if m in ("live", "paper")],
        "interval_minutes": int(fp.get("interval_minutes", 10)),
        # Both ledgers settle at 16:20; live keeps retrying until the official print lands.
        "start": fp.get("start", "16:25"),
        "end": fp.get("end", "19:00"),
        "intraday": flies_payoff_intraday_settings(fp),
    }


def flies_payoff_intraday_settings(fp: dict[str, Any]) -> dict[str, Any]:
    """The same chart while the book is open (`flies_payoff_post.py --intraday`), its own job. OFF
    by default and independent of the settled post's `enabled`, so either can run alone. Hourly, a
    minute after the status digest's top-of-hour card so the picture lands beside it; the last fire
    is 15:01, after which the settled post takes over."""
    it = fp.get("intraday", {}) or {}
    return {
        "enabled": bool(it.get("enabled", False)),
        "interval_minutes": int(it.get("interval_minutes", 60)),
        "start": it.get("start", "10:01"),
        "end": it.get("end", "15:30"),
    }


def console_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Resolved console config — the suite's one read surface, and the only long-lived HTTP server the
    supervisor keeps up. ON by default (opt out with `"console": {"enabled": false}`).

    Unlike every other job this one is **not** session-scoped: a read surface you can only open
    between 09:30 and 16:00 is useless for reading last night's session, so it declares no window and
    no trading-day gate. `path` resolves like a module's (absolute, or relative to the source root),
    defaulting to the sibling package in this monorepo.

    Liveness is a heartbeat FILE, not an HTTP probe. The server is Node and a wedged event loop stays
    alive while answering nothing, so process-liveness alone would never restart it; the server
    rewrites `state/console.heartbeat` every ~15s and the supervisor's existing silence machinery
    watches its mtime. That also keeps the reliability path free of network calls, per the suite
    invariant. `silence_seconds` is several heartbeats wide so one slow pass never reads as a wedge.

    `dev_backoff_seconds` (default unset) shortens just this job's crash-backoff cap from the
    supervisor's normal 10 minutes -- a dev-only knob for a checkout under active iteration, where a
    real person is restarting it far more often than a crash backoff was ever sized for. Unset means
    the normal cap; leave it that way outside active console development.
    """
    con = cfg.get("console", {}) or {}
    raw = con.get("path") or "../console"
    p = Path(raw)
    root = p.resolve() if p.is_absolute() else (ROOT / p).resolve()
    dev_backoff = con.get("dev_backoff_seconds")
    return {
        "enabled": con.get("enabled", True),
        "root": root,
        "launcher": root / "run.py",
        # The built Node server. Absent means `pnpm build` was never run in that checkout, which is a
        # disabled job with a reason -- never a crash-loop.
        "server_entry": root / "server" / "dist" / "index.js",
        "silence_seconds": int(con.get("silence_seconds", 60)),
        "dev_backoff_seconds": int(dev_backoff) if dev_backoff else None,
        "port": console_serve_port(),
        "reclaim_stuck_port": bool(con.get("reclaim_stuck_port", True)),
    }


# Mirrors packages/console/shared/src/paths.ts DEFAULT_CONSOLE_PORT. Duplicated rather than shared
# because the two sides are different languages; kept in sync by the same reasoning that names the
# port there — 5060/5061 sit on Chrome's unsafe-port list.
DEFAULT_CONSOLE_PORT = 5070


def console_serve_port() -> int:
    """The console's listen port, resolved the same way the Node server resolves its own
    (`serve.port` in `home()/config/console.json`, else the default). The supervisor needs this to
    tell its OWN console child apart from an unrelated process that happens to hold the port —
    see `supervisor._reclaim_stuck_port`. Never raises: a missing/malformed console.json reads as
    the default, same as the TypeScript side."""
    raw = read_json(_home.config_path("console"), default={})
    try:
        port = int(((raw or {}).get("serve") or {}).get("port"))
        if 0 < port < 65536:
            return port
    except (TypeError, ValueError):
        pass
    return DEFAULT_CONSOLE_PORT


def resident_heartbeat_path(name: str) -> Path:
    """Where a supervised resident job publishes its liveness (`state/<name>.heartbeat`).

    The FILENAME convention has exactly one definition, `cherrypick.core.home.heartbeat_path` —
    stated there because the writer (a module, or the console) and the watcher (this package) have to
    agree about it and cannot import each other. Only the directory is re-derived here, off
    `STATE_DIR`, because that is the seam this package's tests redirect (`tests/conftest.py`) and a
    call straight through to the resolver would ignore it.
    """
    return STATE_DIR / _home.heartbeat_path(name).name


def console_heartbeat_path() -> Path:
    """Where the console writes its liveness file (`state/console.heartbeat`). One definition, read by
    the supervisor's silence check and by anything reporting whether the read surface is up."""
    return resident_heartbeat_path("console")


def python_exe() -> str:
    """The interpreter to run module scripts with (same env as cherrypick)."""
    return sys.executable


def pythonw_exe() -> str:
    """A windowless interpreter for scheduled tasks (falls back to python if absent)."""
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate) if candidate.exists() else str(exe)


def ensure_dirs() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def state_file(name: str) -> Path:
    ensure_dirs()
    return STATE_DIR / name


def log_file(name: str) -> Path:
    ensure_dirs()
    return LOGS_DIR / name

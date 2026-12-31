"""`run.py live-fill-alerts` -- LIVE order notices within seconds, from the account's order events.

The trade notifier announces a live fill once the ledger records it: up to a minute for the tick to
confirm it, plus its own two-minute pass. The account-alert service (`cherrypick.core.live.
account_alerts`, kept up through every trading session) records every order status on the designated
account the moment the stream or its REST read sees it. This job stays up beside it (`keep_reading`),
reads that inbox every few seconds and pushes one notice per order and kind:

- **placed** -- the order reached the broker (received, routed, live);
- **filled**;
- **ended unfilled** -- cancelled, rejected, expired or removed.

An order seen placed and filled in the same pass is announced once, as filled. Pushing stays here --
the suite's rule that a trading module never talks to a notification channel.

It is early word, not the record: the ledger still records a fill only once the owning loop's tick
confirms it with the broker. Each order is attributed to the module whose published order ids
(`core.execution.publish_known_orders`) contain it. One no ledger knows yet but carrying an external
identifier is the suite's own (every seam submission is stamped), most likely placed this minute; one
with no identifier is announced as manual.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from cherrypick.core import execution as _execution
from cherrypick.core import home as _home
from cherrypick.core import jsonio as _jsonio
from cherrypick.core.live import account_alerts as _account

from cherrypick.notify import Notifier

from . import config as cfgmod
from . import jobspec as _jobspec
from . import supervisor as _supervisor
from . import timeutil

JOB_ID = "live-fill-alerts"
#: The loop's heartbeat is written at most this often; the supervisor allows at least 180 s of silence.
BEAT_SECONDS = 15
#: How often the loop asks whether its own code changed on disk.
CODE_CHECK_SECONDS = 30
#: Passes failing in a row before the loop gives up, so the supervisor's failure count and backoff apply.
MAX_FAILED_PASSES = 5

PLACED = frozenset({"received", "routed", "in flight", "live", "contingent"})

#: Client-id prefixes that name their module (each package owns its format). These loops publish their
#: ledger's order ids at the top of each tick, so an order placed later in that tick is unknown to
#: `_owners` for up to a minute; the prefix names it meanwhile, rather than "a live loop".
ID_PREFIXES = {"ldr.": "ladder", "ern.": "earnings"}


def state_path():
    return _home.state_dir() / "live_fill_alerts.json"


def _load_state() -> dict[str, Any]:
    try:
        return json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(state: dict[str, Any]) -> None:
    _jsonio.write_json_atomic(state_path(), state, indent=None, default=None)


def _owners() -> dict[str, str]:
    """order id -> the live module whose ledger published it."""
    out: dict[str, str] = {}
    directory = _home.state_dir() / "live_known_orders"
    try:
        files = list(directory.glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            for oid in json.loads(f.read_text(encoding="utf-8")).get("order_ids") or []:
                out[str(oid)] = f.stem
        except (OSError, ValueError, AttributeError):
            continue
    return out


def kind_of(status: str) -> str | None:
    """'placed', 'filled', 'ended' or None (a status worth no notice: cancel requested, ...)."""
    if status == "filled":
        return "filled"
    if status in _execution.TERMINAL_UNFILLED:
        return "ended"
    if status in PLACED:
        return "placed"
    return None


def _who(event: dict, owners: dict[str, str]) -> tuple[str, str]:
    """(label for the title, sentence for the message)."""
    owner = owners.get(str(event["order_id"]))
    if owner:
        return owner, ""
    client_id = str(event.get("external_identifier") or "")
    for prefix, module in ID_PREFIXES.items():
        if client_id.startswith(prefix):
            return module, f" Placed this minute; the {module} ledger records it on its next tick."
    if event.get("external_identifier"):
        return "a live loop", " No ledger has published it yet; a loop's own order, placed this minute."
    return "manual", " No live ledger records it and it carries no suite identifier: a manual order."


def _who_on_login(
    login: str,
    event: dict | None = None,
    owners: dict[str, str] | None = None,
    traded: set[str] | frozenset[str] = frozenset(),
) -> tuple[str, str]:
    """An order on an extra broker login: the live account that published it there
    (`<module>.<login>`), or whose prefix it carries when the module trades that login (`traded`), else
    manual."""
    owner = (owners or {}).get(str((event or {}).get("order_id")))
    if owner and owner.partition(".")[2] == login:
        return owner, ""
    client_id = str((event or {}).get("external_identifier") or "")
    for prefix, module in ID_PREFIXES.items():
        if module in traded and client_id.startswith(prefix):
            key = f"{module}.{login}"
            return key, f" Placed this minute; the {key} ledger records it on its next tick."
    return f"manual ({login})", f" An order on the {login} login that no live loop there records."


def _notice(kind: str, event: dict, who: tuple[str, str]) -> tuple[str, str, str]:
    """(level, title, message) for one notice."""
    label, note = who
    oid, status = event["order_id"], event["status"]
    on = f" on {event['underlying_symbol']}" if event.get("underlying_symbol") else ""
    price = event.get("price")
    if kind == "filled":
        return (
            "WARNING",
            f"LIVE fill: {label}",
            f"Order {oid}{on} FILLED at {price} (broker report; the ledger records it next tick).{note}",
        )
    if kind == "ended":
        return "INFO", f"LIVE order {status}: {label}", f"Order {oid}{on} ended {status}, unfilled.{note}"
    return (
        "INFO",
        f"LIVE order placed: {label}",
        f"Order {oid}{on} is at the broker ({status}), limit {price}.{note}",
    )


def _notifier(cfg: dict[str, Any]) -> Any:
    """The trade notifier's channels (`notify.trade_channels`) plus the desktop toast, as its own LIVE
    alerts get -- real money warrants it."""
    notify_cfg = cfg.get("notify") or {}
    channels = sorted(set(notify_cfg.get("trade_channels", ["log"])) | {"desktop"})
    return Notifier({**notify_cfg, "channels": channels})


def run(
    cfg: dict[str, Any] | None = None,
    *,
    notifier: Any = None,
    today: str | None = None,
    inbox: str | None = None,
    alive: Callable[[], Any] = lambda: None,
) -> dict[str, Any]:
    """One read of every inbox. Each notice is saved as sent before the next goes out, and an inbox's
    cursor moves only once all it read is dealt with, so a process ended part way repeats at most the
    notice it was sending and skips none. `alive` is called after each notice: a push can take seconds."""
    cfg = cfgmod.load_config() if cfg is None else cfg
    today = today or date.today().isoformat()
    state = _load_state()
    stored = json.dumps(state)
    if state.get("day") != today or not isinstance(state.get("after"), (int, type(None))):
        state = {"day": today, "after": None, "notified": []}  # a new day (or the pre-2026-11-02 shape)
    # One cursor per inbox: main's stays `after` (the shape a state file from before named logins has,
    # so an upgrade picks up where it was), each extra login's in `after_by_login`.
    if not isinstance(state.get("after_by_login"), dict):
        state["after_by_login"] = {}
    notified = set(state.get("notified") or [])
    owners: dict[str, str] | None = None
    sent = []
    loops = {n for n, m in cfgmod.enabled_modules(cfg).items() if (m.get("live") or {}).get("task_name")}
    woken: set[str] = set()
    for login in cfgmod.broker_login_names(cfg):
        main = login == "main"
        path = (inbox or _account.inbox_path()) if main else _account.inbox_path(login)
        read = _account.events_after(path, state["after"] if main else state["after_by_login"].get(login))
        if not read:
            continue
        if owners is None:
            owners = _owners()
        # The modules whose prefix can name an order here: those with a live account on this login.
        traded = set() if main else {m for m in ID_PREFIXES.values() if login in cfgmod.live_accounts(cfg, m)}
        events = [e for e in read if str(e.get("received_at") or "").startswith(today)]
        filled_now = {str(e["order_id"]) for e in events if e["status"] == "filled"}
        for event in events:
            kind = kind_of(event["status"])
            oid = str(event["order_id"])
            if kind is None or f"{oid}:{kind}" in notified:
                continue
            if kind == "placed" and oid in filled_now:
                continue  # placed and filled in one pass: the fill says both
            # On another login an order is a live loop's only when THAT login's live account published
            # it (`<module>.<login>`) or it carries that account's prefix; anything else is manual.
            who = _who(event, owners) if main else _who_on_login(login, event, owners, traded)
            # The owning loop confirms a fill or a death at its next tick; ask for that tick now, before
            # the push, so the ledger follows the broker in seconds. An early run, never a restart: a
            # tick already running is left alone (`supervisor.request_run`). Only the live account whose
            # ledger owns the order, and only when the order is on that account's own login: `meic` on
            # main wakes `meic-live`, `meic.margin` on margin wakes `meic-live.margin`.
            owner = who[0]
            if kind in ("filled", "ended") and owner not in woken and _owner_on_login(owner, login, loops):
                base, _, acct = owner.partition(".")
                _supervisor.request_run(f"{base}-live" + (f".{acct}" if acct else ""), by=JOB_ID)
                woken.add(owner)
            level, title, message = _notice(kind, event, who)
            if notifier is None:
                notifier = _notifier(cfg)
            notifier.notify(level, f"live.order.{oid}.{kind}", title, message)
            notified.add(f"{oid}:{kind}")
            state["notified"] = sorted(notified)
            _save_state(state)
            alive()
            sent.append(
                {"order_id": oid, "kind": kind, "module": who[0], "status": event["status"], "login": login}
            )
        if main:
            state["after"] = read[-1]["seq"]
        else:
            state["after_by_login"][login] = read[-1]["seq"]
    if json.dumps(state) != stored:
        _save_state(state)
    return {"ok": True, "sent": sent, "woken": sorted(woken)}


def _owner_on_login(owner: str, login: str, loops: set[str]) -> bool:
    """Is `owner` (a live key: `meic`, `meic.margin`) a live loop trading `login`? The key's own
    login must be the order's: an order on one login never wakes a loop on another."""
    base, _, acct = str(owner).partition(".")
    return base in loops and (acct or "main") == login


def keep_reading(
    load_cfg: Callable[[], dict[str, Any]] = cfgmod.load_config,
    *,
    one_pass: Callable[..., dict[str, Any]] = run,
    now: Callable[[], datetime] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Any] = time.sleep,
    code_changed: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """`run.py live-fill-alerts --loop`, the supervisor's resident job: a pass every `interval_seconds`
    until the job's own window closes or it is switched off.

    **It returns only then.** The supervisor takes a clean exit inside the window as "done for the day" and
    does not start the job again. So a failed pass is printed and tried again, and `MAX_FAILED_PASSES` in a
    row raise, which it does restart. Config is read again each pass; one that cannot be read leaves the
    last good one in use. When the code this process runs changes on disk it asks the supervisor for a
    restart (`request_restart`, so no failure is counted) and carries on until that comes."""
    if code_changed is None:
        from .researchqueue import watch_code

        code_changed = watch_code()
    cfg: dict[str, Any] | None = None
    failed = 0
    beaten: float | None = None
    checked = clock()

    def alive(every: float = 0) -> None:
        nonlocal beaten
        if beaten is None or clock() - beaten >= every:
            beaten = clock()
            _home.beat(JOB_ID)

    while True:
        alive(BEAT_SECONDS)
        try:
            cfg = load_cfg()
        except Exception:  # noqa: BLE001 -- an edit half saved must not stop the notices
            if cfg is None:
                raise
        spec = _jobspec.live_fill_alerts_job(cfg, "", "")
        at = now() if now else timeutil.now_et(cfg.get("timezone", "America/New_York"))
        want, why = _jobspec.resident_should_run(spec, at, timeutil.load_holidays())
        if not want:
            return {"ok": True, "stopped": why}
        try:
            one_pass(cfg, alive=alive)
            failed = 0
        except Exception:  # noqa: BLE001
            failed += 1
            traceback.print_exc(file=sys.stderr)
            if failed >= MAX_FAILED_PASSES:
                raise
        wait = float(spec.interval_seconds)
        if clock() - checked >= CODE_CHECK_SECONDS:
            checked = clock()
            if code_changed():
                _supervisor.request_restart(JOB_ID, by="its own code changing on disk")
                wait = max(wait, 5.0)  # it acts within a second or two: be between passes when it does
        sleep(wait)

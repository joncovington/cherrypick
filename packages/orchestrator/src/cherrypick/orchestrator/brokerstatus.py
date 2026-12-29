"""Broker status: when an outage is suspected, ask that broker's public status page whether it is theirs.

A silent streamer or a run of failed broker calls looks the same from here whether the login died, the
network dropped or the broker is down, and only the last needs no action from anyone. `run.py
broker-status` (the `broker-status` job) covers each broker in `broker_status.brokers`: a name core knows
the page of (`cherrypick.core.broker.statuspage.PAGES`), or `{"name", "url"}`. For each it reads local
evidence first -- the watchdog's own state and the live ledgers' broker-contact records -- and makes one
GET only while that evidence is there, or while an outage it announced is still open, at most every
`poll_minutes`. With nothing wrong it never touches the network.

It announces a reported problem once, again when the page changes, and once when it clears, and leaves
`state/broker_status.json`, one entry per broker. The watchdog reads that file to say the same in its own
alerts (`note`); it never makes the request, because its tick stays off the network. Nothing here acts:
no restart, hold, arm or order depends on what a page says, and one that cannot be read changes nothing.

`suspicions`, `decide` and `note` are pure; `run` is the wiring.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from cherrypick.core import home as core_home
from cherrypick.core.broker import statuspage

from . import config as cfgmod
from .util import atomic_write_json, read_json

STATE_NAME = "broker_status.json"
HEALTH_NAME = "live_broker_health.json"  # core.execution.HEALTH_FILENAME, without importing the seam
DEFAULTS = {"enabled": True, "poll_minutes": 5, "brokers": [statuspage.DEFAULT_BROKER]}
# A contact record whose last error is older than this belongs to a loop that stopped, not an outage.
RECENT = timedelta(minutes=30)
_ET = ZoneInfo("America/New_York")


def settings(cfg: dict[str, Any]) -> dict[str, Any]:
    block = cfg.get("broker_status") or {}
    return {k: block.get(k, v) for k, v in DEFAULTS.items()}


def pages(cfg: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """({broker: page address} for each configured broker, the entries that name no usable page)."""
    raw = settings(cfg)["brokers"]
    out, bad = {}, []
    for entry in raw if isinstance(raw, list) else [raw]:
        doc = entry if isinstance(entry, dict) else {"name": entry}
        name = str(doc.get("name") or "").strip().lower()
        url = doc.get("url") or statuspage.PAGES.get(name)
        if name and isinstance(url, str) and url.startswith("https://"):
            out[name] = url
        else:
            bad.append(name or str(entry))
    return out, bad


def _et(value: Any) -> str:
    at = statuspage.instant(value)
    return f"{at.astimezone(_ET):%m-%d %H:%M} ET" if at else "an unstated time"


def broker_of(record: dict[str, Any] | None) -> str:
    """The broker a live ledger's contact record is about: its own `broker`, else tastytrade."""
    return str((record or {}).get("broker") or statuspage.DEFAULT_BROKER)


def suspicions(
    broker: str,
    watchdog_state: dict[str, Any],
    streamers: Iterable[str],
    health: dict[str, dict[str, Any]],
    now: datetime,
) -> list[str]:
    """Why an outage at `broker` is suspected, in words; empty when nothing suggests one. Pure.

    Every streamer is tastytrade's."""
    why = []
    for label in streamers if broker == statuspage.DEFAULT_BROKER else ():
        for key in (label, f"{label}.reconnects"):
            if (watchdog_state.get(key) or {}).get("status") in ("WARN", "CRITICAL"):
                why.append(f"{key} is alerting")
    for name, record in health.items():
        last = statuspage.instant(record.get("last_error_at"))
        if broker_of(record) == broker and record.get("failing_since") and last and now - last <= RECENT:
            why.append(f"{name} live cannot reach the broker")
    return why


def describe(outage: dict[str, Any]) -> str:
    parts = [f'"{outage["title"]}"']
    if outage.get("since"):
        parts.append(f"since {_et(outage['since'])}")
    if outage.get("components"):
        parts.append(f"affecting {', '.join(outage['components'])}")
    return " ".join(parts)


def decide(
    broker: str, state: dict[str, Any], outage: dict[str, Any] | None, why: list[str]
) -> tuple[dict[str, str] | None, Any]:
    """(the alert to send now or None, what counts as announced once it is delivered). Pure."""
    announced = state.get("announced")
    if outage is None:
        if not announced:
            return None, None
        return {
            "level": "INFO",
            "title": f"{broker}'s status page is clear",
            "message": "It no longer reports a problem. Check that quotes and broker calls work again.",
        }, None
    if announced == outage["mark"]:
        return None, announced
    said = f" Latest from them: {outage['update']}" if outage["update"] else ""
    if announced:
        return {
            "level": "INFO",
            "title": f"{broker} outage: update",
            "message": f"Their status page reports {describe(outage)}.{said}",
        }, outage["mark"]
    seen = f" Seen here: {'; '.join(why)}." if why else ""
    return {
        "level": "WARN",
        "title": f"{broker} reports an outage",
        "message": f"Their status page reports {describe(outage)}.{said}{seen}",
    }, outage["mark"]


def note(broker: str, state: dict[str, Any], now: datetime, *, say_clear: bool) -> str:
    """One sentence for an alert about the broker, or "" when the last reading is too old to use.

    `say_clear` adds the other answer, that the page reports nothing, for an alert where that points at
    our own login or network."""
    at = statuspage.instant(state.get("checked_at"))
    if at is None or not timedelta(0) <= now - at <= RECENT:
        return ""
    if state.get("outage"):
        return f"{broker}'s status page reports {describe(state['outage'])}."
    if say_clear:
        return (
            f"{broker}'s status page reported no problem at {_et(state['checked_at'])}: "
            "suspect the login or the network."
        )
    return ""


def health_records() -> dict[str, dict[str, Any]]:
    """Every live ledger's broker-contact record, by `<module>` or `<module>.<login>`. A paper pair's is
    left out: it holds no real money, and its record does not say it is Alpaca's."""
    from cherrypick.core.auth import accountnames as _names

    root = core_home.data_dir()
    out = {}
    for pattern in (f"*/{HEALTH_NAME}", f"*/*/{HEALTH_NAME}"):  # the main login's, then a named login's
        for path in root.glob(pattern):
            key = path.parent.relative_to(root).as_posix().replace("/", ".")
            doc = read_json(path, default={})
            if isinstance(doc, dict) and not _names.is_paper_key(key):
                out[key] = doc
    return out


def _check(broker, url, state, why, rules, *, now, opener, notify) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the broker's new state, what happened)."""
    if not why and not state.get("announced"):
        return state, {"suspected": [], "asked": False}
    tried = statuspage.instant(state.get("tried_at"))
    # Half a minute of slack, so a job that starts a second early does not wait a whole extra turn.
    if tried and timedelta(0) <= now - tried < timedelta(minutes=float(rules["poll_minutes"]), seconds=-30):
        return state, {"suspected": why, "asked": False}
    state = {**state, "tried_at": now.isoformat(), "suspected": why}
    try:
        outage = statuspage.parse(statuspage.fetch(url, opener))
    except Exception as exc:  # noqa: BLE001 -- unreadable is "cannot tell": the last reading stands
        state["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return state, {"suspected": why, "asked": True, "error": state["error"]}
    state.update(checked_at=now.isoformat(), error=None, outage=outage)
    alert, announced = decide(broker, state, outage, why)
    # Announced only once a push landed: a failed one is tried again at the next reading.
    if alert and notify(alert["level"], f"broker_status.{broker}", alert["title"], alert["message"]):
        state["announced"] = announced
    return state, {"suspected": why, "asked": True, "outage": outage, "alert": alert}


def run(cfg: dict[str, Any], *, opener=None, now: datetime | None = None, notifier=None) -> dict[str, Any]:
    rules = settings(cfg)
    if not rules["enabled"]:
        return {"ok": True, "skipped": "disabled in config (broker_status.enabled)"}
    now = now or datetime.now(timezone.utc)

    def notify(*args) -> bool:
        from cherrypick.notify.notifier import Notifier

        from .watchdog import _delivered

        return _delivered((notifier or Notifier(cfg.get("notify"))).notify(*args))

    path = cfgmod.state_file(STATE_NAME)
    before = read_json(path, default={}) or {}
    watchdog_state = read_json(cfgmod.state_file("watchdog_state.json"), default={}) or {}
    streamers, health = list(cfgmod.streamer_specs(cfg)), health_records()
    asked, bad = pages(cfg)
    after, results = {}, {}
    for broker, url in asked.items():
        why = suspicions(broker, watchdog_state, streamers, health, now)
        state, results[broker] = _check(
            broker, url, before.get(broker) or {}, why, rules, now=now, opener=opener, notify=notify
        )
        if state:
            after[broker] = state
    if after != before:
        atomic_write_json(path, after)
    out = {"ok": not bad, "brokers": results}
    if bad:
        out["error"] = f"broker_status.brokers: no https status page for {', '.join(bad)}"
    return out

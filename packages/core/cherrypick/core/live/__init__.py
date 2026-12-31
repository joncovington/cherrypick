"""cherrypick.core.live -- the per-day arm record and dead-man's switch a live loop runs under.

A live loop in this suite is armed FOR ONE DAY by a human, through a command that asks for a
literal confirmation and then writes one file: ``state/<module>-live-arm.json``. That file is the
whole armed signal, read by three parties that cannot import each other -- the module's own tick
(self-disarm), the orchestrator's supervisor (job enablement, within one pass) and its watchdog
(the dead-man backstop). Nothing here places an order or reads a broker; it is file arithmetic.

Two modules may let an arm stand across days, while their `live.arm_persists` is set: the ladder and
earnings. The arm command stamps the record (``stamp``: ``persists`` and the ``dry_run`` the YES was
given under), the module's tick decides whether the stamped record still stands, and the orchestrator
honours the stamp for those modules only. Every other module's arm is for one day, as above.

Hoisted from flies' live loop on 2026-09-18 when bwb became the second module to arm this way.
Everything the record MEANS lives here so the second module cannot drift from the first: the
filename convention (which the orchestrator's `supervisor.arm_record_path` mirrors off its own
patchable state dir), what a record contains, the two ways a tick decides it must disarm, and the
rule that under a live supervisor arming is a record write and nothing else. Without a supervisor
there is no arming at all (flies' Windows-only scheduled-task fallback was removed 2026-10-08).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

from cherrypick.core import home as _home
from cherrypick.core.jsonio import write_json_atomic

__all__ = [
    "arm_record_name",
    "arm_record_path",
    "write_arm_record",
    "arm_record_date",
    "should_disarm",
    "disarm_slug",
    "supervisor_heartbeat_fresh",
    "arm",
    "disarm",
    "mark_disarming",
    "disarming",
    "arm_events_path",
    "arm_events",
    "arm_from_cli",
    "suite_module_enabled",
    "disclaimer_text",
    "CONFIRM_WORD",
    "quarter_end_warning",
    "QUARTER_END_REASON",
    "HALT_CANCEL",
    "HALT_KEEP",
    "halt_resting_entries",
]

# The refusal every live loop records on the last trading day of a quarter, when it takes no new
# entry at all (flies, bwb, meic; 2026-09-30). One spelling, so a journal query finds all three.
QUARTER_END_REASON = "quarter_end_no_new_entries"


def quarter_end_warning(day: str) -> str | None:
    """The arm-time warning for a live loop armed on the last trading day of a quarter, else None.

    Arming is allowed on such a day -- fills, resting orders and settlement still need the loop --
    but every live loop refuses new entries all day (2026-09-30), so an operator arming one must be
    told that the day will place nothing new. The watchdog raises the same fact to Discord off the
    arm record; this is the copy the arming command prints."""
    from datetime import date as _date

    from cherrypick.core import calendar as _cal

    try:
        if not _cal.is_quarterly_expiry(_date.fromisoformat(str(day))):
            return None
    except ValueError:
        return None
    return (
        f"{day} is the last trading day of the quarter: the live loop is armed, but it will place "
        "NO new entries today. Fills, resting orders and settlement still run."
    )


SUPERVISOR_HEARTBEAT = "supervisor.last.json"


def arm_record_name(module: str) -> str:
    """``<module>-live-arm.json`` -- the one spelling the module and the orchestrator share."""
    return f"{module}-live-arm.json"


def arm_record_path(module: str) -> Path:
    """The live ARM RECORD: "armed for today" as a file in the shared state dir. Present and dated
    today enables the ``<module>-live`` supervisor job (or, for a module whose arm may stand across
    days, present and stamped ``persists``: the orchestrator's ``jobspec.ARM_PERSISTS``); deleting
    it disarms within one pass. Only the module's human-confirmed arm command ever writes it."""
    return _home.state_dir() / arm_record_name(module)


def write_arm_record(
    module: str,
    *,
    date: str,
    armed_by: str,
    at: str,
    confirmation: str = "literal-YES",
    companions: dict[str, dict] | None = None,
    stamp: dict | None = None,
) -> Path:
    """Write the record. ``date`` is the session (ET) it arms; ``armed_by`` names the command that
    asked for the confirmation, so the record says who authorised it, not just when.

    ``companions`` are helper processes the module wants kept up while it is armed, by name:
    ``{"argv": ["-m", "cherrypick.<module>.<mod>", ...], "heartbeat": <path>, "until": "HH:MM"}``.
    The supervisor derives one ``<module>-<name>`` resident job from each, so a reboot or a crash
    restarts it instead of losing it for the day (2026-10-14: a Windows Update restart at 03:30 ET
    took the flies alert daemon down until someone noticed). A companion never decides or places
    anything -- the alert daemon's shape, a hint whose death costs latency and nothing else.

    ``stamp`` is extra fields the module reads back to know the terms the YES was given under
    (a standing arm: ``persists`` and ``dry_run``). It never replaces the record's own fields."""
    record = {"date": date, "at": at, "armed_by": armed_by, "confirmation": confirmation}
    if stamp:
        clash = sorted(set(stamp) & {*record, "companions"})
        if clash:
            raise ValueError(f"an arm stamp cannot set the record's own fields: {clash}")
        record.update(stamp)
    if companions:
        record["companions"] = companions
    path = arm_record_path(module)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f)
    return path


def read_arm_record(module: str, *, legacy_paths: Iterable[str | Path] = ()) -> dict | None:
    """The whole record, or None when there is none or it cannot be read. ``legacy_paths`` are
    read-only fallbacks for a record written at a pre-cutover location (flies'
    ``data/flies/live_armed.json``), never written."""
    for path in (arm_record_path(module), *legacy_paths):
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            return record
    return None


def arm_record_date(module: str, *, legacy_paths: Iterable[str | Path] = ()) -> str | None:
    """The session the record arms, or None."""
    record = read_arm_record(module, legacy_paths=legacy_paths)
    return record.get("date") if record else None


def should_disarm(
    armed_for: str | None, *, today: str, now_min: int, disarm_min: int, disarm_label: str
) -> str | None:
    """The dead-man's switch, pure: a reason when a live tick must disarm itself, else None.

    Two reasons and no third: the record is not for today (armed on a previous day and the
    machine slept through the disarm window, or never armed through the confirming command at
    all), or the clock is past ``disarm_time``. A loop calls this FIRST on every tick, before any
    broker read, so a stale arm can never place an order."""
    if armed_for != today:
        return f"arm stamp is {armed_for!r}, today is {today} -- arming is per-day"
    if now_min >= disarm_min:
        return f"past disarm time ({disarm_label})"
    return None


def disarm_slug(reason: str) -> str:
    """``should_disarm``'s reason as the journal's slug: ``record_not_today`` or ``past_disarm_time``.
    One spelling, so a query over ``arm_events`` finds every module's self-disarm of a kind."""
    return "record_not_today" if reason.startswith("arm stamp is") else "past_disarm_time"


def supervisor_heartbeat_fresh(max_age_seconds: int = 90) -> bool:
    """Is the orchestrator's supervisor daemon driving this box? A file read, never an import.
    Fresh means arming is a record write and the supervisor fires the ticks."""
    try:
        with open(_home.state_dir() / SUPERVISOR_HEARTBEAT, encoding="utf-8") as f:
            ts = json.load(f).get("ts")
        then = datetime.fromisoformat(str(ts))
        if then.tzinfo is None:
            then = then.replace(tzinfo=UTC)
        return (datetime.now(UTC) - then).total_seconds() <= max_age_seconds
    except (OSError, ValueError, TypeError):
        return False


ARM_EVENTS_FILE = "arm_events.jsonl"


def arm_events_path() -> Path:
    """The suite's arm journal: ``data/live/arm_events.jsonl``, one JSON object a line, append-only.
    The arm record is overwritten by every arm and deleted by every disarm, so on its own it cannot
    say when a loop was armed or stopped earlier in the day; this can."""
    return _home.data_dir("live") / ARM_EVENTS_FILE


def record_event(module: str, event: str, **fields: object) -> bool:
    """Append one event to the arm journal; True when it was written. A caller that must not proceed
    without the record (a change of the arm live runs) checks the answer; `_record_event` ignores it."""
    from cherrypick.core.clock import now_iso

    row = {"at": now_iso(), "module": module, "event": event, **fields}
    try:
        path = arm_events_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        return False
    return True


def _record_event(module: str, event: str, **fields: object) -> None:
    """Append one event. Best effort by design: a journal that cannot be written must never stop an
    arm or a disarm, so a failure here is swallowed."""
    record_event(module, event, **fields)


def arm_events(module: str | None = None, *, date: str | None = None) -> list[dict]:
    """The journal's rows, oldest first, optionally one module's and one session's (``armed_for``
    for an arm, ``record_date`` for a disarm). A missing file is an empty list; a line that does not
    parse is skipped."""
    rows: list[dict] = []
    try:
        with open(arm_events_path(), encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        return []
    if module is not None:
        rows = [r for r in rows if r.get("module") == module]
    if date is not None:
        rows = [r for r in rows if date in (r.get("armed_for"), r.get("record_date"))]
    return rows


def halt_refusal() -> str | None:
    """Why nothing may be armed right now, or None: the suite halt flag is up. Every arm route goes
    through ``arm``, so this is the one place the rule lives. Arming never clears the flag; a person
    clears it as its own step, the typed ``RESUME LIVE`` (the orchestrator's ``liveops.set_halt``).
    Disarming does not come here: a halt never keeps a record from being removed."""
    if not _home.halt_flag_path().exists():
        return None
    return (
        "the halt flag is up -- arming never clears it. Clear it first with the typed RESUME LIVE "
        "(the console's Config page or the settings tool), then arm again"
    )


HALT_CANCEL, HALT_KEEP = "cancel", "keep"


def halt_resting_entries(live: dict | None, *, default: str = HALT_CANCEL) -> tuple[str, str | None]:
    """(what the halt does to an entry order already resting at the broker, what is wrong with the
    setting or None). Read from ``live.on_halt.resting_entries``: ``cancel`` pulls it on the next tick,
    ``keep`` leaves it to fill or expire.

    ``cancel`` is the suite's rule. A module whose rule differs passes its own ``default``, and that is
    what an absent key means there, so a config written before the key existed changes nothing. A value
    that does not read keeps the default and comes back as a problem: the module then opens nothing and
    refuses to arm. The setting covers orders that OPEN a position and nothing else. The halt always
    stops new entries, and never touches a stop, a sell or a close; neither is configurable."""
    block = (live or {}).get("on_halt")
    if block is None:
        return default, None
    if not isinstance(block, dict):
        return default, "live.on_halt must be an object with `resting_entries`"
    unknown = sorted(k for k in block if k != "resting_entries" and not str(k).startswith("_"))
    if unknown:
        return default, f"live.on_halt has an unknown key: {', '.join(unknown)}"
    value = block.get("resting_entries", default)
    if value not in (HALT_CANCEL, HALT_KEEP):
        return default, f'live.on_halt.resting_entries must be "cancel" or "keep", not {value!r}'
    return value, None


def arm(
    module: str,
    *,
    date: str,
    at: str,
    armed_by: str,
    spawn_first_tick: Callable[[], None] | None = None,
    heartbeat_fresh: Callable[[], bool] | None = None,
    companions: dict[str, dict] | None = None,
    stamp: dict | None = None,
) -> dict:
    """Arm ``module`` for ``date`` under a live supervisor: write the record, fire one immediate
    tick so arming does not wait a full interval, and say so. Refuses (``ok: False``) when no
    supervisor heartbeat is fresh -- the supervisor is what turns the record into ticks, so a
    record without one arms nothing and must not claim to. Refuses too while the suite halt flag is
    up (``halt_refusal``): arming never clears a halt."""
    fresh = heartbeat_fresh() if heartbeat_fresh is not None else supervisor_heartbeat_fresh()
    if not fresh:
        return {
            "ok": False,
            "error": "no supervisor running -- the arm record only arms when the supervisor derives the job",
        }
    halted = halt_refusal()
    if halted is not None:
        return {"ok": False, "error": halted}
    path = write_arm_record(module, date=date, at=at, armed_by=armed_by, companions=companions, stamp=stamp)
    _record_event(module, "arm", armed_for=date, actor=armed_by, **(stamp or {}))
    if spawn_first_tick is not None:
        try:
            spawn_first_tick()
        except OSError:
            pass  # the next scheduled tick covers it
    out = {
        "ok": True,
        "driver": "supervisor",
        "cadence": f"every tick_interval (supervisor job {module}-live)",
        "armed_for": date,
        "detail": f"arm record written: {path}",
    }
    if companions:
        out["companions"] = sorted(f"{module}-{name}" for name in companions)
    warning = quarter_end_warning(date)
    if warning is not None:
        out["warning"] = warning
    return out


def mark_disarming(module: str, *, at: str, actor: str, reason: str | None = None) -> bool:
    """Stamp the arm record `disarming` and leave it in place, for a loop that has resting entries to
    cancel before its arm ends: the record keeps the supervisor's job running, and the loop, which must
    open nothing once it reads the mark, calls `disarm` when nothing of its own rests. A second call
    keeps the first mark. False when nothing is armed or the record could not be written."""
    record = read_arm_record(module)
    if record is None:
        return False
    if disarming(record) is not None:
        return True
    mark = {"at": at, "actor": actor, "reason": reason}
    try:
        write_json_atomic(arm_record_path(module), {**record, "disarming": mark}, indent=None)
    except OSError:
        return False
    return True


def disarming(record: dict | None) -> dict | None:
    """The mark `mark_disarming` left on a record, or None. A mark that does not read as an object still
    counts: a damaged one must never read as armed."""
    mark = (record or {}).get("disarming")
    if not mark:
        return None
    return mark if isinstance(mark, dict) else {}


def disarm(
    module: str,
    *,
    legacy_paths: Iterable[str | Path] = (),
    actor: str = "unspecified",
    reason: str | None = None,
) -> dict:
    """Delete the arm record (and any legacy-location copy). The authoritative act: the
    supervisor disables the job within one pass. Honest about nothing having been armed.

    A removal is journaled (``arm_events``) with ``actor`` (who asked: a command or a loop's
    self-disarm names itself, else ``unspecified``) and ``reason``. Nothing removed, nothing journaled."""
    removed = False
    record_date = arm_record_date(module, legacy_paths=legacy_paths)
    for path in (arm_record_path(module), *legacy_paths):
        try:
            os.unlink(path)
            removed = True
        except OSError:
            pass
    if removed:
        _record_event(module, "disarm", record_date=record_date, actor=actor, reason=reason)
    return {
        "ok": removed,
        "arm_record_removed": removed,
        "detail": "disarmed (arm record removed)" if removed else "nothing was armed",
    }


# --------------------------------------------------------------------------- the command-line arm
# The human path to the same record the slash commands write (2026-11-08): `--arm --confirm YES`
# on a live loop, for people without Claude Code. The agent path (`--install-task`) is the slash
# command's, called only after its own confirmation, so it never prompts -- but both go through the
# one function below, so a retired module's refusal cannot be skipped by choosing the other flag.

CONFIRM_WORD = "YES"


def suite_module_enabled(module: str) -> bool:
    """Is ``modules.<module>.enabled`` true in the suite config (``home()/config.json``)?

    Read as a file, never through the orchestrator (a module may not import it). A missing or
    unreadable config answers False: with no suite config nothing supervises the loop, so there is
    nothing a record could arm."""
    try:
        with open(_home.config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
        return bool(cfg["modules"][module].get("enabled", False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def suite_module_switch(module: str) -> bool | None:
    """``modules.<module>.enabled`` as the suite config states it, or None when the config cannot be
    read (missing, unparseable, caught mid-write) or does not name the module. Unlike
    ``suite_module_enabled`` it keeps "switched off" apart from "could not tell", for a caller that
    must act only on a person's switch (a standing arm)."""
    try:
        with open(_home.config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg["modules"][module].get("enabled", False) is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def disclaimer_text() -> str | None:
    """DISCLAIMER.md verbatim, found by walking up from this file to the repo root; None if absent."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "DISCLAIMER.md"
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    return None


def arm_from_cli(
    module: str,
    install: Callable[[], dict],
    *,
    confirm: str | None,
    prompted: bool,
    require_enabled: bool,
    show: Callable[[str], None] = print,
) -> dict:
    """The one path every CLI arm takes. ``prompted`` is the human path (``--arm``): it prints
    DISCLAIMER.md and refuses unless ``confirm`` is exactly ``YES``. The agent path
    (``--install-task``) passes ``prompted=False``: the slash command already obtained its YES.
    ``require_enabled`` (flies, bwb) refuses while ``modules.<module>.enabled`` is false, on both
    paths. A refusal writes nothing."""
    if require_enabled and not suite_module_enabled(module):
        return {
            "ok": False,
            "error": (
                f"{module} is retired and switched off (modules.{module}.enabled is false); "
                f"reinstate it first (see packages/{module}/README.md). Nothing was armed."
            ),
        }
    if prompted:
        text = disclaimer_text()
        if text is None:
            return {
                "ok": False,
                "error": "DISCLAIMER.md was not found, so it cannot be shown. Nothing was armed.",
            }
        show(text)
        if confirm != CONFIRM_WORD:
            return {
                "ok": False,
                "error": (
                    f"arming places real orders: re-run with --confirm {CONFIRM_WORD} (exactly) "
                    "after reading the disclaimer above. Nothing was armed."
                ),
            }
    return install()

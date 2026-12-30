"""Whether the live earnings loop may act: a list of named gates, each with a verdict and a reason.

Pure. Every input is passed in (the config, the suite switch, the arm record's date, the designated
account, the halt flag, the clock), so nothing here reads a keyring, a file or a broker.

Two kinds of gate, told apart by `blocks`:

- `all`: while it fails the loop reads nothing from the broker and does nothing. These are the switches
  a person sets and the account. A position held while one is off is not managed, and the tick says so
  as a critical.
- `entries`: while it fails nothing new is opened, and what is held is still managed. The arm, the
  limits, the kill criteria, the halt flag and an early-close day: none of them may stop an exit.

`CONFIG_GATES` are the three `--arm` checks before it writes the day's record.

Only the `live` block counts. The top-level `enable_live_trading` some old files still carry is not
read, and a `live` block from before v0.12.0 has no `enabled` and no attestation, so it opens nothing.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

from cherrypick.core import calendar as _cal
from cherrypick.core import live as _live
from cherrypick.core.redact import mask_account

from cherrypick.earnings import live_select
from cherrypick.earnings.live_orders import finite

CONFIG_GATES = ("live.enabled", "live.gate0_confirmed", "modules.earnings.enabled")
TIMES = ("select_at", "entry_cutoff", "disarm_at")
LIMITS = ("max_trade_dollars", "max_total_dollars", "max_positions", "floor_share")


@dataclass(frozen=True)
class Gate:
    name: str
    ok: bool
    reason: str
    blocks: str = "all"  # "all" or "entries"

    def as_dict(self) -> dict:
        return asdict(self)


def live_block(config: dict) -> dict:
    block = (config or {}).get("live")
    return block if isinstance(block, dict) else {}


def attested(value) -> bool:
    """`gate0_confirmed` carries a person's attestation: a non-empty string saying who and when."""
    return isinstance(value, str) and value.strip() != ""


def minute(value) -> int | None:
    """Minutes into the day for a strict `HH:MM`, else None."""
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return None
    hh, mm = value[:2], value[3:]
    if not (hh.isdigit() and mm.isdigit()) or int(hh) > 23 or int(mm) > 59:
        return None
    return int(hh) * 60 + int(mm)


def times(config: dict) -> dict[str, int | None]:
    """`select_at`, `entry_cutoff` and `disarm_at` as minutes, None for one that does not read."""
    live = live_block(config)
    return {name: minute(live.get(name)) for name in TIMES}


def limits(config: dict) -> live_select.Limits:
    """The hand-written limits. ValueError when one is missing or does not read."""
    live = live_block(config)
    return live_select.Limits(**{name: live.get(name) for name in LIMITS})


def limits_problem(config: dict) -> str | None:
    """Why the limits or the clock settings do not read, or None."""
    try:
        limits(config)
    except ValueError as exc:
        return str(exc)
    groups = config.get("correlation_block_list") or []
    if not isinstance(groups, list) or not all(
        isinstance(g, list) and all(isinstance(name, str) for name in g) for g in groups
    ):
        return "correlation_block_list must be a list of lists of symbols"
    at = times(config)
    missing = [name for name in TIMES if at[name] is None]
    if missing:
        return f"{missing[0]} must be HH:MM"
    if not at["select_at"] < at["entry_cutoff"] < at["disarm_at"]:
        return "select_at, entry_cutoff and disarm_at must follow one another"
    return None


def kill_problem(config: dict) -> str | None:
    """Why the kill criteria do not read, or None: a date and a drawdown in dollars, both by hand. A
    derived band is not accepted here, because this arm has too few trades to derive one from."""
    kill = live_block(config).get("kill")
    if not isinstance(kill, dict):
        return "live.kill is not written"
    limit = kill.get("hand_limit_dollars")
    if not (finite(limit) and limit > 0):
        return "live.kill.hand_limit_dollars must be a positive number, written by hand"
    try:
        date.fromisoformat(str(kill.get("written") or "")[:10])
    except ValueError:
        return "live.kill.written must be the date it was written"
    return None


def halt_resting_entries(config: dict) -> tuple[str, str | None]:
    """What the halt does to a resting entry (`live.on_halt.resting_entries`), and what is wrong with the
    setting. Earnings keeps the suite's rule, `cancel`."""
    return _live.halt_resting_entries(live_block(config))


def half_day(today: str) -> bool:
    try:
        return bool(_cal.is_early_close(date.fromisoformat(today)))
    except (TypeError, ValueError):
        return False


def _gate(name: str, bad: str | None, good: str, blocks: str = "all") -> Gate:
    return Gate(name, bad is None, bad or good, blocks)


def config_gates(config: dict, *, module_enabled: bool) -> list[Gate]:
    live = live_block(config)
    return [
        _gate("live.enabled", None if live.get("enabled") is True else "live.enabled is not true", "on"),
        _gate(
            "live.gate0_confirmed",
            None
            if attested(live.get("gate0_confirmed"))
            else "live.gate0_confirmed is empty: a person must attest the gate (who and when)",
            "a person's attestation is on file",
        ),
        _gate(
            "modules.earnings.enabled",
            None if module_enabled is True else "modules.earnings.enabled is not true in the suite config",
            "the module is on in the suite config",
        ),
    ]


def arm_persists(config: dict) -> bool:
    """Whether the next arm stands across days. Only a literal `true` counts: a missing key, a string or
    a number keep the per-day arm."""
    return live_block(config).get("arm_persists") is True


def next_arm_stands(config: dict) -> bool:
    """Whether an arm given now would stand across days. With `live.dry_run` already false a dry-run stamp
    would not stand, so that arm is for today."""
    return arm_persists(config) and live_block(config).get("dry_run") is not False


def dry_run_went_live(config: dict, record: dict | None) -> bool:
    """A standing arm given in dry-run, with `live.dry_run` now false. That YES was for orders that send
    nothing, so it never holds for real ones, whatever its date."""
    return bool(
        record
        and record.get("persists") is True
        and record.get("dry_run") is not False
        and live_block(config).get("dry_run") is False
    )


def standing_reason(config: dict, record: dict | None) -> str:
    """Why the arm record does or does not stand across days: `standing`, or `not_armed`, `not_stamped`
    (given as a per-day arm), `arm_persists_off` or `dry_run_went_live`."""
    if not record:
        return "not_armed"
    if record.get("persists") is not True:
        return "not_stamped"
    if not arm_persists(config):
        return "arm_persists_off"
    if dry_run_went_live(config, record):
        return "dry_run_went_live"
    return "standing"


def standing_arm(config: dict, record: dict | None) -> bool:
    """The arm holds every trading day until a person disarms it: it was stamped `persists` at the YES
    and `live.arm_persists` is still a literal true. Otherwise the arm is for its own day."""
    return standing_reason(config, record) == "standing"


def switched_off(config: dict, *, suite_switch: bool | None) -> list[str]:
    """The switches a person turned off, by gate name: what ends a standing arm, so switching back on
    needs a fresh YES. `suite_switch` None means the suite config could not be read, which ends nothing."""
    gates = config_gates(config, module_enabled=suite_switch is not False)
    return [g.name for g in unmet(gates)]


def arm_problem(
    config: dict, *, armed_for: str | None, today: str, now_min: int, standing: bool = False
) -> str | None:
    """Why the arm record does not hold right now, or None. `disarm_at` missing counts as passed. A
    standing arm skips the date check and keeps the hours."""
    end = times(config)["disarm_at"]
    return _live.should_disarm(
        today if standing else armed_for,
        today=today,
        now_min=now_min,
        disarm_min=0 if end is None else end,
        disarm_label=str(live_block(config).get("disarm_at")),
    )


def evaluate(
    config: dict,
    *,
    module_enabled: bool,
    armed_for: str | None,
    today: str,
    now_min: int,
    designated: str | None,
    halted: bool,
    standing: bool = False,
    went_live: bool = False,
) -> list[Gate]:
    """Every gate, in the order a reader should fix them. `standing` is `standing_arm`'s answer;
    `went_live` (`dry_run_went_live`) fails the arm whatever its date."""
    return [
        *config_gates(config, module_enabled=module_enabled),
        _gate(
            "arm.record",
            "armed in dry-run and live.dry_run is now false: real orders need a fresh arm"
            if went_live
            else arm_problem(config, armed_for=armed_for, today=today, now_min=now_min, standing=standing),
            f"armed for {today}" + (" (standing)" if standing else ""),
            "entries",
        ),
        _gate(
            "account.designated",
            None if designated else "no suite-wide designated account: set it with `run.py account --set`",
            f"the suite's designated account ({mask_account(designated)})",
        ),
        _gate("live.limits", limits_problem(config), "the limits and times read", "entries"),
        _gate("live.kill", kill_problem(config), "a hand-written drawdown limit is on file", "entries"),
        _gate(
            "halt.flag",
            "the halt flag is set: no new entry, what is held is still managed" if halted else None,
            "no halt flag",
            "entries",
        ),
        _gate(
            "live.on_halt",
            halt_resting_entries(config)[1],
            f"a halt will {halt_resting_entries(config)[0]} a resting entry",
            "entries",
        ),
        _gate(
            "session.half_day",
            "an early-close session: no new entry, what is held is still managed"
            if half_day(today)
            else None,
            "an ordinary session",
            "entries",
        ),
    ]


def unmet(gates: list[Gate]) -> list[Gate]:
    return [g for g in gates if not g.ok]


def blockers(gates: list[Gate]) -> list[Gate]:
    """The unmet gates that stop the tick from reading or doing anything."""
    return [g for g in unmet(gates) if g.blocks == "all"]


def entry_blockers(gates: list[Gate]) -> list[Gate]:
    """Every unmet gate: an entry needs all of them."""
    return unmet(gates)

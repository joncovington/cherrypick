"""The ladder's live readiness: a list of named gates, each with a verdict and a plain reason.

Pure. Every input is passed in (the config, the suite-config switch, the arm record's date, the
designated account, the halt flag, the clock), so nothing here reads a keyring, a file or a broker.
These gates say whether the live tick may act, and `live_loop` shows them.

Two kinds of gate, told apart by `blocks`:

- `all`: while it fails the loop may do nothing on the account, but for cancelling its resting buys when
  a person switched live off (`switched_off`).
- `new_buys`: while it fails the loop may place no new buy but still manages what is held (the halt
  flag, an early-close session, and a disarm that is still cancelling the resting buys). Held
  lots keep their resting sells either way.

The first three gates (`CONFIG_GATES`) are the ones `--arm` checks before it writes the day's record.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date

from cherrypick.core import calendar as _cal
from cherrypick.core import live as _live
from cherrypick.core.clock import hhmm_to_min
from cherrypick.core.redact import mask_account

CONFIG_GATES = ("live.enabled", "live.gate0_confirmed", "modules.ladder.enabled")

DEFAULT_ARM = "session"
DEFAULT_DISARM_AT = "20:00"
DEFAULT_SESSION_START = "08:15"


@dataclass(frozen=True)
class Gate:
    name: str
    ok: bool
    reason: str
    blocks: str = "all"  # "all" or "new_buys"

    def as_dict(self) -> dict:
        return asdict(self)


def live_block(config: dict) -> dict:
    block = (config or {}).get("live")
    return block if isinstance(block, dict) else {}


def _is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _hhmm(value) -> int | None:
    """Minutes into the day for a strict `HH:MM`, else None."""
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return None
    hh, mm = value[:2], value[3:]
    if not (hh.isdigit() and mm.isdigit()) or int(hh) > 23 or int(mm) > 59:
        return None
    return int(hh) * 60 + int(mm)


def attested(value) -> bool:
    """`gate0_confirmed` carries a human attestation: a non-empty string (who/when, as the suite's
    other live blocks write it) or an explicit true. Anything else, `false` included, is not."""
    if value is True:
        return True
    return isinstance(value, str) and value.strip() != ""


#: What one symbol's ladder may set for itself under `live.ladders.<SYMBOL>`. All else is the account's.
LADDER_KEYS = ("enabled", "lot_dollars", "max_open_lots")


def own_settings(live: dict) -> dict[str, dict]:
    """`live.ladders` by symbol: what each sets for itself. {} when it does not read, which
    `limit_problems` says."""
    block = live.get("ladders")
    return {
        str(s).strip().upper(): {k: v[k] for k in LADDER_KEYS if k in v}
        for s, v in (block.items() if isinstance(block, dict) else [])
        if not str(s).startswith("_") and isinstance(v, dict)
    }


def ladder(live: dict, symbol: str) -> dict:
    """One symbol's ladder: {enabled, lot_dollars, max_open_lots}, its own settings over the account's."""
    own = own_settings(live).get(symbol.upper(), {})
    return {
        "enabled": own.get("enabled", True) is True,
        "lot_dollars": own.get("lot_dollars", live.get("lot_dollars")),
        "max_open_lots": own.get("max_open_lots", live.get("max_open_lots")),
    }


def ladders(live: dict) -> dict[str, dict]:
    """Every listed symbol's ladder, in the order of `live.symbols`."""
    return {s: ladder(live, s) for s in live_symbols({"live": live})}


def on_symbols(config: dict) -> list[str]:
    """The listed symbols whose ladder is not switched off (`live.ladders.<SYMBOL>.enabled`)."""
    return [s for s, x in ladders(live_block(config)).items() if x["enabled"]]


def over_cap(live: dict, lots: list[tuple[str, float]]) -> dict | None:
    """Why the account has no room for its next lot, or None. `lots` are its open lots as (symbol, cost).

    The next lot is the largest `lot_dollars` among the ladders switched on, so one test covers every buy
    in the account. No room means it would pass `max_open_dollars`, `max_open_lots_total`, or
    `max_open_lots_per_group` in a group where a ladder could still buy. Only open lots count, never a
    resting buy. With every ladder at its own `max_open_lots` there is no next lot, and that cap says so."""
    on = {s: x for s, x in ladders(live).items() if x["enabled"]}
    count = Counter(s for s, _ in lots)
    could = {s for s, x in on.items() if count[s] < int(x["max_open_lots"])}
    if not could:
        return None
    held, lot = sum(c for _, c in lots), max(float(x["lot_dollars"]) for x in on.values())
    facts = {"open_lots": len(lots), "open_dollars": round(held, 2), "next_lot": lot}
    if held + lot > float(live["max_open_dollars"]) + 1e-9:
        return {"limit": "max_open_dollars", "cap": float(live["max_open_dollars"]), **facts}
    if len(lots) + 1 > int(live["max_open_lots_total"]):
        return {"limit": "max_open_lots_total", "cap": int(live["max_open_lots_total"]), **facts}
    cap = int(live["max_open_lots_per_group"])
    for name, members in correlated_groups(live).items():
        if could & members and sum(count[m] for m in members) + 1 > cap:
            return {"limit": "max_open_lots_per_group", "cap": cap, "group": name, **facts}
    return None


def correlated_groups(live: dict) -> dict[str, set[str]]:
    groups = live.get("correlated_groups")
    return {
        str(name): {str(m).strip().upper() for m in members}
        for name, members in (groups.items() if isinstance(groups, dict) else [])
        if not str(name).startswith("_") and isinstance(members, list)
    }


def reachable_lots(live: dict) -> list[float] | None:
    """The `lot_dollars` of each lot the lot caps let the ladder hold open, the largest first: each ladder's
    own `max_open_lots`, at most `max_open_lots_per_group` from a group (a symbol in two groups counts once,
    in the first) and `max_open_lots_total` in all. None when the limits do not read."""
    total, per_group = live.get("max_open_lots_total"), live.get("max_open_lots_per_group")
    if not (_is_count(total) and _is_count(per_group)):
        return None
    left: dict[str, list[float]] = {}
    for symbol, x in ladders(live).items():
        if not (_is_number(x["lot_dollars"]) and x["lot_dollars"] > 0 and _is_count(x["max_open_lots"])):
            return None
        if x["enabled"]:
            left[symbol] = [float(x["lot_dollars"])] * x["max_open_lots"]
    lots: list[float] = []
    for members in correlated_groups(live).values():
        mine = [size for s in list(left) if s in members for size in left.pop(s)]
        lots += sorted(mine, reverse=True)[:per_group]
    lots += [size for sizes in left.values() for size in sizes]
    return sorted(lots, reverse=True)[:total]


def reachable_dollars(live: dict) -> float | None:
    """The most the lot caps let the ladder hold open (`reachable_lots`), in dollars."""
    lots = reachable_lots(live)
    return None if lots is None else sum(lots)


def unreachable_ceiling(live: dict) -> str | None:
    """A line when `max_open_dollars` is above what the lot caps can ever hold open, else None. It never
    blocks: the ceiling is a valid setting, it just cannot bind."""
    reach, ceiling = reachable_dollars(live), live.get("max_open_dollars")
    if reach is None or not _is_number(ceiling) or reach >= ceiling:
        return None
    return (
        f"max_open_dollars {ceiling:g} is above what the lot caps can hold open ({reach:g}); "
        "the ceiling cannot bind"
    )


def _group_problems(groups) -> list[str]:
    if not isinstance(groups, dict):
        return ["correlated_groups must be an object of group name to fund list"]
    return [
        f"correlated_groups.{name} must be a non-empty list of symbols"
        for name, members in groups.items()
        if not str(name).startswith("_")
        and not (
            isinstance(members, list) and members and all(isinstance(m, str) and m.strip() for m in members)
        )
    ]


def _ladder_problems(live: dict) -> list[str]:
    """What is wrong with `live.ladders`. A key it does not take is refused rather than passed over: a
    mistyped smaller size would trade the account's."""
    block = live.get("ladders")
    if block is None:
        return []
    if not isinstance(block, dict):
        return ["ladders must be an object of symbol to its own settings"]
    bad, listed = [], live_symbols({"live": live})
    names = [str(s).strip().upper() for s in block if not str(s).startswith("_")]
    bad += [f"ladders.{s} is written twice" for s in sorted({s for s in names if names.count(s) > 1})]
    total, ceiling = live.get("max_open_lots_total"), live.get("max_open_dollars")
    for name, own in block.items():
        at = f"ladders.{name}"
        if str(name).startswith("_"):
            continue
        if str(name).strip().upper() not in listed:
            bad.append(f"{at} is not in live.symbols")
        if not isinstance(own, dict):
            bad.append(f"{at} must be an object")
            continue
        extra = sorted(k for k in map(str, own) if not k.startswith("_") and k not in LADDER_KEYS)
        if extra:
            bad.append(f"{at} sets {', '.join(extra)}; a ladder sets only {', '.join(LADDER_KEYS)}")
        if "enabled" in own and not isinstance(own["enabled"], bool):
            bad.append(f"{at}.enabled must be true or false")
        if "lot_dollars" in own:
            lot = own["lot_dollars"]
            if not (_is_number(lot) and lot > 0):
                bad.append(f"{at}.lot_dollars must be a positive number")
            elif _is_number(ceiling) and ceiling < lot:
                bad.append(f"max_open_dollars must cover at least one lot ({at}.lot_dollars)")
        if "max_open_lots" in own:
            lots = own["max_open_lots"]
            if not _is_count(lots):
                bad.append(f"{at}.max_open_lots must be a whole number of at least 1")
            elif _is_count(total) and total < lots:
                bad.append(f"max_open_lots_total must be at least {at}.max_open_lots")
    return bad


def limit_problems(live: dict) -> list[str]:
    """Every way the numeric limits and the clock settings are invalid; empty means valid."""
    bad: list[str] = []
    lot = live.get("lot_dollars")
    per_fund = live.get("max_open_lots")
    total = live.get("max_open_lots_total")
    ceiling = live.get("max_open_dollars")
    if not (_is_number(lot) and lot > 0):
        bad.append("lot_dollars must be a positive number")
    if not _is_count(per_fund):
        bad.append("max_open_lots must be a whole number of at least 1")
    if not _is_count(total):
        bad.append("max_open_lots_total must be a whole number of at least 1")
    elif _is_count(per_fund) and total < per_fund:
        bad.append("max_open_lots_total must be at least max_open_lots")
    if not (_is_number(ceiling) and ceiling > 0):
        bad.append("max_open_dollars must be a positive number")
    elif _is_number(lot) and lot > 0 and ceiling < lot:
        bad.append("max_open_dollars must cover at least one lot (lot_dollars)")
    bad += _ladder_problems(live)
    if not _is_count(live.get("max_open_lots_per_group")):
        bad.append("max_open_lots_per_group must be a whole number of at least 1")
    frac = live.get("drawdown_breaker_frac")
    if not (_is_number(frac) and 0 < frac <= 1):
        bad.append("drawdown_breaker_frac must be a number above 0 and at most 1")
    if not _is_count(live.get("hospital_alert_days")):
        bad.append("hospital_alert_days must be a whole number of at least 1")
    start = _hhmm(live.get("session_start"))
    end = _hhmm(live.get("disarm_at"))
    if start is None:
        bad.append("session_start must be HH:MM")
    if end is None:
        bad.append("disarm_at must be HH:MM")
    if start is not None and end is not None and end <= start:
        bad.append("disarm_at must be after session_start")
    return bad + _group_problems(live.get("correlated_groups"))


def arm_persists(config: dict) -> bool:
    """Whether a new arm stands across days. True only for a literal `true`, as `dry_run` reads its
    flag: a missing key, a string or a number keep the per-day arm."""
    return live_block(config).get("arm_persists") is True


def dry_run_went_live(config: dict, record: dict | None) -> bool:
    """A standing arm given while dry-run, with the loop now live. The YES was for orders that send
    nothing, so it never stands for real ones: only a record stamped `dry_run: false` may."""
    return bool(
        record
        and record.get("persists") is True
        and record.get("dry_run") is not False
        and live_block(config).get("dry_run") is False
    )


def standing_reason(config: dict, record: dict | None) -> str:
    """Why the arm record does or does not stand across days: `standing`, or `not_armed`,
    `not_stamped` (armed while the arm was per-day), `arm_persists_off` or `dry_run_went_live`."""
    if not record:
        return "not_armed"
    if record.get("persists") is not True:
        return "not_stamped"
    if not arm_persists(config):
        return "arm_persists_off"
    if dry_run_went_live(config, record):
        return "dry_run_went_live"
    return "standing"


def live_symbols(config: dict) -> list[str]:
    """The symbols the live block lists, each once, in its order."""
    listed = live_block(config).get("symbols")
    return list(dict.fromkeys(str(s).strip().upper() for s in listed)) if isinstance(listed, list) else []


def armed_symbols(record: dict | None, traded: set[str]) -> set[str]:
    """The symbols the YES was given for: the ones the arm stamped. A record from before the stamp covers
    what its ledger has `traded` already, so it neither ends nor widens. A list that does not read covers
    nothing."""
    if not record:
        return set()
    if "symbols" not in record:
        return set(traded)
    listed = record["symbols"]
    return {str(s).upper() for s in listed} if isinstance(listed, list) else set()


def arm_symbols(config: dict, record: dict | None, traded: set[str]) -> dict[str, list[str]]:
    """The listed symbols: those the arm covers, those added since, which buy nothing until the account is
    armed again, and those whose ladder is switched off, which buy nothing either way."""
    covers = armed_symbols(record, traded)
    listed, on = live_symbols(config), on_symbols(config)
    return {
        "covered": [s for s in on if s in covers],
        "new": [s for s in on if s not in covers],
        "off": [s for s in listed if s not in on],
    }


def switched_off(config: dict, *, suite_switch: bool | None) -> list[str]:
    """The switches a person turned off, by gate name: what ends a standing arm. Only `live.enabled`,
    the `gate0_confirmed` attestation and `modules.ladder.enabled` count, and the last only when the
    suite config was read and says false (`suite_switch` None means it could not be read). A read that
    failed (the keyring, a config caught mid-write) or a bad limit blocks a tick and ends nothing."""
    live = live_block(config)
    off = []
    if live.get("enabled") is not True:
        off.append("live.enabled")
    if not attested(live.get("gate0_confirmed")):
        off.append("live.gate0_confirmed")
    if suite_switch is False:
        off.append("modules.ladder.enabled")
    return off


def standing_arm(config: dict, record: dict | None) -> bool:
    """The arm stands every trading day until a person disarms it: the record was stamped `persists`
    at the YES and `live.arm_persists` is still a literal true. Otherwise the arm is per-day."""
    return standing_reason(config, record) == "standing"


def disarm_minute(config: dict) -> int:
    return hhmm_to_min(live_block(config).get("disarm_at") or DEFAULT_DISARM_AT, 20 * 60)


def _early_close(today: str) -> bool:
    """Whether `today` (an ISO date) is an NYSE early close. A date that does not parse is no early close,
    so a stub or an odd status call cannot stop the gates from being reported."""
    try:
        return _cal.is_early_close(date.fromisoformat(today))
    except (TypeError, ValueError):
        return False


def halt_resting_entries(config: dict) -> tuple[str, str | None]:
    """What the halt does to a resting buy (`live.on_halt.resting_entries`), and what is wrong with the
    setting. The ladder keeps the suite's rule, `cancel`."""
    return _live.halt_resting_entries(live_block(config))


def _add(gates: list[Gate], name: str, ok: bool, ok_reason: str, bad_reason: str, blocks: str = "all"):
    gates.append(Gate(name, bool(ok), ok_reason if ok else bad_reason, blocks))


def config_gates(config: dict, *, module_enabled: bool) -> list[Gate]:
    """The three `CONFIG_GATES`: the ones `--arm` checks before it writes the day's record."""
    live = live_block(config)
    gates: list[Gate] = []
    _add(gates, "live.enabled", live.get("enabled") is True, "on", "live.enabled is not true")
    _add(
        gates,
        "live.gate0_confirmed",
        attested(live.get("gate0_confirmed")),
        "a human attestation is on file",
        "live.gate0_confirmed is empty: a human must attest the gate (who and when)",
    )
    _add(
        gates,
        "modules.ladder.enabled",
        module_enabled,
        "the module is switched on in the suite config",
        "modules.ladder.enabled is false in the suite config",
    )
    return gates


def evaluate(
    config: dict,
    *,
    module_enabled: bool,
    armed_for: str | None,
    today: str,
    now_min: int,
    designated: str | None,
    halted: bool,
    arm_names: list[str] | tuple[str, ...],
    fund_names: list[str] | tuple[str, ...],
    standing: bool = False,
    went_live: bool = False,
    disarming: bool = False,
    login: str | None = None,
) -> list[Gate]:
    """Every gate, in a fixed order, each with its verdict and a plain reason.

    `arm_names` are the enabled paper arms and `fund_names` the funds the ladder trades, as
    `paper_loop.arms` and `stream_request.names` give them. A designated account is checked for
    presence and shown masked.

    `standing` (a standing arm, `standing_arm`) drops the arm's date check and keeps its hours;
    `went_live` (`dry_run_went_live`) fails the arm whatever its date. `disarming` (a disarm asked for and
    not finished) blocks new buys and nothing else, so a buy that fills on the way out gets its sell.
    `login` names a further real account's broker login, for the command that designates it."""
    live = live_block(config)
    gates = config_gates(config, module_enabled=module_enabled)

    def add(name: str, ok: bool, ok_reason: str, bad_reason: str, blocks: str = "all") -> None:
        _add(gates, name, ok, ok_reason, bad_reason, blocks)

    why = _live.should_disarm(
        today if standing else armed_for,
        today=today,
        now_min=now_min,
        disarm_min=disarm_minute(config),
        disarm_label=str(live.get("disarm_at") or DEFAULT_DISARM_AT),
    )
    if went_live:
        why = "armed while dry-run and live.dry_run is now false: real orders need a fresh arm"
    add("arm.record", why is None, f"armed for {today}" + (" (standing)" if standing else ""), why or "")
    add(
        "arm.disarming",
        not disarming,
        "no disarm under way",
        "disarming: no new buy, and the arm ends once no buy rests at the broker",
        blocks="new_buys",
    )
    add(
        "account.designated",
        bool(designated and str(designated).strip()),
        f"a designated account is set ({mask_account(designated)})",
        f"no designated account: set it with `run.py account --module ladder --login {login} --set <last4>`"
        if login
        else "no designated account: set the suite-wide one with `run.py account --set <last4>` "
        "(ladder reads it through; a ladder-only designation is not wired yet)",
    )
    add(
        "halt.flag",
        not halted,
        "no halt flag",
        "the halt flag is set: no new buy; held lots keep their resting sells",
        blocks="new_buys",
    )
    problem = halt_resting_entries(config)[1]
    add(
        "live.on_halt",
        problem is None,
        f"a halt will {halt_resting_entries(config)[0]} resting buys",
        f"{problem}; no new buy",
        blocks="new_buys",
    )
    add(
        "session.half_day",
        not _early_close(today),
        "an ordinary session",
        "an early-close session: half days are not tradeable, so no new buy; "
        "held lots keep their resting sells",
        blocks="new_buys",
    )
    arm = str(live.get("arm") or "").strip()
    add(
        "live.arm",
        arm in arm_names,
        f"{arm!r} is an enabled paper arm",
        f"live.arm {arm!r} is not an enabled paper arm (have: {', '.join(arm_names) or 'none'})",
    )
    symbols = live.get("symbols")
    listed = [str(s).strip().upper() for s in symbols] if isinstance(symbols, list) else []
    funds = {str(f).upper() for f in fund_names}
    unknown = [s for s in listed if s not in funds]
    if not isinstance(symbols, list) or not listed:
        add("live.symbols", False, "", "live.symbols must be a non-empty list of funds")
    elif unknown:
        add("live.symbols", False, "", f"not in the ladder's fund list: {', '.join(unknown)}")
    else:
        add("live.symbols", True, f"{', '.join(listed)}", "")
    bad = limit_problems(live)
    reach = unreachable_ceiling(live) if not bad else None
    ok_reason = "lot, caps, breaker and hours are valid" + (f"; {reach}" if reach else "")
    add("live.limits", not bad, ok_reason, "; ".join(bad))
    return gates


def login_gates(*, same_account: str | None) -> list[Gate]:
    """The gate only a further real account has: its broker account is no other ladder account's.
    `same_account` is the problem, or None."""
    gates: list[Gate] = []
    _add(gates, "account.own", same_account is None, "no other ladder account trades it", same_account or "")
    return gates


def unmet(gates: list[Gate]) -> list[Gate]:
    return [g for g in gates if not g.ok]


def ready(gates: list[Gate]) -> bool:
    """The loop may act on the account at all: every gate that blocks everything holds. The halt
    flag does not count here."""
    return all(g.ok for g in gates if g.blocks == "all")


def new_buys_allowed(gates: list[Gate]) -> bool:
    return all(g.ok for g in gates)


def config_unmet(config: dict, *, module_enabled: bool) -> list[Gate]:
    """The `CONFIG_GATES` that fail: what `--arm` refuses on."""
    return unmet(config_gates(config, module_enabled=module_enabled))

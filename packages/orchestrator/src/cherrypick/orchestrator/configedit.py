"""File model for the settings surface (`cherrypick settings`): read, edit, and organize the suite's
config files without disturbing what makes them documentation.

The suite's configs carry their docs AS DATA — `_note`/`_comment` string entries and `*_header`
section markers, in a deliberate key order. A load→json.dumps→save round trip would rewrite all of
it, so this module never re-serializes a document to edit it. A field edit locates the exact byte
span of the value at a JSON pointer and splices the new value in place (`splice_value`); everything
else — key order, notes, indentation — is untouched by construction. A raw save writes the client's
text verbatim after validation. `organize` rebuilds a live config in its example file's section
order, re-emitting every value from its original byte span.

Guarded live-trading pointers (`GUARDED`) are refused in BOTH write paths, in either direction —
this surface can never arm or de-risk live trading. Pure file logic only: no HTTP here.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from cherrypick.core import home as _home
from cherrypick.core import jsonio as _jsonio

from . import config as cfgmod
from . import init as initmod

# JSON pointers this surface refuses to write, in either direction (arming AND disarming) — the rule
# stays simple and testable, and the suite's live-arming rituals (per-day /live-flies-start, the
# gate0 attestation, hand-edited enable_live_trading) keep their single deliberate path. Values are
# the hint shown beside the locked field.
GUARDED: dict[str, dict[str, str]] = {
    # The orchestrator holds no live gate, but a retired module's switch here is what lifts "retired,
    # refuses to arm while off" for flies and bwb, so reinstating one is a deliberate hand edit.
    "orchestrator": {
        "/modules/flies/enabled": "flies is retired; reinstating it is a hand edit, never from this surface",
        "/modules/bwb/enabled": "bwb is retired; reinstating it is a hand edit, never from this surface",
    },
    # meic's live block grew an arm selector, a sizing seam and a per-day budget on 2026-10-14/15
    # (the flies/bwb posture). The same lesson as theirs: a surface that cannot arm the loop must not
    # be able to widen it once armed. Timing (entry window, disarm_time) stays editable, as for bwb.
    "meic": {
        "/live/dry_run": "whether MEIC sends real entries — hand-edit deliberately, never from here",
        "/enable_live_trading": "hand-edit after the live-trading plan's gates; never from this surface",
        "/account_deploy_limit_pct": "live risk cap — hand-edit deliberately, not from this surface",
        "/live/symbol": "which underlying trades live money — hand-edit deliberately, never from here",
        "/live/gate0_confirmed": "a human attestation string — write it by hand, with the plan doc open",
        "/live/arm": "which arm trades live money — switching it is a journaled measurement break, by hand",
        "/live/max_open_bp_dollars": "live buying-power cap — hand-edit deliberately, never from here",
        "/live/wing_widths_by_symbol": "live structure size — hand-edit deliberately, never from here",
        "/live/max_structures_per_day": "live entry budget — hand-edit deliberately, never from here",
        "/live/daily_loss_halt_dollars": "live loss halt — hand-edit deliberately, not from this surface",
        "/live/kill": "the frozen kill criteria (B1) — derived, dated and written by hand, never here",
        # The live accounts on other broker logins, WHOLE: each entry is a full live block (its
        # switch, symbol, arm, caps, kill criteria, attestation), so no key in it, and no entry
        # added or removed, is this surface's to write.
        "/live_accounts": "live accounts on other logins — written by hand, with their gates, never here",
        # What a live entry or stop does once armed (#1501). The stop ratio and the delta targets are
        # top-level keys paper reads too, so guarding them makes them hand-edit-only here for paper as
        # well; the Config page offers none of them. Live trades the live arm's registry profile
        # merged onto these, and that profile is guarded on the meic-risk target
        # (`_live_arm_profile_violations`).
        "/stop_trigger_ratio": "when a live side stops — hand-edit deliberately, never from here",
        "/stop_blowout_multiple": "when a live stop is held on a blown-out quote — hand-edit deliberately",
        "/delta_target": "where a live entry's strikes sit — hand-edit deliberately, never from here",
        "/delta_target_vix_low": "where a live entry's strikes sit — hand-edit deliberately, never from here",
        "/delta_target_vix_elevated": "where a live entry's strikes sit — hand-edit deliberately, never here",
        "/delta_target_vix_high": "where a live entry's strikes sit — hand-edit deliberately, never here",
        "/delta_target_vix_crisis": "where a live entry's strikes sit — hand-edit deliberately, never here",
        "/live/on_halt": "what a halt does to a resting entry — hand-edit deliberately, never from here",
        "/live/resting_stop": "a live stop resting at the broker — hand-edit deliberately, never from here",
    },
    # flies carried only the switch, the attestation and the two loss caps until 2026-09-23, while
    # bwb — whose live block is the same shape — guarded its arm selector, its margin cap and its
    # credit floor too. That asymmetry was backwards: the "cannot arm the loop but can widen it once
    # armed" lesson is flies' own, and flies is the module with a live pilot actually running. The
    # four below are the risk and admission rules; timing fields stay editable, as they do for bwb.
    "flies": {
        "/live/enabled": "flies live is armed per-day via /live-flies-start; this flag is a plan-rung step",
        "/live/gate0_confirmed": "a human attestation string — write it by hand, with the plan doc open",
        "/live/arm": "which arm trades live money — switching it is a journaled measurement break, by hand",
        "/live/negative_floor_override": "the credit floor's escape hatch — hand-edit deliberately",
        "/live/max_open_margin_dollars": "live worst-case cap — hand-edit deliberately, never from here",
        "/live/max_structures_per_day": "live entry budget — hand-edit deliberately, never from here",
        "/live/daily_loss_halt_dollars": "live loss halt — hand-edit deliberately, not from this surface",
        "/live/account_deploy_limit_pct": "live risk cap — hand-edit deliberately, not from this surface",
    },
    # ladder's order path ships in dry-run (#1337): live.dry_run is the switch from journaling the
    # orders to sending them. Its limits are guarded as bwb's are, so a surface that cannot arm the
    # loop cannot widen it either.
    "ladder": {
        "/live/dry_run": "whether the ladder sends real orders — hand-edit deliberately, never from here",
        "/live/enabled": "ladder live is armed via /live-ladder-start; this flag is a plan-rung step",
        "/live/arm_persists": "whether an arm stands across days — hand-edit deliberately, never from here",
        "/live/gate0_confirmed": "a human attestation string — write it by hand, with the plan doc open",
        "/live/arm": "which arm trades live — switching it is a journaled live measurement break, by hand",
        "/live/symbols": "which funds trade live money — hand-edit deliberately, never from here",
        "/live/lot_dollars": "live lot size — hand-edit deliberately, never from here",
        "/live/max_open_lots": "live per-fund cap — hand-edit deliberately, never from here",
        "/live/ladders": "each symbol's own live size, depth and switch — hand-edit deliberately, never here",
        "/live/max_open_lots_total": "live total cap — hand-edit deliberately, never from here",
        "/live/correlated_groups": "live correlated-group map — hand-edit deliberately, never from here",
        "/live/max_open_lots_per_group": "live group cap — hand-edit deliberately, never from here",
        "/live/max_open_dollars": "live dollar ceiling — hand-edit deliberately, never from here",
        "/live/drawdown_breaker_frac": "live buy breaker — hand-edit deliberately, never from here",
        "/live/on_halt": "what a halt does to a resting buy — hand-edit deliberately, never from here",
        "/live_accounts": "paper pairs and other real accounts, limits included — written by hand",
        # A live arm that sets none of these trades by them. Its own block is held too, in
        # `_ladder_live_arm_violations`; an arm no live block names stays editable.
        "/defaults/drop": "how far live's buys rest under the close — hand-edit deliberately, never here",
        "/defaults/gain": "the gain live sells at — hand-edit deliberately, never from here",
        "/defaults/min_shares": "the fewest shares live buys in a lot — hand-edit deliberately, never here",
    },
    # earnings' live path ships off and in dry-run. The whole block is guarded: its times decide which
    # paper trades are seen and when an entry stops, so they are live settings here, not schedule.
    "earnings": {
        "/live/enabled": "live master switch — hand-edit deliberately, never from here",
        "/live/arm_persists": "whether an arm stands across days — hand-edit deliberately, never from here",
        "/live/gate0_confirmed": "a human attestation string — write it by hand, with the checklist open",
        "/live/dry_run": "whether earnings sends real orders — hand-edit deliberately, never from here",
        "/live/validate_dry_run": "whether the broker checks each dry-run order — hand-edit deliberately",
        "/live/max_trade_dollars": "live worst case per trade — hand-edit deliberately, never from here",
        "/live/max_total_dollars": "live worst case in all — hand-edit deliberately, never from here",
        "/live/max_positions": "live position cap — hand-edit deliberately, never from here",
        "/live/floor_share": "the lowest credit a live entry takes — hand-edit deliberately, never here",
        "/live/kill": "the kill criteria — dated and written by hand, never here",
        "/live/on_halt": "what a halt does to a resting entry — hand-edit deliberately, never from here",
        "/live/select_at": "when live picks from the paper scan — hand-edit deliberately, never from here",
        "/live/entry_cutoff": "when live entries stop — hand-edit deliberately, never from here",
        "/live/disarm_at": "when the arm ends for the day — hand-edit deliberately, never from here",
    },
    "bwb": {
        "/live/enabled": "bwb live is armed per-day via /live-bwb-start; this flag is a plan-rung step",
        "/live/gate0_confirmed": "a human attestation string — write it by hand, with the plan doc open",
        "/live/arm": "which book trades live — switching it is a journaled live measurement break, by hand",
        "/live/min_net_credit_dollars": "the live credit floor's net component — hand-edit deliberately",
        "/live/max_open_margin_dollars": "live worst-case cap — hand-edit deliberately, never from here",
        "/live/max_open_margin_per_expiration_dollars": "live per-Friday cap — hand-edit deliberately",
        "/live/mark_drawdown_halt_dollars": "live entry breaker — hand-edit deliberately, never from here",
        "/live/vix9d_vix_max": "live term-structure entry gate — a journaled live break, by hand",
        "/live/daily_loss_halt_dollars": "live loss halt — hand-edit deliberately, not from this surface",
        "/live/kill": "the frozen kill criteria (B1) — derived, dated and written by hand, never here",
        "/live/account_deploy_limit_pct": "live risk cap — hand-edit deliberately, not from this surface",
    },
}

# The fields the console's save may write on a target held to an allow-list (#1501): exactly what the
# Config page offers (`packages/console/web/src/pages/Config/fieldMeta.ts`; a test holds the two to each
# other). `*` is one path segment. Anything else on the target is refused by `configcli`'s save, so a
# crafted request cannot reach the supervisor's argv, paths or jobs. The settings tool's own editor
# (`settings_serve`, a person at the keyboard) is not held to it. Targets not named here keep `GUARDED`.
EDITABLE: dict[str, tuple[str, ...]] = {
    "orchestrator": (
        "/modules/*/enabled",
        "/broker/logins/*/alerts",
        "/broker/logins/*/label",
        "/broker/logins/*/manage",
        "/config_backup/enabled",
        "/config_backup/interval_minutes",
        "/config_backup/push",
        "/console/dev_backoff_seconds",
        "/manage/at",
        "/manage/enabled",
        "/manage/notify",
        "/notify/channels",
        "/notify/trade_channels",
        "/notify/trade_summary/mode",
        "/reconcile/schedule/enabled",
        "/review/narrative",
        "/streamer/instances",
        "/trade_notify/interval_seconds",
        "/watchdog/interval_minutes",
        "/watchdog/renotify_minutes",
    ),
}


def editable(target_id: str, pointer: str) -> bool:
    """Whether the console's save may write `pointer` on `target_id`: always for a target with no
    allow-list, else only a pointer one of its `EDITABLE` patterns matches segment for segment."""
    patterns = EDITABLE.get(target_id)
    if patterns is None:
        return True
    try:
        want = _pointer_tokens(pointer)
    except ValueError:
        return False
    for pattern in patterns:
        have = _pointer_tokens(pattern)
        if len(have) == len(want) and all(h in ("*", w) for h, w in zip(have, want, strict=True)):
            return True
    return False


def editable_value(target_id: str, value: Any) -> bool:
    """Whether `value` has a shape the page's fields take on an allow-listed target: a scalar or a list
    of strings (the Config page's booleans, numbers, strings, times, enums and string lists). An
    allowed pointer must not carry an object, or a crafted save could write any structure under it."""
    if target_id not in EDITABLE:
        return True
    if value is None or isinstance(value, (str, int, float, bool)):
        return True
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def module_switch_refusal(cfg: dict[str, Any], target_id: str, old_doc: Any, new_doc: Any) -> dict | None:
    """A refusal when this write switches `modules.meic.enabled` off while one of MEIC's live accounts
    is not flat and settled (#1501, `livearm.module_off_refusal`), else None. Every write path runs it
    (`apply_field_edit`, `apply_raw_save`, so the console's save and the settings tool alike), and it
    reads the documents, not the edit, so any spelling of the change is caught. Only MEIC: the ladder's
    status does not say whether it holds lots, the same limit `livearm` states.

    Asks the module's status, a subprocess, only when the switch actually goes from on to off. No race
    with a new position: the refusal holds unless every MEIC live account is unarmed, and an unarmed
    MEIC loop opens nothing."""
    if target_id != "orchestrator":
        return None
    was = _at(old_doc, ["modules", "meic", "enabled"])
    now = _at(new_doc, ["modules", "meic", "enabled"])
    if was is not True or now is True:
        return None
    from . import livearm  # livearm imports this module; asked lazily, only for this one change

    refused = livearm.module_off_refusal(cfg)
    return None if refused is None else {**refused, "pointer": livearm.MODULE_SWITCH}


# Keys whose change breaks an orchestrator coupling if done silently (docs/configuration-and-storage.md):
# a module's paper_db + trade_schema pair, and keyring_service + account designation. Any edit touching
# one of these returns a warning; the save still proceeds.
COUPLED: tuple[str, ...] = ("paper_db", "trade_schema", "keyring_service")

# The module packages whose home config files this surface edits (~/.cherrypick/config/<pkg>.json).
_MODULE_TARGETS: tuple[str, ...] = (
    "bwb",
    "calendars",
    "contango",
    "curve",
    "earnings",
    "automations",
    "flies",
    "gex",
    "ladder",
    "manage",
    "meic",
    "pmcc",
    "streamer",
    "weeklyput",
)

# Each target's shipped example (manage's is its defaults file), relative to the orchestrator checkout
# (cfgmod.ROOT). Used by `organize` as the canonical section order. A module's configured `path` wins
# when present.
_EXAMPLE_REL: dict[str, str] = {
    "orchestrator": "config.example.json",
    "bwb": "../bwb/config.example.json",
    "calendars": "../calendars/config.example.json",
    "contango": "../contango/config.example.json",
    "curve": "../curve/config.example.json",
    "earnings": "../earnings/config/config.example.json",
    "automations": "../automations/config.example.json",
    "flies": "../flies/config.example.json",
    "gex": "../gex/config.example.json",
    "ladder": "../ladder/config.example.json",
    "manage": "../manage/src/cherrypick/manage/rules.default.json",
    "meic": "../meic/config.example.json",
    "meic-risk": "../meic/config.risk.example.json",
    "pmcc": "../pmcc/config.example.json",
    "streamer": "../streamer/config.example.json",
    "weeklyput": "../weeklyput/config.example.json",
}


# ---------------------------------------------------------------------------
# JSON pointer + byte-span walker
# ---------------------------------------------------------------------------


def _pointer_tokens(pointer: str) -> list[str]:
    """RFC 6901 pointer → reference tokens. '/live/enabled' → ['live', 'enabled']; '' is the whole
    document (a top-level key is inserted at it)."""
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise ValueError(f"JSON pointer must start with '/': {pointer!r}")
    return [tok.replace("~1", "/").replace("~0", "~") for tok in pointer[1:].split("/")]


def _ws(t: str, i: int) -> int:
    while i < len(t) and t[i] in " \t\r\n":
        i += 1
    return i


def _string_end(t: str, i: int) -> int:
    """t[i] is an opening quote; return the index just past the closing quote."""
    i += 1
    while i < len(t):
        c = t[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            return i + 1
        i += 1
    raise ValueError("unterminated string in JSON text")


def _value_end(t: str, i: int) -> int:
    """t[i] is the first character of a JSON value; return the index just past it."""
    c = t[i]
    if c == '"':
        return _string_end(t, i)
    if c in "{[":
        close = "}" if c == "{" else "]"
        opener = c
        depth = 0
        while i < len(t):
            c = t[i]
            if c == '"':
                i = _string_end(t, i)
                continue
            if c == opener:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        raise ValueError("unterminated container in JSON text")
    j = i
    while j < len(t) and t[j] not in ",}] \t\r\n":
        j += 1
    return j


def _locate(t: str, i: int, tokens: list[str], pointer: str) -> tuple[int, int]:
    i = _ws(t, i)
    if not tokens:
        return i, _value_end(t, i)
    tok, rest = tokens[0], tokens[1:]
    c = t[i]
    if c == "{":
        i = _ws(t, i + 1)
        while t[i] != "}":
            key_end = _string_end(t, i)
            key = json.loads(t[i:key_end])
            i = _ws(t, key_end)
            if t[i] != ":":
                raise ValueError("expected ':' in object")
            i = _ws(t, i + 1)
            if key == tok:
                return _locate(t, i, rest, pointer)
            i = _ws(t, _value_end(t, i))
            if t[i] == ",":
                i = _ws(t, i + 1)
        raise KeyError(f"pointer not found: {pointer}")
    if c == "[":
        try:
            want = int(tok)
        except ValueError as exc:
            raise KeyError(f"pointer not found: {pointer}") from exc
        i = _ws(t, i + 1)
        n = 0
        while t[i] != "]":
            if n == want:
                return _locate(t, i, rest, pointer)
            i = _ws(t, _value_end(t, i))
            if t[i] == ",":
                i = _ws(t, i + 1)
            n += 1
        raise KeyError(f"pointer not found: {pointer}")
    raise KeyError(f"pointer not found: {pointer}")


def locate_value(text: str, pointer: str) -> tuple[int, int]:
    """The (start, end) byte span of the value at `pointer` in `text`. Raises KeyError when absent."""
    return _locate(text, 0, _pointer_tokens(pointer), pointer)


def splice_value(text: str, pointer: str, new_value: Any) -> str:
    """Replace the value at `pointer` with the JSON encoding of `new_value`, touching nothing else."""
    start, end = locate_value(text, pointer)
    return text[:start] + json.dumps(new_value, ensure_ascii=False) + text[end:]


def insert_key(text: str, pointer: str, key: str, value: Any) -> str:
    """Add `key` to the object at `pointer` as its last entry, touching nothing else: the new entry takes
    the indentation of the object's first entry and the file's line ending. Raises KeyError when the
    pointer is absent, ValueError when it is not an object or already holds `key`."""
    start, end = locate_value(text, pointer)
    if text[start] != "{":
        raise ValueError(f"{pointer} is not an object")
    if key in json.loads(text[start:end]):
        raise ValueError(f"{pointer} already holds {key!r}")
    encoded = json.dumps(key, ensure_ascii=False) + ": " + json.dumps(value, ensure_ascii=False)
    last = end - 2  # the character before the closing brace
    while last > start and text[last].isspace():
        last -= 1
    if last == start:  # an empty object
        return text[: start + 1] + encoded + text[last + 1 :]
    first = _ws(text, start + 1)
    gap = text[start + 1 : first]
    newline = "\r\n" if "\r\n" in text else "\n"
    sep = newline + gap.rsplit("\n", 1)[-1] if "\n" in gap else " "
    return text[: last + 1] + "," + sep + encoded + text[last + 1 :]


def splice_or_add(cfg: dict[str, Any], target_id: str, text: str, pointer: str, value: Any) -> str:
    """`splice_value`, except that a pointer naming one top-level key the target's shipped example has and
    this copy lacks (a block added since the copy was written, such as manage's `trades`) is added as the
    object's last entry, nothing else moving. Any other absent pointer raises KeyError as `splice_value`
    does: a key the example does not have (config the module never reads), or one inside an absent block."""
    try:
        return splice_value(text, pointer, value)
    except KeyError:
        tokens = _pointer_tokens(pointer)
        example = _example_path(cfg, target_id)
        if len(tokens) != 1 or example is None or not example.exists():
            raise
        try:
            keys = {e["key"] for e in top_level_entries(example.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            raise KeyError(f"pointer not found: {pointer}") from None
        if tokens[0] not in keys:
            raise
        return insert_key(text, "", tokens[0], value)


def top_level_entries(text: str) -> list[dict[str, Any]]:
    """The top-level object's entries in file order: [{key, key_text, value_text}]. Spans come from the
    original text, so a value's own formatting (multi-line objects, spacing) survives re-emission."""
    i = _ws(text, 0)
    if i >= len(text) or text[i] != "{":
        raise ValueError("config root is not a JSON object")
    entries: list[dict[str, Any]] = []
    i = _ws(text, i + 1)
    while text[i] != "}":
        key_start = i
        key_end = _string_end(text, i)
        key = json.loads(text[key_start:key_end])
        i = _ws(text, key_end)
        if text[i] != ":":
            raise ValueError("expected ':' in object")
        v_start = _ws(text, i + 1)
        v_end = _value_end(text, v_start)
        entries.append({"key": key, "key_text": text[key_start:key_end], "value_text": text[v_start:v_end]})
        i = _ws(text, v_end)
        if text[i] == ",":
            i = _ws(text, i + 1)
    return entries


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------


def _target_path(cfg: dict[str, Any], target_id: str) -> Path:
    if target_id == "orchestrator":
        return cfgmod.effective_config_path()
    if target_id == "meic-risk":
        # MEIC's arm registry is machine config (~/.cherrypick/config/meic.risk.json); the package
        # ships only config.risk.example.json. Absent until a person creates it from the example.
        if not (cfg.get("modules") or {}).get("meic"):
            raise KeyError("meic is not configured; no arm registry target")
        return _home.config_path("meic.risk")
    if target_id in _MODULE_TARGETS:
        return _home.config_path(target_id)
    raise KeyError(f"unknown config target: {target_id}")


def _example_path(cfg: dict[str, Any], target_id: str) -> Path | None:
    rel = _EXAMPLE_REL.get(target_id)
    if rel is None:
        return None
    mcfg = (cfg.get("modules") or {}).get(target_id)
    if mcfg and mcfg.get("path"):
        candidate = cfgmod.module_root(mcfg, target_id) / Path(rel).name
        if target_id == "earnings":
            candidate = cfgmod.module_root(mcfg, target_id) / "config" / Path(rel).name
        if candidate.exists():
            return candidate
    # manage (no `modules` entry of its own) and any module with no path: the example sits beside the
    # code, so the checkout comes first. ROOT is the home under CHERRYPICK_HOME, where nothing ships, and
    # its `..` is a sibling of the home, so it is only a last resort.
    for anchor in (cfgmod.CHECKOUT_ROOT, cfgmod.ROOT):
        if anchor is not None and (anchor / rel).resolve().exists():
            return (anchor / rel).resolve()
    return (cfgmod.ROOT / rel).resolve()


def targets(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Every editable config target, present or not (a missing module config renders as 'not present',
    it is created by that module's own init — never scaffolded from here)."""
    ids = ["orchestrator", *_MODULE_TARGETS]
    if (cfg.get("modules") or {}).get("meic"):
        ids.append("meic-risk")
    out = []
    for tid in ids:
        path = _target_path(cfg, tid)
        out.append(
            {
                "id": tid,
                "title": "suite (orchestrator)" if tid == "orchestrator" else tid,
                "portable": cfgmod.portable_path(path),
                "exists": path.exists(),
                "mtime": path.stat().st_mtime_ns if path.exists() else None,
            }
        )
    return out


def load(cfg: dict[str, Any], target_id: str) -> dict[str, Any]:
    """Read one target: its text, parsed doc, validation issues, guarded pointers, and mtime."""
    path = _target_path(cfg, target_id)
    if not path.exists():
        return {"id": target_id, "exists": False, "portable": cfgmod.portable_path(path)}
    text = path.read_text(encoding="utf-8")
    doc = json.loads(text)
    return {
        "id": target_id,
        "exists": True,
        "portable": cfgmod.portable_path(path),
        "text": text,
        "doc": doc,
        "issues": validate(cfg, target_id, doc),
        "guarded": [{"pointer": ptr, "hint": hint} for ptr, hint in GUARDED.get(target_id, {}).items()],
        "mtime": path.stat().st_mtime_ns,
    }


# ---------------------------------------------------------------------------
# Validation + guards
# ---------------------------------------------------------------------------


def validate(cfg: dict[str, Any], target_id: str, doc: Any) -> list[tuple[str, str]]:
    """Pre-write validation for a parsed document. The orchestrator config gets the full structural
    check (`init.validate_config`); module configs get the root-shape check only — their loaders are
    plain json.loads and their schemas live in the modules, which this package never imports."""
    if not isinstance(doc, dict):
        return [("error", "config root must be a JSON object")]
    if target_id == "orchestrator":
        return initmod.validate_config(doc)
    return []


def _at(doc: Any, tokens: list[str]) -> Any:
    """The value at a pointer path in a parsed doc, or a sentinel when the path is absent."""
    cur = doc
    for tok in tokens:
        if isinstance(cur, dict) and tok in cur:
            cur = cur[tok]
        elif isinstance(cur, list):
            try:
                cur = cur[int(tok)]
            except (ValueError, IndexError):
                return _MISSING
        else:
            return _MISSING
    return cur


_MISSING = object()


def guard_violations(target_id: str, old_doc: Any, new_doc: Any) -> list[str]:
    """Guarded pointers whose value differs between the old and new documents (including appearing or
    disappearing). Non-empty means the save must be refused."""
    out = [
        ptr
        for ptr in GUARDED.get(target_id, {})
        if _at(old_doc, _pointer_tokens(ptr)) != _at(new_doc, _pointer_tokens(ptr))
    ]
    if target_id == "meic-risk":
        out += _live_arm_profile_violations(old_doc, new_doc)
    if target_id == "ladder":
        out += _ladder_live_arm_violations(old_doc, new_doc)
    return out


def _ladder_live_arm_violations(old_doc: Any, new_doc: Any) -> list[str]:
    """The block of an arm one of the ladder's live blocks names, in either document, changed. Live takes its
    entry, target, drop and gain from that arm, and stops trading while the arm is off, so `enabled` is held
    with the rest. Held too as the ladder reads it: the first spelling a file has hides the others.
    The buy and sell rules in `defaults` are held here too, since the example leaves them to each arm: a live
    arm with neither takes them from there."""
    names: set[str] = set()
    for doc in (old_doc, new_doc):
        further = _at(doc, ["live_accounts"])
        blocks = [_at(doc, ["live"]), *(further.values() if isinstance(further, dict) else [])]
        names |= {str(b.get("arm") or "").strip() for b in blocks if isinstance(b, dict)}
    was, now = (
        next((k for k in _REGISTRY_KEYS if _at(d, [k]) is not _MISSING), "arms") for d in (old_doc, new_doc)
    )
    shared = (["defaults", key] for key in ("entry", "target"))
    return [f"/{'/'.join(at)}" for at in shared if _at(old_doc, at) != _at(new_doc, at)] + [
        f"/{key}/{arm}"
        for key in _REGISTRY_KEYS
        for arm in sorted(names - {""})
        if _at(old_doc, [key, arm]) != _at(new_doc, [key, arm])
        or (key == now and _at(old_doc, [was, arm]) != _at(new_doc, [now, arm]))
    ]


# An arm registry spells its arms under any of these (older files say profiles or books).
_REGISTRY_KEYS = ("arms", "profiles", "books")


def _live_arm_names() -> list[str] | None:
    """The registry arms MEIC's live loops trade: `live.arm`, and each other login's
    `live_accounts.<login>.arm`, from MEIC's own config. None when it cannot be read."""
    try:
        doc = json.loads(_home.config_path("meic").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    arms = [str((doc.get("live") or {}).get("arm") or "").strip()]
    for block in (doc.get("live_accounts") or {}).values():
        if isinstance(block, dict):
            arms.append(str(block.get("arm") or "").strip())
    return sorted({a for a in arms if a})


def _live_arm_profile_violations(old_doc: Any, new_doc: Any) -> list[str]:
    """A live arm's registry profile changed, `enabled` aside (#1501). Live trades that profile merged
    onto MEIC's top level (`meic.paper._live_resolution`), so its stop ratio, deltas and every other
    key are live settings; `enabled` is paper's switch for the arm, and live does not read it. When
    MEIC's config cannot be read, which arm is live is unknown, so every profile is held."""
    names = _live_arm_names()

    def body(doc: Any, key: str, arm: str) -> Any:
        found = _at(doc, [key, arm])
        return {k: v for k, v in found.items() if k != "enabled"} if isinstance(found, dict) else found

    out = []
    for key in _REGISTRY_KEYS:
        arms = names
        if arms is None:
            old_arms, new_arms = _at(old_doc, [key]), _at(new_doc, [key])
            arms = sorted(
                {
                    *(old_arms if isinstance(old_arms, dict) else {}),
                    *(new_arms if isinstance(new_arms, dict) else {}),
                }
            )
        out += [f"/{key}/{arm}" for arm in arms if body(old_doc, key, arm) != body(new_doc, key, arm)]
    return out


def coupled_warnings(old_doc: Any, new_doc: Any) -> list[tuple[str, str]]:
    """Warn when any COUPLED key's value changed anywhere in the document — these pairs (paper_db +
    trade_schema, keyring_service + account designation) break orchestrator couplings if changed
    silently (docs/configuration-and-storage.md)."""

    def collect(doc: Any, path: str, out: dict[str, Any]) -> None:
        if isinstance(doc, dict):
            for k, v in doc.items():
                p = f"{path}/{k}"
                if k in COUPLED:
                    out[p] = v
                collect(v, p, out)
        elif isinstance(doc, list):
            for n, v in enumerate(doc):
                collect(v, f"{path}/{n}", out)

    old: dict[str, Any] = {}
    new: dict[str, Any] = {}
    collect(old_doc, "", old)
    collect(new_doc, "", new)
    changed = sorted(p for p in set(old) | set(new) if old.get(p, _MISSING) != new.get(p, _MISSING))
    return [
        (
            "warn",
            f"{p} changed — this key is coupled to the orchestrator's read side "
            "(see docs/configuration-and-storage.md, 'don't change silently')",
        )
        for p in changed
    ]


# ---------------------------------------------------------------------------
# Write path
# ---------------------------------------------------------------------------


def module_load_refusal(cfg: dict[str, Any], target_id: str, new_text: str) -> dict[str, Any] | None:
    """A refusal when the module that reads this target would refuse the candidate text, else None.

    The automations loop loads its config on every tick and does not start when it will not load, so a
    save that would stop it is refused here, before the backup and the write, with the module's own
    message (`cli check --stdin`: the loop's own load, writing nothing). The candidate is what is
    checked, so a save that fixes a broken file passes. Fails closed for a configured module the check
    cannot reach; a suite without the module has no loop to stop and is not asked. Every write path
    reaches this (`apply_field_edit`, `apply_raw_save`, so the Config page, the settings tool and the
    Groups, Builder and retire saves alike)."""
    if target_id != "automations" or "automations" not in (cfg.get("modules") or {}):
        return None
    from . import automationedit

    answer = automationedit.run_candidate_check(cfg, new_text)
    if not answer:
        return {
            "ok": False,
            "code": "unavailable",
            "error": "the automations module could not be asked about this config (is it installed?)",
        }
    if answer.get("ok") is True:
        return None
    return {
        "ok": False,
        "code": "invalid",
        "error": f"the automations loop would refuse this config: {answer.get('error') or 'no reason given'}",
    }


def backup_dir() -> Path:
    return _home.state_dir() / "config-backups"


def backup_and_write(path: Path, new_text: str, target_id: str) -> dict[str, Any]:
    """Back the current file up (timestamped, under state/config-backups) then write atomically:
    tmp in the same directory + os.replace (`jsonio.write_text_atomic`)."""
    bdir = backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = bdir / f"{target_id}.{stamp}.json"
    n = 1
    while backup.exists():
        backup = bdir / f"{target_id}.{stamp}-{n}.json"
        n += 1
    shutil.copy2(path, backup)
    _jsonio.write_text_atomic(path, new_text)
    return {"backup": cfgmod.portable_path(backup), "path": cfgmod.portable_path(path)}


def apply_field_edit(
    cfg: dict[str, Any], target_id: str, pointer: str, value: Any, *, force: bool = False
) -> dict[str, Any]:
    """The field-edit write path: splice one value in place, validate the result, refuse guarded
    pointers, warn on type changes (unless `force`) and coupled keys, then backup + write."""
    if pointer in GUARDED.get(target_id, {}):
        return {"ok": False, "error": f"{pointer} is guarded — {GUARDED[target_id][pointer]}"}
    path = _target_path(cfg, target_id)
    if not path.exists():
        return {"ok": False, "error": f"target '{target_id}' has no config file yet"}
    text = path.read_text(encoding="utf-8")
    old_doc = json.loads(text)
    try:
        old_value = _at(old_doc, _pointer_tokens(pointer))
        new_text = splice_value(text, pointer, value)
    except KeyError as exc:
        return {"ok": False, "error": str(exc)}
    new_doc = json.loads(new_text)

    violations = guard_violations(target_id, old_doc, new_doc)
    if violations:
        return {"ok": False, "error": f"guarded pointer(s) changed: {violations}"}
    refused = module_switch_refusal(cfg, target_id, old_doc, new_doc)
    if refused is not None:
        return refused

    issues = validate(cfg, target_id, new_doc)
    if old_value is not _MISSING and old_value is not None and value is not None:
        if type(old_value) is not type(value) and not (
            isinstance(old_value, (int, float)) and isinstance(value, (int, float))
        ):
            issues = issues + [
                ("warn", f"{pointer}: type changes {type(old_value).__name__} -> {type(value).__name__}")
            ]
            if not force:
                return {"ok": False, "issues": issues, "error": "type change — resend with force to apply"}
    issues = issues + coupled_warnings(old_doc, new_doc)
    errors = [msg for lvl, msg in issues if lvl == "error"]
    if errors:
        return {"ok": False, "issues": issues, "error": "; ".join(errors)}
    refused = module_load_refusal(cfg, target_id, new_text)
    if refused is not None:
        return refused

    written = backup_and_write(path, new_text, target_id)
    return {"ok": True, "issues": issues, **written, "mtime": path.stat().st_mtime_ns}


# How far a client's copy of a file's mtime may sit from the file's own and still be the same version.
# The mtime is in nanoseconds (about 1.8e18 today), past the 2**53 a browser holds exactly: the
# console's copy comes back rounded by up to 128 ns, so an exact comparison refused every Save from
# the Config page as "changed on disk". A real edit lands far more than a microsecond later.
MTIME_TOLERANCE_NS = 1_000


def same_mtime(actual_ns: int, expected: int | float) -> bool:
    """Whether a client's mtime (possibly rounded through a JavaScript number) names this version."""
    return abs(int(actual_ns) - int(expected)) <= MTIME_TOLERANCE_NS


def apply_raw_save(
    cfg: dict[str, Any], target_id: str, new_text: str, expected_mtime: int | None = None
) -> dict[str, Any]:
    """The raw-save write path: write the client's text verbatim after it parses, validates, changes
    no guarded pointer, and the file has not changed on disk since the client loaded it."""
    path = _target_path(cfg, target_id)
    if not path.exists():
        return {"ok": False, "error": f"target '{target_id}' has no config file yet"}
    if expected_mtime is not None and not same_mtime(path.stat().st_mtime_ns, expected_mtime):
        return {"ok": False, "error": "changed on disk — reload before saving"}
    try:
        new_doc = json.loads(new_text)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"not valid JSON: {exc}"}
    old_doc = json.loads(path.read_text(encoding="utf-8"))

    violations = guard_violations(target_id, old_doc, new_doc)
    if violations:
        return {"ok": False, "error": f"guarded pointer(s) changed: {violations}"}
    refused = module_switch_refusal(cfg, target_id, old_doc, new_doc)
    if refused is not None:
        return refused

    issues = validate(cfg, target_id, new_doc) + coupled_warnings(old_doc, new_doc)
    errors = [msg for lvl, msg in issues if lvl == "error"]
    if errors:
        return {"ok": False, "issues": issues, "error": "; ".join(errors)}

    if new_text == path.read_text(encoding="utf-8"):
        return {"ok": True, "issues": issues, "unchanged": True, "mtime": path.stat().st_mtime_ns}
    refused = module_load_refusal(cfg, target_id, new_text)
    if refused is not None:
        return refused
    written = backup_and_write(path, new_text, target_id)
    return {"ok": True, "issues": issues, **written, "mtime": path.stat().st_mtime_ns}


# ---------------------------------------------------------------------------
# Organize: section order from the example file
# ---------------------------------------------------------------------------


def organize_text(live_text: str, example_text: str) -> str:
    """Rebuild a live config's top level in its example's key order, inserting the example's
    `*_header` section markers. Every live value is re-emitted from its original byte span, so no
    value or note changes; live-only keys (absent from the example) are appended at the end in their
    original order. Nested objects are never reordered. Idempotent."""
    live = top_level_entries(live_text)
    example = top_level_entries(example_text)
    live_by_key = {e["key"]: e for e in live}
    used: set[str] = set()
    parts: list[str] = []
    for ex in example:
        key = ex["key"]
        if key in live_by_key:
            entry = live_by_key[key]
            parts.append(f"  {entry['key_text']}: {entry['value_text']}")
            used.add(key)
        elif key.endswith("_header"):
            # Only headers are imported from the example — anything else absent from the live file
            # stays absent (adding config keys would change what the module reads).
            parts.append(f"  {ex['key_text']}: {ex['value_text']}")
    for entry in live:
        if entry["key"] not in used:
            parts.append(f"  {entry['key_text']}: {entry['value_text']}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def organize(cfg: dict[str, Any], target_id: str, *, apply: bool = False) -> dict[str, Any]:
    """Reorder a live config into its example's section order (dry-run by default). With `apply`,
    the result goes through the same guard/validate/backup/atomic-write path as a raw save."""
    path = _target_path(cfg, target_id)
    if not path.exists():
        return {"ok": False, "error": f"target '{target_id}' has no config file yet"}
    example = _example_path(cfg, target_id)
    if example is None or not example.exists():
        return {"ok": False, "error": f"target '{target_id}' has no example file to organize against"}
    live_text = path.read_text(encoding="utf-8")
    new_text = organize_text(live_text, example.read_text(encoding="utf-8"))
    old_doc, new_doc = json.loads(live_text), json.loads(new_text)
    added = set(new_doc) - set(old_doc)
    kept = {k: v for k, v in new_doc.items() if k in old_doc}
    if kept != old_doc or any(not k.endswith("_header") for k in added):
        return {"ok": False, "error": "organize would change the parsed document — refusing"}
    if not apply:
        return {"ok": True, "changed": new_text != live_text, "text": new_text}
    if new_text == live_text:
        return {"ok": True, "changed": False, "mtime": path.stat().st_mtime_ns}
    result = apply_raw_save(cfg, target_id, new_text)
    result["changed"] = True
    return result

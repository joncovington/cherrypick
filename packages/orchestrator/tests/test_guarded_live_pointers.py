"""Every module with a live gate must have that gate in `configedit.GUARDED`.

This was prose in four CLAUDE.md files, each stating some of the list. Prose cannot fail: a new
module could ship a `live.enabled` and the settings surface would happily write it, while every
instruction file still claimed the surface "can never arm live trading". The invariant is the same
one the docs assert -- it is just enforced here instead of promised there.

Deliberately driven off each module's own config EXAMPLE rather than a hand-kept list, so a module
that adds a live gate is covered the moment it declares one.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from cherrypick.core.config import ARM_REGISTRY_KEYS

from cherrypick.orchestrator.configedit import GUARDED

REPO = Path(__file__).resolve().parents[3]

# Every package's config example, found rather than listed (2026-09-18): the hand-kept dict this
# replaced named five modules while bwb and curve had each declared a `live.enabled` placeholder
# that nothing guarded -- the exact gap a guard driven off what the system declares cannot have.
# The orchestrator is excluded: it places no order and has no live gate of its own.
_EXCLUDED = {"orchestrator"}


def _discover_module_configs() -> dict[str, str]:
    found: dict[str, str] = {}
    for rel in ("config.example.json", "config/config.example.json"):
        for path in sorted((REPO / "packages").glob(f"*/{rel}")):
            module = path.relative_to(REPO / "packages").parts[0]
            if module in _EXCLUDED:
                continue
            found.setdefault(module, str(path.relative_to(REPO)).replace("\\", "/"))
    return found


MODULE_CONFIGS = _discover_module_configs()


def _live_pointers(doc: dict) -> set[str]:
    """The JSON pointers in `doc` that arm or de-risk live trading."""
    found: set[str] = set()
    if "enable_live_trading" in doc:
        found.add("/enable_live_trading")
    live = doc.get("live")
    if isinstance(live, dict) and "enabled" in live:
        found.add("/live/enabled")
    return found


@pytest.mark.parametrize("module, rel", sorted(MODULE_CONFIGS.items()))
def test_every_declared_live_gate_is_guarded(module: str, rel: str):
    path = REPO / rel
    assert path.exists(), f"{module}: {rel} is missing — update MODULE_CONFIGS"
    doc = json.loads(path.read_text(encoding="utf-8"))

    declared = _live_pointers(doc)
    if not declared:
        pytest.skip(f"{module} declares no live gate")

    guarded = set(GUARDED.get(module, {}))
    missing = declared - guarded
    assert not missing, (
        f"{module} declares {sorted(missing)} but configedit.GUARDED does not refuse it — "
        "the settings surface could arm or de-risk live trading for this module"
    )


def test_guarded_names_only_modules_that_exist():
    """A stale entry is harmless but misleading: it reads as a protection that guards nothing."""
    unknown = set(GUARDED) - set(MODULE_CONFIGS) - _EXCLUDED
    assert not unknown, f"GUARDED names modules with no config here: {sorted(unknown)}"


_MISSING = object()


def _resolve(doc: dict, pointer: str):
    """The value at a JSON Pointer, or `_MISSING`. Mirrors what `splice_value` will walk."""
    node = doc
    for raw in pointer.lstrip("/").split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or key not in node:
            return _MISSING
        node = node[key]
    return node


@pytest.mark.parametrize("module", sorted(GUARDED))
def test_every_guarded_pointer_still_names_a_real_key(module: str):
    """The other direction, and the one that was missing.

    Every test above asks "is each declared gate guarded?" — `declared ⊆ guarded`. None asks
    whether a guarded pointer still points at anything. That gap matters because `_op_save`
    (configcli) refuses an edit by MATCHING ITS POINTER STRING against this table and nothing
    else: there is no server-side allow-list, and `fieldMeta.ts` is the browser's form
    definition, not a gate. So a key renamed in a module's config while its GUARDED entry kept
    the old spelling would leave every assertion in this file passing, and the settings surface
    free to write a live-trading field it is specifically designed to refuse.

    Verified to fail by renaming `/live/arm` to `/live/book` in bwb's config example: this test
    went red naming the pointer, and every other test in the file stayed green.
    """
    rel = MODULE_CONFIGS.get(module) or (
        "packages/orchestrator/config.example.json" if module == "orchestrator" else None
    )
    assert rel is not None, f"{module} is guarded but has no config example"
    doc = json.loads((REPO / rel).read_text(encoding="utf-8"))

    stale = [ptr for ptr in GUARDED[module] if _resolve(doc, ptr) is _MISSING]
    assert not stale, (
        f"{module}: {sorted(stale)} named in configedit.GUARDED but absent from {rel} — "
        "a guard that matches no key refuses nothing, and the settings surface can write it"
    )


def test_flies_guards_the_rules_that_widen_a_live_pilot():
    """flies has a live pilot running; bwb, which does not, guarded strictly more than it did.

    The arm selector decides which arm trades real money. The floor override is the escape hatch
    from the credit floor the whole module is built around. The margin cap and the per-day entry
    budget bound what a bad session costs. None of these can arm the loop — and all of them widen
    it once armed, which is the failure mode the bwb entry's own docstring names.
    """
    assert {
        "/live/arm",
        "/live/negative_floor_override",
        "/live/max_open_margin_dollars",
        "/live/max_structures_per_day",
    } <= set(GUARDED["flies"])


def test_flies_keeps_its_extra_live_pointers_guarded():
    """flies carries more than the on/off switch, and all of it must stay unreachable.

    gate0_confirmed is an attestation that a quantitative gate was passed; the loss and deploy
    limits bound what a live pilot can lose. Guarding `enabled` alone would leave a surface that
    cannot arm the loop but can widen it once armed.
    """
    assert {
        "/live/enabled",
        "/live/gate0_confirmed",
        "/live/daily_loss_halt_dollars",
        "/live/account_deploy_limit_pct",
    } <= set(GUARDED["flies"])


def test_meic_deploy_limit_is_guarded_with_its_switch():
    assert {"/enable_live_trading", "/account_deploy_limit_pct"} <= set(GUARDED["meic"])


def test_meic_guards_the_rules_that_widen_its_live_loop():
    """2026-10-15: meic's live block gained an arm selector, a buying-power cap, a width list and a
    per-day budget. Each can widen an armed loop, so each is the flies/bwb lesson again."""
    assert {
        "/live/symbol",
        "/live/gate0_confirmed",
        "/live/arm",
        "/live/max_open_bp_dollars",
        "/live/wing_widths_by_symbol",
        "/live/max_structures_per_day",
        "/live/daily_loss_halt_dollars",
    } <= set(GUARDED["meic"])


def test_meic_live_accounts_are_guarded_whole():
    """A live account on another broker login is a full live block; the settings surface may change
    none of it -- not a cap inside an entry, not an entry added, not one removed."""
    from cherrypick.orchestrator.configedit import guard_violations

    base = {"live_accounts": {"margin": {"enabled": False, "symbol": "XSP", "max_open_bp_dollars": 90}}}
    for new in (
        {"live_accounts": {"margin": {"enabled": True, "symbol": "XSP", "max_open_bp_dollars": 90}}},
        {"live_accounts": {"margin": {"enabled": False, "symbol": "XSP", "max_open_bp_dollars": 900}}},
        {"live_accounts": {}},
        {"live_accounts": {**base["live_accounts"], "ira2": {"enabled": True}}},
    ):
        assert guard_violations("meic", base, new) == ["/live_accounts"], new
    assert guard_violations("meic", base, base) == []


def test_bwb_keeps_every_live_sizing_and_admission_rule_guarded():
    """bwb's live block carries the arm, the floor, both caps and both breakers beside the switch;
    a surface that cannot arm the loop but can widen it once armed is the flies lesson again."""
    assert {
        "/live/enabled",
        "/live/gate0_confirmed",
        "/live/arm",
        "/live/min_net_credit_dollars",
        "/live/max_open_margin_dollars",
        "/live/max_open_margin_per_expiration_dollars",
        "/live/mark_drawdown_halt_dollars",
        "/live/daily_loss_halt_dollars",
        "/live/account_deploy_limit_pct",
    } <= set(GUARDED["bwb"])


def test_earnings_guards_its_whole_live_block():
    """Every key of the shipped block, so a key added without a guard fails here, in both directions."""
    from cherrypick.orchestrator.configedit import guard_violations

    doc = json.loads((REPO / MODULE_CONFIGS["earnings"]).read_text(encoding="utf-8"))
    for key, value in doc["live"].items():
        changed = {"live": {**doc["live"], key: "changed"}}
        assert guard_violations("earnings", doc, changed) == [f"/live/{key}"], (key, value)
        assert guard_violations("earnings", changed, doc) == [f"/live/{key}"], (key, value)


def test_discovery_finds_every_module_with_a_live_gate():
    """The discovery itself, pinned: the five the hand-kept list named plus the two it missed."""
    assert {"meic", "earnings", "flies", "calendars", "pmcc", "bwb", "curve"} <= set(MODULE_CONFIGS)
    assert "orchestrator" not in MODULE_CONFIGS


_ENV_ARMING = re.compile(r"environ\b[^\n]*LIVE", re.IGNORECASE)


def test_no_module_arms_live_from_the_environment():
    """The guarded table only means something if the config file is the ONLY arming surface.
    Until 2026-09-17 meic and earnings both fell back to an ENABLE_LIVE_TRADING environment
    variable when the config key was absent -- armable from a shell with no attestation and no
    guard. Every package's source is scanned for an environment read whose key names LIVE;
    verified to fail by putting the old fallback back."""
    offenders = []
    for src in sorted((REPO / "packages").glob("*/src/**/*.py")):
        for lineno, line in enumerate(src.read_text(encoding="utf-8").splitlines(), start=1):
            if _ENV_ARMING.search(line) and not line.lstrip().startswith("#"):
                offenders.append(f"{src.relative_to(REPO)}:{lineno}: {line.strip()}")
    assert not offenders, "live trading armed from the environment:\n" + "\n".join(offenders)


# --------------------------------------------------------------------------- the arm vocabulary


def _doc(path: str) -> dict:
    return json.loads((REPO / path).read_text(encoding="utf-8"))


@pytest.mark.parametrize("module,rel", sorted(MODULE_CONFIGS.items()))
def test_a_shipped_config_only_spells_its_registry_a_way_the_suite_reads(module: str, rel: str):
    """Every arm registry in a shipped example must use a spelling `core.config.registry` accepts.

    This is the one config mistake that cannot announce itself. Every registry read in the suite
    defaults -- `cfg.get("books", {})` and friends -- so a key that is misspelled, renamed or edited
    out does not raise: the registry resolves empty, every arm falls through to its `enabled`
    default, every arm runs on `defaults`, and the A/B measures nothing while the P&L stays
    entirely plausible. Shipping an example with a key nothing reads would teach an operator to
    write exactly that.

    Driven off the examples rather than a list of modules, so a module that grows a registry is
    covered the day it declares one. A module with no registry is not a failure: meic keeps its
    arms in `config.risk.json` beside this file.
    """
    doc = _doc(rel)
    present = [k for k in ARM_REGISTRY_KEYS if k in doc]
    lookalikes = {
        k
        for k in doc
        if k not in ARM_REGISTRY_KEYS and k.lower().rstrip("s") in ("arm", "book", "profile", "variant")
    }
    assert not lookalikes, (
        f"{module}: {sorted(lookalikes)} looks like an arm registry but is not a spelling "
        f"core.config.registry reads {ARM_REGISTRY_KEYS}; it would resolve empty and silently "
        "run every arm on defaults"
    )
    if present:
        assert isinstance(doc[present[0]], dict), f"{module}: {present[0]} must be a mapping"


@pytest.mark.parametrize("module,rel", sorted(MODULE_CONFIGS.items()))
def test_no_shipped_config_carries_an_advice_block(module: str, rel: str):
    """The advice contract retired with the advisor's paper-experiment loop (#1548), so nothing reads a
    module's `advice` block. One in a shipped example would read as a setting that does something: a
    fresh install would copy it, and an operator would tune bounds that bound nothing. A home config
    that still carries one loads all the same; only the examples are held here."""
    assert "advice" not in _doc(rel), f"{module}: its example ships an `advice` block, which nothing reads"


def test_ladder_guards_the_dry_run_switch_with_the_rest_of_its_live_block():
    """The ladder's order path ships in dry-run, and `live.dry_run` is what turns the journal into
    orders. A surface that cannot arm the loop must not be able to switch it to sending."""
    from cherrypick.orchestrator.configedit import guard_violations

    assert {"/live/dry_run", "/live/enabled", "/live/arm", "/live/symbols"} <= set(GUARDED["ladder"])
    base = {"live": {"dry_run": True}}
    assert guard_violations("ladder", base, {"live": {"dry_run": False}}) == ["/live/dry_run"]
    assert guard_violations("ladder", base, base) == []


def test_ladder_guards_arm_persists():
    """`live.arm_persists` makes the next arm stand every trading day: a surface that cannot arm the
    loop must not be able to make an arm outlive its day either."""
    from cherrypick.orchestrator.configedit import guard_violations

    base = {"live": {"arm_persists": False}}
    assert guard_violations("ladder", base, {"live": {"arm_persists": True}}) == ["/live/arm_persists"]


def test_ladder_guards_each_symbol_s_own_live_settings():
    from cherrypick.orchestrator.configedit import guard_violations

    old, new = ({"live": {"ladders": {"SOXL": {"lot_dollars": n}}}} for n in (300, 3000))
    assert guard_violations("ladder", old, new) == ["/live/ladders"]
    assert guard_violations("ladder", {"live": {}}, new) == ["/live/ladders"]


def test_ladder_guards_its_other_accounts():
    """A further real account is written by hand, its limits included."""
    from cherrypick.orchestrator.configedit import guard_violations

    base = {"live_accounts": {"margin": {"enabled": False}}}
    on = {**base, "live_accounts": {"margin": {"enabled": True}}}
    assert guard_violations("ladder", base, on) == ["/live_accounts"]


def test_the_retired_modules_switches_are_guarded_in_the_orchestrator_config():
    """flies and bwb refuse to arm while their module switch is off, so the Config page must not be able
    to turn either on (or off) from here."""
    from cherrypick.orchestrator.configedit import guard_violations

    assert {"/modules/flies/enabled", "/modules/bwb/enabled"} <= set(GUARDED["orchestrator"])
    for name in ("flies", "bwb"):
        old = {"modules": {name: {"enabled": False}}}
        new = {"modules": {name: {"enabled": True}}}
        assert guard_violations("orchestrator", old, new) == [f"/modules/{name}/enabled"]
    old = {"modules": {"pmcc": {"enabled": True}}}
    assert guard_violations("orchestrator", old, {"modules": {"pmcc": {"enabled": False}}}) == []


def _ladder_doc(**over) -> dict:
    return {
        "defaults": {"drop": 0.07, "gain": 0.04, "min_shares": 3, "lot_dollars": 1000},
        "arms": {
            "session": {"entry": "session", "target": "fixed", "enabled": True},
            "margin-arm": {"entry": "session", "target": "fixed"},
            "tqqq": {"entry": "session", "target": "fixed", "drop": 0.04},
        },
        "live": {"arm": "session"},
        "live_accounts": {"margin": {"arm": "margin-arm"}},
        **over,
    }


@pytest.mark.parametrize("key", ["entry", "target", "drop", "gain", "min_shares"])
def test_ladder_guards_the_percentages_live_falls_back_on(key: str):
    from cherrypick.orchestrator.configedit import guard_violations

    old = _ladder_doc()
    new = _ladder_doc(defaults={**old["defaults"], key: 0.5})
    assert guard_violations("ladder", old, new) == [f"/defaults/{key}"]
    size = _ladder_doc(defaults={**old["defaults"], "lot_dollars": 500})
    assert guard_violations("ladder", old, size) == []  # paper's own


@pytest.mark.parametrize("arm", ["session", "margin-arm"])
@pytest.mark.parametrize("edit", [{"drop": 0.02}, {"gain": 0.01}, {"symbols": ["TQQQ"]}, {"enabled": False}])
def test_ladder_guards_the_block_of_an_arm_live_names(arm: str, edit: dict):
    from cherrypick.orchestrator.configedit import guard_violations

    old = _ladder_doc()
    new = _ladder_doc(arms={**old["arms"], arm: {**old["arms"][arm], **edit}})
    assert guard_violations("ladder", old, new) == [f"/arms/{arm}"]
    assert guard_violations("ladder", new, old) == [f"/arms/{arm}"]
    gone = _ladder_doc(arms={k: v for k, v in old["arms"].items() if k != arm})
    assert guard_violations("ladder", old, gone) == [f"/arms/{arm}"]


@pytest.mark.parametrize("old_key", ["books", "profiles"])
def test_a_second_registry_cannot_hide_the_arm_a_ladder_trades_live(old_key: str):
    from cherrypick.orchestrator.configedit import guard_violations

    old = _ladder_doc()
    old[old_key] = old.pop("arms")
    assert guard_violations("ladder", old, old) == []
    assert guard_violations("ladder", old, {**old, "arms": {}}) == ["/arms/margin-arm", "/arms/session"]


def test_a_ladder_arm_no_live_block_names_stays_editable():
    from cherrypick.orchestrator.configedit import guard_violations

    old = _ladder_doc()
    new = _ladder_doc(arms={**old["arms"], "tqqq": {"entry": "session", "target": "fixed", "drop": 0.03}})
    assert guard_violations("ladder", old, new) == []

"""Item 116's script (slv_collar_skew_item116.py): invented data only, the stores never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs
from cherrypick.core import progress as core_progress

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "slv_collar_skew_item116", Path(__file__).resolve().parents[1] / "scripts" / "slv_collar_skew_item116.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

EXPIRY = date(2025, 3, 21)  # a Friday
ENTRY = date(2025, 2, 5)  # 44 days out
EXIT = date(2025, 3, 19)  # 2 days out
RATE = m.JUDGED["rate"]
YEARS = 44 / 365.0


def priced(strike: float, right: str, vol: float, spot: float = 40.0) -> tuple:
    """An entry row whose mid is the Black-Scholes price at `vol`, a two-sided quote a cent wide."""
    mid = bs.price(spot, strike, YEARS, vol, "C" if right == "CALL" else "P", RATE)
    return (strike, right, round(mid - 0.01, 4), round(mid + 0.01, 4))


def entry_rows(call_vol: float, put_vol: float) -> list[tuple]:
    """Spot 40: the 0.92 put is the 36 strike, the 1.09 call is the 44 strike."""
    return [priced(36.0, "PUT", put_vol), priced(37.0, "PUT", put_vol), priced(43.0, "CALL", call_vol),
            priced(44.0, "CALL", call_vol)]  # fmt: skip


def exit_rows() -> list[tuple]:
    return [(36.0, "PUT", 0.0, 0.01), (37.0, "PUT", 0.0, 0.01), (43.0, "CALL", 0.0, 0.02),
            (44.0, "CALL", 0.0, 0.01)]  # fmt: skip


def chains(call_vol: float, put_vol: float) -> dict[date, Chain]:
    return {
        ENTRY: Chain(entry_rows(call_vol, put_vol), ENTRY.isoformat(), EXPIRY.isoformat()),
        EXIT: Chain(exit_rows(), EXIT.isoformat(), EXPIRY.isoformat()),
    }


def run_cycle(call_vol: float = 0.35, put_vol: float = 0.25):
    cs = chains(call_vol, put_vol)
    return m.cycle(EXPIRY, [ENTRY, EXIT], lambda s: cs.get(s), {ENTRY: 40.0, EXIT: 41.0})


# ------------------------------------------------------------------------------------------------
# The declaration.


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_rule_is_a_literal_the_register_can_parse():
    assert kit_rule.read_rule(Path(m.__file__)) == m.RULE  # parsed, never imported


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_values_declared_twice_agree():
    floor = m.JUDGED["min_cycles"]
    assert m.RULE["min_n"] == floor["design"] and m.RULE["holdout_min_n"] == floor["holdout"] == 40
    assert m.RULE["tail"]["seed"] == m.SEED == m.ITEM == 116
    assert m.RULE["splits"] == [m.s115.HOLDOUT[0].isoformat()]
    assert m.TESTS == (("K", "N"), ("K", "P"), ("K", "C"), ("K", "K_other"))
    assert m.JUDGED["rate"] == 0.04 and m.JUDGED["rate"] in m.REPORTED_RATES


def test_the_study_asks_for_item_115s_paths(tmp_path):
    args = type("A", (), {"out": str(tmp_path / "r.json")})()
    assert m.cmd_plan(args) == 0
    assert json.loads((tmp_path / "r.json").read_text())["requests"] == m.s115.requests()


# ------------------------------------------------------------------------------------------------
# The skew and the cycle.


def test_the_skew_is_the_calls_implied_vol_less_the_puts():
    entry = chains(0.35, 0.25)[ENTRY]
    got = m.skew_at(entry, 40.0, 36.0, 44.0, 44, RATE)
    assert got == pytest.approx(0.10, abs=0.005)  # the mids carry a cent of half-spread


def test_a_cycle_is_call_rich_only_when_the_calls_vol_is_above_the_puts():
    rich, why = run_cycle(0.35, 0.25)
    other, _ = run_cycle(0.25, 0.35)
    assert why is None
    assert rich["group"] == "rich" and rich["skew"][m.rate_key(RATE)] > 0
    assert other["group"] == "other" and other["skew"][m.rate_key(RATE)] < 0


def test_a_cycle_keeps_item_115s_arms_and_adds_the_skew_at_each_reported_rate():
    t, _ = run_cycle()
    assert set(t["arms"]) == set(m.ARMS)
    assert set(t["skew"]) == {m.rate_key(r) for r in m.REPORTED_RATES}
    assert all(v is not None for v in t["skew"].values())


def test_a_cycle_the_vol_cannot_be_read_for_is_dropped_as_no_skew():
    cs = chains(0.35, 0.25)
    cs[ENTRY] = Chain(
        [(36.0, "PUT", 37.9, 38.1), priced(44.0, "CALL", 0.35)], ENTRY.isoformat(), EXPIRY.isoformat()
    )  # a put priced above any vol can reach
    t, why = m.cycle(EXPIRY, [ENTRY, EXIT], lambda s: cs.get(s), {ENTRY: 40.0, EXIT: 41.0})
    assert t is None and why == "no_skew"


def test_a_cycle_item_115_drops_keeps_its_reason():
    t, why = m.cycle(EXPIRY, [ENTRY, EXIT], lambda s: None, {ENTRY: 40.0, EXIT: 41.0})
    assert t is None and why == "no_entry_chain"


# ------------------------------------------------------------------------------------------------
# The statistics.


def fake_cycles(
    n: int, window: str = "design", group: str = "rich", edge: float = 0.0, rate_skew: float = 0.05
) -> list[dict]:
    """n cycles in which K is the others' return plus `edge`; N alternates up and down so there is a tail."""
    out = []
    for i in range(n):
        base = 40.0 if i % 2 == 0 else -60.0 - (i % 7)
        arms = {a: {"bp": base, "stress_bp": base, "net": base, "forced_legs": 0} for a in m.ARMS}
        arms["K"] = {"bp": base + edge, "stress_bp": base + edge - 1.0, "net": base, "forced_legs": 0}
        sign = 1 if group == "rich" else -1
        out.append({
            "window": window, "group": group, "arms": arms, "entry_dte": 44, "collar_credit": 0.1,
            "put_pct": 0.92, "call_pct": 1.09,
            "skew": {m.rate_key(r): sign * rate_skew for r in m.REPORTED_RATES},
        })  # fmt: skip
    return out


def both_groups(window: str, rich_n: int, other_n: int, edge: float = 15.0) -> list[dict]:
    return fake_cycles(rich_n, window, "rich", edge) + fake_cycles(other_n, window, "other", 0.0)


def test_the_group_bootstrap_is_seeded_and_an_edge_shows():
    base = [40.0 if i % 2 == 0 else -60.0 - (i % 7) for i in range(60)]
    better = [x + 15.0 for x in base]
    assert m.group_ratio_diff_p(better, base, 1) == m.group_ratio_diff_p(better, base, 1)
    assert m.group_ratio_diff_p(better, base, 1) < 0.05
    assert m.group_ratio_diff_p(base, better, 1) > 0.5
    assert m.group_ratio_diff_p(base[:1], base, 1) == 1.0 == m.group_ratio_diff_p(base, [], 1)


def test_the_group_reading_drops_the_call_rich_collars_five_best_cycles():
    rich, other = fake_cycles(30, group="rich", edge=15.0), fake_cycles(30, group="other")
    cmp = m.compare_groups(rich, other, seed=1)
    xs = sorted(c["arms"]["K"]["bp"] for c in rich)[:-5]
    ys = [c["arms"]["K"]["bp"] for c in other]
    assert cmp["ratio_diff_without_best_five"] == pytest.approx(m.s115.ratio(xs) - m.s115.ratio(ys))
    assert cmp["ratio_diff"] > cmp["ratio_diff_without_best_five"] > 0
    assert cmp["cycles"] == 30 and cmp["other_cycles"] == 30


def test_a_filter_with_an_edge_passes_all_four_design_tests():
    design = m.analyze(both_groups("design", 60, 60))
    assert {k: t["decision"] for k, t in design["tests"].items()} == {
        "K|N": "pass", "K|P": "pass", "K|C": "pass", "K|K_other": "pass",
    }  # fmt: skip
    assert design["cycles"] == {"rich": 60, "other": 60}


def test_a_filter_without_an_edge_over_the_other_cycles_fails_that_test_alone():
    design = m.analyze(fake_cycles(60, "design", "rich", 15.0) + fake_cycles(60, "design", "other", 15.0))
    assert design["tests"]["K|N"]["decision"] == "pass"
    assert design["tests"]["K|K_other"]["decision"] == "fail"


def test_the_floor_holds_for_the_smaller_group_whatever_the_other_keeps():
    for rich_n, other_n in ((39, 80), (80, 39)):
        design = m.analyze(both_groups("design", rich_n, other_n))
        assert {t["decision"] for t in design["tests"].values()} == {"no verdict"}
    assert m.analyze(both_groups("design", 40, 40))["tests"]["K|N"]["decision"] == "pass"


def test_the_holdout_is_judged_only_for_a_test_the_design_passed():
    design = m.analyze(both_groups("design", 60, 60))["tests"]
    design["K|C"] = {"decision": "fail"}
    held = m.analyze_holdout(both_groups("holdout", 60, 60), design)
    assert held["tests"]["K|C"] == {"decision": "not judged", "why": "no design pass"}
    assert held["tests"]["K|N"]["decision"] == "pass" and "C" not in held["arms"]
    assert "K" in held["arms_other"]


def test_the_holdout_reads_no_other_group_numbers_unless_that_test_was_judged():
    design = m.analyze(both_groups("design", 60, 60))["tests"]
    design["K|K_other"] = {"decision": "fail"}
    held = m.analyze_holdout(both_groups("holdout", 60, 60), design)
    assert held["arms_other"] == {}


def test_the_collars_word_is_pass_only_when_all_four_are_confirmed():
    cycles = both_groups("design", 60, 60) + both_groups("holdout", 60, 60)
    doc = m.results_doc(cycles, {"design": {}, "holdout": {}, "outside": {}}, {}, {}, smoke=False)
    assert doc["verdict"] == {"K": "pass"} and doc["confirmed"] == sorted(f"{x}|{r}" for x, r in m.TESTS)
    short = both_groups("design", 60, 60) + both_groups("holdout", 20, 60)
    doc = m.results_doc(short, {"design": {}, "holdout": {}, "outside": {}}, {}, {}, smoke=False)
    assert doc["verdict"] == {"K": "no verdict"}


def test_a_design_that_passes_nothing_leaves_the_holdout_unread():
    cycles = both_groups("design", 60, 60, edge=0.0) + both_groups("holdout", 60, 60)
    drops = {"design": {"no_put": 1}, "holdout": {"no_call": 2}, "outside": {}}
    doc = m.results_doc(cycles, drops, {}, {}, smoke=False)
    assert doc["verdict"] == {"K": "fail"}
    assert doc["holdout"] == {"verdict": kit_rule.NOT_READ, "why": "no design pass"}
    assert doc["drops"] == {"design": {"no_put": 1}}
    assert all(a["n"] == 60 for a in doc["arms"].values())


def test_what_is_reported_covers_only_the_rows_the_verdict_read():
    design = fake_cycles(10, "design", "rich", rate_skew=0.05) + fake_cycles(10, "design", "other")
    holdout = fake_cycles(30, "holdout", "rich", rate_skew=0.05)
    drops = {"design": {}, "holdout": {}, "outside": {}}
    unread = m.results_doc(design + holdout, drops, {}, {}, smoke=False)
    assert unread["reported"]["call_rich_share"][m.rate_key(RATE)] == pytest.approx(0.5)
    assert unread["reported"]["collar_credit_mean"] == {"rich": 0.1, "other": 0.1}


def test_the_smoke_is_never_a_verdict_and_counts_each_group():
    cycles = both_groups("design", 12, 7) + both_groups("holdout", 5, 5)
    doc = m.results_doc(cycles, {"design": {}, "holdout": {}, "outside": {}}, {}, {}, smoke=True)
    assert doc["verdict"] == "smoke" and doc["smoke"] is True
    assert doc["groups"] == {"rich": 12, "other": 7} and "holdout" not in doc


def test_the_call_rich_share_is_reported_at_each_rate_and_skips_unreadable_skews():
    rows = fake_cycles(4, group="rich")
    rows[0]["skew"][m.rate_key(0.0)] = None
    share = m.reported(rows)["call_rich_share"]
    assert set(share) == {m.rate_key(r) for r in m.REPORTED_RATES} and share[m.rate_key(0.0)] == 1.0


# ------------------------------------------------------------------------------------------------
# One expiry end to end.


def one_expiry_store(tmp_path, call_vol: float, put_vol: float):
    req = tmp_path / "path_requests.json"
    req.write_text(json.dumps({"requests": [{
        "symbol": "SLV", "expiration": EXPIRY.isoformat(),
        "start": (EXPIRY - timedelta(days=50)).isoformat(), "through": EXPIRY.isoformat(),
    }]}))  # fmt: skip
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT, session TEXT, expiration TEXT, strike REAL, right TEXT, "
        "bid REAL, ask REAL, close REAL, volume INT, bid_size INT, ask_size INT)"
    )
    conn.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT, expiration TEXT, start TEXT, through TEXT, status TEXT, "
        "sessions INT, rows INT, detail TEXT, fetched_at TEXT)"
    )
    for day, rows in ((ENTRY, entry_rows(call_vol, put_vol)), (EXIT, exit_rows())):
        for k, r, b, a in rows:
            conn.execute(
                "INSERT INTO eod_chain_quotes VALUES ('SLV', ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL)",
                (day.isoformat(), EXPIRY.isoformat(), k, r, b, a),
            )
    return conn, Inputs(req)


def test_run_all_replays_each_declared_expiry_with_its_group(tmp_path):
    conn, inputs = one_expiry_store(tmp_path, 0.35, 0.25)
    with core_progress.Reporter("item116-test") as rep:
        cycles, drops = m.run_all(inputs, conn, {ENTRY: 40.0, EXIT: 41.0}, rep)
    assert not any(drops.values()) and [c["group"] for c in cycles] == ["rich"]


def test_a_cycle_dropped_for_its_skew_is_counted_in_its_window(tmp_path):
    conn, inputs = one_expiry_store(tmp_path, 0.35, 0.25)
    conn.execute("UPDATE eod_chain_quotes SET bid = 37.9, ask = 38.1 WHERE right = 'PUT' AND strike = 36")
    with core_progress.Reporter("item116-test") as rep:
        cycles, drops = m.run_all(inputs, conn, {ENTRY: 40.0, EXIT: 41.0}, rep)
    assert cycles == [] and drops["design"] == {"no_skew": 1}


def test_a_skew_of_exactly_zero_is_other(monkeypatch):
    monkeypatch.setattr(m, "skew_at", lambda *a, **k: 0.0)
    t, _ = run_cycle()
    assert t["group"] == "other"


def test_a_leg_priced_at_intrinsic_has_no_skew_not_a_floor_vol():
    entry = Chain(
        [(36.0, "PUT", 0.0, 0.0), priced(44.0, "CALL", 0.35)], ENTRY.isoformat(), EXPIRY.isoformat()
    )  # the put's mid is zero: under the inverter's floor it would read 0.0001 and the call-rich side
    assert m.skew_at(entry, 40.0, 36.0, 44.0, 44, RATE) is None

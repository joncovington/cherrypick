"""Item 115's script (slv_collar_item115.py): invented data only, the stores never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import progress as core_progress

from cherrypick.backtest import settings
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "slv_collar_item115", Path(__file__).resolve().parents[1] / "scripts" / "slv_collar_item115.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

NO_DROPS = {"design": {}, "holdout": {}, "outside": {}}
EXPIRY = date(2025, 3, 21)  # a Friday
ENTRY = date(2025, 2, 5)  # 44 days out
EXIT = date(2025, 3, 19)  # 2 days out


def chain(session: date, rows: list[tuple]) -> Chain:
    return Chain(rows, session.isoformat(), EXPIRY.isoformat())


def entry_rows() -> list[tuple]:
    """Spot 40: puts at 36 and 37 (0.92 x 40 = 36.8, so 36), calls at 43 and 44 (1.09 x 40 = 43.6, so 44)."""
    return [
        (36.0, "PUT", 0.50, 0.54), (37.0, "PUT", 0.70, 0.74), (40.0, "PUT", 1.60, 1.66),
        (40.0, "CALL", 1.70, 1.76), (43.0, "CALL", 0.60, 0.64), (44.0, "CALL", 0.40, 0.44),
    ]  # fmt: skip


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_rule_is_a_literal_the_register_can_parse():
    script = Path(m.__file__)
    assert kit_rule.read_rule(script) == m.RULE  # parsed, never imported


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_windows_are_the_backtest_configs():
    cfg = settings.DEFAULTS["windows"]
    assert [d.isoformat() for d in m.DESIGN] == cfg["design"]
    assert [d.isoformat() for d in m.HOLDOUT] == cfg["holdout"]
    assert m.RULE["splits"] == [m.HOLDOUT[0].isoformat()]


def test_the_values_declared_twice_agree():
    floor = m.JUDGED["min_cycles"]
    assert m.RULE["min_n"] == floor["design"] and m.RULE["holdout_min_n"] == floor["holdout"]
    assert m.RULE["tail"]["resamples"] == m.JUDGED["resamples"]
    assert m.RULE["tail"]["seed"] == m.SEED == m.ITEM
    assert m.TESTS == (("K", "N"), ("K", "P"), ("K", "C"))
    assert m.LAST_EXPIRY >= m.HOLDOUT[1]


# ------------------------------------------------------------------------------------------------
# Expiries and requests.


def test_weekly_expiries_are_fridays_and_a_holiday_friday_moves_back():
    out = m.weekly_expiries(date(2025, 4, 1), date(2025, 4, 30))
    assert all(e.weekday() == 4 for e in out if e != date(2025, 4, 17))
    assert date(2025, 4, 17) in out and date(2025, 4, 18) not in out  # Good Friday trades Thursday
    assert out == sorted(set(out))


def test_requests_name_each_expiry_once_with_the_entry_range():
    reqs = m.requests()
    exps = [r["expiration"] for r in reqs]
    assert exps == sorted(set(exps))
    assert all(r["symbol"] == "SLV" for r in reqs)
    first = reqs[0]
    assert (
        date.fromisoformat(first["expiration"]) - date.fromisoformat(first["start"])
    ).days == m.ENTRY_MAX_DTE
    assert first["through"] == first["expiration"]
    assert date.fromisoformat(exps[0]) >= m.DESIGN[0] + timedelta(days=m.ENTRY_MIN_DTE)
    assert date.fromisoformat(exps[-1]) <= m.LAST_EXPIRY


# ------------------------------------------------------------------------------------------------
# Entry, exit and strikes.


def test_the_entry_is_the_session_nearest_45_days_within_40_to_50():
    days = [EXPIRY - timedelta(days=n) for n in (52, 49, 46, 43, 38, 10, 2)]
    assert m.entry_session(EXPIRY, days) == EXPIRY - timedelta(days=46)  # 46 is one off, 43 is two off
    assert m.entry_session(EXPIRY, [EXPIRY - timedelta(days=n) for n in (52, 38, 10)]) is None


def test_a_tie_goes_to_the_further_out_session():
    days = [EXPIRY - timedelta(days=47), EXPIRY - timedelta(days=43)]
    assert m.entry_session(EXPIRY, days) == EXPIRY - timedelta(days=47)


def test_the_exit_is_the_first_session_three_or_fewer_days_out():
    days = [EXPIRY - timedelta(days=n) for n in (44, 10, 4, 3, 2)]
    assert m.exit_session(EXPIRY, days[0], days) == EXPIRY - timedelta(days=3)
    assert m.exit_session(EXPIRY, EXPIRY - timedelta(days=2), days) is None  # nothing after the entry


def test_strikes_are_chosen_by_percent_of_the_close_never_by_credit():
    c = chain(ENTRY, entry_rows())
    assert m.pick_put(c.by["P"], 40.0) == 36.0  # at or below 36.8
    assert m.pick_call(c.by["C"], 40.0) == 44.0  # at or above 43.6
    # A put with no bid is not a two-sided quote, so the next one down is not taken either.
    rows = [(36.0, "PUT", 0.0, 0.04), (35.0, "PUT", 0.30, 0.34)]
    assert m.pick_put(chain(ENTRY, rows).by["P"], 40.0) == 35.0
    assert m.pick_put(chain(ENTRY, [(39.0, "PUT", 1.0, 1.1)]).by["P"], 40.0) is None


# ------------------------------------------------------------------------------------------------
# Fills and nets.


def test_a_priced_exit_leg_uses_its_own_quote_and_a_worthless_one_quotes_a_zero_bid():
    assert m.exit_quote((0.0, 0.01), (0.4, 0.44), "C", 44.0, -1, 40.0) == {
        "bid": 0.0,
        "ask": 0.01,
        "filled": False,
    }


def test_an_unquoted_exit_leg_is_priced_adversely():
    short = m.exit_quote(None, (0.4, 0.44), "C", 44.0, -1, 45.0)
    assert short == {"bid": pytest.approx(1.04), "ask": pytest.approx(1.04), "filled": True}  # 1.00 + 0.04
    long = m.exit_quote(None, (0.5, 0.54), "P", 36.0, 1, 35.0)
    assert long["bid"] == pytest.approx(1.0 - 0.04) and long["filled"]
    assert m.exit_quote(None, (0.5, 0.54), "P", 36.0, 1, 40.0)["bid"] == 0.0  # never below zero


def test_the_shares_net_is_the_move_less_the_stock_fees():
    n = m.share_net(40.0, 42.0)
    assert n["gross"] == pytest.approx(200.0)
    assert n["working"]["net"] == pytest.approx(200.0 - n["fees"])
    assert n["stress"]["net"] == pytest.approx(200.0 - 1.5 * n["fees"])
    assert n["working"]["bp"] == pytest.approx(1e4 * n["working"]["net"] / 4000.0)


def test_a_long_put_gains_when_it_gains_and_a_short_call_gains_when_it_decays():
    put = [(1, "P", 36.0)]
    call = [(-1, "C", 44.0)]
    g = m.option_net(put, [(0.5, 0.54)], [{"bid": 1.0, "ask": 1.04, "filled": False}], 40.0)
    assert g["gross"] == pytest.approx(100 * (1.02 - 0.52))
    d = m.option_net(call, [(0.4, 0.44)], [{"bid": 0.0, "ask": 0.01, "filled": False}], 40.0)
    assert d["gross"] == pytest.approx(-100 * (0.005 - 0.42))
    assert d["gross"] > 0
    assert (
        g["working"]["net"] < g["gross"] and g["stress"]["net"] < g["working"]["net"]
    )  # costs bite, stress more


# ------------------------------------------------------------------------------------------------
# One cycle.


def closes() -> dict[date, float]:
    return {ENTRY: 40.0, EXIT: 41.0}


def chains() -> dict[date, Chain]:
    exit_rows = [
        (36.0, "PUT", 0.0, 0.01), (37.0, "PUT", 0.0, 0.01), (40.0, "PUT", 0.0, 0.02),
        (43.0, "CALL", 0.0, 0.02), (44.0, "CALL", 0.0, 0.01),
    ]  # fmt: skip
    return {ENTRY: chain(ENTRY, entry_rows()), EXIT: chain(EXIT, exit_rows)}


def run_cycle(cs=None, cl=None, sessions=None):
    cs = chains() if cs is None else cs
    return m.cycle(EXPIRY, sessions or [ENTRY, EXIT], lambda s: cs.get(s), closes() if cl is None else cl)


def test_a_cycle_has_all_four_arms_on_the_same_book():
    t, why = run_cycle()
    assert why is None
    assert set(t["arms"]) == set(m.ARMS)
    assert t["window"] == "design" and t["entry_dte"] == 44
    assert t["put_pct"] == pytest.approx(36.0 / 40.0) and t["call_pct"] == pytest.approx(44.0 / 40.0)
    assert t["collar_credit"] == pytest.approx(0.42 - 0.52)  # call mid less put mid
    a = t["arms"]
    # The shares gained 1.00 and both options expired worthless: P lost its put, C kept its call.
    assert a["N"]["bp"] > 0
    assert a["P"]["bp"] < a["N"]["bp"]
    assert a["C"]["bp"] > a["N"]["bp"]
    # The collar is the shares plus both legs' option results.
    assert a["K"]["option_bp"] == pytest.approx(a["P"]["option_bp"] + a["C"]["option_bp"], abs=1.0)
    assert all(x["stress_bp"] <= x["bp"] + 1e-9 for x in a.values())
    assert all(x["forced_legs"] == 0 for x in a.values())


def test_a_leg_with_no_exit_quote_is_forced_and_counted():
    cs = chains()
    cs[EXIT] = chain(EXIT, [(40.0, "PUT", 0.0, 0.02)])  # neither the 36 put nor the 44 call quoted
    t, why = run_cycle(cs)
    assert why is None
    assert t["arms"]["P"]["forced_legs"] == 1 and t["arms"]["C"]["forced_legs"] == 1
    assert t["arms"]["K"]["forced_legs"] == 2 and t["arms"]["N"]["forced_legs"] == 0


@pytest.mark.parametrize(
    "mutate, why",
    [
        (lambda cs, cl, ss: (cs, cl, [EXPIRY - timedelta(days=60)]), "no_entry_session"),
        (lambda cs, cl, ss: (cs, {}, ss), "no_entry_close"),
        (lambda cs, cl, ss: ({}, cl, ss), "no_entry_chain"),
        (lambda cs, cl, ss: (cs, {ENTRY: 40.0}, ss), "no_exit_close"),
        (lambda cs, cl, ss: ({ENTRY: cs[ENTRY]}, cl, ss), "no_exit_chain"),
        (lambda cs, cl, ss: (cs, cl, [ENTRY]), "no_exit_session"),
    ],
)
def test_a_cycle_that_cannot_be_built_says_why(mutate, why):
    cs, cl, ss = mutate(chains(), closes(), [ENTRY, EXIT])
    t, got = run_cycle(cs, cl, ss)
    assert t is None and got == why


def test_no_listed_put_or_call_drops_the_cycle():
    cs = chains()
    cs[ENTRY] = chain(ENTRY, [(40.0, "PUT", 1.6, 1.7), (44.0, "CALL", 0.4, 0.44)])
    assert run_cycle(cs)[1] == "no_put"
    cs[ENTRY] = chain(ENTRY, [(36.0, "PUT", 0.5, 0.54), (40.0, "CALL", 1.7, 1.8)])
    assert run_cycle(cs)[1] == "no_call"


def test_an_entry_outside_both_windows_is_not_a_cycle():
    old = date(2021, 3, 19)
    sessions = [old - timedelta(days=44), old - timedelta(days=2)]
    t, why = m.cycle(old, sessions, lambda s: None, {})
    assert t is None and why == "outside_windows"


# ------------------------------------------------------------------------------------------------
# The statistics.


def fake_cycles(n: int, window: str = "design", edge: float = 0.0) -> list[dict]:
    """n cycles in which K is N's return plus `edge`; N alternates up and down so there is a tail."""
    out = []
    for i in range(n):
        base = 40.0 if i % 2 == 0 else -60.0 - (i % 7)
        arms = {a: {"bp": base, "stress_bp": base, "net": base, "forced_legs": 0} for a in m.ARMS}
        arms["K"] = {"bp": base + edge, "stress_bp": base + edge - 1.0, "net": base, "forced_legs": 0}
        out.append({"window": window, "arms": arms, "entry_dte": 44, "collar_credit": 0.1, "put_pct": 0.92,
                    "call_pct": 1.09})  # fmt: skip
    return out


def test_ratio_is_the_mean_over_the_worst_fifth_with_a_floor():
    assert m.tail([1.0, 2.0, 3.0, 4.0, 5.0]) == 1.0  # the worst fifth of five is one value
    v = [10.0, 10.0, 10.0, 10.0, -20.0]
    assert m.ratio(v) == pytest.approx((sum(v) / 5) / 20.0)  # the worst fifth is the one -20
    assert m.ratio([0.2, 0.3]) == pytest.approx(0.25 / 1.0)  # the denominator never under one bp
    assert m.ratio([]) is None and m.tail([]) is None


def test_the_bootstrap_is_seeded_and_an_edge_shows():
    xs = [b + 5.0 for b in [40.0, -60.0] * 30]
    rs = [40.0, -60.0] * 30
    assert m.ratio_diff_p(xs, rs, 400, seed=1) == m.ratio_diff_p(xs, rs, 400, seed=1)
    assert m.ratio_diff_p(xs, rs, 400, seed=1) < 0.05
    assert m.ratio_diff_p(rs, xs, 400, seed=1) > 0.9
    assert m.ratio_diff_p([1.0], [1.0]) == 1.0


def test_dropping_the_five_best_cycles_removes_those_where_x_gained_most():
    cs = fake_cycles(12)
    for i in range(5):
        cs[i]["arms"]["K"]["bp"] += 1000.0
    kept = m.drop_best(cs, "K", "N")
    assert len(kept) == 7 and all(c["arms"]["K"]["bp"] < 900 for c in kept)
    assert m.drop_best(fake_cycles(4), "K", "N") == []


def test_a_collar_with_an_edge_passes_the_design_and_one_without_fails():
    cs = fake_cycles(60, edge=8.0)
    d = m.analyze(cs)
    assert d["tests"]["K|N"]["decision"] == "pass"
    assert all(t["decision"] == "pass" for t in d["tests"].values())
    flat = m.analyze(fake_cycles(60, edge=0.0))
    assert all(t["decision"] == "fail" for t in flat["tests"].values())


def test_a_design_under_forty_cycles_is_no_verdict():
    d = m.analyze(fake_cycles(39, edge=8.0))
    assert all(t["decision"] == "no verdict" for t in d["tests"].values())
    assert m.verdict_word(d["tests"], None) == "no verdict"


def test_each_design_check_can_fail_alone():
    base = m.compare(fake_cycles(60, edge=8.0), "K", "N", resamples=200)
    ok = m.design_decision(base, True, 60)
    assert ok["decision"] == "pass"
    for name, patch in (
        ("stress_ratio_positive", {"stress_ratio_diff": -0.1}),
        ("best_five_removed_positive", {"ratio_diff_without_best_five": -0.1}),
        ("tail_no_worse", {"tail_x": base["tail_ref"] - 1.0}),
    ):
        bad = m.design_decision({**base, **patch}, True, 60)
        assert bad["decision"] == "fail" and bad["checks"][name] is False
    assert m.design_decision(base, False, 60)["checks"]["ratio_holm"] is False


def test_the_holdout_confirms_only_a_design_pass_with_enough_cycles():
    cmp = m.compare(fake_cycles(60, "holdout", edge=8.0), "K", "N", resamples=400)
    assert m.holdout_decision({"decision": "fail"}, cmp, 60)["decision"] == "not judged"
    assert m.holdout_decision({"decision": "pass"}, cmp, 39)["decision"] == "no verdict"
    assert m.holdout_decision({"decision": "pass"}, cmp, 60)["decision"] == "pass"
    assert m.holdout_decision({"decision": "pass"}, {**cmp, "p": 0.2}, 60)["decision"] == "fail"
    assert (
        m.holdout_decision({"decision": "pass"}, {**cmp, "tail_x": cmp["tail_ref"] - 1}, 60)["decision"]
        == "fail"
    )


def test_the_collars_word_is_pass_only_when_every_test_is_confirmed():
    design = {k: {"decision": "pass"} for k in ("K|N", "K|P", "K|C")}
    hold = {k: {"decision": "pass"} for k in design}
    assert m.verdict_word(design, hold) == "pass"
    assert m.verdict_word(design, {**hold, "K|P": {"decision": "fail"}}) == "fail"
    assert m.verdict_word(design, {**hold, "K|P": {"decision": "no verdict"}}) == "no verdict"
    assert m.verdict_word(design, {**hold, "K|P": {"decision": "not judged"}}) == "fail"
    # K already failed two tests in the design: a holdout too short to judge the third does not
    # turn that into `no verdict`.
    short = {
        "K|N": {"decision": "no verdict"},
        "K|P": {"decision": "not judged"},
        "K|C": {"decision": "not judged"},
    }
    assert (
        m.verdict_word(
            {"K|N": {"decision": "pass"}, "K|P": {"decision": "fail"}, "K|C": {"decision": "fail"}}, short
        )
        == "fail"
    )
    assert m.verdict_word({"K|N": {"decision": "fail"}}, None) == "fail"


# ------------------------------------------------------------------------------------------------
# The result file.


def test_a_design_that_passes_nothing_leaves_the_holdout_unread():
    cs = fake_cycles(60, "design", edge=0.0) + fake_cycles(60, "holdout", edge=50.0)
    doc = m.results_doc(cs, NO_DROPS, {"paths": 1}, {"rows": 1}, smoke=False)
    assert doc["verdict"] == {"K": "fail"}
    assert doc["holdout"] == {"verdict": kit_rule.NOT_READ, "why": "no design pass"}
    assert doc["arms"]["K"]["n"] == 60  # the design's cycles only
    assert "holdout" not in json.dumps(doc["design"])
    assert doc["confirmed"] == []


def test_a_design_pass_reads_the_holdout_for_that_test_only():
    cs = fake_cycles(60, "design", edge=8.0) + fake_cycles(60, "holdout", edge=8.0)
    doc = m.results_doc(cs, NO_DROPS, {}, {}, smoke=False)
    assert set(doc["holdout"]["tests"]) == {"K|N", "K|P", "K|C"}
    assert doc["arms"]["K"]["n"] == 120


def test_the_holdout_numbers_of_a_test_the_design_did_not_pass_are_never_written():
    design = {"K|N": {"decision": "pass"}, "K|P": {"decision": "fail"}, "K|C": {"decision": "no verdict"}}
    out = m.analyze_holdout(fake_cycles(60, "holdout", edge=8.0), design)
    assert out["tests"]["K|N"]["decision"] in ("pass", "fail") and "ratio_x" in out["tests"]["K|N"]
    for key in ("K|P", "K|C"):
        assert out["tests"][key] == {"decision": "not judged", "why": "no design pass"}
    # Only the arms of a judged test are summarised: P and C belong to tests the design failed.
    assert set(out["arms"]) == {"K", "N"}


def test_the_smoke_is_never_a_verdict_and_counts_its_cycles():
    drops = {"design": {"no_entry_session": 17}, "holdout": {"no_put": 4}, "outside": {}}
    doc = m.results_doc(fake_cycles(3) + fake_cycles(5, "holdout"), drops, {}, {}, smoke=True)
    assert doc["verdict"] == "smoke" and doc["smoke"] is True
    assert all(doc["arms"][a]["n"] == 3 for a in m.ARMS)
    assert doc["drops"] == {"design": {"no_entry_session": 17}}  # nothing of the holdout
    assert doc["entries"]["by_entry_dte"] == {"44": 3}
    assert "design" not in doc and "holdout" not in doc


def test_infinite_numbers_are_written_as_strings():
    assert m.finite({"a": [float("inf"), -float("inf"), 1.5]}) == {"a": ["inf", "-inf", 1.5]}


def test_the_closes_fingerprint_is_a_count_and_a_hash_never_a_price():
    fp = m.closes_fingerprint({date(2024, 1, 2): 23.5, date(2024, 1, 3): 24.0, date(2010, 1, 4): 1.0})
    assert fp["rows"] == 2 and len(fp["sha256"]) == 64 and "23.5" not in json.dumps(fp)
    assert fp == m.closes_fingerprint({date(2024, 1, 3): 24.0, date(2024, 1, 2): 23.5})
    assert fp["sha256"] != m.closes_fingerprint({date(2024, 1, 2): 23.6, date(2024, 1, 3): 24.0})["sha256"]


def test_closes_load_from_a_history_store(tmp_path):
    db = tmp_path / "history.db"
    c = sqlite3.connect(db)
    c.execute(
        "CREATE TABLE bars (symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)"
    )
    c.executemany(
        "INSERT INTO bars VALUES (?, ?, 1, 1, 1, ?, 1)",
        [("SLV", "2025-02-05", 40.0), ("SLV", "2025-03-19", None), ("GLD", "2025-02-05", 250.0)],
    )
    c.commit()
    c.close()
    assert m.load_closes(db) == {date(2025, 2, 5): 40.0}


def one_expiry_store(tmp_path, *, stored: bool = True):
    """An invented chain store and the kit's Inputs for one declared expiry; `stored=False` leaves the
    declared path with no rows at all (never fetched, or the fetch failed)."""
    req = tmp_path / "path_requests.json"
    req.write_text(
        json.dumps(
            {
                "requests": [
                    {
                        "symbol": "SLV",
                        "expiration": EXPIRY.isoformat(),
                        "start": (EXPIRY - timedelta(days=50)).isoformat(),
                        "through": EXPIRY.isoformat(),
                    }
                ]
            }
        )  # fmt: skip
    )
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT, session TEXT, expiration TEXT, strike REAL, right TEXT, "
        "bid REAL, ask REAL, close REAL, volume INT, bid_size INT, ask_size INT)"
    )
    conn.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT, expiration TEXT, start TEXT, through TEXT, status TEXT, "
        "sessions INT, rows INT, detail TEXT, fetched_at TEXT)"
    )
    if stored:
        for day, rows in (
            (ENTRY, entry_rows()),
            (EXIT, [(36.0, "PUT", 0.0, 0.01), (44.0, "CALL", 0.0, 0.01)]),
        ):
            for k, r, b, a in rows:
                conn.execute(
                    "INSERT INTO eod_chain_quotes VALUES ('SLV', ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL)",
                    (day.isoformat(), EXPIRY.isoformat(), k, r, b, a),
                )
    # A second expiry the study never asked for must not be read.
    conn.execute(
        "INSERT INTO eod_chain_quotes VALUES "
        "('SLV', ?, '2025-03-28', 40, 'CALL', 1, 1.1, NULL, NULL, NULL, NULL)",
        (ENTRY.isoformat(),),
    )
    return conn, Inputs(req)


def test_run_all_reads_only_the_declared_paths(tmp_path):
    """One expiry end to end over an invented store: the kit's Inputs, a real chain table."""
    conn, inputs = one_expiry_store(tmp_path)
    with core_progress.Reporter("item115-test") as rep:
        cycles, drops = m.run_all(inputs, conn, closes(), rep)
    assert not any(drops.values()) and len(cycles) == 1
    assert cycles[0]["expiry"] == EXPIRY.isoformat() and cycles[0]["window"] == "design"
    assert set(cycles[0]["arms"]) == set(m.ARMS)


def test_a_path_with_nothing_stored_is_counted_apart_from_a_window_with_no_entry(tmp_path):
    conn, inputs = one_expiry_store(tmp_path, stored=False)
    with core_progress.Reporter("item115-test") as rep:
        cycles, drops = m.run_all(inputs, conn, closes(), rep)
    assert cycles == [] and drops["design"] == {"no_path_sessions": 1}


def test_the_holdout_drops_are_written_only_when_the_holdout_is_read():
    drops = {"design": {"no_put": 1}, "holdout": {"no_call": 2}, "outside": {}}
    unread = m.results_doc(fake_cycles(60), drops, {}, {}, smoke=False)
    assert unread["drops"] == {"design": {"no_put": 1}}
    read = m.results_doc(
        fake_cycles(60, edge=8.0) + fake_cycles(60, "holdout", edge=8.0), drops, {}, {}, smoke=False
    )
    assert read["drops"]["holdout"] == {"no_call": 2}


def test_the_stress_has_no_slippage_cap_so_a_wide_cheap_leg_costs_more():
    wide = [{"bid": 0.05, "ask": 0.15}]  # mid 0.10, spread 0.10: a quarter of it is above 15% of the mid
    capped = {"tastytrade_costs": {**m.STRESS_COSTS["tastytrade_costs"], "slippage_cap_frac_of_mid": 0.15}}
    assert m.STRESS_COSTS["tastytrade_costs"]["slippage_cap_frac_of_mid"] is None
    assert m.fees.slippage_dollars(wide, 1, m.STRESS_COSTS) > m.fees.slippage_dollars(wide, 1, capped)


def test_a_thin_close_history_is_refused():
    thin = {date(2024, 1, 2): 23.0}
    with pytest.raises(SystemExit, match="thin"):
        m.require_closes(thin)
    full = {}
    d = m.DESIGN[0]
    while d <= m.LAST_EXPIRY:
        full[d] = 30.0
        d += timedelta(days=1)
    m.require_closes(full)

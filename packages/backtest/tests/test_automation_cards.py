"""The Builder's run card, from a result's own trades: every row adds up, trades close in order, the
drawdown is the closed trades', skips leave `entered` out, and a change is the stored automation's."""

from __future__ import annotations

import json

import pytest

from cherrypick.backtest import automationcards as ac
from cherrypick.backtest import paths, readout


def _t(session, exit_session, net, *, gross=None, fees=1.3, settlement=0.0, slip=0.5, minute="15:00"):
    gross = net + fees + settlement + slip if gross is None else gross
    return {"arm": "mine", "session": session, "exit_session": exit_session, "exit_minute": minute,
            "gross": gross, "fees": fees, "settlement": settlement,
            "slippage": {"verdict": slip, "stress": slip * 2, "mid": 0.0},
            "net": {"verdict": net, "stress": net - slip, "mid": net + slip}, "legs": []}  # fmt: skip


TRADES = [
    _t("2025-12-30", "2026-01-02", -50.0),  # closed in 2026
    _t("2025-03-03", "2025-03-03", 100.0),
    _t("2025-06-02", "2025-06-02", -80.0, settlement=12.0),
    _t("2026-02-02", "2026-02-02", 40.0),
]


def test_each_year_and_all_add_up_and_trades_fall_in_their_exit_year():
    rows = ac.years(TRADES)
    assert [r["period"] for r in rows] == ["2025", "2026", "All"]
    for r in rows:
        assert r["gross"] - r["fees"] - r["settlement"] - r["slippage"] == pytest.approx(r["net"])
    assert rows[0]["trades"] == 2 and rows[1]["trades"] == 2
    assert rows[0]["net"] + rows[1]["net"] == pytest.approx(rows[2]["net"]) == pytest.approx(10.0)


def test_the_net_is_the_verdict_kinds_and_the_drawdown_the_closed_trades():
    tiles = ac.tiles(TRADES, 40)
    assert tiles["net"] == pytest.approx(10.0)
    # by exit: +100, -80, -50, +40 -> peak 100, worst 100-130 = -130
    assert tiles["max_dd"] == pytest.approx(-130.0)
    assert tiles["win_rate"] == pytest.approx(0.5) and tiles["per_trade"] == pytest.approx(2.5)
    assert tiles["net_over_dd"] == pytest.approx(round(10 / 130, 2))
    curve = ac.curve(TRADES)
    assert [p["net"] for p in curve] == [100.0, 20.0, -30.0, 10.0]
    assert [p["dd"] for p in curve] == [0.0, -80.0, -130.0, -90.0]


def test_net_at_mid_is_the_recorded_mid_net_and_reconciles_with_the_slippage():
    tiles, rows = ac.tiles(TRADES, 40), ac.years(TRADES)
    assert tiles["net_mid"] == pytest.approx(10.0 + 4 * 0.5)
    for r in rows:
        assert r["net_mid"] == pytest.approx(r["net"] + r["slippage"])  # P&L before slippage
    # Read as recorded, never derived: a trade whose mid net says otherwise is shown as it says.
    odd = [dict(TRADES[0], net={"verdict": -50.0, "mid": -10.0})]
    assert ac.tiles(odd, 1)["net_mid"] == pytest.approx(-10.0)


def test_a_long_curve_is_thinned_keeping_both_ends():
    many = [_t("2025-01-02", f"2025-01-{(i % 28) + 1:02d}", 1.0, minute=f"{i:05d}") for i in range(1000)]
    curve = ac.curve(many, 50)
    assert len(curve) == 50 and curve[0]["i"] == 1 and curve[-1]["i"] == 1000


def test_skips_leave_entered_out_most_first():
    assert ac.skips({"entered": 30, "no_signal": 4, "gate_iv_rank": 9}) == [
        {"reason": "gate_iv_rank", "sessions": 9},
        {"reason": "no_signal", "sessions": 4},
    ]


def test_a_change_is_a_key_of_the_stored_automation_never_the_switch_or_a_note():
    before = {"enabled": False, "note": "a", "exit": {"stop": 1.5}, "gates": {"iv_rank": [20, 60]}}
    after = {"enabled": True, "note": "b", "exit": {"stop": 2.0}, "gates": {"iv_rank": [20, 60], "skew": 6.0}}
    assert ac.changes(before, after) == [
        {"key": "exit.stop", "before": 1.5, "after": 2.0},
        {"key": "gates.skew", "before": None, "after": 6.0},
    ]
    assert ac.changes(None, after) == []


def _write(d, name, generated, arm, trades=TRADES, **over):
    d.mkdir(parents=True, exist_ok=True)
    doc = {"name": name, "symbol": "SPX", "source": "recorded-0dte", "licensed": False,
           "generated_at": generated,
           "arms": {"mine": arm}, "summary": {"mine": {"sessions": 40, "trades": len(trades), "net": 10.0,
           "reasons": {"entered": 4, "no_signal": 36}}}, "trades": trades, **over}  # fmt: skip
    (d / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_the_list_carries_each_runs_sparkline_and_what_it_changed(tmp_path, monkeypatch):
    own = tmp_path / "own"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    _write(own, "builder-mine-2611151730", "2026-11-15T17:30", {"exit": {"stop": 1.5}})
    _write(own, "builder-mine-2611161730", "2026-11-16T17:30", {"exit": {"stop": 2.0}})
    runs = readout.automation_runs("mine")["runs"]
    assert [r["run"] for r in runs] == ["builder-mine-2611161730", "builder-mine-2611151730"]
    assert runs[0]["changes"] == [{"key": "exit.stop", "before": 1.5, "after": 2.0}]
    assert runs[1]["changes"] == []
    assert runs[0]["spark"][-1] == pytest.approx(10.0) and runs[0]["net"] == pytest.approx(10.0)
    assert "trades" not in runs[0]


def test_one_run_reads_whole_and_an_unknown_one_is_refused(tmp_path, monkeypatch):
    lic = tmp_path / "lic"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: lic if licensed else tmp_path / "own")
    _write(lic, "builder-mine-2611151730", "2026-11-15T17:30", {"exit": {"stop": 1.5}})
    _write(lic, "builder-mine-2611161730", "2026-11-16T17:30", {"exit": {"stop": 2.0}})
    out = readout.automation_run("mine", "builder-mine-2611161730")
    assert out["ok"] is True and out["licensed"] is True and out["previous"] == "builder-mine-2611151730"
    assert out["tiles"]["trades"] == 4 and out["skips"] == [{"reason": "no_signal", "sessions": 36}]
    assert [t["exit_session"] for t in out["trades"]] == [
        "2025-03-03",
        "2025-06-02",
        "2026-01-02",
        "2026-02-02",
    ]
    assert out["changes"] == [{"key": "exit.stop", "before": 1.5, "after": 2.0}]
    assert readout.automation_run("mine", "builder-mine-2611171730")["ok"] is False
    assert readout.automation_run("../x", "builder-mine-2611161730")["ok"] is False


def test_trades_closing_the_same_session_are_ordered_by_their_minute():
    late = _t("2025-03-03", "2025-03-03", 5.0, minute=930)
    early = _t("2025-03-03", "2025-03-03", -5.0, minute=600)
    clock = _t("2025-03-03", "2025-03-03", 1.0, minute="12:00")
    assert [t["net"]["verdict"] for t in ac.ordered([late, clock, early])] == [-5.0, 1.0, 5.0]


def test_a_quarter_counts_only_with_enough_sessions_and_trades_fall_in_their_exit_quarter():
    q = ac.quarters(TRADES, min_sessions=1)
    assert [r["quarter"] for r in q["rows"]] == ["2025-Q1", "2025-Q2", "2026-Q1"]
    # the 2025-12-30 entry closed 2026-01-02, so it is 2026-Q1's, beside the 02-02 trade
    assert q["rows"][2] == {"quarter": "2026-Q1", "trades": 2, "sessions": 2, "net": -10.0, "counted": True}
    assert q["counted"] == 3 and q["profitable"] == 1
    thin = ac.quarters(TRADES, min_sessions=2)
    assert thin["counted"] == 1 and thin["profitable"] == 0
    assert [r["counted"] for r in thin["rows"]] == [False, False, True]


def test_cost_stress_scales_fees_and_slippage_but_never_settlement():
    reads = ac.robustness_reads(TRADES)
    rows = {r["multiplier"]: r["mean_net"] for r in reads["cost_stress"]["rows"]}
    # costs per trade: fees 1.3 + slippage 0.5 = 1.8; the 12.0 settlement does not scale
    assert rows[1.0] == pytest.approx(2.5)
    assert rows[1.5] == pytest.approx(2.5 - 0.5 * 1.8)
    assert rows[2.0] == pytest.approx(2.5 - 1.8)
    assert reads["cost_stress"]["survives"] is True


def test_best_sessions_are_exit_sessions_and_a_short_run_is_too_thin_to_bootstrap():
    reads = ac.robustness_reads(TRADES)
    assert reads["best_sessions"]["insufficient"] is True  # 4 sessions, k = 5
    assert reads["drawdown"]["insufficient"] is True and reads["drawdown"]["actual"] == pytest.approx(130.0)
    many = [_t(f"2025-{1 + i // 20:02d}-{1 + i % 20:02d}", f"2025-{1 + i // 20:02d}-{1 + i % 20:02d}",
               (60.0 if i % 3 else -100.0)) for i in range(120)]  # fmt: skip
    reads = ac.robustness_reads(many)
    best = reads["best_sessions"]
    assert best["n"] == 120 and len(best["sessions"]) == 5 and best["rests_on_best"] is False
    dd = reads["drawdown"]
    assert (
        dd["evidence_trades"] == 120
        and dd["horizon"] == 120
        and dd["resamples"] == ac.card_resamples(120) == ac.CARD_RESAMPLES
    )
    assert ac.card_resamples(2500) == 400 and ac.card_resamples(10_000) == ac.CARD_RESAMPLES_FLOOR
    assert 0 < dd["drawdown_reduce"] <= dd["drawdown_block"]
    assert dd["actual"] == pytest.approx(-ac.max_drawdown(many))


def test_the_card_carries_the_robustness_reads(tmp_path, monkeypatch):
    own = tmp_path / "own"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    _write(own, "builder-mine-2611161730", "2026-11-16T17:30", {"exit": {"stop": 2.0}})
    out = readout.automation_run("mine", "builder-mine-2611161730")
    assert set(out["robustness"]) == {"best_sessions", "cost_stress", "drawdown", "quarters"}


def test_the_fill_model_sets_each_kinds_net_side_by_side_and_says_how_each_close_was_read():
    trades = [
        {**_t("2026-01-05", "2026-01-05", 10.0), "exit_kind": "time"},
        {**_t("2026-01-06", "2026-01-06", -20.0), "exit_kind": "time", "estimated": True},
        {**_t("2026-01-07", "2026-01-07", 5.0), "exit_kind": "stop"},
        {**_t("2026-01-08", "2026-01-09", -30.0), "exit_kind": "settlement", "floor_settled": True},
        {**_t("2026-01-09", "2026-01-09", 7.0), "exit_kind": "settlement"},
    ]
    got = ac.fill_model(trades)
    assert got["net"] == {
        "mid": pytest.approx(-28.0 + 2.5),
        "verdict": -28.0,
        "stress": pytest.approx(-28.0 - 2.5),
    }
    by = {r["kind"]: r for r in got["closes"]}
    assert [r["kind"] for r in got["closes"]] == ["settlement", "time", "stop"]  # most trades first
    assert by["time"] == {"kind": "time", "trades": 2, "net": -10.0, "quoted": 1, "estimated": 1,
                          "floor_settled": 0, "settled": 0}  # fmt: skip
    assert (by["settlement"]["floor_settled"], by["settlement"]["settled"], by["settlement"]["quoted"]) == (
        1,
        1,
        0,
    )
    assert sum(r["net"] for r in got["closes"]) == pytest.approx(got["net"]["verdict"])


def test_the_kinds_are_the_engines():
    from cherrypick.automations import pricing

    assert set(ac.KINDS) == set(pricing.KINDS)


def test_the_card_carries_the_entries_the_fill_model_the_exit_rules_and_the_sizing(tmp_path, monkeypatch):
    own = tmp_path / "own"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    _write(own, "builder-mine-2611151730", "2026-11-15T17:30", {"exit": {"stop": 1.5}})
    old = readout.automation_run("mine", "builder-mine-2611151730")
    assert old["entries"] is None and old["sizing"] == "as_saved"  # written before either existed
    assert old["exit_rules"] == {"stop": 1.5} and old["fill_model"]["net"]["verdict"] == pytest.approx(10.0)
    summary = {"mine": {"sessions": 40, "reasons": {"entered": 4, "no_far_expiry": 36}, "entered": 4,
               "available": 40, "entries": {"passed_over": 0, "share": 0.1, "floor": 0.5, "lost": [],
               "warning": "entered 4 of the 40 sessions open to it"}}}  # fmt: skip
    arm = {"exit": {"stop": 2.0}, "size": {"allocation_pct": 5}}
    _write(own, "builder-mine-2611161730", "2026-11-16T17:30", arm, summary=summary, sizing="one_contract")
    card = readout.automation_run("mine", "builder-mine-2611161730")
    assert card["sizing"] == "one_contract" and card["saved_size"] == {"allocation_pct": 5}
    assert card["entries"]["available"] == 40 and card["entries"]["warning"].startswith("entered 4")
    (newest, _older) = readout.automation_runs("mine")["runs"]
    assert newest["sizing"] == "one_contract" and newest["entry_warning"].startswith("entered 4")
    assert _older["sizing"] == "as_saved" and _older["entry_warning"] is None


def test_the_card_answers_beats_a_random_entry_from_the_placebo_file_beside_the_run(tmp_path, monkeypatch):
    from cherrypick.backtest import placebo

    lic = tmp_path / "lic"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: lic if licensed else tmp_path / "own")
    _write(lic, "builder-mine-2611151730", "2026-11-15T17:30", {"exit": {"stop": 1.5}})
    assert readout.automation_run("mine", "builder-mine-2611151730")["placebo"] is None
    _write(lic, "builder-mine-2611161730", "2026-11-16T17:30", {"entry": {"kind": "orb", "minutes": 30}})
    run = "builder-mine-2611161730"
    assert readout.automation_run("mine", run)["placebo"]["answer"] == placebo.NOT_RUN
    doc = {"kind": placebo.KIND, "arms": {"mine": {"answer": placebo.YES}}}
    (lic / f"{run}{placebo.SUFFIX}").write_text(json.dumps(doc), encoding="utf-8")
    assert readout.automation_run("mine", run)["placebo"] == {"answer": placebo.YES}


def test_the_card_carries_the_automation_the_run_ran_with(tmp_path, monkeypatch):
    """Compare › settings words a run as it ran, never as the automation is saved today (#1733)."""
    own = tmp_path / "own"
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "lic" if licensed else own)
    arm = {"symbol": "SPX", "exit": {"stop": 1.5}, "legs": [{"name": "short_put", "action": "STO"}]}
    _write(own, "builder-mine-2611151730", "2026-11-15T17:30", arm)
    assert readout.automation_run("mine", "builder-mine-2611151730")["spec"] == arm
    _write(own, "builder-mine-2611161730", "2026-11-16T17:30", arm, arms={})
    assert readout.automation_run("mine", "builder-mine-2611161730")["spec"] is None

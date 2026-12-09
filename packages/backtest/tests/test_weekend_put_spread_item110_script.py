"""Item 110's script (weekend_put_spread_item110.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from cherrypick.core import fees

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "weekend_put_spread_item110",
    Path(__file__).resolve().parents[1] / "scripts" / "weekend_put_spread_item110.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def q(bid, ask, delta, und=5000.0):
    return {"bid": bid, "ask": ask, "delta": delta, "underlying": und}


def chain(und=5000.0):
    """Puts at 4950..4990 by 5: the 4985 put is the 0.40 one, the 4960 put 25 under it."""
    deltas = {
        4950: -0.20,
        4955: -0.22,
        4960: -0.25,
        4965: -0.28,
        4970: -0.31,
        4975: -0.34,
        4980: -0.37,
        4985: -0.40,
        4990: -0.43,
    }
    out = {}
    for k, d in deltas.items():
        mid = 10.0 + (k - 4950) * 0.3
        out[(float(k), "P")] = q(mid - 0.5, mid + 0.5, d, und)
    out[(5010.0, "P")] = q(20.0, 21.0, -0.60, und)  # above spot: never the short
    return out


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_nothing_is_fetched_the_smoke_runs_first():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_costs_are_cores_defaults_not_the_home_config():
    assert m.COSTS == {}


@pytest.mark.parametrize(
    ("day", "exp", "kind"),
    [
        ("2024-10-18", "2024-10-21", "weekend"),  # Friday to Monday
        ("2024-03-28", "2024-04-01", "weekend"),  # Thursday before Good Friday
        ("2024-08-30", "2024-09-03", "weekend"),  # Labor Day weekend
        ("2024-10-16", "2024-10-17", "weeknight"),
        ("2024-11-27", "2024-11-29", "weeknight"),  # Thanksgiving: no Saturday inside
        ("2024-11-29", "2024-12-02", None),  # the day after Thanksgiving closes early
        ("2024-10-18", "2024-10-22", None),  # not the next session's expiry
    ],
)
def test_entry_kind(day, exp, kind):
    assert m.entry_kind(day, exp) == kind


def test_pick_short_takes_the_put_nearest_minus_040_below_spot():
    assert m.pick_short(chain(), 5000.0, 0.40) == 4985.0


def test_pick_short_skips_a_one_sided_quote():
    c = chain()
    c[(4985.0, "P")] = q(None, 15.0, -0.40)
    assert m.pick_short(c, 5000.0, 0.40) in (4980.0, 4990.0)


def test_the_spread_is_long_the_index():
    # The control's sign: a short put spread gains when the index rises, so its delta is positive.
    legs = m.spread_legs(4985.0, 25)
    qs = m.quotes_for(chain(), legs)
    assert m.position_delta(qs, legs) == pytest.approx(100 * (0.40 - 0.25))


def test_settled_above_the_short_keeps_the_credit_less_the_open_cost():
    c = chain()
    t = m.trade({"15:50": c}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    credit = (c[(4985.0, "P")]["bid"] + c[(4985.0, "P")]["ask"]) / 2 - (
        c[(4960.0, "P")]["bid"] + c[(4960.0, "P")]["ask"]
    ) / 2
    fee = fees.ic_open_fee("SPX", 1, legs=2, sell_legs=1, ndigits=4)
    assert t["arms"]["settle"]["net"] == pytest.approx(round(credit * 100 - fee, 2))
    assert t["bp"] == pytest.approx((25 - credit) * 100)
    assert t["arms"]["buyback_0935"] is None


def test_settled_under_the_long_loses_the_width_and_pays_two_settlements():
    t = m.trade({"15:50": chain()}, {}, 4900.0, at="15:50", delta=0.40, width=25, fill="mid")
    s = t["arms"]["settle"]
    fee = fees.ic_open_fee("SPX", 1, legs=2, sell_legs=1, ndigits=4)
    assert s["net"] == pytest.approx(round(-t["bp"] - fee - 2 * fees.ASSIGNMENT_FEE_PER_SETTLEMENT, 2))


def test_the_model_fill_charges_cores_slippage():
    mid = m.trade({"15:50": chain()}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    model = m.trade({"15:50": chain()}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="model")
    slip = fees.slippage_dollars([chain()[(4985.0, "P")], chain()[(4960.0, "P")]], 1, {}, symbol="SPX")
    assert slip > 0
    assert model["arms"]["settle"]["net"] == pytest.approx(mid["arms"]["settle"]["net"] - slip)


def test_the_buyback_takes_the_first_mark_quoting_both_legs():
    later = chain(und=5050.0)
    path = {"09:35": {(4985.0, "P"): later[(4985.0, "P")]}, "09:40": later}
    t = m.trade({"15:50": chain()}, path, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    b = t["arms"]["buyback_0935"]
    assert b["how"] == "bought 09:40"
    assert b["s1"] == 5050.0


def test_kit_row_finances_the_entry_delta_to_the_arms_exit():
    t = m.trade({"15:50": chain()}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    row = m.kit_row("2024-10-18", "2024-10-21", t, "settle", 0.05)
    assert row["days"] == 3
    assert row["financed"] == pytest.approx(round(t["delta"] * 100.0 + t["bp"] * 0.05 * 3 / 365, 2))
    assert row["financed"] > 0


def test_an_entry_is_unpriced_for_an_arm_when_it_or_that_arms_exit_was_skipped():
    weekends = [("2024-10-18", None), ("2024-10-25", None), ("2024-11-01", None)]
    skips = {"2024-10-18": "no chain", "2024-10-25:buyback_0935": "no quote"}
    got = m.unpriced(weekends, skips)
    assert set(got) == set(m.ARMS)
    assert got["settle"]["skipped"] == ["2024-10-18"]
    assert got["buyback_0935"]["skipped"] == ["2024-10-18", "2024-10-25"]
    assert all(c["eligible"] == ["2024-10-18", "2024-10-25", "2024-11-01"] for c in got.values())


def test_holm_and_the_coverage_floor_are_declared_in_the_rule():
    # The values the script's own gates held before they moved into the kit (#1565).
    assert m.RULE["holm"] == {"alpha": 0.05, "bars": ["capital", "delta"]}
    assert m.RULE["coverage"] == {"max_skipped_share": 0.10}


def test_a_long_leg_without_a_delta_is_skipped_not_a_crash():
    c = chain()
    c[(4960.0, "P")] = {**c[(4960.0, "P")], "delta": None}
    t = m.trade({"15:50": c}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    assert t == {"skip": "long put not two-sided or without a delta"}


def test_an_entry_without_a_spot_is_skipped():
    t = m.trade({"15:50": chain(und=None)}, {}, 5100.0, at="15:50", delta=0.40, width=25, fill="mid")
    assert t == {"skip": "no spot at entry"}


def test_the_fingerprint_moves_with_a_settlement_close():
    sessions = {"2024-10-18": ({"15:50": chain()}, {})}
    entries = [("2024-10-18", "2024-10-21")]
    a = m.fingerprint(sessions, {"2024-10-21": 5100.0}, entries)
    b = m.fingerprint(sessions, {"2024-10-21": 5101.0}, entries)
    assert a["sha256"] != b["sha256"]


# --------------------------------------------------------------------------- the result's shape

MARKET = ({}, {})  # no SPY or VIX closes: the long run's market words stay empty, nothing local is read


def _days(start: str, n: int) -> list[str]:
    from datetime import date

    from cherrypick.core import calendar as cal

    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d = cal.next_trading_day(d)
    return out


DESIGN = _days("2023-01-03", 220)
HOLDOUT = _days("2025-01-02", 90)


def _rows(dates, net):
    return [
        {"date": d, "net": net(i), "cost": 3.0, "bp": 2000.0, "days": 3, "rate": 0.05, "financed": 1.0}
        for i, d in enumerate(dates)
    ]


def _fills(net_design, net_holdout):
    rows = _rows(DESIGN, net_design) + _rows(HOLDOUT, net_holdout)
    return {f: {a: list(rows) for a in m.ARMS} for f in m.FILLS}


def _failing():
    """Both arms lose in design, so the bars leave the holdout unread; the holdout rows win."""
    return _fills(lambda i: -40.0 + i % 7, lambda i: 90.0 + i % 5)


def _passing():
    return _fills(lambda i: 60.0 + (i % 9) - 4, lambda i: 60.0 + (i % 9) - 4)


def _doc(by_fill):
    weekends = [(d, None) for d in DESIGN + HOLDOUT]
    other = {a: by_fill[m.VERDICT_FILL][a] for a in m.ARMS}
    return m.document(
        by_fill=by_fill, skips={}, neighbours={"delta=0.3": other}, placebo=other, placebo_skips={},
        weekends=weekends, prior_vix={}, inputs={"sha256": "x"}, market=MARKET,
    )  # fmt: skip


def test_the_verdict_is_the_kits_on_the_verdict_fill():
    by_fill = _failing()
    doc = _doc(by_fill)
    weekends = [(d, None) for d in DESIGN + HOLDOUT]
    block = kit_rule.evaluate(m.RULE, by_fill[m.VERDICT_FILL], coverage=m.unpriced(weekends, {}))
    assert doc["verdict"] == block["verdict"]
    assert set(doc["verdict"].values()) == {"fail"}


def test_every_arm_carries_its_why_beside_the_kits_word():
    doc = _doc(_failing())
    for a in m.ARMS:
        assert doc["arms"][a]["why"] and "\n" not in doc["arms"][a]["why"]
        assert doc["arms"][a]["verdict"] == doc["bars"]["arms"][a]["verdict"]


def test_nothing_reported_shows_a_holdout_the_verdict_did_not_read():
    doc = _doc(_failing())
    rep = doc["reported"]
    for a in m.ARMS:
        assert set(rep["described"][a]["year"]) == {d[:4] for d in DESIGN}
        assert rep["fills"]["mid"][a]["n"] == len(DESIGN)
        assert rep["neighbours"]["delta=0.3"][a]["n"] == len(DESIGN)
        assert rep["weeknight_placebo"][a]["n"] == len(DESIGN)
        assert doc["long_run"]["arms"][a]["left_out"], "the long run names the part it left out"


def test_a_holdout_the_verdict_read_is_reported_with_the_rest():
    doc = _doc(_passing())
    for a in m.ARMS:
        assert "2025" in doc["reported"]["described"][a]["year"]
        assert doc["long_run"]["arms"][a]["left_out"] == []
        assert set(doc["long_run"]["arms"][a]) >= {"years", "all"}


def test_the_rows_file_holds_the_judged_rows_of_every_fill_only():
    by_fill = _failing()
    doc = _doc(by_fill)
    lines = m.trade_lines(doc, by_fill)
    head, rest = lines[0], lines[1:]
    assert head["inputs"] == doc["inputs"] and head["verdict_fill"] == m.VERDICT_FILL
    assert head["fills"] == list(m.FILLS) and all(w["judged"] for w in head["windows"])
    assert rest and all(r["date"] < m.RULE["splits"][0] for r in rest), "no unread holdout row"
    assert {r["arm"] for r in rest} == set(m.ARMS) and {r["fill"] for r in rest} == set(m.FILLS)


@pytest.mark.parametrize("make", [_failing, _passing])
def test_compare_can_read_the_result_and_its_rows(make, tmp_path):
    import json

    from cherrypick.backtest.study import compare
    from cherrypick.backtest.study import rows as kit_rows

    by_fill = make()
    doc = _doc(by_fill)
    (tmp_path / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(tmp_path, m.trade_lines(doc, by_fill), smoke=False)
    assert compare.load(tmp_path)["head"]["inputs"] == doc["inputs"]


def test_the_correction_log_names_the_new_shape():
    entry = m.REPLAY_CORRECTIONS[-1]
    assert len(m.REPLAY_CORRECTIONS) == 3 and entry["before_read"] is False
    for word in ("why", "long_run", "trades.jsonl"):
        assert word in entry["what"]


def test_the_studies_board_reads_the_correction_log():
    studyversion = pytest.importorskip("cherrypick.orchestrator.studyversion")  # not in backtest's own CI
    assert studyversion.corrections(Path(m.__file__)) == list(m.REPLAY_CORRECTIONS)


def _store(folder):
    """An invented time-warp store and closes store: two weekends and one weeknight."""
    import sqlite3

    entries = [("2024-10-18", "2024-10-21"), ("2024-10-25", "2024-10-28"), ("2024-10-16", "2024-10-17")]
    tw = sqlite3.connect(folder / m.WINDOW["store"])
    tw.execute("CREATE TABLE fetched (day TEXT, expiration TEXT)")
    tw.execute(
        "CREATE TABLE quotes (day TEXT, leg TEXT, ts TEXT, strike REAL, right TEXT, bid REAL, ask REAL,"
        " delta REAL, underlying REAL)"
    )
    for day, exp in entries:
        tw.execute("INSERT INTO fetched VALUES (?, ?)", (day, exp))
        for (k, r), q_ in chain().items():
            tw.execute(
                "INSERT INTO quotes VALUES (?,?,?,?,?,?,?,?,?)",
                (day, "entry", f"{day} 15:50:00", k, r, q_["bid"], q_["ask"], q_["delta"], q_["underlying"]),
            )
    tw.commit()
    tw.close()
    spx = sqlite3.connect(folder / m.WINDOW["closes"])
    spx.execute("CREATE TABLE daily_closes (symbol TEXT, trade_date TEXT, close REAL)")
    for _day, exp in entries:
        spx.execute("INSERT INTO daily_closes VALUES ('SPX', ?, 5100.0)", (exp,))
    spx.commit()
    spx.close()


def test_a_smoke_writes_no_rows_file_and_a_study_does(tmp_path, monkeypatch):
    import json

    from cherrypick.core import volindex

    from cherrypick.backtest import licensing, paths, settings
    from cherrypick.backtest.study import longrun

    _store(tmp_path)
    monkeypatch.setattr(settings, "load", lambda _p: {})
    monkeypatch.setattr(licensing, "status", lambda _s: {"active": True})
    monkeypatch.setattr(paths, "vendor_dir", lambda _s: tmp_path)
    monkeypatch.setattr(volindex, "closes", lambda _name: {})
    monkeypatch.setattr(longrun, "market_closes", lambda *a: {})
    monkeypatch.setattr(m, "_rate_reader", lambda: lambda _d: 0.05)
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    out = tmp_path / "smoke" / "smoke.json"
    assert m.main(["study", "--smoke", "--out", str(out)]) == 0
    assert not (out.parent / "trades.jsonl").exists()
    out = tmp_path / "study" / "results.json"
    assert m.main(["study", "--out", str(out)]) == 0
    lines = (out.parent / "trades.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["inputs"] == json.loads(out.read_text(encoding="utf-8"))["inputs"]

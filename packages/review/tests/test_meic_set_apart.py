"""MEIC's return on risk is the arms' own (#1762), as the console's MEIC figures are since #1738: the
sampling arm `control` and the past advisor arms (`advised:<experiment>`) are set apart, each on a line
of its own, and the whole ledger still adds up from the lines."""

import json
import sqlite3

import pytest

from cherrypick.review import facts, render, trends

DAY = "2026-12-04"


def _meic_db(path, rows):
    """A MEIC ledger: (arm, pnl, fees, net credit) per condor, 5 wide, one lot, settled on DAY."""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, arm TEXT, pnl REAL, fees REAL, exit_time TEXT,"
        " wing_width REAL, net_credit REAL, quantity INTEGER)"
    )
    conn.executemany(
        "INSERT INTO ic_trades VALUES ('SPX', ?, ?, ?, ?, 5.0, ?, 1)",
        [(arm, pnl, fees, f"{DAY}T16:00:00", credit) for arm, pnl, fees, credit in rows],
    )
    conn.commit()
    conn.close()


# capital = (5 - credit) x 100: bp-25k 400 + 300, unrecorded arm 400, control 2 x 400, advised 400.
ROWS = [
    ("bp-25k", 31.0, 1.0, 1.0),  # net 30
    ("bp-25k", -19.0, 1.0, 2.0),  # net -20
    (None, 11.0, 1.0, 1.0),  # net 10: an unrecorded arm stays with the arms
    ("control", 401.0, 1.0, 1.0),  # net 400
    ("control", 201.0, 1.0, 1.0),  # net 200
    ("advised:entry-window-1330", -99.0, 1.0, 1.0),  # net -100
]


@pytest.fixture
def meic(tmp_path):
    db = tmp_path / "paper_trades.db"
    _meic_db(db, ROWS)
    return facts.build_module_facts("meic", DAY, db_path=db)


def test_meic_return_on_risk_is_the_arms_alone(meic):
    assert meic["return"]["net"] == 20.0
    assert meic["return"]["capital_at_risk"] == 1100.0
    assert meic["return"]["on_max_risk"] == round(20.0 / 1100.0, 6)
    assert meic["return"]["capital_coverage"] == "3/3"
    assert meic["pooled"]["return"] == meic["return"]
    assert (meic["pooled"]["closed"], meic["pooled"]["wins"], meic["pooled"]["losses"]) == (3, 2, 1)


def test_each_set_apart_group_is_a_line_of_its_own(meic):
    lines = meic["set_apart"]
    assert list(lines) == ["advised", "control"]
    assert lines["control"]["arms"] == ["control"]
    assert (lines["control"]["closed"], lines["control"]["net"]) == (2, 600.0)
    assert lines["control"]["return"]["on_max_risk"] == 0.75
    assert lines["advised"]["arms"] == ["advised:entry-window-1330"]
    assert lines["advised"]["net"] == -100.0


def test_the_lines_add_up_to_the_whole_ledger(meic):
    """`results` stays the whole ledger; the pooled arms and every set-apart line make it up."""
    lines = [meic["pooled"], *meic["set_apart"].values()]
    for field in ("closed", "gross", "cost", "fees", "net", "wins", "losses"):
        assert sum(g[field] for g in lines) == pytest.approx(meic["results"][field]), field
    assert meic["results"]["net"] == 520.0
    # Each line carries the cost split the results do (money-layout.md), not a lump cost alone.
    for line in lines:
        assert {"fees", "settlement", "settlement_unrecorded", "slippage", "slippage_basis"} <= line.keys()


def test_a_session_nothing_was_set_apart_in_has_no_set_apart_line(tmp_path):
    db = tmp_path / "paper_trades.db"
    _meic_db(db, ROWS[:2])
    got = facts.build_module_facts("meic", DAY, db_path=db)
    assert got["set_apart"] == {}
    assert got["return"]["net"] == got["results"]["net"]


def test_only_meic_and_earnings_set_arms_apart():
    assert [m for m, spec in facts.MODULES.items() if spec.get("set_apart")] == ["meic", "earnings"]


@pytest.mark.parametrize(
    ("arm", "group"),
    [
        ("control", "control"),
        ("Control", None),
        ("advised:entry-window-1330", "advised"),
        ("advised:", "advised"),
        ("ADVISED:x", None),
        ("my-advised:x", None),
        ("control-2", None),
        ("bp-25k", None),
        ("unassigned", None),
        ("", None),
    ],
)
def test_the_rule_names_control_and_the_advised_arms_case_sensitively(arm, group):
    assert facts.meic_set_apart_group(arm) == group


# --------------------------------------------------------------------------- the trend and the render


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(facts._paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(facts._paths, "facts_path", lambda s: tmp_path / f"eod-{s}.json")
    return tmp_path


def _write_set(store, session, meic):
    (store / f"eod-{session}.json").write_text(
        json.dumps({"session": session, "status": "final", "fact_version": 11, "modules": {"meic": meic}}),
        encoding="utf-8",
    )


def test_the_trend_return_is_the_arms_even_across_sets_that_pooled_every_arm(store, meic):
    """A v10 set's MEIC `return` pooled control in; the trend reads the arm rows through the rule, so a
    window spanning both definitions is the arms' throughout."""
    v10 = {k: v for k, v in meic.items() if k not in ("pooled", "set_apart")}
    v10["return"] = facts._returns([{"net_pnl": 520.0, "capital": 2300.0}])  # every arm, as v10 wrote it
    _write_set(store, "2026-12-03", v10)
    _write_set(store, DAY, meic)
    t = trends.trend("meic", DAY)
    assert t["net"] == 1040.0  # the whole ledger, both sessions
    assert t["return_net"] == 40.0
    assert t["capital_at_risk"] == 2200.0
    assert t["on_max_risk"] == round(40.0 / 2200.0, 6)


def test_a_module_without_a_rule_reads_its_own_return_over_its_whole_net(store, meic):
    """The same block filed under flies, which sets nothing apart: its trend is the module's as before."""
    (store / f"eod-{DAY}.json").write_text(
        json.dumps({"session": DAY, "status": "final", "fact_version": 11, "modules": {"flies": meic}}),
        encoding="utf-8",
    )
    t = trends.trend("flies", DAY)
    assert t["return_net"] == t["net"] == 520.0
    assert t["capital_at_risk"] == 1100.0


def test_the_render_puts_each_group_on_a_row_of_its_own(store, meic):
    _write_set(store, DAY, meic)
    text = render.render(DAY)
    # Each row its own line's figures: closed, net, capital at risk, return on risk, wins, raw n, events.
    assert "| meic (arms) | 3 | 20.00 | 1,100.00 | 1.8% | 2 | 3 | 1 |" in text
    assert "| meic · control | 2 | 600.00 | 800.00 | 75.0% | 2 | 2 | 1 |" in text
    assert "| meic · advised | 1 | -100.00 | 400.00 | -25.0% | 0 | 1 | 1 |" in text
    assert "| meic | 6 |" not in text
    assert "**meic** is split" in text


def test_the_trend_counts_the_arms_and_each_group_set_apart(store, meic):
    """#1779: the window's closed, net and win rate for MEIC's pooled arms and for each group on its own,
    from the arm rows, so a set that pooled every arm reads the same way."""
    v10 = {k: v for k, v in meic.items() if k not in ("pooled", "set_apart")}
    _write_set(store, "2026-12-03", v10)
    _write_set(store, DAY, meic)
    t = trends.trend("meic", DAY)
    assert t["arms"] == {"closed": 6, "net": 40.0, "wins": 4, "win_rate": round(4 / 6, 4)}
    assert t["set_apart"] == {
        "advised": {
            "arms": ["advised:entry-window-1330"],
            "closed": 2,
            "net": -200.0,
            "wins": 0,
            "win_rate": 0.0,
        },
        "control": {"arms": ["control"], "closed": 4, "net": 1200.0, "wins": 4, "win_rate": 1.0},
    }
    assert (t["closed"], t["net"]) == (12, 1040.0)  # the whole ledger stays in the trend
    assert (trends.trend("flies", DAY)["arms"], trends.trend("flies", DAY)["set_apart"]) == (None, {})


def test_the_trend_row_is_the_arms_with_each_group_set_apart_beneath(store, meic):
    # The whole ledger's win rate made to differ from the arms' 2 of 3.
    _write_set(store, DAY, {**meic, "results": {**meic["results"], "wins": 5}})
    trend = render.render(DAY).split("## Trend", 1)[1]
    row = next(line for line in trend.splitlines() if line.startswith("| meic |"))
    assert "| 3 | 20.00 | 66.7% |" in row
    assert (
        "- meic, set apart: **advised** (advised:entry-window-1330) — 1 closed, -100.00, win rate 0.0%"
        in trend
    )
    assert "- meic, set apart: **control** (control) — 2 closed, 600.00, win rate 100.0%" in trend

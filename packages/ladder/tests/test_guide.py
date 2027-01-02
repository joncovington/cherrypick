"""guide: the help tab's settings, read as the loops read them, and its made-up week."""

import json
from pathlib import Path

import pytest

from cherrypick.ladder import cli, guide, live_gates, rules

EXAMPLE = json.loads((Path(__file__).parents[1] / "config.example.json").read_text(encoding="utf-8"))


@pytest.fixture
def cfg():
    """The shipped settings, with invented sizes where a figure is read back."""
    out = json.loads(json.dumps(EXAMPLE))
    out["names"] = {"SEMX": {}, "TRIQ": {"lot_dollars": 700}}
    out["live"].update(
        symbols=["SEMX"], lot_dollars=210, max_open_lots=2, max_open_lots_total=3, max_open_dollars=640,
        max_open_lots_per_group=1, drawdown_breaker_frac=0.25, correlated_groups={"g": ["TRIQ", "OTHR"]},
    )  # fmt: skip
    return out


def test_the_weeks_rows_add_up_to_the_cent():
    x = guide.example()
    for lot in x["lots"]:
        assert round(lot["entry_value"] + lot["exit_value"], 2) == lot["gross_pnl"]
        assert (
            round(lot["gross_pnl"] - lot["fees"] - lot["settlement"] - lot["slippage"], 2) == lot["net_pnl"]
        )
    held = [lot for lot in x["lots"] if lot["sell"] is None]
    assert x["open_fees"] == round(sum(lot["fees"] for lot in held), 2) > 0
    assert round(x["sold_net"] + sum(lot["gross_pnl"] for lot in held) - x["open_fees"], 2) == x["total"]


def test_the_week_tells_its_story_one_lot_sold_for_a_gain_and_the_loss_in_the_two_still_open():
    x = guide.example()
    assert [(lot["name"], lot["shares"], lot["buy"], lot["sell"]) for lot in x["lots"]] == [
        ("A", 21, 46.50, 48.36),
        ("B", 23, 42.78, None),
        ("C", 25, 39.43, None),
    ]
    assert x["sold_net"] > 0 > x["total"]


def test_the_weeks_lots_are_bought_and_sold_where_its_price_line_is():
    x = guide.example()
    path = x["path"]

    def price(at):
        for (a, p), (b, q) in zip(path, path[1:], strict=False):
            if a <= at <= b and b > a:
                return p + (q - p) * (at - a) / (b - a)
        raise AssertionError(at)

    for lot in x["lots"]:
        assert price(lot["bought_at"]) == pytest.approx(lot["buy"], abs=0.01)
        assert lot["buy"] == x["days"][int(lot["bought_at"])]["steps"][0]
        if lot["sell"] is not None:
            assert price(lot["sold_at"]) == pytest.approx(lot["sell"], abs=0.01)
            assert lot["sold_at"] > lot["bought_at"]
    # No other step was reached: every day's low is above its first unfilled step.
    for n, day in enumerate(x["days"]):
        low = min(p for at, p in path if n <= at < n + 1)
        filled = sum(1 for lot in x["lots"] if int(lot["bought_at"]) == n)
        assert low > day["steps"][filled]


def test_the_week_is_the_rules_own_whatever_the_settings_say(cfg):
    cfg["defaults"].update(drop=0.11, gain=0.09, lot_dollars=50)
    x = guide.guide(cfg)["example"]
    assert x == guide.example()
    assert (x["drop"], x["gain"]) == (rules.DROP, rules.GAIN)


def test_paper_is_read_as_the_loop_reads_it(cfg):
    p = guide.guide(cfg)["paper"]
    assert [a["arm"] for a in p["arms"]] == ["chain", "once", "decay", "session"]
    assert [b["entry"] for b in p["buys"]] == ["once", "chain", "session"]
    assert p["funds"] == [
        {"symbol": "SEMX", "lot_dollars": 1000.0, "max_open_lots": 3, "drop": 0.07, "gain": 0.04},
        {"symbol": "TRIQ", "lot_dollars": 700.0, "max_open_lots": 3, "drop": 0.07, "gain": 0.04},
    ]
    assert (p["drop"], p["gain"], p["max_open_lots_total"]) == (0.07, 0.04, 6)


def test_a_figure_the_arms_do_not_share_is_none_never_one_of_them(cfg):
    cfg["arms"]["chain"].update(drop=0.1, lot_dollars=400)
    p = guide.guide(cfg)["paper"]
    assert p["drop"] is None
    assert {b["entry"]: b["drop"] for b in p["buys"]} == {"once": 0.07, "chain": 0.1, "session": 0.07}
    # A fund's own size is laid over every arm alike, so only the other fund differs.
    assert [f["lot_dollars"] for f in p["funds"]] == [None, 700.0]


def test_a_fund_with_its_own_levels_leaves_no_one_figure_to_state(cfg):
    for arm in ("chain", "once", "decay"):
        cfg["arms"][arm]["levels"] = {"SEMX": {"drop": 0.04}}
    p = guide.guide(cfg)["paper"]
    assert (p["drop"], p["gain"]) == (None, 0.04)
    assert {b["entry"]: b["drop"] for b in p["buys"]} == {"once": None, "chain": None, "session": 0.07}
    assert [(f["drop"], f["gain"]) for f in p["funds"]] == [(None, 0.04), (0.07, 0.04)]
    own = {a["arm"]: a["levels"] for a in p["arms"]}
    assert own["once"] == {"SEMX": {"drop": 0.04, "gain": 0.04}} and own["session"] == {}


def test_lives_twin_is_named_by_its_rule_and_its_sizes_are_not_papers(cfg):
    cfg["arms"]["live-shadow"]["enabled"] = True
    p = guide.guide(cfg)["paper"]
    assert p["arms"][-1] == {
        "arm": "live-shadow",
        "entry": "session",
        "target": "fixed",
        "follows": True,
        "symbols": None,
        "levels": {},
    }
    assert p["funds"][0]["lot_dollars"] == 1000.0


def test_lives_limits_are_the_planners(cfg):
    live = guide.guide(cfg)["live"]
    assert live["lots"] == 2  # one fund, its own cap under the cap in all
    assert (live["lot_dollars"], live["max_open_dollars"], live["min_shares"]) == (210.0, 640.0, 3)
    assert (live["sizes"], live["off"]) == ({"SEMX": 210.0}, [])
    cfg["live"]["ladders"] = {"SEMX": {"lot_dollars": 180, "enabled": False}}
    own = guide.guide(cfg)["live"]
    assert (own["sizes"], own["off"], own["lots"]) == ({"SEMX": 180.0}, ["SEMX"], 0)
    del cfg["live"]["ladders"]
    # The planner's own test: down by the loss shown stops buys, a cent less does not.
    block = live_gates.live_block(cfg)

    def tripped(loss):
        lot = {"id": "x", "symbol": "SEMX", "shares": 1, "cost": 500.0, "buy_date": "2026-11-24"}
        return rules.breaker_state(
            [lot], {"SEMX": 500.0 - loss}, block["max_open_dollars"], block["drawdown_breaker_frac"]
        )["tripped"]

    assert live["loss_dollars"] == 160.0 and live["loss_frac"] == 0.25
    assert tripped(160.0) and not tripped(159.99)


def test_dry_run_is_on_unless_it_is_exactly_false_and_a_halt_cancels_as_the_planner_reads_it(cfg):
    for flag, said in ((True, True), (False, False), ("false", True), (None, True)):
        cfg["live"]["dry_run"] = flag
        assert guide.guide(cfg)["live"]["dry_run"] is said
    assert guide.guide(cfg)["live"]["halt_cancels"] is True
    cfg["live"]["on_halt"] = {"resting_entries": "keep"}
    assert guide.guide(cfg)["live"]["halt_cancels"] is False
    cfg["live"]["on_halt"] = {"resting_entries": "maybe"}
    assert guide.guide(cfg)["live"]["halt_cancels"] is True  # as `orders.plan` cancels on a bad value


def test_live_settings_that_do_not_add_up_take_nothing_else_with_them(cfg):
    cfg["live"]["max_open_dollars"] = 1
    out = guide.guide(cfg)
    assert out["live"] is None and "max_open_dollars" in out["live_problem"]
    assert out["paper"] is not None and out["paper_problem"] is None


def test_paper_settings_that_do_not_read_leave_the_rest(cfg):
    cfg["defaults"]["drop"] = "seven"
    out = guide.guide(cfg)
    assert out["paper"] is None and out["paper_problem"]
    assert out["example"]["total"] == guide.example()["total"]


def test_the_command_answers_with_no_ledger_and_says_when_the_settings_do_not_read(tmp_path, capsys):
    good = tmp_path / "ladder.json"
    good.write_text(json.dumps(EXAMPLE), encoding="utf-8")
    gone = str(tmp_path / "no.db")
    assert cli.main(["--db", gone, "--config", str(good), "guide"]) == 0
    assert json.loads(capsys.readouterr().out)["paper"] is not None
    for text in ("{ half", "[]"):
        good.write_text(text, encoding="utf-8")
        assert cli.main(["--db", gone, "--config", str(good), "guide"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True and out["paper"] is None and out["live"] is None
        assert out["paper_problem"] == out["live_problem"] and "settings file" in out["live_problem"]
        assert out["example"]["lots"]
    assert not (tmp_path / "no.db").exists()


def test_fresh_minutes_is_what_the_live_tick_refuses_on():
    from cherrypick.ladder import analytics

    assert guide.guide(None)["rule"]["fresh_minutes"] * 60 == analytics.OVERNIGHT_MAX_QUOTE_AGE_SECONDS


def test_a_fund_is_described_by_the_arms_that_buy_it(cfg):
    cfg["arms"]["once"].update(symbols=["TRIQ"], drop=0.04)
    p = guide.guide(cfg)["paper"]
    assert [(f["symbol"], f["drop"]) for f in p["funds"]] == [("SEMX", 0.07), ("TRIQ", None)]
    assert {a["arm"]: a["symbols"] for a in p["arms"]}["once"] == ["TRIQ"]


def test_a_fund_switched_off_is_in_no_figure(cfg):
    cfg["names"]["SEMX"]["enabled"] = False
    cfg["arms"]["once"]["levels"] = {"SEMX": {"drop": 0.04}}
    p = guide.guide(cfg)["paper"]
    assert p["drop"] == 0.07 and [f["symbol"] for f in p["funds"]] == ["TRIQ"]

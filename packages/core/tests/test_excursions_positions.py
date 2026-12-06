"""core.excursions.positions and the `list` verb (#997): every closed record's excursion, for a module's
MAE/MFE read, under the record's own id and arm.

The guards, each broken on purpose while this was written: a position none of whose marks was usable
is counted as not priced, never read as an excursion of its close alone; a position handed over twice
is read once; a session's quotes are read once however many positions share it; and a record with
no id, or a position whose pricing raises, is counted under its reason rather than dropped or fatal.
"""

from __future__ import annotations

import argparse
import json
from contextlib import contextmanager

from test_excursions import _earnings
from test_excursions_quote_history import MEIC_QUOTES, _history, _meic

from cherrypick.core import excursions, ledgers, quotehistory
from cherrypick.core.excursions import __main__ as cli

TSM = {"position_id": "E", "arm": "strat_test:iron_fly", "symbol": "TSM"}


def _ns(**kw):
    return argparse.Namespace(**{"start": None, "end": None, "era": None, **kw})


def test_each_record_reads_under_its_own_id_and_arm_clamped(tmp_path):
    out = excursions.positions(_earnings(tmp_path), "earnings", [TSM])
    assert out["positions"] == [
        {
            "id": "E",
            "tag": "strat_test:iron_fly",
            "symbol": "TSM",
            "mae": -80.0,
            "mfe": 30.0,
            "n": 2,
            "basis": "gross_as_recorded",
        }
    ]
    assert out["mae_distribution"] == {"median": -80.0, "n": 1}
    assert out["not_priced"] == {}


def test_a_position_with_no_usable_mark_is_not_priced(tmp_path):
    conn = _earnings(tmp_path)
    conn.execute("UPDATE position_marks SET usable = 0")
    out = excursions.positions(conn, "earnings", [{"position_id": "E", "arm": "a"}])
    assert out["positions"] == []
    assert out["not_priced"] == {excursions.NO_USABLE_MARK: 1}
    assert out["mae_distribution"] == {"median": None, "n": 0}


def test_a_position_without_a_path_is_counted_under_its_reason(tmp_path):
    out = excursions.positions(_earnings(tmp_path), "earnings", [{"position_id": "nope", "arm": "a"}])
    assert out["positions"] == [] and out["not_priced"] == {"no position 'nope'": 1}


def test_a_record_with_no_id_is_counted_not_dropped(tmp_path):
    out = excursions.positions(_earnings(tmp_path), "earnings", [TSM, {"position_id": None, "arm": "a"}])
    assert len(out["positions"]) == 1 and out["not_priced"] == {excursions.NO_POSITION_ID: 1}


def test_positions_left_out_are_counted_by_arm_too(tmp_path):
    # An arm's page reads its own count: five arms' 76 lots once read as one arm's 76.
    recs = [
        {"position_id": "nope", "arm": "a"},
        {"position_id": "gone", "arm": "b"},
        {"position_id": None, "arm": "b"},
    ]
    out = excursions.positions(_earnings(tmp_path), "earnings", [TSM, *recs])
    assert out["not_priced_by_tag"] == {
        "a": {"no position 'nope'": 1},
        "b": {"no position 'gone'": 1, excursions.NO_POSITION_ID: 1},
    }
    assert sum(out["not_priced"].values()) == 3


def test_a_position_whose_pricing_fails_is_counted_and_the_rest_read(tmp_path, monkeypatch):
    real = excursions.excursion

    def failing(conn, schema, pid, **kw):
        if pid == "bad":
            raise ValueError("malformed entry_time")
        return real(conn, schema, pid, **kw)

    monkeypatch.setattr(excursions, "excursion", failing)
    out = excursions.positions(_earnings(tmp_path), "earnings", [TSM, {"position_id": "bad", "arm": "a"}])
    assert [p["id"] for p in out["positions"]] == ["E"]
    assert out["not_priced"] == {"its marks could not be read (ValueError)": 1}


def test_a_position_handed_over_twice_is_read_once(tmp_path):
    recs = [{"position_id": "E", "arm": "a"}, {"position_id": "E", "arm": "a"}]
    assert len(excursions.positions(_earnings(tmp_path), "earnings", recs)["positions"]) == 1


def test_a_session_is_read_once_for_every_condor_in_it(tmp_path, monkeypatch):
    hist = _history(tmp_path, MEIC_QUOTES)
    conn = _meic(tmp_path)
    conn.execute(
        "INSERT INTO ic_trades SELECT 'M2', trade_date, symbol, entry_time, exit_time, wing_width, "
        "put_strike, call_strike, put_credit, call_credit, quantity, dollar_multiplier, pnl FROM ic_trades"
    )
    conn.execute("INSERT INTO ic_spread_legs SELECT 'M2', side, exit_time, pnl FROM ic_spread_legs")
    real, calls = quotehistory.session, []

    def counting(symbol, trade_date, **kw):
        calls.append((symbol, trade_date))
        return real(symbol, trade_date, **kw)

    monkeypatch.setattr(quotehistory, "session", counting)
    recs = [{"position_id": "M", "arm": "a"}, {"position_id": "M2", "arm": "a"}]
    out = excursions.positions(conn, "meic_ic", recs, history_db=hist)
    assert [p["mae"] for p in out["positions"]] == [-90.0, -90.0]
    assert len(calls) == 1


def test_sessions_handed_over_out_of_order_are_each_read_once(tmp_path, monkeypatch):
    conn = _meic(tmp_path)
    days = ["2026-10-16", "2026-10-19", "2026-10-15", "2026-10-20", "2026-10-16"]
    for i, day in enumerate(days):
        conn.execute(
            "INSERT INTO ic_trades SELECT ?, ?, symbol, entry_time, exit_time, wing_width, put_strike, "
            "call_strike, put_credit, call_credit, quantity, dollar_multiplier, pnl FROM ic_trades WHERE "
            "ic_order_id = 'M'",
            (f"M{i}", day),
        )
        conn.execute(
            "INSERT INTO ic_spread_legs SELECT ?, side, exit_time, pnl FROM ic_spread_legs "
            "WHERE ic_order_id = 'M'",
            (f"M{i}",),
        )
    calls = []
    monkeypatch.setattr(quotehistory, "session", lambda symbol, day, **kw: calls.append(day) or [])
    recs = [{"position_id": f"M{i}", "arm": "a", "session": day} for i, day in enumerate(days)]
    excursions.positions(conn, "meic_ic", recs)
    assert sorted(calls) == ["2026-10-15", "2026-10-16", "2026-10-19", "2026-10-20"]


def test_list_refuses_an_unknown_schema_and_an_unreadable_db(tmp_path):
    unknown = cli.cmd_list(_ns(db=str(tmp_path / "x.db"), schema="nope"))
    assert unknown == {"ok": False, "error": "unknown schema 'nope'"}
    missing = cli.cmd_list(_ns(db=str(tmp_path / "missing.db"), schema="earnings"))
    assert missing["ok"] is False and "cannot read" in missing["error"]


def test_list_reads_the_window_metrics_reads_and_answers_in_json(tmp_path, capsys, monkeypatch):
    conn = _earnings(tmp_path)
    asked = []

    @contextmanager
    def window(db, schema, start, end, era):
        asked.append((schema, start, end, era))
        yield conn, [{"position_id": "E", "arm": "a"}]

    monkeypatch.setattr(ledgers, "open_window", window)
    db = str(tmp_path / "earnings.db")
    rc = cli.main(["list", "--db", db, "--schema", "earnings", "--start", "2026-08-21"])
    doc = json.loads(capsys.readouterr().out)
    assert rc == 0 and doc["ok"] and doc["schema"] == "earnings"
    assert [p["id"] for p in doc["positions"]] == ["E"]
    assert asked == [("earnings", "2026-08-21", None, None)]


def test_list_gives_each_arm_its_own_medians(tmp_path, monkeypatch):
    """#1740: an arm's MAE and MFE medians are its own positions', never the tab's pooled ones (ladder's
    arms hold the same lots, so a pooled median counts each up to five times)."""
    conn = _earnings(tmp_path)

    @contextmanager
    def window(db, schema, start, end, era):
        yield conn, [{"position_id": "E", "arm": "a"}, {"position_id": "nope", "arm": "b"}]

    monkeypatch.setattr(ledgers, "open_window", window)
    doc = cli.cmd_list(_ns(db=str(tmp_path / "earnings.db"), schema="earnings"))
    assert doc["distribution_by_tag"] == {
        "a": {"mae": {"median": -80.0, "n": 1}, "mfe": {"median": 30.0, "n": 1}},
    }


def test_one_arms_medians_are_the_pooled_ones():
    """Guard: `by_tag` copies the pinned `positions` median (kept out of that module so nothing is
    re-priced), so over rows that hold one arm the two must agree, rounding included."""
    rows = [
        {"tag": "a", "mae": mae, "mfe": mfe}
        for mae, mfe in [(-10.005, 3.335), (-20.0, 4.0), (-30.015, 5.125), (-40.0, 6.0)]
    ]
    pooled = excursions.positions(
        None,
        "earnings",
        [{"position_id": str(i), "arm": "a", **r} for i, r in enumerate(rows)],
        price=lambda pid, r: {"mae": r["mae"], "mfe": r["mfe"], "n": 1, "basis": "b"},
    )
    assert cli.by_tag(pooled["positions"]) == {
        "a": {"mae": pooled["mae_distribution"], "mfe": pooled["mfe_distribution"]}
    }


def test_list_says_whether_the_arms_hold_the_same_lots(tmp_path, monkeypatch):
    conn = _earnings(tmp_path)

    @contextmanager
    def window(db, schema, start, end, era):
        yield conn, []

    monkeypatch.setattr(ledgers, "open_window", window)
    assert cli.cmd_list(_ns(db="x.db", schema="earnings"))["arms_share_lots"] is False
    assert cli.cmd_list(_ns(db="x.db", schema="ladder_lot"))["arms_share_lots"] is True
    assert ledgers.arms_share_lots("ladder_lot") and not ledgers.arms_share_lots("meic_ic")

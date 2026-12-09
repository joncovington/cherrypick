"""The shared calibration-reading CLI (python -m cherrypick.core.metrics): a JSON wrapper over
ledgers.READERS + profiles.group_by_tag + calibration_reading, for a read-only TypeScript
bridge (the console) that cannot import Python directly.
"""

import argparse
import sqlite3

import pytest

from cherrypick.core.metrics import __main__ as cli
from cherrypick.core.metrics import session_nets_dated


def _args(**kw):
    defaults = {"start": None, "end": None}
    defaults.update(kw)
    return argparse.Namespace(**defaults)


@pytest.fixture
def meic_db(tmp_path):
    path = tmp_path / "meic_paper.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL, "
        "exit_time TEXT, slippage_dollars REAL, wing_width REAL, net_credit REAL, "
        "quantity INTEGER, dollar_multiplier REAL)"
    )
    rows = [
        ("SPX", "control", 120.0, 5.0, "2026-08-20T15:45:00", 2.0, 10.0, 3.0, 1, 100.0),
        ("SPX", "control", -60.0, 5.0, "2026-08-21T15:45:00", 2.0, 10.0, 3.0, 1, 100.0),
        ("SPX", "aggressive", 300.0, 8.0, "2026-08-20T15:45:00", 3.0, 20.0, 6.0, 1, 100.0),
        ("SPX", None, 10.0, 1.0, "2026-08-19T15:45:00", None, None, None, None, None),  # untagged
        ("SPX", "control", 0.0, 0.0, None, None, None, None, None, None),  # still open, excluded
    ]
    conn.executemany(
        "INSERT INTO ic_trades (symbol, risk_profile, pnl, fees, exit_time, slippage_dollars, "
        "wing_width, net_credit, quantity, dollar_multiplier) VALUES (?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()
    return str(path)


def test_read_groups_by_profile_and_excludes_open_trades(meic_db):
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    assert out["ok"] is True
    assert out["schema"] == "meic_ic"
    assert out["n_records"] == 4  # the still-open row (exit_time NULL) is excluded
    assert set(out["groups"].keys()) == {"control", "aggressive", "unassigned"}


def test_control_group_reading_matches_calibration_reading_shape(meic_db):
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    control = out["groups"]["control"]
    # net_pnl: (120-5) + (-60-5) = 50
    assert control["reading"]["sample"] == 2
    assert control["reading"]["net_pnl"] == 50.0
    assert control["trade_nets"] == [115.0, -65.0]


def test_session_nets_are_date_paired_and_match_session_nets_dated(meic_db):
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    control = out["groups"]["control"]
    assert control["session_nets"] == [["2026-08-20", 115.0], ["2026-08-21", -65.0]]
    # Cross-checked against the pure function directly, not re-derived here.
    records = [
        {"session": "2026-08-20", "net_pnl": 115.0},
        {"session": "2026-08-21", "net_pnl": -65.0},
    ]
    assert [list(p) for p in session_nets_dated(records)] == control["session_nets"]


def test_each_group_says_where_its_first_unscored_record_falls(meic_db):
    # A settled control condor whose fees were never recorded: no net, so no score.
    conn = sqlite3.connect(meic_db)
    conn.execute(
        "INSERT INTO ic_trades (symbol, risk_profile, pnl, fees, exit_time) VALUES "
        "('SPX', 'control', 40.0, NULL, '2026-08-21T15:45:00')"
    )
    conn.commit()
    conn.close()
    groups = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))["groups"]
    control = groups["control"]
    assert control["first_unscored"] == {"session": "2026-08-21", "records": 1}
    assert control["first_unscored"]["records"] == control["reading"]["unscored"]
    # Additive: the series it cuts at draw time is unchanged, the unscored row left out as before.
    assert control["session_nets"] == [["2026-08-20", 115.0], ["2026-08-21", -65.0]]
    assert groups["aggressive"]["first_unscored"] == {"session": None, "records": 0}


def test_each_group_carries_its_underwater_path_from_its_session_nets(meic_db):
    control = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))["groups"]["control"]
    assert control["underwater"]["series"] == [["2026-08-20", 0.0], ["2026-08-21", -65.0]]
    assert control["underwater"]["current"] == -65.0


def test_start_end_bounds_are_pushed_into_the_reader(meic_db):
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic", start="2026-08-21", end="2026-08-21"))
    assert out["n_records"] == 1
    assert out["groups"]["control"]["reading"]["sample"] == 1


def test_unknown_schema_fails_cleanly():
    out = cli.cmd_read(_args(db="ignored.db", schema="not_a_real_schema"))
    assert out["ok"] is False
    assert "unknown schema" in out["error"]


def test_unreadable_db_fails_cleanly_not_a_traceback(tmp_path):
    missing = tmp_path / "does_not_exist.db"
    out = cli.cmd_read(_args(db=str(missing), schema="meic_ic"))
    assert out["ok"] is False
    assert "cannot read" in out["error"]


def test_rows_group_by_their_arm_alone_whatever_experiment_they_carry(tmp_path):
    """An `experiment_id` column is inert history: each past advisor book is its own arm, so the
    arm alone is the group (#1579), and the console parses no `@experiment` tag."""
    path = tmp_path / "meic_paper.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL, exit_time TEXT, "
        "experiment_id TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades VALUES (?,?,?,?,?,?)",
        [
            ("SPX", "control", 10.0, 1.0, "2026-09-01T15:45:00", None),
            ("SPX", "advised:control", 20.0, 1.0, "2026-09-01T15:45:00", None),  # pre-stamp
            ("SPX", "advised:control", 30.0, 1.0, "2026-09-10T15:45:00", "exp-2026-09-09-meic-1"),
            ("SPX", "advised:control", -5.0, 1.0, "2026-09-11T15:45:00", "exp-2026-09-09-meic-1"),
            ("SPX", "advised:control", 7.0, 1.0, "2026-09-15T15:45:00", "exp-2026-09-14-meic-1"),
        ],
    )
    conn.commit()
    conn.close()
    out = cli.cmd_read(_args(db=str(path), schema="meic_ic"))
    assert out["ok"]
    assert set(out["groups"]) == {"control", "advised:control"}
    assert out["groups"]["advised:control"]["trade_nets"] == [19.0, 29.0, -6.0, 6.0]
    assert out["groups"]["control"]["trade_nets"] == [9.0]


def test_a_ledger_without_the_column_reads_with_no_experiment(meic_db):
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    assert out["ok"] and "@" not in "".join(out["groups"])


def _pmcc_db(tmp_path, with_era=True):
    path = tmp_path / "pmcc_paper.db"
    conn = sqlite3.connect(path)
    era_col = ", era TEXT" if with_era else ""
    conn.execute(
        "CREATE TABLE pmcc_positions (symbol TEXT, arm TEXT, status TEXT, gross_pnl REAL, fees REAL, "
        "entry_slippage REAL, exit_slippage REAL, net_debit REAL, quantity INTEGER, "
        f"closed_session TEXT{era_col})"
    )
    rows = [
        ("TQQQ", "keltner", "closed", 50.0, 5.0, 1.0, 1.0, 20.0, 1, "2026-08-22", None),  # pre-stamp
        ("TQQQ", "control", "closed", 80.0, 5.0, 1.0, 1.0, 20.0, 1, "2026-09-10", "redesign"),
        ("XSP", "control", "closed", -40.0, 5.0, 1.0, 1.0, 20.0, 1, "2026-10-09", "redesign"),
        ("XSP", "shield", "closed", 30.0, 5.0, 1.0, 1.0, 20.0, 1, "2026-10-09", "shield"),
        ("XSP", "shield", "open", 0.0, 0.0, 1.0, None, 20.0, 1, None, "shield"),  # open, excluded
    ]
    cols = 11 if with_era else 10
    conn.executemany(f"INSERT INTO pmcc_positions VALUES ({','.join('?' * cols)})", [r[:cols] for r in rows])
    conn.commit()
    conn.close()
    return str(path)


def test_era_scopes_pmcc_by_the_stamp_not_the_close_date(tmp_path):
    """pmcc's eras are roster changes stamped at entry: a redesign position closing after the shield
    boundary is still redesign, and an unstamped row never matches a stamped era."""
    db = _pmcc_db(tmp_path)
    shield = cli.cmd_read(_args(db=db, schema="pmcc", era="shield"))
    assert shield["ok"] and shield["n_records"] == 1 and set(shield["groups"]) == {"shield"}
    redesign = cli.cmd_read(_args(db=db, schema="pmcc", era="redesign"))
    assert redesign["n_records"] == 2 and redesign["groups"]["control"]["trade_nets"] == [75.0, -45.0]
    every_era = cli.cmd_read(_args(db=db, schema="pmcc", era="ALL"))
    for everything in (every_era, cli.cmd_read(_args(db=db, schema="pmcc"))):
        assert everything["n_records"] == 4


def test_era_on_a_pmcc_ledger_from_before_the_column_matches_nothing(tmp_path):
    db = _pmcc_db(tmp_path, with_era=False)
    out = cli.cmd_read(_args(db=db, schema="pmcc", era="shield"))
    assert out["ok"] and out["n_records"] == 0


def test_era_on_a_schema_without_one_is_refused_not_ignored(meic_db):
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic", era="current"))
    assert out["ok"] is False and "no era" in out["error"]


def test_trades_sum_to_reads_session_nets_for_every_tag_and_session(meic_db, tmp_path):
    """The calendar drill's guarantee: a session's trades under one tag add up to the net `read`
    gives that tag for that session, because both come from one read."""
    stamped = tmp_path / "stamped.db"
    conn = sqlite3.connect(stamped)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL, exit_time TEXT, "
        "experiment_id TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades VALUES ('SPX', 'advised:control', ?, 1.0, '2026-09-10T15:45:00', ?)",
        [(20.0, None), (30.0, "exp-1"), (-5.0, "exp-2")],
    )
    conn.commit()
    conn.close()
    for db, schema in ((meic_db, "meic_ic"), (_pmcc_db(tmp_path), "pmcc"), (str(stamped), "meic_ic")):
        read = cli.cmd_read(_args(db=db, schema=schema))
        trades = cli.cmd_trades(_args(db=db, schema=schema))["trades"]
        for tag, group in read["groups"].items():
            for session, net in group["session_nets"]:
                rows = [t for t in trades if t["tag"] == tag and t["session"] == session]
                assert rows and round(sum(t["net_pnl"] for t in rows), 2) == net, (schema, tag, session)


def test_trades_scope_to_one_tag_and_one_session(meic_db):
    out = cli.cmd_trades(
        _args(db=meic_db, schema="meic_ic", start="2026-08-20", end="2026-08-20", tag="control")
    )
    assert out["ok"] and [(t["tag"], t["session"], t["net_pnl"]) for t in out["trades"]] == [
        ("control", "2026-08-20", 115.0)
    ]


def test_trades_carry_an_unrecorded_field_as_none_never_zero(meic_db):
    [t] = cli.cmd_trades(_args(db=meic_db, schema="meic_ic", tag="unassigned"))["trades"]
    assert t["slippage"] is None and t["fees"] == 1.0


def test_trades_refuse_what_read_refuses(meic_db):
    out = cli.cmd_trades(_args(db=meic_db, schema="meic_ic", era="current"))
    assert out["ok"] is False and "no era" in out["error"]


def test_each_group_says_how_many_arms_it_was_read_among(meic_db):
    """#996: every group of one read carries the trials and a dsr key, from `with_trials`."""
    out = cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    for g in out["groups"].values():
        assert g["reading"]["trials"] == {"arms": 3, "scored": 0, "sessions": 3}
        assert g["reading"]["dsr"] is None  # three sessions: no arm has a Sharpe to deflate


@pytest.fixture
def live_db(tmp_path):
    """MEIC's live ledger: every row's `arm` is the account ('live'); the arm that took it is `live_arm`."""
    path = tmp_path / "meic_trades.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, arm TEXT, live_arm TEXT, pnl REAL, fees REAL, exit_time TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades (symbol, arm, live_arm, pnl, fees, exit_time) VALUES (?,?,?,?,?,?)",
        [
            ("SPX", "live", "pm-200", 200.0, 5.0, "2026-10-27T15:45:00"),
            ("SPX", "live", "pm-200", -80.0, 5.0, "2026-10-28T15:45:00"),
            ("SPX", "live", None, 40.0, 2.0, "2026-10-15T15:45:00"),  # before the column: no arm recorded
            ("SPX", None, None, 10.0, 1.0, "2026-06-30T15:45:00"),  # untagged
        ],
    )
    conn.commit()
    conn.close()
    return str(path)


def test_a_live_close_reads_under_the_arm_that_took_it_not_the_account(live_db):
    groups = cli.cmd_read(_args(db=live_db, schema="meic_ic"))["groups"]
    assert set(groups) == {"pm-200", "live", "unassigned"}
    assert groups["pm-200"]["reading"]["net_pnl"] == 110.0
    assert groups["pm-200"]["session_nets"] == [["2026-10-27", 195.0], ["2026-10-28", -85.0]]
    # The drill from a cell lists the same trades under the same tag.
    trades = cli.cmd_trades(_args(db=live_db, schema="meic_ic", tag="pm-200"))["trades"]
    assert [t["tag"] for t in trades] == ["pm-200", "pm-200"]


def test_the_reader_keeps_a_live_close_under_the_account_for_the_kill_check(live_db):
    """The live loop's kill verdict reads `arm == 'live'` straight from the reader: naming the arm
    there instead would leave the verdict no trades, and the drawdown and streak blind."""
    from cherrypick.core import killcriteria, ledgers

    conn = sqlite3.connect(live_db)
    conn.row_factory = sqlite3.Row
    try:
        records = ledgers.READERS["meic_ic"](conn)
    finally:
        conn.close()
    assert {r["arm"] for r in records if r["live_arm"] == "pm-200"} == {"live"}
    nets = killcriteria.live_nets(records, "live", {"written": "2026-10-01", "hand_limit_dollars": 300})
    assert nets == [40.0 - 2.0, 195.0, -85.0]


def test_an_arm_holding_positions_with_no_close_reads_in_held_only(tmp_path, meic_db):
    """`held` names each arm that holds a position and closed nothing in the read, with its marked
    strip; an arm with closes stays in `groups` alone. A schema that does not mark its arms has none."""
    path = tmp_path / "automations.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE automations_positions (position_id TEXT, arm TEXT, entry_time TEXT, entry_value REAL, "
        "status TEXT, exit_time TEXT)"
    )
    conn.execute(
        "CREATE TABLE automations_marks (id INTEGER PRIMARY KEY, position_id TEXT, ts TEXT, usable INTEGER, "
        "mark_value REAL)"
    )
    conn.executemany(
        "INSERT INTO automations_positions VALUES (?,?,?,?,?,?)",
        [
            ("A1", "with-close", "2026-10-05T10:00:00-05:00", 100.0, "open", None),
            ("H1", "held-only", "2026-10-05T10:00:00-05:00", 500.0, "open", None),
            ("H2", "held-only", "2026-10-06T10:00:00-05:00", 300.0, "open", None),
        ],
    )
    conn.executemany(
        "INSERT INTO automations_marks (position_id, ts, usable, mark_value) VALUES (?,?,?,?)",
        [("H1", "2026-10-05T11:00:00-05:00", 1, -900.0), ("H2", "2026-10-06T11:00:00-05:00", 1, -400.0)],
    )
    conn.commit()
    conn.close()
    held = cli._held(str(path), "automations_trade", {"with-close"})
    assert set(held) == {"held-only"}
    h = held["held-only"]
    assert (h["closed"], h["open"], h["open_n"], h["marked"]) == (0.0, -500.0, 2, -500.0)
    assert h["deepest"]["depth"] == -500.0
    assert cli._held(meic_db, "meic_ic", set()) == {}
    assert "held" not in cli.cmd_read(_args(db=meic_db, schema="meic_ic"))


def _automations_ledger(tmp_path) -> str:
    """An automations ledger: arm `closer` closed one structure and holds another, arm `holder` holds
    one and closed nothing."""
    path = tmp_path / "automations.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE automations_positions (position_id TEXT, arm TEXT, symbol TEXT, quantity INTEGER, "
        "entry_session TEXT, entry_time TEXT, exit_session TEXT, exit_time TEXT, entry_value REAL, "
        "max_profit REAL, capital REAL, gross_pnl REAL, fees REAL, settlement REAL, slippage REAL, "
        "net_pnl REAL, exit_reason TEXT, status TEXT, entry_spot REAL, exit_spot REAL)"
    )
    conn.execute(
        "CREATE TABLE automations_marks (id INTEGER PRIMARY KEY, position_id TEXT, ts TEXT, usable INTEGER, "
        "mark_value REAL)"
    )
    conn.executemany(
        "INSERT INTO automations_positions (position_id, arm, symbol, quantity, entry_session, entry_time, "
        "exit_session, exit_time, entry_value, gross_pnl, fees, settlement, slippage, net_pnl, exit_reason, "
        "status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("C1", "closer", "SPX", 1, "2026-10-05", "2026-10-05T10:00:00-05:00", "2026-10-06",
             "2026-10-06T10:00:00-05:00", 300.0, 120.0, 5.0, 0.0, 5.0, 110.0, "target", "closed"),
            ("H1", "holder", "SPX", 1, "2026-10-05", "2026-10-05T10:00:00-05:00", None, None, 500.0,
             None, None, None, None, None, None, "open"),
            ("C2", "closer", "SPX", 1, "2026-10-06", "2026-10-06T10:00:00-05:00", None, None, 200.0,
             None, None, None, None, None, None, "open"),
        ],
    )  # fmt: skip
    conn.executemany(
        "INSERT INTO automations_marks (position_id, ts, usable, mark_value) VALUES (?,?,?,?)",
        [("C1", "2026-10-05T11:00:00-05:00", 1, -250.0), ("H1", "2026-10-05T11:00:00-05:00", 1, -900.0)],
    )
    conn.commit()
    conn.close()
    return str(path)


def test_read_puts_an_arm_with_a_close_in_groups_and_a_held_only_arm_in_held(tmp_path):
    """Through `cmd_read` itself: the arm that closed something is a group with its marked strip,
    even while it holds another position, and only the arm that closed nothing is in `held`."""
    path = _automations_ledger(tmp_path)
    out = cli.cmd_read(_args(db=path, schema="automations_trade", era=None))
    assert set(out["groups"]) == {"closer"}
    assert out["groups"]["closer"]["strip"] == "marked"
    assert out["groups"]["closer"]["marked"]["closed"] == 110.0
    assert set(out["held"]) == {"holder"}
    assert out["held"]["holder"]["open"] == -400.0


def test_the_session_calendar_starts_at_the_arms_first_entry_not_its_first_close(tmp_path):
    """`calendar` runs from `analysis.windows.first_entry`: a position entered on a Monday and closed on
    Friday lays out the week from Monday, so the days it was held are on the calendar."""
    path = tmp_path / "pmcc_paper.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE pmcc_positions (symbol TEXT, arm TEXT, status TEXT, gross_pnl REAL, fees REAL, "
        "entry_slippage REAL, exit_slippage REAL, net_debit REAL, quantity INTEGER, closed_session TEXT, "
        "entry_session TEXT)"
    )
    conn.execute(
        "INSERT INTO pmcc_positions VALUES "
        "('TQQQ','control','closed',80.0,5.0,1.0,1.0,20.0,1,'2026-10-09','2026-10-05')"
    )
    conn.commit()
    conn.close()
    days = [
        c["date"] for c in cli.cmd_read(_args(db=str(path), schema="pmcc"))["groups"]["control"]["calendar"]
    ]
    assert days[0] == "2026-10-05" and "2026-10-09" in days


def test_held_sessions_run_through_the_et_session_date_not_the_host_date(meic_db, monkeypatch):
    """A late-evening run west of New York is already tomorrow on the host clock: the held marks run
    through the ET session date (`core.clock`), never `date.today()`."""
    from cherrypick.core import clock, ledgers

    seen = []
    monkeypatch.setattr(clock, "today_iso", lambda: "2031-03-04")
    monkeypatch.setattr(ledgers, "held_by_session", lambda db, schema, last: seen.append(last) or {})
    cli.cmd_read(_args(db=meic_db, schema="meic_ic"))
    assert seen == ["2031-03-04"]


def test_held_is_the_live_book_so_a_read_cut_at_an_end_date_carries_none(tmp_path):
    """`held` reads what is open now whatever window was asked for, so it is emitted only for a read
    with no end date and no era scope (`ALL` scopes nothing)."""
    path = _automations_ledger(tmp_path)
    assert set(cli.cmd_read(_args(db=path, schema="automations_trade", era=None))["held"]) == {"holder"}
    assert set(cli.cmd_read(_args(db=path, schema="automations_trade", era="ALL"))["held"]) == {"holder"}
    bounded = cli.cmd_read(_args(db=path, schema="automations_trade", era=None, end="2026-10-07"))
    assert "held" not in bounded
    assert set(bounded["groups"]) == {"closer"}


def test_an_arm_that_closed_before_the_start_and_holds_one_now_is_held_with_closed_zero(tmp_path):
    """The console's current era passes `--start`. `closer` closed C1 in October, before a December
    start, and holds C2: it is in `held` with the window's closed of zero, not out of the read."""
    path = _automations_ledger(tmp_path)
    out = cli.cmd_read(_args(db=path, schema="automations_trade", era=None, start="2026-12-01"))
    assert out["groups"] == {}
    assert out["held"]["closer"]["closed"] == 0.0
    assert out["held"]["closer"]["open_n"] == 1
    assert set(out["held"]) == {"closer", "holder"}


def test_a_held_arm_is_judged_against_the_groups_own_tags(tmp_path):
    """An arm stored with no tag reads as `unassigned` in `groups`; a held `unassigned` is not held-only."""
    path = _automations_ledger(tmp_path)
    conn = sqlite3.connect(path)
    conn.execute("UPDATE automations_positions SET arm = '' WHERE position_id = 'C1'")
    conn.execute("UPDATE automations_positions SET arm = 'unassigned' WHERE position_id = 'C2'")
    conn.commit()
    conn.close()
    out = cli.cmd_read(_args(db=path, schema="automations_trade", era=None))
    assert "unassigned" in out["groups"]
    assert "unassigned" not in out.get("held", {})


def _with_floor(path: str) -> str:
    """The ledger with the `floor_settled` column, and a second close by `closer` that settled at a floor."""
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE automations_positions ADD COLUMN floor_settled INTEGER")
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, symbol, quantity, entry_session, entry_time, "
        "exit_session, exit_time, entry_value, gross_pnl, fees, settlement, slippage, net_pnl, exit_reason, "
        "status, floor_settled) VALUES ('C3','closer','SPX',1,'2026-10-06','2026-10-06T10:00:00-05:00',"
        "'2026-10-08','2026-10-08T16:00:00-05:00',300.0,-400.0,5.0,0.0,5.0,-410.0,'settlement','closed',1)"
    )
    conn.commit()
    conn.close()
    return path


def test_automations_closed_carries_floor_settled_and_an_old_ledger_reads_measured(tmp_path):
    from cherrypick.core import ledgers

    old = ledgers.read_window(_automations_ledger(tmp_path), "automations_trade", None, None)[0]
    assert old and all(r["floor_settled"] is False for r in old)
    marked = tmp_path / "m"
    marked.mkdir()
    rows = ledgers.read_window(_with_floor(_automations_ledger(marked)), "automations_trade", None, None)[0]
    assert {r["net_pnl"]: r["floor_settled"] for r in rows} == {110.0: False, -410.0: True}


def test_read_counts_modeled_kinds_only_where_a_group_has_one(tmp_path):
    out = cli.cmd_read(_args(db=_automations_ledger(tmp_path), schema="automations_trade", era=None))
    assert all("modeled" not in g for g in out["groups"].values())
    marked = tmp_path / "m"
    marked.mkdir()
    out = cli.cmd_read(
        _args(db=_with_floor(_automations_ledger(marked)), schema="automations_trade", era=None)
    )
    assert out["groups"]["closer"]["modeled"] == {"floor_settled": 1}


def _with_kinds(path: str) -> str:
    """The floor ledger plus the `estimated` and `bounded` columns, and a close by `closer` that carries
    both (a near leg on a stand-in quote and a far leg beyond the band)."""
    _with_floor(path)
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE automations_positions ADD COLUMN estimated INTEGER")
    conn.execute("ALTER TABLE automations_positions ADD COLUMN bounded INTEGER")
    conn.execute(
        "INSERT INTO automations_positions (position_id, arm, symbol, quantity, entry_session, entry_time, "
        "exit_session, exit_time, entry_value, gross_pnl, fees, settlement, slippage, net_pnl, exit_reason, "
        "status, estimated, bounded) VALUES ('C4','closer','SPX',1,'2026-10-07','2026-10-07T10:00:00-05:00',"
        "'2026-10-09','2026-10-09T15:00:00-05:00',300.0,40.0,5.0,0.0,5.0,30.0,'target','closed',1,1)"
    )
    conn.commit()
    conn.close()
    return path


def test_automations_closed_carries_estimated_and_bounded_and_an_old_ledger_reads_neither(tmp_path):
    from cherrypick.core import ledgers

    old = ledgers.read_window(_with_floor(_automations_ledger(tmp_path)), "automations_trade", None, None)[0]
    assert old and all(r["estimated"] is False and r["bounded"] is False for r in old)
    marked = tmp_path / "m"
    marked.mkdir()
    rows = ledgers.read_window(_with_kinds(_automations_ledger(marked)), "automations_trade", None, None)[0]
    assert {r["net_pnl"]: (r["floor_settled"], r["estimated"], r["bounded"]) for r in rows} == {
        110.0: (False, False, False),
        -410.0: (True, False, False),
        30.0: (False, True, True),
    }
    assert all("no_official_close" not in r for r in rows)


def test_read_counts_estimated_and_bounded_beside_the_floor(tmp_path):
    plain = cli.cmd_read(_args(db=_automations_ledger(tmp_path), schema="automations_trade", era=None))
    marked = tmp_path / "m"
    marked.mkdir()
    out = cli.cmd_read(
        _args(db=_with_kinds(_automations_ledger(marked)), schema="automations_trade", era=None)
    )
    assert out["groups"]["closer"]["modeled"] == {"floor_settled": 1, "estimated": 1, "bounded": 1}
    assert set(out["groups"]["closer"]) == set(plain["groups"]["closer"]) | {"modeled"}
